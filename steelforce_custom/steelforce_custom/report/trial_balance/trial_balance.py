# Copyright (c) 2026, Enfono Technologies and contributors
# For license information, please see license.txt

"""Trial-Balance (was Trial Balance Net): ERPNext's Trial Balance with one Opening and one Closing column.

The figures are ERPNext's own -- its execute() runs unchanged, with the same filters -- so this
report always ties to the standard Trial Balance to the last digit, and any fix to that report
reaches this one. Only the columns are reshaped:

    Opening (Dr), Opening (Cr)  ->  Opening = Opening (Dr) - Opening (Cr)
    Debit, Credit               ->  unchanged
    Closing (Dr), Closing (Cr)  ->  Closing = Closing (Dr) - Closing (Cr)

so a credit balance shows as a negative figure.

A debtors or creditors account opens Trial Balance for Party Net, its parties for that account,
instead of the General Ledger (trial_balance.js): a Receivable or Payable account that parties
post to and that is no single party's own account (a Customer's or Supplier's Accounts table), or a
group of them. Each such row carries the party type to open it with (`party_type`, not a column):
Customer for Receivable, Supplier for Payable. A party's own account, one no party has posted to, a
group that mixes the two types or holds other accounts too: the General Ledger, as before.

Exclude Zero Balance Accounts leaves out an account whose Closing is 0, as Trial Balance for Party
does a party; a group stays while any account under it is still shown, so the tree keeps its shape.
The totals are core's and do not change.
"""

import frappe
from frappe import _
from frappe.utils import flt

from erpnext.accounts.report.trial_balance import trial_balance
from erpnext.accounts.utils import get_currency_precision

NET_COLUMNS = (
	("opening", "Opening", "opening_debit", "opening_credit"),
	("closing", "Closing", "closing_debit", "closing_credit"),
)


PARTY_TYPES = {"Receivable": "Customer", "Payable": "Supplier"}


def execute(filters=None):
	columns, data = trial_balance.execute(filters)
	precision = get_currency_precision() or 2
	party_types = account_party_types(frappe._dict(filters or {}).company)
	for row in data:
		if row and party_types.get(row.get("account")):
			row["party_type"] = party_types[row["account"]]
	data = [net_row(row, precision) for row in data]
	if frappe._dict(filters or {}).get("exclude_zero_balance_accounts"):
		data = drop_zero_balances(data)
	return get_columns(columns), data


def drop_zero_balances(rows) -> list:
	"""The rows without the accounts that close at 0. Children come after their parent, so walking
	from the bottom knows, at each group, whether any account under it is still shown. The blank
	spacer and the quoted Total row are not accounts and stay."""
	shown_under = set()
	keep = []
	for row in reversed(rows):
		account = row.get("account") if row else None
		if account and not str(account).startswith("'"):
			if not flt(row.get("closing")) and account not in shown_under:
				continue
			if row.get("parent_account"):
				shown_under.add(row["parent_account"])
		keep.append(row)
	return keep[::-1]


def account_party_types(company) -> dict:
	"""Account -> the party type of the parties it holds: Customer for Receivable, Supplier for
	Payable. A ledger gets one when parties of that type have posted to it and it is not one party's
	own account; a group when every ledger under it is of that one type and, together, more than one
	party has posted to them."""
	if not company:
		return {}
	accounts = frappe.get_all("Account", filters={"company": company},
		fields=["name", "parent_account", "is_group", "account_type"])
	parent = {a.name: a.parent_account for a in accounts}
	parties = account_parties(company)
	own_accounts = set(frappe.get_all("Party Account", filters={"company": company}, pluck="account"))
	# group -> the party types of the ledgers under it (None for a ledger that is neither), and their parties
	kinds_under, parties_under = {}, {}
	types = {}
	for a in accounts:
		if a.is_group:
			continue
		kind = PARTY_TYPES.get(a.account_type)
		posted = parties.get((a.name, kind), set()) if kind else set()
		if posted and a.name not in own_accounts:
			types[a.name] = kind
		ancestor = parent.get(a.name)
		while ancestor:
			kinds_under.setdefault(ancestor, set()).add(kind)
			parties_under.setdefault(ancestor, set()).update(posted)
			ancestor = parent.get(ancestor)
	for group, kinds in kinds_under.items():
		if len(kinds) == 1 and None not in kinds and len(parties_under[group]) > 1:
			types[group] = next(iter(kinds))
	return types


def account_parties(company) -> dict:
	"""(account, party type) -> the parties that have posted to that account."""
	out = {}
	for account, party_type, party in frappe.db.sql(
		"""SELECT DISTINCT account, party_type, party FROM `tabGL Entry`
		WHERE company = %s AND is_cancelled = 0 AND party_type IN %s AND IFNULL(party, '') != ''""",
		(company, tuple(PARTY_TYPES.values())),
	):
		out.setdefault((account, party_type), set()).add(party)
	return out


def net_row(row, precision):
	"""Fold each Dr / Cr pair into one signed figure; the blank spacer row stays blank."""
	if not row:
		return row
	for fieldname, _label, debit, credit in NET_COLUMNS:
		if debit in row or credit in row:
			# rounded, and `or 0.0`: a balance that nets to nothing is 0, not a -0.000 float residue
			row[fieldname] = flt(flt(row.pop(debit, 0)) - flt(row.pop(credit, 0)), precision) or 0.0
	return row


def get_columns(columns):
	"""ERPNext's columns, with each Dr / Cr pair replaced by its one net column, in place."""
	pairs = {debit: (fieldname, label) for fieldname, label, debit, _credit in NET_COLUMNS}
	credits = {credit for *_rest, credit in NET_COLUMNS}
	out = []
	for col in columns:
		if col["fieldname"] in credits:
			continue
		if col["fieldname"] in pairs:
			fieldname, label = pairs[col["fieldname"]]
			col = dict(col, fieldname=fieldname, label=_(label), width=140)
		out.append(col)
	return out
