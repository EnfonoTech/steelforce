# apps/steelforce_custom/steelforce_custom/company.py
"""Which company a user works in, and the per-company limits kept on the Company form.

The site carries more than one trading company (Bahrain, BHD; Oman, OMR; more to come), so
nothing here may assume the site's default company is the user's, and no limit may be a
literal in one currency.

User's company (get_user_company), in this order:
  1. the user's default Company (frappe.defaults.get_user_default, which honours a Company
     User Permission with Is Default ticked);
  2. else the only company the user is permitted;
  3. else, ONLY for a user with no Company restriction at all, the site's default company --
     they may post anywhere, so the old behaviour is kept for them;
  4. else None: a restricted user never falls back to a company they cannot access.

Limits (company_limit): read from a field on the Company; a company that has never had the
field filled (or has it blank) gets the default the code used before the field existed, so
Bahrain behaves exactly as it did.
"""

import frappe
from frappe import _
from frappe.utils import flt

#: Payment Advice: above this an advice needs GM / Finance sign-off (company currency)
PAYMENT_ADVICE_LIMIT_FIELD = "custom_payment_advice_finance_limit"
PAYMENT_ADVICE_LIMIT_DEFAULT = 500.0
#: Stock Reconciliation: up to this net difference either way the Inventory Head alone approves
SR_SMALL_LIMIT_FIELD = "custom_stock_reconciliation_small_limit"
SR_SMALL_LIMIT_DEFAULT = 100.0
#: Landed Cost Voucher: the group account whose ledgers a landed cost may be charged to
LANDED_COST_GROUP_FIELD = "custom_landed_cost_expense_group"


def get_user_company(user=None, throw=False):
	"""The company the user works in (see the module docstring for the order)."""
	user = user or frappe.session.user
	if user == frappe.session.user:
		company = frappe.defaults.get_user_default("Company")
		if company:
			return company

	permitted = sorted(set(frappe.get_all(
		"User Permission", filters={"user": user, "allow": "Company"}, pluck="for_value")))
	if len(permitted) == 1:
		return permitted[0]
	if not permitted:
		company = frappe.defaults.get_global_default("company")
		if company:
			return company

	if throw:
		frappe.throw(
			_("No default company is set for user %s. Ask your administrator to set a Company "
			  "user permission with Is Default ticked.") % frappe.bold(user),
			title=_("Company not set"),
		)
	return None


def company_limit(company, fieldname, default):
	"""A per-company limit from the Company form; the old fixed figure when it is not set.

	Zero counts as not set (a Currency field reads 0 when blank), matching the `or` in
	company_limit_expr, so Python and the workflow condition always agree."""
	if not company or not frappe.get_meta("Company").has_field(fieldname):
		return flt(default)
	return flt(frappe.get_cached_value("Company", company, fieldname)) or flt(default)


def company_limit_expr(fieldname, default):
	"""The same limit as a PM Workflow condition expression.

	PM Workflow runs conditions through frappe.safe_eval with `doc` and frappe.db.get_value
	only (permission_manager.workflow.get_workflow_safe_globals), so the lookup is written out.
	`or <default>` keeps a company whose field was never filled on the old figure, the same
	rule company_limit applies in Python.
	"""
	return "(frappe.db.get_value('Company', doc.company, '%s') or %g)" % (fieldname, flt(default))


#: the Company fields the limits above live in (created by the patch
#: company_limits_and_landed_cost_group, exported with the app's Custom Field fixtures)
COMPANY_FIELDS = {
	"Company": [
		{
			"fieldname": PAYMENT_ADVICE_LIMIT_FIELD, "label": "Payment Advice Finance Limit",
			"fieldtype": "Currency", "options": "default_currency", "insert_after": "custom_max_payment_write_off",
			"default": "500", "non_negative": 1,
			"description": "A Payment Advice worth more than this (company currency) needs GM / Finance "
				"Manager approval before the Senior Accountant's. Blank or 0 means 500.",
		},
		{
			"fieldname": SR_SMALL_LIMIT_FIELD, "label": "Stock Reconciliation Small Limit",
			"fieldtype": "Currency", "options": "default_currency", "insert_after": PAYMENT_ADVICE_LIMIT_FIELD,
			"default": "100", "non_negative": 1,
			"description": "A stock count whose net difference is within this either way (company currency) "
				"is approved by the Inventory Head alone; above it the Operations Head approves too. "
				"Blank or 0 means 100.",
		},
		{
			"fieldname": LANDED_COST_GROUP_FIELD, "label": "Landed Cost Expense Group",
			"fieldtype": "Link", "options": "Account", "insert_after": SR_SMALL_LIMIT_FIELD,
			"description": "Landed Cost Voucher charges may only go to ledgers under this group account. "
				"Blank: any ledger of the company.",
		},
	]
}


def company_country(company=None):
	"""The country of the company (else the user's own company), else the site's: what a new
	address or party defaults to. Was hard-coded "Bahrain" in the quick edits (2026-11-26)."""
	company = company or get_user_company()
	return (company and frappe.get_cached_value("Company", company, "country")) 		or frappe.db.get_single_value("System Settings", "country")


def company_territory(company=None):
	"""A territory named after the company's country, when one exists (Bahrain, Oman, ...)."""
	country = company_country(company)
	return country if country and frappe.db.exists("Territory", country) else None
