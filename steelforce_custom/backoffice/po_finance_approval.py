# steelforce_custom/backoffice/po_finance_approval.py
"""Finance approval of a Purchase Order: when an order goes to Pending Finance and who approves it there.

The rules are records of PO Finance Approval Rule. A rule names its conditions -- the order is Over Maximum
Reorder Level (auto_reorder.py), its Grand Total is above an amount, its company, its branch -- and its approver,
a Role or a User. On every save of an order that has not reached Pending Finance, the first enabled rule that
matches it (lowest Priority) is stamped on the order (`custom_finance_rule`); none matching leaves it blank. An
order already at Pending Finance keeps its rule, so a rule changed meanwhile never strands it.

The Purchase Order Approval workflow (a PM Workflow) routes on that field: Pending -> Approve goes to Pending
Finance when the order carries a rule, straight to Approved when it does not, and at Pending Finance each rule
has its own Approve / Reject for its own approver. Those Pending Finance steps are rebuilt from the rules
whenever one is saved, renamed or deleted (`sync_workflow`); every other step of the workflow is left alone.

Back Office Settings > Finance Approval for Purchase Orders switches it all off: no rule is stamped, and every
order goes from Pending straight to Approved. A switch nobody set is ON.
"""

import frappe
from frappe import _
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields
from frappe.utils import cint, flt

from steelforce_custom.backoffice import switches

RULE = "PO Finance Approval Rule"
RULE_FIELD = "custom_finance_rule"
SWITCH = "po_finance_approval"
PO_WORKFLOW = "Purchase Order Approval"
FINANCE_STATE = "Pending Finance"
OVER_MAX = "custom_over_max_reorder"

#: Pending -> Approve: to Pending Finance when the order carries a rule, else straight to Approved
NEEDS_FINANCE = 'doc.get("%s")' % RULE_FIELD
NO_FINANCE = 'not doc.get("%s")' % RULE_FIELD
#: the conditions the first version routed on, replaced by the two above
OLD_NEEDS = 'doc.get("%s")' % OVER_MAX
OLD_NO = 'not doc.get("%s")' % OVER_MAX


def is_enabled() -> bool:
	return switches.is_on(SWITCH)


def ensure_custom_fields():
	"""after_migrate: the rule an order was routed to Finance under."""
	create_custom_fields(
		{
			"Purchase Order": [
				{
					"fieldname": RULE_FIELD,
					"label": "Finance Approval Rule",
					"fieldtype": "Link",
					"options": RULE,
					"insert_after": OVER_MAX,
					"read_only": 1,
					"no_copy": 1,
					"allow_on_submit": 1,
					"description": "The PO Finance Approval Rule that sends this order to Pending Finance, and names who approves it there.",
				}
			]
		},
		ignore_validate=True,
		update=True,
	)


# ── Which rule an order falls under ─────────────────────────────────────────────────────────────────


def matches(rule, doc) -> bool:
	"""Does the order meet every condition the rule sets?"""
	if rule.company and rule.company != doc.get("company"):
		return False
	if rule.branch and rule.branch != doc.get("branch"):
		return False
	if cint(rule.over_max_reorder) and not cint(doc.get(OVER_MAX)):
		return False
	if flt(rule.grand_total_above) and flt(doc.get("base_grand_total")) <= flt(rule.grand_total_above):
		return False
	return bool(cint(rule.over_max_reorder) or flt(rule.grand_total_above))


def rule_for(doc) -> str | None:
	"""The first enabled rule (lowest Priority) the order meets, or None."""
	if not frappe.db.table_exists(RULE):
		return None
	for rule in frappe.get_all(RULE, filters={"enabled": 1},
			fields=["name", "company", "branch", "over_max_reorder", "grand_total_above"],
			order_by="priority asc, name asc"):
		if matches(rule, doc):
			return rule.name
	return None


def set_finance_rule(doc, _method=None):
	"""Purchase Order validate (after the Over Maximum flag is set): stamp the rule that sends it to Finance."""
	if not doc.meta.has_field(RULE_FIELD):
		return
	# an order already handed to Finance is decided under the rule it went there with
	if doc.get("workflow_state") == FINANCE_STATE and doc.get(RULE_FIELD):
		return
	rule = rule_for(doc) if is_enabled() else None
	before = doc.get_doc_before_save() if not doc.is_new() else None
	doc.set(RULE_FIELD, rule)
	if rule and not (before and before.get(RULE_FIELD) == rule):
		approver = frappe.db.get_value(RULE, rule, "approver")
		frappe.msgprint(
			_("This order needs Finance approval ({0}) by {1}.").format(frappe.bold(rule), frappe.bold(approver)),
			title=_("Finance Approval"),
			indicator="orange",
		)


# ── The workflow ────────────────────────────────────────────────────────────────────────────────────


def _swap(condition, old, new):
	return (condition or "").replace(old, new)


def sync_workflow() -> bool:
	"""Rebuild the Pending Finance steps of the Purchase Order Approval workflow from the rules: the hand-over
	from Pending, and each enabled rule's Approve / Reject for its own approver. Nothing else is touched. A site
	without the workflow, or without a Pending -> Approved approval to hand over from, is left as it is."""
	if not frappe.db.exists("PM Workflow", PO_WORKFLOW):
		return False
	workflow = frappe.get_doc("PM Workflow", PO_WORKFLOW)

	plain = [t for t in workflow.transitions
		if t.state == "Pending" and t.action == "Approve" and t.next_state == "Approved"]
	if not plain:
		frappe.logger("steelforce_custom").warning("%s has no plain Pending -> Approved approval to hand over from; left alone", PO_WORKFLOW)
		return False

	from steelforce_custom.backoffice.approval_routing import _ensure_masters, _state

	# the plain approval: for an order that does not go to Finance
	for t in plain:
		condition = _swap(t.condition, OLD_NO, NO_FINANCE)
		if NO_FINANCE not in condition:
			condition = _and(condition, NO_FINANCE)
		t.condition = condition

	# the hand-over to Finance, one per plain approval, for the same approver
	handovers = []
	for t in workflow.transitions:
		if t.state == "Pending" and t.action == "Approve" and t.next_state == FINANCE_STATE:
			t.condition = _swap(t.condition, OLD_NEEDS, NEEDS_FINANCE)
			handovers.append(t)
	if not handovers:
		for t in plain:
			row = {f: t.get(f) for f in ("approver_type", "allowed", "allow_self_approval",
				"use_approver_matrix", "matrix_level", "matrix_fallback_role", "company")}
			row.update(state="Pending", action="Approve", next_state=FINANCE_STATE,
				condition=_swap(t.condition, NO_FINANCE, NEEDS_FINANCE))
			workflow.append("transitions", row)

	# the steps at Pending Finance: one Approve and one Reject per enabled rule
	workflow.transitions = [t for t in workflow.transitions if t.state != FINANCE_STATE]
	rules = frappe.get_all("PO Finance Approval Rule", filters={"enabled": 1},
		fields=["name", "approver_type", "approver", "allow_self_approval"], order_by="priority asc, name asc") \
		if frappe.db.table_exists("PO Finance Approval Rule") else []
	steps = []
	for rule in rules:
		condition = '%s == %r' % (NEEDS_FINANCE, rule.name)
		for action, next_state in (("Approve", "Approved"), ("Reject", "Rejected")):
			steps.append({"state": FINANCE_STATE, "action": action, "next_state": next_state,
				"approver_type": rule.approver_type, "allowed": rule.approver,
				"allow_self_approval": cint(rule.allow_self_approval), "condition": condition})

	if not any(s.state == FINANCE_STATE for s in workflow.states):
		role = next((r.approver for r in rules if r.approver_type == "Role"), "Finance Manager")
		_ensure_masters({"states": [_state(FINANCE_STATE, 0, role)], "transitions": []})
		workflow.append("states", _state(FINANCE_STATE, 0, role))
	for step in steps:
		workflow.append("transitions", step)
	# rows were taken out and added: number them again, so the table reads 1, 2, 3 ... with no gap or repeat
	for idx, row in enumerate(workflow.transitions, start=1):
		row.idx = idx
	workflow.save(ignore_permissions=True)
	frappe.clear_cache(doctype="Purchase Order")
	return True


def _and(current, extra) -> str:
	return "(%s) and %s" % (current, extra) if (current or "").strip() else extra
