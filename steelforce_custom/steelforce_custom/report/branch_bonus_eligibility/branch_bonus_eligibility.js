// Copyright (c) 2026, Enfono Technologies and contributors
// For license information, please see license.txt

frappe.query_reports["Branch Bonus Eligibility"] = {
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
			fieldname: "from_date",
			label: __("From Date"),
			fieldtype: "Date",
			default: frappe.datetime.month_start(),
			reqd: 1,
		},
		{ fieldname: "to_date", label: __("To Date"), fieldtype: "Date", default: frappe.datetime.month_end(), reqd: 1 },
		{ fieldname: "branch", label: __("Branch"), fieldtype: "Link", options: "Branch" },
		{
			fieldname: "outdoor_sales_persons",
			label: __("Outdoor Sales Persons"),
			fieldtype: "MultiSelectList",
			description: __(
				"Their sales are outdoor sales: taken out of eligible sales and revenue allowed. Blank: every Sales Person of the Outdoor type."
			),
			get_data(txt) {
				// only the Outdoor sales persons: a Branch seller's sales always stay in the branch's sales
				return frappe.db.get_link_options("Sales Person", txt, {
					is_group: 0,
					custom_sales_person_type: "Outdoor",
				});
			},
		},
		{
			fieldname: "collection_days",
			label: __("Collected Within (Days)"),
			fieldtype: "Int",
			default: 60,
			description: __("A credit sale counts only for the money collected within this many days of the invoice."),
		},
		{
			// a Select, not a Check: an unticked Check never reaches the server
			fieldname: "view",
			label: __("View"),
			fieldtype: "Select",
			options: ["Branch Summary", "Calculation Sheet"].join("\n"),
			default: "Branch Summary",
			reqd: 1,
			description: __("Calculation Sheet: one branch, line by line. Pick a Branch."),
		},
	],
	// a Branch Summary figure opens the invoices behind it (Branch Bonus Eligibility Detail); the branch opens
	// its Calculation Sheet, whose lines open their invoices in turn
	formatter(value, row, column, data, default_formatter) {
		const link = data && sf_bonus_link(data, column);
		// Target achieved % / Bonus %: the figure sits in the Amount cell, apart from its label
		if (data && data.percent && column.fieldname === "amount") {
			value = `<div style="text-align: right">${frappe.utils.escape_html(data.percent)}</div>`;
		} else if (link && column.fieldname === "branch") {
			// the branch opens its Calculation Sheet, not the Branch record the Link column would open
			value = frappe.utils.escape_html(data.branch);
		} else {
			value = default_formatter(value, row, column, data);
		}
		// an Arabic currency symbol before the figure flips the cell in the PDF: keep figures left-to-right
		if (data && column.fieldname !== "line" && column.fieldname !== "branch") {
			value = `<span dir="ltr" style="unicode-bidi: isolate">${value}</span>`;
		}
		if (data && data.bold) value = `<b>${value}</b>`;
		if (link) value = `<a href="${frappe.utils.escape_html(link)}" target="_blank" style="color: inherit">${value}</a>`;
		return value;
	},
};

// the Detail report's Line filter shows these labels (DETAIL_LINES / TOTAL_LABELS in the Python)
const SF_BONUS_LINE_LABELS = {
	net_sales: "Net sales",
	eligible_sales: "Eligible sales",
	revenue_allowed: "Revenue allowed for bonus",
	cash_sales: "Cash sales",
	credit_sales: "Credit sales",
	credit_not_collected: "Credit sales not collected",
	credit_pending: "Credit sales pending",
	ic_cash: "Intercompany cash sales",
	ic_credit: "Intercompany credit sales",
	cash_returns: "Cash sales return",
	credit_returns: "Credit sales return",
	ic_returns: "Intercompany returns",
	outdoor_total: "Outdoor sales",
	outdoor_cash: "Outdoor sales cash",
	credit_collected: "Cash collected on credit sales",
};
const SF_BONUS_SUMMARY_LINES = ["net_sales", "outdoor_total", "eligible_sales", "revenue_allowed"];

function sf_bonus_link(data, column) {
	const filters = frappe.query_report.get_filter_values() || {};
	const base = {
		company: filters.company,
		from_date: filters.from_date,
		to_date: filters.to_date,
		collection_days: filters.collection_days,
	};
	if (filters.outdoor_sales_persons && filters.outdoor_sales_persons.length) {
		base.outdoor_sales_persons = JSON.stringify(filters.outdoor_sales_persons);
	}
	let route, args;
	if (!data.line_key && column.fieldname === "branch" && data.branch) {
		route = "Branch Bonus Eligibility";
		args = Object.assign({}, base, { branch: data.branch, view: "Calculation Sheet" });
	} else if (!data.line_key && SF_BONUS_SUMMARY_LINES.includes(column.fieldname) && data.branch) {
		route = "Branch Bonus Eligibility Detail";
		args = Object.assign({}, base, { branch: data.branch, line: SF_BONUS_LINE_LABELS[column.fieldname] });
	} else if (data.line_key && column.fieldname === "amount" && data.amount) {
		route = "Branch Bonus Eligibility Detail";
		args = Object.assign({}, base, { branch: data.branch, line: SF_BONUS_LINE_LABELS[data.line_key] });
		if (data.sales_person) args.sales_person = data.sales_person;
	} else {
		return null;
	}
	const params = new URLSearchParams();
	Object.entries(args).forEach(([k, v]) => v !== undefined && v !== null && v !== "" && params.set(k, v));
	return `/app/query-report/${encodeURIComponent(route)}?${params.toString()}`;
}
