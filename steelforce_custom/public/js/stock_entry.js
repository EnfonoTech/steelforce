// steelforce_custom/public/js/stock_entry.js -- from sf_trading/public/js/stock_entry.js, its warehouse part only (the
// expense-account part is stock_entry_expense.js). A new Stock Entry starts with no default source / target warehouse,
// while Back Office Settings > "Start a New Stock Entry With No Warehouses" is on (it is off: a Manufacture entry made
// from a Work Order brings its own warehouses, and this would blank them).
frappe.ui.form.on("Stock Entry", {
    setup: function (frm) {
        frm._wh_cleared = false;
    },

    refresh: function (frm) {
        if (!sfc_on("clear_stock_entry_warehouses")) return;
        if (frm.doc.__islocal && !frm._wh_cleared) {
            frm._wh_cleared = true;
            frm.set_value("from_warehouse", "");
            frm.set_value("to_warehouse", "");
        }
    },
});
