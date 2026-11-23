// apps/steelforce_custom/steelforce_custom/sf_trading/doctype/sf_expiry_rule/sf_expiry_rule_list.js

frappe.listview_settings["SF Expiry Rule"] = {
	add_fields: ["enabled", "category", "source_doctype"],
	get_indicator(doc) {
		return doc.enabled ? [__("Enabled"), "green", "enabled,=,1"] : [__("Off"), "gray", "enabled,=,0"];
	},
	onload(listview) {
		listview.page.add_inner_button(__("Add the standard rules"), () => {
			frappe.confirm(
				__("Add the standard expiry rules and accesses this site does not have yet? Nothing you already set up is changed."),
				() =>
					frappe.xcall("steelforce_custom.backoffice.expiry_hub.add_standard_rules").then((r) => {
						frappe.show_alert({
							message: __("{0} rules and {1} accesses added", [r.rules.length, r.accesses.length]),
							indicator: "green",
						});
						listview.refresh();
					})
			);
		});
	},
};
