// apps/steelforce_custom/steelforce_custom/report/mis_profit_and_loss_detail/mis_profit_and_loss_detail.js
//
// The vouchers behind a figure of the MIS Profit and Loss (steelforce_custom/backoffice/mis_profit_loss_detail.py). Opened by
// clicking a figure, which fills in the section, the dates, the origin, the account and the cost centre; or run
// on its own. A voucher's number opens the voucher.

frappe.query_reports["MIS Profit and Loss Detail"] = {
	filters: [
		steelforce_custom.backoffice.mis_pl.company_filter(),
		...steelforce_custom.backoffice.mis_pl.period_filters(),
		{
			fieldname: "line",
			label: __("Section or Subtotal"),
			fieldtype: "Data",
			description: __("As named on the profit and loss, for example Operating expenses or Gross profit. Blank: the whole profit."),
		},
		{
			fieldname: "origin",
			label: __("Origin"),
			fieldtype: "Select",
			options: ["", "Own books", "Charged in", "Charged out"].join("\n"),
		},
		{
			fieldname: "source_company",
			label: __("Source Company"),
			fieldtype: "Link",
			options: "Company",
			description: __("For charged in: the company that posted it. For charged out: the company it was charged to."),
		},
		{
			fieldname: "group_by",
			label: __("Group By"),
			fieldtype: "Select",
			options: ["Voucher Type", "Account", "Company", "Origin", "Party", "Month", "Vouchers", "Transactions"].join("\n"),
			default: "Voucher Type",
		},
		{
			fieldname: "account",
			label: __("Account"),
			fieldtype: "MultiSelectList",
			get_data: (txt) => frappe.db.get_link_options("Account", txt, { is_group: 0 }),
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
	],
	formatter: (value, row, column, data, default_formatter) =>
		steelforce_custom.backoffice.mis_pl.detail_formatter(value, row, column, data, default_formatter),
	onload: (report) => steelforce_custom.backoffice.mis_pl.detail_onload(report),
	tree: true,
	name_field: "label",
	initial_depth: 0,
};
