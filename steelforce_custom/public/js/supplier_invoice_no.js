// Copyright (c) 2026, Enfono Technologies and contributors
// For license information, please see license.txt

// Supplier Invoice No takes no spaces -- see sf_trading/supplier_invoice_no.py, which refuses them on
// save whatever the form does. The space key is blocked here and anything pasted is stripped.
// (Function names are prefixed: every script of a DocType is evaluated together.)

function sf_invoice_no_clean(value) {
	return (value || "").replace(/[\s​‌‍﻿]/g, "");
}

function sf_invoice_no_say() {
	frappe.show_alert({ message: __("Spaces are not allowed in Supplier Invoice No."), indicator: "orange" }, 4);
}

frappe.ui.form.on("Purchase Invoice", {
	refresh(frm) {
		const field = frm.fields_dict.bill_no;
		if (!field || !field.$input || field.$input.data("sf-no-space")) return;
		field.$input.data("sf-no-space", 1).on("keydown", (e) => {
			if (e.key === " " || e.key === "Spacebar") {
				e.preventDefault();
				sf_invoice_no_say();
			}
		});
	},

	// a paste, a drop or a value set by other means
	bill_no(frm) {
		const value = frm.doc.bill_no || "";
		const clean = sf_invoice_no_clean(value);
		if (clean !== value) {
			sf_invoice_no_say();
			frm.set_value("bill_no", clean);
		}
	},
});
