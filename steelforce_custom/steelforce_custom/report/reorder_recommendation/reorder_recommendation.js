// apps/steelforce_custom/steelforce_custom/report/reorder_recommendation/reorder_recommendation.js

const SF_ACTION_COLOURS = {
	"Out of Stock": "#b71c1c",
	"Order Now": "#c62828",
	"Below Level": "#ef6c00",
	Watch: "#f9a825",
	OK: "#2e7d32",
	Overstocked: "#6a1b9a",
	"Dead Stock": "#455a64",
	"No Demand": "#90a4ae",
};

// What a filter or a column heading says when the pointer rests on it. Report filters show their label
// only as a placeholder, which is gone once a value is in (a bare 7, 30 or 85% says nothing), so the
// meaning lives in a tooltip here and, in full, in the key under the filters (the report's message).
// Column headings take theirs from the "help" the report puts on each column.
function sf_filter_tooltip(df) {
	return df.description ? `${df.label}: ${df.description}` : df.label;
}

// The explanation for one column heading, or "" when it has none. `index` is the datatable's own
// column index, which also counts its serial-number column, so the column is found through the
// datatable rather than by position in the report's column list.
function sf_column_help(report, index) {
	const datatable = report.datatable;
	if (!datatable) return "";
	const column = datatable.getColumns().find((c) => String(c.colIndex) === String(index));
	if (!column) return "";
	const own = (report.columns || []).find((c) => c.fieldname === column.id);
	const raw = ((report.raw_data && report.raw_data.columns) || []).find(
		(c) => c && c.fieldname === column.id
	);
	return (own && own.help) || (raw && raw.help) || column.help || "";
}

frappe.query_reports["Reorder Recommendation"] = {
	onload: function (report) {
		// filters: richer tooltip than Frappe's own (the bare label)
		for (const df of frappe.query_reports["Reorder Recommendation"].filters) {
			const field = report.page.fields_dict[df.fieldname];
			if (!field || !df.description) continue;
			// Frappe already made the wrapper a Bootstrap tooltip, which keeps its text in
			// data-original-title and leaves title empty
			$(field.wrapper)
				.attr("data-original-title", sf_filter_tooltip(df))
				.attr("title", "");
		}

		// headings: the datatable is rebuilt on every refresh, so listen on the page and read the
		// heading under the pointer when it is touched
		$(report.page.main)
			.off("mouseover.sf_reorder_help")
			.on("mouseover.sf_reorder_help", ".dt-cell--header", function () {
				if (this.title) return;
				const text = sf_column_help(frappe.query_report, $(this).attr("data-col-index"));
				if (text) this.title = text;
			});
	},

	filters: [
		{
			fieldname: "company",
			label: __("Company"),
			fieldtype: "Link",
			options: "Company",
			reqd: 1,
			default: frappe.defaults.get_user_default("Company"),
			description: __("Whose stock and sales are read"),
		},
		{
			fieldname: "from_date",
			label: __("From Date"),
			fieldtype: "Date",
			reqd: 1,
			// three months reads the season the business is actually in
			default: frappe.datetime.add_months(frappe.datetime.get_today(), -3),
			description: __("First day of the period the sales are read from"),
		},
		{
			fieldname: "to_date",
			label: __("To Date"),
			fieldtype: "Date",
			reqd: 1,
			default: frappe.datetime.get_today(),
			description: __("Last day of that period. Stock shown is always as of today"),
		},
		{
			fieldname: "warehouse",
			label: __("Warehouse"),
			fieldtype: "Link",
			options: "Warehouse",
			description: __("Blank is every warehouse. A group warehouse includes all beneath it"),
			// a group warehouse covers everything beneath it
			get_query: function () {
				return {
					filters: { company: frappe.query_report.get_filter_value("company") },
				};
			},
		},
		{
			fieldname: "item_group",
			label: __("Item Group"),
			fieldtype: "Link",
			options: "Item Group",
			description: __("Blank is every group. A parent group includes its sub-groups"),
		},
		{
			fieldname: "item_code",
			label: __("Item"),
			fieldtype: "Link",
			options: "Item",
			description: __("Look at one item only"),
			get_query: function () {
				return { filters: { is_stock_item: 1 } };
			},
		},
		{
			fieldname: "lead_time_days",
			label: __("Default Lead Time (Days)"),
			fieldtype: "Int",
			default: 7,
			description: __(
				"Days a purchase takes to arrive. Used only when neither purchase history nor the item master has one"
			),
		},
		{
			fieldname: "coverage_days",
			label: __("Coverage Days"),
			fieldtype: "Int",
			default: 30,
			description: __("Days of selling each order should add on top of the Suggested Level"),
		},
		{
			fieldname: "service_level",
			label: __("Service Level"),
			fieldtype: "Select",
			options: ["85%", "90%", "95%", "99%"].join("\n"),
			default: "95%",
			description: __("Chance of not running out while waiting for delivery. Higher means more safety stock"),
		},
		{
			fieldname: "min_demand_qty",
			label: __("Minimum Demand"),
			fieldtype: "Float",
			default: 0,
			description: __("Hide items that sold less than this in the period"),
		},
		{
			fieldname: "include_material_issue",
			label: __("Count Material Issue as demand"),
			fieldtype: "Check",
			default: 0,
			description: __("Count stock used up inside the company (Consumed) as if it were sold"),
		},
		{
			fieldname: "only_action_needed",
			label: __("Only items to order"),
			fieldtype: "Check",
			default: 0,
			description: __("Show only Out of Stock, Order Now and Below Level"),
		},
		{
			// the Action column's values, in the order the report sorts them; none picked shows all
			fieldname: "action",
			label: __("Action"),
			fieldtype: "MultiSelectList",
			description: __("Show only the items with these Actions; blank shows all"),
			get_data: (txt) =>
				["Out of Stock", "Order Now", "Below Level", "Watch", "OK", "Overstocked", "Dead Stock", "No Demand"]
					.filter((action) => !txt || action.toLowerCase().includes(txt.toLowerCase()))
					.map((action) => ({ value: action, description: "" })),
		},
		{
			fieldname: "include_no_demand",
			label: __("Show idle stock too"),
			fieldtype: "Check",
			default: 0,
			description: __("Also list items that hold stock but sold nothing in the period"),
		},
	],

	formatter: function (value, row, column, data, default_formatter) {
		value = default_formatter(value, row, column, data);
		if (!data) return value;

		if (column.fieldname === "action") {
			const colour = SF_ACTION_COLOURS[data.action] || "#616161";
			return `<span style="background:${colour};color:#fff;padding:2px 8px;
				border-radius:10px;font-size:11px;white-space:nowrap">${__(data.action)}</span>`;
		}

		// the two numbers a buyer acts on
		if (column.fieldname === "reorder_qty" && flt(data.reorder_qty)) {
			value = `<b style="color:#1f6f54">${value}</b>`;
		}
		if (column.fieldname === "reorder_level" && flt(data.reorder_level)) {
			value = `<b>${value}</b>`;
		}

		if (column.fieldname === "actual_qty" && flt(data.actual_qty) <= 0) {
			value = `<span style="color:#b71c1c;font-weight:600">${value}</span>`;
		}
		// stock below what is being recommended is the whole point of the report
		if (
			column.fieldname === "projected_qty" &&
			flt(data.projected_qty) < flt(data.reorder_level)
		) {
			value = `<span style="color:#c62828">${value}</span>`;
		}
		if (column.fieldname === "days_cover" && data.days_cover !== null) {
			const d = flt(data.days_cover);
			if (d < flt(data.lead_days)) {
				value = `<span style="color:#c62828">${value}</span>`;
			} else if (d > 180) {
				value = `<span style="color:#6a1b9a">${value}</span>`;
			}
		}
		if (column.fieldname === "existing_level" && !flt(data.existing_level)) {
			value = `<span style="color:#9e9e9e">${__("not set")}</span>`;
		}
		return value;
	},
};
