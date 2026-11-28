// apps/steelforce_custom/steelforce_custom/public/js/user_company.js
// The company the logged-in user works in -- the browser twin of sf_trading/company.py
// get_user_company. The site carries several companies (Bahrain BHD, Oman OMR, ...), so a form
// with no company of its own must not fall back to the site's default company (Bahrain) for a
// user who works somewhere else (2026-11-26, Oman go-live).
//   1. the user's default Company (honours a Company user permission with Is Default ticked);
//   2. else the only company the user is permitted;
//   3. else, only for a user with no Company restriction at all, the site's default company;
//   4. else "" -- the caller asks the user to pick one.
frappe.provide("steelforce_custom.backoffice");

steelforce_custom.backoffice.user_company = function () {
	const own = frappe.defaults.get_user_default("Company");
	if (own) return own;
	const permitted = [
		...new Set(((frappe.defaults.get_user_permissions() || {}).Company || []).map((p) => p.doc)),
	];
	if (permitted.length === 1) return permitted[0];
	if (!permitted.length) return frappe.defaults.get_default("company") || "";
	return "";
};
