// Copyright (c) 2015, Frappe Technologies Pvt. Ltd. and Contributors
// License: GNU General Public License v3. See license.txt

// ERPNext's own Trial Balance filters and tree, unchanged (erpnext/accounts/report/trial_balance/
// trial_balance.js), under this report's name. Only the columns differ -- see trial_balance.py.
// A debtors or creditors account (a row the server gave a `party_type`) opens Trial Balance for
// Party Net for that account instead of the General Ledger.

// that account's parties, for this report's company and period
function sf_open_party_trial_balance(account, party_type) {
	const report = frappe.query_report;
	frappe.route_options = {
		company: report.get_filter_value("company"),
		fiscal_year: report.get_filter_value("fiscal_year"),
		from_date: report.get_filter_value("from_date"),
		to_date: report.get_filter_value("to_date"),
		party_type: party_type,
		account: [account],
	};
	frappe.set_route("query-report", "Trial Balance for Party Net");
}

frappe.query_reports["Trial-Balance"] = {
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
			fieldname: "cost_center",
			label: __("Cost Center"),
			fieldtype: "MultiSelectList",
			get_data: function (txt) {
				return frappe.db.get_link_options("Cost Center", txt, {
					company: frappe.query_report.get_filter_value("company"),
				});
			},
			options: "Cost Center",
		},
		{
			fieldname: "project",
			label: __("Project"),
			fieldtype: "MultiSelectList",
			get_data: function (txt) {
				return frappe.db.get_link_options("Project", txt, {
					company: frappe.query_report.get_filter_value("company"),
				});
			},
			options: "Project",
		},
		{
			fieldname: "finance_book",
			label: __("Finance Book"),
			fieldtype: "Link",
			options: "Finance Book",
		},
		{
			fieldname: "presentation_currency",
			label: __("Currency"),
			fieldtype: "Select",
			options: erpnext.get_presentation_currency_list(),
		},
		{
			fieldname: "with_period_closing_entry_for_opening",
			label: __("With Period Closing Entry For Opening Balances"),
			fieldtype: "Check",
			default: 1,
		},
		{
			fieldname: "with_period_closing_entry_for_current_period",
			label: __("Period Closing Entry For Current Period"),
			fieldtype: "Check",
			default: 1,
		},
		{
			fieldname: "show_zero_values",
			label: __("Show zero values"),
			fieldtype: "Check",
		},
		{
			fieldname: "exclude_zero_balance_accounts",
			label: __("Exclude Zero Balance Accounts"),
			fieldtype: "Check",
			default: 1,
		},
		{
			fieldname: "show_unclosed_fy_pl_balances",
			label: __("Show unclosed fiscal year's P&L balances"),
			fieldtype: "Check",
		},
		{
			fieldname: "include_default_book_entries",
			label: __("Include Default FB Entries"),
			fieldtype: "Check",
			default: 1,
		},
		{
			fieldname: "show_net_values",
			label: __("Show net values in opening and closing columns"),
			fieldtype: "Check",
			default: 1,
		},
		{
			fieldname: "show_group_accounts",
			label: __("Show Group Accounts"),
			fieldtype: "Check",
			default: 1,
		},
	],
	// core's formatter, except that it is handed a default_formatter which points a party account's
	// link at its parties before the link is drawn (core sets link_onclick to the General Ledger)
	formatter(value, row, column, data, default_formatter, filter) {
		const party_link = (v, r, col, d) => {
			if (d && d.party_type && col.fieldname === this.name_field) {
				col.link_onclick =
					"sf_open_party_trial_balance(" + JSON.stringify(d.account) + ", " + JSON.stringify(d.party_type) + ")";
			}
			return default_formatter(v, r, col, d);
		};
		return erpnext.financial_statements.formatter.call(this, value, row, column, data, party_link, filter);
	},
	tree: true,
	name_field: "account",
	parent_field: "parent_account",
	initial_depth: 3,
};

erpnext.utils.add_dimensions("Trial-Balance", 6);
