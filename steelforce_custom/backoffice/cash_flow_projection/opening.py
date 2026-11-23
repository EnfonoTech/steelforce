# steelforce_custom/backoffice/cash_flow_projection/opening.py
"""Line 1, the opening balance -- every Cash and Bank account's ledger balance at the start date --
and the actuals the report sets beside a projection for a month that has closed.

A post-dated cheque sits in its holding account until it is banked (steelforce_custom/backoffice/pdc_transfer.py);
those accounts are left out, the cheques are counted on their dates under collections / payables.
Moving money between two of the company's own cash and bank accounts is no inflow or outflow, so the
Internal Transfers are left out of the actuals. Drill: account.
"""

import frappe
from frappe.utils import flt, getdate

from steelforce_custom.backoffice.cash_flow_projection.common import scope_sql


def accounts(ctx) -> tuple:
	from steelforce_custom.backoffice.cash_flow import money_accounts, pdc_accounts

	return tuple(set(money_accounts(ctx.company)) - pdc_accounts(ctx.company)) or ("",)


def balances(ctx, as_before) -> list:
	"""[{account, balance}] of the cash and bank accounts on the day before `as_before`."""
	params = {"company": ctx.company, "accounts": accounts(ctx), "before": getdate(as_before)}
	return frappe.db.sql(
		f"""SELECT account, SUM(debit - credit) AS balance FROM `tabGL Entry`
		WHERE is_cancelled = 0 AND company = %(company)s AND account IN %(accounts)s AND posting_date < %(before)s
		{scope_sql("cost_center", ctx, params)} GROUP BY account HAVING ABS(balance) > 0.001""",
		params, as_dict=True)


def opening(ctx) -> float:
	return sum(flt(r.balance) for r in balances(ctx, ctx.period.start))


def actuals(ctx) -> dict:
	"""{month index: (cash in, cash out)} for the projected months that have already closed."""
	today = getdate(frappe.utils.nowdate())
	closed = [i for i, first in enumerate(ctx.period.firsts) if (first.year, first.month) < (today.year, today.month)]
	if not closed:
		return {}
	params = {"company": ctx.company, "accounts": accounts(ctx), "from": ctx.period.start,
		"to": ctx.period.firsts[closed[-1]]}
	rows = frappe.db.sql(
		f"""SELECT YEAR(g.posting_date) AS y, MONTH(g.posting_date) AS m, SUM(g.debit) AS cash_in, SUM(g.credit) AS cash_out
		FROM `tabGL Entry` g
		LEFT JOIN `tabPayment Entry` pe ON g.voucher_type = 'Payment Entry' AND pe.name = g.voucher_no
		WHERE g.is_cancelled = 0 AND g.company = %(company)s AND g.account IN %(accounts)s
			AND g.posting_date >= %(from)s AND g.posting_date <= LAST_DAY(%(to)s)
			AND IFNULL(pe.payment_type, '') != 'Internal Transfer'
		{scope_sql("g.cost_center", ctx, params)} GROUP BY y, m""",
		params, as_dict=True)
	by_month = {(r.y, r.m): (flt(r.cash_in), flt(r.cash_out)) for r in rows}
	return {i: by_month.get((ctx.period.firsts[i].year, ctx.period.firsts[i].month), (0.0, 0.0)) for i in closed}
