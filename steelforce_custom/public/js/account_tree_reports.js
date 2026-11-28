// Chart of Accounts > Financial Statements: adds Trial-Balance (the Net Trial Balance) right after the
// standard Trial Balance.
//
// ERPNext builds that dropdown from a fixed list inside account_tree.js (erpnext/accounts/doctype/
// account/account_tree.js), so a report of ours can only get in by wrapping the tree's onload. This file
// is appended to that tree JS through the `doctype_tree_js` hook, so it runs after the core file has
// defined frappe.treeview_settings["Account"].

(function () {
	const settings = frappe.treeview_settings && frappe.treeview_settings["Account"];
	if (!settings || settings.sf_financial_statements_reports) return;
	settings.sf_financial_statements_reports = true;

	const REPORTS = ["Trial-Balance"];
	const GROUP = "Financial Statements";
	const AFTER = "Trial Balance";

	const core_onload = settings.onload;
	settings.onload = function (treeview) {
		if (core_onload) core_onload.apply(this, arguments);

		const page = treeview.page;
		const company = () => page.fields_dict.company.get_value();

		let anchor = null;
		const menu = page.get_inner_group_button(__(GROUP)).find(".dropdown-menu");
		// the standard report's own item; a missing one (renamed, removed) leaves ours at the end
		const standard = menu.find(`a.dropdown-item[data-label="${encodeURIComponent(__(AFTER))}"]`);
		if (standard.length) anchor = standard;

		for (const report of REPORTS) {
			const item = page.add_inner_button(
				__(report),
				function () {
					frappe.set_route("query-report", report, { company: company() });
				},
				__(GROUP)
			);
			// add_inner_button gives nothing back when the item is already in the group
			if (item && item.length && anchor) {
				item.insertAfter(anchor);
				anchor = item;
			}
		}
	};
})();
