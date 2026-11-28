# Copyright (c) 2026, Enfono Technologies and contributors
# For license information, please see license.txt

"""Projected Cash Flow Detail: what one figure of Projected Cash Flow is made of -- the same
contributions the report added up, for one line (or sub-line) and one month (or the whole period):
grouped by customer, supplier, supplier group, department, expense head or lender, with the document
each one comes from. Expected cash sales and purchases also list the base-period invoices their
average came from; the opening balance lists the cash and bank accounts.
"""

import frappe
from frappe import _
from frappe.utils import cint, flt

from steelforce_custom.backoffice.cash_flow_projection import opening, purchases, sales
from steelforce_custom.backoffice.cash_flow_projection.common import CASH_SALES, INFLOW_LINES, OPENING, OUTFLOW_LINES, PURCHASES
from steelforce_custom.backoffice.cash_flow_projection.engine import run
from steelforce_custom.steelforce_custom.report.projected_cash_flow.projected_cash_flow import scenarios_of


def execute(filters=None):
	filters = frappe._dict(filters or {})
	line, sub_line = filters.get("line"), filters.get("sub_line")
	if not line:
		return get_columns(), []
	scenario = scenarios_of(frappe._dict(scenario=filters.get("scenario")))[0]
	res = run(filters, scenario)
	period = res.period
	month = cint(filters.month) if str(filters.get("month") or "").strip() != "" else None

	if line == OPENING:
		return get_columns(), [frappe._dict(group=ctx.company, month=period.label(0), ref_doctype="Account",
			ref_name=r.account, note=_("Balance before {0}").format(period.start), amount=flt(r.balance))
			for ctx in res.contexts for r in opening.balances(ctx, period.start)]

	lines = {"Inflows": INFLOW_LINES, "Outflows": OUTFLOW_LINES}.get(line, (line,))
	data = [frappe._dict(group=c.group, month=period.label(c.month), ref_doctype=c.ref_doctype, ref_name=c.ref_name,
		note=c.note, amount=c.amount)
		for c in sorted(res.contributions, key=lambda c: (c.month, c.group or "", c.ref_name or ""))
		if c.line in lines and (not sub_line or c.sub_line == sub_line) and (month is None or c.month == month)]

	# the base the projection was worked out from
	base = {CASH_SALES: sales, PURCHASES: purchases}.get(line)
	if base:
		for ctx in res.contexts:
			data += [frappe._dict(group=r.group, month=_("Base period"), ref_doctype=r.ref_doctype, ref_name=r.ref_name,
				note=_("{0}, {1}").format(r.party, r.posting_date), amount=None, base_amount=flt(r.amount))
				for r in base.drill(ctx, month)]
	return get_columns(bool(base)), data


def get_columns(with_base=False):
	columns = [
		{"label": _("Group"), "fieldname": "group", "fieldtype": "Data", "width": 200},
		{"label": _("Month"), "fieldname": "month", "fieldtype": "Data", "width": 100},
		{"label": _("Document Type"), "fieldname": "ref_doctype", "fieldtype": "Data", "width": 150},
		{"label": _("Document"), "fieldname": "ref_name", "fieldtype": "Dynamic Link", "options": "ref_doctype", "width": 170},
		{"label": _("Detail"), "fieldname": "note", "fieldtype": "Data", "width": 300},
		{"label": _("Amount"), "fieldname": "amount", "fieldtype": "Currency", "width": 130},
	]
	if with_base:
		columns.append({"label": _("Base-period Amount"), "fieldname": "base_amount", "fieldtype": "Currency", "width": 150})
	return columns
