"""Back Office Settings > Optional Features: every switch there starts unticked, and no sale (desk or POS) is
price-checked until someone ticks it.

    bench --site <scratch-site> run-tests --skip-before-tests --skip-test-records --module steelforce_custom.tests.test_optional_features

(--skip-before-tests: ERPNext's before_tests hook deletes every Item Price of the site.)
"""

from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

from steelforce_custom.backoffice import site_switches

SETTINGS = "Back Office Settings"
TAB = "optional_features_tab"


def tab_checks():
	meta = frappe.get_meta(SETTINGS)
	fields = meta.fields
	start = next(i for i, df in enumerate(fields) if df.fieldname == TAB)
	end = next((i for i in range(start + 1, len(fields)) if fields[i].fieldtype == "Tab Break"), len(fields))
	return [df for df in fields[start:end] if df.fieldtype == "Check"]


class TestOptionalFeatures(FrappeTestCase):
	def test_every_switch_of_the_tab_starts_unticked(self):
		checks = tab_checks()
		self.assertGreaterEqual(len(checks), 13)
		self.assertEqual([df.fieldname for df in checks if str(df.default or "0") != "0"], [])

	def test_every_switch_of_the_tab_sits_under_a_named_section(self):
		meta = frappe.get_meta(SETTINGS)
		fields = meta.fields
		start = next(i for i, df in enumerate(fields) if df.fieldname == TAB)
		self.assertEqual(fields[start + 1].fieldtype, "Section Break")
		for df in fields[start:]:
			if df.fieldtype in ("Tab Break", "Section Break"):
				self.assertTrue(df.label, df.fieldname)

	def test_no_sale_is_price_checked_while_the_switch_was_never_set(self):
		for is_pos in (0, 1):
			with patch.object(site_switches.frappe.db, "sql", return_value=()), patch.object(
				site_switches, "validate_selling_price"
			) as check:
				site_switches.selling_price_check(frappe._dict(doctype="Sales Invoice", is_pos=is_pos))
			check.assert_not_called()

	def test_desk_and_pos_sales_follow_the_one_switch(self):
		for is_pos in (0, 1):
			sale = frappe._dict(doctype="Sales Invoice", is_pos=is_pos)
			with patch.object(site_switches.switches, "is_on", return_value=False), patch.object(site_switches, "validate_selling_price") as check:
				site_switches.selling_price_check(sale)
			check.assert_not_called()
			with patch.object(site_switches.switches, "is_on", return_value=True), patch.object(site_switches, "validate_selling_price") as check:
				site_switches.selling_price_check(sale)
			check.assert_called_once()

	def test_overdue_alerts_follow_the_switch(self):
		from steelforce_custom.backoffice.api import overdue_notifications

		for on in (False, True):
			with patch.object(site_switches, "_on", return_value=on), patch.object(overdue_notifications, "notify_overdue_invoices") as notify:
				site_switches.overdue_alerts()
			self.assertEqual(notify.called, on)
		self.assertNotIn(
			"steelforce_custom.backoffice.api.overdue_notifications.notify_overdue_invoices", frappe.get_hooks("scheduler_events").get("daily", [])
		)

	def test_stock_reconciliation_account_follows_the_switch(self):
		from erpnext.stock.doctype.stock_reconciliation import stock_reconciliation as core

		from steelforce_custom.backoffice import stock_reconciliation_account as sra

		reco = frappe._dict(doctype="Stock Reconciliation", purpose="Stock Reconciliation", company="X", expense_account="")
		for on in (False, True):
			with patch.object(site_switches, "_on", return_value=on), patch.object(sra, "set_difference_account") as fill, patch.object(
				sra, "validate_difference_account"
			) as check, patch.object(sra, "get_difference_account", return_value="Own") as own, patch.object(
				core, "get_difference_account", return_value="Core"
			):
				site_switches.stock_reco_set_account(reco)
				site_switches.stock_reco_validate(reco)
				answer = site_switches.stock_reco_difference_account("Stock Reconciliation", "X")
			self.assertEqual((fill.called, check.called, own.called), (on, on, on))
			self.assertEqual(answer, "Own" if on else "Core")

	def test_return_quantities_follow_the_switch(self):
		self.assertEqual(site_switches.DESK_SWITCHES["negate_return_quantities"], "negate_return_quantities")
		source = open(frappe.get_app_path("steelforce_custom", "public", "js", "return_qty_autofix.js")).read()
		self.assertEqual(source.count("switched_on()"), 3)

	def test_the_desk_warning_follows_the_switch(self):
		self.assertEqual(site_switches.DESK_SWITCHES["selling_price_check"], site_switches.PRICE_SWITCH)
		self.assertIn('sfc_on("selling_price_check")', open(frappe.get_app_path("steelforce_custom", "public", "js", "selling_price_realtime.js")).read())
