// Shepherd sidebar script, part 3 of 12 (health): the Health view.
// Plain scripts with no build step: they share one global scope and index.html loads them in order.
"use strict";
  // Issue keys the user had already seen the last time they looked at Health, so new ones can lead.
  // A key counts as seen once Health has shown it for a minute; the list is kept per browser.
  const SEEN_KEY = "z2mt.seenIssues";
  const firstLook = store.get(SEEN_KEY) == null;
  const seenIssues = (() => { try { return new Set(JSON.parse(store.get(SEEN_KEY) || "[]")); } catch (e) { return new Set(); } })();
  let seenTimer = null;
  const markSeen = (keys) => {
    clearTimeout(seenTimer);
    seenTimer = setTimeout(() => { keys.forEach((k) => seenIssues.add(k)); const live = new Set((state.data?.issues || []).map((i) => i.key)); store.set(SEEN_KEY, JSON.stringify([...seenIssues].filter((k) => live.has(k)))); }, 60000);
  };
  // "Since you last looked": this browser notes when the page was last open. The time is written when
  // the page is hidden or closed, never on load. Back after 6 hours or more, the server counts what
  // changed since then (since.py). The start is kept until Dismiss, so a reload shows the same banner.
  const LOOKED_KEY = "z2mt.lastLooked", SINCE_KEY = "z2mt.sinceFrom", SINCE_GAP = 6 * 3600000;
  const SINCE = { res: null, busy: false };
  const sinceDrop = () => { SINCE.res = null; store.set(SINCE_KEY, ""); };
  const noteLooked = () => store.set(LOOKED_KEY, String(Date.now()));
  const sinceCheck = async () => {
    const now = Date.now(), stamp = (k) => { const v = Number(store.get(k)); return Number.isFinite(v) && v > 0 && v <= now ? v : 0; };
    let from = stamp(SINCE_KEY);
    const looked = stamp(LOOKED_KEY);
    if (!from && looked && now - looked >= SINCE_GAP) { from = looked; store.set(SINCE_KEY, String(from)); }
    if (!from || SINCE.busy) return;
    SINCE.busy = true;
    try {
      const res = await api(`api/since?ts=${Math.floor(from / 1000)}`);
      // Nothing changed: say nothing, and start counting from the next visit.
      if (res && res.total > 0) SINCE.res = res; else sinceDrop();
    } catch (e) { /* no banner this time; the start is kept for the next try */ }
    SINCE.busy = false;
    if (state.view === "health") render(true);
  };
  window.addEventListener("pagehide", noteLooked);
  document.addEventListener("visibilitychange", () => { if (document.hidden) noteLooked(); else sinceCheck(); });
  // "Friday 18:40" within the last week, "Fri 11 Dec, 18:40" before that.
  const sinceWhen = (iso) => { const d = new Date(iso); return intl((l) => d.toLocaleString(l, Date.now() - d.getTime() < 6 * 86400000 ? { weekday: "long", hour: "2-digit", minute: "2-digit" } : { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })); };
  // The sentence is built from one fragment per count; a count of zero is left out.
  const sinceParts = (r) => {
    const c = r.counts || {}, names = Array.isArray(r.firmware_names) ? r.firmware_names : [];
    const part = (key) => (c[key] > 0 ? t(`since.${key}`, { n: c[key] }) : null);
    return [part("new_problems"), part("fixed"), c.firmware === 1 && names[0] ? t("since.firmware_name", { name: names[0] }) : part("firmware"),
      part("batteries"), part("added"), part("removed"), part("renamed")].filter(Boolean);
  };
  const sinceBanner = () => {
    const r = SINCE.res, parts = r ? sinceParts(r) : [];
    if (!parts.length) return "";
    const list = intl((l) => new Intl.ListFormat(l, { type: "unit", style: "short" }).format(parts));
    return `<div class="alerts since-banner"><div class="alert" style="--a:var(--info)" role="status">${ic("history")}<div class="body"><b>${th("since.title", { when: esc(sinceWhen(r.since)) })}</b><br>${esc(t("since.sentence", { parts: list }))}</div>
      <div class="alert-acts"><button class="btn" data-act="since-show">${th("since.show")}</button><button class="btn" data-act="since-dismiss">${th("since.dismiss")}</button></div></div></div>`;
  };
  // Events in the last week, newest first, with runs of the same thing folded into one line
  // ("Main network went offline 6 times"): a network that flaps shouldn't fill the list.
  const WEEK = 7 * 86400000;
  const recentEvents = (limit = 6) => {
    const since = Date.now() - WEEK;
    const evs = [...(state.data.events || [])].reverse().filter((e) => Date.parse(e.time) >= since);
    const family = (e) => `${e.ieee}|${String(netKind(e)).replace(/^(offline|online)$/, "up-down")}`;
    const out = [];
    for (const e of evs) {
      const last = out[out.length - 1];
      if (last && family(last.first) === family(e) && family(e).endsWith("up-down")) { last.items.push(e); continue; }
      if (out.length >= limit) break;
      out.push({ first: e, items: [e] });
    }
    return out;
  };
  const weekLines = () => {
    const d = state.data, since = Date.now() - WEEK;
    const evs = (d.events || []).filter((e) => Date.parse(e.time) >= since);
    const count = (...kinds) => evs.filter((e) => kinds.includes(e.kind)).length;
    const lines = [];
    for (const bt of d.instances) {
      const outs = ((d.bridges || {})[bt]?.outages || []).filter((o) => Date.parse(o.start) >= since);
      if (!outs.length) continue;
      const mins = Math.round(outs.reduce((n, o) => n + ((o.end ? Date.parse(o.end) : Date.now()) - Date.parse(o.start)), 0) / 60000);
      lines.push(["lan-disconnect", t("week.net_down", { name: netLabel(bt), n: outs.length, minutes: mins })]);
    }
    const joined = count("added", "joined"), left = count("left", "removed"), renamed = count("renamed");
    if (joined) lines.push(["plus", t("week.joined", { n: joined })]);
    if (left) lines.push(["minus", t("week.left", { n: left })]);
    if (renamed) lines.push(["pencil", t("week.renamed", { n: renamed })]);
    const buy = (d.battery_shopping || []).filter((g) => g.type !== "Unknown type");
    if (buy.length) lines.push(["battery-alert-variant-outline", t("week.batteries", { what: listOf(buy.map((g) => `${g.count} × ${g.type}`)) })]);
    return lines;
  };
  const recentCard = () => {
    const rows = recentEvents();
    const line = (r) => {
      const e = r.first, d = state.byIeee.get(e.ieee);
      const who = e.ieee === "network" ? t("net.network", { name: netLabel(e.instance) }) : e.name && !IEEE_RE.test(e.name) ? e.name : nameOf(d) || e.ieee;
      const [icon] = EVENT_ICON(e.kind);
      const downs = r.items.filter((x) => /offline$/.test(x.kind)).length;
      const text = r.items.length > 1 && downs > 1
        ? `<span>${th("week.flapped", { name: esc(who), n: downs })}<small>${th("week.between", { from: esc(fmtTime(r.items[r.items.length - 1].time)), to: esc(fmtTime(e.time)) })}</small></span>`
        : `<span><b>${esc(who)}</b> ${esc(eventKind(netKind(e)))}${e.detail ? `<small>${esc(eventDetail(e))}</small>` : ""}</span>`;
      const tag = d ? "button" : "div";
      return `<li><${tag} class="ledger-row${d ? " open-btn" : ""}" ${d ? `type="button" data-open="${esc(e.ieee)}"` : ""}>${ic(icon, "s20")}${text}<time datetime="${esc(e.time)}">${esc(relDay(e.time))}</time></${tag}></li>`;
    };
    return `<section class="card side-card" aria-labelledby="recentH"><div class="side-h"><h2 id="recentH">${th("week.recent")}</h2><button class="btn" data-view="activity">${th("week.all_activity")}</button></div>
      ${rows.length ? `<ul class="ledger">${rows.map(line).join("")}</ul>` : `<p class="side-empty">${th("week.recent_none")}</p>`}</section>`;
  };
  const relDay = (iso) => { const d = new Date(iso), now = new Date(); const days = Math.round((new Date(now.toDateString()) - new Date(d.toDateString())) / 86400000); return days === 0 ? fmtTime(iso) : days === 1 ? t("week.yesterday") : fmtDate(iso, false); };

  // Other homes: the small summary another Shepherd shares (other_homes.py). Asked for apart from the page
  // data, so it never lands in the copy the browser keeps (offline.js). With no home added there is no card.
  const HOMES = { data: null, err: null, at: 0, busy: false };
  const HOME_ROWS = 5;
  const homesLoad = async () => {
    if (HOMES.busy || state.data?.demo) return;
    HOMES.busy = true;
    try { HOMES.data = await api("api/other_homes"); } catch (err) { HOMES.err = err.message; }
    HOMES.busy = false; HOMES.at = Date.now();
  };
  const homeWhen = (at, inline = true) => relTime(new Date(at * 1000).toISOString(), inline);
  // One line on how it went: the error in words with the age of the numbers below, or when it last answered.
  const homeStatus = (h) => {
    const old = h.stale ? ` ${th("homes.numbers_from", { when: esc(homeWhen(h.ok_at)) })}` : "";
    if (h.error) return `<span class="ob-bad">${hasT(`homes.err.${h.error}`) ? th(`homes.err.${h.error}`) : th("homes.err.status")}</span>${old}`;
    return h.ok_at ? th("homes.answered", { when: esc(homeWhen(h.ok_at)) }) + old : th("homes.not_checked");
  };
  const homeCard = (h) => {
    const s = h.summary, open = h.open_url ? `<a class="btn" href="${esc(h.open_url)}" target="_blank" rel="noopener noreferrer" aria-label="${esc(t("homes.open_label", { name: h.name }))}">${th("common.open")}${ic("open-in-new", "s18")}</a>` : "";
    const label = (p) => tx(`issue.label.${p.check}`, null, t("homes.other_problem"));
    const more = s ? s.problems_total - Math.min(HOME_ROWS, s.problems.length) : 0;
    const body = !s ? "" : `<p class="oh-n">${[th("homes.devices", { n: s.devices }), th("homes.offline", { n: s.offline }), th("homes.battery_low", { n: s.battery_low })].join(" · ")}</p>
      ${s.problems_total ? `<ul class="oh-list">${s.problems.slice(0, HOME_ROWS).map((p) => `<li><b>${esc(p.device || t("homes.no_device"))}</b> ${esc(label(p))}</li>`).join("")}${more > 0 ? `<li class="muted">${th("health.n_more", { n: more })}</li>` : ""}</ul>` : `<p class="oh-n">${th("homes.no_problems")}</p>`}`;
    return `<div class="ohome${h.stale ? " old" : ""}"><div class="oh-h">${ic("home-outline")}<div class="text"><div class="t1">${esc(h.name)}${h.stale ? ` <span class="pill warn">${th("homes.old")}</span>` : ""}</div><div class="t2">${homeStatus(h)}</div></div>${open}</div>${body}</div>`;
  };
  const homesCard = () => {
    const list = state.data?.demo ? [] : HOMES.data?.homes || [];
    if (!state.data?.demo && !HOMES.busy && Date.now() - HOMES.at > (list.length ? 60000 : 600000))
      queueMicrotask(() => homesLoad().then(() => { if (state.view === "health" && HOMES.data?.homes.length) render(true); }));
    return list.length ? `<section class="card side-card" aria-labelledby="homesH"><div class="side-h"><h2 id="homesH">${th("homes.title")}</h2></div>${list.map(homeCard).join("")}</section>` : "";
  };

  const scanLine = (topics, nm) => topics.map((bt) => { const x = nm[bt] || {}; return `${netLabel(bt)}: ${x.running_since ? t("common.scanning_lower") : x.scanned_at ? relTime(x.scanned_at) : t("time.never_inline")}`; }).join(" · ");
  const IB_LIMIT = 25;
  // Health's list is grouped by cause (do_first.py names each kind's group). A group with a warning in it
  // starts open, the others closed; what the user opens or closes is kept per browser.
  const HG_KEY = "z2mt.healthGroups";
  const HG_GROUPS = [["offline", "wifi-off"], ["signal", "signal"], ["batteries", "battery-alert-variant-outline"], ["readings", "thermometer"], ["updates", "chip"], ["settings", "tune"], ["tidy", "pencil"], ["other", "alert"]];
  const hgSaved = () => { try { const v = JSON.parse(store.get(HG_KEY) || "{}"); return v && typeof v === "object" ? v : {}; } catch (e) { return {}; } };
  const hgToggle = (key, open) => { const v = hgSaved(); v[key] = !open; store.set(HG_KEY, JSON.stringify(v)); };
  // "Do these first": up to three actions that clear the most problems (state.data.do_first, see do_first.py).
  // Each has a button to the place where the fix is made; the problems themselves stay in their groups below.
  const doFirstBtn = (a) => {
    const g = a.target || {}, net = g.net ? ` data-net="${esc(g.net)}"` : "";
    const label = { "network/map": "health.show_map", "network/coordinator": "sub.coordinator", "upkeep/batteries": "dofirst.battery_list", "upkeep/updates": "tabs.updates" }[g.view];
    if (g.view && label) return `<button class="btn outlined" data-view="${esc(g.view)}"${net}>${th(label)}</button>`;
    return g.ieee && state.byIeee.get(g.ieee) ? `<button class="btn outlined open-btn" data-open="${esc(g.ieee)}">${th("common.open")}</button>` : "";
  };
  const doFirstCard = () => {
    const df = state.data.do_first, list = Array.isArray(df?.actions) ? df.actions : [];
    if (!list.length) return "";
    const vars = (a) => { const p = { ...(a.params || {}) }; p.names = (p.names || []).length ? (p.more ? t("changes.names_more", { names: p.names.join(", "), n: p.more }) : listOf(p.names)) : ""; if (a.kind === "network" && a.target?.net) p.network = netLabel(a.target.net); return p; };
    const why = (a, p) => [tx(`dofirst.${a.kind}.${a.kind === "network" && !p.n ? "why_none" : "why"}`, p, a.why), a.kind === "batteries" && p.type && p.stock != null ? t("dofirst.stock", { n: p.stock }) : ""].filter(Boolean).join(" ");
    const step = (a, n) => { const p = vars(a); return `<li class="row"><span class="df-step" aria-hidden="true">${n + 1}</span>
      <div class="text"><div class="t1">${esc(tx(`dofirst.${a.kind}.${a.kind === "batteries" && !p.type ? "title_any" : "title"}`, p, a.title))}</div><div class="t2">${esc(why(a, p))}</div></div>
      <div class="acts"><span class="pill warn">${th("dofirst.fixes", { n: a.fixes })}</span>${doFirstBtn(a)}</div></li>`; };
    return `<section class="card do-first" aria-labelledby="doFirstH"><div class="side-h"><span class="state-ic warn">${ic("checkbox-marked-outline")}</span><h2 id="doFirstH">${th("dofirst.title")}<small>${th("dofirst.count", { n: list.length, cleared: df.cleared, total: df.total })}</small></h2></div>
      <ol class="df-list">${list.map(step).join("")}</ol></section>`;
  };
  // Health as last drawn, for rowsPatch (devices.js): { key, parts, rows, grid }. The rows are the children
  // of the problems card in order: a group's header, its problem rows, its "show all" line. grid is the
  // element they were drawn into, so a page drawn again by anything else is never patched.
  let healthDrawn = null;
  // A newer Zigbee2MQTT is waiting: what it changes for the devices here (z2m_update.py). Gone once it is
  // installed, or hidden until the next version. The lines are Zigbee2MQTT's own release notes, in English.
  const ZU_ROWS = 6, ZU_KIND = { new: "new", support: "new", fix: "fix", detect: "fix" };
  const zuSum = (u) => {
    const n = new Set((u.models || []).flatMap((m) => m.devices.map((d) => d.ieee))).size, a = (u.adapter || []).length > 0;
    return n ? t(a ? "zupd.devices_adapter" : "zupd.devices", { n }) : t(a ? "zupd.adapter_only" : "zupd.nothing");
  };
  const updateCards = () => {
    const list = Array.isArray(state.data.z2m_updates) ? state.data.z2m_updates : [];
    if (!list.length) return "";
    const line = (x) => `<div class="ib-what">${ZU_KIND[x.kind] ? `<span class="ib-title">${th(`zupd.${ZU_KIND[x.kind]}`)}</span> · ` : ""}<span translate="no">${esc(x.text).replace(/`([^`]+)`/g, "<code>$1</code>")}</span>${x.url ? ` <a class="zu-src" href="${esc(x.url)}" target="_blank" rel="noopener">${th("zupd.source")}</a>` : ""}</div>`;
    const row = (tone, icon, name, lines, sub) => `<div class="inbox-row tone-${tone}"><span class="disc">${ic(icon)}</span><div class="ib-text"><div class="ib-name"><span>${name}</span></div>${lines}${sub ? `<div class="ib-meta"><span>${sub}</span></div>` : ""}</div></div>`;
    const z2mNets = state.data.instances.filter((bt) => stackOfNet(bt) === "z2m").length;
    return `<div class="zupd">${list.map((u) => {
      const id = `zupd:${u.version}:${u.latest}:${u.networks.join()}`, open = !state.openGroups.has(id), all = state.openGroups.has(`${id}:all`);
      const rows = [...(u.notes.length ? [row("warn", "alert", th("znews.notes"), u.notes.map(line).join(""))] : []),
        ...(u.own_code.length ? [row("warn", "webhook", th("zupd.own_code"), `<div class="ib-what">${th("znews.own_code", { names: esc(listOf(u.own_code)) })}</div>`)] : []),
        ...u.models.map((m) => {
          const names = m.devices.map((d) => d.name), d = state.byIeee.get(m.devices[0].ieee);
          return row(m.lines.every((x) => ZU_KIND[x.kind] === "fix") ? "ok" : "info", d ? kindIcon(d) : "zigbee", esc(names.length > 4 ? t("znews.and_more", { names: names.slice(0, 3).join(", "), n: names.length - 3 }) : listOf(names)), m.lines.map(line).join(""), esc(`${m.vendor} ${m.model}`.trim()));
        }),
        ...(u.adapter.length ? [row("ok", "router-wireless", th("znews.adapter"), u.adapter.map(line).join(""))] : [])];
      const shown = all ? rows : rows.slice(0, ZU_ROWS), last = u.newer[0];
      return `<section class="card zu" aria-label="${esc(t("zupd.title", { version: u.latest }))}"><div class="zu-h"><span class="disc">${ic("update")}</span>
          <div class="text"><h2>${th("zupd.title", { version: esc(u.latest) })}</h2><p>${th("zupd.running", { version: esc(u.version) })} ${esc(zuSum(u))}${z2mNets > 1 ? ` · ${esc(listOf(u.networks.map(netLabel)))}` : ""}</p></div>
          <button class="icon-btn" data-act="toggle-group" data-ieee="${esc(id)}" aria-expanded="${open}" aria-label="${esc(t("zupd.fold"))}">${ic(open ? "chevron-up" : "chevron-down")}</button></div>
        ${open ? `${shown.join("")}${shown.length < rows.length ? `<div class="ib-rest"><button class="btn outlined" data-act="toggle-group" data-ieee="${esc(id)}:all">${th("health.show_all", { n: rows.length })}</button></div>` : ""}
        ${u.other ? `<p class="zu-foot">${th("znews.other", { n: u.other })}${u.older ? ` ${th("znews.older")}` : ""}</p>` : ""}
        <div class="card-actions"><button class="btn" data-act="zupd-hide" data-version="${esc(u.latest)}">${th("zupd.hide")}</button>${last ? `<a class="btn" href="${esc(last.url)}" target="_blank" rel="noopener">${th("zupd.all_notes")}</a>` : ""}</div>` : ""}</section>`;
    }).join("")}</div>`;
  };
  const HEALTH_PARTS = { since: "#view > .since-banner", status: "#view > .status-card", inc: "#view > .inc-banner", zupd: "#view > .zupd", dofirst: "#view .health-main > .do-first", week: "#weekH", recent: "#recentH", elsewhere: "#elseH" };
  const healthPartEl = (n) => { const el = document.querySelector(HEALTH_PARTS[n]); return el && el.matches("h2") ? el.closest("section") : el; };
  // Replace only the problem rows and small parts that changed. false: draw in full.
  const patchHealth = (now) => {
    const grid = document.querySelector("#view > .health-grid");
    if (!healthDrawn || !grid || healthDrawn.grid !== grid) return false;
    const done = patchList(healthDrawn, now, { box: grid.querySelector(".health-main > .inbox"), partEl: healthPartEl,
      rowKey: (el) => el.dataset.row || el.dataset.group || el.className,
      // A row with its menu open waits for a later refresh, so the menu is never closed or moved.
      skip: (el) => !!el.querySelector("details.ib-more[open]") });
    if (!done) return false;
    healthDrawn = { ...done.drawn, grid };
    return true;
  };
  // patch: a background refresh. When the groups, their order and the problems in them are the ones on
  // screen, only the rows and parts whose markup changed are replaced; anything else is drawn in full.
  const renderHealth = (patch = false) => {
    const issues = state.data.issues || [];
    const o = state.data.options || {};
    const nm = state.data.networkmap || {};
    const running = Object.values(nm).some((x) => x.running_since);
    const scans = scanLine(state.data.instances, nm);
    const multi = state.data.instances.length > 1;
    // A device's other problems, folded under "+N more" until opened; each keeps its own actions.
    const alsoList = (owner, rest, said = new Set()) => {
      if (!rest.length) return "";
      const open = state.openGroups.has(`also:${owner}`);
      return `<button class="more-chip" data-act="toggle-group" data-ieee="also:${esc(owner)}" aria-expanded="${open}">${th("health.n_more", { n: rest.length })}</button>
        ${open ? `<div class="also-list">${rest.map((x) => `<div class="also"><span class="also-t"><b>${esc(issueTitle(x))}</b>${said.has(x.kind) ? "" : ` · ${esc(issueDetail(x))}`}</span><span class="acts">${issueActions(x)}</span></div>`).join("")}</div>` : ""}`;
    };
    // Only causes the data shows: a battery last seen nearly flat, or the router the device last talked through.
    const nearlyFlat = (d) => isBattery(d) && typeof d.battery === "number" && d.battery <= 10;
    const offlineCause = (d) => {
      if (nearlyFlat(d)) return t("health.cause_battery", { n: Math.round(d.battery) });
      const p = d.routing?.parent?.ieee && state.byIeee.get(d.routing.parent.ieee);
      if (!p) return null;
      return p.type === "Coordinator" ? t("health.cause_coordinator") : nameOf(p) ? t("health.cause_router", { name: nameOf(p) }) : null;
    };
    const offlineActs = (d) => {
      const panel = d.status !== "removed" && state.data.panels?.[d.instance];
      return [canReplace(d) ? `<button class="btn" data-act="replace" data-ieee="${esc(d.ieee)}">${th("replace.button")}</button>` : "", panel ? `<a class="btn" href="${esc(panel)}" target="_top">${th("health.open_z2m")}</a>` : ""].filter(Boolean);
    };
    // An offline device's row leads with the steps to try, when it has them, then replacing it.
    const offlineFirst = (list, own) => { const at = list.findIndex((h) => h.includes('data-act="guide-open"')); return at < 0 ? [...own, ...list] : [list[at], ...own, ...list.filter((_, n) => n !== at)]; };
    // One main action on the row, the rest in its menu.
    // Giving a problem to someone is never the main one: a row with nothing else to do has just the menu.
    const actions = (list, label, owner = []) => {
      const [main, ...rest] = list.filter(Boolean), more = [...rest, ...owner];
      if (!main && !more.length) return "";
      return `<div class="ib-acts">${(main || "").replace('class="btn', 'class="btn outlined')}${more.length ? `<details class="ib-more"><summary class="icon-btn" aria-label="${esc(t("health.more_actions", { name: label }))}">${ic("dots-vertical")}</summary><div class="ib-menu" role="menu">${more.join("")}</div></details>` : ""}</div>`;
    };
    // Who is dealing with it: a name the user gave the problem (assignments.py). The pill turns to the
    // warn style from the reminder day on. Giving a problem to someone never hides it.
    const owned = state.data.assignments?.by_key || {};
    const weekday = (v) => { const d = new Date(/^\d{4}-\d\d-\d\d$/.test(v) ? `${v}T12:00` : v); return isNaN(d) ? "" : fmtr("wd", (l) => new Intl.DateTimeFormat(l, { weekday: "long" })).format(d); };
    const ownerLine = (i) => {
      const a = owned[i.key];
      if (!a) return "";
      if (a.due) return `<div class="ib-owner"><span class="pill warn">${ic("account", "s18")}<span>${th("assign.due", { who: esc(a.who), day: esc(weekday(a.since)) })}</span></span></div>`;
      return `<div class="ib-owner"><span class="pill">${ic("account", "s18")}<span>${th("assign.on_it", { who: esc(a.who) })}</span></span>${a.remind ? `<span>${th("assign.reminder_on", { day: esc(weekday(a.remind)) })}</span>` : ""}</div>`;
    };
    const ownerActs = (i) => (owned[i.key]
      ? [`<button class="btn" data-act="assign" data-key="${esc(i.key)}">${th("assign.change")}</button>`, `<button class="btn" data-act="assign-done" data-key="${esc(i.key)}">${th("assign.done")}</button>`]
      : [`<button class="btn" data-act="assign" data-key="${esc(i.key)}">${th("assign.give")}</button>`]);
    const toneOf = (i, d) => (i.severity !== "warning" ? "info" : severe(i, d) || i.kind === "battery_low" ? "bad" : "warn");
    const row = ({ key, tone, icon, name, open, sub, title, detail, why, used = "", also = "", extra = "", acts, owner, label, own = "" }) => `<div class="inbox-row tone-${tone}" data-row="${esc(key)}">
        <span class="disc">${ic(icon)}</span>
        <div class="ib-text">
          <div class="ib-name">${open ? `<button type="button" class="ib-link open-btn" data-open="${esc(open)}">${name}</button>` : `<span>${name}</span>`}</div>
          <div class="ib-what"><span class="ib-title">${title}</span>${detail ? ` · ${detail}` : ""}</div>
          ${why ? `<div class="ib-why">${why}</div>` : ""}${sub || used || also ? `<div class="ib-meta">${sub ? `<span>${sub}</span>` : ""}${used}${also}</div>` : ""}${own}${extra}
        </div>${actions(acts, label, owner)}</div>`;
    // Ghost router: the devices that list it as a neighbour open under the row; pairing it again needs Zigbee2MQTT, or ZHA with changes allowed.
    const ghostActs = (i) => {
      const open = state.openGroups.has(i.key);
      return [`<button class="btn" data-act="toggle-group" data-ieee="${esc(i.key)}" aria-expanded="${open}">${open ? th("health.hide_devices") : th("health.ghost_which")}</button>`,
        viaHa(i) && !(i.instance === "zha" && zhaAllowed()) ? "" : `<button class="btn" data-act="ghost-pair" data-net="${esc(i.instance)}">${th("health.ghost_pair")}</button>`,
        `<button class="btn" data-act="ghost-snooze" data-key="${esc(i.key)}">${th("health.snooze")}</button>`,
        `<button class="btn" data-act="ghost-ignore" data-key="${esc(i.key)}" data-ieee="${esc(i.ghost)}">${th("common.ignore")}</button>`];
    };
    const ghostList = (i) => {
      if (!state.openGroups.has(i.key)) return "";
      const one = (ieee) => {
        const k = state.byIeee.get(ieee);
        return k ? `<button type="button" class="row click open-btn" data-open="${esc(ieee)}"><span class="state-ic">${ic(kindIcon(k), "s20")}</span><span class="text"><span class="t1">${esc(k.name)}</span><span class="t2">${esc(k.area || ieee)}</span></span></button>`
          : `<div class="row"><span class="state-ic off">${ic("zigbee", "s20")}</span><span class="text"><span class="t1">${esc(ieee)}</span></span></div>`;
      };
      const list = i.params?.seen_by || [], more = (i.params?.n || 0) - list.length;
      return `<div class="group-list">${list.map(one).join("")}${more > 0 ? `<div class="row"><span class="text"><span class="t2">${th("health.n_more", { n: more })}</span></span></div>` : ""}</div>`;
    };
    // A device gone for long (long_offline_days): ask what became of it, with a button for each answer.
    const goneAsk = (i, d) => {
      if (!i.long_days || !d) return "";
      const id = `data-ieee="${esc(i.ieee)}"`, z2m = stackOfNet(i.instance) === "z2m";
      return `<div class="ib-gone"><p>${th("gone.ask", { n: i.long_days })}</p><div class="acts">
        <button class="btn outlined" data-act="gone-store" ${id}>${ic("archive-outline", "s18")}${th("gone.store")}</button>
        ${canReplace(d) ? `<button class="btn outlined" data-act="replace" ${id}>${ic("swap-horizontal", "s18")}${th("replace.button")}</button>` : ""}
        ${z2m ? `<button class="btn outlined" data-act="gone-remove" ${id}>${ic("delete", "s18")}${th("gone.remove")}</button>` : ""}</div></div>`;
    };
    const item = (g) => {
      const [i, ...rest] = g;
      const d = state.byIeee.get(i.ieee);
      if (isNetIssue(i)) {
        const panel = state.data.panels?.[i.instance];
        const icon = { network_offline: "lan-disconnect", coordinator_backup: "download", pairing_open: "link-variant", last_seen_off: "information-outline" }[i.kind] || KIND_ICON[i.kind] || "refresh";
        const acts = i.kind === "pairing_open" ? [`<button class="btn danger" data-act="pair-stop" data-net="${esc(i.instance)}">${th("health.close_now")}</button>`]
          : i.kind === "last_seen_off" ? [`<button class="btn" data-act="last-seen-on" data-net="${esc(i.instance)}">${th("advice.turn_on")}</button>`, `<button class="btn" data-act="advice-dismiss" data-key="${esc(i.key)}">${th("advice.dismiss")}</button>`]
          : i.kind === "restart_required" ? [restartBtn(i.instance)]
          : i.kind === "upgrade_worse" || i.kind === "router_missing" || i.kind === "custom_code" || i.kind === "group_missed" ? [...(i.kind === "group_missed" ? [`<button class="btn" data-view="network/groups">${th("sub.groups")}</button>`] : []), `<button class="btn" data-act="advice-dismiss" data-key="${esc(i.key)}">${th("advice.dismiss")}</button>`]
          : i.kind === "broken_automation" ? [`<button class="btn" data-view="upkeep/maintenance">${th("autos.review")}</button>`]
          : i.kind.startsWith("adapter_") ? [`<button class="btn" data-view="network/coordinator">${th("sub.coordinator")}</button>`, `<button class="btn" data-act="ghost-snooze" data-key="${esc(i.key)}">${th("health.snooze")}</button>`, `<button class="btn" data-act="ghost-ignore" data-key="${esc(i.key)}" data-name="${esc(issueName(i))}">${th("common.ignore")}</button>`]
          : i.kind === "stale_retained" ? [`<button class="btn" data-view="network/broker">${th("ret.review")}</button>`]
          : i.kind === "coordinator_backup" ? [`<button class="btn" data-view="network/coordinator">${th("health.backup_how")}</button>`]
          : i.kind === "thread_split" || i.kind === "thread_mesh_pieces" || i.kind === "thread_single_border_router" ? [`<button class="btn" data-view="network/thread" data-net="matter">${th("sub.thread")}</button>`]
          : i.kind === "ghost_router" ? ghostActs(i)
          : i.kind === "group_member_offline" ? [`<button class="btn" data-view="network/groups">${th("sub.groups")}</button>`, `<button class="btn" data-act="ghost-snooze" data-key="${esc(i.key)}">${th("health.snooze")}</button>`, `<button class="btn" data-act="ghost-ignore" data-key="${esc(i.key)}" data-name="${esc(issueName(i))}">${th("common.ignore")}</button>`]
          : i.kind === "reliability_goal" ? [`<button class="btn" data-view="upkeep/review">${th("goals.title")}</button>`, `<button class="btn" data-act="ghost-snooze" data-key="${esc(i.key)}">${th("health.snooze")}</button>`, `<button class="btn" data-act="ghost-ignore" data-key="${esc(i.key)}" data-name="${esc(issueName(i))}">${th("common.ignore")}</button>`]
          : i.kind === "channel_overlap" ? [`<a class="btn" href="${CHANNEL_GUIDE}" target="_blank" rel="noopener">${th("issue.channel_overlap.how")}</a>`, `<button class="btn" data-act="advice-snooze" data-key="${esc(i.key)}">${th("health.snooze")}</button>`, `<button class="btn" data-view="network/radio" data-net="${esc(i.instance)}">${th("radio.title")}</button>`] : [];
        // A daily dip names its likely cause, and a button lists the devices that dip.
        let why = "", extra = "";
        if (i.kind === "signal_dip") {
          const [top, ...others] = dipCauses(i), devs = i.dip_devices || [], open = state.openGroups.has(i.key);
          why = [top ? `<span class="cause">${esc(top)}</span>` : "", ...others.map((x) => `<span>${esc(x)}</span>`)].join("");
          if (devs.length) acts.unshift(`<button class="btn" data-act="toggle-group" data-ieee="${esc(i.key)}" aria-expanded="${open}">${open ? th("health.hide_devices") : th("dip.see_devices", { n: devs.length })}</button>`);
          const dev = (x) => { const k = state.byIeee.get(x.ieee); return `<button type="button" class="row click open-btn" data-open="${esc(x.ieee)}"><span class="state-ic">${ic(k ? kindIcon(k) : "zigbee", "s20")}</span><span class="text"><span class="t1">${esc(x.name)}</span><span class="t2">${esc([x.area, x.parent_name ? t("dip.via", { name: x.parent_name }) : null].filter(Boolean).join(" · ") || t("dip.no_router"))}</span></span></button>`; };
          if (open && devs.length) extra = `<div class="group-list">${devs.map(dev).join("")}</div>`;
        }
        if (panel) acts.push(`<a class="btn" href="${esc(panel)}" target="_top">${th("health.open_z2m")}</a>`);
        return row({ key: i.key, tone: toneOf(i), icon, name: esc(issueName(i)), title: esc(issueTitle(i)), detail: esc(issueDetail(i)), why, extra: i.kind === "ghost_router" ? ghostList(i) : extra, acts, owner: ownerActs(i), own: ownerLine(i), label: issueName(i) });
      }
      const kids = i.devices?.length || i.power_devices?.length || i.silent_devices?.length ? issues.filter((x) => x.behind === i.ieee && nestedIssue(x, keys)) : [];
      if (i.power_area || kids.length) {
        const quiet = Boolean(i.silent_devices), noLead = i.power_area || quiet;
        const open = state.openGroups.has(i.ieee), all = noLead ? [i, ...kids] : kids;
        const kid = (x) => { const k = state.byIeee.get(x.ieee); return `<button type="button" class="row click open-btn" data-open="${esc(x.ieee)}"><span class="state-ic off">${ic(k ? kindIcon(k) : "zigbee", "s20")}</span><span class="text"><span class="t1">${esc(x.name)}</span><span class="t2">${esc(quiet ? t("health.silent_for", { duration: issueVars(x).duration }) : cap(t("health.offline_for", { duration: issueVars(x).duration })))}${k?.area ? ` · ${esc(k.area)}` : ""}</span></span></button>`; };
        const toggle = `<button class="btn" data-act="toggle-group" data-ieee="${esc(i.ieee)}" aria-expanded="${open}">${open ? th("health.hide_devices") : th("health.show_devices", { n: all.length })}</button>`;
        const head = i.power_area
          ? { icon: "power-plug", name: th("issue.power_loss.title", { area: esc(i.power_area) }), title: esc(issueLabel(i)), detail: esc(issueDetail(i)) }
          : quiet ? { icon: "sitemap", name: esc(issueTitle(i)), title: esc(issueLabel(i)), detail: esc(issueDetail(i)) }
          : { icon: "router-wireless", name: esc(i.name), open: i.ieee, title: esc(issueTitle(i)), detail: esc(t("health.behind", { n: kids.length, duration: issueVars(i).duration })) };
        return row({ key: i.key, tone: quiet ? toneOf(i) : "bad", ...head, sub: esc([d?.area, multi ? netLabel(i.instance) : null].filter(Boolean).join(" · ")), used: usedBy(d), also: alsoList(i.ieee, rest), extra: (open ? `<div class="group-list">${all.map(kid).join("")}</div>` : ""), acts: [toggle, ...(noLead ? [] : issueActionList(i))], owner: ownerActs(i), own: ownerLine(i), label: quiet ? issueTitle(i) : i.name });
      }
      const off = i.kind === "offline" && d;
      const cause = off ? offlineCause(d) : null;
      return row({ key: i.key, tone: toneOf(i, d), icon: d ? kindIcon(d) : KIND_ICON[i.kind] || "alert", name: `${esc(issueName(i))}${i.critical ? ` ${critTag()}` : ""}`, open: i.ieee,
        sub: esc([d?.area, multi ? netLabel(i.instance) : null].filter(Boolean).join(" · ")), title: esc(issueTitle(i)), detail: esc(issueDetail(i)),
        why: cause ? `<span>${esc(cause)}</span>` : "", used: usedBy(d), also: alsoList(i.ieee, rest, off && nearlyFlat(d) ? new Set(["battery_low"]) : undefined), extra: goneAsk(i, d),
        acts: off ? offlineFirst(issueActionList(i), offlineActs(d)) : issueActionList(i), owner: ownerActs(i), own: ownerLine(i), label: issueName(i) });
    };
    const keys = new Set(issues.map((i) => i.key));
    // Firmware updates live under Upkeep; listing them here too counted them twice.
    const own = healthRows(issues);
    const warn = own.filter((g) => g[0].severity === "warning"), info = own.filter((g) => g[0].severity !== "warning");
    warn.sort((a, b) => Number(severe(b[0])) - Number(severe(a[0])));
    const isNew = (g) => !firstLook && g.some((x) => !seenIssues.has(x.key));
    const devWarn = warn.filter((g) => !isNetIssue(g[0])), netWarn = warn.filter((g) => isNetIssue(g[0]));
    const fresh = devWarn.filter(isNew), ongoing = devWarn.filter((g) => !isNew(g));
    markSeen(own.flatMap((g) => g.map((x) => x.key)));
    const renames = namingRenames().length;
    const fine = state.data.devices.filter((d) => d.status === "active" && d.type !== "Coordinator" && !d.frozen && !warn.some((g) => g[0].ieee === d.ieee)).length;
    // A big install with a bad day (a power cut, a dead router) can list hundreds of problems. Each group
    // shows its first IB_LIMIT rows, with a button for the rest, so the page stays short enough to scan.
    // One collapsible group per cause: a count and the first names on its header, the rows inside when open.
    // Problems come first in a group, new ones leading; things only worth a look follow.
    const saved = hgSaved(), kindGroup = state.data.issue_groups || {};
    const byGroup = new Map(HG_GROUPS.map(([k]) => [k, []]));
    for (const g of [...fresh, ...ongoing, ...netWarn, ...info]) (byGroup.get(kindGroup[g[0].kind]) || byGroup.get("other")).push(g);
    const rowName = (g) => (g[0].power_area ? t("issue.power_loss.title", { area: g[0].power_area }) : g[0].silent_devices ? issueTitle(g[0]) : issueName(g[0]));
    // What a person would call a change to a problem row; "offline for 6 minutes" a minute later is not one.
    const rowSig = (g) => { const i = g[0], a = owned[i.key]; return [i.kind, i.severity, toneOf(i, state.byIeee.get(i.ieee)), rowName(g), issueTitle(i), a ? `${a.who} ${!!a.due}` : "", g.length].join("\n"); };
    // One entry per element in the problems card: { id, html, sig } (see rowsPatch).
    const grp = ([key, icon]) => {
      const list = byGroup.get(key);
      if (!list.length) return [];
      const open = key in saved ? saved[key] === true : list.some((g) => g[0].severity === "warning");
      const names = [...new Set(list.map(rowName).filter(Boolean))], more = names.length - 3;
      const shown = state.ibAll.has(key) ? list : list.slice(0, IB_LIMIT);
      const headHtml = `<button type="button" class="ib-group ib-fold" data-act="health-group" data-group="${key}" aria-expanded="${open}">${ic(open ? "chevron-down" : "chevron-right", "s18")}${ic(icon, "s18")}<b>${th(`dofirst.group.${key}`)}</b><span class="badge">${list.length}</span><span class="ib-names">${esc(more > 0 ? t("changes.names_more", { names: names.slice(0, 3).join(", "), n: more }) : names.join(", "))}</span></button>`;
      const out = [{ id: `group ${key} ${open}`, html: headHtml, sig: "" }];
      if (!open) return out;
      for (const g of shown) out.push({ id: `row ${g[0].key}`, html: item(g), sig: rowSig(g) });
      if (shown.length < list.length) out.push({ id: `rest ${key}`, html: `<div class="ib-rest"><button class="btn outlined" data-act="ib-all" data-group="${key}">${th("health.show_all", { n: list.length })}</button></div>`, sig: "" });
      return out;
    };
    const head = warn.length
      ? { tone: warn.some((g) => severe(g[0])) ? "bad" : "warn", t1: th("health.problems", { n: warn.length }), t2: [fresh.length ? t("health.new_since", { n: fresh.length }) : null, t("health.fine", { n: fine })].filter(Boolean).join(" ") }
      : { tone: "ok", t1: th("health.all_clear"), t2: info.length ? t("health.to_review", { n: info.length }) : t("health.fine", { n: fine }) };
    const M = state.data.mesh_scores || {}, nets = state.data.instances.filter((bt) => M[bt]);
    // An open power-loss incident leads the page: it explains several of the offline rows below.
    const powerIncs = (Array.isArray(state.data.incidents) ? state.data.incidents : []).filter((x) => x.ongoing && x.cause === "power_loss" && x.power);
    const week = weekLines();
    // The parts are built apart from the page around them, so a refresh can replace just those. A part that
    // isn't shown is left out of the list: one that comes or goes means a full draw.
    const parts = Object.fromEntries(Object.entries({ since: sinceBanner(), status: `<section class="card status-card tone-${head.tone}">
        <div class="status-top"><span class="disc">${ic(head.tone === "ok" ? "check" : "heart-pulse")}</span>
          <div class="text"><h2>${head.t1}</h2><p>${esc(head.t2)}</p></div></div>
        ${nets.length ? `<div class="score-strip">${nets.map((bt) => scoreChip(bt, nets.length > 1)).join("")}</div>${nets.filter((bt) => state.openScores.has(bt)).map((bt) => scoreMore(bt, nets.length > 1)).join("")}` : ""}
      </section>`, inc: powerIncs.length ? `<div class="card inc-banner">${powerIncs.map((x) => `<div class="row"><span class="state-ic bad">${ic("power-plug")}</span>
        <div class="text"><div class="t1">${th("incident.power_open", { area: esc(x.power.area) })}</div><div class="t2">${th("incident.power_open_text", { n: x.power.n, seconds: x.power.seconds, time: esc(fmtTime(x.start)), area: esc(x.power.area) })}</div></div>
        <div class="acts"><button class="btn" data-act="open-incident" data-inc="${esc(x.id)}">${th("common.open")}</button></div></div>`).join("")}</div>` : "", zupd: updateCards(), dofirst: doFirstCard(),
      week: `<section class="card side-card" aria-labelledby="weekH"><div class="side-h"><h2 id="weekH">${th("week.title")}</h2></div>
            ${week.length ? `<ul class="ledger">${week.map(([icon, text]) => `<li><div class="ledger-row">${ic(icon, "s20")}<span>${esc(text)}</span></div></li>`).join("")}</ul>` : `<p class="side-empty">${th("week.quiet")}</p>`}</section>`, recent: recentCard(), homes: homesCard(),
      elsewhere: `<section class="card side-card" aria-labelledby="elseH"><div class="side-h"><h2 id="elseH">${th("health.elsewhere")}</h2></div>${elsewhere()}
            <div class="kv-mini"><div><small>${th("health.alerts")}</small><span>${o.alerts_enabled === false ? th("health.alerts_off") : esc([o.persistent_notifications ? t("health.ha_notifications") : null, o.notify_service || null].filter(Boolean).join(", ")) || th("health.event_only")}</span></div>
              <div><small>${th("health.routing_scan")}</small><span>${esc(scans)}</span></div></div>
            <div class="card-actions"><button class="btn" data-view="settings">${th("health.alert_settings")}</button>${renames ? `<button class="btn" data-act="naming-bulk">${ic("pencil", "s18")}${th("naming.bulk", { n: renames })}</button>` : ""}<button class="btn ${running ? "busy" : ""}" data-act="scan" ${running ? "disabled" : ""}>${ic(running ? "refresh" : "sitemap", "s18")}${running ? th("common.scanning") : th("menu.run_scan")}</button></div>
          </section>` }).filter(([, html]) => html));
    const page = (p, rows) => `${p.since || ""}
      ${p.status || ""}
      ${p.inc || ""}
      ${p.zupd || ""}
      <div class="health-grid">
        <div class="health-main">
          ${p.dofirst || ""}
          ${own.length ? `<section class="card inbox" aria-label="${esc(t(warn.length ? "health.needs_attention" : "health.worth_a_look"))}">${rows}</section>` : ""}
          ${!own.length ? `<div class="card">${emptyState("check", th("health.all_clear"), th("health.all_clear_text"))}</div>` : ""}
        </div>
        <div class="health-side">
          ${p.week || ""}
          ${p.recent || ""}
          ${p.homes || ""}
          ${p.elsewhere || ""}
        </div>
      </div>`;
    const rows = HG_GROUPS.flatMap(grp);
    // The key is the page with its parts and rows left out. With no problems there are no rows to patch.
    const now = { key: page({}, ""), parts, rows };
    if (patch && own.length && patchHealth(now)) return;
    $("#view").innerHTML = page(parts, rows.map((r) => r.html).join(""));
    healthDrawn = own.length ? { ...now, grid: document.querySelector("#view > .health-grid") } : null;
  };

  // Score per network (state.data.mesh_scores, see mesh_score.py): one strip of small rings in Health's status
  // card, so the problems below stay on the first screen. A ring opens the four parts with their change since
  // a week ago and the last 30 days.
  const meshTone = (n) => (n >= 80 ? "var(--success)" : n >= 60 ? "var(--warning)" : "var(--error)");
  const meshDelta = (now, then) => (now == null || then == null ? "" : ` (${now - then > 0 ? "+" : now - then < 0 ? "−" : "±"}${Math.abs(now - then)})`);
  // zw: no signal part. Z-Wave has none in its score, and a hub gives none.
  const scoreParts = (bt) => {
    const m = state.data.mesh_scores[bt], w = m.week, wifi = bt === "wifi", zw = bt === "zwave" || quietNet(bt), ble = bt === "bluetooth";
    const diff = w && w.score != null ? m.score - w.score : null;
    const rebooting = wifi ? (state.data.issues || []).filter((i) => i.kind === "reboots" && i.instance === bt).length : 0;
    return { m, w, wifi, zw, ble, diff, rebooting, pct: Math.max(0, Math.min(100, m.score)),
      delta: diff === null ? "" : diff === 0 ? t("mesh.delta_same") : t(diff > 0 ? "mesh.delta_up" : "mesh.delta_down", { n: Math.abs(diff) }),
      short: diff === null ? "" : diff === 0 ? t("mesh.short_same") : t(diff > 0 ? "mesh.short_up" : "mesh.short_down", { n: Math.abs(diff) }) };
  };
  // Matter and Wi-Fi are scored the same way but aren't meshes, so on their own they are a "network score".
  const scoreName = (bt, many) => (many ? netLabel(bt) : t(bt !== "zha" && OTHER_NETS.includes(bt) ? "mesh.name_net" : "mesh.name"));
  // One small button per network: ring, name and the change this week. Pressing it opens that network's details.
  const scoreChip = (bt, many) => {
    const { m, pct, delta, short } = scoreParts(bt), open = state.openScores.has(bt), name = scoreName(bt, many);
    return `<button class="score-chip" data-act="toggle-score" data-bt="${esc(bt)}" aria-expanded="${open}">
      <span class="ring sm" style="--p:${pct}%;--c:${meshTone(m.score)}" aria-hidden="true"><b>${esc(m.score)}</b></span>
      <span class="text"><span class="t1">${esc(name)}</span><span class="sr">: ${esc([t("mesh.aria_score", { score: m.score }), delta].filter(Boolean).join(". "))}</span>${short ? `<span class="t2" aria-hidden="true">${esc(short)}</span>` : ""}</span>${ic(open ? "chevron-up" : "chevron-down", "s18")}</button>`;
  };
  const scoreMore = (bt, many) => {
    const { m, w, wifi, zw, ble, rebooting, delta } = scoreParts(bt);
    const line = [delta || null, t("mesh.online", { online: m.online, n: m.total }), wifi ? t("mesh.rebooting", { n: rebooting }) : t("mesh.problems", { n: m.problems })].filter(Boolean).join(" · ");
    const rows = [[th("mesh.part_online"), t("mesh.of", { a: m.online, b: m.total }) + meshDelta(m.online, w?.online)],
      zw ? null : wifi || ble ? [th("mesh.part_signal"), m.signal == null ? t("mesh.no_data") : `${m.signal} dBm`] : [th("mesh.part_lqi"), m.lqi == null ? t("mesh.no_data") : `${m.lqi}${meshDelta(m.lqi, w?.lqi)}`],
      ...(wifi || zw || ble ? [] : [[th("mesh.part_backup"), m.backup_of ? t("mesh.of", { a: m.backup, b: m.backup_of }) + meshDelta(m.backup, w?.backup_of ? w.backup : null) : t("mesh.no_scan")]]),
      [th("mesh.part_problems"), `${m.problems}${meshDelta(m.problems, w?.problems)}`]].filter(Boolean);
    const pts = (m.trend || []).map(([d, v]) => [Date.parse(`${d}T12:00:00`) / 1000, v]);
    return `<div class="score-more"><div class="score-more-h"><span class="t1">${esc(t("mesh.heading", { name: scoreName(bt, many), score: m.score }))}</span><span class="t2">${esc(line)}</span></div>
      ${kv(rows).replace('class="kv"', 'class="kv tight"')}
      ${pts.length >= 2 ? sparkline(pts, { min: 0, max: 100, color: meshTone(m.score), hover: { key: `mesh-${bt}`, value: (v) => t("mesh.chart_value", { score: Math.round(v) }) } }) : `<p class="tnote">${th("mesh.trend_soon")}</p>`}
      <p class="tnote">${th("mesh.note", { sensor: `<span translate="no" class="mono">sensor.${esc(bt.replace(/[^A-Za-z0-9_]/g, "_").toLowerCase())}_mesh_score</span>` })}</p>${scoreParts(bt).diff < 0 ? changesBlock(bt, many) : ""}</div>`;
  };

  // What changed before a bad day: when a score went down, its panel lists everything recorded on that network
  // in the 24 hours before the drop (api/changes, see changes.py), likely causes first.
  // CHG[bt] = { busy, res, err }; loaded when the list is first drawn, again each time the panel opens.
  const CHG = {};
  const loadChanges = async (bt) => {
    CHG[bt] = { busy: true };
    try { CHG[bt] = { res: await api(`api/changes?net=${encodeURIComponent(bt)}`) }; } catch (e) { CHG[bt] = { err: e.message }; }
    if (state.view === "health" && state.openScores.has(bt)) render();
  };
  const chgWhen = (iso, day = true) => intl((l) => new Date(iso).toLocaleString(l, day ? { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" } : { weekday: "short", hour: "2-digit", minute: "2-digit" }));
  const chgNames = (r) => (r.n > r.names.length ? t("changes.names_more", { names: r.names.join(", "), n: r.n - r.names.length }) : listOf(r.names));
  // One row: icon, colour, first line (HTML), second line (text) and the device to open, if any.
  const changeRow = (r, bt, likely) => {
    if (r.kind === "routes") return { icon: "sitemap", t1: th("changes.routes", { n: r.n }), t2: r.via ? t("changes.routes_via", { names: chgNames(r), via: r.via }) : t("changes.routes_other", { names: chgNames(r) }) };
    if (r.kind === "offline_group") return { icon: "wifi-off", t1: th("changes.offline", { n: r.n }), t2: chgNames(r) };
    if (r.kind === "power_cut") return { icon: "power-plug-outline", t1: th("changes.power", { area: esc(r.area) }), t2: t(r.minutes ? "changes.power_back" : "changes.power_detail", { n: r.n, seconds: r.seconds, minutes: r.minutes }) };
    const d = state.byIeee.get(r.ieee), net = r.ieee === "network";
    const who = net ? t("net.network", { name: netLabel(bt) }) : r.name && !IEEE_RE.test(r.name) ? r.name : nameOf(d) || r.ieee;
    const to = r.kind === "firmware updated" ? (String(r.detail || "").match(/^Now on (.+)$/) || [])[1] : null;
    const t1 = to ? th(r.from ? "changes.firmware" : "changes.firmware_to", { name: `<b>${esc(who)}</b>`, from: esc(r.from), to: esc(to) })
      : `<b>${esc(who)}</b> ${esc(eventKind(netKind(r)))}`;
    const why = !likely ? "" : net ? (r.dropped ? t("changes.why_network", { n: r.dropped }) : t("changes.why_network_none"))
      : r.children == null ? t("changes.why_router_noscan") : t("changes.why_router", { n: r.children, dropped: r.dropped || 0 });
    const detail = to ? "" : eventDetail(r);
    const icon = /firmware updated|zigbee2mqtt updated/.test(r.kind) ? "update" : r.kind === "zigbee2mqtt restarted" ? "refresh" : EVENT_ICON(netKind(r))[0];
    return { icon, t1, t2: [detail, why].filter(Boolean).join(". "), open: d ? r.ieee : null };
  };
  const changesBlock = (bt, many) => {
    if (!CHG[bt]) { CHG[bt] = { busy: true }; queueMicrotask(() => loadChanges(bt)); }
    const c = CHG[bt];
    if (c.busy) return `<div class="chg"><p class="tnote">${th("changes.loading")}</p></div>`;
    if (c.err) return `<div class="chg"><p class="tnote">${esc(c.err)}</p></div>`;
    const r = c.res, name = scoreName(bt, many);
    const title = r.day ? t(r.day === todayIso() ? "changes.title_today" : "changes.title_day", { name, n: r.from - r.to, day: intl((l) => new Date(`${r.day}T12:00:00`).toLocaleDateString(l, { weekday: "short", day: "numeric", month: "short" })) }) : t("changes.title_recent", { name });
    const between = t("changes.between", { since: chgWhen(r.since), until: chgWhen(r.until) });
    const rows = (list, likely) => list.map((x) => {
      const p = changeRow(x, bt, likely), tag = p.open ? "button" : "div";
      return `<${tag} class="log${p.open ? " open-btn" : ""}" ${p.open ? `type="button" data-open="${esc(p.open)}"` : ""}><span class="state-ic${likely ? " warn" : ""}">${ic(p.icon)}</span>
        <span class="text"><span class="t1">${p.t1}</span>${p.t2 ? `<span class="t2">${esc(p.t2)}</span>` : ""}</span><time datetime="${esc(x.time)}">${esc(chgWhen(x.time, false))}</time></${tag}>`;
    }).join("");
    const body = r.likely.length || r.also.length
      ? `${r.likely.length ? `<div class="logday">${th("changes.likely")}</div>${rows(r.likely, true)}` : ""}${r.also.length ? `<div class="logday">${th("changes.also")}</div>${rows(r.also, false)}` : ""}`
      : `<p class="tnote">${th("changes.none")}</p>`;
    return `<div class="chg"><div class="score-more-h"><span class="t1">${esc(title)}</span><span class="t2">${esc(between)}</span></div>${body}
      <div class="row-actions"><button class="btn" data-act="changes-copy" data-bt="${esc(bt)}">${ic("content-copy", "s18")}${th("changes.copy")}</button><button class="btn" data-act="changes-activity" data-bt="${esc(bt)}">${ic("history", "s18")}${th("changes.open_activity")}</button></div></div>`;
  };
  // Plain text of the list, for pasting into a forum post or an issue.
  const changesText = (bt) => {
    const r = CHG[bt]?.res;
    if (!r) return "";
    const plain = (html) => { const el = document.createElement("div"); el.innerHTML = html; return el.textContent; };
    const block = $(`.chg [data-bt="${CSS.escape(bt)}"]`)?.closest(".chg");
    const head = block ? [...block.querySelectorAll(".score-more-h span")].map((e) => e.textContent) : [];
    const part = (label, list, likely) => (list.length ? [label, ...list.map((x) => { const p = changeRow(x, bt, likely); return `- ${chgWhen(x.time)}  ${plain(p.t1)}${p.t2 ? ` (${p.t2})` : ""}`; }), ""] : []);
    return [...head, "", ...part(t("changes.likely"), r.likely, true), ...part(t("changes.also"), r.also, false)].join("\n").trim();
  };

  // Health's last card: one line for each part of the app that lives on another tab, so a glance here
  // says whether anything there needs a look. Each line opens its tab.
  const elsewhere = () => {
    const d = state.data, B = d.bridges || {};
    const lines = [];
    // With ZHA the Zigbee2MQTT-only sections don't exist, so they get no line.
    const add = (to, tone, label, detail) => { if (!subGone(to.split("/")[1])) lines.push(`<button data-view="${to}" style="--c:${tone}">${esc(label)}<small>${esc(detail)}</small></button>`); };
    const ok = "var(--success)", warn = "var(--warning)", bad = "var(--error)";
    const down = d.instances.filter((bt) => B[bt]?.state === "offline");
    const backups = d.instances.map((bt) => d.backups?.[bt]).filter(Boolean);
    const oldBackup = backups.some((b) => !b.exists || b.error || (b.date && Date.now() - new Date(b.date).getTime() > 7 * 86400000));
    const newest = backups.map((b) => b.date).filter(Boolean).sort().pop();
    add("network/coordinator", down.length ? bad : oldBackup ? warn : ok, t("sub.coordinator"),
      down.length ? t("fine.coord_down", { name: down.map(netLabel).join(", ") }) : [t("fine.coord_online", { n: d.instances.length }), newest ? t("fine.backup_age", { when: relTime(newest) }) : backups.length ? t("fine.no_backup") : null].filter(Boolean).join(" · "));
    const leftovers = (d.ha_leftovers || []).length, stale = d.retained?.total || 0, dropped = d.broker?.state === "ok" ? d.broker.dropped_24h || 0 : 0;
    add("network/broker", leftovers || stale || dropped ? warn : ok, t("sub.broker"), leftovers || stale || dropped
      ? [dropped ? t("fine.dropped", { n: dropped }) : null, stale ? t("fine.stale_retained", { n: stale }) : null, leftovers ? t("fine.leftovers", { n: leftovers }) : null].filter(Boolean).join(" · ") : t("fine.nothing_to_clean"));
    const r = d.radio;
    if (r && r.networks.length) {
      const sev = Math.max(0, ...r.findings.map((f) => f.sev || 0));
      add("network/radio", sev >= 2 ? warn : ok, t("sub.radio"), t("fine.radio", { ch: [...new Set(r.networks.map((n) => n.channel))].join(", ") }) + (sev >= 2 ? ` · ${t("fine.radio_overlap")}` : ""));
    }
    const groups = d.group_health || [];
    if (groups.length) {
      const badG = groups.filter((g) => g.offline || g.left.length).length;
      add("network/groups", badG ? warn : ok, t("sub.groups"), badG ? t("fine.groups_bad", { n: groups.length, bad: badG }) : t("fine.groups_ok", { n: groups.length }));
    }
    const buy = (d.battery_shopping || []).reduce((n, g) => n + Math.max(0, g.count - (g.type === "Unknown type" ? 0 : stockOf(g.type) || 0)), 0);
    if ((d.battery_shopping || []).length || d.devices.some((x) => x.battery_record && x.status === "active" && !x.frozen))
      add("upkeep/batteries", buy ? warn : ok, t("sub.batteries"), buy ? t("fine.to_buy", { n: buy }) : t("fine.batteries_ok"));
    const mt = d.maintenance || [];
    const wEnding = warrantySoon().length;
    if (mt.length || (d.warranties || []).length) {
      const over = mt.filter((x) => x.days < 0).length, soon = mt.filter((x) => x.days >= 0 && x.days <= MT_SOON).length;
      const mtLine = over ? t("maint.n_overdue", { n: over }) : soon ? t("maint.n_soon", { n: soon }) : mt.length ? t("fine.maint_next", { date: mtDate(mt[0].due) }) : null;
      add("upkeep/maintenance", over || wEnding ? warn : ok, t("sub.maintenance"), [mtLine, wEnding ? t("warranty.n_ending", { n: wEnding }) : null].filter(Boolean).join(" · ") || t("warranty.none_soon"));
    }
    const models = d.model_reliability || [];
    if (models.length) { const flagged = models.filter(modelFlagged).length; add("upkeep/models", flagged ? warn : ok, t("sub.models"), flagged ? t("fine.models_bad", { n: flagged }) : t("fine.models_ok", { n: models.length })); }
    // Community ratings: a nudge to rate the models nobody has rated yet, so the shared list grows.
    const cm = d.community;
    if (cm) {
      const unrated = cmUnrated().length, rated = Object.keys(cm.models || {}).length;
      if (unrated || rated) add("upkeep/community", unrated ? "var(--primary)" : ok, t("sub.community"), unrated ? t("fine.community_rate", { n: unrated }) : t("fine.community_ok", { n: rated }));
    }
    return lines.length ? `<div class="fine-list">${lines.join("")}</div>` : "";
  };

  // Overdue maintenance plus batteries to buy: the Upkeep tab's badge.
  const upkeepCount = () => {
    const d = state.data;
    const buy = (d.battery_shopping || []).filter((g) => g.type !== "Unknown type" && g.count > (stockOf(g.type) || 0)).length;
    return buy + (d.maintenance || []).filter((x) => x.days < 0).length;
  };

