# steelforce_custom/backoffice/api/attachments_zip.py
"""Download All Attachments: every file attached to one document, in one ZIP.

The form's Attachments sidebar carries a "Download All" button (public/js/attachments_zip.js) that
calls `download`. Only a user who may read the document gets its files, and of those only the ones
they may read themselves (frappe's own File permission). Two files of the same name are kept apart
(name, name (2), ...) instead of the second overwriting the first, and a file missing from disk is
left out and named in a note inside the ZIP rather than failing the download.
"""

import io
import os
import re
import zipfile

import frappe
from frappe import _
from frappe.core.doctype.file.file import has_permission as file_has_permission

#: The most a ZIP may hold, uncompressed -- a document with gigabytes attached would otherwise be read
#: into the worker's memory in one go.
MAX_TOTAL_BYTES = 500 * 1024 * 1024


@frappe.whitelist()
def download(doctype: str, name: str):
	if not frappe.has_permission(doctype, "read", name):
		frappe.throw(_("Not permitted to read {0} {1}").format(_(doctype), name), frappe.PermissionError)

	files = frappe.get_all(
		"File",
		filters={"attached_to_doctype": doctype, "attached_to_name": name, "is_folder": 0},
		fields=["name"],
		order_by="creation asc",
		pluck="name",
	)
	if not files:
		frappe.throw(_("{0} {1} has no attachments.").format(_(doctype), name))

	buffer = io.BytesIO()
	used, missing, total = set(), [], 0
	with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
		for file_name in files:
			file = frappe.get_doc("File", file_name)
			if not file_has_permission(file, "read"):
				continue
			try:
				content = file.get_content()
			except Exception:
				missing.append(file.file_name or file.file_url or file.name)
				continue
			if isinstance(content, str):
				content = content.encode()
			total += len(content or b"")
			if total > MAX_TOTAL_BYTES:
				frappe.throw(_("The attachments are too large to download together ({0} MB at most). Download them one by one.")
					.format(MAX_TOTAL_BYTES // (1024 * 1024)))
			archive.writestr(unique_name(file.file_name or file.name, used), content or b"")
		if missing:
			archive.writestr(unique_name("missing files.txt", used),
				"These attachments could not be read and are not in this ZIP:\n" + "\n".join(missing))

	frappe.response["filename"] = "{0}-{1}-attachments.zip".format(safe(doctype), safe(name))
	frappe.response["filecontent"] = buffer.getvalue()
	frappe.response["type"] = "download"


def unique_name(file_name: str, used: set) -> str:
	"""`file_name`, or `file_name (2)`, `(3)` ... when an earlier file in the ZIP has taken it."""
	file_name = os.path.basename(file_name) or "file"
	stem, ext = os.path.splitext(file_name)
	candidate, n = file_name, 1
	while candidate.lower() in used:
		n += 1
		candidate = "{0} ({1}){2}".format(stem, n, ext)
	used.add(candidate.lower())
	return candidate


def safe(text: str) -> str:
	"""A piece of a download file name: letters, digits, dot, dash and underscore only."""
	return re.sub(r"[^A-Za-z0-9._-]+", "-", str(text)).strip("-") or "document"
