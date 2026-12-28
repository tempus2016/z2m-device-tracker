// Shepherd sidebar script (wall): the wall view, one read-only page for a tablet on the wall (#wall).
// Plain scripts with no build step: they share one global scope and index.html loads them in order.
"use strict";
  // ------------------------------------------------------------ deciding (pure: tests/test_wall.py runs it in node)
  // The most tiles the page shows: 4 by 2 on a landscape tablet, 2 by 4 in portrait.
  const WALL_MAX = 8;
  const WALL_ISSUES = 3;
  // Which tiles to draw: the worst problems first (at most 3), then one per network, then the next battery.
  // A network is { count, offline, down }. When they do not all fit, the ones with trouble stay and the
  // rest are added up into one "more networks" tile, so the page never needs to scroll.
  const wallPlan = (issues, nets, battery, max = WALL_MAX) => {
    const lead = issues.slice(0, WALL_ISSUES);
    const room = Math.max(0, max - lead.length - (battery ? 1 : 0));
    if (nets.length <= room) return { issues: lead, nets: [...nets], other: null, battery: battery || null };
    const bad = (n) => (n.down || n.offline > 0 ? 0 : 1);
    const sorted = nets.map((n, i) => [n, i]).sort((a, b) => bad(a[0]) - bad(b[0]) || a[1] - b[1]).map((x) => x[0]);
    const shown = sorted.slice(0, Math.max(0, room - 1)), rest = sorted.slice(shown.length);
    const other = room > 0 ? { networks: rest.length, count: rest.reduce((n, x) => n + (x.count || 0), 0), offline: rest.reduce((n, x) => n + (x.offline || 0), 0), down: rest.some((x) => x.down) } : null;
    return { issues: lead, nets: shown, other, battery: battery || null };
  };
  // Columns for n tiles: `wide` on a landscape screen, `tall` on a portrait one.
  const wallCols = (n) => ({ wide: n <= 3 ? Math.max(1, n) : n === 4 ? 2 : n <= 6 ? 3 : 4, tall: n <= 3 ? 1 : 2 });
  // "#wall?theme=dark", "#wall?dark" (and the same for light) force a theme on this page only.
  const wallThemeOf = (params) => {
    const v = params.get("theme") || (params.has("dark") ? "dark" : params.has("light") ? "light" : "");
    return v === "dark" || v === "light" ? v : null;
  };
  if (typeof module !== "undefined" && module.exports) module.exports = { wallPlan, wallCols, wallThemeOf, WALL_MAX, WALL_ISSUES };

  // ------------------------------------------------------------ the page
  // forced: the theme the address asked for. themed: it is applied now, so leaving puts the app's own back.
  const WALL = { forced: null, themed: false, lost: "" };
  const wallOn = () => state.view === "wall";
  const wallReadTheme = () => { if (hashValue() === "wall") WALL.forced = wallThemeOf(hashParams()); };
  // syncHash() adds this, so the address keeps the theme it was opened with.
  const wallQuery = () => (wallOn() && WALL.forced ? `?theme=${WALL.forced}` : "");
  // The toolbar, tabs and banners are hidden while the wall view shows. Called by render() and at start-up.
  const wallMode = () => {
    const on = wallOn();
    document.body.classList.toggle("wall-on", on);
    if (on && WALL.forced) { document.documentElement.setAttribute("data-theme", WALL.forced); WALL.themed = true; }
    else if (WALL.themed) { WALL.themed = false; applyTheme(); }
    if (!on) WALL.forced = null;
  };
  const wallNetIcon = (bt) => (HUBS[bt] ? "lightbulb" : bt === "picked" ? "home-assistant" : bt === "wifi" ? "wifi" : bt === "bluetooth" ? "bluetooth" : bt === "zwave" ? "router-wireless" : bt === "matter" ? "sitemap" : "zigbee");
  const wallNetName = (bt, z2m) => (/^zigbee2mqtt/.test(bt) ? (z2m > 1 ? t("wall.zigbee_named", { name: netLabel(bt) }) : t("wall.zigbee")) : netLabel(bt));
  const wallNetLine = (n) => (n.down ? t("wall.net_down") : !n.count ? t("wall.net_none") : n.offline ? t("wall.net_offline", { n: n.count, offline: n.offline }) : t("wall.net_ok", { n: n.count }));
  const wallClock = () => { const now = new Date(); return [fmtTime(now), intl((l) => now.toLocaleDateString(l, { weekday: "short", day: "numeric", month: "short" }))]; };
  // Requests are failing, or the page shows the copy kept in this browser: say so, with the time the data is from.
  const wallLost = () => {
    if (!state.down && !state.stale) return "";
    const at = state.stale || state.loadedAt;
    const time = at ? (new Date(at).toDateString() === new Date().toDateString() ? fmtTime(at) : fmtDate(at / 1000)) : "";
    return `${ic("lan-disconnect")}<div class="body"><b>${th("wall.lost")}</b>${at ? ` ${th("offline.title", { time: esc(time) })}` : ""}</div>`;
  };
  const wallTile = (icon, title, line, tone = "") => `<div class="card wall-tile ${tone}">${ic(icon)}<b>${esc(title)}</b><small>${esc(line)}</small></div>`;
  const wallShell = (stateIcon, tone, big, sub, tiles) => {
    const [time, date] = wallClock();
    const lost = WALL.lost = wallLost(), cols = wallCols(tiles.length);
    return `<div class="wall"><h1 class="sr" id="wallH">${th("tabs.wall")}</h1>
      <button class="icon-btn wall-exit" data-act="wall-exit" aria-label="${esc(t("wall.exit"))}" title="${esc(t("wall.exit"))}">${ic("close")}</button>
      <div class="wall-top"><span class="wall-state ${tone}">${ic(stateIcon)}</span>
        <div class="wall-says"><div class="wall-big">${big}</div><div class="wall-sub">${sub}</div></div>
        <div class="wall-clock"><span id="wallTime">${esc(time)}</span><small id="wallDate">${esc(date)}</small></div></div>
      <div class="alert wall-conn" id="wallConn" role="alert" style="--a: var(--error)" ${lost ? "" : "hidden"}>${lost}</div>
      <div class="wall-grid" style="--wc:${cols.wide};--wp:${cols.tall}">${tiles.join("")}</div></div>`;
  };
  const renderWall = () => {
    const view = $("#view"), data = state.data;
    view.setAttribute("aria-labelledby", "wallH");
    // Nothing to show yet: the first answer is on its way, or the app can't be reached.
    if (!data) { view.innerHTML = wallShell(state.down ? "lan-disconnect" : "refresh", state.down ? "bad" : "", th(state.down ? "app.unreachable" : "app.connecting"), "", []); return; }
    const devs = data.devices.filter((d) => d.type !== "Coordinator" && d.status !== "removed" && !d.frozen && !d.stored);
    // The same rows Health opens on ("Needs attention"), worst first.
    const rows = healthRows(ownIssues(data.issues || [])).filter((g) => g[0].severity === "warning").map((g, n) => [g[0], n]).sort((a, b) => issueRank(a[0]) - issueRank(b[0]) || a[1] - b[1]).map((x) => x[0]);
    const fine = devs.filter((d) => ["active", "offduty"].includes(statusOf(d)) && !warnings(d).length).length;
    const instances = data.instances || [], z2m = instances.filter((bt) => /^zigbee2mqtt/.test(bt)).length;
    const nets = instances.map((bt) => {
      const own = devs.filter((d) => d.instance === bt);
      return { bt, count: own.length, offline: own.filter((d) => !["active", "offduty"].includes(statusOf(d))).length, down: (data.issues || []).some((i) => SEVERE_KINDS.has(i.kind) && isNetIssue(i) && i.instance === bt) };
    });
    // The battery predicted to run out first, where the forecast has one.
    let next = null;
    for (const d of devs) {
      const est = d.metrics?.battery_estimate_days;
      if (typeof est !== "number" || d.battery_record?.unreliable || statusOf(d) !== "active") continue;
      if (!next || est < next.est) next = { d, est };
    }
    const plan = wallPlan(rows, nets, next);
    const tiles = [
      ...plan.issues.map((i) => {
        const d = state.byIeee.get(i.ieee), bad = severe(i, d) || i.kind === "battery_low";
        const line = isNetIssue(i) ? issueTitle(i) : [issueTitle(i), issueDetail(i)].filter(Boolean).join(" · ");
        return wallTile(KIND_ICON[i.kind] || "alert", issueName(i) || nameOf(d) || i.ieee, line, bad ? "bad" : "warn");
      }),
      ...plan.nets.map((n) => wallTile(wallNetIcon(n.bt), wallNetName(n.bt, z2m), wallNetLine(n), n.down ? "bad" : n.offline ? "warn" : "")),
      ...(plan.other ? [wallTile("sitemap", t("wall.other_nets", { n: plan.other.networks }), wallNetLine(plan.other), plan.other.down ? "bad" : plan.other.offline ? "warn" : "")] : []),
      ...(plan.battery ? [wallTile("battery", t("wall.battery"), plan.battery.est <= 0 ? t("wall.battery_due", { name: nameOf(plan.battery.d) || plan.battery.d.ieee }) : t("wall.battery_in", { name: nameOf(plan.battery.d) || plan.battery.d.ieee, span: batSpan(Math.round(plan.battery.est)) }))] : []),
    ];
    const worst = rows.some((i) => severe(i) || i.kind === "battery_low");
    const sub = `${devs.length ? th("wall.fine", { n: devs.length, fine }) : th("wall.no_devices")}${data.demo ? ` <span class="pill">${ic("information-outline")}${th("demo.live")}</span>` : ""}`;
    view.innerHTML = wallShell(rows.length ? "alert" : "check-circle", rows.length ? (worst ? "bad" : "warn") : "ok", rows.length ? th("wall.need", { n: rows.length }) : th("wall.all_good"), sub, tiles);
  };

  if (typeof document !== "undefined") {
    wallReadTheme();
    // Runs before boot.js's own popstate handler, which redraws: Back to "#wall?theme=dark" keeps the theme.
    window.addEventListener("popstate", wallReadTheme);
    Object.assign(actions, {
      // Opened from the menu or the search: keyboard focus goes to the one control the page has.
      wall() { if ($("#more").open || (usePage() && state.open)) closeDevice(); go("wall"); document.querySelector(".wall-exit")?.focus({ preventScroll: true }); },
      "wall-exit"() { go("health"); },
    });
    document.addEventListener("keydown", (e) => { if (e.key === "Escape" && wallOn() && !document.querySelector("dialog[open]")) { e.preventDefault(); go("health"); } });
    // The clock, and the "connection lost" line: a failed request redraws nothing by itself.
    setInterval(() => {
      if (!wallOn() || document.hidden) return;
      if (!state.data || !document.getElementById("wallTime")) { wallMode(); renderWall(); return; }
      const [time, date] = wallClock(), lost = wallLost(), conn = $("#wallConn");
      if ($("#wallTime").textContent !== time) $("#wallTime").textContent = time;
      if ($("#wallDate").textContent !== date) $("#wallDate").textContent = date;
      if (WALL.lost !== lost) { WALL.lost = lost; conn.hidden = !lost; conn.innerHTML = lost; }
    }, 1000);
  }
