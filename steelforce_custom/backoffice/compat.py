"""Columns that only the newer ERPNext / frappe v15 releases have.

The Tabiah dev server runs frappe 15.83 / ERPNext 15.69, where these columns don't exist yet.
Each helper gives the newer query where the column exists and the older release's equivalent
where it doesn't, so the same code runs on both.
"""

import frappe

ADVANCE_LEDGER = "Advance Payment Ledger Entry"


def has_column(doctype: str, column: str) -> bool:
	return bool(frappe.db.has_column(doctype, column))


def _advance_delinked() -> bool:
	return has_column(ADVANCE_LEDGER, "delinked")


def advance_in_force(alias: str = "") -> str:
	"""SQL condition: this Advance Payment Ledger row still counts.

	Newer releases mark a row delinked = 1 when its payment is cancelled or unreconciled. ERPNext
	15.69 has no such column: a cancelled payment writes a Cancel row with the opposite amount
	instead, so every row counts there.
	"""
	if not _advance_delinked():
		return "1 = 1"
	return f"{alias}.delinked = 0" if alias else "delinked = 0"


def advance_in_force_qb(table):
	"""advance_in_force for a query-builder table."""
	return (table.delinked == 0) if _advance_delinked() else table.name.isnotnull()


def advance_filters(filters: dict) -> dict:
	"""frappe.db.count / get_all filters on the advance ledger, adding delinked = 0 where it exists."""
	return {"delinked": 0, **filters} if _advance_delinked() else dict(filters)


def advance_order_columns(ref: str = "per", payment: str = "pe") -> str:
	"""advance_voucher_type and advance_voucher_no of a Payment Entry Reference row.

	They name the order an advance was paid against. ERPNext 15.69 has neither column and rewrites
	the row to the invoice once the advance is used; its advance ledger still names the Sales Order.
	"""
	if has_column("Payment Entry Reference", "advance_voucher_no"):
		return f"{ref}.advance_voucher_type, {ref}.advance_voucher_no"
	order = (
		"(select aple.against_voucher_no from `tabAdvance Payment Ledger Entry` aple"
		f" where aple.voucher_no = {payment}.name and aple.against_voucher_type = 'Sales Order'"
		" and aple.event = 'Submit' order by aple.creation limit 1)"
	)
	return f"if({order} is null, null, 'Sales Order') as advance_voucher_type, {order} as advance_voucher_no"
