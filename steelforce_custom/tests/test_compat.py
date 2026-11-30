"""Queries that read columns only newer ERPNext releases have still run on ERPNext 15.69.

    bench --site <scratch-site> run-tests --skip-before-tests --skip-test-records --module steelforce_custom.tests.test_compat
"""

from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

from steelforce_custom.backoffice import compat


def old_release(doctype, column):
	return False


class TestCompat(FrappeTestCase):
	def test_newer_release_keeps_the_delinked_check(self):
		with patch.object(compat, "has_column", return_value=True):
			self.assertEqual(compat.advance_in_force("aple"), "aple.delinked = 0")
			self.assertEqual(compat.advance_filters({"event": "Submit"}), {"delinked": 0, "event": "Submit"})

	def test_older_release_counts_every_advance_row(self):
		with patch.object(compat, "has_column", side_effect=old_release):
			self.assertEqual(compat.advance_in_force("aple"), "1 = 1")
			self.assertEqual(compat.advance_filters({"event": "Submit"}), {"event": "Submit"})
			aple = frappe.qb.DocType("Advance Payment Ledger Entry")
			self.assertNotIn("delinked", str(frappe.qb.from_(aple).select(aple.name).where(compat.advance_in_force_qb(aple))))

	def test_older_release_reads_the_order_from_the_advance_ledger(self):
		with patch.object(compat, "has_column", side_effect=old_release):
			columns = compat.advance_order_columns("per", "pe")
		self.assertNotIn("per.advance_voucher", columns)
		rows = frappe.db.sql(
			f"""select per.name, {columns} from `tabPayment Entry Reference` per
			join `tabPayment Entry` pe on pe.name = per.parent limit 5""",
			as_dict=True,
		)
		for row in rows:
			self.assertIn(row.advance_voucher_type, (None, "Sales Order"))
