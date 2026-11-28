# steelforce_custom/backoffice/pdc_draft.py
"""A cheque received on a sale waits in Draft until it is confirmed.

When a Sales Invoice or a Sales Order is paid by cheque, its Payment Entry (payment type Receive) is made but not
submitted: the cheque is in hand, not yet confirmed, so the invoice stays unpaid -- Overdue once its due date has
passed -- and the order's advance is not counted until the entry is submitted through its normal approval. Cash
taken in the same collection is submitted as before. A cheque paid out (a refund on a return) is submitted as
before too.

While it waits the cheque is "Pending Confirmation" in the PDC Report and a "Cheque Collection Pending" line in the
DCR. Its amount is still owed on the invoice / order, so a second collection could take the same money again:
`pending_cheques` is what the two collection endpoints hold back.

**A switch, OFF until it is ticked** (Back Office Settings > "Keep a cheque received on a sale in Draft until it is
confirmed", `enabled`; owner, 2026-11-18, "turn on switch ... for better control"). It decides whether a NEW cheque is
left in Draft (`keep_in_draft`, which both collection endpoints ask) and whether the PDC Report and the DCR read a draft
cheque the new way. Off, every sale takes a cheque as it did before this feature. Cheques already waiting in Draft when it
is switched off are not forgotten: they are still held back from a second collection, still move from an order to its
invoice, and still show on the invoice's payment popup.
"""

import frappe
from frappe import _
from frappe.utils import flt

from steelforce_custom.backoffice import switches

SWITCH = "pdc_cheques_stay_in_draft"

#: what the PDC Report calls a cheque received and waiting in Draft
PENDING_CONFIRMATION = "Pending Confirmation"


# a cheque: its Mode of Payment carries ZATCA payment means code 20 (what the PDC Report lists), or a branch flags
# it for PDC (Branch Configuration, what the payment popups offer as cheque). Any other draft Payment Entry -- one
# made by hand, of any other mode -- is left out of everything here.
CHEQUE_MODE = """(
	EXISTS (SELECT 1 FROM `tabMode of Payment` cq_mop
		WHERE cq_mop.name = pe.mode_of_payment AND TRIM(COALESCE(cq_mop.custom_zatca_payment_means_code, '')) = '20')
	OR EXISTS (SELECT 1 FROM `tabBranch Configuration Mode of Payment` cq_bcm
		WHERE cq_bcm.mode_of_payment = pe.mode_of_payment AND cq_bcm.for_pdc = 1)
)"""


def pending_cheques(reference_doctype: str, reference_name: str) -> float:
	"""What draft cheques received (Payment Entries, Receive) already allocate against this document."""
	total = frappe.db.sql(
		f"""
		SELECT SUM(per.allocated_amount)
		FROM `tabPayment Entry Reference` per
		JOIN `tabPayment Entry` pe ON pe.name = per.parent
		WHERE pe.docstatus = 0 AND pe.payment_type = 'Receive' AND {CHEQUE_MODE}
			AND per.reference_doctype = %s AND per.reference_name = %s
		""",
		(reference_doctype, reference_name),
	)
	return flt(total[0][0]) if total else 0.0


def enabled() -> bool:
	"""The switch: OFF unless somebody ticked it (a switch nobody stored is OFF, see switches.py)."""
	return switches.is_on(SWITCH, default=False)


def keep_in_draft(pe) -> bool:
	"""Is this Payment Entry a cheque received on a sale, to be left in Draft? Only while the switch is on."""
	return pe.payment_type == "Receive" and enabled()



def move_order_cheques_to_invoice(doc, method=None):
	"""Sales Invoice on_submit: a cheque taken on a Sales Order and still waiting in Draft goes to the invoice made
	from that order, the way a confirmed advance does.

	A submitted advance reaches the invoice through its Advances table (overrides/sales_invoice_advance.py), but
	that table takes submitted entries only. So the draft Payment Entry's reference row moves from the Sales Order
	to this Sales Invoice -- as much of it as the invoice owes; any rest stays on the order, for a later invoice --
	and the cheque shows in the invoice's Connections, its amount is held back from a second collection on the
	invoice (`pending_cheques`), and submitting it pays the invoice.
	"""
	if doc.get("is_return") or doc.docstatus != 1:
		return
	orders = list(dict.fromkeys(row.sales_order for row in doc.items if row.get("sales_order")))
	if not orders:
		return
	parents = frappe.db.sql_list(
		f"""
		SELECT DISTINCT pe.name
		FROM `tabPayment Entry Reference` per
		JOIN `tabPayment Entry` pe ON pe.name = per.parent
		WHERE pe.docstatus = 0 AND pe.payment_type = 'Receive' AND pe.party = %(customer)s AND {CHEQUE_MODE}
			AND per.reference_doctype = 'Sales Order' AND per.reference_name IN %(orders)s
		ORDER BY pe.creation
		""",
		{"customer": doc.customer, "orders": tuple(orders)},
	)
	if not parents:
		return

	precision = doc.precision("outstanding_amount")
	owed = flt(frappe.db.get_value("Sales Invoice", doc.name, "outstanding_amount"), precision)
	owed = flt(owed - pending_cheques("Sales Invoice", doc.name), precision)
	for parent in parents:
		if owed <= 0:
			break
		pe = frappe.get_doc("Payment Entry", parent)
		changed = False
		for ref in list(pe.references):
			if owed <= 0:
				break
			if ref.reference_doctype != "Sales Order" or ref.reference_name not in orders:
				continue
			take = min(flt(ref.allocated_amount), owed)
			if take <= 0:
				continue
			rest = flt(ref.allocated_amount) - take
			if rest > 0.0001:
				ref.allocated_amount = rest
			else:
				pe.remove(ref)
			pe.append("references", {
				"reference_doctype": "Sales Invoice",
				"reference_name": doc.name,
				"due_date": doc.get("due_date"),
				"total_amount": doc.grand_total,
				"outstanding_amount": owed,
				"allocated_amount": take,
			})
			owed = flt(owed - take, precision)
			changed = True
		if changed:
			pe.flags.ignore_permissions = True
			pe.save()
			pe.add_comment("Comment", _("Cheque moved from {0} to {1}, made from it.").format(", ".join(orders), doc.name))


@frappe.whitelist()
def cheques_waiting_for_invoice(sales_invoice: str) -> float:
	"""For the payment popup: cheques waiting in Draft that already pay this invoice -- on the invoice itself, or,
	while it is a draft, on the Sales Orders it bills (they move to it on submit, `move_order_cheques_to_invoice`).
	"""
	frappe.has_permission("Sales Invoice", "read", sales_invoice, throw=True)
	doc = frappe.get_doc("Sales Invoice", sales_invoice)
	waiting = pending_cheques("Sales Invoice", doc.name)
	if doc.docstatus == 0 and not doc.get("is_return"):
		for order in dict.fromkeys(row.sales_order for row in doc.items if row.get("sales_order")):
			waiting += pending_cheques("Sales Order", order)
	return flt(waiting, doc.precision("outstanding_amount"))
