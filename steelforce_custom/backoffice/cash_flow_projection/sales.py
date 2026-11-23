# steelforce_custom/backoffice/cash_flow_projection/sales.py
"""Line 2, expected cash sales -- and the projected sales every other line builds on.

    base       average monthly sales (Sales Invoices, returns netted, VAT included) over the
               Averaging Period: that many full months before the start month, per branch
    projected  base x growth x seasonality, growth compounded month on month
    cash sales projected x Cash Sales %

Drill: branch -> the month -> the base-period invoices the average came from.
"""

import frappe
from frappe.utils import add_months, cint, flt, getdate

from steelforce_custom.backoffice.cash_flow_projection.common import CASH_SALES, contribution, scope_sql


def growth_factor(month_names, general, by_month) -> float:
	"""Compounded growth over the months up to and including the last name in `month_names`: each
	month grows by its own rate from Growth by Month, or the general monthly rate."""
	factor = 1.0
	for name in month_names:
		factor *= 1 + by_month.get(name, general)
	return factor


def projected_amount(base, i, period, s) -> float:
	"""Projected sales of month i from a monthly base. Months before the start are the base itself."""
	if i < 0:
		return flt(base)
	names = [period.month_name(j) for j in range(i + 1)]
	general = flt(s.sales_growth_pct) / 100
	return flt(base) * growth_factor(names, general, s.growth) * (1 + s.season.get(period.month_name(i), 0))


def base_window(ctx):
	months = cint(ctx.s.averaging_months) or 3
	return getdate(add_months(ctx.period.start, -months)), ctx.period.start, months


def base_sales(ctx) -> dict:
	"""{branch: average monthly sales} over the base window."""
	from_date, to_date, months = base_window(ctx)
	params = {"company": ctx.company, "from": from_date, "to": to_date}
	rows = frappe.db.sql(
		f"""SELECT IFNULL(cost_center, '') AS branch, SUM(base_grand_total) AS total FROM `tabSales Invoice`
		WHERE docstatus = 1 AND company = %(company)s AND posting_date >= %(from)s AND posting_date < %(to)s
		{scope_sql("cost_center", ctx, params)} GROUP BY cost_center""",
		params, as_dict=True)
	return {r.branch: flt(r.total) / months for r in rows}


def sales_by_branch(ctx) -> dict:
	"""{branch: {month index: projected sales}} for months -3 .. horizon-1."""
	if ctx.get("_sales") is None:
		ctx._sales = {branch: {i: projected_amount(base, i, ctx.period, ctx.s) for i in range(-3, ctx.period.horizon)}
			for branch, base in base_sales(ctx).items()}
	return ctx._sales


def calculate(ctx) -> list:
	cash = flt(ctx.s.cash_sales_pct) / 100
	out = []
	for branch, months in sales_by_branch(ctx).items():
		for i in range(ctx.period.horizon):
			out.append(contribution(CASH_SALES, i, months[i] * cash, branch or "-",
				note="Projected sales {0} x cash {1}%".format(flt(months[i], 2), flt(ctx.s.cash_sales_pct))))
	return out


def drill(ctx, month) -> list:
	"""The base-period invoices behind the average, for the drill-down."""
	from_date, to_date, _months = base_window(ctx)
	params = {"company": ctx.company, "from": from_date, "to": to_date}
	return frappe.db.sql(
		f"""SELECT IFNULL(cost_center, '-') AS `group`, 'Sales Invoice' AS ref_doctype, name AS ref_name,
			posting_date, customer AS party, base_grand_total AS amount FROM `tabSales Invoice`
		WHERE docstatus = 1 AND company = %(company)s AND posting_date >= %(from)s AND posting_date < %(to)s
		{scope_sql("cost_center", ctx, params)} ORDER BY cost_center, posting_date""",
		params, as_dict=True)

