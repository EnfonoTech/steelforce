# steelforce_custom/backoffice/branch_price_list.py
"""Branch-wise pricing, owned by Branch Configuration.

The ask was branch-wise Item Price. Item Price already keys on a Price List and ERPNext prices a
document from the list named on it, so the way to price a branch differently is to give the branch
its own price list -- not to teach Item Price about branches, which would mean patching
`erpnext.stock.get_item_details.get_item_price`, overriding Item Price's duplicate check, and then
re-teaching Pricing Rules, the minimum-margin check, the item-search dropdown and the POS the same
trick one at a time.

That was the first answer. A price that differs per branch INSIDE one list was asked for next, and that
one has to live on Item Price (Applicable Branches), so Item Price was taught after all -- the lookup
wrapped, the duplicate check redone, the readers in this app updated: see item_price_branch.py. This
module is unchanged by it in one respect: it still decides which lists a branch may use and which is its
default. The Item Price table decides which prices inside those lists reach the branch.

**Where the mapping lives.** On Branch Configuration, beside the branch's modes of payment, its
warehouses, its cost centers and its users. That is already the one place a branch is described and
the one place its access is controlled, so a price list belongs there too -- and it lets a branch
carry several lists with one marked **Default**, which a field on Price List could not express.

  * No rows on the branch -> nothing changes. The branch is priced from the customer's or the
    company's default list and every price list stays selectable, exactly as before.
  * Rows, one marked Default -> documents for that branch are priced from the default, and the
    Price List field only offers the branch's own lists. A branch with a single row needs no tick:
    one list is its own default.
  * A branch may hold one default selling list and one default buying list, no more. Two defaults
    of a kind would each be a valid answer to "what is this branch priced from", and the document
    would take whichever the query returned first.

A branch list holds differences, not a whole catalogue
------------------------------------------------------
ERPNext prices a row from ONE list. Swap the list and any item that list does not price returns
nothing -- `get_price_list_rate_for` gives None and the row keeps whatever it had, which on a new
row is zero. A branch pricing twenty items differently would therefore zero-rate the other sixteen
thousand. So a row the branch's list is silent about falls back to the list the document would
otherwise have used.

What gets replaced, and what does not
-------------------------------------
Applied at `before_validate`, the last point before the controller prices the rows. It sets the
price list when the document is carrying a *default* one -- empty, or the party's, or the group's,
or the global Selling/Buying Settings default, or another branch's list. A list somebody chose
deliberately from the branch's own set is left alone. On the form the switch is immediate, on
`branch` change, so nobody types against prices that move at save.
"""

import frappe
from frappe import _
from frappe.utils import cint, flt

from steelforce_custom.backoffice import item_price_branch

CHILD = "Branch Configuration Price List"
TABLE_FIELD = "price_list"

# The price list field each side of the business keeps its answer in.
PRICE_LIST_FIELD = {"selling": "selling_price_list", "buying": "buying_price_list"}

SELLING_DOCTYPES = ("Quotation", "Sales Order", "Delivery Note", "Sales Invoice")
BUYING_DOCTYPES = ("Supplier Quotation", "Purchase Order", "Purchase Receipt", "Purchase Invoice")


def kind_for(doctype: str) -> str | None:
	if doctype in SELLING_DOCTYPES:
		return "selling"
	if doctype in BUYING_DOCTYPES:
		return "buying"
	return None


# ─── Reading the configuration ────────────────────────────────────────────────

def _rows(branch: str) -> list:
	"""The branch's price list rows, or nothing when the branch names none."""
	if not branch or not frappe.db.table_exists(CHILD):
		return []
	return frappe.get_all(
		CHILD,
		filters={"parent": branch, "parenttype": "Branch Configuration"},
		fields=["price_list", "is_default", "idx"],
		order_by="idx asc",
		ignore_permissions=True,
	)


def _of_kind(rows: list, kind: str) -> list:
	"""Only the rows whose price list is enabled and serves this side of the business."""
	names = [row.price_list for row in rows if row.price_list]
	if not names:
		return []

	usable = set(
		frappe.get_all(
			"Price List",
			filters={"name": ["in", names], "enabled": 1, kind: 1},
			pluck="name",
			ignore_permissions=True,
		)
	)
	return [row for row in rows if row.price_list in usable]


def allowed_price_lists(branch: str, kind: str) -> list:
	"""Every price list this branch may use on this side. Empty means "no opinion"."""
	if kind not in PRICE_LIST_FIELD:
		return []
	return [row.price_list for row in _of_kind(_rows(branch), kind)]


def default_price_list(branch: str, kind: str) -> str | None:
	"""What this branch is priced from: its default row, or its only row."""
	rows = _of_kind(_rows(branch), kind)
	if not rows:
		return None

	default = next((row for row in rows if cint(row.is_default)), None)
	if default:
		return default.price_list
	# a branch with a single list of this kind needs no tick to mean it
	return rows[0].price_list if len(rows) == 1 else None


def branch_managed_lists(kind: str) -> set:
	"""Every price list any branch names, so a switch of branch can replace another's list."""
	if not frappe.db.table_exists(CHILD):
		return set()
	rows = frappe.get_all(
		CHILD,
		filters={"parenttype": "Branch Configuration", "price_list": ["is", "set"]},
		fields=["price_list", "is_default", "idx"],
		ignore_permissions=True,
	)
	return {row.price_list for row in _of_kind(rows, kind)}


@frappe.whitelist()
def get_branch_price_list(branch: str, kind: str = "selling") -> dict:
	"""What the form asks when a branch is chosen: the default, and what may be picked."""
	if not branch or kind not in PRICE_LIST_FIELD:
		return {"default": None, "allowed": []}
	return {"default": default_price_list(branch, kind), "allowed": allowed_price_lists(branch, kind)}


@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def branch_price_list_query(doctype, txt, searchfield, start, page_len, filters):
	"""Link query: the price lists a branch may use, for the Price List field on a document.

	Falls back to every enabled list of that kind when the branch names none, so a site that has
	not configured anything sees exactly what it always saw.
	"""
	filters = filters or {}
	kind = filters.get("kind") or "selling"
	allowed = allowed_price_lists(filters.get("branch"), kind)

	# kind "any": a master's default list (Item Defaults) may be a selling or a buying one
	conditions = {"enabled": 1}
	if kind in PRICE_LIST_FIELD:
		conditions[kind] = 1
	if allowed:
		conditions["name"] = ["in", allowed]
	if txt:
		conditions["name"] = ["like", f"%{txt}%"] if not allowed else ["in", [a for a in allowed if txt.lower() in a.lower()]]

	rows = frappe.get_all(
		"Price List",
		filters=conditions,
		fields=["name", "currency"],
		order_by="name asc",
	)
	# and only the document company's lists (company_scope.py): another company's branch list, or a
	# list in another currency, is not offered -- a BHD list priced an Oman invoice 1:1 on UAT
	company = filters.get("company")
	if company:
		from steelforce_custom.backoffice.company_scope import allowed as company_allows

		currencies = {frappe.get_cached_value("Company", company, "default_currency"), filters.get("currency")}
		currencies.discard(None)
		rows = [row for row in rows if company_allows("Price List", row.name, company, currencies)]
	start, page_len = cint(start), cint(page_len) or 20
	return [[row.name, row.currency] for row in rows[start:start + page_len]]


# ─── Applying it to a document ────────────────────────────────────────────────

def _default_price_lists(doc, kind: str) -> set:
	"""Price lists that count as "nobody chose this" on this document."""
	defaults = {None, ""}

	if kind == "selling":
		defaults.add(frappe.db.get_single_value("Selling Settings", "selling_price_list"))
		party = doc.get("customer") or doc.get("party_name")
		if party and frappe.db.exists("Customer", party):
			customer = frappe.get_cached_value(
				"Customer", party, ["default_price_list", "customer_group"], as_dict=True
			)
			defaults.add(customer.default_price_list)
			if customer.customer_group:
				defaults.add(
					frappe.get_cached_value("Customer Group", customer.customer_group, "default_price_list")
				)
	else:
		defaults.add(frappe.db.get_single_value("Buying Settings", "buying_price_list"))
		party = doc.get("supplier")
		if party and frappe.db.exists("Supplier", party):
			supplier = frappe.get_cached_value(
				"Supplier", party, ["default_price_list", "supplier_group"], as_dict=True
			)
			defaults.add(supplier.default_price_list)
			if supplier.supplier_group:
				defaults.add(
					frappe.get_cached_value("Supplier Group", supplier.supplier_group, "default_price_list")
				)

	return defaults


def apply_branch_price_list(doc, method=None):
	"""before_validate: price the document from its branch's default list, if it has one."""
	kind = kind_for(doc.doctype)
	if not kind:
		return

	branch = doc.get("branch")
	if not branch:
		return

	fieldname = PRICE_LIST_FIELD[kind]
	wanted = default_price_list(branch, kind)
	if not wanted:
		return

	current = doc.get(fieldname)
	if current == wanted:
		return

	# Replaceable: the default list, or a list some other branch manages (the branch was switched).
	# Not replaceable: a list from this branch's own set, which somebody picked on purpose.
	if current in allowed_price_lists(branch, kind):
		return
	if not (current in _default_price_lists(doc, kind) or current in branch_managed_lists(kind)
			or _other_companys_list(doc, current)):
		return

	doc.set(fieldname, wanted)
	# the currency and conversion rate belong to the list, so let the controller re-read them
	doc.set("price_list_currency", None)
	doc.set("plc_conversion_rate", None)
	# a row that named the document's old list (row_price_list.js copies it onto every new row)
	# follows it; a row that picked another list on purpose keeps its own
	if current:
		for row in doc.get("items") or []:
			if row.get("custom_price_list") == current:
				row.custom_price_list = wanted

	_fill_gaps_from(doc, fallback=current, branch_list=wanted)


#: the selling documents whose item rows carry their own Price List (custom_price_list)
ROW_PRICE_LIST_DOCTYPES = ("Quotation", "Sales Order", "Sales Invoice")


def fill_row_price_lists(doc, method=None):
	"""before_validate (after apply_branch_price_list): a row with no Price List of its own gets the
	document's, so every row says which list priced it.

	The form copies the header list onto a row only from `items_add`, which fires for "Add Row" but not
	for the first row a new document opens with, nor for rows added by code (item search, barcode, API,
	vansale) -- so row 1 was almost always blank (UAT 2026-11-26: 64 of 66 blank rows were row 1), and
	documents mapped from it carried the blank on. A blank row was always priced from the header list, so
	filling it changes no rate."""
	header = doc.get("selling_price_list")
	if not header or doc.doctype not in ROW_PRICE_LIST_DOCTYPES:
		return
	for row in doc.get("items") or []:
		if row.meta.has_field("custom_price_list") and not row.get("custom_price_list"):
			row.custom_price_list = header


def _other_companys_list(doc, price_list) -> bool:
	"""A list that belongs to another company (company_scope.py) is never a deliberate choice on
	this company's document, so the branch's own list may replace it (Oman drafts carried the BHD
	Standard Selling-Bahrain, 2026-11-26)."""
	company = doc.get("company")
	if not (company and price_list):
		return False
	from steelforce_custom.backoffice.company_scope import allowed

	currencies = {frappe.get_cached_value("Company", company, "default_currency"), doc.get("currency")}
	currencies.discard(None)
	return not allowed("Price List", price_list, company, currencies)


def validate_price_list_allowed(doc, method=None):
	"""validate: a document may only use a price list its branch is configured for.

	Only bites when the branch names lists at all -- a branch with none has no opinion, and every
	document on a site that has configured nothing passes untouched.
	"""
	kind = kind_for(doc.doctype)
	if not kind:
		return

	branch = doc.get("branch")
	chosen = doc.get(PRICE_LIST_FIELD[kind])
	if not branch or not chosen:
		return

	allowed = allowed_price_lists(branch, kind)
	if not allowed or chosen in allowed:
		return

	frappe.throw(
		_("{0} is not one of the price lists branch {1} may use: {2}.").format(
			frappe.bold(chosen), frappe.bold(branch), ", ".join(allowed)
		),
		title=_("Price List Not Allowed for This Branch"),
	)


def _fill_gaps_from(doc, fallback: str, branch_list: str):
	"""Price the rows the branch's list says nothing about, from the list it replaced.

	Runs at before_validate, so the controller prices the rest immediately afterwards and simply
	finds these rows already carrying a rate -- `get_price_list_rate` leaves a row alone when it
	finds no Item Price, rather than zeroing it.
	"""
	if not fallback or fallback == branch_list:
		return
	# a list in another currency (another company's list, 2026-11-26) has no rate this document can use
	currencies = frappe.get_all("Price List", filters={"name": ["in", [fallback, branch_list]]}, pluck="currency")
	if len(set(currencies)) > 1:
		return

	rows = [row for row in (doc.get("items") or []) if row.get("item_code")]
	if not rows:
		return

	# an Item Price may itself be limited to some branches (item_price_branch.py): only the prices a
	# document of this branch can see count, on the branch's list and on the one it replaced
	branch = doc.get("branch")
	priced_on_branch = {
		price.item_code
		for price in item_price_branch.visible(
			frappe.get_all(
				"Item Price",
				filters={
					"price_list": branch_list,
					"item_code": ["in", list({row.item_code for row in rows})],
				},
				fields=["name", "item_code"],
				ignore_permissions=True,
			),
			branch,
			name_of=lambda price: price.name,
		)
	}

	gaps = [row for row in rows if row.item_code not in priced_on_branch]
	if not gaps:
		return

	fallback_rates = {}
	for price in item_price_branch.visible(
		frappe.get_all(
			"Item Price",
			filters={
				"price_list": fallback,
				"item_code": ["in", list({row.item_code for row in gaps})],
			},
			fields=["name", "item_code", "price_list_rate"],
			order_by="valid_from desc",
			ignore_permissions=True,
		),
		branch,
		name_of=lambda price: price.name,
	):
		# newest first, and the branch's own ahead of the general one: the first seen wins
		fallback_rates.setdefault(price.item_code, flt(price.price_list_rate))
	if not fallback_rates:
		return

	for row in gaps:
		rate = fallback_rates.get(row.item_code)
		if not rate:
			continue
		# only where the branch has nothing to say: a rate somebody typed is never overwritten
		if flt(row.get("price_list_rate")) and flt(row.get("rate")):
			continue
		row.price_list_rate = rate
		if not flt(row.get("rate")):
			row.rate = rate


# ─── Guarding the configuration itself ────────────────────────────────────────

def validate_branch_price_lists(doc, method=None):
	"""Called from the Branch Configuration controller: one default per side, no repeats."""
	rows = doc.get(TABLE_FIELD) or []
	if not rows:
		return

	seen = set()
	for row in rows:
		if not row.price_list:
			continue
		if row.price_list in seen:
			frappe.throw(
				_("Price list {0} is listed twice on this branch.").format(frappe.bold(row.price_list)),
				title=_("Duplicate Price List"),
			)
		seen.add(row.price_list)

		if not frappe.db.get_value("Price List", row.price_list, "enabled"):
			frappe.throw(
				_("Price list {0} is disabled.").format(frappe.bold(row.price_list)),
				title=_("Price List Disabled"),
			)

	for kind in ("selling", "buying"):
		defaults = [
			row.price_list
			for row in rows
			if cint(row.is_default)
			and row.price_list
			and frappe.db.get_value("Price List", row.price_list, kind)
		]
		if len(defaults) > 1:
			frappe.throw(
				_("Only one {0} price list can be the default for this branch. {1} are both ticked.").format(
					_(kind), frappe.bold(", ".join(defaults))
				),
				title=_("More Than One Default"),
			)
