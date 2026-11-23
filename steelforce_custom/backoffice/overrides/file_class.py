# steelforce_custom/backoffice/overrides/file_class.py
"""File, with an attachment named after the document it is attached to: "<voucher number>-<original name>".

A file attached to a saved document keeps its own name and extension, prefixed with the document's number and a
hyphen -- `invoice.pdf` attached to ACC-SINV-2026-00012 becomes `ACC-SINV-2026-00012-invoice.pdf`. The name is
set in `set_file_name`, which the stock File runs in before_insert before it writes the file, so the file on disk
(its URL, and the name a browser downloads it as) carries the same name, not only the File record.

The same file attached to the same document again gets a name of its own -- `...-invoice (2).pdf` -- so it is a row
of its own in the form's Attachments, which lists one row per file name: the attachment count, the rows and the
"Download All" ZIP stay one for one, and removing a row removes that attachment alone (Frappe removes every
attachment of the name removed). The copy points at the same file on disk.

Left as they are:
  * a folder, and a file attached to nothing;
  * a file of a document not saved yet (its name is a temporary "new-..." one);
  * a name that already starts with the document's number -- an attachment copied again, or named by hand.
"""

import os

import frappe
from frappe.core.doctype.file.file import File

SEPARATOR = "-"


class CustomFile(File):
	def set_file_name(self):
		super().set_file_name()
		self.file_name = voucher_file_name(self.file_name, self.attached_to_name, self.is_folder)
		if self.is_new() and not self.is_folder and self.attached_to_doctype and self.attached_to_name:
			taken = frappe.get_all(
				"File",
				filters={"attached_to_doctype": self.attached_to_doctype, "attached_to_name": self.attached_to_name,
					"is_folder": 0},
				pluck="file_name",
			)
			self.file_name = free_name(self.file_name, taken)


def free_name(file_name, taken):
	"""`file_name`, or `name (2).ext`, `(3)` ... when an attachment of the document already has that name."""
	taken = {name.lower() for name in taken or [] if name}
	if not file_name or file_name.lower() not in taken:
		return file_name
	stem, ext = os.path.splitext(file_name)
	n = 2
	while f"{stem} ({n}){ext}".lower() in taken:
		n += 1
	return f"{stem} ({n}){ext}"


def voucher_file_name(file_name, voucher, is_folder=0):
	"""`file_name` prefixed with the voucher number, or as it is when there is nothing to prefix it with."""
	if is_folder or not file_name or not voucher:
		return file_name
	voucher = str(voucher).replace("/", "_").strip()
	if not voucher or voucher.startswith("new-"):
		return file_name
	prefix = voucher + SEPARATOR
	if file_name.lower().startswith(prefix.lower()):
		return file_name
	return prefix + file_name
