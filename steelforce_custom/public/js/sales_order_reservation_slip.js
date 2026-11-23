// sf_trading/public/js/sales_order_reservation_slip.js
// Reservation Slip on a submitted Sales Order that holds a stock reservation: the reserved goods printed in the
// Delivery Note's layout (sf_trading/reservation_print.py). Any one of the order's Stock Reservation Entries
// prints the whole order, so the first is opened.
frappe.ui.form.on("Sales Order", {
	refresh(frm) {
		if (frm.doc.docstatus !== 1) return;
		frappe.call({
			method: "steelforce_custom.backoffice.reservation_print.first_reservation",
			args: { sales_order: frm.doc.name },
			callback(r) {
				if (!r.message || frm.doc.docstatus !== 1) return;
				frm.add_custom_button(__("Reservation Slip"), () => {
					const params = new URLSearchParams({
						doctype: "Stock Reservation Entry",
						name: r.message,
						format: "Stock Reservation Slip",
						trigger_print: 1,
					});
					window.open(`/printview?${params.toString()}`, "_blank");
				}, __("Print"));
			},
		});
	},
});
