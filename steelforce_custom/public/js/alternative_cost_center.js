// sf_trading/public/js/alternative_cost_center.js
// An Alternative Cost Center is the cost centre a line really belongs to, of any company, this one included
// (steelforce_custom/backoffice/alternative_cost_center.py): the field, on the document and on its rows, offers every enabled one. The forms it is
// offered on come from the boot (frappe.boot.sf_alt_cc_doctypes: every document type that carries the field),
// not from a list kept here, so no form is missed; the short list below is only what a stale boot falls back to.
// UI only: the server refuses a disabled one and anything that is not a mirror.

frappe.provide("steelforce_custom.backoffice.alt_cost_center");

(function (acc) {
	acc.FIELD = "alternative_cost_center";
	acc.FALLBACK = [
		"Journal Entry",
		"Sales Invoice",
		"Purchase Invoice",
		"Payment Entry",
		"Expense Claim",
		"Stock Entry",
		"Purchase Receipt",
		"Delivery Note",
	];

	acc.doctypes = function () {
		const booted = frappe.boot && frappe.boot.sf_alt_cc_doctypes;
		return booted && booted.length ? booted : acc.FALLBACK;
	};

	// every enabled cost centre, of any company
	acc.query = () => () => ({
		filters: { disabled: 0 },
	});

	acc.setup = function (frm) {
		const meta_fields = (frm.meta && frm.meta.fields) || [];
		if (meta_fields.some((df) => df.fieldname === acc.FIELD)) {
			frm.set_query(acc.FIELD, acc.query(frm));
		}
		meta_fields
			.filter((df) => df.fieldtype === "Table" || df.fieldtype === "Table MultiSelect")
			.forEach((table) => {
				const child = frappe.get_meta(table.options);
				if (child && (child.fields || []).some((df) => df.fieldname === acc.FIELD)) {
					frm.set_query(acc.FIELD, table.fieldname, acc.query(frm));
				}
			});
	};

	acc.register = function (doctype) {
		frappe.ui.form.on(doctype, {
			setup(frm) {
				// this site: only while Back Office Settings > Alternative Cost Centers is ticked (site_switches.js)
				if (sfc_on("alternative_cost_centers")) acc.setup(frm);
			},
		});
	};

	acc.doctypes().forEach(acc.register);
})(steelforce_custom.backoffice.alt_cost_center);
