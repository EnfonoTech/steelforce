# steelforce_custom/steelforce_custom/doctype/po_finance_approval_rule/po_finance_approval_rule.py
# Copyright (c) 2026, Enfono Technologies and contributors
# For license information, please see license.txt

"""When a Purchase Order goes to Pending Finance, and who approves it there -- see steelforce_custom/backoffice/po_finance_approval.py.
Saving, renaming or deleting a rule rebuilds the Pending Finance steps of the Purchase Order Approval workflow."""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt


class POFinanceApprovalRule(Document):
	def validate(self):
		if not self.over_max_reorder and not flt(self.grand_total_above):
			frappe.throw(_("Set at least one condition: Over Maximum Reorder Level, or an Order Total Above."))
		if flt(self.grand_total_above) < 0:
			frappe.throw(_("Order Total Above cannot be negative."))
		if self.company and self.branch:
			branch_company = frappe.db.get_value("Branch", self.branch, "company") if frappe.db.has_column("Branch", "company") else None
			if branch_company and branch_company != self.company:
				frappe.throw(_("Branch {0} belongs to {1}, not {2}.").format(self.branch, branch_company, self.company))

	def on_update(self):
		from steelforce_custom.backoffice.po_finance_approval import sync_workflow

		sync_workflow()

	def after_rename(self, old, new, merge=False):
		from steelforce_custom.backoffice.po_finance_approval import sync_workflow

		sync_workflow()

	def on_trash(self):
		if frappe.db.exists("Purchase Order", {"custom_finance_rule": self.name, "docstatus": 0,
				"workflow_state": "Pending Finance"}):
			frappe.throw(_("Purchase Orders are waiting for approval under this rule. Disable it instead."))

	def after_delete(self):
		from steelforce_custom.backoffice.po_finance_approval import sync_workflow

		sync_workflow()
