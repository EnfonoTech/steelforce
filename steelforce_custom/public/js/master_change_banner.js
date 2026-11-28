// sf_trading/public/js/master_change_banner.js
// A change to a Customer, Supplier, Item or Account is sent for approval, not saved (sf_trading/master_change.py).
//  * The form's primary button reads "Send for Approval": everything changed on the form goes as ONE request, and a
//    later send by the same person is added to that request while it waits.
//  * A master with a request waiting says so in a banner. The state travels with the document (`__onload`), so the
//    banner is there when the form is, not after a second call.
//  * What the waiting request asks is IN the fields and the grids of the form, for everybody who opens it (a blank field
//    or an empty grid would read as "nothing was asked").
//  * When a send is taken (or refused because somebody else's request waits) the form answers at once: it is
//    reloaded to the master as it is saved (a taken send) or shows the notice (a refused one).

if (!frappe.__sf_master_change_banner) {
	frappe.__sf_master_change_banner = true;
	const MASTERS = ["Customer", "Supplier", "Item", "Account"];
	const esc = (text) => frappe.utils.escape_html(text);
	const copy = (value) => JSON.parse(JSON.stringify(value === undefined ? null : value));

	// "Customer Approver (Ali, Sara) / Credit Approval Officer (nobody holds it)" -- who can act now
	const withText = (row) => (row.with || []).map((w) => {
		const names = (w.users || []).length ? w.users.map((u) => esc(u.full_name)).join(", ") : __("nobody holds it");
		return `${esc(__(w.role))} (${names})`;
	}).join(" / ");

	function banner(frm, rows) {
		try {
			frm.dashboard.clear_headline();
		} catch (e) { /* an older dashboard has no clear_headline */ }
		if (!rows || !rows.length) return;
		const lines = rows.map((row) => {
			const link = `<a href="/app/sf-master-change-request/${encodeURIComponent(row.name)}">${esc(row.name)}</a>`;
			const by = esc(row.requested_by_name || row.requested_by);
			// what was asked, as the approver reads it (the server wrote and escaped it)
			const asked = row.summary
				? `<details style="margin-top:6px"><summary style="cursor:pointer"><b>${__("What was asked")}</b></summary>`
					+ `<div style="margin-top:6px;overflow-x:auto">${row.summary}</div></details>`
				: "";
			return `${link} &mdash; ${__("asked by {0} on {1}", [by, esc(row.requested_on_text || "")])}<br>${__("With")}: ${withText(row)}${asked}`;
		});
		frm.dashboard.set_headline_alert(
			`<b>${__("A change to this record is waiting for approval.")}</b> `
			+ __("Nobody else's change is taken until it is approved or rejected. The requester's own further changes are added to it.")
			+ `<br>${lines.join("<br>")}`,
			"orange"
		);
	}

	// the primary button sends the changes for approval (it is still the form's Save: a change that needs no approval is saved)
	function relabel(frm) {
		const $button = frm.page && frm.page.btn_primary;
		if (!$button || !$button.length) return;
		if ($button.text().trim() === __("Save")) $button.text(__("Send for Approval"));
		if (!frm.__sf_mcr_relabel) {
			frm.__sf_mcr_relabel = true;
			frm.$wrapper.on("dirty", () => { if (frm.__sf_mcr_hold) setTimeout(() => relabel(frm), 0); });
		}
	}

	// What was asked is IN the form: the requested value of each field and the requested rows of each grid are put where the
	// master's own are, marked "waiting for approval", and the rows that are new are tinted. Nothing is typed (the form is not
	// dirty) and the master is not touched; it goes by itself when the request is decided and the form reloads.
	//  * The requester's own request is values they can go on editing: their next send is added to it. A row keeps the name it
	//    has in the request, so a row edited here is that row and not a new one.
	//  * For anybody else it is a display: those fields and grids are read-only, and the master's own values are put back
	//    before any save of theirs (a credit officer's own edit must not carry another person's request along, and the server
	//    would refuse it as a change).
	function mark(frm, fieldname, note, readOnly) {
		frm.__sf_mcr_marked = frm.__sf_mcr_marked || {};
		const df = frm.get_docfield(fieldname) || {};
		if (!(fieldname in frm.__sf_mcr_marked)) {
			frm.__sf_mcr_marked[fieldname] = { description: df.description || "", read_only: df.read_only ? 1 : 0 };
		}
		frm.set_df_property(fieldname, "description", note);
		if (readOnly) frm.set_df_property(fieldname, "read_only", 1);
	}

	function unmark(frm) {
		const marked = frm.__sf_mcr_marked || {};
		Object.keys(marked).forEach((fieldname) => {
			try {
				frm.set_df_property(fieldname, "description", marked[fieldname].description);
				frm.set_df_property(fieldname, "read_only", marked[fieldname].read_only);
			} catch (e) { /* the field is not on this form any more */ }
		});
		frm.__sf_mcr_marked = {};
	}

	// what the form shows in place of the master's, kept on the form object (not on the document, which is posted on a save)
	// and tied to the document it was shown on: a reloaded document is a new one and is shown afresh
	function shown(frm) {
		if (!frm.__sf_mcr || frm.__sf_mcr.doc !== frm.doc) {
			frm.__sf_mcr = { doc: frm.doc, shown: false, mine: false, original: null, added: {} };
		}
		return frm.__sf_mcr;
	}

	function tint(frm) {
		try {
			const added = shown(frm).added || {};
			Object.keys(added).forEach((fieldname) => {
				const grid = frm.fields_dict[fieldname] && frm.fields_dict[fieldname].grid;
				((grid && grid.grid_rows) || []).forEach((gridRow) => {
					if (added[fieldname][gridRow.doc.name]) $(gridRow.wrapper).css("background", "var(--orange-50, #fff7ed)");
				});
			});
		} catch (e) { /* only a tint */ }
	}

	// The rows of a grid are put where the master's own are the way the server's rows are (frappe.model.add_to_locals): under the
	// name the request gives them (`frm.add_child` keeps none) and without marking the form dirty (`frappe.model.add_child` does).
	function putRows(frm, fieldname, rows) {
		const childDoctype = frm.fields_dict[fieldname].df.options;
		frappe.model.clear_table(frm.doc, fieldname);
		rows.forEach((values, index) => {
			const row = Object.assign({}, values, {
				doctype: childDoctype, parent: frm.doc.name, parentfield: fieldname, parenttype: frm.doctype, idx: index + 1,
			});
			if (!row.name) row.name = frappe.utils.get_random(10);
			frappe.model.add_to_locals(row);
			frm.doc[fieldname].push(row);
		});
	}

	// putting values on a clean form must leave it clean: "Not Saved" is for what the person typed
	function settle(frm) {
		const clean = () => {
			try {
				frm.doc.__unsaved = 0;
				frm.toolbar.set_indicator();
			} catch (e) { /* only the label */ }
		};
		clean();
		setTimeout(clean, 300);
	}

	function showAsked(frm, rows, formState) {
		try {
			if (!frm.doc) return;
			const state = shown(frm);
			if (state.shown) return tint(frm);
			const requests = (rows || []).filter((row) => row.asked);
			const request = requests.find((row) => row.mine) || requests[0];
			if (!request) return;
			const wasDirty = frm.is_dirty();
			state.shown = true;
			state.mine = !!request.mine;
			const original = { fields: {}, tables: {} };
			state.original = original;
			state.overlay = { fields: {}, tables: {} };
			state.added = {};
			// only a person who is locked out of the form cannot change what is shown; the one who may decide the request edits
			// the master itself (their save posts the master's own values and their own changes: postedWithout)
			const readOnly = !request.mine && !!(formState && formState.locked);
			const base = request.mine
				? __("Waiting for approval ({0}): shown here, not saved yet", [request.name])
				: __("Waiting for approval ({0}), asked by {1}: shown here, not saved yet", [request.name, request.requested_by_name || request.requested_by]);
			const fields = request.asked.fields || {};
			Object.keys(fields).forEach((fieldname) => {
				original.fields[fieldname] = copy(frm.doc[fieldname]);
				frm.doc[fieldname] = fields[fieldname];
				state.overlay.fields[fieldname] = copy(fields[fieldname]);
				mark(frm, fieldname, base, readOnly);
				frm.refresh_field(fieldname);
			});
			const tables = request.asked.tables || {};
			Object.keys(tables).forEach((fieldname) => {
				const held = copy(frm.doc[fieldname] || []);
				original.tables[fieldname] = held;
				const named = {};
				held.forEach((row) => { named[row.name] = true; });
				const asked = tables[fieldname] || [];
				const kept = {};
				asked.forEach((row) => { if (row.name) kept[row.name] = true; });
				putRows(frm, fieldname, asked);
				state.overlay.tables[fieldname] = copy(frm.doc[fieldname]);
				state.added[fieldname] = {};
				frm.doc[fieldname].forEach((row) => { if (!named[row.name]) state.added[fieldname][row.name] = true; });
				const removed = held.filter((row) => !kept[row.name]).length;
				mark(frm, fieldname, removed ? `${base}. ${__("{0} row(s) will be removed", [removed])}` : base, readOnly);
				frm.refresh_field(fieldname);
			});
			tint(frm);
			if (!wasDirty) settle(frm);
		} catch (e) { /* the banner and the request already say it */ }
	}

	// Somebody else's request is shown on the form, it is not this person's change. What a save POSTS is the master as it is saved
	// plus what THIS person changed: a field or a row still as the request has it goes as the master's own, a field they edited or
	// a row they edited or added goes as they have it, the master's rows that the request removes stay. The form itself is not
	// touched, so its own "is required" check is satisfied by what the request supplies and a refused save leaves the request on
	// the screen; the server never sees another person's request as a change.
	function rowContent(row) {
		const skip = ["idx", "modified", "modified_by", "creation", "owner", "docstatus"];
		const out = {};
		Object.keys(row).sort().forEach((key) => {
			if (!key.startsWith("__") && !skip.includes(key)) out[key] = row[key] === undefined || row[key] === null ? "" : row[key];
		});
		return JSON.stringify(out);
	}

	function postedWithout(frm) {
		const state = shown(frm);
		if (!state.original || state.mine) return null;
		const clean = copy(frm.doc);
		Object.keys(state.original.fields).forEach((fieldname) => {
			const untouched = JSON.stringify(frm.doc[fieldname] === undefined ? null : frm.doc[fieldname])
				=== JSON.stringify(state.overlay.fields[fieldname] === undefined ? null : state.overlay.fields[fieldname]);
			if (untouched) clean[fieldname] = state.original.fields[fieldname];
		});
		Object.keys(state.original.tables).forEach((fieldname) => {
			const held = {};
			state.original.tables[fieldname].forEach((row) => { held[row.name] = row; });
			const shownRows = {};
			(state.overlay.tables[fieldname] || []).forEach((row) => { shownRows[row.name] = row; });
			const out = [];
			(frm.doc[fieldname] || []).forEach((row) => {
				const was = shownRows[row.name];
				if (was && rowContent(row) === rowContent(was)) {
					if (held[row.name]) out.push(copy(held[row.name]));
				} else {
					out.push(copy(row));
				}
			});
			state.original.tables[fieldname].forEach((row) => { if (!shownRows[row.name]) out.push(copy(row)); });
			clean[fieldname] = out;
		});
		return clean;
	}

	const coreCall = frappe.call;
	frappe.call = function (opts) {
		try {
			if (opts && opts.method === "frappe.desk.form.save.savedocs" && opts.args && opts.args.doc) {
				const frm = window.cur_frm;
				if (frm && MASTERS.includes(frm.doctype) && frm.doc === opts.args.doc) {
					const clean = postedWithout(frm);
					if (clean) opts.args = Object.assign({}, opts.args, { doc: clean });
				}
			}
		} catch (e) { /* the server refuses a change that is not this person's anyway */ }
		return coreCall.apply(this, arguments);
	};

	// While a request waits the master is read-only for everybody but its requester and whoever may decide it (Administrator,
	// the master's approvers: the server says which, `state.locked`): every field and grid, the sidebar paperclip and the remove
	// buttons of the files, and Save. A Customer's own credit limits and its Disabled / Frozen flags stay open (they never go
	// through approval). The server says the same where the form is not used (a change is refused, a file is not attached:
	// master_change.guard_attachment). Those who may decide are not locked and their save goes in directly (`state.direct`).
	const NO_LOCK = ["Section Break", "Column Break", "Tab Break", "HTML", "Button", "Heading", "Image", "Fold"];

	function lockStyle() {
		if (document.getElementById("sf-mcr-style")) return;
		const style = document.createElement("style");
		style.id = "sf-mcr-style";
		style.textContent = ".sf-mcr-locked .add-attachment-btn, .sf-mcr-locked .attachment-row .remove-btn { display: none !important; }";
		document.head.appendChild(style);
	}

	function unlock(frm) {
		const locked = frm.__sf_mcr_locked || {};
		Object.keys(locked).forEach((fieldname) => {
			try { frm.set_df_property(fieldname, "read_only", locked[fieldname]); } catch (e) { /* not on this form */ }
		});
		frm.__sf_mcr_locked = {};
		$(frm.wrapper).add(frm.page && frm.page.wrapper).removeClass("sf-mcr-locked");
		if (frm.__sf_mcr_save_off) {
			frm.__sf_mcr_save_off = false;
			try { frm.enable_save(); } catch (e) { /* the form's own refresh brings Save back */ }
		}
	}

	function lock(frm, state) {
		try {
			if (!state.locked) return unlock(frm);
			lockStyle();
			$(frm.wrapper).add(frm.page && frm.page.wrapper).addClass("sf-mcr-locked");
			frm.__sf_mcr_locked = frm.__sf_mcr_locked || {};
			const free = new Set(state.free || []);
			Object.keys(frm.fields_dict || {}).forEach((fieldname) => {
				const control = frm.fields_dict[fieldname];
				if (free.has(fieldname) || !control || !control.df || NO_LOCK.includes(control.df.fieldtype)) return;
				// the request's own fields are marked read-only and restored together with the request (mark / unmark)
				if (frm.__sf_mcr_marked && fieldname in frm.__sf_mcr_marked) return;
				if (!(fieldname in frm.__sf_mcr_locked)) frm.__sf_mcr_locked[fieldname] = control.df.read_only ? 1 : 0;
				frm.set_df_property(fieldname, "read_only", 1);
			});
			if (!free.size) {
				frm.__sf_mcr_save_off = true;
				frm.disable_save();
			}
		} catch (e) { /* the server refuses it anyway */ }
	}

	function apply(frm, state) {
		const pending = state.pending || [];
		banner(frm, pending);
		if (!pending.length) unmark(frm);
		showAsked(frm, pending, state);
		lock(frm, state);
		frm.__sf_mcr_hold = !!state.hold;
		frm.__sf_mcr_waiting = pending.map((row) => row.name);
		if (state.hold) relabel(frm);
		if (pending.length) watch(frm);
	}

	// A form that is open does not hear that its request was approved or rejected in the Approvals inbox, so the notice
	// would stay for ever. While a request waits the form asks again every few seconds, and at once when its tab is
	// brought back. When the request is decided the notice goes, and the form is reloaded (an approved request changed
	// the master) unless something was typed on it.
	const WATCH_MS = 15000;

	function watch(frm) {
		if (frm.__sf_mcr_timer) return;
		frm.__sf_mcr_timer = setInterval(() => check(frm), WATCH_MS);
	}

	function unwatch(frm) {
		clearInterval(frm.__sf_mcr_timer);
		frm.__sf_mcr_timer = null;
	}

	function check(frm) {
		if (!frm.doc || frm.is_new() || window.cur_frm !== frm || !frm.__sf_mcr_waiting || !frm.__sf_mcr_waiting.length) {
			return unwatch(frm);
		}
		if (document.hidden) return;
		frappe.call({
			method: "steelforce_custom.backoffice.master_change.form_state",
			args: { doctype: frm.doctype, name: frm.doc.name },
			freeze: false,
			no_spinner: true,
			callback(r) {
				const state = r.message;
				if (!state || window.cur_frm !== frm) return;
				const now = (state.pending || []).map((row) => row.name).join();
				if (now === frm.__sf_mcr_waiting.join()) return;
				const decided = !(state.pending || []).length;
				apply(frm, state);
				if (!decided) return;
				unwatch(frm);
				if (frm.is_dirty()) {
					frappe.show_alert({
						message: __("The request on this record was decided. Reload the form to see the record as it is saved."),
						indicator: "orange",
					}, 10);
				} else {
					frm.reload_doc();
				}
			},
		});
	}

	document.addEventListener("visibilitychange", () => {
		const frm = window.cur_frm;
		if (!document.hidden && frm && MASTERS.includes(frm.doctype) && frm.__sf_mcr_waiting && frm.__sf_mcr_waiting.length) check(frm);
	});

	// The core Attach control saves the whole form the moment a file is uploaded (attach.js on_upload_complete). On a
	// master whose edits are held that save IS the request: every file attached to a row sent the half-filled row for
	// approval, and the next file another request. Here the file is attached and nothing is saved: the changes go
	// together when Send for Approval is pressed.
	//
	// A file attached is a change that is not sent yet, and a master is only sent complete: the check that Send for
	// Approval makes (Payment Terms, Mobile Number, Email, a Supporting Document with its file ...) is run when a file is
	// attached, in a row or from the sidebar, and what is still to be filled is shown then, not at the approval.
	// The form's own "is required" check lists only the fields marked required on the form (Payment Terms, Supporting
	// Documents ...). The master's own rules (Mobile Number, Email, a Supporting Document with its file, VAT document ...)
	// are the server's, and showed only after that popup was cleared: two rounds. Both lists are asked for here and shown in
	// ONE message.
	function formMissing(frm) {
		// the core check shows its own popup: take its message instead of showing it
		const show = frappe.msgprint;
		let caught = null;
		let complete = true;
		frappe.msgprint = (opts) => { caught = opts; };
		try {
			complete = frappe.ui.form.check_mandatory(frm);
		} catch (e) {
			complete = true;
		} finally {
			frappe.msgprint = show;
		}
		return complete === false && caught ? (typeof caught === "string" ? caught : caught.message || "") : "";
	}

	function whatIsMissing(frm) {
		const fromForm = formMissing(frm);
		return frappe.xcall("steelforce_custom.backoffice.master_change.send_check", { doc: JSON.stringify(frm.doc) })
			.then((result) => ({ doctype: frm.doctype, form: fromForm, server: result && !result.ok ? result.message : "" }))
			.catch(() => ({ doctype: frm.doctype, form: fromForm, server: "" }));
	}

	// a Customer and a Supplier have the Quick Edit Billing Fields button: the one place that takes the contact numbers, the
	// email, the address, the payment terms and the supporting documents together
	function quickEditHint(doctype) {
		if (!["Customer", "Supplier"].includes(doctype)) return "";
		return "<div>" + __("Tip: use the {0} button at the top of this form to fill the contact numbers, email, address, payment terms and supporting documents in one place.",
			["<b>" + __("Quick Edit Billing Fields") + "</b>"]) + "</div>";
	}

	function showMissing(missing) {
		const parts = [missing.form, missing.server].filter(Boolean);
		if (!parts.length) return false;
		// the server's own message may carry the tip already
		const hint = parts.join("").includes(__("Quick Edit Billing Fields")) ? "" : quickEditHint(missing.doctype);
		frappe.msgprint({ title: __("Still to fill before you send"), indicator: "orange",
			message: parts.join("<hr>") + (hint ? "<hr>" + hint : "") });
		return true;
	}

	function checkBeforeSend(frm) {
		if (frm.__sf_mcr_checking || !frm.__sf_mcr_hold || frm.is_new()) return;
		frm.__sf_mcr_checking = true;
		whatIsMissing(frm).then(showMissing).finally(() => { frm.__sf_mcr_checking = false; });
	}

	const Attach = frappe.ui.form && frappe.ui.form.ControlAttach;
	if (Attach && !Attach.prototype.__sf_mcr_patched) {
		Attach.prototype.__sf_mcr_patched = true;
		const original = Attach.prototype.on_upload_complete;
		Attach.prototype.on_upload_complete = async function (attachment) {
			const frm = this.frm;
			if (frm && MASTERS.includes(frm.doctype) && frm.__sf_mcr_hold && !frm.is_new()) {
				await this.parse_validate_and_set_in_model(attachment.file_url);
				frm.attachments.update_attachment(attachment);
				this.set_value(attachment.file_url);
				frappe.show_alert({
					message: __("File attached. Press Send for Approval when all the changes are made."),
					indicator: "orange",
				}, 7);
				checkBeforeSend(frm);
				return;
			}
			return original.call(this, attachment);
		};
	}

	// a file attached from the sidebar saves nothing either: say what is still to be filled
	const Attachments = frappe.ui.form && frappe.ui.form.Attachments;
	if (Attachments && !Attachments.prototype.__sf_mcr_patched) {
		Attachments.prototype.__sf_mcr_patched = true;
		const uploaded = Attachments.prototype.attachment_uploaded;
		Attachments.prototype.attachment_uploaded = function (attachment) {
			const result = uploaded.call(this, attachment);
			const frm = this.frm;
			if (frm && MASTERS.includes(frm.doctype)) checkBeforeSend(frm);
			return result;
		};
	}

	const handlers = {
		refresh(frm) {
			if (frm.is_new()) return;
			const carried = (frm.doc.__onload || {}).master_change;
			if (carried) return apply(frm, carried);
			frappe.call({
				method: "steelforce_custom.backoffice.master_change.form_state",
				args: { doctype: frm.doctype, name: frm.doc.name },
				callback(r) { if (r.message) apply(frm, r.message); },
			});
		},
		// Send for Approval: when the form's own check would stop the save, say everything that is missing in one message
		validate(frm) {
			if (!frm.__sf_mcr_hold || frm.is_new()) return;
			if (!formMissing(frm)) return;
			frappe.validated = false;
			return whatIsMissing(frm).then(showMissing);
		},
	};
	MASTERS.forEach((doctype) => frappe.ui.form.on(doctype, handlers));

	// A save the server answered with "sent for approval" is not a save: reload the form to the master as it is, which
	// carries the notice. A save refused because somebody else's request waits keeps what was typed and shows the notice.
	$(document).ajaxComplete((_event, xhr, settings) => {
		try {
			const frm = window.cur_frm;
			if (!frm || !MASTERS.includes(frm.doctype) || frm.is_new()) return;
			if (((settings && settings.url) || "").indexOf("savedocs") === -1) return;
			const type = (xhr.responseJSON || {}).exc_type;
			if (type === "ChangeSentForApproval") {
				frm.reload_doc();
			} else if (type === "ChangeAlreadyWaiting") {
				frappe.call({
					method: "steelforce_custom.backoffice.master_change.form_state",
					args: { doctype: frm.doctype, name: frm.doc.name },
					callback(r) { if (r.message) apply(frm, r.message); },
				});
			}
		} catch (e) { /* the notice is a convenience: the server's message already says it */ }
	});
}
