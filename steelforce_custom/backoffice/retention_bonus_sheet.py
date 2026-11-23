# steelforce_custom/backoffice/retention_bonus_sheet.py
"""The Branch Bonus Eligibility calculation sheet, shown on the Retention Bonus form.

HR picks the branch and the period on the bonus (custom fields below); the form shows the same sheet the
report's Calculation Sheet view shows -- built by the same code (bonus_eligibility.calculate and the report's
sheet_rows), so the two can never disagree. The branch's 70% share is offered as the Bonus Amount.

Outdoor sales persons are not picked here, and the collection days are the report's default (60).
"""

import frappe
from frappe import _
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields
from frappe.utils import escape_html, fmt_money, getdate

from steelforce_custom.backoffice.bonus_eligibility import calculate, get_currency_precision
from steelforce_custom.backoffice.sales_target import allowed_branches
from steelforce_custom.steelforce_custom.report.branch_bonus_eligibility.branch_bonus_eligibility import sheet_rows

DOCTYPE = "Retention Bonus"


def ensure_custom_fields():
	"""after_migrate: the branch, the period and the sheet on the Retention Bonus."""
	create_custom_fields(
		{
			DOCTYPE: [
				{
					"fieldname": "custom_bonus_calculation_section",
					"label": "Bonus Calculation",
					"fieldtype": "Section Break",
					"insert_after": "currency",
					"collapsible": 1,
				},
				{
					"fieldname": "custom_bonus_branch",
					"label": "Branch",
					"fieldtype": "Link",
					"options": "Branch",
					"insert_after": "custom_bonus_calculation_section",
				},
				{
					"fieldname": "custom_bonus_column_break",
					"fieldtype": "Column Break",
					"insert_after": "custom_bonus_branch",
				},
				{
					"fieldname": "custom_bonus_from_date",
					"label": "From Date",
					"fieldtype": "Date",
					"insert_after": "custom_bonus_column_break",
				},
				{
					"fieldname": "custom_bonus_to_date",
					"label": "To Date",
					"fieldtype": "Date",
					"insert_after": "custom_bonus_from_date",
				},
				{
					# its own section, so the sheet spans the form instead of sitting in one column
					"fieldname": "custom_bonus_sheet_section",
					"fieldtype": "Section Break",
					"insert_after": "custom_bonus_to_date",
				},
				{
					"fieldname": "custom_bonus_sheet",
					"label": "Calculation Sheet",
					"fieldtype": "HTML",
					"insert_after": "custom_bonus_sheet_section",
				},
			]
		},
		ignore_validate=True,
	)


@frappe.whitelist()
def get_sheet(company: str, branch: str, from_date: str, to_date: str) -> dict:
	"""{"html": the sheet, "branch_share": the branch's share of the bonus} for one branch and period."""
	frappe.has_permission(DOCTYPE, "read", throw=True)
	if not (company and branch and from_date and to_date):
		return {"html": "", "branch_share": 0}
	if getdate(from_date) > getdate(to_date):
		frappe.throw(_("From Date cannot be after To Date."))
	allowed = allowed_branches()
	if allowed is not None and branch not in allowed:
		frappe.throw(_("You may not see branch {0}.").format(branch), frappe.PermissionError)

	line = calculate(company, from_date, to_date, [branch]).get(branch)
	if not line:
		return {"html": f"<p class='text-muted'>{_('No sales and no target for {0} in this period.').format(escape_html(branch))}</p>", "branch_share": 0}
	return {"html": render(sheet_rows(line)), "branch_share": line.branch_share}


#: Desk theme variables, so the sheet follows light and dark mode
CELL = "padding: 8px 12px; border-bottom: 1px solid var(--border-color);"
BAND = "background: var(--gray-100); color: var(--text-color); font-weight: 600;"
TOTAL = "background: var(--subtle-fg); font-weight: 600;"


def render(rows) -> str:
	"""The sheet as a full-width table: figures without a symbol (the currency is in the header, so an Arabic
	symbol can never flip a figure), section titles on a grey band, totals on a lighter one."""
	currency = next((r.get("currency") for r in rows if r.get("currency")), "")
	precision = get_currency_precision(currency)
	# fmt_money without a format falls back to the SYSTEM number format (2 decimals), whatever the precision
	number_format = frappe.db.get_value("Currency", currency, "number_format", cache=True) if currency else None
	body = []
	for row in rows:
		label, amount = row["line"], row["amount"]
		if not label:
			continue  # the blank spacer rows: the grey section bands separate the sections
		if amount is None and not row.get("percent"):
			if row["bold"]:  # a section title
				body.append(f"<tr><td colspan='2' style='{CELL}{BAND}'>{escape_html(label)}</td></tr>")
			else:  # "Outdoor sales:", the heading of the per-person lines below it
				body.append(f"<tr><td colspan='2' style='{CELL} color: var(--text-muted);'>{escape_html(label)}</td></tr>")
			continue
		value = escape_html(row["percent"]) if row.get("percent") else fmt_money(amount, precision=precision, format=number_format)
		indent = "padding-left: 32px;" if label.startswith("    ") else ""
		style = TOTAL if row["bold"] else ""
		body.append(
			f"<tr style='{style}'><td style='{CELL}{indent}'>{escape_html(label.strip())}</td>"
			f"<td style='{CELL} text-align: right; white-space: nowrap; font-variant-numeric: tabular-nums;'>"
			f"<span dir='ltr'>{value}</span></td></tr>"
		)
	return (
		"<div style='border: 1px solid var(--border-color); border-radius: var(--border-radius-md, 8px); overflow: hidden;'>"
		"<table dir='ltr' style='width: 100%; border-collapse: collapse; font-size: var(--text-md, 13px);'>"
		f"<thead><tr style='{BAND}'><th style='{CELL} text-align: left;'>{escape_html(_('Description'))}</th>"
		f"<th style='{CELL} text-align: right; width: 200px;'>{escape_html(_('Amount ({0})').format(currency))}</th></tr></thead>"
		f"<tbody>{''.join(body)}</tbody></table></div>"
	)
