# steelforce_custom/steelforce_custom/doctype/sf_expiry_rule/sf_expiry_rule.py
# Copyright (c) 2026, Enfono Technologies and contributors
# For license information, please see license.txt

"""Where an expiry date lives and how long before and after it matters.

What the rule finds, who sees it and how it reaches them is decided in steelforce_custom/backoffice/expiry_hub.py.
The checks here only make sure a rule points at fields that exist, so a typo is caught on save and
not on the day the hub is opened.
"""

import frappe
from frappe.model.document import Document
from frappe.utils import cstr

from steelforce_custom.backoffice import expiry_hub


class SFExpiryRule(Document):
	def validate(self):
		self.rule_name = cstr(self.rule_name).strip()
		for fieldname in ("child_table", "date_field", "title_field", "label_field", "number_field",
				"days_ahead_field", "grace_days_field", "responsible_field"):
			self.set(fieldname, cstr(self.get(fieldname)).strip())
		if not self.child_table:
			# a row filter and a row's own window belong to a table
			self.row_filters = None
		expiry_hub.check_rule(self)
		if not self.title_field:
			# the DocType's own title, so a card names the record and not its ID
			self.title_field = frappe.get_meta(self.source_doctype).title_field or ""
		if not self.responsible_field:
			self.notify_owner = 0

	def on_update(self):
		expiry_hub.forget_counts()

	def on_trash(self):
		expiry_hub.forget_counts()
