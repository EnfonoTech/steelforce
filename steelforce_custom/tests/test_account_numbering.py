"""A new account is numbered in order, the way its parent's other accounts are (steelforce_custom/backoffice/account_numbering.py).

    bench --site <site> run-tests --module steelforce_custom.tests.test_account_numbering
"""

import importlib
from unittest.mock import MagicMock, patch

import frappe
from frappe.tests.utils import FrappeTestCase

from steelforce_custom.backoffice import account_numbering as an


def account(name, number, parent=None, group=0, **extra):
	return frappe._dict(
		name=name, account_number=number, parent_account=parent, is_group=group, account_name=name, **extra
	)


def chart(*rows):
	return an.Chart(rows)


# the shapes of Steel Force's own chart, in miniature
DEBTORS = "130301 - Trade Debtors - SFB"
CREDITORS = "2201 - Trade Creditors - SFB"
INVENTORY = "130901 - Inventory - SFB"
CAPITAL = "3101 - Share Capital - SFB"
ADMIN = "5201 - General & Administration Expenses - SFB"


def steel_force():
	rows = [
		account(DEBTORS, "130301", "13 - Current Assets - SFB", 1),
		account(CREDITORS, "2201", "22 - Current Liabilities - SFB", 1),
		account(INVENTORY, "130901", "13 - Current Assets - SFB", 1),
		account(CAPITAL, "3101", "3 - Equity - SFB", 1),
		account(ADMIN, "5201", "52 - Non Operational Expenditure - SFB", 1),
	]
	# customers: parent digits + initial + serial; some sit under a sub-group prefix (130302)
	for number in ("130301A0001", "130301A0002", "130301M0012", "130301P0001", "130301P0002", "130302A0035", "130302A0034",
			"130302B0001"):
		rows.append(account("C " + number, number, DEBTORS))
	# suppliers: 220102 is the prefix nearly all of them carry
	for number in ("220102A0002", "220102A0057", "220102B0008", "220102T0006", "220102S0021", "220104A0012", "220102M0015"):
		rows.append(account("S " + number, number, CREDITORS))
	rows += [account("I " + n, n, INVENTORY) for n in ("13090100001", "13090100002")]
	rows += [account("K " + n, n, CAPITAL) for n in ("31010100001", "31010100002", "31010100005")]
	rows += [account("G " + n, n, ADMIN, 1) for n in ("520101", "520102", "520106")]
	return chart(*rows)


class TestTheBase(FrappeTestCase):
	def test_a_number_is_its_own_base(self):
		self.assertEqual(an.number_base("130301"), "130301")
		self.assertEqual(an.number_base(" 3101 "), "3101")

	def test_a_range_group_starts_at_its_first_number(self):
		self.assertEqual(an.number_base("1100-1600"), "1100")

	def test_no_number_or_a_word_is_no_base(self):
		for value in (None, "", "  ", "ABC", "A-1"):
			self.assertEqual(an.number_base(value), "", value)


class TestTheInitial(FrappeTestCase):
	def test_the_first_latin_letter_capitalised(self):
		self.assertEqual(an.initial_of("peniel Stainless"), "P")
		self.assertEqual(an.initial_of("7 Seas Trading"), "S")
		self.assertEqual(an.initial_of("(Al) Salam"), "A")

	def test_a_name_with_no_latin_letter(self):
		self.assertEqual(an.initial_of("شركة 123"), an.NO_INITIAL)
		self.assertEqual(an.initial_of(""), an.NO_INITIAL)
		self.assertEqual(an.initial_of(None), an.NO_INITIAL)


class TestAPartyLedger(FrappeTestCase):
	def setUp(self):
		self.chart = steel_force()

	def test_a_customer_takes_the_next_serial_of_its_initial(self):
		self.assertEqual(an.propose(self.chart, DEBTORS, "Peniel Stainless Steel", 0), "130301P0003")

	def test_the_parents_own_digits_are_used_when_it_has_ledgers_under_them(self):
		# 130302A0035 is the highest A, but it belongs to the sub-group prefix: this is 130301's series
		self.assertEqual(an.propose(self.chart, DEBTORS, "Al Takatuf", 0), "130301A0003")

	def test_a_new_initial_starts_at_one(self):
		self.assertEqual(an.propose(self.chart, DEBTORS, "Vayu Media", 0), "130301V0001")

	def test_a_supplier_takes_the_prefix_most_of_its_ledgers_carry(self):
		# no ledger is numbered 2201<letter>...: the group is 2201, its ledgers sit under 220102
		self.assertEqual(an.propose(self.chart, CREDITORS, "Batelco", 0), "220102B0009")
		self.assertEqual(an.propose(self.chart, CREDITORS, "Arab United Steel", 0), "220102A0058")

	def test_the_serial_keeps_the_width_the_series_has(self):
		self.assertEqual(len(an.propose(self.chart, CREDITORS, "Zayani Motors", 0)), len("220102Z0001"))

	def test_a_name_with_no_latin_letter_goes_under_x(self):
		self.assertEqual(an.propose(self.chart, DEBTORS, "شركة", 0), "130301X0001")

	def test_a_group_is_not_a_ledger_and_takes_a_plain_serial(self):
		number = an.propose(self.chart, DEBTORS, "Online Customers", 1)
		self.assertTrue(number.startswith("130301") and number.isdigit(), number)

	def test_a_few_ledgers_that_are_not_a_series_do_not_make_one(self):
		small = chart(account(DEBTORS, "130301", None, 1), account("A", "130301A0001", DEBTORS),
			account("B", "13030100001", DEBTORS), account("C", "13030100002", DEBTORS), account("D", "13030100003", DEBTORS))
		self.assertEqual(an.propose(small, DEBTORS, "Peniel", 0), "13030100004")


class TestAPlainAccount(FrappeTestCase):
	def setUp(self):
		self.chart = steel_force()

	def test_a_ledger_continues_its_parents_serial(self):
		self.assertEqual(an.propose(self.chart, INVENTORY, "Trading Inventory 2", 0), "13090100003")

	def test_the_infix_a_four_digit_parent_gives_its_ledgers_is_kept(self):
		# 3101 + 01 + serial: the width is the series', not worked out from the parent
		self.assertEqual(an.propose(self.chart, CAPITAL, "Another Partner", 0), "31010100006")

	def test_a_group_continues_the_groups_beside_it(self):
		self.assertEqual(an.propose(self.chart, ADMIN, "Financial Expenses", 1), "520107")

	def test_a_range_group_numbers_its_children_from_its_stem(self):
		ranged = chart(account("R", "1100-1600", None, 1), account("a", "1101", "R", 1), account("b", "1102", "R", 1))
		self.assertEqual(an.propose(ranged, "R", "Other", 1), "1103")

	def test_a_parent_numbered_with_trailing_zeros_numbers_its_children_from_the_stem(self):
		fixed = chart(account("P", "5200", None, 1), account("a", "5201", "P"), account("b", "5202", "P"))
		self.assertEqual(an.propose(fixed, "P", "Other", 0), "5203")

	def test_the_first_child_of_a_group_starts_a_series(self):
		# this site's rule: a child is its parent's number and two digits, a group or a ledger alike
		empty = chart(account("P", "130901", None, 1))
		self.assertEqual(an.propose(empty, "P", "Warehouse Stock", 1), "13090101")
		self.assertEqual(an.propose(empty, "P", "Warehouse Stock", 0), "13090101")

	def test_the_first_child_of_a_four_digit_group_is_six_digits(self):
		# Al Tabiah's 1500 Tax Assets has no child yet: its first is 150001, as 1103 -> 110301
		empty = chart(account("P", "1500", None, 1))
		self.assertEqual(an.propose(empty, "P", "Input VAT", 0), "150001")


class TestTheStepASeriesKeeps(FrappeTestCase):
	"""Al Tabiah's top levels count in hundreds (4100, 4200) and tens (4110, 4120), not in ones."""

	def test_hundreds(self):
		income = chart(account("I", "4000", None, 1), account("a", "4100", "I", 1), account("b", "4200", "I", 1))
		self.assertEqual(an.propose(income, "I", "Other Income", 1), "4300")

	def test_tens(self):
		temporary = chart(account("T", "1900", None, 1), account("a", "1910", "T"))
		self.assertEqual(an.propose(temporary, "T", "Suspense", 0), "1920")

	def test_ones_stay_ones(self):
		petty = chart(account("P", "110002", None, 1), *[account(n, n, "P") for n in ("11000201", "11000202", "11000210")])
		self.assertEqual(an.propose(petty, "P", "Petty Cash New", 0), "11000211")

	def test_a_full_series_gives_no_number(self):
		# 1700, 1800, 1900 under 1000: the next hundred is 2000, which is not 1000's any more -- a person types it
		assets = chart(account("A", "1000", None, 1), *[account(n, n, "A", 1) for n in ("1700", "1800", "1900")])
		self.assertIsNone(an.propose(assets, "A", "New Group", 1))

	def test_a_range_group_counts_where_it_starts(self):
		# 2100-2400 is 2100 beside the next one; 2200 .. 2400 are taken under it, so the next free hundred is 2500
		rows = [account("L", "2000", None, 1), account("R", "2100-2400", "L", 1)]
		rows += [account(n, n, "R", 1) for n in ("2200", "2300", "2400")]
		self.assertEqual(an.propose(chart(*rows), "L", "Long Term", 1), "2500")

	def test_a_number_that_is_taken_elsewhere_is_skipped(self):
		rows = list(steel_force().number_of.items())
		taken = chart(*[account(name, number) for name, number in rows],
			account("X", "13090100003", "other"))
		taken.children[INVENTORY] = steel_force().children[INVENTORY]
		self.assertEqual(an.propose(taken, INVENTORY, "Trading Inventory 2", 0), "13090100004")

	def test_the_highest_number_wins_not_the_count(self):
		gappy = chart(account("P", "1301", None, 1), account("a", "130101", "P", 1), account("b", "130105", "P", 1))
		self.assertEqual(an.propose(gappy, "P", "x", 1), "130106")


class TestNothingToDo(FrappeTestCase):
	def test_a_parent_with_no_number_gives_none(self):
		unnumbered = chart(account("P", "", None, 1), account("a", "", "P"))
		self.assertIsNone(an.propose(unnumbered, "P", "x", 0))

	def test_an_unknown_parent_gives_none(self):
		self.assertIsNone(an.propose(steel_force(), "No Such Parent", "x", 0))

	def test_a_word_for_a_number_gives_none(self):
		odd = chart(account("P", "ABC", None, 1))
		self.assertIsNone(an.propose(odd, "P", "x", 0))


class TestTheSwitch(FrappeTestCase):
	"""The reading itself (a switch nobody stored is ON, a field not migrated yet is ON) is switches.py's, tested in
	test_switches.py: here only that this module asks for its own switch."""

	def test_it_asks_the_helper_for_its_own_switch(self):
		for answer in (True, False):
			with patch.object(an.switches, "is_on", return_value=answer) as read:
				self.assertEqual(an.switched_on(), answer)
			read.assert_called_once_with("number_new_accounts")


class TestTheHook(FrappeTestCase):
	def setUp(self):
		on = patch.object(an, "switched_on", return_value=True)
		on.start()
		self.addCleanup(on.stop)
		used = patch.object(an, "chart_of", return_value=steel_force())
		self.chart_of = used.start()
		self.addCleanup(used.stop)

	def doc(self, **values):
		base = dict(account_number="", parent_account=DEBTORS, company="Steel Force Trading WLL",
			account_name="Peniel Stainless Steel", is_group=0)
		base.update(values)
		return frappe._dict(base)

	def test_an_account_with_no_number_gets_the_next_one(self):
		doc = self.doc()
		an.number_new_account(doc, "before_insert")
		self.assertEqual(doc.account_number, "130301P0003")

	def test_the_chart_read_is_the_accounts_own_company(self):
		an.number_new_account(self.doc(), "before_insert")
		self.chart_of.assert_called_once_with("Steel Force Trading WLL")

	def test_a_number_typed_by_hand_is_never_changed(self):
		doc = self.doc(account_number="999")
		an.number_new_account(doc)
		self.assertEqual(doc.account_number, "999")
		self.chart_of.assert_not_called()

	def test_an_account_with_no_parent_is_left_for_a_person(self):
		doc = self.doc(parent_account=None)
		an.number_new_account(doc)
		self.assertEqual(doc.account_number, "")

	def test_a_parent_with_no_number_leaves_the_account_unnumbered(self):
		with patch.object(an, "chart_of", return_value=chart(account("P", "", None, 1))):
			doc = self.doc(parent_account="P")
			an.number_new_account(doc)
		self.assertEqual(doc.account_number, "")

	def test_switched_off_nothing_is_done(self):
		doc = self.doc()
		with patch.object(an, "switched_on", return_value=False):
			an.number_new_account(doc)
		self.assertEqual(doc.account_number, "")
		self.chart_of.assert_not_called()

	def test_a_failure_is_logged_and_the_account_is_made_without_a_number(self):
		doc = self.doc()
		with patch.object(an, "chart_of", side_effect=RuntimeError("boom")), patch.object(an.frappe, "log_error") as log, \
				patch.object(an, "_", side_effect=lambda text: text):
			an.number_new_account(doc)
		self.assertEqual(doc.account_number, "")
		log.assert_called_once()

	def test_the_hook_is_not_registered_here(self):
		# this site numbers new accounts with its own server script "Account Number Auto" (user's choice, 23 Nov 2026);
		# the copy stays in the code, ready if that ever changes
		hooks = importlib.import_module("steelforce_custom.hooks")
		self.assertNotIn("Account", hooks.doc_events)