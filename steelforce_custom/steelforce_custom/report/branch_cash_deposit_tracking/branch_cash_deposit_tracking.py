# Copyright (c) 2026, Enfono Technologies and contributors
# For license information, please see license.txt

"""Branch Cash Deposit Tracking: every closed DCR day of a branch -- what it owed the bank, what was
banked, the difference and the status -- with the day's DCR and its deposits one click away. See
steelforce_custom/backoffice/cash_deposit.py."""

from urllib.parse import quote, urlencode

import frappe
from frappe import _
from frappe.utils import escape_html


def execute(filters=None):
	filters = frappe._dict(filters or {})
	conditions = {"company": filters.company, "date": ["between", [filters.from_date, filters.to_date]]}
	if filters.cost_center:
		conditions["cost_center"] = filters.cost_center
	if filters.status:
		conditions["status"] = filters.status
	# frappe.get_list, so a branch user sees their own branch only
	closes = frappe.get_list("DCR Cash Close", filters=conditions, order_by="date desc, cost_center",
		fields=["name", "cost_center", "date", "closing_cash", "previous_undeposited", "cash_float", "amount_to_deposit", "amount_due",
			"cash_deposited", "difference", "status", "days_overdue", "difference_reason"])
	deposits = {}
	for d in frappe.get_all("Branch Cash Deposit Date", filters={"dcr_cash_close": ["in", [c.name for c in closes] or [""]],
			"docstatus": 1}, fields=["dcr_cash_close", "parent"], order_by="parent"):
		deposits.setdefault(d.dcr_cash_close, []).append(d.parent)
	for c in closes:
		c.dcr = dcr_link(filters.company, c.cost_center, c.date)
		c.deposits = ", ".join(f'<a href="/app/branch-cash-deposit/{quote(n)}">{escape_html(n)}</a>'
			for n in deposits.get(c.name, []))
	return get_columns(), closes


def dcr_link(company, cost_center, date):
	query = urlencode({"company": company, "cost_center": cost_center, "from_date": date, "to_date": date})
	return f'<a href="/app/query-report/{quote("SF DCR Report with Deposits")}?{query}">{_("Open DCR")}</a>'


def get_columns():
	return [
		{"label": _("DCR Cash Close"), "fieldname": "name", "fieldtype": "Link", "options": "DCR Cash Close", "width": 140},
		{"label": _("Branch"), "fieldname": "cost_center", "fieldtype": "Link", "options": "Cost Center", "width": 150},
		{"label": _("DCR Date"), "fieldname": "date", "fieldtype": "Date", "width": 100},
		{"label": _("DCR"), "fieldname": "dcr", "fieldtype": "Data", "width": 90},
		{"label": _("Closing Cash"), "fieldname": "closing_cash", "fieldtype": "Currency", "width": 120},
		{"label": _("Fixed Float"), "fieldname": "cash_float", "fieldtype": "Currency", "width": 110},
		{"label": _("Previous Undeposited"), "fieldname": "previous_undeposited", "fieldtype": "Currency", "width": 130},
		{"label": _("Amount to Deposit"), "fieldname": "amount_to_deposit", "fieldtype": "Currency", "width": 130},
		{"label": _("This Day's Cash"), "fieldname": "amount_due", "fieldtype": "Currency", "width": 120},
		{"label": _("Cash Deposited"), "fieldname": "cash_deposited", "fieldtype": "Currency", "width": 120},
		{"label": _("Difference"), "fieldname": "difference", "fieldtype": "Currency", "width": 110},
		{"label": _("Status"), "fieldname": "status", "fieldtype": "Data", "width": 110},
		{"label": _("Days Overdue"), "fieldname": "days_overdue", "fieldtype": "Int", "width": 100},
		{"label": _("Deposits"), "fieldname": "deposits", "fieldtype": "Data", "width": 200},
		{"label": _("Reason"), "fieldname": "difference_reason", "fieldtype": "Data", "width": 200},
	]
