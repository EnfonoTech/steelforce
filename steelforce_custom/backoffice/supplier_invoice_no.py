# steelforce_custom/backoffice/supplier_invoice_no.py
"""Supplier Invoice No (Purchase Invoice.bill_no) takes no spaces.

Core's uniqueness check (Accounts Settings > Check Supplier Invoice Number Uniqueness) compares the
number exactly, so ` 2610010619940` or `2610010 619940` is not the same number as `2610010619940`
and the same supplier invoice could be entered twice. Rather than guess which spacing the supplier
meant, no space is accepted anywhere in the field: not at either end, not inside, not a tab, a
non-breaking space or a zero-width one.

The form refuses the space key and strips what is pasted (public/js/supplier_invoice_no.js); this is
the check that holds whatever way the invoice arrives (form, import, API). Saved invoices keep
their number: only a save or submit of an invoice that still has a space is refused, and a draft
corrected here is then judged by core's uniqueness check like any other number.
"""

import re

import frappe
from frappe import _
from frappe.utils import cstr

#: any whitespace (including the non-breaking space) and the zero-width characters that look like none
SPACES = re.compile(r"[\s​‌‍﻿]")


def has_space(value) -> bool:
	return bool(SPACES.search(cstr(value)))


def strip_spaces(value) -> str:
	return SPACES.sub("", cstr(value))


def require_no_spaces(doc, _method=None):
	"""Purchase Invoice before_validate: refuse a Supplier Invoice No with a space in it."""
	flags = frappe.flags
	if flags.in_patch or flags.in_install or flags.in_migrate:
		return
	value = doc.get("bill_no")
	if has_space(value):
		frappe.throw(
			_("Supplier Invoice No cannot contain spaces: '{0}'. Remove them, so that the same supplier "
				"invoice cannot be entered twice under two spellings.").format(cstr(value)),
			title=_("Supplier Invoice No"),
		)
