# steelforce_custom/backoffice/expiry_defaults.py
# Copyright (c) 2026, Enfono Technologies and contributors
# For license information, please see license.txt

"""The standard expiry rules and who sees them, as a site starts with.

Only master-related dates are standard: Customer and Supplier supporting documents, Item, Employee,
Vehicle, Driver and the hr_suite Iqama, work permit and exit visa records. Dates on transactions (a Quotation's validity, a
Pricing Rule, a Contract, a Batch) are not -- a rule for any of them can still be made on the form.

`seed()` adds only what is missing, by name: a rule or an access somebody has already edited (or
deleted on purpose and re-added under another name) is never touched. A rule whose DocType or fields
this site does not have -- hr_suite's Iqama on a site without hr_suite, say -- is skipped and reported,
so the same list serves every site. It runs once from the migrate patch and again from the
"Add the standard rules" button of the SF Expiry Rule list.

The Customer and Supplier rules are the old reminder (document_expiry.py) moved into the hub, with the
same people (Credit Approval Officer, Accounts Manager) and the same per-row Days Ahead / Grace Days; the bell
rings on milestones, and an expired document rings daily for a week and then weekly until it is renewed.
"""

import json

import frappe

RULE = "SF Expiry Rule"
ACCESS = "SF Expiry Access"

CUSTOMERS = "Customers and Suppliers"
STOCK = "Stock and Items"
FLEET = "Fleet"
STAFF = "Staff"

#: [field, operator, value] filters are written as lists here and stored as JSON text
RULES = [
	{
		"rule_name": "Customer supporting documents", "category": CUSTOMERS, "source_doctype": "Customer",
		"child_table": "custom_supporting_documents", "date_field": "expiry_date", "label_field": "document_type",
		"number_field": "document_number", "title_field": "customer_name",
		"row_filters": [["validate_expiry", "=", 1]], "filters": [["disabled", "=", 0]],
		"days_ahead_field": "days_ahead", "grace_days_field": "grace_days",
	},
	{
		"rule_name": "Supplier supporting documents", "category": CUSTOMERS, "source_doctype": "Supplier",
		"child_table": "custom_supporting_documents", "date_field": "expiry_date", "label_field": "document_type",
		"number_field": "document_number", "title_field": "supplier_name",
		"row_filters": [["validate_expiry", "=", 1]], "filters": [["disabled", "=", 0]],
		"days_ahead_field": "days_ahead", "grace_days_field": "grace_days",
	},
	{
		"rule_name": "Item end of life", "category": STOCK, "source_doctype": "Item", "date_field": "end_of_life",
		"document_label": "End of life", "title_field": "item_name", "number_field": "item_code",
		"filters": [["disabled", "=", 0]], "days_before": 60, "days_after": 30,
	},
	{
		"rule_name": "Vehicle insurance", "category": FLEET, "source_doctype": "Vehicle", "date_field": "end_date",
		"document_label": "Insurance", "title_field": "license_plate", "days_before": 30, "keep_until_renewed": 1,
	},
	{
		"rule_name": "Driving licence", "category": FLEET, "source_doctype": "Driver", "date_field": "expiry_date",
		"document_label": "Driving licence", "title_field": "full_name", "number_field": "license_number",
		"filters": [["status", "=", "Active"]], "days_before": 60, "keep_until_renewed": 1,
		"responsible_field": "employee.user_id", "notify_owner": 1,
	},
	{
		"rule_name": "Employee passport", "category": STAFF, "source_doctype": "Employee", "date_field": "valid_upto",
		"document_label": "Passport", "title_field": "employee_name", "filters": [["status", "=", "Active"]],
		"days_before": 90, "keep_until_renewed": 1, "responsible_field": "user_id", "notify_owner": 1,
	},
	{
		"rule_name": "Employee contract end", "category": STAFF, "source_doctype": "Employee",
		"date_field": "contract_end_date", "document_label": "Contract end", "title_field": "employee_name",
		"filters": [["status", "=", "Active"]], "days_before": 60,
	},
	{
		"rule_name": "Employee documents", "category": STAFF, "source_doctype": "Employee",
		"child_table": "hr_suite_documents", "date_field": "expiry_date", "label_field": "document_type",
		"number_field": "document_no", "title_field": "employee_name", "filters": [["status", "=", "Active"]],
		"row_filters": [["is_current", "=", 1]], "days_before": 90, "keep_until_renewed": 1,
		"responsible_field": "user_id", "notify_owner": 1,
	},
	{
		"rule_name": "Iqama", "category": STAFF, "source_doctype": "Work Permit Iqama", "date_field": "iqama_expiry_date",
		"document_label": "Iqama", "title_field": "employee_name", "number_field": "iqama_number", "days_before": 90,
		"keep_until_renewed": 1, "responsible_field": "employee.user_id", "notify_owner": 1,
	},
	{
		"rule_name": "Work permit", "category": STAFF, "source_doctype": "Work Permit Iqama",
		"date_field": "work_permit_expiry_date", "document_label": "Work permit", "title_field": "employee_name",
		"number_field": "work_permit_number", "days_before": 90, "keep_until_renewed": 1,
		"responsible_field": "employee.user_id", "notify_owner": 1,
	},
	{
		"rule_name": "Exit and re-entry visa", "category": STAFF, "source_doctype": "Work Permit Iqama",
		"date_field": "exit_reentry_expiry_date", "document_label": "Exit / re-entry visa", "title_field": "employee_name",
		"number_field": "exit_reentry_visa_number", "days_before": 30, "responsible_field": "employee.user_id",
		"notify_owner": 1,
	},
]  # fmt: skip

HR_RULES = [
	"Employee passport", "Employee contract end", "Employee documents", "Iqama", "Work permit",
	"Exit and re-entry visa",
]  # fmt: skip

ACCESSES = [
	{
		"access_name": "Accounts and credit team", "roles": ["Credit Approval Officer", "Accounts Manager"],
		"rules": ["Customer supporting documents", "Supplier supporting documents"], "email_digest": 1,
	},
	{
		"access_name": "Stock team", "roles": ["Stock Manager"], "rules": ["Item end of life"],
	},
	{
		"access_name": "Fleet team", "roles": ["Fleet Manager"], "rules": ["Vehicle insurance", "Driving licence"],
	},
	{
		"access_name": "HR team", "roles": ["HR Manager", "HR User"], "rules": HR_RULES, "email_digest": 1,
	},
]  # fmt: skip


def _as_doc(spec) -> dict:
	"""The rule as the document wants it: filters as JSON text, switches defaulted.

	Every standard rule keeps a date listed until it is renewed: a document that expired and was never renewed is
	exactly what the hub is for, so it must not drop out when its grace days run out."""
	doc = {"doctype": RULE, "enabled": 1, "keep_until_renewed": 1, **spec}
	for key in ("filters", "row_filters"):
		if doc.get(key):
			doc[key] = json.dumps(doc[key])
	return doc


def seed() -> dict:
	"""Add the standard rules and accesses this site is missing. Returns what was added and what was skipped."""
	from steelforce_custom.backoffice.expiry_hub import SEEDED_MARK

	added_rules, added_access, skipped = [], [], []
	for spec in RULES:
		name = spec["rule_name"]
		if frappe.db.exists(RULE, name):
			continue
		if not frappe.db.exists("DocType", spec["source_doctype"]):
			skipped.append({"name": name, "reason": f"{spec['source_doctype']} is not on this site"})
			continue
		frappe.db.savepoint("sf_expiry_seed")
		try:
			frappe.get_doc(_as_doc(spec)).insert(ignore_permissions=True)
			added_rules.append(name)
		except Exception as error:
			frappe.db.rollback(save_point="sf_expiry_seed")
			frappe.clear_last_message()
			skipped.append({"name": name, "reason": str(error)[:200]})

	for spec in ACCESSES:
		name = spec["access_name"]
		if frappe.db.exists(ACCESS, name):
			continue
		rules = [r for r in spec["rules"] if frappe.db.exists(RULE, r)]
		roles = [r for r in spec["roles"] if frappe.db.exists("Role", r)]
		if not rules or not roles:
			skipped.append({"name": name, "reason": "none of its rules or roles are on this site"})
			continue
		frappe.get_doc(
			{
				"doctype": ACCESS, "enabled": 1, "access_name": name, "email_digest": spec.get("email_digest", 0),
				"grantees": [{"who_type": "Role", "role": role} for role in roles],
				"rules": [{"rule": rule} for rule in rules],
			}
		).insert(ignore_permissions=True)  # fmt: skip
		added_access.append(name)

	frappe.db.set_default(SEEDED_MARK, "1")
	return {"rules": added_rules, "accesses": added_access, "skipped": skipped}
