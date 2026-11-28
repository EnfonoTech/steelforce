// sf_trading/public/js/alternative_cost_center_reports.js
// The Alternative Cost Center is an Accounting Dimension, and ERPNext puts a filter for every enabled Accounting
// Dimension on its core reports (erpnext.utils.add_dimensions). On the Profit and Loss, Gross Profit, Balance Sheet,
// Trial Balance and the rest that filter only confuses: those reports are the company's own books, which were
// posted under its own cost centre, so cutting them by another company's cost centre shows a slice of the paying
// company, not what was charged to the other company. Only the MIS reports read the value
// (sf_trading/alternative_cost_center.py) and they do not use this filter.
// The dimension stays enabled, because disabling it would stop ERPNext carrying the value from a voucher to its
// ledger entry. The filter is refused here instead. The General Ledger keeps it, to find the vouchers that carry one.

(function () {
	if (typeof erpnext === "undefined" || !erpnext.utils || !erpnext.utils.add_dimensions) return;

	const FIELD = "alternative_cost_center";
	const KEEP = ["General Ledger"];
	const add_dimensions = erpnext.utils.add_dimensions;
	const splice = Array.prototype.splice;

	erpnext.utils.add_dimensions = function (report_name, index) {
		const report = frappe.query_reports[report_name];
		// this site: only while Back Office Settings > Alternative Cost Centers is ticked (site_switches.js); unticked,
		// the dimension is disabled and ERPNext offers no such filter anyway
		if (report && Array.isArray(report.filters) && !KEEP.includes(report_name) && sfc_on("alternative_cost_centers")) {
			// the dimension filters are spliced into this array once the server has answered: turn ours away then
			Object.defineProperty(report.filters, "splice", {
				configurable: true,
				writable: true,
				value: function (...args) {
					if (args.length < 3) return splice.apply(this, args);
					const [start, delete_count, ...filters] = args;
					return splice.call(this, start, delete_count, ...filters.filter((df) => df.fieldname !== FIELD));
				},
			});
		}
		return add_dimensions.apply(this, arguments);
	};
})();
