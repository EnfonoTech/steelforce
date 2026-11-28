# apps/steelforce_custom/steelforce_custom/sales_tax_template.py
"""A selling document never keeps another company's Sales Taxes and Charges Template.

Its rows carry that company's VAT accounts, and ERPNext refuses the save ("Account ... does not
belong to company"), so the user is stuck with a template they did not pick: it arrives through a Tax
Rule or a party default set up for one company, or a document copied from another company's. Seen
with a second company on the site (Oman, 2026-11-26). The template is replaced by the document
company's default one (and its rows); with no default, the taxes are cleared for the user to pick.
The purchase side does the same in purchase_tax_template.py.
"""

import frappe

TEMPLATE = "Sales Taxes and Charges Template"


def replace_other_company_template(doc, method=None):
	"""before_validate on the selling documents."""
	current, company = doc.get("taxes_and_charges"), doc.get("company")
	if not (current and company):
		return
	owner = frappe.db.get_value(TEMPLATE, current, "company")
	if not owner or owner == company:
		return
	default = frappe.db.get_value(TEMPLATE, {"company": company, "is_default": 1, "disabled": 0}, "name")
	doc.taxes_and_charges = default
	doc.set("taxes", [])
	if default:
		from erpnext.controllers.accounts_controller import get_taxes_and_charges

		for tax in get_taxes_and_charges(TEMPLATE, default) or []:
			doc.append("taxes", tax)
