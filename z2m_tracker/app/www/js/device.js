// Shepherd sidebar script, part 9 of 12 (device): chart hover, more-info, ping, commands, trends, messages, device page.
// Plain scripts with no build step: they share one global scope and index.html loads them in order.
"use strict";
  // ------------------------------------------------------------ chart hover
  // A chart opts in with hoverAttrs(key, data) on its plot element (the <svg>, or the div holding the bars).
  // data.p holds one entry per point: [x %, y % or null, heading, ...value lines]. For bar charts
  // (data.bars) entry i belongs to the i-th <i> bar and x comes from the bar itself. data.m holds
  // markers ([x %, text]) that add a line when the pointer is within a few pixels of them.
  // One delegated listener serves every chart. Live re-renders replace the chart's DOM, so a
  // MutationObserver moves the guide and box onto the new chart with the same key.
  const hoverAttrs = (key, data) => `data-chart="${esc(key)}" data-points="${esc(JSON.stringify(data))}"`;
  const fmtHover = (ts, hourly) => intl((l) => new Date(ts * 1000).toLocaleString(l, hourly ? { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" } : { day: "numeric", month: "short" }));
  const pctX = (x, W) => +((x / W) * 100).toFixed(2);
  const HOVER = { plot: null, key: null, cx: 0, els: null, bar: null };
  const hoverEls = () => {
    if (!HOVER.els) {
      const mk = (cls) => Object.assign(document.createElement("div"), { className: cls });
      HOVER.els = { guide: mk("hov-guide"), dot: mk("hov-dot"), tip: mk("hov-tip") };
      HOVER.els.tip.setAttribute("aria-hidden", "true");
    }
    return HOVER.els;
  };
  const hoverHide = () => {
    if (HOVER.els) Object.values(HOVER.els).forEach((el) => el.remove());
    HOVER.bar?.classList.remove("hov-on");
    HOVER.plot = HOVER.key = HOVER.bar = null;
  };
  const hoverShow = (plot, cx) => {
    let data;
    try { data = JSON.parse(plot.dataset.points); } catch (e) { return hoverHide(); }
    const pts = data.p || [];
    if (!pts.length) return hoverHide();
    const host = plot instanceof SVGElement ? plot.parentElement : plot;
    const hr = host.getBoundingClientRect(), pr = plot.getBoundingClientRect();
    if (!pr.width) return hoverHide();
    let i = 0, gx, gy = null, bar = null, best = Infinity;
    if (data.bars) {
      const kids = [...plot.querySelectorAll(":scope > i")];
      kids.forEach((k, j) => { const r = k.getBoundingClientRect(), dist = Math.abs(r.left + r.width / 2 - cx); if (dist < best) { best = dist; i = j; } });
      bar = kids[i];
      if (!bar || !pts[i]) return hoverHide();
      const r = bar.getBoundingClientRect();
      gx = r.left + r.width / 2 - hr.left;
    } else {
      pts.forEach((p, j) => { const dist = Math.abs(pr.left + (p[0] / 100) * pr.width - cx); if (dist < best) { best = dist; i = j; } });
      gx = pr.left - hr.left + (pts[i][0] / 100) * pr.width;
      if (pts[i][1] !== null) gy = pr.top - hr.top + (pts[i][1] / 100) * pr.height;
    }
    const [, , head, ...lines] = pts[i];
    // A marker joins the box when the pointer is on it, or nearer to it than to the snapped point.
    (data.m || []).forEach(([mx, text]) => { const dist = Math.abs(pr.left + (mx / 100) * pr.width - cx); if (dist <= 12 || dist < best) lines.push(text); });
    const { guide, dot, tip } = hoverEls();
    if (HOVER.bar !== bar) { HOVER.bar?.classList.remove("hov-on"); bar?.classList.add("hov-on"); }
    HOVER.plot = plot; HOVER.key = plot.dataset.chart || null; HOVER.cx = cx; HOVER.bar = bar;
    const top = pr.top - hr.top;
    Object.assign(guide.style, { left: `${gx.toFixed(1)}px`, top: `${top.toFixed(1)}px`, height: `${pr.height.toFixed(1)}px` });
    if (guide.parentElement !== host) host.append(guide);
    if (gy === null) dot.remove();
    else {
      Object.assign(dot.style, { left: `${gx.toFixed(1)}px`, top: `${gy.toFixed(1)}px` });
      dot.style.setProperty("--hov-c", data.c || "var(--primary)");
      if (dot.parentElement !== host) host.append(dot);
    }
    tip.innerHTML = `<b>${esc(head)}</b>${lines.map((l) => `<div>${esc(l)}</div>`).join("")}`;
    if (tip.parentElement !== host) host.append(tip);
    // Beside the guide, flipped to the left when it would run past the right edge.
    const w = tip.offsetWidth;
    let left = gx + 10;
    if (left + w > hr.width) left = gx - 10 - w;
    tip.style.left = `${Math.max(0, left).toFixed(1)}px`;
    tip.style.top = `${Math.max(0, top).toFixed(1)}px`;
  };
  const hoverMove = (e) => {
    const plot = e.target.closest?.("[data-points]");
    if (plot) hoverShow(plot, e.clientX);
    else if (HOVER.plot) hoverHide();
  };
  document.addEventListener("pointermove", hoverMove, { passive: true });
  document.addEventListener("pointerdown", hoverMove, { passive: true });
  document.addEventListener("pointerout", (e) => { if (!e.relatedTarget && HOVER.plot && e.pointerType === "mouse") hoverHide(); });
  window.addEventListener("blur", hoverHide);
  new MutationObserver(() => {
    if (!HOVER.plot || HOVER.plot.isConnected) return;
    const next = HOVER.key && document.querySelector(`[data-chart="${CSS.escape(HOVER.key)}"]`);
    if (next) hoverShow(next, HOVER.cx); else hoverHide();
  }).observe(document.body, { childList: true, subtree: true });

  // ------------------------------------------------------------ more-info dialog
  // hover: { key, value: (v) => text, hourly } adds hover values to the chart.
  const sparkline = (points, { min = null, max = null, color = "var(--primary)", hover = null } = {}) => {
    if (!points || points.length < 2) return `<div class="card-content muted">${th("more.no_chart")}</div>`;
    const W = 500, H = 120, pad = 6;
    const xs = points.map((p) => p[0]), ys = points.map((p) => p[1]);
    const x0 = Math.min(...xs), x1 = Math.max(...xs), lo = min ?? Math.min(...ys), hi = max ?? Math.max(...ys);
    const sx = (x) => (x1 === x0 ? W / 2 : ((x - x0) / (x1 - x0)) * W);
    const sy = (y) => (hi === lo ? H / 2 : H - pad - ((y - lo) / (hi - lo)) * (H - pad * 2));
    const line = points.map((p) => `${sx(p[0]).toFixed(1)},${sy(p[1]).toFixed(1)}`).join(" ");
    const hov = hover ? hoverAttrs(hover.key, { c: color, p: points.map(([x, y]) => [pctX(sx(x), W), pctX(sy(y), H), fmtHover(x, hover.hourly), hover.value(y)]) }) : "";
    return `<div class="chart-wrap"><svg class="chart" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" aria-hidden="true" ${hov}>
      <line x1="0" x2="${W}" y1="${H - pad}" y2="${H - pad}" stroke="var(--divider)" vector-effect="non-scaling-stroke"/>
      <polygon points="0,${H} ${line} ${W},${H}" fill="${color}" fill-opacity="0.12"/>
      <polyline points="${line}" fill="none" stroke="${color}" stroke-width="2" vector-effect="non-scaling-stroke" stroke-linejoin="round"/></svg></div>
      <div class="chart-axis"><span>${esc(fmtDate(x0, false))}</span><span>${esc(fmtDate(x1, false))}</span></div>`;
  };
  const kv = (rows) => `<div class="kv">${rows.filter(([, v]) => v !== null && v !== undefined && v !== "").map(([k, v, mono]) => `<div><span>${k}</span><b ${mono ? 'class="mono"' : ""}>${esc(v)}</b></div>`).join("")}</div>`;
  const devLink = (ieee) => { const d = state.byIeee.get(ieee); return d ? `<a href="#${esc(ieee)}" data-open="${esc(ieee)}">${esc(nameOf(d) || ieee)}</a>` : esc(ieee); };

  // ------------------------------------------------------------ ping (mains devices)
  const PING = new Map();
  const pingResult = (d) => {
    const p = PING.get(d.ieee);
    if (!p) return "";
    const [cls, text] = p.busy ? ["", t("ping.running")] : p.ms !== undefined ? ["ok", t("ping.replied", { ms: p.ms })] : p.timeout ? ["bad", t("ping.no_reply", { s: p.seconds || 10 })] : ["bad", p.error];
    return `<div class="ping-result"><span class="ping-pill ${cls}" role="status"${p.detail ? ` title="${esc(p.detail)}"` : ""}>${esc(text)}</span></div>`;
  };
  // Rebuilding one Z-Wave node's routes (zwave_control.py): the app says "done" only when Z-Wave JS did.
  const REBUILD = new Map();
  const rebuildText = (r) => (r.busy ? t("zwave.rebuild_running") : ["done", "failed", "running", "asleep"].includes(r.state) ? t(`zwave.rebuild_${r.state}`) : r.error || "");
  const rebuildResult = (d) => { const r = REBUILD.get(d.ieee); return r ? `<div class="ping-result"><span class="ping-pill ${r.state === "done" ? "ok" : r.error || r.state === "failed" ? "bad" : ""}" role="status">${esc(rebuildText(r))}</span></div>` : ""; };
  const pingMedian = (xs) => { const o = [...xs].sort((a, b) => a - b), m = o.length >> 1; return o.length % 2 ? o[m] : (o[m - 1] + o[m]) / 2; };
  const pingChart = (d) => {
    const pts = d.metrics?.ping_daily || [];
    if (!pts.length) return d.can_ping && d.type === "Router" && !viaHa(d) ? `<div class="sub-h">${th("ping.chart_title")}</div><div class="card-content muted">${th("ping.chart_empty")}</div>` : "";
    const byDay = new Map(pts.map((p) => [p[0], p[1]]));
    const last = pts[pts.length - 1][0], days = Array.from({ length: 14 }, (_, i) => last - (13 - i) * 86400);
    const vals = pts.map((p) => p[1]).filter((v) => v !== null);
    const hi = Math.max(200, ...vals), base = vals.length ? pingMedian(vals.slice(0, Math.max(1, Math.ceil(vals.length / 2)))) : 0;
    const hov = days.map((day) => { const v = byDay.get(day); return [null, null, fmtHover(day, false), v === undefined ? t("chart.no_data") : v === null ? t("chart.no_reply") : t("chart.reply", { value: v })]; });
    const bars = days.map((day, i) => {
      if (!byDay.has(day)) return `<i class="gap" role="img" aria-label="${esc(`${hov[i][2]}: ${hov[i][3]}`)}"></i>`;
      const v = byDay.get(day);
      if (v === null) return `<i class="none" role="img" aria-label="${esc(`${hov[i][2]}: ${hov[i][3]}`)}"></i>`;
      const cls = v > 3 * base && v > 150 ? "bad" : v > 2 * base ? "lo" : "";
      return `<i class="${cls}" style="height:${Math.max(2, (v / hi) * 100).toFixed(1)}%" role="img" aria-label="${esc(`${hov[i][2]}: ${hov[i][3]}`)}"></i>`;
    }).join("");
    const lab = (day) => { const v = byDay.get(day); return v === undefined ? "" : v === null ? t("ping.bar_none") : `${v} ms`; };
    const first = days.find((day) => byDay.has(day));
    const slow = (d.issues || []).find((i) => i.kind === "slow_router");
    return `<div class="sub-h">${th("ping.chart_title")}</div><div class="ping-bars" role="group" aria-label="${esc(t("ping.chart_title"))}" ${hoverAttrs("ping", { bars: true, p: hov })}>${bars}</div>
      <div class="chart-axis"><span>${esc(`${fmtTick(first, 14 * 86400)} · ${lab(first)}`)}</span><span>${esc(`${fmtTick(last, 14 * 86400)} · ${lab(last)}`)}</span></div>
      ${slow ? `<div class="alerts"><div class="alert" style="--a:${slow.severity === "warning" ? "var(--warning)" : "var(--info)"}">${ic("router-wireless")}<div class="body">${esc(issueDetail(slow))}</div></div></div>` : ""}`;
  };

  // ------------------------------------------------------------ commands (<name>/set to the device's next state message)
  const fmtMs = (ms) => (ms >= 1000 ? `${(ms / 1000).toFixed(1)} s` : `${Math.round(ms)} ms`);
  const cmdSection = (d) => {
    const c = d.metrics?.cmd;
    if (!c || d.status === "removed") return "";
    const line = c.commands_24h
      ? [t("cmd.in_24h", { n: c.commands_24h }), c.median_ms !== null && c.median_ms !== undefined ? t("cmd.typical", { value: fmtMs(c.median_ms) }) : null, t("cmd.missed", { n: c.missed_24h || 0 })].filter(Boolean).join(" · ")
      : t("cmd.none_24h");
    // daily: [UTC day, typical ms or null when every command was missed, commands, missed]
    const pts = c.daily || [], byDay = new Map(pts.map((p) => [p[0], p]));
    const last = Math.max(Math.floor(Date.now() / 86400000) * 86400, pts.length ? pts[pts.length - 1][0] : 0);
    const days = Array.from({ length: 7 }, (_, i) => last - (6 - i) * 86400);
    const hi = Math.max(500, ...pts.map((p) => p[1]).filter((v) => v !== null));
    const hov = days.map((day) => { const p = byDay.get(day); return [null, null, fmtHover(day, false), !p ? t("chart.no_data") : p[1] === null ? t("chart.commands_none", { n: p[2] }) : t("chart.commands", { value: fmtMs(p[1]), n: p[2], missed: p[3] })]; });
    const bars = days.map((day, i) => {
      const p = byDay.get(day), aria = `role="img" aria-label="${esc(`${hov[i][2]}: ${hov[i][3]}`)}"`;
      if (!p) return `<i class="gap" ${aria}></i>`;
      if (p[1] === null) return `<i class="none" ${aria}></i>`;
      const cls = p[1] > 1000 ? "bad" : p[2] && p[3] / p[2] >= 0.2 ? "lo" : "";
      return `<i class="${cls}" style="height:${Math.max(2, (p[1] / hi) * 100).toFixed(1)}%" ${aria}></i>`;
    }).join("");
    const lab = (day) => { const p = byDay.get(day); return !p ? "" : p[1] === null ? t("cmd.bar_none") : fmtMs(p[1]); };
    const alerts = (d.issues || []).filter((i) => i.kind === "slow_commands" || i.kind === "missed_commands")
      .map((i) => `<div class="alert" style="--a:${i.severity === "warning" ? "var(--warning)" : "var(--info)"}">${ic(KIND_ICON[i.kind])}<div class="body">${esc(issueDetail(i))}</div></div>`).join("");
    const chart = pts.length ? `<div class="sub-h">${th("cmd.chart_title")}</div><div class="ping-bars" role="group" aria-label="${esc(t("cmd.chart_title"))}" ${hoverAttrs("cmd", { bars: true, p: hov })}>${bars}</div>
      <div class="chart-axis"><span>${esc([fmtTick(days[0], 7 * 86400), lab(days[0])].filter(Boolean).join(" · "))}</span><span>${esc([fmtTick(last, 7 * 86400), lab(last)].filter(Boolean).join(" · "))}</span></div>` : "";
    return `<div class="sub-h">${th("cmd.title")}</div><div class="card-content">${esc(line)}</div>${chart}
      ${alerts ? `<div class="alerts">${alerts}</div>` : ""}<p class="tnote">${th("cmd.hint")}</p>`;
  };

  // The Info tab shows the one action that fixes the device's current state as the filled button,
  // a second fitting action if there is one, and puts every other action in the More menu.
  const infoActions = (d) => {
    const gone = d.status === "removed", id = esc(d.ieee);
    const lowBat = typeof d.battery === "number" && (d.issues || []).some((i) => i.kind === "battery_low");
    const z2m = state.data.panels?.[d.instance];
    // Actions that go through Zigbee2MQTT: not for ZHA, nor for a device of a network not listened to.
    const viaZ2m = !isZha() && !d.frozen && !viaHa(d);
    // ZHA devices have some of them through Home Assistant, with "Allow changes to ZHA" on.
    const tools = viaZ2m || d.zha_tools, direct = otaDirect(d);
    const all = [
      // The problem has the same button: this one is for a device whose offline alert isn't due yet.
      canGuide(d) && d.availability === "offline" && !(d.issues || []).some((i) => GUIDE_KINDS.has(i.kind)) && { k: "guide", a: `data-act="guide-open" data-ieee="${id}"`, i: "help-circle-outline", l: th("guide.button") },
      tools && !gone && d.availability !== "offline" && { k: "reconfigure", a: `data-act="reconfigure" data-ieee="${id}"`, i: "refresh", l: th("common.reconfigure") },
      tools && !gone && { k: "rename", a: 'data-act="rename"', i: "pencil", l: th("more.rename") },
      lowBat && { k: "battery", a: 'data-act="battery-replaced"', i: "battery-sync", l: th("battery.replaced") },
      !gone && d.can_identify && { k: "identify", a: `data-act="identify" data-ieee="${id}"`, i: "lightbulb-on-outline", l: th("identify.button") },
      (tools || (["matter", "zwave"].includes(d.instance) && !d.frozen)) && d.can_ping && { k: "ping", a: `data-act="ping" data-ieee="${id}" ${PING.get(d.ieee)?.busy ? "disabled" : ""}`, i: "refresh", l: th("ping.button") },
      !gone && d.can_rebuild && { k: "rebuild", a: `data-act="zwave-rebuild" data-ieee="${id}" ${REBUILD.get(d.ieee)?.busy ? "disabled" : ""}`, i: "sitemap", l: th("zwave.rebuild") },
      viaZ2m && canSwap(d) && { k: "replace", a: `data-act="replace" data-ieee="${id}"`, i: "swap-horizontal", l: th("replace.button") },
      viaZ2m && !gone && d.type === "EndDevice" && { k: "move", a: `data-act="move" data-ieee="${id}"`, i: "swap-horizontal", l: th("more.change_router") },
      !gone && d.type === "Router" && d.routing?.scanned_at && d.routing.scanned_at === state.data.networkmap?.[d.instance]?.scanned_at && { k: "whatif", a: `data-act="whatif" data-ieee="${id}"`, i: "lan-disconnect", l: th("whatif.button") },
      canUnplug(d) && { k: "removal", a: `data-act="removal-open" data-ieee="${id}"`, i: "power-plug-outline", l: th("removal.button") },
      d.can_walk && !state.data.demo && { k: "walk", a: `data-act="walk-open" data-ieee="${id}"`, i: "signal", l: th("walk.title") },
      viaZ2m && d.model && d.supported !== false && { href: `https://www.zigbee2mqtt.io/devices/${encodeURIComponent(String(d.model).replace(/\//g, "_"))}.html" target="_blank" rel="noopener`, i: "information-outline", l: th("more.docs") },
      direct && !gone && d.type !== "Coordinator" && expertOn(d) && { k: "options", a: `data-act="za-options" data-ieee="${id}"`, i: "tune", l: th("zopt.button") },
      direct && !gone && d.type !== "Coordinator" && (statusOf(d) === "ghost" || expertOn(d)) && { k: "interview", a: `data-act="za-interview" data-ieee="${id}"`, i: "refresh", l: th("zadmin.interview") },
      direct && !gone && d.type !== "Coordinator" && expertOn(d) && { k: "putback", a: `data-act="put-back" data-again="1" data-ieee="${id}"`, i: "link-variant", l: th("putback.again") },
      !gone && !d.photo && { k: "photo", a: `data-act="photo-edit" data-ieee="${id}"`, i: "map-marker-outline", l: th("photo.add") },
      { k: "helper", a: `data-act="helper-open" data-ieee="${id}"`, i: "note-text-outline", l: th("helper.title") },
      d.ha_device_id && { href: `/config/devices/device/${esc(d.ha_device_id)}" target="_top`, i: "home-assistant", l: th("more.device_page") },
      z2m && !gone && { href: `${esc(z2m)}" target="_top`, i: "zigbee", l: "Zigbee2MQTT" },
      direct && !gone && d.type !== "Coordinator" && { k: "za-remove", a: `data-act="za-remove" data-ieee="${id}"`, i: "delete", l: th("zadmin.remove") },
    ].filter(Boolean);
    const lead = ["guide", canReplace(d) && "replace", "battery", "rename"].map((k) => k && all.find((x) => x.k === k)).filter(Boolean);
    const shown = lead.slice(0, 2), rest = all.filter((x) => !shown.includes(x));
    if (rest.length === 1) shown.push(rest.pop());
    const el = (x, cls, extra = "") => x.href ? `<a class="${cls}" href="${x.href}" ${extra}>${ic(x.i, "s18")}${x.l}</a>` : `<button class="${cls}" ${x.a} ${extra}>${ic(x.i, "s18")}${x.l}</button>`;
    if (!shown.length && !rest.length) return "";
    return `<div class="more-actions">${shown.map((x, n) => el(x, !n && lead.includes(x) ? "btn filled" : "btn outlined")).join("")}
      ${rest.length ? `<span class="dev-more"><button class="btn" data-act="dev-more" aria-haspopup="menu" aria-expanded="false">${ic("dots-vertical", "s18")}${th("more.more")}</button>
        <span class="menu" role="menu" hidden>${rest.map((x) => el(x, "", 'role="menuitem" tabindex="-1"')).join("")}</span></span>` : ""}</div>`;
  };

  // Removed with "block": Zigbee2MQTT sends it away again until it is allowed back (zadmin.js).
  // It was paired again and misses what it had before (tracker_putback.py); the list opens with zadmin.js.
  const putBackNote = (d) => (d.put_back ? `<div class="alert" style="--a:var(--info)">${ic("link-variant")}<div class="body">${th("putback.offer", { name: esc(nameOf(d) || d.ieee), n: d.put_back.n })}</div><div class="alert-acts"><button class="btn" data-act="put-back" data-ieee="${esc(d.ieee)}">${th("putback.open")}</button><button class="btn" data-act="put-back-no" data-ieee="${esc(d.ieee)}">${th("putback.no")}</button></div></div>` : "");
  const blockedNote = (d) => ((state.data.blocked || {})[d.instance] || []).includes(d.ieee)
    ? `<br>${th("zadmin.blocked")} <button class="btn" data-act="za-unblock" data-ieee="${esc(d.ieee)}">${th("zadmin.unblock")}</button>` : "";
  const tabInfo = (d) => {
    const st = statusOf(d);
    const u = d.update || {};
    const r = d.routing;
    const lqi = lqiOf(d), power = powerOf(d);
    const bigState = st !== "active" ? STATUS[st].label : warnings(d)[0] ? issueLabel(warnings(d)[0]) : STATUS.active.label;
    const o = state.data.options || {};
    // What the device's problem breaks in HA, once, under its first alert.
    const alerts = (d.issues || []).map((i, n) => `<div class="alert" style="--a:${i.severity !== "warning" ? "var(--info)" : severe(i, d) ? "var(--error)" : "var(--warning)"}">${ic(KIND_ICON[i.kind] || "alert")}<div class="body"><b>${esc(issueTitle(i))}.</b> ${esc(issueDetail(i))}${n === 0 ? lastRepair(d) + usedBy(d) : ""}</div><div class="alert-acts">${issueActions(i)}</div></div>`).join("")
      + dutyNote(d) + removalNote(d) + pickedNote(d) + migrationNote(d)
      + putBackNote(d) + walkNote(d)
      + (st === "removed" ? `<div class="alert" style="--a:var(--text-2)">${ic("information-outline")}<div class="body"><b>${th("more.removed")}</b> ${d.removed_at ? th("more.removed_on", { date: esc(fmtDate(d.removed_at)) }) : th("more.removed_no_date")}.${d.successor ? ` ${th("more.replaced_by", { device: devLink(d.successor) })}.` : ""}${blockedNote(d)}</div>${forgetAct()}</div>` : "");
    return `
      <div class="more-hero">${stateIc(d)}<div class="big">${esc(bigState)}</div><div class="sub">${isHub(d) ? `${th("hub.last_changed")}: ${esc(seenAgo(d))}` : th("more.last_seen", { when: esc(relTime(d.last_seen, true)) })}</div></div>
      ${alerts ? `<div class="alerts">${alerts}</div>` : ""}
      ${photoThumb(d)}
      ${infoActions(d)}
      ${d.status !== "removed" ? `<div class="set-row"><div class="text"><div class="t1">${th("more.critical")}</div><div class="t2">${th("more.critical_desc", { minutes: esc(o.critical_offline_minutes ?? 5), normal: esc(o.offline_alert_minutes ?? 60) })}</div></div>
        <label class="switch"><input type="checkbox" id="critSw" data-ieee="${esc(d.ieee)}" ${d.critical ? "checked" : ""} aria-label="${esc(t("more.critical"))}"><span class="track"></span><span class="thumb"></span></label></div>` : ""}
      ${d.cold?.kind ? `<div class="sub-h">${th("cold.title")}</div>${coldBody(d)}` : coldRow(d)}
      ${appBody(d) ? `<div class="sub-h">${th("appliance.title")}</div>${appBody(d)}` : appRows(d)}
      ${d.stand_ins?.length ? `<div class="sub-h">${th("standin.title")}</div>${standInCard(d)}` : standInRow(d)}
      ${storeRow(d)}
      ${pingResult(d)}${rebuildResult(d)}
      ${u.state === "updating" ? `<div class="alerts"><div class="alert" style="--a:var(--info)">${ic("chip")}<div class="body"><b>${th("more.updating")}${u.progress !== undefined && u.progress !== null ? ` · ${Math.round(u.progress)} %` : ""}</b>${u.remaining ? ` · ${th("more.time_left", { duration: esc(span(u.remaining)) })}` : ""}. ${th(zwWaits(d) ? "zwave.fw_waits" : "more.keep_powered")}<div class="bar"><i style="width:${Math.max(2, Math.min(100, u.progress || 0))}%"></i></div></div>${otaRunning(d)}</div></div>` : ""}
      ${otaWaiting(d) && `<div class="alerts">${otaWaiting(d)}</div>`}
      ${u.state === "available" && d.status !== "removed" ? `<div class="alerts"><div class="alert" style="--a:var(--info)">${ic("chip")}<div class="body"><b>${th("issue.update.title")}</b> · ${esc(u.installed_version)} → ${esc(u.latest_version)}${fwSaid(fwOffered(d))}</div>${otaButton(d)}</div></div>` : ""}
      ${(() => { const fn = notesFor(d); return fn.runs.length || fn.offered.length ? `<div class="alerts">${fn.runs.map((n) => `<div class="alert" style="--a:var(--warning)">${ic("note-text-outline")}<div class="body">${th("fwnote.device_runs", { version: esc(n.version), text: esc(n.text) })}</div><button class="btn" data-view="updates">${th("fwnote.notes")}</button></div>`).join("")}${fn.offered.map((n) => `<div class="alert" style="--a:var(--warning)">${ic("note-text-outline")}<div class="body">${th("fwnote.device_offered", { version: esc(n.version), text: esc(n.text) })}</div><button class="btn" data-view="updates">${th("fwnote.notes")}</button></div>`).join("")}</div>` : ""; })()}
      ${kv([[th("devices.col.model"), deviceLine(d) || t("common.unknown")], [th("more.description"), d.description], [th("devices.col.area"), d.area], [th("more.network"), netLabel(d.instance)], [term("lqi", th("more.signal_24h"), ...termLqi(d, lqi)), lqi === null ? null : Math.round(lqi)],
        [th("devices.col.battery"), typeof d.battery === "number" ? `${Math.round(d.battery)} %` : power], [th("more.first_seen"), fmtDate(d.first_seen) || t("common.unknown")], [seenLabel(d, "devices.col.last_seen"), fmtDate(d.last_seen) || seenAgo(d)],
        [th("more.availability"), d.availability ? t("more.availability_since", { state: tx(`more.availability.${d.availability}`, null, cap(d.availability)), date: fmtDate(d.availability_since) }) : null], [d.instance === "matter" ? th("page.matter_key") : d.instance === "wifi" ? th("page.wifi_key") : d.instance === "zwave" ? th("page.zwave_key") : isPicked(d) ? th("picks.key") : isHub(d) ? th("page.hub_key") : term("ieee", th("more.ieee")), d.ieee, true], [th("hub.address"), d.hub?.address, true], [th(d.instance === "matter" || dbmNet(d) ? "page.matter_model_id" : "more.model_id"), d.model_id, true], [th("more.manufacturer"), d.manufacturer, true],
        [th("more.radio_maker"), d.oui_vendor], [term(d.instance === "matter" || dbmNet(d) ? "" : termOfType(d.type), th("more.type")), d.instance === "matter" ? t(d.type === "Router" ? "page.matter_router" : "page.matter_device") : dbmNet(d) ? null : typeLabel(d.type)], [th("more.power_source"), d.power_source], [term("firmware", th("more.firmware")), [d.software_build_id, d.date_code].filter(Boolean).join(" · ")],
        [term("ota", th("more.ota")), u.installed_version !== undefined && u.installed_version !== -1 ? (u.state === "available" ? t("more.ota_available", { installed: u.installed_version, latest: u.latest_version }) : t("more.ota_latest", { installed: u.installed_version })) : null],
        [term("interview", th("more.interview")), d.interview_state && d.instance !== "matter" && !dbmNet(d) ? tx(`more.interview.${d.interview_state.toLowerCase()}`, null, cap(d.interview_state.toLowerCase().replace(/_/g, " "))) : null], [th("more.ha_name"), d.ha_name]])}
      ${d.status !== "removed" && !isZwave(d) && u.installed_version !== undefined && u.installed_version !== -1 && u.state !== "updating" && !zhaListed(d) ? fwActions(d) : ""}
      ${showSettings(d) && settingsBody(d) ? `<div class="sub-h">${th("devset.title")}</div>${settingsBody(d)}` : ""}
      ${expertOn(d) ? `<div class="sub-h">${term("route", th("more.routing"))}</div>
      ${r ? kv([[d.type === "EndDevice" ? term("parent", th("map.connects_through")) : term("children", th("more.children")), d.type === "EndDevice" ? (r.parent ? nameOf(state.byIeee.get(r.parent.ieee)) || r.parent.ieee : t("more.not_in_scan")) : r.children], [term("hops", th("more.depth")), r.depth], [th("more.scanned"), fmtDate(r.scanned_at)]]) +
        (r.neighbours?.length ? `<div class="rep-list">${r.neighbours.slice(0, 6).map((n) => `<div><span>${devLink(n.ieee)}</span><span class="muted">LQI ${esc(n.lqi ?? "?")}</span></div>`).join("")}</div>` : "")
        : `<div class="card-content muted">${th("more.not_scanned")}</div>`}
      ${d.instance !== "matter" ? tabTraffic(d) : ""}` : ""}
      ${d.features?.length ? `<div class="sub-h">${th("more.capabilities")}</div><div class="caps">${d.features.map((f) => `<span>${esc(f)}</span>`).join("")}</div>` : ""}
      ${expertNote(d)}`;
  };

  // ------------------------------------------------------------ bindings
  // What a device is bound to (one row per pairing, with Unbind), lost bindings, and the binding helper's
  // "Can control" list (binding.py decides what can work; the server checks it again before binding).
  const BIND_CAPS = ["genOnOff", "genLevelCtrl", "lightingColorCtrl", "closuresWindowCovering"];
  const capName = (c) => tx(`bindings.cap.${c}`, null, c);
  const capPills = (cs) => cs.map((c) => `<span class="pill">${esc(capName(c))}</span>`).join("");
  const bindName = (d, tgt) => {
    if (tgt.startsWith("group:")) { const g = tgt.slice(6); return state.data.groups?.[d.instance]?.[g] || g; }
    const o = state.byIeee.get(tgt.split("/")[0]);
    return o?.type === "Coordinator" ? t("map.coordinator") : nameOf(o) || tgt.split("/")[0];
  };
  const bindLabel = (d, tgt) => {
    if (tgt.startsWith("group:")) return th("bindings.group", { name: esc(bindName(d, tgt)) });
    const [ieee, ep] = tgt.split("/"); const o = state.byIeee.get(ieee);
    return o?.type === "Coordinator" ? th("map.coordinator") : `${devLink(ieee)}${ep && ep !== "1" && ep !== "None" ? ` (${th("bindings.endpoint", { ep: esc(ep) })})` : ""}`;
  };
  const bindIcon = (tgt) => (tgt.startsWith("group:") ? "account-group-outline" : (() => { const o = state.byIeee.get(tgt.split("/")[0]); return o ? kindIcon(o) : "zigbee"; })());
  const sourceName = (d, ep) => { const s = (d.binding?.sources || []).find((x) => x.ep === String(ep)); return s?.name ? cap(s.name) : t("bindings.button", { ep }); };
  const isCoordTarget = (tgt) => state.byIeee.get(String(tgt).split("/")[0])?.type === "Coordinator";
  // ZHA: when Shepherd asked for it, and the buttons to ask again or to unbind (zhanet.js).
  const zhaBoundActs = (d, g, can) => {
    const asked = (d.bindings || []).filter((b) => b.ep === g.ep && b.target === g.target).map((b) => b.asked || "").sort().pop();
    const btn = (act, icon, text) => `<button class="btn" data-act="${act}" data-ieee="${esc(d.ieee)}" data-target="${esc(g.target)}" data-ep="${esc(g.ep)}">${ic(icon, "s18")}${th(text)}</button>`;
    return `<span class="lost-act">${asked ? `<span class="muted">${th("zhanet.asked", { when: esc(relTime(asked, true)) })}</span>` : ""}${can ? btn("zbind-again", "refresh", "zhanet.ask_again") + btn("zunbind", "link-variant-off", "bindings.unbind") : ""}</span>`;
  };
  const boundRows = (d) => {
    const groups = new Map();
    for (const b of d.bindings || []) {
      const k = `${b.ep}|${b.target}`;
      if (!groups.has(k)) groups.set(k, { ep: b.ep, target: b.target, clusters: [] });
      groups.get(k).clusters.push(b.cluster);
    }
    const many = (d.binding?.sources || []).length > 1;
    const zha = d.instance === "zha", canUnbind = d.status === "active" && canBindNet(d) && !d.frozen;
    return [...groups.values()].map((g) => {
      const coord = isCoordTarget(g.target);
      const cs = [...g.clusters].sort((a, b) => (BIND_CAPS.indexOf(a) + 1 || 99) - (BIND_CAPS.indexOf(b) + 1 || 99));
      return `<div${zha ? ' class="zb-item"' : ""}><span class="bind-line">${ic(bindIcon(g.target), "s18")}<span>${bindLabel(d, g.target)}${many ? ` <span class="muted">· ${esc(sourceName(d, g.ep))}</span>` : ""}</span><span class="bind-caps">${coord ? cs.map((c) => `<span class="pill">${esc(c)}</span>`).join("") : capPills(cs)}</span></span>${coord ? `<span class="muted">${th("bindings.endpoint", { ep: esc(g.ep) })}</span>`
        : zha ? zhaBoundActs(d, g, canUnbind && zhaAllowed())
        : canUnbind ? `<button class="btn" data-act="unbind" data-ieee="${esc(d.ieee)}" data-target="${esc(g.target)}" data-ep="${esc(g.ep)}">${ic("link-variant-off", "s18")}${th("bindings.unbind")}</button>` : ""}</div>`;
    }).join("");
  };
  // The snapshot only carries a summary (d.binding); what a device can control is fetched when it is shown,
  // and fetched again after each data refresh while it stays on screen.
  const BINDV = { cache: new Map(), pending: new Set() };
  const loadBindView = async (ieee) => {
    if (BINDV.pending.has(ieee)) return;
    BINDV.pending.add(ieee);
    const data = state.data;
    try { BINDV.cache.set(ieee, { data, view: await api(`api/binding?ieee=${encodeURIComponent(ieee)}`) }); }
    catch (err) { BINDV.cache.set(ieee, { data, view: null, error: err.message }); }
    BINDV.pending.delete(ieee);
    if (state.open === ieee) renderMore();
  };
  const bindView = (d) => {
    const c = BINDV.cache.get(d.ieee);
    if (!c || c.data !== state.data) loadBindView(d.ieee);
    return c?.view || null;
  };
  const offerTargets = (d) => (bindView(d)?.targets || []).filter((x) => x.pairs.some((p) => p.offer.length));
  const bindRows = (d) => offerTargets(d).map((x) => {
    const caps = BIND_CAPS.filter((c) => x.pairs.some((p) => p.offer.includes(c)));
    return `<div><span class="bind-line">${ic(bindIcon(x.target), "s18")}<span>${x.kind === "group" ? th("bindings.group", { name: esc(bindName(d, `group:${x.target.slice(6)}`)) }) : devLink(x.target)}</span><span class="bind-caps">${capPills(caps)}</span></span>${d.instance === "zha" && !zhaAllowed() ? "" : `<button class="btn outlined" data-act="${d.instance === "zha" ? "zbind" : "bind"}" data-ieee="${esc(d.ieee)}" data-target="${esc(x.target)}">${ic("link-variant", "s18")}${th("bindings.bind")}</button>`}</div>`;
  }).join("");
  const canControlHtml = (d) => {
    const b = d.binding;
    if (!b || !canBindNet(d) || d.status !== "active" || d.frozen) return "";
    const zha = d.instance === "zha" ? "_zha" : "";
    const note = (k) => `<div class="card-content muted">${th(k)}</div>`;
    const head = `<div class="sub-h">${th("bindings.can_control")}</div>`;
    if (b.sends === null) return head + note(`bindings.no_endpoints${zha}`);
    if (b.sends === false) return head + note(`bindings.reports_only${zha}`);
    if (!b.can) return `${head}${b.group_only ? note("bindings.group_only") : ""}${note("bindings.nothing_to_offer")}`;
    const c = BINDV.cache.get(d.ieee);
    if (!bindView(d)) return head + note(c?.error ? "bindings.load_failed" : "bindings.loading");
    const rows = bindRows(d);
    return `${head}${b.group_only ? note("bindings.group_only") : ""}${rows ? `${zha && !zhaAllowed() ? zhaAllowRow("zhanet.bind_off") : ""}<div class="card-content muted small">${th(`bindings.can_control_hint${zha}`)}</div><div class="rep-list">${rows}</div>` : note("bindings.nothing_to_offer")}`;
  };
  // Bindings still on the device that point at a device removed from Zigbee2MQTT (it no longer lists them).
  const clearRemovedBtn = (ieee, list, key) => `<button class="btn" data-act="clear-removed-bindings" data-ieee="${esc(ieee)}"${key ? ` data-key="${esc(key)}"` : ""}>${ic("link-variant-off", "s18")}${th(!key && list.length > 1 ? "bindings.clear_all" : "bindings.clear")}</button>`;
  const removedTargetRows = (d) => (d.removed_target_bindings || []).map((b) => `<div><span style="color:var(--warning-text)">${esc(b.label || `${b.cluster} → ${b.target}`)}</span><span class="lost-act"><span class="muted">${th("bindings.target_removed", { when: esc(relTime(b.removed_at, true)) })}</span>${d.status === "active" && !d.frozen ? clearRemovedBtn(d.ieee, [b], b.key) : ""}</span></div>`).join("");
  const bindingsBody = (d) => {
    const lost = d.lost_bindings || [];
    const orphaned = d.removed_target_bindings || [];
    const bindings = d.bindings;
    // ZHA can't list what a device is bound to, so only what was asked for here shows, and the card says so.
    if (d.instance === "zha") return `<div class="card-content muted small">${th("zhanet.only_ours")}</div>${bindings?.length ? `<div class="rep-list">${boundRows(d)}</div>` : ""}${canControlHtml(d)}`;
    const list = bindings === null || bindings === undefined ? `<div class="card-content muted">${th("bindings.not_reported")}</div>`
      : !bindings.length && !lost.length && !orphaned.length ? `<div class="card-content muted">${th("bindings.none")}</div>`
      : `<div class="rep-list">${boundRows(d)}${removedTargetRows(d)}${lost.map((b) => `<div><span style="color:var(--error-text)">${esc(b.cluster)} → ${bindLabel(d, b.target || "")}</span><span class="lost-act"><span class="muted">${th("bindings.lost", { when: esc(relTime(b.lost_at, true)) })}</span>${d.status === "active" ? `<button class="btn" data-act="restore-bindings" data-ieee="${esc(d.ieee)}" data-key="${esc(b.key)}">${ic("refresh", "s18")}${th("common.restore")}</button>` : ""}</span></div>`).join("")}</div>`;
    const restoreAll = lost.length > 1 && d.status === "active" ? `<div class="lost-all">${restoreBindingsBtn(d.ieee, lost)}</div>` : "";
    const clearAll = orphaned.length > 1 && d.status === "active" && !d.frozen ? `<div class="lost-all">${clearRemovedBtn(d.ieee, orphaned)}</div>` : "";
    const wipe = (bindings?.length || orphaned.length) && d.status === "active" && otaDirect(d) ? `<div class="row-actions"><button class="btn" data-act="za-unbind-all" data-ieee="${esc(d.ieee)}">${ic("link-variant-off", "s18")}${th("zbinds.button")}</button></div>` : "";
    return `${list}${restoreAll}${clearAll}${canControlHtml(d)}${inGroupsHtml(d)}${wipe}`;
  };
  // The Zigbee2MQTT groups a device is in, and the way out of all of them (groups.js).
  const inGroupsHtml = (d) => {
    const mine = d.status === "active" && !d.frozen ? (state.data.group_health || []).filter((g) => g.edit && g.instance === d.instance && g.members.some((m) => m.ieee === d.ieee)) : [];
    return mine.length ? `<div class="sub-h">${th("sub.groups")}</div><div class="card-content">${esc(listOf(mine.map((g) => g.name)))}</div><div class="row-actions"><button class="btn" data-act="grp-leave-all" data-ieee="${esc(d.ieee)}">${th("gedit.leave_all")}</button></div>` : "";
  };
  // The bind dialog: the confirm dialog holding button/endpoint pickers and control chips.
  let bindCtx = null;
  const bindForm = () => {
    const { d, x } = bindCtx;
    const usable = x.pairs.filter((p) => p.offer.length);
    const froms = [...new Set(usable.map((p) => p.from_ep))];
    const tos = usable.filter((p) => p.from_ep === bindCtx.from).map((p) => p.to_ep);
    const pair = usable.find((p) => p.from_ep === bindCtx.from && p.to_ep === bindCtx.to) || usable[0];
    const src = esc(nameOf(d) || d.ieee), tgt = esc(bindName(d, x.kind === "group" ? x.target : x.target));
    const pick = (id, label, opts, cur, name) => `<label class="bind-pick"><span class="muted">${th(label)}</span><select class="field" id="${id}">${opts.map((o) => `<option value="${esc(o ?? "")}"${o === cur ? " selected" : ""}>${esc(name(o))}</option>`).join("")}</select></label>`;
    return `<p>${th(d.instance === "zha" ? "bindings.bind_intro_zha" : "bindings.bind_intro", { source: src, target: tgt })}</p>
      ${froms.length > 1 ? pick("bindFrom", "bindings.from", froms, bindCtx.from, (e) => sourceName(d, e)) : ""}
      ${tos.length > 1 ? pick("bindTo", "bindings.to", tos, bindCtx.to, (e) => t("bindings.endpoint", { ep: e })) : ""}
      <div class="muted small">${th("bindings.what")}</div>
      <div class="chips bind-chips" role="group" aria-label="${esc(t("a11y.bind_what"))}">${pair.offer.map((c) => `<button type="button" class="chip" data-bc="${esc(c)}" aria-pressed="true">${ic("check")}${esc(capName(c))}</button>`).join("")}</div>
      ${d.power_source === "Battery" ? `<div class="alert" style="--a:var(--info)">${ic("information-outline")}<div class="body">${th("bindings.wake", { source: src })}</div></div>` : ""}`;
  };
  const openBind = async (ieee, target) => {
    const d = state.byIeee.get(ieee);
    let view = null;
    try { view = await api(`api/binding?ieee=${encodeURIComponent(ieee)}`); } catch (err) { snack(err.message, 6000); return; }
    BINDV.cache.set(ieee, { data: state.data, view });
    const x = view?.targets?.find((y) => y.target === target);
    const first = x?.pairs.find((p) => p.offer.length);
    if (!first) { snack(t("bindings.gone")); return; }
    bindCtx = { d, x, from: first.from_ep, to: first.to_ep };
    const name = bindName(d, target);
    const ok = await confirmDialog({ title: t("bindings.bind_title", { source: nameOf(d) || ieee, target: name }), ok: t("bindings.bind"), filled: true, html: bindForm() });
    const clusters = [...document.querySelectorAll("#cText .chip[data-bc][aria-pressed=true]")].map((c) => c.dataset.bc);
    const { from, to } = bindCtx;
    bindCtx = null;
    if (!ok || !clusters.length) return;
    snack(t("bindings.binding", { source: nameOf(d) || ieee, target: name }), 60000);
    try {
      await api("api/bind", { ieee, target, from_endpoint: from, to_endpoint: to, clusters });
      snack(t("bindings.bound", { source: nameOf(d) || ieee, target: name }), 4000);
    } catch (err) { snack(t("bindings.bind_failed", { error: err.message }), 8000); }
    load();
  };
  $("#confirmDlg").addEventListener("click", (e) => {
    const chip = e.target.closest(".chip[data-bc]");
    if (!chip || !bindCtx) return;
    chip.setAttribute("aria-pressed", chip.getAttribute("aria-pressed") === "true" ? "false" : "true");
    $("#cOk").disabled = !document.querySelector("#cText .chip[data-bc][aria-pressed=true]");
  });
  $("#confirmDlg").addEventListener("change", (e) => {
    if (!bindCtx || !["bindFrom", "bindTo"].includes(e.target.id)) return;
    if (e.target.id === "bindFrom") { bindCtx.from = e.target.value; bindCtx.to = bindCtx.x.pairs.find((p) => p.from_ep === bindCtx.from && p.offer.length)?.to_ep ?? null; }
    else bindCtx.to = e.target.value || null;
    $("#cText").innerHTML = bindForm();
    $("#cOk").disabled = false;
  });
  const tabTraffic = (d, withBindings = true) => {
    if (d.status === "removed" || d.type === "Coordinator") return "";
    const m = d.metrics || {}, z = d.z2m_stats || {};
    const rate = m.msg_rate_6h;
    const counting = rate === undefined && m.msg_24h === undefined ? `<div class="card-content muted">${th("traffic.counting")}</div>` : "";
    const traffic = counting + kv([[th("traffic.last_6h"), rate !== undefined ? t("traffic.per_hour", { n: Math.round(rate) }) + (rate ? ` ${t("traffic.one_every", { s: rate >= 3600 ? "<1" : Math.round(3600 / rate) })}` : "") : null],
      [th("traffic.usual"), m.msg_rate_prev !== undefined ? t("traffic.per_hour", { n: Math.round(m.msg_rate_prev) }) : null], [th("traffic.last_24h"), m.msg_24h],
      [th("traffic.since_start"), z.messages !== undefined && z.messages !== null ? t("traffic.since_start_value", { n: z.messages, left: z.leave_count ?? 0, changed: z.nwk_changes ?? 0 }) : null]]);
    return `<div class="sub-h">${th("traffic.title")}</div>${traffic}${withBindings ? `<div class="sub-h">${term("binding", th("bindings.title"))}</div>${bindingsBody(d)}` : ""}`;
  };

  // How many end devices the router takes. Shepherd's own number is a guide, so the row says so.
  const loadRow = (d, lim) => {
    const load = state.data.router_load?.[d.instance]?.[d.ieee];
    if (!load && lim.max_children === undefined) return "";
    const hint = load ? th("dhealth.limit_children_now", { n: load.children }) : "";
    return `<div class="set-row"><div class="text"><div class="t1">${th("dhealth.limit_children")}</div><div class="t2">${[hint, th("dhealth.limit_children_hint")].filter(Boolean).join(" · ")}</div></div><div class="ctl"><input class="field num" type="number" inputmode="numeric" id="limKids" data-limit="max_children" min="1" max="250" step="1" value="${esc(lim.max_children ?? "")}" placeholder="${esc(load && !load.own ? load.limit : "")}" aria-label="${esc(t("dhealth.limit_children"))}"><span class="unit" style="min-width:16px"></span></div></div>`;
  };
  const limitsHtml = (d, hasReadings) => {
    const o = state.data.options || {}, lim = d.limits || {};
    const row = (id, key, label, min, max, unit, global) => `<div class="set-row"><div class="text"><div class="t1">${th(label)}</div><div class="t2">${th("dhealth.limit_settings", { value: esc(key === "frozen_hours" && global === 0 ? t("settings.check.off") : `${global ?? "—"} ${unit}`) })}</div></div><div class="ctl"><input class="field num" type="number" ${min < 0 ? "" : 'inputmode="numeric" '}id="${id}" data-limit="${key}" min="${min}" max="${max}" step="1" value="${esc(lim[key] ?? "")}" placeholder="${esc(global ?? "")}" aria-label="${esc(t(label))}"><span class="unit" style="min-width:16px">${unit}</span></div></div>`;
    const rows = [
      d.battery_record ? row("limBat", "battery_percent", "dhealth.limit_battery", 0, 100, "%", o.battery_alert_percent) : "",
      hasReadings ? row("limFrozen", "frozen_hours", "dhealth.limit_frozen", 1, 720, t("settings.unit_h"), o.frozen_alert_hours) : "",
      typeof d.lqi === "number" && d.type !== "Coordinator" ? row("limWeak", "weak_lqi", "dhealth.limit_weak", 1, 255, "LQI", o.weak_signal_lqi ?? 30) : "",
      loadRow(d, lim),
    ].join("");
    if (!rows) return "";
    return `<div class="sub-h">${th("dhealth.limits")}</div>${rows}
      <div class="card-actions"><span class="saved" id="savedLimits" style="align-self:center">${th("common.saved")}</span><button class="btn" data-act="limits-reset" ${Object.keys(lim).length ? "" : "disabled"}>${th("dhealth.use_settings")}</button><button class="btn outlined" data-act="save-limits">${th("common.save")}</button></div>`;
  };

  const tabHealth = (d) => {
    const m = d.metrics || {};
    const outages = [...(d.outages || [])].reverse().slice(0, 8);
    const readings = Object.entries(d.readings || {});
    return `${offlineTiming(d)}
      <div class="sub-h">${th("dhealth.signal")}</div>
      ${kv([[th("dhealth.now"), d.lqi ?? "—"], [th("dhealth.avg_24h"), m.lqi_24h ?? "—"], [th("dhealth.prev_week"), m.lqi_prev_7d ?? "—"]])}
      ${sparkline(m.lqi_spark, { min: 0, max: 255, hover: { key: "spark-lqi", hourly: true, value: (v) => t("chart.lqi", { value: Math.round(v) }) } })}
      <div class="sub-h">${th("more.availability")}${d.uptime_30d !== null && d.uptime_30d !== undefined ? ` · ${th("dhealth.uptime", { percent: esc(d.uptime_30d) })}` : ""}</div>
      ${outages.length ? `<div class="rep-list">${outages.map((o) => { const s = (new Date(o.end || Date.now()) - new Date(o.start)) / 1000; return `<div><span>${esc(fmtDate(o.start))}</span><span class="muted">${o.end ? esc(span(s)) : th("dhealth.ongoing", { duration: esc(span(s)) })}</span></div>`; }).join("")}</div>` : `<div class="card-content muted">${th(d.availability ? "dhealth.no_outages" : "dhealth.no_outages_no_avail")}</div>`}
      ${reportEvery(d)}${openTime(d)}${motionCheck(d)}
      ${expertOn(d) ? cmdSection(d) + reportingSection(d) : ""}
      <div class="sub-h">${th("dhealth.readings")}</div>
      ${readings.length ? `<div class="rep-list">${readings.map(([k, r]) => `<div><span>${esc(readingName(k))}: ${esc(r.value)}</span><span class="muted">${th("dhealth.changed", { when: esc(relTime(r.changed_at, true)), n: esc(r.reports) })}</span></div>`).join("")}</div>` : `<div class="card-content muted">${th("dhealth.no_readings")}</div>`}
      ${limitsHtml(d, readings.length > 0)}
      ${ignoredKinds(d).length ? `<div class="sub-h">${th("settings.ignored")}</div><div class="rep-list">${ignoredKinds(d).map((k) => `<div><span>${esc(tx(`check.${k}.label`, null, cap(k.replace(/_/g, " "))))}</span><button class="btn" data-act="unmute" data-ieee="${esc(d.ieee)}" data-kind="${esc(k)}">${th("common.stop_ignoring")}</button></div>`).join("")}</div>` : ""}`;
  };

  // "When this device alerts": the server works out the steps (health.offline_timing), this only draws them.
  const offlineTiming = (d, titled = true) => {
    const ot = d.offline_timing;
    if (!ot) return "";
    const muted = (key) => `<span class="muted">(${key})</span>`;
    // Exact, not rounded like span(): 70 min must not read as "1 h".
    const span = (raw) => {
      // A learned limit isn't a round number: show it to the minute, never as "60778 s".
      const s = raw >= 60 ? Math.round(raw / 60) * 60 : raw;
      if (s % 60 || s < 60) return t("unit.seconds", { n: s });
      if (s % 3600) return s < 7200 ? t("unit.minutes", { n: s / 60 }) : `${t("unit.hours", { n: Math.floor(s / 3600) })} ${t("unit.minutes", { n: (s % 3600) / 60 })}`;
      return s % 86400 || s < 172800 ? t("unit.hours", { n: s / 3600 }) : t("unit.days", { n: s / 86400 });
    };
    const alert = (kind) => th("timing.alert", { name: `<strong>${esc(tx(`check.${kind}.label`, null, cap(kind)))}</strong>` });
    const src = ot.source === "default" ? th(`timing.src.default_${ot.mode}`) : th(`timing.src.${ot.source}`);
    const label = (s) => {
      if (s.kind === "last") return th("timing.last");
      if (s.kind === "z2m") return `${th("timing.z2m")} ${muted(src)}`;
      const note = s.kind === "late" ? th("timing.late_note", { every: esc(span(s.at)) })
        : s.kind === "offline" ? th("timing.offline_note", { z2m: esc(span(ot.z2m)), delay: esc(span(ot.delay)) })
        : th(`timing.not_tracked_${ot.why}`);
      return `${alert(s.kind)} ${muted(s.off ? `${note} · ${th("timing.off")}` : note)}`;
    };
    const color = (s) => (s.kind === "last" || s.kind === "z2m" ? "var(--text-2)" : s.kind === "late" ? "var(--info)" : "var(--error)");
    const steps = `<div class="steps">${ot.steps.map((s) => `<div class="st2${s.off ? " off" : ""}" style="--c:${color(s)}"><b>${esc(s.at ? span(s.at) : t("unit.minutes", { n: 0 }))}</b><span>${label(s)}</span></div>`).join("")}</div>`;
    const row = (k, v, sum) => `<div${sum ? ' class="sum"' : ""}><span>${k}</span><b>${v}</b></div>`;
    const late = ot.steps.find((s) => s.kind === "late");
    const rows = ot.tracked
      ? [row(th("timing.z2m_timeout"), `${esc(span(ot.z2m))} ${muted(src)}`), row(th("timing.delay"), `+ ${esc(span(ot.delay))} ${muted(th("timing.delay_src"))}`),
        row(th("timing.alert", { name: th("check.offline.label") }), th("timing.about_after", { time: esc(span(ot.total)) }), true)]
      : [row(th("timing.z2m_timeout"), th("timing.not_tracked")), row(th("timing.alert", { name: th("check.silent.label") }), th("timing.after", { time: esc(span(ot.steps.find((s) => s.kind === "silent").at)) }), true)];
    if (late) rows.push(row(th("timing.alert", { name: th("check.late.label") }), th("timing.after", { time: esc(span(late.at)) }), true));
    return `${titled ? `<div class="sub-h">${th("timing.title")}</div>` : ""}${steps}<div class="kv">${rows.join("")}</div><p class="tnote">${th(ot.tracked ? "timing.hint" : "timing.hint_off")}</p>`;
  };

  // Attribute reporting Zigbee2MQTT set up (health.py / reporting.py audit it); bad ones get a warning and a fix.
  const RPT_NEVER = 65535;
  // Exact when it divides evenly, otherwise rounded like elsewhere (62000 s reads "17 h").
  const rptDur = (s) => (s < 120 ? t("unit.seconds", { n: s }) : s % 3600 === 0 ? t("unit.hours", { n: s / 3600 }) : s % 60 === 0 && s < 7200 ? t("unit.minutes", { n: s / 60 }) : span(s));
  const rptName = (r) => (r.key ? tx(`reporting.attr.${r.key}`, null, r.label) : r.label || `${r.cluster} ${r.attribute}`);
  const rptWords = (r, v = r) => {
    const parts = [];
    if (typeof v.min === "number") parts.push(v.min === 0 ? t("reporting.min_any") : t("reporting.min", { every: rptDur(v.min) }));
    if (typeof v.max === "number") parts.push(v.max === RPT_NEVER ? t("reporting.max_never") : v.max === 0 ? t("reporting.max_change_only") : t("reporting.max", { every: rptDur(v.max) }));
    if (typeof v.change === "number") parts.push(v.change === 0 ? t("reporting.change_any") : t("reporting.change", { amount: `${Number((v.change * (r.scale || 1)).toPrecision(6))}${r.unit ? ` ${r.unit}` : ""}` }));
    return parts.length ? parts.join(", ") : t("reporting.no_details");
  };
  const reportingSection = (d) => {
    const a = d.reporting_audit;
    if (!a || d.type === "Coordinator") return "";
    const active = d.status === "active";
    const eps = new Set([...a.items, ...a.missing].map((r) => r.ep));
    const where = (r) => (eps.size > 1 || r.ep !== "1" ? ` <span class="muted">· ${th("bindings.endpoint", { ep: esc(r.ep) })}</span>` : "");
    const ident = (r) => `data-ieee="${esc(d.ieee)}" data-ep="${esc(r.ep)}" data-cluster="${esc(r.cluster)}" data-attribute="${esc(r.attribute)}"`;
    const warn = (body, btn) => `<div class="alert" style="--a:var(--warning)">${ic("alert")}<div class="body">${body}</div>${btn}</div>`;
    const rows = a.items.map((r) => `<div><div class="t1">${esc(rptName(r))}${where(r)}</div><div class="t2">${esc(rptWords(r))}</div>${r.rule
      ? warn(`<b>${th(`reporting.rule.${r.rule}`)}</b> ${th(`reporting.why.${r.rule}`)}${r.recommended ? ` ${th("reporting.recommended", { values: esc(rptWords(r, r.recommended)) })}` : ""}`,
        active && r.recommended ? `<button class="btn" data-act="reporting-fix" ${ident(r)}>${ic("tune", "s18")}${th("reporting.use_recommended")}</button>` : "")
      : ""}</div>`);
    const missing = a.missing.map((r) => `<div><div class="t1">${esc(rptName(r))}${where(r)}</div><div class="t2">${th(r.sent ? "reporting.not_set_sent" : "reporting.not_set")}</div>${r.sent ? "" : warn(`<b>${th("reporting.rule.never")}</b> ${th("reporting.why.missing")}`,
      active ? `<button class="btn" data-act="reconfigure" data-ieee="${esc(d.ieee)}">${ic("refresh", "s18")}${th("common.reconfigure")}</button>` : "")}</div>`);
    const body = rows.length || missing.length ? `<div class="rpt">${rows.join("")}${missing.join("")}</div>` : `<div class="card-content muted">${th("reporting.none")}</div>`;
    const backed = a.confirmed ? `<p class="tnote">${th("reporting.confirmed", { n: esc(a.rate) })}</p>` : "";
    const ask = active && a.items.length && otaDirect(d) && d.availability !== "offline" ? `<div class="row-actions"><button class="btn" data-act="za-reporting" data-ieee="${esc(d.ieee)}">${ic("refresh", "s18")}${th("zrep.button")}</button></div>` : "";
    return `<div class="sub-h">${term("reporting", th("reporting.title"))}</div>${body}${backed}${ask}`;
  };

  // Per-device "should report at least every" interval; stored in seconds, edited as a number + unit.
  const REPORT_UNITS = [["s", 1], ["min", 60], ["h", 3600]];
  // Reporting profile (reporting_profiles.py): a silent limit picked per device, or its type's default from
  // Settings > Checks. Custom keeps typing an interval, as devices set before profiles existed do.
  const PROFILES = ["change", "regular", "chatty"];
  const PROFILE_GROUPS = ["contact", "leak", "smoke", "button", "motion", "sensor", "plug", "bulb", "other"];
  const profLabel = (p) => t(`profile.${p}`);
  // The device's own Custom interval; one kept from before it picked another profile doesn't count.
  const customEvery = (d) => (d.reporting_profile?.profile === "custom" ? d.report_every || 0 : 0);
  const reportEvery = (d) => {
    if (d.status === "removed" || d.type === "Coordinator" || isHub(d)) return "";
    const rp = d.reporting_profile || {};
    const cur = state.profCustom === d.ieee ? "custom" : rp.profile || "default";
    const every = d.report_every || 0;
    const [unitKey, size] = every ? [...REPORT_UNITS].reverse().find(([, n]) => every % n === 0) : ["min", 60];
    const learned = rp.gap ? t("profile.learned", { gap: span(rp.gap) }) : t("profile.learning");
    const now = rp.every ? t("report.on", { every: span(rp.every) }) : rp.waiting ? t("profile.waiting", { limit: span({ change: 10800, regular: 3600, chatty: 900 }[rp.default]) }) : t("profile.off_now");
    const opts = [["default", t("profile.default", { profile: t(`profile.brief.${rp.default || "off"}`) })], ["auto", t("profile.auto")], ...PROFILES.map((p) => [p, profLabel(p)]), ["custom", t("profile.custom")], ["off", t("profile.off")]];
    const custom = cur === "custom" ? `<div class="set-row"><div class="text"><div class="t1">${th("profile.custom_title")}</div><div class="t2">${th(rp.gap ? "report.usual" : "report.desc", { gap: esc(rp.gap ? span(rp.gap) : "") })}</div></div><div class="ctl">
        <input class="field" id="repN" type="number" min="1" step="1" style="width:80px" value="${every ? every / size : ""}" placeholder="—" inputmode="numeric" aria-label="${esc(t("profile.custom_title"))}">
        <select class="field" id="repU" aria-label="${esc(t("report.unit_aria"))}">${REPORT_UNITS.map(([k]) => `<option value="${k}" ${k === unitKey ? "selected" : ""}>${th(`report.unit_${k}`)}</option>`).join("")}</select>
        <button class="btn" data-act="save-report-every">${th("common.save")}</button></div></div>` : "";
    const select = `<select class="field prof-sel" id="repProf" data-ieee="${esc(d.ieee)}" aria-label="${esc(t("profile.title"))}">${opts.map(([k, l]) => `<option value="${k}" ${k === cur ? "selected" : ""}>${esc(l)}</option>`).join("")}</select>`;
    if (d.rhythm) return `<div class="sub-h">${th("report.title")}</div>${rhythmBlock(d, cur, select)}${custom}`;
    return `<div class="sub-h">${th("report.title")}</div>
      <div class="set-row"><div class="text"><div class="t1">${th("profile.title")}</div><div class="t2">${esc(learned)}. ${esc(now)}.</div>${cur === "default" ? `<div class="t2">${th("profile.default_from", { group: esc(t(`profile.group.${rp.group || "other"}`)) })}</div>` : ""}</div><div class="ctl">
        ${select}</div></div>${custom}`;
  };
  // Rhythm (rhythm.py): what was learned about how often the device reports, shown above the profile choice.
  // Slots are 3-hour blocks of the local week (weekday * 8 + hour // 3) in which long silences start;
  // "usually starting between 21:00 and 00:00" only when the blocks, folded onto one day, form a single run
  // of at most 4 (12 h), wrapping midnight allowed.
  const sleepWindow = (slots) => {
    const blocks = new Set((slots || []).map((s) => ((s % 8) + 8) % 8));
    if (!blocks.size || blocks.size > 4) return null;
    const starts = [...blocks].filter((b) => !blocks.has((b + 7) % 8));
    if (starts.length !== 1) return null;
    const hh = (b) => `${String(((b % 8) * 3) % 24).padStart(2, "0")}:00`;
    return { from: hh(starts[0]), to: hh(starts[0] + blocks.size) };
  };
  const rhythmBlock = (d, cur, select) => {
    const r = d.rhythm, rp = d.reporting_profile || {};
    const handSet = Boolean(rp.profile) && rp.profile !== "auto";
    const showSelect = handSet || cur === "custom" || state.rhythmOwn === d.ieee;
    // The profile in force, in words: "Regular (silent after 1 h)", or the limit for Custom / learned / Auto.
    const inForce = () => (handSet ? (PROFILES.includes(rp.profile) ? profLabel(rp.profile) : t("report.on", { every: span(rp.every) }))
      : rp.source === "default" && PROFILES.includes(rp.default) ? profLabel(rp.default) : t("report.on", { every: span(rp.every) }));
    const none = () => (rp.waiting ? t("profile.waiting", { limit: span({ change: 10800, regular: 3600, chatty: 900 }[rp.default]) }) : t("profile.off_now"));
    let body;
    if (r.learned) {
      const [low, high] = Array.isArray(r.usual) ? r.usual : [];
      const win = r.longest ? sleepWindow(r.sleep_slots) : null;
      // Excused: "Normal for this device" accepted the current silence. Not steady: no learned limit at all.
      // rp.excused only when the excused mark is what leaves the device without a limit (reporting_profiles.effective).
      const alert = rp.excused ? t("rhythm.excused")
        : handSet && rp.profile === "off" ? t("rhythm.alert_off")
        : !rp.every ? (handSet || r.steady ? none() : t("rhythm.unsteady"))
        : handSet ? t("rhythm.alert_own", { limit: span(rp.every) })
        : rp.source === "learned" ? t("rhythm.alert_value", { limit: span(rp.every) }) : t("rhythm.using", { profile: inForce() });
      body = kv([
        [th("rhythm.title"), t("rhythm.learned_from", { days: r.days ?? 0 })],
        [th("rhythm.reports"), high ? (low > 0 ? t("rhythm.reports_value", { low: span(low), high: span(high) }) : t("rhythm.reports_upto", { high: span(high) })) : null],
        [th("rhythm.sleeps"), r.longest ? (win ? t("rhythm.sleeps_when", { longest: span(r.longest), ...win }) : t("rhythm.sleeps_value", { longest: span(r.longest) })) : null],
        [th("rhythm.alert"), alert],
      ]);
    } else {
      const learning = t("rhythm.learning", { days: r.days ?? 0, need_days: r.need_days ?? 7, gaps: r.gaps ?? 0, need_gaps: r.need_gaps ?? 30 });
      body = `<div class="card-content"><div>${esc(learning)}</div><div class="muted">${esc(rp.every ? t("rhythm.using", { profile: inForce() }) : none())}</div></div>`;
    }
    const prof = showSelect ? `<div class="set-row"><div class="text"><div class="t1">${th("profile.title")}</div>${cur === "default" ? `<div class="t2">${th("profile.default_from", { group: esc(t(`profile.group.${rp.group || "other"}`)) })}</div>` : ""}</div><div class="ctl">${select}</div></div>` : "";
    const acts = [
      showSelect ? "" : `<button class="btn" data-act="rhythm-own" data-ieee="${esc(d.ieee)}">${th("rhythm.set_own")}</button>`,
      r.gaps || r.days ? `<button class="btn danger" data-act="rhythm-forget" data-ieee="${esc(d.ieee)}">${th("rhythm.forget")}</button>` : "",
    ].join("");
    return `${body}${prof}${acts ? `<div class="rhythm-acts">${acts}</div>` : ""}`;
  };
  // A sensor in a freezer or fridge (cold_watch.py): where it sits, its limit, how it is doing, and whether
  // anybody gets a message about it.
  const coldRow = (d) => {
    const c = d.cold;
    if (!c || d.status === "removed") return "";
    const hint = c.suggest ? th(`cold.suggest_${c.suggest}`) : th("cold.desc");
    return `<div class="set-row"><div class="text"><div class="t1">${th("cold.title")}</div><div class="t2">${hint}</div></div><div class="ctl"><select class="field" id="coldKind" data-ieee="${esc(d.ieee)}" aria-label="${esc(t("cold.title"))}">${["", "freezer", "fridge"].map((k) => `<option value="${k}"${k === (c.kind || "") ? " selected" : ""}>${th(`cold.kind_${k || "none"}`)}</option>`).join("")}</select></div></div>`;
  };
  // "on", or why no message goes out: the check only shows, is off, all alerts are off, or they have nowhere to go.
  const checkAlerts = (d, kind, o = state.data.options || {}) => (ignoredKinds(d).includes(kind) ? "muted" : o.alerts_enabled === false ? "all_off" : (o.disabled_checks || []).includes(kind) ? "off"
    : !(o.notify_checks || []).includes(kind) ? "show"
      : o.persistent_notifications || o.notify_service || o.ntfy_enabled || o.telegram_enabled || o.webhook_enabled ? "on" : "nowhere");
  // That as a row, with the button that changes it. on: the text while alerts are sent; done: said once turned on.
  const alertsRow = (d, kind, on, done) => {
    const alerts = checkAlerts(d, kind);
    const go = alerts === "show" || alerts === "off" ? `<button class="btn outlined" data-act="check-notify" data-kind="${kind}" data-done="${done}">${th("cold.alerts.enable")}</button>`
      : alerts === "on" || alerts === "muted" ? "" : `<button class="btn outlined" data-view="settings">${th("cold.alerts.settings")}</button>`;
    return `<div class="set-row"><div class="text"><div class="t1">${th("cold.alerts")}</div><div class="t2">${th(alerts === "on" ? on : `cold.alerts.${alerts}`)}</div></div>${go ? `<div class="ctl">${go}</div>` : ""}</div>`;
  };
  const coldBody = (d) => {
    const c = d.cold;
    if (!c || d.status === "removed") return "";
    if (!c.kind) return coldRow(d);
    // Above the limit, but not for long enough to be a problem yet: a defrost, or a door that was open.
    const now = ["ok", "learning"].includes(c.state) && c.value > c.limit ? "over" : c.state;
    const [min, max] = c.kind === "freezer" ? [-30, 0] : [0, 15];
    const says = t(`cold.state.${now}`, { duration: c.seconds ? span(c.seconds) : "", rise: c.rise ? `${num1(c.rise)} °C (${num1(c.rise * 1.8)} °F)` : "", days: c.days, need: c.need_days });
    return `${kv([[th("cold.now"), says],
        [th("cold.last"), c.value === null || c.value === undefined ? t("cold.no_reading") : t("cold.last_value", { value: degBoth(c.value), when: relTime(new Date(c.last * 1000).toISOString()) })],
        [th("cold.normal"), typeof c.normal === "number" ? t("cold.normal_value", { value: degBoth(c.normal) }) : t("cold.normal_learning", { days: c.days, need: c.need_days })]])}
      ${coldRow(d)}
      <div class="set-row"><div class="text"><div class="t1">${th("cold.limit")}</div><div class="t2">${th(`cold.limit_desc_${c.kind}`)}${c.own_limit ? ` ${th("cold.limit_own")}` : ""}</div></div><div class="ctl"><input class="field num" type="number" id="coldLimit" data-ieee="${esc(d.ieee)}" min="${min}" max="${max}" step="0.5" value="${esc(c.limit)}" aria-label="${esc(t("cold.limit"))}"><span class="unit">°C</span></div></div>
      ${alertsRow(d, "cold_storage", "cold.alerts.on", "cold.alerts.enabled")}`;
  };
  // What is plugged into a metering plug (appliance_power.py): one row per outlet, its settings folded under it.
  const appOutlet = (o) => (["_left", "_right", "_center"].includes(o) ? t(`appliance.outlet${o}`) : o ? t("appliance.outlet_n", { n: o.replace(/^_l?/, "") }) : "");
  const appKind = (d, a, label) => `<select class="field" id="appKind${esc(a.outlet)}" data-app="kind" data-outlet="${esc(a.outlet)}" data-ieee="${esc(d.ieee)}" aria-label="${esc(label)}">${["", ...APPLIANCES].map((k) => `<option value="${k}"${k === (a.kind || "") ? " selected" : ""}>${th(`appliance.kind_${k || "none"}`)}</option>`).join("")}</select>`;
  const appLabel = (a) => [t("appliance.title"), appOutlet(a.outlet)].filter(Boolean).join(": ");
  // Nothing set on the whole plug yet: the plain question, in the About card.
  const appRow = (d, a) => `<div class="set-row app-row"><div class="text"><div class="t1">${esc(appLabel(a))}</div><div class="t2">${th("appliance.desc")}</div></div><div class="ctl">${appKind(d, a, appLabel(a))}</div></div>`;
  const appRows = (d) => (d.status === "removed" ? [] : d.appliance || []).filter((a) => !a.kind).map((a) => appRow(d, a)).join("");
  // Its normal in words: only what is known by now.
  const appNormal = (a) => {
    const w = (key, v) => (typeof v === "number" ? t(key, { w: num1(v) }) : null);
    if (a.way === "runs") return a.run_s ? t("appliance.normal_run", { kwh: num2(a.run_kwh), duration: span(a.run_s) }) : null;
    if (a.way === "steady") return w("appliance.normal_mean", a.mean_w);
    return listOf([w("appliance.normal_running", a.running_w), w("appliance.normal_idle", a.idle_w)].filter(Boolean)) || null;
  };
  const appKey = (ieee, outlet) => `${ieee}${outlet}`;
  const appOne = (d, a) => {
    const unit = a.way === "runs" ? (v) => `${num2(v)} kWh` : (v) => `${num1(v)} W`;
    const vars = { duration: a.seconds ? span(a.seconds) : "", value: a.value ? unit(a.value) : "", normal: a.normal ? unit(a.normal) : "", have: a.have, need: a.need };
    const learning = a.kind && a.have < a.need ? t(a.way === "runs" ? "appliance.learning_runs" : "appliance.learning_days", vars) : null;
    const runs = a.share === undefined ? null : a.cycle ? t("appliance.share_cycle", { n: a.share, duration: span(a.cycle) }) : t("appliance.share", { n: a.share });
    const bare = learning && a.state === "learning";
    const says = !a.kind ? "" : bare ? `${t("appliance.learned")} · ${learning}` : t(`appliance.state.${a.state}`, vars);
    const tone = !a.kind ? "off" : ["nonstop", "stopped", "high"].includes(a.state) ? "warn" : "";
    const facts = [[th("appliance.normal"), appNormal(a)], [th("appliance.runs"), runs], [th("appliance.learned"), bare ? null : learning]].filter(([, v]) => v);
    const key = appKey(d.ieee, a.outlet), open = state.openApps.has(key), place = appOutlet(a.outlet), id = `data-outlet="${esc(a.outlet)}" data-ieee="${esc(d.ieee)}"`;
    return `<div class="app-one"><button type="button" class="app-head" data-act="app-open" data-key="${esc(key)}" aria-expanded="${open}" aria-controls="appMore${esc(a.outlet)}"><span class="state-ic ${tone}">${ic("power-plug")}</span>
        <span class="app-t"><span class="app-n">${a.label ? esc(a.label) : th(`appliance.kind_${a.kind || "none"}`)}</span>${says ? `<span class="app-s ${tone}">${esc(says)}</span>` : ""}${place ? `<span class="app-o">${esc(place)}</span>` : ""}${learning ? `<span class="app-bar"><i style="width:${Math.max(2, Math.min(100, Math.round((a.have / a.need) * 100)))}%"></i></span>` : ""}</span>
        ${a.now_w === undefined ? "" : `<b class="app-w">${num1(a.now_w)} W</b>`}${ic("chevron-down")}</button>
      <div class="app-more" id="appMore${esc(a.outlet)}"${open ? "" : " hidden"}>${facts.length ? kv(facts) : ""}
        <label class="app-f"><span>${th("appliance.title")}</span>${appKind(d, a, appLabel(a))}<small>${th(a.kind ? "appliance.change_hint" : "appliance.desc")}</small></label>
        ${a.kind ? `<label class="app-f"><span>${th("appliance.name")}</span><input class="field" type="text" id="appLabel${esc(a.outlet)}" data-app="label" ${id} maxlength="40" value="${esc(a.label)}" placeholder="${esc(t(`appliance.kind_${a.kind}`))}"><small>${th("appliance.name_hint")}</small></label>` : ""}
        ${a.have ? `<div class="app-again"><button class="btn outlined" data-act="app-relearn" ${id}>${th("appliance.relearn")}</button><small>${th("appliance.relearn_hint")}</small></div>` : ""}</div></div>`;
  };
  const appBody = (d) => {
    const all = d.status === "removed" ? [] : d.appliance || [];
    if (!all.some((a) => a.kind)) return "";
    return `${all.map((a) => appOne(d, a)).join("")}
      ${alertsRow(d, "appliance_power", "appliance.alerts_on", "appliance.alerts_enabled")}`;
  };
  // A sensor with a stand-in (stand_in.py): which of the two its Home Assistant entity shows, and why.
  const standInRow = (d) => (d.stand_ins?.length || !d.can_stand_in || !expertOn(d) ? "" : `<div class="set-row"><div class="text"><div class="t1">${th("standin.title")}</div><div class="t2">${th("standin.desc")}</div></div><div class="ctl"><button class="btn outlined" data-act="standin-add" data-ieee="${esc(d.ieee)}">${th("standin.add")}</button></div></div>`);
  const standInPair = (d, p) => {
    const [tone, word] = p.using === "main" ? ["ok", "standin.state.main"] : p.using === "stand_in" ? ["warn", "standin.state.stand_in"] : ["err", "standin.state.none"];
    const side = (k) => `<div class="muted">${th(`standin.${k}`)}: ${p[k] === d.ieee ? esc(nameOf(d) || d.ieee) : devLink(p[k])}${p.why[k] ? ` · ${th(`standin.why.${p.why[k]}`)}` : ""}</div>`;
    const back = p.back_at ? Math.max(60, p.back_at - Date.now() / 1000) : null;
    return `<div class="mt-item"><span class="mt-text"><span class="mt-title">${esc(p.name)}<span class="pill ${tone}">${th(word)}</span></span>${side("main")}${side("stand_in")}
      ${p.since ? `<span class="muted">${esc(t("standin.since", { when: fmtDate(p.since) }))}${back ? ` · ${esc(t("standin.back_in", { duration: span(back) }))}` : ""}</span>` : ""}</span>
      <span class="lost-act"><button class="icon-btn" data-act="standin-remove" data-ieee="${esc(d.ieee)}" data-id="${esc(p.id)}" aria-label="${esc(t("standin.remove_of", { name: p.name }))}" title="${esc(t("standin.remove_of", { name: p.name }))}">${ic("delete", "s20")}</button></span></div>`;
  };
  const standInCard = (d) => `${state.data.options?.ha_entities === false ? `<div class="card-content muted">${th("standin.entities_off")}</div>` : ""}<div class="rep-list">${d.stand_ins.map((p) => standInPair(d, p)).join("")}</div>
    ${d.can_stand_in ? `<div class="row-actions"><button class="btn" data-act="standin-add" data-ieee="${esc(d.ieee)}">${ic("plus", "s18")}${th("standin.add")}</button></div>` : ""}`;
  // How long the door of a contact sensor usually stays open (open_time.py), under Expected reporting.
  const openTime = (d) => {
    const o = d.open_time;
    if (!o || d.status !== "active") return "";
    const open = o.since ? span(Date.now() / 1000 - o.since) : null;
    const rows = [[th("opentime.now"), open]];
    if (o.learned) {
      const parts = Object.entries(o.parts || {});
      const rules = [o, ...parts.map(([, p]) => p)];
      const limits = rules.map((r) => r.limit).filter(Boolean);
      const [low, high] = [Math.min(...limits), Math.max(...limits)];
      rows.unshift([th("opentime.usual"), t("opentime.within", { usual: span(o.usual) })],
        [th("opentime.parts"), parts.length ? parts.map(([k, p]) => t(`opentime.part.${k}`, { usual: span(p.usual) })).join(" · ") : null],
        [th("opentime.alert"), !limits.length ? t("opentime.left_open") : low === high ? t("opentime.after", { limit: span(low) }) : t("opentime.after_range", { low: span(low), high: span(high) })]);
    } else rows.unshift([th("opentime.usual"), t("opentime.learning", { days: o.days, need_days: o.need_days, n: o.openings, need_n: o.need_openings })]);
    return `<div class="sub-h">${th("opentime.title")}</div>${kv(rows)}`;
  };
  // Does a motion sensor still see what the rest of its area notices (motion_blind.py), under Time open.
  const motionCheck = (d) => {
    const m = d.motion_check;
    if (!m || d.status !== "active") return "";
    const params = { area: m.area, days: m.days, need_days: m.need_days, n: m.chances, need_n: m.need_chances, percent: m.rate, missed: m.missed };
    const rows = [[th("motioncheck.state"), t(`motioncheck.state.${m.state}`, params)]];
    if (m.others) {
      rows.push([th("motioncheck.others"), m.others.join(", ") + (m.more ? ` ${t("motioncheck.more", { n: m.more })}` : "")],
        [th("motioncheck.rate"), typeof m.rate === "number" ? t("motioncheck.rate_value", params) : null],
        [th("motioncheck.missed"), m.missed && m.state !== "learning" ? String(m.missed) : null],
        [th("motioncheck.last"), m.moved ? relTime(new Date(m.moved * 1000).toISOString()) : null]);
    }
    return `<div class="sub-h">${th("motioncheck.title")}</div>${kv(rows)}`;
  };
  // Settings > Checks: the default profile for each device type, summed up on one line, edited in place.
  const profileDefaults = () => {
    const defs = state.data?.report_defaults || {};
    const line = [...PROFILES, "off"].map((p) => { const gs = PROFILE_GROUPS.filter((g) => defs[g] === p); return gs.length ? `${cap(gs.map((g) => t(`profile.gshort.${g}`)).join(", "))}: ${t(`profile.brief.${p}`)}` : ""; }).filter(Boolean).join(" · ");
    const rows = state.profEdit ? PROFILE_GROUPS.map((g) => `<div class="set-row compact sub-row"><div class="text"><div class="t1">${th(`profile.group.${g}`)}</div></div><div class="ctl"><select class="field" data-profdef="${g}" aria-label="${esc(t(`profile.group.${g}`))}">${[...PROFILES, "off"].map((p) => `<option value="${p}" ${defs[g] === p ? "selected" : ""}>${esc(profLabel(p))}</option>`).join("")}</select></div></div>`).join("") : "";
    return `<div class="set-row"><div class="text"><div class="t1">${th("profile.defaults")}</div><div class="t2">${esc(line)}</div><div class="t2">${th("profile.defaults_desc")}</div></div><div class="ctl"><button class="btn" data-act="profile-edit" aria-expanded="${!!state.profEdit}" ${state.data ? "" : "disabled"}>${th(state.profEdit ? "common.done" : "profile.edit")}</button></div></div>${rows}`;
  };

  // Cold-weather allowance (battery_cold.py): three cells and one line, only when the cold changed the estimate.
  const batCold = (m) => {
    const c = m.battery_cold;
    if (!c || m.battery_estimate_days == null) return "";
    const cell = (key, value) => `<div><small>${th(key)}</small><b>${value}</b></div>`;
    const when = (days) => esc(batMonth(new Date(Date.now() + days * 86400000).toISOString().slice(0, 10)));
    return `<div class="info-grid">${cell("battery.cold.runs_low", when(m.battery_estimate_days))}${cell("battery.cold.without", when(c.days_without))}${cell("battery.cold.temp", th("battery.cold.temp_value", { n: Math.round(c.temp) }))}</div>
      <div class="card-content muted">${th(c.kind === "coin" ? "battery.cold.note_coin" : "battery.cold.note")}</div>`;
  };
  // Numbered rechargeable cells in this device (upkeep.js). Nothing without any, or when none was ever in it.
  const cellsHere = (d, reps) => {
    const here = cellList().filter((c) => c.state === "in" && c.ieee === d.ieee);
    if (here.length) return `<div class="sub-h">${th("cells.here")}</div>${here.map((c) => cellRow(c)).join("")}`;
    if (!cellList().length || !reps.length || reps[0][0].cells?.length || !reps.some(([r]) => r.cells?.length)) return "";
    return `<div class="sub-h">${th("cells.here")}</div><div class="card-content muted">${th("cells.not_noted")}</div><div class="row-actions"><button class="btn outlined" data-act="cells-edit" data-ieee="${esc(d.ieee)}" data-index="${reps[0][1]}">${th("cells.say_which")}</button></div>`;
  };
  const cellsOn = (r) => { const names = (r.cells || []).map(cellNameOf).filter(Boolean); return names.length ? ` · ${esc(t("cells.on_entry", { cells: names.join(", ") }))}` : ""; };
  const tabBattery = (d, compact = false) => {
    const m = d.metrics || {}, rec = d.battery_record || { type: "", quantity: null, installed: "", replacements: [] };
    const est = m.battery_estimate_days, bm = m.battery_est_source === "model" ? m.battery_model : null;
    // Level not trusted: the estimate is how long the last battery lasted, or there is none yet.
    const bt = m.battery_trust, noEst = bt ? "battery.no_estimate_yet" : "battery.no_estimate";
    const trustNote = bt ? `<div class="card-content">${batTrustPill(d)} <span class="muted">${esc(batTrustLine(d))}</span></div>` : "";
    const reps = (rec.replacements || []).map((r, i) => [r, i]).reverse();
    // The estimate with the cold allowed for: its cells take the place of "Next battery".
    const cold = !rec.unreliable && d.status === "active" ? batCold(m) : "";
    return `
      ${compact ? "" : `<div class="more-hero"><span class="state-ic" style="color:${batColor(d.battery, batLow(d))}">${ic("battery")}</span><div class="big">${typeof d.battery === "number" ? `${Math.round(d.battery)} %` : "—"}</div>
        <div class="sub">${rec.unreliable ? th("battery.unreliable_no_estimate") : est === null || est === undefined ? th(noEst) : est <= 0 ? th("battery.due_now") : bt ? esc(cap(t("battery.untrusted_left", { span: batSpan(Math.round(est)) }))) : th("battery.days_left", { n: Math.round(est) })}</div></div>
      <div class="more-actions"><button class="btn outlined" data-act="battery-replaced">${ic("battery-sync", "s18")}${th("battery.replaced")}</button></div>`}
      ${compact && !rec.unreliable && d.status === "active" ? `<div class="kv">${cold ? "" : `<div><span>${th("battery.next")}</span><b${est == null ? ' class="muted"' : ""}>${est == null ? th(noEst) : est <= 0 ? th("battery.due_now") : th("battery.next_about", { date: esc(batMonth(batDue(m))) })}</b></div>`}${bm ? `<div><span>${th("battery.based_on")}</span><b>${th("battery.based_on_value", { model: esc(bm.model), type: esc(bm.type), n: bm.devices, life: esc(batLife(bm)) })}</b></div>` : ""}</div>${bm ? `<div class="card-content muted">${th("battery.model_note")}</div>` : ""}` : ""}
      ${compact && d.status !== "removed" && !(d.issues || []).some((i) => i.kind === "battery_low") ? `<div class="row-actions"><button class="btn outlined" data-act="battery-replaced">${ic("battery-sync", "s18")}${th("battery.replaced")}</button></div>` : ""}
      ${trustNote}
      ${!compact && bm ? `<div class="card-content muted">${th("battery.based_on")}: ${th("battery.based_on_value", { model: esc(bm.model), type: esc(bm.type), n: bm.devices, life: esc(batLife(bm)) })}. ${th("battery.model_note")}</div>` : ""}
      ${cold}
      ${rec.pending ? `<div class="alerts"><div class="alert" style="--a:var(--info)">${ic("battery-sync")}<div class="body"><b>${th("battery.pending_title")}</b> ${th("battery.pending_text", { date: esc(fmtDate(rec.pending.date, false)), note: esc(rec.pending.note || "") })}</div><div class="alert-acts"><button class="btn" data-act="bat-pending" data-action="dismiss">${th("battery.pending_dismiss")}</button><button class="btn" data-act="bat-pending" data-action="confirm">${th("battery.pending_confirm")}</button></div></div></div>` : ""}
      ${sparkline(m.battery_spark, { min: 0, max: 100, color: batColor(d.battery, batLow(d)), hover: { key: "spark-bat", value: (v) => t("chart.battery", { value: Math.round(v) }) } })}
      ${cellsHere(d, reps)}
      <div class="sub-h">${th("battery.details")}${rec.source === "battery_notes" ? ` · ${th("battery.from_bn")}` : rec.source === "library" ? ` · ${th("battery.from_library")}` : ""}</div>
      <form class="form" id="batForm">
        <label>${th("battery.type")}<input class="field" name="type" list="batTypes" value="${esc(rec.type || "")}" placeholder="CR2032, AAA…" autocomplete="off"></label>
        <label>${th("battery.quantity")}<input class="field" name="quantity" type="number" inputmode="numeric" min="1" max="20" value="${esc(rec.quantity ?? "")}" placeholder="1"></label>
        <label class="wide">${th("battery.installed")}<input class="field" name="installed" type="date" value="${esc(rec.installed || "")}"></label>
      </form>
      <datalist id="batTypes">${["CR2032", "CR2450", "CR2477", "CR1632", "CR123A", "AAA", "AA", "18650", t("battery.rechargeable")].map((x) => `<option value="${esc(x)}"></option>`).join("")}</datalist>
      <div class="row-actions"><button class="btn" data-act="save-battery">${th("common.save")}</button><span class="saved" id="savedBat">${th("common.saved")}</span></div>
      <div class="set-row"><div class="text"><div class="t1">${th("battery.unreliable")}</div><div class="t2">${th("battery.unreliable_desc")}</div></div>
        <label class="switch"><input type="checkbox" id="batUnrelSw" data-ieee="${esc(d.ieee)}" ${rec.unreliable ? "checked" : ""} aria-label="${esc(t("battery.unreliable"))}"><span class="track"></span><span class="thumb"></span></label></div>
      <div class="set-row"><div class="text"><div class="t1">${th("battery.rechargeable_switch")}</div><div class="t2">${th("battery.rechargeable_desc")}</div>${rec.rechargeable_set === true || rec.rechargeable_set === false ? `<button class="link-btn" type="button" data-act="bat-recharge-auto" data-ieee="${esc(d.ieee)}">${th("battery.rechargeable_auto")}</button>` : ""}</div>
        <label class="switch"><input type="checkbox" id="batRechargeSw" data-ieee="${esc(d.ieee)}" ${rec.rechargeable ? "checked" : ""} aria-label="${esc(t("battery.rechargeable_switch"))}"><span class="track"></span><span class="thumb"></span></label></div>
      <div class="sub-h">${th("battery.history")}</div>
      ${reps.length ? `<div class="rep-list">${reps.map(([r, i]) => `<div><span>${esc(fmtDate(r.date, false))}${r.brand ? ` · ${esc(r.brand)}` : ""}${cellsOn(r)} <span class="muted">· ${esc(r.source)}${r.note ? ` · ${esc(r.note)}` : ""}</span></span><span class="rep-acts">${r.cells?.length || cellsAsk(d) ? `<button class="icon-btn" data-act="cells-edit" data-ieee="${esc(d.ieee)}" data-index="${i}" aria-label="${esc(t("cells.on_change"))}" title="${esc(t("cells.on_change"))}">${ic("battery-sync", "s20")}</button>` : ""}<button class="icon-btn" data-act="bat-brand" data-index="${i}" aria-label="${esc(t(r.brand ? "battery.brand_edit" : "battery.brand_add"))}">${ic("pencil", "s20")}</button><button class="icon-btn" data-act="bat-remove" data-index="${i}" aria-label="${esc(t("battery.remove_entry"))}">${ic("delete", "s20")}</button></span></div>`).join("")}</div>`
        : `<div class="card-content muted">${rec.last_replaced ? th("battery.last_replaced_bn", { date: esc(fmtDate(rec.last_replaced, false)) }) : th("battery.no_replacements")}</div>`}`;
  };

  // Parent per routing scan (end devices only), fetched when the History tab opens; refreshed after a new scan.
  const HOPS = { cache: new Map(), pending: new Set() };
  const HOP_COLORS = ["#26a69a", "#7e57c2", "#ef6c00", "#1e88e5", "#d81b60", "#7cb342", "#8d6e63"];
  const loadHops = async (ieee, last) => {
    if (HOPS.pending.has(ieee)) return;
    HOPS.pending.add(ieee);
    try { HOPS.cache.set(ieee, { at: Date.now(), last, data: await api(`api/parents?ieee=${encodeURIComponent(ieee)}`) }); }
    catch (err) { HOPS.cache.set(ieee, { at: Date.now(), last, error: err.message }); }
    HOPS.pending.delete(ieee);
    if (state.open === ieee && state.moreTab === "history") renderMore();
  };
  const hopsHtml = (d) => {
    if (d.type !== "EndDevice") return "";
    const last = (state.data.scan_times?.[d.instance] || []).slice(-1)[0] || "";
    const c = HOPS.cache.get(d.ieee);
    if (!c || c.last !== last || Date.now() - c.at > 5 * 60_000) loadHops(d.ieee, last);
    if (!c) return `<div class="sub-h">${th("hops.title_plain")}</div><div class="card-content muted">${th("common.loading")}</div>`;
    if (c.error) return `<div class="sub-h">${th("hops.title_plain")}</div><div class="card-content muted">${th("hops.load_failed", { error: esc(c.error) })}</div>`;
    const h = c.data;
    if (!h.scans.length) return `<div class="sub-h">${th("hops.title_plain")}</div><div class="card-content muted">${th("hops.none", { n: h.days })}</div>`;
    const colors = new Map();
    h.scans.slice().reverse().forEach((r) => { if (!colors.has(r.ieee)) colors.set(r.ieee, HOP_COLORS[colors.size % HOP_COLORS.length]); });
    const day = (iso) => intl((l) => new Date(iso).toLocaleDateString(l, { weekday: "short", day: "numeric", month: "short" }));
    // Scans in a row through the same router are one line, with their dates and link quality range.
    const runs = [];
    for (const r of h.scans) { const last = runs[runs.length - 1]; if (last && last[0].ieee === r.ieee) last.push(r); else runs.push([r]); }
    const lq = (run) => { const v = run.map((r) => r.lqi).filter((x) => x !== null && x !== undefined); if (!v.length) return ""; const lo = Math.min(...v), hi = Math.max(...v); return ` · LQI ${lo === hi ? lo : `${lo}–${hi}`}`; };
    const rows = runs.map((run) => { const r = run[0], end = run[run.length - 1]; return `<div class="hop"><span class="d" title="${esc(fmtDate(r.at))}">${esc(run.length > 1 ? `${day(end.at)} – ${day(r.at)}` : day(r.at))}</span><span class="p"><span class="dot" style="--c:${colors.get(r.ieee)}"></span><span>${esc(r.name)}${esc(lq(run))}${run.length > 1 ? ` <span class="muted">· ${esc(t("hops.scans", { n: run.length }))}</span>` : ""}</span></span><span class="chg">${run.some((x) => x.changed) ? th("hops.changed") : ""}</span></div>`; }).join("");
    const best = h.best && h.parents > 1 ? th("hops.best", { name: `<b>${esc(h.best.name)}</b>`, lqi: esc(h.best.lqi) }) + (h.changes >= h.threshold ? ` ${th("hops.advice")}` : "") : "";
    return `<div class="sub-h">${th("hops.title", { n: h.scans.length })}</div><div>${rows}</div>${best ? `<div class="card-content muted" style="font-size:13px">${best}</div>` : ""}`;
  };

  // A "payload changed" logbook entry: the keys as + and − chips, and what in HA still uses a gone one.
  const payloadDiff = (d, e) => {
    if (e.kind !== "payload changed") return "";
    const keys = (v) => (Array.isArray(v) ? v.filter((k) => typeof k === "string") : []);
    const chips = [...keys(e.added).map((k) => `<span class="add">+ ${esc(k)}</span>`), ...keys(e.removed).map((k) => `<span class="del">− ${esc(k)}</span>`)].join("");
    const issue = d.payload_change?.at === e.time && (d.issues || []).find((i) => i.kind === "payload_changed");
    return `${chips ? `<div class="diff">${chips}</div>` : ""}${e.firmware ? `<div class="t2">${th("history.payload_firmware", { version: esc(e.firmware) })}</div>` : ""}${issue ? `<div class="t2">${th("history.payload_used", { names: esc(issue.params?.names || ""), entities: esc(issue.params?.entities || "") })}</div>` : ""}`;
  };
  const tabHistory = (d) => {
    const names = (d.names || []).filter((n) => n.name && !IEEE_RE.test(n.name)).slice().reverse();
    const events = (state.data.events || []).filter((e) => e.ieee === d.ieee).slice(-60).reverse();
    // Newest first; the same kind of event several times in a row is one line ("11 times, 9 to 19 Nov").
    const runs = [];
    for (const e of events) { const last = runs[runs.length - 1]; if (last && last[0].kind === e.kind && (last[0].detail || "") === (e.detail || "")) last.push(e); else if (runs.length < 30) runs.push([e]); else break; }
    const removed = visible().filter((x) => x.status === "removed" && x.ieee !== d.ieee && !x.successor).sort((a, b) => collator.compare(nameOf(a) || "~", nameOf(b) || "~"));
    let lineage = "";
    if (d.successor) lineage += `<div><span>${th("more.replaced_by", { device: devLink(d.successor) })}</span><button class="btn" data-act="unlink" data-old="${esc(d.ieee)}" data-new="${esc(d.successor)}">${th("common.unlink")}</button></div>`;
    (d.predecessors || []).forEach((p) => { lineage += `<div><span>${th("history.replaces", { device: devLink(p) })}</span><button class="btn" data-act="unlink" data-old="${esc(p)}" data-new="${esc(d.ieee)}">${th("common.unlink")}</button></div>`; });
    const suggText = (s) => {
      const name = `<b>${esc(s.name || s.ieee)}</b>`;
      if (s.reason === "model_new") return th("history.possibly_replaced_by", { name, when: esc(relTime(s.joined, true)) });
      if (s.reason === "model_old") return th(s.offline_since ? "history.possibly_replaces_offline" : "history.possibly_replaces_model", { name, date: esc(fmtDate(s.offline_since || s.removed_at, false) || t("history.earlier")) });
      return th("history.possibly_replaces", { name, date: esc(fmtDate(s.removed_at, false) || t("history.earlier")) });
    };
    const suggActs = (s) => {
      if (!s.reason) return `<button class="btn" data-act="link" data-old="${esc(s.ieee)}" data-new="${esc(d.ieee)}">${th("common.link")}</button>`;
      const [o, n] = s.reason === "model_new" ? [d.ieee, s.ieee] : [s.ieee, d.ieee];
      return `<div class="alert-acts"><button class="btn" data-act="rep-dismiss" data-old="${esc(o)}" data-new="${esc(n)}">${th("replace.not_this")}</button><button class="btn filled" data-act="replace" data-ieee="${esc(o)}" data-new="${esc(n)}">${th("replace.button")}</button></div>`;
    };
    const sugg = (d.suggestions || []).map((s) => `<div class="alert" style="--a:var(--info)">${ic(s.reason ? "swap-horizontal" : "link-variant")}<div class="body">${suggText(s)}</div>${suggActs(s)}</div>`).join("");
    return `
      <div class="sub-h">${th("history.logbook")}</div>
      ${runs.length ? runs.map((r) => { const e = r[0]; const [icon, color] = EVENT_ICON(e.kind); return `<div class="log" style="cursor:default"><span class="state-ic" style="color:${color}">${ic(icon)}</span><div class="text">${logLine(e)}${r.length > 1 ? `<span class="t2">${th("history.repeats", { n: r.length, from: esc(fmtDate(r[r.length - 1].time, false)), to: esc(fmtDate(e.time, false)) })}</span>` : payloadDiff(d, e)}</div></div>`; }).join("") : `<div class="card-content muted">${th("history.nothing_logged")}</div>`}
      <div class="sub-h">${th("history.names")}</div>
      ${names.length ? `<ul class="names">${names.map((n) => { const now = n.name === d.friendly_name && d.status !== "removed"; return `<li class="${now ? "now" : ""}">${ic(now ? "check" : "pencil", "s20")}<div><div class="t1">${esc(n.name)}${now ? ` ${th("history.current")}` : ""}</div><div class="t2">${esc(`${n.from ? fmtDate(n.from, false) : t("common.unknown")} – ${n.until ? fmtDate(n.until, false) : now ? t("history.present") : t("history.unknown_lower")}`)} · ${esc(n.source || "")}</div></div></li>`; }).join("")}</ul>` : `<div class="card-content muted">${th("history.never_named")}</div>`}
      ${hopsHtml(d)}
      <div class="sub-h">${th("history.replacements")}</div>
      ${sugg ? `<div class="alerts">${sugg}</div>` : ""}
      ${lineage ? `<div class="rep-list">${lineage}</div>` : !sugg ? `<div class="card-content muted">${th("history.not_linked")}</div>` : ""}
      ${d.status !== "removed" && removed.length ? `<div class="row-actions"><select class="field" id="linkSel" aria-label="${esc(t("history.link_removed"))}" style="flex:1;min-width:0"><option value="">${th("history.link_removed")}</option>${removed.map((x) => `<option value="${esc(x.ieee)}">${esc(nameOf(x) || x.ieee)}${x.removed_at ? ` · ${th("history.removed_on", { date: esc(fmtDate(x.removed_at, false)) })}` : ""}</option>`).join("")}</select><button class="btn" data-act="link-sel">${th("common.link")}</button></div>` : ""}`;
  };

  // ------------------------------------------------------------ long-range charts (Trends tab)
  const TREND_RANGES = [["24h", "trends.range.24h"], ["7d", "trends.range.7d"], ["30d", "trends.range.30d"], ["90d", "trends.range.90d"]];
  const TREND = { range: TREND_RANGES.some((r) => r[0] === store.get("z2mt.trendRange")) ? store.get("z2mt.trendRange") : "30d", cache: new Map(), pending: new Set() };
  const loadTrend = async (ieee, range) => {
    const key = `${ieee}|${range}`;
    if (TREND.pending.has(key)) return;
    TREND.pending.add(key);
    try { TREND.cache.set(key, { at: Date.now(), data: await api(`api/metrics?ieee=${encodeURIComponent(ieee)}&range=${range}`) }); }
    catch (err) { TREND.cache.set(key, { at: Date.now(), error: err.message }); }
    TREND.pending.delete(key);
    if (state.open === ieee && tabShown("trends")) renderMore();
  };
  document.addEventListener("click", (e) => {
    const b = e.target.closest("[data-trend-range]");
    if (!b) return;
    TREND.range = b.dataset.trendRange;
    store.set("z2mt.trendRange", TREND.range);
    renderMore();
  });
  const CH = { W: 720, H: 180, PAD: 8 };
  // Polyline as a path, broken where readings are missing for longer than `gap` seconds.
  const gapPath = (pts, sx, sy, gap) => pts.map((p, i) => `${i && p[0] - pts[i - 1][0] <= gap ? "L" : "M"}${sx(p[0]).toFixed(1)},${sy(p[1]).toFixed(1)}`).join("");
  // The plot is inset by CH.PAD at top and bottom so a line at 0 or at the top value isn't drawn on the edge.
  // hover(sx, sy) returns the chart's hover data; marks ([[x, label]]) get a label in a strip above the plot.
  const bigChart = ({ x0, x1, lo, hi, yTicks, xTicks, body, hover = null, marks = [], key = "" }) => {
    const sx = (x) => ((x - x0) / (x1 - x0 || 1)) * CH.W;
    const sy = (y) => CH.PAD + (1 - (y - lo) / (hi - lo || 1)) * (CH.H - 2 * CH.PAD);
    const grid = yTicks.map((v) => `<line x1="0" x2="${CH.W}" y1="${sy(v).toFixed(1)}" y2="${sy(v).toFixed(1)}" stroke="var(--divider)" vector-effect="non-scaling-stroke"/>`).join("");
    const pct = (x) => Math.max(0, Math.min(100, (sx(x) / CH.W) * 100));
    const padTop = marks.length ? 24 : 4;
    const markLabels = marks.map(([x, label]) => { const f = pct(x) / 100; return `<span class="bigchart-mark ${f > 0.85 ? "end" : f < 0.15 ? "start" : ""}" style="left:calc(44px + (100% - 60px) * ${f.toFixed(4)})">${label}</span>`; }).join("");
    return `<div class="bigchart-wrap${marks.length ? " has-marks" : ""}"><svg class="bigchart" viewBox="0 0 ${CH.W} ${CH.H}" preserveAspectRatio="none" aria-hidden="true" ${hover ? hoverAttrs(key, hover(sx, sy)) : ""}>${grid}${body(sx, sy)}</svg>
      ${yTicks.map((v) => `<span class="bigchart-y" style="top:${(padTop + sy(v)).toFixed(0)}px">${v}</span>`).join("")}${markLabels}</div>
      <div class="bigchart-x">${xTicks.map((x, i) => `<span class="${i === 0 ? "first" : i === xTicks.length - 1 ? "last" : ""}" style="left:${pct(x).toFixed(1)}%">${esc(x === "now" ? t("trends.now") : fmtTick(x, x1 - x0))}</span>`).join("")}</div>`;
  };
  const fmtTick = (ts, spanS) => intl((l) => new Date(ts * 1000).toLocaleString(l, spanS <= 2 * 86400 ? { hour: "2-digit", minute: "2-digit" } : { day: "numeric", month: "short" }));
  const evenTicks = (x0, x1, n = 5) => Array.from({ length: n }, (_, i) => x0 + ((x1 - x0) * i) / (n - 1));
  const trendLegend = (items) => `<div class="trend-legend">${items.map(([c, l, extra = ""]) => `<span><i style="background:${c};${extra}"></i>${l}</span>`).join("")}</div>`;

  const lqiChart = (h) => {
    const { line, band } = h.lqi;
    if (line.length < 2) return `<div class="card-content muted">${th("trends.lqi_empty")}</div>`;
    const top = Math.max(...band.map((b) => b[2]), ...line.map((p) => p[1]));
    const hi = Math.min(255, Math.max(100, Math.ceil(top / 50) * 50));
    const yTicks = []; for (let v = 0; v <= hi; v += hi > 150 ? 100 : 50) yTicks.push(v);
    const step = h.range === "24h" || h.range === "7d" ? 3600 : 86400;
    const hourly = step === 3600;
    return bigChart({ x0: h.start, x1: h.end, lo: 0, hi, yTicks, xTicks: evenTicks(h.start, h.end), key: "trend-lqi",
      // Hourly points sit mid-hour and daily ones mid-day, so the heading names the hour or day they cover.
      hover: (sx, sy) => ({ p: line.map(([x, v]) => {
        const day = Math.floor(x / 86400) * 86400, b = band.find((r) => r[0] === day);
        return [pctX(sx(x), CH.W), pctX(sy(v), CH.H), fmtHover(x - (hourly ? 1800 : 43200), hourly), t("chart.lqi", { value: Math.round(v) }),
          ...(b ? [t("chart.lqi_range", { min: Math.round(b[1]), max: Math.round(b[2]) })] : [])];
      }) }),
      body: (sx, sy) => {
        // Moments and periods marked in the interference log (Network > Radio).
        const marked = (h.marks || []).map((m) => {
          const at = (x) => sx(Math.max(h.start, Math.min(h.end, x))), a = at(m.start), b = m.lasting ? a : at(m.end ?? h.end);
          return `<rect x="${a.toFixed(1)}" y="0" width="${Math.max(b - a, 2).toFixed(1)}" height="${CH.H}" fill="var(--state-icon)" fill-opacity="${b - a > 2 ? 0.2 : 0.6}"/>`;
        }).join("");
        const clampX = (x) => sx(Math.max(h.start, Math.min(h.end, x)));
        // One stepped shape per run of consecutive days, so neighbouring days don't leave seams.
        const runs = [];
        band.forEach((b, i) => { if (i && b[0] - band[i - 1][0] === 86400) runs[runs.length - 1].push(b); else runs.push([b]); });
        const rects = runs.map((run) => {
          const topEdge = run.map(([day, , mx]) => `${clampX(day).toFixed(1)},${sy(mx).toFixed(1)} ${clampX(day + 86400).toFixed(1)},${sy(mx).toFixed(1)}`).join(" ");
          const bottomEdge = run.slice().reverse().map(([day, mn]) => `${clampX(day + 86400).toFixed(1)},${sy(mn).toFixed(1)} ${clampX(day).toFixed(1)},${sy(mn).toFixed(1)}`).join(" ");
          return `M${topEdge} ${bottomEdge}Z`;
        }).join("");
        return `<rect x="0" y="${sy(50).toFixed(1)}" width="${CH.W}" height="${(sy(0) - sy(50)).toFixed(1)}" fill="var(--warning)" fill-opacity="0.05"/>
          ${marked}<path d="${rects}" fill="var(--primary)" fill-opacity="0.18"/>
          <line x1="0" x2="${CH.W}" y1="${sy(50).toFixed(1)}" y2="${sy(50).toFixed(1)}" stroke="var(--warning)" stroke-width="1.5" stroke-dasharray="6 4" vector-effect="non-scaling-stroke"/>
          <path d="${gapPath(line, sx, sy, step * 3)}" fill="none" stroke="var(--primary)" stroke-width="2" stroke-linejoin="round" vector-effect="non-scaling-stroke"/>`;
      } });
  };

  const batteryChart = (h, d) => {
    const b = h.battery, pts = b.points;
    if (pts.length < 2) return `<div class="card-content muted">${th("trends.battery_empty")}</div>`;
    const x0 = b.start, histSpan = h.end - x0, last = pts[pts.length - 1];
    // The projection may run past "now" by up to half the history span, so the history stays readable.
    const x1 = b.empty_at ? Math.max(h.end, Math.min(b.empty_at, h.end + histSpan / 2)) : h.end;
    const reps = ((d.battery_record || {}).replacements || []).map((r) => Math.min(Date.parse(`${r.date}T12:00:00Z`) / 1000, h.end)).filter((at) => at >= x0);
    const proj = b.empty_at && b.empty_at > last[0] ? { endX: Math.min(b.empty_at, x1) } : null;
    // Straight line from the latest reading down to 10 % at empty_at.
    const projY = (x) => last[1] - ((last[1] - 10) * (x - last[0])) / (b.empty_at - last[0]);
    return bigChart({ x0, x1, lo: 0, hi: 100, yTicks: [0, 25, 50, 75, 100], xTicks: x1 > h.end ? [...evenTicks(x0, h.end, 4), x1] : evenTicks(x0, h.end), key: "trend-bat",
      marks: reps.map((at) => [at, `${ic("battery-sync")}${th("trends.replaced")}`]),
      hover: (sx, sy) => {
        const p = pts.map(([x, v]) => [pctX(sx(x), CH.W), pctX(sy(v), CH.H), fmtHover(x, false), t("chart.battery", { value: Math.round(v) })]);
        if (proj) for (let k = 1; k <= 12; k++) {
          const x = last[0] + ((proj.endX - last[0]) * k) / 12, v = projY(x);
          p.push([pctX(sx(x), CH.W), pctX(sy(v), CH.H), fmtHover(x, false), t("chart.projected", { value: Math.round(v) })]);
        }
        const m = reps.map((at) => [pctX(sx(at), CH.W), t("trends.replaced_on", { date: fmtDate(at, false) })]);
        if (proj && b.empty_at <= x1) m.push([pctX(sx(b.empty_at), CH.W), t("trends.reaches_10_on", { date: fmtDate(b.empty_at, false) })]);
        return { c: "var(--success)", p, m };
      },
      body: (sx, sy) => {
        let projLine = "";
        if (proj) {
          projLine = `<line x1="${sx(last[0]).toFixed(1)}" y1="${sy(last[1]).toFixed(1)}" x2="${sx(proj.endX).toFixed(1)}" y2="${sy(projY(proj.endX)).toFixed(1)}" stroke="var(--text-2)" stroke-width="2" stroke-dasharray="6 5" vector-effect="non-scaling-stroke"/>`;
          if (b.empty_at <= x1) projLine += `<line x1="${sx(b.empty_at).toFixed(1)}" x2="${sx(b.empty_at).toFixed(1)}" y1="0" y2="${CH.H}" stroke="var(--text-2)" stroke-dasharray="2 4" vector-effect="non-scaling-stroke"/>`;
        }
        const now = x1 > h.end ? `<line x1="${sx(h.end).toFixed(1)}" x2="${sx(h.end).toFixed(1)}" y1="0" y2="${CH.H}" stroke="var(--divider)" stroke-width="2" vector-effect="non-scaling-stroke"/>` : "";
        // Replacements are events, not readings: thin, dashed and faded, with a labelled icon above the plot.
        const marks = reps.map((at) => `<line x1="${sx(at).toFixed(1)}" x2="${sx(at).toFixed(1)}" y1="0" y2="${CH.H}" stroke="var(--state-icon)" stroke-opacity="0.7" stroke-width="1.5" stroke-dasharray="4 4" vector-effect="non-scaling-stroke"/>`).join("");
        // Readings get round dots (zero-length round-capped strokes stay round in the stretched plot):
        // every reading when there are few, otherwise the latest one, so a short or flat line still shows.
        const dots = (pts.length <= 14 ? pts : [last]).map(([x, v]) => `M${sx(x).toFixed(1)},${sy(v).toFixed(1)}h0`).join("");
        return `${now}${marks}${projLine}<path d="${gapPath(pts, sx, sy, 3 * 86400)}" fill="none" stroke="var(--success)" stroke-width="2" stroke-linejoin="round" vector-effect="non-scaling-stroke"/>
          <path d="${dots}" stroke="var(--success)" stroke-width="7" stroke-linecap="round" vector-effect="non-scaling-stroke"/>`;
      } });
  };

  const tabTrends = (d) => {
    const key = `${d.ieee}|${TREND.range}`;
    const c = TREND.cache.get(key);
    if (!c || Date.now() - c.at > 5 * 60_000) loadTrend(d.ieee, TREND.range);
    const label = t(TREND_RANGES.find((r) => r[0] === TREND.range)[1]);
    const chips = `<div class="trend-head"><div class="chips" role="group" aria-label="${esc(t("a11y.range"))}">${TREND_RANGES.map(([k, l]) => `<button class="chip" data-trend-range="${k}" aria-pressed="${TREND.range === k}">${th(l)}</button>`).join("")}</div></div>`;
    if (!c) return `${chips}<div class="card-content muted">${th("common.loading")}</div>`;
    if (c.error) return `${chips}<div class="card-content muted">${th("trends.load_failed", { error: esc(c.error) })}</div>`;
    const h = c.data, isBat = !!d.battery_record || typeof d.battery === "number";
    const tm = h.lqi.trend_month, b = h.battery;
    const trend = tm === null || tm === undefined ? "—" : Math.abs(tm) < 1 ? t("trends.steady") : t("trends.per_month", { value: `${tm > 0 ? "+" : "−"}${Math.abs(Math.round(tm))}` });
    const empty = b.estimate_days === null || b.estimate_days === undefined ? "—" : b.estimate_days <= 0 ? t("trends.now") : intl((l) => new Date(b.empty_at * 1000).toLocaleDateString(l, { month: "short", year: "numeric" }));
    // Matter over Wi-Fi has no link quality at all; Thread devices get it from the topology.
    // Wi-Fi devices have a signal in dBm (on the Connection card), never link quality.
    const hasLqi = !dbmNet(d) && (d.instance !== "matter" || h.lqi.avg !== null || typeof d.lqi === "number");
    const stats = [...(hasLqi ? [[t("trends.lqi_avg", { range: label }), h.lqi.avg === null ? "—" : Math.round(h.lqi.avg)], [t("trends.lqi_trend"), trend, tm !== null && tm <= -5 ? "var(--warning-text)" : ""]] : []),
      ...(isBat ? [[t("trends.battery_drain"), b.drain_month === null ? "—" : t("trends.percent_per_month", { value: b.drain_month < 1 ? b.drain_month.toFixed(1) : Math.round(b.drain_month) })], [t("trends.reaches_10"), empty, b.estimate_days !== null && b.estimate_days <= 30 ? "var(--error)" : ""]] : [])];
    const batLabel = th(TREND.range === "24h" ? "trends.battery_7d" : "trends.battery");
    return `${chips}
      ${hasLqi ? `<div class="sub-h">${th("trends.lqi_title")}</div>
      ${lqiChart(h)}
      ${h.marks?.length && h.lqi.line.length > 1 ? `<p class="tnote">${th("marks.on_chart", { names: esc(listOf([...new Set(h.marks.map((m) => m.label))].slice(-5))) })}</p>` : ""}
      ${trendLegend([["var(--primary)", th(h.range === "24h" || h.range === "7d" ? "trends.hourly_avg" : "trends.daily_avg")], ["var(--primary)", th("trends.daily_range"), "opacity:.3;height:8px;vertical-align:0"], ["var(--warning)", th("trends.weak")]])}` : ""}
      ${pingChart(d)}
      ${isBat ? `<div class="sub-h">${batLabel}</div>${batteryChart(h, d)}${trendLegend([["var(--success)", th("trends.battery_pct")], ["var(--text-2)", th("trends.projection")], ["var(--state-icon)", th("trends.replaced"), "background:repeating-linear-gradient(90deg,var(--state-icon) 0 4px,transparent 4px 7px);opacity:.8"]])}` : ""}
      ${!hasLqi && !isBat ? `<div class="card-content muted">${th(d.instance === "wifi" ? "page.wifi_no_trends" : d.instance === "zwave" ? "page.zwave_no_trends" : d.instance === "bluetooth" ? "page.bt_no_trends" : isHub(d) ? "page.hub_no_trends" : "page.matter_no_trends")}</div>` : ""}
      ${stats.length ? `<div class="trend-stats-wrap"><div class="trend-stats" style="--n:${stats.length}">${stats.map(([k, v, color]) => `<div><small>${esc(k)}</small><b${color ? ` style="color:${color}"` : ""}>${esc(v)}</b></div>`).join("")}</div></div>` : ""}
      ${isBat && (b.estimate_days === null || b.estimate_days === undefined) ? `<div class="card-content muted" style="font-size:13px">${th("trends.estimate_needs")}</div>` : ""}`;
  };

  // Under the asset form: how long the warranty has left, or when it ended.
  const warrantyLine = (a) => {
    if (!/^\d{4}-\d{2}-\d{2}$/.test(a.warranty_until || "")) return "";
    const end = new Date(`${a.warranty_until}T12:00:00`), now = new Date(`${todayIso()}T12:00:00`);
    const days = Math.round((end - now) / 86400000);
    return `<div class="card-content muted" style="font-size:13px">${th("warranty.line", { when: esc(warrantyWhen(days, a.warranty_until)) })}</div>`;
  };
  // ------------------------------------------------------------ photo of where it is
  // One photo per device (device_photo.py). The dialogs are in photo.js. Each new photo has a new id, and so a new address.
  const photoSrc = (d) => `api/photo?ieee=${encodeURIComponent(d.ieee)}&v=${encodeURIComponent(d.photo.id)}`;
  const photoAlt = (d) => { const name = nameOf(d) || d.ieee; return d.photo.caption ? t("photo.alt_caption", { name, caption: d.photo.caption }) : t("photo.alt", { name }); };
  // Where someone is about to go looking: a small picture that opens large.
  const photoThumb = (d) => (d?.photo ? `<button type="button" class="ph-thumb" data-act="photo-view" data-ieee="${esc(d.ieee)}" aria-haspopup="dialog"><img src="${esc(photoSrc(d))}" alt="" width="56" height="56" loading="lazy" decoding="async"><span><b>${th("photo.see")}</b>${d.photo.caption ? `<span>${esc(d.photo.caption)}</span>` : ""}</span></button>` : "");
  // The same in a list with many rows: words only, so a list doesn't load a picture per row.
  const photoLink = (d) => (d?.photo ? `<button type="button" class="ph-link" data-act="photo-view" data-ieee="${esc(d.ieee)}" aria-haspopup="dialog">${ic("map-marker-outline", "s18")}<span>${th("photo.see")}<span class="sr">: ${esc(nameOf(d) || d.ieee)}</span></span></button>` : "");
  const photoBody = (d) => {
    const at = `data-ieee="${esc(d.ieee)}"`;
    if (!d.photo) return d.status === "removed" ? "" : `<div class="card-content muted">${th("photo.none")}</div><div class="row-actions"><button class="btn" data-act="photo-edit" ${at}>${ic("plus", "s18")}${th("photo.add")}</button></div>`;
    return `<button type="button" class="ph-big" data-act="photo-view" ${at} aria-haspopup="dialog"><img src="${esc(photoSrc(d))}" alt="${esc(photoAlt(d))}" loading="lazy" decoding="async"></button>
      ${d.photo.caption ? `<p class="ph-cap">${esc(d.photo.caption)}</p>` : ""}
      <div class="row-actions"><button class="btn" data-act="photo-edit" ${at}>${ic("pencil", "s18")}${th("photo.edit")}</button><button class="btn danger" data-act="photo-remove" ${at}>${ic("delete", "s18")}${th("photo.remove")}</button></div>`;
  };
  // ------------------------------------------------------------ repair log
  // What was tried on the device and whether it helped (repair_log.py works out the results). The dialogs are in repairs.js.
  const REPAIR_ACTIONS = ["battery", "repaired", "moved", "power_cycled", "reconfigured", "firmware", "other"];
  const REPAIR_SHOWN = 5;
  const repairName = (r) => (r.action === "other" ? r.note || t("repair.action.other") : t(`repair.action.${r.action}`));
  const repairSpan = (s) => (s < 172800 ? span(s) : batSpan(Math.round(s / 86400)));
  const repairResult = (r) => {
    if (r.result === "worked") return ["ok", r.lasted !== null ? t("repair.worked_for", { span: repairSpan(r.lasted) }) : t(r.outcome ? "repair.worked" : "repair.worked_so_far")];
    if (r.result === "failed") return ["err", t("repair.failed")];
    return ["", t(r.result === "pending" ? "repair.pending" : "repair.unknown")];
  };
  const repairRow = (d, r) => {
    const [tone, word] = repairResult(r), name = repairName(r), at = `data-ieee="${esc(d.ieee)}" data-id="${esc(r.id)}"`;
    const facts = [fmtDate(r.at, false), listOf(r.kinds.map((k) => t(`check.${k}.label`))), r.auto ? t("repair.by_shepherd") : ""].filter(Boolean).join(" · ");
    const btn = (act, icon, key) => `<button class="icon-btn" data-act="${act}" ${at} aria-label="${esc(t(key, { what: name }))}" title="${esc(t(key, { what: name }))}">${ic(icon, "s20")}</button>`;
    return `<div class="mt-item"><span class="mt-text"><span class="mt-title">${esc(name)}<span class="pill ${tone}">${esc(word)}</span></span><span class="muted">${esc(facts)}</span>${r.note && r.action !== "other" ? `<span class="muted">${esc(r.note)}</span>` : ""}</span>
      <span class="lost-act">${btn("repair-edit", "pencil", "repair.edit_of")}${btn("repair-remove", "delete", "repair.remove_of")}</span></div>`;
  };
  const repairSection = (d) => {
    if (d.type === "Coordinator") return "";
    const rows = (d.repairs || []).map((r) => repairRow(d, r)), more = rows.slice(REPAIR_SHOWN);
    return `${rows.length ? `<div class="rep-list">${rows.slice(0, REPAIR_SHOWN).join("")}</div>` : `<div class="card-content muted">${th("repair.empty")}</div>`}
      ${more.length ? `<details class="sec-more"><summary>${th("repair.older", { n: more.length })}</summary><div class="rep-list">${more.join("")}</div></details>` : ""}
      <div class="row-actions"><button class="btn" data-act="repair-add" data-ieee="${esc(d.ieee)}">${ic("plus", "s18")}${th("repair.add")}</button></div>`;
  };
  // Beside a problem: what helped (or didn't) the last time the device had it.
  const lastRepair = (d) => {
    const r = d?.last_repair && (d.repairs || []).find((x) => x.id === d.last_repair);
    if (!r) return "";
    const what = r.action === "other" ? `“${repairName(r)}”` : repairName(r);
    const line = r.result === "failed" ? t("repair.last_failed", { what }) : r.lasted !== null ? t("repair.last_worked_for", { what, span: repairSpan(r.lasted) }) : t("repair.last_worked", { what });
    return `<div class="last-repair">${ic("history", "s18")}<span>${esc(line)}</span></div>`;
  };
  const tabAsset = (d) => {
    const a = d.asset || {};
    const f = (k, key, type = "text", cls = "") => `<label class="${cls}">${th(key)}<input class="field" name="${k}" type="${type}" value="${esc(a[k] || "")}" autocomplete="off"></label>`;
    return `${photoBody(d) ? `<div class="sub-h">${th("photo.title")}</div>${photoBody(d)}` : ""}
      ${maintSection(d)}
      ${d.type === "Coordinator" ? "" : `<div class="sub-h">${th("repair.title")}</div>${repairSection(d)}`}
      <div class="sub-h">${th("asset.title")}</div>${ageLine(d)}
      <form class="form" id="assetForm">${f("location", "asset.location", "text", "wide")}${f("purchase_date", "asset.purchased", "date")}${f("warranty_until", "asset.warranty", "date")}${f("shop", "asset.shop")}${f("price", "asset.price")}${f("serial", "asset.serial", "text", "wide")}</form>
      ${warrantyLine(a)}
      <div class="row-actions"><button class="btn" data-act="save-asset">${th("common.save")}</button><span class="saved" id="savedAsset">${th("common.saved")}</span></div>
      <div class="sub-h">${th("asset.notes")}</div>
      <div class="form"><label class="wide"><textarea class="field" id="note" aria-label="${esc(t("asset.notes"))}" placeholder="${esc(t("asset.note_placeholder"))}">${esc(d.note || "")}</textarea></label></div>
      <div class="row-actions"><button class="btn" data-act="save-note">${th("asset.save_note")}</button><span class="saved" id="savedNote">${th("common.saved")}</span><span class="spacer"></span><button class="btn danger" data-act="forget">${ic("delete", "s18")}${th("asset.forget")}</button></div>
      <div class="card-content muted" style="font-size:12px">${th("asset.sources", { sources: esc((d.sources || []).join(" · ") || "—") })}</div>`;
  };

  // ------------------------------------------------------------ live messages (Messages tab)
  // The app keeps the last 50 messages per device in memory; the tab fetches them while it is open.
  const MSG_KINDS = [["state", "msgs.state"], ["availability", "msgs.availability"], ["command", "msgs.commands"]];
  // Values that change with every message: highlighting them would hide the changes that matter.
  // The Reports tab counts changes in the app and leaves out the same ones: keep NOISE in report_pattern.py in step.
  const MSG_NOISE = new Set(["linkquality", "last_seen", "elapsed"]);
  const MSG = { ieee: null, list: null, error: null, paused: false, pending: false,
    show: new Set((() => { try { const v = JSON.parse(store.get("z2mt.msgKinds")); return Array.isArray(v) ? v : null; } catch (e) { return null; } })() || MSG_KINDS.map((k) => k[0])) };
  const msgTime = (at) => intl((l) => new Date(at * 1000).toLocaleTimeString(l, { hour: "2-digit", minute: "2-digit", second: "2-digit" }));
  const msgObj = (m) => { if (!m || m.kind !== "state" || m.payload[0] !== "{") return null; try { const o = JSON.parse(m.payload); return o && typeof o === "object" && !Array.isArray(o) ? o : null; } catch (e) { return null; } };
  const msgPayload = (m, prev) => {
    const o = msgObj(m);
    if (!o) return esc(m.payload);
    const p = msgObj(prev);
    return `{${Object.entries(o).map(([k, v]) => { const val = esc(JSON.stringify(v)); return `${esc(JSON.stringify(k))}:${p && !MSG_NOISE.has(k) && JSON.stringify(p[k]) !== JSON.stringify(v) ? `<mark>${val}</mark>` : val}`; }).join(",")}}`;
  };
  const msgOutcome = (m) => (m.kind !== "command" ? "" : typeof m.reply_ms === "number" ? t("msgs.answered", { time: fmtMs(m.reply_ms) }) : m.missed ? t("msgs.missed") : "");
  const msgRow = (m, prev) => {
    const time = `<time>${esc(msgTime(m.at))}</time>`;
    if (m.kind === "availability") return `<div class="av">${time}<span translate="no" class="mono">availability ${esc(m.payload)}</span></div>`;
    if (m.kind === "command") { const out = msgOutcome(m); return `<div class="cmd">${time}<span translate="no" class="mono">→ /${esc(m.topic || "set")} ${esc(m.payload)}${out ? ` · ${esc(out)}` : ""}</span></div>`; }
    return `<div>${time}<span translate="no" class="mono">${msgPayload(m, prev)}</span></div>`;
  };
  // Shown messages as [message, previous state message], newest first. Changes are found against the
  // device's previous state message, whatever the filters hide.
  const msgShown = () => {
    const all = MSG.list || [], prev = new Map();
    let older = null;
    for (let i = all.length - 1; i >= 0; i--) if (all[i].kind === "state") { prev.set(i, older); older = all[i]; }
    return all.map((m, i) => [m, prev.get(i)]).filter(([m]) => MSG.show.has(m.kind));
  };
  const msgRows = () => {
    if (!MSG.list) return MSG.error ? `<div class="muted">${th("msgs.failed", { error: esc(MSG.error) })}</div>` : `<div class="muted">${th("common.loading")}</div>`;
    const shown = msgShown();
    if (!shown.length) return `<div class="muted">${th(MSG.list.length ? "msgs.none_shown" : "msgs.none")}</div>`;
    return shown.map(([m, prev]) => msgRow(m, prev)).join("");
  };
  const drawMessages = () => {
    if (state.open !== MSG.ieee || state.moreTab !== "messages") return;
    const box = document.getElementById("msgList");
    if (box) box.innerHTML = msgRows(); else renderMore();
  };
  const loadMessages = async (ieee) => {
    if (MSG.pending) return;
    MSG.pending = true;
    try {
      const r = await api(`api/messages?ieee=${encodeURIComponent(ieee)}`);
      if (MSG.ieee === ieee && !MSG.paused) {
        const changed = JSON.stringify(r.messages) !== JSON.stringify(MSG.list);
        MSG.list = r.messages; MSG.error = null;
        if (changed) drawMessages();
      }
    } catch (err) { if (MSG.ieee === ieee) { MSG.error = err.message; if (!MSG.list) drawMessages(); } }
    MSG.pending = false;
    if (MSG.ieee === ieee && !MSG.paused && MSG.zlog && Date.now() - MSG.zat > 15000) zlDeviceLoad(ieee);
  };
  // A line of Zigbee2MQTT's log (api/z2m_log): here the ones about one device, all of them on Network > Coordinator.
  const zlText = (l) => `${new Date(l.at * 1000).toISOString()} ${l.level} ${l.text}${l.n > 1 ? ` (x${l.n})` : ""}`;
  const zlRow = (l, link = false) => `<div><span class="state-ic" style="color:var(--${l.level === "error" ? "error" : "warning"})">${ic(l.level === "error" ? "alert-circle" : "alert", "s18")}</span><div class="text">
      <div translate="no" class="mono">${esc(l.text)}</div><div class="t2">${esc(t(l.level === "error" ? "zlog.error" : "zlog.warning"))} · ${esc(fmtDate(l.at))}${l.n > 1 ? ` · ${th("zlog.times", { n: l.n })}` : ""}${link && l.ieee ? ` · ${devLink(l.ieee)}` : ""}</div></div></div>`;
  const zlDevice = () => (MSG.zlog?.length ? `<div class="sub-h">${th("zlog.device")}</div><div class="zlog">${MSG.zlog.slice(0, 20).map((l) => zlRow(l)).join("")}</div>` : "");
  const zlDeviceLoad = async (ieee) => {
    MSG.zat = Date.now();
    try {
      const { lines } = await api(`api/z2m_log?ieee=${encodeURIComponent(ieee)}`);
      if (MSG.ieee !== ieee) return;
      MSG.zlog = lines;
      const box = document.getElementById("zlDevice");
      if (box) box.innerHTML = zlDevice();
    } catch (err) { /* the messages above say so when the app is gone */ }
  };
  const tabMessages = (d) => {
    if (MSG.ieee !== d.ieee) { MSG.ieee = d.ieee; MSG.list = null; MSG.error = null; MSG.paused = false; MSG.zlog = null; loadMessages(d.ieee); if (otaDirect(d)) zlDeviceLoad(d.ieee); }
    return `<div class="msg-bar"><div class="chips" role="group" aria-label="${esc(t("msgs.filter"))}">${MSG_KINDS.map(([k, l]) => `<button class="chip" data-act="msg-kind" data-kind="${k}" aria-pressed="${MSG.show.has(k)}">${ic("check", "s18")}${th(l)}</button>`).join("")}</div>
        <div class="msg-acts"><button class="btn" data-act="msg-pause" aria-pressed="${MSG.paused}">${ic(MSG.paused ? "play" : "pause", "s18")}${th(MSG.paused ? "msgs.resume" : "msgs.pause")}</button><button class="btn" data-act="msg-copy">${ic("content-copy", "s18")}${th("msgs.copy")}</button></div></div>
      <div class="msgs" id="msgList">${msgRows()}</div>
      <p class="tnote">${th("msgs.note", { n: 50 })}</p><div id="zlDevice">${zlDevice()}</div>`;
  };

  // ------------------------------------------------------------ hourly heatmap (Reports tab)
  // A week of hours from /api/report_pattern (report_pattern.py), fetched only while the tab is open. The
  // app works out the days and hours in its own time zone, so they are shown as they come: dates are
  // built and formatted in UTC here, and the browser's zone never moves them.
  const HEAT = { cache: new Map(), pending: new Set(), sel: null, at: null, jump: false };
  const HEAT_MS = 60000;
  const heatId = (date, hour) => `hm-${date}-${hour}`;
  const heatDate = (date, hour = 0, minute = 0) => { const [y, m, d] = date.split("-").map(Number); return new Date(Date.UTC(y, m - 1, d, hour, minute)); };
  const heatWhen = (data, date, hour) => {
    const hm = (h) => fmtr("hm-time", (l) => new Intl.DateTimeFormat(l, { hour: "2-digit", minute: "2-digit", timeZone: "UTC" })).format(heatDate(date, h, data.minute));
    return `${fmtr("hm-day", (l) => new Intl.DateTimeFormat(l, { weekday: "long", timeZone: "UTC" })).format(heatDate(date))} ${hm(hour)}–${hm(hour + 1)}`;
  };
  // The open device's marks, by cell id.
  const heatMarks = (data) => { const out = new Map(); data.marks.forEach((m) => { const id = heatId(m.date, m.hour); if (!out.has(id)) out.set(id, []); out.get(id).push(m); }); return out; };
  const heatCells = (data) => data.days.flatMap((day) => day.hours.map((c, hour) => ({ id: heatId(day.date, hour), date: day.date, hour, c })));
  const heatCount = (c) => t(c.now ? "heat.count_now" : "heat.count", { n: c.n });
  const heatLabel = (data, x, marks) => [`${heatWhen(data, x.date, x.hour)}: ${x.c ? heatCount(x.c) : t("heat.no_record")}`, ...marks.map((m) => (m.router ? t("heat.router") : cap(eventKind(m.event.kind))))].join(". ");
  const heatSummary = (data) => {
    const x = heatCells(data).find((y) => y.id === HEAT.sel);
    if (!x) return `<p class="muted">${th("heat.hint")}</p>`;
    const c = x.c, when = heatWhen(data, x.date, x.hour), lines = [];
    if (c?.n) {
      if (c.compared) {
        lines.push(th("heat.same", { n: c.same }));
        if (c.compared < c.n) lines.push(th("heat.not_compared", { n: c.n - c.compared }));
      } else lines.push(th(data.breakdown ? "heat.not_recorded" : "heat.z2m_only"));
    }
    const keys = c?.n ? c.keys || [] : [], marks = heatMarks(data).get(x.id) || [];
    return `<h4>${esc(when)} · ${esc(c ? heatCount(c) : t("heat.no_record"))}</h4>
      ${lines.map((l) => `<p>${l}</p>`).join("")}
      ${keys.length ? `<div class="hm-sub">${th("heat.changed")}</div><ul>${keys.map(([k, n]) => `<li><span>${esc(readingName(k))}</span><span class="muted">${th("heat.times", { n })}</span></li>`).join("")}</ul>` : ""}
      ${marks.map((m) => `<div class="hm-ev">${m.router ? `<div class="t1">${th("heat.router_to", { name: esc(m.router.name), previous: esc(m.router.previous) })}</div><div class="t2">${th("heat.router_seen", { time: esc(fmtDate(m.router.at)) })}</div>` : logLine(m.event)}</div>`).join("")}`;
  };
  const heatBody = (ieee) => {
    const got = HEAT.cache.get(ieee), data = got?.data;
    if (!data) return `<div class="card-content muted">${got ? th("heat.failed", { error: esc(got.error) }) : th("common.loading")}</div>`;
    const marks = heatMarks(data), cells = heatCells(data);
    // One tab stop: where the arrows last were, else the chosen hour, else the hour that is running.
    const stop = [HEAT.at, HEAT.sel].find((id) => id && cells.some((x) => x.id === id)) || (cells.findLast((x) => x.c) || cells[0]).id;
    const head = (date) => { const at = heatDate(date), part = (o) => fmtr(`hm-${Object.keys(o)[0]}`, (l) => new Intl.DateTimeFormat(l, { ...o, timeZone: "UTC" })).format(at); return `<span class="hm-d"><span>${esc(part({ weekday: "short" }))}</span> <span>${esc(at.getUTCDate())}</span></span>`; };
    const cell = (x) => {
      const m = marks.get(x.id) || [], label = esc(heatLabel(data, x, m));
      return `<button type="button" class="hm-c ${x.c ? `l${x.c.level}` : "none"}" id="${x.id}" data-act="heat-pick" aria-pressed="${HEAT.sel === x.id}" tabindex="${x.id === stop ? 0 : -1}" aria-label="${label}" title="${label}">${m.length ? "<i></i>" : ""}</button>`;
    };
    const key = (cls, k) => `<span><i class="hm-c ${cls}">${cls === "mark" ? "<i></i>" : ""}</i>${th(k)}</span>`;
    return `<div class="hm-head"><h3>${th("heat.title")}</h3>${data.usual ? `<span class="muted">${th("heat.usual", { n: Math.max(1, Math.round(data.usual)) })}</span>` : ""}</div>
      ${got.error ? `<div class="hm-err">${th("heat.failed", { error: esc(got.error) })}</div>` : ""}
      <div class="hm" role="group" aria-label="${esc(t("heat.title"))}"><span></span>${data.days[0].hours.map((_, h) => `<span class="hm-h" aria-hidden="true">${String(h).padStart(2, "0")}</span>`).join("")}
        ${data.days.map((day) => head(day.date) + cells.filter((x) => x.date === day.date).map(cell).join("")).join("")}</div>
      <div class="hm-legend">${key("l0", "heat.none")}${key("l1", "heat.less")}${key("l2", "heat.as_usual")}${key("l3", "heat.more")}${key("l4", "heat.far_more")}${key("none", "heat.no_record")}${key("mark", "heat.mark")}</div>
      <div class="hm-sum" id="heatSum" aria-live="polite">${heatSummary(data)}</div>
      <p class="tnote">${th("heat.note")}</p>`;
  };
  // Draw the box again without losing the hour that has the keyboard focus or how far the summary is scrolled.
  const drawHeat = () => {
    const box = document.getElementById("heatBox");
    if (!box || state.moreTab !== "reports") return;
    const had = box.contains(document.activeElement) ? document.activeElement.id : null;
    const top = document.getElementById("heatSum")?.scrollTop;
    box.innerHTML = heatBody(state.open);
    if (top && document.getElementById("heatSum")) document.getElementById("heatSum").scrollTop = top;
    if (had) document.getElementById(had)?.focus({ preventScroll: true });
    if (HEAT.jump && HEAT.cache.get(state.open)) { HEAT.jump = false; showHeat(); }
  };
  // After a click on the tile: on a phone the tiles fill the screen, so bring the tab's content into view.
  const showHeat = () => { const box = document.getElementById("heatBox"); if (box && box.getBoundingClientRect().top > window.innerHeight / 2) box.scrollIntoView({ block: "start", behavior: glide() }); };
  const loadHeat = async (ieee) => {
    if (HEAT.pending.has(ieee)) return;
    HEAT.pending.add(ieee);
    let got;
    try { got = { data: await api(`api/report_pattern?ieee=${encodeURIComponent(ieee)}`) }; }
    // A refresh that fails keeps the hours it had, and says so.
    catch (err) { got = { data: HEAT.cache.get(ieee)?.data, error: err.message }; }
    HEAT.pending.delete(ieee);
    // A late answer for a device no longer open must not push out the open one's hours.
    if (state.open !== ieee) return;
    HEAT.cache.clear();
    HEAT.cache.set(ieee, { ...got, at: Date.now() });
    drawHeat();
  };
  const refreshHeat = () => { const got = HEAT.cache.get(state.open); if (!got || Date.now() - got.at > HEAT_MS) loadHeat(state.open); };
  // On a narrow layout the summary is stuck to the bottom and grows: keep the hour in use clear of it.
  const clearHeat = (b) => {
    const over = b.getBoundingClientRect().bottom + 8 - document.getElementById("heatSum").getBoundingClientRect().top;
    if (over > 0) (usePage() ? window : b.closest(".more-body")).scrollBy({ top: over });
  };
  const pickHeat = (b) => {
    HEAT.sel = HEAT.sel === b.id ? null : b.id;
    HEAT.at = b.id;
    document.querySelectorAll("#heatBox .hm .hm-c").forEach((c) => { c.setAttribute("aria-pressed", String(c.id === HEAT.sel)); c.tabIndex = c === b ? 0 : -1; });
    const data = HEAT.cache.get(state.open)?.data;
    if (data) { document.getElementById("heatSum").innerHTML = heatSummary(data); clearHeat(b); }
  };
  // Arrow keys follow what is on screen: hours run across on a wide page and down on a narrow one.
  const moveHeat = (e, b) => {
    const cells = [...b.parentElement.querySelectorAll("button.hm-c")], i = cells.indexOf(b), across = cells[0].offsetTop === cells[1].offsetTop;
    const day = Math.floor(i / 24), hour = i % 24, step = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[e.key];
    if (!step) return false;
    const [dh, dd] = across ? step : [step[1], step[0]], to = [day + dd, hour + dh];
    e.preventDefault();
    if (to[0] < 0 || to[0] >= cells.length / 24 || to[1] < 0 || to[1] > 23) return true;
    const next = cells[to[0] * 24 + to[1]];
    HEAT.at = next.id;
    b.tabIndex = -1; next.tabIndex = 0; next.focus();
    clearHeat(next);
    return true;
  };
  const tabReports = (d) => {
    if (HEAT.ieee !== d.ieee) Object.assign(HEAT, { ieee: d.ieee, sel: null, at: null });
    refreshHeat();
    return `<div class="hm-box" id="heatBox">${heatBody(d.ieee)}</div>`;
  };

  // ------------------------------------------------------------ device tabs
  // Every tab of the device view, in order: key, label, and where it appears ("page" = full page,
  // "sheet" = side panel and pop-up, nothing = both).
  const DEVICE_TABS = [
    ["overview", "more.tab.overview", "page"], ["info", "more.tab.info", "sheet"], ["health", "more.tab.health", "sheet"], ["trends", "more.tab.trends", "sheet"],
    ["history", "more.tab.history", "sheet"], ["history", "page.timeline", "page"], ["battery", "more.tab.battery", "sheet"],
    ["reports", "more.tab.reports"], ["messages", "more.tab.messages"], ["community", "more.tab.community"], ["asset", "more.tab.notes"],
  ];
  // Does the tab have anything to show for this device? One small test per tab; a tab with no content
  // is left out of the row. d is the device; x holds the facts that come from outside it (tabFacts).
  // When unsure, a tab stays: a tab that is not listed here always shows.
  const TAB_HAS = {
    overview: () => true,
    info: () => true,
    health: () => true,
    trends: () => true,
    history: () => true,
    asset: () => true,
    // A mains device with no battery record has no battery to show.
    battery: (d) => !!d.battery_record || typeof d.battery === "number",
    // The hourly heatmap: any source that has sent something this week.
    reports: (d) => d.type !== "Coordinator" && !!d.strip?.reports,
    // Live messages come from Zigbee2MQTT only, and the coordinator has none.
    messages: (d, x) => d.type !== "Coordinator" && !x.zha && !x.viaHa,
    // Ratings are per model: shown when the model is rated, or the device has a model the user could rate.
    community: (d, x) => d.type !== "Coordinator" && (!!x.rated || !!(d.model || d.model_id)),
  };
  const tabFacts = (d) => ({ zha: isZha(), viaHa: viaHa(d), rated: !!cmEntry(d) });
  const deviceTabs = (d, where) => { const x = tabFacts(d); return DEVICE_TABS.filter(([k, , w]) => (!w || w === where) && (!TAB_HAS[k] || TAB_HAS[k](d, x)) && !(EXPERT_TABS.has(k) && !expertOn(d))); };
  // The last tab the user opened is remembered per browser, and the next device opens on it when it has that tab.
  const TAB_KEY = "z2mt.devTab";
  const prefTab = () => { const k = store.get(TAB_KEY); return !DEVICE_TABS.some((x) => x[0] === k) ? (usePage() ? "overview" : "info") : usePage() && OVERVIEW_TABS.includes(k) ? "overview" : k; };
  // The tab row never wraps or scrolls: fitTabs moves the tabs that do not fit into the More menu.
  const tabStrip = (tabs) => `<div class="more-tabs"><div class="tab-row" role="tablist" aria-label="${esc(t("more.details"))}">${tabs.map(([k, l]) => `<button class="tab" role="tab" id="mtab-${k}" data-tab="${k}" aria-controls="moreBody" aria-selected="${state.moreTab === k}" tabindex="${state.moreTab === k ? 0 : -1}">${th(l)}</button>`).join("")}</div>
      <span class="dev-more tab-more" hidden><button class="tab" data-act="dev-more" aria-haspopup="menu" aria-expanded="false" aria-label="${esc(t("more.more_tabs"))}">${th("more.more")}${ic("chevron-down", "s18")}</button><span class="menu" role="menu" hidden></span></span></div>`;
  const fitTabs = () => document.querySelectorAll(".more-tabs").forEach((nav) => {
    const row = nav.querySelector(".tab-row"), more = nav.querySelector(".tab-more");
    if (!row || !more || !nav.clientWidth || more.querySelector(".menu:not([hidden])")) return;
    const tabs = [...row.querySelectorAll('[role="tab"]')];
    tabs.forEach((b) => { b.hidden = false; });
    more.hidden = true;
    const over = () => row.scrollWidth > row.clientWidth + 1;
    if (!over()) return;
    more.hidden = false;
    // Last tabs go first; the open tab always stays in the row.
    const out = [];
    for (let i = tabs.length - 1; i >= 0 && over(); i--) { if (tabs[i].getAttribute("aria-selected") === "true") continue; tabs[i].hidden = true; out.unshift(tabs[i]); }
    more.querySelector(".menu").innerHTML = out.map((b) => `<button role="menuitem" tabindex="-1" data-tab="${esc(b.dataset.tab)}">${b.innerHTML}</button>`).join("");
  });
  const moreHtml = (d) => {
    const tabs = deviceTabs(d, "sheet");
    if (!tabs.find((t) => t[0] === state.moreTab)) state.moreTab = "info";
    const fn = { info: tabInfo, health: tabHealth, history: tabHistory, trends: tabTrends, battery: tabBattery, reports: tabReports, messages: tabMessages, community: tabCommunity, asset: tabAsset }[state.moreTab];
    const name = nameOf(d);
    return `
      <div class="more-head"><button class="icon-btn" data-act="close" aria-label="${esc(t("common.close"))}">${ic("close")}</button>
        <div class="titles"><h2 id="moreTitle" class="${name ? "" : "unknown"}">${esc(name || t("devices.unnamed"))}</h2><small>${esc([d.area, t("net.network", { name: netLabel(d.instance) })].filter(Boolean).join(" · "))}</small></div>
        ${d.critical && d.status !== "removed" ? critTag() : ""}${d.stored && d.status !== "removed" ? storeTag() : ""}
        <button class="icon-btn" data-act="copy" data-ieee="${esc(d.ieee)}" aria-label="${esc(t("more.copy_ieee"))}" title="${esc(t("more.copy", { ieee: d.ieee }))}">${ic("content-copy")}</button></div>
      ${stripHtml(d)}
      ${tabStrip(tabs)}
      <div class="more-body" id="moreBody" role="tabpanel" aria-labelledby="mtab-${state.moreTab}">${fn(d)}</div>`;
  };
  // ------------------------------------------------------------ device page
  // Header: who it is, one status line, the facts with their units, and "What to do" for its problems.
  // Overview: When it alerts, Link quality, Battery, Readings and reporting, About, Trends, as cards.
  const lqiWord = (v) => (v >= 150 ? t("lqi.strong") : v >= 80 ? t("lqi.good") : v >= 40 ? t("lqi.fair") : t("lqi.weak"));
  const bars = (v) => { const n = v >= 150 ? 4 : v >= 80 ? 3 : v >= 40 ? 2 : 1; return `<span class="lqi-bars" aria-hidden="true">${[5, 8, 11, 14].map((h, i) => `<i class="${i < n ? "on" : ""}" style="height:${h}px"></i>`).join("")}</span>`; };
  const devTone = (d) => {
    const st = statusOf(d), w = warnings(d);
    if (st === "offline" || st === "ghost") return "bad";
    if (st === "removed" || st === "frozen" || st === "offduty") return "muted";
    return w.some((i) => severe(i, d) || i.kind === "battery_low") ? "bad" : w.length ? "warn" : (d.issues || []).length ? "info" : "ok";
  };
  const todoBlock = (d) => {
    const list = [...(d.issues || [])].sort((a, b) => Number(b.severity === "warning") - Number(a.severity === "warning") || Number(severe(b, d)) - Number(severe(a, d)));
    if (!list.length || d.status === "removed") return "";
    const [main, ...rest] = list;
    const tone = main.severity !== "warning" ? "info" : severe(main, d) || main.kind === "battery_low" ? "bad" : "warn";
    // The fix is the filled button; Snooze and Ignore go in a menu beside it. A problem with nothing to
    // do but wait keeps Snooze and Ignore in view, neither filled.
    const dismiss = (h) => /data-act="(snooze|mute)"/.test(h);
    const menu = (items, x) => (items.length ? `<details class="ib-more"><summary class="icon-btn" aria-label="${esc(t("health.more_actions", { name: issueTitle(x) }))}">${ic("dots-vertical")}</summary><div class="ib-menu" role="menu">${items.join("")}</div></details>` : "");
    const split = (x) => { const all = issueActionList(x); return [all.filter((h) => !dismiss(h)), all.filter(dismiss)]; };
    const [fixes, waits] = split(main);
    const acts = fixes.length ? fixes[0].replace('class="btn', 'class="btn filled') + fixes.slice(1).join("") + menu(waits, main) : waits.map((h) => h.replace('class="btn', 'class="btn outlined')).join("");
    const alsoActs = (x) => { const [f, w] = split(x); return f.length ? f.join("") + menu(w, x) : menu(w, x); };
    return `<div class="todo tone-${tone}">
        <span class="disc">${ic(KIND_ICON[main.kind] || "alert", "s20")}</span>
        <div class="todo-text"><h3>${esc(issueTitle(main))}</h3><p>${esc(issueDetail(main))}</p>${lastRepair(d)}${usedBy(d)}</div>
        ${acts ? `<div class="todo-acts">${acts}</div>` : ""}
        ${rest.map((x) => `<div class="todo-also"><span class="also-t">${th("health.also", { what: esc(`${issueTitle(x)} · ${issueDetail(x)}`) })}</span><span class="acts">${alsoActs(x)}</span></div>`).join("")}
      </div>`;
  };
  const pageCard = (id, title, body, aside = "") => (body ? `<section class="card page-sec" id="psec-${id}" aria-labelledby="psec-${id}-h"><div class="sec-h"><h3 id="psec-${id}-h">${title}</h3>${aside ? `<span>${aside}</span>` : ""}</div>${body}</section>` : "");
  const linkCard = (d) => {
    if (d.type === "Coordinator") return "";
    const m = d.metrics || {}, r = d.routing;
    const outages = [...(d.outages || [])].reverse().slice(0, 6);
    const chain = [];
    for (let x = d, n = 0; x && n < 6; n++) { chain.push(x); const p = x.routing?.parent?.ieee; x = p ? state.byIeee.get(p) : null; }
    const route = chain.length > 1 ? `<div class="route">${chain.map((x) => `<span class="hop">${ic(kindIcon(x), "s18")}${esc(nameOf(x) || x.ieee)}</span>`).join(ic("chevron-right", "s18 sep"))}</div>` : "";
    return `${kv([[th("dhealth.now"), d.lqi ?? "—"], [th("dhealth.avg_24h"), m.lqi_24h ?? "—"], [th("dhealth.prev_week"), m.lqi_prev_7d ?? "—"]])}
      ${sparkline(m.lqi_spark, { min: 0, max: 255, hover: { key: "spark-lqi", hourly: true, value: (v) => t("chart.lqi", { value: Math.round(v) }) } })}
      ${route ? `<div class="sub-h">${term("route", th("more.routing"))}</div>${route}` : ""}
      ${r ? kv([[term("hops", th("more.depth")), r.depth], [th("more.scanned"), fmtDate(r.scanned_at)]]) : `<div class="card-content muted">${th("more.not_scanned")}</div>`}
      <div class="sub-h">${th("more.availability")}${d.uptime_30d !== null && d.uptime_30d !== undefined ? ` · ${th("dhealth.uptime", { percent: esc(d.uptime_30d) })}` : ""}</div>
      ${outages.length ? `<div class="rep-list">${outages.map((o) => { const sec = (new Date(o.end || Date.now()) - new Date(o.start)) / 1000; return `<div><span>${esc(fmtDate(o.start))}</span><span class="muted">${o.end ? esc(span(sec)) : th("dhealth.ongoing", { duration: esc(span(sec)) })}</span></div>`; }).join("")}</div>` : `<div class="card-content muted">${th("dhealth.no_outages")}</div>`}`;
  };
  const readingsCard = (d) => {
    const readings = Object.entries(d.readings || {});
    const inner = `${expertOn(d) ? cmdSection(d) + reportingSection(d) : ""}
      ${readings.length ? `<div class="sub-h">${th("dhealth.readings")}</div><div class="rep-list">${readings.map(([k, r]) => `<div><span>${esc(readingName(k))}: ${esc(r.value)}</span><span class="muted">${th("dhealth.changed", { when: esc(relTime(r.changed_at, true)), n: esc(r.reports) })}</span></div>`).join("")}</div>` : ""}
      ${limitsHtml(d, readings.length > 0)}
      ${ignoredKinds(d).length ? `<div class="sub-h">${th("settings.ignored")}</div><div class="rep-list">${ignoredKinds(d).map((k) => `<div><span>${esc(tx(`check.${k}.label`, null, cap(k.replace(/_/g, " "))))}</span><button class="btn" data-act="unmute" data-ieee="${esc(d.ieee)}" data-kind="${esc(k)}">${th("common.stop_ignoring")}</button></div>`).join("")}</div>` : ""}`;
    return inner.replace(/\s/g, "") ? inner : "";
  };
  // The device's own settings: those that changed by themselves with Put back and Keep, then all of them.
  // The buttons are in devsettings.js, loaded when one is pressed.
  const setName = (key) => cap(String(key).replace(/_/g, " "));
  const setValue = (v) => (v === true ? t("settings.on") : v === false ? t("settings.off") : String(v));
  const settingsBody = (d) => {
    const all = Object.entries(d.device_settings || {}), drift = d.settings_drift || [], id = esc(d.ieee);
    if (!all.length || d.status !== "active" || isZha() || viaHa(d) || d.frozen) return "";
    const row = (r) => `<div class="tune-row">${ic("tune", "s18")}<div class="text"><div class="t1">${esc(setName(r.key))}</div>
      <div class="t2">${th("devset.was_now", { was: setValue(r.was), now: setValue(r.now) })} ${esc(t(`devset.why.${r.why}`, { date: fmtDate(r.at) }))}${r.blocked ? ` ${th(`devset.blocked.${r.blocked}`)}` : ""}</div>
      <div class="tune-acts">${r.blocked ? "" : `<button class="btn outlined" data-act="devset-restore" data-ieee="${id}" data-key="${esc(r.key)}">${th("devset.restore")}</button>`}<button class="btn" data-act="devset-keep" data-ieee="${id}" data-key="${esc(r.key)}">${th("devset.keep")}</button></div></div></div>`;
    const back = drift.filter((r) => !r.blocked).length;
    const every = drift.length > 1 ? `<div class="row-actions">${back > 1 ? `<button class="btn outlined" data-act="devset-restore" data-ieee="${id}">${th("devset.restore_all")}</button>` : ""}<button class="btn" data-act="devset-keep" data-ieee="${id}">${th("devset.keep_all")}</button></div>` : "";
    const others = state.data.devices.some((x) => x.ieee !== d.ieee && x.status === "active" && d.model && x.model === d.model && x.vendor === d.vendor && !viaHa(x));
    const list = kv(all.sort((a, b) => a[0].localeCompare(b[0])).map(([k, v]) => [esc(setName(k)), setValue(v)]));
    const off = d.availability === "offline" ? "disabled" : "";
    return `${drift.length ? `<p class="tnote">${th("devset.drift_intro")}</p>${drift.map(row).join("")}${every}` : ""}
      ${drift.length ? `<details class="sec-more"><summary>${th("devset.all", { n: all.length })}</summary>${list}</details>` : list}
      <div class="row-actions"><button class="btn" data-act="devset-check" data-ieee="${id}" ${off}>${ic("refresh", "s18")}${th("devset.check")}</button>${others && expertOn(d) ? `<button class="btn" data-act="devset-copy" data-ieee="${id}">${ic("content-copy", "s18")}${th("devset.copy")}</button>` : ""}</div>`;
  };
  // Simple mode shows them only when there is something to decide.
  const showSettings = (d) => expertOn(d) || !!d.settings_drift?.length;
  const aboutCard = (d) => {
    const u = d.update || {}, o = state.data.options || {};
    const fw = (() => { const fn = notesFor(d); return fn.runs.map((n) => `<div class="alert" style="--a:var(--warning)">${ic("note-text-outline")}<div class="body">${th("fwnote.device_runs", { version: esc(n.version), text: esc(n.text) })}</div></div>`).join(""); })();
    const ota = u.state === "available" && d.status !== "removed" ? `<div class="alert" style="--a:var(--info)">${ic("chip")}<div class="body"><b>${th("issue.update.title")}</b> · ${esc(u.installed_version)} → ${esc(u.latest_version)}${fwSaid(fwOffered(d))}</div>${otaButton(d)}</div>`
      : u.state === "updating" ? `<div class="alert" style="--a:var(--info)">${ic("chip")}<div class="body"><b>${th("more.updating")}${u.progress != null ? ` · ${Math.round(u.progress)} %` : ""}</b>${zwWaits(d) ? ` · ${th("zwave.fw_waits")}` : ""}</div>${otaRunning(d)}</div>` : otaWaiting(d);
    return `${fw || ota ? `<div class="alerts">${ota}${fw}</div>` : ""}
      ${kv([[th("devices.col.model"), deviceLine(d) || t("common.unknown")], [th("more.description"), d.description], [term(d.instance === "matter" || dbmNet(d) ? "" : termOfType(d.type), th("more.type")), d.instance === "matter" ? t(d.type === "Router" ? "page.matter_router" : "page.matter_device") : dbmNet(d) ? null : typeLabel(d.type)], [th("more.power_source"), d.power_source],
        [term("firmware", th("more.firmware")), [d.software_build_id, d.date_code].filter(Boolean).join(" · ")], [th("more.first_seen"), fmtDate(d.first_seen) || t("common.unknown")], [d.instance === "matter" ? th("page.matter_key") : d.instance === "wifi" ? th("page.wifi_key") : d.instance === "zwave" ? th("page.zwave_key") : isPicked(d) ? th("picks.key") : isHub(d) ? th("page.hub_key") : term("ieee", th("more.ieee")), d.ieee, true], [th("hub.address"), d.hub?.address, true],
        [th(d.instance === "matter" || dbmNet(d) ? "page.matter_model_id" : "more.model_id"), d.model_id, true], [th("more.radio_maker"), d.oui_vendor], [th("more.ha_name"), d.ha_name],
        [term("interview", th("more.interview")), d.interview_state && d.instance !== "matter" && !dbmNet(d) ? tx(`more.interview.${d.interview_state.toLowerCase()}`, null, cap(d.interview_state.toLowerCase().replace(/_/g, " "))) : null]])}
      ${d.status !== "removed" ? `<div class="set-row"><div class="text"><div class="t1">${th("more.critical")}</div><div class="t2">${th("more.critical_desc", { minutes: esc(o.critical_offline_minutes ?? 5), normal: esc(o.offline_alert_minutes ?? 60) })}</div></div>
        <label class="switch"><input type="checkbox" id="critSw" data-ieee="${esc(d.ieee)}" ${d.critical ? "checked" : ""} aria-label="${esc(t("more.critical"))}"><span class="track"></span><span class="thumb"></span></label></div>` : ""}
      ${d.status !== "removed" && otaDirect(d) && typeof u.installed_version === "number" && u.installed_version > 0 && u.state !== "updating" && expertOn(d) ? fwActions(d) : ""}
      ${d.cold && !d.cold.kind && !d.cold.suggest ? coldRow(d) : ""}
      ${appBody(d) ? "" : appRows(d)}
      ${standInRow(d)}
      ${storeRow(d)}
      ${pingResult(d)}${rebuildResult(d)}
      ${expertOn(d) && d.type !== "Coordinator" && d.status !== "removed" && d.instance !== "matter" && !dbmNet(d) ? `<details class="sec-more"><summary>${th("page.traffic")}</summary>${tabTraffic(d, !d.binding)}</details>` : ""}
      ${d.features?.length ? `<details class="sec-more"><summary>${th("more.capabilities")}</summary><div class="caps">${d.features.map((f) => `<span>${esc(f)}</span>`).join("")}</div></details>` : ""}
      ${infoActions(d).replace(/btn filled/g, "btn outlined")}`;
  };
  // A Wi-Fi device's page: signal, address, restarts and firmware in place of link quality.
  const connectionCard = (d) => {
    const r = rssiOf(d), s = d.rssi_summary || {}, extras = WIFI_EXTRAS.includes(d.integration);
    const trend = r == null || s.avg_week == null || s.today == null ? ""
      : Math.abs(s.today - s.avg_week) < 3 ? t("page.connection.steady")
      : t(s.today < s.avg_week ? "page.connection.down" : "page.connection.up", { n: Math.round(Math.abs(s.avg_week - s.today)) });
    const last = (d.reboots || []).slice(-1)[0] || d.booted || null;
    const rows = [
      [term("rssi", th("wifi.col.signal"), ...termDbm(r)), r == null ? `<span class="muted">${noSignalHint(d)}</span>` : `${dbmBars(r)} <span class="tnum">${Math.round(r)} dBm</span>${trend ? `, ${esc(trend)}` : ""}`],
      d.ip ? [th("wifi.col.ip"), `<a href="http://${esc(d.ip)}/" target="_blank" rel="noopener">${esc(d.ip)}</a> <span class="muted small">${th("page.connection.opens")}</span>`] : null,
      d.mac ? [th("page.connection.mac"), `<span translate="no" class="mono">${esc(d.mac)}</span>`] : null,
      d.band ? [th("page.connection.band"), esc(d.band === "wired" ? t("page.connection.wired") : d.band)] : null,
      d.link_rate ? [th("page.connection.link_rate"), `<span class="tnum">${esc(Math.round(d.link_rate))} Mbit/s</span>`] : null,
      d.band && d.band !== "wired" && !d.presence ? [th("page.connection.reconnects_week"), esc(d.reconnects_week ?? 0)] : null,
      extras ? [th("page.connection.last_reboot"), last ? esc(relTime(last)) : `<span class="muted">${th(d.integration === "esphome" ? "page.connection.uptime_esphome" : d.integration === "wled" ? "page.connection.uptime_wled" : "page.connection.uptime_shelly")}</span>`] : null,
      extras ? [th("page.connection.reboots_week"), esc(d.reboots_week ?? 0)] : null,
      d.free_memory != null ? [th("page.connection.free_memory"), `<span class="tnum">${esc(fmtSize(d.free_memory))}</span>${d.memory_falling ? ` <span class="pill warn" title="${esc(t("page.connection.memory_falling_title"))}">${th("page.connection.memory_falling")}</span>` : ""}`] : null,
      d.loop_ms != null ? [th("page.connection.loop_time"), `<span class="tnum">${esc(Math.round(d.loop_ms))} ms</span>`] : null,
      d.reset_reason ? [th("page.connection.reset_reason"), `<span title="${esc(d.reset_reason)}">${d.reset_reason_kind ? th(`restart.reason.${d.reset_reason_kind}`) : esc(d.reset_reason)}</span>`] : null,
      d.software_build_id || d.update_available ? [term("firmware", th("page.connection.firmware")), `${esc(d.software_build_id || "")}${d.update_available ? `${d.software_build_id ? " · " : ""}<span style="color:var(--primary-text)">${th("page.connection.update")}</span>` : ""}`] : null,
    ].filter(Boolean);
    // Why it restarted, counted from the reason the device gave after each restart Shepherd saw.
    const counts = Object.entries(d.restart_reasons || {}).map(([k, n]) => t("page.connection.reason_count", { reason: t(`restart.reason.${k}`).toLowerCase(), n })).join(", ");
    const hint = d.restart_hint ? `<div class="alerts"><div class="alert" style="--a:var(--warning)">${ic("alert")}<div class="body">${th(`restart.hint.${d.restart_hint.kind}`, { n: esc(d.restart_hint.n) })}</div></div></div>` : "";
    return `<div class="kv">${rows.map(([k, v]) => `<div><span>${k}</span><b>${v}</b></div>`).join("")}</div>${counts ? `<p class="muted small" style="margin:12px 0 0">${th("page.connection.reasons_30d", { list: esc(counts) })}</p>` : ""}${hint}`;
  };
  // ------------------------------------------------------------ headline strip
  // Up to three tiles under the header: battery (90 days), signal (7 days) and reports a day (7 days).
  // The series are already in the page's data; the verdicts in d.strip come from device_strip.py.
  // The sentence carries the meaning, the drawing is decoration (aria-hidden).
  const STRIP = { W: 200, H: 44, PAD: 4 };
  const stripDay = (iso) => { const [y, m, dd] = String(iso || "").split("-").map(Number); const at = new Date(y, m - 1, dd); return isNaN(at) ? "" : intl((l) => at.toLocaleDateString(l, { weekday: "long" })); };
  // points [[x, y], ...]; limit draws a dashed line at that value.
  const stripLine = (points, { x0, x1, lo, hi, limit = null }) => {
    const { W, H, PAD } = STRIP;
    const sx = (x) => (x1 === x0 ? W / 2 : Math.max(0, Math.min(W, ((x - x0) / (x1 - x0)) * W)));
    const sy = (y) => (hi === lo ? H / 2 : H - PAD - ((Math.max(lo, Math.min(hi, y)) - lo) / (hi - lo)) * (H - PAD * 2));
    const line = points.map((p) => `${sx(p[0]).toFixed(1)},${sy(p[1]).toFixed(1)}`).join(" ");
    return `<svg class="hs-chart" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" aria-hidden="true" focusable="false">
      ${limit === null ? "" : `<line class="hs-lim" x1="0" x2="${W}" y1="${sy(limit).toFixed(1)}" y2="${sy(limit).toFixed(1)}" vector-effect="non-scaling-stroke"/>`}
      ${points.length > 1 ? `<polyline class="hs-line" points="${line}" vector-effect="non-scaling-stroke"/>` : points.length ? `<circle class="hs-dot" cx="${sx(points[0][0]).toFixed(1)}" cy="${sy(points[0][1]).toFixed(1)}" r="2.5"/>` : ""}</svg>`;
  };
  // Seven bars, today last and paler (the day isn't over); the dashed line is the usual count.
  const stripBars = (counts, usual) => {
    const { W, H } = STRIP, top = Math.max(1, usual || 0, ...counts), step = W / counts.length, bw = step * 0.64;
    const h = (n) => (n > 0 ? Math.max(2, (n / top) * (H - 4)) : 0);
    return `<svg class="hs-chart" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" aria-hidden="true" focusable="false">
      ${counts.map((n, i) => `<rect class="hs-bar${i === counts.length - 1 ? " now" : ""}" x="${(i * step + (step - bw) / 2).toFixed(1)}" y="${(H - h(n)).toFixed(1)}" width="${bw.toFixed(1)}" height="${h(n).toFixed(1)}" rx="1.5"/>`).join("")}
      ${usual ? `<line class="hs-lim" x1="0" x2="${W}" y1="${(H - h(usual)).toFixed(1)}" y2="${(H - h(usual)).toFixed(1)}" vector-effect="non-scaling-stroke"/>` : ""}</svg>`;
  };
  // A tile's tone: only what the app already flags for this device.
  const stripTone = (d, bad, warn = []) => { const kinds = (d.issues || []).filter((i) => i.severity === "warning").map((i) => i.kind); return kinds.some((k) => bad.includes(k)) ? "bad" : kinds.some((k) => warn.includes(k)) ? "warn" : ""; };
  const stripBattery = (d) => {
    const rec = d.battery_record;
    if (!(isBattery(d) || rec)) return null;
    const m = d.metrics || {}, now = Date.now() / 1000, x0 = now - 90 * 86400;
    const points = (m.battery_spark || []).filter((p) => p[0] >= x0 - 86400);
    if (typeof d.battery !== "number" && !points.length) return null;
    const est = m.battery_estimate_days, n = est == null ? null : Math.round(est);
    const say = rec?.unreliable ? t("battery.unreliable_short")
      : n === null ? t(m.battery_trust ? "battery.no_estimate_yet" : "battery.no_estimate")
      : n <= 0 ? t(rec?.rechargeable ? "strip.battery.charge_now" : "battery.due_now")
      : t(rec?.rechargeable ? "strip.battery.charge_in" : "strip.battery.left", { span: batSpan(n) });
    return { key: "battery", sec: "battery", tab: "battery", label: t("strip.battery.label"), value: typeof d.battery === "number" ? `${Math.round(d.battery)} %` : "—", say,
      tone: stripTone(d, ["battery_low"], ["battery_soon", "battery_drain"]), chart: stripLine(points, { x0, x1: now, lo: 0, hi: 100 }) };
  };
  const stripSignal = (d) => {
    const s = d.strip?.signal;
    if (!s) return null;
    const dbm = s.unit === "dbm", points = (dbm ? s.spark : d.metrics?.lqi_spark) || [], now = Date.now() / 1000;
    const cur = (dbm ? rssiOf(d) : lqiOf(d)) ?? points[points.length - 1]?.[1] ?? null;
    if (cur === null) return null;
    const ys = [...points.map((p) => p[1]), ...(s.limit == null ? [] : [s.limit])];
    const lo = dbm ? Math.min(-95, ...ys) : 0, hi = dbm ? Math.max(-40, ...ys) : Math.max(120, ...ys);
    const today = s.day === todayIso();
    const say = s.say === "fell" ? t(today ? "strip.signal.fell_today" : "strip.signal.fell", { day: stripDay(s.day) })
      : s.say === "weak" ? t(s.days >= 7 ? "strip.signal.weak_week" : "strip.signal.weak", { n: s.days }) : t(`strip.signal.${s.say}`);
    return { key: "signal", sec: dbmNet(d) ? "connection" : "signal", tab: dbm ? "info" : "trends", label: t("strip.signal.label"), value: `${Math.round(cur)}`, unit: dbm ? "dBm" : t("strip.signal.lqi"), say,
      tone: stripTone(d, ["weak_signal"]), chart: stripLine(points, { x0: now - 7 * 86400, x1: now, lo, hi, limit: s.limit ?? null }) };
  };
  const stripReports = (d) => {
    const r = d.strip?.reports;
    if (!r || !(r.days || []).length) return null;
    const counts = r.days.map((x) => x[1]);
    const say = r.say === "quiet" ? t(r.day === todayIso() ? "strip.reports.quiet_today" : "strip.reports.quiet", { day: stripDay(r.day) }) : t(`strip.reports.${r.say}`);
    return { key: "reports", sec: "", tab: "reports", label: t("strip.reports.label"), value: `${counts[counts.length - 1]}`, unit: r.usual ? t("strip.reports.today_usual", { n: r.usual }) : t("strip.reports.today"), say,
      tone: stripTone(d, ["offline", "silent", "late"], ["chatty"]), chart: stripBars(counts, r.usual) };
  };
  const stripHtml = (d) => {
    if (d.status === "removed" || d.type === "Coordinator") return "";
    const tiles = [stripBattery(d), stripSignal(d), stripReports(d)].filter(Boolean);
    if (!tiles.length) return "";
    return `<div class="strip" role="group" aria-label="${esc(t("strip.title"))}">${tiles.map((x) => `<button type="button" class="hs${x.tone ? ` hs-${x.tone}` : ""}" id="strip-${x.key}" data-act="strip-jump" data-sec="${x.sec}" data-tab="${x.tab}">
      <span class="hs-l">${esc(x.label)}</span><span class="hs-v"><b class="tnum">${esc(x.value)}</b>${x.unit ? `<small>${esc(x.unit)}</small>` : ""}</span>${x.chart}<span class="hs-s">${esc(x.say)}</span></button>`).join("")}</div>`;
  };
  const pageHtml = (d) => {
    const isBat = isBattery(d) || !!d.battery_record;
    const fns = { history: tabHistory, reports: tabReports, messages: tabMessages, community: tabCommunity, asset: tabAsset };
    const tabs = deviceTabs(d, "page");
    // A link or button that asks for Health, Trends, Info or Battery lands on Overview, at that card.
    if (OVERVIEW_TABS.includes(state.moreTab)) { state.pageJump = state.moreTab; state.moreTab = "overview"; }
    if (!tabs.find((x) => x[0] === state.moreTab)) state.moreTab = "overview";
    const name = nameOf(d), st = statusOf(d), lqi = lqiOf(d), tone = devTone(d), m = d.metrics || {};
    const w = warnings(d);
    const stTxt = st !== "active" ? STATUS[st].label : w[0] ? issueLabel(w[0]) : (d.issues || [])[0] ? issueLabel(d.issues[0]) : STATUS.active.label;
    const est = m.battery_estimate_days;
    const batTone = typeof d.battery === "number" ? (d.battery <= batLow(d) ? "bad" : d.battery <= batLow(d) + 20 ? "warn" : "") : "";
    const facts = [
      [th("devices.col.status"), `<span class="sdot"></span><span class="fact-st">${esc(stTxt)}</span>`, `tone-${tone}`],
      [seenLabel(d, "page.last_message"), esc(seenAgo(d))],
      ...(typeof d.battery === "number" ? [[th("devices.col.battery"), `<span class="tnum">${Math.round(d.battery)} %</span>${d.battery_record?.unreliable ? `<small>${th("battery.unreliable_short")}</small>` : est != null ? `<small>${esc(est <= 0 ? t("battery.due_now") : t("battery.days_left", { n: Math.round(est) }))}</small>` : ""}`, batTone ? `tone-${batTone} colored` : ""]] : []),
      ...(lqi !== null && lqi !== undefined && d.type !== "Coordinator" ? [[term("lqi", th("page.link_quality"), ...termLqi(d, lqi)), `${bars(lqi)}<span class="tnum">${Math.round(lqi)}</span><small>${esc(t("page.of_255", { word: lqiWord(lqi) }))}</small>`]] : []),
      ...(dbmNet(d) && rssiOf(d) != null ? [[term("rssi", th("wifi.col.signal"), ...termDbm(rssiOf(d), dbmCut(d))), `${dbmBars(rssiOf(d), dbmCut(d))}<span class="tnum">${Math.round(rssiOf(d))}</span><small>dBm</small>`]] : []),
    ];
    const body = state.moreTab === "overview"
      ? `<div class="page-grid">
          ${d.photo ? pageCard("photo", th("photo.title"), photoBody(d)) : ""}
          ${d.type !== "Coordinator" && d.status !== "removed" ? pageCard("health", th("page.when_alerts"), offlineTiming(d, false) + reportEvery(d) + openTime(d) + motionCheck(d)) : ""}
          ${isWifi(d) ? pageCard("connection", th("page.connection.title"), connectionCard(d)) : isZwave(d) ? pageCard("connection", th("page.zwave.title"), zwaveCard(d)) : isBt(d) ? pageCard("connection", th("bt.heard_title"), heardByCard(d), esc(t("bt.heard_sub"))) : isPicked(d) ? pageCard("connection", th("picks.card"), pickedCard(d)) : isHub(d) ? pageCard("connection", esc(HUBS[d.protocol]), hubCard(d)) : d.instance === "matter" && lqiOf(d) == null ? "" : pageCard("signal", th("page.link_quality"), linkCard(d), esc(t("page.higher_better")))}
          ${isBat ? pageCard("battery", th("more.tab.battery"), tabBattery(d, true)) : ""}
          ${pageCard("reporting", th("page.readings"), readingsCard(d))}
          ${d.cold && (d.cold.kind || d.cold.suggest) && d.status !== "removed" ? pageCard("cold", th("cold.title"), coldBody(d)) : ""}
          ${pageCard("appliance", th("appliance.title"), appBody(d))}
          ${d.stand_ins?.length ? pageCard("standin", th("standin.title"), standInCard(d)) : ""}
          ${d.binding && canBindNet(d) && expertOn(d) ? pageCard("bindings", term("binding", th("bindings.title")), bindingsBody(d)) : ""}
          ${d.repairs?.length || (d.status !== "removed" && warnings(d).length) ? pageCard("repairs", th("repair.title"), repairSection(d)) : ""}
          ${showSettings(d) ? pageCard("settings", th("devset.title"), settingsBody(d)) : ""}
          ${pageCard("info", th("page.about"), aboutCard(d))}
          ${pageCard("trends", th("more.tab.trends"), tabTrends(d))}
        </div>${expertNote(d)}`
      : `<div class="card page-sec">${fns[state.moreTab](d)}</div>`;
    const removed = st === "removed" ? `<div class="alert" style="--a:var(--text-2)">${ic("information-outline")}<div class="body"><b>${th("more.removed")}</b> ${d.removed_at ? th("more.removed_on", { date: esc(fmtDate(d.removed_at)) }) : th("more.removed_no_date")}.${blockedNote(d)}</div>${forgetAct()}</div>` : "";
    return `
      <div class="crumb"><button class="btn" data-act="close">${ic("arrow-left", "s18")}${th("tabs.devices")}</button></div>
      <div class="card dev-card">
        <div class="dev-head tone-${tone}"><span class="disc">${ic(kindIcon(d))}</span>
          <div class="titles"><h2 id="moreTitle" class="${name ? "" : "unknown"}">${esc(name || t("devices.unnamed"))}${d.critical && d.status !== "removed" ? ` ${critTag()}` : ""}${d.stored && d.status !== "removed" ? ` ${storeTag()}` : ""}</h2>
            <div class="meta"><span>${esc([d.area, t("net.network", { name: netLabel(d.instance) }), deviceLine(d)].filter(Boolean).join(" · "))}</span></div><div class="meta"${d.instance === "matter" || dbmNet(d) ? " hidden" : ""}><span translate="no" class="mono">${esc(d.ieee)}</span><button class="icon-btn sm" data-act="copy" data-ieee="${esc(d.ieee)}" aria-label="${esc(t("more.copy_ieee"))}" title="${esc(t("more.copy", { ieee: d.ieee }))}">${ic("content-copy", "s18")}</button></div></div></div>
        <dl class="facts">${facts.map(([k, v, cls = ""]) => `<div class="${cls}"><dt>${k}</dt><dd>${v}</dd></div>`).join("")}</dl>
        ${removed || dutyNote(d) || removalNote(d) || pickedNote(d) || migrationNote(d) ? `<div class="alerts">${removed}${dutyNote(d)}${removalNote(d)}${pickedNote(d)}${migrationNote(d)}</div>` : ""}
        ${putBackNote(d) || walkNote(d) ? `<div class="alerts">${putBackNote(d)}${walkNote(d)}</div>` : ""}
        ${todoBlock(d)}
        ${stripHtml(d)}
        ${tabStrip(tabs)}
      </div>
      <div class="more-body" id="moreBody" role="tabpanel" aria-labelledby="mtab-${state.moreTab}">${body}</div>`;
  };
  // The device page takes the place of the current tab's content; closing it shows that content again.
  const renderPage = (d, fresh) => {
    const page = $("#devicePage"), view = $("#view");
    if (!d) { if (!page.hidden) { page.hidden = true; page.innerHTML = ""; view.hidden = false; $("#page").classList.remove("wide"); syncTabs(); } return; }
    if (!fresh && state.editing && page.contains(document.activeElement)) return;
    const y = window.scrollY, wasOpen = !page.hidden;
    // A redraw (a chart arriving, the minute refresh) must not drop keyboard focus out of the page.
    const fk = page.contains(document.activeElement) ? focusKey(document.activeElement) : null;
    page.innerHTML = pageHtml(d);
    page.hidden = false; view.hidden = true;
    if (fk) page.querySelector(fk)?.focus({ preventScroll: true });
    syncTabs();
    $("#page").classList.add("wide");
    state.editing = false;
    fitTabs();
    if (state.pageJump) { const sec = document.getElementById(`psec-${state.pageJump}`); state.pageJump = null; if (sec) { state.pageTop = false; sec.scrollIntoView({ block: "start" }); fadeEdges(); return; } }
    window.scrollTo(0, wasOpen && !state.pageTop ? y : 0);
    state.pageTop = false;
    fadeEdges();
  };
  const renderMore = (fresh = false, fromList = false) => {
    const dlg = $("#more");
    const d = state.byIeee.get(state.open);
    if (usePage()) { if (dlg.open) { state.keepOpen = true; dlg.close(); state.keepOpen = false; } renderPage(d, fresh); return; }
    renderPage(null, true);
    if (usePane()) {
      if (dlg.open) { state.keepOpen = true; dlg.close(); state.keepOpen = false; }
      const pane = $("#pane");
      if (!pane) return;
      if (!d) { pane.innerHTML = `<div class="pane-empty">${ic("zigbee")}<b>${th("more.select")}</b>${th("more.select_text")}<div class="muted" style="margin-top:12px;font-size:13px">${th("more.select_keys")}</div></div>`; return; }
      if (!fresh && state.editing && pane.contains(document.activeElement)) return;
      const keep = !fromList && pane.querySelector(".more-body") ? pane.querySelector(".more-body").scrollTop : state.paneScroll || 0;
      pane.innerHTML = moreHtml(d);
      pane.querySelector(".more-body").scrollTop = fresh && !fromList ? 0 : keep;
      state.editing = false;
      fitTabs();
      fadeEdges();
      return;
    }
    if (!d) { if (dlg.open) dlg.close(); return; }
    if (!fresh && state.editing && dlg.contains(document.activeElement)) return;
    const body = dlg.querySelector(".more-body");
    const keep = !fresh && body ? body.scrollTop : 0;
    dlg.innerHTML = moreHtml(d);
    dlg.querySelector(".more-body").scrollTop = keep;
    state.editing = false;
    if (!dlg.open) dlg.showModal();
    fitTabs();
    fadeEdges();
  };
  // The hash holds the open device (#0x…) or, with none open, the tab (#devices, #network/broker). Health is the bare URL.
  const VIEWS = ["health", "devices", "network", "upkeep", "updates", "activity", "settings", "wall"];
  const SUBS = { network: ["map", "plan", "coordinator", "broker", "radio", "groups", "bindings", "thread"], upkeep: ["batteries", "updates", "maintenance", "models", "costs", "community", "review"] };
  // Sections that only exist with Zigbee2MQTT: its coordinator info, the MQTT broker and Zigbee2MQTT groups.
  const Z2M_ONLY_SUBS = new Set(["coordinator", "broker", "groups", "bindings", "updates"]);
  const isZha = () => state.data?.stack === "zha";
  // ZHA is one of the networks read, and whether Shepherd may ask it for something (zha_control.py, zha_devices.py).
  const hasZha = () => (state.data?.instances || []).includes("zha");
  // The networks Shepherd can open pairing on: Zigbee2MQTT's and ZHA's (which first asks to allow changes).
  const pairNets = () => (state.data?.instances || []).filter((net) => net === "zha" || !(state.data.ha_instances || ["zha", "matter"]).includes(net));
  // A ZHA device Shepherd only reads: its updates are listed, not installed.
  const zhaListed = (d) => d?.instance === "zha" && !d.zha_tools;
  // Check for an update, and go back a version: on the Info tab and in the About card.
  const fwActions = (d) => `<div class="row-actions"><button class="btn" data-act="ota-check">${ic("refresh", "s18")}${th("more.ota_check")}</button>${otaDirect(d) && expertOn(d) && ["idle", "available"].includes(d.update?.state) ? `<button class="btn" data-act="ota-older" data-ieee="${esc(d.ieee)}">${ic("history", "s18")}${th("ota.older")}</button>` : ""}</div>`;
  // An update that waits for the device, or runs: what can be done about it.
  const otaRunning = (d) => (!otaDirect(d) ? "" : d.update?.state === "updating" ? otaBtn(d, "ota-stop", "ota.stop") : "");
  const otaWaiting = (d) => (d.update?.state === "scheduled" ? `<div class="alert" style="--a:var(--info)">${ic("chip")}<div class="body"><b>${th("ota.waits")}</b><br>${th("ota.waits_hint")}</div>${otaDirect(d) ? otaBtn(d, "ota-unschedule", "common.cancel") : ""}</div>` : "");
  const otaButton = (d) => (zhaListed(d) ? `<button class="btn" data-act="zha-allow">${th("zha.allow_open")}</button>` : `<button class="btn" data-act="ota-update">${th("common.update")}</button>${otaLater(d)}`);
  // The warning before anything is sent to a ZHA device that is a lock, an alarm or marked critical, or "".
  const zhaGuard = (d) => {
    const kind = d?.zha_tools && (d.guarded || (d.critical ? "critical" : ""));
    return ["lock", "alarm", "critical"].includes(kind) ? `<div class="alert" style="--a:var(--error)">${ic("alert")}<div class="body">${th(`zha.guard.${kind}`)}</div></div>` : "";
  };
  const zhaAllowed = () => hasZha() && state.data.options?.zha_actions === true;
  // The same for Z-Wave: pinging a node, rebuilding one node's routes and its firmware (zwave_control.py).
  const zwaveAllowed = () => (state.data?.instances || []).includes("zwave") && state.data.options?.zwave_actions === true;
  // Is there a network whose routing scan can be started from here? With ZHA only, not until it is allowed.
  const scanNetZha = () => state.view === "network" && pickedNet() === "zha";
  // What needs the setting, with the button to it, while it is off.
  const zhaAllowRow = (key) => `<div class="zha-note"><span class="muted">${th(key)}</span><button class="btn" data-act="zha-allow">${th("zha.allow_open")}</button></div>`;
  // Bindings: Zigbee2MQTT's devices and ZHA's.
  const canBindNet = (d) => !viaHa(d) || d?.instance === "zha";
  const canScan = () => (scanNetZha() || isZha() ? zhaAllowed() : true);
  // The coordinator section, the groups, the bindings and the updates also show what ZHA has, and the updates what
  // Shepherd may install on Z-Wave nodes.
  const ZHA_SUBS = new Set(["coordinator", "groups", "bindings", "updates"]);
  const subGone = (k) => isZha() && Z2M_ONLY_SUBS.has(k) && !(ZHA_SUBS.has(k) && hasZha()) && !(k === "updates" && zwaveAllowed());
  // A device read from Home Assistant (ZHA or Matter) rather than Zigbee2MQTT: none of Zigbee2MQTT's tools.
  const viaHa = (d) => (state.data?.ha_instances || ["zha", "matter"]).includes(d?.instance);
  // Simple mode leaves out the expert sub-tabs, except the one that is open (a link or button asked for it).
  const subsOf = (view) => (view === "network" && netIsWifi() ? ["signal", "plan"] : SUBS[view].filter((k) => !subGone(k) && (k !== "thread" || netIsMatter()) && !(simpleHides(view, k) && !(state.view === view && state.sub[view] === k))));
  // Old hashes and links: the Map tab is now Network > Map.
  const ALIASES = { map: "network/map" };
  const parseView = (h) => {
    const [v, sub] = (ALIASES[h] || h || "").split("/");
    return VIEWS.includes(v) ? { view: v, sub: SUBS[v]?.includes(sub) ? sub : null } : null;
  };
  const viewHash = () => (SUBS[state.view] ? `${state.view}/${state.sub[state.view]}` : state.view);
  // Opening a device or changing tab adds a history entry, so the browser's Back button (and Android's
  // back gesture in the Home Assistant app) closes the device or returns to the last tab instead of
  // leaving Shepherd. histNav is set while a Back/Forward step is applied, so it adds no entry itself.
  let histNav = false;
  // The Devices filters ride in the address, so a filtered list can be bookmarked, shared or reloaded.
  // Changing a filter rewrites the current history entry: Back still means "the last tab", not "the last filter".
  const PROTOCOLS = ["zigbee", ...OTHER_NETS.filter((n) => n !== "zha")];
  const filterQuery = () => {
    if (state.view !== "devices") return "";
    const p = new URLSearchParams();
    if (state.chip !== "all") p.set("show", state.chip);
    if (state.proto !== "all") p.set("net", state.proto);
    if (state.query.trim()) p.set("q", state.query.trim());
    const qs = p.toString();
    return qs ? `?${qs}` : "";
  };
  // reset: a filter the address does not name goes back to "all" (Back and Forward). Without it, it keeps
  // the value this browser remembered (a plain #devices link).
  const readFilters = (reset = false) => {
    const p = hashParams();
    if (p.has("show") || reset) setChip(p.get("show") || "all");
    if (p.has("net") || reset) setProto(PROTOCOLS.find((x) => x === p.get("net")) || "all");
    if (p.has("q") || reset) state.query = (p.get("q") || "").slice(0, 200);
  };
  const syncHash = (push = false) => {
    const raw = state.open || (state.view !== "health" ? viewHash() : "");
    const h = state.open ? encodeURIComponent(state.open) : raw + filterQuery() + wallQuery();
    const url = h ? `#${h}` : location.pathname + location.search;
    if (push && !histNav && hashValue() !== raw) history.pushState({ z2mt: 1 }, "", url); else history.replaceState(history.state, "", url);
  };
  // A note typed but not saved is saved when the device, tab or view changes, or the dialog closes.
  const flushNote = (el) => {
    const n = el || document.getElementById("note"), ieee = state.open, d = state.byIeee.get(ieee);
    if (!n || !d || n.value === (d.note || "")) return;
    const note = n.value, before = d.note;
    d.note = note; HAY.delete(d);
    api("api/note", { ieee, note }).then(() => snack(t("asset.note_saved"))).catch((err) => { d.note = before; snack(err.message, ERR_MS); });
  };
  const markSelected = () => document.querySelectorAll(".dt tbody tr[data-open]").forEach((r) => r.setAttribute("aria-selected", String(r.dataset.open === state.open)));
  const openDevice = (ieee, tab) => {
    // A link to a part Simple mode leaves out shows the expert parts of that device.
    if (EXPERT_TABS.has(tab)) UI.expert = ieee;
    if (state.open !== ieee) {
      // A link to one tab wins; otherwise the tab the user last opened (Overview or Info when this device has no such tab).
      flushNote(); state.moreTab = tab || prefTab(); state.paneScroll = 0; if (UI.expert !== ieee) UI.expert = null;
      // Full page: remember where the list was scrolled to, and start the new device at the top.
      if (usePage()) { if (!state.open) state.pageBack = window.scrollY; state.pageTop = true; }
    }
    // Only the step from the list into a device adds a history entry; moving between devices replaces it.
    const fresh = !state.open, here = hashValue();
    // The side pane lives on the Devices tab. Moving there is its own history step, so closing the
    // pane stays on Devices and a second Back returns to where the device was opened from.
    const hop = usePane() && state.view !== "devices";
    if (hop) { state.view = "devices"; state.settingsShown = false; if (fresh && here !== ieee) syncHash(true); }
    state.open = ieee;
    syncHash(fresh);
    // openPushed: this device sits on an entry Shepherd added, so closing it can step back over that entry.
    // A device reached with Back/Forward says so in its history state; one opened from a link does not.
    if (fresh) state.openPushed = histNav ? !!history.state?.z2mt : here !== ieee;
    if (hop) { render(); window.scrollTo(0, 0); }
    renderMore(true);
    markSelected();
    if (usePane()) document.querySelector(`.dt tr[data-open="${CSS.escape(ieee)}"]`)?.scrollIntoView({ block: "nearest" });
    // The full page replaces the list, so keyboard focus moves to its back button; closing puts it back on the row.
    if (usePage() && fresh) { state.focusBack = ieee; $("#devicePage .crumb [data-act=close]")?.focus({ preventScroll: true }); }
  };
  // After saving a device's reporting profile or limit: a field in the sheet still has focus and set
  // state.editing, so a plain re-render would be skipped. Force it, and keep the scroll position, since
  // renderMore(true) goes back to the top and the Rhythm block sits down the Health tab.
  const redrawSheet = async () => {
    state.rhythmOwn = null; state.profCustom = null; state.editing = false;
    const body = () => (usePane() ? $("#pane") : $("#more"))?.querySelector(".more-body");
    const top = body()?.scrollTop || 0;
    await load(); renderMore(true);
    const after = body(); if (after) after.scrollTop = top;
  };
  // Drop the device's history entry when the user closes it themselves (back = true), so Back doesn't
  // reopen it. A close that is followed by a move to another view just rewrites the entry.
  const leaveDevice = (back) => {
    const pushed = state.openPushed; state.openPushed = false;
    flushNote(); state.open = null; state.rhythmOwn = null;
    if (back && pushed && !histNav) history.back(); else syncHash();
    // (history.back() lands on the entry before the device, and popstate then finds nothing left to do.)
  };
  const closeDevice = (back = false) => {
    leaveDevice(back);
    const dlg = $("#more"); if (dlg.open) dlg.close();
    if (usePane()) { renderMore(true); markSelected(); }
    if (usePage()) {
      renderPage(null, true); window.scrollTo(0, state.pageBack || 0); state.pageBack = 0;
      const row = state.focusBack && document.querySelector(`[data-open="${CSS.escape(state.focusBack)}"]`);
      state.focusBack = null; row?.focus({ preventScroll: true });
    }
  };
  const moveSelection = (delta) => {
    const rows = [...document.querySelectorAll(".dt tbody tr[data-open]")];
    if (!rows.length) return;
    let i = rows.findIndex((r) => r.dataset.open === state.open);
    i = i < 0 ? 0 : Math.max(0, Math.min(rows.length - 1, i + delta));
    openDevice(rows[i].dataset.open);
  };
  $("#more").addEventListener("close", () => { if (state.open && !state.keepOpen) leaveDevice(true); });
  $("#more").addEventListener("click", (e) => { if (e.target === e.currentTarget) closeDevice(true); });
  document.addEventListener("change", async (e) => {
    if (e.target.id === "repProf") {
      const ieee = e.target.dataset.ieee, profile = e.target.value;
      if (profile === "custom") { state.profCustom = ieee; renderMore(true); $("#repN")?.focus(); return; }
      state.profCustom = null;
      try {
        await api("api/report_profile", { ieee, profile });
        snack(t("profile.saved", { profile: e.target.selectedOptions[0].textContent }));
        await redrawSheet();
      } catch (err) { snack(err.message, ERR_MS); }
      return;
    }
    if (e.target.dataset.profdef) {
      try { await api("api/report_defaults", { defaults: { [e.target.dataset.profdef]: e.target.value } }); snack(t("profile.defaults_saved")); await load(); if (state.view === "settings") renderSettings(false); } catch (err) { snack(err.message, ERR_MS); }
      return;
    }
    if (e.target.id === "batUnrelSw") {
      const ieee = e.target.dataset.ieee, unreliable = e.target.checked;
      try { await api("api/battery/unreliable", { ieee, unreliable }); snack(t(unreliable ? "battery.unreliable_on" : "battery.unreliable_off")); load(); } catch (err) { e.target.checked = !unreliable; snack(err.message, ERR_MS); }
      return;
    }
    if (e.target.id === "batRechargeSw") {
      const ieee = e.target.dataset.ieee, rechargeable = e.target.checked;
      try { await api("api/battery/rechargeable", { ieee, rechargeable }); snack(t(rechargeable ? "battery.rechargeable_on" : "battery.rechargeable_off")); await load(); renderMore(true); $("#batRechargeSw")?.focus({ preventScroll: true }); } catch (err) { e.target.checked = !rechargeable; snack(err.message, ERR_MS); }
      return;
    }
    if (e.target.id === "storeSw") {
      const ieee = e.target.dataset.ieee, stored = e.target.checked;
      try { await api("api/stored", { ieee, stored }); snack(t(stored ? "storage.stored_one" : "storage.back_one")); await load(); renderMore(true); } catch (err) { e.target.checked = !stored; snack(err.message, ERR_MS); }
      return;
    }
    if (e.target.id === "coldKind" || e.target.id === "coldLimit") {
      const el = e.target, ieee = el.dataset.ieee, was = state.byIeee.get(ieee)?.cold || {}, picked = el.id === "coldKind";
      const kind = picked ? el.value : was.kind;
      const limit = picked || el.value.trim() === "" ? null : Number(el.value);
      try {
        await api("api/cold", { ieee, kind, limit });
        state.editing = false;
        snack(t(!picked ? "common.saved" : kind ? "cold.on" : "cold.off"));
        await load(); renderMore(true); $(`#${el.id}`)?.focus({ preventScroll: true });
      } catch (err) { el.value = picked ? was.kind || "" : was.limit; snack(err.message, ERR_MS); }
      return;
    }
    if (e.target.dataset.app) {
      const el = e.target, { ieee, outlet, app } = el.dataset, was = (state.byIeee.get(ieee)?.appliance || []).find((a) => a.outlet === outlet) || {}, picked = app === "kind";
      try {
        await api("api/appliance", { ieee, outlet, kind: picked ? el.value : was.kind, label: picked ? "" : el.value });
        state.editing = false;
        // Just picked: its row stays open, so the name can follow.
        if (picked && el.value) state.openApps.add(appKey(ieee, outlet));
        snack(t(!picked ? "common.saved" : el.value ? "appliance.on" : "appliance.off"));
        await load(); renderMore(true); $(`#${el.id}`)?.focus({ preventScroll: true });
      } catch (err) { el.value = (picked ? was.kind : was.label) || ""; snack(err.message, ERR_MS); }
      return;
    }
    if (e.target.id !== "critSw") return;
    const ieee = e.target.dataset.ieee, critical = e.target.checked;
    try {
      await api("api/critical", { ieee, critical });
      const d = state.byIeee.get(ieee); if (d) d.critical = critical || undefined;
      snack(t(critical ? "snack.critical_on" : "snack.critical_off"));
      renderMore(true); load();
    } catch (err) { e.target.checked = !critical; snack(err.message, ERR_MS); }
  });
  // Leaving the note saves it: a background redraw after that shows the saved text, not the old one.
  document.addEventListener("focusout", (e) => { if (e.target?.id === "note") flushNote(e.target); });
  $("#more").addEventListener("input", () => { state.editing = true; });
  $("#devicePage").addEventListener("input", () => { state.editing = true; });
  $("#view").addEventListener("input", (e) => { if (e.target.closest("#pane")) state.editing = true; });
  $("#view").addEventListener("input", (e) => { if (e.target.id === "setQ") { state.setQuery = e.target.value; applySetSearch(); } });
  $("#view").addEventListener("input", (e) => { if (e.target.id === "namePattern") $("#nameExample").textContent = namingExample(e.target.value.trim()); });
  $("#view").addEventListener("scroll", (e) => { if (e.target.classList?.contains("more-body")) state.paneScroll = e.target.scrollTop; }, true);

