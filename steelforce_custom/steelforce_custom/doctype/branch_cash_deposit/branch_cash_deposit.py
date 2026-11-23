# Copyright (c) 2026, Enfono Technologies and contributors
# For license information, please see license.txt

"""Till cash banked by a branch, against one or several closed DCR days -- see
steelforce_custom/backoffice/cash_deposit.py. Submitting it posts the Bank / Cash in Hand Journal Entry; cancelling it
cancels that entry. A day banked for other than it owed needs a reason."""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt, getdate

from steelforce_custom.backoffice.cash_deposit import CLOSE, JE_LINK, branch_configuration, deposited_against, refresh, require_enabled


class BranchCashDeposit(Document):
	def validate(self):
		# saving or submitting a deposit needs the switch; cancelling one never does (on_cancel is not validated)
		require_enabled()
		config = branch_configuration(self.cost_center)
		self.branch = config.branch if config else None
		self.validate_accounts()
		self.validate_dates()

	def validate_accounts(self):
		for fieldname, account_type in (("cash_account", "Cash"), ("bank_account", "Bank")):
			account = frappe.db.get_value("Account", self.get(fieldname), ["account_type", "company", "is_group"], as_dict=True)
			if not account or account.is_group or account.company != self.company or account.account_type != account_type:
				frappe.throw(_("{0} must be a {1} account of {2}.").format(
					frappe.bold(self.meta.get_label(fieldname)), _(account_type), self.company))

	def validate_dates(self):
		if not self.dates:
			frappe.throw(_("Add the DCR days this deposit banks."))
		seen = set()
		total = 0
		for row in self.dates:
			close = frappe.db.get_value(CLOSE, row.dcr_cash_close, ["company", "cost_center", "date", "amount_due"],
				as_dict=True)
			if not close or close.company != self.company or close.cost_center != self.cost_center:
				frappe.throw(_("Row #{0}: {1} is not a closed day of {2}.").format(row.idx, row.dcr_cash_close, self.cost_center))
			if row.dcr_cash_close in seen:
				frappe.throw(_("Row #{0}: {1} is in the deposit twice.").format(row.idx, row.dcr_cash_close))
			seen.add(row.dcr_cash_close)
			if getdate(self.posting_date) < getdate(close.date):
				frappe.throw(_("Row #{0}: cash of {1} cannot be banked before that day.").format(
					row.idx, frappe.format_value(close.date, "Date")))
			if flt(row.amount) <= 0:
				frappe.throw(_("Row #{0}: enter the amount banked.").format(row.idx))
			row.date = close.date
			row.amount_due = max(flt(close.amount_due) - deposited_against(row.dcr_cash_close, exclude=self.name), 0)
			row.difference = flt(row.amount) - flt(row.amount_due)
			if abs(flt(row.difference, 3)) and not (row.reason or "").strip():
				frappe.throw(_("Row #{0}: {1} owes {2} but {3} is banked. Give the reason for the difference.").format(
					row.idx, frappe.format_value(close.date, "Date"), flt(row.amount_due), flt(row.amount)))
			total += flt(row.amount)
		self.total_amount = total

	def on_submit(self):
		je = self.make_journal_entry()
		self.db_set("journal_entry", je.name)
		self.refresh_days()

	def on_cancel(self):
		# the entry this deposit posted links back to it; it is cancelled here, with the deposit
		self.ignore_linked_doctypes = ("GL Entry", "Journal Entry")
		if self.journal_entry and frappe.db.get_value("Journal Entry", self.journal_entry, "docstatus") == 1:
			je = frappe.get_doc("Journal Entry", self.journal_entry)
			je.flags.ignore_permissions = True
			je.flags.from_branch_cash_deposit = True
			je.cancel()
		self.refresh_days()

	def make_journal_entry(self):
		"""Bank Dr / Cash in Hand Cr for the whole deposit, under the branch's cost centre."""
		je = frappe.new_doc("Journal Entry")
		je.update({
			"voucher_type": "Bank Entry",
			"company": self.company,
			"posting_date": self.posting_date,
			"cheque_no": self.slip_no,
			"cheque_date": self.posting_date,
			"user_remark": _("Cash deposit {0} of {1}, slip {2}").format(self.name, self.cost_center, self.slip_no),
			JE_LINK: self.name,
			# posted by the deposit, which is the document a person submits: not routed for approval
			# again (steelforce_custom/backoffice/system_entries.py)
			"is_system_generated": 1,
		})
		row = {"cost_center": self.cost_center}
		if self.branch and frappe.get_meta("Journal Entry Account").has_field("branch"):
			row["branch"] = self.branch
		je.append("accounts", dict(row, account=self.bank_account, debit_in_account_currency=self.total_amount))
		je.append("accounts", dict(row, account=self.cash_account, credit_in_account_currency=self.total_amount))
		je.flags.ignore_permissions = True
		je.insert()
		je.submit()
		return je

	def refresh_days(self):
		for row in self.dates:
			refresh(row.dcr_cash_close)
