// Shepherd sidebar script, part 4 of 12 (network): Network and Upkeep sections, Z-Wave/Bluetooth/Wi-Fi cards, floor plan.
// Plain scripts with no build step: they share one global scope and index.html loads them in order.
"use strict";
  // ------------------------------------------------------------ Network and Upkeep sections
  // Upkeep > Updates is its own view (the firmware list) shown under Upkeep's sub-tabs.
  const subNav = (view) => `<nav class="sub-tabs" role="tablist" aria-label="${esc(t(`tabs.${view}`))}">${subsOf(view).map((k) => {
    const isView = view === "upkeep" && k === "updates";
    const on = isView ? state.view === "updates" : state.view === view && state.sub[view] === k;
    const n = isView ? otaBadgeCount() : 0;
    return `<button class="tab" role="tab" id="sub-${k}" ${isView ? 'data-view="updates"' : `data-sub="${view}/${k}"`} aria-selected="${on}" tabindex="${on ? 0 : -1}">${th(isView ? "tabs.updates" : `sub.${k}`)}${n ? ` <span class="badge info">${n}</span>` : ""}</button>`;
  }).join("")}</nav>`;
  const onMap = () => state.view === "network" && state.sub.network === "map" && pickedNet() !== "all";
  const subEmpty = (icon, key) => `<div class="card">${emptyState(icon, th(`sub.empty_${key}`), `<p>${th(`sub.empty_${key}_text`)}</p>`)}</div>`;
  // With more than one Zigbee2MQTT, a picker above the sub-tabs: All networks (an overview card per network),
  // or one network, which the sub-tabs then show on their own. With one network nothing changes.
  const multiNet = () => (state.data?.instances || []).length > 1;
  const pickedNet = () => {
    if (!multiNet()) return null;
    return state.net === "all" || state.data.instances.includes(state.net) ? state.net : state.data.instances[0];
  };
  // The Wi-Fi and Z-Wave networks have no mesh map: their Network view is a list (signal, or nodes).
  const listNet = () => {
    const p = pickedNet(), only = state.data?.instances?.length === 1 ? state.data.instances[0] : null;
    const net = p && p !== "all" ? p : only;
    return net === "wifi" || net === "zwave" || net === "bluetooth" ? net : null;
  };
  const netIsWifi = () => listNet() !== null;
  // Z-Wave has no map in this version: its Network view is the node list, with what Z-Wave JS counts for each node.
  const zwRoute = (d) => { const r = d.zwave?.route; return r == null ? null : r.length ? t("zwave.via", { nodes: r.join(" → ") }) : t("zwave.direct"); };
  const zwRtt = (ms) => (ms == null ? null : ms >= 1000 ? `${(ms / 1000).toFixed(1)} s` : `${Math.round(ms)} ms`);
  const zwLimit = () => state.settings?.settings?.zwave_dropped_percent ?? 5;
  const zwTag = (d) => { const s = d.zwave?.status || "unknown"; return `<span class="pill"${s === "dead" ? ' style="color:var(--error-text)"' : ""}>${th(`zwave.status.${s}`)}</span>`; };
  const zwaveNodesCard = () => {
    const devs = state.data.devices.filter((d) => d.instance === "zwave" && d.status === "active");
    if (!devs.length) return subEmpty("router-wireless", "zwave");
    const info = state.data.zwave || {}, limit = zwLimit(), dash = '<span class="muted">—</span>';
    const rank = (d) => (d.zwave?.status === "dead" ? 0 : (d.zwave?.dropped_pct ?? 0) >= limit ? 1 : 2);
    const shown = [...devs].sort((a, b) => rank(a) - rank(b) || (a.zwave?.node_id ?? 0) - (b.zwave?.node_id ?? 0));
    const rows = shown.map((d) => {
      const z = d.zwave || {}, r = rssiOf(d), route = zwRoute(d), bad = z.dropped_pct != null && z.dropped_pct >= limit;
      return `<tr data-open="${esc(d.ieee)}" tabindex="0"><td><div class="name">${esc(nameOf(d) || t("devices.unnamed"))}</div><div class="cell-sub">${esc([z.node_id == null ? null : t("zwave.node", { id: z.node_id }), t(typeof d.battery === "number" ? "zwave.battery" : "zwave.mains")].filter(Boolean).join(" · "))}</div></td>
        <td class="cell-sub hide-sm">${route == null ? dash : esc(route)}</td>
        <td>${r == null ? dash : `${dbmBars(r, ZWAVE_DBM)} <span class="tnum">${Math.round(r)} dBm</span>`}</td>
        <td class="num"${bad ? ' style="color:var(--error-text)"' : ""}>${z.dropped_pct == null ? dash : `${esc(z.dropped_pct)} %`}</td>
        <td class="num hide-md">${z.rtt == null ? dash : esc(zwRtt(z.rtt))}</td>
        <td class="num hide-sm">${typeof d.battery === "number" ? `${Math.round(d.battery)} %` : dash}</td>
        <td>${zwTag(d)}</td></tr>`;
    }).join("");
    const sub = [info.controller ? esc(t("zwave.controller", { name: info.controller })) : null, th(info.statistics === false ? "zwave.no_stats" : "zwave.card_sub")].filter(Boolean).join(" · ");
    return `<div class="card"><div class="card-header">${ic("router-wireless")}<div><h2 class="ch">${th("zwave.card_title")}</h2><small>${sub}</small></div></div>
      <div class="table-wrap"><table class="dt"><thead><tr><th scope="col">${th("zwave.col.node")}</th><th scope="col" class="hide-sm">${th("zwave.col.route")}</th><th scope="col">${term("rssi", th("wifi.col.signal"))}</th><th scope="col" class="num">${th("zwave.col.dropped")}</th><th scope="col" class="num hide-md">${th("zwave.col.rtt")}</th><th scope="col" class="num hide-sm">${th("devices.col.battery")}</th><th scope="col">${th("zwave.col.status")}</th></tr></thead><tbody>${rows}</tbody></table></div></div>`;
  };
  // A Z-Wave node's page: its status, route, signal, reply time and dropped commands in place of link quality.
  const zwaveCard = (d) => {
    const z = d.zwave || {}, r = rssiOf(d), route = zwRoute(d), none = `<span class="muted">${th("zwave.no_data")}</span>`;
    const rows = [
      [th("zwave.col.status"), `${zwTag(d)}${z.status === "asleep" ? ` <span class="muted small">${th("zwave.asleep_note")}</span>` : ""}`],
      z.node_id == null ? null : [th("zwave.col.node_id"), esc(z.node_id)],
      [th("zwave.col.route"), route == null ? none : esc(route)],
      [term("rssi", th("wifi.col.signal"), ...termDbm(r, ZWAVE_DBM)), r == null ? none : `${dbmBars(r, ZWAVE_DBM)} <span class="tnum">${Math.round(r)} dBm</span>`],
      [th("zwave.col.rtt"), z.rtt == null ? none : esc(zwRtt(z.rtt))],
      [th("zwave.col.dropped"), z.dropped_pct == null ? none : esc(t("zwave.dropped_of", { pct: z.dropped_pct, dropped: z.commands_dropped_tx, total: z.commands_tx + z.commands_dropped_tx }))],
      d.software_build_id || d.update_available ? [th("page.connection.firmware"), `${esc(d.software_build_id || "")}${d.update_available ? `${d.software_build_id ? " · " : ""}<span style="color:var(--primary-text)">${th("page.connection.update")}</span>` : ""}`] : null,
    ].filter(Boolean);
    return `<div class="kv">${rows.map(([k, v]) => `<div><span>${k}</span><b>${v}</b></div>`).join("")}</div>`;
  };
  // Bluetooth: the receivers (built-in adapters and proxies) and the devices, weakest first. No map in this version.
  const btRx = () => state.data.bluetooth?.receivers || [];
  const btRxName = (source) => btRx().find((r) => r.source === source)?.name || source;
  const btSlots = (r) => (r.slots == null ? null : t("bt.slots", { free: r.free, slots: r.slots }));
  const btReceiversCard = () => {
    const info = state.data.bluetooth || {}, rx = btRx();
    const rows = rx.map((r) => {
      const full = r.online !== false && r.slots > 0 && r.free === 0;
      const tone = r.online === false ? "error" : full ? "warning" : r.online ? "success" : null;
      const pill = r.online === false ? "bt.offline" : full ? "bt.full" : r.online ? "bt.online" : "bt.unknown";
      const sub = [t(r.type === "adapter" ? "bt.type_adapter" : "bt.type_proxy"), t("bt.devices_best", { n: r.devices || 0 }), r.online === false ? t("bt.offline_since", { when: relTime(r.since) }) : btSlots(r)].filter(Boolean).join(" · ");
      const open = r.wifi_key && state.byIeee.get(r.wifi_key) ? ` data-open="${esc(r.wifi_key)}" tabindex="0"` : "";
      return `<div class="set-row${open ? " click" : ""}"${open}><span class="src-ic">${ic("bluetooth")}</span><div class="text"><div class="t1">${esc(r.name || r.source)}</div><div class="t2">${esc(sub)}</div></div><span class="pill"${tone ? ` style="color:var(--${tone})"` : ""}>${th(pill)}</span>${r.online === false ? `<button class="btn" data-act="bt-forget" data-source="${esc(r.source)}" title="${esc(t("bt.forget_receiver_title"))}">${th("bt.forget_receiver")}</button>` : ""}</div>`;
    }).join("");
    const notes = [info.scanner_list === false ? th("bt.no_scanner_list") : null, info.slots === false ? th("bt.no_slots") : null].filter(Boolean).map((x) => `<p class="tnote">${x}</p>`).join("");
    return `<div class="card"><div class="card-header">${ic("bluetooth")}<div><h2 class="ch">${th("bt.receivers_title")}</h2><small>${th("bt.receivers_sub")}</small></div></div>
      ${rows || `<p class="tnote">${th("bt.no_receivers")}</p>`}${notes}</div>`;
  };
  const btDevicesCard = () => {
    const devs = state.data.devices.filter((d) => d.instance === "bluetooth" && d.status === "active");
    if (!devs.length) return subEmpty("bluetooth", "bluetooth");
    const far = (d) => rssiOf(d) ?? Infinity;
    const rows = [...devs].sort((a, b) => far(a) - far(b) || collator.compare(nameOf(a) || "", nameOf(b) || "")).map((d) => {
      const r = rssiOf(d), off = d.availability === "offline", best = d.heard_by?.[0];
      return `<tr data-open="${esc(d.ieee)}" tabindex="0"><td><div class="name">${esc(nameOf(d) || t("devices.unnamed"))}</div></td>
        <td class="cell-sub hide-sm">${esc(d.area || "—")}</td><td class="cell-sub hide-sm">${esc(best ? best.name : "—")}</td>
        <td>${r == null ? `<span class="muted small">${th("bt.no_signal")}</span>` : `${dbmBars(r, BT_DBM)} <span class="tnum">${Math.round(r)} dBm</span>`}</td>
        <td class="cell-sub"${off ? ' style="color:var(--error-text)"' : ""}>${esc(off ? `${t("wifi.offline")} · ${relTime(d.availability_since)}` : relTime(d.last_seen))}</td></tr>`;
    }).join("");
    return `<div class="card"><div class="card-header">${ic("bluetooth")}<div><h2 class="ch">${th("bt.devices_title")}</h2><small>${th("bt.devices_sub")}</small></div></div>
      <div class="table-wrap"><table class="dt"><thead><tr><th scope="col">${th("devices.col.name")}</th><th scope="col" class="hide-sm">${th("devices.col.area")}</th><th scope="col" class="hide-sm">${th("bt.col.receiver")}</th><th scope="col">${term("rssi", th("wifi.col.signal"))}</th><th scope="col">${th("wifi.col.last_seen")}</th></tr></thead><tbody>${rows}</tbody></table></div></div>`;
  };
  // A Bluetooth device's page: which receivers heard it best this week, with the share of time and average signal.
  const heardByCard = (d) => {
    const rows = d.heard_by || [];
    const rx = new Map(btRx().map((r) => [r.source, r]));
    const list = rows.map((h) => {
      const r = rx.get(h.source), off = r?.online === false;
      const value = [t("bt.share", { pct: Math.round(h.share * 100) }), h.avg == null ? null : `${h.avg} dBm`].filter(Boolean).join(" · ");
      return `<div><span>${esc(h.name)}${off ? ` <span class="muted small" style="color:var(--error-text)">${th("bt.offline")}</span>` : ""}</span><b class="tnum">${esc(value)}</b></div>`;
    }).join("");
    const onlyOff = rows.length > 1 && rows.slice(1).every((h) => rx.get(h.source)?.online !== false) && rx.get(rows[0]?.source)?.online === false;
    const facts = [d.mac ? [th("bt.address"), `<span class="mono">${esc(d.mac)}</span>`] : null, d.integration ? [th("wifi.col.integration"), esc(d.integration)] : null].filter(Boolean)
      .map(([k, v]) => `<div><span>${k}</span><b>${v}</b></div>`).join("");
    return `${rows.length ? `<div class="kv">${list}</div>` : `<div class="card-content muted">${th("bt.not_heard_yet")}</div>`}
      ${onlyOff ? `<p class="tnote">${th("bt.backup_note", { name: esc(rows[0].name) })}</p>` : ""}${facts ? `<div class="kv">${facts}</div>` : ""}`;
  };
  const wifiSignalCard = () => {
    const devs = state.data.devices.filter((d) => d.instance === "wifi" && d.status === "active");
    if (!devs.length) return subEmpty("wifi", "wifi");
    const ints = [...new Set(devs.map((d) => d.integration).filter(Boolean))].sort();
    const pick = ints.includes(state.wifiInt) ? state.wifiInt : "all";
    const title = (dom) => (state.data.wifi?.choices || []).find((c) => c.domain === dom)?.title || dom;
    const far = (d) => rssiOf(d) ?? Infinity;
    const shown = devs.filter((d) => pick === "all" || d.integration === pick).sort((a, b) => far(a) - far(b) || collator.compare(nameOf(a) || "", nameOf(b) || ""));
    const chips = ints.length > 1 ? `<div class="chips" role="group" aria-label="${esc(t("wifi.integration"))}"><span class="muted">${th("wifi.integration")}</span>${["all", ...ints].map((x) => `<button class="chip" data-act="wifi-int" data-int="${esc(x)}" aria-pressed="${pick === x}">${ic("check", "s18")}${esc(x === "all" ? t("wifi.all_n", { n: devs.length }) : title(x))}${x === "all" ? "" : ` <span class="n">${devs.filter((d) => d.integration === x).length}</span>`}</button>`).join("")}</div>` : "";
    const rows = shown.map((d) => {
      const r = rssiOf(d), off = d.availability === "offline", many = (d.reboots_week || 0) >= 3;
      return `<tr data-open="${esc(d.ieee)}" tabindex="0"><td><div class="name">${esc(nameOf(d) || t("devices.unnamed"))}</div></td>
        <td class="cell-sub hide-sm">${esc(d.area || "—")}</td><td class="cell-sub hide-sm">${esc(d.integration ? title(d.integration) : "—")}</td>
        <td>${r == null ? `<span class="muted small">${noSignalHint(d)}</span>` : `${dbmBars(r)} <span class="tnum">${Math.round(r)} dBm</span>`}</td>
        <td class="cell-sub hide-md mono">${esc(d.ip || "—")}</td>
        <td class="num hide-md"${many ? ' style="color:var(--error-text)"' : ""}>${WIFI_EXTRAS.includes(d.integration) ? esc(d.reboots_week ?? 0) : '<span class="muted">—</span>'}</td>
        <td class="cell-sub"${off ? ' style="color:var(--error-text)"' : ""}>${esc(off ? `${t("wifi.offline")} · ${relTime(d.availability_since)}` : relTime(d.last_seen))}</td></tr>`;
    }).join("");
    return `${chips}<div class="card"><div class="card-header">${ic("wifi")}<div><h2 class="ch">${th("wifi.card_title")}</h2><small>${th("wifi.card_sub")}</small></div></div>
      <div class="table-wrap"><table class="dt"><thead><tr><th scope="col">${th("devices.col.name")}</th><th scope="col" class="hide-sm">${th("devices.col.area")}</th><th scope="col" class="hide-sm">${th("wifi.col.integration")}</th><th scope="col">${term("rssi", th("wifi.col.signal"))}</th><th scope="col" class="hide-md">${th("wifi.col.ip")}</th><th scope="col" class="num hide-md">${th("wifi.col.reboots")}</th><th scope="col">${th("wifi.col.last_seen")}</th></tr></thead><tbody>${rows}</tbody></table></div></div>`;
  };
  // Network > Bindings: every Zigbee2MQTT device that can control others, what it is bound to and what else
  // it could control (the device page's rows), plus one card naming the devices that only report.
  const bindingsCard = () => {
    const shown = new Set(netsShown());
    const devs = (state.data.devices || []).filter((d) => d.binding && shown.has(d.instance) && d.status === "active" && !viaHa(d));
    const bound = (d) => (d.bindings || []).some((b) => !isCoordTarget(b.target)) || (d.removed_target_bindings || []).length > 0;
    const groups = { can: devs.filter((d) => d.binding.can), bound: devs.filter(bound), reports: devs.filter((d) => d.binding.sends === false) };
    if (!groups.can.length && !groups.bound.length) return subEmpty("link-variant", "bindings");
    const pick = Object.hasOwn(groups, state.bindChip || "") ? state.bindChip : "can";
    const chips = `<div class="chips" role="group" aria-label="${esc(t("sub.bindings"))}">${[["can", "bindings.chip_can"], ["bound", "bindings.chip_bound"], ["reports", "bindings.chip_reports"]]
      .map(([k, l]) => `<button class="chip" data-act="bind-chip" data-k="${k}" aria-pressed="${pick === k}">${ic("check", "s18")}${th(l)} <span class="n">${groups[k].length}</span></button>`).join("")}</div>`;
    const byName = (a, b) => (nameOf(a) || a.ieee).localeCompare(nameOf(b) || b.ieee);
    if (pick === "reports") {
      const list = groups.reports.sort(byName).map((d) => devLink(d.ieee)).join(", ");
      return `${chips}<div class="card"><div class="card-header">${ic("motion-sensor")}<div class="ch">${th("bindings.reports_title")}<small>${th("bindings.reports_text", { n: groups.reports.length })}</small></div></div><div class="card-content">${list || th("bindings.none")}</div></div>`;
    }
    const card = (d) => {
      const mine = boundRows({ ...d, bindings: (d.bindings || []).filter((b) => !isCoordTarget(b.target)) }) + removedTargetRows(d);
      const more = d.binding.can ? `<div class="card-actions"><button class="btn" data-act="open-tab" data-tab="bindings" data-ieee="${esc(d.ieee)}">${ic("link-variant", "s18")}${th("bindings.can_more", { n: d.binding.can })}</button></div>` : "";
      return `<div class="card"><div class="card-header">${ic(kindIcon(d))}<div class="ch">${devLink(d.ieee)}<small>${esc(deviceLine(d) || typeLabel(d.type))}</small></div></div>
        ${mine ? `<div class="sub-h">${th("bindings.bound_to")}</div><div class="rep-list">${mine}</div>` : ""}${more}</div>`;
    };
    return `${chips}${groups[pick].sort(byName).map(card).join("")}`;
  };
  const netsShown = () => { const p = pickedNet(); return p && p !== "all" ? [p] : state.data.instances; };
  const netPick = () => !multiNet() ? "" : `<div class="chips net-pick" role="group" aria-label="${esc(t("nets.picker"))}"><span class="muted">${th("nets.network")}</span>${["all", ...state.data.instances]
    .map((n) => `<button class="chip" data-act="pick-net" data-net="${esc(n)}" aria-pressed="${pickedNet() === n}">${ic("check", "s18")}${esc(n === "all" ? t("nets.all") : netLabel(n))}</button>`).join("")}</div>`;
  const allNetsCard = () => {
    const B = state.data.bridges || {}, scores = state.data.mesh_scores || {};
    const devs = state.data.devices.filter((d) => d.status === "active" && d.type !== "Coordinator");
    const own = healthRows(ownIssues(state.data.issues || [])).filter((g) => g[0].severity === "warning");
    // ZHA, Matter, Wi-Fi, Z-Wave and Bluetooth are read from Home Assistant: they never wait for Zigbee2MQTT.
    const fromHa = (bt) => (state.data.ha_instances || ["zha", "matter"]).includes(bt);
    const cards = state.data.instances.map((bt) => {
      const mine = devs.filter((d) => d.instance === bt), info = B[bt]?.info || {};
      const online = mine.filter((d) => d.availability !== "offline").length;
      const problems = own.filter((g) => g[0].instance === bt).length;
      const score = scores[bt]?.score;
      const sub = [info.channel ? t("nets.channel", { n: info.channel }) : null, info.version ? `Zigbee2MQTT ${info.version}` : null, B[bt]?.state === "offline" ? t("nets.offline") : null].filter(Boolean).join(" · ");
      const tiles = [[th("nets.devices"), mine.length], [th("nets.online"), online], ...(score != null ? [[th("nets.score"), score]] : []), [th("nets.problems"), problems]];
      return `<button class="net" data-act="pick-net" data-net="${esc(bt)}"><b>${esc(netLabel(bt))}</b><span class="muted">${esc(sub || t(fromHa(bt) ? "nets.from_ha" : "nets.waiting"))}</span>
        <span class="kv tight">${tiles.map(([k, v]) => `<span class="kvr"><span>${k}</span><b>${esc(v)}</b></span>`).join("")}</span></button>`;
    }).join("");
    // The same friendly name on two networks: Home Assistant gives the second one's entities a _2 suffix.
    const byName = new Map();
    devs.forEach((d) => { const n = (nameOf(d) || "").trim().toLowerCase(); if (!n) return; if (!byName.has(n)) byName.set(n, []); byName.get(n).push(d); });
    const dupes = [...byName.values()].filter((ds) => new Set(ds.map((d) => d.instance)).size > 1);
    const warn = dupes.map((ds) => `<div class="alert" style="--a:var(--warning)">${ic("alert")}<div class="body"><b>${th("nets.same_name_title")}</b> ${th("nets.same_name", { name: `“${esc(nameOf(ds[0]))}”`, nets: esc(listOf([...new Set(ds.map((d) => netLabel(d.instance)))])), suffix: '<span translate="no" class="mono">_2</span>' })}</div>
      <button class="btn" data-open="${esc(ds[ds.length - 1].ieee)}">${th("nets.rename_one")}</button></div>`).join("");
    return `<div class="card"><div class="card-header">${ic("sitemap")}<div><h2 class="ch">${th("nets.all")}</h2><small>${th(state.data.instances.some(fromHa) ? "nets.subtitle_mixed" : "nets.subtitle", { n: state.data.instances.length })}</small></div></div>
      <div class="nets">${cards}</div>${warn ? `<div class="nets-warn">${warn}</div>` : ""}</div>`;
  };
  // ------------------------------------------------------------ floor plan (Network > Floor plan)
  // The floors, their images and each device's spot are kept by the app (floorplan.py). A position is
  // a fraction of the image's width and height, so it holds at any size.
  const PLAN = { floor: store.get("z2mt.planFloor"), by: ["health", "battery", "coverage"].includes(store.get("z2mt.planBy")) ? store.get("z2mt.planBy") : "signal", edit: false, sel: null, html: "", imgs: new Map(), drag: null, dragged: false, nudge: null,
    // The day slider: day = index into the timeline's days (null: today, live), tl = {floor, at, data} from
    // api/floorplan/timeline (fetched once per floor, so dragging the slider makes no requests), play = its timer.
    day: null, tl: null, tlBusy: false, play: null,
    // q = the search text for the "Not placed" list.
    q: "" };
  const PLAN_DAYS = 30;
  // Coverage shades by signal, so it shares the Signal mode's dots, legend and weak spots.
  const planBySignal = () => PLAN.by === "signal" || PLAN.by === "coverage";
  const planFloors = () => state.data.floorplan?.floors || [];
  const planFloor = () => planFloors().find((f) => f.id === PLAN.floor) || planFloors()[0] || null;
  const planDevs = () => state.data.devices.filter((d) => d.status !== "removed");
  const planRole = (d) => (d.type === "Coordinator" ? "coord" : d.type === "Router" ? "router" : "end");
  const planName = (d) => (d.type === "Coordinator" ? t("map.coordinator") : nameOf(d) || d.ieee);
  const planFloorOf = (ieee) => planFloors().find((f) => f.positions[ieee]);
  // Colour, level and the words that say the same thing: a dot is never told apart by colour alone.
  const planSig = (d, v, none = "plan.no_signal") => {
    if (d.type === "Coordinator") return { c: "var(--text)", level: "none", text: "" };
    // Wi-Fi and Z-Wave report signal in dBm, each on its own scale (see dbmBars).
    if (isWifi(d) || d.instance === "zwave") {
      const cut = dbmCut(d) || [-55, -67, -75];
      if (v === null || v === undefined) return { c: "var(--text-2)", level: "none", text: t(none) };
      const level = v >= cut[1] ? "strong" : v >= cut[2] ? "fair" : "weak";
      return { c: `var(--${{ strong: "success", fair: "warning", weak: "error" }[level]})`, level, text: t("wifi.signal_title", { label: t(`signal.${level}`), dbm: Math.round(v) }), short: `${Math.round(v)} dBm` };
    }
    if (v === null || v === undefined) return { c: "var(--text-2)", level: "none", text: t(none) };
    const level = v >= 100 ? "strong" : v >= 50 ? "fair" : "weak";
    return { c: lqiCol(v), level, text: t("signal.aria", { label: t(`signal.${level}`), lqi: Math.round(v) }), short: String(Math.round(v)) };
  };
  const planBat = (d, v) => {
    const low = batLow(d);
    return { c: batColor(v, low), level: v <= low ? "weak" : v <= low + 20 ? "fair" : "strong", text: t("plan.battery_value", { n: Math.round(v) }), short: `${Math.round(v)} %` };
  };
  // A past day on the slider: the colour from that day's values (floorplan.py, floorplan_timeline).
  const planPastTone = (d, i) => {
    const tl = planTl(), row = tl.devices?.[d.ieee] || {}, joined = tl.joined?.[d.ieee];
    if (joined && joined >= tl.days[i] + 86400) return { c: "var(--disabled)", level: "off", text: t("plan.day.not_joined") };
    if (PLAN.by === "battery") {
      const v = row.b?.[i];
      if (typeof v !== "number") return { c: "var(--text-2)", level: "none", text: t(typeof d.battery === "number" ? "plan.day.no_battery" : "plan.no_battery") };
      return planBat(d, v);
    }
    if (PLAN.by === "health") {
      const h = row.h?.[i];
      if (h === 2) return { c: "var(--disabled)", level: "off", text: t("plan.day.offline_end") };
      if (h === 1) return { c: "var(--warning)", level: "fair", text: t("plan.day.offline_while"), short: t("plan.day.offline_short") };
      if (h === 0) return { c: "var(--success)", level: "strong", text: t("plan.day.online") };
      return { c: "var(--text-2)", level: "none", text: t("plan.day.no_reading") };
    }
    return planSig(d, row.s?.[i], "plan.day.no_reading");
  };
  const planTone = (d) => {
    if (PLAN.day !== null && planTl()) return planPastTone(d, PLAN.day);
    const st = statusOf(d);
    if (st !== "active") return { c: "var(--disabled)", level: "off", text: STATUS[st].label };
    if (PLAN.by === "battery") {
      if (typeof d.battery !== "number") return { c: "var(--text-2)", level: "none", text: powerOf(d) || t("plan.no_battery") };
      return planBat(d, d.battery);
    }
    if (PLAN.by === "health") {
      const w = topWarning(d);
      if (!w) return { c: "var(--success)", level: "strong", text: t("plan.health_ok") };
      const bad = severe(w, d) || w.kind === "battery_low";
      return { c: bad ? "var(--error)" : "var(--warning)", level: bad ? "weak" : "fair", text: issueLabel(w), short: issueLabel(w) };
    }
    return planSig(d, isWifi(d) || d.instance === "zwave" ? rssiOf(d) : lqiOf(d));
  };
  // Z-Wave, Wi-Fi and Matter devices all arrive as "EndDevice", which reads as
  // "Battery device". Say what is known about them instead.
  const planKind = (d) => {
    if (d.instance === "matter") return t(d.type === "Router" ? "page.matter_router" : "page.matter_device");
    if (!dbmNet(d)) return typeLabel(d.type);
    if (d.power_source === "Battery" || typeof d.battery === "number") return t("map.battery_device");
    return isZwave(d) ? t("plan.mains_device") : null;
  };
  const planDot = (d, [x, y]) => {
    const tone = planTone(d), name = planName(d);
    const label = [name, planKind(d), d.area, tone.text].filter(Boolean).join(" · ");
    const quiet = tone.level === "strong" || tone.level === "none";
    return `<button type="button" class="pl-dot ${planRole(d)} ${tone.level}" data-plandot="${esc(d.ieee)}" style="left:${x * 100}%;top:${y * 100}%;--c:${tone.c}" title="${esc(label)}" aria-label="${esc(label)}"${PLAN.edit ? ` aria-pressed="${PLAN.sel === d.ieee}"` : ""}><i></i><span>${esc(name)}${quiet || !tone.short ? "" : ` ${esc(tone.short)}`}</span></button>`;
  };
  const planLegend = () => {
    const by = planBySignal() ? "signal" : PLAN.by;
    const dot = (c, key) => `<span><i style="--c:var(--${c})"></i>${th(key)}</span>`;
    return `<div class="pl-legend">${dot("success", `plan.legend.${by}.strong`)}${dot("warning", `plan.legend.${by}.fair`)}${dot("error", `plan.legend.${by}.weak`)}${dot("disabled", "plan.legend.offline")}
      <span><i class="coord" style="--c:var(--text)"></i>${th("type.Coordinator")}</span><span><i class="router" style="--c:var(--text-2)"></i>${th("type.Router")}</span><span><i style="--c:var(--text-2)"></i>${th("plan.end_device")}</span></div>`;
  };
  // The advice "Where to add a router" already gives for this area, if it gives any.
  const planAdvice = (area) => {
    for (const bt of state.data.instances || []) {
      const a = (state.data.router_placement?.[bt]?.areas || []).find((x) => x.area === area);
      if (a) return th("place.line", { area: `<b>${esc(a.area)}</b>`, reasons: placeReasons(a), action: a.routers ? th("place.add_more", { n: a.routers }) : th("place.add") });
    }
    return "";
  };
  const planWeakHtml = (floor) => {
    const rows = (floor.weak_spots || []).map((s) => {
      const facts = [th("plan.spot_devices", { n: s.devices }), s.avg_lqi !== null ? th("plan.spot_lqi", { n: s.avg_lqi }) : "", s.avg_dbm !== null ? th("plan.spot_dbm", { n: s.avg_dbm }) : "", s.offline ? th("plan.spot_offline", { n: s.offline }) : ""].filter(Boolean).join(" · ");
      const advice = planAdvice(s.area);
      return `<div class="adv"><span class="state-ic ${s.level === "weak" ? "bad" : s.level === "fair" ? "warn" : "off"}">${ic(s.level === "ok" ? "wifi-off" : "signal")}</span><div class="text"><b>${esc(s.area)}</b> <span class="muted">${th(`plan.level.${s.level}`)}</span><div class="t2">${facts}</div></div></div>${advice ? `<div class="pl-tip">${advice}</div>` : ""}`;
    }).join("");
    return rows || `<div class="adv"><span class="state-ic" style="color:var(--success)">${ic("check")}</span><div class="text">${th(Object.keys(floor.positions).length ? "plan.spots_none" : "plan.spots_empty")}</div></div>`;
  };
  // ---- the day slider (floorplan.py, floorplan_timeline): the last PLAN_DAYS days, then today
  const planTl = () => { const f = planFloor(); return PLAN.tl && f && PLAN.tl.floor === f.id ? PLAN.tl.data : null; };
  // Days are UTC days, like the app's daily figures.
  const planDate = (ts, weekday = false) => intl((l) => new Date(ts * 1000).toLocaleDateString(l, { ...(weekday ? { weekday: "short" } : {}), day: "numeric", month: "short", timeZone: "UTC" }));
  const planFetchTl = () => {
    const f = planFloor();
    if (!f?.image || PLAN.tlBusy || PLAN.day !== null) return;
    if (PLAN.tl?.floor === f.id && Date.now() - PLAN.tl.at < 600000) return;
    PLAN.tlBusy = true;
    api(`api/floorplan/timeline?floor=${encodeURIComponent(f.id)}`)
      .then((data) => { PLAN.tl = { floor: f.id, at: Date.now(), data }; })
      .catch(() => { PLAN.tl = { floor: f.id, at: Date.now(), data: null }; })
      .finally(() => { PLAN.tlBusy = false; if (onPlan()) renderPlan(); });
  };
  // Each area's figures on day i: averages, and how many devices were weak, low or offline.
  const planAreaDay = (floor, i) => {
    const tl = planTl(), out = new Map();
    for (const d of planDevs()) {
      if (!floor.positions[d.ieee] || !d.area || d.type === "Coordinator") continue;
      const joined = tl.joined?.[d.ieee];
      if (joined && joined >= tl.days[i] + 86400) continue;
      if (!out.has(d.area)) out.set(d.area, { lqi: [], dbm: [], weak: 0, bat: [], low: 0, off: 0, drop: 0 });
      const a = out.get(d.area), row = tl.devices?.[d.ieee] || {}, sig = row.s?.[i], bat = row.b?.[i], h = row.h?.[i];
      if (typeof sig === "number") {
        if (isWifi(d) || d.instance === "zwave") { a.dbm.push(sig); if (sig < (dbmCut(d) || [-55, -67, -75])[2]) a.weak++; } else { a.lqi.push(sig); if (sig < 50) a.weak++; }
      }
      if (typeof bat === "number") { a.bat.push(bat); if (bat <= batLow(d)) a.low++; }
      if (h === 2) a.off++; else if (h === 1) a.drop++;
    }
    return out;
  };
  const planBad = (a) => (!a ? 0 : planBySignal() ? a.weak : PLAN.by === "battery" ? a.low : a.off + a.drop);
  const planAreaText = (a) => {
    const mean = (xs) => Math.round(xs.reduce((sum, x) => sum + x, 0) / xs.length);
    const parts = [];
    if (a && planBySignal()) {
      if (a.lqi.length) parts.push(t("plan.day.avg_lqi", { n: mean(a.lqi) }));
      if (a.dbm.length) parts.push(t("plan.day.avg_dbm", { n: mean(a.dbm) }));
      if (parts.length) parts.push(t("plan.day.weak", { n: a.weak }));
    } else if (a && PLAN.by === "battery") {
      if (a.bat.length) parts.push(t("plan.day.avg_battery", { n: mean(a.bat) }), t("plan.day.low", { n: a.low }));
    } else if (a) {
      if (a.off) parts.push(t("plan.day.n_offline", { n: a.off }));
      if (a.drop) parts.push(t("plan.day.n_dropped", { n: a.drop }));
      if (!parts.length) parts.push(t("plan.day.all_online"));
    }
    return parts.join(" · ") || t("plan.day.no_readings");
  };
  // Picked day next to today, for the areas that had trouble on either.
  const planDayHtml = (floor) => {
    const tl = planTl(), i = PLAN.day, then = planAreaDay(floor, i), now = planAreaDay(floor, PLAN_DAYS), date = planDate(tl.days[i]);
    const areas = [...new Set([...then.keys(), ...now.keys()])].filter((k) => planBad(then.get(k)) || planBad(now.get(k)))
      .sort((a, b) => planBad(then.get(b)) - planBad(then.get(a)) || collator.compare(a, b)).slice(0, 5);
    if (!areas.length) return `<div class="adv"><span class="state-ic" style="color:var(--success)">${ic("check")}</span><div class="text">${th("plan.day.none", { date: esc(date) })}</div></div>`;
    return areas.map((k) => {
      const added = planDevs().filter((d) => floor.positions[d.ieee] && d.area === k && d.type === "Router" && tl.joined?.[d.ieee] >= tl.days[i] + 86400)
        .map((d) => t("plan.day.router_added", { name: planName(d), date: planDate(tl.joined[d.ieee]) }));
      return `<div class="kv pl-then"><div><span>${th("plan.day.area_on", { area: esc(k), date: esc(date) })}</span><b>${esc(planAreaText(then.get(k)))}</b></div>
        <div><span>${th("plan.day.area_today", { area: esc(k) })}</span><b>${esc(planAreaText(now.get(k)))}${added.length ? ` (${esc(listOf(added))})` : ""}</b></div></div>`;
    }).join("");
  };
  const planSpotsHtml = (floor) => (PLAN.day !== null && planTl()
    ? `<div class="card-header">${ic("history")}<div><h2 class="ch">${th("plan.spots_title")}</h2><small>${th("plan.day.spots_sub", { date: esc(planDate(planTl().days[PLAN.day])) })}</small></div></div>${planDayHtml(floor)}`
    : `<div class="card-header">${ic("alert")}<div><h2 class="ch">${th("plan.spots_title")}</h2><small>${th("plan.spots_sub")}</small></div></div>${planWeakHtml(floor)}`);
  const planDayLabel = () => (PLAN.day === null ? t("plan.day.today") : planDate(planTl().days[PLAN.day], true));
  const planSlider = (floor) => {
    if (!floor.image || PLAN.edit || !planTl()) return "";
    const live = PLAN.day === null, label = planDayLabel();
    return `<div class="pl-time"><button class="icon-btn" data-act="plan-play" aria-label="${esc(t(PLAN.play ? "plan.day.pause" : "plan.day.play"))}">${ic(PLAN.play ? "pause" : "play")}</button>
      <input type="range" id="plDay" min="0" max="${PLAN_DAYS}" step="1" value="${live ? PLAN_DAYS : PLAN.day}" aria-label="${esc(t("plan.day.label"))}" aria-valuetext="${esc(label)}">
      <span class="mono" id="plDayLabel">${esc(label)}</span><button class="btn" data-act="plan-today" ${live ? "disabled" : ""}>${th("plan.day.today")}</button></div>
      <p class="pl-hint" id="plDayNote">${PLAN.day !== null ? th(PLAN.by === "health" ? "plan.day.note_health" : "plan.day.note") : ""}</p>`;
  };
  const planDotsHtml = (floor) => planDevs().filter((d) => floor.positions[d.ieee]).map((d) => planDot(d, floor.positions[d.ieee])).join("");
  // ---- Coverage: the plan shaded by the signal estimated between the placed devices (coverage.js).
  // Drawn one canvas pixel per grid cell and stretched by CSS, which smooths it and follows any resize.
  const PLAN_COV = { long: 48, reach: 0.28, least: 3, alpha: 120 };
  // A device's signal now, or on the slider's day, as 0..1 (null: no reading, offline or not joined yet).
  const planCovValue = (d) => {
    if (d.type === "Coordinator") return null;
    const cut = isWifi(d) || d.instance === "zwave" ? dbmCut(d) || [-55, -67, -75] : null, tl = planTl();
    if (PLAN.day !== null && tl) {
      const joined = tl.joined?.[d.ieee];
      if (joined && joined >= tl.days[PLAN.day] + 86400) return null;
      return coverageNorm(tl.devices?.[d.ieee]?.s?.[PLAN.day], cut);
    }
    if (statusOf(d) !== "active") return null;
    return coverageNorm(cut ? rssiOf(d) : lqiOf(d), cut);
  };
  const planCovPoints = (floor) => planDevs().flatMap((d) => {
    const at = floor.positions[d.ieee], value = at ? planCovValue(d) : null;
    return value === null ? [] : [{ x: at[0], y: at[1], value, name: planName(d) }];
  });
  // The caption under the plan and the canvas's text alternative say the same thing.
  const planCovText = (floor) => {
    const pts = planCovPoints(floor), ends = coverageEnds(pts);
    if (pts.length < PLAN_COV.least) return { note: t("plan.cov.need"), label: t("plan.cov.need") };
    const where = t("plan.cov.ends", { strong: ends.strong.name, weak: ends.weak.name });
    return { note: `${t("plan.cov.note")} ${where}`, label: `${t("plan.cov.label")} ${where}` };
  };
  const planCovRgb = (el, token) => {
    const ctx = Object.assign(document.createElement("canvas"), { width: 1, height: 1 }).getContext("2d", { willReadFrequently: true });
    ctx.fillStyle = getComputedStyle(el).getPropertyValue(token).trim() || "#888";
    ctx.fillRect(0, 0, 1, 1);
    return [...ctx.getImageData(0, 0, 1, 1).data.slice(0, 3)];
  };
  const planCovDraw = () => {
    if (PLAN.by !== "coverage") return;
    const floor = planFloor(), canvas = $("#plCov"), img = $("#plStage img");
    if (!floor || !canvas || !img) return;
    const text = planCovText(floor);
    canvas.setAttribute("aria-label", text.label);
    if ($("#plCovNote")) $("#plCovNote").textContent = text.note;
    // The grid follows the image's shape, so wait for the image the first time.
    if (!img.naturalWidth) { img.addEventListener("load", planCovDraw, { once: true }); return; }
    const [cols, rows] = coverageCells(img.naturalWidth, img.naturalHeight, PLAN_COV.long);
    const grid = coverageGrid(planCovPoints(floor), cols, rows, PLAN_COV.reach, PLAN_COV.least);
    // Setting the size also clears what was drawn.
    canvas.width = cols; canvas.height = rows;
    if (!grid) return;
    const ctx = canvas.getContext("2d"), px = ctx.createImageData(cols, rows);
    const [red, amber, green] = ["--error", "--warning", "--success"].map((k) => planCovRgb(canvas, k));
    grid.forEach((line, r) => line.forEach((v, c) => {
      if (v === null) return;
      px.data.set([...coverageColour(v, red, amber, green), PLAN_COV.alpha], (r * cols + c) * 4);
    }));
    ctx.putImageData(px, 0, 0);
  };
  // Moving the slider redraws only what a day changes, so the range input under the finger stays put.
  const planShowDay = () => {
    const floor = planFloor(), stage = $("#plStage");
    if (!floor || !stage || !$("#plDay")) { renderPlan(true); return; }
    stage.querySelectorAll(".pl-dot").forEach((el) => el.remove());
    stage.insertAdjacentHTML("beforeend", planDotsHtml(floor));
    $("#plSpots").innerHTML = planSpotsHtml(floor);
    planCovDraw();
    const range = $("#plDay"), label = planDayLabel();
    range.value = PLAN.day === null ? PLAN_DAYS : PLAN.day;
    range.setAttribute("aria-valuetext", label);
    $("#plDayLabel").textContent = label;
    $('[data-act="plan-today"]').disabled = PLAN.day === null;
    const play = $('[data-act="plan-play"]');
    play.innerHTML = ic(PLAN.play ? "pause" : "play");
    play.setAttribute("aria-label", t(PLAN.play ? "plan.day.pause" : "plan.day.play"));
    $("#plDayNote").innerHTML = PLAN.day !== null ? th(PLAN.by === "health" ? "plan.day.note_health" : "plan.day.note") : "";
    $('[data-act="plan-edit"]').disabled = PLAN.day !== null || !floor.image;
    // What a full redraw would draw now, so the next poll doesn't redraw for nothing.
    PLAN.html = `${netPick()}${subNav("network")}${planHtml()}`;
  };
  const planStop = () => { clearInterval(PLAN.play); PLAN.play = null; };
  const planItem = (d) => `<button type="button" class="pl-item ${planRole(d)}" data-planpick="${esc(d.ieee)}" aria-pressed="${PLAN.sel === d.ieee}"><i></i><span>${esc(planName(d))}<small>${esc([d.area, isWifi(d) ? "Wi-Fi" : netLabel(d.instance)].filter(Boolean).join(" · "))}</small></span></button>`;
  const planSearch = () => `<div class="cm-search"><input class="field" id="plQ" type="search" autocomplete="off" spellcheck="false" value="${esc(PLAN.q)}" placeholder="${esc(t("plan.search"))}" aria-label="${esc(t("plan.search"))}"></div>`;
  // Matches the name, area, source and IEEE address, every word in any order.
  const planList = (unplaced) => {
    const words = PLAN.q.toLowerCase().split(/\s+/).filter(Boolean);
    const hits = words.length ? unplaced.filter((d) => { const hay = [planName(d), d.area, d.ieee, isWifi(d) ? "Wi-Fi" : netLabel(d.instance)].filter(Boolean).join(" ").toLowerCase(); return words.every((w) => hay.includes(w)); }) : unplaced;
    if (!hits.length) return `<p class="pl-hint">${th("plan.search_none")}</p>`;
    return `<div class="pl-list" role="group" aria-label="${esc(t("plan.not_placed", { n: unplaced.length }))}" aria-describedby="plHelp">${hits.map(planItem).join("")}</div>`;
  };
  const planEmpty = () => `<div class="card">${emptyState("map-marker-outline", th("plan.empty_title"), `<p>${th("plan.empty_text")}</p><button class="btn filled" data-act="plan-add">${ic("plus", "s18")}${th("plan.add_floor")}</button>`)}</div>`;
  const planHtml = () => {
    const floors = planFloors(), floor = planFloor();
    if (!floor) return planEmpty();
    const devs = planDevs();
    const placed = devs.filter((d) => floor.positions[d.ieee]);
    const unplaced = devs.filter((d) => !planFloorOf(d.ieee)).sort((a, b) => collator.compare(a.area || "~", b.area || "~") || collator.compare(planName(a), planName(b)));
    const chip = (attr, k, on, label) => `<button class="chip" ${attr}="${esc(k)}" aria-pressed="${on}">${ic("check", "s18")}${label}</button>`;
    const sel = PLAN.edit && PLAN.sel ? state.byIeee.get(PLAN.sel) : null;
    const cover = PLAN.by === "coverage" && floor.image ? planCovText(floor) : null;
    const bar = `<div class="pl-bar"><div class="chips" role="group" aria-label="${esc(t("plan.floor"))}"><span class="muted">${th("plan.floor")}</span>${floors.map((f) => chip("data-planfloor", f.id, f.id === floor.id, esc(f.name))).join("")}${floors.length < (state.data.floorplan?.max_floors || 10) ? `<button class="chip" data-act="plan-add">${th("plan.add_floor")}</button>` : ""}</div>
      <div class="chips" role="group" aria-label="${esc(t("plan.colour_by"))}"><span class="muted">${th("plan.colour_by")}</span>${["signal", "coverage", "health", "battery"].map((k) => chip("data-planby", k, PLAN.by === k, th(`plan.by.${k}`))).join("")}</div>
      <span class="gap"></span><button class="btn ${PLAN.edit ? "filled" : "outlined"}" data-act="plan-edit" aria-pressed="${PLAN.edit}" ${floor.image && PLAN.day === null ? "" : "disabled"}>${ic(PLAN.edit ? "check" : "pencil", "s18")}${th(PLAN.edit ? "plan.done" : "plan.move")}</button></div>`;
    const tools = PLAN.edit ? `<div class="pl-tools"><button class="btn" data-act="plan-rename">${ic("pencil", "s18")}${th("plan.rename")}</button><button class="btn" data-act="plan-image">${ic("refresh", "s18")}${th("plan.replace_image")}</button><button class="btn danger" data-act="plan-delete">${ic("delete", "s18")}${th("plan.delete_floor")}</button>
      ${sel && planFloorOf(sel.ieee) ? `<button class="btn" data-act="plan-unplace">${ic("close", "s18")}${th("plan.unplace", { name: esc(planName(sel)) })}</button>` : ""}</div>` : "";
    const stage = floor.image
      ? `<div class="pl-stage ${PLAN.edit ? "edit" : ""}" id="plStage" data-img="${esc(floor.id)}:${floor.image}" data-alt="${esc(t("plan.image_alt", { name: floor.name }))}">${cover ? `<canvas class="pl-cov" id="plCov" width="1" height="1" role="img" aria-label="${esc(cover.label)}"></canvas>` : ""}${planDotsHtml(floor)}</div>${cover ? `<p class="pl-hint pl-cov-note" id="plCovNote">${esc(cover.note)}</p>` : ""}`
      : `<div class="pl-stage"><div class="pl-noimg"><p>${th("plan.no_image")}</p><button class="btn filled" data-act="plan-image">${th("plan.upload_image")}</button> <button class="btn danger" data-act="plan-delete">${th("plan.delete_floor")}</button></div></div>`;
    const main = `<div class="card"><div class="card-header">${ic("map-marker-outline")}<div><h2 class="ch">${esc(floor.name)}</h2><small>${th("plan.placed", { n: placed.length })} · ${th("plan.unplaced", { n: unplaced.length })}</small></div></div>
      ${tools}${planLegend()}${stage}${planSlider(floor)}${PLAN.edit ? `<p class="pl-hint" id="plHelp">${th("plan.edit_help")}</p>` : ""}</div>`;
    const list = PLAN.edit
      ? `<div class="sub-h">${th("plan.not_placed", { n: unplaced.length })}</div>${unplaced.length ? `${planSearch()}${planList(unplaced)}` : `<p class="pl-hint">${th("plan.all_placed")}</p>`}`
      : unplaced.length && floor.image ? `<div class="adv"><span class="state-ic off">${ic("map-marker-outline")}</span><div class="text"><b>${th("plan.not_placed", { n: unplaced.length })}</b><div class="t2">${esc(unplaced.slice(0, 4).map(planName).join(", "))}${unplaced.length > 4 ? "…" : ""}</div></div><button class="btn" data-act="plan-edit">${th("plan.place")}</button></div>` : "";
    const side = `<div class="card pl-side"><div id="plSpots">${planSpotsHtml(floor)}</div>${list}<p class="pl-hint">${th("plan.hint")}</p></div>`;
    return `${bar}<div class="pl-grid" id="plCard">${main}${side}</div>`;
  };
  // The <img> is kept between redraws: the page redraws on every poll and must not fetch the image again.
  const planImage = (stage) => {
    const key = stage.dataset.img;
    let img = PLAN.imgs.get(key);
    if (!img) {
      PLAN.imgs.clear();
      img = new Image(); img.draggable = false; img.decoding = "async";
      const [id, rev] = key.split(":");
      img.src = `api/floorplan/image?floor=${encodeURIComponent(id)}&v=${encodeURIComponent(rev)}`;
      PLAN.imgs.set(key, img);
    }
    img.alt = stage.dataset.alt;
    stage.prepend(img);
  };
  const renderPlan = (force = false) => {
    if (PLAN.drag && !force) return;
    // A poll must not pull the slider out from under a finger.
    if (!force && PLAN.day !== null && document.activeElement?.id === "plDay") return;
    if (PLAN.sel && !state.byIeee.has(PLAN.sel)) PLAN.sel = null;
    if (PLAN.day !== null && !planTl()) { PLAN.day = null; planStop(); }
    const html = `${netPick()}${subNav("network")}${planHtml()}`;
    if (!force && html === PLAN.html && $("#view .pl-grid, #view .empty")) { planFetchTl(); return; }
    const caret = document.activeElement?.id === "plQ" ? [document.activeElement.selectionStart, document.activeElement.selectionEnd] : null;
    const focus = caret ? "#plQ" : document.activeElement?.id === "plDay" ? "#plDay" : document.activeElement?.dataset?.plandot ? `[data-plandot="${CSS.escape(document.activeElement.dataset.plandot)}"]` : document.activeElement?.dataset?.planpick ? `[data-planpick="${CSS.escape(document.activeElement.dataset.planpick)}"]` : null;
    PLAN.html = html;
    $("#view").innerHTML = html;
    const stage = $("#plStage");
    if (stage) planImage(stage);
    planCovDraw();
    if (focus) $(focus)?.focus({ preventScroll: true });
    if (caret) $("#plQ")?.setSelectionRange(...caret);
    planFetchTl();
  };
  const planFail = (err) => { snack(err.message, ERR_MS); load(true); };
  // Shown at once, saved behind: a drag must not wait for the app's answer.
  const planPlace = (ieee, x, y, save = true) => {
    const floor = planFloor();
    if (!floor || !state.byIeee.has(ieee)) return;
    const at = [Math.min(1, Math.max(0, x)), Math.min(1, Math.max(0, y))].map((v) => Math.round(v * 10000) / 10000);
    planFloors().forEach((f) => { delete f.positions[ieee]; });
    floor.positions[ieee] = at;
    PLAN.sel = ieee;
    renderPlan(true);
    if (save) api("api/floorplan/place", { id: floor.id, ieee, x: at[0], y: at[1] }).catch(planFail);
  };
  const planUnplace = (ieee) => {
    if (!planFloorOf(ieee)) return;
    planFloors().forEach((f) => { delete f.positions[ieee]; });
    renderPlan(true);
    $(`[data-planpick="${CSS.escape(ieee)}"]`)?.focus({ preventScroll: true });
    api("api/floorplan/unplace", { ieee }).catch(planFail);
  };
  const planPoint = (e) => { const r = $("#plStage").getBoundingClientRect(); return [(e.clientX - r.left) / r.width, (e.clientY - r.top) / r.height]; };
  const planFile = (file) => new Promise((resolve, reject) => {
    const max = state.data.floorplan?.max_image_bytes || 5000000;
    if (!file) { reject(new Error(t("plan.err_no_file"))); return; }
    if (!["image/png", "image/jpeg", "image/webp"].includes(file.type)) { reject(new Error(t("plan.err_type"))); return; }
    if (file.size > max) { reject(new Error(t("plan.err_size", { n: Math.round(max / 1000000) }))); return; }
    const reader = new FileReader();
    reader.onerror = () => reject(new Error(t("plan.err_read")));
    reader.onload = () => resolve(String(reader.result).split(",", 2)[1] || "");
    reader.readAsDataURL(file);
  });
  const planFileField = () => `<label class="pl-file">${th("plan.image_label")}<input type="file" id="plFile" accept="image/png,image/jpeg,image/webp"></label><p class="field-hint">${th("plan.image_hint", { n: Math.round((state.data.floorplan?.max_image_bytes || 5000000) / 1000000) })}</p>`;
  const planDone = async (msg) => { await load(true); renderPlan(true); snack(msg); };
  const planActions = {
    "plan-edit": () => { if (PLAN.day !== null) return; PLAN.edit = !PLAN.edit; PLAN.sel = null; renderPlan(true); $('[data-act="plan-edit"]')?.focus({ preventScroll: true }); },
    async "plan-add"() {
      const ok = await confirmDialog({ title: t("plan.add_floor"), ok: t("common.save"), filled: true,
        html: `<p>${th("plan.add_text")}</p><label>${th("plan.name_label")}<input class="field" id="plName" maxlength="40" autocomplete="off" placeholder="${esc(t("plan.name_placeholder"))}"></label>${planFileField()}` });
      if (!ok) return;
      try {
        const data = await planFile($("#plFile")?.files?.[0]);
        const r = await api("api/floorplan/floor", { name: $("#plName")?.value || "" });
        PLAN.floor = r.floor.id; store.set("z2mt.planFloor", PLAN.floor);
        try { await api("api/floorplan/image", { id: r.floor.id, data }); } catch (err) { await load(true); renderPlan(true); snack(err.message, ERR_MS); return; }
        PLAN.edit = true;
        await planDone(t("plan.added"));
      } catch (err) { snack(err.message, ERR_MS); }
    },
    async "plan-rename"() {
      const floor = planFloor();
      if (!floor) return;
      const ok = await confirmDialog({ title: t("plan.rename"), ok: t("common.save"), filled: true, html: `<label>${th("plan.name_label")}<input class="field" id="plName" maxlength="40" autocomplete="off" value="${esc(floor.name)}"></label>` });
      if (!ok) return;
      try { await api("api/floorplan/floor", { id: floor.id, name: $("#plName")?.value || "" }); await planDone(t("common.saved")); } catch (err) { snack(err.message, ERR_MS); }
    },
    async "plan-image"() {
      const floor = planFloor();
      if (!floor) return;
      const ok = await confirmDialog({ title: t(floor.image ? "plan.replace_image" : "plan.upload_image"), ok: t("common.save"), filled: true, html: `<p>${th(floor.image ? "plan.replace_text" : "plan.upload_text")}</p>${planFileField()}` });
      if (!ok) return;
      try { await api("api/floorplan/image", { id: floor.id, data: await planFile($("#plFile")?.files?.[0]) }); await planDone(t("common.saved")); } catch (err) { snack(err.message, ERR_MS); }
    },
    async "plan-delete"() {
      const floor = planFloor();
      if (!floor) return;
      const ok = await confirmDialog({ title: t("plan.delete_title", { name: floor.name }), ok: t("plan.delete_floor"), danger: true, html: `<p>${th("plan.delete_text", { n: Object.keys(floor.positions).length })}</p>` });
      if (!ok) return;
      try { await api("api/floorplan/floor/remove", { id: floor.id }); PLAN.edit = false; PLAN.sel = null; await planDone(t("plan.deleted")); } catch (err) { snack(err.message, ERR_MS); }
    },
    "plan-unplace": () => { if (PLAN.sel) planUnplace(PLAN.sel); },
    // Play from 30 days ago (or the picked day) one day about every 0.7 s, and stop at today.
    "plan-play"() {
      if (PLAN.play) { planStop(); planShowDay(); return; }
      if (PLAN.day === null) PLAN.day = 0;
      PLAN.play = setInterval(() => {
        if (!onPlan() || !planTl()) { planStop(); return; }
        PLAN.day = PLAN.day + 1 >= PLAN_DAYS ? null : PLAN.day + 1;
        if (PLAN.day === null) planStop();
        planShowDay();
      }, 700);
      planShowDay();
    },
    "plan-today": () => { planStop(); PLAN.day = null; planShowDay(); $("#plDay")?.focus({ preventScroll: true }); },
  };
  document.addEventListener("input", (e) => {
    if (e.target.id === "plQ" && onPlan()) { PLAN.q = e.target.value; renderPlan(true); return; }
    if (e.target.id !== "plDay" || !onPlan() || !planTl()) return;
    planStop();
    const v = Number(e.target.value);
    PLAN.day = v >= PLAN_DAYS ? null : v;
    planShowDay();
  });
  const onPlan = () => state.view === "network" && state.sub.network === "plan";
  document.addEventListener("click", (e) => {
    if (!onPlan() || !e.target.closest?.("#view")) return;
    const act = e.target.closest("[data-act^='plan-']");
    if (act && planActions[act.dataset.act]) { e.preventDefault(); e.stopPropagation(); planActions[act.dataset.act](act); return; }
    const fl = e.target.closest("[data-planfloor]");
    if (fl) { PLAN.floor = fl.dataset.planfloor; store.set("z2mt.planFloor", PLAN.floor); PLAN.sel = null; PLAN.day = null; planStop(); renderPlan(true); $(`[data-planfloor="${CSS.escape(PLAN.floor)}"]`)?.focus({ preventScroll: true }); return; }
    const by = e.target.closest("[data-planby]");
    if (by) { PLAN.by = by.dataset.planby; store.set("z2mt.planBy", PLAN.by); renderPlan(true); $(`[data-planby="${PLAN.by}"]`)?.focus({ preventScroll: true }); return; }
    if (PLAN.dragged) { PLAN.dragged = false; return; }
    const dot = e.target.closest("[data-plandot]");
    if (dot) { if (!PLAN.edit) openDevice(dot.dataset.plandot); else { PLAN.sel = dot.dataset.plandot; renderPlan(true); } return; }
    const item = e.target.closest("[data-planpick]");
    if (item) { PLAN.sel = PLAN.sel === item.dataset.planpick ? null : item.dataset.planpick; renderPlan(true); return; }
    // Tap a device, then tap its spot.
    if (PLAN.edit && PLAN.sel && e.target.closest("#plStage")) { const [x, y] = planPoint(e); planPlace(PLAN.sel, x, y); }
  }, true);
  // Dragging: a dot on the plan with any pointer; a device out of the list with a mouse or pen
  // (a finger scrolls the list, so touch uses tap, then tap).
  document.addEventListener("pointerdown", (e) => {
    if (!onPlan() || !PLAN.edit || e.button > 0 || PLAN.drag) return;
    const dot = e.target.closest?.("#plStage [data-plandot]"), item = dot ? null : e.target.closest?.("[data-planpick]");
    if (dot) PLAN.drag = { ieee: dot.dataset.plandot, el: dot, id: e.pointerId, x: e.clientX, y: e.clientY, moved: false };
    else if (item && e.pointerType !== "touch" && $("#plStage")) PLAN.drag = { ieee: item.dataset.planpick, el: null, id: e.pointerId, x: e.clientX, y: e.clientY, moved: false, list: true };
  });
  document.addEventListener("pointermove", (e) => {
    const g = PLAN.drag;
    if (!g || e.pointerId !== g.id) return;
    if (!g.moved && Math.hypot(e.clientX - g.x, e.clientY - g.y) < 6) return;
    g.moved = true;
    e.preventDefault();
    if (g.list) {
      if (!g.el) { g.el = document.createElement("div"); g.el.className = "pl-ghost"; document.body.append(g.el); }
      g.el.style.left = `${e.clientX}px`; g.el.style.top = `${e.clientY}px`;
      return;
    }
    const [x, y] = planPoint(e).map((v) => Math.min(1, Math.max(0, v)));
    g.el.classList.add("dragging");
    g.el.style.left = `${x * 100}%`; g.el.style.top = `${y * 100}%`;
    g.at = [x, y];
  });
  const planDrop = (e) => {
    const g = PLAN.drag;
    if (!g || e.pointerId !== g.id) return;
    PLAN.drag = null;
    if (g.list) g.el?.remove();
    if (!g.moved) return;
    // The click that follows a drag is not a tap.
    PLAN.dragged = true; setTimeout(() => { PLAN.dragged = false; }, 0);
    if (e.type === "pointercancel") { renderPlan(true); return; }
    if (g.list) { const [x, y] = planPoint(e); if (x >= 0 && x <= 1 && y >= 0 && y <= 1) planPlace(g.ieee, x, y); return; }
    if (g.at) planPlace(g.ieee, g.at[0], g.at[1]);
  };
  document.addEventListener("pointerup", planDrop);
  document.addEventListener("pointercancel", planDrop);
  // Keyboard: Enter on a device in the list puts it in the middle; the arrow keys move a placed one
  // (Shift for bigger steps); Delete takes it off the plan.
  document.addEventListener("keydown", (e) => {
    if (!onPlan() || !PLAN.edit || e.altKey || e.ctrlKey || e.metaKey) return;
    const item = e.target.closest?.("[data-planpick]"), dot = e.target.closest?.("#plStage [data-plandot]");
    if (item && e.key === "Enter") {
      e.preventDefault();
      planPlace(item.dataset.planpick, 0.5, 0.5);
      $(`[data-plandot="${CSS.escape(item.dataset.planpick)}"]`)?.focus({ preventScroll: true });
      return;
    }
    if (!dot) return;
    const ieee = dot.dataset.plandot, at = planFloor()?.positions[ieee];
    const step = e.shiftKey ? 0.05 : 0.01;
    const move = { ArrowLeft: [-step, 0], ArrowRight: [step, 0], ArrowUp: [0, -step], ArrowDown: [0, step] }[e.key];
    if (move && at) {
      e.preventDefault();
      planPlace(ieee, at[0] + move[0], at[1] + move[1], false);
      $(`[data-plandot="${CSS.escape(ieee)}"]`)?.focus({ preventScroll: true });
      // One save once the keys rest, not one per step.
      clearTimeout(PLAN.nudge);
      PLAN.nudge = setTimeout(() => { const f = planFloorOf(ieee), p = f?.positions[ieee]; if (p) api("api/floorplan/place", { id: f.id, ieee, x: p[0], y: p[1] }).catch(planFail); }, 500);
    } else if (e.key === "Delete" || e.key === "Backspace") { e.preventDefault(); planUnplace(ieee); }
  });

  // Matter's Thread side (state.data.thread, built by thread.py): the Thread networks, the border routers
  // and the devices no Thread network could be read for. Shown on Network with the Matter network picked.
  const netIsMatter = () => {
    const p = pickedNet(), only = state.data?.instances?.length === 1 ? state.data.instances[0] : null;
    return (p && p !== "all" ? p : only) === "matter";
  };
  const threadCaption = () => {
    const nets = (state.data.thread?.networks || []).filter((n) => n.devices.length);
    return nets.length ? `<p class="tnote">${esc(t("thread.map_caption", { n: nets.length, names: listOf(nets.map((n) => `${n.name} (${n.devices.length})`)) }))}</p>` : "";
  };
  // The Matter map's empty text: it fills only from the Matter server's Thread links, never from a routing scan.
  const matterMapEmptyText = () => {
    const v = state.data.thread;
    if (!v) return th("map.no_data_text_matter");
    if (!v.topology) return th("map.no_data_text_matter_no_topology");
    const offThread = v.no_link_data || [];
    const wifiOnly = offThread.length && offThread.every((x) => x.reason === "wifi" || x.reason === "ethernet");
    if (wifiOnly && !(v.networks || []).some((n) => n.devices.length)) return th("map.no_data_text_matter_wifi");
    if ((v.networks || []).some((n) => n.devices.length)) return th("map.no_data_text_matter_border_router_only");
    return th("map.no_data_text_matter");
  };
  const threadCard = () => {
    const v = state.data.thread;
    if (!v) return subEmpty("sitemap", "thread");
    const chip = (ieee) => { const d = state.byIeee.get(ieee); return `<a href="#${esc(ieee)}" data-open="${esc(ieee)}" style="--c:var(--${d && d.availability === "offline" ? "error" : "disabled"})">${esc((d && nameOf(d)) || ieee)}</a>`; };
    const used = v.networks.filter((n) => n.devices.length);
    // The two checks' own text, so the card and Health say the same thing.
    const notes = (state.data.issues || []).filter((i) => i.instance === "matter" && (i.kind === "thread_split" || i.kind === "thread_mesh_pieces" || i.kind === "thread_single_border_router"))
      .map((i) => `<div class="alert" style="--a:var(--${i.severity === "warning" ? "warning" : "info"})">${ic(i.severity === "warning" ? "alert" : "information-outline")}<div class="body"><b>${esc(issueTitle(i))}</b> ${esc(issueDetail(i))}</div></div>`).join("");
    // One line when Home Assistant's Thread integration gave no border router list, or the Matter server no topology.
    const soft = !v.topology ? th("thread.no_topology") : v.integration === "missing" ? th("thread.no_integration") : v.integration === "error" ? th("thread.integration_error") : "";
    const netRows = v.networks.map((n) => {
      const facts = [n.channel != null ? t("nets.channel", { n: n.channel }) : null, t("thread.devices_n", { n: n.devices.length }), v.routers_listed || n.border_routers ? t("thread.brs_n", { n: n.border_routers }) : null, n.preferred ? t("thread.preferred") : null].filter(Boolean);
      return `<div class="row${n.devices.length ? " has-members" : " compact"}"><span class="state-ic">${ic("sitemap", n.devices.length ? "" : "s18")}</span>
        <div class="text"><div class="t1">${esc(n.name)}</div><div class="t2">${esc(facts.join(" · "))}</div></div></div>${n.devices.length ? `<div class="members">${n.devices.map(chip).join("")}</div>` : ""}`;
    }).join("");
    const brRows = v.border_routers.map((r) => {
      const net = v.networks.find((n) => n.id === r.network);
      const facts = [[r.vendor, r.model].filter(Boolean).join(" "), r.unconfigured ? t("thread.unconfigured") : net ? net.name : r.network_name].filter(Boolean);
      const name = esc(r.name || t("thread.border_router"));
      // Grey unless it is a fault: only a border router that has gone gets a colour.
      const pill = r.online === true ? `<span class="pill">${th("thread.online")}</span>` : r.online === false ? `<span class="pill warn">${th("thread.not_seen")}</span>` : "";
      return `<div class="row"><span class="state-ic${r.online === false ? " warn" : ""}">${ic("router-wireless")}</span>
        <div class="text"><div class="t1">${r.ieee ? `<button type="button" class="ib-link open-btn" data-open="${esc(r.ieee)}">${name}</button>` : name}</div><div class="t2">${esc(facts.join(" · "))}</div></div>${pill}</div>`;
    }).join("");
    const reasons = { wifi: t("thread.reason_wifi"), ethernet: t("thread.reason_ethernet") };
    const quiet = v.no_link_data.filter((x) => state.byIeee.get(x.ieee)?.status !== "removed");
    const noLink = quiet.length ? `<div class="card"><div class="card-header">${ic("help-circle-outline")}<div><h2 class="ch">${th("thread.no_link_title")}</h2><small>${th("thread.no_link_sub", { n: quiet.length })}</small></div></div>
      <div class="members">${quiet.map((x) => { const d = state.byIeee.get(x.ieee); return `<a href="#${esc(x.ieee)}" data-open="${esc(x.ieee)}" style="--c:var(--disabled)">${esc((d && nameOf(d)) || x.ieee)}${reasons[x.reason] ? ` · ${esc(reasons[x.reason])}` : ""}</a>`; }).join("")}</div></div>` : "";
    return `${notes || soft ? `<div class="nets-warn" style="padding:0">${notes}${soft ? `<div class="alert" style="--a:var(--info)">${ic("information-outline")}<div class="body">${soft}</div></div>` : ""}</div>` : ""}
      <div class="card"><div class="card-header">${ic("sitemap")}<div><h2 class="ch">${term("thread", th("thread.networks_title"))}</h2><small>${th("thread.networks_sub", { n: used.length, devices: used.reduce((a, n) => a + n.devices.length, 0) })}</small></div></div>
        ${netRows || emptyState("sitemap", th("thread.no_networks"), `<p>${th("thread.no_networks_text")}</p>`)}</div>
      <div class="card"><div class="card-header">${ic("router-wireless")}<div><h2 class="ch">${term("border_router", th("thread.brs_title"))}</h2><small>${th("thread.brs_sub")}</small></div></div>
        ${brRows || `<p class="tnote">${th(v.routers_listed ? "thread.no_brs" : "thread.no_brs_unknown")}</p>`}</div>
      ${noLink}`;
  };
  const renderNetwork = () => {
    if (state.sub.network === "plan") { renderPlan(); return; }
    if (netIsWifi()) state.sub.network = "signal";
    else if (state.sub.network === "signal") state.sub.network = "map";
    if (state.sub.network === "thread" && !netIsMatter()) state.sub.network = "map";
    const k = state.sub.network;
    if (pickedNet() === "all") { $("#view").innerHTML = `${netPick()}${allNetsCard()}`; return; }
    if (k === "signal") { $("#view").innerHTML = `${netPick()}${subNav("network")}${listNet() === "zwave" ? zwaveNodesCard() : listNet() === "bluetooth" ? btReceiversCard() + btDevicesCard() : wifiSignalCard()}`; return; }
    if (k === "map") { renderMap(); return; }
    const body = k === "coordinator" ? coordinatorsCard()
      : k === "broker" ? brokerCard() + retainedCard() + (leftoverCard() || leftoverNone())
      : k === "radio" ? radioCard() || subEmpty("signal", "radio")
      : k === "thread" ? threadCard()
      : k === "bindings" ? bindingsCard()
      : groupsCard() || subEmpty("lightbulb", "groups");
    $("#view").innerHTML = `${netPick()}${subNav("network")}${body}`;
  };
