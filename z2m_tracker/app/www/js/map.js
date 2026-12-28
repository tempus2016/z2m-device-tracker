// Shepherd sidebar script, part 6 of 12 (map): network map, what-if, router placement, floor-plan layout.
// Plain scripts with no build step: they share one global scope. lazy.js loads this one on demand.
"use strict";
  // ------------------------------------------------------------ network map
  // Interactive force-directed map (drag dots, pan, zoom) plus advice from the routing scan.
  const MAP = { sims: {}, sel: {}, allLinks: store.get("z2mt.mapAll") === "1", rendered: null, hist: {}, scanSel: {}, cmpSel: {}, opts: {},
    filter: new Set((store.get("z2mt.mapFilter") || "").split(",").filter((x) => ["coord", "router", "end", "attention"].includes(x))),
    // Device names on the map: "all", "routers" (coordinator and routers only) or "off". Hover, focus and selection still show a name.
    names: ["routers", "off"].includes(store.get("z2mt.mapNames")) ? store.get("z2mt.mapNames") : "all",
    // Floor plan link lines: "off", "problems" (weak links and links to another floor) or "all".
    links: ["off", "all"].includes(store.get("z2mt.mapLinks")) ? store.get("z2mt.mapLinks") : "problems" };
  // Legend groups double as filters. Each device falls in exactly one group, matching its dot colour.
  const MAP_GROUPS = [["coord", "map.coordinator", "var(--text)"], ["router", "map.router", "var(--primary)"], ["end", "map.battery_device", "var(--state-icon)"], ["attention", "map.needs_attention", "var(--warning)"]];
  const mapGroup = (d) => (d.type === "Coordinator" ? "coord" : !["active", "offduty"].includes(statusOf(d)) || warnings(d).length ? "attention" : d.type === "Router" ? "router" : "end");
  const mapLegend = (bt, devs) => {
    const n = {}; devs.forEach((d) => { const g = mapGroup(d); n[g] = (n[g] || 0) + 1; });
    const on = MAP.filter.size > 0;
    return `<div class="map-legend" role="group" aria-label="${esc(t("map.filter_aria"))}">${MAP_GROUPS.map(([k, label, col]) => `<button class="lg" data-mapfilter="${k}" aria-pressed="${MAP.filter.has(k)}" title="${esc(t(MAP.filter.has(k) ? "map.filter_stop" : on ? "map.filter_also" : "map.filter_only"))}"><i style="background:${col}"></i>${th(bt === "matter" && k === "coord" ? "thread.border_router" : bt === "matter" && k === "end" ? "plan.end_device" : label)}<span class="n">${n[k] || 0}</span></button>${termIcon(k === "coord" ? (bt === "matter" ? "border_router" : "coordinator") : k === "router" ? "router" : k === "end" && bt === "matter" ? "end_device" : "")}`).join("")}${on ? `<button class="btn" data-mapfilter="">${ic("close", "s18")}${th("map.show_all")}</button>` : ""}</div>`;
  };
  const loadScanHistory = async (bt) => { if (MAP.hist[bt]) return; try { MAP.hist[bt] = (await api(`api/scans?net=${encodeURIComponent(bt)}`)).scans || []; } catch (e) { MAP.hist[bt] = []; } };
  const mapDiff = (bt) => {
    if (!MAP.cmpSel[bt]) return null;
    const hist = MAP.hist[bt] || [];
    const now = MAP.scanSel[bt] ? scanRecord(bt, MAP.scanSel[bt]) : hist[hist.length - 1];
    const old = scanRecord(bt, MAP.cmpSel[bt]);
    if (!now || !old) return null;
    const moved = [], better = [], worse = [];
    Object.entries(now.parents).forEach(([dev, [p, q]]) => {
      const was = old.parents[dev];
      if (!was) return;
      if (was[0] !== p) moved.push({ dev, from: was[0], to: p, oldQ: was[1], newQ: q });
      else if (q !== null && was[1] !== null && q - was[1] >= 25) better.push({ dev, p, oldQ: was[1], newQ: q });
      else if (q !== null && was[1] !== null && was[1] - q >= 25) worse.push({ dev, p, oldQ: was[1], newQ: q });
    });
    const status = {};
    moved.forEach((m) => (status[[m.dev, m.to].sort().join("|")] = "moved"));
    better.forEach((m) => (status[[m.dev, m.p].sort().join("|")] = "better"));
    worse.forEach((m) => (status[[m.dev, m.p].sort().join("|")] = "worse"));
    return { moved, better, worse, status, oldAt: old.at, nowAt: now.at };
  };
  // Scan after a change: the last scan the app ran by itself after the mesh changed (networkmap[bt].after_change),
  // shown for three days as the first row of the network's map card.
  const AFTER_CHANGE_DAYS = 3;
  const afterChangeRow = (bt) => {
    const a = state.data.networkmap?.[bt]?.after_change;
    const age = a ? ago(a.at) : null;
    if (!a || age === null || age > AFTER_CHANGE_DAYS * 86400) return "";
    let cause = tx(`scanchange.cause.${a.kind}`, { name: a.name }, a.name);
    if (a.more) cause = t("scanchange.more", { cause, n: a.more });
    const parts = [];
    if (a.moved) parts.push(t("scanchange.moved", { n: a.moved }));
    if (a.no_route_count) {
      let names = listOf(a.no_route || []);
      const extra = a.no_route_count - (a.no_route || []).length;
      if (extra > 0) names = t("scanchange.names_more", { names, n: extra });
      parts.push(t("scanchange.no_route", { n: a.no_route_count, names }));
    }
    const line = a.first ? t("scanchange.first") : parts.length ? `${parts.join(", ")}.` : t("scanchange.nothing");
    const bad = a.no_route_count > 0;
    return `<div class="advice"><div class="adv"><span class="state-ic ${bad ? "warn" : ""}">${ic("sitemap")}</span>
      <div class="text"><b>${esc(t("scanchange.title", { cause }))}</b><br>${esc(line)} <span class="muted">${esc(relTime(a.at, true))}</span></div>
      ${a.before ? `<button class="btn" data-act="scan-change" data-net="${esc(bt)}">${th("scanchange.button")}</button>` : ""}</div></div>`;
  };
  const lqiCol = (q) => (q === null || q === undefined ? "var(--disabled)" : q >= 100 ? "var(--success)" : q >= 50 ? "var(--warning)" : "var(--error)");
  const mapNodeCol = (d) => { if (d.hub) return d.hub.online === false ? "var(--error)" : "var(--text)"; if (d.type === "Coordinator") return "var(--text)"; const st = statusOf(d); return st !== "active" ? "var(--error)" : warnings(d).length ? "var(--warning)" : d.type === "Router" ? "var(--primary)" : "var(--state-icon)"; };

  const scanRecord = (bt, at) => (MAP.hist[bt] || []).find((x) => x.at === at) || null;
  // Matter: each border router as a hub, joined to the devices the Matter server says talk to it
  // (state.data.thread.links, from thread.py). Only on the live map: a scan stores links between two
  // tracked devices only, so older scans, comparisons, what-if and the floor plan never see a hub.
  const BR_PREFIX = "br:";
  // End devices a Thread router takes before it turns new ones away (OpenThread's default).
  const THREAD_CHILDREN = 10;
  const hubNode = (r) => ({ ieee: BR_PREFIX + r.id, type: "Coordinator", hub: r, friendly_name: r.name || t("thread.border_router"), status: "active", availability: r.online === false ? "offline" : "online" });
  const hubFor = (bt, ieee) => {
    if (bt !== "matter" || !ieee?.startsWith(BR_PREFIX)) return null;
    const r = (state.data.thread?.border_routers || []).find((x) => BR_PREFIX + x.id === ieee);
    return r ? hubNode(r) : null;
  };
  const nodeType = (d) => (d.hub ? t("thread.border_router") : typeLabel(d.type));
  const matterHubs = (devs, ids, links) => {
    const v = state.data.thread;
    if (!v?.links?.length) return;
    const rows = new Map((v.border_routers || []).map((r) => [r.id, r]));
    const add = (d) => { if (!ids.has(d.ieee)) { ids.add(d.ieee); devs.push(d); } };
    v.links.forEach((l) => {
      const d = state.byIeee.get(l.ieee), r = rows.get(l.router);
      if (!d || d.instance !== "matter" || d.status === "removed" || !r) return;
      // A border router that is also a tracked Matter device is drawn as that device.
      const own = r.ieee ? state.byIeee.get(r.ieee) : null;
      const hub = own && own.status !== "removed" ? own : hubNode(r);
      if (hub.ieee === d.ieee) return;
      add(d);
      add(hub);
      const key = [d.ieee, hub.ieee].sort().join("|");
      const prev = links.get(key);
      if (!prev) links.set(key, { a: d.ieee, b: hub.ieee, lqi: l.lqi, parent: true });
      else if ((l.lqi || 0) > (prev.lqi || 0)) prev.lqi = l.lqi;
    });
  };
  const mapGraph = (bt, hubs = false) => {
    if (pbReady(bt)) return pbGraph(bt);
    const rec = MAP.scanSel[bt] ? scanRecord(bt, MAP.scanSel[bt]) : null;
    if (rec) {
      const ids = new Set([...Object.keys(rec.parents), ...Object.values(rec.parents).map((p) => p[0]), ...rec.links.flatMap((l) => [l[0], l[1]])]);
      const devs = state.data.devices.filter((d) => ids.has(d.ieee) || (d.instance === bt && d.type === "Coordinator"));
      const links = [...Object.entries(rec.parents).map(([c, p]) => ({ a: c, b: p[0], lqi: p[1], parent: true })), ...rec.links.map((l) => ({ a: l[0], b: l[1], lqi: l[2], parent: false }))];
      return { devs, links, historic: true };
    }
    const devs = state.data.devices.filter((d) => d.instance === bt && d.status !== "removed" && (d.routing || d.type === "Coordinator"));
    const ids = new Set(devs.map((d) => d.ieee));
    const links = new Map();
    devs.forEach((d) => {
      const r = d.routing;
      if (!r) return;
      if (r.parent && ids.has(r.parent.ieee)) {
        links.set([d.ieee, r.parent.ieee].sort().join("|"), { a: d.ieee, b: r.parent.ieee, lqi: r.parent.lqi, parent: true });
      }
      if (d.type === "Router") {
        (r.neighbours || []).forEach((n) => {
          const other = state.byIeee.get(n.ieee);
          if (!ids.has(n.ieee) || !other || other.type === "EndDevice") return;
          const key = [d.ieee, n.ieee].sort().join("|");
          const prev = links.get(key);
          if (!prev) links.set(key, { a: d.ieee, b: n.ieee, lqi: n.lqi, parent: false });
          else if (!prev.parent && (n.lqi || 0) > (prev.lqi || 0)) prev.lqi = n.lqi;
        });
      }
    });
    if (hubs && bt === "matter") matterHubs(devs, ids, links);
    return { devs, links: [...links.values()] };
  };

  const mapAdvice = (bt) => {
    const devs = visible().filter((d) => d.instance === bt && d.status !== "removed");
    const coord = state.data.devices.find((d) => d.instance === bt && d.type === "Coordinator");
    const scanned = devs.filter((d) => d.routing);
    if (!scanned.length) return [];
    const name = (ieee) => nameOf(state.byIeee.get(ieee)) || ieee;
    const link = (ieee) => `<a href="#${esc(ieee)}" data-mapsel="${esc(ieee)}" data-net="${esc(bt)}">${esc(name(ieee))}</a>`;
    const out = [];
    const routers = devs.filter((d) => d.type === "Router" && statusOf(d) === "active");
    const ends = devs.filter((d) => d.type === "EndDevice");

    // 1. weak parent link where a better router can hear the device
    ends.forEach((d) => {
      const p = d.routing?.parent;
      if (!p || p.lqi === null || p.lqi === undefined || p.lqi >= 60) return;
      const better = (d.routing.neighbours || []).filter((n) => n.ieee !== p.ieee && state.byIeee.get(n.ieee)?.type === "Router" && (n.lqi || 0) >= Math.max(80, p.lqi + 40)).sort((a, b) => b.lqi - a.lqi)[0];
      if (better) {
        out.push({ sev: 2, icon: "swap-horizontal", text: th("advice.better_router", { device: link(d.ieee), parent: link(p.ieee), lqi: esc(p.lqi), better: link(better.ieee), better_lqi: esc(better.lqi), name: esc(name(d.ieee)), better_name: esc(name(better.ieee)) }) });
      } else {
        const alt = suggestRouter(d);
        const where = state.byIeee.get(p.ieee)?.area;
        const inArea = (ieee, area) => (area ? th("advice.in_area", { name: link(ieee), area: esc(area) }) : link(ieee));
        const weak = th("advice.weak_link", { device: inArea(d.ieee, d.area), parent: inArea(p.ieee, where), lqi: esc(p.lqi) });
        out.push(alt
          ? { sev: 2, icon: "swap-horizontal", text: `${weak} ${th("advice.same_room_router", { router: link(alt.ieee) })}`,
              action: `<button class="btn" data-act="move" data-ieee="${esc(d.ieee)}" data-via="${esc(alt.ieee)}">${th("advice.move")}</button>` }
          : { sev: 2, icon: "router-wireless", text: `${weak} ${d.area ? th("advice.no_router_in", { area: esc(d.area) }) : th("advice.no_router_room")}` });
      }
    });

    // 2. routers whose best link is weak
    routers.forEach((d) => {
      const best = Math.max(0, ...(d.routing?.neighbours || []).filter((n) => state.byIeee.get(n.ieee)?.type !== "EndDevice").map((n) => n.lqi || 0));
      if (d.routing && best < 50) out.push({ sev: 2, icon: "lan-disconnect", text: th("advice.weak_router", { router: d.area ? th("advice.in_area", { name: link(d.ieee), area: esc(d.area) }) : link(d.ieee), lqi: best }) });
    });

    // 3. overloaded parents. A Thread router takes about 10 children (OpenThread's default), and one that is
    // full turns new or moving end devices away, so Thread counts from 10; Zigbee above 10 (12 for the coordinator).
    const kids = {};
    ends.forEach((d) => { const p = d.routing?.parent?.ieee; if (p) kids[p] = (kids[p] || 0) + 1; });
    Object.entries(kids).forEach(([p, n]) => {
      const isCoord = coord && p === coord.ieee;
      if (bt === "matter") { if (n >= THREAD_CHILDREN) out.push({ sev: 2, icon: "sitemap", text: th("advice.thread_full", { router: link(p), n }) }); }
      else if ((isCoord && n > 12) || (!isCoord && n > 10)) out.push({ sev: 1, icon: "sitemap", text: th("advice.overloaded", { router: isCoord ? th("advice.the_coordinator") : link(p), n }) });
    });

    // 4. rooms with battery devices but no router. Matter calls every Thread device that isn't a
    // router an end device, mains bulbs included, so there only a battery reading counts.
    const matter = bt === "matter";
    const areas = Object.create(null);
    devs.forEach((d) => { if (!d.area) return; const a = (areas[d.area] ||= { routers: 0, ends: [], weak: 0 }); if (d.type === "Router" && statusOf(d) === "active") a.routers++; if (d.type === "EndDevice" && (!matter || d.power_source === "Battery")) { a.ends.push(d); if ((d.routing?.parent?.lqi ?? 255) < 80) a.weak++; } });
    Object.entries(areas).forEach(([area, a]) => {
      if (!a.routers && a.ends.length >= 2) out.push({ sev: a.weak ? 2 : 1, icon: "power-plug", text: th(matter ? "advice.room_no_router_thread" : a.weak ? "advice.room_no_router_weak" : "advice.room_no_router", { area: esc(area), n: a.ends.length, weak: a.weak }) });
    });

    // 5. single points of failure (computed by the app from the latest scan)
    (state.data.single_points?.[bt] || []).forEach((p) => {
      const names = p.routers.slice(0, 5).map((r) => link(r.ieee)).join(", ") + (p.routers.length > 5 ? "…" : "");
      out.push({ sev: p.routers.length + p.devices >= 3 ? 2 : 1, icon: "router-wireless",
        text: [th("advice.spof", { router: link(p.ieee), n: p.routers.length, names }) + (p.devices ? th("advice.spof_devices", { n: p.devices }) : "") + ".", p.children ? th("advice.spof_children", { n: p.children }) : "", th("advice.spof_fix")].filter(Boolean).join(" ") });
    });

    // 6. devices missing from the scan. Matter: only devices on a Thread network (Wi-Fi, Ethernet and
    // bridged devices never have routing data).
    const nets = matter ? state.data.thread?.networks : null;
    const onThread = nets ? new Set(nets.flatMap((n) => n.devices || [])) : null;
    const missing = devs.filter((d) => !d.routing && d.type !== "Coordinator" && statusOf(d) === "active" && (!onThread || onThread.has(d.ieee)));
    if (missing.length) out.push({ sev: 1, icon: "help-circle-outline", text: th("advice.missing", { n: missing.length, names: missing.slice(0, 6).map((d) => link(d.ieee)).join(", ") + (missing.length > 6 ? "…" : "") }) });

    if (!out.length) out.push({ sev: 0, icon: "check", text: th("advice.none") });
    return out.sort((a, b) => b.sev - a.sev);
  };

  // ------------------------------------------------------------ what if a router goes (latest scan only)
  // MAP.whatif[bt] = { ieee, busy, res, err }. The app works it out from the last scan (api/whatif).
  MAP.whatif = {};
  const wiResult = (bt) => { const w = MAP.whatif[bt]; return w?.res && !MAP.scanSel[bt] && w.res.scanned_at === state.data.networkmap?.[bt]?.scanned_at ? w.res : null; };
  const wiMarks = (bt) => { const r = wiResult(bt); return r ? { gone: r.ieee, move: new Map([...r.moves.map((m) => [m.ieee, m.to]), ...(r.rejoin || []).map((x) => [x.ieee, null])]), orphan: new Set(r.orphans.map((o) => o.ieee)) } : null; };
  const wiSummary = (r, link) => {
    const name = `<b>${esc(r.name)}</b>`;
    const orphans = r.orphans.map((o) => link(o.ieee, o.name)).join(", ");
    const rejoin = r.rejoin || [];
    const rejoinTail = rejoin.length ? `, ${th("whatif.summary_rejoin", { n: rejoin.length, names: rejoin.map((x) => link(x.ieee, x.name)).join(", ") })}` : "";
    if (!r.moves.length && !r.orphans.length && !rejoin.length) return th("whatif.summary_none", { name });
    if (!r.moves.length && !r.orphans.length) return th("whatif.summary_rejoin_only", { name, n: rejoin.length, names: rejoin.map((x) => link(x.ieee, x.name)).join(", ") }) + ".";
    if (!r.moves.length) return th("whatif.summary_orphans_only", { name, n: r.orphans.length, names: orphans }) + rejoinTail + ".";
    const to = r.targets.map((x) => th("whatif.summary_to", { n: x.count, name: esc(x.name) })).join(", ");
    return th("whatif.summary_moves", { name, n: r.moves.length, to }) + (r.orphans.length ? `, ${th("whatif.summary_orphans", { n: r.orphans.length, names: orphans })}` : "") + rejoinTail + ".";
  };
  const whatifHtml = (bt) => {
    const w = MAP.whatif[bt];
    if (!w) return "";
    const d = state.byIeee.get(w.ieee), who = nameOf(d) || w.ieee;
    const clear = `<button class="btn" data-act="whatif-clear" data-net="${esc(bt)}">${ic("close", "s18")}${th("whatif.clear")}</button>`;
    if (w.busy) return `<div class="wi-head"><span class="state-ic" style="color:var(--info)">${ic("refresh")}</span><div class="text">${th("whatif.working", { name: esc(who) })}</div>${clear}</div>`;
    if (w.err) return `<div class="wi-head"><span class="state-ic" style="color:var(--error)">${ic("alert-circle")}</span><div class="text">${th("whatif.failed", { error: esc(w.err) })}</div>${clear}</div>`;
    const r = wiResult(bt);
    if (!r) return `<div class="wi-head"><span class="state-ic" style="color:var(--info)">${ic("information-outline")}</span><div class="text">${th("whatif.latest_only")}</div>${clear}</div>`;
    // Same label as the map: a device still named by its address shows as "Unnamed device".
    const label = (ieee, name) => nameOf(state.byIeee.get(ieee)) || (!name || IEEE_RE.test(name) ? t("devices.unnamed") : name);
    const link = (ieee, name) => `<a href="#${esc(ieee)}" data-mapsel="${esc(ieee)}" data-net="${esc(bt)}">${esc(label(ieee, name))}</a>`;
    const why = (x) => `<small>${th(`whatif.reason.${x.reason}`)}</small>`;
    return `<div class="wi-head"><span class="state-ic" style="color:${r.orphans.length ? "var(--error)" : r.moves.length || r.rejoin?.length ? "var(--warning)" : "var(--success)"}">${ic("lan-disconnect")}</span><div class="text">${wiSummary(r, link)}</div>${clear}</div>
      <div class="map-legend wi-legend"><span><i style="background:var(--disabled)"></i>${th("whatif.legend_gone")}</span><span><i style="background:var(--warning)"></i>${th("whatif.legend_move")}</span><span><i style="background:var(--error)"></i>${th("whatif.legend_orphan")}</span><span><b class="dashed wi"></b>${th("whatif.legend_line")}</span></div>
      ${r.orphans.length ? `<div class="wi-list"><div class="wi-h">${th("whatif.orphans")}</div>${r.orphans.map((o) => `<div class="wi-row orphan"><i></i><span>${link(o.ieee, o.name)} ${why(o)}</span></div>`).join("")}</div>` : ""}
      ${r.moves.length ? `<div class="wi-list"><div class="wi-h">${th("whatif.moves")}</div>${r.moves.map((m) => `<div class="wi-row move"><i></i><span>${th("whatif.move_row", { device: link(m.ieee, m.name), to: link(m.to, m.to_name), lqi: esc(m.lqi) })} ${why(m)}</span></div>`).join("")}</div>` : ""}
      ${r.rejoin?.length ? `<div class="wi-list"><div class="wi-h">${th("whatif.rejoin")}</div>${r.rejoin.map((x) => `<div class="wi-row move"><i></i><span>${link(x.ieee, x.name)} ${why(x)}</span></div>`).join("")}<div class="wi-note">${th("whatif.rejoin_note")}</div></div>` : ""}
      <div class="wi-note">${th("whatif.note", { when: esc(fmtDate(r.scanned_at)) })}</div>
      ${canUnplug(state.byIeee.get(r.ieee)) ? `<div class="wi-note">${removalBtn(state.byIeee.get(r.ieee))}</div>` : ""}`;
  };
  const updateWhatIf = (bt, scroll = false) => {
    const box = document.getElementById(`whatif-${bt}`);
    if (box) { box.innerHTML = whatifHtml(bt); box.hidden = !MAP.whatif[bt]; if (scroll && MAP.whatif[bt]) box.scrollIntoView({ block: "nearest", behavior: glide() }); }
    MAP.sims[bt]?.whatif?.();
  };

  // ------------------------------------------------------------ where to add a router (scored by the app)
  const placeReasons = (a) => [["weak", a.weak], ["no_backup", a.no_backup], ["hopping", a.hopping], ["unstable", a.unstable]].filter(([, n]) => n).map(([k, n]) => th(`place.${k}`, { n })).join(", ");
  const placementHtml = (bt) => {
    const p = state.data.router_placement?.[bt];
    if (!p) return "";
    const link = (x) => `<a href="#${esc(x.ieee)}" data-mapsel="${esc(x.ieee)}" data-net="${esc(bt)}">${esc(x.name)}</a>`;
    const rows = p.areas.map((a, i) => `<div class="adv"><span class="state-ic" style="color:${i ? "var(--info)" : "var(--warning)"}">${ic("power-plug")}</span><div class="text">${th("place.line", { area: `<b>${esc(a.area)}</b>`, reasons: placeReasons(a), action: a.routers ? th("place.add_more", { n: a.routers }) : th("place.add") })}
        <div class="t2">${th("place.devices", { names: a.devices.slice(0, 6).map(link).join(", ") + (a.devices.length > 6 ? "…" : "") })}</div></div></div>`).join("");
    const none = p.areas.length ? "" : `<div class="adv"><span class="state-ic" style="color:var(--success)">${ic("check")}</span><div class="text">${th("place.none")}</div></div>`;
    const noArea = p.no_area ? `<div class="wi-note">${th("place.no_area", { n: p.no_area })}</div>` : "";
    return `<div class="sub-h">${th("place.title")}</div><div class="advice">${rows}${none}${noArea}<div class="wi-note">${th("place.note")}</div></div>`;
  };
  // ------------------------------------------------------------ failed deliveries by router (counted from Zigbee2MQTT's log)
  const failuresHtml = (bt) => {
    const f = state.data.router_failures?.[bt];
    if (!f) return "";
    const setting = '<span translate="no" class="mono">advanced.log_level</span>';
    const adv = (icon, color, text) => `<div class="adv"><span class="state-ic" style="color:var(--${color})">${ic(icon)}</span><div class="text">${text}</div></div>`;
    const rows = f.rows.map((r) => {
      const d = state.byIeee.get(r.ieee);
      const name = `<a href="#${esc(r.ieee)}" data-open="${esc(r.ieee)}"><b>${esc(nameOf(d) || r.name)}</b></a>`;
      const pill = r.level === "worst" ? ` <span class="pill err">${th("fail.worst")}</span>` : r.level === "fine" ? ` <span class="pill ok">${th("fail.fine")}</span>` : "";
      const facts = [th("fail.count", { n: r.failed, days: f.days }), r.route_known ? th(r.behind === 1 ? "fail.behind_one" : "fail.behind", { n: r.behind }) : th("fail.route_unknown")].join(" · ");
      return adv(r.route_known ? "router-wireless" : "help-circle-outline", r.level === "worst" ? "error" : r.level === "fine" ? "success" : "warning", `${name}${pill}<div class="t2">${facts}</div>`);
    }).join("");
    const body = rows
      || (f.log_seen ? adv("check", "success", th("fail.none", { days: f.days }))
        : adv("information-outline", "info", th("fail.no_log", { days: f.days, topic: `<span translate="no" class="mono">${esc(bt)}/bridge/logging</span>`, setting })));
    const partial = f.log_seen && !f.log_full ? `<div class="wi-note">${th("fail.partial", { level: esc(f.log_level), setting })}</div>` : "";
    return `<div class="sub-h">${th("fail.title")}</div><div class="advice">${body}${partial}<div class="wi-note">${th("fail.note")}</div></div>`;
  };
  // ------------------------------------------------------------ end devices per router, against a limit that is
  // a guide until the user sets one (router_load.py). Fullest first; routers with plenty of room are only counted.
  const LOAD_ROWS = 6;
  const loadHtml = (bt) => {
    const rows = Object.entries(state.data.router_load?.[bt] || {}).map(([ieee, r]) => ({ ieee, ...r })).sort((a, b) => b.children / b.limit - a.children / a.limit || b.children - a.children);
    if (!rows.length) return "";
    const PILL = { full: ["err", "load.full"], near: ["warn", "load.near"], filling: ["warn", "load.filling"] };
    const list = rows.slice(0, LOAD_ROWS).map((r) => {
      const pill = PILL[r.state] ? ` <span class="pill ${PILL[r.state][0]}">${th(PILL[r.state][1])}</span>` : "";
      const facts = [th("load.count", { n: r.children }), th(r.own ? "load.limit_own" : "load.limit_guide", { limit: r.limit }),
        r.state === "filling" ? th("load.forecast", { days: r.days }) : r.state === "above_guide" ? th("load.above_guide") : r.state === "few_scans" ? th("load.few_scans") : null].filter(Boolean).join(" · ");
      return `<div class="adv"><span class="state-ic" style="color:var(--${r.state === "full" ? "error" : PILL[r.state] ? "warning" : "info"})">${ic("sitemap")}</span><div class="text"><a href="#${esc(r.ieee)}" data-open="${esc(r.ieee)}"><b>${esc(nameOf(state.byIeee.get(r.ieee)) || r.ieee)}</b></a>${pill}<div class="t2">${facts}</div></div></div>`;
    }).join("");
    const more = rows.length > LOAD_ROWS ? `<div class="wi-note">${th("load.more", { n: rows.length - LOAD_ROWS })}</div>` : "";
    return `<div class="sub-h">${th("load.title")}</div><div class="advice">${list}${more}<div class="wi-note">${th("load.note")}</div></div>`;
  };
  // Area name -> 1-based rank among the suggested areas, for the floor plan flags.
  const placeRank = (bt) => new Map((state.data.router_placement?.[bt]?.areas || []).map((a, i) => [a.area, i + 1]));

  // ZHA scans by itself; asking it for one needs the setting. Also says when the last one asked for failed.
  const zhaScanNote = (info) => (!zhaAllowed()
    ? `<div class="zha-note"><span class="muted">${th("map.zha_scan_off")}</span><button class="btn" data-act="zha-allow">${th("zha.allow_open")}</button></div>`
    : !info.running_since && (info.status === "timeout" || info.status === "error") ? `<div class="zha-note"><span class="muted">${th(`map.zha_scan_${info.status}`)}</span></div>` : "");
  const renderMap = (force = false) => {
    const nm = state.data.networkmap || {};
    const sig = JSON.stringify(netsShown().map((bt) => [bt, nm[bt]?.scanned_at, nm[bt]?.running_since, bt === "zha" && [nm[bt]?.status, zhaAllowed()], MAP.scanSel[bt], MAP.cmpSel[bt], pbOpen(bt) && state.data.scan_times?.[bt], (MAP.hist[bt] || []).length, MAP.opts[bt], state.data.router_failures?.[bt], state.data.router_load?.[bt]])) + (state.data.thread?.links || []).map((l) => l.ieee + l.router).join() + MAP.allLinks + MAP.layout + !!FP.floors + PHONE();
    if (!force && MAP.rendered === sig && $("#view .map-card")) { refreshMapInfo(); return; }
    MAP.rendered = sig;
    // A what-if belongs to one scan; a newer scan makes it stale.
    Object.keys(MAP.whatif).forEach((bt) => { const r = MAP.whatif[bt].res; if (r && r.scanned_at !== nm[bt]?.scanned_at) delete MAP.whatif[bt]; });
    Object.values(MAP.sims).forEach((s) => s.stop());
    MAP.sims = {};
    if (MAP.layout === "floor") loadFloors();
    const running = Object.values(nm).some((x) => x.running_since);
    // Phones get the same controls in less space, so the map starts on the first screen.
    const phone = PHONE();
    const help = th(MAP.layout === "floor" ? "map.help_floor" : TOUCH() ? "map.help_touch" : "map.help");
    $("#view").innerHTML = `${netPick()}${subNav("network")}
      <div class="alert" style="--a:var(--info)">${ic("information-outline")}${phone ? `<details class="body map-help"><summary>${th("map.how")}${ic("chevron-down", "s18")}</summary><div>${help}</div></details>` : `<div class="body">${help}</div>`}
        <button class="btn ${running ? "busy" : ""}" data-act="scan" ${running ? "disabled" : ""}>${ic(running ? "refresh" : "sitemap", "s18")}${running ? th("common.scanning") : th("menu.run_scan")}</button></div>
      ${netsShown().map((bt) => {
        const info = nm[bt] || {};
        const g = mapGraph(bt, true);
        let head = `<div class="card-header">${ic("sitemap")}<div><h2 class="ch">${th("net.network", { name: esc(netLabel(bt)) })}</h2><small>${info.running_since ? th("map.scanning_now") : info.scanned_at ? th("map.scanned", { when: esc(relTime(info.scanned_at, true)), n: esc(info.nodes ?? g.devs.length), links: esc(info.links ?? "?") }) : bt === "matter" && g.links.length ? th("map.matter_hubs_only") : th("map.not_scanned")}</small></div></div>`;
        // Matter: which Thread networks the devices on this map are on.
        if (bt === "matter") head += threadCaption();
        head += afterChangeRow(bt);
        if (bt === "zha") head += zhaScanNote(info);
        if (!g.devs.some((d) => d.routing) && !g.links.length) return `<div class="card map-card">${head}${emptyState("sitemap", th("map.no_data"), bt === "matter" ? matterMapEmptyText() : th(isZha() ? "map.no_data_text_zha" : "map.no_data_text"))}${failuresHtml(bt)}</div>`;
        const advice = mapAdvice(bt);
        const times = (state.data.scan_times?.[bt] || []).slice().reverse();
        const diff = mapDiff(bt);
        const nm2 = (ieee) => esc(nameOf(state.byIeee.get(ieee)) || ieee);
        const history = pbOpen(bt) ? "" : times.length > 1 ? `<div class="map-hist">
            <label>${th("map.showing")}<select class="field" data-mapscan="${esc(bt)}"><option value="">${th("map.latest_scan", { date: esc(fmtDate(times[0])) })}</option>${times.slice(1).map((t) => `<option value="${esc(t)}" ${MAP.scanSel[bt] === t ? "selected" : ""}>${esc(fmtDate(t))}</option>`).join("")}</select></label>
            <label>${th("map.compare_with")}<select class="field" data-mapcmp="${esc(bt)}"><option value="">${th("map.nothing")}</option>${times.filter((t) => t !== (MAP.scanSel[bt] || times[0]) && t < (MAP.scanSel[bt] || times[0])).map((t) => `<option value="${esc(t)}" ${MAP.cmpSel[bt] === t ? "selected" : ""}>${esc(fmtDate(t))}</option>`).join("")}</select></label>
            ${MAP.scanSel[bt] ? `<span class="muted">${th("map.older_scan")}</span>` : ""}</div>`
          : `<div class="map-hist muted">${th("map.history_builds")}</div>`;
        const changes = diff ? `<div class="sub-h">${th("map.changes_since", { date: esc(fmtDate(diff.oldAt)) })}</div><div class="advice">
            ${diff.moved.map((m) => `<div class="adv"><span class="state-ic" style="color:var(--info)">${ic("swap-horizontal")}</span><div class="text">${th("map.diff_moved", { device: `<b>${nm2(m.dev)}</b>`, from: nm2(m.from), old: esc(m.oldQ ?? "?"), to: nm2(m.to), new: esc(m.newQ ?? "?") })}</div></div>`).join("")}
            ${diff.better.map((m) => `<div class="adv"><span class="state-ic" style="color:var(--success)">${ic("arrow-up")}</span><div class="text">${th("map.diff_better", { device: `<b>${nm2(m.dev)}</b>`, parent: nm2(m.p), old: esc(m.oldQ), new: esc(m.newQ) })}</div></div>`).join("")}
            ${diff.worse.map((m) => `<div class="adv"><span class="state-ic" style="color:var(--error)">${ic("arrow-down")}</span><div class="text">${th("map.diff_worse", { device: `<b>${nm2(m.dev)}</b>`, parent: nm2(m.p), old: esc(m.oldQ), new: esc(m.newQ) })}</div></div>`).join("")}
            ${!diff.moved.length && !diff.better.length && !diff.worse.length ? `<div class="adv"><span class="state-ic">${ic("check")}</span><div class="text">${th("map.diff_none")}</div></div>` : ""}</div>` : "";
        const zoom = `<button class="icon-btn" data-mapzoom="1.25" data-net="${esc(bt)}" aria-label="${esc(t("map.zoom_in"))}">${ic("plus")}</button><button class="icon-btn" data-mapzoom="0.8" data-net="${esc(bt)}" aria-label="${esc(t("map.zoom_out"))}">${ic("minus")}</button>`;
        const allLinks = `<button class="chip toggle" data-maplinks aria-pressed="${MAP.allLinks}">${ic("link-variant", "s18")}${th("map.all_links")}</button>`;
        const legend = MAP.layout === "floor" ? fpLegend() : pbReady(bt) ? pbLegend() : `${mapLegend(bt, g.devs)}<div class="map-legend lines"><span><b style="background:var(--success)"></b>${th("signal.strong")}</span><span><b style="background:var(--warning)"></b>${th("signal.fair")}</span><span><b style="background:var(--error)"></b>${th("signal.weak")}</span></div>`;
        // On a phone the scan pickers, names and links sit behind Options; they open by themselves while an older scan or a comparison is shown.
        const optsOpen = MAP.opts[bt] ?? Boolean(MAP.scanSel[bt] || MAP.cmpSel[bt]);
        const tools = true
          ? `<div class="map-tools">${layoutToggle()}<span class="spacer"></span>${!phone && MAP.layout !== "floor" ? `<span class="map-zoom">${zoom}</span><button class="btn" data-mapreset="${esc(bt)}">${ic("refresh", "s18")}${th("map.reset")}</button>` : ""}<button class="chip toggle" data-mapopts="${esc(bt)}" aria-expanded="${optsOpen}" aria-pressed="${optsOpen}">${ic("tune", "s18")}${th("map.options")}</button><button class="chip toggle" data-act="playback" data-net="${esc(bt)}" aria-expanded="${pbOpen(bt)}" aria-pressed="${pbOpen(bt)}">${ic("history", "s18")}${th("playback.button")}</button></div>
            ${optsOpen ? `<div class="map-opts">${history}<div class="map-tools">${namesToggle()}${MAP.layout === "floor" ? linksToggle() : allLinks}</div></div>` : ""}
            <div class="map-tools map-key">${legend}</div>`
          : `${history}<div class="map-tools">${layoutToggle()}${namesToggle()}${MAP.layout === "floor" ? linksToggle() : `<span class="map-zoom">${zoom}</span>
            <button class="btn" data-mapreset="${esc(bt)}">${ic("refresh", "s18")}${th("map.reset")}</button>
            ${allLinks}`}
            <span class="spacer"></span>
            ${legend}</div>`;
        return `<div class="card map-card" data-net="${esc(bt)}">${head}${tools}
          ${MAP.layout === "floor" ? `<div class="map-stage fp-mode"><div class="map-info" id="mapinfo-${esc(bt)}" hidden></div>${FP.floors ? fpHtml(bt) : `<div class="card-content muted">${th("map.loading_floors")}</div>`}</div>` : `<div class="map-stage">${phone ? `<div class="map-ctl">${zoom}<button class="icon-btn" data-mapreset="${esc(bt)}" aria-label="${esc(t("map.reset"))}">${ic("refresh")}</button></div>` : ""}<svg class="map names-${MAP.names}" id="map-${esc(bt)}" role="group" aria-label="${esc(t("map.aria", { name: netLabel(bt) }))}"><g class="vp"><g class="links"></g><g class="wil"></g><g class="nodes"></g></g></svg>
            <div class="map-info" id="mapinfo-${esc(bt)}" hidden></div></div>`}
          ${pbOpen(bt) ? `<div class="pb" id="pb-${esc(bt)}" role="group" aria-label="${esc(t("playback.label"))}">${pbHtml(bt)}</div>` : ""}
          ${(() => { const run = state.byIeee.get(state.data.removal?.running[bt]?.ieee), note = run ? removalNote(run, true) : ""; return note ? `<div class="alerts">${note}</div>` : ""; })()}
          <div class="whatif" id="whatif-${esc(bt)}" aria-live="polite" ${MAP.whatif[bt] ? "" : "hidden"}>${whatifHtml(bt)}</div>
          ${diff ? `<div class="map-legend" style="padding:8px 16px 0"><span><b style="background:var(--info);height:4px"></b>${th("map.changed_router")}</span><span><b style="background:var(--success);height:4px"></b>${th("map.stronger")}</span><span><b style="background:var(--error);height:4px"></b>${th("map.weaker")}</span><span><b style="background:var(--disabled)"></b>${th("map.unchanged")}</span></div>` : ""}
          ${changes}
          ${advice.length ? `<div class="sub-h">${th("map.advice")}</div>` : ""}
          <div class="advice">${advice.map((a) => `<div class="adv"><span class="state-ic" style="color:${a.sev >= 2 ? "var(--warning)" : a.sev === 1 ? "var(--info)" : "var(--success)"}">${ic(a.icon)}</span><div class="text">${a.text}</div>${a.action || ""}</div>`).join("")}</div>
          ${loadHtml(bt)}
          ${failuresHtml(bt)}
          ${placementHtml(bt)}
        </div>`;
      }).join("")}`;
    netsShown().forEach((bt) => { const svg = document.getElementById(`map-${bt}`); if (svg) MAP.sims[bt] = startSim(bt, svg); });
    netsShown().forEach((bt) => { const fp = document.getElementById(`fp-${bt}`); if (fp) MAP.sims[bt] = startFloorPlan(bt, fp); });
    netsShown().forEach((bt) => { if (pbOpen(bt)) pbShow(bt); });
  };

  const refreshMapInfo = () => Object.keys(MAP.sims).forEach((bt) => { MAP.sims[bt].refresh?.(); showMapInfo(bt); });

  const showMapInfo = (bt) => {
    const box = document.getElementById(`mapinfo-${bt}`);
    const ieee = MAP.sel[bt];
    const d = ieee && (state.byIeee.get(ieee) || hubFor(bt, ieee));
    if (!box) return;
    if (!d) { box.hidden = true; return; }
    if (d.hub) {
      const r = d.hub, n = (state.data.thread?.links || []).filter((l) => l.router === r.id).length;
      box.hidden = false;
      box.innerHTML = `<div class="mi-head"><span class="state-ic ${r.online === false ? "bad" : ""}">${ic("router-wireless")}</span><div class="text"><b>${esc(nameOf(d))}</b><small>${esc(t("thread.border_router"))}</small></div><button class="icon-btn" data-mapclose="${esc(bt)}" aria-label="${esc(t("common.close"))}">${ic("close", "s20")}</button></div>
        ${kv([[th("map.hub_model"), [r.vendor, r.model].filter(Boolean).join(" ") || null], [th("map.hub_network"), r.network_name], [th("map.hub_devices"), n], [th("devices.col.status"), r.online === false ? STATUS.offline.label : null]])}
        <div class="mi-note">${th("map.hub_note")}</div>`;
      return;
    }
    // While scans play back, the box says what the scan on screen shows and leaves out what is only known for now.
    const past = pbRouting(bt, d.ieee);
    const r = past || d.routing || {};
    const parent = r.parent ? state.byIeee.get(r.parent.ieee) : null;
    const kids = past ? past.kids : state.data.devices.filter((x) => x.routing?.parent?.ieee === d.ieee).length;
    box.hidden = false;
    box.innerHTML = `<div class="mi-head">${stateIc(d)}<div class="text"><b>${esc(nameOf(d) || (d.type === "Coordinator" ? t("map.coordinator") : d.ieee))}</b><small>${esc([d.area, typeLabel(d.type)].filter(Boolean).join(" · "))}</small></div><button class="icon-btn" data-mapclose="${esc(bt)}" aria-label="${esc(t("common.close"))}">${ic("close", "s20")}</button></div>
      ${kv([[d.type === "EndDevice" ? term("parent", th("map.connects_through")) : null, parent ? `${nameOf(parent) || parent.ieee} (LQI ${r.parent.lqi ?? "?"})` : d.type === "EndDevice" ? t("map.not_found") : null],
        [d.type !== "EndDevice" ? term("children", th("map.kids")) : null, d.type !== "EndDevice" ? kids : null], ...(past ? [] : [[term("lqi", th("more.signal_24h"), ...termLqi(d, lqiOf(d))), lqiOf(d) === null ? null : Math.round(lqiOf(d))], [th("devices.col.status"), statusOf(d) !== "active" ? STATUS[statusOf(d)].label : warnings(d)[0] ? issueLabel(warnings(d)[0]) : STATUS.active.label]])].filter(([k]) => k))}
      ${d.type !== "Coordinator" ? `<div class="row-actions">${d.type === "Router" && !past && !MAP.scanSel[bt] && r.scanned_at && r.scanned_at === state.data.networkmap?.[bt]?.scanned_at ? `<button class="btn" data-act="whatif" data-net="${esc(bt)}" data-ieee="${esc(d.ieee)}" aria-pressed="${MAP.whatif[bt]?.ieee === d.ieee}">${ic("lan-disconnect", "s18")}${th("whatif.button")}</button>` : ""}${canUnplug(d) ? removalBtn(d) : ""}<button class="btn" data-open="${esc(d.ieee)}">${th("map.open_details")}</button></div>` : ""}`;
  };

  const startSim = (bt, svg) => {
    const { devs, links } = mapGraph(bt, true);
    // Two or more Matter border routers: none is pinned to the middle, so they don't sit on top of each other.
    const hubCount = devs.filter((d) => d.hub).length;
    const strongest = (all) => (MAP.allLinks ? all : all.filter((l) => l.parent || l.mark || linksTop(l, all)));
    // Playback (playback.js): the dots of every stored scan are laid out once, then stay where they are.
    const play = pbReady(bt);
    function linksTop(l, all) {
      // keep each router's two strongest router links, so the default view stays readable
      const top = (id) => all.filter((x) => !x.parent && (x.a === id || x.b === id)).sort((p, q) => (q.lqi || 0) - (p.lqi || 0)).slice(0, 2);
      return top(l.a).includes(l) || top(l.b).includes(l);
    }
    const W = svg.clientWidth || 900, H = svg.clientHeight || 560;
    const saved = (MAP.pos ||= {})[bt] || {};
    const nodes = devs.map((d, i) => {
      const p = saved[d.ieee] || (play ? pbPlace(bt, d.ieee, saved, i) : undefined);
      const a = (i / devs.length) * Math.PI * 2;
      const r0 = d.hub && hubCount > 1 ? 0.15 : d.type === "Coordinator" ? 0 : d.type === "Router" ? 0.3 : 0.55;
      return { id: d.ieee, d, x: p ? p.x : W / 2 + Math.cos(a) * r0 * W * 0.5 + (Math.random() - 0.5) * 20, y: p ? p.y : H / 2 + Math.sin(a) * r0 * H * 0.5 + (Math.random() - 0.5) * 20, vx: 0, vy: 0, fixed: d.type === "Coordinator" && !p && !(d.hub && hubCount > 1), r: d.hub ? 11 : d.type === "Coordinator" ? 14 : d.type === "Router" ? 8 : 5.5 };
    });
    const byId = new Map(nodes.map((n) => [n.id, n]));
    if (hubCount < 2 && !saved[devs.find((d) => d.type === "Coordinator")?.ieee]) { const c = nodes.find((n) => n.d.type === "Coordinator"); if (c) { c.x = W / 2; c.y = H / 2; } }
    const joined = (list) => strongest(list).map((l) => ({ ...l, s: byId.get(l.a), t: byId.get(l.b) })).filter((l) => l.s && l.t);
    let L = joined(links);
    const vp = svg.querySelector(".vp"), gl = svg.querySelector(".links"), gn = svg.querySelector(".nodes"), gw = svg.querySelector(".wil");
    const diff = mapDiff(bt);
    const diffCol = (l) => { const st = diff.status[[l.a, l.b].sort().join("|")]; return st === "moved" ? "var(--info)" : st === "better" ? "var(--success)" : st === "worse" ? "var(--error)" : "var(--disabled)"; };
    gl.innerHTML = L.map((l, i) => { const changed = diff && diff.status[[l.a, l.b].sort().join("|")]; return `<line data-i="${i}" stroke="${diff ? diffCol(l) : lqiCol(l.lqi)}" stroke-width="${changed ? 3 : l.parent ? 1.6 : 1.1}" ${l.parent ? "" : 'stroke-dasharray="5 4"'} opacity="${diff && !changed ? 0.35 : l.parent ? 0.85 : 0.6}"><title>LQI ${esc(l.lqi ?? "?")}</title></line>`; }).join("");
    gn.innerHTML = nodes.map((n, i) => `<g class="mnode ${n.d.type === "Router" || n.d.hub ? "rt" : ""}" data-n="${i}" tabindex="0" role="button" aria-label="${esc([...new Set([nameOf(n.d) || (n.d.type === "Coordinator" ? t("map.coordinator") : n.id), nodeType(n.d), n.d.area].filter(Boolean))].join(", "))}"><rect class="hit" x="-28" y="-28" width="56" height="56"/><circle r="${n.r}" fill="${play ? pbNodeCol(n.d) : mapNodeCol(n.d)}" stroke="var(--card)" stroke-width="2"/>${n.d.type === "Coordinator" && !n.d.hub ? `<text class="c" text-anchor="middle" dy="4">C</text>` : `<text class="lbl" text-anchor="middle" dy="${-n.r - 5}">${esc((nameOf(n.d) || t("devices.unnamed")).slice(0, 28))}</text>`}<title>${esc(nameOf(n.d) || (n.d.type === "Coordinator" ? t("map.coordinator") : n.id))}${n.d.area ? " · " + esc(n.d.area) : ""}</title></g>`).join("");
    let lineEls = [...gl.children];
    const nodeEls = [...gn.children];
    const hadView = !!MAP.view?.[bt];
    let view = MAP.view?.[bt] || { k: 1, x: 0, y: 0 };
    const applyView = () => { vp.setAttribute("transform", `translate(${view.x} ${view.y}) scale(${view.k})`); svg.classList.toggle("zoomed", view.k >= 1.4); (MAP.view ||= {})[bt] = view; };
    applyView();
    // What-if: the removed router greyed, devices that move amber with a dashed line to their likely new router, orphans red.
    let wiL = [], wiEls = [];
    const placeLine = (e, a, b) => { e.setAttribute("x1", a.x.toFixed(1)); e.setAttribute("y1", a.y.toFixed(1)); e.setAttribute("x2", b.x.toFixed(1)); e.setAttribute("y2", b.y.toFixed(1)); };
    const applyWhatIf = () => {
      const m = wiMarks(bt);
      wiL = m ? [...m.move].map(([a, b]) => ({ s: byId.get(a), t: byId.get(b) })).filter((l) => l.s && l.t) : [];
      gw.innerHTML = wiL.map((l) => `<line class="wi-line"><title>${esc(t("whatif.legend_line"))}</title></line>`).join("");
      wiEls = [...gw.children];
      wiL.forEach((l, i) => placeLine(wiEls[i], l.s, l.t));
      svg.classList.toggle("wi-on", !!m);
      nodes.forEach((n, i) => {
        nodeEls[i].classList.toggle("wi-gone", m?.gone === n.id);
        nodeEls[i].classList.toggle("wi-move", !!m?.move.has(n.id));
        nodeEls[i].classList.toggle("wi-orphan", !!m?.orphan.has(n.id));
      });
      L.forEach((l, i) => lineEls[i].classList.toggle("wi-cut", !!m && (l.a === m.gone || l.b === m.gone)));
    };
    const draw = () => {
      L.forEach((l, i) => placeLine(lineEls[i], l.s, l.t));
      nodes.forEach((n, i) => nodeEls[i].setAttribute("transform", `translate(${n.x.toFixed(1)} ${n.y.toFixed(1)})`));
      wiL.forEach((l, i) => placeLine(wiEls[i], l.s, l.t));
      highlight();
    };
    applyWhatIf();
    const highlight = () => {
      const sel = play && !pbShows(bt, MAP.sel[bt]) ? null : MAP.sel[bt];
      const near = new Set(sel ? L.filter((l) => l.a === sel || l.b === sel).flatMap((l) => [l.a, l.b]) : []);
      // Filter: matching devices in full, the devices they connect to faded for context, the rest nearly hidden.
      const f = MAP.filter, on = f.size > 0 && !play;
      const hit = new Set(on ? nodes.filter((n) => f.has(mapGroup(n.d))).map((n) => n.id) : []);
      const ctx = new Set(on ? L.filter((l) => hit.has(l.a) || hit.has(l.b)).flatMap((l) => [l.a, l.b]) : []);
      const labels = on && hit.size <= 30;
      L.forEach((l, i) => { lineEls[i].classList.toggle("dim", !!sel && l.a !== sel && l.b !== sel); lineEls[i].classList.toggle("off", on && !hit.has(l.a) && !hit.has(l.b)); });
      nodes.forEach((n, i) => {
        const e = nodeEls[i], shown = !on || hit.has(n.id) || n.id === sel;
        e.classList.toggle("dim", !!sel && !near.has(n.id) && n.id !== sel);
        e.classList.toggle("sel", n.id === sel); e.classList.toggle("near", near.has(n.id));
        e.classList.toggle("off", !shown && !ctx.has(n.id)); e.classList.toggle("ctx", !shown && ctx.has(n.id));
        e.classList.toggle("hit", labels && hit.has(n.id));
      });
    };
    let alpha = Object.keys(saved).length ? 0.15 : 1, raf = null, stopped = false;
    // Spacing scales with the stage and the device count, so big networks spread out instead of clumping.
    const spread = Math.max(1, Math.min(2.2, Math.sqrt((W * H) / Math.max(1, nodes.length) / 9000)));
    // Forces run in a space stretched vertically by ay, so the network settles into a wide ellipse that matches the stage.
    const ay = Math.max(0.5, Math.min(2.2, W / H));
    const step = () => {
      const cx = W / 2, cy = H / 2;
      for (let i = 0; i < nodes.length; i++) {
        const a = nodes[i];
        for (let j = i + 1; j < nodes.length; j++) {
          const b = nodes[j];
          let dx = b.x - a.x, dy = (b.y - a.y) * ay, d2 = dx * dx + dy * dy || 0.01;
          if (d2 > 360000) continue;
          const d = Math.sqrt(d2);
          let f = (2400 * spread * alpha) / d2;
          const min = a.r + b.r + 16;
          if (d < min) f += ((min - d) / d) * 0.5;
          dx /= d; dy /= d * ay;
          a.vx -= dx * f; a.vy -= dy * f; b.vx += dx * f; b.vy += dy * f;
        }
      }
      L.forEach((l) => {
        const target = (l.parent ? (l.t.d.type === "Coordinator" || l.s.d.type === "Coordinator" ? 150 : 75) : 190) * spread;
        const dx = l.t.x - l.s.x, dy = (l.t.y - l.s.y) * ay, d = Math.sqrt(dx * dx + dy * dy) || 0.01;
        const k = ((d - target) / d) * 0.06 * alpha * (l.parent ? 1 : 0.5);
        l.s.vx += dx * k; l.s.vy += (dy / ay) * k; l.t.vx -= dx * k; l.t.vy -= (dy / ay) * k;
      });
      nodes.forEach((n) => {
        n.vx += (cx - n.x) * 0.0012 * alpha; n.vy += (cy - n.y) * 0.0012 * alpha;
        if (n.fixed) { n.vx = 0; n.vy = 0; return; }
        n.vx *= 0.6; n.vy *= 0.6; n.x += n.vx; n.y += n.vy;
      });
      alpha *= 0.985;
    };
    const tick = () => {
      // Reduced motion: no drifting nodes. The layout is worked out in one go and drawn once.
      if (calmMotion()) { for (let i = 0; i < 600 && alpha > 0.01; i++) step(); } else step();
      draw();
      if (alpha > 0.01 && !stopped) raf = requestAnimationFrame(tick); else { raf = null; savePos(); if (fitPending) { fitPending = false; fit(); } }
    };
    // Zoom so the whole network fills the stage, once, after the first layout (not after the user has moved the view).
    let fitPending = !hadView;
    const fit = () => {
      if (!nodes.length) return;
      const xs = nodes.map((n) => n.x), ys = nodes.map((n) => n.y), pad = 40;
      const x0 = Math.min(...xs) - pad, x1 = Math.max(...xs) + pad, y0 = Math.min(...ys) - pad, y1 = Math.max(...ys) + pad;
      const k = Math.max(0.3, Math.min(1.5, W / (x1 - x0), H / (y1 - y0)));
      view = { k, x: (W - (x0 + x1) * k) / 2, y: (H - (y0 + y1) * k) / 2 };
      applyView();
    };
    const savePos = () => { (MAP.pos ||= {})[bt] = Object.fromEntries(nodes.map((n) => [n.id, { x: n.x, y: n.y }])); };
    const reheat = (a = 0.3) => { alpha = Math.max(alpha, a); if (!raf && !stopped) raf = requestAnimationFrame(tick); };
    const toSvg = (ev) => { const r = svg.getBoundingClientRect(); return { x: (ev.clientX - r.left - view.x) / view.k, y: (ev.clientY - r.top - view.y) / view.k }; };
    // Playback: swap the lines for those of the scan on screen and mark the dots that changed.
    const showFrame = () => {
      L = joined(pbLines(bt));
      gl.innerHTML = L.map((l) => `<line class="${l.mark ? `pb-${l.mark}` : l.parent ? "pb-same" : "pb-same thin"}"><title>LQI ${esc(l.lqi ?? "?")}</title></line>`).join("");
      lineEls = [...gl.children];
      const marks = pbMarks(bt);
      nodes.forEach((n, i) => PB_DOTS.forEach((k) => nodeEls[i].classList.toggle(`pb-${k}`, marks.get(n.id) === k)));
      svg.classList.toggle("pb-few", [...marks.values()].filter((k) => k !== "out").length <= PB_NAMES);
      draw();
      showMapInfo(bt);
    };
    let drag = null;
    // Two fingers pinch to zoom: track every pointer on the map, and zoom around the midpoint of the first two.
    const touches = new Map();
    let pinch = null;
    const fingers = () => { const [a, b] = [...touches.values()]; return { d: Math.hypot(a.x - b.x, a.y - b.y) || 1, x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 }; };
    const endPointer = (ev) => { touches.delete(ev.pointerId); if (touches.size < 2) pinch = null; };
    svg.addEventListener("pointerdown", (ev) => {
      touches.set(ev.pointerId, { x: ev.clientX, y: ev.clientY });
      svg.setPointerCapture(ev.pointerId);
      if (touches.size === 2) { if (drag?.n && drag.n.d.type !== "Coordinator") drag.n.fixed = false; drag = null; pinch = fingers(); return; }
      if (touches.size > 2) return;
      const g = ev.target.closest(".mnode");
      if (g) { const n = nodes[+g.dataset.n]; drag = { n, moved: false, start: [ev.clientX, ev.clientY] }; n.fixed = true; }
      else drag = { pan: true, moved: false, start: [ev.clientX, ev.clientY], vx: view.x, vy: view.y };
    });
    svg.addEventListener("pointermove", (ev) => {
      if (touches.has(ev.pointerId)) touches.set(ev.pointerId, { x: ev.clientX, y: ev.clientY });
      if (pinch && touches.size >= 2) { const now = fingers(), r = svg.getBoundingClientRect(); zoomAt(now.d / pinch.d, now.x - r.left, now.y - r.top); pinch = now; return; }
      if (!drag) return;
      if (Math.abs(ev.clientX - drag.start[0]) + Math.abs(ev.clientY - drag.start[1]) > 3) drag.moved = true;
      if (drag.pan) { fitPending = false; view = { ...view, x: drag.vx + ev.clientX - drag.start[0], y: drag.vy + ev.clientY - drag.start[1] }; applyView(); }
      else if (drag.moved) { const p = toSvg(ev); drag.n.x = p.x; drag.n.y = p.y; drag.n.vx = drag.n.vy = 0; if (!play) reheat(0.15); draw(); }
    });
    svg.addEventListener("pointercancel", (ev) => { endPointer(ev); drag = null; });
    svg.addEventListener("pointerup", (ev) => {
      endPointer(ev);
      if (drag && !drag.moved) { MAP.sel[bt] = drag.n ? (MAP.sel[bt] === drag.n.id ? null : drag.n.id) : null; highlight(); showMapInfo(bt); }
      if (drag?.n && drag.n.d.type !== "Coordinator" && !drag.moved) drag.n.fixed = false;
      drag = null; savePos();
    });
    svg.addEventListener("wheel", (ev) => { ev.preventDefault(); const r = svg.getBoundingClientRect(); zoomAt(ev.deltaY < 0 ? 1.12 : 1 / 1.12, ev.clientX - r.left, ev.clientY - r.top); }, { passive: false });
    svg.addEventListener("keydown", (ev) => { const g = ev.target.closest(".mnode"); if (g && (ev.key === "Enter" || ev.key === " ")) { ev.preventDefault(); const n = nodes[+g.dataset.n]; MAP.sel[bt] = n.id; highlight(); showMapInfo(bt); } });
    const zoomAt = (f, px, py) => { fitPending = false; const k = Math.max(0.3, Math.min(4, view.k * f)); view = { k, x: px - ((px - view.x) * k) / view.k, y: py - ((py - view.y) * k) / view.k }; applyView(); };
    // A fresh layout is worked out before the first paint, so the map opens settled and fitted instead of exploding outwards.
    if (!Object.keys(saved).length) { for (let i = 0; i < 400 && alpha > 0.02; i++) step(); }
    if (fitPending && !Object.keys(saved).length) { fitPending = false; fit(); }
    if (play) {
      if (fitPending) { fitPending = false; fit(); }
      showFrame();
      savePos();
    } else {
      draw();
      raf = requestAnimationFrame(tick);
      showMapInfo(bt);
    }
    return {
      stop() { stopped = true; if (raf) cancelAnimationFrame(raf); savePos(); },
      zoom(f) { zoomAt(f, W / 2, H / 2); },
      reset() { delete MAP.pos[bt]; delete MAP.view[bt]; renderMap(true); },
      select(id) { MAP.sel[bt] = id; highlight(); showMapInfo(bt); },
      filter() { highlight(); },
      frame: showFrame,
      whatif() { applyWhatIf(); showMapInfo(bt); },
    };
  };

  // ------------------------------------------------------------ floor-plan layout of the map
  MAP.layout = store.get("z2mt.mapLayout") === "floor" ? "floor" : "graph";
  const FP = { floors: null, areas: null, loading: false, hover: {} };
  const loadFloors = async () => {
    if (FP.loading || FP.floors) return;
    FP.loading = true;
    try { const r = await api("api/areas"); FP.areas = r.areas || []; FP.floors = r.floors || []; if (!state.areas) state.areas = FP.areas; }
    catch (e) { FP.areas = []; FP.floors = []; }
    FP.loading = false;
    if (onMap() && MAP.layout === "floor") renderMap(true);
  };
  const layoutToggle = () => `<div class="chips" role="group" aria-label="${esc(t("map.layout"))}">${[["graph", "map.layout_graph"], ["floor", "map.layout_floor"]].map(([k, l]) => `<button class="chip" data-maplayout="${k}" aria-pressed="${MAP.layout === k}">${ic("check", "s18")}${th(l)}</button>`).join("")}</div>`;
  const NAMES = [["all", "map.names_all"], ["routers", "map.names_routers"], ["off", "map.names_off"]];
  const namesToggle = () => `<div class="map-names"><span>${th("map.names")}</span><div class="chips" role="group" aria-label="${esc(t("map.names_aria"))}">${NAMES.map(([k, l]) => `<button class="chip" data-mapnames="${k}" aria-pressed="${MAP.names === k}">${ic("check", "s18")}${th(l)}</button>`).join("")}</div></div>`;
  // Switching names only swaps a class, so the layout, zoom and selection stay put.
  const applyMapNames = () => {
    document.querySelectorAll("[data-mapnames]").forEach((c) => c.setAttribute("aria-pressed", String(c.dataset.mapnames === MAP.names)));
    document.querySelectorAll("svg.map, .fp").forEach((el) => NAMES.forEach(([k]) => el.classList.toggle(`names-${k}`, k === MAP.names)));
    Object.values(MAP.sims).forEach((s) => s.relayout?.());
  };
  const FP_LINKS = [["off", "map.links_off"], ["problems", "map.links_problems"], ["all", "map.links_all"]];
  const linksToggle = () => `<div class="map-names"><span>${th("map.links")}</span><div class="chips" role="group" aria-label="${esc(t("map.links_aria"))}">${FP_LINKS.map(([k, l]) => `<button class="chip" data-fplinks="${k}" aria-pressed="${MAP.links === k}">${ic("check", "s18")}${th(l)}</button>`).join("")}</div></div>`;
  // Dots show each device's own link quality; the line part of the legend follows the Links switch.
  const fpLegend = () => `<div class="map-legend lines fp-legend"><span><i style="background:var(--text)"></i>${term("coordinator", th("map.coordinator"))}</span><span><i style="background:var(--success)"></i>${th("signal.strong")}</span><span><i style="background:var(--warning)"></i>${th("signal.fair")}</span><span><i style="background:var(--error)"></i>${th("signal.weak")}</span><span><i style="background:var(--disabled)"></i>${th("map.fp_no_scan")}</span><span><i class="hollow"></i>${esc(STATUS.offline.label)}</span><span>${th("map.fp_router_bigger")}</span>${MAP.links === "problems" ? `<span><b style="background:var(--error)"></b>${th("map.fp_weak_link")}</span><span><b class="dashed"></b>${th("map.fp_other_floor")}</span>` : ""}${MAP.links === "all" ? `<span title="${esc(t("map.likely_route_tip"))}"><b class="dashed"></b>${term("route", th("map.likely_route"))}</span>` : ""}<span><b class="route"></b>${th("map.fp_route_line")}</span></div>`;
  document.addEventListener("click", (e) => {
    const lb = e.target.closest("[data-fplinks]");
    if (lb) {
      MAP.links = lb.dataset.fplinks; store.set("z2mt.mapLinks", MAP.links);
      document.querySelectorAll("[data-fplinks]").forEach((c) => c.setAttribute("aria-pressed", String(c.dataset.fplinks === MAP.links)));
      document.querySelectorAll(".fp-legend").forEach((el) => (el.outerHTML = fpLegend()));
      Object.values(MAP.sims).forEach((x) => x.paint?.());
      return;
    }
    const nb = e.target.closest("[data-mapnames]");
    if (nb) { MAP.names = nb.dataset.mapnames; store.set("z2mt.mapNames", MAP.names); applyMapNames(); return; }
    const b = e.target.closest("[data-maplayout]");
    if (!b || b.dataset.maplayout === MAP.layout) return;
    MAP.layout = b.dataset.maplayout;
    pbCloseAll();
    store.set("z2mt.mapLayout", MAP.layout);
    renderMap(true);
  });

  // Each device's uplink: its parent from the scan, or for routers the strongest link towards the coordinator.
  const fpUplinks = (bt, g) => {
    const depth = (ieee) => { const d = state.byIeee.get(ieee); return d?.type === "Coordinator" ? 0 : d?.routing?.depth ?? null; };
    const up = new Map();
    g.links.filter((l) => l.parent).forEach((l) => up.set(l.a, { to: l.b, lqi: l.lqi, parent: true }));
    g.devs.filter((d) => d.type === "Router" && !up.has(d.ieee)).forEach((d) => {
      const own = depth(d.ieee);
      const cands = g.links.filter((l) => !l.parent && (l.a === d.ieee || l.b === d.ieee)).map((l) => ({ to: l.a === d.ieee ? l.b : l.a, lqi: l.lqi, parent: false }))
        .filter((c) => { const o = depth(c.to); return own === null || o === null || o < own; })
        .sort((p, q) => (q.lqi || 0) - (p.lqi || 0));
      if (cands[0]) up.set(d.ieee, cands[0]);
    });
    return up;
  };

  const fpName = (ieee) => { const d = state.byIeee.get(ieee); return d?.type === "Coordinator" ? t("map.coordinator") : nameOf(d) || ieee; };
  const fpHtml = (bt) => {
    const g = mapGraph(bt);
    const devs = g.historic ? g.devs : state.data.devices.filter((d) => d.instance === bt && d.status !== "removed");
    const up = fpUplinks(bt, g);
    const areaByName = new Map((FP.areas || []).map((a) => [a.name, a]));
    const floorById = new Map((FP.floors || []).map((f) => [f.id, f]));
    const coord = devs.find((d) => d.type === "Coordinator");
    const noArea = t("map.no_area");
    // floor key -> area name -> devices
    const groups = new Map();
    devs.forEach((d) => {
      if (d === coord && !d.area) return;
      const a = d.area ? areaByName.get(d.area) : null;
      const fk = !d.area ? "~none" : a?.floor_id && floorById.has(a.floor_id) ? a.floor_id : "~other";
      const areas = groups.get(fk) || groups.set(fk, new Map()).get(fk);
      const key = d.area || noArea;
      (areas.get(key) || areas.set(key, []).get(key)).push(d);
    });
    const floorOrder = [...groups.keys()].sort((x, y) => {
      const rank = (k) => (k === "~none" ? 3 : k === "~other" ? 2 : 1);
      if (rank(x) !== rank(y)) return rank(x) - rank(y);
      const fx = floorById.get(x), fy = floorById.get(y);
      return (fy?.level ?? -999) - (fx?.level ?? -999) || collator.compare(fx?.name || "", fy?.name || "");
    });
    const kindOrder = { Coordinator: 0, Router: 1, EndDevice: 2 };
    const devBtn = (d) => {
      const u = up.get(d.ieee);
      const isCoord = d.type === "Coordinator";
      const label = [fpName(d.ieee), d.type === "EndDevice" ? t("map.battery_device") : typeLabel(d.type), u ? t("map.fp_via", { name: fpName(u.to), lqi: u.lqi ?? "?" }) : !isCoord ? t("map.fp_not_scanned") : ""].filter(Boolean).join(" · ");
      return `<button class="fp-dev ${isCoord ? "coord" : d.type === "Router" ? "router" : "end"} ${!u && !isCoord ? "noscan" : ""} ${!isCoord && statusOf(d) !== "active" ? "offline" : ""}" data-fpdev="${esc(d.ieee)}" aria-label="${esc(label)}"><i style="--c:${isCoord ? "var(--text)" : u ? lqiCol(u.lqi) : "var(--disabled)"}"></i><span>${esc(fpName(d.ieee))}</span></button>`;
    };
    const ranks = g.historic ? new Map() : placeRank(bt);
    const areaBox = (area, list) => {
      const rank = area === noArea ? 0 : ranks.get(area) || 0;
      const linked = list.map((d) => up.get(d.ieee)).filter((u) => u && u.lqi !== null && u.lqi !== undefined);
      const weak = linked.length && linked.every((u) => u.lqi < 50);
      const via = weak && new Set(linked.map((u) => u.to)).size === 1 ? state.byIeee.get(linked[0].to) : null;
      const viaName = via ? (via.type === "Coordinator" ? t("map.fp_the_coordinator") : nameOf(via) || via.ieee) : "";
      list.sort((a, b) => (kindOrder[a.type] ?? 3) - (kindOrder[b.type] ?? 3) || collator.compare(nameOf(a) || "~", nameOf(b) || "~"));
      return `<div class="fp-area ${weak ? "weak" : ""} ${rank ? "suggest" : ""} ${area === noArea ? "none" : ""}" data-fparea="${esc(area === noArea ? "" : area)}"><div class="fp-area-h">${esc(area)}<span class="n">${list.length}</span></div>
        ${rank ? `<div class="fp-flag sug">${ic("power-plug", "s18")}${th("place.flag", { rank })}</div>` : ""}
        ${weak ? `<div class="fp-flag">${ic("alert", "s18")}${via ? th("map.fp_weak_via", { n: linked.length, name: esc(viaName) }) : th("map.fp_weak", { n: linked.length })}</div>` : ""}
        <div class="fp-devs">${list.map(devBtn).join("")}</div></div>`;
    };
    const floorLabel = (k) => (k === "~none" ? t("map.fp_no_area") : k === "~other" ? t(FP.floors?.length ? "map.fp_other_areas" : "map.fp_areas") : floorById.get(k).name);
    return `<div class="fp names-${MAP.names}" id="fp-${esc(bt)}"><svg class="fp-lines" aria-hidden="true"></svg><div class="fp-tip" hidden></div>
      ${coord && !coord.area ? `<section class="fp-floor"><div class="fp-areas"><div class="fp-area coord-box"><div class="fp-devs">${devBtn(coord)}</div></div></div></section>` : ""}
      ${floorOrder.map((fk) => `<section class="fp-floor"><div class="fp-floor-h">${esc(floorLabel(fk))}</div><div class="fp-areas">${[...groups.get(fk).entries()].sort((a, b) => collator.compare(a[0], b[0])).map(([a, list]) => areaBox(a, list)).join("")}</div></section>`).join("")}
      <div class="fp-route" aria-live="polite"></div>
    </div>`;
  };

  // Each device's route to the coordinator: its uplink, then that router's uplink, and so on.
  // Stops at a missing uplink or a loop; done is true only when the coordinator is reached.
  const fpRoute = (up, id) => {
    const hops = [id], seen = new Set(hops);
    for (let cur = id; ;) {
      if (state.byIeee.get(cur)?.type === "Coordinator") return { hops, done: true };
      const u = up.get(cur);
      if (!u || seen.has(u.to)) return { hops, done: false };
      hops.push(u.to); seen.add(u.to); cur = u.to;
    }
  };

  const startFloorPlan = (bt, root) => {
    const g = mapGraph(bt);
    const up = fpUplinks(bt, g);
    const svg = root.querySelector(".fp-lines"), tip = root.querySelector(".fp-tip"), routeBox = root.querySelector(".fp-route");
    const els = new Map([...root.querySelectorAll("[data-fpdev]")].map((el) => [el.dataset.fpdev, el]));
    const rooms = [...root.querySelectorAll("[data-fparea]")];
    const areaByName = new Map((FP.areas || []).map((a) => [a.name, a]));
    const areaOf = (id) => state.byIeee.get(id)?.area || "";
    const floorOf = (id) => areaByName.get(areaOf(id))?.floor_id || null;
    const lines = [...up.entries()].filter(([a, u]) => els.has(a) && els.has(u.to)).map(([a, u]) => {
      const fa = floorOf(a), fb = floorOf(u.to);
      return { a, b: u.to, lqi: u.lqi, parent: u.parent, weak: u.lqi !== null && u.lqi !== undefined && u.lqi < 50, cross: !!fa && !!fb && fa !== fb };
    });
    const lineFrom = new Map(lines.map((l) => [l.a, l]));
    // Dot centres are measured once per layout change; hover and selection only repaint the lines.
    let pos = new Map();
    const measure = () => {
      const box = root.getBoundingClientRect();
      pos = new Map([...els].map(([id, el]) => { const r = el.querySelector("i").getBoundingClientRect(); return [id, [r.left + r.width / 2 - box.left, r.top + r.height / 2 - box.top]]; }));
      svg.setAttribute("width", root.scrollWidth); svg.setAttribute("height", root.scrollHeight);
    };
    const path = (l, stroke, cls, dashed, title) => {
      const [x1, y1] = pos.get(l.a), [x2, y2] = pos.get(l.b);
      // Bow each line sideways by up to 60px, upwards or to the right, so links stacked in one column don't sit on top of each other.
      const len = Math.hypot(x2 - x1, y2 - y1) || 1, off = Math.min(60, len * 0.15);
      let nx = (y1 - y2) / len, ny = (x2 - x1) / len;
      if (0.3 * nx - ny < 0) { nx = -nx; ny = -ny; }
      return `<path class="${cls}" d="M${x1.toFixed(1)},${y1.toFixed(1)} Q${((x1 + x2) / 2 + nx * off).toFixed(1)},${((y1 + y2) / 2 + ny * off).toFixed(1)} ${x2.toFixed(1)},${y2.toFixed(1)}" stroke="${stroke}" ${dashed ? 'stroke-dasharray="5 4"' : ""}><title>${esc(title)}</title></path>`;
    };
    const lqiTitle = (l) => t(l.parent ? "map.fp_lqi" : "map.fp_likely_lqi", { lqi: l.lqi ?? "?" });
    const plain = (l, cls) => path(l, lqiCol(l.lqi), cls, !l.parent, lqiTitle(l));
    const routeHtml = (sel) => {
      if (!sel) return th("map.fp_route_hint");
      if (state.byIeee.get(sel)?.type === "Coordinator") return th("map.fp_route_coord");
      const r = fpRoute(up, sel);
      const names = r.hops.map((id) => `<b>${esc(fpName(id))}</b>`).join(" → ");
      return `${names} · ${r.done ? th("map.fp_route_hops", { n: r.hops.length - 1, lqi: esc(up.get(sel)?.lqi ?? "?") }) : r.hops.length > 1 ? th("map.fp_route_unknown", { name: esc(fpName(r.hops[r.hops.length - 1])) }) : th("map.fp_route_none")}`;
    };
    const paint = () => {
      const sel = els.has(MAP.sel[bt]) ? MAP.sel[bt] : null;
      const hover = sel ? null : FP.hover[bt] ?? null;
      const route = sel ? fpRoute(up, sel).hops : [];
      const onRoute = new Set(route);
      const kids = new Set(sel ? lines.filter((l) => l.b === sel).map((l) => l.a) : []);
      let out = "";
      // Base lines from the Links switch: all of them, only the problems, or none.
      const fade = sel ? "dim" : hover !== null ? "faint" : "";
      if (MAP.links === "all") lines.forEach((l) => (out += plain(l, fade)));
      else if (MAP.links === "problems") lines.filter((l) => l.weak || l.cross).forEach((l) => (out += path(l, l.weak ? "var(--error)" : "var(--text-2)", `prob ${fade}`, l.cross, l.cross && !l.weak ? t("map.fp_other_floor_lqi", { lqi: l.lqi ?? "?" }) : lqiTitle(l))));
      // Hovered room: the links leaving it.
      if (hover !== null) lines.filter((l) => areaOf(l.a) === hover && areaOf(l.b) !== hover).forEach((l) => (out += plain(l, "hot")));
      // Selected device: the devices that connect through it, then its whole route on top.
      if (sel) {
        lines.filter((l) => l.b === sel).forEach((l) => (out += plain(l, "")));
        route.slice(0, -1).forEach((id) => { const l = lineFrom.get(id); if (l) out += path(l, "var(--primary)", "route", !l.parent, lqiTitle(l)); });
      }
      const wi = wiMarks(bt);
      if (wi) wi.move.forEach((to, id) => { if (pos.has(id) && pos.has(to)) out += path({ a: id, b: to }, "var(--warning)", "wi-line", true, t("whatif.legend_line")); });
      root.classList.toggle("wi-on", !!wi);
      els.forEach((el, id) => { el.classList.toggle("wi-gone", wi?.gone === id); el.classList.toggle("wi-move", !!wi?.move.has(id)); el.classList.toggle("wi-orphan", !!wi?.orphan.has(id)); });
      svg.innerHTML = out;
      els.forEach((el, id) => {
        el.classList.toggle("dim", !!sel && !onRoute.has(id) && !kids.has(id));
        el.classList.toggle("near", !!sel && id !== sel && onRoute.has(id));
        el.classList.toggle("onroute", !!sel && id !== sel && onRoute.has(id));
        el.setAttribute("aria-pressed", String(id === sel));
      });
      rooms.forEach((el) => el.classList.toggle("hot", hover !== null && el.dataset.fparea === hover));
      const html = routeHtml(sel);
      if (routeBox.innerHTML !== html) routeBox.innerHTML = html;
    };
    const draw = () => { measure(); paint(); };
    const showTip = (el) => {
      const id = el.dataset.fpdev, u = up.get(id), p = pos.get(id);
      if (!p) return;
      tip.innerHTML = `<b>${esc(fpName(id))}</b>${u ? ` · ${th("map.fp_tip_via", { name: esc(fpName(u.to)), lqi: esc(u.lqi ?? "?") })}` : state.byIeee.get(id)?.type !== "Coordinator" ? ` · ${th("map.fp_not_scanned")}` : ""}`;
      tip.hidden = false;
      const w = tip.offsetWidth, h = tip.offsetHeight;
      tip.style.left = `${Math.max(4, Math.min(p[0] - w / 2, root.clientWidth - w - 4))}px`;
      tip.style.top = `${p[1] - h - 12 < 0 ? p[1] + 14 : p[1] - h - 12}px`;
    };
    const mouse = (ev) => ev.pointerType === "mouse" || ev.pointerType === "pen";
    root.addEventListener("pointerover", (ev) => {
      if (!mouse(ev)) return;
      const dev = ev.target.closest("[data-fpdev]");
      if (dev) showTip(dev);
      const room = ev.target.closest("[data-fparea]");
      const area = room ? room.dataset.fparea : null;
      if (area !== (FP.hover[bt] ?? null)) { FP.hover[bt] = area; paint(); }
    });
    root.addEventListener("pointerout", (ev) => { const dev = ev.target.closest("[data-fpdev]"); if (dev && !dev.contains(ev.relatedTarget)) tip.hidden = true; });
    root.addEventListener("pointerleave", () => { tip.hidden = true; if ((FP.hover[bt] ?? null) !== null) { FP.hover[bt] = null; paint(); } });
    root.addEventListener("click", (ev) => {
      const b = ev.target.closest("[data-fpdev]");
      MAP.sel[bt] = b && MAP.sel[bt] !== b.dataset.fpdev ? b.dataset.fpdev : null;
      paint(); showMapInfo(bt);
    });
    const ro = typeof ResizeObserver === "function" ? new ResizeObserver(() => draw()) : null;
    if (ro) ro.observe(root); else window.addEventListener("resize", draw);
    draw();
    showMapInfo(bt);
    return {
      stop() { if (ro) ro.disconnect(); else window.removeEventListener("resize", draw); },
      zoom() {}, reset() {}, relayout: draw, paint, whatif() { paint(); showMapInfo(bt); },
      // Live updates between scans: only online/offline can change, so the dots are patched in place.
      refresh() { els.forEach((el, id) => { const d = state.byIeee.get(id); if (d && d.type !== "Coordinator") el.classList.toggle("offline", statusOf(d) !== "active"); }); },
      select(id) { MAP.sel[bt] = id; paint(); showMapInfo(bt); els.get(id)?.scrollIntoView({ block: "nearest" }); },
    };
  };

