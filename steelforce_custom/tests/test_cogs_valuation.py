"""COGS / Transfer Cost Breakdown follow the ledger's own valuation: FIFO and LIFO queues, purchase returns, batches.

    bench --site <scratch-site> run-tests --skip-before-tests --skip-test-records --module steelforce_custom.tests.test_cogs_valuation
"""

from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

from steelforce_custom.backoffice import cogs_breakdown as cb


def sle(name, voucher_no, qty, qty_after, svd=0.0, stock_value=0.0, voucher_type="Stock Entry", rate=0.0, bundle=None):
	return frappe._dict(name=name, item_code="ITEM", warehouse="WH", voucher_type=voucher_type, voucher_no=voucher_no,
		posting_date="2026-11-01", posted="2026-11-01 10:00:00", creation=name, actual_qty=qty, qty_after_transaction=qty_after,
		stock_value_difference=svd, stock_value=stock_value, valuation_rate=rate, serial_and_batch_bundle=bundle)


def queue(*layers):
	return [frappe._dict(voucher_type="Purchase Invoice", voucher_no=v, posting_date=None, qty=q, value=q * r, rate=r) for v, q, r in layers]


class TestQueues(FrappeTestCase):
	def test_fifo_takes_the_oldest_layer_first(self):
		parts = cb._take_layers(queue(("A", 5, 10), ("B", 5, 12)), 7)
		self.assertEqual([(p.voucher_no, p.qty, p.value) for p in parts], [("A", 5, 50), ("B", 2, 24)])

	def test_lifo_takes_the_newest_layer_first(self):
		parts = cb._take_layers(queue(("A", 5, 10), ("B", 5, 12)), 7, lifo=True)
		self.assertEqual([(p.voucher_no, p.qty) for p in parts], [("B", 5), ("A", 2)])

	def test_a_purchase_return_leaves_from_its_own_receipt(self):
		parts = cb._take_layers(queue(("A", 5, 10), ("B", 5, 12)), 3, prefer=("Purchase Invoice", "B"))
		self.assertEqual([(p.voucher_no, p.qty) for p in parts], [("B", 3)])

	def test_split_leaves_the_balance_as_it_was(self):
		balance = cb.Balance(queue(("A", 5, 10), ("B", 5, 12)), method="FIFO")
		cb.split(balance, 7)
		self.assertEqual([layer.qty for layer in balance], [5, 5])

	def test_the_queue_follows_receipts_issues_and_a_reconciliation(self):
		layers = []
		cb._apply_queue(layers, sle("1", "R1", 10, 10, svd=100, stock_value=100))
		cb._apply_queue(layers, sle("2", "R2", 5, 15, svd=60, stock_value=160))
		cb._apply_queue(layers, sle("3", "I1", -12, 3, svd=-124, stock_value=36))
		self.assertEqual([(x.voucher_no, x.qty) for x in layers], [("R2", 3)])
		cb._apply_queue(layers, sle("4", "SR1", 7, 10, voucher_type=cb.RECONCILIATION, rate=11, stock_value=110))
		self.assertEqual([(x.voucher_no, x.qty, x.rate) for x in layers], [("SR1", 10, 11)])
		cb._apply_queue(layers, sle("5", "I2", -10, 0, svd=-110))
		self.assertEqual(layers, [])

	def test_walking_back_finds_the_receipts_the_bin_still_holds(self):
		# the bin held 12 before the line: the last 5 + 4 received in full, 3 of the 10 before them
		line = sle("9", "OUT", -2, 10, svd=-18)
		history = [sle("8", "R3", 5, 12, svd=60), sle("7", "ISSUE", -3, 7, svd=-30), sle("6", "R2", 4, 10, svd=40),
			sle("5", "ISSUE2", -6, 6, svd=-54), sle("4", "R1", 10, 12, svd=90)]
		with patch.object(cb.frappe.db, "sql", return_value=history), patch.object(cb, "return_source", return_value=None):
			layers = cb._queue_before(line)
		self.assertEqual([(x.voucher_no, round(x.qty, 6), round(x.rate, 6)) for x in layers], [("R1", 3, 9), ("R2", 4, 10), ("R3", 5, 12)])


class TestBatches(FrappeTestCase):
	def balance(self):
		by_batch = {"B1": queue(("MFG1", 4, 10)), "B2": queue(("MFG2", 2, 6), ("TR1", 2, 8))}
		return cb.Balance([x for v in by_batch.values() for x in v], method=cb.BATCH, by_batch=by_batch, out_batches={"B1": 2, "B2": 2})

	def test_each_batch_gives_what_the_bundle_took(self):
		parts = cb.split(self.balance(), 4)
		self.assertEqual(sorted((p.batch_no, p.voucher_no, p.qty, p.value) for p in parts),
			[("B1", "MFG1", 2, 20), ("B2", "MFG2", 1, 6), ("B2", "TR1", 1, 8)])

	def test_a_chain_follows_one_batch(self):
		parts = cb.split(self.balance(), 1, batch_no="B1")
		self.assertEqual([(p.batch_no, p.voucher_no, p.qty) for p in parts], [("B1", "MFG1", 1)])

	def test_a_line_that_disagrees_with_its_own_bundle_says_so(self):
		balance = self.balance()
		balance.bundle_value = 34.0  # what the bundle's rows add up to
		line = sle("1", "SI1", -4, 4, svd=-30.0, bundle="BUNDLE")
		ex = cb.explain(line, balance)
		self.assertEqual(ex.flag, cb.DIFFERS)
		self.assertIn("batch bundle", ex.rows[-1].gap)


class TestEmptiedBin(FrappeTestCase):
	def test_the_last_line_out_takes_the_bins_rounding(self):
		balance = cb.Balance(queue(("A", 0.3, 23.919)), method="FIFO")
		line = sle("1", "ISSUE", -0.3, 0, svd=-7.24, stock_value=0)
		ex = cb.explain(line, balance)
		self.assertEqual(ex.flag, cb.OK)
		self.assertAlmostEqual(sum(r.value for r in ex.rows), 7.24, places=6)
		self.assertIn("emptied", ex.rows[-1].gap)
