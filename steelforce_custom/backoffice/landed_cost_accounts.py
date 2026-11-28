# apps/steelforce_custom/steelforce_custom/landed_cost_accounts.py
"""Which ledgers a Landed Cost Voucher charge may be posted to -- per company.

Steel Force used to restrict the field with a Property Setter on Landed Cost Taxes and Charges >
expense_account (link filter: descendants of "5101 - Cogs - SFB"). A link filter has no notion of
company, so on a second company (Oman, 2026-11-26) the picker offered nothing at all and import
costs could not be added. The restriction now lives on each Company (Landed Cost Expense Group):

  * company has a group  -> the ledgers under it, in that company;
  * company has none     -> any ledger of that company (ERPNext's own voucher offers every
                            account and only checks the company on save).

`move_link_filter_to_company` (patch) takes the old Property Setter's group, sets it on the company
that owns that account, and deletes the Property Setter.
"""

import json

import frappe
from frappe import _

from steelforce_custom.backoffice.company import LANDED_COST_GROUP_FIELD

PROPERTY_SETTER = "Landed Cost Taxes and Charges-expense_account-link_filters"


@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def expense_account_query(doctype, txt, searchfield, start, page_len, filters):
	company = (filters or {}).get("company")
	if not company:
		return []
	conditions = [["company", "=", company], ["is_group", "=", 0], ["disabled", "=", 0]]
	group = frappe.get_cached_value("Company", company, LANDED_COST_GROUP_FIELD) \
		if frappe.get_meta("Company").has_field(LANDED_COST_GROUP_FIELD) else None
	bounds = group and frappe.db.get_value("Account", group, ["lft", "rgt"], as_dict=True)
	if bounds:
		conditions += [["lft", ">", bounds.lft], ["rgt", "<", bounds.rgt]]
	or_filters = [["name", "like", "%%%s%%" % txt], ["account_name", "like", "%%%s%%" % txt]] if txt else None
	return frappe.get_all("Account", filters=conditions, or_filters=or_filters,
		fields=["name", "account_name"], order_by="lft", limit_start=start, limit_page_length=page_len, as_list=True)


def move_link_filter_to_company():
	"""Patch helper: the old site-wide link filter becomes its company's Landed Cost Expense Group."""
	value = frappe.db.get_value("Property Setter", PROPERTY_SETTER, "value")
	if not value:
		return False
	group = None
	try:
		for f in json.loads(value) or []:
			if len(f) >= 4 and f[2] in ("descendants of", "descendants of (inclusive)"):
				group = f[3]
	except (TypeError, ValueError):
		frappe.log_error(title="Landed cost link filter", message=value)
	company = group and frappe.db.get_value("Account", group, "company")
	if company and frappe.get_meta("Company").has_field(LANDED_COST_GROUP_FIELD) \
			and not frappe.db.get_value("Company", company, LANDED_COST_GROUP_FIELD):
		frappe.db.set_value("Company", company, LANDED_COST_GROUP_FIELD, group, update_modified=False)
	frappe.delete_doc("Property Setter", PROPERTY_SETTER, force=1, ignore_permissions=True)
	frappe.clear_cache(doctype="Landed Cost Voucher")
	return True
