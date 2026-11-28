# steelforce_custom/backoffice/financial_report_links.py
"""Trial-Balance (the Net Trial Balance) and Trial Balance for Party Net under Financial Statements on erpnext's Financial
Reports workspace, right after the Trial Balance they reshape.

Run from after_migrate rather than shipped as a fixture: erpnext re-syncs its own workspaces on
migrate and would drop a hand-added link, so this re-adds them every time and skips whatever is
already there (see payment_unreconciliation.ensure_workspace_links for the same reason).
"""

import frappe

WORKSPACE = "Financial Reports"
CARD = "Financial Statements"
AFTER = "Trial Balance"
REPORTS = ("Trial-Balance", "Trial Balance for Party Net")


def ensure_workspace_links():
	if not frappe.db.exists("Workspace", WORKSPACE):
		return
	try:
		ws = frappe.get_doc("Workspace", WORKSPACE)
		rows = list(ws.links)
		# a card is its Card Break and the Link rows up to the next Card Break
		start = next((i for i, row in enumerate(rows) if row.type == "Card Break" and row.label == CARD), None)
		if start is None:
			return
		end = next((i for i in range(start + 1, len(rows)) if rows[i].type == "Card Break"), len(rows))
		missing = [r for r in REPORTS if not any(row.link_to == r for row in rows[start + 1:end])]
		if not missing:
			return
		# after the Trial Balance, or at the end of the card if it has none
		at = next((i + 1 for i in range(start + 1, end) if rows[i].link_to == AFTER), end)
		added = [ws.append("links", {"type": "Link", "label": r, "link_type": "Report", "link_to": r,
			"is_query_report": 1}) for r in missing]
		ws.links = rows[:at] + added + rows[at:]
		for idx, row in enumerate(ws.links, 1):
			row.idx = idx
		rows[start].link_count = (end - start - 1) + len(added)
		ws.save(ignore_permissions=True)
	except Exception:
		frappe.log_error(frappe.get_traceback(), f"sf_trading: could not add the trial balance links to {WORKSPACE}")
