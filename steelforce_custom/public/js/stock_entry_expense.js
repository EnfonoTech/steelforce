// steelforce_custom/public/js/stock_entry_expense.js -- copied from sf_trading/public/js/stock_entry.js (its
// expense-account part; sf_trading's script also blanks a new entry's warehouses, which is NOT copied).
// One expense account for a whole Material Issue. The server stamps it onto every row
// before validation; this mirrors it into the grid straight away so the account the
// accountant is about to save is the one on screen, rather than a surprise after saving.
const SFC_MATERIAL_ISSUE = "Material Issue";

function sfc_apply_expense_account(frm) {
    if (frm.doc.purpose !== SFC_MATERIAL_ISSUE || !frm.doc.custom_expense_account) {
        return;
    }
    (frm.doc.items || []).forEach((row) => {
        frappe.model.set_value(row.doctype, row.name, "expense_account", frm.doc.custom_expense_account);
    });
    frm.refresh_field("items");
}

frappe.ui.form.on("Stock Entry", {
    setup: function (frm) {
        // a write-off account of this company, and never a group
        frm.set_query("custom_expense_account", function () {
            return {
                filters: {
                    company: frm.doc.company,
                    is_group: 0,
                },
            };
        });
    },

    custom_expense_account: function (frm) {
        sfc_apply_expense_account(frm);
    },

    purpose: function (frm) {
        sfc_apply_expense_account(frm);
    },
});

frappe.ui.form.on("Stock Entry Detail", {
    items_add: function (frm) {
        sfc_apply_expense_account(frm);
    },
});
