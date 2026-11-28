# steelforce_custom/backoffice/expiry_hub.py
# Copyright (c) 2026, Enfono Technologies and contributors
# For license information, please see license.txt

"""Everything that expires, in one place: the Updates Hub.

An **SF Expiry Rule** says where an expiry date lives (a field of a master, or a row of a table on it),
how long before and after it matters, and who is "responsible" for a record. An **SF Expiry Access**
says which roles and people see which rules, and how (snooze, bell, e-mail, only the last week ...).
The hub then lists, per person, the dates that are close or past -- Customer and Supplier papers, Iqama,
Insurance, Batches, Quotations -- with a button that opens the record to renew it.

How it is built, so the next person does not have to rediscover it:

* **The list is read live from the masters, never stored.** A document renewed (its date changed) leaves
  the list by itself, and nothing has to be cleared by hand. The only stored facts are a person's snoozes
  (`SF Expiry Snooze`, void once the date changes).
* **Two layers.** `collect_items(rule)` finds every record inside the rule's window, for nobody in
  particular (and is cached for a few minutes, because every person's poll asks for it). `items_for(user)`
  then keeps what that person may see: an Access document names them (by role or by name), the day
  filters of that access let it through, and -- unless the access says otherwise -- they may read the
  record (Branch and Company user permissions included, asked of the database in one query per master).
* **A person responsible for a record always sees it** when the rule says so (`notify_owner`), whatever
  the Access documents list -- the sales person for their Quotation, the Employee for their own Iqama.
* **Managers** (System Manager, Expiry Manager) see every rule; they get no bell unless an Access names them.
* **The bell is one digest per person per day.** `run_daily` is the scheduler entry. A rule can ring on
  milestones (30, 15, 7, 3, 1, 0 days left, then daily for a week, then weekly) or every day.
* **Safe before the migrate.** Every entry point returns quietly while the tables are missing, and the old
  Customer / Supplier reminder (`document_expiry._legacy_check`) keeps running until the standard rules
  have been seeded.
"""

import json
from collections import Counter, defaultdict

import frappe
from frappe import _
from frappe.desk.doctype.notification_settings.notification_settings import is_notifications_enabled
from frappe.utils import add_days, cint, cstr, date_diff, escape_html, formatdate, get_fullname, get_url, getdate, nowdate

from steelforce_custom.backoffice import document_expiry
from steelforce_custom.backoffice.announcements import _desk_user, _enabled_desk_users

RULE = "SF Expiry Rule"
ACCESS = "SF Expiry Access"
ACCESS_RULE = "SF Expiry Access Rule"
GRANTEE = "SF Expiry Access Grantee"
SNOOZE = "SF Expiry Snooze"

MANAGER_ROLE = "Expiry Manager"
MANAGER_ROLES = {MANAGER_ROLE, "System Manager"}
SEEDED_MARK = "sf_expiry_hub_seeded"

HUB_ROUTE = "/app/sf-updates?view=expiry"
SOON_DAYS = 7  # "this week"
KEEP_FOREVER_DAYS = 3650  # "keep until renewed"
PER_ROW_WIDEST = 366  # how far a row's own days-before / days-after may reach
DEFAULT_MILESTONES = (30, 15, 7, 3, 1, 0)
DEFAULT_MAX_SNOOZE = 14
SNOOZE_CEILING = 90
CHUNK = 1000
PAGE_MAX = 50
DIGEST_LINES = 12

CACHE_ITEMS = "sf_expiry_items::"
CACHE_COUNTS = "sf_expiry_counts::"
ITEMS_TTL = 180
COUNTS_TTL = 120

STATUSES = ("all", "expired", "week", "later", "snoozed")

RULE_FIELDS = [
	"name", "rule_name", "category", "document_label", "source_doctype", "child_table", "date_field",
	"title_field", "label_field", "number_field", "filters", "row_filters", "days_before", "days_after",
	"keep_until_renewed", "days_ahead_field", "grace_days_field", "bell_policy", "milestones",
	"responsible_field", "notify_owner",
]  # fmt: skip

# what a manager sees: everything, whatever the record permissions say, but no bell
MANAGER_GRANT = frappe._dict(
	access=None, all_records=1, can_snooze=1, max_snooze_days=SNOOZE_CEILING, bell=0, email_digest=0,
	visible_within_days=0, visible_after_expired_days=0,
)  # fmt: skip


# ── Pure helpers: dates, windows, grants ─────────────────────────────────────────────────

def state_of(days_left: int) -> str:
	"""expired | week (today up to SOON_DAYS) | later."""
	if days_left < 0:
		return "expired"
	return "week" if days_left <= SOON_DAYS else "later"


def in_window(days_left: int, before: int, after: int) -> bool:
	"""Inside `before` days ahead of the date and `after` days past it."""
	return -after <= days_left <= before


def parse_milestones(text) -> tuple:
	"""'30,15,7' -> (30, 15, 7); anything unreadable gives the standard set."""
	try:
		found = tuple(sorted({int(part) for part in cstr(text).replace(";", ",").split(",") if part.strip()}, reverse=True))
	except ValueError:
		return DEFAULT_MILESTONES
	return found or DEFAULT_MILESTONES


def bell_due(policy, milestones, days_left: int) -> bool:
	"""Should the bell mention a document with this many days left today?"""
	if policy == "Every day":
		return True
	if days_left < 0:
		gone = -days_left
		return gone <= SOON_DAYS or gone % 7 == 0
	return days_left in parse_milestones(milestones)


def grant_allows(grant, days_left: int) -> bool:
	"""The day filters of one access: only the last N days before expiry, and/or only once expired for N days."""
	within = cint(grant.get("visible_within_days"))
	expired_for = cint(grant.get("visible_after_expired_days"))
	if within and days_left > within:
		return False
	if expired_for and days_left > -expired_for:
		return False
	return True


def as_filters(value) -> list:
	"""A rule's JSON filter text as [[field, operator, value], ...]. Raises ValueError for anything else."""
	if value is None or not cstr(value).strip():
		return []
	data = json.loads(value) if isinstance(value, str) else value
	if isinstance(data, dict):
		return [
			[field, cond[0], cond[1]] if isinstance(cond, (list, tuple)) and len(cond) == 2 else [field, "=", cond]
			for field, cond in data.items()
		]
	if not isinstance(data, list):
		raise ValueError("filters must be a list")
	out = []
	for entry in data:
		if not isinstance(entry, (list, tuple)) or len(entry) != 3 or not isinstance(entry[0], str):
			raise ValueError("each filter is [field, operator, value]")
		out.append(list(entry))
	return out


def _chunks(values, size=CHUNK):
	values = list(values)
	for start in range(0, len(values), size):
		yield values[start : start + size]


def _unique(fields) -> list:
	return list(dict.fromkeys(f for f in fields if f))


# ── Is the feature here yet ──────────────────────────────────────────────────────────────

def tables_ready() -> bool:
	"""False until the migrate that creates the tables has run, so nothing reads them early."""
	flags = frappe.local.flags
	if "sf_expiry_tables" not in flags:
		flags.sf_expiry_tables = all(frappe.db.table_exists(dt) for dt in (RULE, ACCESS, GRANTEE, ACCESS_RULE, SNOOZE))
	return flags.sf_expiry_tables


def ready() -> bool:
	"""The hub's engine has taken over from the old reminder: its tables exist and the standard rules were seeded."""
	return tables_ready() and bool(frappe.db.get_default(SEEDED_MARK))


# ── Rules ────────────────────────────────────────────────────────────────────────────────

def enabled_rules() -> dict:
	"""{name: rule} for every enabled rule, read once per request."""
	flags = frappe.local.flags
	if "sf_expiry_rules" not in flags:
		flags.sf_expiry_rules = (
			{r.name: r for r in frappe.get_all(RULE, filters={"enabled": 1}, fields=RULE_FIELDS, order_by="category, rule_name")}
			if tables_ready()
			else {}
		)
	return flags.sf_expiry_rules


def row_doctype(rule) -> str:
	"""The DocType whose rows carry the date: the table's DocType, or the master itself."""
	child = cstr(rule.get("child_table")).strip()
	if not child:
		return rule.get("source_doctype")
	return frappe.get_meta(rule.get("source_doctype")).get_field(child).options


def _responsible_parts(rule) -> tuple:
	"""'user_id' -> ('user_id', None);  'employee.user_id' -> ('employee', 'user_id')."""
	spec = cstr(rule.get("responsible_field")).strip()
	if not spec:
		return None, None
	first, _dot, second = spec.partition(".")
	return first, (second or None)


def check_rule(rule):
	"""Say, in plain words, what is wrong with a rule that points at something that does not exist."""
	source = cstr(rule.get("source_doctype"))
	if not source or not frappe.db.exists("DocType", source):
		frappe.throw(_("{0} is not a DocType on this site.").format(frappe.bold(source)))
	meta = frappe.get_meta(source)
	if meta.issingle or meta.istable:
		frappe.throw(_("{0} cannot carry expiry dates: it is a single or a table DocType.").format(frappe.bold(source)))
	# a rule shows record names to other people, so only somebody who may read the records can point a rule at them
	if not frappe.has_permission(source, "read"):
		frappe.throw(_("You need permission to read {0} to make an expiry rule on it.").format(frappe.bold(source)), frappe.PermissionError)

	row_meta = meta
	child = cstr(rule.get("child_table")).strip()
	if child:
		df = meta.get_field(child)
		if not df or df.fieldtype not in ("Table", "Table MultiSelect"):
			frappe.throw(_("{0} has no table called {1}.").format(frappe.bold(source), frappe.bold(child)))
		row_meta = frappe.get_meta(df.options)

	def has(m, fieldname):
		return bool(fieldname) and (m.has_field(fieldname) or fieldname in frappe.model.default_fields)

	date_df = row_meta.get_field(cstr(rule.get("date_field")))
	if not date_df or date_df.fieldtype not in ("Date", "Datetime"):
		frappe.throw(
			_("{0} is not a Date field of {1}.").format(frappe.bold(cstr(rule.get("date_field"))), frappe.bold(row_meta.name))
		)
	for label, fieldname, m in (
		(_("Name Field of the Record"), rule.get("title_field"), meta),
		(_("Kind-of-document Field"), rule.get("label_field"), row_meta),
		(_("Number Field"), rule.get("number_field"), row_meta),
		(_("Row's Own Days-Before Field"), rule.get("days_ahead_field"), row_meta),
		(_("Row's Own Days-After Field"), rule.get("grace_days_field"), row_meta),
	):
		if cstr(fieldname).strip() and not has(m, fieldname):
			frappe.throw(_("{0}: {1} is not a field of {2}.").format(label, frappe.bold(fieldname), frappe.bold(m.name)))

	first, second = _responsible_parts(rule)
	if first:
		if not has(meta, first):
			frappe.throw(_("Responsible Person Field: {0} is not a field of {1}.").format(frappe.bold(first), frappe.bold(source)))
		if second:
			df = meta.get_field(first)
			if not df or df.fieldtype != "Link" or not has(frappe.get_meta(df.options), second):
				frappe.throw(
					_("Responsible Person Field: {0} must be a link to a record that has a field {1}.").format(
						frappe.bold(first), frappe.bold(second)
					)
				)

	for label, key, target, extra in (
		(_("Record Filters"), "filters", source, []),
		(_("Row Filters"), "row_filters", row_meta.name, [["parenttype", "=", source]]),
	):
		if key == "row_filters" and not child:
			continue
		try:
			filters = as_filters(rule.get(key))
			if filters:
				frappe.get_all(target, filters=(extra if key == "row_filters" else []) + filters, limit_page_length=1)
		except Exception as error:
			frappe.clear_last_message()
			frappe.throw(_("{0} do not work on {1}: {2}").format(label, frappe.bold(target), escape_html(cstr(error))))

	for key, label in (("days_before", _("Show This Many Days Before Expiry")), ("days_after", _("Keep Showing This Many Days After Expiry"))):
		if cint(rule.get(key)) < 0:
			frappe.throw(_("{0} cannot be negative.").format(label))
	text = cstr(rule.get("milestones")).strip()
	if text:
		try:
			for part in text.replace(";", ",").split(","):
				if part.strip() and not 0 <= int(part) <= KEEP_FOREVER_DAYS:
					raise ValueError
		except ValueError:
			frappe.throw(_("Milestones are whole numbers of days separated by commas, for example 30,15,7,3,1,0."))


# ── Finding what is close to expiry, for nobody in particular ────────────────────────────

def collect_items(rule, fresh=False) -> list:
	"""Every record of this rule inside its window, sorted by days left. Cached for a few minutes."""
	key = f"{CACHE_ITEMS}{rule.name}"
	if not fresh:
		cached = frappe.cache.get_value(key)
		if cached is not None:
			return cached
	items = _collect(rule)
	frappe.cache.set_value(key, items, expires_in_sec=ITEMS_TTL)
	return items


def _collect(rule) -> list:
	today = getdate(nowdate())
	source = rule.get("source_doctype")
	child = bool(cstr(rule.get("child_table")).strip())
	date_field = rule.get("date_field")
	keep = bool(cint(rule.get("keep_until_renewed")))

	before = cint(rule.get("days_before")) or document_expiry._before_days()
	after = KEEP_FOREVER_DAYS if keep else (cint(rule.get("days_after")) or document_expiry._after_days())
	own_window = bool(rule.get("days_ahead_field") or rule.get("grace_days_field"))
	reach_before = max(before, PER_ROW_WIDEST) if own_window else before
	reach_after = max(after, PER_ROW_WIDEST) if own_window else after
	date_filter = [date_field, "between", [add_days(today, -reach_after), add_days(today, reach_before)]]

	record_filters = as_filters(rule.get("filters"))
	responsible_field, link_target = _responsible_parts(rule)
	title_field = rule.get("title_field")
	row_fields = _unique(
		["name", date_field, rule.get("label_field"), rule.get("number_field"), rule.get("days_ahead_field"), rule.get("grace_days_field")]
	)
	record_fields = _unique(["name", title_field, responsible_field])

	if not child:
		records = frappe.get_all(
			source, filters=record_filters + [date_filter], fields=_unique(row_fields + record_fields), limit_page_length=0
		)
		pairs = [(r, r, "") for r in records]
		by_name = {r.name: r for r in records}
	else:
		rows = frappe.get_all(
			row_doctype(rule),
			filters=[["parenttype", "=", source], ["parentfield", "=", rule.get("child_table")]]
			+ as_filters(rule.get("row_filters"))
			+ [date_filter],
			fields=row_fields + ["parent"],
			limit_page_length=0,
		)
		by_name = {}
		for names in _chunks(sorted({r.parent for r in rows})):
			for record in frappe.get_all(
				source, filters=record_filters + [["name", "in", names]], fields=record_fields, limit_page_length=0
			):
				by_name[record.name] = record
		pairs = [(by_name[r.parent], r, r.name) for r in rows if r.parent in by_name]

	people = _responsible_users(source, responsible_field, link_target, by_name.values())
	label_default = rule.get("document_label") or rule.get("rule_name")
	items = []
	for record, row, row_name in pairs:
		raw = row.get(date_field)
		if not raw:
			continue
		expiry = getdate(raw)
		days_left = date_diff(expiry, today)
		own_before = cint(row.get(rule.get("days_ahead_field"))) if rule.get("days_ahead_field") else 0
		own_after = cint(row.get(rule.get("grace_days_field"))) if rule.get("grace_days_field") else 0
		if not in_window(days_left, own_before or before, KEEP_FOREVER_DAYS if keep else (own_after or after)):
			continue
		items.append(
			frappe._dict(
				rule=rule.name,
				rule_label=rule.get("rule_name"),
				category=rule.get("category"),
				source_doctype=source,
				reference=record.name,
				row=row_name,
				title=(record.get(title_field) if title_field else None) or record.name,
				document=(row.get(rule.get("label_field")) if rule.get("label_field") else None) or label_default,
				number=(row.get(rule.get("number_field")) if rule.get("number_field") else None) or "",
				expiry_date=expiry,
				days_left=days_left,
				responsible=people.get(record.name),
				policy=rule.get("bell_policy"),
				milestones=rule.get("milestones"),
			)
		)
	items.sort(key=lambda item: (item.days_left, cstr(item.title)))
	return items


def _responsible_users(source, field, link_target, records) -> dict:
	"""{record name: User}. 'user_id' reads the field; 'employee.user_id' reads it from the linked record."""
	if not field:
		return {}
	records = list(records)
	if not link_target:
		return {r.name: (r.get(field) or None) for r in records}
	link_doctype = frappe.get_meta(source).get_field(field).options
	wanted = sorted({r.get(field) for r in records if r.get(field)})
	found = {}
	for names in _chunks(wanted):
		for row in frappe.get_all(link_doctype, filters=[["name", "in", names]], fields=["name", link_target], limit_page_length=0):
			found[row.name] = row.get(link_target) or None
	return {r.name: found.get(r.get(field)) for r in records}


# ── Who may see what ─────────────────────────────────────────────────────────────────────

def is_manager(user=None) -> bool:
	user = user or frappe.session.user
	return user == "Administrator" or bool(MANAGER_ROLES.intersection(frappe.get_roles(user)))


def _require_manager():
	if not is_manager():
		frappe.throw(_("Only an Expiry Manager can do this."), frappe.PermissionError)


def _access_tables() -> tuple:
	"""The enabled Access documents with their people and rules, read once per request."""
	flags = frappe.local.flags
	if "sf_expiry_access" not in flags:
		accesses = (
			frappe.get_all(
				ACCESS,
				filters={"enabled": 1},
				fields=[
					"name", "all_records", "can_snooze", "max_snooze_days", "bell", "email_digest",
					"visible_within_days", "visible_after_expired_days",
				],
			)
			if tables_ready()
			else []
		)  # fmt: skip
		grantees, scopes = defaultdict(list), defaultdict(list)
		if accesses:
			names = [a.name for a in accesses]
			for row in frappe.get_all(
				GRANTEE, filters={"parent": ["in", names], "parenttype": ACCESS}, fields=["parent", "who_type", "role", "user"]
			):
				grantees[row.parent].append(row)
			for row in frappe.get_all(ACCESS_RULE, filters={"parent": ["in", names], "parenttype": ACCESS}, fields=["parent", "rule"]):
				scopes[row.parent].append(row.rule)
		flags.sf_expiry_access = (accesses, grantees, scopes)
	return flags.sf_expiry_access


def _covers(grantee_rows, user, roles) -> bool:
	return any(
		(g.who_type == "User" and g.user == user) or (g.who_type == "Role" and g.role in roles) for g in grantee_rows
	)


def grants_for(user) -> dict:
	"""{rule name: [access, ...]}: what the Access documents give this person, rule by rule."""
	accesses, grantees, scopes = _access_tables()
	if not accesses:
		return {}
	roles = set(frappe.get_roles(user))
	rules = enabled_rules()
	out = defaultdict(list)
	for access in accesses:
		if not _covers(grantees[access.name], user, roles):
			continue
		for name in scopes[access.name] or list(rules):
			if name in rules:
				out[name].append(access)
	return out


def _owner_rules() -> list:
	return [r for r in enabled_rules().values() if cint(r.notify_owner) and r.responsible_field]


def has_access(user) -> bool:
	"""Is there anything of the expiry hub for this person: a manager, an Access, or a record they answer for."""
	if is_manager(user) or grants_for(user):
		return True
	return any(item.responsible == user for rule in _owner_rules() for item in collect_items(rule))


def _readable(user, doctype, refs) -> set:
	"""Which of these records the person may read -- the database's answer, user permissions included."""
	refs = set(refs)
	if not refs:
		return set()
	if user == "Administrator":
		return refs
	allowed = set()
	try:
		for names in _chunks(sorted(refs)):
			allowed.update(
				frappe.get_list(doctype, filters=[["name", "in", names]], pluck="name", user=user, limit_page_length=0)
			)
	except frappe.PermissionError:
		frappe.clear_last_message()
		return set()
	return allowed


def _snoozes_of(user) -> dict:
	"""{(rule, record, row): snooze} for the snoozes of this person that still hold."""
	if not tables_ready():
		return {}
	return {
		(s.rule, s.reference_name, cstr(s.row_name)): s
		for s in frappe.get_all(
			SNOOZE,
			filters={"user": user, "snoozed_until": [">=", getdate(nowdate())]},
			fields=["rule", "reference_name", "row_name", "expiry_date", "snoozed_until"],
		)
	}


def items_for(user, fresh=False) -> list:
	"""What this person sees: the dates their access lets through, on records they may read."""
	rules = enabled_rules()
	if not rules:
		return []
	manager = is_manager(user)
	grants = grants_for(user)
	snoozes = _snoozes_of(user)
	out = []
	for name, rule in rules.items():
		rule_grants = list(grants.get(name, ())) + ([MANAGER_GRANT] if manager else [])
		owner_path = bool(cint(rule.notify_owner) and rule.responsible_field)
		if not rule_grants and not owner_path:
			continue
		candidates = []
		for item in collect_items(rule, fresh=fresh):
			matched = [g for g in rule_grants if grant_allows(g, item.days_left)]
			mine = owner_path and item.responsible == user
			if matched or mine:
				candidates.append((item, matched, mine))
		if not candidates:
			continue
		readable = _readable(user, rule.source_doctype, {item.reference for item, _m, _o in candidates})
		for item, matched, mine in candidates:
			can_open = item.reference in readable
			if not mine and not any(cint(g.get("all_records")) or can_open for g in matched):
				continue
			given = matched + ([frappe._dict(can_snooze=1, max_snooze_days=DEFAULT_MAX_SNOOZE, bell=1, email_digest=0)] if mine else [])
			shown = frappe._dict(item)
			shown.can_open = can_open
			shown.can_snooze = any(cint(g.get("can_snooze")) for g in given)
			shown.max_snooze = max([cint(g.get("max_snooze_days")) or DEFAULT_MAX_SNOOZE for g in given if cint(g.get("can_snooze"))] or [0])
			shown.bell = any(cint(g.get("bell")) for g in given)
			shown.email = any(cint(g.get("email_digest")) for g in given)
			snooze = snoozes.get((item.rule, item.reference, item.row))
			shown.snoozed_until = snooze.snoozed_until if snooze and getdate(snooze.expiry_date) == item.expiry_date else None
			out.append(shown)
	out.sort(key=lambda item: (item.days_left, cstr(item.title)))
	return out


def counts_of(items) -> dict:
	items = list(items)
	live = [i for i in items if not i.snoozed_until]
	expired = sum(1 for i in live if i.days_left < 0)
	week = sum(1 for i in live if 0 <= i.days_left <= SOON_DAYS)
	return {
		"expired": expired,
		"week": week,
		"later": len(live) - expired - week,
		"snoozed": len(items) - len(live),
		"attention": expired + week,
	}


def summary_for(user, fresh=False) -> dict:
	"""The figures behind the hub tile and the navbar. Cached for two minutes; {} where the feature is not here yet."""
	if not tables_ready():
		return {}
	key = f"{CACHE_COUNTS}{user}"
	if not fresh:
		cached = frappe.cache.get_value(key)
		if cached is not None:
			return cached
	if not has_access(user):
		summary = {"expiry_access": 0}
	else:
		counts = counts_of(items_for(user, fresh=fresh))
		summary = {
			"expiry_access": 1,
			"expiry_expired": counts["expired"],
			"expiry_week": counts["week"],
			"expiry_attention": counts["attention"],
			"expiry_snoozed": counts["snoozed"],
			"expiry_manager": 1 if is_manager(user) else 0,
		}
	frappe.cache.set_value(key, summary, expires_in_sec=COUNTS_TTL)
	return summary


def forget_counts(user=None):
	"""Drop the cached figures after a snooze or a change of rules, so the tile is right at once."""
	try:
		if user:
			frappe.cache.delete_value(f"{CACHE_COUNTS}{user}")
		else:
			frappe.cache.delete_keys(CACHE_COUNTS)
			frappe.cache.delete_keys(CACHE_ITEMS)
	except Exception:
		frappe.clear_last_message()


# ── The screen ───────────────────────────────────────────────────────────────────────────

def _shape(item, names) -> dict:
	person = item.responsible
	if person and person not in names:
		names[person] = get_fullname(person)
	return {
		"rule": item.rule,
		"rule_label": item.rule_label,
		"category": item.category,
		"doctype": item.source_doctype,
		"reference": item.reference,
		"row": item.row,
		"title": item.title,
		"document": item.document,
		"number": item.number,
		"expiry_date": cstr(item.expiry_date),
		"days_left": item.days_left,
		"state": state_of(item.days_left),
		"snoozed_until": cstr(item.snoozed_until) if item.snoozed_until else None,
		"can_open": bool(item.can_open),
		"route": ["Form", item.source_doctype, item.reference] if item.can_open else None,
		"can_snooze": bool(item.can_snooze),
		"max_snooze": item.max_snooze,
		"responsible": names.get(person, "") if person else "",
	}


@frappe.whitelist()
def get_expiry_summary(fresh=0) -> dict:
	"""The tile's figures for the signed-in person."""
	return summary_for(_desk_user(), fresh=bool(cint(fresh)))


@frappe.whitelist()
def get_expiry_feed(status=None, rule=None, search=None, start=0, page_length=15) -> dict:
	"""One page of the dates meant for the signed-in person, worst first.

	status: all (not snoozed) | expired | week | later | snoozed
	"""
	user = _desk_user()
	start, page_length = max(cint(start), 0), min(max(cint(page_length), 1), PAGE_MAX)
	items = items_for(user, fresh=True) if tables_ready() else []
	counts = counts_of(items)
	per_rule = Counter(i.rule for i in items if not i.snoozed_until)
	labels = {i.rule: i.rule_label for i in items}

	status = status if status in STATUSES else "all"
	if status == "snoozed":
		shown = [i for i in items if i.snoozed_until]
	else:
		shown = [i for i in items if not i.snoozed_until]
		if status != "all":
			shown = [i for i in shown if state_of(i.days_left) == status]
	if rule:
		shown = [i for i in shown if i.rule == rule]
	needle = cstr(search).strip().lower()
	if needle:
		shown = [i for i in shown if needle in f"{i.title} {i.document} {i.number} {i.reference} {i.rule_label}".lower()]

	names = {}
	return {
		"items": [_shape(i, names) for i in shown[start : start + page_length]],
		"total": len(shown),
		"start": start,
		"counts": counts,
		"rules": [{"rule": r, "label": labels[r], "count": n} for r, n in sorted(per_rule.items(), key=lambda kv: labels[kv[0]].lower())],
	}


def _find_item(user, rule, reference, row):
	for item in items_for(user, fresh=True):
		if item.rule == rule and item.reference == reference and item.row == cstr(row):
			return item
	return None


def _snooze_name(user, rule, reference, row):
	for s in frappe.get_all(
		SNOOZE, filters={"user": user, "rule": rule, "reference_name": reference}, fields=["name", "row_name"]
	):
		if cstr(s.row_name) == cstr(row):
			return s.name
	return None


@frappe.whitelist()
def snooze(rule: str, reference: str, row: str = "", days: int = 7, reason: str = "") -> dict:
	"""Stop mentioning one date to this person for a few days. It comes back by itself, or when the date changes."""
	user = _desk_user()
	days = cint(days)
	item = _find_item(user, rule, reference, cstr(row))
	if not item:
		frappe.throw(_("This date is not meant for you."), frappe.PermissionError)
	if not item.can_snooze:
		frappe.throw(_("You may not snooze this."), frappe.PermissionError)
	if days < 1 or days > item.max_snooze:
		frappe.throw(_("You may snooze for 1 to {0} days.").format(item.max_snooze))

	values = {
		"expiry_date": item.expiry_date,
		"snoozed_until": add_days(getdate(nowdate()), days),
		"reason": cstr(reason).strip()[:300],
	}
	name = _snooze_name(user, rule, reference, row)
	if name:
		frappe.db.set_value(SNOOZE, name, values)
	else:
		frappe.get_doc(
			{
				"doctype": SNOOZE, "user": user, "rule": rule, "reference_doctype": item.source_doctype,
				"reference_name": reference, "row_name": cstr(row), **values,
			}
		).insert(ignore_permissions=True)  # fmt: skip
	forget_counts(user)
	return summary_for(user, fresh=True)


@frappe.whitelist()
def unsnooze(rule: str, reference: str, row: str = "") -> dict:
	user = _desk_user()
	name = _snooze_name(user, rule, reference, cstr(row))
	if name:
		frappe.delete_doc(SNOOZE, name, ignore_permissions=True, force=True)
	forget_counts(user)
	return summary_for(user, fresh=True)


# ── For the manager: try a rule, see who an access reaches, add the standard rules ──────

@frappe.whitelist()
def preview_rule(rule) -> dict:
	"""For the rule's form, before saving: how many records its settings find today, and the first few."""
	_require_manager()
	data = frappe._dict(frappe.parse_json(rule) if isinstance(rule, str) else rule)
	data.name = data.get("name") or "preview"
	check_rule(data)
	items = _collect(data)
	return {
		"total": len(items),
		"counts": counts_of([frappe._dict(i, snoozed_until=None) for i in items]),
		"sample": [
			{
				"title": i.title, "reference": i.reference, "document": i.document, "number": i.number,
				"expiry_date": cstr(i.expiry_date), "days_left": i.days_left, "responsible": i.responsible or "",
			}
			for i in items[:8]
		],
	}  # fmt: skip


def users_of(grantees) -> list:
	"""The enabled desk users the given Role / User rows reach."""
	rows = [frappe._dict(r) for r in grantees or ()]
	roles = {r.role for r in rows if r.get("who_type") == "Role" and r.get("role")}
	people = {r.user for r in rows if r.get("who_type") == "User" and r.get("user")}
	enabled = _enabled_desk_users()
	if roles & {"All", "Desk User"}:
		return sorted(enabled)
	if roles:
		people |= set(frappe.get_all("Has Role", filters={"parenttype": "User", "role": ["in", list(roles)]}, pluck="parent"))
	return sorted(people & enabled)


@frappe.whitelist()
def preview_access(grantees=None, rules=None) -> dict:
	"""For the access form: how many people it reaches today, and how many rules it covers."""
	_require_manager()
	grantees = json.loads(grantees) if isinstance(grantees, str) else (grantees or [])
	rules = json.loads(rules) if isinstance(rules, str) else (rules or [])
	people = users_of(grantees)
	chosen = [r.get("rule") if isinstance(r, dict) else r for r in rules]
	chosen = [r for r in chosen if r]
	return {
		"count": len(people),
		"sample": [get_fullname(user) for user in people[:12]],
		"rules": len(chosen) or len(enabled_rules()),
		"all_rules": not chosen,
	}


@frappe.whitelist()
def add_standard_rules() -> dict:
	"""Add the standard rules and accesses that are missing on this site (never changes one that exists)."""
	_require_manager()
	from steelforce_custom.backoffice import expiry_defaults

	result = expiry_defaults.seed()
	forget_counts()
	return result


# ── The daily bell ───────────────────────────────────────────────────────────────────────

def _digest_users(rules) -> list:
	"""Desk users who hold some access, or are named as responsible for a record."""
	accesses, grantees, _scopes = _access_tables()
	users = set()
	for access in accesses:
		users.update(users_of(grantees[access.name]))
	for rule in rules.values():
		if cint(rule.notify_owner) and rule.responsible_field:
			users.update(i.responsible for i in collect_items(rule) if i.responsible)
	return sorted(users & _enabled_desk_users())


def _subject(due) -> str:
	expired = sum(1 for i in due if i.days_left < 0)
	return _("Expiry: {0} expired, {1} expiring soon").format(expired, len(due) - expired)


def _digest_html(due, lines=DIGEST_LINES) -> str:
	html = ["<p>", escape_html(_("Documents that need your attention:")), "</p>"]
	for label, rows in (
		(_("Already expired"), [i for i in due if i.days_left < 0]),
		(_("Expiring soon"), [i for i in due if i.days_left >= 0]),
	):
		if not rows:
			continue
		html += [
			"<p><b>", escape_html(label), "</b></p>",
			'<table border="1" cellpadding="6" cellspacing="0" style="border-collapse:collapse;font-size:13px">',
			'<tr style="background:#f4f5f6">',
			"<th>", escape_html(_("Record")), "</th>", "<th>", escape_html(_("Document")), "</th>",
			"<th>", escape_html(_("Number")), "</th>", "<th>", escape_html(_("Expiry Date")), "</th>",
			"<th>", escape_html(_("Days")), "</th></tr>",
		]  # fmt: skip
		for item in rows[:lines]:
			html += [
				"<tr><td>", escape_html(cstr(item.title)), "</td><td>", escape_html(cstr(item.document)), "</td><td>",
				escape_html(cstr(item.number)), "</td><td>", escape_html(formatdate(item.expiry_date)),
				'</td><td align="right">', escape_html(str(item.days_left)), "</td></tr>",
			]  # fmt: skip
		html.append("</table>")
		if len(rows) > lines:
			html += ["<p>", escape_html(_("... and {0} more.").format(len(rows) - lines)), "</p>"]
	html += ['<p><a href="', get_url(HUB_ROUTE), '">', escape_html(_("Open the Updates Hub")), "</a></p>"]
	return "".join(html)


def _email_digest(user, due) -> bool:
	recipient = frappe.db.get_value("User", user, "email") or user
	try:
		frappe.sendmail(recipients=[recipient], subject=_subject(due), message=_digest_html(due))
		return True
	except frappe.OutgoingEmailError:
		return False
	except Exception:
		frappe.log_error(frappe.get_traceback(), "sf_trading expiry: digest e-mail failed")
		return False


def _already_rung_today(user) -> bool:
	return bool(
		frappe.db.exists(
			"Notification Log",
			{"for_user": user, "document_type": RULE, "creation": [">=", f"{nowdate()} 00:00:00"]},
		)
	)


def ring(user, due) -> bool:
	"""One bell entry for this person's day. False when they were already rung or have notifications off."""
	if not is_notifications_enabled(user) or _already_rung_today(user):
		return False
	frappe.get_doc(
		{
			"doctype": "Notification Log",
			"type": "Alert",
			"for_user": user,
			"from_user": "Administrator",
			"subject": _subject(due),
			"email_content": _digest_html(due),
			"document_type": RULE,
			"document_name": due[0].rule,
			"link": get_url(HUB_ROUTE),
		}
	).insert(ignore_permissions=True)
	return True


def _stamp_rows(due):
	"""Keep the old 'Last Notified On' column of a table row up to date where the table still has one."""
	today = getdate(nowdate())
	rules = enabled_rules()
	for item in due:
		rule = rules.get(item.rule)
		if not rule or not item.row or not rule.child_table:
			continue
		child = row_doctype(rule)
		if frappe.get_meta(child).has_field("last_notified_on"):
			frappe.db.set_value(child, item.row, "last_notified_on", today, update_modified=False)


def run_daily():
	"""Scheduler (daily): one bell, and where allowed one e-mail, for each person with something that needs them today."""
	if not ready():
		return document_expiry._legacy_check()
	rules = enabled_rules()
	if not rules:
		return
	for rule in rules.values():
		collect_items(rule, fresh=True)  # every person's pass below reads the same, fresh day
	email_allowed = bool(frappe.db.exists("Email Account", {"enable_outgoing": 1}))

	for user in _digest_users(rules):
		try:
			due = [
				i for i in items_for(user)
				if i.bell and not i.snoozed_until and bell_due(i.policy, i.milestones, i.days_left)
			]  # fmt: skip
			if due and ring(user, due):
				mailed = [i for i in due if i.email]
				if email_allowed and mailed:
					_email_digest(user, mailed)
				_stamp_rows(due)
			frappe.db.commit()
		except Exception:
			frappe.db.rollback()
			frappe.log_error(frappe.get_traceback(), f"sf_trading expiry: the digest for {user} failed")
	forget_counts()
