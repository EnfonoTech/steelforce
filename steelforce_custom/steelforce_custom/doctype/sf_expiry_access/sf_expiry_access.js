// apps/steelforce_custom/steelforce_custom/sf_trading/doctype/sf_expiry_access/sf_expiry_access.js
//
// Shows, while the manager edits, how many people the roles and names reach.

frappe.ui.form.on("SF Expiry Access", {
	refresh(frm) {
		frm.set_intro(
			__("People named here see the expiry rules chosen below in the Updates Hub. A person responsible for a record always sees their own records."),
			"blue"
		);
		frm.trigger("preview");
	},
	grantees_remove(frm) { frm.trigger("preview"); },
	rules_remove(frm) { frm.trigger("preview"); },
	preview(frm) {
		clearTimeout(frm.__sf_timer);
		frm.__sf_timer = setTimeout(() => {
			const $box = frm.fields_dict.preview_html && frm.fields_dict.preview_html.$wrapper;
			if (!$box) return;
			frappe
				.xcall("steelforce_custom.backoffice.expiry_hub.preview_access", {
					grantees: (frm.doc.grantees || []).map((r) => ({ who_type: r.who_type, role: r.role, user: r.user })),
					rules: (frm.doc.rules || []).map((r) => r.rule),
				})
				.then((r) => {
					const who = r.sample.map(frappe.utils.escape_html).join(", ");
					$box.html(`<p><b>${__("{0} people", [r.count])}</b> ${__("see")} ${r.all_rules ? __("every rule") : __("{0} rules", [r.rules])}.</p>
						${who ? `<p class="text-muted">${who}${r.count > r.sample.length ? " &hellip;" : ""}</p>` : ""}`);
				});
		}, 400);
	},
});

frappe.ui.form.on("SF Expiry Access Grantee", {
	role(frm) { frm.trigger("preview"); },
	user(frm) { frm.trigger("preview"); },
	who_type(frm) { frm.trigger("preview"); },
	grantees_add(frm) { frm.trigger("preview"); },
});

frappe.ui.form.on("SF Expiry Access Rule", {
	rule(frm) { frm.trigger("preview"); },
});
