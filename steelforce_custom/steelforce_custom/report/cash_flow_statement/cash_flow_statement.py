# apps/steelforce_custom/steelforce_custom/report/cash_flow_statement/cash_flow_statement.py
"""Cash Flow Statement, direct or indirect, read from the General Ledger -- see steelforce_custom/backoffice/cash_flow_statement.py."""

from steelforce_custom.backoffice import cash_flow_statement


def execute(filters=None):
	return cash_flow_statement.execute(filters)
