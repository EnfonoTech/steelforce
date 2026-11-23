# steelforce_custom/backoffice/item_grid_columns.py
"""Column widths of the Sales Order items grid, so the Amount column fits.

A form's items grid shows its in_list_view fields in order until they fill ten column units
(frappe/public/js/frappe/form/grid.js: it stops past 11, counting the row number as one); the rest
are left out. The row Price List column (`custom_price_list`, a fixture) took two units after Item
Code, and the Sales Order row came to Item Code 3 + Price List 2 + Delivery Date 2 + Quantity 1 +
Rate 2 = 10, so Amount fell off the end. Price List and Delivery Date are narrowed to one unit each,
which gives Amount its two back.

Written here rather than with Customize Form, so a migrate on any site gives the same grid.
"""

from frappe.custom.doctype.property_setter.property_setter import make_property_setter

#: child doctype -> {fieldname: column units}
COLUMNS = {
	"Sales Order Item": {"custom_price_list": 1, "delivery_date": 1},
}


def ensure_columns():
	"""after_migrate: the widths above."""
	for doctype, widths in COLUMNS.items():
		for fieldname, columns in widths.items():
			make_property_setter(doctype, fieldname, "columns", columns, "Int", validate_fields_for_doctype=False)
