// steelforce_custom/steelforce_custom/doctype/sf_master_change_request/sf_master_change_request_list.js
frappe.listview_settings["SF Master Change Request"] = {
	add_fields: ["status"],
	get_indicator(doc) {
		const colors = { Pending: "orange", Approved: "green", Rejected: "red", Withdrawn: "grey" };
		return [__(doc.status), colors[doc.status] || "grey", "status,=," + doc.status];
	},
	onload(listview) {
		if (!frappe.route_options) listview.filter_area && listview.filter_area.add([[listview.doctype, "status", "=", "Pending"]]);
	},
};
