# steelforce_custom/backoffice/reservation_print.py
"""The Stock Reservation Slip: what a Sales Order has reserved, printed like the Delivery Note.

With Strict Stock Reservation (steelforce_custom/backoffice/strict_stock_reservation.py) the goods are reserved on the Sales
Order and handed over without a Delivery Note; the Sales Invoice (Update Stock) takes them out of stock later.
The customer still signs for what was handed over, so this slip carries the Delivery Note's layout -- title,
order details, company, items, signatures and total -- for the reserved goods.

ERPNext makes one Stock Reservation Entry per order row, so the slip printed from any one of them lists every
reservation that order holds (submitted, not cancelled), in the order's own row order: one page per order,
like a Delivery Note. The Sales Order's "Reservation Slip" button prints it without opening the entries.
"""

from __future__ import annotations

import frappe
from frappe import _
from frappe.custom.doctype.property_setter.property_setter import make_property_setter
from frappe.utils import flt

SRE = "Stock Reservation Entry"
PRINT_FORMAT = "Stock Reservation Slip"


def ensure_default_print_format():
	"""after_migrate: the slip is what a Stock Reservation Entry prints by default."""
	if frappe.db.exists("Print Format", PRINT_FORMAT):
		make_property_setter(SRE, None, "default_print_format", PRINT_FORMAT, "Data", for_doctype=True,
			validate_fields_for_doctype=False)


def _order_reservations(sales_order: str) -> list:
	rows = frappe.get_all(
		SRE,
		filters={"voucher_type": "Sales Order", "voucher_no": sales_order, "docstatus": 1, "status": ["!=", "Cancelled"]},
		fields=["name", "creation", "item_code", "warehouse", "stock_uom", "reserved_qty", "delivered_qty", "voucher_detail_no"],
	)
	if not rows:
		return []
	order_rows = {
		r.name: r
		for r in frappe.get_all(
			"Sales Order Item",
			filters={"parent": sales_order, "parenttype": "Sales Order"},
			fields=["name", "idx", "item_name", "description"],
		)
	}
	for row in rows:
		order_row = order_rows.get(row.voucher_detail_no) or frappe._dict()
		row.idx = order_row.idx or 0
		row.item_name = order_row.item_name or frappe.db.get_value("Item", row.item_code, "item_name") or row.item_code
		row.qty = flt(row.reserved_qty)
	return sorted(rows, key=lambda r: (r.idx, r.name))


def reservation_slip(doc) -> frappe._dict:
	"""What the Stock Reservation Slip shows for the Sales Order `doc` (a Stock Reservation Entry) reserves for."""
	if doc.voucher_type != "Sales Order":
		frappe.throw(_("The Stock Reservation Slip is printed for reservations made by a Sales Order."))
	order = frappe.get_doc("Sales Order", doc.voucher_no)
	order.check_permission("read")
	rows = _order_reservations(order.name)
	sales_person = order.sales_team[0].sales_person if order.get("sales_team") else ""
	warehouses = sorted({r.warehouse for r in rows})
	return frappe._dict(
		order=order,
		rows=rows,
		total_qty=sum(r.qty for r in rows),
		reserved_on=min((r.creation for r in rows), default=order.transaction_date),
		sales_person=sales_person,
		sales_person_no=frappe.db.get_value("Sales Person", sales_person, "custom_sales_person_no") if sales_person else "",
		payment_mode=order.get("custom_payment_mode") or "",
		company_tax_id=frappe.db.get_value("Company", order.company, "tax_id") or "",
		warehouse=", ".join(warehouses),
	)


@frappe.whitelist()
def first_reservation(sales_order: str) -> str | None:
	"""The Stock Reservation Entry the Sales Order's Reservation Slip button prints (any one prints them all)."""
	frappe.has_permission("Sales Order", "read", sales_order, throw=True)
	names = frappe.get_all(
		SRE,
		filters={"voucher_type": "Sales Order", "voucher_no": sales_order, "docstatus": 1, "status": ["!=", "Cancelled"]},
		pluck="name",
		order_by="creation asc",
		limit=1,
	)
	return names[0] if names else None
