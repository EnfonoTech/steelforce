// sf_trading: Inter Company Branch - filter branches by buying company
// (this site: only while Back Office Settings > Inter-Company Purchase Invoice is ticked -- site_switches.js)
frappe.ui.form.on("Sales Invoice", {
	onload: function (frm) {
		if (!sfc_on("inter_company_invoices")) return;
		frm.set_query("inter_company_branch", function () {
			if (!frm.doc.represents_company) {
				return { filters: { name: "" } };
			}
			return {
				query: "steelforce_custom.steelforce_custom.doctype.inter_company_branch.inter_company_branch.get_branches_for_company",
				filters: { company: frm.doc.represents_company },
			};
		});
	},
});
