# steelforce_custom/backoffice/auto_reorder.py
"""Auto Reorder: a minimum and a maximum stock level per item and warehouse, the items that have
fallen to their minimum, and a Purchase Order that goes past the maximum held for Finance.

Built on core's own reorder, not beside it. The Item's Auto Re-order table (Item Reorder) already
holds, per warehouse, the Re-order Level -- the minimum -- and the Re-order Qty, and with Stock
Settings > Raise Material Request when stock reaches re-order level ticked, core raises a Material
Request every day for each row whose projected qty has fallen to that level
(erpnext/stock/reorder_item.py). This adds one thing to that table, the Maximum Level
(`custom_max_level`), and reads everything else as core does:

* the stock is the PROJECTED qty -- actual plus what is already ordered, requested or planned, less
  what is reserved -- of the row's warehouse, or of its Check Availability in Warehouse group when it
  names one. Stock already on a Material Request or Purchase Order is coming, so it is not ordered
  twice, whether core's daily request or a person raised it;
* a row is due when that projected qty is at or below the Re-order Level;
* with a Maximum Level the suggested qty fills the warehouse up to it (Maximum - projected); without
  one it is core's own quantity, the Re-order Qty or the shortfall below the level, whichever is more.

The report Items Due for Reorder lists the rows that are due and turns the ones ticked into a
Material Request or a Purchase Order (`make_from_reorder`). Both open as a new, unsaved document for
the buyer to check: a Purchase Order is held to the procurement rules like any other
(purchase_order_procurement.py), so where those ask for a Material Request and quotations behind
every line, the Material Request is the way in, and a Verbal order is how a direct one passes.

A Purchase Order that would take an item past its Maximum Level marks itself Over Maximum Reorder
Level (`custom_over_max_reorder`, on every save). What counts is the stock position, not the order
alone: what the row's warehouse (or its Check Availability group) already holds or has on order,
less what is reserved, plus this order -- the lines of the order for any warehouse under that group
added together. Material Request quantities are left out of the position on purpose: a Purchase
Order raised from a request IS that request, and counting both would send every one to Finance.
The Purchase Order Approval workflow then sends the order from the branch's approval to Finance
before it is approved (`ensure_finance_approval`); an order within the maximum keeps the approval it
had.

A Material Request that would take the item past the Maximum Level (stock position with the other
open requests counted, plus this request) is only warned about, never held: it commits nothing, and
Finance sees the order when it becomes one.
"""

import json

import frappe
from frappe import _
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields
from frappe.utils import add_days, cint, flt, nowdate

from erpnext.stock.doctype.warehouse.warehouse import get_child_warehouses
from erpnext.stock.reorder_item import get_item_warehouse_projected_qty

MAX_FIELD = "custom_max_level"
OVER_MAX = "custom_over_max_reorder"

PO_WORKFLOW = "Purchase Order Approval"
FINANCE_STATE = "Pending Finance"
FINANCE_ROLE = "Finance Manager"
#: the condition every transition of the Finance route carries, and the one the plain route gets
OVER_MAX_CONDITION = "doc.get(\"%s\")" % OVER_MAX
WITHIN_MAX_CONDITION = "not doc.get(\"%s\")" % OVER_MAX

#: what make_from_reorder builds from the ticked rows
DOCTYPES = ("Material Request", "Purchase Order")


def ensure_custom_fields():
	"""after_migrate: the Maximum Level on the Item's Auto Re-order rows, and the Over Maximum flag on
	the Purchase Order."""
	create_custom_fields(
		{
			"Item Reorder": [
				{
					"fieldname": MAX_FIELD,
					"label": "Maximum Level",
					"fieldtype": "Float",
					"insert_after": "warehouse_reorder_qty",
					"in_list_view": 1,
					"non_negative": 1,
					"description": "The most this warehouse (or its Check in group) should hold. A reorder fills up to it, "
					"and a Purchase Order that would take the stock past it needs Finance approval. Leave 0 for no maximum.",
				}
			],
			"Purchase Order": [
				{
					"fieldname": OVER_MAX,
					"label": "Over Maximum Reorder Level",
					"fieldtype": "Check",
					"insert_after": "custom_verbal_comment",
					"read_only": 1,
					"no_copy": 1,
					"allow_on_submit": 1,
					"description": "The order would take an item past the Maximum Level set for its warehouse (or Check in "
					"group), so the order needs Finance approval.",
				}
			],
		},
		ignore_validate=True,
		update=True,
	)


# ── The levels ──────────────────────────────────────────────────────────────────────────────────────


def validate_item_levels(doc, _method=None):
	"""Item validate: a Maximum Level is never below the row's Re-order Level."""
	for row in doc.get("reorder_levels") or []:
		maximum = flt(row.get(MAX_FIELD))
		if maximum and maximum < flt(row.warehouse_reorder_level):
			frappe.throw(
				_("Row #{0}: the Maximum Level {1} for {2} is below its Re-order Level {3}.").format(
					row.idx, maximum, row.warehouse, flt(row.warehouse_reorder_level)
				),
				title=_("Auto Re-order"),
			)


def suggested_qty(projected, reorder_level, reorder_qty, maximum) -> float:
	"""How much to order for one Auto Re-order row that is due: up to the Maximum Level when there is
	one, otherwise core's own quantity (the Re-order Qty, or the shortfall below the level if that is
	more)."""
	if maximum:
		return max(flt(maximum) - flt(projected), 0)
	return max(flt(reorder_qty), flt(reorder_level) - flt(projected), 0)


def over_max(held, ordered, maximum) -> bool:
	"""What is held (in stock or on order, less reserved) plus what is being ordered goes past the Maximum
	Level. No maximum (0) is never over."""
	return bool(flt(maximum)) and flt(flt(held) + flt(ordered), 3) > flt(maximum, 3)


def reorder_rows(company, warehouses=None, item_codes=None, item_group=None) -> list:
	"""Every Auto Re-order row of an enabled stock item, for this company's warehouses, with its
	projected qty and the quantity a reorder would suggest. `warehouses` limits the rows to those
	warehouses (what the user may see); `item_codes` to those items."""
	conditions = ["item.disabled = 0", "item.is_stock_item = 1", "item.has_variants = 0",
		"(item.end_of_life IS NULL OR item.end_of_life > %(today)s)", "wh.company = %(company)s", "wh.disabled = 0"]
	values = {"company": company, "today": nowdate()}
	if warehouses is not None:
		if not warehouses:
			return []
		conditions.append("ro.warehouse IN %(warehouses)s")
		values["warehouses"] = tuple(warehouses)
	if item_codes:
		conditions.append("ro.parent IN %(items)s")
		values["items"] = tuple(item_codes)
	if item_group:
		groups = frappe.db.get_descendants("Item Group", item_group) + [item_group]
		conditions.append("item.item_group IN %(groups)s")
		values["groups"] = tuple(groups)

	rows = frappe.db.sql(
		f"""SELECT ro.parent AS item_code, item.item_name, item.item_group, item.stock_uom,
			item.lead_time_days, ro.warehouse, ro.warehouse_group, ro.material_request_type,
			ro.warehouse_reorder_level AS reorder_level, ro.warehouse_reorder_qty AS reorder_qty,
			ro.`{MAX_FIELD}` AS max_level
		FROM `tabItem Reorder` ro
		INNER JOIN `tabItem` item ON item.name = ro.parent
		INNER JOIN `tabWarehouse` wh ON wh.name = ro.warehouse
		WHERE ro.parenttype = 'Item' AND {" AND ".join(conditions)}
		ORDER BY ro.parent, ro.warehouse""",
		values,
		as_dict=True,
	)
	if not rows:
		return []

	by_item = {}
	for row in rows:
		by_item.setdefault(row.item_code, []).append(row)
	projected = get_item_warehouse_projected_qty(by_item)
	actual = _actual_qty(by_item.keys())

	for row in rows:
		place = row.warehouse_group or row.warehouse
		row.projected_qty = flt(projected.get(row.item_code, {}).get(place))
		row.actual_qty = flt(actual.get((row.item_code, row.warehouse)))
		row.due = bool(flt(row.reorder_level) or flt(row.reorder_qty)) and row.projected_qty <= flt(row.reorder_level)
		row.suggested_qty = suggested_qty(row.projected_qty, row.reorder_level, row.reorder_qty, row.max_level) if row.due else 0
	return rows


def _actual_qty(item_codes) -> dict:
	return {
		(b.item_code, b.warehouse): b.actual_qty
		for b in frappe.get_all("Bin", filters={"item_code": ["in", list(item_codes)]},
			fields=["item_code", "warehouse", "actual_qty"])
	}


def default_suppliers(company, item_codes) -> dict:
	"""Item -> its Default Supplier for this company (Item Defaults)."""
	if not item_codes:
		return {}
	return dict(frappe.get_all("Item Default",
		filters={"parenttype": "Item", "parent": ["in", list(item_codes)], "company": company,
			"default_supplier": ["is", "set"]},
		fields=["parent", "default_supplier"], as_list=True))


# ── From the report to a document ───────────────────────────────────────────────────────────────────


@frappe.whitelist()
def make_from_reorder(source_name=None):
	"""A new, unsaved Material Request (Purchase) or Purchase Order for the rows ticked on Items Due
	for Reorder. Called through frappe.model.open_mapped_doc, so `source_name` carries the request:
	{"doctype", "company", "supplier", "rows": [{"item_code", "warehouse"}]}.

	The quantities are worked out again here from the current stock, not taken from the screen, and a
	row that is no longer due is left out."""
	args = frappe._dict(json.loads(source_name) if isinstance(source_name, str) else (source_name or {}))
	if args.doctype not in DOCTYPES:
		frappe.throw(_("Choose a Material Request or a Purchase Order."))
	if not args.company:
		frappe.throw(_("Please choose a company."))
	frappe.has_permission(args.doctype, "create", throw=True)
	if args.doctype == "Purchase Order" and not args.supplier:
		frappe.throw(_("Please choose a supplier."))

	picked = {(r.get("item_code"), r.get("warehouse")) for r in args.rows or []}
	if not picked:
		frappe.throw(_("Tick the rows to order first."))
	allowed = frappe.get_list("Warehouse", filters={"company": args.company}, pluck="name")
	due = [r for r in reorder_rows(args.company, warehouses=allowed, item_codes=list({i for i, _w in picked}))
		if (r.item_code, r.warehouse) in picked and r.due and r.suggested_qty > 0]
	if not due:
		frappe.throw(_("None of the ticked rows is due for reorder any more."))

	doc = frappe.new_doc(args.doctype)
	doc.company = args.company
	if args.doctype == "Material Request":
		doc.material_request_type = "Purchase"
	else:
		doc.supplier = args.supplier
	today = nowdate()
	doc.transaction_date = today
	doc.schedule_date = add_days(today, max(min(cint(r.lead_time_days) for r in due), 1))
	for row in due:
		doc.append("items", {
			"item_code": row.item_code,
			"item_name": row.item_name,
			"qty": row.suggested_qty,
			"uom": row.stock_uom,
			"stock_uom": row.stock_uom,
			"conversion_factor": 1,
			"warehouse": row.warehouse,
			"schedule_date": add_days(today, max(cint(row.lead_time_days), 1)),
		})
	doc.run_method("set_missing_values")
	if args.doctype == "Purchase Order":
		doc.run_method("calculate_taxes_and_totals")
		flag_over_max(doc)
	return doc


# ── The order past the maximum ──────────────────────────────────────────────────────────────────────


def _quantities(doc) -> dict:
	"""{(item_code, warehouse): qty in stock units} -- the lines of an order or request added together."""
	ordered = {}
	for row in doc.get("items") or []:
		warehouse = row.get("warehouse") or doc.get("set_warehouse")
		if row.get("item_code") and warehouse:
			key = (row.item_code, warehouse)
			ordered[key] = ordered.get(key, 0) + flt(row.get("stock_qty") or flt(row.qty) * flt(row.conversion_factor or 1))
	return ordered


def _max_rows(item_codes) -> list:
	"""The Auto Re-order rows that carry a Maximum Level, for these items: each with `place` (its Check
	Availability group, or its warehouse) and `members`, every warehouse under that place -- the
	warehouses whose stock and orders count against this Maximum."""
	rows = frappe.get_all("Item Reorder",
		filters={"parenttype": "Item", "parent": ["in", list(item_codes)], MAX_FIELD: [">", 0]},
		fields=["parent as item", "warehouse", "warehouse_group", f"{MAX_FIELD} as max_level"])
	members_of = {}
	for row in rows:
		row.place = row.warehouse_group or row.warehouse
		if row.place not in members_of:
			members_of[row.place] = set(get_child_warehouses(row.place))
		row.members = members_of[row.place]
	return rows


def _held(rows, with_requests) -> dict:
	"""{(item_code, warehouse): qty} held in the warehouses of these rows: what is in stock or on order
	(a submitted Purchase Order), less what is reserved. `with_requests` adds what is on open Material
	Requests -- the full projected qty; without it they are left out, since a Purchase Order raised from
	a request is that request."""
	if not rows:
		return {}
	bins = frappe.get_all("Bin",
		filters={"item_code": ["in", list({r.item for r in rows})],
			"warehouse": ["in", list(set().union(*(r.members for r in rows)))]},
		fields=["item_code", "warehouse", "projected_qty", "indented_qty"])
	return {(b.item_code, b.warehouse): flt(b.projected_qty) - (0 if with_requests else flt(b.indented_qty))
		for b in bins}


def find_breaches(ordered, rows, held) -> list:
	"""[(item, place, held, ordered, maximum)] for every Maximum Level row the order takes the item past.
	An order counts against a row through its lines for every warehouse under the row's place, and what is
	held is read the same way."""
	breaches = []
	for row in rows:
		qty = sum(q for (item, warehouse), q in ordered.items() if item == row.item and warehouse in row.members)
		if not qty:
			continue
		have = sum(q for (item, warehouse), q in held.items() if item == row.item and warehouse in row.members)
		if over_max(have, qty, row.max_level):
			breaches.append((row.item, row.place, have, qty, flt(row.max_level)))
	return breaches


def _lines(breaches) -> str:
	return "<br>".join(
		_("{0} for {1}: {2} held and {3} on this document comes to {4}, the Maximum Level is {5}.").format(
			frappe.bold(item), place, flt(have), flt(qty), flt(have) + flt(qty), flt(maximum))
		for item, place, have, qty, maximum in breaches)


def flag_over_max(doc, _method=None):
	"""Purchase Order validate: tick Over Maximum Reorder Level when the order takes an item past its
	Maximum Level -- stock held and on order plus the order, Material Requests left out; untick it when
	it no longer does."""
	ordered = _quantities(doc)
	breaches = []
	if ordered:
		rows = _max_rows({item for item, _w in ordered})
		breaches = find_breaches(ordered, rows, _held(rows, with_requests=False))

	# said once, when the order first goes past the maximum, not on every save of the approval
	before = doc.get_doc_before_save() if not doc.is_new() else None
	newly = breaches and not (before and cint(before.get(OVER_MAX)))
	doc.set(OVER_MAX, 1 if breaches else 0)
	if newly:
		frappe.msgprint(
			_lines(breaches),
			title=_("Over Maximum Reorder Level"),
			indicator="orange",
		)


def warn_over_max_request(doc, _method=None):
	"""Material Request validate: say so when a Purchase request takes an item past its Maximum Level
	(stock held, on order and on the other open requests, plus this one). A warning only -- a request
	commits nothing, and the Purchase Order it becomes goes to Finance if it is over. Said on save, not
	again at submit."""
	if doc.get("material_request_type") != "Purchase" or cint(doc.docstatus) != 0:
		return
	ordered = _quantities(doc)
	if not ordered:
		return
	rows = _max_rows({item for item, _w in ordered})
	breaches = find_breaches(ordered, rows, _held(rows, with_requests=True))
	if breaches:
		frappe.msgprint(
			_lines(breaches) + "<br><br>" + _("Check the quantity. A Purchase Order that takes the stock past the maximum goes to Finance."),
			title=_("Over Maximum Reorder Level"),
			indicator="orange",
		)


def ensure_finance_approval() -> bool:
	"""Route a Purchase Order that is Over Maximum Reorder Level through Finance, on a site whose
	Purchase Order Approval workflow already exists (a site record: nothing here creates it).

	Each Approve that goes straight from Pending to Approved is kept, with its own condition, for an
	order within the maximum; for one past it, a copy for the same approver hands over to Pending
	Finance instead, where the Finance Manager approves it or rejects it back to the buyer. A route
	that does not go straight to Approved (the Asset group's) is not touched. Idempotent, and a
	workflow without a Pending -> Approved to hand over from is left as it is. Returns whether it
	changed anything."""
	if not frappe.db.exists("PM Workflow", PO_WORKFLOW):
		return False
	workflow = frappe.get_doc("PM Workflow", PO_WORKFLOW)
	if any(row.state == FINANCE_STATE for row in workflow.states):
		return False
	plain = [t for t in workflow.transitions
		if t.state == "Pending" and t.action == "Approve" and t.next_state == "Approved"]
	if not plain:
		frappe.logger("steelforce_custom").warning("%s has no plain Pending -> Approved approval to hand over from; left alone", PO_WORKFLOW)
		return False

	from steelforce_custom.backoffice.approval_routing import _ensure_masters, _state, _transition

	states = [_state(FINANCE_STATE, 0, FINANCE_ROLE)]
	transitions = [
		_transition(FINANCE_STATE, "Approve", "Approved", FINANCE_ROLE, allow_self_approval=0),
		_transition(FINANCE_STATE, "Reject", "Rejected", FINANCE_ROLE, allow_self_approval=0),
	]
	for t in plain:
		handover = {f: t.get(f) for f in ("approver_type", "allowed", "allow_self_approval",
			"use_approver_matrix", "matrix_level", "matrix_fallback_role")}
		transitions.append(dict(handover, state="Pending", action="Approve", next_state=FINANCE_STATE,
			condition=_and(t.condition, OVER_MAX_CONDITION)))
		t.condition = _and(t.condition, WITHIN_MAX_CONDITION)

	_ensure_masters({"states": states, "transitions": transitions})
	for row in states:
		workflow.append("states", row)
	for row in transitions:
		workflow.append("transitions", row)
	workflow.save(ignore_permissions=True)
	frappe.clear_cache(doctype="Purchase Order")
	return True


def _and(current, extra) -> str:
	return "(%s) and %s" % (current, extra) if (current or "").strip() else extra
