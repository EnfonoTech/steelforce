// apps/steelforce_custom/steelforce_custom/public/js/sales_invoice_list.js
// "Create Payment Advice" action on the Sales Invoice list — see payment_advice_list_action.js.
frappe.listview_settings["Sales Invoice"] = Object.assign(
	frappe.listview_settings["Sales Invoice"] || {},
	sf_payment_advice_list_action("Sales Invoice", "customer", "Customer")
);

// ENFA-94: a draft Sales Return reads "Return Draft" (purple), not a plain "Draft" like an
// ordinary invoice; clicking it filters the list to draft returns. Everything else keeps
// erpnext's own indicator. See sf_trading/sales_return_draft.py for the one-draft rule.
(function () {
	const settings = frappe.listview_settings["Sales Invoice"];
	const standard_indicator = settings.get_indicator;
	settings.add_fields = Array.from(new Set([...(settings.add_fields || []), "is_return"]));
	settings.has_indicator_for_draft = 1;
	settings.get_indicator = function (doc) {
		if (cint(doc.docstatus) === 0) {
			if (cint(doc.is_return)) {
				return [__("Return Draft"), "purple", "is_return,=,1|docstatus,=,0"];
			}
			return [__("Draft"), "red", "docstatus,=,0"];
		}
		return standard_indicator ? standard_indicator(doc) : null;
	};
})();
