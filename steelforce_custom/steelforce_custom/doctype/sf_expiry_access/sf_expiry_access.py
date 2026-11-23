# steelforce_custom/steelforce_custom/doctype/sf_expiry_access/sf_expiry_access.py
# Copyright (c) 2026, Enfono Technologies and contributors
# For license information, please see license.txt

"""Which roles and people see which expiry rules in the Updates Hub, and how.

The reading is done in steelforce_custom/backoffice/expiry_hub.py; this document only has to be complete and tidy.
"""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint

from steelforce_custom.backoffice import expiry_hub


class SFExpiryAccess(Document):
	def validate(self):
		self.tidy_grantees()
		self.tidy_rules()
		if self.can_snooze:
			days = cint(self.max_snooze_days) or expiry_hub.DEFAULT_MAX_SNOOZE
			self.max_snooze_days = min(max(days, 1), expiry_hub.SNOOZE_CEILING)
		for fieldname in ("visible_within_days", "visible_after_expired_days"):
			if cint(self.get(fieldname)) < 0:
				frappe.throw(_("{0} cannot be negative.").format(_(self.meta.get_label(fieldname))))

	def tidy_grantees(self):
		seen, rows = set(), []
		for row in self.get("grantees"):
			key = (row.who_type, row.role if row.who_type == "Role" else row.user)
			if not key[1]:
				frappe.throw(_("Row {0}: choose the {1}.").format(row.idx, _("role") if row.who_type == "Role" else _("person")))
			if key in seen:
				continue
			seen.add(key)
			# a role row carries no person and the other way round
			if row.who_type == "Role":
				row.user = None
			else:
				row.role = None
			rows.append(row)
		if not rows:
			frappe.throw(_("Name at least one role or person."))
		self.set("grantees", rows)

	def tidy_rules(self):
		seen, rows = set(), []
		for row in self.get("rules"):
			if row.rule and row.rule not in seen:
				seen.add(row.rule)
				rows.append(row)
		self.set("rules", rows)

	def on_update(self):
		expiry_hub.forget_counts()

	def on_trash(self):
		expiry_hub.forget_counts()
