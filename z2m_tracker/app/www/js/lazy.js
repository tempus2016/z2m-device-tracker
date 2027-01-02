// Shepherd sidebar script (lazy): the pages loaded on demand, and the small helpers they share with the first screen.
// Plain scripts with no build step: they share one global scope and index.html loads them in order.
"use strict";
  // ------------------------------------------------------------ parts loaded on demand
  // index.html loads what Health, Devices, Upkeep and a device's page need. The scripts below are added
  // the first time a page asks for them, in this order within a part, and all of them one by one once
  // the first screen is idle. Each file is in one part only; tests/test_sidebar_files.py checks the lists.
  const PARTS = {
    network: ["coverage", "network", "map", "playback", "marks", "btcoverage", "groups", "zlog", "zsetup"],
    settings: ["rules", "settings"],
    activity: ["activity"],
    setup: ["setup"],
    palette: ["palette"],
    replay: ["replay"],
    holiday: ["holiday"],
    batteryday: ["batteryday"],
    helper: ["helper"],
    guided: ["guided"],
    repairs: ["repairs"],
    devsettings: ["devsettings"],
    removal: ["removal", "netchange"],
    standin: ["standin"],
    walk: ["walk"],
    goals: ["goals"],
    photo: ["photo"],
    advice: ["advice"],
    fwreport: ["fwreport"],
    cells: ["cells"],
    migration: ["migration"],
    picks: ["picks"],
    zhanet: ["zhanet"],
    zadmin: ["zadmin", "zoptions", "znews"],
  };
  // The part a view needs before it can draw, and the part that adds an action a button can ask for first.
  const VIEW_PART = { network: "network", settings: "settings", activity: "activity" };
  const ACT_PART = { "setup-open": "setup", palette: "palette", "replay-open": "replay", "holiday-open": "holiday", "batday-open": "batteryday", "helper-open": "helper", "guide-open": "guided", "repair-add": "repairs", "repair-edit": "repairs", "repair-remove": "repairs", "devset-restore": "devsettings", "devset-keep": "devsettings", "devset-check": "devsettings", "devset-copy": "devsettings", "removal-open": "removal", "standin-add": "standin", "standin-remove": "standin", "walk-open": "walk", "photo-edit": "photo", "photo-view": "photo", "photo-remove": "photo", "advice-open": "advice", "fwrep-open": "fwreport", "cell-add": "cells", "cell-open": "cells", "cell-state": "cells", "cells-edit": "cells", "migration-open": "migration", "netchange-open": "removal", "grp-leave-all": "network", "zgroup-new": "zhanet", "zgroup-edit": "zhanet", "zgroup-delete": "zhanet", zbind: "zhanet", "zbind-again": "zhanet", zunbind: "zhanet", "pick-open": "picks", "pick-add": "picks", "pick-limit": "picks", "pick-remove": "picks", "za-remove": "zadmin", "za-unblock": "zadmin", "za-interview": "zadmin", "za-news": "zadmin", "put-back": "zadmin", "put-back-no": "zadmin", "za-restart": "zadmin", "za-options": "zadmin", "za-unbind-all": "zadmin", "za-reporting": "zadmin" };
  // The page's policy runs a script only with this response's nonce: a script added here carries the same one.
  const LAZY = { nonce: document.currentScript?.nonce || "", done: new Set(), jobs: {}, failed: new Set(), waiting: new Set(), tried: new Set() };
  const partReady = (part) => PARTS[part].every((f) => LAZY.done.has(f));
  const loadScript = (file) => new Promise((resolve, reject) => {
    const s = document.createElement("script");
    s.src = `js/${file}.js`; s.nonce = LAZY.nonce; s.async = false;
    s.addEventListener("load", () => { LAZY.done.add(file); resolve(); });
    s.addEventListener("error", () => { s.remove(); reject(new Error(`js/${file}.js`)); });
    document.body.append(s);
  });
  // need("network") resolves when every script of the part has run. A failed load can be asked for again.
  const need = (part) => {
    if (partReady(part)) return Promise.resolve();
    LAZY.jobs[part] ||= (async () => {
      try { for (const f of PARTS[part]) if (!LAZY.done.has(f)) await loadScript(f); }
      finally { delete LAZY.jobs[part]; }
    })();
    return LAZY.jobs[part];
  };
  // For a button: true once the part is there, or a message when it could not be loaded.
  const needPart = async (part) => {
    try { await need(part); return true; }
    catch (err) { snack(t("lazy.failed"), ERR_MS); return false; }
  };
  // The part the view on screen still waits for, or null.
  const viewPart = () => { const p = VIEW_PART[state.view]; return p && !partReady(p) ? p : null; };
  // render() calls this in place of the view's own draw. The view is left empty for a moment, so a part that
  // arrives at once (the usual case) shows no "Loading…" flash; a load that failed offers Retry.
  const partWait = (part) => {
    const v = $("#view");
    if (LAZY.failed.has(part)) {
      v.innerHTML = `<div class="card part-wait" role="alert">${emptyState("alert", th("lazy.failed"), `<p>${th("lazy.failed_text")}</p><p><button class="btn" data-act="part-retry" data-part="${esc(part)}">${ic("refresh", "s18")}${th("ota.retry")}</button></p>`)}</div>`;
      return;
    }
    if (!v.querySelector(".part-wait")) {
      v.innerHTML = '<div class="part-wait" hidden></div>';
      setTimeout(() => { const w = v.querySelector(".part-wait[hidden]"); if (w && viewPart() === part) w.outerHTML = `<div class="card part-wait" role="status">${emptyState("refresh", th("common.loading"), "")}</div>`; }, 250);
    }
    if (LAZY.waiting.has(part)) return;
    LAZY.waiting.add(part);
    need(part).catch(() => LAZY.failed.add(part)).then(() => { LAZY.waiting.delete(part); if (VIEW_PART[state.view] === part) render(); });
  };
  const partRetry = (part) => { LAZY.failed.delete(part); render(); };
  // Once the first screen is drawn: fetch the rest in the background, one part at a time, so the other tabs
  // open at once. Not when the browser asks to save data.
  const whenIdle = (fn) => (window.requestIdleCallback ? requestIdleCallback(fn, { timeout: 5000 }) : setTimeout(fn, 1500));
  const preloadParts = () => {
    if (navigator.connection?.saveData) return;
    const next = () => {
      const part = Object.keys(PARTS).find((p) => !partReady(p) && !LAZY.tried.has(p));
      if (!part) return;
      LAZY.tried.add(part);
      whenIdle(() => need(part).then(next, next));
    };
    next();
  };
  // Ctrl+K, Cmd+K or "/" before the search has loaded: load it, then open it. After that palette.js's own keys answer.
  document.addEventListener("keydown", (e) => {
    if (partReady("palette")) return;
    const k = (e.ctrlKey || e.metaKey) && !e.altKey && !e.shiftKey && e.key.toLowerCase() === "k";
    const a = document.activeElement;
    const typing = ["INPUT", "TEXTAREA", "SELECT"].includes(a?.tagName) || a?.isContentEditable;
    const slash = e.key === "/" && !e.ctrlKey && !e.metaKey && !e.altKey && !typing;
    if ((!k && !slash) || document.querySelector("dialog[open]:not(#more)")) return;
    e.preventDefault();
    needPart("palette").then((ok) => { if (ok && !$("#paletteDlg").open) actions.palette(); });
  }, true);

  // ------------------------------------------------------------ shared with network.js (loaded on demand)
  // Upkeep > Updates is its own view (the firmware list) shown under Upkeep's sub-tabs.
  const subNav = (view) => `<nav class="sub-tabs" role="tablist" aria-label="${esc(t(`tabs.${view}`))}">${subsOf(view).map((k) => {
    const isView = view === "upkeep" && k === "updates";
    const on = isView ? state.view === "updates" : state.view === view && state.sub[view] === k;
    const n = isView ? otaBadgeCount() : 0;
    return `<button class="tab" role="tab" id="sub-${k}" ${isView ? 'data-view="updates"' : `data-sub="${view}/${k}"`} aria-selected="${on}" tabindex="${on ? 0 : -1}">${th(isView ? "tabs.updates" : k === "signal" && quietNet(listNet()) ? "tabs.devices" : `sub.${k}`)}${n ? ` <span class="badge info">${n}</span>` : ""}</button>`;
  }).join("")}</nav>`;
  // An empty section of Network or Upkeep.
  const subEmpty = (icon, key) => `<div class="card">${emptyState(icon, th(`sub.empty_${key}`), `<p>${th(`sub.empty_${key}_text`)}</p>`)}</div>`;
  const onMap = () => state.view === "network" && state.sub.network === "map" && pickedNet() !== "all";
  // With more than one Zigbee2MQTT, a picker above the sub-tabs: All networks (an overview card per network),
  // or one network, which the sub-tabs then show on their own. With one network nothing changes.
  const multiNet = () => (state.data?.instances || []).length > 1;
  const pickedNet = () => {
    if (!multiNet()) return null;
    return state.net === "all" || state.data.instances.includes(state.net) ? state.net : state.data.instances[0];
  };
  // The networks a section shows: the picked one, or all of them.
  const netsShown = () => { const p = pickedNet(); return p && p !== "all" ? [p] : state.data.instances; };
  // The Wi-Fi, Z-Wave and hub networks have no mesh map: their Network view is a list (signal, or nodes).
  const listNet = () => {
    const p = pickedNet(), only = state.data?.instances?.length === 1 ? state.data.instances[0] : null;
    const net = p && p !== "all" ? p : only;
    return net === "wifi" || net === "zwave" || net === "bluetooth" || quietNet(net) ? net : null;
  };
  const netIsWifi = () => listNet() !== null;
  // A Z-Wave node's route, reply time and status, for its page here and the node list in network.js.
  const zwRoute = (d) => { const r = d.zwave?.route; return r == null ? null : r.length ? t("zwave.via", { nodes: r.join(" → ") }) : t("zwave.direct"); };
  const zwRtt = (ms) => (ms == null ? null : ms >= 1000 ? `${(ms / 1000).toFixed(1)} s` : `${Math.round(ms)} ms`);
  const zwTag = (d) => { const s = d.zwave?.status || "unknown"; return `<span class="pill"${s === "dead" ? ' style="color:var(--error-text)"' : ""}>${th(`zwave.status.${s}`)}</span>`; };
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
  // A hub device's page: what Home Assistant knows about its connection. The Zigbee link comes from Hue's
  // connectivity sensor, which is off by default there.
  const hubCard = (d) => {
    const h = d.hub || {};
    const rows = [
      h.link ? [th("hub.link"), th(`hub.link.${h.link}`)] : null,
      [th("wifi.col.signal"), `<span class="muted">${th("hub.no_signal")}</span>`],
      h.address ? [th("hub.address"), `<span translate="no" class="mono">${esc(h.address)}</span>`] : null,
      d.software_build_id ? [term("firmware", th("page.connection.firmware")), esc(d.software_build_id)] : null,
    ].filter(Boolean);
    return `<div class="kv">${rows.map(([k, v]) => `<div><span>${k}</span><b>${v}</b></div>`).join("")}</div>${d.protocol === "hue" && !h.link ? `<p class="tnote">${th("hub.link_hint")}</p>` : ""}`;
  };
  // A picked device's page: what is followed in Home Assistant, and when it counts as offline.
  const pickedCard = (d) => {
    const p = d.picked || {};
    const rows = [
      [th("picks.follows"), p.kind === "device" ? th("picks.device_n", { n: p.entities || 0 }) : `<span translate="no" class="mono pick-id">${esc(p.entity_id || "")}</span>`],
      [th("picks.offline_when"), th(p.every ? "picks.offline_limit" : "picks.offline_plain", { n: p.every || 0 })],
      p.why && p.why !== "no_change" && d.availability === "offline" ? [th("picks.why"), th(`picks.why.${p.why}`)] : null,
    ].filter(Boolean);
    const acts = d.status === "removed" ? "" : `<div class="row-actions"><button class="btn" data-act="pick-limit" data-key="${esc(d.ieee)}">${ic("pencil", "s18")}${th("picks.limit")}</button></div>`;
    return `<div class="kv">${rows.map(([k, v]) => `<div><span>${k}</span><b>${v}</b></div>`).join("")}</div>${acts}`;
  };
  // Bluetooth receivers: built-in adapters and proxies.
  const btRx = () => state.data.bluetooth?.receivers || [];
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
  // Matter's Thread side (state.data.thread, built by thread.py): the Thread networks, the border routers
  // and the devices no Thread network could be read for. Shown on Network with the Matter network picked.
  const netIsMatter = () => {
    const p = pickedNet(), only = state.data?.instances?.length === 1 ? state.data.instances[0] : null;
    return (p && p !== "all" ? p : only) === "matter";
  };
  // ------------------------------------------------------------ shared with settings.js (loaded on demand)
  // The source a network belongs to.
  const stackOfNet = (bt) => (OTHER_NETS.includes(bt) ? bt : "z2m");
  // A size in bytes, for the storage card and a Wi-Fi device's free memory.
  const fmtSize = (n) => { const a = Math.abs(n); return a < 1024 ? `${Math.round(n)} B` : a < 1048576 ? `${(n / 1024).toFixed(a < 10240 ? 1 : 0)} KB` : a < 1073741824 ? `${(n / 1048576).toFixed(1)} MB` : `${(n / 1073741824).toFixed(2)} GB`; };
  // Settings on a phone shows the list of sections, or the one section that is open.
  const setPhone = () => matchMedia("(max-width: 600px)").matches;
  // Copy text, with the old way for a page on plain http.
  const fbCopy = async (text, done = "feedback.copied") => {
    try { if (navigator.clipboard && window.isSecureContext) { await navigator.clipboard.writeText(text); snack(t(done)); return; } } catch (e) { /* plain http: fall back */ }
    const ta = document.createElement("textarea");
    ta.value = text; ta.setAttribute("readonly", ""); ta.style.cssText = "position:fixed;top:0;left:0;opacity:0";
    document.body.append(ta); ta.select();
    let ok = false; try { ok = document.execCommand("copy"); } catch (e) { ok = false; }
    ta.remove(); snack(t(ok ? done : "feedback.copy_failed"));
  };
  // An out-of-range number goes back to the saved value, with a note under the field saying why.
  // The note stays until the next save re-renders the view, so it can't be missed like a snackbar.
  const rangeError = (el, old) => {
    el.value = old;
    const row = el.closest(".set-row"), id = `${el.dataset.num || el.id}-err`;
    let msg = row.querySelector(".field-err");
    if (!msg) { msg = document.createElement("div"); msg.className = "field-err"; msg.id = id; msg.setAttribute("role", "alert"); row.querySelector(".text").append(msg); }
    msg.textContent = t("settings.number_reverted", { min: el.min, max: el.max, old });
    el.setAttribute("aria-describedby", id); el.setAttribute("aria-invalid", "true");
  };
  const saveSettings = async (changes) => {
    try {
      const res = await api("api/settings", { changes });
      state.settings = res;
      if (state.view === "settings") renderSettings(false);
      snack(res.persisted ? t("common.saved") : t("settings.not_persisted"), res.persisted ? 1600 : 5000);
      load();
      return true;
    } catch (err) { snack(t("settings.save_failed", { error: err.message }), 4000); if (state.view === "settings") renderSettings(false); return false; }
  };
  // ------------------------------------------------------------ shared with activity.js (loaded on demand)
  // Rows the Activity log shows before "Show more".
  const LOG_PAGE = 100;

