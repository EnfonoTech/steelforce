# steelforce_custom/backoffice/setup.py
"""after_migrate for the features copied from sf_trading: what sf_trading ships as fixtures (roles), the settings this
site starts with, the custom fields and workspace links of the features registered in hooks.py.

`after_migrate` runs first of the copied features' after_migrate hooks, `finish` last.
"""

import frappe

from steelforce_custom.backoffice import (
	payment_entry_journal,
	payment_entry_reference_date,
	payment_unreconciliation,
	stock_entry_expense,
)
from steelforce_custom.backoffice.api import impersonation_log

SETTINGS = "Back Office Settings"

# the roles sf_trading ships as fixtures, for the features registered here
ROLES = (
	"Ticket Manager",  # support tickets
	"Announcement Manager",  # Updates Hub
	"Expiry Manager",  # Updates Hub: who sees which expiry dates
)

# Back Office Settings this site starts with (written once, only for a switch nobody has set yet). Agreed with the user on
# 21 Nov 2026: a rule that would refuse work the site does today starts OFF and is switched on when staff are ready.
START_WITH = {
	"number_new_accounts": 0,  # this site numbers new accounts with its own server script "Account Number Auto"
	"require_voucher_on_payment_entry": 0,  # 58 of 303 payments in 6 months named no invoice
	"require_po_stock_count": 0,
	"po_finance_approval": 0,  # needs permission_manager
	"master_approval_customer": 0,  # new POS customers would wait for an approval (needs permission_manager)
	"master_approval_b2b": 0,
	"master_approval_supplier": 0,
	"master_approval_item": 0,
	"master_approval_strict": 0,
	"change_approval_customer": 0,
	"change_approval_supplier": 0,
	"change_approval_item": 0,
	"change_approval_account": 0,
	"require_branch_on_selling_documents": 0,  # Sales Order / Quotation features are not taken
	"fast_financial_statements": 0,  # not taken: it patches ERPNext inside the shared server process
	"enable_branch_cash_banking": 0,
	"pdc_cheques_stay_in_draft": 0,
}

# copied reports that cannot run here yet, kept disabled so nobody opens an error (frappe keeps a site's own
# Report.disabled through every re-sync, so it is set here and not in the report's JSON):
# - built on the sales fields sf_trading adds to every Sales Invoice (Payment Mode, Sales Person, Delivery Person),
#   which this site's POS invoices do not have
# - waiting for their feature's own fields (a later batch)
REPORTS_WAITING = (
	"Branch Bonus Eligibility", "Branch Bonus Eligibility Detail", "Branch Sales Target vs Actual", "Sales Person Target vs Actual",
	"Sales Target Monthly Trend", "Sales Target Scorecard", "Branch-wise Credit Outstanding", "Credit Sales Attachment",
	"Customer Acquisition and Loyalty Detail", "Delivery Person Payment Pending", "Item-wise Cash Flow", "Item-wise In and Out",
	"Item-wise In and Out Detail", "Mode of Payment Invoice Wise", "SF DCR Report", "SF DCR Report with Deposits", "SF DCR Detail",
	"Duplicate Customers",
)
# reports switched back on once, when their feature arrived (an admin may disable them again afterwards)
REPORTS_READY = ("Items Due for Reorder", "PO Stock Count Variance", "Import Purchases Without LCV", "Assets Pending Depreciation",
	"Items Without Price List")
READY_KEY = "steelforce_custom_reports_ready"

# the sf workspaces this site shows go after the site's own, so the desk still opens on its home page
OUR_WORKSPACES = ("Supplier Payments", "Tickets", "Updates Hub")


def after_migrate():
	ensure_roles()
	seed_settings()
	# Stock Entry: Expense Account (All Items), shown on a Material Issue only
	stock_entry_expense.ensure_custom_fields()
	# Payment Entry Reference: the referenced document's date
	payment_entry_reference_date.ensure_custom_fields()
	# Payment Entry: the Get Outstanding Journal Entries button
	payment_entry_journal.ensure_custom_fields()
	# Activity Log: the reason given for an impersonation
	impersonation_log.ensure_custom_fields()
	# Payment Unreconciliation beside Payment Reconciliation on Receivables / Payables
	payment_unreconciliation.ensure_workspace_links()


def run_after_migrate():
	"""after_migrate: every step in hooks.py `sfc_after_migrate_steps`, each on its own.

	A step that fails is rolled back and tried once more after the cache is cleared: on a first deploy a custom field
	can meet a column created moments earlier in the same migrate ("Duplicate column name"), and the second try finds
	it in place. A step that still fails is logged and reported once all the others have run, so one bad step no
	longer leaves workspaces, seeds and reports undone; the migrate still ends with the error."""
	failed = []
	for step in frappe.get_hooks("sfc_after_migrate_steps", app_name="steelforce_custom"):
		for attempt in (1, 2):
			try:
				frappe.get_attr(step)()
				frappe.db.commit()
				break
			except Exception:
				frappe.db.rollback()
				frappe.clear_cache()
				if attempt == 2:
					failed.append(step)
					frappe.log_error(title="steelforce_custom setup step failed: " + step, message=frappe.get_traceback())
					print("steelforce_custom: setup step failed:", step, "-", frappe.get_traceback().strip().splitlines()[-1])
	if failed:
		raise Exception("steelforce_custom: {0} setup step(s) failed (see Error Log): {1}".format(len(failed), ", ".join(failed)))


def finish():
	sidebar_last()
	ensure_approval_shortcut()
	disable_waiting_reports()


def disable_waiting_reports():
	for name in REPORTS_WAITING:
		if frappe.db.get_value("Report", name, "disabled") == 0:
			frappe.db.set_value("Report", name, "disabled", 1, update_modified=False)
	done = set(frappe.parse_json(frappe.db.get_global(READY_KEY) or "[]"))
	for name in REPORTS_READY:
		if name in done or not frappe.db.exists("Report", name):
			continue
		frappe.db.set_value("Report", name, "disabled", 0, update_modified=False)
		done.add(name)
	frappe.db.set_global(READY_KEY, frappe.as_json(sorted(done)))


def ensure_roles():
	for role in ROLES:
		if not frappe.db.exists("Role", role):
			frappe.get_doc({"doctype": "Role", "role_name": role, "desk_access": 1}).insert(ignore_permissions=True)


def seed_settings():
	"""Every Check of Back Office Settings that was never stored gets a stored value: START_WITH's, else the field's
	default. The stored value is what the code reads, so the settings form and the behaviour always agree."""
	if not frappe.db.exists("DocType", SETTINGS):
		return
	stored = set(frappe.db.sql_list("SELECT field FROM `tabSingles` WHERE doctype = %s", SETTINGS))
	for df in frappe.get_meta(SETTINGS).get("fields", {"fieldtype": "Check"}):
		if df.fieldname in stored:
			continue
		value = START_WITH.get(df.fieldname, 1 if str(df.default or "0") == "1" else 0)
		frappe.db.set_single_value(SETTINGS, df.fieldname, value)


def sidebar_last():
	ours = frappe.get_all(
		"Workspace",
		filters={"name": ["in", list(OUR_WORKSPACES)], "public": 1},
		fields=["name", "sequence_id"],
		order_by="name asc",
	)
	if not ours:
		return
	names = [w.name for w in ours]
	top = frappe.db.sql(
		"SELECT MAX(sequence_id) FROM `tabWorkspace` WHERE public = 1 AND name NOT IN %(names)s", {"names": names}
	)[0][0] or 0
	for position, workspace in enumerate(ours, 1):
		if (workspace.sequence_id or 0) <= top:
			frappe.db.set_value("Workspace", workspace.name, "sequence_id", top + position, update_modified=False)


APPROVAL_SHORTCUT = "Work Flow Approval"
APPROVAL_HOST = "Accounting"


def ensure_approval_shortcut():
	"""The Work Flow Approval report on the Accounting workspace, where the pending-count badge
	(public/js/workflow_approval_shortcut.js) is drawn. Re-added on every migrate: erpnext re-syncs its own workspace."""
	import json

	if not frappe.db.exists("Workspace", APPROVAL_HOST) or not frappe.db.exists("Report", APPROVAL_SHORTCUT):
		return
	ws = frappe.get_doc("Workspace", APPROVAL_HOST)
	changed = False
	if not any(s.link_to == APPROVAL_SHORTCUT for s in ws.shortcuts):
		ws.append("shortcuts", {"label": APPROVAL_SHORTCUT, "type": "Report", "link_to": APPROVAL_SHORTCUT,
			"report_ref_doctype": "Journal Entry"})
		changed = True
	blocks = json.loads(ws.content or "[]")
	if not any(b.get("type") == "shortcut" and (b.get("data") or {}).get("shortcut_name") == APPROVAL_SHORTCUT for b in blocks):
		last = max((i for i, b in enumerate(blocks) if b.get("type") == "shortcut"), default=-1)
		blocks.insert(last + 1, {"id": frappe.generate_hash(length=10), "type": "shortcut",
			"data": {"shortcut_name": APPROVAL_SHORTCUT, "col": 3}})
		ws.content = json.dumps(blocks)
		changed = True
	if changed:
		ws.save(ignore_permissions=True)
