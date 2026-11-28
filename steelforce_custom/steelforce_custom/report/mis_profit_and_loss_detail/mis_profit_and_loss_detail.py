# apps/steelforce_custom/steelforce_custom/report/mis_profit_and_loss_detail/mis_profit_and_loss_detail.py
"""MIS Profit and Loss Detail; see steelforce_custom/backoffice/mis_profit_loss_detail.py."""

from steelforce_custom.backoffice import mis_profit_loss_detail


def execute(filters=None):
	return mis_profit_loss_detail.execute(filters)
