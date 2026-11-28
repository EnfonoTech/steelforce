# apps/steelforce_custom/steelforce_custom/report/cash_flow_statement_detail/cash_flow_statement_detail.py
"""Cash Flow Statement Detail -- the vouchers behind a figure of the Cash Flow Statement; see
steelforce_custom/backoffice/cash_flow_statement_detail.py."""

from steelforce_custom.backoffice import cash_flow_statement_detail


def execute(filters=None):
	return cash_flow_statement_detail.execute(filters)
