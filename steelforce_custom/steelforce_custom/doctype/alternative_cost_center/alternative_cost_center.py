# steelforce_custom/steelforce_custom/doctype/alternative_cost_center/alternative_cost_center.py
# Copyright (c) 2026, Enfono Technologies and contributors
# For license information, please see license.txt

from frappe.model.document import Document


class AlternativeCostCenter(Document):
	"""A cost centre that a voucher can be charged to IN ADDITION to its own (steelforce_custom/backoffice/alternative_cost_center.py).

	ERPNext does not let a Cost Center be an Accounting Dimension, so every cost centre of every company has
	a mirror here, kept in step by steelforce_custom; this master is the accounting dimension, which is what makes
	the choice travel from the voucher row to the General Ledger entry."""

	pass
