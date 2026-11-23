# steelforce_custom/backoffice/payment_currency_rounding.py
"""A Payment Entry in company currency against a foreign-currency order or invoice is not refused for rounding.

When a Payment Entry pays a document that is under a term-allocated Payment Terms Template, core's
`PaymentEntry.update_payment_schedule` (erpnext 15.116, payment_entry.py ~705-795) writes the paid amount onto the
document's Payment Schedule row. That schedule is in the DOCUMENT's currency, the entry is in the party account's
(company) currency, so core converts the allocated amount back (`get_allocated_amount_in_transaction_currency`:
`flt(allocated / conversion_rate, precision)`) and refuses it when it is more than the row's outstanding:

    "Row #1: Cannot allocate more than 73,853.500 against payment term CASH"

The refusal can be wrong by rounding alone. A buying order with NO tax (or only a 0% row) has its base total set to
`base_net_total`, the sum of its lines each rounded to the currency's precision; a taxed one uses `grand_total x rate`.
The two differ by up to half a minor unit per line. Seen 2026-11-16 on prod, PUR-ORD-2026-00564 (Mitwalli Steel Products
Factory Co., SAR, nine lines, rate 0.100266667): 73,853.500 SAR x rate = 7,405.0443 BHD but the lines sum to 7,405.045. The
entry carries 7,405.045 (core copies the base total), which converts back to 73,853.507 SAR: 0.007 SAR (0.001 BHD) more than
the schedule holds, so the submit failed.

`clamp_rounding_excess` (before_validate on Payment Entry, after fill_reference_terms) takes that rounding off the entry
before core looks: the row's Allocated Amount goes down to the largest amount core accepts (7,405.044 here), and the entry's
Paid / Received Amount goes down by the same, so no stray advance is left on the party. The order keeps that fils open.

It only acts when ALL of these hold, so a real over-allocation is still refused by core:

* the entry is in one currency (paid from and paid to the same) and the referenced document is in another;
* the reference names a Payment Term of a Sales / Purchase Order or Invoice;
* the excess is no more than the document's lines (items and tax rows) plus one minor unit, the most that rounding can add;
* the entry is fully allocated to its references with no tax or deduction rows (nothing the user chose on purpose is moved).
"""

import frappe
from frappe.utils import flt

from steelforce_custom.backoffice.payment_term_split import TERM_DOCTYPES

#: the child tables whose line count bounds how far rounding can drift (items + tax rows)
_TAX_DOCTYPE = {
	"Sales Order": "Sales Taxes and Charges",
	"Sales Invoice": "Sales Taxes and Charges",
	"Purchase Order": "Purchase Taxes and Charges",
	"Purchase Invoice": "Purchase Taxes and Charges",
}

#: a float noise guard when comparing amounts
EPSILON = 1e-9


def clamp_rounding_excess(doc, method=None):
	"""before_validate on Payment Entry: take rounding-only excess off an allocation to a foreign-currency document."""
	if doc.get("docstatus") == 2:
		return
	rows = doc.get("references") or []
	if not rows or doc.get("paid_from_account_currency") != doc.get("paid_to_account_currency"):
		return

	# core adds up every row of one (term, document) before it compares with the schedule
	groups = {}
	for row in rows:
		if row.get("reference_doctype") in TERM_DOCTYPES and row.get("payment_term") and row.get("reference_name"):
			groups.setdefault((row.reference_doctype, row.reference_name, row.payment_term), []).append(row)
	if not groups:
		return

	precision = doc.precision("total_allocated_amount")
	cuts = []
	for (doctype, name, term), group in groups.items():
		cut = rounding_excess(doc, doctype, name, term, group, precision)
		if cut:
			# off the largest row of the group: a rounding fils can never empty a row
			cuts.append((max(group, key=lambda r: flt(r.get("allocated_amount"))), cut))
	if not cuts or not fully_allocated(doc, rows):
		return

	for row, cut in cuts:
		row.allocated_amount = flt(flt(row.allocated_amount) - cut, precision)
	total_cut = sum(cut for _row, cut in cuts)
	doc.paid_amount = flt(flt(doc.get("paid_amount")) - total_cut, precision)
	doc.received_amount = flt(flt(doc.get("received_amount")) - total_cut, precision)


def rounding_excess(doc, doctype, name, term, group, precision):
	"""How much of this document's allocation is rounding over what core will accept, else 0 (nothing to do, or not rounding)."""
	currency, rate = frappe.db.get_value(doctype, name, ["currency", "conversion_rate"]) or (None, None)
	if not currency or currency == doc.get("paid_from_account_currency") or not flt(rate):
		return 0

	outstanding = frappe.db.get_value(
		"Payment Schedule", {"parent": name, "parenttype": doctype, "payment_term": term}, "outstanding"
	)
	if outstanding is None:
		return 0
	outstanding = flt(outstanding)

	allocated = flt(sum(flt(r.get("allocated_amount")) for r in group), precision)
	if flt(allocated / flt(rate), precision) <= outstanding + EPSILON:
		return 0

	allowed = largest_allowed(outstanding, flt(rate), precision)
	excess = flt(allocated - allowed, precision)
	if excess <= EPSILON or excess > rounding_bound(doctype, name, precision):
		return 0
	return excess


def largest_allowed(outstanding, rate, precision):
	"""The largest amount (in the entry's currency) that converts back to no more than `outstanding`."""
	step = 10 ** -precision
	allowed = flt(outstanding * rate, precision)
	for _ in range(20):
		if flt(allowed / rate, precision) <= outstanding + EPSILON:
			break
		allowed = flt(allowed - step, precision)
	for _ in range(20):
		if flt((allowed + step) / rate, precision) > outstanding + EPSILON:
			break
		allowed = flt(allowed + step, precision)
	return allowed


def rounding_bound(doctype, name, precision):
	"""The most rounding can add: one minor unit for every line of the document (items and tax rows) and one over."""
	lines = frappe.db.count(f"{doctype} Item", {"parent": name, "parenttype": doctype})
	lines += frappe.db.count(_TAX_DOCTYPE[doctype], {"parent": name, "parenttype": doctype})
	return flt((lines + 1) * 10 ** -precision, precision)


def fully_allocated(doc, rows):
	"""The entry pays its references and nothing else: no unallocated part, no taxes or deductions to disturb."""
	if doc.get("taxes") or doc.get("deductions"):
		return False
	allocated = sum(flt(r.get("allocated_amount")) for r in rows)
	return abs(flt(doc.get("paid_amount")) - allocated) <= 10 ** -(doc.precision("total_allocated_amount") + 1)
