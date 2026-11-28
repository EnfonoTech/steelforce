# steelforce_custom/backoffice/payment_entry_voucher_gate.py
"""A Pay or Receive Payment Entry must be against a voucher.

ERPNext lets a Payment Entry be saved with an empty References table: the money then lands on the party's account
unallocated, tied to no invoice, order or journal entry. On sft prod that happened 18 times since July (11 Pay to a
Customer, 6 Receive from a Customer, 1 Pay to a Supplier of 17,566.359 BHD) against about 9,300 entries that did name a
voucher, and nothing in the entry says why. The owner asked for it to be refused for every party type.

Refused at save (validate), so it cannot be parked as a draft either. An Internal Transfer has no party and no voucher, so it
is not covered. A row counts only when it names a document (a blank row added and never filled in is not a voucher).

`Back Office Settings > Refuse a Payment Entry with no voucher` turns it off at once, no restart; a switch nobody stored is ON.

A row the person named but gave no Allocated Amount is not a voucher either: ERPNext's own validate deletes every reference row
with a zero or blank allocation before this check runs, so the table reads empty. `note_named_rows` (before_validate) keeps what
was named, so the refusal can say "allocate an amount" instead of "add a row" to someone who can see the row on the form.
"""

import frappe
from frappe import _
from frappe.utils import escape_html

from steelforce_custom.backoffice import switches

SWITCH = "require_voucher_on_payment_entry"
PAYMENT_TYPES = ("Pay", "Receive")
#: the references the person named, as the form sent them (kept on the document's flags)
NAMED_FLAG = "sf_named_voucher_rows"
#: how many named references the message lists before "and N more"
SHOWN = 5


def note_named_rows(doc, method=None):
	"""before_validate on Payment Entry: remember the references the person named, before core drops those with no Allocated Amount."""
	if doc.get("payment_type") not in PAYMENT_TYPES:
		return
	flags = getattr(doc, "flags", None)
	if flags is None:
		return
	flags[NAMED_FLAG] = [(row.get("reference_doctype"), row.get("reference_name")) for row in doc.get("references") or []
		if row.get("reference_name")]


def _named_text(named) -> str:
	shown = ", ".join(frappe.bold(escape_html("%s %s" % (_(doctype or ""), name)).strip()) for doctype, name in named[:SHOWN])
	if len(named) > SHOWN:
		shown += " " + _("and {0} more").format(len(named) - SHOWN)
	return shown


def validate_has_voucher(doc, method=None):
	"""validate on Payment Entry."""
	if doc.get("payment_type") not in PAYMENT_TYPES:
		return
	if any(row.get("reference_name") for row in doc.get("references") or []):
		return
	if not switches.is_on(SWITCH):
		return

	named = (getattr(doc, "flags", None) or {}).get(NAMED_FLAG) or []
	if named:
		# the person did name a voucher: it has no Allocated Amount, so core left it out when saving
		message = _(
			"A %s Payment Entry must be against a voucher. {0} has no Allocated Amount, so it was left out when saving. "
			"Enter the amount in the row's Allocated Amount (up to what is still outstanding on it), or use Get Outstanding "
			"Documents, then save."
		) % _(doc.payment_type)
		frappe.throw(message.replace("{0}", _named_text(named)), title=_("No Amount Allocated"))

	frappe.throw(
		_(
			"A %s Payment Entry must be against a voucher. Add at least one row to the References table "
			"(an invoice, an order or a journal entry) before saving."
		)
		% _(doc.payment_type),
		title=_("No Voucher"),
	)
