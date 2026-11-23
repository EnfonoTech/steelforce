# steelforce_custom/backoffice/cash_flow_projection/collections.py
"""Line 3, expected collections:

* open Sales Invoices, the outstanding on their due date;
* customer post-dated cheques still to be banked, on the cheque date;
* projected credit sales (projected sales less the cash share), collected Customer Collection Days
  later, rounded to whole months.

A date before the start month is overdue: it lands in the first month, or is left out when the
settings say so. Drill: customer -> invoice / cheque.

A cheque is a Payment Entry with a cheque Mode of Payment (steelforce_custom/backoffice/pdc_transfer.py): what is left
of it is its amount less what has been banked or returned.
"""

import frappe
from frappe.utils import cint, flt

from steelforce_custom.backoffice.cash_flow_projection.common import COLLECTIONS, contribution, scope_sql
from steelforce_custom.backoffice.cash_flow_projection.sales import sales_by_branch


def month_shift(days) -> int:
	"""Collection days in whole months: 0-14 days the same month, 15-44 the next, and so on."""
	return int((cint(days) + 15) // 30)


def open_invoices(ctx, doctype, party_field) -> list:
	"""Sales / Purchase Invoices with something still outstanding, in company currency, with the date
	they fall due (a Purchase Invoice's Planned Pay Date wins over its due date)."""
	params = {"company": ctx.company, "currency": ctx.currency}
	due = "IFNULL(custom_planned_pay_date, due_date)" if doctype == "Purchase Invoice" and ctx.planned_pay_field else "due_date"
	return frappe.db.sql(
		f"""SELECT name, {party_field} AS party, {due} AS due,
			CASE WHEN IFNULL(party_account_currency, %(currency)s) = %(currency)s THEN outstanding_amount
				ELSE outstanding_amount * conversion_rate END AS amount
		FROM `tab{doctype}` WHERE docstatus = 1 AND company = %(company)s AND outstanding_amount > 0
		{scope_sql("cost_center", ctx, params)}""",
		params, as_dict=True)


def open_cheques(ctx, payment_type) -> list:
	"""Post-dated cheques (received for Receive, issued for Pay) not yet fully banked or returned."""
	from steelforce_custom.backoffice import pdc_transfer as pdc

	modes = pdc.cheque_modes()
	if not modes or not frappe.db.has_column("Payment Entry", pdc.CLEARED_FIELD):
		return []
	amount = "base_received_amount" if payment_type == "Receive" else "base_paid_amount"
	params = {"company": ctx.company, "type": payment_type, "modes": tuple(modes), "done": (pdc.CLEARED, pdc.RETURNED)}
	return frappe.db.sql(
		f"""SELECT name, party, reference_date AS due, reference_no,
			{amount} - IFNULL(`{pdc.CLEARED_FIELD}`, 0) - IFNULL(`{pdc.RETURNED_FIELD}`, 0) AS amount
		FROM `tabPayment Entry` WHERE docstatus = 1 AND company = %(company)s AND payment_type = %(type)s
			AND mode_of_payment IN %(modes)s AND IFNULL(`{pdc.STATUS_FIELD}`, '') NOT IN %(done)s
			AND IFNULL(`{pdc.SOURCE_FIELD}`, '') = ''
		{scope_sql("cost_center", ctx, params)}
		HAVING amount > 0.001""",
		params, as_dict=True)


def calculate(ctx) -> list:
	out = []
	overdue = cint(ctx.s.include_overdue)
	for r in open_invoices(ctx, "Sales Invoice", "customer"):
		i = ctx.period.place(r.due, overdue)
		if i is not None:
			out.append(contribution(COLLECTIONS, i, r.amount, r.party, ref_doctype="Sales Invoice", ref_name=r.name,
				note="Due {0}".format(r.due)))
	for r in open_cheques(ctx, "Receive"):
		i = ctx.period.place(r.due, overdue)
		if i is not None:
			out.append(contribution(COLLECTIONS, i, r.amount, r.party, ref_doctype="Payment Entry", ref_name=r.name,
				note="Cheque {0} dated {1}".format(r.reference_no or "", r.due)))
	credit = 1 - flt(ctx.s.cash_sales_pct) / 100
	shift = month_shift(ctx.s.collection_days)
	# only the projected months' own credit sales: those made before the start are open invoices already
	for branch, months in sales_by_branch(ctx).items():
		for i in range(ctx.period.horizon - shift):
			out.append(contribution(COLLECTIONS, i + shift, months[i] * credit, "Projected credit sales",
				note="Credit sales of {0} ({1}), collected {2} days later".format(
					ctx.period.label(i), branch or "-", cint(ctx.s.collection_days))))
	return out
