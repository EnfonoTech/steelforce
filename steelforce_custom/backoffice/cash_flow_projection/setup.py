# steelforce_custom/backoffice/cash_flow_projection/setup.py
"""after_migrate: the Planned Pay Date on the Purchase Invoice, which the Projected Cash Flow pays a
bill on instead of its due date when it is set (cash_flow_projection/payables.py)."""

from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

from steelforce_custom.backoffice.cash_flow_projection.engine import PLANNED_PAY_FIELD


def ensure_custom_fields():
	create_custom_fields(
		{
			"Purchase Invoice": [
				{
					"fieldname": PLANNED_PAY_FIELD,
					"label": "Planned Pay Date",
					"fieldtype": "Date",
					"insert_after": "due_date",
					"allow_on_submit": 1,
					"no_copy": 1,
					"description": "When this bill is going to be paid; the Projected Cash Flow uses it instead of the due date.",
				}
			]
		},
		ignore_validate=True,
		update=True,
	)
