// Copyright (c) 2026, Enfono Technologies and contributors
// For license information, please see license.txt

// DCR Report's own filters, with Close Day -- the report itself is DCR Report plus the branch's cash
// banking (dcr_report_with_deposits.py). Kept apart from DCR Report until it is approved.

function sf_dcrd_default_cost_center() {
	// User Permission first (marked default, or the only permitted one),
	// then the session default
	const perms = frappe.defaults.get_user_permissions();
	const cc = perms && perms["Cost Center"];
	if (cc && cc.length) {
		const def = cc.find(function (d) { return d.is_default; });
		if (def) return def.doc;
		if (cc.length === 1) return cc[0].doc;
	}
	return frappe.defaults.get_user_default("Cost Center") || "";
}

function sf_dcrd_cost_center_query() {
	const company = frappe.query_report.get_filter_value("company");
	return { filters: company ? { company: company } : {} };
}

frappe.query_reports["SF DCR Report with Deposits"] = {
	filters: [
		{
			fieldname: "from_date",
			label: __("From Date"),
			fieldtype: "Date",
			default: frappe.datetime.get_today(),
			reqd: 1,
		},
		{
			fieldname: "to_date",
			label: __("To Date"),
			fieldtype: "Date",
			default: frappe.datetime.get_today(),
			reqd: 1,
		},
		{
			fieldname: "company",
			label: __("Company"),
			fieldtype: "Link",
			options: "Company",
			default: frappe.defaults.get_user_default("Company"),
			reqd: 1,
		},
		{
			fieldname: "cost_center",
			label: __("Cost Center"),
			fieldtype: "Link",
			options: "Cost Center",
			default: sf_dcrd_default_cost_center(),
			get_query: sf_dcrd_cost_center_query,
		},
	],

	// Close Day keeps one branch's day and what it owes the bank -- see sf_trading/cash_deposit.py
	onload(report) {
		// off by default: Back Office Settings > Accounting and Reports > Branch Cash Banking
		if (!frappe.boot.sf_cash_banking) return;
		report.page.add_inner_button(__("Close Day"), () => {
			const f = report.get_filter_values();
			if (!f.cost_center || f.from_date !== f.to_date) {
				frappe.msgprint(__("Choose one branch (Cost Center) and one day (From Date = To Date) to close."));
				return;
			}
			frappe.confirm(__("Close the DCR of {0} for {1}?", [f.cost_center, frappe.datetime.str_to_user(f.to_date)]), () =>
				frappe.call({
					method: "steelforce_custom.backoffice.cash_deposit.close_day",
					args: { company: f.company, cost_center: f.cost_center, date: f.to_date },
					freeze: true,
					callback(r) {
						if (!r.message) return;
						frappe.show_alert({
							message: __("Closed as {0}: {1}", [r.message.name, __(r.message.status)]),
							indicator: "green",
						});
						report.refresh();
					},
				})
			);
		});
	},
};
