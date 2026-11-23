# steelforce_custom/backoffice/employee_transfer_access.py
"""An approved Employee Transfer moves the employee's login to the new branch.

HRMS updates the Employee on submit (a transfer is approved by submitting it; it cannot be submitted
before its Transfer Date). Nothing moves the employee's User with it, so the next login still sees the
old branch's documents. On submit, for the transfer's User (the Employee's user_id, or the new
Employee's when the transfer created one):

* the User is on the old branch's Branch Configuration -- its row moves to the new branch's
  configuration (role profile and default branch kept). The configurations themselves grant and
  withdraw the User Permissions (branch_configuration.py), so nothing is written here. Where the new
  branch has no configuration, the User leaves the old one and is granted the new values directly.
* otherwise -- the User's own User Permissions move: each old Company / Branch (and its letter head) /
  Cost Center the transfer changes becomes the new one, keeping its default. A User with no
  permission of a kind is not restricted to that kind, and is not restricted by the transfer either.

Only the branch the transfer leaves is touched: a User on several branches keeps the others. What was
done is kept on the transfer (`custom_access_log`), and cancelling the transfer undoes exactly that.
"""

import json

import frappe
from frappe import _
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

from steelforce_custom.steelforce_custom.doctype.branch_configuration.branch_configuration import _branch_letter_head

LOG_FIELD = "custom_access_log"
CONFIG = "Branch Configuration"
#: Employee field moved by a transfer -> the User Permission it decides
TRACKED_FIELDS = {"branch": "Branch", "payroll_cost_center": "Cost Center"}


def ensure_custom_fields():
	"""after_migrate: where a transfer keeps what it changed on the User, for its cancel."""
	create_custom_fields(
		{
			"Employee Transfer": [
				{
					"fieldname": LOG_FIELD,
					"label": "User Access Changes",
					"fieldtype": "Code",
					"options": "JSON",
					"insert_after": "new_employee_id",
					"read_only": 1,
					"hidden": 1,
					"no_copy": 1,
					"allow_on_submit": 1,
				}
			]
		},
		ignore_validate=True,
	)


def on_submit(doc, _method=None):
	user = transfer_user(doc)
	moves = transfer_moves(doc)
	if not user or not moves:
		return
	log = []
	branch = moves.get("Branch")
	if branch and user_rows(branch[0], user):
		is_default = move_config_row(user, branch[0], branch[1], log)
		if not frappe.db.exists(CONFIG, branch[1] or ""):
			# leaving the old configuration withdrew its permissions; nothing grants the new branch's
			grant_permissions(user, moves, is_default, log)
	else:
		move_permissions(user, moves, log)
	if log:
		doc.db_set(LOG_FIELD, json.dumps(log), update_modified=False)
		doc.add_comment("Info", _("User {0}: access moved with the transfer. {1}").format(user, describe(log)))
	frappe.clear_cache(user=user)


def on_cancel(doc, _method=None):
	log = json.loads(doc.get(LOG_FIELD) or "[]")
	if not log:
		return
	for step in reversed(log):
		undo(step)
	doc.db_set(LOG_FIELD, None, update_modified=False)
	users = {step["user"] for step in log}
	for user in users:
		frappe.clear_cache(user=user)
	doc.add_comment("Info", _("User access moved back: the transfer was cancelled."))


# ── what the transfer moves ──────────────────────────────────────────────────────────────────────


def transfer_user(doc) -> str | None:
	"""The login that follows the employee: on the new Employee when the transfer created one."""
	employee = doc.get("new_employee_id") or doc.employee
	return frappe.db.get_value("Employee", employee, "user_id") or None


def transfer_moves(doc) -> dict:
	"""{User Permission doctype: (old value, new value)} for what the transfer changes."""
	moves = {}
	for row in doc.get("transfer_details") or []:
		allow = TRACKED_FIELDS.get(row.fieldname)
		if allow and row.current != row.new:
			moves[allow] = (row.current or None, row.new or None)
	if doc.new_company and doc.new_company != doc.company:
		moves["Company"] = (doc.company, doc.new_company)
	return moves


def user_rows(config, user) -> list:
	if not config or not frappe.db.exists(CONFIG, config):
		return []
	return [r for r in frappe.get_doc(CONFIG, config).user if r.user == user]


# ── a Branch Configuration row ──────────────────────────────────────────────────────────────────


def move_config_row(user, old_branch, new_branch, log):
	"""The User leaves the old branch's configuration and joins the new one's, as it was there."""
	old_cfg = frappe.get_doc(CONFIG, old_branch)
	rows = [r for r in old_cfg.user if r.user == user]
	role_profile = next((r.role_profile for r in rows if r.role_profile), None)
	is_default = int(any(r.is_default_branch for r in rows))
	old_cfg.set("user", [r for r in old_cfg.user if r.user != user])
	old_cfg.save(ignore_permissions=True)
	log.append({"user": user, "action": "config_remove", "config": old_branch,
		"role_profile": role_profile, "is_default_branch": is_default})

	if not new_branch or not frappe.db.exists(CONFIG, new_branch):
		return is_default
	new_cfg = frappe.get_doc(CONFIG, new_branch)
	existing = [r for r in new_cfg.user if r.user == user]
	if existing:
		# already on the new branch as well: it only takes over the default
		if is_default and not any(r.is_default_branch for r in existing):
			existing[0].is_default_branch = 1
			new_cfg.save(ignore_permissions=True)
			log.append({"user": user, "action": "config_default", "config": new_branch})
		return is_default
	new_cfg.append("user", {"user": user, "role_profile": role_profile, "is_default_branch": is_default})
	new_cfg.save(ignore_permissions=True)
	log.append({"user": user, "action": "config_add", "config": new_branch})
	return is_default


# ── User Permissions ─────────────────────────────────────────────────────────────────────────────


def move_permissions(user, moves, log):
	pairs = [(allow, old, new) for allow, (old, new) in moves.items()]
	if "Branch" in moves:
		old, new = moves["Branch"]
		pairs.append(("Letter Head", _branch_letter_head(old), _branch_letter_head(new)))
	for allow, old, new in pairs:
		if old and new and old != new and replace_permission(user, allow, old, new):
			log.append({"user": user, "action": "permission", "allow": allow, "old": old, "new": new})


def grant_permissions(user, moves, is_default, log):
	"""The new values the transfer names, as the User's own permissions (default when the branch was)."""
	pairs = [(allow, new) for allow, (_old, new) in moves.items()]
	if "Branch" in moves:
		pairs.append(("Letter Head", _branch_letter_head(moves["Branch"][1])))
	for allow, value in pairs:
		if not value or frappe.db.exists("User Permission", {"user": user, "allow": allow, "for_value": value}):
			continue
		frappe.get_doc({"doctype": "User Permission", "user": user, "allow": allow, "for_value": value,
			"apply_to_all_doctypes": 1, "is_default": is_default}).insert(ignore_permissions=True)
		log.append({"user": user, "action": "permission_add", "allow": allow, "new": value})


def replace_permission(user, allow, old, new) -> bool:
	"""The User's permissions on `old` now name `new`, default kept. False when the User had none."""
	names = frappe.get_all("User Permission", filters={"user": user, "allow": allow, "for_value": old}, pluck="name")
	for name in names:
		perm = frappe.get_doc("User Permission", name)
		duplicate = frappe.db.exists("User Permission", {"user": user, "allow": allow, "for_value": new,
			"applicable_for": perm.applicable_for, "name": ["!=", name]})
		if duplicate:
			if perm.is_default:
				frappe.db.set_value("User Permission", duplicate, "is_default", 1)
			perm.delete(ignore_permissions=True)
		else:
			perm.for_value = new
			perm.save(ignore_permissions=True)
	return bool(names)


# ── cancel ───────────────────────────────────────────────────────────────────────────────────────


def undo(step):
	user = step["user"]
	action = step["action"]
	if action == "permission":
		replace_permission(user, step["allow"], step["new"], step["old"])
	elif action == "permission_add":
		for name in frappe.get_all("User Permission", filters={"user": user, "allow": step["allow"],
				"for_value": step["new"]}, pluck="name"):
			frappe.delete_doc("User Permission", name, ignore_permissions=True)
	elif action == "config_add" and frappe.db.exists(CONFIG, step["config"]):
		cfg = frappe.get_doc(CONFIG, step["config"])
		cfg.set("user", [r for r in cfg.user if r.user != user])
		cfg.save(ignore_permissions=True)
	elif action == "config_default" and frappe.db.exists(CONFIG, step["config"]):
		cfg = frappe.get_doc(CONFIG, step["config"])
		for r in cfg.user:
			if r.user == user:
				r.is_default_branch = 0
		cfg.save(ignore_permissions=True)
	elif action == "config_remove" and frappe.db.exists(CONFIG, step["config"]):
		cfg = frappe.get_doc(CONFIG, step["config"])
		if not any(r.user == user for r in cfg.user):
			cfg.append("user", {"user": user, "role_profile": step.get("role_profile"),
				"is_default_branch": step.get("is_default_branch") or 0})
			cfg.save(ignore_permissions=True)


def describe(log) -> str:
	parts = []
	for step in log:
		if step["action"] == "config_remove":
			parts.append(_("removed from Branch Configuration {0}").format(step["config"]))
		elif step["action"] == "config_add":
			parts.append(_("added to Branch Configuration {0}").format(step["config"]))
		elif step["action"] == "config_default":
			parts.append(_("{0} made the default branch").format(step["config"]))
		elif step["action"] == "permission_add":
			parts.append(_("{0} {1} granted").format(step["allow"], step["new"]))
		else:
			parts.append(_("{0} {1} replaced by {2}").format(step["allow"], step["old"], step["new"]))
	return "; ".join(parts) + "."
