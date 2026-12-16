# steelforce_custom/backoffice/site_switches.py
"""This site's own switches around copied sf_trading rules that act on a POS sale, so the till can be freed from
Back Office Settings without a code change (sf_trading has no switch for these)."""

import inspect

import frappe

from steelforce_custom.backoffice import switches
from steelforce_custom.backoffice.api.selling_price_validation import validate_selling_price

PRICE_SWITCH = "check_minimum_selling_price"


def selling_price_check(doc, method=None):
	"""validate on Sales Invoice / Sales Order / Quotation / Delivery Note: sf_trading's minimum selling price, desk and
	POS alike, only while Back Office Settings > "Check the Minimum Selling Price (Desk and POS Sales)" is ticked
	(unticked until someone ticks it, like every switch of the Optional Features tab)."""
	if not switches.is_on(PRICE_SWITCH, False):
		return
	validate_selling_price(doc, method)


# ─── customer and supplier master rules (copied from sf_trading, where they are always on) ───────────────────────
# All OFF until switched on in Back Office Settings (user, 23 Nov 2026): 24 VAT customers have no CR number and 63
# suppliers no Tax ID, and the rules hold existing masters as much as new ones.
CUSTOMER_SWITCH = "apply_customer_master_rules"
CUSTOMER_POS_SWITCH = "apply_customer_rules_from_pos"
SUPPLIER_SWITCH = "apply_supplier_master_rules"


def from_pos() -> bool:
	"""Is this save part of a POS screen request (posawesome) -- over HTTP, or called from its code."""
	form = getattr(frappe.local, "form_dict", None) or {}
	if str(form.get("cmd") or "").startswith("posawesome."):
		return True
	return any("/posawesome/" in (frame.filename or "") for frame in inspect.stack(0)[:60])


def customer_rules_on() -> bool:
	if not switches.is_on(CUSTOMER_SWITCH, False):
		return False
	return switches.is_on(CUSTOMER_POS_SWITCH, False) or not from_pos()


def supplier_rules_on() -> bool:
	return switches.is_on(SUPPLIER_SWITCH, False)


def customer_validate(doc, method=None):
	"""Customer validate: VAT needs an attachment, a B2B customer carries CR + VAT, VAT format / duplicates / mobile,
	the documents a credit customer must carry."""
	if not customer_rules_on():
		return
	from steelforce_custom.backoffice import party_completeness, party_documents, party_master_rules
	from steelforce_custom.backoffice.api import customer_override

	customer_override.validate(doc)
	party_completeness.validate_company_fields(doc)
	party_master_rules.validate_master(doc)
	party_documents.validate_master(doc)


def supplier_validate(doc, method=None):
	"""Supplier validate: Tax ID / attachment (supplier_validation), Tax ID format / duplicates / mobile, documents."""
	if not supplier_rules_on():
		return
	from steelforce_custom.backoffice import party_documents, party_master_rules, supplier_validation

	supplier_validation.validate(doc)
	party_master_rules.validate_master(doc)
	party_documents.validate_master(doc)


def _linked(doc, doctype) -> bool:
	return any(link.link_doctype == doctype for link in doc.get("links") or [])


def _party_rules_for(doc) -> bool:
	return (_linked(doc, "Customer") and customer_rules_on()) or (_linked(doc, "Supplier") and supplier_rules_on())


def contact_validate(doc, method=None):
	"""Contact validate: a Saudi party's phone has at least 10 digits -- under the switch of the party it belongs to."""
	if _party_rules_for(doc):
		from steelforce_custom.backoffice import party_master_rules

		party_master_rules.validate_contact_phones(doc)


def address_validate(doc, method=None):
	"""Address validate: a Saudi B2B party's address is complete -- under the switch of the party it belongs to."""
	if _party_rules_for(doc):
		from steelforce_custom.backoffice import party_master_rules

		party_master_rules.validate_b2b_address(doc)


def selling_gate(doc, method=None):
	"""before_submit on Sales Invoice / Sales Order: no sale to a customer holding an expired document that carries a
	financial implication -- under the customer switch (and its POS switch)."""
	if not customer_rules_on():
		return
	from steelforce_custom.backoffice import party_documents

	party_documents.validate_party_at_transaction(doc)


def buying_gate(doc, method=None):
	"""validate on Purchase Order / Invoice / Receipt and Payment Entry: the supplier is complete (Tax ID, phone, email,
	a document) and holds no expired financial document -- under the switch of the party paid."""
	party_type = doc.get("party_type") or ("Supplier" if doc.get("supplier") else None)
	if party_type == "Customer":
		on = customer_rules_on()
	else:
		on = supplier_rules_on()
	if not on:
		return
	from steelforce_custom.backoffice import party_documents, supplier_validation

	if party_type != "Customer":
		supplier_validation.validate_supplier_at_transaction(doc)
	party_documents.validate_party_at_transaction(doc)


# ─── more sf_trading features, ready behind their own Back Office Settings switch (all off) ─────────────────────
def _on(fieldname) -> bool:
	return switches.is_on(fieldname, False)


def customer_receivable_account(doc, method=None):
	"""Customer before_save: a credit customer's own receivable ledger (switch "create_party_accounts"). Off: this
	site's "Party Account Auto - Customer" server script makes it."""
	if _on("create_party_accounts"):
		from steelforce_custom.backoffice import party_accounts

		party_accounts.create_customer_receivable_account(doc, method)


def supplier_payable_account(doc, method=None):
	"""Supplier before_save: the supplier's own payable ledger (switch "create_party_accounts")."""
	if _on("create_party_accounts"):
		from steelforce_custom.backoffice import party_accounts

		party_accounts.create_supplier_payable_account(doc, method)


def title_case_party(doc, method=None):
	"""Customer / Supplier: the name and ID in Title Case, acronyms kept (switch "title_case_customers_suppliers"). Off:
	this site's "Title Case Name" server scripts do it."""
	if _on("title_case_customers_suppliers"):
		from steelforce_custom.backoffice import title_case

		title_case.title_case_party(doc, method)


def title_case_rename(doc, method=None, old=None, new=None, merge=False):
	if _on("title_case_customers_suppliers"):
		from steelforce_custom.backoffice import title_case

		return title_case.title_case_rename(doc, method, old, new, merge)


def je_cost_center(doc, method=None):
	"""Journal Entry: each row's cost centre follows its Branch (switch "je_cost_center_from_branch"; it needs users in
	Branch Configuration, or every row's cost centre is cleared for the person to pick)."""
	if _on("je_cost_center_from_branch"):
		from steelforce_custom.backoffice import journal_entry_cost_center

		journal_entry_cost_center.set_cost_center_from_branch(doc, method)


def cost_center_branch(cost_center):
	"""hr_suite asks which Branch a cost centre belongs to for its payroll journals -- answered while the switch is on."""
	if _on("je_cost_center_from_branch"):
		from steelforce_custom.backoffice import journal_entry_cost_center

		return journal_entry_cost_center.cost_center_branch(cost_center)
	# off: hr_suite's own answer when no app answers -- a Branch named like the cost centre
	name = frappe.get_cached_value("Cost Center", cost_center, "cost_center_name") if cost_center else None
	return name if name and frappe.db.exists("Branch", name) else None


def employee_transfer_submit(doc, method=None):
	"""Employee Transfer on_submit: the employee's login moves to the new branch (switch "employee_transfer_moves_user")."""
	if _on("employee_transfer_moves_user"):
		from steelforce_custom.backoffice import employee_transfer_access

		employee_transfer_access.on_submit(doc, method)


def employee_transfer_cancel(doc, method=None):
	if _on("employee_transfer_moves_user"):
		from steelforce_custom.backoffice import employee_transfer_access

		employee_transfer_access.on_cancel(doc, method)


def branch_price_list(doc, method=None):
	"""before_validate: the document priced from its branch's Price List (Branch Configuration) -- switch
	"branch_price_lists". The branch-limited Item Price part of sf_trading is not copied: it patches ERPNext inside the
	server process the trading site shares."""
	if _on("branch_price_lists"):
		from steelforce_custom.backoffice import branch_price_list as bpl

		bpl.apply_branch_price_list(doc, method)
		# then every item row names the list that priced it (sf_trading 0.1.176)
		bpl.fill_row_price_lists(doc, method)


def branch_price_list_guard(doc, method=None):
	if _on("branch_price_lists"):
		from steelforce_custom.backoffice import branch_price_list as bpl

		bpl.validate_price_list_allowed(doc, method)


# ─── a second company: alternative cost centres and inter-company invoices ───────────────────────────────────────
# Copied for the day this site gets a second company (user, 23 Nov 2026); both OFF. An alternative cost centre may be
# any cost centre, this company's included (16 Dec 2026), so it is useful with one company too; an inter-company
# invoice needs an internal customer that represents another company.
ALT_CC_SWITCH = "alternative_cost_centers"
INTER_COMPANY_SWITCH = "inter_company_invoices"


def _alt_cc_dimension():
	"""The Alternative Cost Center accounting dimension, if it was ever made (it is made when the switch is first ticked)."""
	from steelforce_custom.backoffice import alternative_cost_center as acc

	return frappe.db.get_value("Accounting Dimension", {"document_type": acc.DOCTYPE}, ["name", "fieldname", "disabled"], as_dict=True)


def alt_cc_validate(doc, method=None):
	"""validate on every document: an alternative cost centre is an enabled leaf, of any company. A document type that
	does not carry the field (every one, until the dimension is made) costs one look in a cached list."""
	from steelforce_custom.backoffice import alternative_cost_center as acc

	if doc.doctype not in acc.carriers() or not _on(ALT_CC_SWITCH):
		return
	acc.validate_voucher(doc, method)


def alt_cc_sync(doc, method=None):
	"""Cost Center after_insert / on_update: its mirror kept in step -- once the dimension exists, even while switched off,
	so switching back on finds every mirror right."""
	from steelforce_custom.backoffice import alternative_cost_center as acc

	if _alt_cc_dimension():
		acc.sync_cost_center(doc, method)


def alt_cc_drop(doc, method=None):
	from steelforce_custom.backoffice import alternative_cost_center as acc

	if _alt_cc_dimension():
		acc.drop_cost_center(doc, method)


def alt_cc_rename(doc, method=None, old=None, new=None, merge=False):
	from steelforce_custom.backoffice import alternative_cost_center as acc

	if _alt_cc_dimension():
		acc.follow_rename(doc, method, old, new, merge)


def alt_cc_boot(bootinfo):
	"""boot_session: the forms that carry the field, so the desk filters its picker -- only while switched on."""
	if _on(ALT_CC_SWITCH):
		from steelforce_custom.backoffice import alternative_cost_center as acc

		acc.boot_carriers(bootinfo)


def alt_cc_after_migrate():
	"""after_migrate: while switched on, a document type ERPNext added since gets the field too."""
	if _on(ALT_CC_SWITCH):
		from steelforce_custom.backoffice import alternative_cost_center as acc

		acc.ensure_dimension()


def apply_alt_cc():
	"""Background job after Back Office Settings is saved. Ticked: the Alternative Cost Center dimension exists and is
	enabled -- the first time, a field is added to every accounting document and to the ledger, which is why this runs
	as a job. Unticked: a dimension made earlier is disabled -- ERPNext stops carrying it to the ledger and its fields go
	read-only (an empty read-only field is not shown). Nothing is deleted: vouchers that carry one keep it."""
	from erpnext.accounts.doctype.accounting_dimension.accounting_dimension import toggle_disabling

	from steelforce_custom.backoffice import alternative_cost_center as acc

	if _on(ALT_CC_SWITCH):
		acc.ensure_dimension()
		dim = _alt_cc_dimension()
		if dim and dim.disabled:
			frappe.db.set_value("Accounting Dimension", dim.name, "disabled", 0)
			toggle_disabling(frappe.as_json({"disabled": 0, "fieldname": dim.fieldname}))
	else:
		dim = _alt_cc_dimension()
		if not dim or dim.disabled:
			return
		frappe.db.set_value("Accounting Dimension", dim.name, "disabled", 1)
		toggle_disabling(frappe.as_json({"disabled": 1, "fieldname": dim.fieldname}))
	frappe.flags.accounting_dimensions = None
	frappe.flags.accounting_dimensions_details = None
	frappe.cache.delete_value(acc.CARRIERS_KEY)
	frappe.cache.delete_key("bootinfo")


def inter_company_si_submit(doc, method=None):
	"""Sales Invoice on_submit: a sale to an internal customer that represents another company makes that company's
	draft Purchase Invoice (switch "inter_company_invoices"). A POS sale to a walk-in customer stops at the first test."""
	if not doc.get("is_internal_customer") or not _on(INTER_COMPANY_SWITCH):
		return
	from steelforce_custom.backoffice import inter_company

	inter_company.sales_invoice_on_submit(doc, method)


def inter_company_pi_before_validate(doc, method=None):
	"""Purchase Invoice before_validate: acts only on the PI that inter_company_si_submit is making."""
	if getattr(frappe.flags, "in_inter_company_pi_creation", False):
		from steelforce_custom.backoffice import inter_company

		inter_company.purchase_invoice_before_validate(doc, method)


# ─── overdue alerts, one Stock Reconciliation account, negative return quantities (all off) ───────────────────────
# The daily overdue alert chimes and pops up on every desk page of each Accounts / Sales / Purchase Manager -- this site's
# till logins hold those roles -- and on this site it would report about 17,000 sales invoices every day.
OVERDUE_SWITCH = "overdue_invoice_alerts"
STOCK_RECO_SWITCH = "fixed_stock_reconciliation_account"
RETURN_QTY_SWITCH = "negate_return_quantities"


def overdue_alerts():
	"""Daily: sf_trading's overdue invoice alert, while its switch is ticked."""
	if _on(OVERDUE_SWITCH):
		from steelforce_custom.backoffice.api import overdue_notifications

		overdue_notifications.notify_overdue_invoices()


def stock_reco_fields():
	"""after_migrate: the Company's Stock Reconciliation Difference Account, shown while its switch is ticked."""
	from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

	from steelforce_custom.backoffice import stock_reconciliation_account as sra

	create_custom_fields(
		{
			"Company": [
				{
					"fieldname": sra.ACCOUNT_FIELD,
					"label": "Stock Reconciliation Difference Account",
					"fieldtype": "Link",
					"options": "Account",
					"insert_after": "default_expense_account",
					"depends_on": "eval:window.sfc_on && sfc_on('%s')" % STOCK_RECO_SWITCH,
					"ignore_user_permissions": 1,
					"no_copy": 1,
				}
			]
		},
		update=True,
	)


def stock_reco_set_account(doc, method=None):
	"""Stock Reconciliation before_validate: a blank Difference Account takes the Company's own."""
	if _on(STOCK_RECO_SWITCH):
		from steelforce_custom.backoffice import stock_reconciliation_account as sra

		sra.set_difference_account(doc, method)


def stock_reco_validate(doc, method=None):
	"""Stock Reconciliation validate: only the Company's own Difference Account."""
	if _on(STOCK_RECO_SWITCH):
		from steelforce_custom.backoffice import stock_reconciliation_account as sra

		sra.validate_difference_account(doc, method)


@frappe.whitelist()
def stock_reco_difference_account(purpose, company):
	"""Override of ERPNext's get_difference_account (what the form fills): the Company's own account while the switch
	is ticked, ERPNext's answer otherwise."""
	from erpnext.stock.doctype.stock_reconciliation.stock_reconciliation import get_difference_account

	if _on(STOCK_RECO_SWITCH):
		from steelforce_custom.backoffice import stock_reconciliation_account as sra

		return sra.get_difference_account(purpose, company)
	return get_difference_account(purpose, company)


# ─── the desk's view of the switches ─────────────────────────────────────────────────────────────────────────────
DESK_SWITCHES = {
	"selling_price_check": PRICE_SWITCH,
	STOCK_RECO_SWITCH: STOCK_RECO_SWITCH,
	RETURN_QTY_SWITCH: RETURN_QTY_SWITCH,
	"customer_rules": CUSTOMER_SWITCH,
	"supplier_rules": SUPPLIER_SWITCH,
	"clear_stock_entry_warehouses": "clear_stock_entry_warehouses",
	"sf_item_label": "sf_item_label",
	"je_cost_center_from_branch": "je_cost_center_from_branch",
	"branch_price_lists": "branch_price_lists",
	ALT_CC_SWITCH: ALT_CC_SWITCH,
	INTER_COMPANY_SWITCH: INTER_COMPANY_SWITCH,
}


def boot_session(bootinfo):
	"""The switches the copied screen scripts read (public/js/site_switches.js)."""
	bootinfo.sfc_switches = {key: _on(field) for key, field in DESK_SWITCHES.items()}


def on_settings_update(doc, method=None):
	"""Back Office Settings saved: the desk reads the switches again at its next load, and the new-master rules of
	party_documents.py start counting from the moment a master rule switch is first turned on."""
	frappe.cache.delete_key("bootinfo")
	if (doc.get(CUSTOMER_SWITCH) or doc.get(SUPPLIER_SWITCH)) and not doc.get("master_rules_from"):
		frappe.db.set_single_value(doc.doctype, "master_rules_from", frappe.utils.now_datetime(), update_modified=False)
	# the Alternative Cost Center dimension follows its switch, in a job (the first time it adds a field to every
	# accounting document); a save that leaves the switch and the dimension agreeing queues nothing
	dim = _alt_cc_dimension()
	want = bool(doc.get(ALT_CC_SWITCH))
	if want != bool(dim and not dim.disabled):
		frappe.enqueue("steelforce_custom.backoffice.site_switches.apply_alt_cc", queue="long", enqueue_after_commit=True)
		if want and not dim:
			frappe.msgprint(frappe._("The Alternative Cost Center field is being added to every accounting document. This takes a few minutes; reload the desk when it is done."), alert=True)
