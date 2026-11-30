# steelforce_custom/backoffice/cogs_breakdown.py
"""How a cost was reached: the engine behind COGS Cost Breakdown and Transfer Cost Breakdown.

Read only. Nothing here posts or changes an entry; both reports recompute from the Stock Ledger every
time they open, so a backdated entry shows its new cost on the next open with nothing flagged.

THE METHOD
----------
The replay follows the valuation the ledger itself used, per line:

  * Moving Average items (sf_trading's site): the outgoing rate is the warehouse balance value / qty just
    before the movement, so the cost is taken pro rata from every document in the bin (below).
  * FIFO items without batches (this site's default): the oldest stock goes first. The bin is held as a
    queue of layers, one per document that brought stock in, oldest first; a movement takes from the
    front of it (`_queue_before`, `_apply_queue`). LIFO takes from the back.
  * Batch items (a Serial and Batch Bundle on the line, batch-wise valuation): ERPNext values each batch
    on its own -- the batch's moving average in that warehouse (erpnext BatchNoValuation). Each batch is
    replayed from its Serial and Batch Entries, pro rata within the batch, and the line takes from each of
    its batches what the bundle says it took (`_batch_snapshots`).

Moving Average blends everything in the warehouse into one rate, so "which documents is this cost
made of" can only be answered pro rata. The warehouse balance just before a movement is held as
buckets, one per document that brought stock in: an inbound entry adds to its document's bucket, an
outbound entry takes the same share out of every bucket, so the buckets always add up to the balance
qty and value. A movement of q units is then q x (bucket qty / balance qty) from each bucket, at that
bucket's own rate -- which adds up to the movement's own value.

"Adds up to" is checked, not assumed: `explain` compares the buckets with the ledger's own balance and
the rows with the line's own value, flags a line that does not match, and adds an explicit row for
whatever the replay cannot explain, so the rows under a line sum to the line to within rounding.

TRANSFERS THROUGH "In Transit"
------------------------------
About half of the transfers go through a plain warehouse called "In Transit": a Send moves stock into
it and an Accept moves it out, as two ordinary Material Transfers. Nothing links an Accept to its Send
(no outgoing_stock_entry, no custom field), and the transit bin is valued at Moving Average like any
other, so an Accept draws pro rata from everything that sat in transit at that moment, never from
"its" Send. The breakdown shows exactly that mix, and Expand Transfer Chain follows each Send back to
where it came from.

WHERE THE REPLAY STARTS
-----------------------
Not at the beginning of time. A Stock Reconciliation resets the balance and the rate (it is shown as
one source row), and a balance that falls to zero leaves nothing behind; the replay starts at the
latest of either before the movement. That keeps one breakdown to one item in one warehouse over a
short stretch of ledger, which matters with well over a hundred thousand entries. The ledger is read
once per item and warehouse and every line of it is answered from that one pass.

NEGATIVE STOCK
--------------
Stock Settings no longer allow it, but the history holds entries written while the migration ran, and
a replay reads history. Stock that arrives over a negative balance is worth only what is left above
zero, so the bucket is seeded from the ledger's own balance (qty after, stock value), not from the
quantity received. A line that left more than the bin held is flagged `NEGATIVE`, and the part that
came from no bin is shown as its own row.

Amounts are company currency (the Stock Ledger's own values); quantities are in stock UOM.
"""

from collections import defaultdict

import frappe
from frappe import _
from frappe.utils import cint, flt

from steelforce_custom.backoffice.query import IN_BATCH


def sle_fields(alias: str = "") -> str:
	"""The Stock Ledger Entry columns the breakdown reads; `alias` qualifies them inside a join."""
	a = f"{alias}." if alias else ""
	return (
		f"{a}name, {a}item_code, {a}warehouse, {a}voucher_type, {a}voucher_no, {a}voucher_detail_no, "
		f"{a}posting_date, coalesce({a}posting_datetime, timestamp({a}posting_date, {a}posting_time)) as posted, "
		f"{a}creation, {a}actual_qty, {a}qty_after_transaction, {a}stock_value, {a}stock_value_difference, "
		f"{a}valuation_rate, {a}company, {a}serial_and_batch_bundle"
	)


#: a posting moment that is never NULL, for ordering ledger entries
POSTED = "coalesce(posting_datetime, timestamp(posting_date, posting_time))"
SLE_FIELDS = sle_fields()
RECONCILIATION = "Stock Reconciliation"
#: below this a bucket is rounding left over, not stock
EPSILON = 1e-9
#: ledger quantities carry nine decimals; a gap smaller than this is float noise, not a missing movement
QTY_TOLERANCE = 1e-6
#: how many hops back a chain of transfers is followed when the user asks for it
MAX_CHAIN_DEPTH = 5
#: ...and how many when only the original sources are listed: the chain folds into one level, so going
#: deeper adds no rows, only lookups (still under the same budget)
ORIGIN_CHAIN_DEPTH = 10
#: transfer hops one report run may look up before it stops following chains (each hop is a few queries)
MAX_CHAIN_LOOKUPS = 500
#: names per IN (...), the house batch size (query.py) that keeps a statement far below sqlparse's token cap
CHUNK = IN_BATCH

#: a gap under this share of a line is accumulated rounding (see tolerance)
REL_TOLERANCE = 0.001

#: how a line's own value compares with what the replay gives
OK = "ok"
NEGATIVE = "negative"
DIFFERS = "differs"
#: a return line against the sale it returns: stock restocked at what it was sold at, or not
RETURN_OK = "return_ok"
RETURN_DIFFERS = "return_differs"
#: a return with no original invoice (most of them here): ERPNext restocks it at the current valuation rate
RETURN_STANDALONE = "return_standalone"
#: a transfer line whose receiving leg is worth something other than what left the source
GAP = "gap"
#: flags that put a line on the "lines to review" list. A standalone return is routine, so it is not one.
REVIEW_FLAGS = (NEGATIVE, DIFFERS, RETURN_DIFFERS, GAP)
#: a return is restocked "at a different cost" when it is further than this share from the sale's
RETURN_RATE_TOLERANCE = 0.01
#: "Over 5x cost": a margin that high is a price typed wrong far more often than a bargain
HIGH_MARGIN_RATIO = 5

#: the item table that carries a stock voucher's rows, for its sales amount and cost centre
SALES_ITEM_DOCTYPE = {"Delivery Note": "Delivery Note Item", "Sales Invoice": "Sales Invoice Item"}
#: stock-receiving vouchers whose item rows split the cost into price, taxes and landed cost
RECEIPT_ITEM_DOCTYPE = {
	"Purchase Receipt": "Purchase Receipt Item",
	"Purchase Invoice": "Purchase Invoice Item",
}
#: where the GL books the cost of stock that left: Cost of Goods Sold, or -- where the company holds a
#: delivered-but-unbilled note's cost until it is invoiced (sdbnb.py) -- Stock Delivered But Not Billed
COST_ACCOUNT_TYPES = ("Cost of Goods Sold", "Stock Delivered But Not Billed")
#: User Permission doctypes that narrow what a stock voucher may show
SCOPED_DOCTYPES = ("Company", "Customer", "Branch", "Warehouse", "Cost Center")


def chunks(values, size: int = CHUNK):
	values = list(values)
	for i in range(0, len(values), size):
		yield values[i : i + size]


def tolerance(value: float = 0.0) -> float:
	"""The largest gap that is rounding rather than a missing movement.

	Never less than one and a half of the smallest currency unit. Against a line it is also a
	thousandth of the line: the ledger rounds every entry to the currency's decimals while the replay
	takes exact shares, so a bin with hundreds of movements since its last reconciliation drifts by a few
	fils (measured on the live ledger: 1.5-10 fils on lines of 4-520 BHD, 0.001%-0.04%)."""
	precision = cint(frappe.get_system_settings("currency_precision")) or 2
	return max(1.5 * 10**-precision, REL_TOLERANCE * abs(value))


def default_valuation_method() -> str:
	return frappe.db.get_single_value("Stock Settings", "valuation_method") or "FIFO"


def valuation_method(item_code: str) -> str:
	return frappe.get_cached_value("Item", item_code, "valuation_method") or default_valuation_method()


# ---------------------------------------------------------------------------
# Ledger reads
# ---------------------------------------------------------------------------
def voucher_entries(voucher_type: str, voucher_no: str) -> list:
	"""The live Stock Ledger Entries a voucher made, in posting order."""
	return entries_for_vouchers([(voucher_type, voucher_no)]).get((voucher_type, voucher_no), [])


def entries_for_vouchers(vouchers) -> dict:
	"""{(voucher_type, voucher_no): its live ledger entries in posting order}, a query per type and chunk."""
	by_type = defaultdict(list)
	for voucher_type, voucher_no in vouchers:
		by_type[voucher_type].append(voucher_no)

	out = defaultdict(list)
	for voucher_type, names in by_type.items():
		for chunk in chunks(names):
			rows = frappe.db.sql(
				f"""select {SLE_FIELDS} from `tabStock Ledger Entry`
				where voucher_type = %s and voucher_no in %s and is_cancelled = 0
				order by posted, creation""",
				(voucher_type, tuple(chunk)),
				as_dict=True,
			)
			for e in rows:
				out[(e.voucher_type, e.voucher_no)].append(e)
	return out


def transfer_legs(voucher_no: str, item_code: str) -> list:
	"""The legs a Material Transfer took one item out of its source warehouse(s) with."""
	return frappe.db.sql(
		f"""select {SLE_FIELDS} from `tabStock Ledger Entry`
		where voucher_type = 'Stock Entry' and voucher_no = %s and item_code = %s
		  and actual_qty < 0 and is_cancelled = 0
		order by posted, creation""",
		(voucher_no, item_code),
		as_dict=True,
	)


def _start_of_replay(entry):
	"""The latest Stock Reconciliation, or point where the balance fell to zero, before this entry."""
	rows = frappe.db.sql(
		f"""select {SLE_FIELDS} from `tabStock Ledger Entry`
		where item_code = %(item)s and warehouse = %(wh)s and is_cancelled = 0
		  and ({POSTED} < %(posted)s or ({POSTED} = %(posted)s and creation < %(creation)s))
		  and (voucher_type = %(reco)s or qty_after_transaction <= 0)
		order by posted desc, creation desc limit 1""",
		{
			"item": entry.item_code,
			"wh": entry.warehouse,
			"posted": entry.posted,
			"creation": entry.creation,
			"reco": RECONCILIATION,
		},
		as_dict=True,
	)
	return rows[0] if rows else None


def _read_window(item_code: str, warehouse: str, start, last) -> list:
	"""Ledger entries of one item in one warehouse from `start` (included; none = the beginning) through `last`."""
	conditions = [
		"item_code = %(item)s",
		"warehouse = %(wh)s",
		"is_cancelled = 0",
		f"({POSTED} < %(posted)s or ({POSTED} = %(posted)s and creation <= %(creation)s))",
	]
	values = {"item": item_code, "wh": warehouse, "posted": last.posted, "creation": last.creation}
	if start:
		# the reset entry itself is read (a reconciliation is the first bucket); a zero point is not
		conditions.append(
			f"({POSTED} > %(s_posted)s or ({POSTED} = %(s_posted)s and creation >= %(s_creation)s))"
		)
		values.update(s_posted=start.posted, s_creation=start.creation)
	return frappe.db.sql(
		f"""select {SLE_FIELDS} from `tabStock Ledger Entry`
		where {" and ".join(conditions)} order by posted, creation""",
		values,
		as_dict=True,
	)


# ---------------------------------------------------------------------------
# The replay
# ---------------------------------------------------------------------------
def balance_before(entry) -> frappe._dict:
	"""The warehouse balance just before this entry: qty, value and the Moving Average rate."""
	qty = flt(entry.qty_after_transaction) - flt(entry.actual_qty)
	value = flt(entry.stock_value) - flt(entry.stock_value_difference)
	return frappe._dict(qty=qty, value=value, rate=(value / qty) if qty else 0)


def _bucket(e, qty, value):
	return frappe._dict(
		voucher_type=e.voucher_type,
		voucher_no=e.voucher_no,
		posting_date=e.posting_date,
		qty=flt(qty),
		value=flt(value),
		rate=0,
	)


def _apply(buckets: dict, e) -> None:
	"""Move the buckets past one ledger entry, the way Moving Average does."""
	key = (e.voucher_type, e.voucher_no)
	qty_after = flt(e.qty_after_transaction)
	qty = flt(e.actual_qty)

	if e.voucher_type == RECONCILIATION:
		buckets.clear()
		if qty_after > EPSILON:
			buckets[key] = _bucket(e, qty_after, e.stock_value)
		return
	if qty_after <= EPSILON:
		# the bin is empty (or negative): nothing before this is stock any more
		buckets.clear()
		return

	if qty > 0:
		if qty_after - qty <= EPSILON:
			# arrived over an empty or negative bin: only what is above zero is stock, and the
			# ledger's own balance value is what it is worth -- not the quantity that was received
			buckets.clear()
			buckets[key] = _bucket(e, qty_after, e.stock_value)
			return
		bucket = buckets.get(key) or _bucket(e, 0, 0)
		bucket.qty += qty
		bucket.value += flt(e.stock_value_difference)
		buckets[key] = bucket
	elif qty < 0:
		held = sum(b.qty for b in buckets.values())
		if held <= EPSILON:
			return
		# Moving Average takes the same share out of everything in the warehouse
		keep = max(0.0, 1 + qty / held)
		for b in buckets.values():
			b.qty *= keep
			b.value *= keep


def _snapshot(buckets: dict) -> list:
	"""The buckets as they stand, with each one's rate -- a copy, so the replay can go on mutating."""
	return [frappe._dict(b, rate=b.value / b.qty) for b in buckets.values() if b.qty > EPSILON]


QUEUE_METHODS = ("FIFO", "LIFO")
BATCH = "Batch"
#: the share of a line that emptied its bin the bin's carried rounding may be (above it: DIFFERS)
BIN_ROUNDING_SHARE = 0.02
#: ledger rows read per page while walking back from a FIFO line to the receipts its bin still holds
BACK_PAGE = 500


class Balance(list):
	"""What a bin held just before a line: its source rows (qty, value, rate) plus how they are taken.

	`method` says how `split` takes from it -- pro rata (Moving Average), from the front (FIFO) or the back
	(LIFO) of the queue, or per batch (BATCH: `by_batch` holds each batch's buckets, `out_batches` what the
	line took from each). `held` is what the replay says the bin held."""

	def __init__(self, rows=(), method="Moving Average", by_batch=None, out_batches=None):
		super().__init__(rows)
		self.method = method
		self.by_batch = by_batch or {}
		self.out_batches = out_batches or {}
		self.held = sum(flt(r.qty) for r in self)


def _kind(e, methods: dict) -> str:
	if e.get("serial_and_batch_bundle"):
		return BATCH
	return methods.setdefault(e.item_code, valuation_method(e.item_code))


def sources_before_many(entries) -> dict:
	"""{entry name: the documents the balance just before it is made of, as a `Balance`}.

	The ledger of one item in one warehouse is read once for all its entries here, the way its valuation
	works: Moving Average from the latest reset, FIFO back from the first line to the receipts it still
	held, a batch from its own Serial and Batch Entries."""
	groups, methods = defaultdict(list), {}
	for e in entries:
		groups[(e.item_code, e.warehouse, _kind(e, methods))].append(e)

	snapshots = {}
	for (item_code, warehouse, kind), targets in groups.items():
		targets.sort(key=lambda e: (e.posted, e.creation))
		if kind == BATCH:
			snapshots.update(_batch_snapshots(item_code, warehouse, targets))
		elif kind == "FIFO":
			snapshots.update(_queue_snapshots(item_code, warehouse, targets))
		elif kind == "LIFO":
			snapshots.update(_queue_snapshots(item_code, warehouse, targets, lifo=True))
		else:
			snapshots.update(_average_snapshots(item_code, warehouse, targets))
	return {e.name: snapshots.get(e.name, Balance()) for e in entries}


def _average_snapshots(item_code, warehouse, targets) -> dict:
	"""Moving Average: the buckets before each target, replayed from the latest reset."""
	wanted = {e.name for e in targets}
	window = _read_window(item_code, warehouse, _start_of_replay(targets[0]), targets[-1])
	buckets, out = {}, {}
	for row in window:
		if row.name in wanted:
			out[row.name] = Balance(_snapshot(buckets))
		_apply(buckets, row)
	return out


# ---- FIFO / LIFO --------------------------------------------------------------------------------------
def _layer(e, qty, value):
	return frappe._dict(_bucket(e, qty, value), rate=(flt(value) / flt(qty)) if flt(qty) else 0)


def _queue_before(entry) -> list:
	"""The FIFO queue just before `entry`, oldest layer first, from the ledger read backwards.

	FIFO always takes the oldest stock, so what a bin still holds is the stock that came in last: walking
	back from the line, each receipt counts in full until the balance is covered, the oldest of them only
	in part. A reconciliation (it resets the queue to one layer) or an empty bin ends the walk."""
	need = balance_before(entry).qty
	layers = []  # newest first
	returned = defaultdict(float)  # receipt -> qty a later purchase return gave back
	cursor, done = entry, need <= EPSILON
	while not done:
		rows = frappe.db.sql(
			f"""select {SLE_FIELDS} from `tabStock Ledger Entry`
			where item_code = %(item)s and warehouse = %(wh)s and is_cancelled = 0
			  and ({POSTED} < %(posted)s or ({POSTED} = %(posted)s and creation < %(creation)s))
			order by posted desc, creation desc limit {BACK_PAGE}""",
			{"item": entry.item_code, "wh": entry.warehouse, "posted": cursor.posted, "creation": cursor.creation},
			as_dict=True,
		)
		for e in rows:
			qty_after, qty = flt(e.qty_after_transaction), flt(e.actual_qty)
			if e.voucher_type == RECONCILIATION:
				take = min(need, qty_after)
				if take > EPSILON:
					layers.append(_layer(e, take, take * flt(e.valuation_rate)))
				done = True
				break
			if qty_after <= EPSILON:
				done = True  # the bin was empty here: nothing older is stock any more
				break
			if qty < 0:
				source = return_source(e)
				if source:
					returned[source] += -qty
				continue
			if qty > 0:
				back = min(returned.pop((e.voucher_type, e.voucher_no), 0.0), qty)
				if back:
					qty -= back
					if qty <= EPSILON:
						continue
				if qty_after - flt(e.actual_qty) <= EPSILON:
					# arrived over an empty (or negative) bin: only what stood above zero is stock, at the
					# ledger's own balance value; nothing older is left
					take = min(need, qty_after)
					layers.append(_layer(e, take, take * flt(e.stock_value) / qty_after))
					done = True
					break
				take = min(need, qty)
				layers.append(_layer(e, take, take * flt(e.stock_value_difference) / flt(e.actual_qty)))
				need -= take
				if need <= QTY_TOLERANCE:
					done = True
					break
		if not rows or len(rows) < BACK_PAGE:
			done = True
		else:
			cursor = rows[-1]
	return list(reversed(layers))


def return_source(e):
	"""(voucher_type, voucher_no) of the receipt an outgoing purchase return gives back, else None.
	ERPNext's FIFO takes a return out of the bin at that receipt's rate, not off the front of the queue."""
	if flt(e.actual_qty) >= 0 or e.voucher_type not in RECEIPT_ITEM_DOCTYPE:
		return None
	r = frappe.get_cached_value(e.voucher_type, e.voucher_no, ["is_return", "return_against"], as_dict=True)
	return (e.voucher_type, r.return_against) if r and cint(r.is_return) and r.return_against else None


def _take_layers(layers: list, qty: float, lifo: bool = False, prefer=None) -> list:
	"""`qty` units out of a queue, oldest layers first (newest first for LIFO) -- a purchase return first
	from the layers of the receipt it returns (`prefer`): the parts taken. The layers are worn down in place."""
	parts, left = [], qty
	order = list(reversed(layers) if lifo else layers)
	if prefer:
		order = [x for x in order if (x.voucher_type, x.voucher_no) == prefer] + [
			x for x in order if (x.voucher_type, x.voucher_no) != prefer
		]
	for layer in order:
		if left <= EPSILON:
			break
		take = min(left, layer.qty)
		if take <= EPSILON:
			continue
		parts.append(frappe._dict(voucher_type=layer.voucher_type, voucher_no=layer.voucher_no,
			posting_date=layer.posting_date, qty=take, rate=layer.rate, value=take * layer.rate))
		layer.qty -= take
		layer.value = layer.qty * layer.rate
		left -= take
	layers[:] = [layer for layer in layers if layer.qty > EPSILON]
	return parts


def _apply_queue(layers: list, e, lifo: bool = False) -> None:
	"""Move a FIFO / LIFO queue past one ledger entry."""
	qty_after, qty = flt(e.qty_after_transaction), flt(e.actual_qty)
	if e.voucher_type == RECONCILIATION:
		layers[:] = [_layer(e, qty_after, qty_after * flt(e.valuation_rate))] if qty_after > EPSILON else []
		return
	if qty_after <= EPSILON:
		layers.clear()
		return
	if qty > 0:
		if qty_after - qty <= EPSILON:
			layers[:] = [_layer(e, qty_after, e.stock_value)]
		else:
			layers.append(_layer(e, qty, e.stock_value_difference))
	elif qty < 0:
		_take_layers(layers, -qty, lifo, return_source(e))


def _copy_layers(layers: list) -> list:
	return [frappe._dict(layer) for layer in layers if layer.qty > EPSILON]


def _queue_snapshots(item_code, warehouse, targets, lifo: bool = False) -> dict:
	"""FIFO / LIFO: the queue before each target. FIFO is seeded by walking back from the first target;
	LIFO keeps the oldest stock, so it is replayed forward from the latest reset instead."""
	wanted = {e.name for e in targets}
	if lifo:
		layers = []
		window = _read_window(item_code, warehouse, _start_of_replay(targets[0]), targets[-1])
	else:
		layers = _queue_before(targets[0])
		window = _read_window(item_code, warehouse, targets[0], targets[-1])
	method = "LIFO" if lifo else "FIFO"
	out = {}
	for row in window:
		if row.name in wanted:
			out[row.name] = Balance(_copy_layers(layers), method=method)
		_apply_queue(layers, row, lifo)
	return out


# ---- batches (batch-wise valuation) --------------------------------------------------------------------
def _bundle_rows(bundles) -> dict:
	"""{bundle: [(batch_no, qty, stock_value_difference)]} of the given Serial and Batch Bundles."""
	out = defaultdict(list)
	for chunk in chunks(sorted({b for b in bundles if b})):
		for r in frappe.db.sql(
			"""select parent, batch_no, qty, stock_value_difference from `tabSerial and Batch Entry`
			where parent in %s and ifnull(batch_no, '') != '' order by idx""",
			(tuple(chunk),),
			as_dict=True,
		):
			out[r.parent].append((r.batch_no, flt(r.qty), flt(r.stock_value_difference)))
	return out


def _batch_history(item_code, warehouse, batches) -> list:
	"""Every Serial and Batch Entry of these batches in this warehouse, in the order ERPNext values them."""
	# When a bundle was posted: its own posting_datetime where the column exists (a later ERPNext v15 release added
	# it; 15.69 has only date and time, which is what its BatchNoValuation orders by), else its date and time, else
	# the ledger entry that carries the bundle, else when it was made -- a site upgraded across that change holds
	# bundles with only one of the two.
	moments = ["timestamp(sbb.posting_date, sbb.posting_time)"]
	if frappe.db.has_column("Serial and Batch Bundle", "posting_datetime"):
		moments.insert(0, "sbb.posting_datetime")
	moments += [f"(select {POSTED} from `tabStock Ledger Entry` sle where sle.serial_and_batch_bundle = sbb.name limit 1)",
		"sbb.creation"]
	posted = "coalesce(" + ", ".join(moments) + ")"
	rows = []
	for chunk in chunks(sorted(batches)):
		rows += frappe.db.sql(
			f"""select sbb.name as bundle, sbb.voucher_type, sbb.voucher_no, sbb.posting_date,
				{posted} as posted,
				sbb.creation, sbe.batch_no, sbe.qty, sbe.stock_value_difference, sbe.idx
			from `tabSerial and Batch Bundle` sbb
			join `tabSerial and Batch Entry` sbe on sbe.parent = sbb.name
			where sbb.item_code = %s and sbb.warehouse = %s and sbe.batch_no in %s
			  and sbb.docstatus = 1 and sbb.is_cancelled = 0
			  and sbb.type_of_transaction in ('Inward', 'Outward') and sbb.voucher_type != 'Pick List'""",
			(item_code, warehouse, tuple(chunk)),
			as_dict=True,
		)
	rows.sort(key=lambda r: (r.posted, r.creation, r.bundle, r.idx))
	return rows


def _apply_batch_row(buckets: dict, r) -> None:
	"""One Serial and Batch Entry against its batch's buckets: in adds to its document, out takes pro rata
	(a batch is valued at its own moving average)."""
	qty = flt(r.qty)
	if qty > 0:
		key = (r.voucher_type, r.voucher_no)
		bucket = buckets.get(key) or frappe._dict(voucher_type=r.voucher_type, voucher_no=r.voucher_no,
			posting_date=r.posting_date, qty=0.0, value=0.0, rate=0)
		bucket.qty += qty
		bucket.value += flt(r.stock_value_difference)
		buckets[key] = bucket
	elif qty < 0:
		held = sum(b.qty for b in buckets.values())
		if held <= EPSILON:
			return
		keep = max(0.0, 1 + qty / held)
		for b in buckets.values():
			b.qty *= keep
			b.value *= keep
		if keep <= EPSILON:
			buckets.clear()


def _batch_snapshots(item_code, warehouse, targets) -> dict:
	"""Batch items: for each target line, its batches' buckets just before its own bundle."""
	bundle_rows = _bundle_rows(e.serial_and_batch_bundle for e in targets)
	by_bundle = {e.serial_and_batch_bundle: e for e in targets}
	batches = {row[0] for e in targets for row in bundle_rows.get(e.serial_and_batch_bundle, [])}
	out = {}
	if not batches:
		return out
	state = defaultdict(dict)  # batch -> {(voucher_type, voucher_no): bucket}
	for r in _batch_history(item_code, warehouse, batches):
		target = by_bundle.get(r.bundle)
		if target is not None and target.name not in out:
			taken, bundle_value = defaultdict(float), 0.0
			for batch, qty, svd in bundle_rows.get(r.bundle, []):
				if qty < 0:
					taken[batch] += -qty
					bundle_value -= svd
			by_batch = {
				batch: [frappe._dict(b, rate=b.value / b.qty) for b in state[batch].values() if b.qty > EPSILON]
				for batch in taken
			}
			rows = [dict(b, batch_no=batch) for batch, bs in by_batch.items() for b in bs]
			out[target.name] = Balance([frappe._dict(x) for x in rows], method=BATCH, by_batch=by_batch,
				out_batches=dict(taken))
			out[target.name].bundle_value = bundle_value
		_apply_batch_row(state[r.batch_no], r)
	return out


def _take_batches(balance: Balance, qty: float, batch_no=None) -> list:
	"""`qty` units of the line, taken from each of its batches in the share the bundle took them
	(or from `batch_no` alone), pro rata within a batch."""
	total = sum(balance.out_batches.values())
	if total <= EPSILON:
		return []
	shares = {batch_no: qty} if batch_no in balance.by_batch else {
		b: qty * q / total for b, q in balance.out_batches.items()
	}
	parts = []
	for batch, share in shares.items():
		for p in _pro_rata(balance.by_batch.get(batch) or [], share):
			p.batch_no = batch
			parts.append(p)
	return parts


def sources_before(entry) -> list:
	"""The documents the balance just before this entry is made of, as a `Balance`."""
	return sources_before_many([entry])[entry.name]


def _pro_rata(buckets: list, qty: float) -> list:
	held = sum(b.qty for b in buckets)
	if held <= EPSILON or qty <= EPSILON:
		return []
	rows = []
	for b in buckets:
		part = qty * b.qty / held
		rows.append(
			frappe._dict(
				voucher_type=b.voucher_type,
				voucher_no=b.voucher_no,
				posting_date=b.posting_date,
				qty=part,
				rate=b.rate,
				value=part * b.rate,
			)
		)
	return rows


def split(buckets: list, qty: float, batch_no=None, prefer=None) -> list:
	"""`qty` units taken out of a balance the way its valuation takes them: pro rata (Moving Average),
	oldest layers first (FIFO), newest first (LIFO), or per batch. The balance itself is left as it was."""
	if qty <= EPSILON:
		return []
	method = getattr(buckets, "method", "Moving Average")
	if method in QUEUE_METHODS:
		return _take_layers(_copy_layers(buckets), qty, lifo=method == "LIFO", prefer=prefer)
	if method == BATCH:
		return _take_batches(buckets, qty, batch_no)
	return _pro_rata(buckets, qty)


#: the decimals the reports show by default -- the company currency's three
DEFAULT_PLACES = 3


def report_places(filters) -> int:
	"""The reports' Decimals filter: three to nine, three when it is blank."""
	return min(max(cint(filters.get("precision")) or DEFAULT_PLACES, DEFAULT_PLACES), 9)


def group_small(rows: list, places: int = DEFAULT_PLACES) -> list:
	"""Sources whose value shows as zero at `places` decimals, as one "Other documents (n)" row.

	A sliver of an old receipt, worn down by every movement since, adds a row that reads 0.000 and,
	when it is a transfer, a chain behind it. Grouped, the slivers are neither listed nor followed, and
	the rows under a line still add up to it. Asking for more decimals lists more of them."""
	small = {
		id(r) for r in rows if r.voucher_type and not r.get("gap") and round(abs(flt(r.value)), places) == 0
	}
	# an "Other documents" row already there (rows merged from a chain) joins the new one
	earlier = {id(r) for r in rows if r.get("others")}
	if not small and len(earlier) < 2:
		return rows
	kept = [r for r in rows if id(r) not in small and id(r) not in earlier]
	grouped = [r for r in rows if id(r) in small or id(r) in earlier]
	qty = sum(flt(r.qty) for r in grouped)
	value = sum(flt(r.value) for r in grouped)
	kept.append(
		frappe._dict(
			voucher_type=None,
			voucher_no=None,
			posting_date=None,
			qty=qty,
			rate=(value / qty) if qty else 0,
			value=value,
			others=sum(cint(r.get("others")) or 1 for r in grouped),
		)
	)
	return kept


def gap_row(qty: float, value: float, label: str) -> frappe._dict:
	"""A source row for cost no document explains, so the rows under a line still sum to it."""
	return frappe._dict(
		voucher_type=None,
		voucher_no=None,
		posting_date=None,
		qty=qty,
		rate=(value / qty) if qty else 0,
		value=value,
		gap=label,
	)


def explain(entry, buckets: list) -> frappe._dict:
	"""The documents behind one outgoing line, whether they add up to it, and a row for what they do not.

	`flag` is OK when the replay agrees with the ledger (balance qty before, the line's value within
	rounding), NEGATIVE when the line left more than the bin held, DIFFERS when it simply does not agree."""
	qty = -flt(entry.actual_qty)
	value = -flt(entry.stock_value_difference)
	held = getattr(buckets, "held", None)
	if held is None:
		held = sum(b.qty for b in buckets)
	if getattr(buckets, "method", None) == BATCH:
		# a batch line draws on its own batches, not on the whole bin
		in_bin = held
	else:
		in_bin = max(balance_before(entry).qty, 0)
	from_bin = min(qty, in_bin)

	parts = split(buckets, from_bin, prefer=return_source(entry))
	residual = value - sum(p.value for p in parts)
	short = qty - from_bin
	# every document, however small its part: the accounts team reads them all
	rows = parts
	method = getattr(buckets, "method", None)
	emptied = abs(flt(entry.qty_after_transaction)) <= QTY_TOLERANCE

	if short > QTY_TOLERANCE:
		flag = NEGATIVE
		rows.append(gap_row(short, residual, _("Left more than the bin held (negative stock)")))
	elif (
		method in QUEUE_METHODS
		and emptied
		and abs(held - in_bin) <= QTY_TOLERANCE
		and abs(residual) <= max(BIN_ROUNDING_SHARE * abs(value), 1.0)  # a currency unit, or 2% of the line
	):
		# the line emptied the bin: ERPNext writes off the whole balance value, which carries every earlier
		# entry's rounding, so the last line takes that rounding too
		flag = OK
		if abs(residual) > tolerance(value):
			rows.append(gap_row(0, residual, _("Rounding the bin had carried (the line emptied it)")))
	elif method == BATCH and abs(residual) > tolerance(value) and abs(
		sum(p.value for p in parts) - flt(getattr(buckets, "bundle_value", 0))
	) <= tolerance(value):
		# the replay agrees with the line's own batch bundle; the ledger line does not
		flag = DIFFERS
		rows.append(gap_row(0, residual, _("The ledger line differs from its own batch bundle")))
	elif abs(held - in_bin) > QTY_TOLERANCE or abs(residual) > tolerance(value):
		flag = DIFFERS
		if abs(residual) > tolerance(value):
			rows.append(gap_row(0, residual, _("Not explained by the ledger replay")))
	else:
		flag = OK
	return frappe._dict(rows=rows, flag=flag, residual=residual, short=short)


def source_label(voucher_type: str, voucher_no: str) -> str:
	"""What kind of document brought the stock in, as the accounts team would name it."""
	if not voucher_type:
		return ""
	if voucher_type in ("Sales Invoice", "Delivery Note"):
		# stock comes back into a warehouse from a sale only by a return
		return "Sales Return"
	if voucher_type == "Stock Entry":
		return frappe.get_cached_value("Stock Entry", voucher_no, "purpose") or voucher_type
	return voucher_type


def source_type(s) -> str:
	"""The Source column text of a source row."""
	if s.get("gap"):
		return s.gap
	if s.voucher_type:
		label = _(source_label(s.voucher_type, s.voucher_no))
		# a batch item's cost is its batch's own: name the batch the stock came in as
		return label + ", " + _("batch {0}").format(s.batch_no) if s.get("batch_no") else label
	if s.get("others"):
		return _("Other documents ({0})").format(s.others)
	return ""


def is_transfer(voucher_type: str, voucher_no: str) -> bool:
	return (
		voucher_type == "Stock Entry"
		and frappe.get_cached_value("Stock Entry", voucher_no, "purpose") == "Material Transfer"
	)


# ---------------------------------------------------------------------------
# Following a chain of transfers, and splitting a receipt's cost
# ---------------------------------------------------------------------------
def new_budget(lookups: int = MAX_CHAIN_LOOKUPS) -> frappe._dict:
	return frappe._dict(left=lookups, spent=False)


def attach_chain(
	rows: list,
	item_code: str,
	budget,
	level: int = 0,
	seen=frozenset(),
	places: int = DEFAULT_PLACES,
	depth: int | None = None,
) -> None:
	"""Give each Material Transfer source row the documents *its* source warehouse held, `children`.

	Without this a transfer is one row with a link to its own breakdown and a chain is read a hop at a
	time. Followed to `MAX_CHAIN_DEPTH` hops, never into a transfer already on the path, and for no more
	than `budget` lookups per report run. A row that was followed has `followed` set; one that was not
	keeps its link."""
	for s in rows:
		s.children = []
		s.followed = False
		if not s.voucher_type or not is_transfer(s.voucher_type, s.voucher_no):
			continue
		if level + 1 >= (depth or MAX_CHAIN_DEPTH) or s.voucher_no in seen:
			continue
		if budget.left <= 0:
			budget.spent = True
			continue
		budget.left -= 1

		legs = transfer_legs(s.voucher_no, item_code)
		total = sum(-flt(leg.actual_qty) for leg in legs)
		if not legs or total <= EPSILON:
			continue
		snapshots = sources_before_many(legs)
		kids = []
		for leg in legs:
			leg_qty = s.qty * (-flt(leg.actual_qty)) / total
			part = split(snapshots[leg.name], leg_qty, s.get("batch_no"))
			for k in part:
				k.warehouse = leg.warehouse
			kids.extend(part)
		kids = group_small(kids, places)
		residual = s.value - sum(k.value for k in kids)
		if flt(frappe.get_cached_value("Stock Entry", s.voucher_no, "total_additional_costs")) and abs(
			residual
		) > QTY_TOLERANCE:
			# the transfer's own additional costs (freight, handling) arrive with the stock but come out of
			# no warehouse the chain can read: the difference is theirs, and is named as such
			kids.append(gap_row(0, residual, _("Additional cost on {0}").format(s.voucher_no)))
		elif abs(residual) > tolerance(s.value):
			kids.append(gap_row(0, residual, _("Not explained by the ledger replay")))
		s.children = kids
		s.followed = True
		attach_chain(kids, item_code, budget, level + 1, seen | {s.voucher_no}, places, depth)


def flatten_chain(rows: list, places: int = DEFAULT_PLACES) -> list:
	"""A followed chain read only where the stock first came in: every transfer the chain looked through
	gives way to what it carried, so a line lists its purchases, reconciliations, returns and the costs a
	transfer added, each with the warehouse it arrived in. The same document in the same warehouse,
	reached by several paths, is one row; what then shows as zero is grouped. A transfer the chain did not
	follow (the cap, the budget, a loop) stays, with its link."""
	merged = {}
	for s, _level in walk(rows):
		if s.get("followed"):
			continue  # its children stand for it
		if s.get("others"):
			key = ("others",)
		elif s.get("gap"):
			key = ("gap", s.gap)
		else:
			key = (s.voucher_type, s.voucher_no, s.get("warehouse"))
		row = merged.get(key)
		if row is None:
			row = merged[key] = frappe._dict(s, qty=0.0, value=0.0, others=0, children=[], followed=False)
		row.qty += flt(s.qty)
		row.value += flt(s.value)
		row.others += cint(s.get("others"))
	out = list(merged.values())
	for row in out:
		row.rate = (row.value / row.qty) if row.qty else 0
		row.others = row.others or None
	return group_small(out, places)


def walk(rows: list, level: int = 0):
	"""Every source row of a tree with its depth, parents before their children."""
	for s in rows:
		yield s, level
		yield from walk(s.get("children") or [], level + 1)


def receipt_totals(pairs) -> dict:
	"""{(voucher_type, voucher_no, item_code): stock qty and the amounts its cost was made of}.

	`pairs` are (voucher_type, voucher_no) of Purchase Receipts / Purchase Invoices that brought stock in.
	A receipt's value is its price (net amount) plus the taxes and charges included in valuation plus
	what a Landed Cost Voucher added; `rm_supp_cost` (subcontracting) is left to the adjustment row."""
	by_type = defaultdict(set)
	for voucher_type, voucher_no in pairs:
		if voucher_type in RECEIPT_ITEM_DOCTYPE:
			by_type[voucher_type].add(voucher_no)

	totals = {}
	for voucher_type, names in by_type.items():
		for chunk in chunks(sorted(names)):
			for r in receipt_item_rows(voucher_type, chunk):
				t = totals.setdefault(
					(voucher_type, r.parent, r.item_code),
					frappe._dict(qty=0.0, price=0.0, tax=0.0, landed=0.0),
				)
				t.qty += flt(r.stock_qty)
				t.price += flt(r.base_net_amount)
				t.tax += flt(r.item_tax_amount)
				t.landed += flt(r.landed_cost_voucher_amount)
	return totals


def receipt_item_rows(voucher_type: str, parents) -> list:
	"""The item rows of Purchase Receipts / Purchase Invoices that carry what their cost was made of."""
	item = frappe.qb.DocType(RECEIPT_ITEM_DOCTYPE[voucher_type])
	return (
		frappe.qb.from_(item)
		.select(
			item.parent,
			item.item_code,
			item.stock_qty,
			item.base_net_amount,
			item.item_tax_amount,
			item.landed_cost_voucher_amount,
		)
		.where(item.parent.isin(list(parents)))
		.run(as_dict=True)
	)


def receipt_components(s, totals: dict, item_code: str) -> list:
	"""Rows that split a Purchase Receipt source into price, taxes and landed cost -- only where the
	receipt carries taxes in valuation or landed cost; a plain receipt is its price and needs no split."""
	t = totals.get((s.voucher_type, s.voucher_no, item_code))
	if not t or t.qty <= EPSILON or s.qty <= EPSILON:
		return []
	if t.landed <= tolerance() and t.tax <= tolerance():
		return []

	rows = []
	for label, amount in (
		(_("Purchase price"), t.price),
		(_("Taxes and charges in valuation"), t.tax),
		(_("Landed cost"), t.landed),
	):
		if abs(amount) > EPSILON:
			value = s.qty * amount / t.qty
			rows.append(frappe._dict(component=label, rate=value / s.qty, value=value))
	residual = s.value - sum(r.value for r in rows)
	if abs(residual) > tolerance(s.value):
		rows.append(frappe._dict(component=_("Rate adjustments"), rate=residual / s.qty, value=residual))
	return rows


# ---------------------------------------------------------------------------
# Lookups the reports share: items, customers, groups, sales people, returns, transfers
# ---------------------------------------------------------------------------
def item_info(codes) -> dict:
	"""{item_code: item_name, item_group, valuation_method}, one query per chunk instead of one per line."""
	out = {}
	for chunk in chunks(sorted({c for c in codes if c})):
		for r in item_fields(chunk):
			out[r.name] = r
	return out


def item_fields(codes) -> list:
	item = frappe.qb.DocType("Item")
	return (
		frappe.qb.from_(item)
		.select(item.name, item.item_name, item.item_group, item.valuation_method)
		.where(item.name.isin(list(codes)))
		.run(as_dict=True)
	)


def customer_info(names) -> dict:
	"""{customer: customer_name, customer_group}."""
	out = {}
	for chunk in chunks(sorted({n for n in names if n})):
		for r in customer_fields(chunk):
			out[r.name] = r
	return out


def customer_fields(names) -> list:
	customer = frappe.qb.DocType("Customer")
	return (
		frappe.qb.from_(customer)
		.select(customer.name, customer.customer_name, customer.customer_group)
		.where(customer.name.isin(list(names)))
		.run(as_dict=True)
	)


def group_members(doctype: str, name: str) -> set:
	"""`name` and everything under it in a nested-set tree (Item Group, Customer Group), as the stock
	reports of ERPNext read a group filter."""
	from frappe.utils.nestedset import get_descendants_of

	return {name, *get_descendants_of(doctype, name, ignore_permissions=True)}


def sales_persons(vouchers) -> dict:
	"""{(voucher_type, voucher_no): [sales person, ...]} from the voucher's Sales Team."""
	by_type = defaultdict(list)
	for voucher_type, voucher_no in vouchers:
		by_type[voucher_type].append(voucher_no)

	out = defaultdict(list)
	for voucher_type, names in by_type.items():
		for chunk in chunks(names):
			for r in sales_team_rows(voucher_type, chunk):
				if r.sales_person not in out[(voucher_type, r.parent)]:
					out[(voucher_type, r.parent)].append(r.sales_person)
	return out


def sales_team_rows(voucher_type: str, parents) -> list:
	team = frappe.qb.DocType("Sales Team")
	return (
		frappe.qb.from_(team)
		.select(team.parent, team.sales_person)
		.where((team.parenttype == voucher_type) & team.parent.isin(list(parents)))
		.orderby(team.idx)
		.run(as_dict=True)
	)


def ledger_cost_many(vouchers) -> dict:
	"""{(voucher_type, voucher_no): what its stock cost per the ledger}, grouped in the database."""
	by_type = defaultdict(list)
	for voucher_type, voucher_no in vouchers:
		by_type[voucher_type].append(voucher_no)

	out = {}
	for voucher_type, names in by_type.items():
		for chunk in chunks(names):
			rows = frappe.db.sql(
				"""select voucher_no, sum(-stock_value_difference) from `tabStock Ledger Entry`
				where voucher_type = %s and voucher_no in %s and is_cancelled = 0
				group by voucher_no""",
				(voucher_type, tuple(chunk)),
			)
			for voucher_no, cost in rows:
				out[(voucher_type, voucher_no)] = flt(cost)
	return out


def original_costs(originals) -> dict:
	"""{(voucher_type, voucher_no, item_code): cost and qty the sale took out}, for the sales given returns
	were made against. `originals` are (voucher_type, voucher_no) pairs."""
	by_type = defaultdict(set)
	for voucher_type, voucher_no in originals:
		by_type[voucher_type].add(voucher_no)

	out = {}
	for voucher_type, names in by_type.items():
		for chunk in chunks(sorted(names)):
			rows = frappe.db.sql(
				"""select voucher_no, item_code, sum(-stock_value_difference), sum(-actual_qty)
				from `tabStock Ledger Entry`
				where voucher_type = %s and voucher_no in %s and actual_qty < 0 and is_cancelled = 0
				group by voucher_no, item_code""",
				(voucher_type, tuple(chunk)),
			)
			for voucher_no, item_code, cost, qty in rows:
				out[(voucher_type, voucher_no, item_code)] = frappe._dict(cost=flt(cost), qty=flt(qty))
	return out


def return_check(voucher_type: str, return_against, entry, originals: dict):
	"""(flag, original rate) of a return line: restocked at what the sale took it out at, or not."""
	original = originals.get((voucher_type, return_against, entry.item_code)) if return_against else None
	if not original or original.qty <= EPSILON:
		return RETURN_STANDALONE, None
	rate = original.cost / original.qty
	value = flt(entry.stock_value_difference)
	expected = flt(entry.actual_qty) * rate
	if abs(value - expected) <= max(tolerance(value), RETURN_RATE_TOLERANCE * abs(expected)):
		return RETURN_OK, rate
	return RETURN_DIFFERS, rate


def incoming_legs(details) -> dict:
	"""{voucher_detail_no: qty and value that arrived} -- the receiving leg of each Stock Entry row."""
	out = {}
	for chunk in chunks(sorted({d for d in details if d})):
		rows = frappe.db.sql(
			"""select voucher_detail_no, sum(actual_qty), sum(stock_value_difference)
			from `tabStock Ledger Entry`
			where voucher_type = 'Stock Entry' and voucher_detail_no in %s
			  and actual_qty > 0 and is_cancelled = 0
			group by voucher_detail_no""",
			(tuple(chunk),),
		)
		for detail, qty, value in rows:
			out[detail] = frappe._dict(qty=flt(qty), value=flt(value))
	return out


def branch_warehouses(branch: str) -> set:
	"""The warehouses a Branch Configuration lists for the branch. A warehouse can sit under several."""
	row = frappe.qb.DocType("Branch Configuration Warehouse")
	return set(
		frappe.qb.from_(row)
		.select(row.warehouse)
		.where((row.parent == branch) & (row.parenttype == "Branch Configuration"))
		.run(pluck=True)
	)


# ---------------------------------------------------------------------------
# The GL side, sales amounts and User Permissions
# ---------------------------------------------------------------------------
def gl_cogs_many(vouchers) -> dict:
	"""{(voucher_type, voucher_no): what the GL booked for the cost of its stock (COGS, or SDBNB on a note)}."""
	by_type = defaultdict(list)
	for voucher_type, voucher_no in vouchers:
		by_type[voucher_type].append(voucher_no)

	out = {}
	for voucher_type, names in by_type.items():
		for chunk in chunks(names):
			rows = frappe.db.sql(
				"""select gl.voucher_no, coalesce(sum(gl.debit - gl.credit), 0) from `tabGL Entry` gl
				join `tabAccount` a on a.name = gl.account and a.account_type in %s
				where gl.voucher_type = %s and gl.voucher_no in %s and gl.is_cancelled = 0
				group by gl.voucher_no""",
				(COST_ACCOUNT_TYPES, voucher_type, tuple(chunk)),
			)
			for voucher_no, booked in rows:
				out[(voucher_type, voucher_no)] = flt(booked)
	return out


def gl_cogs(voucher_type: str, voucher_no: str) -> float:
	"""What the GL booked for the cost of this voucher's stock (COGS, or SDBNB on a Delivery Note)."""
	return gl_cogs_many([(voucher_type, voucher_no)]).get((voucher_type, voucher_no), 0.0)


def permission_scope(user: str | None = None) -> dict:
	"""{linked doctype: [(allowed document, applicable_for)]} for the doctypes the user is restricted on.

	`frappe.db.sql` applies no permission filtering, so without this a user restricted to one company,
	branch, warehouse, cost centre or customer set would see every voucher here while the desk list is
	restricted. A user with no User Permissions (Administrator, most head-office logins) gets an empty
	scope and is unaffected."""
	from frappe.permissions import get_user_permissions

	permissions = get_user_permissions(user or frappe.session.user) or {}
	scope = {}
	for doctype in SCOPED_DOCTYPES:
		rows = [(r.get("doc"), r.get("applicable_for") or "") for r in permissions.get(doctype) or []]
		rows = [r for r in rows if r[0]]
		if rows:
			scope[doctype] = rows
	return scope


def permitted(scope: dict, link_doctype: str, value, for_doctype: str) -> bool:
	"""False when `value` lies outside a User Permission that applies to `for_doctype`.

	A blank value passes, the way frappe treats an empty link field under a User Permission, and a
	permission limited to other doctypes (applicable_for) does not restrict this one."""
	allowed = {
		doc for doc, applicable in scope.get(link_doctype, ()) if not applicable or applicable == for_doctype
	}
	return not (allowed and value and value not in allowed)
