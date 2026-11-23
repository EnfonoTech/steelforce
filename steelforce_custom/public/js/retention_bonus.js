// The Branch Bonus Eligibility calculation sheet on the Retention Bonus -- see retention_bonus_sheet.py
frappe.ui.form.on("Retention Bonus", {
	refresh(frm) {
		show_bonus_sheet(frm, false);
	},
	employee(frm) {
		if (!frm.doc.employee || frm.doc.custom_bonus_branch) return;
		frappe.db.get_value("Employee", frm.doc.employee, "branch").then(({ message }) => {
			if (message && message.branch) frm.set_value("custom_bonus_branch", message.branch);
		});
	},
	custom_bonus_branch(frm) {
		show_bonus_sheet(frm, true);
	},
	custom_bonus_from_date(frm) {
		show_bonus_sheet(frm, true);
	},
	custom_bonus_to_date(frm) {
		show_bonus_sheet(frm, true);
	},
});

function show_bonus_sheet(frm, fill_amount) {
	const field = frm.get_field("custom_bonus_sheet");
	if (!field) return;
	const { company, custom_bonus_branch: branch, custom_bonus_from_date: from_date, custom_bonus_to_date: to_date } = frm.doc;
	if (!(company && branch && from_date && to_date)) {
		field.$wrapper.html(
			`<p class="text-muted">${__("Pick the Branch, From Date and To Date to see the calculation.")}</p>`
		);
		return;
	}
	field.$wrapper.html(`<p class="text-muted">${__("Calculating...")}</p>`);
	frappe.call({
		method: "steelforce_custom.backoffice.retention_bonus_sheet.get_sheet",
		args: { company, branch, from_date, to_date },
		callback({ message }) {
			if (!message) return;
			field.$wrapper.html(message.html || "");
			// a draft takes the branch share as its Bonus Amount; HR can still change it
			if (fill_amount && frm.doc.docstatus === 0 && message.branch_share) {
				frm.set_value("bonus_amount", message.branch_share);
			}
		},
	});
}
