# Copyright (c) 2026, Enfono Technologies and contributors
# For license information, please see license.txt

"""The assumptions behind the Projected Cash Flow report, for one company (or one branch of it) and
one scenario -- see steelforce_custom/backoffice/cash_flow_projection/."""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt

from steelforce_custom.backoffice.cash_flow_projection.common import vat_months


class CashFlowProjectionSettings(Document):
	def validate(self):
		other = frappe.db.get_value(self.doctype, {"company": self.company, "cost_center": self.cost_center or ("is", "not set"),
			"scenario": self.scenario, "name": ["!=", self.name]})
		if other:
			frappe.throw(_("{0} already holds the {1} scenario for {2}.").format(
				frappe.bold(other), self.scenario, self.cost_center or self.company))
		if self.cost_center and frappe.db.get_value("Cost Center", self.cost_center, "company") != self.company:
			frappe.throw(_("{0} is not a cost centre of {1}.").format(self.cost_center, self.company))
		if self.payment_spread:
			total = sum(flt(r.pct) for r in self.payment_spread)
			if abs(total - 100) > 0.001:
				frappe.throw(_("The Supplier Payment Spread adds up to {0}%; it must be 100%.").format(flt(total, 2)))
			if any(r.months_after < 0 for r in self.payment_spread):
				frappe.throw(_("Months After Purchase cannot be negative."))
		for table in ("growth_by_month", "seasonality"):
			months = [r.month for r in self.get(table)]
			if len(months) != len(set(months)):
				frappe.throw(_("{0} names a month twice.").format(self.meta.get_label(table)))
		vat_months(self.vat_payment_months)
