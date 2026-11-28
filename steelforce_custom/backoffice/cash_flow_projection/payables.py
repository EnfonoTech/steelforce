# steelforce_custom/backoffice/cash_flow_projection/payables.py
"""Line 5, existing supplier payables:

* open Purchase Invoices, the outstanding on their Planned Pay Date, else their due date;
* post-dated cheques issued to suppliers and not yet banked, on the cheque date.

Overdue ones land in the first month or are left out, as the settings say. Drill: supplier -> bill /
cheque.
"""

from frappe.utils import cint

from steelforce_custom.backoffice.cash_flow_projection.collections import open_cheques, open_invoices
from steelforce_custom.backoffice.cash_flow_projection.common import PAYABLES, contribution


def calculate(ctx) -> list:
	out = []
	overdue = cint(ctx.s.include_overdue)
	for r in open_invoices(ctx, "Purchase Invoice", "supplier"):
		i = ctx.period.place(r.due, overdue)
		if i is not None:
			out.append(contribution(PAYABLES, i, r.amount, r.party, ref_doctype="Purchase Invoice", ref_name=r.name,
				note="To pay {0}".format(r.due)))
	for r in open_cheques(ctx, "Pay"):
		i = ctx.period.place(r.due, overdue)
		if i is not None:
			out.append(contribution(PAYABLES, i, r.amount, r.party, ref_doctype="Payment Entry", ref_name=r.name,
				note="Cheque {0} dated {1}".format(r.reference_no or "", r.due)))
	return out
