// Copyright (c) 2026, Enfono Technologies and contributors
// For license information, please see license.txt

// What one figure of Projected Cash Flow is made of -- opened from that report with its filters,
// the line and the month (blank month: the whole period). See projected_cash_flow_detail.py.

frappe.query_reports["Projected Cash Flow Detail"] = {
	filters: [
		{
			fieldname: "company",
			label: __("Company"),
			fieldtype: "Link",
			options: "Company",
			default: frappe.defaults.get_user_default("Company"),
			depends_on: "eval:!doc.consolidated",
		},
		{
			fieldname: "cost_center",
			label: __("Branch (Cost Center)"),
			fieldtype: "Link",
			options: "Cost Center",
			depends_on: "eval:!doc.consolidated",
		},
		{ fieldname: "consolidated", label: __("Consolidated"), fieldtype: "Check", default: 0 },
		{
			fieldname: "companies",
			label: __("Companies"),
			fieldtype: "MultiSelectList",
			depends_on: "eval:doc.consolidated",
			get_data: (txt) => frappe.db.get_link_options("Company", txt),
		},
		{ fieldname: "scenario", label: __("Scenario"), fieldtype: "Select", options: ["Base", "Best", "Worst"], default: "Base" },
		{ fieldname: "start_month", label: __("Start Month"), fieldtype: "Date", default: frappe.datetime.month_start(), reqd: 1 },
		{
			fieldname: "horizon",
			label: __("Horizon (Months)"),
			fieldtype: "Select",
			options: ["3", "4", "5", "6", "7", "8", "9", "10", "11", "12"],
			default: "6",
			reqd: 1,
		},
		{
			fieldname: "line",
			label: __("Line"),
			fieldtype: "Select",
			options: [
				"",
				"Opening balance",
				"Inflows",
				"Expected cash sales",
				"Expected collections",
				"Outflows",
				"Expected purchases",
				"Existing supplier payables",
				"Fixed expenses",
			],
		},
		{ fieldname: "sub_line", label: __("Sub-line"), fieldtype: "Data" },
		{ fieldname: "month", label: __("Month (0 = start)"), fieldtype: "Data" },
	],
};
