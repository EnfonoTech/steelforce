// Copyright (c) 2026, Enfono Technologies and contributors
// For license information, please see license.txt

// ERPNext's Sales Analytics, with a Branch filter, Branch as a tree type, and every figure opening the documents
// behind it (Sales Analytics Extended Detail). The filters are the stock report's, with Branch added -- see
// sales_analytics_extended.py.

frappe.query_reports["Sales Analytics Extended"] = {
	entity_tree_type() {
		return frappe.query_report.get_filter_value("tree_type");
	},
	reset_entity_filter() {
		const entity = frappe.query_report.get_filter("entity");
		if (!entity) return;
		entity.df.label = __(this.entity_tree_type());
		entity.set_value([]);
		entity.refresh();
	},
	filters: [
		{
			fieldname: "tree_type",
			label: __("Tree Type"),
			fieldtype: "Select",
			options: ["Customer Group", "Customer", "Item Group", "Item", "Territory", "Order Type", "Project", "Branch"],
			default: "Customer",
			reqd: 1,
			on_change() {
				frappe.query_reports["Sales Analytics Extended"].reset_entity_filter();
				frappe.query_report.refresh();
			},
		},
		{
			fieldname: "entity",
			label: __("Entity"),
			fieldtype: "MultiSelectList",
			get_data(txt) {
				const tree_type = frappe.query_reports["Sales Analytics Extended"].entity_tree_type();
				if (!tree_type || tree_type === "Order Type") return [];
				return frappe.db.get_link_options(tree_type, txt);
			},
			depends_on: "eval:doc.tree_type != 'Order Type'",
		},
		{
			fieldname: "doc_type",
			label: __("based_on"),
			fieldtype: "Select",
			options: ["Sales Order", "Delivery Note", "Sales Invoice"],
			default: "Sales Invoice",
			reqd: 1,
		},
		{
			fieldname: "value_quantity",
			label: __("Value Or Qty"),
			fieldtype: "Select",
			options: [
				{ value: "Value", label: __("Value") },
				{ value: "Quantity", label: __("Quantity") },
			],
			default: "Value",
			reqd: 1,
		},
		{
			fieldname: "from_date",
			label: __("From Date"),
			fieldtype: "Date",
			default: erpnext.utils.get_fiscal_year(frappe.datetime.get_today(), true)[1],
			reqd: 1,
		},
		{
			fieldname: "to_date",
			label: __("To Date"),
			fieldtype: "Date",
			default: erpnext.utils.get_fiscal_year(frappe.datetime.get_today(), true)[2],
			reqd: 1,
		},
		{
			fieldname: "company",
			label: __("Company"),
			fieldtype: "Link",
			options: "Company",
			default: frappe.defaults.get_user_default("Company"),
			reqd: 1,
		},
		{
			fieldname: "branch",
			label: __("Branch"),
			fieldtype: "MultiSelectList",
			get_data: (txt) => frappe.db.get_link_options("Branch", txt),
		},
		{
			fieldname: "range",
			label: __("Range"),
			fieldtype: "Select",
			options: [
				{ value: "Weekly", label: __("Weekly") },
				{ value: "Monthly", label: __("Monthly") },
				{ value: "Quarterly", label: __("Quarterly") },
				{ value: "Yearly", label: __("Yearly") },
			],
			default: "Monthly",
			reqd: 1,
		},
		{
			fieldname: "curves",
			label: __("Curves"),
			fieldtype: "Select",
			options: [
				{ value: "all", label: __("All") },
				{ value: "non-zeros", label: __("Non-Zeros") },
				{ value: "total", label: __("Total Only") },
			],
			default: "all",
			reqd: 1,
		},
		{
			fieldname: "show_aggregate_value_from_subsidiary_companies",
			label: __("Show Aggregate Value from Subsidiary Companies"),
			fieldtype: "Check",
		},
	],
	// every figure opens the documents behind it: its row, its period, the same filters
	formatter(value, row, column, data, default_formatter) {
		value = default_formatter(value, row, column, data);
		const col = (column && (column.period_from ? column : column.docfield)) || {};
		if (!data || !col.period_from || !data.entity || !flt(data[column.fieldname])) return value;
		const f = frappe.query_report.get_filter_values() || {};
		const args = {
			company: f.company,
			show_aggregate_value_from_subsidiary_companies: f.show_aggregate_value_from_subsidiary_companies ? 1 : 0,
			doc_type: f.doc_type,
			tree_type: f.tree_type,
			value_quantity: f.value_quantity,
			entity: data.entity,
			from_date: col.period_from,
			to_date: col.period_to,
		};
		if (f.branch && f.branch.length) args.branch = JSON.stringify(f.branch);
		const params = new URLSearchParams();
		Object.entries(args).forEach(([k, v]) => v !== undefined && v !== null && v !== "" && params.set(k, v));
		const url = `/app/query-report/${encodeURIComponent("Sales Analytics Extended Detail")}?${params}`;
		return `<a href="${frappe.utils.escape_html(url)}" target="_blank" style="color: inherit">${value}</a>`;
	},
};
