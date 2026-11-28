# Copyright (c) 2026, Enfono Technologies and contributors
# For license information, please see license.txt

"""Sales Analytics Extended: ERPNext's Sales Analytics with a Branch filter, a Branch tree type and a drill-down.

Built on the stock report, not beside it: `ExtendedAnalytics` is erpnext's own `Analytics` class with the three
things it lacks --

* the Branch filter (one or more branches; blank for all), applied to every document the stock report reads: the
  documents an Item / Item Group / Order Type figure is built from (`_get_permitted_parent_names`), and the ones a
  Customer / Customer Group / Territory / Project figure is read from (`_parent_filters`);
* "Branch" as a tree type, a row per branch;
* every figure opening Sales Analytics Extended Detail, the documents behind it -- each period column carries its
  own date range (`period_from` / `period_to`) for the link.

Everything else -- the periods, the trees, the chart, the subsidiary companies -- is the stock report's.
"""

import frappe
from frappe import _, scrub
from frappe.utils import add_days, getdate

from erpnext.selling.report.sales_analytics.sales_analytics import Analytics

BRANCH = "Branch"


def execute(filters=None):
	return ExtendedAnalytics(filters).run()


def branches_of(filters) -> list:
	"""The branches picked: a list, its JSON, or one name."""
	picked = filters.get("branch") or []
	if isinstance(picked, str):
		picked = frappe.parse_json(picked) if picked.strip().startswith("[") else [picked]
	return [b for b in picked if b]


class ExtendedAnalytics(Analytics):
	def __init__(self, filters=None):
		super().__init__(filters)
		self.branches = branches_of(self.filters)
		if self.branches and not frappe.get_meta(self.filters.doc_type).has_field("branch"):
			frappe.throw(_("{0} has no Branch to filter on.").format(_(self.filters.doc_type)))

	# ── the Branch filter ───────────────────────────────────────────────────────────────────────────

	def _parent_filters(self, extra=None) -> dict:
		filters = {
			"docstatus": 1,
			"company": ["in", self.filters.company],
			self.date_field: ("between", [self.filters.from_date, self.filters.to_date]),
		}
		if self.branches:
			filters["branch"] = ["in", self.branches]
		filters.update(extra or {})
		return filters

	def _get_permitted_parent_names(self):
		return frappe.get_list(self.filters.doc_type, fields=["name"], filters=self._parent_filters(), pluck="name")

	def _value_field(self):
		return "base_net_total as value_field" if self.filters["value_quantity"] == "Value" else "total_qty as value_field"

	def _opening(self) -> dict:
		return {"is_opening": "No"} if self.filters.doc_type in ["Sales Invoice", "Purchase Invoice", "Payment Entry"] else {}

	def get_sales_transactions_based_on_customers_or_suppliers(self):
		if not self.branches:
			return super().get_sales_transactions_based_on_customers_or_suppliers()
		party = "customer" if self.filters.tree_type == "Customer" else "supplier"
		self.entries = frappe.get_list(self.filters.doc_type,
			fields=[f"{party} as entity", f"{party}_name as entity_name", self._value_field(), self.date_field],
			filters=self._parent_filters(self._opening()))
		self.entity_names = {}
		for d in self.entries:
			self.entity_names.setdefault(d.entity, d.entity_name)

	def get_sales_transactions_based_on_customer_or_territory_group(self):
		if not self.branches or self.filters.tree_type == "Supplier Group":
			return super().get_sales_transactions_based_on_customer_or_territory_group()
		field = "customer_group" if self.filters.tree_type == "Customer Group" else "territory"
		self.entries = frappe.get_list(self.filters.doc_type,
			fields=[f"{field} as entity", self._value_field(), self.date_field],
			filters=self._parent_filters(self._opening()))
		self.get_groups()

	def get_sales_transactions_based_on_project(self):
		if not self.branches:
			return super().get_sales_transactions_based_on_project()
		self.entries = frappe.get_list(self.filters.doc_type,
			fields=["project as entity", self._value_field(), self.date_field],
			filters=self._parent_filters(dict(self._opening(), project=["!=", ""])))

	# ── Branch as a tree type ───────────────────────────────────────────────────────────────────────

	def get_columns(self):
		super().get_columns()
		if self.filters.tree_type == BRANCH:
			self.columns[0].update({"label": _(BRANCH), "options": BRANCH, "fieldtype": "Link"})
		# every period column knows its own dates, for the drill-down
		from_date, to_date = getdate(self.filters.from_date), getdate(self.filters.to_date)
		start = None
		ranges = {}
		for end_date in self.periodic_daterange:
			begin = from_date if start is None else start
			ranges[scrub(self.get_period(end_date))] = (max(begin, from_date), min(getdate(end_date), to_date))
			start = add_days(end_date, 1)
		for column in self.columns:
			if column["fieldname"] in ranges:
				column["period_from"], column["period_to"] = (str(d) for d in ranges[column["fieldname"]])
			elif column["fieldname"] == "total":
				column["period_from"], column["period_to"] = str(from_date), str(to_date)

	def get_data(self):
		if self.filters.tree_type != BRANCH:
			return super().get_data()
		self.entries = frappe.get_list(self.filters.doc_type,
			fields=["branch as entity", self._value_field(), self.date_field],
			filters=self._parent_filters(dict(self._opening(), branch=["in", self.branches] if self.branches else ["is", "set"])))
		# the chart names a line after `entity_name`, which a branch row has none of -- the branch is its own name
		self.entity_names = {d.entity: d.entity for d in self.entries}
		self.get_rows()
