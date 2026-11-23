// sf_trading/public/js/attachments_zip.js
// "Download All" under a form's Attachments in the sidebar: every file attached to the document in one
// ZIP, one click (sf_trading/api/attachments_zip.py). Shown on every doctype's form once the document
// has an attachment; a new, unsaved document has none.

(function () {
	const Attachments = frappe.ui.form && frappe.ui.form.Attachments;
	if (!Attachments || Attachments.prototype.__sf_zip) return;
	Attachments.prototype.__sf_zip = true;

	const refresh = Attachments.prototype.refresh;
	Attachments.prototype.refresh = function () {
		refresh.apply(this, arguments);
		sf_zip_button(this);
	};

	function sf_zip_button(attachments) {
		const frm = attachments.frm;
		let $button = attachments.parent.find(".sf-download-all-attachments");
		const count = frm.doc.__islocal ? 0 : (attachments.get_attachments() || []).length;

		if (!count) {
			$button.remove();
			return;
		}
		if (!$button.length) {
			$button = $(`
				<li class="sf-download-all-attachments">
					<a class="btn btn-xs btn-default ellipsis" style="margin: 4px 0 6px;">
						${frappe.utils.icon("download", "xs")}
						<span class="sf-zip-label"></span>
					</a>
				</li>`);
			$button.find("a").on("click", (e) => {
				e.preventDefault();
				open_url_post("/api/method/steelforce_custom.backoffice.api.attachments_zip.download", {
					doctype: frm.doctype,
					name: frm.docname,
				});
			});
		}
		// always under the list of files: frappe redraws the rows right after the Attachments heading, so a button
		// placed there once would end up above the files on one form and below them on another
		const $rows = attachments.parent.find(".attachment-row");
		$button.insertAfter($rows.length ? $rows.last() : attachments.parent.find(".attachments-actions"));
		$button.find(".sf-zip-label").text(__("Download All ({0})", [count]));
	}
})();
