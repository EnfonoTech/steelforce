// Copyright (c) 2026, Enfono Technologies and contributors
// For license information, please see license.txt

// Till cash banked by a branch -- see sf_trading/cash_deposit.py. Get Pending Days fills the closed
// DCR days the branch still owes, each for what it owes; an amount that differs needs a reason.

frappe.ui.form.on("Branch Cash Deposit", {
	setup(frm) {
		const account = (account_type) => () => ({
			filters: { company: frm.doc.company, account_type: account_type, is_group: 0 },
		});
		frm.set_query("cash_account", account("Cash"));
		frm.set_query("bank_account", account("Bank"));
		frm.set_query("dcr_cash_close", "dates", () => ({
			filters: {
				company: frm.doc.company,
				cost_center: frm.doc.cost_center,
				status: ["not in", ["Deposited", "Excess", "Bank Confirmed"]],
			},
		}));
	},

	refresh(frm) {
		if (frm.doc.docstatus === 0) {
			frm.add_custom_button(__("Get Pending Days"), () => frm.trigger("get_pending_days"));
		}
	},

	cost_center(frm) {
		if (!frm.doc.company || !frm.doc.cost_center) return;
		frappe.call({
			method: "steelforce_custom.backoffice.cash_deposit.branch_cash_account",
			args: { company: frm.doc.company, cost_center: frm.doc.cost_center },
			callback: (r) => r.message && frm.set_value("cash_account", r.message),
		});
	},

	get_pending_days(frm) {
		if (!frm.doc.company || !frm.doc.cost_center) {
			frappe.msgprint(__("Choose the Company and the branch (Cost Center) first."));
			return;
		}
		frappe.call({
			method: "steelforce_custom.backoffice.cash_deposit.outstanding_days",
			args: { company: frm.doc.company, cost_center: frm.doc.cost_center },
			callback(r) {
				const days = r.message || [];
				if (!days.length) {
					frappe.msgprint(__("Nothing is waiting to be banked for this branch."));
					return;
				}
				frm.clear_table("dates");
				days.forEach((d) => frm.add_child("dates", Object.assign({ amount: d.amount_due, difference: 0 }, d)));
				frm.refresh_field("dates");
				frm.trigger("update_total");
			},
		});
	},

	update_total(frm) {
		frm.set_value("total_amount", (frm.doc.dates || []).reduce((sum, d) => sum + flt(d.amount), 0));
	},
});

frappe.ui.form.on("Branch Cash Deposit Date", {
	amount(frm, cdt, cdn) {
		const row = locals[cdt][cdn];
		frappe.model.set_value(cdt, cdn, "difference", flt(row.amount) - flt(row.amount_due));
		frm.trigger("update_total");
	},
	dates_remove(frm) {
		frm.trigger("update_total");
	},
});
