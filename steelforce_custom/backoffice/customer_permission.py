import frappe
from frappe import _
from frappe.utils import cstr, flt, fmt_money

from steelforce_custom.backoffice.party_completeness import only_status_fields_changed


def permission_query_conditions_for_customer(user):
	"""
	Additional SQL WHERE condition for Customer list/link queries.

	- No Company User Permission: show all customers (no restriction)
	- Has Company User Permission: ERPNext standard permissions filter by company;
	  additionally hide customers with no custom_company set, and restrict
	  credit customers to branches the user has access to.
	"""
	if not user:
		user = frappe.session.user

	companies = frappe.get_all(
		"User Permission",
		filters={"user": user, "allow": "Company"},
		pluck="for_value",
	)
	if not companies:
		return ""

	# Hide customers with no company set
	conditions = [
		"`tabCustomer`.custom_company IS NOT NULL",
		"`tabCustomer`.custom_company != ''",
	]

	# Restrict credit customers to branches the user has access to
	branches = frappe.get_all(
		"User Permission",
		filters={"user": user, "allow": "Branch"},
		pluck="for_value",
	)
	if branches:
		branch_list = ", ".join([frappe.db.escape(b) for b in branches])
		conditions.append("""(
			`tabCustomer`.name NOT IN (
				SELECT parent FROM `tabCustomer Credit Limit` WHERE credit_limit > 0
			)
			OR `tabCustomer`.name IN (
				SELECT parent FROM `tabCustomer Branch Access` WHERE branch IN ({0})
			)
		)""".format(branch_list))

	return " AND ".join(conditions)


def validate_credit_branch_access(doc, _method=None):
	"""Require at least one branch access row when a credit limit is set.

	Skipped outright whenever the customer is being frozen or disabled -- see
	party_completeness.only_status_fields_changed.
	"""
	if only_status_fields_changed(doc):
		return

	has_credit = any(flt(row.get("credit_limit")) > 0 for row in (doc.credit_limits or []))
	if has_credit and not doc.get("custom_branch_access"):
		frappe.throw(
			_("At least one Branch must be added in Branch Access when a Credit Limit is set."),
			title=_("Branch Access Required"),
		)


def _sum_positive_branch_credit_limits(doc) -> float:
	"""Sum of every Branch Access row that carries its OWN sub-limit. A 0/blank row opts that
	branch out of a sub-cap (it can then draw on the full company-wide limit), so it contributes
	nothing here -- only branches the client deliberately capped count toward the allocated total."""
	return sum(
		flt(row.get("credit_limit")) for row in (doc.custom_branch_access or []) if flt(row.get("credit_limit")) > 0
	)


def _sum_company_credit_limits(doc) -> float:
	return sum(flt(row.get("credit_limit")) for row in (doc.credit_limits or []))


def validate_branch_credit_limit_allocation(doc, _method=None):
	"""Customer validate: the branches that DO carry their own sub-limit may not collectively
	promise more credit than the customer's own company-wide Credit Limit allows (GS Issue 19 --
	the "5,000 at one branch + 5,000 at another, missed" case). Branches left at 0 are not part of
	this sum (see _sum_positive_branch_credit_limits) -- they stay uncapped individually and are
	still bounded only by the company-wide check steelforce_custom.backoffice.credit_limit already runs.

	This is a setup-time sanity check only. The actual point-of-sale enforcement -- refusing a
	Sales Order/Invoice that would push one branch's own live exposure past its sub-limit -- is
	steelforce_custom.backoffice.credit_limit.check_branch_credit_limit, called from both override classes'
	check_credit_limit(). Skipped outright whenever the customer is being frozen or disabled --
	see party_completeness.only_status_fields_changed.
	"""
	if only_status_fields_changed(doc):
		return

	allocated = _sum_positive_branch_credit_limits(doc)
	if allocated <= 0:
		return

	total = _sum_company_credit_limits(doc)
	if allocated > total:
		frappe.throw(
			_("Branch Credit Limits add up to %s, more than this customer's own company-wide Credit "
				"Limit of %s. Lower a branch's Credit Limit, or raise the Credit Limit above.")
			% (fmt_money(allocated), fmt_money(total)),
			title=_("Branch Credit Limits Exceed Total"),
		)


@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def customer_query_credit_branch(doctype, txt, searchfield, start, page_len, filters, as_dict=False):
	"""Custom search query for the customer link on Sales Invoice.

	Returns credit customers (credit_limit > 0), narrowed to the invoice's own branch once one is
	chosen. Before that -- a fresh Sales Invoice starts with Branch blank -- this used to return
	nothing at all for every credit customer, with no hint why (confirmed live: an existing,
	fully-branch-accessed customer produced an empty dropdown, "Filters applied for Company = ..."
	and no rows, on a brand new invoice). Branch-scoped enforcement still runs at submit time
	regardless (steelforce_custom.backoffice.credit_limit.check_branch_credit_limit); this is only the search box,
	and an empty Branch here should widen the search, not zero it out.
	"""
	branch = (filters or {}).get("branch") or ""
	company = (filters or {}).get("company") or ""

	if branch:
		branch_cond = "AND `tabCustomer`.name IN (SELECT parent FROM `tabCustomer Branch Access` WHERE branch = %(branch)s)"
	else:
		branch_cond = ""

	if company:
		company_cond = "AND `tabCustomer`.custom_company = %(company)s"
	else:
		company_cond = ""

	return frappe.db.sql(
		"""
		SELECT `tabCustomer`.name, `tabCustomer`.customer_name
		FROM `tabCustomer`
		WHERE EXISTS (
			SELECT 1 FROM `tabCustomer Credit Limit`
			WHERE parent = `tabCustomer`.name AND credit_limit > 0
		)
		AND `tabCustomer`.custom_company IS NOT NULL
		AND `tabCustomer`.custom_company != ''
		AND (`tabCustomer`.{searchfield} LIKE %(txt)s OR `tabCustomer`.customer_name LIKE %(txt)s)
		{branch_cond}
		{company_cond}
		ORDER BY `tabCustomer`.name
		LIMIT {start}, {page_len}
		""".format(
			searchfield=searchfield,
			branch_cond=branch_cond,
			company_cond=company_cond,
			start=int(start),
			page_len=int(page_len),
		),
		{"txt": f"%{txt}%", "branch": branch, "company": company},
		as_dict=as_dict,
	)


def credit_limit_newly_set(doc) -> bool:
	"""This save gives the customer a credit limit above zero it did not have in the database: a new
	row, or a row that was 0 and is now above it. A customer saved again with its limit untouched is not."""
	rows = [row for row in (doc.credit_limits or []) if flt(row.get("credit_limit")) > 0]
	if not rows:
		return False
	if doc.is_new():
		return True

	old_rows = frappe.get_all(
		"Customer Credit Limit",
		filters={"parent": doc.name, "parenttype": "Customer"},
		fields=["name", "credit_limit"],
	)
	old_credit_map = {r.name: flt(r.credit_limit) for r in old_rows}
	# a new child row (no name yet) or one that was 0 before
	return any(not row.get("name") or old_credit_map.get(row.get("name"), 0) <= 0 for row in rows)


#: the Customer Group a customer lands in when it is given a credit limit
CREDIT_CUSTOMER_GROUP = "Credit Customer"


def set_credit_customer_group(doc, _method=None):
	"""Customer validate: a customer given a credit limit goes into the Credit Customer group, whatever group
	it was in (client, 2026-11-16). Only at the moment the limit is first given -- taking the limit away
	leaves the group alone, and a later save of a customer that already has one does not move it again.
	Skipped for a save that only freezes or disables.

	The group is set after core's own validate has compared it with the saved one, so the flag core uses
	to carry the new group to the customer's invoices and orders is raised here by hand.
	"""
	if only_status_fields_changed(doc) or doc.get("customer_group") == CREDIT_CUSTOMER_GROUP:
		return
	if not credit_limit_newly_set(doc):
		return
	if frappe.db.get_value("Customer Group", CREDIT_CUSTOMER_GROUP, "is_group") != 0:
		return  # the group is missing, or became a folder: leave the customer where it is

	was = doc.get("customer_group")
	doc.customer_group = CREDIT_CUSTOMER_GROUP
	if not doc.is_new():
		frappe.flags.customer_group_changed = True
	if was:
		message = _("Customer Group changed from %s to %s, because the customer has a credit limit.") % (
			was, CREDIT_CUSTOMER_GROUP)
	else:
		message = _("Customer Group set to %s, because the customer has a credit limit.") % CREDIT_CUSTOMER_GROUP
	frappe.msgprint(message, alert=True)


#: the Payment Terms Template of a customer who pays on the spot
CASH_TERMS = "CASH"


def is_cash_terms(value) -> bool:
	return cstr(value).strip().lower() == CASH_TERMS.lower()


def drop_credit_for_cash_terms(doc) -> bool:
	"""A customer whose Payment Terms are changed to CASH loses its credit set-up in the same save (client, 2026-11-22: a
	cash customer must not keep a credit limit, for better control). The Credit Limits rows go, and with them the Branch
	Access rows: they exist only to scope that credit, and their sub-limits would otherwise exceed a company limit of
	nothing (`validate_branch_credit_limit_allocation`). The customer is then no longer a credit customer, so none of the
	credit customer's requirements (the supporting document, the approval route) is asked of it.

	Only the moment the terms BECOME CASH counts: a customer already on CASH that is given a limit later is the credit
	team's own choice and is left as saved. The Customer Group is left alone, as when a limit is taken away by hand
	(`set_credit_customer_group`). A new customer, a patch, a migrate, an install and an import are not touched.
	Returns True when it removed something."""
	if doc.doctype != "Customer" or doc.is_new() or not is_cash_terms(doc.get("payment_terms")):
		return False
	flags = frappe.flags
	if flags.in_patch or flags.in_install or flags.in_migrate or flags.in_import:
		return False
	before = doc.get_doc_before_save()
	if before is None or is_cash_terms(before.get("payment_terms")):
		return False
	if not (doc.get("credit_limits") or doc.get("custom_branch_access")):
		return False
	doc.set("credit_limits", [])
	doc.set("custom_branch_access", [])
	# master_change adds the Credit Limits table to a request, and `notify_credit_dropped` tells the person once the save is made
	doc.flags.cash_dropped_credit = True
	return True


def drop_credit_on_cash_terms(doc, _method=None):
	"""Customer before_validate, ahead of the approval hold and the change request (hooks.py): what the person edited is
	then judged on a customer that has already lost its credit, and a request carries the removal."""
	drop_credit_for_cash_terms(doc)


def notify_credit_dropped(doc, _method=None):
	"""Customer on_update: once the save is really made (not refused into a change request), say what CASH terms took away."""
	if doc.flags.get("cash_dropped_credit"):
		doc.flags.cash_dropped_credit = False
		frappe.msgprint(_("Payment Terms are CASH, so this customer's Credit Limit and Branch Access were removed."),
			alert=True)


def auto_add_branch_on_credit_limit(doc, method):
	"""
	Customer before_save: auto-add the current user's branches to
	custom_branch_access ONLY when a credit limit row is newly set (new row
	or value changed from 0 → >0). Manual edits to custom_branch_access on
	subsequent saves are preserved.
	"""
	if not credit_limit_newly_set(doc):
		return

	user = frappe.session.user
	branches = frappe.get_all(
		"User Permission",
		filters={"user": user, "allow": "Branch"},
		pluck="for_value",
	)

	if not branches:
		return

	existing = {row.branch for row in (doc.custom_branch_access or [])}
	for branch in branches:
		if branch not in existing:
			doc.append("custom_branch_access", {"branch": branch})
			existing.add(branch)
