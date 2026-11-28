# Copyright (c) 2026, Enfono Technologies and contributors
# For license information, please see license.txt

"""Items Due for Reorder: every Auto Re-order row whose projected stock has fallen to its Re-order
Level, with its Maximum Level and the quantity to order -- see steelforce_custom/backoffice/auto_reorder.py. Rows are
ticked and turned into a Material Request or a Purchase Order from the report."""

import frappe
from frappe import _
from frappe.utils import cint

from steelforce_custom.backoffice.auto_reorder import default_suppliers, reorder_rows


def execute(filters=None):
	filters = frappe._dict(filters or {})
	company = filters.company or frappe.defaults.get_user_default("Company")
	if not company:
		frappe.throw(_("Please choose a company."))

	# frappe.get_list, so a user restricted to some warehouses sees only theirs
	warehouse_filters = {"company": company, "is_group": 0}
	if filters.warehouse:
		warehouse_filters["name"] = filters.warehouse
	warehouses = frappe.get_list("Warehouse", filters=warehouse_filters, pluck="name")

	rows = reorder_rows(company, warehouses=warehouses,
		item_codes=[filters.item_code] if filters.item_code else None, item_group=filters.item_group)
	if not cint(filters.show_all):
		rows = [r for r in rows if r.due]

	suppliers = default_suppliers(company, {r.item_code for r in rows})
	for row in rows:
		row.supplier = suppliers.get(row.item_code)
	if filters.supplier:
		rows = [r for r in rows if r.supplier == filters.supplier]

	return get_columns(), rows, None, None, get_summary(rows)


def get_summary(rows):
	return [
		{"label": _("Due for Reorder"), "value": sum(1 for r in rows if r.due), "datatype": "Int", "indicator": "Orange"},
	]


def get_columns():
	return [
		{"label": _("Item"), "fieldname": "item_code", "fieldtype": "Link", "options": "Item", "width": 130},
		{"label": _("Item Name"), "fieldname": "item_name", "fieldtype": "Data", "width": 200},
		{"label": _("Item Group"), "fieldname": "item_group", "fieldtype": "Link", "options": "Item Group", "width": 130},
		{"label": _("Warehouse"), "fieldname": "warehouse", "fieldtype": "Link", "options": "Warehouse", "width": 150},
		{"label": _("Current Stock"), "fieldname": "actual_qty", "fieldtype": "Float", "width": 110},
		{"label": _("Projected Qty"), "fieldname": "projected_qty", "fieldtype": "Float", "width": 110},
		{"label": _("Minimum Level"), "fieldname": "reorder_level", "fieldtype": "Float", "width": 110},
		{"label": _("Maximum Level"), "fieldname": "max_level", "fieldtype": "Float", "width": 110},
		{"label": _("Re-order Qty"), "fieldname": "reorder_qty", "fieldtype": "Float", "width": 100},
		{"label": _("Suggested Qty"), "fieldname": "suggested_qty", "fieldtype": "Float", "width": 110},
		{"label": _("UOM"), "fieldname": "stock_uom", "fieldtype": "Link", "options": "UOM", "width": 70},
		{"label": _("Default Supplier"), "fieldname": "supplier", "fieldtype": "Link", "options": "Supplier", "width": 160},
		{"label": _("Request Type"), "fieldname": "material_request_type", "fieldtype": "Data", "width": 100},
	]
