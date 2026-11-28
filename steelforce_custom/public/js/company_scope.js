// apps/steelforce_custom/steelforce_custom/public/js/company_scope.js
// The pickers for masters that carry no company of their own -- Branch, Sales Person, Mode of
// Payment, Alternative Cost Center and a row's Price List -- offer only what belongs to the
// document's company (sf_trading/company_scope.py says what "belongs" means for each). Wired
// generically: every such Link on the voucher and on each of its tables, so a field added later is
// covered too. The header Price List is restricted by public/js/branch_price_list.js with the same
// company rule. The server refuses the same thing at save (company_scope.validate_company_links).
(function () {
	const VOUCHERS = [
		"Quotation", "Sales Order", "Sales Invoice", "Delivery Note", "POS Invoice",
		"Supplier Quotation", "Purchase Order", "Purchase Receipt", "Purchase Invoice",
		"Material Request", "Stock Entry", "Stock Reconciliation", "Landed Cost Voucher",
		"Payment Entry", "Journal Entry", "Payment Request", "Payment Advice", "Expense Claim",
	];
	const BUYING = ["Supplier Quotation", "Purchase Order", "Purchase Receipt", "Purchase Invoice", "Material Request"];

	const QUERIES = {
		Branch: (frm) => ({
			query: "steelforce_custom.backoffice.company_scope.branch_query",
			filters: { company: frm.doc.company || "" },
		}),
		"Sales Person": (frm) => ({
			query: "steelforce_custom.backoffice.salesperson_by_company.get_salesperson_query",
			filters: { company: frm.doc.company || "" },
		}),
		"Mode of Payment": (frm) => ({
			query: "steelforce_custom.backoffice.company_scope.mode_of_payment_query",
			// Payment Advice never pays by phone (its own form script said so before this one)
			filters: { company: frm.doc.company || "", exclude_type: frm.doctype === "Payment Advice" ? "Phone" : "" },
		}),
		"Alternative Cost Center": (frm) => (frm.doc.company ? { filters: { cc_company: frm.doc.company } } : {}),
		"Price List": (frm, row) => ({
			query: "steelforce_custom.backoffice.branch_price_list.branch_price_list_query",
			filters: {
				branch: (row && row.branch) || frm.doc.branch || "",
				kind: BUYING.includes(frm.doctype) ? "buying" : "selling",
				company: frm.doc.company || "",
				currency: frm.doc.currency || "",
			},
		}),
	};

	function sf_scope_to_company(frm) {
		(frm.meta.fields || []).forEach((df) => {
			// the header Price List is branch_price_list.js's (same company rule, plus the branch's own lists)
			if (df.fieldtype === "Link" && QUERIES[df.options] && df.options !== "Price List") {
				frm.set_query(df.fieldname, () => QUERIES[df.options](frm));
			}
			if (df.fieldtype === "Table" && df.options) {
				const child = frappe.get_meta(df.options);
				((child && child.fields) || []).forEach((cdf) => {
					if (cdf.fieldtype === "Link" && QUERIES[cdf.options]) {
						frm.set_query(cdf.fieldname, df.fieldname, (doc, cdt, cdn) =>
							QUERIES[cdf.options](frm, locals[cdt] && locals[cdt][cdn])
						);
					}
				});
			}
		});
	}

	VOUCHERS.forEach((doctype) => {
		frappe.ui.form.on(doctype, { onload: sf_scope_to_company, refresh: sf_scope_to_company });
	});

	// Every other form (masters): a table whose rows name their own company -- Item Defaults on Item /
	// Item Group / Brand -- scopes those rows' pickers to the ROW's company; a form with a Company of its
	// own scopes its fields to that. Only where the form has no query of its own already (ERPNext and
	// this app set many in setup / onload); "form-refresh" fires before the form scripts' refresh, so
	// anything they set there still wins.
	const own = (fn) => { fn.__sf_company_scope = true; return fn; };
	const free = (field) => field && (!field.get_query || field.get_query.__sf_company_scope);
	const company_frm = (frm, company) => ({ doctype: frm.doctype, doc: { company: company || "", branch: "", currency: "" } });

	$(document).on("form-refresh", function (e, frm) {
		if (!frm || !frm.meta || VOUCHERS.includes(frm.doctype)) return;
		// a Customer's company is custom_company (sf_trading/customer_company.py)
		const head = frm.doctype === "Customer" ? "custom_company" : "company";
		const has_company = (frm.meta.fields || []).some((df) => df.fieldname === head);
		(frm.meta.fields || []).forEach((df) => {
			if (has_company && df.fieldtype === "Link" && QUERIES[df.options] && free(frm.fields_dict[df.fieldname])) {
				frm.set_query(df.fieldname, own(() => QUERIES[df.options](company_frm(frm, frm.doc[head]))));
			}
			if (df.fieldtype !== "Table" || !df.options || !frm.fields_dict[df.fieldname]) return;
			const child = frappe.get_meta(df.options);
			const fields = (child && child.fields) || [];
			const row_company = fields.some((cdf) => cdf.fieldname === "company");
			if (!row_company && !has_company) return;
			const grid = frm.fields_dict[df.fieldname].grid;
			fields.forEach((cdf) => {
				if (cdf.fieldtype !== "Link" || !QUERIES[cdf.options] || !free(grid && grid.get_field(cdf.fieldname))) return;
				frm.set_query(cdf.fieldname, df.fieldname, own((doc, cdt, cdn) => {
					const row = (locals[cdt] && locals[cdt][cdn]) || {};
					const q = QUERIES[cdf.options](company_frm(frm, row_company ? row.company : doc[head]));
					// a master's default list may be either kind
					if (cdf.options === "Price List") q.filters.kind = "any";
					return q;
				}));
			});
		});
	});

	// A row that named the document's old Price List follows it when the header list changes (a branch
	// of another company priced the rows from that company's list); a row that picked its own keeps it.
	// The server does the same when the branch's default replaces the list (branch_price_list.py).
	// A row with no Price List of its own takes the document's as soon as it gets an item. `items_add`
	// (which copies it on "Add Row") never fires for the first row a new document opens with, nor for rows
	// added by code -- so row 1 used to stay blank. The server fills any still blank at save.
	const ROW_DOCTYPES = { Quotation: "Quotation Item", "Sales Order": "Sales Order Item", "Sales Invoice": "Sales Invoice Item" };
	Object.keys(ROW_DOCTYPES).forEach((doctype) => {
		frappe.ui.form.on(ROW_DOCTYPES[doctype], {
			item_code(frm, cdt, cdn) {
				const row = locals[cdt] && locals[cdt][cdn];
				if (row && row.item_code && !row.custom_price_list && frm.doc.selling_price_list
						&& frappe.meta.has_field(cdt, "custom_price_list")) {
					frappe.model.set_value(cdt, cdn, "custom_price_list", frm.doc.selling_price_list);
				}
			},
		});
	});

	["Quotation", "Sales Order", "Sales Invoice"].forEach((doctype) => {
		const remember = (frm) => { frm.__sf_prev_selling_list = frm.doc.selling_price_list; };
		frappe.ui.form.on(doctype, {
			onload: remember,
			refresh: remember,
			selling_price_list(frm) {
				const prev = frm.__sf_prev_selling_list;
				const now = frm.doc.selling_price_list;
				remember(frm);
				if (!prev || !now || prev === now || frm.doc.docstatus !== 0) return;
				(frm.doc.items || []).forEach((row) => {
					if (row.custom_price_list === prev) {
						frappe.model.set_value(row.doctype, row.name, "custom_price_list", now);
					}
				});
			},
		});
	});
})();
