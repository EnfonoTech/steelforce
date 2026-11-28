app_name = "steelforce_custom"
app_title = "Steelforce Custom"
app_publisher = "siva"
app_description = "SF"
app_email = "siva@enfono.com"
app_license = "mit"
# required_apps = []

# Includes in <head>
# ------------------

# include js, css files in header of desk.html
# app_include_css = "/assets/steelforce_custom/css/steelforce_custom.css"
# app_include_js = "/assets/steelforce_custom/js/steelforce_custom.js"

# include js, css files in header of web template
# web_include_css = "/assets/steelforce_custom/css/steelforce_custom.css"
# web_include_js = "/assets/steelforce_custom/js/steelforce_custom.js"

# include custom scss in every website theme (without file extension ".scss")
# website_theme_scss = "steelforce_custom/public/scss/website"

# include js, css files in header of web form
# webform_include_js = {"doctype": "public/js/doctype.js"}
# webform_include_css = {"doctype": "public/css/doctype.css"}

# include js in page
# page_js = {"page" : "public/js/file.js"}

# include js in doctype views
# doctype_js = {"doctype" : "public/js/doctype.js"}
# doctype_list_js = {"doctype" : "public/js/doctype_list.js"}
# doctype_tree_js = {"doctype" : "public/js/doctype_tree.js"}
# doctype_calendar_js = {"doctype" : "public/js/doctype_calendar.js"}

# Svg Icons
# ------------------
# include app icons in desk
# app_include_icons = "steelforce_custom/public/icons.svg"

# Home Pages
# ----------

# application home page (will override Website Settings)
# home_page = "login"

# website user home page (by Role)
# role_home_page = {
# 	"Role": "home_page"
# }

# Generators
# ----------

# automatically create page for each record of this doctype
# website_generators = ["Web Page"]

# Jinja
# ----------

# add methods and filters to jinja environment
# jinja = {
# 	"methods": "steelforce_custom.utils.jinja_methods",
# 	"filters": "steelforce_custom.utils.jinja_filters"
# }

# Installation
# ------------

# before_install = "steelforce_custom.install.before_install"
# after_install = "steelforce_custom.install.after_install"

# Uninstallation
# ------------

# before_uninstall = "steelforce_custom.uninstall.before_uninstall"
# after_uninstall = "steelforce_custom.uninstall.after_uninstall"

# Integration Setup
# ------------------
# To set up dependencies/integrations with other apps
# Name of the app being installed is passed as an argument

# before_app_install = "steelforce_custom.utils.before_app_install"
# after_app_install = "steelforce_custom.utils.after_app_install"

# Integration Cleanup
# -------------------
# To clean up dependencies/integrations with other apps
# Name of the app being uninstalled is passed as an argument

# before_app_uninstall = "steelforce_custom.utils.before_app_uninstall"
# after_app_uninstall = "steelforce_custom.utils.after_app_uninstall"

# Desk Notifications
# ------------------
# See frappe.core.notifications.get_notification_config

# notification_config = "steelforce_custom.notifications.get_notification_config"

# Permissions
# -----------
# Permissions evaluated in scripted ways

# permission_query_conditions = {
# 	"Event": "frappe.desk.doctype.event.event.get_permission_query_conditions",
# }
#
# has_permission = {
# 	"Event": "frappe.desk.doctype.event.event.has_permission",
# }

# DocType Class
# ---------------
# Override standard doctype classes

# override_doctype_class = {
# 	"ToDo": "custom_app.overrides.CustomToDo"
# }

# Document Events
# ---------------
# Hook on document methods and events

# doc_events = {
# 	"*": {
# 		"on_update": "method",
# 		"on_cancel": "method",
# 		"on_trash": "method"
# 	}
# }

# Scheduled Tasks
# ---------------

# scheduler_events = {
# 	"all": [
# 		"steelforce_custom.tasks.all"
# 	],
# 	"daily": [
# 		"steelforce_custom.tasks.daily"
# 	],
# 	"hourly": [
# 		"steelforce_custom.tasks.hourly"
# 	],
# 	"weekly": [
# 		"steelforce_custom.tasks.weekly"
# 	],
# 	"monthly": [
# 		"steelforce_custom.tasks.monthly"
# 	],
# }

# Testing
# -------

# before_tests = "steelforce_custom.install.before_tests"

# Overriding Methods
# ------------------------------
#
# override_whitelisted_methods = {
# 	"frappe.desk.doctype.event.event.get_events": "steelforce_custom.event.get_events"
# }
#
# each overriding function accepts a `data` argument;
# generated from the base implementation of the doctype dashboard,
# along with any modifications made in other Frappe apps
# override_doctype_dashboards = {
# 	"Task": "steelforce_custom.task.get_dashboard_data"
# }

# exempt linked doctypes from being automatically cancelled
#
# auto_cancel_exempted_doctypes = ["Auto Repeat"]

# Ignore links to specified DocTypes when deleting documents
# -----------------------------------------------------------

# ignore_links_on_delete = ["Communication", "ToDo"]

# Request Events
# ----------------
# before_request = ["steelforce_custom.utils.before_request"]
# after_request = ["steelforce_custom.utils.after_request"]

# Job Events
# ----------
# before_job = ["steelforce_custom.utils.before_job"]
# after_job = ["steelforce_custom.utils.after_job"]

# User Data Protection
# --------------------

# user_data_fields = [
# 	{
# 		"doctype": "{doctype_1}",
# 		"filter_by": "{filter_by}",
# 		"redact_fields": ["{field_1}", "{field_2}"],
# 		"partial": 1,
# 	},
# 	{
# 		"doctype": "{doctype_2}",
# 		"filter_by": "{filter_by}",
# 		"partial": 1,
# 	},
# 	{
# 		"doctype": "{doctype_3}",
# 		"strict": False,
# 	},
# 	{
# 		"doctype": "{doctype_4}"
# 	}
# ]

# Authentication and authorization
# --------------------------------

# auth_hooks = [
# 	"steelforce_custom.auth.validate"
# ]

# Automatically update python controller files with type annotations for this app.
# export_python_type_annotations = True

# default_log_clearing_doctypes = {
# 	"Logging DocType Name": 30  # days to retain logs
# }



# ─── Features copied from sf_trading (see steelforce_custom/backoffice/__init__.py) ─────────────────────────
# sf_trading itself is not installed on this site. Its code is mirrored under steelforce_custom/backoffice/ (sf_trading.X is
# steelforce_custom.backoffice.X) and ONLY what is registered below runs. The comment on each line names its feature.
# The lists keep sf_trading's own order. Never register here anything that patches ERPNext inside the server process
# (sf_trading's report_speed.install, query_report_columns.install, item_price_branch.install): the same process also serves
# the trading site.

_BO = "steelforce_custom.backoffice"

# Branch dimension (Branch Configuration lists each branch's cost centres and warehouses), before the document validates:
# the Branch filled from the cost centre or warehouse when blank, then the header's branch / cost centre / project pushed
# to every item row (and tax row) so the ledger rows carry them too
_BRANCH_DEFAULTS = [_BO + ".inter_branch.auto_set_branch_from_warehouse", _BO + ".branch_defaults.propagate_dimensions_to_items"]

app_include_css = [
	"/assets/steelforce_custom/css/announcements.css",
]

app_include_js = [
	"/assets/steelforce_custom/js/site_switches.js",
	"/assets/steelforce_custom/js/user_company.js",  # the user's own company, never another one's default
	"/assets/steelforce_custom/js/company_scope.js",  # pickers kept to the document's company
	"/assets/steelforce_custom/js/customer_selling_context.js",
	"/assets/steelforce_custom/js/keep_typed_input.js",
	"/assets/steelforce_custom/js/last_selling_rate.js",
	"/assets/steelforce_custom/js/quick_entry.js",
	"/assets/steelforce_custom/js/create_customer.js",
	"/assets/steelforce_custom/js/selling_price_realtime.js",  # minimum selling price warning (switch, off)
	"/assets/steelforce_custom/js/last_purchase_rate.js",
	"/assets/steelforce_custom/js/create_supplier.js",
	"/assets/steelforce_custom/js/party_quick_entry.js",
	"/assets/steelforce_custom/js/party_no_spaces.js",
	"/assets/steelforce_custom/js/branch_price_list.js",
	"/assets/steelforce_custom/js/purchase_invoice_cost_center.js",
	"/assets/steelforce_custom/js/stock_availability.js",
	"/assets/steelforce_custom/js/selling_history.js",
	"/assets/steelforce_custom/js/workflow_approval_shortcut.js",
	"/assets/steelforce_custom/js/company_print_format.js",
	"/assets/steelforce_custom/js/attachments_zip.js",
	"/assets/steelforce_custom/js/sf_overdue_alert.js",
	"/assets/steelforce_custom/js/sales_order_cancel.js",
	"/assets/steelforce_custom/js/cash_flow_filters.js",
	"/assets/steelforce_custom/js/duplicate_check_popup.js",
	"/assets/steelforce_custom/js/report_number_search.js",
	"/assets/steelforce_custom/js/cash_flow_statement.js",
	"/assets/steelforce_custom/js/alternative_cost_center.js",
	"/assets/steelforce_custom/js/alternative_cost_center_reports.js",
	"/assets/steelforce_custom/js/mis_profit_loss.js",
	"/assets/steelforce_custom/js/financial_statements_search_links.js",
	"/assets/steelforce_custom/js/announcements.js",
	"/assets/steelforce_custom/js/return_qty_autofix.js",  # return forms turn typed quantities negative (switch, off)
]

doctype_js = {
	"Sales Invoice": [
		"public/js/sales_invoice_desk_helpers.js",
		"public/js/sales_invoice_inter_company.js",
		"public/js/cogs_breakdown.js",
		"public/js/customer_quick_edit.js",
		"public/js/party_gate_alert.js",
		"public/js/document_trail.js",
	],
	"Request for Quotation": "public/js/rfq_quotation_comparison.js",
	"Stock Entry": [
		"public/js/stock_entry_expense.js",
		"public/js/stock_entry.js",
		"public/js/cogs_breakdown.js",
	],
	"Report": "public/js/report_announce.js",
	"Item": [
		"public/js/item_uppercase.js",
		"public/js/item_label.js",
		"public/js/item_label_form.js",
	],
	"Material Request": [
		"public/js/material_request.js",
		"public/js/quotation_comparison_buttons.js",
	],
	"Customer": [
		"public/js/party_mobile_no_prefill.js",
		"public/js/customer_quick_edit.js",
		"public/js/party_documents.js",
	],
	"Supplier": [
		"public/js/party_mobile_no_prefill.js",
		"public/js/party_documents.js",
		"public/js/supplier_quick_edit.js",
	],
	"Sales Order": [
		"public/js/customer_quick_edit.js",
		"public/js/party_gate_alert.js",
		"public/js/document_trail.js",
	],
	"Delivery Note": [
		"public/js/cogs_breakdown.js",
		"public/js/document_trail.js",
		"public/js/party_gate_alert.js",
	],
	"Supplier Quotation": [
		"public/js/purchase_tax_template.js",
		"public/js/quotation_comparison_buttons.js",
	],
	"Purchase Receipt": [
		"public/js/purchase_tax_template.js",
		"public/js/purchase_receipt_gate.js",
		"public/js/document_trail.js",
		"public/js/landed_cost.js",
		"public/js/supplier_quick_edit.js",
		"public/js/party_gate_alert.js",
		"public/js/asset_tracking_links.js",
	],
	"Landed Cost Voucher": "public/js/landed_cost.js",
	"Purchase Order": [
		"public/js/purchase_tax_template.js",
		"public/js/payment_advice_form_action.js",
		"public/js/document_trail.js",
		"public/js/supplier_quick_edit.js",
		"public/js/party_gate_alert.js",
		"public/js/purchase_order_goods_in.js",
		"public/js/po_stock_count.js",
		"public/js/purchase_order_grn.js",
	],
	"Purchase Invoice": [
		"public/js/purchase_tax_template.js",
		"public/js/payment_advice_form_action.js",
		"public/js/document_trail.js",
		"public/js/landed_cost.js",
		"public/js/purchase_invoice_lcv.js",
		"public/js/purchase_invoice_update_stock.js",
		"public/js/supplier_quick_edit.js",
		"public/js/party_gate_alert.js",
		"public/js/asset_tracking_links.js",
		"public/js/supplier_invoice_no.js",
	],
	"Asset": [
		"public/js/asset_tracking_links.js",
		"public/js/asset_depreciation_hold.js",
	],
	"Payment Entry": [
		"public/js/payment_entry_cancel.js",
		"public/js/payment_entry_pdc.js",
		"public/js/payment_entry_journal.js",
		"public/js/party_gate_alert.js",
	],
	"Period Closing Voucher": "public/js/period_closing_voucher.js",
	"Company": "public/js/company_stock_reco_account.js",  # one Stock Reconciliation account (switch, off)
	"Price List": "public/js/price_list.js",  # Price List: Items Without Price
	"Journal Entry": [
		"public/js/journal_entry_cost_center.js",
		"public/js/journal_entry_valuation_reference.js",
	],
}

doctype_list_js = {
	"Purchase Invoice": [
		"public/js/payment_advice_list_action.js",
		"public/js/purchase_invoice_list.js",
	],
	"Purchase Order": [
		"public/js/payment_advice_list_action.js",
		"public/js/purchase_order_list.js",
	],
	"Asset": "public/js/asset_list.js",
	"Item": [
		"public/js/item_label.js",
		"public/js/item_label_list.js",
	],
}

doctype_tree_js = {
	"Account": "public/js/account_tree_reports.js",
}

override_doctype_class = {
	"Purchase Invoice": _BO + ".overrides.purchase_invoice_class.CustomPurchaseInvoice",  # purchase invoice: PO needed for goods only, advance cap
	"Purchase Receipt": _BO + ".overrides.purchase_receipt_class.CustomPurchaseReceipt",  # Purchase Receipt return without PO
	"Asset": _BO + ".overrides.asset_class.CustomAsset",  # asset tracking for expensed items
	"Landed Cost Voucher": _BO + ".overrides.landed_cost_voucher_class.CustomLandedCostVoucher",  # landed cost with the import invoice
	"File": _BO + ".overrides.file_class.CustomFile",  # attachment names
}

override_doctype_dashboards = {
	"Request for Quotation": _BO + ".procurement_flow.rfq_dashboard",  # buying chain / quotation comparison
	"Purchase Order": [
		_BO + ".api.payment_advice_dashboard.get_dashboard_data",  # Payment Advice
		_BO + ".goods_in.purchase_order_dashboard",  # Goods In
	],
	"Purchase Invoice": _BO + ".api.payment_advice_dashboard.get_dashboard_data",  # Payment Advice
	"Journal Entry": _BO + ".api.payment_advice_dashboard.get_dashboard_data",  # Payment Advice
	"Dunning": _BO + ".api.payment_advice_dashboard.get_dashboard_data",  # Payment Advice
	"Payment Entry": _BO + ".api.payment_advice_dashboard.get_payment_entry_dashboard_data",  # Payment Advice
	"Payment Advice": _BO + ".api.payment_advice_dashboard.get_payment_advice_dashboard_data",  # Payment Advice
}

permission_query_conditions = {
	"Ticket": _BO + ".ticket.get_permission_query_conditions",  # support tickets
}

has_permission = {
	"Ticket": _BO + ".ticket.has_permission",  # support tickets
	"Purchase Receipt": _BO + ".purchase_receipt_gate.has_permission",  # Purchase Receipt lock (switch, off)
}

doc_events = {
	"Sales Invoice": {
		"before_validate": [
			*_BRANCH_DEFAULTS,  # Branch from cost centre / warehouse, then pushed to the rows
			_BO + ".site_switches.branch_price_list",  # branch price lists (switch, off)
		],
		"validate": [
			_BO + ".site_switches.selling_price_check",  # minimum selling price, desk and POS (switch, off)
			_BO + ".site_switches.branch_price_list_guard",  # branch price lists (switch, off)
		],
		"before_submit": _BO + ".site_switches.selling_gate",  # customer master rules (switch, off)
		"on_submit": _BO + ".site_switches.inter_company_si_submit",  # inter-company purchase invoice (switch, off)
	},
	"Delivery Note": {
		"before_validate": [
			*_BRANCH_DEFAULTS,  # Branch from cost centre / warehouse, then pushed to the rows
			_BO + ".site_switches.branch_price_list",  # branch price lists (switch, off)
		],
		"validate": [
			_BO + ".site_switches.selling_price_check",  # minimum selling price, desk and POS (switch, off)
			_BO + ".site_switches.branch_price_list_guard",  # branch price lists (switch, off)
		],
	},
	"Purchase Invoice": {
		"before_validate": [
			*_BRANCH_DEFAULTS,  # Branch from cost centre / warehouse, then pushed to the rows
			_BO + ".api.purchase_order_invoice.untick_stock_when_the_goods_already_arrived",  # Update Stock locked on purchase invoices
			_BO + ".api.purchase_order_invoice.require_stock_update",  # Update Stock locked on purchase invoices
			_BO + ".purchase_tax_template.set_template_by_currency",  # purchase tax template picked automatically
			_BO + ".overrides.purchase_invoice.set_advance_allocation",  # purchase invoice checks: overbilling, advances
			_BO + ".supplier_invoice_no.require_no_spaces",  # Supplier Invoice No without spaces
			_BO + ".site_switches.branch_price_list",  # branch price lists (switch, off)
			_BO + ".site_switches.inter_company_pi_before_validate",  # inter-company purchase invoice (switch, off)
		],
		"validate": [
			_BO + ".overrides.purchase_invoice.validate",  # purchase invoice checks: overbilling, advances
			_BO + ".landed_cost.validate_charges",  # landed cost
			_BO + ".goods_in.validate_receipt_against_goods_in",  # Goods In
			_BO + ".payment_term_split.repair_term_less_schedule",  # Payment Entry fixes: payment terms
			_BO + ".landed_cost_with_invoice.validate_invoice",  # landed cost with the import invoice
			_BO + ".site_switches.buying_gate",  # supplier master rules (switch, off)
			_BO + ".site_switches.branch_price_list_guard",  # branch price lists (switch, off)
		],
		"on_save": _BO + ".overrides.purchase_invoice.on_save",  # purchase invoice checks: overbilling, advances
		"on_update": _BO + ".landed_cost_with_invoice.follow_invoice",  # landed cost with the import invoice
		"on_submit": [
			_BO + ".landed_cost_with_invoice.submit_vouchers",  # landed cost with the import invoice
			_BO + ".api.purchase_return.auto_create_pr_return",  # debit note returns its Purchase Receipt
			_BO + ".goods_in.update_invoiced_qty",  # Goods In
			_BO + ".asset_tracking_item.create_tracking_asset",  # asset tracking for expensed items
		],
		"on_cancel": _BO + ".goods_in.update_invoiced_qty",  # Goods In
		"before_cancel": _BO + ".landed_cost_with_invoice.cancel_vouchers",  # landed cost with the import invoice
		"on_trash": _BO + ".landed_cost_with_invoice.delete_vouchers",  # landed cost with the import invoice
		"before_submit": [
			_BO + ".landed_cost_with_invoice.require_voucher_at_submit",  # landed cost with the import invoice
			_BO + ".landed_cost.require_links",  # landed cost
		],
	},
	"Purchase Receipt": {
		"before_validate": [
			*_BRANCH_DEFAULTS,  # Branch from cost centre / warehouse, then pushed to the rows
			_BO + ".purchase_tax_template.set_template_by_currency",  # purchase tax template picked automatically
			_BO + ".site_switches.branch_price_list",  # branch price lists (switch, off)
		],
		"validate": [
			_BO + ".landed_cost.validate_charges",  # landed cost
			_BO + ".goods_in.validate_receipt_against_goods_in",  # Goods In
			_BO + ".site_switches.buying_gate",  # supplier master rules (switch, off)
			_BO + ".site_switches.branch_price_list_guard",  # branch price lists (switch, off)
		],
		"before_submit": _BO + ".landed_cost.require_links",  # landed cost
		"on_submit": _BO + ".asset_tracking_item.create_tracking_asset",  # asset tracking for expensed items
	},
	"Purchase Order": {
		"before_validate": [
			*_BRANCH_DEFAULTS,  # Branch from cost centre / warehouse, then pushed to the rows
			_BO + ".purchase_tax_template.set_template_by_currency",  # purchase tax template picked automatically
			_BO + ".site_switches.branch_price_list",  # branch price lists (switch, off)
		],
		"validate": [
			_BO + ".payment_term_split.repair_term_less_schedule",  # Payment Entry fixes: payment terms
			_BO + ".purchase_order_procurement.validate",  # buying chain (per company, off)
			_BO + ".award_override.validate",  # buying chain: reason when not buying the recommended quote
			_BO + ".po_stock_count.refresh",  # stock count on POs (switch, off)
			_BO + ".po_stock_count.require_count_on_entry",  # stock count on POs (switch, off)
			_BO + ".auto_reorder.flag_over_max",  # auto reorder (min/max)
			_BO + ".po_finance_approval.set_finance_rule",  # PO finance approval (needs permission_manager)
			_BO + ".site_switches.buying_gate",  # supplier master rules (switch, off)
			_BO + ".site_switches.branch_price_list_guard",  # branch price lists (switch, off)
		],
		"before_submit": _BO + ".po_stock_count.require_count",  # stock count on POs (switch, off)
		"before_cancel": _BO + ".purchase_order_cancel.before_cancel_require_remark",  # PO cancel reason
	},
	"Quotation": {
		"before_validate": [
			*_BRANCH_DEFAULTS,  # Branch from cost centre / warehouse, then pushed to the rows
			_BO + ".site_switches.branch_price_list",  # branch price lists (switch, off)
		],
		"validate": [
			_BO + ".site_switches.selling_price_check",  # minimum selling price, desk and POS (switch, off)
			_BO + ".site_switches.branch_price_list_guard",  # branch price lists (switch, off)
		],
	},
	"Sales Order": {
		"before_validate": [
			*_BRANCH_DEFAULTS,  # Branch from cost centre / warehouse, then pushed to the rows
			_BO + ".site_switches.branch_price_list",  # branch price lists (switch, off)
		],
		"validate": [
			_BO + ".site_switches.selling_price_check",  # minimum selling price, desk and POS (switch, off)
			_BO + ".site_switches.branch_price_list_guard",  # branch price lists (switch, off)
		],
		"before_submit": _BO + ".site_switches.selling_gate",  # customer master rules (switch, off)
	},
	"Supplier Quotation": {
		"before_validate": [
			*_BRANCH_DEFAULTS,  # Branch from cost centre / warehouse, then pushed to the rows
			_BO + ".purchase_tax_template.set_template_by_currency",  # purchase tax template picked automatically
			_BO + ".site_switches.branch_price_list",  # branch price lists (switch, off)
		],
		"validate": [
			_BO + ".procurement_flow.validate_supplier_quotation",  # buying chain / quotation comparison
			_BO + ".site_switches.branch_price_list_guard",  # branch price lists (switch, off)
		],
	},
	"Report": {
		"before_insert": _BO + ".report_numbering.number_new_report",  # report numbers
		"after_rename": _BO + ".report_numbering.follow_rename",  # report numbers
	},
	"Back Office Settings": {
		"on_update": [
			_BO + ".purchase_receipt_gate.clear_boot_cache",  # Purchase Receipt lock (switch, off)
			_BO + ".journal_entry_valuation_reference.clear_boot_cache",  # valuation cost journal names its purchase
			_BO + ".cash_deposit.on_settings_update",  # branch cash banking (switch, off)
			_BO + ".site_switches.on_settings_update",  # Back Office Settings switches
		],
	},
	"Stock Entry": {
		"before_validate": _BO + ".stock_entry_expense.apply_expense_account",  # one expense account per Material Issue
	},
	"Period Closing Voucher": {
		"before_submit": _BO + ".period_closing.validate_open_items",  # period closing check
	},
	"Payment Entry": {
		"before_validate": [
			_BO + ".payment_entry_voucher_gate.note_named_rows",  # payment must name an invoice (switch, off)
			_BO + ".payment_term_split.fill_reference_terms",  # Payment Entry fixes: payment terms
			_BO + ".payment_currency_rounding.clamp_rounding_excess",  # Payment Entry fixes: currency rounding
		],
		"validate": [
			_BO + ".payment_entry_amend_deductions.trim_surplus_deductions",  # Payment Entry fixes: amended deductions
			_BO + ".payment_entry_voucher_gate.validate_has_voucher",  # payment must name an invoice (switch, off)
			_BO + ".api.payment_advice_hooks.validate_payment_entry_advice",  # Payment Advice
			_BO + ".payment_entry_reference_date.set_reference_dates",  # invoice date on payment reference rows
			_BO + ".pdc_transfer.validate",  # cheques (PDC)
			_BO + ".pdc_transfer.validate_journal",  # cheques (PDC)
			_BO + ".site_switches.buying_gate",  # supplier master rules (switch, off)
		],
		"on_submit": [
			_BO + ".api.payment_advice_hooks.on_payment_entry_submit",  # Payment Advice
			_BO + ".pdc_transfer.on_submit",  # cheques (PDC)
		],
		"on_cancel": [
			_BO + ".api.payment_advice_hooks.on_payment_entry_cancel",  # Payment Advice
			_BO + ".pdc_transfer.on_cancel",  # cheques (PDC)
		],
		"on_update_after_submit": [
			_BO + ".payment_entry_reference_date.fill_missing_reference_dates",  # invoice date on payment reference rows
			_BO + ".pdc_transfer.validate_journal",  # cheques (PDC)
			_BO + ".pdc_transfer.on_update_after_submit",  # cheques (PDC)
		],
	},
	"Journal Entry": {
		"validate": [
			_BO + ".api.loyalty_reward_rows.validate_loyalty_reward_rows",  # loyalty journal rows
			_BO + ".journal_entry_valuation_reference.validate",  # valuation cost journal names its purchase
			_BO + ".pdc_transfer.journal_validate",  # cheques (PDC)
			_BO + ".site_switches.je_cost_center",  # journal row cost centre from its branch (switch, off)
		],
		"on_submit": _BO + ".pdc_transfer.journal_on_change",  # cheques (PDC)
		"on_cancel": _BO + ".pdc_transfer.journal_on_change",  # cheques (PDC)
		"before_cancel": _BO + ".cash_deposit.guard_journal_cancel",  # branch cash banking (switch, off)
		"before_update_after_submit": _BO + ".site_switches.je_cost_center",  # journal row cost centre from its branch (switch, off)
	},
	"Customer": {
		"validate": [
			_BO + ".party_contact_cache.fill_mobile_no_from_cache",  # supplier / customer phone on the list
			_BO + ".site_switches.customer_validate",  # customer master rules (switch, off)
			_BO + ".site_switches.title_case_party",  # Title Case customer / supplier names (switch, off)
		],
		"on_update": _BO + ".party_documents.relink_attachments",  # supporting documents on customers / suppliers
		"onload": [
			_BO + ".party_documents.set_onload",  # supporting documents on customers / suppliers
			_BO + ".party_dashboard.set_dashboard_info",  # balance on the supplier / customer form
		],
		"before_save": [
			_BO + ".site_switches.customer_receivable_account",  # own ledger account per party (switch, off)
			_BO + ".site_switches.title_case_party",  # Title Case customer / supplier names (switch, off)
		],
		"before_insert": _BO + ".site_switches.title_case_party",  # Title Case customer / supplier names (switch, off)
		"before_rename": _BO + ".site_switches.title_case_rename",  # Title Case customer / supplier names (switch, off)
	},
	"Supplier": {
		"validate": [
			_BO + ".party_contact_cache.fill_mobile_no_from_cache",  # supplier / customer phone on the list
			_BO + ".site_switches.supplier_validate",  # supplier master rules (switch, off)
			_BO + ".site_switches.title_case_party",  # Title Case customer / supplier names (switch, off)
		],
		"on_update": _BO + ".party_documents.relink_attachments",  # supporting documents on customers / suppliers
		"onload": [
			_BO + ".party_documents.set_onload",  # supporting documents on customers / suppliers
			_BO + ".party_dashboard.set_dashboard_info",  # balance on the supplier / customer form
		],
		"after_insert": _BO + ".supplier_validation.remind_attachment",  # supplier master rules (switch, off)
		"before_save": [
			_BO + ".site_switches.supplier_payable_account",  # own ledger account per party (switch, off)
			_BO + ".site_switches.title_case_party",  # Title Case customer / supplier names (switch, off)
		],
		"before_insert": _BO + ".site_switches.title_case_party",  # Title Case customer / supplier names (switch, off)
		"before_rename": _BO + ".site_switches.title_case_rename",  # Title Case customer / supplier names (switch, off)
	},
	"Sales Person": {
		"validate": _BO + ".title_case.title_case_master",  # Title Case for other masters
		"before_insert": _BO + ".title_case.title_case_master",  # Title Case for other masters
		"before_rename": _BO + ".title_case.title_case_master_rename",  # Title Case for other masters
	},
	"Driver": {
		"validate": _BO + ".title_case.title_case_master",  # Title Case for other masters
		"before_insert": _BO + ".title_case.title_case_master",  # Title Case for other masters
	},
	"Company": {
		"validate": [
			_BO + ".title_case.title_case_master",  # Title Case for other masters
			_BO + ".stock_reconciliation_account.validate_company_account",  # one Stock Reconciliation account (switch, off)
		],
		"before_insert": _BO + ".title_case.title_case_master",  # Title Case for other masters
		"before_rename": _BO + ".title_case.title_case_master_rename",  # Title Case for other masters
	},
	"Stock Reconciliation": {
		"before_validate": _BO + ".site_switches.stock_reco_set_account",  # one Stock Reconciliation account (switch, off)
		"validate": _BO + ".site_switches.stock_reco_validate",  # one Stock Reconciliation account (switch, off)
	},
	"Material Request": {
		"validate": _BO + ".auto_reorder.warn_over_max_request",  # auto reorder (min/max)
	},
	"Landed Cost Voucher": {
		"validate": [
			_BO + ".landed_cost.validate_charges",  # landed cost
			_BO + ".landed_cost_with_invoice.validate_voucher",  # landed cost with the import invoice
		],
		"before_submit": _BO + ".landed_cost.require_links",  # landed cost
		"on_trash": _BO + ".landed_cost_with_invoice.guard_voucher_trash",  # landed cost with the import invoice
		"on_cancel": _BO + ".landed_cost_with_invoice.remind_after_cancel",  # landed cost with the import invoice
	},
	"*": {
		"on_submit": _BO + ".supporting_documents.remind_on_submit",  # supporting documents check
		"validate": _BO + ".site_switches.alt_cc_validate",  # alternative cost centres (switch, off)
	},
	"Request for Quotation": {
		"validate": _BO + ".procurement_flow.validate_request_for_quotation",  # buying chain / quotation comparison
	},
	"Activity Log": {
		"before_insert": _BO + ".api.impersonation_log.capture_impersonation_reason",  # impersonation reason
	},
	"Contact": {
		"on_update": _BO + ".party_contact_cache.sync_from_contact",  # supplier / customer phone on the list
		"on_trash": _BO + ".party_contact_cache.clear_on_contact_trash",  # supplier / customer phone on the list
		"validate": _BO + ".site_switches.contact_validate",  # customer master rules (switch, off)
	},
	"Address": {
		"on_update": _BO + ".party_contact_cache.sync_from_address",  # supplier / customer phone on the list
		"on_trash": _BO + ".party_contact_cache.clear_on_address_trash",  # supplier / customer phone on the list
		"validate": _BO + ".site_switches.address_validate",  # customer master rules (switch, off)
	},
	"Item": {
		"before_insert": _BO + ".item_case.capitalise_item",  # items in capitals
		"validate": _BO + ".auto_reorder.validate_item_levels",  # auto reorder (min/max)
		"before_validate": _BO + ".item_case.capitalise_item",  # items in capitals
	},
	"Comment": {
		"after_insert": _BO + ".ticket.on_comment",  # support tickets
	},
	"ToDo": {
		"on_update": _BO + ".ticket.sync_assignee_from_todo",  # support tickets
	},
	"Customer Group": {
		"before_insert": _BO + ".title_case.title_case_master",  # Title Case for other masters
		"validate": _BO + ".title_case.title_case_master",  # Title Case for other masters
		"before_rename": _BO + ".title_case.title_case_master_rename",  # Title Case for other masters
	},
	"Supplier Group": {
		"before_insert": _BO + ".title_case.title_case_master",  # Title Case for other masters
		"validate": _BO + ".title_case.title_case_master",  # Title Case for other masters
		"before_rename": _BO + ".title_case.title_case_master_rename",  # Title Case for other masters
	},
	"Territory": {
		"before_insert": _BO + ".title_case.title_case_master",  # Title Case for other masters
		"validate": _BO + ".title_case.title_case_master",  # Title Case for other masters
		"before_rename": _BO + ".title_case.title_case_master_rename",  # Title Case for other masters
	},
	"Department": {
		"before_insert": _BO + ".title_case.title_case_master",  # Title Case for other masters
		"validate": _BO + ".title_case.title_case_master",  # Title Case for other masters
	},
	"Designation": {
		"before_insert": _BO + ".title_case.title_case_master",  # Title Case for other masters
		"validate": _BO + ".title_case.title_case_master",  # Title Case for other masters
		"before_rename": _BO + ".title_case.title_case_master_rename",  # Title Case for other masters
	},
	"Employee": {
		"before_insert": _BO + ".title_case.title_case_master",  # Title Case for other masters
		"validate": _BO + ".title_case.title_case_master",  # Title Case for other masters
	},
	"Bank": {
		"before_insert": _BO + ".title_case.title_case_master",  # Title Case for other masters
		"validate": _BO + ".title_case.title_case_master",  # Title Case for other masters
		"before_rename": _BO + ".title_case.title_case_master_rename",  # Title Case for other masters
	},
	"Bank Account": {
		"before_insert": _BO + ".title_case.title_case_master",  # Title Case for other masters
		"validate": _BO + ".title_case.title_case_master",  # Title Case for other masters
	},
	"Employee Transfer": {
		"on_submit": _BO + ".site_switches.employee_transfer_submit",  # employee transfer moves the user (switch, off)
		"on_cancel": _BO + ".site_switches.employee_transfer_cancel",  # employee transfer moves the user (switch, off)
	},
	"Cost Center": {
		"after_insert": _BO + ".site_switches.alt_cc_sync",  # alternative cost centres (switch, off)
		"on_update": _BO + ".site_switches.alt_cc_sync",  # alternative cost centres (switch, off)
		"on_trash": _BO + ".site_switches.alt_cc_drop",  # alternative cost centres (switch, off)
		"after_rename": _BO + ".site_switches.alt_cc_rename",  # alternative cost centres (switch, off)
	},
}


def _add_doc_events(doctype, event, method):
	"""Append `method` to doc_events[doctype][event], keeping what is already registered there."""
	slot = doc_events.setdefault(doctype, {})
	current = slot.get(event)
	methods = [] if current is None else list(current) if isinstance(current, (list, tuple)) else [current]
	slot[event] = methods + [method]


# each document kept to its own company -- Branch / Price List / Salesperson / Mode of Payment / Alternative Cost Center of
# another company refused, the selling tax template and the letter head taken from the document's company
# (sf_trading 0.1.173-0.1.180). Always on: with one company it changes nothing (checked on this site's documents, about
# 3 ms per POS sale), and it is in place the day a second company is added.
for _doctype in ("Quotation", "Sales Order", "Sales Invoice", "Delivery Note", "POS Invoice", "Supplier Quotation",
		"Purchase Order", "Purchase Receipt", "Purchase Invoice", "Material Request", "Stock Entry", "Stock Reconciliation",
		"Landed Cost Voucher", "Payment Entry", "Journal Entry", "Payment Request", "Payment Advice", "Expense Claim",
		"Item", "Item Group", "Brand", "Customer"):
	_add_doc_events(_doctype, "validate", _BO + ".company_scope.validate_company_links")
for _doctype in ("Quotation", "Sales Order", "Sales Invoice", "Delivery Note", "Purchase Order", "Purchase Receipt",
		"Purchase Invoice", "Payment Entry", "Material Request", "Stock Entry", "Journal Entry"):
	_add_doc_events(_doctype, "validate", _BO + ".company_letter_head.set_company_letter_head")
for _doctype in ("Quotation", "Sales Order", "Sales Invoice", "Delivery Note", "POS Invoice"):
	_add_doc_events(_doctype, "before_validate", _BO + ".sales_tax_template.replace_other_company_template")

boot_session = [
	_BO + ".purchase_receipt_gate.boot_session",  # Purchase Receipt lock (switch, off)
	_BO + ".report_numbering.boot_numbers",  # report numbers
	_BO + ".financial_statements_search_links.boot_session",  # financial report links
	_BO + ".announcements.boot_session",  # Updates Hub
	_BO + ".journal_entry_valuation_reference.boot_session",  # valuation cost journal names its purchase
	_BO + ".cash_deposit.boot_session",  # branch cash banking (switch, off)
	_BO + ".site_switches.boot_session",  # Back Office Settings switches
	_BO + ".site_switches.alt_cc_boot",  # alternative cost centres (switch, off)
]

hr_suite_branch_for_cost_center = [
	_BO + ".site_switches.cost_center_branch",  # journal row cost centre from its branch (switch, off)
]

override_whitelisted_methods = {
	"erpnext.buying.doctype.purchase_order.purchase_order.make_purchase_invoice": _BO + ".api.purchase_order_invoice.make_purchase_invoice",  # Update Stock locked on purchase invoices
	"frappe.desk.query_report.get_data_for_custom_field": _BO + ".api.query_report_columns.get_data_for_custom_field",  # Add Column on big reports
	"frappe.desk.query_report.get_script": _BO + ".api.report_script.get_script",  # report script extensions
	"erpnext.stock.doctype.stock_reconciliation.stock_reconciliation.get_difference_account": _BO + ".site_switches.stock_reco_difference_account",  # one Stock Reconciliation account (switch, off)
}

scheduler_events = {
	"cron": {
		"0 8 * * *": [_BO + ".cash_deposit.morning_run"],
	},
	"daily": [
		_BO + ".site_switches.overdue_alerts",  # daily overdue invoice alerts (switch, off)
		_BO + ".document_expiry.check_expiring_documents",  # supporting document expiry reminders
		_BO + ".ticket.close_resolved_tickets",  # support tickets
		_BO + ".motivation.prune_seen",  # Updates Hub: daily motivation line
	],
	"all": [
		_BO + ".api.payment_automation.run_due_automations",  # scheduled supplier payments
		_BO + ".announcements.run_schedule",  # Updates Hub
	],
}

jinja = {"methods": [_BO + ".item_label.label_context", _BO + ".comparison_statement.comparison_statement"]}

# This app's setup steps, run one by one by setup.run_after_migrate (the only after_migrate hook): a step that fails
# is tried once more and then reported, but never stops the steps after it -- on a first deploy one failing custom
# field used to abort the migrate and leave every later step (workspaces, seeds, reports) undone.
sfc_after_migrate_steps = [
	_BO + ".setup.after_migrate",
	_BO + ".site_switches.stock_reco_fields",  # one Stock Reconciliation account (switch, off)
	_BO + ".inter_branch.ensure_branch_accounting_dimension",  # Branch accounting dimension
	_BO + ".period_closing.ensure_custom_fields",  # period closing check
	_BO + ".pdc_transfer.ensure_custom_fields",  # cheques (PDC)
	_BO + ".payment_entry_reference_date.ensure_custom_fields",  # invoice date on payment reference rows
	_BO + ".payment_unreconciliation.ensure_workspace_links",  # Payment Unreconciliation
	_BO + ".financial_report_links.ensure_workspace_links",  # financial report links
	_BO + ".cash_deposit.ensure_custom_fields",  # branch cash banking (switch, off)
	_BO + ".cash_flow_projection.setup.ensure_custom_fields",  # Projected Cash Flow
	_BO + ".system_defaults.sync_system_settings_defaults",  # System Settings save fix
	_BO + ".user_permission_fields.apply",  # restricted users see more
	_BO + ".purchase_order_cancel.ensure_custom_fields",  # PO cancel reason
	_BO + ".journal_entry_valuation_reference.ensure_custom_fields",  # valuation cost journal names its purchase
	_BO + ".purchase_order_procurement.ensure_custom_fields",  # buying chain (per company, off)
	_BO + ".auto_reorder.ensure_custom_fields",  # auto reorder (min/max)
	_BO + ".po_finance_approval.ensure_custom_fields",  # PO finance approval (needs permission_manager)
	_BO + ".award_override.ensure_custom_fields",  # buying chain: reason when not buying the recommended quote
	_BO + ".party_contact_cache.ensure_custom_fields",  # supplier / customer phone on the list
	_BO + ".pdc_transfer.ensure_rejection_field",  # cheques (PDC)
	_BO + ".ticket.setup",  # support tickets
	_BO + ".landed_cost.ensure_custom_fields",  # landed cost
	_BO + ".landed_cost_with_invoice.ensure_custom_fields",  # landed cost with the import invoice
	_BO + ".report_numbering.ensure_custom_fields",  # report numbers
	_BO + ".payment_entry_journal.ensure_custom_fields",  # Get Outstanding Journal Entries
	_BO + ".order_cancellation.ensure_custom_fields",  # PO cancel reason
	_BO + ".order_cancellation.seed_reasons",  # PO cancel reason
	_BO + ".party_documents.seed_document_types",  # supporting documents on customers / suppliers
	_BO + ".party_documents.place_documents_grid",  # supporting documents on customers / suppliers
	_BO + ".goods_in.ensure_custom_fields",  # Goods In
	_BO + ".party_rules.setup",  # master rule sets
	_BO + ".po_stock_count.ensure_custom_fields",  # stock count on POs (switch, off)
	_BO + ".announcements.setup",  # Updates Hub
	_BO + ".asset_depreciation_hold.ensure_custom_fields",  # depreciation on hold
	_BO + ".employee_transfer_access.ensure_custom_fields",
	_BO + ".site_switches.alt_cc_after_migrate",  # alternative cost centres (switch, off)
	_BO + ".setup.finish",
]

after_migrate = [_BO + ".setup.run_after_migrate"]
