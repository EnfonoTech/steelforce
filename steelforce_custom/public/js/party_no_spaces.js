// sf_trading/public/js/party_no_spaces.js
//
// A VAT Registration Number / Tax ID takes no space (sf_trading/party_master_rules.py): `5 1234`
// and `51234` must not be two numbers. The same rule as the Supplier Invoice No (supplier_invoice_no.js),
// but these numbers are typed in many places -- the Customer and Supplier forms, the quick entry, the
// Create Customer / Create Supplier dialogs and the Quick Edit dialogs -- so it is done once here, for
// every input of these fieldnames on a Customer / Supplier form or in a dialog: the space key is refused,
// and whatever is pasted or dropped has its spaces taken out before Frappe reads the value.
//
// The listeners are on the document in the capture phase, so they run before the field's own handlers
// and Frappe only ever sees the cleaned value. The server check holds for every other way in.

(function () {
	const FIELDS = ["tax_id", "custom_vat_registration_number"];
	const SELECTOR = FIELDS.map((f) => `input[data-fieldname="${f}"]`).join(", ");
	// any whitespace, and the zero-width characters that look like none
	const SPACES = /[\s​‌‍﻿]/g;
	let said = 0;

	function applies(el) {
		if (!el || !el.matches || !el.matches(SELECTOR)) return false;
		// this site: part of the master rules, off until one is switched on (site_switches.js)
		const customer = sfc_on("customer_rules"), supplier = sfc_on("supplier_rules");
		if (!customer && !supplier) return false;
		const form = window.cur_frm;
		if (form && form.doctype === "Customer" && !customer && !el.closest(".modal")) return false;
		if (form && form.doctype === "Supplier" && !supplier && !el.closest(".modal")) return false;
		// a dialog: the quick entry, the Create dialogs, Quick Edit
		if (el.closest(".modal")) return true;
		// a Customer / Supplier form (a Tax ID elsewhere, a Company's say, is left as it is)
		const frm = window.cur_frm;
		return !!(frm && ["Customer", "Supplier"].includes(frm.doctype) && el.closest(".form-layout"));
	}

	function say() {
		// once in a while, not on every key
		if (Date.now() - said < 3000) return;
		said = Date.now();
		frappe.show_alert({ message: __("Spaces are not allowed in this number."), indicator: "orange" });
	}

	document.addEventListener(
		"keydown",
		(e) => {
			if ((e.key === " " || e.key === "Spacebar") && applies(e.target)) {
				e.preventDefault();
				say();
			}
		},
		true
	);

	document.addEventListener(
		"input",
		(e) => {
			const el = e.target;
			if (!applies(el)) return;
			const clean = el.value.replace(SPACES, "");
			if (clean === el.value) return;
			const caret = Math.max(0, (el.selectionStart || 0) - (el.value.length - clean.length));
			el.value = clean;
			try {
				el.setSelectionRange(caret, caret);
			} catch (err) {
				// an input type without a caret
			}
			say();
		},
		true
	);
})();
