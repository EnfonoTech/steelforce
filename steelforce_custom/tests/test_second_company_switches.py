"""Tests for the second-company switches: Alternative Cost Centers and Inter-Company Purchase Invoice (both off by default).

    bench --site <scratch-site> run-tests --module steelforce_custom.tests.test_second_company_switches
"""

import inspect
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

from steelforce_custom.backoffice import alternative_cost_center, inter_company, site_switches


def doc(doctype, **values):
	d = frappe._dict(values, doctype=doctype)
	d.get = lambda key, default=None: d.__dict__.get(key, default) if key in d.__dict__ else dict.get(d, key, default)
	return d


class TestInterCompanySwitch(FrappeTestCase):
	def test_walk_in_sale_stops_before_the_switch_is_read(self):
		# a POS sale to a walk-in customer must cost nothing: no settings read, no PI attempt
		with patch.object(site_switches, "_on") as on, patch.object(inter_company, "sales_invoice_on_submit") as make:
			site_switches.inter_company_si_submit(doc("Sales Invoice", is_internal_customer=0))
		on.assert_not_called()
		make.assert_not_called()

	def test_internal_sale_follows_the_switch(self):
		si = doc("Sales Invoice", is_internal_customer=1, represents_company="Other Co")
		with patch.object(site_switches, "_on", return_value=False), patch.object(inter_company, "sales_invoice_on_submit") as make:
			site_switches.inter_company_si_submit(si)
		make.assert_not_called()
		with patch.object(site_switches, "_on", return_value=True), patch.object(inter_company, "sales_invoice_on_submit") as make:
			site_switches.inter_company_si_submit(si)
		make.assert_called_once()

	def test_no_process_wide_patch_is_copied(self):
		# sf_trading swaps ERPNext's get_item_warehouse / frappe.defaults.get_defaults while it makes the PI; that swap would
		# reach the trading site's requests in the same server process, so the copy must not do it
		source = inspect.getsource(inter_company)
		self.assertNotIn("apply_patch(", source)
		self.assertNotIn("apply_defaults_patch(", source)


class TestAlternativeCostCenterSwitch(FrappeTestCase):
	def test_a_document_without_the_field_costs_no_settings_read(self):
		with patch.object(alternative_cost_center, "carriers", return_value=["Journal Entry"]), patch.object(
			site_switches, "_on"
		) as on, patch.object(alternative_cost_center, "validate_voucher") as check:
			site_switches.alt_cc_validate(doc("ToDo"))
		on.assert_not_called()
		check.assert_not_called()

	def test_a_carrier_is_checked_only_while_switched_on(self):
		je = doc("Journal Entry", company="X")
		with patch.object(alternative_cost_center, "carriers", return_value=["Journal Entry"]):
			with patch.object(site_switches, "_on", return_value=False), patch.object(alternative_cost_center, "validate_voucher") as check:
				site_switches.alt_cc_validate(je)
			check.assert_not_called()
			with patch.object(site_switches, "_on", return_value=True), patch.object(alternative_cost_center, "validate_voucher") as check:
				site_switches.alt_cc_validate(je)
			check.assert_called_once()

	def test_settings_save_queues_the_dimension_job_only_on_a_change(self):
		settings = doc("Back Office Settings", alternative_cost_centers=1, master_rules_from="2026-01-01")
		cases = (
			(None, True),  # ticked, never made: make it
			(frappe._dict(name="D", fieldname="f", disabled=0), False),  # ticked, already on: nothing
			(frappe._dict(name="D", fieldname="f", disabled=1), True),  # ticked, made earlier and disabled: enable it
		)
		for dimension, queued in cases:
			with patch.object(site_switches, "_alt_cc_dimension", return_value=dimension), patch.object(frappe, "enqueue") as enqueue, patch.object(
				frappe, "msgprint"
			):
				site_switches.on_settings_update(settings)
			self.assertEqual(enqueue.called, queued, dimension)
		settings.alternative_cost_centers = 0
		for dimension, queued in ((None, False), (frappe._dict(name="D", fieldname="f", disabled=0), True)):
			with patch.object(site_switches, "_alt_cc_dimension", return_value=dimension), patch.object(frappe, "enqueue") as enqueue:
				site_switches.on_settings_update(settings)
			self.assertEqual(enqueue.called, queued, dimension)


class TestKeepDocumentsToCompany(FrappeTestCase):
	"""Standard, no switch: each document keeps to its own company (sf_trading 0.1.173-0.1.180)."""

	def test_registered_for_every_document(self):
		events = frappe.get_hooks("doc_events")
		for doctype in ("Sales Invoice", "POS Invoice", "Purchase Invoice", "Payment Entry", "Journal Entry", "Customer", "Item"):
			self.assertIn("steelforce_custom.backoffice.company_scope.validate_company_links", events.get(doctype, {}).get("validate", []), doctype)
		self.assertIn("steelforce_custom.backoffice.company_letter_head.set_company_letter_head", events["Sales Invoice"]["validate"])
		self.assertIn("steelforce_custom.backoffice.sales_tax_template.replace_other_company_template", events["Sales Invoice"]["before_validate"])
		self.assertNotIn("keep_documents_to_company", site_switches.DESK_SWITCHES)

	def test_another_companys_master_is_refused(self):
		from steelforce_custom.backoffice import company_scope

		si = frappe.get_doc({"doctype": "Sales Invoice", "company": "Sister Co", "selling_price_list": "Their List"})
		with patch.object(company_scope, "allowed", side_effect=lambda doctype, name, company, currencies=(): name != "Their List"):
			with self.assertRaises(frappe.ValidationError):
				company_scope.validate_company_links(si)
		with patch.object(company_scope, "allowed", return_value=True):
			company_scope.validate_company_links(si)

	def test_a_master_with_no_company_is_offered_everywhere(self):
		from steelforce_custom.backoffice import company_scope

		with patch.dict(company_scope.OWNERS, {"Mode of Payment": lambda name: None}):
			self.assertTrue(company_scope.allowed("Mode of Payment", "Cash", "Any Co"))
		with patch.dict(company_scope.OWNERS, {"Mode of Payment": lambda name: {"Sister Co"}}):
			self.assertFalse(company_scope.allowed("Mode of Payment", "Cash", "Any Co"))
			self.assertTrue(company_scope.allowed("Mode of Payment", "Cash", "Sister Co"))

	def test_the_company_letter_head_replaces_only_a_default(self):
		from steelforce_custom.backoffice import company_letter_head

		for current, expected in (("Site Default", "Own Head"), (None, "Own Head"), ("Picked On Purpose", "Picked On Purpose")):
			si = frappe.get_doc({"doctype": "Sales Invoice", "company": "Sister Co", "letter_head": current})
			with patch.object(company_letter_head.frappe, "get_cached_value", return_value="Own Head"), patch.object(
				company_letter_head, "_replaceable", return_value={"Site Default"}
			):
				company_letter_head.set_company_letter_head(si)
			self.assertEqual(si.letter_head, expected, current)

	def test_the_picker_script_has_no_switch(self):
		source = open(frappe.get_app_path("steelforce_custom", "public", "js", "company_scope.js")).read()
		self.assertNotIn("sfc_on", source)


class TestSecondCompanyHooks(FrappeTestCase):
	def test_only_the_switched_wrappers_are_registered(self):
		events = frappe.get_hooks("doc_events")
		every = events.get("*", {}).get("validate", [])
		self.assertIn("steelforce_custom.backoffice.site_switches.alt_cc_validate", every)
		self.assertNotIn("steelforce_custom.backoffice.alternative_cost_center.validate_voucher", every)
		submit = events.get("Sales Invoice", {}).get("on_submit", [])
		self.assertIn("steelforce_custom.backoffice.site_switches.inter_company_si_submit", submit)
		self.assertNotIn("steelforce_custom.backoffice.inter_company.sales_invoice_on_submit", submit)
		self.assertNotIn("steelforce_custom.backoffice.alternative_cost_center.ensure_dimension", frappe.get_hooks("after_migrate"))
