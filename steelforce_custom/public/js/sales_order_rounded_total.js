// Sales Order: Rounded Total (Company Currency), base_rounded_total, stays on the form.
//
// ERPNext hides every "base_*" total while the document is in the company's own currency, because it
// would only repeat the figure beside it (erpnext/public/js/controllers/transaction.js,
// change_form_labels: toggle_display([... "base_rounded_total" ...], currency != company_currency)).
// That runs inside every refresh and again when the currency or the company changes. The field's
// depends_on, which also hid it on an order with Disable Rounded Total ticked, is lifted by the
// Property Setter "Sales Order-base_rounded_total-depends_on".
//
// So the show has to come after the core hide: on the next tick, never in the same call.

(function () {
	const FIELD = "base_rounded_total";

	function show(frm) {
		if (frm.fields_dict && frm.fields_dict[FIELD]) frm.toggle_display(FIELD, true);
	}

	function after_core(frm) {
		setTimeout(function () {
			show(frm);
		}, 0);
	}

	frappe.ui.form.on("Sales Order", {
		refresh: after_core,
		onload_post_render: after_core,
		currency: after_core,
		company: after_core,
	});
})();
