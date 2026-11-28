# steelforce_custom/backoffice/master_approval.py
"""Approval of a Customer, Supplier or Item before it can be bought from, sold to, sold or bought.

The approval itself runs on permission_manager's PM Workflow engine -- one workflow per master
("Customer Approval", "Supplier Approval", "Item Approval"), whose state lives in the master's own
`custom_approval_status`:

    Draft --Send for Approval--> Pending Approval --Approve--> Approved
                                                  --Reject---> Rejected --Send for Approval--> ...

Anyone who can open the master sends it; a Customer Approver (or Credit Approval Officer), a Supplier
Approver or an Item Master Approver approves or rejects it from the form or the Approvals page, with
PM's inbox, reminders, history and bulk approval. What is sf_trading's own:

* **Requirements.** A master cannot be sent for approval, nor approved, while it lacks what the other
  master rules ask of it (`missing_requirements`): a credit customer's Payment Terms, two contact
  numbers, an email and an attached supporting document; a customer's phone, CR (B2B) and document (VAT
  registered); a supplier's Payment Terms, supporting document, mobile, email, address and Tax ID (the
  Supplier Group exemptions of party_documents hold). An Item needs approval only.
* **The gate.** A Sales Order, Delivery Note or Sales Invoice refuses a customer, and a Purchase Order,
  Purchase Receipt, Purchase Invoice or supplier payment refuses a supplier, that the approval covers and
  has not approved; every item row is held to the same (`validate_master_approval_at_transaction`).
  Quotations, Supplier Quotations and Material Requests stay open: they come before anything is
  committed. Returns, opening entries and internal (inter-company) parties stand aside.
* **Customers: credit customers only, for now.** The approval covers a Customer only while it carries a
  Customer Credit Limit above zero (`has_credit_limit`); every other customer is used as before and gets no
  workflow buttons or inbox entry.
* **An older customer that turns credit.** The save that gives an existing customer its first credit limit
  puts it back to a Draft (`hold_for_approval`): from then on it is covered like a new master, held to the
  same details and supporting document (party_documents.is_new_master reads `comes_under_approval`), and
  refused on orders, deliveries and invoices until it is sent for approval and approved. A customer already
  approved through the approval keeps that approval when its limit is raised or re-added.
* **Who is covered.** A master created at or after Back Office Settings > Approval Applies to Masters
  Created From (set the first time this is migrated). An older master is covered only when Strict
  Validation is ticked -- it then needs an approval like a new one -- or when it is itself waiting for
  approval or rejected (the credit customers that were Pending Verification carry over that way).
  "Approved" means approved through this approval: `custom_approved_on` is stamped, so a customer the
  earlier credit-customer approval marked Approved is not taken for one under Strict Validation. An
  approver approves the older masters in bulk from their list (`approve_masters`).
* **Bypass.** A System Manager, or a role / user on Back Office Settings > Allowed to Bypass Master
  Approval, may bypass a master from its form or list, new or old, with a reason: the master is then
  usable at once, and the requirement gates of the other modules (documents, contacts, Payment Terms)
  stand aside for it too (`is_master_bypassed`). An expired document that carries a Financial
  Implication still blocks.

* **One approval, by the route.** The first approver of a Customer depends on its route (`approval_route`, stamped on
  the master in `custom_approval_route`): a credit customer (a credit limit above zero) goes to a Credit Approval
  Officer, a B2B customer (a VAT number on file, only while Back Office Settings > B2B Customer Approval is ticked) to a
  Sales Manager, Branch Head or Customer Approver; credit wins when a customer is both. A Supplier goes to a Supplier Approver, a
  stock Item to an Item Master Approver and an Item that is not a stock item (a service, an expense) to an Accounts Approver
  (owner, 2026-11-17). Their Approve makes the master Approved; their Reject sends it back to be corrected.
* **A change goes back through it.** An approved master (or an older one the approval covers) whose save changes
  anything the approval cares about -- every field and table except the status fields, the disabled / frozen flags,
  the Credit Limits table and what the system writes -- goes back to a Draft in that save (`hold_edited_master`),
  and is usable again once it is sent and approved again. A disabled / frozen save, and a Credit Limits edit, pass as
  before.

Each master is switched on in Back Office Settings > Customer, Supplier and Item Approval; the
workflows answer permission_manager's applicability hook (`workflow_applicability`), so a master the
approval does not cover shows no workflow buttons and gets no inbox entry.
"""

from __future__ import annotations

import contextlib

import frappe
from frappe import _
from frappe.utils import cint, cstr, flt, get_datetime, now_datetime

from steelforce_custom.backoffice import switches
from steelforce_custom.backoffice.party_completeness import VAT_FIELD

SETTINGS = "Back Office Settings"
MASTERS = ("Customer", "Supplier", "Item")

STATUS_FIELD = "custom_approval_status"
APPROVED_BY = "custom_approved_by"
APPROVED_ON = "custom_approved_on"
BYPASSED = "custom_approval_bypassed"
BYPASSED_BY = "custom_approval_bypassed_by"
BYPASSED_ON = "custom_approval_bypassed_on"
BYPASS_REASON = "custom_approval_bypass_reason"

DRAFT = "Draft"
PENDING = "Pending Approval"
APPROVED = "Approved"
REJECTED = "Rejected"
#: the earlier credit-customer approval's waiting state, carried over as Pending Approval
OLD_PENDING = "Pending Verification"
#: a master that is in the approval and does not have it -- held back even when it is older than the approval
#: itself. An older master is only ever a Draft because it turned into a credit customer (`hold_for_approval`)
HELD = (DRAFT, PENDING, REJECTED)

#: Back Office Settings switch per master, and its value while nobody has set it
SWITCH = {"Customer": "master_approval_customer", "Supplier": "master_approval_supplier", "Item": "master_approval_item"}
SWITCH_DEFAULT = {"Customer": True, "Supplier": False, "Item": False}
#: B2B customers (a VAT number on file) come under the Customer approval too, once this is ticked
B2B_SWITCH = "master_approval_b2b"
STRICT = "master_approval_strict"
FROM = "master_approval_from"

#: who a customer is approved by first: stamped on the Customer so the PM Workflow can route on it
ROUTE_FIELD = "custom_approval_route"
ROUTE_CREDIT = "Credit"
ROUTE_B2B = "B2B"

#: the first approver of each master (a Customer's depends on its route)
CREDIT_APPROVERS = ("Credit Approval Officer",)
#: the Customer Approver approves the B2B route too (owner, 2026-11-16), never the credit route
B2B_APPROVERS = ("Sales Manager", "Branch Head", "Customer Approver")
FIRST_APPROVERS = {"Supplier": ("Supplier Approver",), "Item": ("Item Master Approver",)}
#: an Item that is not a stock item (is_stock_item off: a service, an expense) is approved by an Accounts Approver, not
#: the Item Master Approver (owner, 2026-11-17: "the non inventory item should be approved by accounts approver not inventory")
NON_STOCK_ITEM_APPROVERS = ("Accounts Approver",)
STOCK_FIELD = "is_stock_item"
ADMIN_APPROVER = "System Manager"


WORKFLOW = {"Customer": "Customer Approval", "Supplier": "Supplier Approval", "Item": "Item Approval"}
SEND = "Send for Approval"
APPROVE = "Approve"
REJECT = "Reject"
#: anyone who can open the master sends it for approval, and may edit it in any state
EVERYONE = "All"
#: a master the earlier rollout marked Approved without an approval may still be sent (Strict Validation)
LEGACY_APPROVED_CONDITION = 'not doc.get("custom_approved_on")'

CUSTOMER_VOUCHERS = ("Sales Order", "Delivery Note", "Sales Invoice")
SUPPLIER_VOUCHERS = ("Purchase Order", "Purchase Receipt", "Purchase Invoice", "Payment Entry")
ITEM_VOUCHERS = ("Sales Order", "Delivery Note", "Sales Invoice", "Purchase Order", "Purchase Receipt", "Purchase Invoice")

STATE_FIELDS = ("name", "creation", STATUS_FIELD, APPROVED_ON, BYPASSED)
#: a Customer's route also reads its VAT number (B2B)
CUSTOMER_STATE_FIELDS = STATE_FIELDS + (VAT_FIELD,)
INTERNAL_FLAG = {"Customer": "is_internal_customer", "Supplier": "is_internal_supplier"}


# ─── policy ──────────────────────────────────────────────────────────────────────────────────────


@contextlib.contextmanager
def settings_memo():
	"""Within this block each setting below is read once, not once per master: a report that asks the same of thousands of
	masters made 50,000 queries of it. Per request (frappe.local), opt-in, and gone when the block ends."""
	frappe.local.ma_memo = {}
	try:
		yield
	finally:
		frappe.local.ma_memo = None


def _memo(key, read):
	cache = getattr(frappe.local, "ma_memo", None)
	if cache is None:
		return read()
	if key not in cache:
		cache[key] = read()
	return cache[key]


def is_enabled(doctype: str) -> bool:
	return _memo(("enabled", doctype), lambda: doctype in SWITCH and switches.is_on(SWITCH[doctype], SWITCH_DEFAULT[doctype]))


def is_strict() -> bool:
	return _memo(("strict",), lambda: switches.is_on(STRICT, False))


def b2b_enabled() -> bool:
	"""B2B customers come under the Customer approval: its own switch, and only while the Customer approval is on."""
	return _memo(("b2b",), lambda: is_enabled("Customer") and switches.is_on(B2B_SWITCH, False))


def has_fields(doctype: str) -> bool:
	"""False on a site that has pulled this code but not migrated it yet (a shared bench)."""
	def read():
		meta = frappe.get_meta(doctype)
		return bool(meta.has_field(STATUS_FIELD) and meta.has_field(APPROVED_ON) and meta.has_field(BYPASSED))

	return _memo(("fields", doctype), read)


def rules_from():
	"""The moment the approval starts from: masters created since then are new."""
	def read():
		value = (frappe.db.get_singles_dict(SETTINGS) or {}).get(FROM)
		return get_datetime(value) if value else None

	return _memo(("from",), read)


def _is_new(state) -> bool:
	is_new = getattr(state, "is_new", None)
	return bool(callable(is_new) and is_new()) or not state.get("creation")


def is_new_master(state) -> bool:
	if _is_new(state):
		return True
	start = rules_from()
	return bool(start) and get_datetime(state.get("creation")) >= start


def is_bypassed(state) -> bool:
	return bool(cint(state.get(BYPASSED)))


def has_credit_limit(state) -> bool:
	"""A credit limit above zero on this Customer: from its table when the doc carries one (a limit added in
	this very save counts), else from the database."""
	rows = state.get("credit_limits")
	if rows is not None:
		return any(flt(row.get("credit_limit")) > 0 for row in rows)
	name = state.get("name")
	return bool(name) and bool(frappe.db.exists("Customer Credit Limit",
		{"parent": name, "parenttype": "Customer", "credit_limit": [">", 0]}))


def is_b2b(state) -> bool:
	"""A VAT number on file: party_completeness.is_b2b_customer's own test, on a document or a row read from the
	database (a row that carries no VAT field is looked up)."""
	vat = state.get(VAT_FIELD)
	if vat is None and not state.get("doctype") and state.get("name"):
		vat = frappe.db.get_value("Customer", state.get("name"), VAT_FIELD)
	return bool(cstr(vat).strip())


def approval_route(state) -> str:
	"""Who approves this Customer first: Credit (a credit limit above zero -- wins when both), B2B (a VAT number,
	while B2B approval is on), or "" when the approval does not hold it."""
	if has_credit_limit(state):
		return ROUTE_CREDIT
	if b2b_enabled() and is_b2b(state):
		return ROUTE_B2B
	return ""


#: the "Customers" filter of Masters Pending Approval and Master Data Completeness
SCOPE_CREDIT_AND_B2B = "Credit and B2B Customers"
SCOPE_CREDIT = "Credit Customers"
SCOPE_B2B = "B2B Customers"


def customer_scope(value) -> tuple:
	"""(credit customers wanted, B2B customers wanted) for a report's Customers filter; blank asks for both."""
	value = cstr(value)
	return value != SCOPE_B2B, value != SCOPE_CREDIT


def customer_kind(credit: bool, b2b: bool) -> str:
	"""What a report calls a customer: Credit, B2B (a VAT number on file) or both."""
	if credit and b2b:
		return _("Credit and B2B")
	return _("Credit") if credit else (_("B2B") if b2b else "")


def in_scope(doctype: str, state) -> bool:
	"""A credit customer, and a B2B one while B2B approval is on; a supplier and an item are not narrowed."""
	return doctype != "Customer" or bool(approval_route(state))


def is_covered(doctype: str, state) -> bool:
	"""Does the approval apply to this master at all?"""
	if not is_enabled(doctype) or not has_fields(doctype) or is_bypassed(state):
		return False
	if not (is_new_master(state) or is_strict() or state.get(STATUS_FIELD) in HELD):
		return False
	return in_scope(doctype, state)


def is_approved(state) -> bool:
	return state.get(STATUS_FIELD) == APPROVED and bool(state.get(APPROVED_ON))


def comes_under_approval(doc) -> bool:
	"""A Customer the approval holds, or has approved: party_documents holds it to the new-master rules
	(details, a supporting document) whatever its age -- an older customer that turned credit is one."""
	if doc.get("doctype") != "Customer" or not is_enabled("Customer") or is_bypassed(doc):
		return False
	status = doc.get(STATUS_FIELD)
	return status in HELD or (status == APPROVED and bool(doc.get(APPROVED_ON)))


def refusal_status(doctype: str, state) -> str | None:
	"""Why the master may not be used (its status, in words), or None when it may."""
	if not is_covered(doctype, state) or is_approved(state):
		return None
	status = state.get(STATUS_FIELD)
	if status == APPROVED:
		return _("approved before the approval workflow; it needs an approval now")
	return _(status) if status else _("not sent for approval")


def is_master_bypassed(doctype: str, name: str) -> bool:
	"""For the other master gates: a bypassed master is let through their requirement checks."""
	if doctype not in MASTERS or not name or not has_fields(doctype):
		return False
	return bool(cint(frappe.db.get_value(doctype, name, BYPASSED)))


def is_non_stock_item(state) -> bool:
	"""An Item that is not a stock item: from the document, or from a row read from the database (a row that carries no
	such field is looked up). One whose kind cannot be told is taken for a stock item, the earlier approver's."""
	stock = state.get(STOCK_FIELD)
	if stock is None and not state.get("doctype") and state.get("name"):
		stock = frappe.db.get_value("Item", state.get("name"), STOCK_FIELD)
	return stock is not None and not cint(stock)


def approvers_for(doctype: str, state=None) -> tuple:
	"""The roles that approve this master. A Customer's depend on its route (credit: Credit Approval Officer; B2B:
	Sales Manager, Branch Head or Customer Approver), an Item's on whether it is a stock item (Item Master Approver) or
	not (Accounts Approver); without a state (or a route) every route's approvers."""
	if doctype == "Item":
		if state is None:
			return FIRST_APPROVERS["Item"] + NON_STOCK_ITEM_APPROVERS
		return NON_STOCK_ITEM_APPROVERS if is_non_stock_item(state) else FIRST_APPROVERS["Item"]
	if doctype != "Customer":
		return FIRST_APPROVERS.get(doctype, ())
	route = approval_route(state) if state is not None else ""
	if route == ROUTE_CREDIT:
		return CREDIT_APPROVERS
	if route == ROUTE_B2B:
		return B2B_APPROVERS
	return CREDIT_APPROVERS + B2B_APPROVERS


def approver_roles(doctype: str) -> tuple:
	"""Every role that may approve this master, System Manager included."""
	return approvers_for(doctype) + (ADMIN_APPROVER,)


def workflow_approver_roles(doctype: str, state=None) -> tuple:
	"""The approvers the PM Workflow names. Not System Manager: it approves from the form or the list
	(approve_masters) -- as a workflow approver every one of them would get an inbox entry for every master."""
	return approvers_for(doctype, state)


def is_admin(user: str | None = None) -> bool:
	user = user or frappe.session.user
	return user == "Administrator" or ADMIN_APPROVER in frappe.get_roles(user)


def can_approve(doctype: str, user: str | None = None, state=None) -> bool:
	"""May this user approve this master (by its route, when `state` is given; else any master of the kind)?"""
	user = user or frappe.session.user
	if is_admin(user):
		return True
	needed = approvers_for(doctype, state) if state is not None else approver_roles(doctype)
	return bool(set(frappe.get_roles(user)) & set(needed))


def may_bypass(user: str | None = None) -> bool:
	"""System Manager, or a role / user on the bypass roster (Back Office Settings)."""
	user = user or frappe.session.user
	if user == "Administrator" or "System Manager" in frappe.get_roles(user):
		return True
	from steelforce_custom.backoffice.credit_customer_approval import may_bypass as on_roster

	return on_roster(user)


def _may_set_status_directly(user: str | None = None) -> bool:
	user = user or frappe.session.user
	return user == "Administrator" or "System Manager" in frappe.get_roles(user)


# ─── requirements ────────────────────────────────────────────────────────────────────────────────


def _dedupe(items) -> list:
	out = []
	for item in items:
		if item and item not in out:
			out.append(item)
	return out


def _expired(doc) -> list:
	from steelforce_custom.backoffice.party_documents import expired_financial_rows

	return [
		_("{0} {1} expired on {2}").format(row.document_type, row.document_number or "",
			frappe.format_value(row.expiry_date, "Date")).replace("  ", " ")
		for row in expired_financial_rows(doc.doctype, doc.name)
	]


def _customer_requirements(doc) -> list:
	from steelforce_custom.backoffice import party_documents as pd
	from steelforce_custom.backoffice.party_completeness import missing_company_fields
	from steelforce_custom.backoffice.sales_order_governance import missing_contact_phone, missing_credit_customer_requirements

	missing = list(missing_company_fields(doc))
	if missing_contact_phone("Customer", doc.name):
		missing.append(_("a Contact with a phone number"))
	if pd.is_credit_customer(doc):
		details = pd.missing_details(doc, after_insert=True)
		missing += details
		credit = missing_credit_customer_requirements(doc.name)
		if any("Supporting Document" in m for m in details):
			# the supporting document asked for above is the attachment this one asks for
			credit = [m for m in credit if "attachment" not in m]
		missing += credit
	if not any("Supporting Document" in m for m in missing):
		missing += pd.missing_document(doc)
	return _dedupe(missing + _expired(doc))


def _supplier_requirements(doc) -> list:
	from steelforce_custom.backoffice import party_documents as pd

	missing = list(pd.missing_details(doc, after_insert=True))
	if (doc.get("supplier_type") == "Company" and not pd.completeness_exempt(doc)
			and not cstr(doc.get("tax_id")).strip()):
		missing.append(_("Tax ID"))
	return _dedupe(missing + _expired(doc))


def missing_requirements(doc) -> list:
	"""What this master still lacks before it may be sent for approval or approved."""
	if doc.doctype == "Customer":
		return _customer_requirements(doc)
	if doc.doctype == "Supplier":
		return _supplier_requirements(doc)
	return []


def _label(doc) -> str:
	return doc.get("customer_name") or doc.get("supplier_name") or doc.get("item_name") or doc.name


def _throw_missing(doc, missing):
	frappe.throw(
		_("{0} {1} cannot go for approval yet. Complete it first: {2}.").format(
			_(doc.doctype), frappe.bold(_label(doc)), ", ".join(missing)),
		title=_("Approval Requirements Missing"),
	)


# ─── the master's own save ───────────────────────────────────────────────────────────────────────


def _system_run() -> bool:
	flags = frappe.flags
	return bool(flags.in_patch or flags.in_install or flags.in_migrate)


def set_initial_status(doc, _method=None):
	"""before_insert on Customer / Supplier / Item: a new master starts as a Draft.

	A System Manager may bring a master in already approved (an import of reviewed masters, say); it is
	stamped as approved by them. Anything else that arrives with a status starts as a Draft all the same.
	"""
	if _system_run() or not is_enabled(doc.doctype) or not has_fields(doc.doctype):
		return
	if not rules_from():
		# the first master on a site that has not run setup() yet: the approval starts now
		frappe.db.set_single_value(SETTINGS, FROM, now_datetime(), update_modified=False)
	if doc.get(STATUS_FIELD) == APPROVED and _may_set_status_directly():
		doc.set(APPROVED_BY, frappe.session.user)
		doc.set(APPROVED_ON, now_datetime())
		return
	doc.set(STATUS_FIELD, DRAFT)
	doc.set(APPROVED_BY, None)
	doc.set(APPROVED_ON, None)


def became_credit_customer(doc, before) -> bool:
	"""This save gives a customer that had no credit limit above zero its first one."""
	return bool(before) and doc.doctype == "Customer" and has_credit_limit(doc) and not has_credit_limit(before)


def became_covered_customer(doc, before) -> bool:
	"""This save brings an older customer under the approval: its first credit limit, or -- while B2B approval is
	on and it has no credit limit -- its first VAT number (it becomes B2B)."""
	if not before or doc.doctype != "Customer":
		return False
	if became_credit_customer(doc, before):
		return True
	return bool(b2b_enabled() and not has_credit_limit(doc) and is_b2b(doc) and not is_b2b(before))


def hold_for_approval(doc) -> bool:
	"""An older customer that has just been given a credit limit (or become B2B) comes under the approval from this
	save: back to a Draft, to be completed, sent and approved before any order is raised for it. One already approved
	through the approval, one bypassed and one already in it stay as they are."""
	if (_system_run() or not is_enabled("Customer") or is_bypassed(doc) or is_approved(doc)
			or doc.get(STATUS_FIELD) in HELD):
		return False
	doc.set(STATUS_FIELD, DRAFT)
	doc.set(APPROVED_BY, None)
	doc.set(APPROVED_ON, None)
	why = _("it now has a credit limit") if has_credit_limit(doc) else _("it is now a B2B customer")
	frappe.msgprint(
		_("{0} now comes under the Customer approval ({1}). Complete its details and supporting document, then "
		  "Send for Approval: no Sales Order, Delivery Note or Sales Invoice can be raised for it until it is "
		  "approved.").format(frappe.bold(_label(doc)), why),
		title=_("Customer Approval Needed"), indicator="orange",
	)
	return True


# what a save may change without sending the master back through the approval: the approval's own fields, the
# disabled / frozen flags (a status save, which has always gone through however incomplete the master is) and, on a
# Customer, the Credit Limits table (client call 2026-11-03: those saves pass as they are)
EDIT_IGNORED_FIELDS = frozenset((STATUS_FIELD, APPROVED_BY, APPROVED_ON, BYPASSED, BYPASSED_BY, BYPASSED_ON,
	BYPASS_REASON, ROUTE_FIELD, "disabled", "is_frozen", "name", "docstatus"))
EDIT_IGNORED_TABLES = frozenset(("credit_limits",))


def _writable(meta, fieldname: str) -> bool:
	"""A field a person edits: not one the system fills in (read only, fetched from a link, virtual)."""
	df = meta.get_field(fieldname)
	return bool(df) and not (df.read_only or df.fetch_from or getattr(df, "is_virtual", 0))


def material_parts(doc, before, ignored_fields=EDIT_IGNORED_FIELDS, ignored_tables=EDIT_IGNORED_TABLES) -> list:
	"""The fieldnames (fields and tables, in the order found) this save changes that the approval cares about: empty
	when it is only the ignored fields or what the system writes. The comparison is Frappe's own Version diff -- the
	one behind a document's timeline -- which compares values as the form shows them (a 5 and a 5.0 are the same)."""
	from frappe.core.doctype.version.version import get_diff

	diff = get_diff(before, doc)
	if not diff:
		return []
	meta = doc.meta
	found = []
	for row in diff.changed:
		if row[0] not in ignored_fields and _writable(meta, row[0]):
			found.append(row[0])
	for rows in (diff.added, diff.removed):
		for row in rows:
			if row[0] not in ignored_tables:
				found.append(row[0])
	for fieldname, _idx, _row, changed in diff.row_changed:
		if fieldname in ignored_tables:
			continue
		child = frappe.get_meta(meta.get_field(fieldname).options)
		if any(c[0] not in ignored_fields and _writable(child, c[0]) for c in changed):
			found.append(fieldname)
	return _dedupe(found)


def material_changes(doc, before) -> list:
	"""What this save changes that the approval cares about: the labels of the fields and tables, empty when it is
	only the ignored fields above or what the system writes."""
	meta = doc.meta

	def label(fieldname):
		df = meta.get_field(fieldname)
		return _(df.label or fieldname) if df else fieldname

	return _dedupe(label(fieldname) for fieldname in material_parts(doc, before))


def hold_for_edit(doc, before) -> bool:
	"""A master the approval holds to, edited, goes back to a Draft in that save: it was approved (or is waiting to
	be) as it was, so the change needs the approvals again, and until it has them it cannot be used on a voucher.

	Not held: a master the approval does not hold at all (a customer with no credit limit and no B2B route, a
	bypassed master, a master whose switch is off), one already a Draft or Rejected (it is being corrected), the
	approval's own saves (the buttons, a patch, a migrate), a disabled / frozen save, and a save that changes only
	what the approval ignores (the Credit Limits table, what the system writes)."""
	if (_system_run() or doc.flags.get("pm_workflow_action") or doc.flags.get("ignore_approval_hold")
			or not is_enabled(doc.doctype) or is_bypassed(doc) or doc.get(STATUS_FIELD) in (DRAFT, REJECTED)
			or not in_scope(doc.doctype, doc)):
		return False
	from steelforce_custom.backoffice.party_completeness import only_status_fields_changed

	if only_status_fields_changed(doc):
		return False
	changes = material_changes(doc, before)
	if not changes:
		return False
	was = doc.get(STATUS_FIELD)
	doc.set(STATUS_FIELD, DRAFT)
	doc.set(APPROVED_BY, None)
	doc.set(APPROVED_ON, None)
	# validate_master must not read this as someone editing the status by hand
	doc.flags.approval_held = True
	doc.flags.approval_held_note = _("Sent back for approval: {0} changed (it was {1}).").format(
		", ".join(changes), _(was or "not approved"))
	frappe.msgprint(
		_("{0} was changed ({1}), so it needs approval again. Send it for approval: until its approver has "
		  "approved it again it cannot be used on orders, deliveries, invoices or payments.").format(frappe.bold(_label(doc)), ", ".join(changes[:6]) + (" ..." if len(changes) > 6 else "")),
		title=_("{0} Approval Needed Again").format(_(doc.doctype)), indicator="orange",
	)
	return True


def add_held_note(doc, _method=None):
	"""on_update: the note `hold_for_edit` made, as a comment on the master."""
	note = doc.flags.get("approval_held_note")
	if note:
		doc.flags.approval_held_note = None
		_comment(doc.doctype, doc.name, frappe.utils.escape_html(note))


def on_master_update(doc, _method=None):
	"""on_update on Customer / Supplier / Item: the note of an edit that sent the master back, and the inbox of a
	master that has just been approved emptied. PM's engine closes a finished stage's inbox entry only for a master
	it still governs, and an older master that has just been approved is no longer covered (`is_covered`), so the
	approver's entry would stay Open for ever."""
	add_held_note(doc)
	if doc.get(STATUS_FIELD) == APPROVED and doc.get(APPROVED_ON):
		before = doc.get_doc_before_save()
		if before and before.get(STATUS_FIELD) != APPROVED:
			_close_open_actions(doc.doctype, doc.name)


def hold_edited_master(doc, _method=None):
	"""before_validate on Customer / Supplier / Item: a changed master goes back through the approval. Run before
	the controller's own validate, so what is compared is what the person edited, not what validate then filled in.

	A master whose changes are approved BEFORE they are saved (Back Office Settings > Approval of Changes) never
	reaches the hold below: its change is taken as a request and the save refused -- see master_change.py."""
	if doc.is_new():
		return
	from steelforce_custom.backoffice import master_change

	master_change.intercept(doc)
	if not has_fields(doc.doctype):
		return
	before = doc.get_doc_before_save()
	if not before or before.get(STATUS_FIELD) != doc.get(STATUS_FIELD):
		return
	hold_for_edit(doc, before)


def stamp_route(doc):
	"""A Customer carries who approves it first, for the PM Workflow's conditions to route on."""
	if doc.doctype != "Customer" or not doc.meta.has_field(ROUTE_FIELD):
		return
	route = approval_route(doc) or None
	if (doc.get(ROUTE_FIELD) or None) != route:
		doc.set(ROUTE_FIELD, route)


def validate_master(doc, _method=None):
	"""validate on Customer / Supplier / Item: the approval status moves by the workflow only, into
	Pending Approval and Approved only with every requirement met, and Approved is stamped."""
	stamp_route(doc)
	if doc.is_new() or not has_fields(doc.doctype):
		return
	before = doc.get_doc_before_save()
	if became_covered_customer(doc, before) and hold_for_approval(doc):
		return
	was = before.get(STATUS_FIELD) if before else None
	now = doc.get(STATUS_FIELD)
	if was == now:
		return

	by_workflow = bool(doc.flags.get("pm_workflow_action"))
	if not by_workflow and not doc.flags.get("approval_held") and not _may_set_status_directly():
		frappe.throw(
			_("The Approval Status moves with the approval buttons (Send for Approval, Approve, Reject), not by "
			  "editing it."),
			title=_("Not Permitted"),
		)

	if now in (PENDING, APPROVED) and not is_bypassed(doc):
		missing = missing_requirements(doc)
		if missing:
			_throw_missing(doc, missing)

	if now == APPROVED:
		doc.set(APPROVED_BY, frappe.session.user)
		doc.set(APPROVED_ON, now_datetime())
	else:
		doc.set(APPROVED_BY, None)
		doc.set(APPROVED_ON, None)


# ─── the gate on documents raised against a master ───────────────────────────────────────────────


def _party(doc):
	if doc.doctype in CUSTOMER_VOUCHERS:
		return "Customer", doc.get("customer")
	if doc.doctype == "Payment Entry":
		# paying a supplier is held back; money received never is
		if doc.get("party_type") == "Supplier" and doc.get("payment_type") == "Pay":
			return "Supplier", doc.get("party")
		return None, None
	if doc.doctype in SUPPLIER_VOUCHERS:
		return "Supplier", doc.get("supplier")
	return None, None


def party_refusal(party_type: str, party: str) -> str | None:
	"""Why this customer / supplier may not be used on a voucher, or None when it may."""
	if not party or not is_enabled(party_type) or not has_fields(party_type):
		return None
	name_field = party_type.lower() + "_name"
	fields = CUSTOMER_STATE_FIELDS if party_type == "Customer" else STATE_FIELDS
	state = frappe.db.get_value(party_type, party, list(fields) + [INTERNAL_FLAG[party_type], name_field],
		as_dict=True)
	if not state or cint(state.get(INTERNAL_FLAG[party_type])):
		return None
	reason = refusal_status(party_type, state)
	if not reason:
		return None
	return _("{0} {1} is not approved ({2}). Send it for approval from the {0}; an approver approves it from "
		"the {0} or the Approvals page.").format(_(party_type), frappe.bold(state.get(name_field) or party), reason)


def unapproved_items(item_codes) -> list:
	"""The item codes among these that the Item approval covers and has not approved."""
	codes = sorted({cstr(c) for c in item_codes if c})
	if not codes or not is_enabled("Item") or not has_fields("Item"):
		return []
	rows = frappe.get_all("Item", filters={"name": ["in", codes]}, fields=list(STATE_FIELDS))
	return [row.name for row in rows if refusal_status("Item", row)]


def validate_master_approval_at_transaction(doc, _method=None):
	"""validate on the selling and buying documents (and supplier payments): the customer or supplier
	and every item must be approved, where the approval covers them."""
	if doc.get("is_return") or doc.get("is_opening") == "Yes" or _system_run():
		return
	problems = []
	party_type, party = _party(doc)
	if party:
		text = party_refusal(party_type, party)
		if text:
			problems.append(text)
	if doc.doctype in ITEM_VOUCHERS:
		codes = unapproved_items(row.get("item_code") for row in doc.get("items") or [])
		if codes:
			shown = ", ".join(frappe.bold(c) for c in codes[:20])
			if len(codes) > 20:
				shown += " " + _("and {0} more").format(len(codes) - 20)
			problems.append(_("These items are not approved yet: {0}. An Item Master Approver (an Accounts Approver, "
				"for an item that is not a stock item) approves them from the Item or the Approvals page.").format(shown))
	if problems:
		frappe.throw("<br><br>".join(problems), title=_("Master Not Approved"))


# ─── bypass, and approval from the list ──────────────────────────────────────────────────────────


def _check_doctype(doctype: str):
	if doctype not in MASTERS:
		frappe.throw(_("Only a Customer, Supplier or Item is approved here."))


def _close_open_actions(doctype: str, name: str):
	"""A bypassed or directly approved master leaves nobody's Approvals inbox waiting on it."""
	if not frappe.db.table_exists("PM Workflow Action"):
		return
	for action in frappe.get_all("PM Workflow Action", filters={"reference_doctype": doctype, "reference_name": name,
			"status": ["in", ["Open", "Forwarded"]]}, pluck="name"):
		frappe.db.set_value("PM Workflow Action", action, {"status": "Completed", "completed_by": frappe.session.user},
			update_modified=False)


def _comment(doctype: str, name: str, text: str):
	frappe.get_doc({"doctype": "Comment", "comment_type": "Info", "reference_doctype": doctype,
		"reference_name": name, "content": text}).insert(ignore_permissions=True)


def _names(names) -> list:
	if isinstance(names, str):
		names = frappe.parse_json(names) if names.strip().startswith("[") else [names]
	return [cstr(n) for n in names or [] if cstr(n).strip()]


@frappe.whitelist()
def bypass_approval(doctype: str, names, reason: str) -> dict:
	"""Make masters usable without the approval and its requirements. Logged on each master."""
	_check_doctype(doctype)
	if not may_bypass():
		frappe.throw(_("Not permitted to bypass master approval."), frappe.PermissionError)
	reason = cstr(reason).strip()
	if not reason:
		frappe.throw(_("Give a reason for the bypass."))
	done = []
	for name in _names(names):
		frappe.has_permission(doctype, "read", doc=name, throw=True)
		frappe.db.set_value(doctype, name, {BYPASSED: 1, BYPASSED_BY: frappe.session.user,
			BYPASSED_ON: now_datetime(), BYPASS_REASON: reason})
		_close_open_actions(doctype, name)
		_comment(doctype, name, _("Approval bypassed by {0}: {1}").format(
			frappe.session.user, frappe.utils.escape_html(reason)))
		done.append(name)
	return {"bypassed": done}


@frappe.whitelist()
def remove_bypass(doctype: str, name: str) -> None:
	_check_doctype(doctype)
	if not may_bypass():
		frappe.throw(_("Not permitted to bypass master approval."), frappe.PermissionError)
	frappe.has_permission(doctype, "read", doc=name, throw=True)
	frappe.db.set_value(doctype, name, {BYPASSED: 0, BYPASSED_BY: None, BYPASSED_ON: None, BYPASS_REASON: None})
	_comment(doctype, name, _("Approval bypass removed by {0}").format(frappe.session.user))


def _refresh_actions(doctype: str, name: str):
	"""After a status set outside the workflow engine: close the old stage's inbox entries, open the new one's."""
	try:
		from permission_manager.permission_manager.doctype.pm_workflow_action.pm_workflow_action import (
			process_workflow_actions,
		)

		process_workflow_actions(frappe.get_doc(doctype, name), "on_update")
	except Exception:
		frappe.log_error(title="Master approval: inbox of " + doctype + " " + name)


@frappe.whitelist()
def send_new_master(doctype: str, name: str) -> dict:
	"""A master made through a create dialog (the Create Customer shortcut on a Sales Invoice) that the approval holds is
	sent for approval at once, when it is complete: the dialog asked for everything the approval wants, and a voucher
	cannot be made for a Draft nobody sent. Returns {"state": "sent" | "incomplete" | "not held", "approvers", "missing"}."""
	if doctype not in MASTERS or not has_fields(doctype):
		return {"state": "not held"}
	doc = frappe.get_doc(doctype, name)
	if not is_covered(doctype, doc) or doc.get(STATUS_FIELD) not in (DRAFT, None, ""):
		return {"state": "not held"}
	approvers = " / ".join(_(r) for r in approvers_for(doctype, doc))
	missing = missing_requirements(doc)
	if missing:
		return {"state": "incomplete", "approvers": approvers, "missing": missing}
	from permission_manager.permission_manager.workflow import apply_workflow

	try:
		apply_workflow(doc.as_dict(), SEND)
	except Exception:
		frappe.log_error(title="Master approval: sending " + name, message=frappe.get_traceback())
		return {"state": "incomplete", "approvers": approvers, "missing": []}
	return {"state": "sent", "approvers": approvers, "missing": []}


def approve_masters(doctype: str, names) -> dict:
	"""An approver approves masters straight from their list or form -- the way through for the older
	masters Strict Validation brings in, which nobody sent. A master is approved by the approver of its route (a
	System Manager approves any); each is held to its requirements, and one that falls short, or that belongs to
	another approver, is skipped and says why."""
	_check_doctype(doctype)
	if not can_approve(doctype):
		frappe.throw(_("Only a {0} may approve a {1}.").format(
			" / ".join(_(r) for r in approver_roles(doctype)), _(doctype)), frappe.PermissionError)
	admin = is_admin()
	approved, skipped = [], []
	for name in _names(names):
		frappe.has_permission(doctype, "read", doc=name, throw=True)
		doc = frappe.get_doc(doctype, name)
		if is_approved(doc):
			skipped.append({"name": name, "reason": _("already approved")})
			continue
		if not admin and not can_approve(doctype, state=doc):
			skipped.append({"name": name, "reason": _("needs {0}").format(
				" / ".join(_(r) for r in approvers_for(doctype, doc)))})
			continue
		missing = [] if is_bypassed(doc) else missing_requirements(doc)
		if missing:
			skipped.append({"name": name, "reason": ", ".join(missing)})
			continue
		frappe.db.set_value(doctype, name, {STATUS_FIELD: APPROVED, APPROVED_BY: frappe.session.user,
			APPROVED_ON: now_datetime()})
		_close_open_actions(doctype, name)
		_comment(doctype, name, _("Approved by {0}").format(frappe.session.user))
		approved.append(name)
	return {"approved": approved, "skipped": skipped}


@frappe.whitelist()
def get_approval_state(doctype: str, name: str) -> dict:
	"""What the master's form shows: whether the approval covers it, what it still lacks, which buttons."""
	_check_doctype(doctype)
	frappe.has_permission(doctype, "read", doc=name, throw=True)
	if not is_enabled(doctype) or not has_fields(doctype):
		return {"enabled": False}
	doc = frappe.get_doc(doctype, name)
	covered = is_covered(doctype, doc)
	approved = is_approved(doc)
	return {
		"enabled": True,
		"covered": covered,
		"strict": is_strict(),
		"status": doc.get(STATUS_FIELD) or "",
		"approved": approved,
		"bypassed": is_bypassed(doc),
		"can_bypass": may_bypass(),
		"can_approve": can_approve(doctype, state=doc),
		# holds a role the PM Workflow's own Approve button is offered to
		"workflow_approver": bool(set(frappe.get_roles()) & set(workflow_approver_roles(doctype, doc))),
		"approvers": " / ".join(_(r) for r in approvers_for(doctype, doc)),
		"route": approval_route(doc) if doctype == "Customer" else "",
		"missing": missing_requirements(doc) if covered and not approved else [],
	}


# ─── permission_manager ──────────────────────────────────────────────────────────────────────────


def workflow_applicability(doctype: str, doc=None):
	"""permission_manager's `pm_workflow_applicability` hook: a master the approval does not cover (an older
	one without Strict Validation, a bypassed one, or any while its switch is off) has no workflow -- no
	buttons, no inbox entry, and PM does not stamp a state on it."""
	if doctype not in MASTERS:
		return None
	if doc is None:
		return {"conditional": True}
	return {"conditional": True, "applies": is_covered(doctype, doc)}


def _route_condition(route: str) -> str:
	return 'doc.get("%s") == "%s"' % (ROUTE_FIELD, route)


#: the PM Workflow conditions of an Item's two approvers: the Item itself says whether it is a stock item
ITEM_STOCK_CONDITION = 'doc.get("%s")' % STOCK_FIELD
ITEM_NON_STOCK_CONDITION = 'not doc.get("%s")' % STOCK_FIELD


def routed_approvals(doctype: str) -> list:
	"""(role, condition) of each approver: a Customer's by route, an Item's by whether it is a stock item, the
	others unconditional."""
	if doctype == "Customer":
		return ([(r, _route_condition(ROUTE_CREDIT)) for r in CREDIT_APPROVERS]
			+ [(r, _route_condition(ROUTE_B2B)) for r in B2B_APPROVERS])
	if doctype == "Item":
		return ([(r, ITEM_STOCK_CONDITION) for r in FIRST_APPROVERS["Item"]]
			+ [(r, ITEM_NON_STOCK_CONDITION) for r in NON_STOCK_ITEM_APPROVERS])
	return [(r, None) for r in FIRST_APPROVERS.get(doctype, ())]


def workflow_definition(doctype: str) -> dict:
	from steelforce_custom.backoffice.approval_routing import _state, _transition

	transitions = [
		_transition(DRAFT, SEND, PENDING, EVERYONE),
		_transition(REJECTED, SEND, PENDING, EVERYONE),
		_transition(APPROVED, SEND, PENDING, EVERYONE, condition=LEGACY_APPROVED_CONDITION),
	]
	for role, condition in routed_approvals(doctype):
		extra = {"condition": condition} if condition else {}
		transitions.append(_transition(PENDING, APPROVE, APPROVED, role, **extra))
		transitions.append(_transition(PENDING, REJECT, REJECTED, role, require_comment=1, is_return_for_correction=1,
			**extra))
	return {
		"doctype": "PM Workflow",
		"workflow_name": WORKFLOW[doctype],
		"document_type": doctype,
		"is_active": 1,
		"workflow_state_field": STATUS_FIELD,
		# PM opens an Approvals inbox entry for a transition whose NEXT state is not optional. Only Approved is
		# not: a master waiting in Pending Approval reaches its approvers' inbox (a Customer's by its route), and
		# sending one for approval (into Pending Approval, allowed to everyone) puts nothing in everyone's inbox
		"states": [
			_state(DRAFT, 0, EVERYONE, optional=1),
			_state(PENDING, 0, EVERYONE, optional=1),
			_state(APPROVED, 0, EVERYONE),
			_state(REJECTED, 0, EVERYONE, optional=1),
		],
		"transitions": transitions,
	}


def _scope_fields() -> list:
	"""The PM Workflow fields that narrow it to a company, user, project, cost centre or dimension."""
	return [df.fieldname for df in frappe.get_meta("PM Workflow").fields
		if df.fieldtype == "Link" and df.fieldname != "document_type"]


def ensure_workflows() -> list:
	"""Create the three PM Workflows if this site does not have them. Never overwrites one: an approval
	someone has since adjusted on the site stays as they left it (ensure_routed_workflows moves the earlier one on)."""
	if not frappe.db.table_exists("PM Workflow"):
		return []
	from steelforce_custom.backoffice.approval_routing import _ensure_masters

	created = []
	for doctype in MASTERS:
		definition = workflow_definition(doctype)
		if frappe.db.exists("PM Workflow", definition["workflow_name"]):
			continue
		_ensure_masters(definition)
		workflow = frappe.get_doc(definition)
		# saving a PM Workflow stamps its first state on every document with none, so every existing master
		# would read Draft. The older ones are not new masters: they keep no state until one is given.
		workflow.update_default_workflow_status = lambda: None
		# a master has no company: a workflow scoped to the inserting user's default Company (or Cost Center,
		# Project...) would be found only by users with that same default
		workflow.dont_update_if_missing = _scope_fields()
		workflow.insert(ignore_permissions=True)
		created.append(definition["workflow_name"])
	return created


#: the approvers of the workflows this module first made (one approver role per master, no route)
EARLIER_APPROVERS = {"Customer": ("Customer Approver", "Credit Approval Officer"), "Supplier": ("Supplier Approver",),
	"Item": ("Item Master Approver",)}


def _signature(workflow) -> set:
	"""(state, action, next state, role) of every transition."""
	return {(t.state, t.action, t.next_state, t.allowed) for t in workflow.transitions}


def _earlier_signature(doctype: str) -> set:
	"""(state, action, next state, role) of every transition of the workflow this module first made."""
	rows = {(DRAFT, SEND, PENDING, EVERYONE), (REJECTED, SEND, PENDING, EVERYONE), (APPROVED, SEND, PENDING, EVERYONE)}
	for role in EARLIER_APPROVERS[doctype]:
		rows.add((PENDING, APPROVE, APPROVED, role))
		rows.add((PENDING, REJECT, REJECTED, role))
	return rows


def _previous_routed_signature(doctype: str) -> set:
	"""(state, action, next state, role) of the routed workflow as it was before the Customer Approver joined the B2B route."""
	wanted = {(t["state"], t["action"], t["next_state"], t["allowed"]) for t in workflow_definition(doctype)["transitions"]}
	if doctype == "Customer":
		return {row for row in wanted if row[3] != "Customer Approver"}
	if doctype == "Item":
		# before the Accounts Approver took the Items that are not stock items
		return {row for row in wanted if row[3] not in NON_STOCK_ITEM_APPROVERS}
	return wanted


def rebuild_workflow(doctype: str) -> str:
	"""Give this master's PM Workflow the states and transitions of `workflow_definition` (it keeps its own name,
	switch and scope), and re-open the inbox entries of the masters waiting in it for the approvers it now names."""
	from steelforce_custom.backoffice.approval_routing import _ensure_masters

	name = WORKFLOW[doctype]
	workflow = frappe.get_doc("PM Workflow", name)
	definition = workflow_definition(doctype)
	_ensure_masters(definition)
	workflow.set("states", [])
	workflow.set("transitions", [])
	for row in definition["states"]:
		workflow.append("states", row)
	for row in definition["transitions"]:
		workflow.append("transitions", row)
	# saving a PM Workflow stamps its first state on every document with none: the older masters keep none
	workflow.update_default_workflow_status = lambda: None
	workflow.dont_update_if_missing = _scope_fields()
	workflow.save(ignore_permissions=True)
	for master in frappe.get_all(doctype, filters={STATUS_FIELD: PENDING}, pluck="name"):
		_close_open_actions(doctype, master)
		_refresh_actions(doctype, master)
	return name


def ensure_routed_workflows() -> list:
	"""A site that carries the workflows this module first made gets the routes: a Customer goes to the Credit
	Approval Officer (credit) or the Sales Manager / Branch Head / Customer Approver (B2B) instead of the Customer
	Approver alone. A workflow made with the routes before the Customer Approver joined the B2B route is moved on too.

	Only a workflow still exactly as this module made it is moved on; one somebody has reshaped is left as it is
	and logged. The master's own state is not touched: a master waiting in Pending Approval stays there, with its
	inbox entry re-opened for the approvers the new workflow names."""
	if not frappe.db.table_exists("PM Workflow"):
		return []
	moved = []
	for doctype in MASTERS:
		name = WORKFLOW[doctype]
		if not frappe.db.exists("PM Workflow", name):
			continue
		current = _signature(frappe.get_doc("PM Workflow", name))
		wanted = {(t["state"], t["action"], t["next_state"], t["allowed"]) for t in workflow_definition(doctype)["transitions"]}
		if current == wanted:
			continue
		if current not in (_earlier_signature(doctype), _previous_routed_signature(doctype)):
			frappe.log_error(title="Master approval: " + name + " was reshaped, its routes were not added",
				message="Add the approvers of each route by hand, or restore the workflow and migrate again.")
			continue
		moved.append(rebuild_workflow(doctype))
	if moved:
		frappe.clear_cache()
	return moved


def ensure_route_field():
	"""after_migrate: a Customer carries its route, so the PM Workflow can send it to the right first approver."""
	from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

	create_custom_fields({"Customer": [{
		"fieldname": ROUTE_FIELD,
		"label": "Approval Route",
		"fieldtype": "Select",
		"options": "\n" + ROUTE_CREDIT + "\n" + ROUTE_B2B,
		"insert_after": STATUS_FIELD,
		"read_only": 1,
		"no_copy": 1,
		"depends_on": "eval:doc." + ROUTE_FIELD,
		"description": "Who approves this customer first: a Credit Approval Officer (credit limit) or a Sales "
			"Manager / Branch Head / Customer Approver (B2B).",
	}]}, ignore_validate=True, update=True)


def _set_route(route: str, names) -> int:
	"""Stamp `route` on these customers (no `modified` change: it is bookkeeping, not an edit)."""
	names = list(names)
	customer = frappe.qb.DocType("Customer")
	for i in range(0, len(names), 500):
		frappe.qb.update(customer).set(customer[ROUTE_FIELD], route).where(customer.name.isin(names[i:i + 500])).run()
	return len(names)


def backfill_routes() -> int:
	"""Stamp the route on the customers the approval covers, for the ones already waiting. Idempotent."""
	if not frappe.get_meta("Customer").has_field(ROUTE_FIELD):
		return 0
	credit = set(frappe.get_all("Customer Credit Limit", filters={"parenttype": "Customer", "credit_limit": [">", 0]},
		pluck="parent"))
	changed = _set_route(ROUTE_CREDIT, credit)
	if b2b_enabled():
		vat = frappe.get_all("Customer", filters={VAT_FIELD: ["!=", ""]}, pluck="name")
		changed += _set_route(ROUTE_B2B, [n for n in vat if n not in credit])
	return changed


def grant_approver_access():
	"""The approver roles may read and write their master: PM saves the master as the approving user."""
	from frappe.permissions import add_permission, update_permission_property

	for doctype in MASTERS:
		for role in approvers_for(doctype):
			if not frappe.db.exists("Role", role):
				frappe.get_doc({"doctype": "Role", "role_name": role, "desk_access": 1}).insert(ignore_permissions=True)
			if frappe.db.exists("Custom DocPerm", {"parent": doctype, "role": role, "permlevel": 0, "read": 1, "write": 1}):
				continue
			add_permission(doctype, role, 0)
			for ptype in ("read", "write"):
				update_permission_property(doctype, role, 0, ptype, 1, validate=False)
	_grant_report_access()


#: the Masters Pending Approval report hangs on this doctype, whose "report" permission decides who may run it
REPORT_DOCTYPE = "Supporting Document Type"
REPORT_ROLES = ("Customer Approver", "Credit Approval Officer", "Sales Manager", "Branch Head", "Supplier Approver")


def _grant_report_access():
	"""The approvers may run the Masters Pending Approval report."""
	from frappe.permissions import add_permission, update_permission_property

	for role in REPORT_ROLES:
		if not frappe.db.exists("Role", role) or not frappe.db.exists("DocType", REPORT_DOCTYPE):
			continue
		if frappe.db.exists("Custom DocPerm", {"parent": REPORT_DOCTYPE, "role": role, "permlevel": 0, "read": 1,
				"report": 1}):
			continue
		add_permission(REPORT_DOCTYPE, role, 0)
		for ptype in ("read", "report"):
			update_permission_property(REPORT_DOCTYPE, role, 0, ptype, 1, validate=False)


def _seed_switches():
	"""A Check nobody has set reads its default in the code but blank on the form: store the default."""
	stored = set(frappe.db.sql_list("SELECT `field` FROM `tabSingles` WHERE `doctype` = %s", SETTINGS))
	for doctype, field in SWITCH.items():
		if field not in stored:
			frappe.db.set_single_value(SETTINGS, field, cint(SWITCH_DEFAULT[doctype]), update_modified=False)
	if STRICT not in stored:
		frappe.db.set_single_value(SETTINGS, STRICT, 0, update_modified=False)
	# B2B customers are held only once somebody ticks it
	if B2B_SWITCH not in stored:
		frappe.db.set_single_value(SETTINGS, B2B_SWITCH, 0, update_modified=False)


def _carry_over_pending():
	"""The earlier credit-customer approval's Pending Verification is Pending Approval here. Its Approved
	customers carry no approval stamp: they are older masters, and Strict Validation asks them for one."""
	frappe.db.set_value("Customer", {STATUS_FIELD: OLD_PENDING}, STATUS_FIELD, PENDING, update_modified=False)


def setup():
	"""after_migrate: approver access, the route field, the three workflows (the earlier ones given their routes),
	the switches, the carry-over of the earlier credit-customer approval, and -- the first time -- the moment the
	approval starts from."""
	if not frappe.db.exists("DocType", SETTINGS) or not all(has_fields(dt) for dt in MASTERS):
		return
	grant_approver_access()
	ensure_route_field()
	ensure_workflows()
	ensure_routed_workflows()
	_seed_switches()
	_carry_over_pending()
	backfill_routes()
	if not rules_from():
		frappe.db.set_single_value(SETTINGS, FROM, now_datetime(), update_modified=False)
