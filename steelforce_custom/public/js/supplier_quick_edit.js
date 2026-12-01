// sf_trading/public/js/supplier_quick_edit.js
// Quick Edit Billing Fields for a supplier (sf_trading/api/supplier_quick_edit.py), the twin of the
// customer one: a "Quick Edit" button under the Supplier field of a Purchase Order, Purchase
// Invoice and Purchase Receipt, and "Quick Edit Billing Fields" on the Supplier master. The banner
// lists what stops this supplier being bought from or paid -- read from the same rules the gates
// run, for an existing supplier as much as a new one -- and the dialog fixes it in place: mobile,
// email, address, Tax ID, Payment Terms and a supporting document (which becomes a row of the
// supplier's Supporting Documents grid).

["Purchase Order", "Purchase Invoice", "Purchase Receipt"].forEach((doctype) => {
	frappe.ui.form.on(doctype, {
		refresh: sf_add_supplier_quick_edit_button,
		supplier: sf_add_supplier_quick_edit_button,
	});
});

frappe.ui.form.on("Supplier", {
	refresh(frm) {
		if (frm.is_new()) return;
		frm.add_custom_button(__("Quick Edit Billing Fields"), () => {
			// the dialog saves this same Supplier behind the open form; reload so the next Save
			// does not meet a stale timestamp
			sf_open_supplier_quick_edit(frm.doc.name, () => frm.reload_doc());
		});
	},
});

function sf_add_supplier_quick_edit_button(frm) {
	const field = frm.fields_dict.supplier;
	if (!field) return;
	field.$wrapper.find(".sf-supplier-quick-edit").remove();
	if (!frm.doc.supplier) return;
	const $btn = $(
		'<button type="button" class="btn btn-xs btn-default sf-supplier-quick-edit" ' +
			'title="' + __("Fix this supplier's details") + '" style="margin-top: 4px;">' +
			'<i class="fa fa-pencil"></i> ' + __("Quick Edit") +
			"</button>"
	);
	$btn.on("click", () => sf_open_supplier_quick_edit(frm.doc.supplier));
	field.$wrapper.append($btn);
}

function sf_open_supplier_quick_edit(supplier, on_saved) {
	frappe.call({
		method: "steelforce_custom.backoffice.api.supplier_quick_edit.get_quick_edit_data",
		args: { supplier: supplier },
		freeze: true,
		callback: (r) => {
			if (r.message) sf_render_supplier_quick_edit(supplier, r.message, on_saved);
		},
	});
}

var SF_SQE_VAT_DOCUMENT = { vat: "tax_id", type: "document_type", number: "document_number" };

// what a waiting request of somebody else already supplies, shown and not handed over: the fields stay as saved
function sf_sqe_supplies_html(supplies) {
	if (!supplies) return "";
	const requested = supplies.requested || {};
	const labels = { tax_id: __("Tax ID"), cr: __("CR Number"), payment_terms: __("Payment Terms") };
	const parts = Object.keys(labels)
		.filter((key) => requested[key])
		.map((key) => labels[key] + " " + frappe.utils.escape_html(requested[key]));
	if (requested.documents) parts.push(__("{0} supporting document(s)", [requested.documents]));
	const covered = (supplies.covered || []).map((item) => frappe.utils.escape_html(item));
	if (!parts.length && !covered.length) return "";
	return (
		'<div class="alert alert-info">' +
		__("Request {0} is waiting for approval and already supplies: {1}.", [supplies.name, parts.join(", ") || covered.join(", ")]) +
		(covered.length ? " " + __("Once it is approved these no longer block: {0}.", [covered.join(", ")]) : "") +
		" " + __("Shown only: the supplier stays as saved until then.") +
		"</div>"
	);
}

function sf_sqe_all_optional(fields) {
	fields.forEach((df) => {
		df.reqd = 0;
		delete df.mandatory_depends_on;
	});
}

function sf_sqe_hint(supplies, key) {
	const value = supplies && supplies.requested && supplies.requested[key];
	return value
		? __("Requested in {0}: {1} (waiting for approval)", [supplies.name, frappe.utils.escape_html(value)])
		: undefined;
}

function sf_render_supplier_quick_edit(supplier, data, on_saved) {
	const blocking = [].concat(data.blocking || [], data.expired || []);
	const required = data.required_missing || [];
	const supplies_html = sf_sqe_supplies_html(data.waiting_supplies);
	const fields = [
		{
			fieldtype: "HTML",
			options:
				(data.waiting
					? '<div class="alert alert-info">' + (data.waiting.mine
						? __("Your request {0} is waiting for approval: what it asks is shown here, and what you save is added to it.", [data.waiting.name])
						: __("Request {0} by {1} is waiting for approval: nothing else is taken until it is decided.", [data.waiting.name, frappe.utils.escape_html(data.waiting.by)])) + "</div>"
					: "") +
				supplies_html +
				(blocking.length
					? '<div class="alert alert-warning">' +
						__("Currently blocking purchases and payments: {0}", [blocking.join(", ")]) +
						"</div>"
					: supplies_html
						? ""
						: '<div class="alert alert-success">' + __("Nothing currently blocking purchases or payments.") + "</div>") +
				(required.length
					? '<div class="alert alert-info">' + __("Also mandatory, still empty: {0}", [required.join(", ")]) + "</div>"
					: ""),
		},
		// every supplier carries a mobile number and an email (the Create Supplier dialog asks for both)
		{ fieldname: "mobile", fieldtype: "Data", label: __("Mobile Number"), default: data.mobile, reqd: 1 },
		{ fieldname: "email", fieldtype: "Data", options: "Email", label: __("Email"), default: data.email, reqd: 1 },
		{ fieldtype: "Column Break" },
		{ fieldname: "address_line1", fieldtype: "Data", label: __("Address Line 1"), default: data.address_line1 },
		{ fieldname: "address_city", fieldtype: "Data", label: __("City"), default: data.address_city },
		{ fieldtype: "Section Break" },
		{
			fieldname: "tax_id",
			fieldtype: "Data",
			label: __("Tax ID"),
			default: data.tax_id,
			description: sf_sqe_hint(data.waiting_supplies, "tax_id"),
			// not for a Govt / W/O VAT supplier (party_documents.COMPLETENESS_EXEMPT_SUPPLIER_GROUPS)
			reqd: data.tax_id_required ? 1 : 0,
			// the number is also the document below (party_quick_entry.js)
			onchange: () => window.sf_vat_document_sync(d, SF_SQE_VAT_DOCUMENT, "vat"),
		},
		{
			fieldname: "cr",
			fieldtype: "Data",
			label: __("CR Number"),
			default: data.cr,
			description: sf_sqe_hint(data.waiting_supplies, "cr"),
			// a supplier with a Tax ID carries its CR (party_documents.needs_cr), except in the Other Supplier group
			mandatory_depends_on: data.cr_exempt ? "" : "eval:doc.tax_id",
		},
		{ fieldtype: "Column Break" },
		{
			fieldname: "payment_terms",
			fieldtype: "Link",
			options: "Payment Terms Template",
			label: __("Payment Terms"),
			default: data.payment_terms,
			description: sf_sqe_hint(data.waiting_supplies, "payment_terms"),
			// every supplier must carry them, old or new: purchases and payments are refused without
			// (sf_trading/party_documents.py)
			reqd: !data.completeness_exempt && (data.payment_terms_required || data.rules_apply) ? 1 : 0,
		},
	];

	// a supporting document: required while the rules still want one; offered otherwise, so an
	// expired one can be replaced
	const needs = !!data.needs_document;
	fields.push(
		{ fieldtype: "Section Break", label: __("Supporting Document") },
		{
			fieldname: "attachment",
			fieldtype: "Attach",
			label: __("Document Attachment"),
			reqd: needs ? 1 : 0,
			description: data.has_document_row
				? __("Already on file. Attach another only to add or replace a document.")
				: __("Becomes a row of the supplier's Supporting Documents."),
		},
		{ fieldtype: "Column Break" },
		{
			fieldname: "document_type",
			fieldtype: "Link",
			options: "Supporting Document Type",
			label: __("Document Name"),
			// the Tax ID is a document of its own: the VAT Certificate, numbered with it
			default: data.tax_id ? "VAT Certificate" : "Commercial Registration",
			depends_on: "eval:doc.attachment",
			get_query: () => ({ filters: { disabled: 0, applies_to: ["in", ["Customer and Supplier", "Supplier"]] } }),
			onchange: () => window.sf_vat_document_sync(d, SF_SQE_VAT_DOCUMENT, "type"),
		},
		{
			fieldname: "document_number",
			fieldtype: "Data",
			label: __("Document #"),
			default: data.tax_id || "",
			depends_on: "eval:doc.attachment",
		},
		{
			fieldname: "expiry_date",
			fieldtype: "Date",
			label: __("Expiry Date"),
			depends_on: "eval:doc.attachment",
			// the standard types that validate their expiry (party_documents.DOCUMENT_TYPES)
			mandatory_depends_on: "eval:doc.attachment && ['Commercial Registration', 'Trade License', 'National ID / CPR', 'Passport', 'Contract / Agreement'].includes(doc.document_type)",
		}
	);

	// the supplier master rules are switched off in Back Office Settings: nothing here is required
	if (data.rules_on === false) sf_sqe_all_optional(fields);

	const d = new frappe.ui.Dialog({
		title: __("Quick Edit: {0}", [data.supplier_name || supplier]),
		size: "large",
		fields: fields,
		primary_action_label: __("Save"),
		primary_action(values) {
			frappe.call({
				method: "steelforce_custom.backoffice.api.supplier_quick_edit.save_quick_edit_data",
				args: { supplier: supplier, values: values },
				freeze: true,
				freeze_message: __("Saving..."),
				callback: (r) => {
					const result = r.message || {};
					d.hide();
					if ((result.warnings || []).length) {
						frappe.msgprint({
							title: __("Saved, but the supplier still needs attention"),
							indicator: "orange",
							message: result.warnings.join("<br>"),
						});
					} else {
						frappe.show_alert({ message: __("Supplier details saved"), indicator: "green" }, 5);
					}
					if (on_saved) on_saved();
				},
			});
		},
	});
	d._sf_vat_auto_number = (data.tax_id || "").trim();
	d.show();
}
