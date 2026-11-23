# apps/steelforce_custom/steelforce_custom/report/mis_profit_and_loss/mis_profit_and_loss.py
"""MIS Profit and Loss; see steelforce_custom/backoffice/mis_profit_loss.py."""

from steelforce_custom.backoffice import mis_profit_loss


def execute(filters=None):
	return mis_profit_loss.execute(filters)
