# steelforce_custom/backoffice/branch_required.py
"""A Quotation and a Sales Order cannot be saved with no Branch.

Everything that prices a selling document by branch reads the document's Branch: the minimum selling price
(an Item Price may be limited to some branches, selling_price_validation.py), the branch's default Price List and
the Price Lists it may use (branch_price_list.py), and the branch-wise reports. A document with no Branch is priced
from the general Item Prices alone, which can be a lower floor than the one a colleague with a branch is held to, and
it falls out of the branch-wise credit report.

So the Branch is asked for on the document itself:

  * a blank Branch is first taken from the document's warehouse (inter_branch.auto_set_branch_from_warehouse, run in
    before_validate ahead of the dimension push and the branch Price List), so most documents never meet this check;
  * a Branch still blank after that is refused, for every user (the warehouse fill itself skips Administrator and
    System Manager, but the floor they are held to is no different);
  * the desk marks the Branch field required (public/js/branch_required.js) and the rate check asks for the Branch
    before it quotes a floor (public/js/selling_price_realtime.js).

An order to an internal (inter-company) customer is made by the system from the other company's Purchase Order and is
not held to it. `Back Office Settings > Sales > Require a Branch on Quotation and Sales Order` switches the rule off; a
switch nobody stored is ON (switches.py), so the rule stands on a site that has not migrated the field yet. Patches,
installs and migrations are never held to it, and a data fix can set `doc.flags.ignore_branch_required`.
"""

import frappe
from frappe import _
from frappe.utils import cint

from steelforce_custom.backoffice import switches

SWITCH = "require_branch_on_selling_documents"


def is_required() -> bool:
	"""Is the rule on? A switch nobody stored is ON."""
	return switches.is_on(SWITCH)


def validate(doc, _method=None):
	"""Quotation and Sales Order validate: refuse a document with no Branch."""
	if doc.get("branch"):
		return
	# a site where the Branch Accounting Dimension has not been made yet has no field to fill
	if not doc.meta.has_field("branch"):
		return
	if doc.flags.get("ignore_branch_required") or cint(doc.get("is_internal_customer")):
		return
	if frappe.flags.get("in_patch") or frappe.flags.get("in_install") or frappe.flags.get("in_migrate"):
		return
	if not is_required():
		return

	frappe.throw(
		_(
			"Select the Branch. A {0} is priced and reported by branch: the minimum selling price, the branch's Price "
			"List and the branch-wise reports all depend on it."
		).format(_(doc.doctype)),
		title=_("Branch Required"),
	)


def boot_session(bootinfo):
	"""boot_session: tell the desk whether to ask for a Branch (public/js/branch_required.js)."""
	bootinfo["sf_branch_required"] = 1 if is_required() else 0


def clear_boot_cache(doc, _method=None):
	"""Back Office Settings on_update: the desk keeps each user's boot cached, so flipping the switch would otherwise
	show only after they log in again."""

	def on(value):
		return value in (None, "") or bool(cint(value))

	before = doc.get_doc_before_save()
	if before and on(before.get(SWITCH)) == on(doc.get(SWITCH)):
		return
	frappe.cache.delete_key("bootinfo")
