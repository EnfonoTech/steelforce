# steelforce_custom/backoffice/sales_return_draft.py
"""One draft return per invoice (ENFA-94, client request 3 Nov 2026).

A return is often saved as a draft first so a supporting document can be attached, and it is then
easy to start a second one against the same invoice and lose track of the first. The rule: while a
draft Sales Return exists against an invoice, nobody can start or save another draft return against
that same invoice; the message names the draft that is already there, so it can be opened and
finished (or deleted) instead.

Only drafts count. Once the first return is submitted, a further (partial) return may be raised
as before. Submitting is never refused by this rule: if old duplicates exist from before it, the
one that gets submitted leaves the other as the only draft.

Checked in two places, like the return window in sales_return.py:
  1. `guard_one_draft` from `sales_return.make_sales_return` -- before the credit note is built.
  2. `validate_one_draft_return` on Sales Invoice validate -- any draft save, including API saves.

The list view half (draft returns shown as "Return Draft") is public/js/sales_invoice_list.js.
"""

import frappe
from frappe import _
from frappe.utils import cint

RETURN_DOCTYPE = "Sales Invoice"


def other_draft_returns(return_against: str, exclude: str | None = None) -> list[str]:
	"""Names of draft returns already raised against `return_against`, oldest first."""
	if not return_against:
		return []
	filters = {"docstatus": 0, "is_return": 1, "return_against": return_against}
	if exclude:
		filters["name"] = ["!=", exclude]
	return frappe.get_all(RETURN_DOCTYPE, filters=filters, pluck="name", order_by="creation asc")


def _skip() -> bool:
	flags = frappe.flags
	return bool(flags.in_import or flags.in_migrate or flags.in_patch or flags.in_install)


def _links(names: list[str]) -> str:
	return ", ".join(
		frappe.utils.get_link_to_form(RETURN_DOCTYPE, name) for name in names
	)


def _refuse(return_against: str, drafts: list[str]):
	frappe.throw(
		_("A draft return already exists against {0}: {1}.").format(
			frappe.bold(return_against), _links(drafts)
		)
		+ "<br><br>"
		+ _("Only one draft return is allowed per invoice. Open the existing draft and finish it, "
		    "or delete it first."),
		title=_("Draft Return Already Exists"),
	)


def guard_one_draft(source_name: str):
	"""Refuse to build a new return while a draft return against `source_name` exists."""
	if not source_name or _skip():
		return
	drafts = other_draft_returns(source_name)
	if drafts:
		_refuse(source_name, drafts)


def validate_one_draft_return(doc, method=None):
	"""validate on Sales Invoice: a draft return may not sit beside another draft for one invoice."""
	if not cint(doc.get("is_return")) or cint(doc.get("docstatus")) != 0:
		return
	if not doc.get("return_against") or _skip():
		return
	drafts = other_draft_returns(doc.return_against, exclude=None if doc.is_new() else doc.name)
	if drafts:
		_refuse(doc.return_against, drafts)
