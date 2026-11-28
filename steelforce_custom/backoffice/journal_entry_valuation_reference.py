# steelforce_custom/backoffice/journal_entry_valuation_reference.py
"""A Journal Entry row on an "Expenses Included In Valuation" account names the purchase it is a cost of.

An account of type Expenses Included In Valuation holds a cost that is part of the value of goods (freight, customs,
fuel on a delivery...): it only means something against the purchase it is a cost of. The row says which one in
three fields of its own (made by `ensure_custom_fields` on migrate):

  - Purchase Invoice (`custom_purchase_invoice`): the invoice the cost belongs to. A submitted one.
  - No Purchase Invoice (`custom_no_purchase_invoice`): a tick for a cost with no invoice to name yet (a customs
    charge that arrives before the bill). It costs the person a Commercial No, so a bypass still leaves a trace, and
    the ticked rows can be listed.
  - Commercial No (`custom_commercial_no`): the commercial number of the purchase, free text.

A row passes with a submitted Purchase Invoice; or with the tick and a Commercial No. Nothing else.

They are fields of our own, not core's Reference Type / Reference Name: ERPNext lets a Purchase Invoice be named there
only on the row that is the invoice's own payable (same party, same Credit To account), so the cost row of a
freight or customs journal -- an expense account, no party -- could never carry it (verified: "Party / Account does
not match with Supplier / Credit To"). Core's two fields stay on the row for whoever has a use for them; this rule
does not ask for them.

So a Journal Entry cannot be saved while any row on such an account fails that. The server checks it (this module,
on validate), so no route gets past it; the desk marks the fields required on those rows
(public/js/journal_entry_valuation_reference.js) so the person is asked at the form.

Exempt: a journal core raises and submits itself (`is_system_generated`, see system_entries.py), patches, installs
and migrations, and a data fix that sets `doc.flags.ignore_valuation_reference`. `Back Office Settings > Accounting >
Require a Purchase Invoice or Commercial No on Expenses Included In Valuation` switches the rule off (the field keeps
its first name, `require_reference_on_valuation_accounts`, so a stored choice is kept); a switch nobody stored is ON
(switches.py), so the rule stands on a site that has not migrated the field yet.
"""

import frappe
from frappe import _
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields
from frappe.utils import cint, cstr, escape_html

from steelforce_custom.backoffice import switches

SWITCH = "require_reference_on_valuation_accounts"
ACCOUNT_TYPE = "Expenses Included In Valuation"
INVOICE = "custom_purchase_invoice"
NO_INVOICE = "custom_no_purchase_invoice"
FIELD = "custom_commercial_no"


def ensure_custom_fields():
	"""after_migrate: the three fields on the Journal Entry's account rows, side by side after the Reference Name."""
	create_custom_fields(
		{
			"Journal Entry Account": [
				{
					"fieldname": INVOICE,
					"label": "Purchase Invoice",
					"fieldtype": "Link",
					"options": "Purchase Invoice",
					"insert_after": "reference_name",
					"in_list_view": 1,
					"columns": 2,
					"link_filters": '[["Purchase Invoice","docstatus","=",1]]',
					"description": "The submitted Purchase Invoice this cost belongs to. Required on a row whose account is of "
					"type Expenses Included In Valuation, unless No Purchase Invoice is ticked.",
				},
				{
					"fieldname": NO_INVOICE,
					"label": "No Purchase Invoice",
					"fieldtype": "Check",
					"insert_after": INVOICE,
					"in_list_view": 1,
					"columns": 1,
					"description": "Tick when there is no Purchase Invoice to name. The Commercial No is then required.",
				},
				{
					"fieldname": FIELD,
					"label": "Commercial No",
					"fieldtype": "Data",
					"insert_after": NO_INVOICE,
					"in_list_view": 1,
					"columns": 2,
					"description": "The commercial number of the purchase this cost belongs to. Required when there is no "
					"Purchase Invoice.",
				},
			]
		},
		ignore_validate=True,
	)


def is_required() -> bool:
	"""Is the rule on? A switch nobody stored is ON."""
	return switches.is_on(SWITCH)


def valuation_accounts(names) -> set:
	"""Of these account names, the ones of type Expenses Included In Valuation."""
	codes = sorted({cstr(name) for name in names if name})
	if not codes:
		return set()
	return set(frappe.get_all("Account", filters={"name": ["in", codes], "account_type": ACCOUNT_TYPE}, pluck="name"))


def submitted_invoices(names) -> set:
	"""Of these Purchase Invoice names, the ones that are submitted (a draft can still be deleted, a cancelled one is void)."""
	codes = sorted({cstr(name).strip() for name in names if cstr(name).strip()})
	if not codes:
		return set()
	return set(frappe.get_all("Purchase Invoice", filters={"name": ["in", codes], "docstatus": 1}, pluck="name"))


def problems(doc) -> list:
	"""[(row number, account, what is wrong)] for every row on such an account that names neither a submitted
	Purchase Invoice nor, with No Purchase Invoice ticked, a Commercial No."""
	rows = [row for row in doc.get("accounts") or [] if row.get("account")]
	found = valuation_accounts(row.get("account") for row in rows)
	if not found:
		return []

	on_valuation = [row for row in rows if row.get("account") in found]
	submitted = submitted_invoices(row.get(INVOICE) for row in on_valuation)

	out = []
	for row in on_valuation:
		invoice = cstr(row.get(INVOICE)).strip()
		if invoice:
			if invoice not in submitted:
				what = _("Purchase Invoice {0} is not submitted").format(frappe.bold(escape_html(invoice)))
				out.append((row.get("idx"), row.get("account"), what))
			continue
		if not cint(row.get(NO_INVOICE)):
			out.append(
				(
					row.get("idx"),
					row.get("account"),
					_("a Purchase Invoice is required, or tick No Purchase Invoice and enter the Commercial No"),
				)
			)
		elif not cstr(row.get(FIELD)).strip():
			out.append((row.get("idx"), row.get("account"), _("Commercial No is required when there is no Purchase Invoice")))
	return out


def validate(doc, _method=None):
	"""Journal Entry validate: refuse a row on an Expenses Included In Valuation account that names no purchase."""
	if cint(doc.get("is_system_generated")) or doc.flags.get("ignore_valuation_reference"):
		return
	if frappe.flags.get("in_patch") or frappe.flags.get("in_install") or frappe.flags.get("in_migrate"):
		return
	if not is_required():
		return

	found = problems(doc)
	if not found:
		return

	lines = []
	for idx, account, what in found:
		lines.append(_("Row {0} ({1}): {2}.").format(idx, frappe.bold(escape_html(cstr(account))), what))

	frappe.throw(
		"<p>{}</p><ul>{}</ul>".format(
			_("An {0} account holds a cost that belongs to a purchase. Name that purchase on the row before saving.").format(
				frappe.bold(ACCOUNT_TYPE)
			),
			"".join("<li>{}</li>".format(line) for line in lines),
		),
		title=_("Purchase Required"),
	)


def boot_session(bootinfo):
	"""boot_session: tell the desk whether to mark the fields required (public/js/journal_entry_valuation_reference.js)."""
	bootinfo["sf_je_valuation_reference"] = 1 if is_required() else 0


def clear_boot_cache(doc, _method=None):
	"""Back Office Settings on_update: the desk keeps each user's boot cached, so flipping the switch would otherwise
	show only after they log in again."""

	def on(value):
		return value in (None, "") or bool(cint(value))

	before = doc.get_doc_before_save()
	if before and on(before.get(SWITCH)) == on(doc.get(SWITCH)):
		return
	frappe.cache.delete_key("bootinfo")
