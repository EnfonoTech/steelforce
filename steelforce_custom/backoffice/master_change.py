# steelforce_custom/backoffice/master_change.py
"""A change to an existing Customer, Supplier, Item or Account -- and a new Account -- is approved BEFORE it is saved.

The person edits the master and presses Save. Instead of saving, the change is taken as a Change Request
(SF Master Change Request) holding exactly what was changed (the old and the new value of every field and table; for
a new Account the values of the account), the save is refused with a message naming the request, and nothing is
saved. The request is a document of permission_manager's PM Workflow "Master Change Approval", so the master's
approvers find it in their Approvals inbox: Customer Approver / Credit Approval Officer for a Customer, Supplier
Approver, Item Master Approver, Finance Manager for an Account. Approve applies the change (or creates the account) at
once, as the approver; Reject throws it away with the comment the approver gave.

* **Switched per master** in Back Office Settings > Approval of Changes to Existing Masters. Off (the default): the
  master behaves as before (an approved Customer / Supplier / Item that is edited goes back to a Draft after the save,
  see master_approval.hold_edited_master; a new Account is created at once).
* **What is held.** Every writable field and table of a master that is not new. Not held: a Customer's Credit Limits
  table and its Disabled / Frozen flags, the approval's own status fields, what the system writes (read-only and
  fetched fields), and a master still in its own creation approval (Draft, Pending Approval, Rejected) or bypassed.
  A patch, a migrate and an install are not held, nor is a save that sets `flags.ignore_approval_hold` (a data fix).
* **A new Account** is held when a person makes it: the Chart of Accounts form or tree and the REST API (not a data
  import). The accounts the system makes itself (a company's chart, a customer's receivable account, a warehouse's
  account) are not.
* **Nobody approves their own request** (PM refuses it), except Administrator. The System Manager approves any
  request from its form; with nobody holding an approver role the System Managers are also given a ToDo.
* **One request at a time per master.** While a change to a master waits for its approver, nobody else's change to
  that master is taken: the save is refused and names the request, who asked, and who it is with. A second request
  would be made against values the first is about to change, and whichever is approved last finds the record moved
  ("Request Out of Date"). The form says so in a banner (carried with the form, so it is there at once).
* **One request holds everything the person sends.** The person's own further saves while their request waits are
  ADDED to it, not made into requests of their own (`merge_payloads`: a field takes its latest value, table rows are
  added, removed and changed on top of the rows already asked for). The form's primary button reads "Send for
  Approval", and once a save is taken the form is reloaded to the master as it is saved. A new Account that is
  already waiting is held the same way (its values are replaced).
* **A request takes its files with it.** A file attached in a row of the request is attached to the master the moment
  it is uploaded, whether the request is approved or not, and a file stays attached when the row that held it is
  removed. A request that ends Rejected or Withdrawn deletes the files of its new Attach values; one that ends
  Approved deletes the files of the Attach values it took off (a removed row, a replaced file). Never a file the master
  still names.
* **Stale requests.** Approving checks that every field the request changed still holds the value it was asked
  against; when somebody changed it since, the approval is refused and says so: reject it and ask again.
* **The refusal.** The request is committed before the save is refused (a refused save rolls the request back
  otherwise). Nothing else of that save has run: the hooks are a `before_validate` (a change) and a `before_insert`
  (a new account), ahead of the controller's own validate and every other hook.
"""

from __future__ import annotations

import hashlib
import json
from urllib.parse import quote, unquote

import frappe
from frappe import _
from frappe.model import table_fields
from frappe.utils import cstr, escape_html, get_link_to_form, now_datetime

from steelforce_custom.backoffice import master_approval as ma
from steelforce_custom.backoffice import switches

REQUEST = "SF Master Change Request"
WORKFLOW = "Master Change Approval"
MASTERS = ("Customer", "Supplier", "Item", "Account")
SWITCH = {
	"Customer": "change_approval_customer",
	"Supplier": "change_approval_supplier",
	"Item": "change_approval_item",
	"Account": "change_approval_account",
}

CHANGE = "Change"
CREATE = "Create"

PENDING = "Pending"
APPROVED = "Approved"
REJECTED = "Rejected"
WITHDRAWN = "Withdrawn"

SEND_BACK = ("Approve", "Reject")
EVERYONE = "All"

#: who approves the change to each master (a System Manager approves any)
APPROVERS = {
	"Customer": ("Customer Approver", "Credit Approval Officer"),
	"Supplier": ("Supplier Approver",),
	"Item": ("Item Master Approver", "Accounts Approver"),
	"Account": ("Finance Manager",),
}
ADMIN_APPROVER = "System Manager"

#: The route of a Customer request, stamped on it when it is made: Credit (the customer has a credit limit above zero) or
#: General. A credit customer's request is the Credit Approval Officer's alone, any other Customer request the Customer
#: Approver's alone (owner, 2026-11-12: the form and the inbox name the one who is asked, not both). A request with no
#: route (made before it existed) is offered to both, as it always was. A System Manager decides any.
ROUTE_CREDIT = "Credit"
ROUTE_GENERAL = "General"
CREDIT_ONLY = {"Customer": ("Credit Approval Officer",)}
GENERAL_ONLY = {"Customer": ("Customer Approver",)}
#: the transition condition of the workflow's roles as 0.1.131 made it, and as it reads with the route
EARLIER_CONDITION = 'doc.master_doctype == "Customer"'
CREDIT_CONDITION = EARLIER_CONDITION + ' and doc.get("approval_route") != "General"'
GENERAL_CONDITION = EARLIER_CONDITION + ' and doc.get("approval_route") != "Credit"'

#: The route of an Item request (owner, 2026-11-17): Stock (a stock item: the Item Master Approver's alone) or Accounts (an item
#: that is not a stock item: the Accounts Approver's alone). A request with no route is offered to both. A System Manager
#: decides any.
ROUTE_STOCK = "Stock"
ROUTE_ACCOUNTS = "Accounts"
STOCK_ONLY = {"Item": ("Item Master Approver",)}
ACCOUNTS_ONLY = {"Item": ("Accounts Approver",)}
EARLIER_ITEM_CONDITION = 'doc.master_doctype == "Item"'
ITEM_STOCK_CONDITION = EARLIER_ITEM_CONDITION + ' and doc.get("approval_route") != "Accounts"'
ITEM_ACCOUNTS_CONDITION = EARLIER_ITEM_CONDITION + ' and doc.get("approval_route") != "Stock"'

#: changes that pass without approval, per master: the approval's own fields and what the system writes for all,
#: and only on a Customer its Disabled / Frozen flags and Credit Limits table
_ALWAYS_FREE = ma.EDIT_IGNORED_FIELDS - frozenset(("disabled", "is_frozen"))
IGNORED_FIELDS = {
	"Customer": ma.EDIT_IGNORED_FIELDS,
	"Supplier": _ALWAYS_FREE,
	"Item": _ALWAYS_FREE,
	"Account": _ALWAYS_FREE,
}
IGNORED_TABLES = {"Customer": ma.EDIT_IGNORED_TABLES, "Supplier": frozenset(), "Item": frozenset(), "Account": frozenset()}

#: meta fields of a child row that say nothing about what a person changed
ROW_META = ("creation", "modified", "modified_by", "owner", "docstatus")
#: keys of a new document that are not something the person asked for
CREATE_SKIP = frozenset(("name", "owner", "creation", "modified", "modified_by", "docstatus", "idx", "doctype",
	"__islocal", "__unsaved", "lft", "rgt", "old_parent"))
#: lines shown per added / removed / changed table row in a summary
MAX_ROW_LINES = 40
#: the desk and API calls through which a person (not the system) creates a record
DIRECT_COMMANDS = ("frappe.desk.form.save.savedocs", "frappe.desk.treeview.add_node", "frappe.client.insert")


class ChangeSentForApproval(frappe.ValidationError):
	"""The save was refused because the change became a request for approval."""


class ChangeAlreadyWaiting(frappe.ValidationError):
	"""The save was refused because another change to the same master still waits for its approver."""


# ─── policy ──────────────────────────────────────────────────────────────────────────────────────


def enabled(doctype: str) -> bool:
	"""The approval of changes is ticked for this master, and this site has the request doctype (a shared bench
	that pulled this code and did not migrate has not)."""
	return (doctype in SWITCH and switches.is_on(SWITCH[doctype], False)
		and bool(frappe.db.table_exists(REQUEST)))


def _system_run() -> bool:
	return ma._system_run()


def applies(doc, before) -> bool:
	"""Is this save of an existing master one whose change must be approved first?"""
	if doc.doctype not in MASTERS or not enabled(doc.doctype):
		return False
	if doc.is_new() or not before or _system_run():
		return False
	if doc.flags.get("ignore_approval_hold") or doc.flags.get("mcr_applying") or doc.flags.get("pm_workflow_action"):
		return False
	if doc.doctype != "Account":
		if ma.is_bypassed(doc):
			return False
		# the master's own approval (creation): its status moves, or it is still being completed / waiting
		if before.get(ma.STATUS_FIELD) != doc.get(ma.STATUS_FIELD) or doc.get(ma.STATUS_FIELD) in ma.HELD:
			return False
	return True


#: Tables whose rows a form puts in by itself: ksa_compliance fills a row per buyer ID type (a name and a code, no Value) on
#: every Customer form whose table is empty. The field named is the one a person fills; a row without it is a placeholder, and
#: a table whose filled rows are as they were is no change (2026-11-12: ticking Disabled on such a form became a request
#: for "Additional IDs", and the tick was lost with the refused save).
PLACEHOLDER_TABLES = {"Customer": {"custom_additional_ids": "value"}}


def _filled_rows(state, fieldname: str, value_field: str) -> list:
	return sorted(json.dumps(_content(row), sort_keys=True) for row in _rows(state, fieldname)
		if cstr(row.get(value_field)).strip())


def changed_parts(doc, before) -> list:
	"""The fieldnames (fields and tables) this save changes that need approval."""
	parts = ma.material_parts(doc, before, IGNORED_FIELDS[doc.doctype], IGNORED_TABLES[doc.doctype])
	for fieldname, value_field in PLACEHOLDER_TABLES.get(doc.doctype, {}).items():
		if fieldname in parts and _filled_rows(doc, fieldname, value_field) == _filled_rows(before, fieldname, value_field):
			parts = [part for part in parts if part != fieldname]
	return parts


def made_by_a_person(doctype: str) -> bool:
	"""Is the document being inserted the one a person is saving (the form, the tree, the REST API), not a record the
	system makes inside another save? A data import is not counted: importing Customers makes their receivable accounts
	inside the import, and the import cannot say which document it is making."""
	request = getattr(frappe.local, "request", None)
	if request is not None and cstr(getattr(request, "method", "")).upper() == "POST" \
			and cstr(getattr(request, "path", "")).rstrip("/").lower() == "/api/resource/" + doctype.lower():
		return True
	form = frappe.local.form_dict or {}
	command = form.get("cmd")
	if command not in DIRECT_COMMANDS:
		return False
	if command == "frappe.desk.treeview.add_node":
		return form.get("doctype") == doctype
	try:
		sent = frappe.parse_json(form.get("doc")) if form.get("doc") else {}
	except Exception:
		return False
	return isinstance(sent, dict) and sent.get("doctype") == doctype


def approver_roles(doctype: str, route: str | None = None) -> tuple:
	"""Who decides a request for this master. A Customer request made for a customer with no credit limit (route General)
	is the Customer Approver's, not the Credit Approval Officer's; one made for a credit customer (route Credit) is the
	Credit Approval Officer's, not the Customer Approver's."""
	roles = APPROVERS[doctype]
	if route == ROUTE_GENERAL:
		roles = tuple(r for r in roles if r not in CREDIT_ONLY.get(doctype, ()))
	elif route == ROUTE_CREDIT:
		roles = tuple(r for r in roles if r not in GENERAL_ONLY.get(doctype, ()))
	elif route == ROUTE_ACCOUNTS:
		roles = tuple(r for r in roles if r not in STOCK_ONLY.get(doctype, ()))
	elif route == ROUTE_STOCK:
		roles = tuple(r for r in roles if r not in ACCOUNTS_ONLY.get(doctype, ()))
	return roles


def request_route(doctype: str, state) -> str:
	"""The route a request is made with, from the master as it is saved: a Customer's by its Credit Limits table, an Item's
	by whether it is a stock item; "" for the other masters."""
	if doctype == "Item":
		return ROUTE_ACCOUNTS if ma.is_non_stock_item(state) else ROUTE_STOCK
	if doctype != "Customer":
		return ""
	return ROUTE_CREDIT if ma.has_credit_limit(state) else ROUTE_GENERAL


def can_decide(doctype: str, requested_by: str, user: str | None = None, route: str | None = None) -> bool:
	"""May this user approve or reject a request for this master made by `requested_by`?"""
	user = user or frappe.session.user
	if user == "Administrator":
		return True
	if user == requested_by:
		return False
	roles = set(frappe.get_roles(user))
	return bool(roles & set(approver_roles(doctype, route))) or ADMIN_APPROVER in roles


def exempt_while_waiting(doctype: str, waiting: list, user: str | None = None) -> bool:
	"""Is this user held back by the requests waiting on a master? Not if they may decide one of them: Administrator, the
	approver roles of the master (route by route: a Credit Approval Officer for a credit customer's request only), a System
	Manager (owner, 2026-11-11). They are not locked out of the form or its files and their save is not refused: it goes in
	directly (a waiting request is then asked against values that have moved, and says so when it is approved). The
	requester is not one of them: their own request is the one their next send is added to."""
	user = user or frappe.session.user
	return any(can_decide(doctype, w.requested_by, user, route=w.get("approval_route")) for w in waiting)


def has_approver_role(doctype: str, user: str | None = None, route: str | None = None) -> bool:
	"""Holds a role the PM Approvals inbox offers this request to."""
	return bool(set(frappe.get_roles(user or frappe.session.user)) & set(approver_roles(doctype, route)))


def _holders(roles, exclude: str | None = None) -> list:
	names = set(frappe.get_all("Has Role", filters={"role": ["in", list(roles)], "parenttype": "User"}, pluck="parent"))
	names.discard("Administrator")
	names.discard(exclude)
	if not names:
		return []
	return frappe.get_all("User", filters={"name": ["in", sorted(names)], "enabled": 1}, pluck="name")


def _person(user: str | None) -> str:
	return (frappe.db.get_value("User", user, "full_name") or cstr(user).split("@")[0]) if user else ""


def who_can_decide(doctype: str, exclude: str | None = None, route: str | None = None) -> list:
	"""Who can act on a request for this master now: for each approver role, the enabled people holding it, not the one
	who asked (nobody decides their own request). The shape of "Who can act now" in PM's Approvals inbox."""
	out = []
	for role in approver_roles(doctype, route):
		people = [{"user": user, "full_name": _person(user)} for user in sorted(_holders((role,), exclude=exclude))]
		out.append({"role": role, "users": people, "count": len(people)})
	return out


def _with_text(doctype: str, exclude: str | None = None, route: str | None = None) -> str:
	"""`Customer Approver (Ali, Sara) / Credit Approval Officer (nobody holds it)`, for a message."""
	parts = []
	for row in who_can_decide(doctype, exclude, route):
		names = ", ".join(escape_html(u["full_name"]) for u in row["users"]) or _("nobody holds it")
		parts.append(escape_html(_(row["role"])) + " (" + names + ")")
	return " / ".join(parts)


def waiting_requests(doctype: str, name: str) -> list:
	"""The requests to change this master that nobody has decided yet, oldest first."""
	return frappe.get_all(REQUEST, filters={"master_doctype": doctype, "master_name": name, "status": PENDING},
		fields=["name", "request_type", "requested_by", "requested_on", "change_hash", "approval_route"],
		order_by="creation asc",
		ignore_permissions=True)


# ─── the request ─────────────────────────────────────────────────────────────────────────────────


def _rows(doc, fieldname: str) -> list:
	"""A table as plain dicts, without the stamps that change on every save."""
	out = []
	for row in doc.get(fieldname) or []:
		data = row.as_dict(convert_dates_to_str=True)
		for key in ROW_META:
			data.pop(key, None)
		out.append(json.loads(frappe.as_json(data)))
	return out


def _blank_none(value):
	if isinstance(value, dict):
		return {k: _blank_none(v) for k, v in value.items()}
	if isinstance(value, list):
		return [_blank_none(v) for v in value]
	return "" if value is None else value


def _norm(value):
	"""A value as it travels in the request: JSON-plain, None and "" the same."""
	return _blank_none(json.loads(frappe.as_json(value)))


def _same(a, b) -> bool:
	return _norm(a) == _norm(b)


def build_payload(doc, before, parts) -> dict:
	"""What a change request holds: for each changed field its old and new value, for each changed table its old and
	new rows."""
	fields, tables = {}, {}
	for fieldname in parts:
		df = doc.meta.get_field(fieldname)
		if not df:
			continue
		if df.fieldtype in table_fields:
			tables[fieldname] = {"old": _rows(before, fieldname), "new": _rows(doc, fieldname)}
		else:
			fields[fieldname] = {"old": json.loads(frappe.as_json(before.get(fieldname))),
				"new": json.loads(frappe.as_json(doc.get(fieldname)))}
	return {"fields": fields, "tables": tables}


def build_creation_payload(doc) -> dict:
	"""What a creation request holds: the values the person gave (not what the system fills in)."""
	values = {}
	for df in doc.meta.fields:
		fieldname = df.fieldname
		if (fieldname in CREATE_SKIP or df.fieldtype in table_fields or df.read_only
				or getattr(df, "is_virtual", 0) or df.fieldtype in frappe.model.no_value_fields):
			continue
		value = doc.get(fieldname)
		if value is not None:
			values[fieldname] = json.loads(frappe.as_json(value))
	return {"values": values}


#: what an Attach value must start with to be shown as a link or a picture (never a script address)
FILE_PREFIXES = ("/files/", "/private/files/", "http://", "https://")
IMAGE_EXTENSIONS = (".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".svg")


def _attachment(value, small: bool = False) -> str:
	"""A file named in an Attach field. A picture shows itself, a click opens it in full; any other file is a link with
	its name. Shown as the approver reads a request, so the file is seen without opening the Item to look."""
	url = cstr(value).strip()
	name = escape_html(unquote(url.split("?")[0]).rsplit("/", 1)[-1])
	href = escape_html(quote(unquote(url.split("?")[0]), safe="/:"))
	if not url.lower().split("?")[0].endswith(IMAGE_EXTENSIONS):
		return "<a href=\"%s\" target=\"_blank\">%s</a>" % (href, name)
	height = 60 if small else 120
	return ("<a href=\"%s\" target=\"_blank\"><img src=\"%s\" alt=\"%s\" height=\"%d\" "
		"style=\"max-width:100%%;object-fit:contain;border:1px solid #d1d8dd;border-radius:4px;background:#fff\"></a>"
		"<br><small>%s</small>") % (href, href, name, height, name)


def _show(value, df=None, small: bool = False) -> str:
	"""A value for the request's tables. `df` is its field, when known: an Attach / Attach Image value is shown as the file."""
	if value in (None, ""):
		return "&mdash;"
	if df is not None and df.fieldtype in ATTACH and cstr(value).strip().startswith(FILE_PREFIXES):
		return _attachment(value, small)
	return escape_html(cstr(value))


def _strip(row: dict) -> dict:
	"""A row without the stamps that say nothing about what it holds (and the `__islocal` / `__unsaved` flags a form
	puts on a new one)."""
	return {k: v for k, v in row.items() if k not in ROW_META and k != "idx" and not k.startswith("__")}


def _row_text(row: dict, meta) -> str:
	skip = set(ROW_META) | {"name", "idx", "parent", "parentfield", "parenttype", "doctype"}
	parts = []
	for key, value in row.items():
		if key in skip or key.startswith("__") or value in (None, "", 0, 0.0):
			continue
		df = meta.get_field(key)
		parts.append(escape_html(_(df.label or key) if df else key) + ": " + _show(value, df, small=True))
	return "; ".join(parts) or "&mdash;"


def _table_lines(value: dict, child) -> list:
	old = {r.get("name"): r for r in value["old"] if r.get("name")}
	new_names = {r.get("name") for r in value["new"] if r.get("name")}
	items = []
	for row in value["new"]:
		prior = old.get(row.get("name")) if row.get("name") else None
		if prior is None:
			items.append("<li><b>" + _("Added") + "</b> " + _row_text(row, child) + "</li>")
		elif _norm(_strip(prior)) != _norm(_strip(row)):
			diff = []
			for key, new_value in _strip(row).items():
				if _norm(new_value) != _norm(prior.get(key)):
					cdf = child.get_field(key)
					diff.append(escape_html(_(cdf.label or key) if cdf else key) + ": " + _show(prior.get(key), cdf, small=True)
						+ " &rarr; <b>" + _show(new_value, cdf, small=True) + "</b>")
			if diff:
				items.append("<li><b>" + _("Changed") + "</b> " + "; ".join(diff) + "</li>")
	for name, row in old.items():
		if name not in new_names:
			items.append("<li><b>" + _("Removed") + "</b> " + _row_text(row, child) + "</li>")
	if len(items) > MAX_ROW_LINES:
		items = items[:MAX_ROW_LINES] + ["<li>&hellip;</li>"]
	return items


def render_summary(doctype: str, payload: dict) -> str:
	"""The request as the approver reads it: a table of field / current / requested, and a line per table row; for a
	new account the values asked for."""
	meta = frappe.get_meta(doctype)

	def label(fieldname):
		df = meta.get_field(fieldname)
		return escape_html(_(df.label or fieldname) if df else fieldname)

	if "values" in payload:
		lines = ["<tr><td>" + label(f) + "</td><td><b>" + _show(v, meta.get_field(f)) + "</b></td></tr>"
			for f, v in payload["values"].items() if v not in ("", 0, 0.0)]
		return ("<table class='table table-bordered'><thead><tr><th>" + _("Field") + "</th><th>" + _("Requested")
			+ "</th></tr></thead><tbody>" + "".join(lines) + "</tbody></table>")
	lines = ["<tr><td>" + label(f) + "</td><td>" + _show(v["old"], meta.get_field(f)) + "</td><td><b>"
		+ _show(v["new"], meta.get_field(f)) + "</b></td></tr>" for f, v in payload["fields"].items()]
	html = ""
	if lines:
		html += ("<table class='table table-bordered'><thead><tr><th>" + _("Field") + "</th><th>" + _("Current")
			+ "</th><th>" + _("Requested") + "</th></tr></thead><tbody>" + "".join(lines) + "</tbody></table>")
	for fieldname, value in payload["tables"].items():
		df = meta.get_field(fieldname)
		child = frappe.get_meta(df.options) if df else None
		html += ("<p><b>" + label(fieldname) + "</b> (" + _("{0} rows").format(len(value["old"])) + " &rarr; "
			+ _("{0} rows").format(len(value["new"])) + ")</p><ul>" + "".join(_table_lines(value, child)) + "</ul>")
	return html


def _hash(payload: dict) -> str:
	return hashlib.md5(json.dumps(payload, sort_keys=True).encode()).hexdigest()


def _pending_same(request_type: str, doctype: str, name: str | None, change_hash: str):
	filters = {"request_type": request_type, "master_doctype": doctype, "status": PENDING, "change_hash": change_hash,
		"requested_by": frappe.session.user}
	if name:
		filters["master_name"] = name
	return frappe.db.get_value(REQUEST, filters, "name")


def _content(row: dict):
	"""What a row holds, apart from the name and the flags a new row is given at every save."""
	return _norm({k: v for k, v in _strip(row).items() if k not in ("name", "__islocal", "__unsaved")})


def _same_rows(a: list, b: list) -> bool:
	return _norm([_strip(r) for r in a]) == _norm([_strip(r) for r in b])


def _apply_rows(rows: list, extra: dict) -> list:
	"""The rows a request already asks for, with this save's changes to the master's own rows put on top: the rows it
	removed go, the rows it added or changed replace theirs (by name) or join the end."""
	saved = {r.get("name"): r for r in extra["old"] if r.get("name")}
	now = {r.get("name") for r in extra["new"] if r.get("name")}
	gone = set(saved) - now
	out = [dict(r) for r in rows if r.get("name") not in gone]
	where = {r.get("name"): i for i, r in enumerate(out) if r.get("name")}
	for row in extra["new"]:
		name = row.get("name")
		if name in saved:
			if _norm(_strip(saved[name])) == _norm(_strip(row)):
				continue  # the master's own row as it is saved: this save did not touch it
			if name in where:
				out[where[name]] = dict(row)
			else:
				out.append(dict(row))
			continue
		# a row the master does not have. One the request already asks for, as the form shows it (the notice puts the
		# requested rows on the form under their name in the request), is that row as the person has it now
		if name and name in where:
			out[where[name]] = dict(row)
			continue
		# otherwise a new row is named afresh at every save, so a row sent twice by a form that still carries it is told
		# apart by what it holds, not by its name
		if any(r.get("name") not in saved and _content(r) == _content(row) for r in out):
			continue
		out.append(dict(row))
	return out


def merge_payloads(waiting: dict, extra: dict) -> dict:
	"""What a waiting request holds once a further save of the same person is added to it. `extra` is that save's change
	against the master as it is saved (the same for the request and for the save, as nothing is applied while it waits).
	A field takes its latest value and keeps the value the master has; a table keeps what the request asked for and has
	this save's added, removed and changed rows put on top, so the form may or may not still carry the first save's rows.
	A creation is replaced by what is sent now."""
	if "values" in extra:
		return extra
	fields = {f: dict(v) for f, v in (waiting.get("fields") or {}).items()}
	for fieldname, value in (extra.get("fields") or {}).items():
		kept = fields.get(fieldname)
		fields[fieldname] = {"old": kept["old"] if kept else value["old"], "new": value["new"]}
	tables = {t: dict(v) for t, v in (waiting.get("tables") or {}).items()}
	for fieldname, value in (extra.get("tables") or {}).items():
		kept = tables.get(fieldname)
		tables[fieldname] = value if kept is None else {"old": kept["old"], "new": _apply_rows(kept["new"], value)}
	# a field or table that ends where the master is again asks for nothing
	return {"fields": {f: v for f, v in fields.items() if not _same(v["old"], v["new"])},
		"tables": {t: v for t, v in tables.items() if not _same_rows(v["old"], v["new"])}}


def _merge_into(name: str, doc, payload: dict):
	"""Add this save to the person's own waiting request (it stays one request, still waiting for the same approvers)."""
	request = frappe.get_doc(REQUEST, name)
	merged = merge_payloads(frappe.parse_json(request.changes) or {}, payload)
	if "values" not in merged:
		_check_complete(doc.doctype, doc.name, merged, _status_flags(doc))
	digest = _hash(merged)
	if digest != request.change_hash:
		request.flags.merging = True
		request.changes = frappe.as_json(merged, indent=1)
		request.change_hash = digest
		request.summary = render_summary(doc.doctype, merged)
		request.save(ignore_permissions=True)
		ma._comment(REQUEST, request.name, _("{0} added to this request.").format(frappe.bold(escape_html(_person(frappe.session.user)))))
	return request


#: the flags that make a save of a Customer / Supplier exempt from the completeness rules (party_completeness)
STATUS_FIELDS = ("disabled", "is_frozen")


def _status_flags(doc) -> dict:
	"""The Disabled / Frozen flags as the person has them on the form being saved: a request does not carry them (they pass
	without approval), yet they decide whether the completeness rules apply to this save at all."""
	return {f: doc.get(f) for f in STATUS_FIELDS if doc.meta.has_field(f)}


def _would_be(doctype: str, name: str, payload: dict, flags: dict | None = None):
	"""The master as it will be once the request is approved: as it is saved, with what the request asks put on it (the
	same two steps `_apply` takes). `flags` are the Disabled / Frozen values of the save being checked."""
	doc = frappe.get_doc(doctype, name)
	for fieldname, value in (flags or {}).items():
		doc.set(fieldname, value)
	for fieldname, value in (payload.get("fields") or {}).items():
		doc.set(fieldname, value["new"])
	for fieldname, value in (payload.get("tables") or {}).items():
		doc.set(fieldname, value["new"])
	doc._doc_before_save = frappe.get_doc(doctype, name)
	if doctype == "Customer":
		# CASH terms take the credit set-up away in the save itself (a request made before that rule holds only the terms)
		from steelforce_custom.backoffice import customer_permission as cp

		cp.drop_credit_for_cash_terms(doc)
	return doc


def own_request_applied(doctype: str, name: str):
	"""The master as it will be once the session user's OWN waiting request is approved (None when they have none): a dialog that
	reads the master would show Payment Terms blank and a Supporting Document missing for a person whose request already supplies
	them. Only their own: somebody who may decide another's request must not be handed its values to save as theirs."""
	if doctype not in MASTERS or not name or not frappe.db.table_exists(REQUEST):
		return None
	mine = [w for w in waiting_requests(doctype, name) if w.requested_by == frappe.session.user]
	if not mine:
		return None
	payload = frappe.parse_json(frappe.db.get_value(REQUEST, mine[0].name, "changes")) or {}
	return None if "values" in payload else _would_be(doctype, name, payload)


def foreign_request_applied(doctype: str, name: str):
	"""(note, the master as it will be once approved) for the oldest request waiting on this master that is NOT the session
	user's own; None when there is none (or the session user has one of their own: that one is `own_request_applied`).

	For a dialog opened by somebody else while a request waits (2026-11-18: an approver opening Quick Edit on a supplier
	whose CR Number was already supplied by a colleague's waiting request saw the CR blank and "blocking: CR Number"). The
	dialog only SHOWS what that request supplies, read-only, and leaves its fields at what is saved: nobody is handed another
	person's pending values to save as theirs."""
	if doctype not in MASTERS or not name or not frappe.db.table_exists(REQUEST):
		return None
	waiting = waiting_requests(doctype, name)
	if not waiting or any(w.requested_by == frappe.session.user for w in waiting):
		return None
	payload = frappe.parse_json(frappe.db.get_value(REQUEST, waiting[0].name, "changes")) or {}
	if "values" in payload:
		return None
	note = {"name": waiting[0].name, "by": _person(waiting[0].requested_by)}
	return note, _would_be(doctype, name, payload)


def supplied_by(applied, saved, fields: dict) -> dict:
	"""What a waiting request would change, for a dialog to show beside its fields: {dialog key: the new value} for each of
	`fields` ({dialog key: fieldname}) that the request fills or changes, and "documents": how many Supporting Documents it adds."""
	out = {}
	for key, fieldname in fields.items():
		new, old = cstr(applied.get(fieldname)).strip(), cstr(saved.get(fieldname)).strip()
		if new and new != old:
			out[key] = new
	added = len(applied.get("custom_supporting_documents") or []) - len(saved.get("custom_supporting_documents") or [])
	if added > 0:
		out["documents"] = added
	return out


def waiting_note(doctype: str, name: str):
	"""{"name", "by", "mine"} of the oldest request waiting on this master, for a dialog's notice; None when none waits."""
	if doctype not in MASTERS or not name or not frappe.db.table_exists(REQUEST):
		return None
	waiting = waiting_requests(doctype, name)
	if not waiting:
		return None
	return {"name": waiting[0].name, "by": _person(waiting[0].requested_by), "mine": waiting[0].requested_by == frappe.session.user}


def _check_requirements(doc):
	"""Refuse, with the whole list, a change to a Supplier or a credit Customer that is still short of what the approval asks
	of it. Nothing is asked of any other master (an Item, an Account, a retail customer), nor of a save that disables or
	freezes the master, or is made on one that is (the client's rule of 2026-09-27 and 2026-11-03: those saves go through
	however incomplete the master is), nor of a change to the Credit Limits table."""
	from steelforce_custom.backoffice import party_completeness as pc
	from steelforce_custom.backoffice import party_documents as pd

	if doc.doctype not in ("Customer", "Supplier") or not pd.is_governed(doc):
		return
	if pc.only_status_fields_changed(doc) or pc.credit_limits_changed(doc):
		return
	missing = ma.missing_requirements(doc)
	if missing:
		text = _("{0} {1} needs: {2}.").format(_(doc.doctype),
			frappe.bold(doc.get("customer_name") or doc.get("supplier_name") or doc.name), ", ".join(missing))
		if not frappe.flags.get("sf_quick_edit"):
			# a Customer and a Supplier have the one dialog that takes all of these together
			text += "<br>" + _("Tip: use the {0} button at the top of this form to fill the contact numbers, email, address, "
				"payment terms and supporting documents in one place.").format(frappe.bold(_("Quick Edit Billing Fields")))
		frappe.throw(text, title=_("Master Details Missing"))


def _check_complete(doctype: str, name: str, payload: dict, flags: dict | None = None):
	"""What a normal save would refuse is refused now, with the same message, and not at the approval: the approval saves
	the master as it will be, so a request that leaves the master incomplete (no Payment Terms, no Mobile Number, no
	Email, no Supporting Document with its file) could only wait for an approver who is then refused. The master's own
	validation and its mandatory fields are run on the master as it will be, inside a savepoint that is rolled back, so
	nothing it does is kept. A check that breaks by itself is logged and never stops a request.

	A Supplier, and a Customer with a credit limit, must also hold everything the approval itself asks of such a master
	(`master_approval.missing_requirements`: the contact numbers, the email, the supporting document, the Payment Terms
	... -- the list the Quick Edit dialog shows as blocking), old or new -- unless the save disables or freezes it (see
	`_check_requirements`: the Disabled / Frozen flags of the form are carried into this check). That list comes first and whole,
	in one message: the master's own validation only held the masters created since the rules began and stopped at what
	it knew (2026-11-12: a credit customer lacking two contact numbers and an email was sent for approval without a word)."""
	frappe.db.savepoint("mcr_check")
	try:
		doc = _would_be(doctype, name, payload, flags)
		doc.flags.mcr_checking = True
		_check_requirements(doc)
		doc.run_method("validate")
		doc._validate_mandatory()
	except frappe.ValidationError:
		raise
	except Exception:
		frappe.log_error(title="Master Change Request: completeness check", message=frappe.get_traceback())
	finally:
		frappe.db.rollback(save_point="mcr_check")


@frappe.whitelist()
def send_check(doc: str) -> dict:
	"""For a form that has had a file attached or a row added and is not sent yet: what is still to be filled before it can
	be sent. The same check Send for Approval makes, on what is on the form (and on what the person's own waiting request
	already asks). {"ok": True}, or {"ok": False, "message": ...}."""
	data = frappe.parse_json(doc)
	doctype, name = data.get("doctype"), data.get("name")
	if doctype not in MASTERS or not name or not enabled(doctype) or not frappe.db.exists(doctype, name):
		return {"ok": True}
	frappe.has_permission(doctype, "write", doc=name, throw=True)
	form = frappe.get_doc(data)
	before = frappe.get_doc(doctype, name)
	form._doc_before_save = before
	if not holds_edits(doctype, before):
		return {"ok": True}
	waiting = waiting_requests(doctype, name)
	others = [w for w in waiting if w.requested_by != frappe.session.user]
	if others and exempt_while_waiting(doctype, others):
		return {"ok": True}  # whoever may decide the waiting request saves directly: nothing of theirs is sent
	if others:
		# somebody else's request waits: nothing of this person's can be sent, and asking them for what that request
		# already supplies (its Payment Terms, say) would only mislead
		return {"ok": False, "message": _waiting_text(doctype, others[0], frappe.bold(escape_html(cstr(before.get_title() or name))))}
	# with nothing changed on the form this is the master as it is saved: an incomplete one says what it still wants
	parts = changed_parts(form, before)
	mine = waiting
	payload = build_payload(form, before, parts) if parts else {"fields": {}, "tables": {}}
	if mine:
		payload = merge_payloads(frappe.parse_json(frappe.db.get_value(REQUEST, mine[0].name, "changes")) or {}, payload)
	try:
		_check_complete(doctype, name, payload, _status_flags(form))
	except frappe.ValidationError as error:
		frappe.clear_messages()
		return {"ok": False, "message": cstr(error)}
	return {"ok": True}


def _insert_request(request_type: str, doc, payload: dict, title: str, route: str = ""):
	"""Make the request (an identical one the same person already has waiting is reused)."""
	change_hash = _hash(payload)
	name = _pending_same(request_type, doc.doctype, None if request_type == CREATE else doc.name, change_hash)
	if name:
		return frappe.get_doc(REQUEST, name)
	request = frappe.get_doc({
		"doctype": REQUEST,
		"request_type": request_type,
		"master_doctype": doc.doctype,
		"master_name": None if request_type == CREATE else doc.name,
		"master_title": cstr(title)[:140],
		"approval_route": route or None,
		"status": PENDING,
		"requested_by": frappe.session.user,
		"requested_on": now_datetime(),
		"summary": render_summary(doc.doctype, payload),
		"change_hash": change_hash,
		"changes": frappe.as_json(payload, indent=1),
	})
	request.insert(ignore_permissions=True)
	_assign_fallback(request)
	return request


def _todo(user: str, request, description: str, assigned_by: str | None = None):
	frappe.get_doc({
		"doctype": "ToDo",
		"allocated_to": user,
		"assigned_by": assigned_by or frappe.session.user,
		"reference_type": REQUEST,
		"reference_name": request.name,
		"description": description,
		"priority": "Medium",
	}).insert(ignore_permissions=True)


def _assign_fallback(request):
	"""The PM Approvals inbox reaches whoever holds the master's approver role. With nobody holding it the request
	would wait for ever, so the System Managers are given a ToDo."""
	roles = approver_roles(request.master_doctype, request.get("approval_route"))
	if _holders(roles, exclude=request.requested_by):
		return
	text = _("{0} asks to {1} {2} {3}: nobody holds {4}, so a System Manager decides it. Open the request.").format(
		frappe.bold(request.requested_by), _("create") if request.request_type == CREATE else _("change"),
		_(request.master_doctype), frappe.bold(request.master_title or request.master_name),
		" / ".join(_(r) for r in roles))
	for user in _holders((ADMIN_APPROVER,), exclude=request.requested_by):
		_todo(user, request, text, assigned_by=request.requested_by)


def _refuse(request, doc, shown: str, message: str):
	# a refused save rolls the whole transaction back, the request with it
	frappe.db.commit()  # nosemgrep
	frappe.msgprint(
		message.format(frappe.bold(cstr(doc.get_title() or doc.name or request.master_title)), shown,
			get_link_to_form(REQUEST, request.name),
			" / ".join(_(r) for r in approver_roles(doc.doctype, request.get("approval_route")))),
		title=_("Sent for Approval"), indicator="orange", raise_exception=ChangeSentForApproval,
	)


def _waiting_text(doctype: str, request, what: str) -> str:
	"""`what` already has a request waiting: whose it is, when, and who it is with."""
	text = _("{0} already has a request waiting for approval: {1}, asked by {2} on {3}.").format(
		what, get_link_to_form(REQUEST, request.name), frappe.bold(escape_html(_person(request.requested_by))),
		frappe.utils.format_datetime(request.requested_on, "dd/MM/yy HH:mm"))
	text += "<br>" + _("It is with {0}.").format(_with_text(doctype, exclude=request.requested_by,
		route=request.get("approval_route")))
	return text + "<br>" + _("Nobody else's change is taken until it is approved or rejected. Nothing was saved.")


def _refuse_while_waiting(doctype: str, request, what: str):
	"""Refuse a second change (or creation) while `request` waits for its approver, and say whose it is and who it is
	with, so the person neither retypes it nor waits on nobody. Nothing was made, so nothing is committed."""
	frappe.throw(_waiting_text(doctype, request, what), exc=ChangeAlreadyWaiting, title=_("Change Already Waiting"))


def intercept(doc, _method=None) -> bool:
	"""before_validate on Customer, Supplier, Item and Account. Raises ChangeSentForApproval when the save is a change
	that needs approval (the request is made and kept), ChangeAlreadyWaiting when another change to this master still
	waits; False when this save is not one."""
	before = doc.get_doc_before_save() if not doc.is_new() else None
	if not applies(doc, before):
		return False
	parts = changed_parts(doc, before)
	if not parts:
		return False
	if doc.flags.get("cash_dropped_credit") and "credit_limits" not in parts:
		# the Credit Limits table is free of approval on its own, but CASH terms have just taken it away
		# (customer_permission.drop_credit_for_cash_terms): the request says so, and the approver sees it
		parts.append("credit_limits")
	payload = build_payload(doc, before, parts)
	# one request at a time: lock the master so two saves at the same moment cannot both pass this check
	frappe.db.get_value(doc.doctype, doc.name, "name", for_update=True)
	waiting = waiting_requests(doc.doctype, doc.name)
	others = [w for w in waiting if w.requested_by != frappe.session.user]
	if others and exempt_while_waiting(doc.doctype, others):
		# the owner's rule: whoever may decide the waiting request (Administrator, its approvers) is not held back by it, the
		# save goes in directly. The waiting request is then asked against values that have moved, and says so when it is
		# approved ("Request Out of Date")
		return False
	if others:
		_refuse_while_waiting(doc.doctype, others[0], frappe.bold(escape_html(cstr(doc.get_title() or doc.name))))
	labels = []
	for fieldname in parts:
		df = doc.meta.get_field(fieldname)
		labels.append(_(df.label or fieldname) if df else fieldname)
	shown = escape_html(", ".join(labels[:8])) + (" ..." if len(labels) > 8 else "")
	if waiting:
		# the person's own request is still waiting: this change goes into it, not into a request of its own
		request = _merge_into(waiting[0].name, doc, payload)
		_refuse(request, doc, shown, _("{0} was not saved. Your change ({1}) was added to your request {2}, which waits "
			"for {3}. It is applied when that request is approved; until then it stays as it was."))
	_check_complete(doc.doctype, doc.name, payload, _status_flags(doc))
	request = _insert_request(CHANGE, doc, payload, doc.get_title() or doc.name, request_route(doc.doctype, before))
	_refuse(request, doc, shown, _("{0} was not saved. Your change ({1}) was sent for approval as {2}; it is applied "
		"when {3} approves it. Until then it stays as it was."))
	return True


def _pending_creation_of(doc):
	for name in frappe.get_all(REQUEST, filters={"request_type": CREATE, "master_doctype": doc.doctype,
			"status": PENDING}, pluck="name"):
		values = (frappe.parse_json(frappe.db.get_value(REQUEST, name, "changes")) or {}).get("values") or {}
		if (cstr(values.get("account_name")) == cstr(doc.get("account_name"))
				and cstr(values.get("company")) == cstr(doc.get("company"))):
			return name
	return None


def intercept_new_account(doc, _method=None) -> bool:
	"""before_insert on Account: an account a person creates is a request, not an account, until it is approved."""
	if doc.doctype != "Account" or not enabled("Account") or _system_run():
		return False
	if doc.flags.get("ignore_approval_hold") or doc.flags.get("mcr_applying") or not made_by_a_person("Account"):
		return False
	# what the account's own validation would refuse is refused now, not at the approval
	try:
		doc.run_method("validate")
	except frappe.ValidationError:
		raise
	except Exception:
		pass
	if frappe.db.exists("Account", {"account_name": doc.get("account_name"), "company": doc.get("company")}):
		frappe.throw(_("Account {0} already exists in {1}.").format(frappe.bold(doc.get("account_name")), doc.get("company")))
	payload = build_creation_payload(doc)
	title = " ".join(p for p in (cstr(doc.get("account_number")), cstr(doc.get("account_name"))) if p)
	other = _pending_creation_of(doc)
	if other:
		waiting = frappe.db.get_value(REQUEST, other, ["name", "request_type", "requested_by", "requested_on"],
			as_dict=True)
		if waiting.requested_by != frappe.session.user:
			_refuse_while_waiting(doc.doctype, waiting, _("A new account {0}").format(frappe.bold(escape_html(title))))
		# the person's own request for this account: what they send now replaces its values
		request = _merge_into(waiting.name, doc, payload)
		_refuse(request, doc, escape_html(title), _("{0} was not created. Your request for the new account ({1}) was "
			"updated: {2}. The account is created when {3} approves it."))
	request = _insert_request(CREATE, doc, payload, title)
	_refuse(request, doc, escape_html(title), _("{0} was not created. Your request for the new account ({1}) was sent "
		"for approval as {2}; the account is created when {3} approves it."))
	return True


# ─── deciding ────────────────────────────────────────────────────────────────────────────────────


def apply_request(request):
	"""Make the requested change (or create the requested account). The approver decided it; the save runs with system
	rights because the document's own validation reads other records as the session user (an Account's balance check
	needs read access to Account, which the Finance Manager role does not have). The master's timeline says who
	approved it (a comment, and the request)."""
	approver = frappe.session.user
	frappe.set_user("Administrator")
	try:
		doc = _apply(request)
	finally:
		frappe.set_user(approver)
	frappe.db.set_value(doc.doctype, doc.name, "modified_by", approver, update_modified=False)
	return doc


def _rows_to_save(doc, fieldname: str, rows: list) -> list:
	"""The rows a request asks for, as the master is to be saved with them. A row the master does not hold yet is marked
	new (`__islocal`) whatever the request carries: a row that has a name and no such mark is taken by Frappe for one that is
	in the table already, and its save is an UPDATE of no row -- the row was lost without a word (the VAT Certificate row of
	a supplier, 2026-11-12: the approval said Approved and the grid held one row of two)."""
	have = {r.get("name") for r in doc.get(fieldname) or [] if r.get("name")}
	return [row if row.get("name") in have else dict(row, __islocal=1) for row in rows]


def _apply(request):
	payload = frappe.parse_json(request.changes)
	if request.request_type == CREATE:
		doc = frappe.get_doc(dict(payload.get("values") or {}, doctype=request.master_doctype))
		doc.flags.ignore_approval_hold = True
		doc.flags.mcr_applying = True
		doc.insert(ignore_permissions=True)
		request.master_name = doc.name
		return doc
	doc = frappe.get_doc(request.master_doctype, request.master_name)
	stale = []
	for fieldname, value in (payload.get("fields") or {}).items():
		if not _same(doc.get(fieldname), value["old"]):
			stale.append(fieldname)
	for fieldname, value in (payload.get("tables") or {}).items():
		if not _same(_rows(doc, fieldname), value["old"]):
			stale.append(fieldname)
	if stale:
		meta = doc.meta
		labels = [_(meta.get_field(f).label or f) if meta.get_field(f) else f for f in stale]
		frappe.throw(
			_("{0} was changed by someone else since this request was made ({1}). Reject it and ask for the change "
			  "again.").format(frappe.bold(request.master_title or request.master_name), ", ".join(labels)),
			title=_("Request Out of Date"))
	for fieldname, value in (payload.get("fields") or {}).items():
		doc.set(fieldname, value["new"])
	for fieldname, value in (payload.get("tables") or {}).items():
		doc.set(fieldname, _rows_to_save(doc, fieldname, value["new"]))
	doc.flags.ignore_approval_hold = True
	doc.flags.mcr_applying = True
	doc.save(ignore_permissions=True)
	return doc


def on_status_change(request, was: str):
	"""validate on the request, when its status moved. Whoever moves it -- PM's Approve / Reject (the Approvals inbox or
	the form's Actions) or `decide` / `withdraw` below -- the work is done here, in the one save: an approval applies
	the change (and is refused with the reason when it cannot be applied)."""
	by_pm = bool(request.flags.get("pm_workflow_action"))
	direct = bool(request.flags.get("deciding"))
	if not (by_pm or direct):
		frappe.throw(_("A change request is decided with Approve / Reject in the Approvals inbox, not edited."))
	if was != PENDING:
		frappe.throw(_("{0} is already {1}.").format(request.name, _(was)))
	if request.status not in (APPROVED, REJECTED, WITHDRAWN):
		frappe.throw(_("A change request ends as Approved, Rejected or Withdrawn."))
	if request.status == WITHDRAWN and by_pm:
		frappe.throw(_("A request is withdrawn from its form."))
	if request.status == APPROVED:
		apply_request(request)
		request.applied_on = now_datetime()
	request.decided_by = frappe.session.user
	request.decided_on = now_datetime()
	if by_pm and request.flags.get("pm_workflow_comment"):
		request.decision_note = cstr(request.flags.get("pm_workflow_comment"))


def _close_todos(request):
	frappe.db.set_value("ToDo", {"reference_type": REQUEST, "reference_name": request.name, "status": "Open"},
		"status", "Closed", update_modified=False)


ATTACH = ("Attach", "Attach Image")


def _attach_fieldnames(meta) -> list:
	return [df.fieldname for df in meta.fields if df.fieldtype in ATTACH]


def _attached_values(doctype: str, payload: dict) -> tuple:
	"""(before, after): the files named in the Attach fields and the Attach columns of the tables a request changes."""
	meta = frappe.get_meta(doctype)
	before, after = set(), set()
	for fieldname, value in (payload.get("fields") or {}).items():
		df = meta.get_field(fieldname)
		if df and df.fieldtype in ATTACH:
			before.add(cstr(value.get("old")))
			after.add(cstr(value.get("new")))
	for fieldname, value in (payload.get("tables") or {}).items():
		df = meta.get_field(fieldname)
		if not df:
			continue
		columns = _attach_fieldnames(frappe.get_meta(df.options))
		for rows, bucket in ((value.get("old") or [], before), (value.get("new") or [], after)):
			bucket.update(cstr(row.get(c)) for row in rows for c in columns if row.get(c))
	return before - {""}, after - {""}


def _held_files(doc) -> set:
	"""Every file the master names now, in its own Attach fields and in the rows of its tables."""
	held = {cstr(doc.get(c)) for c in _attach_fieldnames(doc.meta) if doc.get(c)}
	for df in doc.meta.get_table_fields():
		columns = _attach_fieldnames(frappe.get_meta(df.options))
		held.update(cstr(row.get(c)) for row in doc.get(df.fieldname) or [] for c in columns if row.get(c))
	return held - {""}


def _files_of(request, pick) -> list:
	"""The File records attached to the request's master for the Attach values `pick(before, after)` names, never one
	the master still names. A file is attached to the master the moment it is uploaded, whatever becomes of the request,
	and it stays there when a row that held it is removed."""
	if request.request_type != CHANGE or not request.master_name or not frappe.db.exists(request.master_doctype, request.master_name):
		return []
	before, after = _attached_values(request.master_doctype, frappe.parse_json(request.changes) or {})
	urls = pick(before, after) - _held_files(frappe.get_doc(request.master_doctype, request.master_name))
	if not urls:
		return []
	return frappe.get_all("File", filters={"attached_to_doctype": request.master_doctype,
		"attached_to_name": request.master_name, "file_url": ["in", sorted(urls)]},
		fields=["name", "file_name", "file_url"])


def uploaded_files(request) -> list:
	"""What a request that is NOT approved leaves on its master: the files of its new Attach values."""
	return _files_of(request, lambda before, after: after - before)


def dropped_files(request) -> list:
	"""What an APPROVED request leaves on its master: the files of the Attach values it took off (a removed row, a
	replaced file) that the master no longer names."""
	return _files_of(request, lambda before, after: before - after)


def _delete_files(rows) -> int:
	"""Delete the File records (the file on disk too unless another record still uses it). Never stops the decision:
	a file that cannot be deleted is logged."""
	removed = 0
	for row in rows:
		try:
			if frappe.db.exists("File", {"file_url": row.file_url, "name": ["!=", row.name]}):
				frappe.db.delete("File", {"name": row.name})
			else:
				frappe.delete_doc("File", row.name, ignore_permissions=True, force=True)
			removed += 1
		except Exception:
			frappe.log_error(title="Master Change Request: file not removed", message=frappe.get_traceback())
	return removed


def discard_uploaded_files(request) -> int:
	return _delete_files(uploaded_files(request))


def discard_dropped_files(request) -> int:
	return _delete_files(dropped_files(request))


def after_decision(request, was: str):
	"""on_update on the request, when its status moved: close what waited on it and tell the master and the requester."""
	_close_todos(request)
	ma._close_open_actions(REQUEST, request.name)
	verdict = {APPROVED: _("approved and applied"), REJECTED: _("rejected"), WITHDRAWN: _("withdrawn")}[request.status]
	note = (" " + escape_html(request.decision_note)) if request.decision_note else ""
	if request.status in (REJECTED, WITHDRAWN):
		removed = discard_uploaded_files(request)
		if removed:
			note += " " + _("{0} file(s) uploaded for it were removed.").format(removed)
	elif request.status == APPROVED:
		removed = discard_dropped_files(request)
		if removed:
			note += " " + _("{0} file(s) of the rows or files it took off were removed.").format(removed)
	if request.master_name and frappe.db.exists(request.master_doctype, request.master_name):
		ma._comment(request.master_doctype, request.master_name,
			_("Change request {0} by {1} was {2} by {3}.{4}").format(
				request.name, request.requested_by, verdict, frappe.session.user, note))
	if request.status != WITHDRAWN and request.requested_by and request.requested_by != frappe.session.user:
		_todo(request.requested_by, request,
			_("Your {0} {1} {2} was {3} by {4}.{5}").format(_(request.master_doctype),
				_("creation") if request.request_type == CREATE else _("change"),
				request.master_title or request.master_name, verdict, frappe.session.user, note))


@frappe.whitelist()
def decide(name: str, action: str, note: str | None = None) -> dict:
	"""Approve or Reject a request from its form (the System Manager's way; an approver can also use PM's own buttons)."""
	if action not in SEND_BACK:
		frappe.throw(_("Unknown action {0}.").format(action))
	request = frappe.get_doc(REQUEST, name)
	frappe.has_permission(REQUEST, "read", doc=request, throw=True)
	# one decision at a time: lock the row, then read the status
	status = frappe.db.get_value(REQUEST, name, "status", for_update=True)
	if status != PENDING:
		frappe.throw(_("{0} is already {1}.").format(name, _(status)))
	if not can_decide(request.master_doctype, request.requested_by, route=request.approval_route):
		frappe.throw(
			_("Only {0} (not the person who asked) may decide a change to a {1}.").format(
				" / ".join(_(r) for r in approver_roles(request.master_doctype, request.approval_route) + (ADMIN_APPROVER,)),
				_(request.master_doctype)),
			frappe.PermissionError)
	note = cstr(note).strip()
	if action == "Reject" and not note:
		frappe.throw(_("Give the reason for rejecting this change."))
	request.status = APPROVED if action == "Approve" else REJECTED
	request.decision_note = note or None
	request.flags.deciding = True
	request.save(ignore_permissions=True)
	return {"status": request.status}


@frappe.whitelist()
def withdraw(name: str, note: str | None = None) -> dict:
	"""The requester takes a pending request back."""
	request = frappe.get_doc(REQUEST, name)
	frappe.has_permission(REQUEST, "read", doc=request, throw=True)
	status = frappe.db.get_value(REQUEST, name, "status", for_update=True)
	if status != PENDING:
		frappe.throw(_("{0} is already {1}.").format(name, _(status)))
	if frappe.session.user not in (request.requested_by, "Administrator"):
		frappe.throw(_("Only the person who made the request can withdraw it."), frappe.PermissionError)
	request.status = WITHDRAWN
	request.decision_note = cstr(note).strip() or None
	request.flags.deciding = True
	request.save(ignore_permissions=True)
	return {"status": request.status}


@frappe.whitelist()
def request_state(name: str) -> dict:
	"""What the request form shows: which buttons this user gets. An approver holding the master's role has PM's own
	buttons; the System Manager (who PM does not offer it to) gets ours."""
	request = frappe.get_doc(REQUEST, name)
	frappe.has_permission(REQUEST, "read", doc=request, throw=True)
	pending = request.status == PENDING
	return {
		"can_decide": pending and can_decide(request.master_doctype, request.requested_by, route=request.approval_route),
		"via_pm": has_approver_role(request.master_doctype, route=request.approval_route),
		"can_withdraw": pending and frappe.session.user in (request.requested_by, "Administrator"),
		"approvers": " / ".join(_(r) for r in approver_roles(request.master_doctype, request.approval_route)),
		# who can act now: each approver role and the people holding it (not the one who asked)
		"with": who_can_decide(request.master_doctype, exclude=request.requested_by, route=request.approval_route),
	}


@frappe.whitelist()
def pending_for(doctype: str, name: str) -> list:
	"""The change requests waiting on this master, for the notice on its form: each with who asked, when, and who it is
	with (who can act now)."""
	if doctype not in MASTERS or not frappe.db.table_exists(REQUEST):
		return []
	frappe.has_permission(doctype, "read", doc=name, throw=True)
	return _pending_rows(doctype, name)


def _asked(payload: dict) -> dict:
	"""What a request asks, as values a form can show: each field's requested value and each table as the rows it will have
	(a row keeps the name it has in the request, so a row the person edits is that row and not a new one)."""
	skip = set(ROW_META) | {"idx", "parent", "parentfield", "parenttype", "doctype"}
	return {
		"fields": {f: v.get("new") for f, v in (payload.get("fields") or {}).items()},
		"tables": {t: [{k: val for k, val in row.items() if k not in skip and not k.startswith("__")}
			for row in (v.get("new") or [])] for t, v in (payload.get("tables") or {}).items()},
	}


def _pending_rows(doctype: str, name: str) -> list:
	"""The requests waiting on a master, each with `asked`: the values it asks for, so the form can show them to everybody
	(an approver or another user who opens the master must not read the blank fields as "nothing was asked"). `mine` says
	whose it is: the requester's own is put on the form as values; for the others it is shown beside the fields and the
	grids, and the form's data is not touched."""
	rows = frappe.get_all(REQUEST, filters={"master_doctype": doctype, "master_name": name, "status": PENDING},
		fields=["name", "request_type", "requested_by", "requested_on", "approval_route", "summary", "changes"],
		order_by="creation desc", limit=10, ignore_permissions=True)
	for row in rows:
		changes = row.pop("changes", None)
		row["mine"] = row.requested_by == frappe.session.user
		row["asked"] = _asked(frappe.parse_json(changes) or {})
		row["requested_by_name"] = _person(row.requested_by)
		row["requested_on_text"] = frappe.utils.format_datetime(row.requested_on, "dd/MM/yy HH:mm")
		row["with"] = who_can_decide(doctype, exclude=row.requested_by, route=row.approval_route)
	return rows


def holds_edits(doctype: str, state) -> bool:
	"""Is an edit of this master, as it is saved now, held for approval (the form then says "Send for Approval")?"""
	if doctype not in MASTERS or not enabled(doctype):
		return False
	if doctype == "Account":
		return True
	return not ma.is_bypassed(state) and state.get(ma.STATUS_FIELD) not in ma.HELD


def free_fields(doctype: str) -> list:
	"""What a person may change on this master whatever waits for approval: a Customer's own credit limits and its
	Disabled / Frozen flags (they never go through approval); nothing on the other masters."""
	if doctype != "Customer":
		return []
	return sorted(set(IGNORED_FIELDS[doctype]) | set(IGNORED_TABLES[doctype]))


def _form_state(doctype: str, name: str, state) -> dict:
	"""What a master's form needs: the requests waiting, whether its edits are held, and how the form is locked.

	* locked: a request waits and this person is neither its requester nor one who may decide it (Administrator, the
	  master's approvers) -- the form is read-only for them (except `free`) and nobody else's file is attached to it
	  (`guard_attachment` says the same on the server).
	* direct: somebody else's request waits and this person may decide it -- the form is open and their save goes in
	  directly (`exempt_while_waiting`)."""
	pending = _pending_rows(doctype, name)
	mine = any(row.mine for row in pending)
	others = [row for row in pending if not row.mine]
	direct = bool(others) and exempt_while_waiting(doctype, others)
	locked = bool(pending) and not mine and not direct
	return {"pending": pending, "hold": holds_edits(doctype, state) and not direct, "direct": direct, "locked": locked,
		"free": free_fields(doctype)}


def guard_attachment(doc, _method=None):
	"""before_insert on File: nobody but the requester, or one who may decide the request (Administrator, the master's
	approvers), attaches a file to a master that has somebody else's request waiting -- the form is read-only for the others
	and this is the same rule where the form is not used (the API, a script). A file the system makes (a patch, a migrate,
	an install) and an unattached upload pass."""
	doctype, name = doc.get("attached_to_doctype"), doc.get("attached_to_name")
	if doctype not in MASTERS or not name or _system_run() or not enabled(doctype):
		return
	waiting = waiting_requests(doctype, name)
	if not waiting or any(w.requested_by == frappe.session.user for w in waiting) or exempt_while_waiting(doctype, waiting):
		return
	frappe.throw(_waiting_text(doctype, waiting[0], frappe.bold(escape_html(cstr(name)))) + "<br>"
		+ _("A file is not attached to it meanwhile."), exc=ChangeAlreadyWaiting, title=_("Change Already Waiting"))


def on_load(doc, _method=None):
	"""onload on Customer, Supplier, Item and Account: what the form needs to show at once, carried with the document
	(not asked for after it is drawn): the requests waiting on it, and whether its edits are held for approval."""
	if doc.is_new() or doc.doctype not in MASTERS or not enabled(doc.doctype):
		return
	doc.set_onload("master_change", _form_state(doc.doctype, doc.name, doc))


@frappe.whitelist()
def form_state(doctype: str, name: str) -> dict:
	"""The same, asked for when a form has no onload data (a form that was refused a save and must show the notice)."""
	if doctype not in MASTERS or not frappe.db.table_exists(REQUEST):
		return {"pending": [], "hold": False}
	frappe.has_permission(doctype, "read", doc=name, throw=True)
	return _form_state(doctype, name, frappe.get_doc(doctype, name))


# ─── the PM Workflow and access ──────────────────────────────────────────────────────────────────


def workflow_definition() -> dict:
	"""PM Workflow "Master Change Approval": a Pending request is Approved or Rejected by the approvers of its master.
	PM offers a transition to the roles that hold it while its condition holds, and opens an Approvals inbox entry for
	a transition whose NEXT state is not optional -- only Approved is not."""
	from steelforce_custom.backoffice.approval_routing import _state, _transition

	transitions = []
	for master, roles in APPROVERS.items():
		condition = 'doc.master_doctype == "%s"' % master
		for role in roles:
			# the Credit Approval Officer is offered a Customer request for a credit customer (or one with no route), the
			# Customer Approver one for any other (or one with no route)
			role_condition = condition
			if role in CREDIT_ONLY.get(master, ()):
				role_condition = CREDIT_CONDITION
			elif role in GENERAL_ONLY.get(master, ()):
				role_condition = GENERAL_CONDITION
			elif role in STOCK_ONLY.get(master, ()):
				role_condition = ITEM_STOCK_CONDITION
			elif role in ACCOUNTS_ONLY.get(master, ()):
				role_condition = ITEM_ACCOUNTS_CONDITION
			transitions.append(_transition(PENDING, "Approve", APPROVED, role, condition=role_condition,
				allow_self_approval=0))
			transitions.append(_transition(PENDING, "Reject", REJECTED, role, condition=role_condition, require_comment=1,
				is_return_for_correction=1, allow_self_approval=0))
	return {
		"doctype": "PM Workflow",
		"workflow_name": WORKFLOW,
		"document_type": REQUEST,
		"is_active": 1,
		"workflow_state_field": "status",
		"states": [
			_state(PENDING, 0, EVERYONE, optional=1),
			_state(APPROVED, 0, EVERYONE),
			_state(REJECTED, 0, EVERYONE, optional=1),
			_state(WITHDRAWN, 0, EVERYONE, optional=1),
		],
		"transitions": transitions,
	}


def ensure_workflow() -> bool:
	"""after_migrate: the PM Workflow, once. Never overwrites one somebody has since adjusted."""
	if not frappe.db.table_exists("PM Workflow") or not frappe.db.exists("DocType", REQUEST):
		return False
	if frappe.db.exists("PM Workflow", WORKFLOW):
		return False
	from steelforce_custom.backoffice.approval_routing import _ensure_masters

	definition = workflow_definition()
	_ensure_masters(definition)
	workflow = frappe.get_doc(definition)
	# a request has no company: a workflow scoped to the inserting user's default Company would be found only by
	# users with that same default
	workflow.dont_update_if_missing = ma._scope_fields()
	workflow.insert(ignore_permissions=True)
	frappe.clear_cache()
	return True


def grant_access():
	"""after_migrate: the approver roles read and write a request (PM saves the decision as the approving user), and
	anyone who can open a desk reads the requests they made."""
	from frappe.permissions import add_permission, update_permission_property

	if not frappe.db.exists("DocType", REQUEST):
		return
	roles = {r for names in APPROVERS.values() for r in names}
	for role in sorted(roles):
		if not frappe.db.exists("Role", role):
			frappe.get_doc({"doctype": "Role", "role_name": role, "desk_access": 1}).insert(ignore_permissions=True)
		if frappe.db.exists("Custom DocPerm", {"parent": REQUEST, "role": role, "permlevel": 0, "read": 1, "write": 1}):
			continue
		add_permission(REQUEST, role, 0)
		for ptype in ("read", "write", "report"):
			update_permission_property(REQUEST, role, 0, ptype, 1, validate=False)
	if not frappe.db.exists("Custom DocPerm", {"parent": REQUEST, "role": "Desk User", "permlevel": 0, "read": 1}):
		add_permission(REQUEST, "Desk User", 0)
		for ptype in ("read", "if_owner"):
			update_permission_property(REQUEST, "Desk User", 0, ptype, 1, validate=False)


def ensure_route_conditions() -> bool:
	"""after_migrate: a site whose workflow was made before the route has the Credit Approval Officer and the Customer
	Approver offered every Customer request. Their Approve / Reject rows that still carry the earlier condition (nobody
	has adjusted them) get the one with the route. Written directly, as saving a PM Workflow would stamp a state on every
	document with none. Idempotent."""
	if not frappe.db.table_exists("PM Workflow") or not frappe.db.exists("PM Workflow", WORKFLOW):
		return False
	changed = False
	for roles, condition in ((CREDIT_ONLY["Customer"], CREDIT_CONDITION), (GENERAL_ONLY["Customer"], GENERAL_CONDITION)):
		rows = frappe.get_all("PM Workflow Transition", filters={"parent": WORKFLOW, "parenttype": "PM Workflow",
			"allowed": ["in", list(roles)], "condition": EARLIER_CONDITION}, pluck="name")
		for row in rows:
			frappe.db.set_value("PM Workflow Transition", row, "condition", condition, update_modified=False)
		changed = changed or bool(rows)
	if changed:
		frappe.clear_document_cache("PM Workflow", WORKFLOW)
		frappe.clear_cache()
	return changed


#: the columns of a transition row that are the database's own, not part of what the row says
_ROW_OWN = ("name", "idx", "creation", "modified", "modified_by", "owner", "docstatus", "parent", "parenttype", "parentfield")


def ensure_item_routes() -> bool:
	"""after_migrate: a site whose workflow was made before the Item routes has the Item Master Approver offered every Item
	request and no Accounts Approver (owner, 2026-11-17: an item that is not a stock item is the Accounts Approver's). The
	Item Master Approver's Approve / Reject rows that still carry the earlier condition get the one with the route, and the
	Accounts Approver gets a copy of each with its own. Written directly, as saving a PM Workflow would stamp a state on every
	document with none. Idempotent; a workflow somebody has adjusted (those rows carry another condition) is left as it is."""
	if not frappe.db.table_exists("PM Workflow") or not frappe.db.exists("PM Workflow", WORKFLOW):
		return False
	scope = {"parent": WORKFLOW, "parenttype": "PM Workflow"}
	rows = frappe.get_all("PM Workflow Transition", filters=dict(scope, state=PENDING, action=["in", ["Approve", "Reject"]]),
		fields=["*"], order_by="idx asc")
	stock_rows = [r for r in rows if r.allowed in STOCK_ONLY["Item"]
		and cstr(r.condition).strip() in (EARLIER_ITEM_CONDITION, ITEM_STOCK_CONDITION)]
	if not stock_rows:
		return False
	changed = False
	for row in stock_rows:
		if cstr(row.condition).strip() != ITEM_STOCK_CONDITION:
			frappe.db.set_value("PM Workflow Transition", row.name, "condition", ITEM_STOCK_CONDITION, update_modified=False)
			changed = True
	have = {r.action for r in rows if r.allowed in ACCOUNTS_ONLY["Item"]}
	top = max(frappe.get_all("PM Workflow Transition", filters=scope, pluck="idx") or [0])
	for row in stock_rows:
		if row.action in have:
			continue
		top += 1
		copy = {key: value for key, value in row.items() if key not in _ROW_OWN}
		copy.update(doctype="PM Workflow Transition", parent=WORKFLOW, parenttype="PM Workflow", parentfield="transitions",
			idx=top, allowed=ACCOUNTS_ONLY["Item"][0], condition=ITEM_ACCOUNTS_CONDITION)
		frappe.get_doc(copy).db_insert()
		changed = True
	if changed:
		frappe.clear_document_cache("PM Workflow", WORKFLOW)
		frappe.clear_cache()
	return changed


def _drop_unasked_roles(request_name: str, route: str) -> int:
	"""Take the roles a Customer request of this route is not offered to out of its open inbox entries. Returns how many
	were taken out."""
	unasked = [r for r in APPROVERS["Customer"] if r not in approver_roles("Customer", route)]
	if not unasked:
		return 0
	actions = frappe.get_all("PM Workflow Action", filters={"reference_doctype": REQUEST, "reference_name": request_name,
		"status": ["in", ["Open", "Forwarded"]]}, pluck="name")
	if not actions:
		return 0
	rows = frappe.get_all("PM Workflow Action Permitted Role", filters={"parent": ["in", actions], "approver_type": "Role",
		"approver": ["in", unasked]}, pluck="name")
	for row in rows:
		frappe.db.delete("PM Workflow Action Permitted Role", {"name": row})
	return len(rows)


def route_waiting_requests() -> int:
	"""after_migrate: a Customer request that waits and was made before the route existed gets its route; the inbox entry
	of a waiting one loses the role its route does not ask (the Credit Approval Officer for a customer with no credit limit,
	the Customer Approver for a credit customer). Idempotent; returns how many requests it touched."""
	if not frappe.db.table_exists(REQUEST) or not frappe.db.has_column(REQUEST, "approval_route"):
		return 0
	changed = 0
	for request in frappe.get_all(REQUEST, filters={"status": PENDING, "master_doctype": "Customer", "request_type": CHANGE},
			fields=["name", "master_name", "approval_route"]):
		route, stamped = request.approval_route, False
		if not route:
			if not request.master_name or not frappe.db.exists("Customer", request.master_name):
				continue
			route = request_route("Customer", frappe.get_doc("Customer", request.master_name))
			frappe.db.set_value(REQUEST, request.name, "approval_route", route, update_modified=False)
			stamped = True
		if _drop_unasked_roles(request.name, route) or stamped:
			changed += 1
	return changed


def setup():
	grant_access()
	ensure_workflow()
	ensure_route_conditions()
	ensure_item_routes()
	route_waiting_requests()
