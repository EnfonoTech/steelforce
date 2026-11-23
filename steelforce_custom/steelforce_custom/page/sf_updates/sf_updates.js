// apps/steelforce_custom/steelforce_custom/page/sf_updates/sf_updates.js
//
// My Updates: everything meant for the signed-in person -- announcements, new features, rules,
// reports and notices -- with what is new, what waits for their confirmation, and the reports
// they may open. A manager also sees what the team has posted and who has read it.
//
// The cards, their buttons and the counters come from public/js/announcements.js (window.sf_ann);
// who may see what comes from sf_trading/announcements.py. Nothing here decides access.

// Everything that expires is listed here too, from sf_trading/expiry_hub.py: a tile, an "Expiry" view with
// its own filters, and a short panel at the side. Who sees what is decided there, never in this file.
const SF_XAPI = "steelforce_custom.backoffice.expiry_hub.";
const sf_xcall = (method, args) => frappe.xcall(SF_XAPI + method, args || {});

frappe.pages["sf-updates"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({
		parent: wrapper,
		title: __("My Updates"),
		single_column: true,
	});
	wrapper.sf_hub = new SfUpdatesHub(wrapper, page);
};

frappe.pages["sf-updates"].on_page_show = function (wrapper) {
	if (wrapper.sf_hub) wrapper.sf_hub.show();
};

// leaving the page always leaves full screen, so the rest of the desk is never left without its navbar
frappe.pages["sf-updates"].on_page_hide = function (wrapper) {
	if (wrapper.sf_hub) wrapper.sf_hub.set_full(false);
};

class SfUpdatesHub {
	constructor(wrapper, page) {
		this.wrapper = wrapper;
		this.page = page;
		this.can_post = !!((frappe.boot.sf_announcements || {}).can_post);
		this.state = { view: "all", kind: null, search: "", total: 0, shown: 0 };
		this.reports = [];
		this.report_total = 0;
		this.reports_all = false;
		this.opened = null;
		this.request = 0;
		this.xitems = [];
		this.xpanel = [];
		this.xstate = { status: "all", rule: "", rules: [], counts: {} };

		this.build();
		this.bind();
	}

	// ── Layout ─────────────────────────────────────────────────────────────────────────
	build() {
		const A = window.sf_ann;
		const tiles = [
			{ key: "unread", icon: "bell", label: __("New for you"), cls: "announcement", view: "unread" },
			{ key: "need_ack", icon: "check", label: __("Waiting for your OK"), cls: "rule", view: "need_ack" },
			{ key: "urgent", icon: "alert", label: __("Urgent"), cls: "urgent", view: "urgent" },
			{ key: "expiry", icon: "clock", label: __("Expiring or expired"), cls: "expiry", view: "expiry" },
			{ key: "reports", icon: "chart", label: __("Reports you can open"), cls: "report", view: null },
		];
		const view_chips = [
			{ view: "all", label: __("All") },
			{ view: "unread", label: __("Unread") },
			{ view: "need_ack", label: __("Need my OK") },
			{ view: "urgent", label: __("Urgent") },
			{ view: "expiry", label: __("Expiry") },
		];
		const kind_chips = A.KIND_LIST.map((kind) => ({ kind, label: A.kind_meta(kind).plural }));

		const chip = (c) =>
			`<button class="sf-fchip" data-view="${c.view || ""}" data-kind="${c.kind || ""}">${A.esc(c.label)}</button>`;

		this.$root = $(`
			<div class="sf-hub">
				<section class="sf-hero">
					<div>
						<div class="sf-hero-eyebrow"></div>
						<h2 class="sf-hero-title"></h2>
						<p class="sf-hero-sub"></p>
						<div class="sf-hero-quote" hidden></div>
					</div>
					<div class="sf-hero-stamp"><strong>0</strong>${A.esc(__("new for you"))}</div>
				</section>

				<section class="sf-tiles">
					${tiles
						.map(
							(t) => `
						<button class="sf-tile sf-k-${t.cls}" data-tile="${t.key}" data-view="${t.view || ""}">
							<span class="sf-tile-label">${A.svg(t.icon)} ${A.esc(t.label)}</span>
							<span class="sf-tile-num">0</span>
							<span class="sf-tile-tick"><i></i></span>
						</button>`
						)
						.join("")}
				</section>

				<div data-region="focus"></div>

				<section class="sf-toolbar">
					<div class="sf-chips">
						${view_chips.map(chip).join("")}
						<span class="sf-fchip-sep"></span>
						${kind_chips.map(chip).join("")}
						${this.can_post ? `<span class="sf-fchip-sep"></span><button class="sf-fchip" data-view="posts" data-kind="">${A.esc(__("Posted by us"))}</button>` : ""}
					</div>
					<div class="sf-search"><input type="search" class="form-control input-sm" placeholder="${A.esc(__("Search updates"))}"></div>
				</section>

				<section class="sf-xbar" data-region="xbar" hidden>
					<div class="sf-xchips"></div>
					<select class="form-control input-sm sf-xrule" hidden></select>
				</section>

				<div class="sf-hub-grid">
					<div class="sf-feed" data-region="feed"></div>
					<aside class="sf-side">
						<div class="sf-panel sf-k-expiry" data-region="expiry-panel" hidden>
							<h4 class="sf-panel-title">${A.svg("clock")} ${A.esc(__("Expiring soon"))}</h4>
							<div data-region="expiry-list"></div>
						</div>
						<div class="sf-panel sf-k-report" data-region="reports">
							<h4 class="sf-panel-title">${A.svg("chart")} ${A.esc(__("Reports for you"))}</h4>
							<input type="search" class="form-control input-sm" placeholder="${A.esc(__("Find a report"))}">
							<div data-region="report-list"></div>
						</div>
					</aside>
				</div>
			</div>`).appendTo(this.page.main);

		this.$feed = this.$root.find("[data-region=feed]");
		this.$focus = this.$root.find("[data-region=focus]");
		this.$reports = this.$root.find("[data-region=report-list]");
		this.$xbar = this.$root.find("[data-region=xbar]");
		this.$xpanel = this.$root.find("[data-region=expiry-panel]");
		this.$xlist = this.$root.find("[data-region=expiry-list]");

		if (this.can_post) {
			this.page.set_primary_action(__("New Announcement"), () => frappe.new_doc("SF Announcement"), "add");
		}
		this.page.set_secondary_action(__("Mark all as read"), () => this.mark_all_read());
		this.full = false;
		this.$full_btn = this.page.add_button(__("Full screen"), () => this.set_full(!this.full), {
			icon: "es-line-expand",
		});
		this.paint_hero();
		this.paint_chips();
		this.paint_tiles(A.counts());
	}

	// ── Full screen ────────────────────────────────────────────────────────────────────
	// The browser's own full screen plus a body class that hides the navbar and lets the page use the
	// whole width. Where the browser refuses full screen, the class alone still gives the wide layout.
	// Esc leaves it (the browser's full-screen Esc, or the keydown below when only the class is on).
	set_full(on) {
		on = !!on;
		if (on === this.full) return;
		this.full = on;
		$("body").toggleClass("sf-hub-full", on);
		this.$full_btn.html(
			`${frappe.utils.icon("es-line-expand")} ${on ? __("Exit full screen") : __("Full screen")}`
		);
		const root = document.documentElement;
		if (on && root.requestFullscreen) {
			root.requestFullscreen().catch(() => {});
		} else if (!on && document.fullscreenElement && document.exitFullscreen) {
			document.exitFullscreen().catch(() => {});
		}
	}

	bind() {
		const A = window.sf_ann;

		$(document)
			.off(".sfhubfull")
			.on("fullscreenchange.sfhubfull", () => {
				if (this.full && !document.fullscreenElement) this.set_full(false);
			})
			.on("keydown.sfhubfull", (event) => {
				if (event.key === "Escape" && this.full && !document.fullscreenElement) this.set_full(false);
			});

		// the feed is wired again on every load, because the "posted by us" view draws its cards differently
		A.wire(this.$focus, { opts: {} });

		this.$root.on("click", ".sf-fchip", (event) => {
			const $c = $(event.currentTarget);
			const kind = $c.data("kind") || null;
			this.state.kind = kind;
			this.state.view = kind ? "all" : $c.data("view") || "all";
			this.paint_chips();
			this.load(true);
		});

		this.$root.on("click", ".sf-tile", (event) => {
			const $t = $(event.currentTarget);
			if ($t.data("tile") === "reports") {
				this.$root.find("[data-region=reports]")[0].scrollIntoView({ behavior: "smooth", block: "center" });
				return;
			}
			this.state.view = $t.data("view");
			this.state.kind = null;
			this.paint_chips();
			this.load(true);
		});

		let timer = null;
		this.$root.find(".sf-search input").on("input", (event) => {
			clearTimeout(timer);
			const value = event.target.value;
			timer = setTimeout(() => {
				this.state.search = value;
				this.load(true);
			}, 300);
		});

		let report_timer = null;
		this.$root.find("[data-region=reports] input").on("input", (event) => {
			clearTimeout(report_timer);
			const value = event.target.value;
			report_timer = setTimeout(() => this.load_reports(value), 300);
		});

		this.$root.on("click", "[data-more=feed]", () => this.load(false));
		this.$root.on("click", "[data-more=reports]", () => {
			this.reports_all = !this.reports_all;
			this.paint_reports();
		});
		this.$root.on("click", ".sf-rep", (event) => {
			const report = this.reports[$(event.currentTarget).data("i")];
			if (report) frappe.set_route(...report.route);
		});
		this.$root.on("click", "[data-focus-close]", () => this.$focus.empty());

		// ── Expiry ──
		this.$root.on("click", ".sf-xchip", (event) => {
			this.xstate.status = $(event.currentTarget).data("status");
			this.load(true);
		});
		this.$root.on("change", ".sf-xrule", (event) => {
			this.xstate.rule = event.target.value;
			this.load(true);
		});
		this.$root.on("click", "[data-xact]", (event) => this.expiry_action($(event.currentTarget)));
		this.$root.on("click", ".sf-xrow, [data-xmore]", () => {
			this.state.view = "expiry";
			this.state.kind = null;
			this.xstate.status = "all";
			this.paint_chips();
			this.load(true);
			this.$root.find(".sf-toolbar")[0].scrollIntoView({ behavior: "smooth", block: "start" });
		});

		// counters move when something is read, confirmed or arrives -- here or in the pop-up
		$(document).on("sf_ann:counts.sfhub", (event, counts) => this.paint_tiles(counts));
		$(document).on("sf_ann:new.sfhub sf_ann:changed.sfhub", () => {
			if ($(this.wrapper).is(":visible")) this.load(true);
		});
	}

	// ── Showing the page ───────────────────────────────────────────────────────────────
	show() {
		const A = window.sf_ann;
		A.call("get_summary").then((counts) => A.set_counts(counts));
		sf_xcall("get_expiry_summary", { fresh: 1 })
			.then((counts) => {
				A.set_counts(counts);
				this.load_expiry_panel();
			})
			.catch(() => {});
		frappe.xcall("steelforce_custom.backoffice.motivation.get_motivation").then((m) => this.paint_quote(m));
		this.load(true);
		this.load_reports(this.$root.find("[data-region=reports] input").val());

		const open = (frappe.route_options && frappe.route_options.open) || new URLSearchParams(window.location.search).get("open");
		frappe.route_options = null;
		if (open && open !== this.opened) {
			this.opened = open;
			this.focus(open);
		}
	}

	// the update a notification pointed at, opened and marked read
	focus(name) {
		const A = window.sf_ann;
		A.call("get_one", { announcement: name })
			.then((item) => {
				if (!item) return null;
				const unread = item.status === "Published" && !item.is_read && !item.require_ack;
				return unread
					? A.call("mark_read", { names: JSON.stringify([name]) })
							.then(A.set_counts)
							.then(() => A.call("get_one", { announcement: name }))
					: item;
			})
			.then((item) => {
				if (!item) return;
				this.$focus.html(`
					<div class="sf-feed" style="margin-bottom:16px">
						${A.card(item, { expanded: true }).replace("sf-card ", "sf-card is-focus ")}
						<button class="sf-more" data-focus-close>${A.esc(__("Close this"))}</button>
					</div>`);
				this.$focus[0].scrollIntoView({ behavior: "smooth", block: "start" });
			})
			.catch(() => {
				this.opened = null;
			});
	}

	// ── Painting ───────────────────────────────────────────────────────────────────────
	paint_hero() {
		const A = window.sf_ann;
		const hour = new Date().getHours();
		const greeting = hour < 12 ? __("Good morning") : hour < 17 ? __("Good afternoon") : __("Good evening");
		const name = (frappe.boot.user && frappe.boot.user.first_name) || frappe.session.user_fullname || "";
		const c = A.counts();
		const sub = c.urgent
			? __("{0} urgent: please read it first.", [c.urgent])
			: c.expiry_expired
			? __("{0} documents have expired. Open Expiry to renew them.", [c.expiry_expired])
			: c.unread
			? __("{0} new for you. Everything that concerns you is here.", [c.unread])
			: __("You are all caught up. New rules, reports and notices will show up here.");
		const $title = this.$root.find(".sf-hero-title").text(name ? `${greeting}, ` : greeting);
		if (name) $title.append($("<em>").text(name));
		this.$root.find(".sf-hero-sub").text(sub);
		this.$root.find(".sf-hero-stamp strong").text(c.unread || 0);
		let today = "";
		try {
			today = new Date().toLocaleDateString(frappe.boot.lang || undefined, { weekday: "long", day: "numeric", month: "long" });
		} catch (e) {
			today = new Date().toDateString();
		}
		this.$root.find(".sf-hero-eyebrow").text(today.replace(/,\s*/, " \u00b7 "));
	}

	// today's motivation, kept at the top of the page all day (a manager can switch this off in the settings)
	paint_quote(m) {
		const A = window.sf_ann;
		const $quote = this.$root.find(".sf-hero-quote");
		if (!m || !m.message || !m.show_in_hub) {
			$quote.prop("hidden", true).empty();
			return;
		}
		$quote
			.html(`${A.svg("sun")}<span>&ldquo;${A.esc(m.message)}&rdquo;${m.author ? ` <em>&mdash; ${A.esc(m.author)}</em>` : ""}</span>`)
			.prop("hidden", false);
	}

	paint_tiles(counts) {
		const c = counts || {};
		this.$root.find("[data-tile=unread] .sf-tile-num").text(c.unread || 0);
		this.$root.find("[data-tile=need_ack] .sf-tile-num").text(c.need_ack || 0);
		this.$root.find("[data-tile=urgent] .sf-tile-num").text(c.urgent || 0);
		this.$root.find("[data-tile=urgent]").toggleClass("is-hot", !!c.urgent);
		this.$root.find("[data-tile=need_ack]").toggleClass("is-hot", !!c.need_ack);
		this.$root.find("[data-tile=reports] .sf-tile-num").text(this.report_total || 0);
		this.$root.find("[data-tile=expiry]").prop("hidden", !c.expiry_access).toggleClass("is-hot", !!c.expiry_expired);
		this.$root.find("[data-tile=expiry] .sf-tile-num").text(c.expiry_attention || 0);
		// the ticked meter under each number: a few ticks for a few updates, full for the report count
		const fill = (key, width) => this.$root.find(`[data-tile=${key}] .sf-tile-tick i`).css("width", `${Math.min(100, width)}%`);
		fill("unread", (c.unread || 0) * 28);
		fill("need_ack", (c.need_ack || 0) * 28);
		fill("urgent", (c.urgent || 0) * 28);
		fill("expiry", (c.expiry_attention || 0) * 28);
		fill("reports", this.report_total ? 100 : 0);
		this.paint_hero();
	}

	paint_chips() {
		const { view, kind } = this.state;
		this.$root.find(".sf-fchip").each(function () {
			const $c = $(this);
			const is_kind = !!$c.data("kind");
			const active = is_kind ? $c.data("kind") === kind : !kind && $c.data("view") === view;
			$c.toggleClass("is-active", active);
			if (is_kind) $c.addClass("sf-k-" + window.sf_ann.kind_meta($c.data("kind")).cls);
		});
		const has_expiry = !!window.sf_ann.counts().expiry_access;
		this.$root.find('.sf-fchip[data-view="expiry"]').prop("hidden", !has_expiry);
		this.$xbar.prop("hidden", !(has_expiry && view === "expiry"));
		this.$root.find(".sf-tile").each(function () {
			$(this).toggleClass("is-active", !kind && !!$(this).data("view") && $(this).data("view") === view);
		});
	}

	skeleton() {
		this.$feed.html('<div class="sf-skel"></div><div class="sf-skel"></div><div class="sf-skel"></div>');
	}

	empty_state() {
		const A = window.sf_ann;
		const { view, kind, search } = this.state;
		let title = __("Nothing here yet");
		let text = __("When a manager posts something for you, it will show up here.");
		if (search) {
			title = __("No match");
			text = __("Nothing matches \"{0}\". Try a shorter word.", [search]);
		} else if (view === "unread") {
			title = __("You have read everything");
			text = __("New updates will appear here as soon as they are published.");
		} else if (view === "need_ack") {
			title = __("Nothing waits for your OK");
			text = __("Rules that need your confirmation will show up here.");
		} else if (view === "expiry") {
			title = this.xstate.status === "snoozed" ? __("Nothing is snoozed") : __("Nothing is about to expire");
			text =
				this.xstate.status === "snoozed"
					? __("A date you snooze waits here until it comes back.")
					: __("Documents show up here before they expire, and stay until their date is renewed.");
		} else if (view === "urgent") {
			title = __("Nothing urgent");
			text = __("Urgent notices show up here and as a pop-up.");
		} else if (view === "posts") {
			title = __("You have not posted anything yet");
			text = __("Use the New Announcement button to tell people something.");
		} else if (kind) {
			text = __("There is nothing of this type for you right now.");
		}
		return `<div class="sf-empty">${A.svg("inbox")}<h4>${A.esc(title)}</h4><div>${A.esc(text)}</div></div>`;
	}

	// ── The feed ───────────────────────────────────────────────────────────────────────
	load(reset) {
		if (this.state.view === "expiry") return this.load_expiry(reset);
		const A = window.sf_ann;
		const posts = this.state.view === "posts";
		const ticket = ++this.request;
		if (reset) {
			this.state.shown = 0;
			this.skeleton();
		}
		A.call("get_feed", {
			view: this.state.view,
			kind: this.state.kind,
			search: this.state.search,
			start: this.state.shown,
			page_length: 15,
		}).then((feed) => {
			if (ticket !== this.request) return; // a newer request has already replaced this one
			this.state.total = feed.total;
			if (reset) this.$feed.empty();
			this.$feed.find("[data-more=feed]").remove();

			if (reset && !feed.items.length) {
				this.$feed.html(this.empty_state());
				return;
			}
			const opts = { posts };
			A.wire(this.$feed, { opts });
			this.$feed.append(feed.items.map((item) => A.card(item, opts)).join(""));
			this.state.shown += feed.items.length;

			if (this.state.shown < this.state.total) {
				this.$feed.append(
					`<button class="sf-btn sf-loadmore" data-more="feed">${A.esc(__("Show more ({0} left)", [this.state.total - this.state.shown]))}</button>`
				);
			}
		});
	}

	// ── Expiry ─────────────────────────────────────────────────────────────────────────
	apply_expiry_counts(c) {
		window.sf_ann.set_counts({
			expiry_access: 1,
			expiry_expired: c.expired,
			expiry_week: c.week,
			expiry_attention: c.attention,
			expiry_snoozed: c.snoozed,
		});
	}

	when_text(days) {
		if (days === 0) return __("Expires today");
		if (days === 1) return __("Expires tomorrow");
		if (days === -1) return __("Expired yesterday");
		return days < 0 ? __("Expired {0} days ago", [-days]) : __("{0} days left", [days]);
	}

	short_when(days) {
		return days === 0 ? __("Today") : days < 0 ? __("{0}d late", [-days]) : __("{0}d", [days]);
	}

	load_expiry(reset) {
		const ticket = ++this.request;
		if (reset) {
			this.state.shown = 0;
			this.skeleton();
		}
		sf_xcall("get_expiry_feed", {
			status: this.xstate.status,
			rule: this.xstate.rule,
			search: this.state.search,
			start: this.state.shown,
			page_length: 15,
		}).then((feed) => {
			if (ticket !== this.request) return; // a newer request has already replaced this one
			this.state.total = feed.total;
			this.xstate.counts = feed.counts;
			this.xstate.rules = feed.rules;
			this.apply_expiry_counts(feed.counts);
			this.paint_xbar();
			if (reset) {
				this.$feed.empty();
				this.xitems = [];
			}
			this.$feed.find("[data-more=feed]").remove();
			if (reset && !feed.items.length) {
				this.$feed.html(this.empty_state());
				return;
			}
			const base = this.xitems.length;
			this.xitems = this.xitems.concat(feed.items);
			this.$feed.append(feed.items.map((item, i) => this.expiry_card(item, base + i)).join(""));
			this.state.shown += feed.items.length;
			if (this.state.shown < this.state.total) {
				this.$feed.append(
					`<button class="sf-btn sf-loadmore" data-more="feed">${window.sf_ann.esc(__("Show more ({0} left)", [this.state.total - this.state.shown]))}</button>`
				);
			}
		});
	}

	load_expiry_panel() {
		if (!window.sf_ann.counts().expiry_access) {
			this.$xpanel.prop("hidden", true);
			return;
		}
		sf_xcall("get_expiry_feed", { status: "all", page_length: 6 }).then((feed) => {
			this.apply_expiry_counts(feed.counts);
			this.paint_expiry_panel(feed);
		});
	}

	paint_expiry_panel(feed) {
		const A = window.sf_ann;
		this.$xpanel.prop("hidden", false);
		if (!feed.items.length) {
			this.$xlist.html(`<div class="text-muted small" style="padding:6px 2px">${A.esc(__("Nothing is about to expire."))}</div>`);
			return;
		}
		const rows = feed.items
			.map((item) => {
				const badge = item.state === "expired" ? "is-urgent" : item.state === "week" ? "is-important" : "";
				return `
					<button class="sf-rep sf-xrow">
						<span class="sf-rep-ico">${A.svg(item.state === "expired" ? "alert" : "clock")}</span>
						<span class="sf-rep-main">
							<div class="sf-rep-name">${A.esc(item.title)}</div>
							<div class="sf-rep-sub">${A.esc([item.document, item.number].filter(Boolean).join(" · "))}</div>
						</span>
						<span class="sf-badge ${badge}">${A.esc(this.short_when(item.days_left))}</span>
					</button>`;
			})
			.join("");
		const c = feed.counts;
		const total = (c.expired || 0) + (c.week || 0) + (c.later || 0);
		const more = total > feed.items.length ? `<button class="sf-more" data-xmore>${A.esc(__("See all {0}", [total]))}</button>` : "";
		this.$xlist.html(rows + more);
	}

	paint_xbar() {
		const A = window.sf_ann;
		const c = this.xstate.counts || {};
		const chips = [
			["all", __("All"), (c.expired || 0) + (c.week || 0) + (c.later || 0)],
			["expired", __("Expired"), c.expired || 0],
			["week", __("This week"), c.week || 0],
			["later", __("Later"), c.later || 0],
			["snoozed", __("Snoozed"), c.snoozed || 0],
		];
		this.$xbar.find(".sf-xchips").html(
			chips
				.map(
					([status, label, n]) =>
						`<button class="sf-xchip${this.xstate.status === status ? " is-active" : ""}" data-status="${status}">${A.esc(label)}<b>${n}</b></button>`
				)
				.join("")
		);
		const $rule = this.$xbar.find(".sf-xrule");
		const rules = this.xstate.rules || [];
		$rule.prop("hidden", rules.length < 2);
		$rule.html(
			`<option value="">${A.esc(__("All kinds"))}</option>` +
				rules
					.map((r) => `<option value="${A.esc(r.rule)}"${this.xstate.rule === r.rule ? " selected" : ""}>${A.esc(r.label)} (${r.count})</option>`)
					.join("")
		);
	}

	expiry_card(item, i) {
		const A = window.sf_ann;
		const esc = A.esc;
		const cls = item.state === "expired" ? "urgent" : item.state === "week" ? "rule" : "announcement";
		const rail = item.state === "expired" ? __("Expired") : item.state === "week" ? __("This week") : __("Coming up");
		const badge = item.state === "expired" ? "is-urgent" : item.state === "week" ? "is-important" : "";
		const line = [item.document, item.number].filter(Boolean).join(" · ");

		const actions = [];
		if (item.can_open) {
			actions.push(`<button class="sf-btn is-primary" data-xact="open" data-i="${i}">${esc(__("Open and renew"))} ${A.svg("arrow")}</button>`);
		} else {
			actions.push(`<span class="sf-locked">${A.svg("lock")} ${esc(__("You cannot open this record. Ask the person who looks after it."))}</span>`);
		}
		if (item.snoozed_until) {
			actions.push(`<span class="sf-done">${A.svg("clock")} ${esc(__("Snoozed until {0}", [frappe.datetime.str_to_user(item.snoozed_until)]))}</span>`);
			actions.push(`<button class="sf-btn" data-xact="unsnooze" data-i="${i}">${esc(__("Show it again"))}</button>`);
		} else if (item.can_snooze) {
			actions.push(`<button class="sf-btn" data-xact="snooze" data-i="${i}">${esc(__("Snooze"))}</button>`);
		}

		return `
			<article class="sf-card sf-k-${cls}${item.state === "expired" ? " sf-p-urgent" : ""}" data-x="${i}">
				<div class="sf-card-rail"><span>${esc(rail)}</span></div>
				<div class="sf-card-main">
					<div class="sf-card-top">
						<span class="sf-badge ${badge}">${esc(this.when_text(item.days_left))}</span>
						<span class="sf-card-time">${esc(frappe.datetime.str_to_user(item.expiry_date))}</span>
					</div>
					<h3 class="sf-card-title">${esc(item.title)}</h3>
					<p class="sf-card-summary">${esc(line)}</p>
					<div class="sf-card-meta">
						<span>${esc(item.rule_label)}</span>
						<span>${esc(__(item.doctype))}${item.reference !== item.title ? ` ${esc(item.reference)}` : ""}</span>
						${item.responsible ? `<span>${A.svg("users")} ${esc(item.responsible)}</span>` : ""}
					</div>
					<div class="sf-card-actions">${actions.join("")}</div>
				</div>
			</article>`;
	}

	expiry_action($btn) {
		const A = window.sf_ann;
		const item = this.xitems[$btn.data("i")];
		if (!item) return;
		const act = $btn.data("xact");
		if (act === "open") {
			if (item.route) frappe.set_route(...item.route);
		} else if (act === "snooze") {
			this.snooze_dialog(item);
		} else if (act === "unsnooze") {
			sf_xcall("unsnooze", { rule: item.rule, reference: item.reference, row: item.row }).then((counts) => {
				A.set_counts(counts);
				this.load(true);
				this.load_expiry_panel();
			});
		}
	}

	snooze_dialog(item) {
		const A = window.sf_ann;
		const dialog = new frappe.ui.Dialog({
			title: __("Snooze {0}", [item.title]),
			fields: [
				{
					fieldname: "days",
					fieldtype: "Int",
					label: __("For how many days"),
					reqd: 1,
					default: Math.min(7, item.max_snooze),
					description: __("1 to {0}. It comes back by itself, or when the expiry date is changed.", [item.max_snooze]),
				},
				{ fieldname: "reason", fieldtype: "Small Text", label: __("Why") },
			],
			primary_action_label: __("Snooze"),
			primary_action: (values) => {
				sf_xcall("snooze", {
					rule: item.rule,
					reference: item.reference,
					row: item.row,
					days: values.days,
					reason: values.reason || "",
				}).then((counts) => {
					dialog.hide();
					A.set_counts(counts);
					frappe.show_alert({ message: __("Snoozed for {0} days", [values.days]), indicator: "green" });
					this.load(true);
					this.load_expiry_panel();
				});
			},
		});
		dialog.show();
	}

	mark_all_read() {
		const A = window.sf_ann;
		A.call("mark_all_read").then((counts) => {
			A.set_counts(counts);
			frappe.show_alert({ message: __("All updates marked as read"), indicator: "green" });
			this.load(true);
		});
	}

	// ── Reports for you ────────────────────────────────────────────────────────────────
	load_reports(search) {
		const A = window.sf_ann;
		A.call("get_my_reports", { search: search || "" }).then((reports) => {
			this.reports = reports || [];
			// the tile counts every report the person can open, not just those the search box leaves
			if (!search) this.report_total = this.reports.length;
			this.paint_reports();
			this.paint_tiles(A.counts());
		});
	}

	paint_reports() {
		const A = window.sf_ann;
		if (!this.reports.length) {
			this.$reports.html(`<div class="text-muted small" style="padding:6px 2px">${A.esc(__("No reports to show."))}</div>`);
			return;
		}
		const visible = this.reports_all ? this.reports : this.reports.slice(0, 8);
		const rows = visible
			.map((report, i) => {
				const sub = report.announced_title
					? __("Announced: {0}", [report.announced_title])
					: report.is_new
					? __("Updated recently")
					: report.module || "";
				return `
					<button class="sf-rep" data-i="${i}">
						<span class="sf-rep-ico">${A.svg("chart")}</span>
						<span class="sf-rep-main">
							<div class="sf-rep-name">${A.esc(report.name)}</div>
							<div class="sf-rep-sub">${A.esc(sub)}</div>
						</span>
						${report.is_new ? `<span class="sf-badge is-new">${A.esc(__("New"))}</span>` : ""}
					</button>`;
			})
			.join("");
		const more =
			this.reports.length > 8
				? `<button class="sf-more" data-more="reports">${A.esc(this.reports_all ? __("Show fewer") : __("Show all {0}", [this.reports.length]))}</button>`
				: "";
		this.$reports.html(rows + more);
	}
}
