# apps/steelforce_custom/steelforce_custom/customer_company.py
"""A customer belongs to one company: Customer > Company (custom_company).

Everything else already reads it -- the invoice's customer picker offers only the invoice company's
customers, a Company-restricted user does not see a customer with no company at all
(customer_permission.py), and the receivable ledger is made in each company the customer has a
credit limit for (party_accounts.py). What was missing, with a second company on the site (Oman,
2026-11-26):

  * the company was filled in only by the form, and only for a System Manager or when the customer
    was raised from another document -- anyone else saved a customer with no company, which then
    disappeared from their own invoices (UAT: 78 such customers);
  * a credit limit could be given for another company, which made a receivable ledger there for a
    customer that company's invoices can never pick.

The customer's branches, price list and sales team are held to the same company by
company_scope.validate_company_links (custom_company stands in for the company there).
"""

import frappe
from frappe import _
from frappe.utils import flt


def set_default_company(doc, method=None):
	"""before_insert: a new customer belongs to the company of the user raising it
	(steelforce_custom.backoffice.company.get_user_company: their default, else their only permitted company), and
	sits in that company's territory when one is named after its country -- the Selling Settings
	default territory is Bahrain's, for every company."""
	if frappe.flags.in_import or frappe.flags.in_patch:
		return
	from steelforce_custom.backoffice.company import company_territory, get_user_company

	if not doc.get("custom_company"):
		doc.custom_company = get_user_company(throw=True)
	territory = company_territory(doc.custom_company)
	site_default = frappe.db.get_single_value("Selling Settings", "territory")
	if territory and doc.get("territory") in (None, "", "All Territories", site_default):
		doc.territory = territory


def validate_credit_limit_company(doc, method=None):
	"""validate: a credit limit is the customer's own company's. A row with no company takes it."""
	company = doc.get("custom_company")
	if not company:
		return
	wrong = []
	for row in doc.get("credit_limits") or []:
		if not row.get("company"):
			row.company = company
		elif row.company != company and flt(row.get("credit_limit")) > 0:
			wrong.append("%s %s: %s" % (_("Row"), row.idx, row.company))
	if wrong:
		frappe.throw(
			(_("This customer belongs to %s, so its credit limit must be for that company too:")
			 % frappe.bold(company)) + "<br>" + "<br>".join(wrong),
			title=_("Credit limit for another company"),
		)
