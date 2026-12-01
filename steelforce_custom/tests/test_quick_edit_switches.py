"""The Quick Edit dialogs and the Supplier CR field ask for nothing while the master rules are switched off.

    bench --site <scratch-site> run-tests --skip-before-tests --skip-test-records --module steelforce_custom.tests.test_quick_edit_switches
"""

import json
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

from steelforce_custom.backoffice.api import customer_quick_edit as cqe
from steelforce_custom.backoffice.api import supplier_quick_edit as sqe


class TestQuickEditSwitches(FrappeTestCase):
	def test_customer_dialog_names_nothing_while_the_rules_are_off(self):
		data = cqe.rules_off({
			"missing": {"company_fields": ["Commercial Registration Number"], "any_phone": ["at least one contact number"]},
			"master_rules": {"applies": True, "has_document_row": False, "missing": ["Payment Terms"]},
			"waiting_supplies": {"name": "MCR-1", "covered": ["Payment Terms"]},
		})
		self.assertFalse(data["rules_on"])
		self.assertEqual(data["missing"], {"company_fields": [], "any_phone": []})
		self.assertEqual((data["master_rules"]["applies"], data["master_rules"]["missing"]), (False, []))
		self.assertEqual(data["waiting_supplies"]["covered"], [])

	def test_supplier_dialog_names_nothing_while_the_rules_are_off(self):
		data = sqe.rules_off({"blocking": ["Payment Terms"], "expired": ["CR expired"], "required_missing": ["Email"],
			"tax_id_required": True, "payment_terms_required": True, "rules_apply": True, "needs_document": True,
			"cr_exempt": False, "waiting_supplies": None})
		self.assertFalse(data["rules_on"])
		for key in ("blocking", "expired", "required_missing"):
			self.assertEqual(data[key], [])
		for key in ("tax_id_required", "payment_terms_required", "rules_apply", "needs_document"):
			self.assertFalse(data[key])
		self.assertTrue(data["cr_exempt"])

	def test_the_endpoints_follow_the_switches(self):
		customer = frappe.db.get_value("Customer", {}, "name")
		supplier = frappe.db.get_value("Supplier", {}, "name")
		for on in (True, False):
			if customer:
				with patch.object(cqe.site_switches, "customer_rules_on", return_value=on):
					self.assertEqual(cqe.get_quick_edit_data(customer)["rules_on"], on)
			if supplier:
				with patch.object(sqe.site_switches, "supplier_rules_on", return_value=on):
					self.assertEqual(sqe.get_quick_edit_data(supplier)["rules_on"], on)

	def test_supplier_cr_is_mandatory_only_under_the_supplier_rules(self):
		path = frappe.get_app_path("steelforce_custom", "fixtures", "custom_field.json")
		field = next(f for f in json.load(open(path)) if f["name"] == "Supplier-custom_commercial_registration_number")
		self.assertIn("sfc_on('supplier_rules')", field["mandatory_depends_on"])
