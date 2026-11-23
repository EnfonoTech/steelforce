// sf_trading/public/js/cash_due_date.js
// A Cash sale is due the day it is made: the customer's payment terms are not looked at.
// Server side is sf_trading/cash_due_date.py (the authority, it runs on every save); this only keeps the form
// honest while it is open, because ERPNext fills the template and the due date from the customer after the fact.
(function () {
	function apply(frm) {
		const doc = frm.doc;
		if (doc.docstatus !== 0) return;
		if (doc.custom_payment_mode !== "Cash" || doc.is_return || doc.is_pos) return;

		const day = doc.posting_date || doc.transaction_date;
		if (!day) return;

		if (doc.payment_terms_template) {
			frm.set_value("payment_terms_template", "");
		}
		if (frm.fields_dict.due_date && doc.due_date !== day) {
			frm.set_value("due_date", day);
		}
		if ((doc.payment_schedule || []).length) {
			frm.clear_table("payment_schedule");
			frm.refresh_field("payment_schedule");
		}
	}

	// The way back: a form that was Cash (so the terms were dropped above) and is switched to Credit or Cheque has no
	// terms at all, and ERPNext only reads them from the customer when the customer is picked, so the invoice kept
	// "due today" for a customer whose master says 75 days. When the mode leaves Cash the customer's terms are put back,
	// at once, in the same blank state the Cash rule leaves (no template, due on the document's own date, no named
	// terms). A template or due date the user has set is never replaced. Server twin: restore_customer_terms().
	function restore(frm) {
		const doc = frm.doc;
		if (doc.docstatus !== 0 || !doc.customer) return;
		if (!doc.custom_payment_mode || doc.custom_payment_mode === "Cash" || doc.is_return || doc.is_pos) return;

		const day = doc.posting_date || doc.transaction_date;
		if (!day || doc.payment_terms_template) return;
		if (frm.fields_dict.due_date && doc.due_date && doc.due_date !== day) return;
		const rows = doc.payment_schedule || [];
		if (rows.length > 1 || (rows.length === 1 && (rows[0].payment_term || rows[0].due_date !== day))) return;

		frappe.call({
			method: "steelforce_custom.backoffice.cash_due_date.get_customer_terms",
			args: { customer: doc.customer, company: doc.company, posting_date: day },
			callback(r) {
				const terms = r && r.message;
				if (!terms || !terms.payment_terms_template) return;
				// the mode, the customer or the terms may have moved on while the call was out
				if (
					frm.doc.custom_payment_mode === "Cash" ||
					!frm.doc.custom_payment_mode ||
					frm.doc.customer !== doc.customer ||
					frm.doc.payment_terms_template
				) {
					return;
				}

				// ERPNext asks "clear the template?" when the due date is set under a template, unless it is
				// itself filling the form from the party: this is the same moment, so say so
				const values = { payment_terms_template: terms.payment_terms_template };
				if (frm.fields_dict.due_date) values.due_date = terms.due_date;
				frm.updating_party_details = true;
				Promise.resolve(frm.set_value(values)).finally(() => {
					frm.updating_party_details = false;
				});
				frappe.show_alert(
					{
						message: __("Payment terms of the customer restored: {0}", [terms.payment_terms_template]),
						indicator: "green",
					},
					5
				);
			},
		});
	}

	function on_mode(frm) {
		apply(frm);
		restore(frm);
	}

	// one handler for every moment the terms or the date can change under a Cash sale: picking the mode, the date,
	// or the customer (ERPNext then sets the template and the due date from the party, a moment later)
	const events = {
		custom_payment_mode: on_mode,
		posting_date: apply,
		transaction_date: apply,
		payment_terms_template: apply,
		due_date: apply,
	};

	["Sales Invoice", "Sales Order"].forEach((doctype) => frappe.ui.form.on(doctype, events));
})();
