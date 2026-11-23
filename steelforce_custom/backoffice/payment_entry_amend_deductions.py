# steelforce_custom/backoffice/payment_entry_amend_deductions.py
"""An amended receipt drops the deduction it no longer needs.

A Payment Entry deduction (here: the Loyalty / write-off row, or bank charges) exists only to close a shortfall: ERPNext's
identity for a receipt is `paid amount + deductions = allocated`. Amending a receipt copies the whole document, deductions
included. When the amender then raises the Paid Amount to the full invoice, the copied deduction is no longer a shortfall
filler -- it becomes extra money with nothing to pay, and ERPNext parks it as UNALLOCATED on the customer: a credit that shows
as a negative balance in Accounts Receivable while the Payment Reconciliation tab, which only looks for open invoices, shows
nothing to match (TKT-2026-00447: ACC-PAY-2026-09642-1, paid 33.880 + deduction 0.380 against 33.880 allocated). The same
mistake was found on four more amended receipts.

At save, an AMENDED Receive entry that carries a positive unallocated amount alongside positive deductions gives that surplus
back: the deduction rows are cut by `min(unallocated, deductions)`, last row first, a row that reaches zero is removed, and core's
own `set_unallocated_amount` / `set_difference_amount` are run again so every figure on the document agrees. The user is told
what was changed. A real advance (paid more than the invoice, no deduction) is never touched: only deductions are reduced, and
never below the amount the entry still needs them for.

Left alone: entries that are not amendments, Pay and Internal Transfer entries, foreign-currency entries (a deduction is always in
company currency), exchange gain/loss rows, patches / install / migrate, and a document with `flags.keep_deductions` set.
"""

import frappe
from frappe import _
from frappe.utils import flt

TOLERANCE = 0.0005


def trim_surplus_deductions(doc, method=None):
	"""validate on Payment Entry, after core's own validate has worked the amounts out."""
	if not doc.get("amended_from") or doc.get("payment_type") != "Receive":
		return
	if frappe.flags.in_patch or frappe.flags.in_install or frappe.flags.in_migrate or doc.flags.get("keep_deductions"):
		return
	# every deduction is in company currency: on a foreign-currency entry the arithmetic below does not hold
	if flt(doc.get("source_exchange_rate"), 6) != 1 or flt(doc.get("target_exchange_rate"), 6) != 1:
		return

	unallocated = flt(doc.get("unallocated_amount"))
	if unallocated <= TOLERANCE:
		return
	rows = [
		row
		for row in doc.get("deductions") or []
		if not row.get("is_exchange_gain_loss") and flt(row.get("amount")) > 0
	]
	if not rows:
		return

	deducted = sum(flt(row.get("amount")) for row in rows)
	surplus = min(unallocated, deducted)
	precision = doc.precision("amount", "deductions")

	remaining = surplus
	for row in reversed(rows):
		if remaining <= TOLERANCE / 10:
			break
		cut = min(flt(row.amount), remaining)
		if flt(row.amount) - cut <= TOLERANCE / 10:
			doc.remove(row)
		else:
			row.amount = flt(flt(row.amount) - cut, precision)
		remaining -= cut

	# core's own arithmetic, so unallocated, difference and the rows agree
	doc.set_unallocated_amount()
	doc.set_difference_amount()

	frappe.msgprint(
		_(
			"The deduction on this amended receipt was reduced by %s (from %s to %s). The Paid Amount already covers what "
			"is allocated, so the deduction would have been left as an unallocated credit on %s."
		)
		% (
			flt(surplus, precision),
			flt(deducted, precision),
			flt(deducted - surplus, precision),
			doc.get("party_name") or doc.get("party"),
		),
		title=_("Deduction Adjusted"),
		indicator="orange",
	)
