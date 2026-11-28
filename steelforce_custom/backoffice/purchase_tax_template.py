"""
Currency-based Purchase Tax Template selection.

Applies to: Supplier Quotation, Purchase Order, Purchase Receipt,
Purchase Invoice (before_validate hook in hooks.py).

Rule:
  document currency == company currency:
    supplier has no Tax ID -> the company's template flagged "For Supplier
      Without Tax ID" (custom_for_no_tax_id_supplier checkbox), if one exists
    otherwise -> the company's default Purchase Taxes and Charges Template
      (is_default = 1)
  document currency != company currency -> the company's template flagged
    "For Foreign Currency" (custom_for_foreign_currency checkbox)

Templates are selected purely by those flags — no name matching, no
auto-creation. If the matching template doesn't exist for a company, the
document falls back to the next rule (no-tax-id -> default) or is left
untouched (foreign currency). Flag exactly one template per company per flag.

Being server-side, this works for UI entry, mapped documents
(PO -> PR -> PI), Data Import and API inserts alike. A manually chosen
template outside the managed set (default / foreign / no-tax-id) is
respected.

get_expected_template() is whitelisted and also called from
public/js/purchase_tax_template.js for live feedback on the form.
"""

import frappe


def set_template_by_currency(doc, method=None):
	"""before_validate: pick the tax template matching the document currency
	and, for same-currency documents, the supplier's Tax ID status."""
	if not doc.get("company") or not doc.get("currency"):
		return

	current = doc.get("taxes_and_charges")
	# Another company's template is never right here: its rows carry that company's VAT accounts
	# and ERPNext refuses the save ("Account ... does not belong to company"). It arrives through a
	# Tax Rule with no company (Steel Force's "Other Supplier" rule names Bahrain's VAT 0% - SFB) or
	# a document copied across companies (2026-11-26, Oman go-live).
	foreign = bool(current) and _of_another_company(current, doc.company)

	expected = get_expected_template(doc.company, doc.currency, doc.get("supplier"))
	if not expected and foreign:
		expected = _get_default_template(doc.company)
	if not expected:
		if foreign:
			doc.taxes_and_charges = None
			doc.set("taxes", [])
		return

	if current == expected:
		# Template already right — just fill the rows if the table is empty
		# (e.g. API inserts that pass only taxes_and_charges).
		if not doc.get("taxes"):
			_apply_template(doc, expected)
		return

	# Respect a deliberately chosen template outside the managed set -- of this company only.
	if current and not foreign and current not in _managed_templates(doc.company):
		return

	_apply_template(doc, expected)


@frappe.whitelist()
def get_expected_template(company, currency, supplier=None):
	"""Template that should apply for this company + currency + supplier combination."""
	if not company or not currency:
		return None

	company_currency = frappe.get_cached_value("Company", company, "default_currency")
	if currency != company_currency:
		return _get_foreign_template(company)

	if supplier and not frappe.get_cached_value("Supplier", supplier, "tax_id"):
		no_tax_id_template = _get_no_tax_id_template(company)
		if no_tax_id_template:
			return no_tax_id_template

	return _get_default_template(company)


def _get_default_template(company):
	return frappe.db.get_value(
		"Purchase Taxes and Charges Template",
		{"company": company, "is_default": 1, "disabled": 0},
		"name",
	)


def _get_foreign_template(company):
	return frappe.db.get_value(
		"Purchase Taxes and Charges Template",
		{"company": company, "custom_for_foreign_currency": 1, "disabled": 0},
		"name",
	)


def _get_no_tax_id_template(company):
	return frappe.db.get_value(
		"Purchase Taxes and Charges Template",
		{"company": company, "custom_for_no_tax_id_supplier": 1, "disabled": 0},
		"name",
	)


def _of_another_company(template, company):
	owner = frappe.db.get_value("Purchase Taxes and Charges Template", template, "company")
	return bool(owner) and owner != company


def _managed_templates(company):
	"""The templates this module is allowed to switch between."""
	return {
		_get_default_template(company),
		_get_foreign_template(company),
		_get_no_tax_id_template(company),
	} - {None}


def _apply_template(doc, template):
	from erpnext.controllers.accounts_controller import get_taxes_and_charges

	doc.taxes_and_charges = template
	doc.set("taxes", [])
	for tax in get_taxes_and_charges("Purchase Taxes and Charges Template", template) or []:
		doc.append("taxes", tax)
