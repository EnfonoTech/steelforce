# apps/steelforce_custom/steelforce_custom/company_scope.py
"""Masters with no company of their own, kept to the document's company.

Branch, Price List, Sales Person, Mode of Payment and Alternative Cost Center carry no `company`
field, so ERPNext offers every one of them on every company's documents. With a second trading
company on the site (Oman, 2026-11-26) a Bahrain branch, a BHD price list or a Bahrain salesman
could land on an Oman invoice. What ties each of them to a company here:

  Branch                   its Branch Configuration's company (else Branch > Company)
  Price List               the companies whose Branch Configuration lists it; a list no branch
                           names belongs to whichever company trades in its currency (the
                           company currency, or the document's own currency)
  Sales Person             its Applicable Companies rows (Salesperson Company); with none, the
                           company of its Employee; with neither, every company
  Mode of Payment          the companies it has an account row for; with none, every company
  Alternative Cost Center  its Company (cc_company)

A master with no company at all stays offered everywhere, so a site that has configured nothing
behaves as before. The pickers on the vouchers ask the queries below (public/js/company_scope.js);
`validate_company_links` refuses the same thing at save, because a picker is not a gate: a value
can be typed, pasted, copied from another document or sent through the API.
"""

import frappe
from frappe import _
from frappe.utils import cint

#: masters whose rows each name a company (Item Defaults) -- checked row by row
ROW_COMPANY_MASTERS = ("Item", "Item Group", "Brand", "Customer")

#: the vouchers both the pickers and the save check cover
VOUCHERS = (
	"Quotation", "Sales Order", "Sales Invoice", "Delivery Note", "POS Invoice",
	"Supplier Quotation", "Purchase Order", "Purchase Receipt", "Purchase Invoice",
	"Material Request", "Stock Entry", "Stock Reconciliation", "Landed Cost Voucher",
	"Payment Entry", "Journal Entry", "Payment Request", "Payment Advice", "Expense Claim",
)


# ── which companies a master belongs to (None = every company) ──────────────────

def branch_companies(branch):
	companies = set(frappe.get_all("Branch Configuration", filters={"branch": branch}, pluck="company"))
	companies.discard(None)
	if not companies and frappe.get_meta("Branch").has_field("custom_company"):
		own = frappe.db.get_value("Branch", branch, "custom_company")
		companies = {own} if own else set()
	return companies or None


def price_list_companies(price_list):
	"""Companies whose Branch Configuration names the list, or None when no branch does."""
	if not frappe.db.table_exists("Branch Configuration Price List"):
		return None
	parents = frappe.get_all("Branch Configuration Price List",
		filters={"parenttype": "Branch Configuration", "price_list": price_list}, pluck="parent")
	if not parents:
		return None
	return set(frappe.get_all("Branch Configuration", filters={"name": ["in", parents]}, pluck="company")) or None


def sales_person_companies(sales_person):
	rows = set(frappe.get_all("Salesperson Company",
		filters={"parent": sales_person, "parenttype": "Sales Person"}, pluck="company")) \
		if frappe.db.table_exists("Salesperson Company") else set()
	rows.discard(None)
	if rows:
		return rows
	employee = frappe.db.get_value("Sales Person", sales_person, "employee")
	company = employee and frappe.db.get_value("Employee", employee, "company")
	return {company} if company else None


def mode_of_payment_companies(mode_of_payment):
	companies = set(frappe.get_all("Mode of Payment Account",
		filters={"parent": mode_of_payment, "parenttype": "Mode of Payment"}, pluck="company"))
	companies.discard(None)
	return companies or None


def alternative_cost_center_companies(name):
	company = frappe.db.get_value("Alternative Cost Center", name, "cc_company")
	return {company} if company else None


OWNERS = {
	"Branch": branch_companies,
	"Sales Person": sales_person_companies,
	"Mode of Payment": mode_of_payment_companies,
	"Alternative Cost Center": alternative_cost_center_companies,
}


def allowed(doctype, name, company, currencies=()):
	"""May `name` (a `doctype` master) be used on a document of `company`?"""
	if doctype == "Price List":
		companies = price_list_companies(name)
		if companies is not None:
			return company in companies
		currency = frappe.get_cached_value("Price List", name, "currency")
		return not currency or currency in set(currencies)
	owner = OWNERS.get(doctype)
	if not owner:
		return True
	companies = owner(name)
	return companies is None or company in companies


# ── the save check ──────────────────────────────────────────────────────────────

def _mapped_from_another_company(doc):
	"""An inter-company document copies its fields from the other company's document."""
	return bool(doc.get("is_internal_customer") or doc.get("is_internal_supplier")
		or doc.get("inter_company_invoice_reference") or doc.get("inter_company_order_reference")
		or doc.get("inter_company_reference"))


def validate_company_links(doc, method=None):
	"""validate: refuse a Branch / Price List / Sales Person / Mode of Payment / Alternative Cost
	Center that belongs to another company, on the document or any of its rows.

	A row with a company of its own (Item Defaults on Item / Item Group / Brand) is checked against
	that company; every other row against the document's."""
	if (doc.flags.ignore_company_scope or frappe.flags.in_import or frappe.flags.in_migrate
			or frappe.flags.in_patch or _mapped_from_another_company(doc)):
		return

	# a Customer has no `company`: its Company is custom_company (customer_company.py)
	head = doc.get("company") or (doc.get("custom_company") if doc.doctype == "Customer" else None)
	seen, wrong = {}, []
	for d in [doc, *doc.get_all_children()]:
		company = head
		if d is not doc and d.meta.has_field("company") and d.get("company"):
			company = d.get("company")
		if not company:
			continue
		currencies = {frappe.get_cached_value("Company", company, "default_currency"), doc.get("currency")}
		currencies.discard(None)
		for df in d.meta.get_link_fields():
			if df.options != "Price List" and df.options not in OWNERS:
				continue
			value = d.get(df.fieldname)
			if not value:
				continue
			key = (df.options, value, company, tuple(sorted(currencies)))
			if key not in seen:
				seen[key] = allowed(df.options, value, company, currencies)
			if seen[key]:
				continue
			where = (_("Row %s (%s)") % (d.idx, _(d.meta.name))) if d is not doc else _(df.label)
			wrong.append("%s: %s %s, not %s" % (where, _(df.options), frappe.bold(value), frappe.bold(company)))

	if wrong:
		frappe.throw(
			_("These belong to another company:") + "<br>" + "<br>".join(dict.fromkeys(wrong)),
			title=_("Not for this company"),
		)


# ── the pickers ─────────────────────────────────────────────────────────────────

def _owners_map(child, key, parenttype=None):
	"""{master: {companies}} in one read: `child` rows carrying (key, company)."""
	filters = {"parenttype": parenttype} if parenttype else {}
	out = {}
	for row in frappe.get_all(child, filters=filters, fields=[key, "company"]):
		if row.get(key) and row.company:
			out.setdefault(row.get(key), set()).add(row.company)
	return out


def _branch_owners():
	owners = _owners_map("Branch Configuration", "branch")
	if frappe.get_meta("Branch").has_field("custom_company"):
		for row in frappe.get_all("Branch", filters={"custom_company": ["is", "set"]}, fields=["name", "custom_company"]):
			owners.setdefault(row.name, {row.custom_company})
	return owners


def _other_companies_only(owners, company):
	"""Masters that belong to some company but not this one."""
	return [name for name, companies in owners.items() if company not in companies]


@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def branch_query(doctype, txt, searchfield, start, page_len, filters):
	"""Branches of the company, plus branches tied to no company. Read through get_list so the
	user's own Branch permissions still apply."""
	company = (filters or {}).get("company")
	conditions = [["name", "like", "%" + (txt or "") + "%"]]
	if company:
		other = _other_companies_only(_branch_owners(), company)
		if other:
			conditions.append(["name", "not in", other])
	return frappe.get_list("Branch", filters=conditions, fields=["name"], order_by="name",
		limit_start=cint(start), limit_page_length=cint(page_len) or 20, as_list=True)


@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def mode_of_payment_query(doctype, txt, searchfield, start, page_len, filters):
	"""Modes of payment with an account for the company (or no account rows at all), honouring the
	user's Mode of Payment permissions (Branch Configuration generates them)."""
	filters = filters or {}
	company = filters.get("company")
	conditions = [["enabled", "=", 1], ["name", "like", "%" + (txt or "") + "%"]]
	if filters.get("exclude_type"):
		conditions.append(["type", "!=", filters.get("exclude_type")])
	if company:
		other = _other_companies_only(_owners_map("Mode of Payment Account", "parent", "Mode of Payment"), company)
		if other:
			conditions.append(["name", "not in", other])
	return frappe.get_list("Mode of Payment", filters=conditions, fields=["name", "type"], order_by="name",
		limit_start=cint(start), limit_page_length=cint(page_len) or 20, as_list=True)
