# steelforce_custom/backoffice/cash_flow_projection/engine.py
"""Runs every line of the Projected Cash Flow for one scenario, over one company (or one branch of it)
or several companies of one currency (consolidated), and adds up the cells.

A consolidated run is each company's own projection on its own company-level settings, summed. The
companies must share a currency: their figures are not converted.
"""

import frappe
from frappe import _
from frappe.utils import flt, get_first_day, nowdate

from steelforce_custom.backoffice.cash_flow_projection import collections, fixed_expenses, opening, payables, purchases, sales
from steelforce_custom.backoffice.cash_flow_projection.common import Period, branch_scope, load_settings

LINE_MODULES = (sales, collections, purchases, payables, fixed_expenses)
PLANNED_PAY_FIELD = "custom_planned_pay_date"


def context(company, cost_center, scenario, period) -> frappe._dict:
	return frappe._dict(
		company=company,
		currency=frappe.get_cached_value("Company", company, "default_currency"),
		ccs=branch_scope(cost_center),
		s=load_settings(company, cost_center, scenario),
		period=period,
		planned_pay_field=frappe.db.has_column("Purchase Invoice", PLANNED_PAY_FIELD),
	)


def companies_of(filters) -> list:
	if filters.get("consolidated"):
		names = frappe.parse_json(filters.get("companies") or "[]") or []
		if not names:
			frappe.throw(_("Pick the companies to consolidate."))
		currencies = {frappe.get_cached_value("Company", c, "default_currency") for c in names}
		if len(currencies) > 1:
			frappe.throw(_("A consolidated view adds up companies of one currency; these use {0}.").format(
				", ".join(sorted(currencies))))
		return names
	if not filters.get("company"):
		frappe.throw(_("Please choose a company."))
	return [filters.company]


def run(filters, scenario) -> frappe._dict:
	"""{opening, contributions, actuals, closing_actual, min_cash, period} for one scenario."""
	period = Period(filters.get("start_month"), filters.get("horizon") or 6)
	# The projection starts from today's cash and the sales of the months already closed; a start month still
	# to come would have neither (an opening of today's cash, a base of months with no invoices yet).
	if period.start > get_first_day(nowdate()):
		frappe.throw(_("The Start Month cannot be after the current month. To see later months, use a longer horizon."),
			title=_("Start Month"))
	companies = companies_of(filters)
	cost_center = None if filters.get("consolidated") else filters.get("cost_center")
	result = frappe._dict(opening=0.0, contributions=[], actuals={}, closing_actual={}, min_cash=0.0, period=period)
	for company in companies:
		ctx = context(company, cost_center, scenario, period)
		result.opening += opening.opening(ctx)
		result.min_cash += flt(ctx.s.min_cash_balance)
		for module in LINE_MODULES:
			result.contributions += [c for c in module.calculate(ctx) if c.month is not None]
		if filters.get("show_actuals"):
			for i, (cash_in, cash_out) in opening.actuals(ctx).items():
				prev = result.actuals.get(i, (0.0, 0.0))
				result.actuals[i] = (prev[0] + cash_in, prev[1] + cash_out)
				result.closing_actual[i] = result.closing_actual.get(i, 0.0) + sum(
					flt(r.balance) for r in opening.balances(ctx, period.firsts[i + 1] if i + 1 < period.horizon
						else frappe.utils.add_days(period.end, 1)))
		result.setdefault("contexts", []).append(ctx)
	return result


def cells(contributions) -> dict:
	"""{(line, sub_line or None, month): amount}, with each sub-line also added to its line."""
	out = {}
	for c in contributions:
		for key in {(c.line, c.sub_line, c.month), (c.line, None, c.month)}:
			out[key] = out.get(key, 0.0) + flt(c.amount)
	return out
