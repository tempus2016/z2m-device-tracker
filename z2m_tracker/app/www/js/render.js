// Shepherd sidebar script, part 10 of 12 (render): confirm dialog, pause alerts, render, phone More sheet.
// Plain scripts with no build step: they share one global scope and index.html loads them in order.
"use strict";
  // ------------------------------------------------------------ confirm dialog
  const confirmDialog = ({ title, html, ok, danger = false, filled = false, info = false }) => new Promise((resolve) => {
    const dlg = $("#confirmDlg");
    if (dlg.open) { resolve(false); return; }
    $("#cTitle").textContent = title; $("#cText").innerHTML = html; $("#cOk").textContent = ok;
    $("#cOk").className = `btn${filled ? " filled" : ""}${danger ? " danger" : ""}`;
    $("#cOk").disabled = false;
    dlg.returnValue = "cancel";
    // The browser puts focus back on the button that opened the dialog. One inside a menu that has since
    // closed is hidden, so focus would fall to the page: give it to the menu's own button.
    // The same goes for a button the page redrew while the dialog was open: find its replacement.
    const opener = document.activeElement, openerKey = focusKey(opener);
    const done = () => {
      dlg.removeEventListener("close", done);
      const el = opener?.isConnected ? opener : openerKey ? document.querySelector(openerKey) : null;
      if (el && !el.getClientRects().length) el.closest("details")?.querySelector("summary")?.focus({ preventScroll: true });
      else if (el && el !== opener) el.focus({ preventScroll: true });
      resolve(dlg.returnValue === "ok");
    };
    dlg.addEventListener("close", done);
    // Something to read has nothing to cancel.
    dlg.querySelector('button[value="cancel"]').hidden = info;
    dlg.showModal();
    // Focus goes to a button at the end, but a long text starts at its beginning.
    (danger ? dlg.querySelector('button[value="cancel"]') : $("#cOk")).focus({ preventScroll: true });
    dlg.scrollTop = $("#cText").scrollTop = 0;
  });
  $("#confirmDlg").addEventListener("click", (e) => { if (e.target.id === "confirmDlg") e.target.close("cancel"); });

  // Settings only (Settings → Backup): the server checks the file and says what is in it, the dialog
  // ticks a group each, and only the ticked groups are imported. A group with bad values can't be ticked.
  const SETTINGS_FILE_MAX = 1000000;
  const importSettingsFile = async (file) => {
    if (file.size > SETTINGS_FILE_MAX) { snack(t("settings_file.too_large"), ERR_MS); return; }
    let content, p;
    try { content = JSON.parse(await file.text()); }
    catch (err) { snack(t("restore.bad_json"), ERR_MS); return; }
    try { p = await api("api/settings_file/preview", { file: content }); }
    catch (err) { snack(err.message, ERR_MS); return; }
    const c = p.counts;
    const notes = {
      settings: t("settings_file.n_settings", { n: c.settings_changed }),
      limits: t("settings_file.n_limits", { n: c.limits }),
      battery: [t("settings_file.n_battery", { n: c.battery_devices, stock: c.stock }), c.cells ? t("cells.n_file", { n: c.cells }) : null].filter(Boolean).join(", "),
      details: t("settings_file.n_details", { n: c.details }),
      goals: t("settings_file.n_goals", { n: c.goals }),
      picks: t("settings_file.n_picks", { n: c.picks }),
      routes: t("settings_file.n_routes", { places: p.places.join(", ") || t("settings_file.no_places") }),
    };
    const row = (g) => {
      const bad = (p.errors[g] || []).length;
      return `<label class="set-row src-tick"><input type="checkbox" data-sfgroup="${g}" ${!bad && p.default_groups.includes(g) ? "checked" : ""} ${bad ? "disabled" : ""}><div class="text"><div class="t1">${th(`settings_file.g_${g}`)}</div><div class="t2">${esc(notes[g])}</div>${bad ? `<div class="t2 ob-bad">${th("settings_file.bad", { error: esc(p.errors[g][0]) })}</div>` : ""}</div></label>`;
    };
    const ref = Object.entries(p.reference || {}).map(([k, v]) => `${esc(k)}: ${esc(Array.isArray(v) ? v.join(", ") : String(v))}`).join("<br>");
    const html = `<p class="muted">${esc(file.name)}</p>${p.groups.map(row).join("")}
      ${p.unknown ? `<p>${th("settings_file.unknown", { n: p.unknown })}</p>` : ""}
      <p class="muted">${th("settings_file.reference")}</p>${ref ? `<details class="src-other"><summary>${th("settings_file.reference_show")}</summary><p class="muted">${ref}</p></details>` : ""}`;
    if (!(await confirmDialog({ title: t("settings_file.import_title"), ok: t("common.import"), filled: true, html }))) return;
    const groups = [...$("#cText").querySelectorAll("[data-sfgroup]")].filter((x) => x.checked).map((x) => x.dataset.sfgroup);
    if (!groups.length) { snack(t("settings_file.none_ticked"), ERR_MS); return; }
    try {
      const r = await api("api/settings_file/import", { file: content, groups });
      snack(t(r.unknown ? "settings_file.done_skipped" : "settings_file.done", { n: r.unknown }), 5000);
      await load(); renderSettings();
    } catch (err) { snack(err.message, ERR_MS); }
  };

  // Keyboard focus in dialogs. The sidebar runs in a frame inside Home Assistant, and a modal dialog only
  // blocks its own page: Tab past the last control would land on Home Assistant behind it. So Tab wraps
  // inside the top dialog. A dialog that is redrawn while open (the next wizard step, a background
  // refresh) loses the focused control with its old markup: focus goes back to the same control when
  // the new markup has it, or to the first one.
  const DIALOG_STOPS = 'button, [href], input, select, textarea, summary, [tabindex]:not([tabindex="-1"])';
  const dialogStops = (dlg) => [...dlg.querySelectorAll(DIALOG_STOPS)].filter((el) => !el.disabled && el.getClientRects().length);
  const topDialog = () => [...document.querySelectorAll("dialog[open]")].pop() || null;
  document.addEventListener("keydown", (e) => {
    if (e.key !== "Tab") return;
    const dlg = topDialog(); if (!dlg) return;
    const stops = dialogStops(dlg); if (!stops.length) return;
    const first = stops[0], last = stops[stops.length - 1], at = document.activeElement;
    if (!dlg.contains(at)) { e.preventDefault(); (e.shiftKey ? last : first).focus(); }
    else if (e.shiftKey && at === first) { e.preventDefault(); last.focus(); }
    else if (!e.shiftKey && at === last) { e.preventDefault(); first.focus(); }
  });
  document.querySelectorAll("dialog").forEach((dlg) => {
    let key = null;
    dlg.addEventListener("focusin", (e) => { key = focusKey(e.target); });
    dlg.addEventListener("close", () => { key = null; });
    new MutationObserver(() => {
      if (!dlg.open || topDialog() !== dlg || dlg.contains(document.activeElement)) return;
      const same = key && [...dlg.querySelectorAll(key)].find((el) => !el.disabled && el.getClientRects().length);
      (same || dialogStops(dlg)[0])?.focus({ preventScroll: true });
    }).observe(dlg, { childList: true, subtree: true });
  });
  $("#confirmDlg").addEventListener("change", (e) => { if (e.target.name === "lo") leftoverOk(); else if (e.target.name === "nm") namingOk(); });

  // ------------------------------------------------------------ pause alerts
  // Times are shown in the browser's zone; "tomorrow 08:00" is worked out by the app in its own zone.
  const pauseWhen = (iso) => (new Date(iso).toDateString() === new Date().toDateString() ? fmtTime(iso) : fmtDate(iso));
  // ------------------------------------------------------------ demo mode
  const renderDemo = () => {
    const n = state.data?.demo, el = $("#demoBanner");
    el.hidden = !n;
    el.innerHTML = n ? `${ic("information-outline")}<div class="body"><b>${th("demo.banner_title")}</b> ${th("demo.banner_text", { n })}</div><button class="btn" data-act="demo-off">${th("demo.turn_off")}</button>` : "";
  };
  const renderPause = () => {
    const p = state.data?.alerts_paused, el = $("#pauseBanner");
    $("#pauseLabel").textContent = t(p ? "pause.menu_resume" : "pause.menu");
    $("#pauseItem").dataset.act = p ? "resume-alerts" : "pause";
    el.hidden = !p;
    if (!p) { el.innerHTML = ""; return; }
    const head = p.until ? th("pause.banner_until", { time: esc(pauseWhen(p.until)) }) : th("pause.banner_forever");
    const since = esc(pauseWhen(p.since));
    const tail = p.pending ? th(p.until ? "pause.pending" : "pause.pending_resume", { n: p.pending, since }) : th(p.until ? "pause.pending_none" : "pause.pending_none_resume");
    el.innerHTML = `${ic("bell-off")}<div class="body"><b>${head}</b> ${tail}</div><button class="btn" data-act="resume-alerts">${ic("play", "s18")}${th("pause.resume")}</button>`;
  };
  const PAUSES = [["30", "pause.30m"], ["60", "pause.1h"], ["240", "pause.4h"], ["at", "pause.morning"], ["forever", "pause.forever"]];

  // ------------------------------------------------------------ render
  // Horizontal scrollers (filter chips, section tabs) fade at an edge that has more to scroll to.
  // Text cut short with "…" shows in full when the mouse rests on it. Set on the way in, so it follows the width of the column.
  const CLIPS = ".name, .name-2, .cell-sub, .t1, .t2, .ib-names, .more-head h2, .more-head small, .page-stats b, .mi-head b, .pl-item > span, .fp-dev span";
  document.addEventListener("mouseover", (e) => {
    const el = e.target.closest?.(CLIPS);
    if (!el || (el.title && !el.dataset.clip) || el.parentElement?.closest("[title]")) return;
    if (el.scrollWidth > el.clientWidth + 1) { el.title = el.textContent.trim(); el.dataset.clip = "1"; }
    else if (el.dataset.clip) { el.removeAttribute("title"); delete el.dataset.clip; }
  });
  const fadeEdge = (el) => { el.classList.toggle("fade-l", el.scrollLeft > 1); el.classList.toggle("fade-r", el.scrollLeft + el.clientWidth < el.scrollWidth - 1); };
  // A newly drawn scroller starts at its left end: bring the picked tab or chip into sight first.
  const showPicked = (el) => {
    if (el._shown) return;
    el._shown = true;
    const on = el.scrollWidth > el.clientWidth + 1 && el.querySelector('[aria-selected="true"], [aria-pressed="true"]');
    if (!on) return;
    const box = el.getBoundingClientRect(), r = on.getBoundingClientRect(), pad = 40;
    if (r.right > box.right - pad) el.scrollLeft += r.right - box.right + pad;
    else if (r.left < box.left + pad) el.scrollLeft -= box.left + pad - r.left;
  };
  const fadeEdges = () => document.querySelectorAll(".chips, .sub-tabs").forEach((el) => { showPicked(el); fadeEdge(el); });
  document.addEventListener("scroll", (e) => { if (e.target instanceof Element && e.target.matches(".chips, .sub-tabs")) fadeEdge(e.target); }, true);
  window.addEventListener("resize", () => requestAnimationFrame(() => { fadeEdges(); fitTabs(); }));
  // Settings: the side list marks the section at the top of the screen.
  const markSetNav = () => {
    if (state.view !== "settings") return;
    // A search or the Changed filter hides the sections with nothing to show, and their chips with them.
    const all = [...document.querySelectorAll("#view .set-nav [data-jump]")], chips = all.filter((c) => !c.hidden);
    if (!chips.length) return;
    const top = $(".toolbar").offsetHeight + 24;
    let cur = chips[0];
    for (const c of chips) { const el = document.getElementById(c.dataset.jump); if (el && el.getBoundingClientRect().top <= top) cur = c; }
    all.forEach((c) => c.setAttribute("aria-current", String(c === cur)));
  };
  window.addEventListener("scroll", () => requestAnimationFrame(markSetNav), { passive: true });
  document.addEventListener("click", (e) => { const j = e.target.closest?.("[data-jump]"); const to = j && document.getElementById(j.dataset.jump); if (to && setPhone() && state.view === "settings" && $("#view").classList.contains("set-idx")) { openSetSec(Number(j.dataset.jump.slice(4))); return; } if (to) window.scrollTo({ top: to.getBoundingClientRect().top + window.scrollY - $(".toolbar").offsetHeight - 8, behavior: glide() }); });

  // A refresh redraws the view. Remember which control had keyboard focus so it can be focused again,
  // instead of focus dropping to the top of the page every minute.
  const FOCUS_ATTRS = ["data-open", "data-act", "data-ieee", "data-view", "data-sub", "data-chip", "data-sort", "data-kind", "data-tab", "data-carry", "data-bt", "data-net", "data-type", "data-delta", "data-jump", "data-bulk", "data-n", "data-mode", "data-inc", "data-ep", "data-cluster", "data-attribute", "data-term", "data-key"];
  const focusKey = (el) => {
    if (!el || el === document.body || el === document.documentElement) return null;
    if (el.id) return `#${CSS.escape(el.id)}`;
    const own = (x) => FOCUS_ATTRS.filter((a) => x.hasAttribute(a)).map((a) => `[${a}="${CSS.escape(x.getAttribute(a))}"]`).join("");
    if (own(el)) return el.tagName.toLowerCase() + own(el);
    const host = el.parentElement?.closest(FOCUS_ATTRS.map((a) => `[${a}]`).join(","));
    return host ? `${host.tagName.toLowerCase()}${own(host)} ${el.tagName.toLowerCase()}` : null;
  };
  // A text field outside the device panel that has the focus: a background redraw would wipe what is typed.
  const typingInView = () => {
    const a = document.activeElement;
    return !!a && $("#view").contains(a) && !a.closest("#pane") && a.id !== "q" && (a.tagName === "TEXTAREA" || a.tagName === "SELECT" || (a.tagName === "INPUT" && !["checkbox", "radio", "button"].includes(a.type)));
  };
  const render = (background = false) => {
    wallMode();
    if (!state.data) return;
    document.body.dataset.scan = canScan() ? "on" : "off";
    const fk = focusKey(document.activeElement);
    const keepView = background && state.view !== "devices" && typingInView();
    const issues = ownIssues(state.data.issues || []);
    // Without Zigbee2MQTT its sections are gone: send an old link or saved tab elsewhere.
    if (isZha()) {
      if (state.view === "updates" && subGone("updates")) state.view = "health";
      if (subGone(state.sub.network)) state.sub.network = "map";
    }
    // The badge is the "Needs attention" count Health opens on, so the two always match.
    const warn = healthRows(issues).filter((g) => g[0].severity === "warning").length;
    const badge = $("#issueBadge"); badge.textContent = warn; badge.classList.toggle("warn", warn > 0);
    const otaCount = otaBadgeCount();
    // Upkeep's count covers what needs buying or doing there, firmware updates included.
    const upkeep = upkeepCount() + (subGone("updates") ? 0 : otaCount);
    $("#upkeepBadge").textContent = upkeep; $("#upkeepBadge").hidden = !upkeep;
    renderPause(); renderDemo(); syncMode();
    syncTabs();
    if (state.view !== "devices" && !(usePage() && state.open)) $("#page").classList.remove("wide");
    $("#view").classList.toggle("set-grid", state.view === "settings");
    // A view whose scripts are loaded on demand (lazy.js) draws once they are here.
    const waitPart = viewPart();
    if (keepView) { /* the next redraw catches up */ }
    else if (waitPart) partWait(waitPart);
    else if (state.view === "devices") { if (!(usePane() && state.editing && $("#pane")?.contains(document.activeElement))) renderDevices(false, background); }
    else if (state.view === "health") renderHealth(background);
    else if (state.view === "activity") renderActivity();
    else if (state.view === "network") renderNetwork();
    else if (state.view === "upkeep") renderUpkeep();
    else if (state.view === "updates") renderUpdates();
    else if (state.view === "wall") renderWall();
    if (partReady("network") && !onMap() && MAP.rendered) { Object.values(MAP.sims).forEach((x) => x.stop()); MAP.sims = {}; MAP.rendered = null; }
    if (state.view === "settings" && !waitPart && !state.settingsShown) { state.settingsShown = true; renderSettings(); }
    if (state.view !== "settings") state.settingsShown = false;
    fadeEdges();
    if (state.open && !(usePane() && state.view === "devices")) renderMore();
    if ($("#pairDlg").open) renderPair();
    if ($("#replaceDlg").open && state.replace?.step === 1) renderReplace();
    if ($("#bulkDlg").open && !state.bulk?.busy) renderBulk();
    if ($("#setupDlg").open) refreshSetup();
    // The view's own control first: a button there can share its key with one in the toolbar.
    if (fk && (document.activeElement === document.body || !document.activeElement)) ($("#view").querySelector(fk) || document.querySelector(fk))?.focus({ preventScroll: true });
  };
  // go("upkeep"), go("network/broker") or an old name such as go("map").
  const go = (to) => {
    const v = parseView(to);
    if (!v) return;
    flushNote();
    state.view = v.view;
    if (v.sub) { state.sub[v.view] = v.sub; store.set(`z2mt.sub.${v.view}`, v.sub); }
    // Simple mode: the tab itself opens on a page it keeps. A link that names a hidden page still opens it.
    else if (SUBS[v.view]) calmSub(v.view);
    state.settingsShown = false; state.setSec = null;
    if (!state.open) syncHash(true);
    render(); window.scrollTo(0, 0);
  };
  const goSub = (view, sub) => { state.view = view; state.sub[view] = sub; store.set(`z2mt.sub.${view}`, sub); if (!state.open) syncHash(true); render(); };

  // ------------------------------------------------------------ phone "More" sheet
  // Four tabs. Updates is a section of Upkeep, Activity opens from Health, Settings from the gear.
  const TAB_OF = { updates: "upkeep", activity: "health", settings: null, wall: null };
  const tabOf = (view) => (view in TAB_OF ? TAB_OF[view] : view);
  const syncTabs = () => {
    const page = Boolean(state.open && usePage());
    const owner = page ? "devices" : tabOf(state.view);
    document.querySelectorAll(".toolbar .tab[data-view]").forEach((x) => { const on = x.dataset.view === owner; x.setAttribute("aria-selected", String(on)); x.tabIndex = on || (!owner && x.dataset.view === "health") ? 0 : -1; });
    $("#settingsBtn").setAttribute("aria-pressed", String(state.view === "settings" && !page));
    $("#view").setAttribute("aria-labelledby", owner ? `tab-${owner}` : "settingsBtn");
    syncTitle();
  };
  // The browser tab and a screen reader's page name follow what is shown: the open device, or the tab and its section.
  const syncTitle = () => {
    const v = state.view === "updates" ? "upkeep" : state.view, sub = state.view === "updates" ? "updates" : state.sub[v];
    const dev = state.open && state.byIeee?.get(state.open);
    const where = dev ? nameOf(dev) || dev.ieee : SUBS[v] && subsOf(v).includes(sub) ? `${t(`tabs.${v}`)}: ${t(sub === "updates" ? "tabs.updates" : `sub.${sub}`)}` : t(`tabs.${v}`);
    const title = t("a11y.title", { page: where, app: t("app.title") });
    if (document.title !== title) document.title = title;
  };

