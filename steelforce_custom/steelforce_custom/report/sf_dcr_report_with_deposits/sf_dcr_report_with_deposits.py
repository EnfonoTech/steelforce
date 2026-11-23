# Copyright (c) 2026, Enfono Technologies and contributors
# For license information, please see license.txt

"""SF DCR Report with Deposits: DCR Report exactly as it is, with the branch's cash banking added --
see steelforce_custom/backoffice/cash_deposit.py. Kept apart from DCR Report until it is approved, so DCR Report
itself is not touched:

* a Deposited to Bank line among the payments, and that cash taken out of Payments-Petty Cash
  (Approved), where DCR Report counts a deposit's Journal Entry today;
* after Closing Cash Balance, for one branch: Closing Cash, Previous Undeposited, Amount to
  Deposit, Cash Deposited, Difference, Status and, last, Fixed Float -- for the last day of the range.
"""

from frappe import _
from frappe.utils import flt, getdate, strip_html

from steelforce_custom.backoffice.cash_deposit import banked_between, figures, is_enabled
from steelforce_custom.steelforce_custom.report.sf_dcr_report import sf_dcr_report as dcr_report

PETTY_APPROVED = "Payments-Petty Cash (Approved)"
NET_MOVEMENT = "Net Cash Movement"


def execute(filters=None):
	filters = filters or {}
	columns, data = dcr_report.execute(filters)
	if not is_enabled():
		# branch cash banking is switched off: this is DCR Report, exactly
		return columns, data
	cost_center = dcr_report.enforce_user_cost_center(filters.get("cost_center"))
	if not data or not cost_center:
		return columns, data

	company, from_date, to_date = filters.get("company"), getdate(filters["from_date"]), getdate(filters["to_date"])
	width = len(data[0])

	def row(label, income=None, expense=None):
		return ([label, income, expense] + [None] * width)[:width]

	banked = banked_between(company, cost_center, from_date, to_date)
	for i, line in enumerate(data):
		if strip_html(str(line[0])).strip() == PETTY_APPROVED:
			line[2] = flt(line[2]) - banked
		if strip_html(str(line[0])).strip() == NET_MOVEMENT:
			data.insert(i, row(_("Deposited to Bank"), 0, banked))
			break

	bank = figures(company, cost_center, to_date)
	data += [
		row("<b>" + _("Closing Cash") + "</b>", bank.closing_cash),
		row(_("Previous Undeposited"), bank.previous_undeposited),
		row("<b>" + _("Amount to Deposit") + "</b>", bank.amount_to_deposit),
		row(_("Cash Deposited"), bank.cash_deposited),
		row(_("Difference"), bank.difference),
		row(_("Status") + ": <b>" + (_(bank.status) if bank.status else _("Not Closed")) + "</b>"),
		row(_("Fixed Float"), bank.cash_float),
	]
	return columns, data
