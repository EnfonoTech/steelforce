# Copyright (c) 2026, Enfono Technologies and contributors
# For license information, please see license.txt

"""Projected Cash Flow: expected cash in and out, month by month, for the next 3 to 12 months, from
the Cash Flow Projection Settings -- see steelforce_custom/backoffice/cash_flow_projection/.

Rows: Opening balance, Inflows (cash sales, collections), Total inflows, Outflows (purchases, supplier
payables, fixed expenses and their sub-lines), Total outflows, Net cash flow, Closing balance -- each
month's closing is the next month's opening. Columns: a month each, and a Total.

Two or more scenarios run side by side, a column per month per scenario. With one scenario, a month
that has already closed also shows its Actual and the Variance (actual less projected) on the
totals. A closing balance under the Minimum Cash Balance is a shortfall. Every figure opens
Projected Cash Flow Detail, the documents and amounts behind it.
"""

import frappe
from frappe import _
from frappe.utils import flt

from steelforce_custom.backoffice.cash_flow_projection.common import (
	FIXED, FIXED_SUB_LINES, INFLOW_LINES, OPENING, OUTFLOW_LINES,
)
from steelforce_custom.backoffice.cash_flow_projection.engine import cells, run

SCENARIOS = ("Base", "Best", "Worst")


def scenarios_of(filters) -> list:
	"""The scenarios picked, in Base / Best / Worst order: a list, its JSON, or one name."""
	picked = filters.get("scenario") or []
	if isinstance(picked, str):
		picked = frappe.parse_json(picked) if picked.strip().startswith("[") else [picked]
	return [s for s in SCENARIOS if s in picked] or ["Base"]


def row_layout() -> list:
	"""(key, label, indent, kind, line, sub_line) in report order."""
	rows = [("opening", _(OPENING), 0, "opening", OPENING, None), ("inflows", _("Inflows"), 0, "head", None, None)]
	rows += [("in:" + line, _(line), 1, "line", line, None) for line in INFLOW_LINES]
	rows += [("total_in", _("Total inflows"), 0, "total_in", "Inflows", None), ("outflows", _("Outflows"), 0, "head", None, None)]
	for line in OUTFLOW_LINES:
		rows.append(("out:" + line, _(line), 1, "line", line, None))
		if line == FIXED:
			rows += [("sub:" + sub, _(sub), 2, "line", FIXED, sub) for sub in FIXED_SUB_LINES]
	rows += [("total_out", _("Total outflows"), 0, "total_out", "Outflows", None),
		("net", _("Net cash flow"), 0, "net", None, None), ("closing", _("Closing balance"), 0, "closing", None, None)]
	return rows


def execute(filters=None):
	filters = frappe._dict(filters or {})
	scenarios = scenarios_of(filters)
	compare = len(scenarios) > 1
	results = {sc: run(filters, sc) for sc in scenarios}
	period = results[scenarios[0]].period

	columns = [{"label": _("Particulars"), "fieldname": "label", "fieldtype": "Data", "width": 280}]
	parents = {1: None, 2: "out:" + FIXED}
	data = []
	for key, label, indent, kind, line, sub in row_layout():
		if indent == 1:
			parents[1] = "inflows" if key.startswith("in:") else "outflows"
		data.append(frappe._dict(key=key, label=label, indent=indent, kind=kind, line=line, sub_line=sub,
			parent=parents.get(indent) if indent else None))
	by_key = {r.key: r for r in data}
	shortfalls = []

	for sc in scenarios:
		res = results[sc]
		grid = cells(res.contributions)
		suffix = " · " + _(sc) if compare else ""
		balance = res.opening
		totals = {}
		for i in range(period.horizon):
			col = "{0}_{1}".format(sc.lower(), i)
			columns.append({"label": period.label(i) + suffix, "fieldname": col, "fieldtype": "Currency", "width": 130})
			inflow = sum(grid.get((line, None, i), 0.0) for line in INFLOW_LINES)
			outflow = sum(grid.get((line, None, i), 0.0) for line in OUTFLOW_LINES)
			values = {"opening": balance, "total_in": inflow, "total_out": outflow, "net": inflow - outflow,
				"closing": balance + inflow - outflow}
			for row in data:
				if row.kind == "line":
					row[col] = grid.get((row.line, row.sub_line, i), 0.0)
				elif row.kind in values:
					row[col] = values[row.kind]
				if row.kind not in ("head", "opening", "closing") and row.get(col) is not None:
					totals[row.key] = totals.get(row.key, 0.0) + flt(row[col])
			if values["closing"] < flt(res.min_cash):
				shortfalls.append("{0}{1}".format(period.label(i), suffix))
				by_key["closing"]["shortfall_" + col] = 1
			balance = values["closing"]
			if not compare and i in res.actuals:
				add_actuals(columns, by_key, col, period.label(i), values, res.actuals[i], res.closing_actual.get(i))
		total_col = "{0}_total".format(sc.lower())
		columns.append({"label": _("Total") + suffix, "fieldname": total_col, "fieldtype": "Currency", "width": 140})
		for row in data:
			if row.kind == "opening":
				row[total_col] = res.opening
			elif row.kind == "closing":
				row[total_col] = balance
			elif row.kind != "head":
				row[total_col] = totals.get(row.key, 0.0)
		by_key["closing"]["min_cash_" + sc.lower()] = res.min_cash

	message = None
	if shortfalls:
		message = _("Closing balance under the minimum cash balance in: {0}").format(", ".join(shortfalls))
	summary = [{"label": _("Shortfall Months"), "value": len(shortfalls), "datatype": "Int",
		"indicator": "Red" if shortfalls else "Green"}]
	return columns, data, message, None, summary


def add_actuals(columns, by_key, col, label, projected, actual, closing_actual):
	"""Actual and Variance columns beside a closed month, filled on the total rows."""
	cash_in, cash_out = actual
	actual_values = {"total_in": cash_in, "total_out": cash_out, "net": cash_in - cash_out, "closing": closing_actual}
	columns.append({"label": label + " " + _("Actual"), "fieldname": col + "_act", "fieldtype": "Currency", "width": 120})
	columns.append({"label": label + " " + _("Variance"), "fieldname": col + "_var", "fieldtype": "Currency", "width": 120})
	for kind, value in actual_values.items():
		if value is None:
			continue
		by_key[kind][col + "_act"] = value
		by_key[kind][col + "_var"] = flt(value) - flt(projected[kind])
