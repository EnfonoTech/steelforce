// Customer form — auto-fill custom_company when a new Customer is created.
// - Created from a form (Sales Invoice, Sales Order, etc.): use that form's company.
// - Created directly (not from a form): the user's own company (steelforce_custom.backoffice.user_company).

frappe.ui.form.on("Customer", {
	refresh: function(frm) {
		if (!frm.is_new() || frm.doc.custom_company) return;

		// Try to get company from the referring form via route history
		const history = frappe.route_history || [];
		if (history.length >= 2) {
			const prev = history[history.length - 2];
			// prev format: ["Form", "Sales Invoice", "ACC-SINV-2026-00001"]
			if (prev && prev[0] === "Form" && prev[1] && prev[2]) {
				const dt = prev[1], dn = prev[2];

				// Read from in-memory model cache first — works for unsaved forms
				const company_in_memory = frappe.model.get_value(dt, dn, "company");
				if (company_in_memory) {
					frm.set_value("custom_company", company_in_memory);
					return;
				}

				// Fallback to server for saved forms not currently in memory
				frappe.db.get_value(dt, dn, "company", function(r) {
					if (r && r.company && !frm.doc.custom_company) {
						frm.set_value("custom_company", r.company);
					}
				});
				return;
			}
		}

		// No referring form: the company the user works in (steelforce_custom.backoffice.user_company -- their default,
		// else their only permitted company). It used to be filled for a System Manager only, so anyone
		// else saved a customer with no company, which then vanished from their own invoices. The server
		// fills it too (customer_company.set_default_company).
		const default_company = steelforce_custom.backoffice.user_company();
		if (default_company) {
			frm.set_value("custom_company", default_company);
		}
	},
	setup: function (frm) {
		// a credit limit is the customer's own company's (customer_company.validate_credit_limit_company)
		frm.set_query("company", "credit_limits", () =>
			frm.doc.custom_company ? { filters: { name: frm.doc.custom_company } } : {}
		);
	},
});

frappe.ui.form.on("Customer Credit Limit", {
	credit_limits_add: function (frm, cdt, cdn) {
		const row = locals[cdt][cdn];
		if (row && !row.company && frm.doc.custom_company) {
			frappe.model.set_value(cdt, cdn, "company", frm.doc.custom_company);
		}
	},
});
