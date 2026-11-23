# Copyright (c) 2026, Enfono Technologies and contributors
# For license information, please see license.txt

"""Sales Analytics Extended Detail: the documents behind a figure of Sales Analytics Extended.

Opened from a figure with that report's filters, the row's entity and the figure's period as From / To Date. The
documents are read the way the figure was built (sales_analytics_extended.ExtendedAnalytics): the same document
type, companies (with subsidiaries when asked), branches, dates and value -- net amount in company currency, or
quantity -- so the rows add up to the figure. A group (Customer Group, Territory, Item Group) takes in everything
under it; the "Order Types" root takes every order type.

Item and Item Group figures are built from the document lines, so their rows are lines; the others are documents.
"""

import frappe
from frappe import _
from frappe.utils import flt

from steelforce_custom.steelforce_custom.report.sales_analytics_extended.sales_analytics_extended import ExtendedAnalytics

GROUP_TREES = ("Customer Group", "Territory", "Item Group")
DOC_FIELD = {"Customer": "customer", "Customer Group": "customer_group", "Territory": "territory",
	"Project": "project", "Order Type": "order_type", "Branch": "branch"}


def execute(filters=None):
	filters = frappe._dict(filters or {})
	for key in ("company", "doc_type", "tree_type", "from_date", "to_date"):
		if not filters.get(key):
			frappe.throw(_("Open this report from a figure of Sales Analytics Extended, or fill in {0}.").format(key))
	filters.setdefault("value_quantity", "Value")
	filters.setdefault("range", "Monthly")
	analytics = ExtendedAnalytics(filters)
	analytics.update_company_list_for_parent_company()
	if filters.tree_type in ("Item", "Item Group"):
		rows = item_rows(analytics, filters)
	else:
		rows = document_rows(analytics, filters)
	return columns(filters), rows, None, None, summary(rows, filters)


def entity_values(tree_type, entity):
	"""What the row's entity stands for: the group and everything under it, all order types for the root, or itself."""
	if not entity:
		return None
	if tree_type in GROUP_TREES:
		return [entity, *frappe.db.get_descendants(tree_type, entity)]
	if tree_type == "Order Type" and entity == "Order Types":
		return None
	return [entity]


def document_rows(analytics, filters):
	doc_type = filters.doc_type
	field = DOC_FIELD.get(filters.tree_type)
	if not field:
		frappe.throw(_("Tree Type {0} has no detail.").format(filters.tree_type))
	extra = {} if filters.tree_type == "Order Type" else analytics._opening()
	if filters.tree_type == "Project":
		extra["project"] = ["!=", ""]
	values = entity_values(filters.tree_type, filters.entity)
	if values:
		extra[field] = ["in", values]
	elif filters.tree_type == "Order Type":
		extra["order_type"] = ["!=", ""]
	value = "base_net_total" if filters.value_quantity == "Value" else "total_qty"
	fields = ["name", analytics.date_field + " as posting_date", "customer", "customer_name", value + " as value"]
	meta = frappe.get_meta(doc_type)
	for f in ("branch", "territory", "customer_group", "project"):
		if meta.has_field(f):
			fields.append(f)
	rows = frappe.get_list(doc_type, fields=fields, filters=analytics._parent_filters(extra),
		order_by=f"{analytics.date_field} asc, name asc")
	for r in rows:
		r.doc_type = doc_type
	return rows


def item_rows(analytics, filters):
	names = analytics._get_permitted_parent_names()
	if not names:
		return []
	doc_type, item_doctype = filters.doc_type, f"{filters.doc_type} Item"
	parent, line = frappe.qb.DocType(doc_type), frappe.qb.DocType(item_doctype)
	if filters.value_quantity == "Value":
		value = line.base_net_amount
	else:
		value = line.stock_qty if filters.tree_type == "Item" else line.qty
	query = (
		frappe.qb.from_(line).join(parent).on(parent.name == line.parent)
		.select(parent.name, parent[analytics.date_field].as_("posting_date"), parent.customer, parent.customer_name,
			line.item_code, line.item_name, line.item_group, line.stock_uom, value.as_("value"))
		.where((line.docstatus == 1) & (parent.name.isin(names)))
		.orderby(parent[analytics.date_field]).orderby(parent.name).orderby(line.idx)
	)
	if frappe.get_meta(doc_type).has_field("branch"):
		query = query.select(parent.branch)
	values = entity_values(filters.tree_type, filters.entity)
	if values:
		column = line.item_code if filters.tree_type == "Item" else line.item_group
		query = query.where(column.isin(values))
	rows = query.run(as_dict=True)
	for r in rows:
		r.doc_type = doc_type
	return rows


def columns(filters):
	value_label = _("Net Amount") if filters.value_quantity == "Value" else _("Quantity")
	value_type = "Currency" if filters.value_quantity == "Value" else "Float"
	cols = [
		{"fieldname": "doc_type", "label": _("Type"), "fieldtype": "Data", "hidden": 1},
		{"fieldname": "name", "label": _(filters.doc_type), "fieldtype": "Dynamic Link", "options": "doc_type", "width": 160},
		{"fieldname": "posting_date", "label": _("Date"), "fieldtype": "Date", "width": 100},
		{"fieldname": "branch", "label": _("Branch"), "fieldtype": "Link", "options": "Branch", "width": 100},
		{"fieldname": "customer", "label": _("Customer"), "fieldtype": "Link", "options": "Customer", "width": 150},
		{"fieldname": "customer_name", "label": _("Customer Name"), "fieldtype": "Data", "width": 180},
	]
	if filters.tree_type in ("Item", "Item Group"):
		cols += [
			{"fieldname": "item_code", "label": _("Item"), "fieldtype": "Link", "options": "Item", "width": 140},
			{"fieldname": "item_name", "label": _("Item Name"), "fieldtype": "Data", "width": 200},
			{"fieldname": "item_group", "label": _("Item Group"), "fieldtype": "Link", "options": "Item Group", "width": 130},
			{"fieldname": "stock_uom", "label": _("UOM"), "fieldtype": "Link", "options": "UOM", "width": 70},
		]
	else:
		cols += [
			{"fieldname": "customer_group", "label": _("Customer Group"), "fieldtype": "Link", "options": "Customer Group", "width": 130},
			{"fieldname": "territory", "label": _("Territory"), "fieldtype": "Link", "options": "Territory", "width": 120},
			{"fieldname": "project", "label": _("Project"), "fieldtype": "Link", "options": "Project", "width": 120},
		]
	cols.append({"fieldname": "value", "label": value_label, "fieldtype": value_type, "width": 130})
	return cols


def summary(rows, filters):
	total = sum(flt(r.value) for r in rows)
	return [
		{"label": _("Documents"), "value": len({r.name for r in rows}), "datatype": "Int", "indicator": "Blue"},
		{"label": _("Total"), "value": total, "datatype": "Currency" if filters.value_quantity == "Value" else "Float",
			"indicator": "Green"},
	]
