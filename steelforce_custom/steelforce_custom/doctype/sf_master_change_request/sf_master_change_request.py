# Copyright (c) 2026, Enfono Technologies and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cstr


class SFMasterChangeRequest(Document):
	"""A change to an existing Customer, Supplier, Item or Account, or a new Account, waiting for its approver -- see
	steelforce_custom/backoffice/master_change.py. Decided in the PM Approvals inbox (PM Workflow "Master Change Approval")."""

	#: what a request is made of: nobody edits it afterwards
	PROTECTED = ("request_type", "master_doctype", "master_name", "changes", "change_hash", "requested_by", "requested_on")

	def onload(self):
		"""The Changes as the approver reads them now, whenever the request was made: a picture named in an Attach field shows
		itself (master_change.render_summary). What is stored is not touched; a request whose payload cannot be read shows
		the text it was made with."""
		from steelforce_custom.backoffice.master_change import render_summary

		try:
			payload = frappe.parse_json(self.changes) if self.changes else None
			if payload and self.master_doctype and frappe.db.exists("DocType", self.master_doctype):
				self.summary = render_summary(self.master_doctype, payload)
		except Exception:
			frappe.logger("steelforce_custom").warning("Master change request %s: summary not drawn again", self.name)

	def validate(self):
		self._status_was = None
		if self.is_new():
			return
		before = self.get_doc_before_save()
		if not before:
			return
		moved = before.status != self.status
		for fieldname in self.PROTECTED:
			if cstr(self.get(fieldname)) == cstr(before.get(fieldname)):
				continue
			# approving a creation names the record it made
			if fieldname == "master_name" and moved and self.request_type == "Create" and not before.master_name:
				continue
			# the requester's further saves are added to the request while it waits (master_change._merge_into)
			if fieldname in ("changes", "change_hash") and self.flags.get("merging") and not moved:
				continue
			frappe.throw(_("A change request is decided in the Approvals inbox, not edited."))
		if moved:
			from steelforce_custom.backoffice import master_change

			self._status_was = before.status
			master_change.on_status_change(self, before.status)
		elif cstr(self.decision_note) != cstr(before.decision_note) and not self.flags.get("deciding"):
			frappe.throw(_("A change request is decided in the Approvals inbox, not edited."))

	def on_update(self):
		if self.get("_status_was"):
			from steelforce_custom.backoffice import master_change

			master_change.after_decision(self, self._status_was)

	def on_trash(self):
		if self.status == "Pending":
			frappe.throw(_("A pending change request cannot be deleted: withdraw or reject it first."))
