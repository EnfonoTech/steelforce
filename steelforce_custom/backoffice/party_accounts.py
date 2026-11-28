"""
Party account automation for Customer / Supplier. (Title Case of their names moved to title_case.py.)

Hooked via doc_events in hooks.py:
  Customer → before_save  → create_customer_receivable_account
  Supplier → before_save  → create_supplier_payable_account

Customer: for every Credit Limit row with credit_limit > 0, creates a
Receivable ledger named after the customer under the parent of that row's
company's Default Receivable Account, and links it into the customer's
Default Accounts child table (Party Account) so Sales Invoices use it as
the receivable (debit_to) account.

Supplier: on every save (no credit-limit condition), creates a Payable
ledger under the parent of the company's Default Payable Account and links
it the same way -- in every company the supplier is used in: each company on
its Default Accounts rows that has no account yet, plus the company of the
user saving it (steelforce_custom.backoffice.company.get_user_company). Until 2026-11-26 it was
the site's default company only, so an Oman supplier got a Bahrain ledger.

No explicit commits — everything stays in the party's save transaction,
so a failed save rolls the new account back too.
"""

import frappe
from frappe import _
from frappe.utils import flt


# ── Title Case ────────────────────────────────────────────────────────────────

def apply_title_case(doc, method=None):
	"""Kept for anything still pointing here: the rule, and the ID it also covers, are in title_case.py."""
	from steelforce_custom.backoffice.title_case import title_case_party

	title_case_party(doc, method)


# ── Account auto-creation ─────────────────────────────────────────────────────

def create_customer_receivable_account(doc, method=None):
	"""Receivable ledger per Credit Limit row's company (credit_limit > 0 only)."""
	for row in doc.credit_limits or []:
		if flt(row.credit_limit) <= 0 or not row.company:
			continue
		account = _get_or_create_account(
			doc, row.company, "Receivable", "default_receivable_account"
		)
		if account:
			_link_party_account(doc, row.company, account)


def create_supplier_payable_account(doc, method=None):
	"""Payable ledger per company the supplier is used in, on every Supplier save."""
	for company in _supplier_companies(doc):
		account = _get_or_create_account(doc, company, "Payable", "default_payable_account")
		if account:
			_link_party_account(doc, company, account)


def _supplier_companies(doc):
	"""Companies that need this supplier's own payable ledger.

	A Default Accounts row that already names an account is the company's decision (a shared
	creditors account, say) and is left alone; a row with only the company asks for a ledger.
	The saving user's company is added when the supplier has no row for it -- a supplier raised
	by an Oman user gets an Oman ledger, by a Bahrain user a Bahrain one. A user with no Company
	restriction still lands on the site default company, as before.
	"""
	from steelforce_custom.backoffice.company import get_user_company

	companies, seen = [], set()
	for row in doc.accounts or []:
		if row.company and row.company not in seen:
			seen.add(row.company)
			if not row.account:
				companies.append(row.company)
	user_company = get_user_company()
	if user_company and user_company not in seen:
		companies.append(user_company)
	return companies


# ── Helpers ───────────────────────────────────────────────────────────────────

def _get_or_create_account(doc, company, account_type, default_account_field):
	"""Return the party's ledger for company, creating it if needed."""
	party_name = (doc.get("customer_name") or doc.get("supplier_name") or doc.name).strip()

	existing = frappe.db.get_value(
		"Account", {"account_name": party_name, "company": company}, "name"
	)
	if existing:
		return existing

	default_account = frappe.db.get_value("Company", company, default_account_field)
	parent_account = default_account and frappe.db.get_value(
		"Account", default_account, "parent_account"
	)
	if not parent_account:
		frappe.msgprint(
			_(
				"Company {0} has no Default {1} Account set, so no {1} ledger was "
				"created for {2}. Set it in the Company master."
			).format(frappe.bold(company), _(account_type), frappe.bold(party_name)),
			indicator="orange",
		)
		return None

	currency = doc.get("default_currency") or frappe.db.get_value(
		"Company", company, "default_currency"
	)

	account = frappe.get_doc(
		{
			"doctype": "Account",
			"account_name": party_name,
			"parent_account": parent_account,
			"account_type": account_type,
			"account_currency": currency,
			"company": company,
			"is_group": 0,
		}
	)
	account.flags.ignore_permissions = True
	account.insert(ignore_permissions=True)
	return account.name


def _link_party_account(doc, company, account):
	"""Ensure the party's Default Accounts child table has this company → account row."""
	for row in doc.accounts or []:
		if row.company == company:
			if not row.account:
				row.account = account
			return
	doc.append("accounts", {"company": company, "account": account})
