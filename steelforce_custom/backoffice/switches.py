# steelforce_custom/backoffice/switches.py
"""The on/off switches of Back Office Settings, read the way a hook needs them (copied from sf_trading/switches.py).

A hook that runs on every Account save cannot use `frappe.db.get_single_value` for a switch that is meant to be ON
until somebody unticks it:

* it casts a Check that was never stored to 0, so "never set" reads OFF, exactly the opposite of the default;
* it raises "Field ... does not exist" for a field the DocType does not have yet (code pulled before `bench migrate`).

So the stored row is read directly: no row means nobody has set it, and a switch nobody set is `default`. A value
somebody ticked (1) or unticked (0) is what it says. A read that fails counts as the default.
"""

import frappe
from frappe.utils import cint

SETTINGS = "Back Office Settings"


def is_on(fieldname: str, default: bool = True) -> bool:
	"""The Check `fieldname` of Back Office Settings, `default` when it is not stored (or cannot be read)."""
	try:
		rows = frappe.db.sql(
			"SELECT `value` FROM `tabSingles` WHERE `doctype` = %s AND `field` = %s", (SETTINGS, fieldname)
		)
	except Exception:
		return default
	if not rows or rows[0][0] in (None, ""):
		return default
	return bool(cint(rows[0][0]))
