// sf_trading -- a Journal Entry row on an Expenses Included In Valuation account names the purchase it is a cost of.
//
// The row passes with a submitted Purchase Invoice, or with No Purchase Invoice ticked and a Commercial No. The server
// refuses the save otherwise (sf_trading/journal_entry_valuation_reference.py), unless Back Office Settings > Accounting >
// Require a Purchase Invoice or Commercial No on Expenses Included In Valuation is unticked. The desk is told through the
// boot (sf_je_valuation_reference), and the fields of the row form are then required whenever the row's account is of
// that type: the person is asked at the row, not after a refused save. The row's account type is the read-only one core
// fetches from the account.
//
//   Purchase Invoice  required unless No Purchase Invoice is ticked
//   Commercial No     required while there is no Purchase Invoice
//
// Core's Reference Type / Reference Name are not asked for: ERPNext takes a Purchase Invoice there only on the invoice's
// own payable row, never on a cost row.

(function () {
	var VALUATION = 'doc.account_type=="Expenses Included In Valuation"';
	var INVOICE_REQUIRED = "eval:" + VALUATION + " && !doc.custom_no_purchase_invoice";
	var COMMERCIAL_REQUIRED = "eval:" + VALUATION + " && !doc.custom_purchase_invoice";

	function mark(frm) {
		if (!frappe.boot || !frappe.boot.sf_je_valuation_reference) return;
		var grid = frm.fields_dict.accounts && frm.fields_dict.accounts.grid;
		if (!grid || !grid.update_docfield_property) return;
		grid.update_docfield_property("custom_purchase_invoice", "mandatory_depends_on", INVOICE_REQUIRED);
		grid.update_docfield_property("custom_commercial_no", "mandatory_depends_on", COMMERCIAL_REQUIRED);
	}

	frappe.ui.form.on("Journal Entry", {
		onload: mark,
		refresh: mark,
	});

	// naming an invoice and saying there is none contradict each other: the last one the person touched wins
	frappe.ui.form.on("Journal Entry Account", {
		custom_purchase_invoice: function (frm, cdt, cdn) {
			var row = locals[cdt][cdn];
			if (row.custom_purchase_invoice && row.custom_no_purchase_invoice) {
				frappe.model.set_value(cdt, cdn, "custom_no_purchase_invoice", 0);
			}
		},
		custom_no_purchase_invoice: function (frm, cdt, cdn) {
			var row = locals[cdt][cdn];
			if (row.custom_no_purchase_invoice && row.custom_purchase_invoice) {
				frappe.model.set_value(cdt, cdn, "custom_purchase_invoice", "");
			}
		},
	});
})();
