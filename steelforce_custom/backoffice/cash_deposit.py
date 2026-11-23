# steelforce_custom/backoffice/cash_deposit.py
"""Branch cash banking: each branch keeps a fixed float for its daily expenses, and the DCR cash
above it is banked the same day or by the next morning.

* **Fixed float** -- `cash_float` on the Branch Configuration, the branch master. It is read-only
  on the form and changed with Set Cash Float (`set_cash_float`) by Finance only, with a reason;
  the Branch Configuration tracks changes, so every change is in its Version log.
* **DCR Cash Close** -- one per branch (Cost Center, the DCR's branch) and day, made by Close Day
  on the DCR (`close_day`). It keeps the day's figures:

      Closing Cash          the DCR's own Closing Cash Balance (`closing_cash`)
      Previous Undeposited  what earlier days still owe the bank; already inside Closing Cash
      Amount to Deposit     Closing Cash - Fixed Float, never below 0
      This Day's Cash       Amount to Deposit - Previous Undeposited: the cash this day added
      Cash Deposited        the Branch Cash Deposits submitted against this day
      Difference            Cash Deposited - This Day's Cash

  Unbanked cash stays owed by the day that took it in and is carried forward on the next day's
  Previous Undeposited line, so the same cash is never owed -- or chased, or aged -- twice.

  and its status: Pending, Deposited, Short, Excess, Overdue or Bank Confirmed (`status_of`).
* **Branch Cash Deposit** -- the slip, its number and the DCR days it covers, one or several. On
  submit it posts a Journal Entry, Bank Dr / Cash in Hand Cr, that carries a link back to it
  (`custom_branch_cash_deposit`). A day banked for less or more than it owed needs a reason.
* **Reminders** -- the branch is told when its day is closed, and again the next morning while it
  is unbanked; once the deposit is late Accounts is alerted, every day until it is banked
  (`morning_run`, 08:00 daily).

Bank Confirmed is the bank reconciliation's word: every Journal Entry of the day's deposits has a
Clearance Date.

**The switch.** `Back Office Settings > Accounting and Reports > Branch Cash Banking` turns all of it on. A switch nobody
stored is OFF (switches.py), so the feature stays dark until Finance ticks it, on every site that pulls the
code. Off: Close Day, Set Cash Float and a Branch Cash Deposit are refused, the 08:00 reminders do not run,
the Finance read on Branch Configuration is not granted, the desk hides the Close Day and Set Cash Float
buttons and the Cash Float field, and DCR Report with Deposits is exactly DCR Report. Off never strands
anything: a deposit already posted can still be cancelled, and the guard that keeps its Journal Entry from
being cancelled alone stays on.
"""

import frappe
from frappe import _
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields
from frappe.desk.doctype.notification_log.notification_log import enqueue_create_notification
from frappe.utils import add_days, cint, flt, get_datetime, getdate, now_datetime, nowdate

from steelforce_custom.backoffice import switches

SWITCH = "enable_branch_cash_banking"
CLOSE = "DCR Cash Close"
DEPOSIT = "Branch Cash Deposit"
FLOAT_FIELD = "cash_float"
JE_LINK = "custom_branch_cash_deposit"

#: who may set a branch's float, and who hears of a late deposit
FINANCE_ROLES = ("Accounts Manager", "Finance Manager")
ACCOUNTS_ROLES = ("Accounts Manager",)
#: a day's cash is due in the bank by this hour of the next morning
DUE_HOUR = 12

#: statuses past which nothing is owed or chased
SETTLED = ("Deposited", "Excess", "Bank Confirmed")


def is_enabled() -> bool:
	"""Is branch cash banking on? A switch nobody stored is OFF."""
	return switches.is_on(SWITCH, default=False)


def require_enabled():
	"""The one refusal every way in shares."""
	if not is_enabled():
		frappe.throw(
			_("Branch cash banking is switched off. Turn it on in Back Office Settings > Accounting and Reports > Branch Cash Banking."),
			title=_("Switched Off"),
		)


def boot_session(bootinfo):
	"""boot_session: tell the desk whether to show Close Day, Set Cash Float and the Cash Float field."""
	bootinfo["sf_cash_banking"] = 1 if is_enabled() else 0


def on_settings_update(doc, _method=None):
	"""Back Office Settings on_update: the desk keeps each user's boot cached, so flipping the switch would otherwise
	show only after they log in again; turning it on also gives Finance its read of the Branch Configuration."""
	before = doc.get_doc_before_save()
	# no earlier row, or one that never stored the switch, is OFF: the default
	was = bool(cint(before.get(SWITCH))) if before else False
	if was == bool(cint(doc.get(SWITCH))):
		return
	frappe.cache.delete_key("bootinfo")
	if cint(doc.get(SWITCH)):
		try:
			grant_finance_read()
		except Exception:
			frappe.log_error(frappe.get_traceback(), "sf_trading: Finance read on Branch Configuration was not granted")


def ensure_custom_fields():
	"""after_migrate: the Journal Entry's link back to the deposit that posted it (a field, so it exists whether
	or not the switch is on), and -- only while it is on -- Finance's read of the Branch Configuration, the form
	it sets a float from."""
	if is_enabled():
		grant_finance_read()
	create_custom_fields(
		{
			"Journal Entry": [
				{
					"fieldname": JE_LINK,
					"label": "Branch Cash Deposit",
					"fieldtype": "Link",
					"options": DEPOSIT,
					"insert_after": "voucher_type",
					"read_only": 1,
					"no_copy": 1,
				}
			]
		},
		ignore_validate=True,
		update=True,
	)


def grant_finance_read():
	"""Finance reads the Branch Configuration so it can open a branch and press Set Cash Float; it
	writes nothing on it (the float goes through set_cash_float). A site that keeps the doctype's
	permissions as Custom DocPerm gets the row there, which add_permission does."""
	from frappe.permissions import add_permission, setup_custom_perms

	setup_custom_perms("Branch Configuration")
	for role in FINANCE_ROLES:
		if frappe.db.exists("Role", role) and not frappe.db.exists("Custom DocPerm",
				{"parent": "Branch Configuration", "role": role, "permlevel": 0, "if_owner": 0}):
			add_permission("Branch Configuration", role, 0)


def guard_journal_cancel(doc, _method=None):
	"""Journal Entry before_cancel: a deposit's own entry goes with the deposit, not on its own."""
	deposit = doc.get(JE_LINK)
	if deposit and not doc.flags.get("from_branch_cash_deposit") and frappe.db.get_value(DEPOSIT, deposit, "docstatus") == 1:
		frappe.throw(_("{0} was posted by {1}. Cancel the deposit instead.").format(doc.name, frappe.bold(deposit)))


# ── The float ──────────────────────────────────────────────────────────────────────────────────────


def branch_configuration(cost_center):
	"""The Branch Configuration a DCR Cost Center belongs to: its name, Branch and float."""
	if not cost_center:
		return None
	rows = frappe.db.sql(
		f"""SELECT bc.name, bc.branch, bc.`{FLOAT_FIELD}` AS cash_float
		FROM `tabBranch Configuration` bc
		INNER JOIN `tabBranch Configuration Cost Center` bcc
			ON bcc.parent = bc.name AND bcc.parenttype = 'Branch Configuration'
		WHERE bcc.cost_center = %s
		ORDER BY bc.modified DESC LIMIT 1""",
		cost_center,
		as_dict=True,
	)
	return rows[0] if rows else None


def is_finance(user=None) -> bool:
	roles = set(frappe.get_roles(user))
	return "System Manager" in roles or bool(roles & set(FINANCE_ROLES))


@frappe.whitelist()
def set_cash_float(branch_configuration, cash_float, reason):
	"""Finance sets a branch's fixed float. The Branch Configuration tracks changes, so the old and
	new figure and who changed it go to its Version log; the reason goes on as a comment."""
	require_enabled()
	if not is_finance():
		frappe.throw(_("Only Finance can change a branch's cash float."), frappe.PermissionError)
	if not (reason or "").strip():
		frappe.throw(_("Please give a reason for the change."))
	if flt(cash_float) < 0:
		frappe.throw(_("The cash float cannot be negative."))
	doc = frappe.get_doc("Branch Configuration", branch_configuration)
	old = flt(doc.get(FLOAT_FIELD))
	if old == flt(cash_float):
		frappe.throw(_("The cash float of {0} is already {1}.").format(doc.name, old))
	doc.set(FLOAT_FIELD, flt(cash_float))
	doc.save(ignore_permissions=True)
	doc.add_comment("Comment", _("Cash float changed from {0} to {1}: {2}").format(old, flt(cash_float), reason.strip()))
	return flt(cash_float)


# ── A day's figures ────────────────────────────────────────────────────────────────────────────────


def figures(company, cost_center, date, live=False) -> frappe._dict:
	"""The day's banking figures. A closed day shows what it was closed with -- a deposit posted the
	same day moves the cash out of the till and would otherwise wipe the day's own figures; a day not
	closed yet, or asked for `live` (Close Day closing it again), shows the live ledger."""
	date = getdate(date)
	config = branch_configuration(cost_center)
	close = frappe.db.get_value(CLOSE, {"company": company, "cost_center": cost_center, "date": date},
		["name", "status", "closing_cash", "previous_undeposited", "cash_float", "amount_to_deposit", "amount_due"],
		as_dict=True)
	if close and not live:
		closing, previous, cash_float = flt(close.closing_cash), flt(close.previous_undeposited), flt(close.cash_float)
		to_deposit, due = flt(close.amount_to_deposit), flt(close.amount_due)
		deposited = deposited_against(close.name)
	else:
		cash_float = flt(config.cash_float) if config else 0
		closing = closing_cash(company, cost_center, date)
		previous = previous_undeposited(company, cost_center, date)
		to_deposit = max(closing - cash_float, 0)
		due = max(to_deposit - previous, 0)
		deposited = deposited_against(close.name) if close else 0
	return frappe._dict(
		close=close.name if close else None,
		branch=config.branch if config else None,
		closing_cash=closing,
		previous_undeposited=previous,
		cash_float=cash_float,
		amount_to_deposit=to_deposit,
		amount_due=due,
		cash_deposited=deposited,
		difference=flt(deposited) - due,
		status=close.status if close else None,
	)


def closing_cash(company, cost_center, date):
	"""The DCR's Closing Cash Balance for one day: the branch's cash ledger as of that day, less the
	UnApproved petty cash still pending -- the same figure DCR Report shows."""
	from steelforce_custom.steelforce_custom.report.sf_dcr_report.sf_dcr_report import get_gl_cash_balance, get_petty_cash_payments

	date = getdate(date)
	return get_gl_cash_balance(date, company, cost_center) - get_petty_cash_payments(
		None, date, company, cost_center, docstatus=0)


def banked_between(company, cost_center, from_date, to_date) -> float:
	"""Cash a branch took to the bank in a period: what its deposits' Journal Entries credited to the
	branch's cash accounts. DCR Report counts those credits under Payments-Petty Cash, so this is
	also what DCR Report with Deposits moves out of that line."""
	from steelforce_custom.steelforce_custom.report.sf_dcr_report.sf_dcr_report import get_branch_petty_cash_accounts

	accounts = get_branch_petty_cash_accounts(company, cost_center)
	if not accounts:
		return 0
	return flt(frappe.db.sql(
		f"""SELECT SUM(jea.credit) FROM `tabJournal Entry Account` jea
		INNER JOIN `tabJournal Entry` je ON je.name = jea.parent
		WHERE je.docstatus = 1 AND je.company = %s AND IFNULL(je.`{JE_LINK}`, '') != ''
			AND je.posting_date BETWEEN %s AND %s AND jea.account IN %s AND jea.credit > 0""",
		(company, getdate(from_date), getdate(to_date), tuple(accounts)))[0][0])


def deposited_detail(company, cost_center, from_date, to_date) -> list:
	"""The deposits behind Deposited to Bank / Cash Deposited: one line per DCR day each covers."""
	return frappe.db.sql(
		f"""SELECT d.name, d.posting_date, d.slip_no, r.date AS dcr_date, r.amount, d.journal_entry
		FROM `tab{DEPOSIT}` d INNER JOIN `tabBranch Cash Deposit Date` r ON r.parent = d.name
		WHERE d.docstatus = 1 AND d.company = %s AND d.cost_center = %s
			AND (d.posting_date BETWEEN %s AND %s OR r.date BETWEEN %s AND %s)
		ORDER BY d.posting_date, d.name, r.idx""",
		(company, cost_center, getdate(from_date), getdate(to_date), getdate(from_date), getdate(to_date)),
		as_dict=True)


def previous_undeposited(company, cost_center, date) -> float:
	"""What the closed days before this one still owe the bank."""
	rows = frappe.get_all(CLOSE, filters={"company": company, "cost_center": cost_center, "date": ["<", getdate(date)],
		"status": ["not in", SETTLED]}, fields=["amount_due", "cash_deposited"])
	return sum(max(flt(r.amount_due) - flt(r.cash_deposited), 0) for r in rows)


def deposited_against(close_name, exclude=None) -> float:
	"""Cash banked against one closed day by the submitted deposits (all but `exclude`)."""
	conditions = {"dcr_cash_close": close_name, "docstatus": 1}
	if exclude:
		conditions["parent"] = ["!=", exclude]
	return sum(flt(a) for a in frappe.get_all("Branch Cash Deposit Date", filters=conditions, pluck="amount"))


def due_by(date):
	"""The moment a day's cash is late: DUE_HOUR on the next morning."""
	return get_datetime(f"{add_days(getdate(date), 1)} {DUE_HOUR:02d}:00:00")


def status_of(close) -> str:
	"""Deposited / Short / Excess on what was banked; Bank Confirmed once every deposit has cleared;
	Pending until the next morning, Overdue after it while nothing is banked."""
	precision = 2
	to_deposit = flt(close.amount_due, precision)
	deposited = flt(close.cash_deposited, precision)
	deposits = frappe.get_all("Branch Cash Deposit Date", filters={"dcr_cash_close": close.name, "docstatus": 1},
		pluck="parent")
	if deposited > to_deposit:
		return "Excess"
	if (deposited and deposited == to_deposit) or to_deposit <= 0:
		journals = frappe.get_all(DEPOSIT, filters={"name": ["in", deposits or [""]]}, pluck="journal_entry")
		if journals and all(frappe.db.get_value("Journal Entry", je, "clearance_date") for je in journals if je):
			return "Bank Confirmed"
		return "Deposited"
	if deposited:
		return "Short"
	return "Overdue" if now_datetime() > due_by(close.date) else "Pending"


def refresh(close_name):
	"""Recount what a closed day has banked and set its difference and status."""
	close = frappe.get_doc(CLOSE, close_name)
	close.cash_deposited = deposited_against(close.name)
	close.difference = flt(close.cash_deposited) - flt(close.amount_due)
	reasons = frappe.get_all("Branch Cash Deposit Date", filters={"dcr_cash_close": close.name, "docstatus": 1,
		"reason": ["is", "set"]}, pluck="reason")
	close.difference_reason = "\n".join(reasons) or None
	close.status = status_of(close)
	close.days_overdue = max((getdate(nowdate()) - getdate(close.date)).days - 1, 0) if close.status == "Overdue" else 0
	close.flags.ignore_permissions = True
	close.save()
	return close


# ── Close Day ──────────────────────────────────────────────────────────────────────────────────────


@frappe.whitelist()
def close_day(company, cost_center, date):
	"""Close a branch's day on the DCR: keep its figures in a DCR Cash Close and tell the branch
	what to bank. A day already banked is not closed again; one still unbanked takes the new
	figures (an entry posted late on the day)."""
	require_enabled()
	from steelforce_custom.steelforce_custom.report.sf_dcr_report.sf_dcr_report import enforce_user_cost_center

	cost_center = enforce_user_cost_center(cost_center)
	if not (company and cost_center and date):
		frappe.throw(_("Close Day needs a Company, a branch (Cost Center) and one date."))
	frappe.has_permission("Cost Center", "read", cost_center, throw=True)
	if getdate(date) > getdate(nowdate()):
		frappe.throw(_("A day that has not come yet cannot be closed."))

	f = figures(company, cost_center, date, live=True)
	if f.close:
		close = frappe.get_doc(CLOSE, f.close)
		if deposited_against(close.name):
			frappe.throw(_("{0} is already being banked; its figures stay as they were closed.").format(
				frappe.bold(close.name)))
	else:
		close = frappe.new_doc(CLOSE)
		close.update({"company": company, "cost_center": cost_center, "date": getdate(date)})
	close.update({
		"branch": f.branch,
		"closing_cash": f.closing_cash,
		"previous_undeposited": f.previous_undeposited,
		"cash_float": f.cash_float,
		"amount_to_deposit": f.amount_to_deposit,
		"amount_due": f.amount_due,
		"deposit_due_by": due_by(date),
	})
	close.flags.ignore_permissions = True
	close.save()
	close = refresh(close.name)
	if flt(close.amount_due) > 0:
		_notify(branch_users(cost_center), _("{0}: DCR of {1} closed. Bank {2} by {3}.").format(
			cost_center, frappe.format_value(close.date, "Date"), _money(close.amount_due, company),
			frappe.format_value(close.deposit_due_by, "Datetime")), close)
	return close.as_dict()


@frappe.whitelist()
def outstanding_days(company, cost_center):
	"""The closed days of a branch that still owe the bank, oldest first, for a new deposit."""
	rows = frappe.get_all(CLOSE, filters={"company": company, "cost_center": cost_center,
		"status": ["not in", SETTLED]}, fields=["name", "date", "amount_due", "cash_deposited"],
		order_by="date asc")
	return [dict(dcr_cash_close=r.name, date=r.date,
		amount_due=max(flt(r.amount_due) - flt(r.cash_deposited), 0)) for r in rows
		if flt(r.amount_due) - flt(r.cash_deposited) > 0]


@frappe.whitelist()
def branch_cash_account(company, cost_center):
	"""The branch's Cash in Hand account: its cash Mode of Payment's default account."""
	from steelforce_custom.steelforce_custom.report.sf_dcr_report.sf_dcr_report import get_branch_petty_cash_accounts

	accounts = get_branch_petty_cash_accounts(company, cost_center)
	return accounts[0] if accounts else None


# ── Reminders ──────────────────────────────────────────────────────────────────────────────────────


def morning_run():
	"""08:00 daily: refresh every day still owed or not yet bank-confirmed, remind the branch of what
	it has not banked, and alert Accounts of each late one -- every day until it is banked."""
	if not is_enabled():
		return
	for name in frappe.get_all(CLOSE, filters={"status": ["!=", "Bank Confirmed"]}, pluck="name"):
		try:
			close = refresh(name)
			if close.status in SETTLED:
				continue
			owed = max(flt(close.amount_due) - flt(close.cash_deposited), 0)
			if not owed:
				continue
			message = _("{0}: {1} of the DCR of {2} is not banked yet.").format(
				close.cost_center, _money(owed, close.company), frappe.format_value(close.date, "Date"))
			_notify(branch_users(close.cost_center), message, close)
			if close.status == "Overdue":
				_notify(role_users(ACCOUNTS_ROLES), message + " " + _("Overdue by {0} day(s).").format(
					max(cint(close.days_overdue), 1)), close)
			frappe.db.set_value(CLOSE, close.name, "last_reminder_on", nowdate(), update_modified=False)
			frappe.db.commit()
		except Exception:
			frappe.db.rollback()
			frappe.log_error(frappe.get_traceback(), f"sf_trading: cash deposit reminder failed for {name}")


def branch_users(cost_center) -> list:
	config = branch_configuration(cost_center)
	if not config:
		return []
	return frappe.get_all("Branch Configuration User", filters={"parent": config.name,
		"parenttype": "Branch Configuration"}, pluck="user")


def role_users(roles) -> list:
	return frappe.get_all("Has Role", filters={"role": ["in", list(roles)], "parenttype": "User",
		"parent": ["not in", ("Administrator", "Guest")]}, pluck="parent", distinct=True)


def _notify(users, subject, close):
	users = [u for u in set(users or []) if u and frappe.db.get_value("User", u, "enabled")]
	if not users:
		return
	enqueue_create_notification(users, {
		"type": "Alert",
		"subject": subject,
		"document_type": CLOSE,
		"document_name": close.name,
		"from_user": "Administrator",
	})


def _money(amount, company):
	return frappe.format_value(flt(amount), {"fieldtype": "Currency"},
		currency=frappe.get_cached_value("Company", company, "default_currency"))
