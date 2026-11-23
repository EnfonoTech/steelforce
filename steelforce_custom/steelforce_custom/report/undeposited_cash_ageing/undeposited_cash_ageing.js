// Copyright (c) 2026, Enfono Technologies and contributors
// For license information, please see license.txt

// DCR cash not banked yet, by age -- see sf_trading/cash_deposit.py.
frappe.query_reports["Undeposited Cash Ageing"] = {
	filters: [
		{
			fieldname: "company",
			label: __("Company"),
			fieldtype: "Link",
			options: "Company",
			default: frappe.defaults.get_user_default("Company"),
			reqd: 1,
		},
		{ fieldname: "as_on", label: __("As On"), fieldtype: "Date", default: frappe.datetime.get_today(), reqd: 1 },
		{
			fieldname: "cost_center",
			label: __("Branch (Cost Center)"),
			fieldtype: "Link",
			options: "Cost Center",
			get_query: () => ({ filters: { company: frappe.query_report.get_filter_value("company"), is_group: 0 } }),
		},
	],
};
