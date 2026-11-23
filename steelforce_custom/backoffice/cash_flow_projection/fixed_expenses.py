# steelforce_custom/backoffice/cash_flow_projection/fixed_expenses.py
"""Line 6, fixed expenses, in its sub-lines:

    Salaries and wages        every active employee's last gross pay (submitted Salary Slip, else the
                              Salary Structure Assignment base), raised by Salary Increment % from
                              its effective month. Drill: department -> employee
    End of service / leave    an employee whose Relieving Date falls in the period: Settlement per
                              Leaver (months of salary), in that month
    Iqama, visa, medical      HR Suite's Work Permit Iqama (iqama / work permit renewal cost, in the
                              expiry month) and Medical Examination (its cost, in the valid-until month)
    Rent                      Cash Flow Fixed Expense rows headed Rent, on their own dates
    Utilities, telephone ...  the other Cash Flow Fixed Expense rows, raised by Expense Inflation %
    Loan, interest, Ijara     Cash Flow Loan Schedule instalments, on their due date
    VAT                       projected output VAT less input VAT of the quarter, in the payment month

A Fixed Expense row on the Avg Last 3 Months basis takes its GL account's average over the three
months before the start.
"""

import frappe
from frappe.utils import add_months, flt, getdate

from steelforce_custom.backoffice.cash_flow_projection.common import (
	FIXED, LOANS, RENEWALS, RENT, RUNNING, SALARIES, SETTLEMENTS, VAT, contribution, projected_sales, scope_sql,
)
from steelforce_custom.backoffice.cash_flow_projection.purchases import projected_purchases

STEP = {"Monthly": 1, "Quarterly": 3, "Annual": 12}


def occurrences(start_date, end_date, frequency, period) -> list:
	"""The projected months a Fixed Expense row pays in."""
	start = getdate(start_date)
	if frequency == "One-off":
		i = period.index(start)
		return [i] if i is not None else []
	step, out, n = STEP.get(frequency, 1), [], 0
	while True:
		day = getdate(add_months(start, n * step))
		if day > period.end or (end_date and day > getdate(end_date)):
			return out
		i = period.index(day)
		if i is not None:
			out.append(i)
		n += 1


def increment_factor(month_first, s) -> float:
	if s.salary_increment_from and getdate(month_first) >= getdate(s.salary_increment_from):
		return 1 + flt(s.salary_increment_pct) / 100
	return 1.0


def vat_due(i, sales, purchases, rate) -> float:
	"""VAT paid in projected month i: output less input VAT on the three months before it (amounts
	include VAT); a refund position pays nothing."""
	share = flt(rate) / (100 + flt(rate)) if rate else 0
	net = sum((sales.get(j, 0) - purchases.get(j, 0)) * share for j in range(i - 3, i))
	return max(net, 0)


def employees(ctx, extra="") -> list:
	params = {"company": ctx.company}
	return frappe.db.sql(
		f"""SELECT e.name, e.employee_name, IFNULL(e.department, '-') AS department, e.relieving_date,
			COALESCE(
				(SELECT ss.base_gross_pay FROM `tabSalary Slip` ss WHERE ss.employee = e.name AND ss.docstatus = 1
					ORDER BY ss.end_date DESC LIMIT 1),
				(SELECT sa.base FROM `tabSalary Structure Assignment` sa WHERE sa.employee = e.name AND sa.docstatus = 1
					ORDER BY sa.from_date DESC LIMIT 1), 0) AS gross
		FROM `tabEmployee` e WHERE e.company = %(company)s AND e.status = 'Active' {extra}
		{scope_sql("e.payroll_cost_center", ctx, params)}""",
		params, as_dict=True)


def salaries(ctx) -> list:
	out = []
	for e in employees(ctx):
		last = ctx.period.index(e.relieving_date) if e.relieving_date else None
		for i, first in enumerate(ctx.period.firsts):
			if last is not None and i > last:
				break
			out.append(contribution(FIXED, i, flt(e.gross) * increment_factor(first, ctx.s), e.department, SALARIES,
				"Employee", e.name, note=e.employee_name))
	return out


def settlements(ctx) -> list:
	months = flt(ctx.s.settlement_salary_months)
	out = []
	for e in employees(ctx, "AND e.relieving_date IS NOT NULL"):
		i = ctx.period.index(e.relieving_date)
		if i is not None and months:
			out.append(contribution(FIXED, i, flt(e.gross) * months, e.department, SETTLEMENTS, "Employee", e.name,
				note="{0}, leaving {1}".format(e.employee_name, e.relieving_date)))
	return out


def renewals(ctx) -> list:
	params = {"company": ctx.company, "from": ctx.period.start, "to": ctx.period.end}
	scope = scope_sql("e.payroll_cost_center", ctx, params)
	rows = frappe.db.sql(
		f"""SELECT 'Iqama' AS kind, w.name, w.employee, e.employee_name, w.iqama_expiry_date AS due, w.iqama_renewal_cost AS cost,
			'Work Permit Iqama' AS doctype
		FROM `tabWork Permit Iqama` w JOIN `tabEmployee` e ON e.name = w.employee
		WHERE w.docstatus = 1 AND w.company = %(company)s AND e.status = 'Active'
			AND w.iqama_expiry_date BETWEEN %(from)s AND %(to)s AND w.iqama_renewal_cost > 0 {scope}
		UNION ALL
		SELECT 'Work permit / visa', w.name, w.employee, e.employee_name, w.work_permit_expiry_date, w.work_permit_renewal_cost,
			'Work Permit Iqama'
		FROM `tabWork Permit Iqama` w JOIN `tabEmployee` e ON e.name = w.employee
		WHERE w.docstatus = 1 AND w.company = %(company)s AND e.status = 'Active'
			AND w.work_permit_expiry_date BETWEEN %(from)s AND %(to)s AND w.work_permit_renewal_cost > 0 {scope}
		UNION ALL
		SELECT 'Medical', m.name, m.employee, e.employee_name, m.valid_until, m.examination_cost, 'Medical Examination'
		FROM `tabMedical Examination` m JOIN `tabEmployee` e ON e.name = m.employee
		WHERE m.docstatus = 1 AND m.company = %(company)s AND e.status = 'Active'
			AND m.valid_until BETWEEN %(from)s AND %(to)s AND m.examination_cost > 0 {scope}""",
		params, as_dict=True)
	return [contribution(FIXED, ctx.period.index(r.due), r.cost, r.kind, RENEWALS, r.doctype, r.name,
		note="{0} ({1}), expires {2}".format(r.employee_name, r.employee, r.due)) for r in rows]


def master_scope(ctx, params) -> str:
	"""A branch run takes the branch's own rows; a company run takes them all."""
	return scope_sql("cost_center", ctx, params)


def gl_average(ctx, account) -> float:
	params = {"company": ctx.company, "account": account, "from": getdate(add_months(ctx.period.start, -3)),
		"to": ctx.period.start}
	total = frappe.db.sql(
		f"""SELECT SUM(debit - credit) FROM `tabGL Entry` WHERE is_cancelled = 0 AND company = %(company)s
		AND account = %(account)s AND posting_date >= %(from)s AND posting_date < %(to)s
		{scope_sql("cost_center", ctx, params)}""", params)[0][0]
	return flt(total) / 3


def fixed_master(ctx) -> list:
	params = {"company": ctx.company}
	rows = frappe.db.sql(
		f"""SELECT name, expense_head, basis, amount, frequency, start_date, end_date, gl_account
		FROM `tabCash Flow Fixed Expense` WHERE disabled = 0 AND company = %(company)s {master_scope(ctx, params)}""",
		params, as_dict=True)
	inflation = 1 + flt(ctx.s.expense_inflation_pct) / 100
	out = []
	for r in rows:
		amount = flt(r.amount) if r.basis == "Fixed Amount" else gl_average(ctx, r.gl_account)
		rent = r.expense_head == "Rent"
		if not rent:
			amount *= inflation
		for i in occurrences(r.start_date, r.end_date, r.frequency, ctx.period):
			out.append(contribution(FIXED, i, amount, "{0} / {1}".format(r.expense_head, r.gl_account),
				RENT if rent else RUNNING, "Cash Flow Fixed Expense", r.name,
				note="{0}, {1}{2}".format(r.frequency, r.basis, "" if rent else ", inflation {0}%".format(flt(ctx.s.expense_inflation_pct)))))
	return out


def loans(ctx) -> list:
	params = {"company": ctx.company, "from": ctx.period.start, "to": ctx.period.end}
	rows = frappe.db.sql(
		f"""SELECT l.name, l.lender, l.loan_type, i.due_date, i.principal, i.interest, i.cheque_no
		FROM `tabCash Flow Loan Schedule` l JOIN `tabCash Flow Loan Instalment` i ON i.parent = l.name
		WHERE l.company = %(company)s AND i.due_date BETWEEN %(from)s AND %(to)s {scope_sql("l.cost_center", ctx, params)}""",
		params, as_dict=True)
	return [contribution(FIXED, ctx.period.index(r.due_date), flt(r.principal) + flt(r.interest),
		"{0} ({1})".format(r.lender, r.loan_type), LOANS, "Cash Flow Loan Schedule", r.name,
		note="Principal {0} + {1} {2}, due {3}".format(flt(r.principal), "profit" if r.loan_type == "Ijara" else "interest",
			flt(r.interest), r.due_date)) for r in rows]


def vat(ctx) -> list:
	if not ctx.s.vat_paid_in or not flt(ctx.s.vat_rate):
		return []
	sales, purchases = projected_sales(ctx), projected_purchases(ctx)
	out = []
	for i, first in enumerate(ctx.period.firsts):
		if first.month in ctx.s.vat_paid_in:
			out.append(contribution(FIXED, i, vat_due(i, sales, purchases, ctx.s.vat_rate), "VAT return", VAT,
				note="Output less input VAT at {0}% on the three months before".format(flt(ctx.s.vat_rate))))
	return out


def calculate(ctx) -> list:
	return [c for part in (salaries, settlements, renewals, fixed_master, loans, vat) for c in part(ctx)
		if c.month is not None and c.amount]

