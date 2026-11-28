# apps/steelforce_custom/steelforce_custom/company_letter_head.py
"""A document prints on its own company's letter head.

ERPNext fills `letter_head` from the company only when it is blank (AccountsController
.set_default_letter_head), but the desk pre-fills the field with the site's default letter head,
which is Bahrain's. So once a second company traded on the site (Oman, 2026-11-26) its invoices
printed under the Bahrain header. On save, a document whose company has a default letter head
gets it when the document carries none, the site default, or another company's default; a letter
head somebody picked on purpose (not one of those) is left alone.
"""

import frappe

#: transactions that are printed for customers / suppliers / staff
DOCTYPES = ("Quotation", "Sales Order", "Sales Invoice", "Delivery Note", "Purchase Order",
	"Purchase Receipt", "Purchase Invoice", "Payment Entry", "Material Request", "Stock Entry",
	"Journal Entry")


def set_company_letter_head(doc, method=None):
	if not doc.get("company") or not doc.meta.has_field("letter_head"):
		return
	own = frappe.get_cached_value("Company", doc.company, "default_letter_head")
	if not own or doc.get("letter_head") == own:
		return
	if not doc.get("letter_head") or doc.letter_head in _replaceable(doc.company):
		doc.letter_head = own


def _replaceable(company):
	"""The site default letter head and every other company's default (two small reads)."""
	heads = set(frappe.get_all("Company", filters={"name": ["!=", company],
		"default_letter_head": ["is", "set"]}, pluck="default_letter_head"))
	heads.update(frappe.get_all("Letter Head", filters={"is_default": 1}, pluck="name"))
	return heads
