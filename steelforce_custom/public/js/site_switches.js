// steelforce_custom/public/js/site_switches.js -- this site's Back Office Settings switches, as the desk reads them.
// The copied sf_trading screen scripts ask sfc_on("<switch>") before they do anything, so a feature that is switched off
// in Back Office Settings changes nothing on screen either (backoffice/site_switches.py puts them into the boot).
window.sfc_on = function (key) {
	const switches = (window.frappe && frappe.boot && frappe.boot.sfc_switches) || {};
	return !!switches[key];
};
