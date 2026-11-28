"""The minimum selling price on a site whose prices include VAT: the list price is met by the row's rate on the same
footing, and cost (which never includes VAT) by the net rate.

    bench --site <scratch-site> run-tests --skip-before-tests --skip-test-records --module steelforce_custom.tests.test_selling_price_floor
"""

from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

from steelforce_custom.backoffice.api import selling_price_validation as spv


class Doc:
	def __init__(self, **values):
		self.__dict__.update(values)

	def get(self, key, default=None):
		return self.__dict__.get(key, default)


def sale(rate, net_rate):
	row = Doc(idx=1, item_code="BREAD", conversion_factor=1, base_rate=rate, base_net_rate=net_rate)
	return Doc(doctype="Sales Invoice", is_return=0, company_currency="SAR", plc_conversion_rate=1,
		selling_price_list="Standard Selling", items=[row])


def check(doc, list_price=0.0, last_purchase_rate=0.0):
	values = {("Price List", "custom_enforce_min_price"): 0, ("Item", "last_purchase_rate"): last_purchase_rate, ("Item", "is_stock_item"): 0}
	real = frappe.db.get_value

	def get_value(doctype, name=None, field=None, *args, **kwargs):
		if (doctype, field) in values:
			return values[(doctype, field)]
		return real(doctype, name, field, *args, **kwargs)  # the money format's currency symbol

	with patch.object(spv, "_price_list_rate", return_value=list_price), patch.object(spv, "_get_margin_pct", return_value=0), patch.object(
		spv.frappe.db, "get_value", side_effect=get_value
	):
		spv.validate_selling_price(doc)


class TestSellingPriceFloor(FrappeTestCase):
	def test_a_sale_at_the_vat_inclusive_list_price_passes(self):
		check(sale(40, 34.78), list_price=40)

	def test_a_sale_below_the_list_price_is_refused(self):
		with self.assertRaises(frappe.ValidationError):
			check(sale(36, 31.30), list_price=40)

	def test_cost_is_met_by_the_net_rate(self):
		check(sale(34.5, 30.0), last_purchase_rate=30)
		with self.assertRaises(frappe.ValidationError) as refused:
			check(sale(33, 28.70), last_purchase_rate=30)
		self.assertIn("34.49", str(refused.exception))
