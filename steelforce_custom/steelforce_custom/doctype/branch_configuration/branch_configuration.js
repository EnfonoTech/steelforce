
// Copyright (c) 2026, Enfono and contributors
// For license information, please see license.txt

frappe.ui.form.on("Branch Configuration", {
	refresh(frm) {
		set_child_filters(frm);
		// the cash float is Finance's to change, with a reason -- see sf_trading/cash_deposit.py; the field and
		// the button exist only while Back Office Settings > Accounting and Reports > Branch Cash Banking is on
		frm.toggle_display("cash_float", !!frappe.boot.sf_cash_banking);
		if (frappe.boot.sf_cash_banking && !frm.is_new() && ["Accounts Manager", "Finance Manager", "System Manager"].some((r) => frappe.user.has_role(r))) {
			frm.add_custom_button(__("Set Cash Float"), () => {
				frappe.prompt(
					[
						{ fieldname: "cash_float", label: __("Cash Float"), fieldtype: "Currency", reqd: 1, default: frm.doc.cash_float },
						{ fieldname: "reason", label: __("Reason"), fieldtype: "Small Text", reqd: 1 },
					],
					(values) =>
						frappe.call({
							method: "steelforce_custom.backoffice.cash_deposit.set_cash_float",
							args: { branch_configuration: frm.doc.name, cash_float: values.cash_float, reason: values.reason },
							callback: (r) => {
								frappe.show_alert({ message: __("Cash Float set to {0}", [format_currency(r.message)]), indicator: "green" });
								frm.reload_doc();
							},
						}),
					__("Set Cash Float"),
					__("Save")
				);
			});
		}
	},
	company(frm) {
		set_child_filters(frm);

		// Clear warehouse + cost center + account fields when company changes
		// (they may belong to the old company)
		if (frm.doc.warehouse && frm.doc.warehouse.length) {
			frm.clear_table("warehouse");
			frm.refresh_field("warehouse");
		}
		if (frm.doc.cost_center && frm.doc.cost_center.length) {
			frm.clear_table("cost_center");
			frm.refresh_field("cost_center");
		}
		// MoPs are global, not company-bound — no need to clear on company change.
	}
});

function set_child_filters(frm) {
	frm.set_query("warehouse", "warehouse", function () {
		return {
			filters: {
				company: frm.doc.company,
				is_group: 0
			}
		};
	});

	frm.set_query("cost_center", "cost_center", function () {
		return {
			filters: {
				company: frm.doc.company,
				is_group: 0
			}
		};
	});

	frm.set_query("mode_of_payment", "mode_of_payment", function () {
		return { filters: { type: ["in", ["Cash", "Bank"]] } };
	});

	// Filter roles shown in user child table
	frm.set_query("role", "user", function () {
		return {
			filters: {
				name: ["in", ["Branch User", "Sales Manager", "Damage User", "Stock User"]]
			}
		};
	});
}