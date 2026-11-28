// Copyright (c) 2026, Enfono Technologies and contributors
// For license information, please see license.txt

// ERPNext's own Trial Balance for Party filters (erpnext/accounts/report/trial_balance_for_party/
// trial_balance_for_party.js), under this report's name; the columns are netted in
// trial_balance_for_party_net.py. A party opens its General Ledger for the same account(s) and period,
// not the party's master.

// the party's General Ledger, with this report's company, period and account filter
function sf_party_general_ledger(party) {
	const report = frappe.query_report;
	const account = report.get_filter_value("account");
	frappe.route_options = {
		company: report.get_filter_value("company"),
		from_date: report.get_filter_value("from_date"),
		to_date: report.get_filter_value("to_date"),
		party_type: report.get_filter_value("party_type"),
		party: [party],
	};
	if (account && account.length) frappe.route_options.account = account;
	frappe.set_route("query-report", "General Ledger");
}

frappe.query_reports["Trial Balance for Party Net"] = {
	filters: [
		{
			fieldname: "company",
			label: __("Company"),
			fieldtype: "Link",
			options: "Company",
			default: frappe.defaults.get_user_default("Company"),
			reqd: 1,
		},
		{
			fieldname: "fiscal_year",
			label: __("Fiscal Year"),
			fieldtype: "Link",
			options: "Fiscal Year",
			default: erpnext.utils.get_fiscal_year(frappe.datetime.get_today()),
			reqd: 1,
			on_change: function (query_report) {
				var fiscal_year = query_report.get_values().fiscal_year;
				if (!fiscal_year) {
					return;
				}
				frappe.model.with_doc("Fiscal Year", fiscal_year, function (r) {
					var fy = frappe.model.get_doc("Fiscal Year", fiscal_year);
					frappe.query_report.set_filter_value({
						from_date: fy.year_start_date,
						to_date: fy.year_end_date,
					});
				});
			},
		},
		{
			fieldname: "from_date",
			label: __("From Date"),
			fieldtype: "Date",
			default: erpnext.utils.get_fiscal_year(frappe.datetime.get_today(), true)[1],
		},
		{
			fieldname: "to_date",
			label: __("To Date"),
			fieldtype: "Date",
			default: erpnext.utils.get_fiscal_year(frappe.datetime.get_today(), true)[2],
		},
		{
			fieldname: "party_type",
			label: __("Party Type"),
			fieldtype: "Link",
			options: "Party Type",
			default: "Customer",
			reqd: 1,
		},
		{
			fieldname: "party",
			label: __("Party"),
			fieldtype: "Dynamic Link",
			get_options: function () {
				var party_type = frappe.query_report.get_filter_value("party_type");
				var party = frappe.query_report.get_filter_value("party");
				if (party && !party_type) {
					frappe.throw(__("Please select Party Type first"));
				}
				return party_type;
			},
		},
		{
			fieldname: "account",
			label: __("Account"),
			fieldtype: "MultiSelectList",
			options: "Account",
			get_data: function (txt) {
				return frappe.db.get_link_options("Account", txt, {
					company: frappe.query_report.get_filter_value("company"),
				});
			},
		},
		{
			fieldname: "show_zero_values",
			label: __("Show zero values"),
			fieldtype: "Check",
		},
		{
			fieldname: "exclude_zero_balance_parties",
			label: __("Exclude Zero Balance Parties"),
			fieldtype: "Check",
			default: 1,
		},
	],

	formatter(value, row, column, data, default_formatter) {
		if (column.fieldname === "party") {
			// the Totals row carries a quoted label, not a party
			column.link_onclick =
				data && data.party && !String(data.party).startsWith("'")
					? "sf_party_general_ledger(" + JSON.stringify(data.party) + ")"
					: null;
		}
		return default_formatter(value, row, column, data);
	},
};
