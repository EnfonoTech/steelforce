// apps/steelforce_custom/steelforce_custom/sf_trading/doctype/sf_expiry_rule/sf_expiry_rule.js
//
// Offers the real fields of the chosen DocType in the field boxes, and a "Try this rule" button that
// shows what the settings find today -- so a rule is right before anybody relies on it.

frappe.ui.form.on("SF Expiry Rule", {
	refresh(frm) {
		frm.trigger("load_fields");
		frm.add_custom_button(__("Try this rule"), () => frm.trigger("try_rule"));
		frm.set_intro(
			__("A rule says where an expiry date is kept. Who sees it is set in SF Expiry Access."),
			"blue"
		);
		frm.trigger("paint_try");
	},

	source_doctype(frm) {
		["child_table", "date_field", "title_field", "label_field", "number_field", "days_ahead_field", "grace_days_field", "responsible_field"].forEach((f) => frm.set_value(f, ""));
		frm.trigger("load_fields");
	},

	child_table(frm) {
		["date_field", "label_field", "number_field", "days_ahead_field", "grace_days_field"].forEach((f) => frm.set_value(f, ""));
		frm.trigger("load_fields");
	},

	// the dropdowns of the field boxes
	load_fields(frm) {
		if (!frm.doc.source_doctype) return;
		const offer = (fieldname, fieldtypes, meta) => {
			const control = frm.fields_dict[fieldname];
			if (!control || !control.set_data) return;
			const layout = ["Section Break", "Column Break", "Tab Break", "HTML", "Button", "Table", "Table MultiSelect", "Image", "Heading"];
			const list = (meta.fields || [])
				.filter((df) => (fieldtypes ? fieldtypes.includes(df.fieldtype) : !layout.includes(df.fieldtype)))
				.map((df) => ({ value: df.fieldname, label: `${df.label || df.fieldname} (${df.fieldname})` }));
			control.set_data(list);
		};
		frappe.model.with_doctype(frm.doc.source_doctype, () => {
			const meta = frappe.get_meta(frm.doc.source_doctype);
			const tables = (meta.fields || [])
				.filter((df) => ["Table", "Table MultiSelect"].includes(df.fieldtype))
				.map((df) => ({ value: df.fieldname, label: `${df.label || df.fieldname} (${df.options})` }));
			if (frm.fields_dict.child_table && frm.fields_dict.child_table.set_data) frm.fields_dict.child_table.set_data(tables);
			offer("title_field", null, meta);

			const row_fields = (row_meta) => {
				offer("date_field", ["Date", "Datetime"], row_meta);
				offer("label_field", null, row_meta);
				offer("number_field", null, row_meta);
				offer("days_ahead_field", ["Int", "Float"], row_meta);
				offer("grace_days_field", ["Int", "Float"], row_meta);
			};
			const table = tables.find((t) => t.value === frm.doc.child_table);
			if (frm.doc.child_table && table) {
				const child = (meta.fields.find((df) => df.fieldname === frm.doc.child_table) || {}).options;
				frappe.model.with_doctype(child, () => row_fields(frappe.get_meta(child)));
			} else {
				row_fields(meta);
			}
		});
	},

	try_rule(frm) {
		const doc = Object.assign({}, frm.doc);
		frappe
			.xcall("steelforce_custom.backoffice.expiry_hub.preview_rule", { rule: doc })
			.then((r) => {
				frm.__sf_try = r;
				frm.trigger("paint_try");
				frm.scroll_to_field("try_html");
			});
	},

	paint_try(frm) {
		const $box = frm.fields_dict.try_html && frm.fields_dict.try_html.$wrapper;
		if (!$box) return;
		const r = frm.__sf_try;
		if (!r) {
			$box.html(`<p class="text-muted">${__("Press \"Try this rule\" to see what it finds today.")}</p>`);
			return;
		}
		const esc = frappe.utils.escape_html;
		const rows = r.sample
			.map(
				(s) => `<tr><td>${esc(s.title)}</td><td>${esc(s.document)}</td><td>${esc(s.number)}</td>
					<td>${esc(frappe.datetime.str_to_user(s.expiry_date))}</td><td class="text-right">${s.days_left}</td></tr>`
			)
			.join("");
		$box.html(`
			<p><b>${__("{0} records inside the window", [r.total])}</b>
				&middot; ${__("{0} expired", [r.counts.expired])}
				&middot; ${__("{0} within a week", [r.counts.week])}
				&middot; ${__("{0} later", [r.counts.later])}</p>
			${rows ? `<table class="table table-bordered table-sm"><thead><tr><th>${__("Record")}</th><th>${__("Document")}</th><th>${__("Number")}</th><th>${__("Expiry Date")}</th><th class="text-right">${__("Days")}</th></tr></thead><tbody>${rows}</tbody></table>` : ""}
			${r.total > r.sample.length ? `<p class="text-muted">${__("The first {0} are shown.", [r.sample.length])}</p>` : ""}`);
	},
});
