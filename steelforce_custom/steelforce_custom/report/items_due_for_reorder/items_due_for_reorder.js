// Copyright (c) 2026, Enfono Technologies and contributors
// For license information, please see license.txt

// The Auto Re-order rows whose projected stock has fallen to the Re-order Level. Tick rows and turn
// them into a Material Request or a Purchase Order -- see sf_trading/auto_reorder.py.

function sf_reorder_picked() {
	return (frappe.query_report.get_checked_items() || []).filter((row) => row && row.item_code && row.due);
}

// Opens the new document unsaved, the way Create > ... on a form does, for the buyer to check
function sf_reorder_open(doctype, supplier) {
	const picked = sf_reorder_picked();
	if (!picked.length) {
		frappe.msgprint({
			title: __("Nothing Selected"),
			indicator: "orange",
			message: __("Tick the rows that are due for reorder, then press the button again."),
		});
		return;
	}
	frappe.call({
		method: "frappe.model.mapper.make_mapped_doc",
		args: {
			method: "steelforce_custom.backoffice.auto_reorder.make_from_reorder",
			source_name: JSON.stringify({
				doctype: doctype,
				company: frappe.query_report.get_filter_value("company"),
				supplier: supplier || null,
				rows: picked.map((row) => ({ item_code: row.item_code, warehouse: row.warehouse })),
			}),
		},
		freeze: true,
		freeze_message: __("Creating {0}...", [__(doctype)]),
		callback(r) {
			if (r.exc || !r.message) return;
			const required_by = r.message.schedule_date;
			frappe.model.sync(r.message);
			frappe.set_route("Form", r.message.doctype, r.message.name);
			sf_reorder_keep_required_by(r.message.name, required_by);
		},
	});
}

// A buying form clears Required By when its Date is set while it opens (buying.js), so give it back
// once the form is up; core then copies it to every row.
function sf_reorder_keep_required_by(name, required_by) {
	let tries = 25;
	const check = () => {
		const frm = window.cur_frm;
		if (frm && frm.doc.name === name && frm.doc.__islocal) {
			if (!frm.doc.schedule_date) frm.set_value("schedule_date", required_by);
		}
		if (--tries > 0) setTimeout(check, 200);
	};
	setTimeout(check, 200);
}

frappe.query_reports["Items Due for Reorder"] = {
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
			fieldname: "warehouse",
			label: __("Warehouse"),
			fieldtype: "Link",
			options: "Warehouse",
			get_query: () => ({
				filters: { company: frappe.query_report.get_filter_value("company"), is_group: 0 },
			}),
		},
		{ fieldname: "item_group", label: __("Item Group"), fieldtype: "Link", options: "Item Group" },
		{ fieldname: "item_code", label: __("Item"), fieldtype: "Link", options: "Item" },
		{ fieldname: "supplier", label: __("Default Supplier"), fieldtype: "Link", options: "Supplier" },
		{
			fieldname: "show_all",
			label: __("Show Items Not Yet Due"),
			fieldtype: "Check",
			default: 0,
		},
	],

	get_datatable_options(options) {
		return Object.assign({}, options, { checkboxColumn: true });
	},

	onload(report) {
		report.page.add_inner_button(__("Create Material Request"), () => sf_reorder_open("Material Request"));
		report.page.add_inner_button(__("Create Purchase Order"), () => {
			if (!sf_reorder_picked().length) return sf_reorder_open("Purchase Order");
			// the one Default Supplier the ticked items share, if they share one
			const suppliers = [...new Set(sf_reorder_picked().map((row) => row.supplier).filter(Boolean))];
			frappe.prompt(
				{
					fieldname: "supplier",
					label: __("Supplier"),
					fieldtype: "Link",
					options: "Supplier",
					reqd: 1,
					default: suppliers.length === 1 ? suppliers[0] : null,
				},
				(values) => sf_reorder_open("Purchase Order", values.supplier),
				__("Create Purchase Order"),
				__("Create")
			);
		});
	},

	formatter(value, row, column, data, default_formatter) {
		value = default_formatter(value, row, column, data);
		if (!data) return value;
		if (column.fieldname === "projected_qty" && data.due) {
			return `<span style="color: var(--orange-600); font-weight: 600">${value}</span>`;
		}
		return value;
	},
};
