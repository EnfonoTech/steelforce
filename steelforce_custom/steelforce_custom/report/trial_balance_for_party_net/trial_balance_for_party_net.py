# Copyright (c) 2026, Enfono Technologies and contributors
# For license information, please see license.txt

"""Trial Balance for Party Net: ERPNext's Trial Balance for Party with one Opening and one Closing
column, the way Trial-Balance (Trial Balance Net) reshapes the Trial Balance.

The figures are ERPNext's own -- its execute() runs unchanged, with the same filters -- so this
report ties to the standard Trial Balance for Party to the last digit. Only the Dr / Cr pairs are
folded into one signed figure (see trial_balance.py); a credit balance shows as negative.

Trial-Balance opens it for a debtors or creditors account, and a party here opens its General
Ledger (trial_balance_for_party_net.js).
"""

import frappe

from erpnext.accounts.report.trial_balance_for_party import trial_balance_for_party
from erpnext.accounts.utils import get_currency_precision

from steelforce_custom.steelforce_custom.report.trial_balance.trial_balance import get_columns, net_row


def execute(filters=None):
	columns, data = trial_balance_for_party.execute(frappe._dict(filters or {}))
	precision = get_currency_precision() or 2
	return get_columns(columns), [net_row(row, precision) for row in data]
