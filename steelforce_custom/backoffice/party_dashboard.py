# steelforce_custom/backoffice/party_dashboard.py
"""The Stats row on a Customer / Supplier form (Annual Billing, Total Unpaid) for a party with no invoice.

Core builds the row in `erpnext.accounts.party.get_dashboard_info`, and takes the list of companies from
the party's SUBMITTED Sales / Purchase Invoices only. A party whose balance comes from an opening Journal
Entry or from Payment Entries alone -- every customer / supplier carried over from the old system as an
opening balance -- has no invoice, so the list is empty and the form shows no Stats at all, although the
ledger holds a balance (2026-11-12: Saar Aluminium Company Wll, 196.550 BHD, 0 invoices).

This hook runs after the controller's own `onload` (the controller sets `dashboard_info`, hooks run after
it) and adds one row for each company in which the party has ledger entries but core made no row. Core's
row is kept as it is. The added row reads exactly as core's would for a party that has no billing this
year: Annual Billing 0, and the balance and its label from the same GL Entry sum core uses.

Customer and Supplier both: the supplier's balance has the opposite sign, as in core ("Total Advance
Paid" / "Total Unpaid").
"""

import frappe
from frappe.query_builder.functions import Sum
from frappe.utils import flt


def set_dashboard_info(doc, _method=None):
	"""Customer / Supplier onload: add the Stats row of a company that has ledger entries but no invoice."""
	if doc.is_new() or not doc.name:
		return

	onload = doc.get("__onload") or {}
	info = list(onload.get("dashboard_info") or [])
	covered = {row.get("company") for row in info}

	added = False
	for company, unpaid in ledger_balance_by_company(doc.doctype, doc.name):
		if company not in covered:
			info.append(stats_row(doc.doctype, doc.name, company, unpaid))
			added = True

	if added:
		doc.set_onload("dashboard_info", info)


def ledger_balance_by_company(party_type, party):
	"""[(company, debit - credit)] over the party's live GL Entries, the sum core's Total Unpaid uses."""
	gle = frappe.qb.DocType("GL Entry")
	return (
		frappe.qb.from_(gle)
		.select(gle.company, Sum(gle.debit_in_account_currency) - Sum(gle.credit_in_account_currency))
		.where((gle.party_type == party_type) & (gle.party == party) & (gle.is_cancelled == 0))
		.groupby(gle.company)
	).run()


def stats_row(party_type, party, company, debit_minus_credit):
	"""One dashboard row, shaped like core's (get_dashboard_info) for a company with no billing this year."""
	from erpnext.accounts.party import get_party_account_currency

	unpaid = flt(debit_minus_credit)
	if party_type == "Supplier":
		unpaid = -1 * unpaid

	row = {
		"billing_this_year": 0,
		"currency": get_party_account_currency(party_type, party, company),
		"total_unpaid": unpaid,
		"company": company,
	}

	if unpaid < 0:
		row["balance_label"] = "Total Advance Paid" if party_type == "Supplier" else "Total Advance Received"
		row["balance_amount"] = abs(unpaid)
	else:
		row["balance_label"] = "Total Unpaid"
		row["balance_amount"] = unpaid

	return row
