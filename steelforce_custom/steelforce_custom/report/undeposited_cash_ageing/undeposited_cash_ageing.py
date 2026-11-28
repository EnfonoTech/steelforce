# Copyright (c) 2026, Enfono Technologies and contributors
# For license information, please see license.txt

"""Undeposited Cash Ageing: DCR cash a branch has not banked yet, by how many days it has waited.
See steelforce_custom/backoffice/cash_deposit.py."""

import frappe
from frappe import _
from frappe.utils import flt, getdate, nowdate

from steelforce_custom.backoffice.cash_deposit import SETTLED

#: (label, fieldname, up to this many days old)
BUCKETS = (("0-1 Days", "age_0_1", 1), ("2-3 Days", "age_2_3", 3), ("4-7 Days", "age_4_7", 7), ("8+ Days", "age_8", None))


def execute(filters=None):
	filters = frappe._dict(filters or {})
	as_on = getdate(filters.as_on or nowdate())
	conditions = {"company": filters.company, "date": ["<=", as_on], "status": ["not in", SETTLED]}
	if filters.cost_center:
		conditions["cost_center"] = filters.cost_center
	rows = {}
	for c in frappe.get_list("DCR Cash Close", filters=conditions, order_by="date",
			fields=["cost_center", "date", "amount_due", "cash_deposited"]):
		owed = flt(c.amount_due) - flt(c.cash_deposited)
		if owed <= 0:
			continue
		row = rows.setdefault(c.cost_center, frappe._dict(cost_center=c.cost_center, oldest=c.date, days=0, total=0,
			**{b[1]: 0 for b in BUCKETS}))
		age = (as_on - getdate(c.date)).days
		row.days = max(row.days, age)
		row.total += owed
		bucket = next(b for b in BUCKETS if b[2] is None or age <= b[2])
		row[bucket[1]] += owed
	return get_columns(), sorted(rows.values(), key=lambda r: -r.days)


def get_columns():
	return [
		{"label": _("Branch"), "fieldname": "cost_center", "fieldtype": "Link", "options": "Cost Center", "width": 160},
		{"label": _("Oldest DCR Date"), "fieldname": "oldest", "fieldtype": "Date", "width": 120},
		{"label": _("Oldest (Days)"), "fieldname": "days", "fieldtype": "Int", "width": 100},
		{"label": _("Undeposited"), "fieldname": "total", "fieldtype": "Currency", "width": 130},
	] + [{"label": _(label), "fieldname": fieldname, "fieldtype": "Currency", "width": 110} for label, fieldname, _days in BUCKETS]
