# steelforce_custom/tests/test_mis_basis.py
"""The Alternative Cost Center on this site (16 Dec 2026): any cost centre may be named, this company's included, and the
MIS Profit and Loss shows the books by default, each line at its alternative cost centre on Based On = Alternative Cost
Center. The same rules as sf_trading 0.1.254 (its tests cover the rest of the report).

The database is patched at the module's own seams, so nothing is created or read:

    bench --site tabiah.local run-tests --app steelforce_custom --module steelforce_custom.tests.test_mis_basis --skip-before-tests --skip-test-records
"""

from datetime import date
from unittest.mock import MagicMock, patch

import frappe
from frappe.tests.utils import FrappeTestCase

from steelforce_custom.backoffice import alternative_cost_center as acc
from steelforce_custom.backoffice import company_scope as cs
from steelforce_custom.backoffice import mis_profit_loss as mis

CO, OTHER = "Al Tabiah", "Steel Force Industries KSA"
ALTS = {"Faisaliya - AT": (CO, "Faisaliya - AT"), "Doha - AT": (CO, "Doha - AT"), "Main - SFI": (OTHER, "Main - SFI")}
SALE, RENT = "4110 - Sales - AT", "5210 - Rent - AT"
ACCOUNTS = {
	SALE: {"section": "REVENUE", "label": SALE, "root": "Income", "base": "Sales"},
	RENT: {"section": "OPEX", "label": RENT, "root": "Expense", "base": "Rent"},
}
ON = date(2026, 12, 7)
BOOKS, ALT = mis.BASES


class NoRates(mis.Rates):
	@staticmethod
	def lookup(*_a):
		return 1.0


def run(own, columns, based_on=ALT, allowed=None):
	with patch.object(mis.frappe, "get_cached_value", MagicMock(return_value="AT"), create=True):
		model = mis.build_model(own, [], ACCOUNTS, {}, ALTS, CO, columns, NoRates("SAR"), based_on=based_on, allowed=allowed)
	out = mis.Out(model.columns, "SAR", 0)
	totals = mis.statement_rows(model, out, "Sections and Accounts", True)
	return totals, mis.bridge_rows(model, out, CO, totals["net"] or [0.0] * model.n)


def total_column():
	return mis.Columns("Period", [{"label": "Dec", "from": date(2026, 12, 1), "to": date(2026, 12, 31)}])


class TestAnyCostCentre(FrappeTestCase):
	def test_a_cost_centre_of_the_vouchers_own_company_is_accepted(self):
		doc = frappe._dict(doctype="Journal Entry", company=CO, accounts=[frappe._dict(idx=1, alternative_cost_center="Doha - AT")])
		with patch.object(acc, "carriers", return_value=["Journal Entry"]), \
				patch.object(acc, "places", return_value=[("Row 1", "Doha - AT")]), \
				patch.object(acc.frappe, "get_all", MagicMock(return_value=[frappe._dict(name="Doha - AT", disabled=0)]), create=True):
			acc.validate_voucher(doc)

	def test_a_disabled_one_is_still_refused(self):
		doc = frappe._dict(doctype="Journal Entry", company=CO)
		with patch.object(acc, "carriers", return_value=["Journal Entry"]), \
				patch.object(acc, "places", return_value=[("Row 1", "Old - AT")]), \
				patch.object(acc.frappe, "get_all", MagicMock(return_value=[frappe._dict(name="Old - AT", disabled=1)]), create=True), \
				self.assertRaises(frappe.ValidationError):
			acc.validate_voucher(doc)

	def test_company_scope_does_not_own_the_alternative_cost_center(self):
		self.assertNotIn("Alternative Cost Center", cs.OWNERS)


class TestTheBasis(FrappeTestCase):
	def test_the_books_basis_moves_nothing(self):
		own = [(RENT, ON, "Faisaliya - AT", "Doha - AT", -100.0), (RENT, ON, "Faisaliya - AT", "Main - SFI", -50.0)]
		cols = mis.cost_centre_columns(own, [], ALTS, CO, based_on=BOOKS)
		self.assertEqual([i["key"] for i in cols.items], ["Faisaliya - AT"])
		totals, bridge = run(own, cols, based_on=BOOKS)
		self.assertEqual((totals["net"], bridge["out"], bridge["in"]), ([-150.0], [0.0], [0.0]))

	def test_the_alternative_basis_moves_between_this_companys_cost_centres(self):
		own = [(SALE, ON, "Faisaliya - AT", "", 500.0), (RENT, ON, "Faisaliya - AT", "Doha - AT", -100.0)]
		cols = mis.cost_centre_columns(own, [], ALTS, CO, based_on=ALT)
		self.assertEqual([i["key"] for i in cols.items], ["Doha - AT", "Faisaliya - AT"])
		totals, bridge = run(own, cols)
		self.assertEqual(totals["net"], [-100.0, 500.0])
		self.assertEqual(bridge["difference"], [0.0, 0.0])

	def test_a_move_across_the_cost_centre_filter_is_charged_out_and_in(self):
		own = [(RENT, ON, "Faisaliya - AT", "Doha - AT", -100.0), (RENT, ON, "Doha - AT", "Faisaliya - AT", -40.0)]
		totals, bridge = run(own, total_column(), allowed={"Faisaliya - AT"})
		self.assertEqual((totals["net"], bridge["books"], bridge["out"], bridge["in"], bridge["difference"]), ([-40.0], [-100.0], [-100.0], [-40.0], [0.0]))

	def test_another_company_takes_it_on_the_alternative_basis(self):
		totals, bridge = run([(RENT, ON, "Faisaliya - AT", "Main - SFI", -50.0)], total_column())
		self.assertEqual((totals["net"], bridge["out"], bridge["difference"]), ([0.0], [-50.0], [0.0]))

	def test_an_unknown_basis_is_refused_and_none_means_the_books(self):
		f = frappe._dict(company=CO, from_date="2026-12-01", to_date="2026-12-31", based_on="Branch")
		with patch.object(mis.frappe, "has_permission", MagicMock(return_value=True), create=True), self.assertRaises(frappe.ValidationError):
			mis.validate(f)
		f = frappe._dict(company=CO, from_date="2026-12-01", to_date="2026-12-31")
		with patch.object(mis.frappe, "has_permission", MagicMock(return_value=True), create=True), patch.object(mis, "validate_scope"):
			mis.validate(f)
		self.assertEqual(f.based_on, BOOKS)
