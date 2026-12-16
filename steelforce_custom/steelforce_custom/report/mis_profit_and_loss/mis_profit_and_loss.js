// apps/steelforce_custom/steelforce_custom/report/mis_profit_and_loss/mis_profit_and_loss.js
//
// The management profit and loss of a company with the vouchers other companies charged to its cost centres
// (steelforce_custom/backoffice/mis_profit_loss.py). Every amount drills into the vouchers behind it (MIS Profit and Loss Detail).

frappe.query_reports["MIS Profit and Loss"] = {
	filters: [
		steelforce_custom.backoffice.mis_pl.company_filter(),
		...steelforce_custom.backoffice.mis_pl.period_filters(),
		{
			fieldname: "periodicity",
			label: __("Periodicity"),
			fieldtype: "Select",
			options: ["Total", "Monthly", "Quarterly", "Half-Yearly", "Yearly"].join("\n"),
			default: "Total",
		},
		{
			fieldname: "comparison",
			label: __("Compare With"),
			fieldtype: "Select",
			options: ["None", "Previous Period", "Same Period Last Year"].join("\n"),
			default: "None",
			description: __("Needs Periodicity Total and Columns By Period."),
		},
		{
			fieldname: "accumulated_values",
			label: __("Accumulated Values"),
			fieldtype: "Check",
			default: 0,
			description: __("Each period column is the running total from the first day. Needs several periods."),
		},
		{
			fieldname: "columns_by",
			label: __("Columns By"),
			fieldtype: "Select",
			options: ["Period", "Cost Center"].join("\n"),
			default: "Period",
		},
		{
			fieldname: "detail",
			label: __("Detail"),
			fieldtype: "Select",
			options: ["Sections Only", "Sections and Accounts"].join("\n"),
			default: "Sections and Accounts",
		},
		{
			fieldname: "branch",
			label: __("Branch"),
			fieldtype: "MultiSelectList",
			get_data: (txt) => frappe.db.get_link_options("Branch", txt),
		},
		steelforce_custom.backoffice.mis_pl.based_on_filter(),
		steelforce_custom.backoffice.mis_pl.cost_center_filter(),
		steelforce_custom.backoffice.mis_pl.alternative_filter(),
		{
			fieldname: "show_percent",
			label: __("Show % of Revenue"),
			fieldtype: "Check",
			default: 0,
		},
		{
			fieldname: "show_zero_rows",
			label: __("Show Rows With No Movement"),
			fieldtype: "Check",
			default: 0,
		},
	],
	formatter: (value, row, column, data, default_formatter) =>
		steelforce_custom.backoffice.mis_pl.formatter(value, row, column, data, default_formatter),
	onload: (report) => steelforce_custom.backoffice.mis_pl.onload(report),
	tree: true,
	name_field: "label",
	initial_depth: 1,
};
