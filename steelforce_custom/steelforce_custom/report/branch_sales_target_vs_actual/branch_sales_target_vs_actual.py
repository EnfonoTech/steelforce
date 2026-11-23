# steelforce_custom/steelforce_custom/report/branch_sales_target_vs_actual/branch_sales_target_vs_actual.py
"""Each branch's monthly target against what it actually sold.

Both this and the sales-person report are one call into steelforce_custom.backoffice.sales_target, so a figure
here can never disagree with the same figure on a card or a chart.
"""

from steelforce_custom.backoffice.sales_target import variance_dataset


def execute(filters=None):
	return variance_dataset(filters, "Branch")
