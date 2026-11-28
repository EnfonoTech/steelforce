# Copyright (c) 2026, Enfono Technologies and contributors
# For license information, please see license.txt

"""One branch's day closed on the DCR -- see steelforce_custom/backoffice/cash_deposit.py."""

import frappe
from frappe import _
from frappe.model.document import Document


class DCRCashClose(Document):
	def validate(self):
		other = frappe.db.get_value(self.doctype, {"company": self.company, "cost_center": self.cost_center,
			"date": self.date, "name": ["!=", self.name]})
		if other:
			frappe.throw(_("{0} is already closed for {1} in {2}.").format(
				self.cost_center, frappe.format_value(self.date, "Date"), frappe.bold(other)))
