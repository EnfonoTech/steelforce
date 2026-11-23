# steelforce_custom/backoffice/cash_flow_projection/purchases.py
"""Line 4, expected purchases: projected sales x Purchases % of Sales, paid

* the Cash Purchases % share in the month of purchase,
* the rest over the following months by the Supplier Payment Spread (e.g. 30 / 40 / 20 / 10).

Only the projected months' own purchases: those made before the start are open Purchase Invoices
already (line 5). The amount is shared out by supplier group in proportion to the base-period
purchases. Drill: supplier group -> the base-period purchases.
"""

import frappe
from frappe.utils import flt

from steelforce_custom.backoffice.cash_flow_projection.common import PURCHASES, contribution, projected_sales, scope_sql
from steelforce_custom.backoffice.cash_flow_projection.sales import base_window


def payment_schedule(amount, cash_pct, spread) -> list:
	"""[(months after the purchase, amount)]: the cash share at 0, the credit share by the spread."""
	cash = flt(amount) * flt(cash_pct)
	out = [(0, cash)] if cash else []
	credit = flt(amount) - cash
	return out + [(after, credit * pct) for after, pct in spread]


def group_shares(ctx) -> dict:
	"""{supplier group: share of the base-period purchases}; one 'All suppliers' share when none."""
	from_date, to_date, _months = base_window(ctx)
	params = {"company": ctx.company, "from": from_date, "to": to_date}
	rows = frappe.db.sql(
		f"""SELECT IFNULL(s.supplier_group, '-') AS grp, SUM(pi.base_grand_total) AS total
		FROM `tabPurchase Invoice` pi LEFT JOIN `tabSupplier` s ON s.name = pi.supplier
		WHERE pi.docstatus = 1 AND pi.company = %(company)s AND pi.posting_date >= %(from)s AND pi.posting_date < %(to)s
		{scope_sql("pi.cost_center", ctx, params)} GROUP BY s.supplier_group HAVING total > 0""",
		params, as_dict=True)
	total = sum(flt(r.total) for r in rows)
	return {r.grp: flt(r.total) / total for r in rows} if total else {"All suppliers": 1.0}


def projected_purchases(ctx) -> dict:
	"""{month index: projected purchases} for months -3 .. horizon-1 (VAT needs the earlier ones)."""
	pct = flt(ctx.s.purchase_pct_of_sales) / 100
	return {i: amount * pct for i, amount in projected_sales(ctx).items()}


def calculate(ctx) -> list:
	out = []
	shares = group_shares(ctx)
	cash = flt(ctx.s.cash_purchase_pct) / 100
	purchases = projected_purchases(ctx)
	for i in range(ctx.period.horizon):
		for after, amount in payment_schedule(purchases.get(i, 0), cash, ctx.s.spread):
			if i + after >= ctx.period.horizon:
				continue
			for grp, share in shares.items():
				out.append(contribution(PURCHASES, i + after, amount * share, grp,
					note="{0} of the purchases of {1}".format("Cash" if not after else "{0} month(s) credit".format(after),
						ctx.period.label(i))))
	return out


def drill(ctx, month) -> list:
	from_date, to_date, _months = base_window(ctx)
	params = {"company": ctx.company, "from": from_date, "to": to_date}
	return frappe.db.sql(
		f"""SELECT IFNULL(s.supplier_group, '-') AS `group`, 'Purchase Invoice' AS ref_doctype, pi.name AS ref_name,
			pi.posting_date, pi.supplier AS party, pi.base_grand_total AS amount
		FROM `tabPurchase Invoice` pi LEFT JOIN `tabSupplier` s ON s.name = pi.supplier
		WHERE pi.docstatus = 1 AND pi.company = %(company)s AND pi.posting_date >= %(from)s AND pi.posting_date < %(to)s
		{scope_sql("pi.cost_center", ctx, params)} ORDER BY s.supplier_group, pi.posting_date""",
		params, as_dict=True)
