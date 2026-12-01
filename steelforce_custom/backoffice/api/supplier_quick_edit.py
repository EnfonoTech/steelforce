# steelforce_custom/backoffice/api/supplier_quick_edit.py
"""Quick Edit Billing Fields for a supplier -- the supplier-side twin of customer_quick_edit.

Opened from the Supplier master and from the Supplier field of a Purchase Order, Purchase Invoice or
Purchase Receipt, so whoever is raising the document can see -- and fix, without leaving it -- what
stops that supplier being bought from or paid. "What blocks" is read from the very rules the gates
run, for an old supplier as much as a new one:

* party_documents (Purchase Order / Receipt / Invoice / supplier payment): a
  supplier created on or after New-Master Rules From needs Payment Terms, a Supporting Documents row
  with its file and a mobile number; ANY supplier without Payment Terms (2026-10-13) or holding an
  expired document marked Financial Implication is refused;
* party_documents.validate_supplier_tax_id: a Company supplier cannot even be saved without a Tax ID;
* supplier_validation (only while Back Office Settings > Enforce Supplier Completeness is on): Tax ID,
  phone, email and an attached document, for every supplier.

Every launch point opens the dialog against a saved Supplier, so an upload is linked to it and made
a Supporting Documents row before the supplier is saved.
"""

from __future__ import annotations

import frappe
from frappe import _
from frappe.utils import cstr

from steelforce_custom.backoffice import site_switches
from steelforce_custom.backoffice.party_contact_cache import party_email_addresses, party_phone_numbers

PARTY = "Supplier"


def _primary(supplier: str, kind: str) -> str | None:
	"""The supplier's own primary Contact / Address link, else the first one linked to it."""
	primary = frappe.db.get_value(PARTY, supplier, "supplier_primary_" + kind.lower())
	if primary:
		return primary
	return frappe.db.get_value("Dynamic Link", {"parenttype": kind, "link_doctype": PARTY, "link_name": supplier},
		"parent")


def _expired_text(row) -> str:
	parts = [row.document_type, row.document_number or "", _("expired on"), frappe.format_value(row.expiry_date, "Date")]
	return " ".join(p for p in parts if p)


def blocking(doc) -> frappe._dict:
	"""What stops this supplier being bought from or paid, by the rules the gates run."""
	from steelforce_custom.backoffice import party_documents as pd
	from steelforce_custom.backoffice import supplier_validation as sv

	applies = pd.is_governed(doc) and pd.is_new_master(doc)
	enforced = sv.enforcement_enabled()
	items = []
	if applies:
		items += pd.missing_details(doc, after_insert=True)
	# old suppliers too (a new one's are already named above; the duplicate is dropped below)
	items += pd.missing_payment_terms(doc)
	if not any("Supporting Document" in i for i in items):
		items += pd.missing_document(doc)
	if doc.get("supplier_type") == "Company" and not cstr(doc.get("tax_id")).strip() and not pd.completeness_exempt(doc):
		items.append(_("Tax ID"))
	if enforced:
		items += sv.missing_supplier_details(doc.name)
	seen, unique = set(), []
	for item in items:
		if item not in seen:
			seen.add(item)
			unique.append(item)
	rows = bool(pd.attached_rows(doc))
	return frappe._dict(
		applies=applies,
		missing=unique,
		expired=[_expired_text(r) for r in pd.expired_financial_rows(PARTY, doc.name)],
		has_document_row=rows,
		enforced=enforced,
		needs_document=bool(not pd.documents_exempt(doc) and ((applies and not rows) or pd.missing_document(doc)
			or (enforced and not sv.has_attachment(doc.name)))),
	)


@frappe.whitelist()
def get_quick_edit_data(supplier: str) -> dict:
	"""Current values and what blocks billing right now."""
	from steelforce_custom.backoffice import party_documents as pd

	from steelforce_custom.backoffice import master_change as mc

	frappe.has_permission(PARTY, "read", doc=supplier, throw=True)
	# the supplier as the person's own waiting request will leave it: its Payment Terms and Supporting Document are not asked again
	own = mc.own_request_applied(PARTY, supplier)
	doc = own or frappe.get_doc(PARTY, supplier)
	phones = party_phone_numbers(PARTY, supplier)
	emails = party_email_addresses(PARTY, supplier)
	address = _primary(supplier, "Address")
	state = blocking(doc)
	# somebody else's request is waiting: the dialog stays at what is saved, and SHOWS what that request already supplies
	supplies = None
	foreign = None if own else mc.foreign_request_applied(PARTY, supplier)
	if foreign:
		note, applied = foreign
		after = blocking(applied)
		supplies = dict(note,
			covered=[item for item in state.missing if item not in after.missing],
			requested=mc.supplied_by(applied, doc, {"tax_id": "tax_id", "cr": pd.CR_FIELD, "payment_terms": "payment_terms"}))
	mobile = cstr(doc.get("custom_mobile_no")).strip() or cstr(doc.get("mobile_no")).strip() or (phones[0] if phones else "")
	email = cstr(doc.get("email_id")).strip() or (emails[0] if emails else "")
	# Mobile and Email are mandatory on every supplier; for an older one the purchase gates do not
	# yet refuse without them, so they are listed apart from "blocking"
	named = " ".join(state.missing).lower()
	required = []
	# a Govt supplier (a ministry) has no mobile or email to give
	if not pd.contact_exempt(doc):
		if not mobile and "mobile" not in named and "phone" not in named:
			required.append(_("Mobile Number"))
		if not email and "email" not in named:
			required.append(_("Email"))
	# an older supplier's purchases are not refused without a CR (a new one's are: it is in `blocking`), but no
	# save of it goes through without one (party_documents.validate_supplier_cr)
	if pd.missing_cr(doc) and "cr number" not in named and not (supplies and "cr" in supplies["requested"]):
		required.append(_("CR Number"))
	data = {
		"waiting": mc.waiting_note(PARTY, supplier),
		"supplier_name": doc.supplier_name,
		"supplier_type": doc.supplier_type,
		"is_company": doc.supplier_type == "Company",
		# Govt and W/O VAT suppliers are not asked for a Tax ID, Payment Terms or a document (party_documents)
		"completeness_exempt": pd.completeness_exempt(doc),
		"tax_id_required": doc.supplier_type == "Company" and not pd.completeness_exempt(doc),
		"tax_id": doc.get("tax_id"),
		# a supplier with a Tax ID carries its CR (party_documents.needs_cr)
		"cr_required": pd.needs_cr(doc),
		# the Other Supplier group holds no CR (party_documents.CR_EXEMPT_SUPPLIER_GROUPS)
		"cr_exempt": pd.cr_exempt(doc),
		"cr": doc.get(pd.CR_FIELD),
		"payment_terms": doc.get("payment_terms"),
		"mobile": mobile,
		"email": email,
		"required_missing": required,
		"address_line1": frappe.db.get_value("Address", address, "address_line1") if address else "",
		"address_city": frappe.db.get_value("Address", address, "city") if address else "",
		"rules_apply": state.applies,
		# the dialog marks Payment Terms with the asterisk exactly when a rule asks for it
		"payment_terms_required": pd.payment_terms_required(PARTY) and not pd.completeness_exempt(doc),
		"has_document_row": state.has_document_row,
		"enforced": state.enforced,
		"needs_document": state.needs_document,
		# what the waiting request of somebody else supplies is shown apart (waiting_supplies), not as blocking
		"blocking": [item for item in state.missing if item not in (supplies or {}).get("covered", ())],
		"waiting_supplies": supplies,
		"expired": state.expired,
		"rules_on": True,
	}
	return data if site_switches.supplier_rules_on() else rules_off(data)


def rules_off(data: dict) -> dict:
	"""The supplier master rules are switched off in Back Office Settings: nothing blocks purchases or payments and
	nothing in the dialog is required, so the dialog says so instead of naming what the switched-off rules would ask for."""
	data.update(blocking=[], expired=[], required_missing=[], tax_id_required=False, cr_required=False, cr_exempt=True,
		payment_terms_required=False, rules_apply=False, needs_document=False, rules_on=False)
	if data.get("waiting_supplies"):
		data["waiting_supplies"]["covered"] = []
	return data


@frappe.whitelist()
def save_quick_edit_data(supplier: str, values) -> dict:
	"""Write back what the dialog exposed. Contact and Address are saved on their own, so a supplier
	save that is still refused (say, a duplicate Tax ID) does not throw away a fixed phone number."""
	frappe.has_permission(PARTY, "write", doc=supplier, throw=True)
	frappe.flags.sf_quick_edit = True  # the person is in the dialog: master_change does not point them to it
	if isinstance(values, str):
		values = frappe.parse_json(values)
	values = frappe._dict(values or {})
	result = {"saved": True, "warnings": []}

	attachment = cstr(values.get("attachment")).strip()
	if attachment:
		_link_attachment(supplier, attachment)

	mobile, email = cstr(values.get("mobile")).strip(), cstr(values.get("email")).strip()
	if mobile or email:
		_save_contact(supplier, mobile, email)
	line1, city = cstr(values.get("address_line1")).strip(), cstr(values.get("address_city")).strip()
	if line1 or city:
		_save_address(supplier, line1, city)

	tax_id, terms = cstr(values.get("tax_id")).strip(), cstr(values.get("payment_terms")).strip()
	cr = cstr(values.get("cr")).strip()
	if mobile or tax_id or cr or terms or attachment:
		from steelforce_custom.backoffice.party_documents import CR_FIELD

		doc = frappe.get_doc(PARTY, supplier)
		if mobile and doc.meta.has_field("custom_mobile_no"):
			doc.custom_mobile_no = mobile
		if tax_id:
			doc.tax_id = tax_id
		if cr:
			doc.set(CR_FIELD, cr)
		if terms:
			doc.payment_terms = terms
		if attachment:
			from steelforce_custom.backoffice.party_documents import TABLE, dialog_document_row

			doc.append(TABLE, dialog_document_row(PARTY, values.get("document_type") or "Commercial Registration",
				values.get("document_number"), values.get("expiry_date"), attachment))
		try:
			doc.save()
		except frappe.ValidationError as e:
			result["warnings"].append(str(e))
			# the throw already queued its own popup text; the warning carries it instead
			frappe.clear_messages()
	return result


def _save_contact(supplier: str, mobile: str, email: str) -> None:
	name = _primary(supplier, "Contact")
	if name:
		contact = frappe.get_doc("Contact", name)
	else:
		contact = frappe.new_doc("Contact")
		contact.first_name = frappe.db.get_value(PARTY, supplier, "supplier_name") or supplier
		contact.append("links", {"link_doctype": PARTY, "link_name": supplier})
	if mobile:
		contact.set("phone_nos", [])
		contact.append("phone_nos", {"phone": mobile, "is_primary_phone": 1, "is_primary_mobile_no": 1})
	if email:
		contact.set("email_ids", [])
		contact.append("email_ids", {"email_id": email, "is_primary": 1})
	contact.save(ignore_permissions=True)
	if not frappe.db.get_value(PARTY, supplier, "supplier_primary_contact"):
		frappe.db.set_value(PARTY, supplier, "supplier_primary_contact", contact.name)


def _save_address(supplier: str, line1: str, city: str) -> None:
	name = _primary(supplier, "Address")
	if name:
		address = frappe.get_doc("Address", name)
	else:
		address = frappe.new_doc("Address")
		address.address_title = frappe.db.get_value(PARTY, supplier, "supplier_name") or supplier
		address.address_type = "Billing"
		# the supplier's own country, else the user's company's (was "Bahrain")
		from steelforce_custom.backoffice.company import company_country

		address.country = frappe.db.get_value(PARTY, supplier, "country") or company_country()
		address.append("links", {"link_doctype": PARTY, "link_name": supplier})
	if line1:
		address.address_line1 = line1
	if city:
		address.city = city
	address.save(ignore_permissions=True)
	if not frappe.db.get_value(PARTY, supplier, "supplier_primary_address"):
		frappe.db.set_value(PARTY, supplier, "supplier_primary_address", address.name)


def _link_attachment(supplier: str, file_url: str) -> None:
	"""The dialog's upload lands unattached; it belongs to this supplier."""
	name = frappe.db.get_value("File", {"file_url": file_url}, "name")
	if name:
		frappe.db.set_value("File", name, {"attached_to_doctype": PARTY, "attached_to_name": supplier})
