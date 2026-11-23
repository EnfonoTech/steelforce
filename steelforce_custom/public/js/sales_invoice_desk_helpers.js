// steelforce_custom/public/js/sales_invoice_desk_helpers.js -- two parts of sf_trading's public/js/sales_invoice.js
// (the rest of that bundle is not taken on this site: credit filter, row price list, inter-company branch, the
// payment pop-up and the return rules all act on the sale itself). Only the desk Sales Invoice form loads this file;
// the POS screen is a separate page and does not.
//   * the warehouse stock pop-up beside the item being picked
//   * the barcode scanner that adds or counts up a row
frappe.provide("steelforce_custom.backoffice");

// ═══════════════════════════════════════════════════════════════════════════════
// Warehouse Stock Popup
// ═══════════════════════════════════════════════════════════════════════════════

steelforce_custom.backoffice.stock_displays = {};
steelforce_custom.backoffice.current_selected_row = null;

steelforce_custom.backoffice.show_warehouse_stock = function(frm, item_row, load_all) {
	load_all = load_all || false;
	if (!item_row || !item_row.item_code) { steelforce_custom.backoffice.hide_stock_display(frm); return; }
	if (!frappe.meta.has_field(item_row.doctype, "warehouse")) { steelforce_custom.backoffice.hide_stock_display(frm); return; }
	if (!frm.doc.company) { steelforce_custom.backoffice.hide_stock_display(frm); return; }

	let current_row = locals[item_row.doctype][item_row.name];
	let warehouse = current_row ? (current_row.warehouse || "") : "";
	let api_args = { item_code: item_row.item_code, company: frm.doc.company, target_warehouse: warehouse || null };
	if (!load_all) api_args.limit = 5;

	frappe.call({
		method: "steelforce_custom.backoffice.api.warehouse_stock.get_item_warehouse_stock",
		args: api_args,
		callback: function(r) {
			if (r.message && r.message.length > 0) {
				steelforce_custom.backoffice.render_stock_display(frm, item_row.item_code, r.message, warehouse, item_row.name, load_all);
			} else {
				steelforce_custom.backoffice.hide_stock_display(frm);
			}
		},
		error: function() { steelforce_custom.backoffice.hide_stock_display(frm); }
	});
};

steelforce_custom.backoffice.render_stock_display = function(frm, item_code, stock_data, target_warehouse, item_row_name, is_all_loaded) {
	is_all_loaded = is_all_loaded || false;
	if (!frm.fields_dict.items || !frm.fields_dict.items.grid) return;

	const grid = frm.fields_dict.items.grid;
	const grid_wrapper = grid.wrapper;
	steelforce_custom.backoffice.hide_stock_display(frm);

	let $container = grid_wrapper.find(".sf-trading-stock-display");
	if (!$container.length) {
		$container = $('<div class="sf-trading-stock-display" style="margin-top:8px;padding:8px;background:#f9f9f9;border:1px solid #d1d8dd;border-radius:4px;"></div>');
		grid_wrapper.append($container);
	}

	let target_warehouse_name = "";
	if (target_warehouse) {
		let tw = stock_data.find(function(i) { return i.warehouse === target_warehouse; });
		target_warehouse_name = tw ? (tw.warehouse_name || target_warehouse) : target_warehouse;
	}

	let visible_data, hidden_data, has_more;
	if (is_all_loaded) {
		visible_data = stock_data.slice(0, 5);
		hidden_data = stock_data.slice(5);
		has_more = hidden_data.length > 0;
	} else {
		visible_data = stock_data;
		hidden_data = [];
		has_more = stock_data.length >= 5;
	}

	let display_id = "sf_stock_" + Date.now() + "_" + Math.random().toString(36).substr(2, 9);
	let show_toggle_button = false, button_text = "", button_action = "";

	if (has_more && !is_all_loaded) {
		show_toggle_button = true; button_text = __("Show All"); button_action = "load_all";
	} else if (is_all_loaded && stock_data.length > 5) {
		show_toggle_button = true; button_text = __("Show Less"); button_action = "toggle_view";
	}

	let html = `
		<div style="margin-bottom:6px;display:flex;justify-content:space-between;align-items:center;">
			<div>
				<strong style="font-size:14px;">${__("Stock Availability - {0}", [item_code])}</strong>
				${target_warehouse ? `<span style="font-size:12px;color:#666;margin-left:8px;">→ ${target_warehouse_name}</span>` : ''}
			</div>
			${show_toggle_button ? `
			<button class="btn btn-xs btn-link ${display_id}_toggle_btn" data-action="${button_action}"
				style="padding:2px 6px;font-size:12px;color:#007bff;text-decoration:none;margin-left:auto;">
				${button_text}
			</button>` : ''}
		</div>
		<div style="max-height:300px;overflow-y:auto;">
		<table class="table table-bordered" style="margin:0;background:white;font-size:13px;">
			<thead>
				<tr style="background:#f5f5f5;">
					<th style="padding:6px 8px;width:50%;font-size:13px;">${__("Warehouse")}</th>
					<th style="padding:6px 8px;text-align:right;width:30%;font-size:13px;">${__("Stock Qty")}</th>
					<th style="padding:6px 8px;text-align:center;width:20%;font-size:13px;">${__("Action")}</th>
				</tr>
			</thead>
			<tbody id="${display_id}_tbody">`;

	function render_row(item, extra_class) {
		let sc = item.stock_qty > 0 ? "#28a745" : "#6c757d";
		let si = item.stock_qty > 0 ? "●" : "○";
		let is_target = item.warehouse === target_warehouse;
		let bg = is_target ? "#e3f2fd" : "white";
		return `<tr class="${display_id}_row${extra_class || ''}" style="background:${bg};">
			<td style="padding:6px 8px;">
				<span style="color:${sc};margin-right:5px;font-size:12px;">${si}</span>
				<span style="font-size:13px;">${item.warehouse_name || item.warehouse}</span>
				${is_target ? '<span style="color:#2196f3;margin-left:5px;font-size:12px;">(Target)</span>' : ''}
			</td>
			<td style="padding:6px 8px;text-align:right;">
				<span style="color:${sc};font-weight:bold;font-size:13px;">${format_number(item.stock_qty, null, {precision: 2})}</span>
			</td>
			<td style="padding:6px 8px;text-align:center;">
				${is_target ? '<span style="color:#999;font-size:12px;">-</span>' :
				`<button class="btn btn-xs btn-primary request-item-btn"
					data-item-code="${item_code.replace(/"/g, '&quot;')}"
					data-from-warehouse="${item.warehouse.replace(/"/g, '&quot;')}"
					data-from-warehouse-name="${(item.warehouse_name || item.warehouse).replace(/"/g, '&quot;')}"
					data-to-warehouse="${target_warehouse.replace(/"/g, '&quot;')}"
					data-to-warehouse-name="${target_warehouse_name.replace(/"/g, '&quot;')}"
					data-item-row-name="${item_row_name.replace(/"/g, '&quot;')}"
					style="padding:3px 10px;font-size:12px;">${__("Request Items")}</button>`}
			</td>
		</tr>`;
	}

	if (stock_data.length === 0) {
		html += `<tr><td colspan="3" style="padding:10px;text-align:center;color:#999;font-size:13px;">${__("No warehouses with stock available")}</td></tr>`;
	} else {
		visible_data.forEach(function(item) { html += render_row(item); });
		if (is_all_loaded && hidden_data.length > 0) {
			hidden_data.forEach(function(item) { html += render_row(item, " " + display_id + "_hidden_row"); });
		}
	}

	html += `</tbody></table></div>`;
	$container.html(html).show();
	steelforce_custom.backoffice.stock_displays[frm.doctype + "_" + frm.docname] = $container;

	let $toggle_btn = $container.find(`.${display_id}_toggle_btn`);
	if ($toggle_btn.length) {
		let _action = $toggle_btn.data("action");
		let is_expanded = (_action === "toggle_view");
		$toggle_btn.on("click", function() {
			if (_action === "load_all") {
				let item_row = locals["Sales Invoice Item"] && locals["Sales Invoice Item"][item_row_name];
				if (item_row && item_row.item_code) {
					$toggle_btn.prop("disabled", true).html(__("Loading..."));
					steelforce_custom.backoffice.show_warehouse_stock(frm, item_row, true);
				}
			} else if (_action === "toggle_view") {
				let $hidden = $container.find(`.${display_id}_hidden_row`);
				if (is_expanded) { $hidden.hide(); $toggle_btn.html(__("Show All")); is_expanded = false; }
				else { $hidden.show(); $toggle_btn.html(__("Show Less")); is_expanded = true; }
			}
		});
	}

	$container.find(".request-item-btn").on("click", function() {
		let $b = $(this);
		steelforce_custom.backoffice.create_material_request(frm, $b.data("item-code"), $b.data("from-warehouse"),
			$b.data("from-warehouse-name"), $b.data("to-warehouse"), $b.data("to-warehouse-name"));
	});
};

steelforce_custom.backoffice.hide_stock_display = function(frm) {
	let $d = steelforce_custom.backoffice.stock_displays[frm.doctype + "_" + frm.docname];
	if ($d && $d.length) $d.hide();
};

steelforce_custom.backoffice.create_material_request = function(frm, item_code, from_warehouse, from_warehouse_name, to_warehouse, to_warehouse_name) {
	let dialog = new frappe.ui.Dialog({
		title: __("Create Material Transfer Request"),
		fields: [
			{ fieldtype: "Data", fieldname: "item_code", label: __("Item Code"), default: item_code, read_only: 1 },
			{ fieldtype: "Data", fieldname: "from_warehouse", label: __("From Warehouse"), default: from_warehouse_name || from_warehouse, read_only: 1 },
			{ fieldtype: "Data", fieldname: "to_warehouse", label: __("To Warehouse"), default: to_warehouse_name || to_warehouse, read_only: 1 },
			{ fieldtype: "Float", fieldname: "qty", label: __("Quantity"), default: 1, reqd: 1 },
			{ fieldtype: "Date", fieldname: "schedule_date", label: __("Required Date"), default: frappe.datetime.add_days(frappe.datetime.get_today(), 7), reqd: 1 },
		],
		primary_action_label: __("Create"),
		primary_action: function() {
			let vals = dialog.get_values();
			if (!vals) return;
			frappe.call({
				method: "steelforce_custom.backoffice.api.material_request.create_material_request",
				args: { item_code: vals.item_code, from_warehouse, to_warehouse, qty: vals.qty, schedule_date: vals.schedule_date, material_request_type: "Material Transfer", company: frm.doc.company },
				callback: function(r) {
					if (r.message) {
						let current_route = frappe.get_route();
						frappe.show_alert({ message: __("Material Request {0} created and submitted ", [r.message]), indicator: "green" });
						setTimeout(function() { frappe.set_route(current_route); }, 300);
					}
					dialog.hide();
				},
				error: function() { frappe.show_alert({ message: __("Error creating Material Request"), indicator: "red" }); }
			});
		}
	});
	dialog.show();
};

frappe.ui.form.on("Sales Invoice Item", {
	item_code: function(frm, cdt, cdn) {
		let row = locals[cdt][cdn];
		steelforce_custom.backoffice.current_selected_row = row;
		if (row.item_code && frappe.meta.has_field(row.doctype, "warehouse") && frm.doc.company) {
			clearTimeout(row._sf_stock_timeout);
			row._sf_stock_timeout = setTimeout(function() { steelforce_custom.backoffice.show_warehouse_stock(frm, row); }, 300);
		} else { steelforce_custom.backoffice.hide_stock_display(frm); }
	},
	item_name: function(frm, cdt, cdn) {
		let row = locals[cdt][cdn];
		steelforce_custom.backoffice.current_selected_row = row;
		if (row.item_code && frappe.meta.has_field(row.doctype, "warehouse") && frm.doc.company) {
			clearTimeout(row._sf_stock_timeout);
			row._sf_stock_timeout = setTimeout(function() { steelforce_custom.backoffice.show_warehouse_stock(frm, row); }, 100);
		}
	},
	item_code_focus: function(frm, cdt, cdn) {
		let row = locals[cdt][cdn];
		if (row && row.item_code && frappe.meta.has_field(row.doctype, "warehouse") && frm.doc.company) {
			steelforce_custom.backoffice.current_selected_row = row;
			clearTimeout(row._sf_stock_timeout);
			row._sf_stock_timeout = setTimeout(function() { steelforce_custom.backoffice.show_warehouse_stock(frm, row); }, 100);
		}
	},
	warehouse: function(frm, cdt, cdn) {
		let row = locals[cdt][cdn];
		steelforce_custom.backoffice.current_selected_row = row;
		if (row.item_code && frappe.meta.has_field(row.doctype, "warehouse") && frm.doc.company) {
			clearTimeout(row._sf_stock_timeout);
			row._sf_stock_timeout = setTimeout(function() { steelforce_custom.backoffice.show_warehouse_stock(frm, row); }, 300);
		}
	},
	form_render: function(frm, cdt, cdn) {
		let row = locals[cdt][cdn];
		if (row && row.item_code) {
			steelforce_custom.backoffice.current_selected_row = row;
			if (frm.doc.company && frappe.meta.has_field(row.doctype, "warehouse")) {
				clearTimeout(row._sf_stock_timeout);
				row._sf_stock_timeout = setTimeout(function() { steelforce_custom.backoffice.show_warehouse_stock(frm, row); }, 200);
			}
		}
	},
});

frappe.ui.form.on("Sales Invoice", {
	refresh: function(frm) {
		if (!frm.fields_dict.items || !frm.fields_dict.items.grid) return;
		steelforce_custom.backoffice.hide_stock_display(frm);
		const grid = frm.fields_dict.items.grid;
		// a refresh fires many times in a form's life: take the previous listener off first, or each refresh adds one more
		grid.wrapper.off(".sf_stock_pick").on("click.sf_stock_pick focus.sf_stock_pick", "[data-fieldname='item_code'] input, [data-fieldname='item_code'] .link-field", function() {
			let idx = $(this).closest(".grid-row").attr("data-idx");
			if (idx && frm.doc.items) {
				let row = frm.doc.items.find(function(i) { return i.idx == idx; });
				if (row && row.item_code && frm.doc.company && frappe.meta.has_field(row.doctype, "warehouse")) {
					steelforce_custom.backoffice.current_selected_row = row;
					clearTimeout(row._sf_stock_timeout);
					row._sf_stock_timeout = setTimeout(function() { steelforce_custom.backoffice.show_warehouse_stock(frm, row); }, 100);
				}
			}
		});
		const $gw = grid.wrapper;
		$gw.off("focusout.sf_stock");
		if (frm.wrapper) $(frm.wrapper).off("click.sf_stock");
		$gw.on("focusout.sf_stock", function() {
			setTimeout(function() {
				const a = document.activeElement;
				if (!a || !$gw[0].contains(a)) steelforce_custom.backoffice.hide_stock_display(frm);
			}, 150);
		});
		if (frm.wrapper) {
			$(frm.wrapper).on("click.sf_stock", function(e) {
				if (!$gw[0].contains(e.target)) steelforce_custom.backoffice.hide_stock_display(frm);
			});
		}
	}
});


// ═══════════════════════════════════════════════════════════════════════════════
// Barcode Scanner
// ═══════════════════════════════════════════════════════════════════════════════

const SF_SCAN_FLAG = "sf_trading_barcode_scan";

function sf_get_matching_row(frm, data, exclude_name) {
	return (frm.doc.items || []).find(function(d) {
		if (d.name === exclude_name) return false;
		if (d.item_code !== data.item_code) return false;
		if (data.uom && d.uom !== data.uom) return false;
		if (data.batch_no && d.batch_no !== data.batch_no) return false;
		if (d.has_item_scanned) return false;
		return true;
	});
}

function sf_focus_grid_cell(frm, grid, docname, fieldname) {
	if (!grid || !docname) return;
	fieldname = fieldname || "qty";
	setTimeout(function() {
		const grid_row = grid.grid_rows_by_docname && grid.grid_rows_by_docname[docname];
		if (!grid_row || !grid_row.row) return;
		if (typeof grid_row.toggle_editable_row === "function") grid_row.toggle_editable_row(true);
		setTimeout(function() {
			const col = grid_row.columns && grid_row.columns[fieldname];
			if (col && col.field && col.field.$input && col.field.$input.length) { col.field.$input.focus(); return; }
			const $cell = grid_row.row.find('[data-fieldname="' + fieldname + '"]');
			const $input = $cell.find("input");
			if ($input.length && $input.first().is(":visible")) { $input.first().focus(); return; }
			if (typeof grid.set_focus_on_row === "function") {
				const idx = grid_row.doc && grid_row.doc.idx;
				if (idx != null) grid.set_focus_on_row(idx - 1);
			}
		}, 100);
	}, 350);
}

function sf_apply_barcode_scan(frm, cdt, cdn, data, row) {
	const grid = frm.fields_dict.items && frm.fields_dict.items.grid;
	if (!grid) return Promise.resolve();

	if (data.batch_no || data.serial_no) {
		frappe.flags.trigger_from_barcode_scanner = true;
		frappe.flags.hide_serial_batch_dialog = true;
	}
	const revert = function() {
		frappe.flags.trigger_from_barcode_scanner = false;
		frappe.flags.hide_serial_batch_dialog = false;
	};

	const existing = sf_get_matching_row(frm, data, row.name);
	const clear_scan_row = function() {
		return frappe.model.set_value(cdt, cdn, { item_code: "", qty: 0, barcode: "" }).then(function() { refresh_field("items"); });
	};
	const focus_qty = function(docname) { sf_focus_grid_cell(frm, grid, docname, "qty"); };

	if (existing) {
		return frappe.model.set_value(existing.doctype, existing.name, "qty", flt(existing.qty) + 1)
			.then(clear_scan_row)
			.then(function() {
				focus_qty(existing.name);
				frappe.show_alert({ message: __("Row #{0}: Qty increased by 1", [existing.idx]), indicator: "green" }, 3);
			})
			.finally(revert);
	}

	const target = frappe.model.add_child(frm.doc, "Sales Invoice Item", "items");
	frm.script_manager.trigger("items_add", target.doctype, target.name);

	return frappe.model.set_value(target.doctype, target.name, "item_code", data.item_code)
		.then(function() {
			const updates = { qty: 1 };
			if (data.uom) updates.uom = data.uom;
			if (data.batch_no) updates.batch_no = data.batch_no;
			if (data.serial_no) updates.serial_no = data.serial_no;
			return frappe.model.set_value(target.doctype, target.name, updates);
		})
		.then(clear_scan_row)
		.then(function() {
			focus_qty(target.name);
			frappe.show_alert({ message: __("Row #{0}: Item added", [target.idx]), indicator: "green" }, 3);
		})
		.finally(revert);
}

frappe.ui.form.on("Sales Invoice", {
	before_save: function(frm) {
		if (frm.doc.docstatus !== 0 || !frm.doc.items) return;
		const kept = frm.doc.items.filter(function(r) { return r.item_code; });
		if (kept.length !== frm.doc.items.length) {
			frm.doc.items = kept;
			kept.forEach(function(r, i) { r.idx = i + 1; });
			frm.refresh_field("items");
		}
	},
	scan_barcode: function(frm) {
		if (frm.doc.docstatus !== 0) return;
		const raw = (frm.doc.scan_barcode || "").toString().trim();
		if (!raw) return;
		if (typeof erpnext !== "undefined" && erpnext.utils && erpnext.utils.BarcodeScanner) {
			frappe.flags.dialog_set = false;
			new erpnext.utils.BarcodeScanner({ frm: frm }).process_scan();
		}
	},
});

frappe.ui.form.on("Sales Invoice Item", {
	barcode: function(frm, cdt, cdn) {
		if (frm.doc.docstatus !== 0 || frappe.flags[SF_SCAN_FLAG]) return;
		const row = frappe.get_doc(cdt, cdn);
		const raw = (row.barcode || "").toString().trim();
		if (!raw) return;
		frappe.flags[SF_SCAN_FLAG] = true;
		frappe.model.set_value(cdt, cdn, "barcode", "");
		refresh_field("items");
		frappe.call({
			method: "erpnext.stock.utils.scan_barcode",
			args: { search_value: raw },
			callback: function(r) {
				if (!r || r.exc || !r.message || !r.message.item_code) {
					frappe.flags[SF_SCAN_FLAG] = false;
					frappe.show_alert({ message: __("Cannot find Item with this Barcode"), indicator: "red" }, 3);
					return;
				}
				sf_apply_barcode_scan(frm, cdt, cdn, r.message, row)
					.catch(function(err) {
						console.error("sf_trading barcode scan error:", err);
						frappe.show_alert({ message: __("Could not add scanned item"), indicator: "red" }, 3);
					})
					.finally(function() { frappe.flags[SF_SCAN_FLAG] = false; });
			},
		});
	},
});

