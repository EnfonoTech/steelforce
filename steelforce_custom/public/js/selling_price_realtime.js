// Real-time selling price validation for steelforce_custom.backoffice.
// Fires on rate change in any selling item row and warns immediately if the
// entered rate is below the minimum (price list floor OR cost + margin%).
// The hard block still happens at save via the Python validate hook.
// On a Quotation or Sales Order with no Branch (which the server refuses) it asks for the Branch first.

(function () {
	var SELLING_ITEM_DOCTYPES = [
		"Sales Invoice Item",
		"Sales Order Item",
		"Quotation Item",
		"Delivery Note Item",
	];

	function check_min_price(frm, cdt, cdn) {
		// Back Office Settings > Optional Features > "Check the Minimum Selling Price" (off until ticked)
		if (!window.sfc_on || !sfc_on("selling_price_check")) return;
		// a return gives goods back at the price they were sold at; the server does not check it
		if (frm.doc.is_return) return;
		var row = locals[cdt][cdn];
		if (!row || !row.item_code || !(flt(row.rate) > 0)) return;

		// The floor depends on the Branch (an Item Price may be limited to some branches). On a Quotation or a Sales
		// Order that must name one, ask for it first instead of quoting the general floor, which may be lower than
		// the branch's own. See sf_trading/branch_required.py.
		if (
			frappe.boot && frappe.boot.sf_branch_required &&
			["Quotation", "Sales Order"].indexOf(frm.doctype) !== -1 &&
			!frm.doc.branch && !cint(frm.doc.is_internal_customer)
		) {
			frappe.show_alert({
				message: __("Select the Branch first: the minimum selling price depends on it."),
				indicator: "orange",
			}, 7);
			return;
		}

		frappe.call({
			method: "steelforce_custom.backoffice.api.selling_price_validation.get_min_selling_price",
			args: {
				item_code: row.item_code,
				warehouse: row.warehouse || "",
				price_list: row.custom_price_list || frm.doc.selling_price_list || "",
				conversion_rate: frm.doc.conversion_rate || 1,
				uom_cf: row.conversion_factor || 1,
				// Item Price is held in the price list's own currency; without this the
				// warning would compare a foreign number against the row rate and label
				// it with the transaction currency.
				plc_conversion_rate: frm.doc.plc_conversion_rate || 1,
				// an Item Price may be limited to some branches, so the floor is the branch's own
				branch: frm.doc.branch || "",
			},
			callback: function (r) {
				if (!r.message) return;
				var min_price = flt(r.message.min_price);
				if (!min_price) return;
				if (flt(row.rate) < min_price) {
					frappe.msgprint({
						title: __("Selling Price Warning"),
						indicator: "red",
						message: __("Minimum selling price for {0} is {1}", [
							row.item_code,
							format_currency(min_price, frm.doc.currency),
						]),
					});
				}
			},
		});
	}

	SELLING_ITEM_DOCTYPES.forEach(function (child_dt) {
		frappe.ui.form.on(child_dt, { rate: check_min_price });
	});
})();
