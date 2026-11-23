# Copyright (c) 2026, Enfono Technologies and contributors
# For license information, please see license.txt

"""Branch Bonus Eligibility Detail: the invoices behind a figure of Branch Bonus Eligibility.

Opened from a figure of that report (its filters, the branch and the line), or on its own. One row per invoice
per line of the sheet it moved, worked out by the same code (bonus_eligibility.calculate), so the rows always
add up to the figure. A total (Net sales, Eligible sales, Revenue allowed) lists every line that makes it, each
row's Effect signed the way it counts. Filters narrow it to one sales person, or to the outdoor or the branch
sales persons alone.
"""

import frappe
from frappe import _
from frappe.utils import cint, flt, getdate

from steelforce_custom.backoffice.bonus_eligibility import DETAIL_LINES, TOTALS, calculate
from steelforce_custom.backoffice.sales_target import allowed_branches

TOTAL_LABELS = {
	"net_sales": "Net sales",
	"eligible_sales": "Eligible sales",
	"revenue_allowed": "Revenue allowed for bonus",
}
OUTDOOR, BRANCH = "Outdoor", "Branch"


def line_key(label):
	"""The line a filter names, by its key or its label (the report's Select shows labels)."""
	if not label:
		return None
	for key, text in list(TOTAL_LABELS.items()) + list(DETAIL_LINES.items()):
		if label in (key, text, _(text)):
			return key
	frappe.throw(_("Unknown line {0}.").format(label))


def execute(filters=None):
	filters = frappe._dict(filters or {})
	if not (filters.company and filters.from_date and filters.to_date):
		frappe.throw(_("Pick a Company and the period."))
	if getdate(filters.from_date) > getdate(filters.to_date):
		frappe.throw(_("From Date cannot be after To Date."))

	allowed = allowed_branches()
	if filters.branch and allowed is not None and filters.branch not in allowed:
		frappe.throw(_("You may not see branch {0}.").format(filters.branch), frappe.PermissionError)
	branches = [filters.branch] if filters.branch else allowed
	if filters.collection_days not in (None, "") and cint(filters.collection_days) < 0:
		frappe.throw(_("Collected Within (Days) cannot be below 0."))

	outdoor = frappe.parse_json(filters.outdoor_sales_persons) if filters.outdoor_sales_persons else None
	rows = []
	calculate(filters.company, filters.from_date, filters.to_date, branches, outdoor, filters.collection_days, detail=rows)

	key = line_key(filters.line)
	signs = TOTALS.get(key) or ({key: 1} if key else None)
	out = []
	for row in rows:
		if signs is not None and row.line not in signs:
			continue
		if filters.sales_person and row.sales_person != filters.sales_person:
			continue
		if filters.sales_person_type == OUTDOOR and not row.outdoor:
			continue
		if filters.sales_person_type == BRANCH and row.outdoor:
			continue
		row.line_label = _(DETAIL_LINES[row.line])
		row.sales_person_type = OUTDOOR if row.outdoor else BRANCH
		row.effect = row.amount * signs[row.line] if signs else None
		out.append(row)
	out.sort(key=lambda r: (r.branch or "", list(DETAIL_LINES).index(r.line), r.posting_date, r.invoice))

	if out:
		total = frappe._dict(line_label=_("Total"), bold=1, currency=out[0].currency,
			amount=sum(flt(r.amount) for r in out) if signs and len(signs) == 1 else None,
			effect=sum(flt(r.effect) for r in out) if signs else None)
		out.append(total)
	return columns(signs), out


def columns(signs):
	money = lambda fieldname, label, width=120: {
		"fieldname": fieldname, "label": label, "fieldtype": "Currency", "options": "currency", "width": width
	}
	cols = [
		{"fieldname": "branch", "label": _("Branch"), "fieldtype": "Link", "options": "Branch", "width": 90},
		{"fieldname": "line_label", "label": _("Line"), "fieldtype": "Data", "width": 210},
		{"fieldname": "invoice", "label": _("Invoice"), "fieldtype": "Link", "options": "Sales Invoice", "width": 140},
		{"fieldname": "posting_date", "label": _("Date"), "fieldtype": "Date", "width": 95},
		{"fieldname": "customer", "label": _("Customer"), "fieldtype": "Link", "options": "Customer", "width": 160},
		{"fieldname": "sales_person", "label": _("Sales Person"), "fieldtype": "Link", "options": "Sales Person", "width": 130},
		{"fieldname": "sales_person_type", "label": _("Type"), "fieldtype": "Data", "width": 75},
		{"fieldname": "payment", "label": _("Payment"), "fieldtype": "Data", "width": 75},
		money("net", _("Invoice Net")),
		money("amount", _("Amount on the Line")),
	]
	if signs and len(signs) > 1:
		cols.append(money("effect", _("Effect on the Total")))
	return cols
