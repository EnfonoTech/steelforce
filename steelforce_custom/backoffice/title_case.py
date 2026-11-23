# steelforce_custom/backoffice/title_case.py
"""Customer and Supplier names in Title Case -- the name AND the ID ("camel casing").

Steel Force Trading names customers and suppliers by their name (Selling Settings "Customer Naming By" =
Customer Name, the same for suppliers), so the ID IS the name a clerk typed. The Title Case that
used to run on Customer / Supplier `validate` only fixed the display name, and by then the ID had been
made from what was typed: a customer typed THE DAILY BREAD BAKERY WLL was shown as "The Daily Bread Bakery
Wll" and found in every link field as THE DAILY BREAD BAKERY WLL.

So the rule runs where the ID is made, and again where the name is edited:

* `before_insert`  -- before Frappe names the document, so the ID comes out in Title Case;
* `validate`       -- every save keeps the display name in Title Case (an old customer's ID is left alone:
                      only a rename changes an ID, and only a rename that goes through `before_rename`);
* `before_rename`  -- a rename from the desk is returned in Title Case too, so an ID cannot be put back
                      the old way by hand. A merge keeps the name of the record it merges into.

The rule: every run of letters gets a capital first letter and the rest lower case. A digit, a space
or any mark ends a run, so "W.L.L" stays "W.L.L", "AL-AWANI & SONS" becomes "Al-Awani & Sons" and
"E2E" stays "E2E". An apostrophe between two letters is part of the word ("O'BRIEN" is "O'Brien",
"JOHN'S" is "John's"). Letters of any script count as letters, so an Arabic name has nothing to change
and a Latin letter with an accent keeps its word whole. Runs of spaces are collapsed to one.

Switch: Back Office Settings > "Save Master Names in Title Case". ON unless unticked (a site that never
stored it, or has not migrated the field yet, counts as ON -- see switches.py). Unticked, nothing here does anything.

**The other masters (2026-11-18, owner: "need it throughout all the masters, except item").** A Company, Customer Group, Supplier Group,
Territory, Sales Person, Department, Designation, Employee, Driver, Bank and Bank Account name is kept in Title Case the same
way (`MASTER_NAME_FIELDS`), but by a gentler rule (`master_case`): a word of two to four capitals stays as typed when the name has
lower case in it, so `Steel Force Trading WLL`, `MS Angle Bar` and `HR Manager` keep their acronyms; a name typed wholly in
capitals has no such information and is plain Title Case (`VEECEE GLOBAL PVT LTD.` is `Veecee Global Pvt Ltd.`). Customers and
Suppliers keep the strict rule above. Not covered, on purpose: an Item (always capitals, item_master_capitals), and the masters
that hold codes (Branch, Warehouse, Cost Center, Account, UOM, Brand, Mode of Payment, Payment Term: SFSB, SFB, DRUM, CASH).
Existing records are not touched. A name that is part of the ID (a Company, a Group, a Designation, a Bank, a Department, a Bank
Account) is put in Title Case when the record is made, or when it is renamed from the desk for those named by their ID: saving
an old one later does not change the field, which would leave it different from its ID (and a Company's name cannot be changed
after it is made). An Employee's and a Driver's name has no such tie, so every save keeps those in Title Case.
"""

from __future__ import annotations

import re

import frappe
from frappe.utils import cstr

from steelforce_custom.backoffice import switches

SETTINGS = "Back Office Settings"
SWITCH = "title_case_masters"

#: the field each master takes its name from, and the global default that makes the name its ID
NAME_FIELD = {"Customer": "customer_name", "Supplier": "supplier_name"}
NAMED_BY = {"Customer": ("cust_master_name", "Customer Name"), "Supplier": ("supp_master_name", "Supplier Name")}


def title_case(text) -> str:
	"""`text` in Title Case, by the rule in the module docstring."""
	words = " ".join(cstr(text).split())
	out = []
	capital_next = True
	apostrophe_used = False
	for i, ch in enumerate(words):
		if ch.isalpha():
			out.append(ch.upper() if capital_next else ch.lower())
			capital_next = False
		elif (
			ch in "'’"
			and not capital_next
			and not apostrophe_used
			and i + 1 < len(words)
			and words[i + 1].isalpha()
		):
			# O'Brien, John's: the word goes on
			out.append(ch)
			apostrophe_used = True
		else:
			out.append(ch)
			capital_next = True
			apostrophe_used = False
	return "".join(out)


def switched_on() -> bool:
	"""The settings switch: ON unless somebody unticked it (see switches.py for how "never set" and "not there yet" read)."""
	return switches.is_on(SWITCH)


def title_case_party(doc, method=None):
	"""before_insert and validate on Customer / Supplier: the name in Title Case.

	On insert this runs before the ID is made, so a customer or supplier named by its name gets a
	Title Case ID. On a save of an existing one it fixes the display name only.
	"""
	field = NAME_FIELD.get(doc.doctype)
	if not field or not switched_on():
		return
	name = doc.get(field)
	if not name:
		return
	fixed = title_case(name)
	if fixed != name:
		setattr(doc, field, fixed)


def title_case_rename(doc, method=None, old=None, new=None, merge=False):
	"""before_rename on Customer / Supplier: the new ID in Title Case, when the ID is the name.

	Returned, not set: Frappe takes the name a before_rename hook returns as the new one. A customer
	named by a naming series is left as given (CUST-0001 is not a name), and so is a merge, which must
	keep the spelling of the record it merges into.
	"""
	if merge or not new or doc.doctype not in NAMED_BY or not switched_on():
		return None
	default, by_name = NAMED_BY[doc.doctype]
	if frappe.defaults.get_global_default(default) != by_name:
		return None
	fixed = title_case(new)
	return fixed if fixed and fixed != new else None


#: the masters (besides Customer and Supplier) whose name is put in Title Case, and the field(s) that hold it
MASTER_NAME_FIELDS = {
	"Company": ("company_name",),
	"Customer Group": ("customer_group_name",),
	"Supplier Group": ("supplier_group_name",),
	"Territory": ("territory_name",),
	"Sales Person": ("sales_person_name",),
	"Department": ("department_name",),
	"Designation": ("designation_name",),
	"Employee": ("first_name", "middle_name", "last_name", "employee_name"),
	"Driver": ("full_name",),
	"Bank": ("bank_name",),
	"Bank Account": ("account_name",),
}
#: of those, the ones whose ID is the name typed (a rename from the desk is put in Title Case too). A Department and a Bank
#: Account carry a suffix in their ID ("Accounts - SFB"), an Employee and a Driver a series: left as given.
ID_IS_THE_NAME = ("Company", "Customer Group", "Supplier Group", "Territory", "Sales Person", "Designation", "Bank")
#: of those, the ones kept in Title Case on every save: their name is not part of the ID. For the rest the name is put in
#: Title Case only when the record is made
KEPT_ON_EVERY_SAVE = ("Employee", "Driver")

#: a run of letters of any script (an apostrophe between two letters is part of the word, as in title_case)
_WORD = re.compile(r"[^\W\d_]+(?:['’][^\W\d_]+)?")
#: a word this short, typed in capitals, may be an acronym
ACRONYM_LENGTHS = (2, 3, 4)


def master_case(text) -> str:
	"""`text` in Title Case, keeping acronyms. A word of two to four capital letters stays as typed when the name also
	has lower case in it (WLL, LLP, MS, HR, VAT). A name typed wholly in capitals tells nothing about which words are
	acronyms, so it is plain Title Case. Any other word: a capital first letter and the rest lower case."""
	words = " ".join(cstr(text).split())
	cased = [ch for ch in words if ch.isalpha() and ch.lower() != ch.upper()]
	if not cased or all(ch.isupper() for ch in cased):
		return title_case(words)

	def one(match):
		word = match.group(0)
		letters = word.replace("'", "").replace("’", "")
		if len(letters) in ACRONYM_LENGTHS and word.isupper():
			return word
		return word[0].upper() + word[1:].lower()

	return _WORD.sub(one, words)


def _system_run() -> bool:
	"""An install, a patch or a migrate sets masters up from fixtures and the setup wizard: left exactly as they are."""
	flags = frappe.flags
	return bool(flags.in_install or flags.in_patch or flags.in_migrate)


def title_case_master(doc, method=None):
	"""before_insert and validate on the masters of MASTER_NAME_FIELDS: the name in Title Case (`master_case`).

	On insert this runs before the ID is made, so a Company, Group or Designation named by its name gets a Title Case ID. A
	save of an existing one changes the name only for KEPT_ON_EVERY_SAVE; an old ID is left alone, only a rename changes it."""
	fields = MASTER_NAME_FIELDS.get(doc.doctype)
	if not fields or _system_run() or not switched_on():
		return
	if not doc.is_new() and doc.doctype not in KEPT_ON_EVERY_SAVE:
		return  # the name is part of its ID: an old one is changed only by a rename
	# an Employee's full name is its parts joined: when it is, it is rebuilt from the parts as they come out, so the two agree
	parts = ("first_name", "middle_name", "last_name")
	joined = " ".join(" ".join(cstr(doc.get(f)).split()) for f in parts if doc.get(f)) if doc.doctype == "Employee" else None
	for field in fields:
		value = doc.get(field)
		if not value or not isinstance(value, str):
			continue
		fixed = master_case(value)
		if doc.doctype == "Employee" and field == "employee_name" and " ".join(value.split()) == joined:
			fixed = " ".join(cstr(doc.get(f)) for f in parts if doc.get(f))
		if fixed != value:
			doc.set(field, fixed)


def title_case_master_rename(doc, method=None, old=None, new=None, merge=False):
	"""before_rename on the masters named by their ID: the new ID in Title Case. Returned, not set: Frappe takes the name a
	before_rename hook returns. A merge keeps the spelling of the record it merges into."""
	if merge or not new or doc.doctype not in ID_IS_THE_NAME or _system_run() or not switched_on():
		return None
	fixed = master_case(new)
	return fixed if fixed and fixed != new else None
