# steelforce_custom/backoffice/cash_flow_projection/common.py
"""What every line of the Projected Cash Flow shares: the months, the settings, the branch scope and
the shape of a figure.

Each line module returns *contributions*: one dict per source document or computed amount, saying
which line (and sub-line) it belongs to, which projected month (0 = the start month) and how much.
The report adds them up per cell; its drill-down lists the same contributions for one cell, so a
figure and its drill-down can never disagree.
"""

import calendar
from datetime import date

import frappe
from frappe import _
from frappe.utils import add_months, cint, flt, get_first_day, getdate

MONTH_NAMES = [calendar.month_abbr[m] for m in range(1, 13)]

# lines, in report order
OPENING = "Opening balance"
CASH_SALES = "Expected cash sales"
COLLECTIONS = "Expected collections"
PURCHASES = "Expected purchases"
PAYABLES = "Existing supplier payables"
FIXED = "Fixed expenses"
INFLOW_LINES = (CASH_SALES, COLLECTIONS)
OUTFLOW_LINES = (PURCHASES, PAYABLES, FIXED)

# sub-lines of Fixed expenses, in report order
SALARIES = "Salaries and wages"
SETTLEMENTS = "End of service / leave settlements"
RENEWALS = "Iqama, visa, medical renewals"
RENT = "Rent"
RUNNING = "Utilities, telephone, transport, vehicle"
LOANS = "Loan instalments, interest, Ijara"
VAT = "VAT"
FIXED_SUB_LINES = (SALARIES, SETTLEMENTS, RENEWALS, RENT, RUNNING, LOANS, VAT)

SETTINGS = "Cash Flow Projection Settings"


def contribution(line, month, amount, group, sub_line=None, ref_doctype=None, ref_name=None, note=None):
	return frappe._dict(line=line, sub_line=sub_line, month=month, amount=flt(amount), group=group,
		ref_doctype=ref_doctype, ref_name=ref_name, note=note)


class Period:
	"""The projected months: `horizon` calendar months from the month of `start`."""

	def __init__(self, start, horizon):
		self.start = get_first_day(getdate(start))
		self.horizon = cint(horizon)
		if not 3 <= self.horizon <= 12:
			frappe.throw(_("The horizon is 3 to 12 months."))
		self.firsts = [getdate(add_months(self.start, i)) for i in range(self.horizon)]
		self.end = getdate(add_months(self.start, self.horizon)) - date.resolution  # last day of the last month

	def index(self, day):
		"""The projected month a date falls in, or None outside the period (before or after)."""
		if not day:
			return None
		day = getdate(day)
		if day < self.start or day > self.end:
			return None
		return (day.year - self.start.year) * 12 + day.month - self.start.month

	def place(self, day, include_overdue):
		"""Where a dated receivable or payable lands: its month; a date before the start is overdue and
		lands in the first month, or nowhere when overdue items are left out."""
		if day and getdate(day) < self.start:
			return 0 if include_overdue else None
		return self.index(day)

	def label(self, i):
		first = self.firsts[i]
		return "%s %s" % (MONTH_NAMES[first.month - 1], first.year)

	def month_name(self, i):
		"""Jan..Dec of projected month i (negative i reaches back before the start)."""
		return MONTH_NAMES[getdate(add_months(self.start, i)).month - 1]


def vat_months(value) -> set:
	"""'Jan,Apr,Jul,Oct' -> {1, 4, 7, 10}."""
	months = set()
	for part in (value or "").replace(" ", "").split(","):
		if not part:
			continue
		if part.title() not in MONTH_NAMES:
			frappe.throw(_("{0} is not a month; write them as Jan, Apr, Jul, Oct.").format(part))
		months.add(MONTH_NAMES.index(part.title()) + 1)
	return months


def load_settings(company, cost_center, scenario) -> frappe._dict:
	"""The settings for this company and scenario: the branch's own when it has them, else the
	company's."""
	name = None
	if cost_center:
		name = frappe.db.get_value(SETTINGS, {"company": company, "cost_center": cost_center, "scenario": scenario})
	if not name:
		name = frappe.db.get_value(SETTINGS, {"company": company, "cost_center": ("is", "not set"), "scenario": scenario})
	if not name:
		frappe.throw(_("There are no {0} settings for the {1} scenario of {2}. Create them first.").format(
			SETTINGS, scenario, cost_center or company), title=_("Settings Missing"))
	doc = frappe.get_cached_doc(SETTINGS, name)
	s = frappe._dict(doc.as_dict())
	s.growth = {r.month: flt(r.growth_pct) / 100 for r in doc.growth_by_month}
	s.season = {r.month: flt(r.adjustment_pct) / 100 for r in doc.seasonality}
	s.spread = [(cint(r.months_after), flt(r.pct) / 100) for r in doc.payment_spread] or [(1, 1.0)]
	s.vat_paid_in = vat_months(doc.vat_payment_months)
	return s


def branch_scope(cost_center) -> tuple:
	"""The cost centres a branch filter covers (the branch and everything under it); None for all."""
	if not cost_center:
		return None
	from steelforce_custom.backoffice.cash_flow import cost_centers

	return tuple(cost_centers(cost_center))


def scope_sql(column, ctx, params) -> str:
	"""' AND <column> IN %(ccs)s' for a branch run, '' for a whole company."""
	if not ctx.ccs:
		return ""
	params["ccs"] = ctx.ccs
	return f" AND {column} IN %(ccs)s"


def projected_sales(ctx) -> dict:
	"""{month index: projected sales} for the whole scope, months -3 .. horizon-1 (the months before
	the start are the base average, for the VAT of the quarter the first payment covers)."""
	from steelforce_custom.backoffice.cash_flow_projection.sales import sales_by_branch

	totals = {}
	for _branch, months in sales_by_branch(ctx).items():
		for i, amount in months.items():
			totals[i] = totals.get(i, 0) + amount
	return totals
