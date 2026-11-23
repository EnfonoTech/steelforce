# Copyright (c) 2026, Enfono Technologies and contributors
# For license information, please see license.txt

"""Cash Deposit Differences: every DCR day banked for less or more than it owed, with the reason
given. See steelforce_custom/backoffice/cash_deposit.py."""

import frappe
from frappe import _


def execute(filters=None):
	filters = frappe._dict(filters or {})
	conditions = ["d.docstatus = 1", "d.company = %(company)s", "d.posting_date BETWEEN %(from_date)s AND %(to_date)s",
		"ABS(r.difference) >= 0.001"]
	if filters.cost_center:
		conditions.append("d.cost_center = %(cost_center)s")
	# the branch user sees the deposits they may read
	allowed = frappe.get_list("Branch Cash Deposit", filters={"company": filters.company}, pluck="name")
	if not allowed:
		return get_columns(), []
	filters["allowed"] = tuple(allowed)
	rows = frappe.db.sql(f"""
		SELECT d.name AS deposit, d.posting_date, d.cost_center, d.slip_no, r.dcr_cash_close, r.date AS dcr_date,
			r.amount_due, r.amount, r.difference, IF(r.difference < 0, 'Short', 'Excess') AS kind, r.reason
		FROM `tabBranch Cash Deposit` d INNER JOIN `tabBranch Cash Deposit Date` r ON r.parent = d.name
		WHERE {" AND ".join(conditions)} AND d.name IN %(allowed)s
		ORDER BY d.posting_date DESC, d.name, r.idx""", filters, as_dict=True)
	return get_columns(), rows


def get_columns():
	return [
		{"label": _("Deposit"), "fieldname": "deposit", "fieldtype": "Link", "options": "Branch Cash Deposit", "width": 140},
		{"label": _("Deposit Date"), "fieldname": "posting_date", "fieldtype": "Date", "width": 100},
		{"label": _("Branch"), "fieldname": "cost_center", "fieldtype": "Link", "options": "Cost Center", "width": 150},
		{"label": _("Slip No"), "fieldname": "slip_no", "fieldtype": "Data", "width": 110},
		{"label": _("DCR Cash Close"), "fieldname": "dcr_cash_close", "fieldtype": "Link", "options": "DCR Cash Close", "width": 140},
		{"label": _("DCR Date"), "fieldname": "dcr_date", "fieldtype": "Date", "width": 100},
		{"label": _("Amount Due"), "fieldname": "amount_due", "fieldtype": "Currency", "width": 120},
		{"label": _("Deposited"), "fieldname": "amount", "fieldtype": "Currency", "width": 120},
		{"label": _("Difference"), "fieldname": "difference", "fieldtype": "Currency", "width": 110},
		{"label": _("Short / Excess"), "fieldname": "kind", "fieldtype": "Data", "width": 100},
		{"label": _("Reason"), "fieldname": "reason", "fieldtype": "Data", "width": 250},
	]
