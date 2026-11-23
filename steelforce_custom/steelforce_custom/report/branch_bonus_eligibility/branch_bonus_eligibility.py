# Copyright (c) 2026, Enfono Technologies and contributors
# For license information, please see license.txt

"""Branch Bonus Eligibility: the client's bonus sheet, worked out from the invoices (steelforce_custom/backoffice/bonus_eligibility.py).

Branch Summary: one row per branch -- eligible sales, target, achieved, bonus %, revenue allowed, the bonus and its
branch / operations shares. Calculation Sheet: one branch, line by line, in the sheet's own order and wording.
The outdoor sales persons and the collection days are picked in the report's filters.
A user held to some branches sees only those.
"""

import frappe
from frappe import _
from frappe.utils import cint, getdate

from steelforce_custom.backoffice.bonus_eligibility import BRANCH_SHARE, OPERATIONS_SHARE, calculate
from steelforce_custom.backoffice.sales_target import allowed_branches

SUMMARY = "Branch Summary"
SHEET = "Calculation Sheet"


def execute(filters=None):
	filters = frappe._dict(filters or {})
	if not (filters.company and filters.from_date and filters.to_date):
		frappe.throw(_("Pick a Company and the period."))
	if getdate(filters.from_date) > getdate(filters.to_date):
		frappe.throw(_("From Date cannot be after To Date."))

	allowed = allowed_branches()
	branches = [filters.branch] if filters.branch else allowed
	if filters.branch and allowed is not None and filters.branch not in allowed:
		frappe.throw(_("You may not see branch {0}.").format(filters.branch), frappe.PermissionError)

	if filters.collection_days not in (None, "") and cint(filters.collection_days) < 0:
		frappe.throw(_("Collected Within (Days) cannot be below 0."))
	# none picked: every Sales Person of the Outdoor type (bonus_eligibility.outdoor_sales_persons)
	outdoor = frappe.parse_json(filters.outdoor_sales_persons) if filters.outdoor_sales_persons else None
	result = calculate(filters.company, filters.from_date, filters.to_date, branches, outdoor, filters.collection_days)
	if filters.view == SHEET:
		if not filters.branch:
			frappe.throw(_("Pick a Branch for the Calculation Sheet."))
		return sheet_columns(), sheet_rows(result.get(filters.branch))
	return summary_columns(), sorted(result.values(), key=lambda r: r.branch)


def summary_columns():
	# "currency" on each row is the company's (BHD), not the site default (SAR)
	money = lambda fieldname, label, width=120: {
		"fieldname": fieldname, "label": label, "fieldtype": "Currency", "options": "currency", "width": width
	}
	return [
		{"fieldname": "branch", "label": _("Branch"), "fieldtype": "Link", "options": "Branch", "width": 120},
		money("net_sales", _("Net Sales")),
		money("outdoor_total", _("Outdoor Sales")),
		money("eligible_sales", _("Eligible Sales")),
		money("target", _("Target")),
		{"fieldname": "achieved", "label": _("Achieved %"), "fieldtype": "Percent", "width": 100},
		{"fieldname": "bonus_percent", "label": _("Bonus %"), "fieldtype": "Float", "precision": 2, "width": 85},
		money("revenue_allowed", _("Revenue Allowed")),
		money("bonus", _("Bonus")),
		money("branch_share", _("Branch {0}%").format(BRANCH_SHARE)),
		money("operations_share", _("Operations {0}%").format(OPERATIONS_SHARE)),
	]


def sheet_columns():
	return [
		{"fieldname": "line", "label": _("Line"), "fieldtype": "Data", "width": 420},
		{"fieldname": "amount", "label": _("Amount"), "fieldtype": "Currency", "options": "currency", "width": 160},
	]


def sheet_rows(b) -> list:
	if not b:
		return []
	days = b.collection_days
	# (label, amount, bold, percent, the line it opens in the Detail report, the sales person it is narrowed to)
	rows = [
		(_("Bonus Eligibility Calculation"), None, 1),
		(_("1. Cash sales"), b.cash_sales, 0, None, "cash_sales"),
		(_("2. Credit sales"), b.credit_sales, 0, None, "credit_sales"),
		(_("3. Less: Credit sales not collected within {0} days").format(days), b.credit_not_collected, 0, None, "credit_not_collected"),
		(_("4. Less: Credit sales pending ({0} days not over yet)").format(days), b.credit_pending, 0, None, "credit_pending"),
		(_("5. Less: Intercompany cash sales"), b.ic_cash, 0, None, "ic_cash"),
		(_("6. Less: Intercompany credit sales"), b.ic_credit, 0, None, "ic_credit"),
		(_("7. Less: Cash sales return"), b.cash_returns, 0, None, "cash_returns"),
		(_("8. Less: Credit sales return"), b.credit_returns, 0, None, "credit_returns"),
		(_("9. Add: Intercompany returns (already out in 5 / 6)"), b.ic_returns, 0, None, "ic_returns"),
		(_("10. Net sales (1 + 2 - 3 - 4 - 5 - 6 - 7 - 8 + 9)"), b.net_sales, 1, None, "net_sales"),
		(_("Outdoor sales:"), None, 0),
	]
	rows += [(f"    {person}", amount, 0, None, "outdoor_total", person) for person, amount in sorted(b.outdoor.items())]
	rows += [
		(_("11. Less: Outdoor sales (total)"), b.outdoor_total, 0, None, "outdoor_total"),
		(_("12. Eligible sales (10 - 11)"), b.eligible_sales, 1, None, "eligible_sales"),
		("", None, 0),
		(_("Revenue Allowed For Bonus"), None, 1),
		(_("1. Cash sales"), b.cash_sales, 0, None, "cash_sales"),
		(_("2. Less: Cash sales return"), b.cash_returns, 0, None, "cash_returns"),
		(_("3. Less: Outdoor sales cash (total)"), b.outdoor_cash, 0, None, "outdoor_cash"),
		(_("4. Add: Cash collected on credit sales excluding VAT (within {0} days)").format(days), b.credit_collected, 0, None, "credit_collected"),
		(_("5. Total revenue allowed for bonus (1 - 2 - 3 + 4)"), b.revenue_allowed, 1, None, "revenue_allowed"),
		("", None, 0),
		(_("Bonus"), None, 1),
		(_("Target"), b.target, 0),
		(_("Target achieved % (eligible sales / target)"), None, 0, f"{b.achieved:.2f}%"),
		(_("Bonus %"), None, 0, f"{b.bonus_percent:g}%"),
		(_("Bonus (revenue allowed x bonus %)"), b.bonus, 1),
		(_("Branch {0}%").format(BRANCH_SHARE), b.branch_share, 0),
		(_("Operations {0}%").format(OPERATIONS_SHARE), b.operations_share, 0),
	]
	out = []
	for row in rows:
		# a percentage goes in its own cell (shown in the Amount column by the formatter), not glued to the label
		out.append({
			"line": row[0], "amount": row[1], "bold": row[2], "currency": b.currency,
			"percent": row[3] if len(row) > 3 else None,
			"line_key": row[4] if len(row) > 4 else None,
			"sales_person": row[5] if len(row) > 5 else None,
			"branch": b.branch,
		})
	return out
