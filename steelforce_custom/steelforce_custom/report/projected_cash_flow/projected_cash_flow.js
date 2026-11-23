// Copyright (c) 2026, Enfono Technologies and contributors
// For license information, please see license.txt

// Expected cash in and out, month by month -- see projected_cash_flow.py. Every figure opens Projected
// Cash Flow Detail for its line and month; a closing balance under the minimum cash balance is red.

const SF_CFP_DETAIL = "Projected Cash Flow Detail";

// the Detail report's address for one cell: this report's filters, the row's line and the column's month
function sf_cfp_detail_url(row, fieldname) {
	const match = /^(base|best|worst)_(\d+|total)$/.exec(fieldname);
	if (!match || !row.line) return null;
	const filters = Object.assign({}, frappe.query_report.get_filter_values(), {
		scenario: match[1].charAt(0).toUpperCase() + match[1].slice(1),
		line: row.line,
		sub_line: row.sub_line || "",
		month: match[2] === "total" ? "" : match[2],
	});
	const params = new URLSearchParams();
	Object.entries(filters).forEach(([key, value]) => {
		if (value === undefined || value === null || value === "" || (Array.isArray(value) && !value.length)) return;
		params.set(key, Array.isArray(value) ? JSON.stringify(value) : value);
	});
	return `/app/query-report/${encodeURIComponent(SF_CFP_DETAIL)}?${params.toString()}`;
}

frappe.query_reports["Projected Cash Flow"] = {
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
			get_query: () => ({ filters: { company: frappe.query_report.get_filter_value("company") } }),
		},
		{ fieldname: "consolidated", label: __("Consolidated"), fieldtype: "Check", default: 0 },
		{
			fieldname: "companies",
			label: __("Companies"),
			fieldtype: "MultiSelectList",
			depends_on: "eval:doc.consolidated",
			get_data: (txt) => frappe.db.get_link_options("Company", txt),
		},
		{
			fieldname: "scenario",
			label: __("Scenario"),
			fieldtype: "MultiSelectList",
			default: ["Base"],
			get_data: (txt) =>
				["Base", "Best", "Worst"]
					.filter((s) => !txt || s.toLowerCase().includes(txt.toLowerCase()))
					.map((s) => ({ value: s, description: "" })),
		},
		{
			fieldname: "start_month",
			label: __("Start Month"),
			fieldtype: "Date",
			default: frappe.datetime.month_start(),
			reqd: 1,
		},
		{
			fieldname: "horizon",
			label: __("Horizon (Months)"),
			fieldtype: "Select",
			options: ["3", "4", "5", "6", "7", "8", "9", "10", "11", "12"],
			default: "6",
			reqd: 1,
		},
		{ fieldname: "show_actuals", label: __("Actual vs Projected"), fieldtype: "Check", default: 1 },
	],
	tree: true,
	name_field: "key",
	parent_field: "parent",
	initial_depth: 2,
	onload(report) {
		// a multi-select filter does not always show its default on first open (a link with other filters in the
		// URL skips it): name the scenario the report runs on anyway
		const picked = report.get_filter_value("scenario");
		if (!picked || !picked.length) report.set_filter_value("scenario", ["Base"]);
	},

	formatter(value, row, column, data, default_formatter) {
		// a cell with no figure stays blank: Actual / Variance are kept on the total rows only, and a heading row
		// has no figure of its own -- a 0.000 there would read as "nothing happened"
		if (data && column.fieldname !== "label" && data[column.fieldname] === undefined) return "";
		value = default_formatter(value, row, column, data);
		if (!data || column.fieldname === "label") {
			return data && data.indent === 0 ? `<b>${value}</b>` : value;
		}
		if (data.kind === "closing" && data["shortfall_" + column.fieldname]) {
			value = `<span style="color: var(--red-600); font-weight: 700">${value}</span>`;
		} else if (data.indent === 0 && data[column.fieldname] !== undefined) {
			value = `<b>${value}</b>`;
		}
		const url = data[column.fieldname] ? sf_cfp_detail_url(data, column.fieldname) : null;
		return url ? `<a href="${frappe.utils.escape_html(url)}" style="color: inherit">${value}</a>` : value;
	},
};
