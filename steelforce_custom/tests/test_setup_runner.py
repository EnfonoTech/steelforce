"""after_migrate runs every setup step even when one fails, retries a step once, and still reports the failure.

    bench --site <scratch-site> run-tests --skip-before-tests --skip-test-records --module steelforce_custom.tests.test_setup_runner
"""

from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

from steelforce_custom.backoffice import setup

CALLS = []


def ok_step():
	CALLS.append("ok")


def flaky_step():
	CALLS.append("flaky")
	if CALLS.count("flaky") == 1:
		raise Exception("Duplicate column name")


def broken_step():
	CALLS.append("broken")
	raise Exception("always")


def steps(*names):
	return [__name__ + "." + n for n in names]


class TestSetupRunner(FrappeTestCase):
	def setUp(self):
		CALLS.clear()

	def run_steps(self, names):
		with patch.object(setup.frappe, "get_hooks", return_value=steps(*names)), patch.object(setup.frappe, "log_error"), patch.object(
			setup.frappe.db, "commit"
		), patch.object(setup.frappe.db, "rollback"), patch.object(setup.frappe, "clear_cache"):
			setup.run_after_migrate()

	def test_a_step_that_fails_once_is_tried_again(self):
		self.run_steps(["flaky_step", "ok_step"])
		self.assertEqual(CALLS, ["flaky", "flaky", "ok"])

	def test_a_broken_step_does_not_stop_the_rest_and_is_reported(self):
		with self.assertRaises(Exception) as raised:
			self.run_steps(["broken_step", "ok_step"])
		self.assertEqual(CALLS, ["broken", "broken", "ok"])
		self.assertIn("broken_step", str(raised.exception))

	def test_the_only_after_migrate_hook_is_the_runner(self):
		import importlib

		hooks = importlib.import_module("steelforce_custom.hooks")
		self.assertEqual(hooks.after_migrate, ["steelforce_custom.backoffice.setup.run_after_migrate"])
		self.assertEqual(hooks.sfc_after_migrate_steps[0], "steelforce_custom.backoffice.setup.after_migrate")
		self.assertEqual(hooks.sfc_after_migrate_steps[-1], "steelforce_custom.backoffice.setup.finish")
