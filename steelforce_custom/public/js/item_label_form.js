// sf_trading/public/js/item_label_form.js
// Print Label on the Item form, for a stock item or a fixed asset (public/js/item_label.js).
frappe.ui.form.on("Item", {
	refresh(frm) {
		// this site: only while Back Office Settings > "SF Item Label" is on (site_switches.js)
		if (!sfc_on("sf_item_label")) return;
		if (frm.is_new() || !steelforce_custom.backoffice.item_label.labelled(frm.doc)) return;
		frm.add_custom_button(__("Print Label"), () => steelforce_custom.backoffice.item_label.print(frm.doc.name));
	},
});
