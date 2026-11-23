// steelforce_custom/steelforce_custom/doctype/sf_master_change_request/sf_master_change_request.js
// A change request (sf_trading/master_change.py) is approved or rejected in the PM Approvals inbox, or from the
// form's PM Actions by the master's approver. This adds Approve / Reject for the System Manager (who PM does not
// offer it to) and Withdraw for the person who asked.

frappe.ui.form.on("SF Master Change Request", {
	refresh(frm) {
		if (frm.is_new()) return;
		if (frm.doc.master_name) {
			frm.add_custom_button(__("Open {0}", [__(frm.doc.master_doctype)]), () =>
				frappe.set_route("Form", frm.doc.master_doctype, frm.doc.master_name));
		}
		if (frm.doc.status !== "Pending") return;
		frappe.call({
			method: "steelforce_custom.backoffice.master_change.request_state",
			args: { name: frm.doc.name },
			callback(r) {
				const state = r.message || {};
				const what = frm.doc.request_type === "Create"
					? __("Approving creates {0} {1} now.", [__(frm.doc.master_doctype), frm.doc.master_title || ""])
					: __("Approving applies this change to {0} {1} now.", [__(frm.doc.master_doctype), frm.doc.master_name]);
				if (state.can_decide && !state.via_pm) {
					frm.page.set_primary_action(__("Approve"), () => decide(frm, "Approve"));
					frm.add_custom_button(__("Reject"), () => decide(frm, "Reject"));
					frm.set_intro(what, "orange");
				} else if (state.can_decide) {
					frm.set_intro(what + " " + __("Approve or Reject it from the Actions menu or the Approvals page."), "orange");
				} else {
					// who can act now: each approver role and the people holding it
				const who = (state.with || []).map((w) => {
					const names = (w.users || []).length
						? w.users.map((u) => frappe.utils.escape_html(u.full_name)).join(", ")
						: __("nobody holds it");
					return `${frappe.utils.escape_html(__(w.role))} (${names})`;
				}).join(" / ");
				frm.set_intro(__("Waiting for {0}.", [who || state.approvers || ""]), "orange");
				}
				if (state.can_withdraw) {
					frm.add_custom_button(__("Withdraw"), () => decide(frm, "Withdraw"));
				}
			},
		});
	},
});

function decide(frm, action) {
	const run = (note) => frappe.call({
		method: action === "Withdraw" ? "steelforce_custom.backoffice.master_change.withdraw" : "steelforce_custom.backoffice.master_change.decide",
		args: action === "Withdraw" ? { name: frm.doc.name, note } : { name: frm.doc.name, action, note },
		freeze: true,
		callback() { frm.reload_doc(); },
	});
	if (action === "Approve") return run("");
	frappe.prompt(
		{ fieldname: "note", fieldtype: "Small Text", label: action === "Reject" ? __("Reason for rejecting") : __("Note"), reqd: action === "Reject" ? 1 : 0 },
		(values) => run(values.note),
		action === "Reject" ? __("Reject this change") : __("Withdraw this request"),
		__(action)
	);
}
