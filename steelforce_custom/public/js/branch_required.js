// sf_trading -- the Branch is required on a Quotation and a Sales Order.
//
// The server refuses a document with no Branch (sf_trading/branch_required.py) unless Back Office Settings > Sales >
// Require a Branch on Quotation and Sales Order is unticked. The desk is told through the boot (sf_branch_required),
// so the field is marked required on the form and the person is stopped at the form, not after a failed save.
// An order to an internal (inter-company) customer is exempt on the server, so it is never marked here.

(function () {
	function mark(frm) {
		if (!frappe.boot || !frappe.boot.sf_branch_required) return;
		if (frm.doc.docstatus !== 0 || cint(frm.doc.is_internal_customer)) return;
		if (!frm.fields_dict.branch) return;
		frm.set_df_property("branch", "reqd", 1);
	}

	["Quotation", "Sales Order"].forEach(function (doctype) {
		frappe.ui.form.on(doctype, {
			onload: mark,
			refresh: mark,
			customer: mark,
		});
	});
})();
