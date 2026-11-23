// Copyright (c) 2026, Enfono Technologies and contributors
// For license information, please see license.txt

// The invoices behind a figure of Branch Bonus Eligibility -- opened from that report with its filters, the
// branch and the line. See branch_bonus_eligibility_detail.py.

frappe.query_reports["Branch Bonus Eligibility Detail"] = {
	filters: [
		{
			fieldname: "company",
			label: __("Company"),
			fieldtype: "Link",
			options: "Company",
			default: frappe.defaults.get_user_default("Company"),
			reqd: 1,
		},
		{ fieldname: "from_date", label: __("From Date"), fieldtype: "Date", default: frappe.datetime.month_start(), reqd: 1 },
		{ fieldname: "to_date", label: __("To Date"), fieldtype: "Date", default: frappe.datetime.month_end(), reqd: 1 },
		{ fieldname: "branch", label: __("Branch"), fieldtype: "Link", options: "Branch" },
		{
			fieldname: "line",
			label: __("Line"),
			fieldtype: "Select",
			options: [
				"",
				"Net sales",
				"Eligible sales",
				"Revenue allowed for bonus",
				"Cash sales",
				"Credit sales",
				"Credit sales not collected",
				"Credit sales pending",
				"Intercompany cash sales",
				"Intercompany credit sales",
				"Cash sales return",
				"Credit sales return",
				"Intercompany returns",
				"Outdoor sales",
				"Outdoor sales cash",
				"Cash collected on credit sales",
			].join("\n"),
		},
		{
			fieldname: "sales_person",
			label: __("Sales Person"),
			fieldtype: "Link",
			options: "Sales Person",
			get_query: () => ({ filters: { is_group: 0 } }),
		},
		{
			fieldname: "sales_person_type",
			label: __("Sales Person Type"),
			fieldtype: "Select",
			options: ["", "Branch", "Outdoor"].join("\n"),
		},
		{
			fieldname: "outdoor_sales_persons",
			label: __("Outdoor Sales Persons"),
			fieldtype: "MultiSelectList",
			description: __("Blank: every Sales Person of the Outdoor type."),
			get_data: (txt) =>
				frappe.db.get_link_options("Sales Person", txt, { is_group: 0, custom_sales_person_type: "Outdoor" }),
		},
		{ fieldname: "collection_days", label: __("Collected Within (Days)"), fieldtype: "Int", default: 60 },
	],
	formatter(value, row, column, data, default_formatter) {
		// the Total row carries only the totals: an empty cell stays empty, not 0.000
		if (data && data.bold && (data[column.fieldname] === undefined || data[column.fieldname] === null)) return "";
		value = default_formatter(value, row, column, data);
		if (data && column.fieldtype === "Currency") value = `<span dir="ltr" style="unicode-bidi: isolate">${value}</span>`;
		if (data && data.bold) value = `<b>${value}</b>`;
		return value;
	},
};
