// Shepherd sidebar script, part 5 of 12 (upkeep): Upkeep, models, running costs, review, ratings, maintenance, warranties, age, leftovers, broker.
// Plain scripts with no build step: they share one global scope and index.html loads them in order.
"use strict";
  const renderUpkeep = () => {
    if (state.sub.upkeep === "updates") { state.sub.upkeep = "batteries"; go("updates"); return; }
    const k = state.sub.upkeep;
    const body = k === "batteries" ? (shoppingCard() + batteryDayCard() + chargingCard() + cellsCard() + nextBatteryCard() + brandCard()) || subEmpty("battery", "batteries")
      : k === "maintenance" ? holidayCard() + (maintenanceCard() + safetyCard() + powerOnCard() || subEmpty("calendar-clock", "maintenance")) + automationsCard() + automationRiskCard() + migrationCard()
      : k === "costs" ? costsCard() || subEmpty("cash", "costs")
      : k === "community" ? adviceCard() + (communityCard() || subEmpty("account-group-outline", "community"))
      : k === "review" ? withGoals(reviewCard())
      : (modelsCard() || subEmpty("zigbee", "models")) + sparesCard();
    $("#view").innerHTML = `${subNav("upkeep")}${body}`;
  };

  // serial.adapter -> a name people recognise. Unknown drivers show as sent.
  const ADAPTERS = { zstack: "Z-Stack (Texas Instruments)", znp: "Z-Stack (Texas Instruments)", ember: "EmberZNet (Silicon Labs)", ezsp: "EZSP (Silicon Labs, legacy)", deconz: "deCONZ (ConBee / RaspBee)", zigate: "ZiGate", zboss: "ZBOSS (Nordic)", zoh: "Zigbee on Host" };
  const coordConnection = (c) => !c ? null : t(`coord.conn_${["tcp", "mdns", "usb"].includes(c.mode) ? c.mode : "serial"}`, { target: c.name || c.target });
  // The rarely needed setup details behind "More details": adapter, IDs, versions, MQTT, frontend.
  const coordDetails = (info) => {
    const c = info.connection, serial = !c || c.mode === "usb" || c.mode === "serial";
    const fe = info.frontend;
    return [[th("coord.adapter"), info.adapter ? ADAPTERS[info.adapter] || info.adapter : null], [term("ieee", th("coord.ieee")), info.coordinator_ieee, true], [term("pan_id", th("coord.ext_pan")), info.extended_pan_id, true],
      [th("coord.libraries"), [info.herdsman ? t("coord.herdsman", { version: info.herdsman }) : null, info.converters ? t("coord.converters", { version: info.converters }) : null].filter(Boolean).join(" · ")],
      [th("coord.serial"), serial ? [info.baudrate ? t("coord.baud", { n: info.baudrate }) : null, info.rtscts != null ? t(info.rtscts ? "coord.flow_on" : "coord.flow_off") : null].filter(Boolean).join(" · ") : null],
      [th("coord.log_level"), info.log_level], [th("coord.mqtt_server"), info.mqtt_server], [th("coord.frontend"), fe ? fe.url || t("coord.frontend_port", { port: fe.port }) : null]]
      .filter(([, v]) => v !== null && v !== undefined && v !== "");
  };
  // The coordinator's own temperature (bridge.temp), read from its Home Assistant sensors: an SMLIGHT device found
  // by itself, or the sensor picked under More details. A network without one shows nothing here.
  const hotLimit = () => state.data.options?.coordinator_hot_celsius ?? 70;
  const coordTemp = (b) => {
    const tp = b.temp;
    if (!tp || tp.value == null) return "";
    const limit = hotLimit();
    const cell = (label, r) => `<div><span>${label}</span><b>${esc(num1(r.value))} ${esc(r.unit || "°C")}${r.celsius >= limit ? ` <span class="pill warn">${th("coord.hot")}</span>` : ""}</b></div>`;
    const held = tp.celsius >= limit && tp.hot_hours >= 1 ? `<div class="coord-extra"><span class="muted">${th("coord.hot_for", { limit, n: tp.hot_hours })}</span></div>` : "";
    return { cells: `${cell(th("coord.temperature"), tp)}${tp.radio && tp.radio.value != null ? cell(th("coord.radio_temperature"), tp.radio) : ""}`, held };
  };
  // The network adapter (bridge.adapter), read from its Home Assistant entities: firmware, how long it has been
  // running and how it is connected, with its temperature. A network without one shows only the temperature.
  const coordAdapter = (b) => {
    const a = b.adapter, temp = coordTemp(b) || { cells: "", held: "" };
    if (!a) return temp.cells ? `<div class="kv">${temp.cells}</div>${temp.held}` : "";
    const cell = (label, html) => (html ? `<div><span>${label}</span><b>${html}</b></div>` : "");
    const link = a.link || {}, name = (k) => (["eth", "wifi", "usb"].includes(k) ? t(`adapter.link_${k}`) : "");
    const moved = link.now === "wifi" && link.was === "eth";
    const firmware = a.firmware ? [esc(a.firmware), a.dev ? `<span class="pill warn">${th("adapter.dev")}</span>` : "", a.latest ? `<span class="pill info">${th("adapter.available", { version: esc(a.latest) })}</span>` : ""].filter(Boolean).join(" ") : "";
    return `<div class="coord-extra adapter-h"><div class="sub-h">${th("adapter.title")}</div></div>
      <div class="kv">${cell(th("adapter.model"), esc(a.model || a.name))}${cell(th("adapter.firmware"), firmware)}${cell(th("coord.running_for"), a.boot ? esc(span(Date.now() / 1000 - a.boot)) : "")}${cell(th("adapter.link"), moved ? `<span class="pill warn">${esc(name(link.now))}</span> ${th("adapter.link_was", { date: esc(fmtDate(link.since, false)) })}` : esc(name(link.now)))}${temp.cells}</div>${temp.held}
      ${a.uptime_off ? `<div class="coord-extra"><span class="muted">${th("adapter.uptime_off")}</span></div>` : ""}`;
  };
  // Why the network dropped (adapter_info.py puts the cause on each outage), newest first.
  const DROPS_SHOWN = 10;
  const DROP_CAUSES = ["firmware", "restart", "z2m", "radio", "connection", "held"];
  const coordDrops = (b) => {
    const since = Date.now() - 30 * 86400000;
    const log = b.adapter ? (b.outages || []).filter((o) => Date.parse(o.start) >= since).reverse() : [];
    if (!log.length) return "";
    const rows = log.slice(0, DROPS_SHOWN).map((o) => {
      const cause = DROP_CAUSES.includes(o.cause) ? o.cause : "unknown";
      const why = o.from && o.to ? `<span translate="no">${esc(o.from)} → ${esc(o.to)}</span>` : cause === "restart" ? (o.ran ? th("drop.restart_ran", { duration: esc(span(o.ran)) }) : "") : ["connection", "held", "unknown"].includes(cause) ? th(`drop.${cause}_why`) : "";
      const down = o.end ? th("drop.down_for", { duration: esc(span((Date.parse(o.end) - Date.parse(o.start)) / 1000)) }) : th("drop.still_down");
      return `<li><div class="cfg-where"><b>${th(`drop.${cause}`)}</b></div><div class="cfg-what">${[why, down].filter(Boolean).join(" · ")}</div><div class="cfg-when">${esc(fmtDate(o.start))}</div></li>`;
    }).join("");
    const older = log.length > DROPS_SHOWN ? `<div class="cfg-more">${th("drop.older", { n: log.length - DROPS_SHOWN })}</div>` : "";
    return `<div class="coord-extra"><div class="sub-h">${th("drop.title")}</div><ul class="cfg-log">${rows}</ul>${older}</div>`;
  };
  // Pick the temperature sensor by hand. The list of Home Assistant's temperature sensors is fetched on request.
  const coordTempPick = (bt, b) => {
    if (state.settings?.home_assistant === false || !["z2m", "zha"].includes(stackOfNet(bt))) return "";
    const tp = b.temp, pick = state.tempPick && state.tempPick.bt === bt ? state.tempPick : null;
    const now = b.temp_sensor ? th("coord.temp_sensor_manual", { entity: esc(b.temp_sensor) }) : tp ? th("coord.temp_sensor_auto", { entity: esc(tp.entity) }) : th("coord.temp_sensor_none");
    const ctl = pick
      ? `<select class="field" style="max-width:100%;min-width:0" aria-label="${esc(t("coord.temp_sensor"))}"><option value="">${th("coord.temp_sensor_automatic")}</option>${pick.sensors.map((s) => `<option value="${esc(s.entity_id)}" ${s.entity_id === b.temp_sensor ? "selected" : ""}>${esc(s.name)} (${esc(s.entity_id)})</option>`).join("")}</select>
        <button class="btn" data-act="coord-temp-save" data-bt="${esc(bt)}">${th("common.save")}</button><button class="btn" data-act="coord-temp-cancel">${th("common.cancel")}</button>`
      : `<button class="btn" data-act="coord-temp-pick" data-bt="${esc(bt)}">${th("coord.temp_sensor_choose")}</button>`;
    return `<div class="coord-extra coord-temp-pick"><div class="sub-h">${th("coord.temp_sensor")}</div><div class="muted" style="font-size:13px"><span translate="no">${now}</span></div>
      <div style="display:flex;flex-wrap:wrap;gap:8px;align-items:center;padding-top:8px">${ctl}</div></div>`;
  };
  // The converters and extensions someone added to Zigbee2MQTT, and how many devices one of them supports.
  const coordExtras = (bt) => {
    const x = (state.data.z2m_extras || {})[bt] || {}, n = (x.devices || []).filter((i) => state.byIeee.get(i)?.status === "active").length;
    if (!x.converters?.length && !x.extensions?.length && !n) return "";
    const row = (key, list) => (list?.length ? `<div><span>${th(key)}</span><b translate="no">${list.map(esc).join("<br>")}</b></div>` : "");
    return `<div class="coord-extra"><div class="sub-h">${th("zextra.title")}</div><div class="kv flush">${row("zextra.converters", x.converters)}${row("zextra.extensions", x.extensions)}${n ? `<div><span>${th("zextra.devices")}</span><b>${x.devices.filter((i) => state.byIeee.get(i)?.status === "active").slice(0, 10).map(devLink).join(", ")}${n > 10 ? ` +${n - 10}` : ""}</b></div>` : ""}</div></div>`;
  };
  // Which routers the adapter still has in its memory. Only Texas Instruments adapters keep such a list.
  const coordRouters = (bt, b) => {
    if (stackOfNet(bt) !== "z2m" || !/^zstack/i.test(b.info?.coordinator_type || "") || b.state === "offline") return "";
    const c = b.router_check, gone = (c?.missing || []).filter((m) => state.byIeee.get(m.ieee)?.status === "active");
    const text = !c ? th("zrouters.never") : gone.length ? th("zrouters.missing", { names: gone.map((m) => devLink(m.ieee)).join(", ") }) : th("zrouters.all_known");
    return `<div class="coord-extra"><div class="sub-h">${th("zrouters.title")}</div><div>${text}</div>${c ? `<div class="muted small">${th("zrouters.checked", { when: esc(relTime(c.at, true)) })}</div>` : ""}<div class="row-actions" style="padding-left:0"><button class="btn" data-act="zl-routers" data-net="${esc(bt)}">${ic("refresh", "s18")}${th("zrouters.check")}</button></div></div>`;
  };
  const coordinatorsCard = () => {
    const B = state.data.bridges || {};
    const week = Date.now() - 7 * 86400000;
    const nets = netsShown().map((bt) => {
      const b = B[bt] || {}, info = b.info || {}, h = b.health || {};
      const online = b.state !== "offline";
      const outages = (b.outages || []).filter((o) => new Date(o.start).getTime() >= week);
      const downMin = Math.round(outages.reduce((t, o) => t + ((o.end ? new Date(o.end) : Date.now()) - new Date(o.start)) / 60000, 0));
      const restarts = (b.restarts || []).filter((r) => new Date(r).getTime() >= week).length;
      const last = [...(b.outages || [])].reverse()[0];
      const panel = state.data.panels?.[bt];
      const bk = (state.data.backups || {})[bt];
      const leaves = (state.data.events || []).filter((e) => e.kind === "left" && e.instance === bt && new Date(e.time).getTime() >= week).length;
      const backup = !bk ? null : !bk.found ? t(bt === "zha" ? "coord.backup_zha_unread" : "coord.backup_not_found") : !bk.exists ? t("coord.backup_missing") : bk.error ? bk.error
        : [relTime(bk.date), t("coord.backup_devices", { n: bk.devices }), bk.has_key ? null : t("coord.backup_no_key")].filter(Boolean).join(" · ");
      // The five facts worth a glance stay visible; the rest opens on demand. A network that is down, or whose
      // Zigbee2MQTT memory is growing, starts open. Toggling flips it from that default.
      const memIssue = (state.data.issues || []).some((i) => i.kind === "z2m_memory" && i.instance === bt);
      const upgIssue = (state.data.issues || []).some((i) => i.kind === "upgrade_worse" && i.instance === bt);
      const open = state.openCoords.has(bt) !== (!online || memIssue || upgIssue);
      const pickTemp = coordTempPick(bt, b);
      const more = [...[[th("coord.connection"), coordConnection(info.connection)], [term("channel", th("coord.channel_pan")), info.channel ? `${info.channel} / ${info.pan_id ?? "?"}` : null],
        [th("coord.running_for"), h.uptime_sec ? span(h.uptime_sec) : null], [th("coord.memory"), h.memory_mb ? t("coord.memory_mb", { n: Math.round(h.memory_mb) }) : null],
        [th("coord.mqtt"), h.mqtt_published != null ? t("coord.mqtt_value", { sent: compactNum(h.mqtt_published), received: compactNum(h.mqtt_received ?? 0) }) : null],
        [th("coord.last_outage"), last ? (last.end ? t("coord.outage_for", { date: fmtDate(last.start), duration: span((new Date(last.end) - new Date(last.start)) / 1000) }) : t("coord.outage_ongoing", { date: fmtDate(last.start) })) : t("coord.none_recorded")]]
        .filter(([, v]) => v !== null && v !== undefined && v !== ""), ...coordDetails(info)];
      return `<div class="coord">
        <div class="row" style="border:0;min-height:56px"><span class="state-ic" style="color:${b.state ? (online ? "var(--success)" : "var(--error)") : "var(--text-2)"}">${ic(online ? "zigbee" : "lan-disconnect")}</span>
          <div class="text"><div class="t1">${th("net.network", { name: esc(netLabel(bt)) })}</div><div class="t2">${b.state ? th(online ? "coord.online_since" : "coord.offline_since", { date: esc(fmtDate(b.since)) }) : th("coord.waiting")}</div></div>
          ${panel ? `<a class="btn" href="${esc(panel)}" target="_top">${th("common.open")}${ic("open-in-new", "s18")}</a>` : ""}</div>
        ${info.restart_required && online ? `<div class="alert" style="--a:var(--info)">${ic("refresh")}<div class="body">${th("issue.restart_required.detail")}</div>${restartBtn(bt)}</div>` : ""}
        ${kv([["Zigbee2MQTT", info.version], [th("coord.coordinator"), [info.coordinator_type, info.firmware ? t("coord.firmware", { version: info.firmware }) : null].filter(Boolean).join(" · ")],
          [th("coord.last_7_days"), [t("coord.outages", { n: outages.length }) + (outages.length ? ` ${t("coord.down_for", { n: downMin })}` : ""), bt === "zha" ? null : t("coord.restarts", { n: restarts })].filter(Boolean).join(" · ")],
          [th("coord.leaves_week"), String(leaves)], [th("coord.backup"), backup]])}
        ${coordAdapter(b)}
        ${coordCopies(bt)}${zhaBackupRow(bt)}${netChangeRow(bt, "swap")}
        ${more.length || (b.health && bt !== "zha") || pickTemp ? `<div class="coord-more"><button class="btn" data-act="toggle-coord" data-bt="${esc(bt)}" aria-expanded="${open}">${ic(open ? "chevron-up" : "chevron-down", "s18")}${th(open ? "coord.fewer_details" : "coord.more_details")}</button></div>` : ""}
        ${open ? `<div class="coord-detail">${kv(more)}${coordDrops(b)}${pickTemp}${bt === "zha" ? "" : coordHealth(bt, b)}${coordChanges(b)}${coordUpgrade(bt)}${coordExtras(bt)}${coordRouters(bt, b)}${stackOfNet(bt) === "z2m" && (info.version || online) ? `<div class="row-actions">${info.version && canBindNet({ instance: bt }) ? `<button class="btn" data-act="za-news" data-net="${esc(bt)}">${ic("information-outline", "s18")}${th("znews.button")}</button>` : ""}${online && !info.restart_required ? restartBtn(bt) : ""}</div>` : ""}</div>` : ""}
      </div>`;
    }).join("");
    return `<div class="card"><div class="card-header">${ic("router-wireless")}<div><h2 class="ch">${th("coord.title")}</h2><small>${th("coord.subtitle")}</small></div></div>${nets}</div>`;
  };

  // Kept copies of coordinator_backup.json (state.data.backup_copies), newest first, each against the one before.
  // The network key never reaches the page; Download fetches the stored file only when clicked.
  const copyDev = (x) => x.name || x.ieee;
  const copyChange = (c) => {
    if (!c) return `<span class="muted">${th("copies.first")}</span>`;
    const parts = [];
    const list = (xs) => esc(xs.slice(0, 3).map(copyDev).join(", ") + (xs.length > 3 ? ` ${t("copies.and_more", { n: xs.length - 3 })}` : ""));
    if (c.added.length) parts.push(`${th("copies.added", { n: c.added.length })} (${list(c.added)})`);
    if (c.removed.length) parts.push(`${th("copies.removed", { n: c.removed.length })} (${list(c.removed)})`);
    if (c.key_changed) parts.push(`<span class="pill err">${th("copies.key_changed")}</span>`);
    if (c.pan_changed) parts.push(`<span class="pill err">${th("copies.pan_changed")}</span>`);
    if (c.channel_changed) parts.push(`<span class="pill err">${th("copies.channel_changed")}</span>`);
    return parts.length ? parts.join(" ") : `<span class="muted">${th("copies.no_change")}</span>`;
  };
  // ZHA makes a backup a day by itself; another one on request needs "Allow changes to ZHA".
  const zhaBackupRow = (bt) => (bt !== "zha" ? "" : zhaAllowed()
    ? `<div class="zha-note"><span class="muted">${th("copies.zha_note")}</span><button class="btn" data-act="zha-backup">${ic("download", "s18")}${th("copies.zha_now")}</button></div>`
    : `<div class="zha-note"><span class="muted">${th("copies.zha_off")}</span><button class="btn" data-act="zha-allow">${th("zha.allow_open")}</button></div>`);
  const coordCopies = (bt) => {
    const rows = (state.data.backup_copies || {})[bt] || [];
    if (!rows.length) return "";
    const body = rows.map((r) => `<tr><td>${esc(fmtDate(r.date || r.saved))}</td><td class="num">${esc(r.devices)}</td><td class="chg">${copyChange(r.change)}</td>
      <td class="num"><a class="btn" href="api/coordinator_backup?net=${encodeURIComponent(bt)}&amp;id=${encodeURIComponent(r.id)}" download>${th("common.download")}</a></td></tr>`).join("");
    return `<div class="sub-h">${th("copies.title")}</div>
      <div class="copies-wrap"><table class="upg-t copies"><thead><tr><th scope="col">${th("copies.saved")}</th><th scope="col" class="num">${th("copies.devices")}</th><th scope="col">${th("copies.change")}</th><th scope="col"><span class="sr">${th("common.download")}</span></th></tr></thead><tbody>${body}</tbody></table></div>
      <p class="tnote">${th("copies.note", { n: 10 })}</p>`;
  };

  // Zigbee2MQTT's own settings, newest change first. Values arrive as JSON text; strings lose their quotes.
  const CFG_SHOWN = 10;
  const cfgVal = (v) => { if (v == null) return ""; try { const p = JSON.parse(v); return typeof p === "string" ? p : v; } catch (e) { return v; } };
  const coordChanges = (b) => {
    const log = [...(b.config_changes || [])].reverse();
    if (!log.length) return "";
    const rows = log.slice(0, CFG_SHOWN).map((c) => {
      const where = c.ieee ? `${devLink(c.ieee)} · <span translate="no" class="mono">${esc(c.setting)}</span>` : `<span translate="no" class="mono">${esc(c.path)}</span>`;
      const what = c.secret ? th("coord.change_hidden")
        : c.change === "added" ? th("coord.change_added", { value: `<b class="mono">${esc(cfgVal(c.new))}</b>` })
        : c.change === "removed" ? th("coord.change_removed", { value: `<span translate="no" class="mono">${esc(cfgVal(c.old))}</span>` })
        : `<span translate="no" class="mono cfg-old">${esc(cfgVal(c.old))}</span> → <b class="mono">${esc(cfgVal(c.new))}</b>`;
      return `<li><div class="cfg-where">${where}</div><div class="cfg-what">${what}</div><div class="cfg-when">${esc(fmtDate(c.time))}</div></li>`;
    }).join("");
    const older = log.length > CFG_SHOWN ? `<div class="cfg-more">${th("coord.settings_older", { n: log.length - CFG_SHOWN })}</div>` : "";
    return `<div class="coord-extra"><div class="sub-h">${th("coord.settings_changes")}</div><ul class="cfg-log">${rows}</ul>${older}</div>`;
  };

  const compactNum = (n) => intl((l) => new Intl.NumberFormat(l, { notation: "compact", maximumFractionDigits: 1 }).format(n));
  // Zigbee2MQTT's own health (bridge/health): 14-day memory bars and the memory-growth notice.
  const coordHealth = (bt, b) => {
    const h = b.health || {};
    if (!h.updated) return `<div class="coord-extra"><div class="muted" style="font-size:13px">${th("coord.health_off")}</div></div>`;
    const days = new Map((b.memory_days || []).map(([d, mb]) => [d, mb]));
    if (!days.size) return "";
    const issue = (state.data.issues || []).find((i) => i.kind === "z2m_memory" && i.instance === bt);
    const key = (dt) => `${dt.getFullYear()}-${String(dt.getMonth() + 1).padStart(2, "0")}-${String(dt.getDate()).padStart(2, "0")}`;
    const slots = [...Array(14).keys()].map((i) => { const dt = new Date(); dt.setHours(12, 0, 0, 0); dt.setDate(dt.getDate() - 13 + i); return { dt, mb: days.get(key(dt)) }; });
    const top = Math.max(...slots.map((x) => x.mb || 0)) * 1.1 || 1;
    const label = (dt) => intl((l) => dt.toLocaleDateString(l, { day: "numeric", month: "short" }));
    const hov = slots.map((x) => [null, null, label(x.dt), x.mb == null ? t("chart.no_data") : t("chart.memory", { value: Math.round(x.mb) })]);
    const bars = slots.map((x, i) => x.mb == null ? `<i class="none" role="img" aria-label="${esc(`${hov[i][2]}: ${hov[i][3]}`)}"></i>`
      : `<i class="${issue && i >= 7 ? "hi" : ""}" style="height:${Math.max(3, (x.mb / top) * 100).toFixed(1)}%" role="img" aria-label="${esc(t("coord.memory_bar", { date: label(x.dt), n: Math.round(x.mb) }))}"></i>`).join("");
    return `<div class="coord-extra"><div class="sub-h">${th("coord.memory_chart")}</div>
      <div class="mem-bars" role="group" aria-label="${esc(t("coord.memory_chart"))}" ${hoverAttrs(`mem-${bt}`, { bars: true, p: hov })}>${bars}</div>
      <div class="mem-axis"><span>${esc(label(slots[0].dt))}</span><span>${th("coord.today")}</span></div>
      ${issue ? `<div class="alert" style="--a:var(--warning)">${ic("chip")}<div class="body">${esc(issueDetail(issue))}</div></div>` : ""}</div>`;
  };

  // Effect of an upgrade (state.data.upgrade_impact): the week before the latest Zigbee2MQTT or firmware change against the week after.
  const UPG_METRICS = { offline_per_day: 1, lqi: 0, msg_per_hour: 0, leaves_per_day: 1, parent_changes_per_scan: 1 };
  const upgNum = (key, v) => intl((l) => new Intl.NumberFormat(l, { maximumFractionDigits: UPG_METRICS[key] ?? 1 }).format(v));
  const upgChange = (c) => t(c.what === "firmware" ? "upgrade.change_firmware" : "upgrade.change_z2m", { from: c.from, to: c.to });
  const upgChanges = (u) => listOf((u.changes || []).map(upgChange));
  const upgVerdict = (u) => !u.ready ? t(u.no_before ? "upgrade.verdict_no_before" : "upgrade.verdict_waiting") : u.verdict ? t(`upgrade.verdict_${u.verdict}`) : t("upgrade.verdict_none");
  const coordUpgrade = (bt) => {
    const imp = (state.data.upgrade_impact || {})[bt];
    if (!imp || !imp.latest) return "";
    const u = imp.latest;
    const status = (st) => (st === "worse" ? `<span class="badge warn">${th("upgrade.worse")}</span>` : `<span class="upg-st">${th(`upgrade.${st === "better" || st === "changed" ? st : "same"}`)}</span>`);
    const note = !u.ready
      ? th(u.no_before ? "upgrade.no_before" : "upgrade.waiting")
      : [u.complete ? th("upgrade.after_full") : th("upgrade.after_so_far", { n: Math.floor(u.elapsed_days) }), u.before_days < 6.5 ? th("upgrade.short_before", { n: Math.round(u.before_days) }) : ""].filter(Boolean).join(" ");
    const rows = u.ready && u.metrics.length ? `<table class="upg-t"><thead><tr><th scope="col">${th("upgrade.measure")}</th><th scope="col">${th("upgrade.before")}</th><th scope="col">${th("upgrade.after")}</th><th scope="col"><span class="sr">${th("upgrade.change")}</span></th></tr></thead><tbody>${u.metrics
      .map((m) => `<tr><th scope="row">${th(`upgrade.metric.${m.key}`)}</th><td>${esc(upgNum(m.key, m.before))}</td><td>${esc(upgNum(m.key, m.after))}</td><td>${status(m.status)}</td></tr>`).join("")}</tbody></table>`
      : u.ready ? `<div class="upg-note">${th("upgrade.verdict_no_data")}</div>` : "";
    const issue = (state.data.issues || []).find((i) => i.kind === "upgrade_worse" && i.instance === bt);
    const earlier = (imp.earlier || []).map((e) => `<li>${esc(upgChanges(e))} · ${esc(fmtDate(e.at, false))}<span class="upg-st">· ${esc(upgVerdict(e))}</span></li>`).join("");
    return `<div class="coord-extra"><div class="sub-h">${th("upgrade.title")}</div>
      <div class="upg-head">${esc(upgChanges(u))} · ${esc(fmtDate(u.at, false))}</div>
      <div class="upg-note">${note}</div>${rows}
      ${issue ? `<div class="alert" style="--a:var(--warning)">${ic("update")}<div class="body">${th("upgrade.alert")}</div></div>` : ""}
      ${earlier ? `<div class="sub-h">${th("upgrade.earlier")}</div><ul class="upg-list">${earlier}</ul>` : ""}</div>`;
  };

  const radioCard = () => {
    const all = state.data.radio;
    if (!all || !all.networks.length) return "";
    // One network picked: its channel, and only the findings about it (a shared channel names both).
    const shown = new Set(netsShown());
    const about = (f) => { const p = f.params || {}; return p.net ? shown.has(p.net) : p.nets ? p.nets.some((n) => shown.has(n)) : true; };
    const r = { ...all, networks: all.networks.filter((n) => shown.has(n.topic)), findings: all.findings.filter(about) };
    if (!r.networks.length) return "";
    const W = 640, H = 120, x = (mhz) => ((mhz - 2400) / 85) * (W - 20) + 10;
    const wf = (n) => (n === 14 ? 2484 : 2407 + 5 * n), zf = (c) => 2405 + 5 * (c - 11);
    const wifiBands = r.wifi.map((n) => `<rect x="${x(wf(n) - 11).toFixed(1)}" y="18" width="${(x(wf(n) + 11) - x(wf(n) - 11)).toFixed(1)}" height="54" rx="6" fill="var(--warning)" fill-opacity="0.18" stroke="var(--warning)" stroke-opacity="0.5"/><text x="${x(wf(n)).toFixed(1)}" y="14" text-anchor="middle">${th("radio.wifi_n", { n: esc(n) })}</text>`).join("");
    const clear = new Set(r.clear || []);
    const ticks = [...Array(16).keys()].map((i) => { const c = 11 + i, used = r.networks.filter((n) => n.channel === c), hit = used.some((n) => n.overlaps?.length); return `<line x1="${x(zf(c)).toFixed(1)}" x2="${x(zf(c)).toFixed(1)}" y1="${used.length ? 24 : 62}" y2="72" stroke="${hit ? "var(--warning)" : used.length ? "var(--primary)" : clear.has(c) ? "var(--success)" : "var(--divider)"}" stroke-width="${used.length ? 4 : 2}" stroke-linecap="round"/><text x="${x(zf(c)).toFixed(1)}" y="88" text-anchor="middle" ${used.length ? 'class="on"' : ""}>${c}</text>${used.length ? `<text x="${x(zf(c)).toFixed(1)}" y="104" text-anchor="middle" class="on">${esc(used.map((n) => netLabel(n.topic)).join(" + "))}</text>` : ""}`; }).join("");
    return `<div class="card"><div class="card-header">${ic("signal")}<div><h2 class="ch">${term("channel", th("radio.title"))}</h2><small>${th("radio.subtitle", { zigbee: esc([...new Set(r.networks.map((n) => n.channel))].join(", ")), wifi: r.wifi.length ? esc(r.wifi.join(", ")) : th("radio.not_set") })}</small></div></div>
      <div class="chart-wrap"><svg class="spectrum" viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(t("radio.chart"))}">${wifiBands}${ticks}<text x="10" y="118" class="axis">2400 MHz</text><text x="${W - 10}" y="118" text-anchor="end" class="axis">2485 MHz</text></svg></div>
      <div class="kv">${radioRows(r)}</div>
      <div class="set-row"><div class="text"><div class="t1">${th("settings.wifi")}</div><div class="t2">${th("settings.wifi_desc")}</div></div><div class="ctl"><input class="field" aria-label="${esc(t("settings.wifi"))}" autocomplete="off" style="width:120px" value="${esc(r.wifi.join(", "))}" placeholder="${esc(t("settings.wifi_placeholder"))}"><button class="btn" data-act="save-wifi">${th("common.save")}</button></div></div>
      ${hoursChart()}
      <div class="advice">${r.findings.map((f) => { const unchecked = f.msg === "clear_no_wifi"; return `<div class="adv"><span class="state-ic" style="color:${f.sev >= 2 ? "var(--warning)" : f.sev === 1 || unchecked ? "var(--info)" : "var(--success)"}">${ic(unchecked ? "information-outline" : f.sev ? "alert" : "check")}</span><div class="text">${esc(findingText(f))}</div></div>`; }).join("")}</div>
      ${r.networks.map((n) => netChangeRow(n.topic, "channel")).join("")}
      <div class="card-actions"><a class="btn" href="${CHANNEL_GUIDE}" target="_blank" rel="noopener">${th("issue.channel_overlap.how")}</a></div></div>`;
  };
  // The radio card's rows: each network's channel against Wi-Fi, the Wi-Fi channels and the clear Zigbee channels.
  const radioRows = (r) => {
    const row = (k, v) => `<div><span>${k}</span><b>${v}</b></div>`;
    const nets = r.networks.map((n) => row(th("net.network", { name: esc(netLabel(n.topic)) }),
      th(!r.wifi.length ? "radio.kv_channel" : n.overlaps.length ? "radio.kv_overlaps" : "radio.kv_clear", { channel: n.channel, wifi: esc(listOf(n.overlaps)) })));
    if (!r.wifi.length) return [...nets, row(th("radio.kv_wifi"), th("radio.not_set"))].join("");
    const edge = Object.entries(r.edge || {});
    const touched = [...new Set(edge.flatMap(([, w]) => w))].sort((a, b) => a - b);
    const note = edge.length ? ` · ${th("radio.kv_edge", { n: edge.length, channels: esc(listOf(edge.map(([c]) => c))), wifi: esc(listOf(touched)) })}` : "";
    return [...nets, row(th("radio.kv_wifi"), th("radio.kv_wifi_value", { list: esc(r.wifi.join(", ")) })),
      row(th("radio.kv_clear_title"), r.clear.length ? esc(r.clear.join(", ")) + note : th("radio.kv_none_clear"))].join("");
  };

  // Average link quality by hour of day (last 7 days), one chart per network, with daily dips marked.
  const hoursChart = () => {
    const all = state.data.network_hours || {};
    const nets = netsShown().filter((bt) => all[bt]);
    return nets.map((bt) => {
      const h = all[bt], hours = h.hours;
      const issue = (state.data.issues || []).find((i) => i.key === `signal_dip:${bt}`);
      const max = Math.max(...hours.map((x) => x?.lqi || 0)) || 1;
      const inDip = new Set(h.dips.flatMap((d) => [...Array(d.hours).keys()].map((k) => (d.start + k) % 24)));
      const hh = (n) => `${String(n).padStart(2, "0")}:00`;
      const hov = hours.map((x, i) => [null, null, hh(i), ...(!x ? [t("chart.no_data")] : [t("chart.lqi", { value: Math.round(x.lqi) }), ...(x.drop >= 5 ? [t("chart.below_usual", { drop: x.drop })] : [])])]);
      const bars = hours.map((x, i) => {
        if (!x) return `<i class="none" role="img" aria-label="${esc(`${hh(i)}: ${t("chart.no_data")}`)}"></i>`;
        const cls = inDip.has(i) ? "bad" : h.dips.length && x.drop >= 12 ? "lo" : "";
        const tip = x.drop >= 5 ? t("radio.hours_bar_drop", { hour: hh(i), lqi: Math.round(x.lqi), drop: x.drop }) : t("radio.hours_bar", { hour: hh(i), lqi: Math.round(x.lqi) });
        return `<i class="${cls}" style="height:${Math.max(3, (x.lqi / max) * 100).toFixed(1)}%" role="img" aria-label="${esc(tip)}"></i>`;
      }).join("");
      return `<div class="sub-h">${th("radio.hours_title", { n: h.devices })}${state.data.instances.length > 1 ? ` · ${th("radio.hours_net", { net: esc(netLabel(bt)) })}` : ""}</div>
        <div class="hour-bars" role="group" aria-label="${esc(t("radio.hours_title", { n: h.devices }))}" ${hoverAttrs(`hours-${bt}`, { bars: true, p: hov })}>${bars}</div>
        <div class="hour-axis"><span>00:00</span><span>06:00</span><span>12:00</span><span>18:00</span><span>23:00</span></div>
        ${issue ? `<div class="hour-dip"><div class="alert" style="--a:var(--warning)">${ic("signal")}<div class="body"><b>${esc(issueTitle(issue))}.</b> ${esc(issueDetail(issue))}${dipCauses(issue).slice(0, 1).map((x) => `<span class="t2 cause">${esc(x)}</span>`).join("")}</div></div></div>` : ""}`;
    }).join("");
  };

  // Membership history of one group (group_history.py), newest first, ending with where tracking began.
  const shortDate = (iso) => intl((l) => new Date(iso).toLocaleDateString(l, { day: "numeric", month: "short" }));
  const groupSteps = (g) => {
    const who = (e) => `<b>${esc(nameOf(state.byIeee.get(e.ieee)) || e.name || e.ieee)}</b>`;
    const step = (e) => {
      const replaced = e.kind === "removed" && state.byIeee.get(e.ieee)?.successor;
      const [c, text] = e.kind === "added" ? ["var(--success)", th("ghist.added", { name: who(e) })]
        : e.kind === "removed" ? ["var(--error)", th(replaced ? "ghist.removed_replaced" : "ghist.removed", { name: who(e) })]
        : e.kind === "created" ? ["var(--info)", th("ghist.created", { n: e.members })]
        : e.kind === "renamed" ? ["var(--info)", th("ghist.renamed", { from: `<b>${esc(e.from)}</b>`, to: `<b>${esc(e.to)}</b>` })]
        : ["var(--info)", esc(e.kind)];
      return `<div class="st2" style="--c:${c}"><span class="muted">${esc(shortDate(e.at))}</span><span>${text}</span></div>`;
    };
    const hist = g.history || [];
    const start = g.since && !hist.some((e) => e.kind === "created") ? `<div class="st2 off" style="--c:var(--disabled)"><span class="muted">${esc(shortDate(g.since))}</span><span>${th("ghist.since")}</span></div>` : "";
    return `<div class="steps">${hist.map(step).join("")}${start}</div>`;
  };
  // Zigbee2MQTT groups: members offline, and members that left the group while staying on the network.
  // Groups out of step with the device list (state.data.group_audit, see group_audit.py). Nothing when all is in step.
  const groupAuditCard = () => {
    const shown = new Set(netsShown()), audit = state.data.group_audit || {};
    const found = (audit.findings || []).filter((f) => shown.has(f.instance));
    if (!found.length) return "";
    let n = 0, total = 0;
    Object.entries(audit.nets || {}).forEach(([bt, c]) => { if (shown.has(bt)) { n += c.members; total += c.total; } });
    const ICON = { member_gone: "alert-circle", member_no_scenes: "lightbulb-on-outline", binding_group_gone: "link-variant-off", group_empty: "lightbulb" };
    const row = (f) => {
      const group = groupName(f.group_name, f.instance), known = f.ieee && state.byIeee.has(f.ieee);
      const title = !f.ieee ? esc(group) : known ? devLink(f.ieee) : esc(f.name || f.ieee);
      const text = t(`gaudit.${f.kind}${f.kind === "group_empty" || (f.instance === "zha" && f.kind === "member_gone") ? "_zha" : ""}`, { group, scenes: (f.scenes || []).join(", ") });
      const act = f.action === "remove_member"
        ? `<button class="btn" data-act="group-remove-member" data-ieee="${esc(f.ieee)}" data-instance="${esc(f.instance)}" data-group="${esc(f.group)}" data-name="${esc(f.name || f.ieee)}" data-gname="${esc(group)}">${th("gaudit.remove")}</button>`
        : f.kind === "binding_group_gone" && known ? `<button class="btn" data-act="open-tab" data-tab="bindings" data-ieee="${esc(f.ieee)}">${th("sub.bindings")}</button>` : "";
      return `<div class="row"><span class="state-ic" style="color:var(--warning)">${ic(ICON[f.kind] || "alert-circle")}</span>
        <div class="text"><div class="t1">${title}</div><div class="t2">${esc(text)}</div></div>${act}</div>`;
    };
    return `<div class="card"><div class="card-header">${ic("alert-circle")}<div><h2 class="ch">${th("gaudit.title")}</h2><small>${n ? th("gaudit.count", { n, total }) : th("gaudit.count_other", { n: found.length })}</small></div></div>
      ${found.map(row).join("")}</div>`;
  };
  const groupsCard = () => groupAuditCard() + groupMemoryCard() + groupListCard();
  const groupListCard = () => {
    const shown = new Set(netsShown());
    const groups = (state.data.group_health || []).filter((g) => shown.has(g.instance));
    // ZHA's groups are made and changed from here (zhanet.js), with "Allow changes to ZHA" on.
    const zha = shown.has("zha"), zk = zha ? "_zha" : "", can = zha && zhaAllowed();
    const z2m = [...shown].find((bt) => canBindNet({ instance: bt }) && bt !== "zha");
    const z2mBar = z2m ? `<div class="card-actions"><button class="btn outlined" data-act="grp-new" data-instance="${esc(z2m)}">${ic("plus", "s18")}${th("zhanet.new")}</button>${groupTools(z2m)}</div>` : "";
    const bar = !zha ? z2mBar : can ? `<div class="card-actions"><button class="btn outlined" data-act="zgroup-new">${ic("plus", "s18")}${th("zhanet.new")}</button></div>` : zhaAllowRow("zhanet.groups_off");
    if (!groups.length) return bar ? `<div class="card">${emptyState("lightbulb", th("sub.empty_groups"), `<p>${th(`sub.empty_groups_text${zk}`)}</p>`)}${bar}</div>` : "";
    const iconOf = (g) => {
      const count = {};
      g.members.forEach((m) => { const d = state.byIeee.get(m.ieee); if (d) { const k = kindIcon(d); count[k] = (count[k] || 0) + 1; } });
      return Object.keys(count).sort((a, b) => count[b] - count[a])[0] || "lightbulb";
    };
    const chip = (ieee, color, text) => `<a href="#${esc(ieee)}" data-open="${esc(ieee)}"${color ? ` style="--c:${color}"` : ""}>${esc(text)}</a>`;
    const row = (g) => {
      const online = g.total - g.offline;
      const bad = g.offline > 0, left = g.left.length > 0;
      const facts = [g.total ? t("groups.online", { online, n: g.total }) : t("zhanet.no_members")];
      if (left) facts.push(g.left.length === 1 ? t("groups.left_one", { date: fmtDate(g.left[0].at, false) }) : t("groups.left_many", { n: g.left.length }));
      const tone = bad ? "var(--warning)" : left ? "var(--state-icon)" : "var(--success)";
      const pill = bad ? `<span class="badge warn">${th("groups.offline_n", { n: g.offline })}</span>` : left ? `<span class="badge info">${th("groups.check")}</span>` : "";
      const key = `${g.instance}:${g.id}`, open = state.openGroupHist.has(key), hist = g.history || [];
      if (!hist.length && g.since) facts.push(t("ghist.no_changes", { date: fmtDate(g.since, false) }));
      const histBtn = hist.length ? `<button class="btn" data-act="group-history" data-key="${esc(key)}" aria-expanded="${open}">${th(open ? "ghist.hide" : "ghist.show", { n: hist.length })}</button>` : "";
      const chips = g.members.map((m) => m.offline
        ? chip(m.ieee, "var(--error)", m.offline_seconds !== null && m.offline_seconds !== undefined ? t("groups.chip_offline", { name: m.name, duration: span(m.offline_seconds) }) : t("groups.chip_offline_now", { name: m.name }))
        : chip(m.ieee, null, m.name));
      const gone = g.left.map((m) => chip(m.ieee, "var(--disabled)", t("groups.chip_left", { name: m.name, date: fmtDate(m.at, false) })));
      const all = [...chips, ...gone].join("");
      // Every group starts closed and shows its members once opened. Zigbee2MQTT groups that can be changed get switching, scenes and settings too (groups.js).
      const on = state.openGrps.has(key), st = g.edit ? g.state?.state : null, lit = { ON: "gedit.is_on", OFF: "gedit.is_off", OPEN: "gedit.is_open", CLOSE: "gedit.is_closed" }[st];
      const line = [lit ? t(lit) : "", ...facts, g.edit && g.scenes.length ? t("gedit.n_scenes", { n: g.scenes.length }) : ""].filter(Boolean).join(" · ");
      const top = `<button type="button" class="app-head" data-act="grp-open" data-key="${esc(key)}" aria-expanded="${on}"><span class="state-ic" style="color:${tone}">${ic(iconOf(g))}</span>
          <span class="app-t"><span class="app-n">${esc(groupName(g.name, g.instance))}</span><span class="app-s">${esc(line)}</span>${g.options?.description ? `<span class="app-o">${esc(g.options.description)}</span>` : ""}</span>${pill}${ic("chevron-down")}</button>`;
      if (!on) return `<div class="app-one">${top}</div>`;
      const act = (a, text, cls) => `<button class="btn${cls}" data-act="${a}" data-group="${esc(g.id)}" data-name="${esc(g.name)}" aria-label="${esc(`${t(text)}: ${g.name}`)}">${th(text)}</button>`;
      const acts = g.instance === "zha" && can ? `<div class="grp-acts">${act("zgroup-edit", "zhanet.edit", " outlined")}${act("zgroup-delete", "zhanet.delete", "")}</div>` : "";
      const panel = g.edit ? groupPanel(g, all) : `<div class="grp-more"><div class="sub-h">${th("zhanet.members")}</div>${all ? `<div class="members">${all}</div>` : `<p class="muted">${th("zhanet.no_members")}</p>`}${acts}</div>`;
      return `<div class="app-one">${top}${panel}${histBtn ? `<div class="grp-hist">${histBtn}</div>` : ""}${open ? groupSteps(g) : ""}</div>`;
    };
    const problems = groups.filter((g) => g.offline || g.left.length).length;
    return `<div class="card"><div class="card-header">${ic("lightbulb")}<div><h2 class="ch">${th("groups.title")}</h2><small>${problems ? th(`groups.subtitle_problems${zk}`, { n: groups.length, bad: problems }) : th(`groups.subtitle${zk}`, { n: groups.length })}</small></div></div>
      ${groups.map(row).join("")}${bar}</div>`;
  };

  // Reliability by model (state.data.model_reliability): the user's own devices grouped by vendor + model, worst first.
  // Tapping a model searches the device list for it. One-device models are listed but never flagged.
  const MODELS_LIMIT = 8;
  const MODEL_SORTS = [["worst", "models.sort_worst"], ["devices", "models.sort_devices"], ["battery", "models.sort_battery"]];
  const num1 = (n) => fmtr("n1", (l) => new Intl.NumberFormat(l, { maximumFractionDigits: 1 })).format(n);
  const modelFlagged = (r) => r.devices > 1 && ((r.uptime_30d !== null && r.uptime_30d < 99) || (r.dropouts_per_month ?? 0) >= 2 || (r.interview_failures + r.repairs) / r.devices >= 1);
  const modelsCard = () => {
    if (state.modelsView === "age") return modelsTabs() + (agesCard() || subEmpty("zigbee", "ages"));
    const all = state.data.model_reliability || [];
    if (!all.length) return modelsTabs() + subEmpty("zigbee", "models");
    const by = state.modelsSort || "worst";
    const rows = by === "devices" ? [...all].sort((a, b) => b.devices - a.devices)
      : by === "battery" ? [...all].sort((a, b) => (a.battery_life_days ?? Infinity) - (b.battery_life_days ?? Infinity)) : all;
    const shown = state.modelsAll ? rows : rows.slice(0, MODELS_LIMIT);
    const facts = (r) => [
      t("models.devices", { n: r.devices }),
      r.uptime_30d !== null ? t("models.uptime", { n: num1(Math.floor(r.uptime_30d * 10) / 10) }) : null,
      r.dropouts_per_month === null ? null : r.dropouts_per_month ? t("models.dropouts", { n: num1(r.dropouts_per_month) }) : t("models.no_dropouts"),
      r.battery_life_days !== null ? `${t("models.battery", { n: r.battery_life_days })} (${t("models.changes", { n: r.battery_samples })})` : null,
      r.interview_failures ? t("models.interview_failures", { n: r.interview_failures }) : null,
      r.repairs ? t("models.repairs", { n: r.repairs }) : null,
    ].filter(Boolean).join(" · ");
    const row = (r) => {
      const name = [r.vendor, r.model].filter(Boolean).join(" ");
      const bad = modelFlagged(r);
      const d = state.byIeee.get(r.ieees[0]);
      return `<button type="button" class="row click open-btn" data-act="model-filter" data-q="${esc(name)}"><span class="state-ic" style="color:${bad ? "var(--warning)" : "var(--state-icon)"}">${ic(d ? kindIcon(d) : "zigbee")}</span>
        <span class="text"><span class="t1">${esc(name)}</span><span class="t2">${esc(facts(r))}</span></span>${bad ? `<span class="badge warn">${th("models.check")}</span>` : ""}</button>`;
    };
    const chips = MODEL_SORTS.map(([k, l]) => `<button class="chip" data-act="models-sort" data-v="${k}" aria-pressed="${by === k}">${ic("check", "s18")}${th(l)}</button>`).join("");
    return `${modelsTabs()}<div class="card"><div class="card-header">${ic("chip")}<div><h2 class="ch">${th("models.title")}</h2><small>${th("models.subtitle", { n: all.length })}</small></div></div>
      ${all.length > 1 ? `<div class="chips models-sort" role="group" aria-label="${esc(t("models.sort"))}">${chips}</div>` : ""}
      ${shown.map(row).join("")}
      <div class="models-note">${th("models.note")}</div>
      ${shown.length < rows.length ? `<div class="card-actions"><button class="btn" data-act="models-all">${th("models.show_all", { n: rows.length })}</button></div>` : ""}</div>`;
  };
  // ------------------------------------------------------------ running costs
  // state.data.running_costs: device prices from asset details, battery spend from recorded changes and
  // predictions, priced per type with Settings' battery prices. `currency` is the mark most device prices use.
  MDI.cash = "M3,6H21V18H3V6M12,9A3,3 0 0,1 15,12A3,3 0 0,1 12,15A3,3 0 0,1 9,12A3,3 0 0,1 12,9M7,8A2,2 0 0,1 5,10V14A2,2 0 0,1 7,16H17A2,2 0 0,1 19,14V10A2,2 0 0,1 17,8H7Z";
  const money = (n, mark = state.data.running_costs?.currency || "", digits = null) => {
    const v = intl((l) => new Intl.NumberFormat(l, digits || { minimumFractionDigits: n >= 100 ? 0 : 2, maximumFractionDigits: n >= 100 ? 0 : 2 }).format(n));
    return !mark ? v : mark.length === 1 ? `${mark}${v}` : `${v} ${mark}`;
  };
  const costsCard = () => {
    const c = state.data.running_costs;
    if (!c) return "";
    const all = visible().length;
    const cell = (label, value, note) => `<div><small>${th(label)}</small><b>${esc(value)}</b>${note ? `<small>${esc(note)}</small>` : ""}</div>`;
    const rows = c.models.map((m) => `<tr><td class="type">${esc(m.model || t("common.unknown"))}${m.type ? ` <span class="muted">(${esc(m.type)})</span>` : ""}</td><td class="num">${m.devices}</td><td class="num">${esc(num1(m.per_year))}</td><td class="num">${m.cost_year === null ? '<span class="muted">—</span>' : esc(money(m.cost_year))}</td></tr>`).join("");
    const notes = [
      th("costs.note_devices", { n: c.devices_priced, total: all }),
      c.unpriced.length ? th("costs.note_unpriced", { types: esc(listOf(c.unpriced)) }) : th("costs.note_prices"),
      c.unestimated ? th("costs.note_unestimated", { n: c.unestimated }) : "",
    ].filter(Boolean).map((x) => `<p>${x}</p>`).join("");
    // c.energy (energy_use.py): yearly kWh measured by metering plugs over the last 30 days, priced with
    // the energy_price setting. Measured rows first, then the ones still short of days. No guesses for the rest.
    const e = c.energy;
    const dash = '<span class="muted">—</span>';
    const kwh = (n) => t("costs.energy_kwh_year", { n: num1(n) });
    const eRows = !e ? "" : [
      ...e.rows.map((r) => `<tr><td class="type">${esc(r.name)}</td><td class="num">${esc(kwh(r.kwh_year))}</td><td class="num">${r.cost_year === null ? dash : esc(money(r.cost_year))}</td></tr>`),
      ...e.waiting.map((r) => `<tr><td class="type">${esc(r.name)}</td><td class="num muted">${th("costs.energy_waiting", { n: r.days, min: e.min_days })}</td><td class="num">${dash}</td></tr>`),
      e.rows.length > 1 ? `<tr><td class="type"><b>${th("costs.energy_total")}</b></td><td class="num"><b>${esc(kwh(e.kwh_year))}</b></td><td class="num">${e.cost_year === null ? dash : `<b>${esc(money(e.cost_year))}</b>`}</td></tr>` : "",
    ].join("");
    const eNotes = !e ? "" : [
      e.no_meter ? th("costs.energy_no_meter", { n: e.no_meter }) : "",
      eRows ? th(e.price ? "costs.energy_note_price" : "costs.energy_note_no_price", { price: esc(money(e.price)) }) : "",
    ].filter(Boolean).map((x) => `<p>${x}</p>`).join("");
    const energy = !e ? "" : `<div class="card-content"><b>${th("costs.energy_title")}</b><br><small class="muted">${th("costs.energy_subtitle")}</small></div>
      ${eRows ? `<div class="table-wrap"><table class="dt stock"><thead><tr><th scope="col">${th("costs.energy_col_device")}</th><th scope="col" class="num">${th("costs.energy_col_measured")}</th><th scope="col" class="num">${th("costs.energy_col_cost")}</th></tr></thead><tbody>${eRows}</tbody></table></div>` : `<div class="card-content muted">${th("costs.energy_none")}</div>`}
      ${eNotes ? `<div class="card-content muted costs-notes">${eNotes}</div>` : ""}`;
    return `<div class="card"><div class="card-header">${ic("cash")}<div><h2 class="ch">${th("costs.title")}</h2><small>${th("costs.subtitle")}</small></div></div>
      <div class="info-grid">
        ${cell("costs.devices", c.devices_priced ? money(c.devices_total) : "—", c.devices_priced ? t("costs.n_devices", { n: c.devices_priced }) : t("costs.no_prices"))}
        ${cell("costs.last_12m", money(c.battery_last_12m), t("costs.n_batteries", { n: c.battery_last_count }))}
        ${cell("costs.next_12m", money(c.battery_next_12m), t("costs.n_batteries", { n: Math.round(c.battery_next_count) }))}
      </div>
      ${rows ? `<div class="table-wrap"><table class="dt stock"><thead><tr><th scope="col">${th("costs.col_model")}</th><th scope="col" class="num">${th("costs.col_devices")}</th><th scope="col" class="num">${th("costs.col_per_year")}</th><th scope="col" class="num">${th("costs.col_cost_year")}</th></tr></thead><tbody>${rows}</tbody></table></div>` : `<div class="card-content muted">${th("costs.no_models")}</div>`}
      <div class="card-content muted costs-notes">${notes}</div>
      ${energy}
      <div class="card-actions"><button class="btn" data-act="battery-prices">${ic("pencil", "s18")}${th("costs.edit_prices")}</button></div></div>`;
  };
  // The reliability goals (goals.js, loaded on demand) share the Review section: first once there is one.
  const withGoals = (review) => {
    if (!partReady("goals")) { need("goals").then(() => { if (state.view === "upkeep" && state.sub.upkeep === "review") render(); }, () => {}); return review; }
    const card = goalsCard();
    return state.goals?.data?.goals.length ? card + review : review + card;
  };
  // ------------------------------------------------------------ review
  // Upkeep → Review: a month, three months or the year summed up. api/review?period=… (review.py) does the
  // sums; it is fetched when the view opens and kept for 5 minutes. Every device in it has a number `n`,
  // which stands in for its name ("Device 1") in the copied text and the PDF while "Hide device names" is on, as it
  // is until someone turns it off. The image shows models instead then.
  const RV_PERIODS = ["month", "quarter", "year"];
  const RV_KEEP_MS = 300000;
  const rvState = () => (state.rv ||= { period: RV_PERIODS.includes(store.get("z2mt.rvPeriod")) ? store.get("z2mt.rvPeriod") : "month", year: null, years: [], got: {}, anon: true, busy: null, error: null });
  // The picked period as the request's query: an earlier year (rv.year) has its own.
  const rvKey = (rv) => (rv.period === "year" && rv.year ? `year&year=${rv.year}` : rv.period);
  const rvLoad = async (key) => {
    const rv = rvState();
    if (rv.busy === key) return;
    rv.busy = key; rv.error = null;
    try { const r = await api(`api/review?period=${key}`); rv.got[key] = { at: Date.now(), r }; rv.years = r.years || []; } catch (err) { rv.error = err.message; }
    rv.busy = null;
    if (state.view === "upkeep" && state.sub.upkeep === "review") render();
  };
  const rvMonth = (iso, long = true) => intl((l) => new Date(`${iso.slice(0, 7)}-15T12:00:00`).toLocaleDateString(l, long ? { month: "long", year: "numeric" } : { month: "short" }));
  const rvPct = (v) => intl((l) => new Intl.NumberFormat(l, { maximumFractionDigits: v >= 99 && v < 100 ? 2 : 1 }).format(v));
  // A year that is still going says up to when, so it never reads as a whole one.
  const rvYear = (r) => (r.end.endsWith("-12-31") ? r.start.slice(0, 4) : t("review.year_so_far", { year: r.start.slice(0, 4), date: ageSince(r.end) }));
  const rvPeriodName = (r) => (r.period === "year" ? rvYear(r) : r.period === "month" ? rvMonth(r.start) : t("review.range", { from: rvMonth(r.start), to: rvMonth(r.end) }));
  // anon: false for the name, true for "Device 1", "model" for the model (the picture).
  const rvName = (d, anon) => (anon ? (anon === "model" && d.model) || t("review.device_n", { n: d.n }) : d.name);
  const rvDrops = (n) => (n ? t("review.dropouts", { n }) : t("review.no_dropouts"));
  // The tiles as [value, label, note]; a tile the data can't fill is left out. `cost` false leaves out money.
  const rvTiles = (r, cost = true) => {
    const out = [];
    if (r.online) out.push([`${rvPct(r.online.percent)} %`, t("review.online"), rvDrops(r.online.dropouts)]);
    out.push([String(r.devices.tracked), t("review.devices"), [r.devices.now === undefined ? null : t("review.devices_now", { n: r.devices.now }), t("review.devices_note", r.devices)].filter(Boolean).join(" · ")]);
    if (r.batteries) {
      const b = r.batteries;
      const types = b.types.map((x) => `${x.count} ${x.type || t("common.unknown")}`).join(", ");
      out.push([String(b.count), t("review.batteries"), !b.count ? t("review.none_changed") : [b.cost === null || !cost ? null : t("review.about", { cost: money(b.cost, b.currency) }), types].filter(Boolean).join(" · ")]);
    }
    // Both come from monthly totals that began with an update of Shepherd, so each says from when it counts.
    const counted = (x) => (x.since ? t("review.count_since", { date: ageSince(x.since) }) : "");
    if (r.messages) out.push([compactNum(r.messages.count), t("review.messages"), counted(r.messages)]);
    if (r.solved) out.push([compactNum(r.solved.count), t("review.solved"), counted(r.solved)]);
    return out;
  };
  const rvRankLine = (d) => [t("review.rank_row", { percent: rvPct(d.online) }), rvDrops(d.dropouts), d.batteries ? t("review.n_batteries", { n: d.batteries }) : null].filter(Boolean).join(" · ");
  // "What happened" as [icon, tone, title, text]; a row with nothing on record is left out.
  const rvHappened = (r, anon = false) => {
    const h = r.happened, m = r.models || { best: [], worst: [] }, out = [];
    const models = (list) => list.map((x) => `${x.model} (${rvPct(x.online)} %)`).join(", ");
    if (h.longest_outage) out.push(["alert-circle", "warn", t("review.longest_outage"), t(h.longest_outage.ongoing ? "review.outage_going" : "review.outage_done", { name: rvName(h.longest_outage, anon), duration: span(h.longest_outage.seconds), date: fmtDate(h.longest_outage.start, false) })]);
    if (h.months) out.push(["calendar-clock", "", t("review.months"), t("review.months_text", { best: rvMonth(h.months.best.month), best_percent: rvPct(h.months.best.online), worst: rvMonth(h.months.worst.month), worst_percent: rvPct(h.months.worst.online) })]);
    // The picture lists the models itself.
    if (anon !== "model" && m.best.length) out.push(["thumb-up-outline", "", t("review.models_best"), models(m.best)]);
    if (anon !== "model" && m.worst.length) out.push(["thumb-down-outline", "warn", t("review.models_worst"), models(m.worst)]);
    if (h.power_cuts) out.push(["power-plug", "warn", t("review.power_cuts", { n: h.power_cuts.count }), t("review.power_longest", { date: fmtDate(h.power_cuts.longest_start, false), duration: span(h.power_cuts.longest_seconds) })]);
    if (h.firmware) out.push(["update", "", t("review.firmware", { n: h.firmware.count }), t("review.firmware_devices", { n: h.firmware.devices })]);
    if (h.upgrades) out.push(["update", h.upgrades.worse ? "warn" : "", t("review.upgrades", { n: h.upgrades.count }), h.upgrades.worse ? t("review.upgrades_worse", { n: h.upgrades.worse }) : t(h.upgrades.judged ? "review.upgrades_fine" : "review.upgrades_unknown")]);
    if (h.longest_battery) out.push(["battery", "", t("review.longest_battery"), t(h.longest_battery.ongoing ? "review.longest_going" : "review.longest_done", { name: rvName(h.longest_battery, anon), days: h.longest_battery.days, type: h.longest_battery.type || t("review.battery_word") })]);
    if (h.hungriest) out.push(["battery-alert-variant-outline", "warn", t("review.hungriest"), t("review.hungriest_text", { name: rvName(h.hungriest, anon), days: h.hungriest.every_days })]);
    if (h.first_seen) out.push(["history", "", t("review.first_seen"), ageSince(h.first_seen)]);
    return out;
  };
  const rvSince = (r) => (r.since ? t("review.since", { date: ageSince(r.since) }) : "");
  const rvText = (r, anon) => {
    const rank = (list, key) => (list.length && anon !== "model" ? ["", t(key), ...list.map((d) => `- ${rvName(d, anon)}: ${rvRankLine(d)}`)] : []);
    const months = r.score?.months || [];
    return [
      t("review.text_title", { period: rvPeriodName(r) }), rvSince(r), "",
      ...rvTiles(r, anon !== "model").map(([value, label, note]) => `${label}: ${value}${note ? ` (${note})` : ""}`),
      ...(months.length ? ["", `${t("review.score_title")}: ${months.map((m) => `${rvMonth(m.month, false)} ${m.score}`).join(", ")}`] : []),
      ...rank(r.best, "review.best"), ...rank(r.worst, "review.worst"),
      ...(rvHappened(r, anon).length ? ["", t("review.happened"), ...rvHappened(r, anon).map(([, , title, text]) => `- ${title}. ${text}`)] : []),
    ].filter((line, i, all) => line !== "" || (i && all[i - 1] !== "")).join("\n").trim();
  };
  // One point per month, drawn like the other charts: the primary colour on divider-coloured grid lines.
  const rvMonthChart = (months) => {
    const W = 520, H = 190, x0 = 44, x1 = 496, y0 = 30, y1 = 140;
    const lo = Math.min(50, Math.floor(Math.min(...months.map((m) => m.score)) / 25) * 25);
    const sx = (i) => (months.length === 1 ? (x0 + x1) / 2 : x0 + (i / (months.length - 1)) * (x1 - x0));
    const sy = (v) => y1 - ((v - lo) / (100 - lo)) * (y1 - y0);
    const grid = [100, (100 + lo) / 2, lo].map((v) => `<line x1="30" x2="${W - 8}" y1="${sy(v)}" y2="${sy(v)}" stroke="var(--divider)"/><text x="24" y="${sy(v) + 4}" text-anchor="end">${Math.round(v)}</text>`).join("");
    const label = months.map((m) => t("review.score_value", { month: rvMonth(m.month), score: m.score })).join(", ");
    return `<svg class="rv-chart" viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(label)}">${grid}
      <polyline points="${months.map((m, i) => `${sx(i).toFixed(1)},${sy(m.score).toFixed(1)}`).join(" ")}" fill="none" stroke="var(--primary)" stroke-width="2.5" stroke-linejoin="round"/>
      ${months.map((m, i) => `<circle cx="${sx(i).toFixed(1)}" cy="${sy(m.score).toFixed(1)}" r="4" fill="var(--primary)"/><text class="v" x="${sx(i).toFixed(1)}" y="${(sy(m.score) - 10).toFixed(1)}" text-anchor="middle">${m.score}</text><text x="${sx(i).toFixed(1)}" y="${H - 14}" text-anchor="middle">${esc(rvMonth(m.month, false))}</text>`).join("")}</svg>`;
  };
  const rvScoreCard = (r) => {
    const s = r.score, byMonth = s && s.months.length >= 2;
    const chart = !s ? `<div class="card-content muted">${th("review.score_none")}</div>`
      : byMonth ? rvMonthChart(s.months)
      : sparkline(s.days.map(([day, v]) => [Date.parse(`${day}T12:00:00`) / 1000, v]), { min: 0, max: 100, hover: { key: "rv-score", value: (v) => t("mesh.chart_value", { score: Math.round(v) }) } });
    return `<div class="card"><div class="card-header">${ic("heart-pulse")}<div><h2 class="ch">${th(byMonth ? "review.score_title" : "review.score_days_title")}</h2><small>${th(byMonth ? "review.score_sub" : "review.score_days_sub")}</small></div></div>
      ${chart}${s?.since ? `<p class="tnote">${th("review.score_since", { date: esc(ageSince(s.since)) })}</p>` : ""}</div>`;
  };
  const rvRow = (icon, tone, title, text) => `<div class="row"><span class="state-ic ${tone}">${ic(icon)}</span><div class="text"><div class="t1">${esc(title)}</div><div class="t2">${esc(text)}</div></div></div>`;
  const rvRankCard = (r) => {
    const rows = [...r.best.map((d) => rvRow("thumb-up-outline", "", d.name, rvRankLine(d))), ...r.worst.map((d) => rvRow("thumb-down-outline", d.online < 95 ? "bad" : "warn", d.name, rvRankLine(d)))].join("");
    return `<div class="card"><div class="card-header">${ic("thumbs-up-down-outline")}<div><h2 class="ch">${th("review.rank_title")}</h2><small>${th("review.rank_sub", { n: r.rank_days })}</small></div></div>
      ${rows || `<div class="card-content muted">${th("review.rank_none")}</div>`}${rows && !r.worst.length ? `<p class="tnote">${th("review.rank_all_good")}</p>` : ""}</div>`;
  };
  const reviewCard = () => {
    const rv = rvState(), key = rvKey(rv), got = rv.got[key];
    // After an error nothing is fetched again until a period is picked, or every redraw would ask again.
    if ((!got || Date.now() - got.at > RV_KEEP_MS) && !rv.error) rvLoad(key);
    const r = got?.r;
    // The earlier years with history come after "This year".
    const pick = (p, year, label) => `<button class="chip" data-act="rv-period" data-period="${p}"${year ? ` data-year="${esc(year)}"` : ""} aria-pressed="${rv.period === p && (p !== "year" || (rv.year || "") === year)}">${ic("check", "s18")}${label}</button>`;
    const picks = `<div class="tools rv-bar"><div class="chips rv-periods" role="group" aria-label="${esc(t("review.period"))}">${RV_PERIODS.map((p) => pick(p, "", th(`review.period.${p}`))).join("")}${rv.years.slice(1).map((y) => pick("year", String(y), esc(String(y)))).join("")}</div>
      ${r?.enough ? `<div class="rv-share"><button class="chip" data-act="rv-anon" aria-pressed="${rv.anon}" title="${esc(t("review.hide_names_hint"))}">${ic("check", "s18")}${th("review.hide_names")}</button><button class="btn outlined" data-act="rv-copy">${ic("content-copy", "s18")}${th("review.copy")}</button><button class="btn outlined" data-act="rv-image">${ic("download", "s18")}${th("review.image")}</button><button class="btn outlined" data-act="rv-pdf" title="${esc(t("review.pdf_hint"))}" aria-description="${esc(t("review.pdf_hint"))}">${ic("printer", "s18")}${th("review.pdf")}</button></div>` : ""}</div>`;
    if (!r) return `${picks}<div class="card">${rv.error ? emptyState("alert-circle", esc(rv.error), "") : emptyState("history", th("review.loading"), "")}</div>`;
    if (!r.enough) return `${picks}<div class="card">${emptyState("history", th("review.short_title"), `<p>${th("review.short_text", { n: r.min_days, days: esc(t("unit.days", { n: r.days })) })}</p>`)}</div>`;
    const happened = rvHappened(r).map((x) => rvRow(...x)).join("");
    return `${picks}<p class="rv-period"><b>${esc(rvPeriodName(r))}</b>${r.since ? ` <span class="muted">${esc(rvSince(r))}</span>` : ""}</p>
      <div class="rv-tiles">${rvTiles(r).map(([value, label, note]) => `<div class="card"><b>${esc(value)}</b><span>${esc(label)}</span><small>${esc(note)}</small></div>`).join("")}</div>
      <div class="rv-two">${rvScoreCard(r)}${rvRankCard(r)}</div>
      <div class="card"><div class="card-header">${ic("history")}<div><h2 class="ch">${th("review.happened")}</h2></div></div>
        ${happened || `<div class="card-content muted">${th("review.happened_none")}</div>`}${r.log_since ? `<p class="tnote">${th("review.log_since", { date: esc(ageSince(r.log_since)) })}</p>` : ""}</div>`;
  };
  // Text as at most `max` lines of `width`, broken between words (inside one only when it is wider than a
  // line on its own). What doesn't fit ends in an ellipsis, so no language can run out of its box.
  const rvLines = (measure, text, width, max) => {
    const cut = (s) => { let n = s.length; while (n > 1 && measure(s.slice(0, n)) > width) n--; return n; };
    const lines = [];
    let rest = String(text).trim();
    while (rest && lines.length < max) {
      let n = rest.length;
      if (measure(rest) > width) {
        n = cut(rest);
        const space = rest.lastIndexOf(" ", n);
        if (space > 0) n = space;
      }
      lines.push(rest.slice(0, n).trimEnd());
      rest = rest.slice(n).trimStart();
    }
    if (rest) {
      let last = lines[max - 1];
      while (last.length > 1 && measure(`${last}…`) > width) last = last.slice(0, -1);
      lines[max - 1] = `${last.trimEnd()}…`;
    }
    return lines;
  };
  // The review as a picture for sharing: title, period, the tiles, the ranked models and what happened, drawn
  // by hand in the colours of the theme in use. With `anon` it has models and counts only: no device names,
  // and never a network's name or what the batteries cost.
  const rvCanvas = (r, anon) => {
    const css = getComputedStyle(document.documentElement), col = (name, fallback) => css.getPropertyValue(name).trim() || fallback;
    const C = { bg: col("--card", "#fff"), text: col("--text", "#212121"), sub: col("--text-2", "#727272"), line: col("--divider", "#e0e0e0"), primary: col("--primary", "#03a9f4") };
    const family = getComputedStyle(document.body).fontFamily || "sans-serif";
    const mode = anon ? "model" : false, m = r.models || { best: [], worst: [] };
    const modelLine = (x) => [t("review.rank_row", { percent: rvPct(x.online) }), t("review.n_devices", { n: x.devices }), rvDrops(x.dropouts)].join(" · ");
    const lists = (anon ? [["review.models_best", m.best.map((x) => [x.model, modelLine(x)])], ["review.models_worst", m.worst.map((x) => [x.model, modelLine(x)])]]
      : [["review.best", r.best.map((d) => [d.name, rvRankLine(d)])], ["review.worst", r.worst.map((d) => [d.name, rvRankLine(d)])]]).filter(([, list]) => list.length);
    const tiles = rvTiles(r, false), facts = rvHappened(r, mode).map(([, , title, text]) => [title, text]);
    const W = 1200, P = 48, GAP = 24, cols = tiles.length === 4 ? 2 : Math.min(3, tiles.length), half = (W - P * 2 - GAP) / 2;
    const canvas = document.createElement("canvas"), g = canvas.getContext("2d");
    if (!g) return null;
    // Runs twice: once to find the height, then to draw. Every block returns how high it is.
    const paint = (draw) => {
      const put = (text, x, y, width, px, color, { max = 1, weight = 400, shrink = false } = {}) => {
        const font = (size) => { g.font = `${weight} ${size}px ${family}`; };
        font(px);
        if (shrink) while (px > 20 && g.measureText(String(text)).width > width) font(px -= 2);
        const lines = rvLines((s) => g.measureText(s).width, text, width, max);
        g.fillStyle = color;
        if (draw) lines.forEach((line, i) => g.fillText(line, x, y + Math.round(px * (0.95 + i * 1.3))));
        return Math.round(lines.length * px * 1.3);
      };
      // Rows of blocks side by side, each row as high as its highest block. The first pass over a row only measures.
      const grid = (items, n, width, gap, block) => {
        for (let i = 0; i < items.length; i += n) {
          const row = items.slice(i, i + n), high = Math.max(...row.map((item, k) => block(item, P + k * (width + GAP), y, 0)));
          if (draw) row.forEach((item, k) => block(item, P + k * (width + GAP), y, high));
          y += high + gap;
        }
      };
      let y = 44;
      g.textBaseline = "alphabetic";
      if (draw) { g.fillStyle = C.bg; g.fillRect(0, 0, W, canvas.height); g.fillStyle = C.primary; g.fillRect(0, 0, W, 10); }
      y += put(t("review.image_title"), P, y, W - P * 2, 44, C.text, { weight: 500, shrink: true });
      y += put(rvPeriodName(r), P, y, W - P * 2, 28, C.sub, { max: 2 });
      if (r.since) y += 4 + put(rvSince(r), P, y + 4, W - P * 2, 22, C.sub, { max: 2 });
      y += 24;
      const tw = (W - P * 2 - GAP * (cols - 1)) / cols;
      grid(tiles, cols, tw, GAP, ([value, label, note], x, top, high) => {
        const was = draw; draw = was && high > 0;
        if (draw) { g.strokeStyle = C.line; g.lineWidth = 2; g.beginPath(); g.roundRect ? g.roundRect(x, top, tw, high, 16) : g.rect(x, top, tw, high); g.stroke(); }
        let h = 20;
        h += put(value, x + 24, top + h, tw - 48, 52, C.text, { shrink: true });
        h += put(label, x + 24, top + h, tw - 48, 24, C.text, { max: 2, weight: 500 });
        if (note) h += 4 + put(note, x + 24, top + h + 4, tw - 48, 20, C.sub, { max: 3 });
        draw = was;
        return h + 18;
      });
      const rows = ([title, text], x, top, high) => {
        const was = draw; draw = was && high > 0;
        if (draw) { g.fillStyle = C.line; g.fillRect(x, top, half, 2); }
        let h = 12;
        h += put(title, x, top + h, half, 24, C.text, { max: 2 });
        h += put(text, x, top + h, half, 20, C.sub, { max: 3 });
        draw = was;
        return h + 10;
      };
      if (lists.length) {
        y += 12;
        y += 12 + Math.max(...lists.map(([key], i) => put(t(key), P + i * (half + GAP), y, half, 28, C.text, { weight: 500, max: 2 })));
        const longest = Math.max(...lists.map(([, list]) => list.length));
        for (let n = 0; n < longest; n++) {
          const row = lists.map(([, list], i) => [list[n], P + i * (half + GAP)]).filter(([item]) => item);
          const high = Math.max(...row.map(([item, x]) => rows(item, x, y, 0)));
          if (draw) row.forEach(([item, x]) => rows(item, x, y, high));
          y += high;
        }
      }
      if (facts.length) {
        y += 24;
        y += 12 + put(t("review.happened"), P, y, W - P * 2, 28, C.text, { weight: 500 });
        grid(facts, 2, half, 0, rows);
      }
      y += 20;
      if (r.log_since) y += 6 + put(t("review.log_since", { date: ageSince(r.log_since) }), P, y, W - P * 2, 18, C.sub, { max: 3 });
      y += put(t("review.image_foot"), P, y, W - P * 2, 20, C.sub);
      return y + 24;
    };
    canvas.width = W; canvas.height = 100;
    canvas.height = paint(false);
    paint(true);
    return canvas;
  };
  const rvImage = async () => {
    const rv = rvState(), r = rv.got[rvKey(rv)]?.r;
    if (!r?.enough) return;
    try { await document.fonts?.load?.('500 44px "Roboto"'); } catch (e) { /* the system font does */ }
    let url = "";
    try { url = rvCanvas(r, rv.anon)?.toDataURL("image/png") || ""; } catch (e) { url = ""; }
    if (!url.startsWith("data:image/png")) { snack(t("review.image_failed"), ERR_MS); return; }
    // The picture is shown first: a phone app that can't download a file can still save it by pressing on it.
    const ok = await confirmDialog({ title: t("review.image"), ok: t("review.download"), filled: true,
      html: `<img class="rv-img" src="${url}" alt="${esc(rvText(r, rv.anon ? "model" : false))}"><p>${th(rv.anon ? "review.image_private" : "review.image_names")}</p><p class="muted">${th("review.image_hint")}</p>` });
    if (!ok) return;
    const a = document.createElement("a");
    a.href = url; a.download = `shepherd-review-${r.start}-${r.end}.png`;
    document.body.append(a); a.click(); a.remove();
  };
  // Everything that prints goes through the one #printSheet (index.html): the labels and the review. The
  // sheet is filled, printed and emptied again on afterprint, so one print never leaves its content for the next.
  // `page` is the @page rule for this print. A webview whose print() is missing, throws or does nothing (it never
  // fires beforeprint) gets the sheet emptied and `failed` called.
  const PRINT_WAIT_MS = 1500;
  const printOut = ({ cls, html, page, failed }) => {
    const sheet = $("#printSheet");
    state.printDone?.();
    sheet.className = cls; sheet.hidden = false; sheet.innerHTML = html;
    let style = $("#printPage");
    if (!style) { style = document.createElement("style"); style.id = "printPage"; document.head.append(style); }
    style.textContent = `@media print { @page { ${page} } }`;
    document.body.classList.add("printing-labels");
    let began = false;
    const begin = () => { began = true; };
    const done = () => {
      document.body.classList.remove("printing-labels");
      sheet.innerHTML = ""; sheet.className = ""; sheet.hidden = true;
      window.removeEventListener("beforeprint", begin); window.removeEventListener("afterprint", done);
      if (state.printDone === done) state.printDone = null;
    };
    state.printDone = done;
    window.addEventListener("beforeprint", begin); window.addEventListener("afterprint", done);
    let ok = typeof window.print === "function";
    if (ok) { try { window.print(); } catch (e) { ok = false; } }
    if (!ok) { done(); failed?.(); return; }
    setTimeout(() => { if (!began && state.printDone === done) { done(); failed?.(); } }, PRINT_WAIT_MS);
  };
  // The review as one A4 page for "Save PDF": plain HTML with no controls, styled by `#printSheet.review` in
  // app.css. It shows what the screen shows, with the same rows (review.py caps the ranked lists). `networks`
  // are the names of the networks counted and `made` the date for the foot.
  const rvPrintHtml = (r, anon, networks, made) => {
    const table = (head, rows) => `<table><thead><tr>${head.map((h, i) => `<th scope="col"${i ? ' class="n"' : ""}>${esc(h)}</th>`).join("")}</tr></thead><tbody>${rows.map((row) => `<tr>${row.map((c, i) => `<td${i ? ' class="n"' : ""}>${esc(c)}</td>`).join("")}</tr>`).join("")}</tbody></table>`;
    const part = (title, body, note = "") => `<section><h2>${esc(title)}</h2>${body}${note ? `<p class="note">${esc(note)}</p>` : ""}</section>`;
    const months = r.score?.months || [], b = r.batteries, happened = rvHappened(r, anon);
    const rank = (key, list) => (list.length ? part(t(key), table([t("review.pdf_device"), t("review.pdf_online"), t("review.pdf_dropouts"), t("review.pdf_batteries")], list.map((d) => [rvName(d, anon), `${rvPct(d.online)} %`, d.dropouts, d.batteries || 0]))) : "");
    const changes = [[t("review.pdf_added"), r.devices.added], [t("review.pdf_removed"), r.devices.removed], [t("review.pdf_replaced"), r.devices.replaced],
      ...(b ? [...b.types.map((x) => [t("review.pdf_battery_type", { type: x.type || t("common.unknown") }), x.count]), ...(b.count && b.cost !== null ? [[t("review.pdf_battery_cost"), money(b.cost, b.currency)]] : [])] : [])];
    return `<div class="rvp">
      <header><h1>${esc(t("review.text_title", { period: rvPeriodName(r) }))}</h1>
        ${networks.length ? `<p>${esc(t("review.pdf_networks", { names: networks.join(", ") }))}</p>` : ""}${r.since ? `<p>${esc(rvSince(r))}</p>` : ""}</header>
      <div class="rvp-tiles">${rvTiles(r).map(([value, label, note]) => `<div><b>${esc(value)}</b><span>${esc(label)}</span><small>${esc(note)}</small></div>`).join("")}</div>
      <div class="rvp-two">${part(t("review.score_title"), months.length ? table([t("review.pdf_month"), t("review.pdf_score")], months.map((m) => [rvMonth(m.month), m.score])) : `<p>${esc(t("review.score_none"))}</p>`, r.score?.since ? t("review.score_since", { date: ageSince(r.score.since) }) : "")}
      ${part(t("review.pdf_changes"), table([t("review.pdf_change"), t("review.pdf_count")], changes))}</div>
      ${r.best.length || r.worst.length ? `<div class="rvp-two">${rank("review.best", r.best)}${rank("review.worst", r.worst)}</div>` : part(t("review.rank_title"), `<p>${esc(t("review.rank_none"))}</p>`)}
      ${part(t("review.happened"), happened.length ? `<table><tbody>${happened.map(([, , title, text]) => `<tr><td>${esc(title)}</td><td>${esc(text)}</td></tr>`).join("")}</tbody></table>` : `<p>${esc(t("review.happened_none"))}</p>`, r.log_since ? t("review.log_since", { date: ageSince(r.log_since) }) : "")}
      <footer>${esc(t("review.pdf_made", { date: intl((l) => made.toLocaleDateString(l, { day: "numeric", month: "long", year: "numeric" })) }))}</footer></div>`;
  };
  const rvPdf = async () => {
    const rv = rvState(), r = rv.got[rvKey(rv)]?.r;
    if (!r?.enough) return;
    try { await Promise.all([400, 500].map((w) => document.fonts?.load?.(`${w} 12px "Roboto"`))); } catch (e) { /* the print falls back to a system font */ }
    const networks = [...new Set([...state.byIeee.values()].map((d) => d.instance).filter(Boolean))].map(netLabel);
    printOut({ cls: "review", html: rvPrintHtml(r, rv.anon, networks, new Date()), page: "size: A4 portrait; margin: 14mm;", failed: () => snack(t("review.pdf_unavailable"), ERR_MS) });
  };
  // ------------------------------------------------------------ community ratings
  // What other Shepherd users think of each model (state.data.community: the models on this install's
  // networks; api/community: every rated model, fetched for the Health card's "Browse all").
  // Sharing builds a pre-filled GitHub issue in the app (api/community/report); nothing is posted from here.
  const CM_GOOD = ["pairs_easily", "stable", "long_battery", "fast_response", "good_router", "accurate"];
  const CM_BAD = ["hard_to_pair", "drops_off", "eats_batteries", "slow_response", "poor_router", "inaccurate", "needs_ota"];
  const CM_VERDICTS = ["recommend", "ok", "avoid"];
  const CM_ORDER = { avoid: 0, mixed: 1, recommended: 2 };
  const cmEntry = (d) => (d.community_key && state.data.community?.models?.[d.community_key]) || null;
  const cmTone = (v) => (v === "recommended" ? "var(--success)" : v === "avoid" ? "var(--error)" : v === "mixed" ? "var(--warning)" : "var(--text-2)");
  const cmIcon = (v) => (v === "recommended" ? "thumb-up-outline" : v === "avoid" ? "thumb-down-outline" : v === "mixed" ? "thumbs-up-down-outline" : "account-group-outline");
  const cmVerdict = (m) => (m.verdict ? t(`community.verdict.${m.verdict}`) : t("community.too_few"));
  const cmName = (m) => [m.vendor, m.model].filter(Boolean).join(" ");
  const cmIssues = (m) => `${REPO}/issues?q=${encodeURIComponent(`label:rating "${m.model}"`)}`;
  const cmTopTags = (m, n = 2) => Object.keys(m.tags || {}).slice(0, n).map((k) => t(`community.tag.${k}`));
  // Models on this install's networks that nobody has rated yet, most devices first: the "Rate your devices" list.
  const cmUnrated = () => {
    const by = new Map();
    state.data.devices.filter((x) => x.status === "active" && !x.frozen && x.type !== "Coordinator" && (x.model || x.model_id) && !x.community_key).forEach((x) => {
      const name = [x.vendor || x.manufacturer, x.model || x.model_id].filter(Boolean).join(" ");
      if (!by.has(name)) by.set(name, []);
      by.get(name).push(x.ieee);
    });
    return [...by.entries()].map(([name, ieees]) => ({ name, ieees })).sort((a, b) => b.ieees.length - a.ieees.length || a.name.localeCompare(b.name));
  };
  const cmOwn = (d) => (state.data.model_reliability || []).find((r) => (r.ieees || []).includes(d.ieee)) || null;
  const tabCommunity = (d) => {
    if (!d.model && !d.model_id) return `<div class="card-content">${emptyState("account-group-outline", th("community.no_model"), th("community.no_model_text"))}</div>`;
    const m = cmEntry(d), c = state.data.community || {};
    const name = [d.vendor || d.manufacturer, d.model || d.model_id].filter(Boolean).join(" ");
    const own = cmOwn(d), mt = d.metrics || {};
    const hero = m
      ? `<div class="cm-verdict" style="--c:${cmTone(m.verdict)}"><span class="cm-badge">${ic(cmIcon(m.verdict))}</span><div><b>${esc(cmVerdict(m))}</b><div class="t2">${esc(cmName(m))} · ${th("community.reports", { n: m.reports })}</div></div></div>
        <div class="cm-bar" role="img" aria-label="${esc(CM_VERDICTS.map((v) => `${t(`community.choice.${v}`)} ${m.counts?.[v] || 0}`).join(", "))}">${CM_VERDICTS.map((v) => `<span style="width:${((m.counts?.[v] || 0) / Math.max(1, m.reports)) * 100}%"></span>`).join("")}</div>
        <div class="cm-legend">${CM_VERDICTS.map((v, i) => `<span><i style="--c:${["var(--success)", "var(--warning)", "var(--error)"][i]}"></i>${th(`community.choice.${v}`)} ${m.counts?.[v] || 0}</span>`).join("")}</div>`
      : `<div class="cm-verdict" style="--c:var(--text-2)"><span class="cm-badge">${ic("account-group-outline")}</span><div><b>${th("community.not_rated")}</b><div class="t2">${esc(name)} · ${th("community.not_rated_text")}</div></div></div>`;
    const st = m?.stats || {};
    const yours = (v) => (v === null || v === undefined ? "" : ` · ${t("community.yours", { v })}`);
    const stats = m && st.samples
      ? `<div class="sub-h">${th("community.measured", { n: st.samples })}</div>${kv([
        [th("community.stat.uptime"), st.uptime !== null ? `${num1(Math.floor(st.uptime * 10) / 10)} %${yours(own?.uptime_30d !== null && own?.uptime_30d !== undefined ? `${num1(Math.floor(own.uptime_30d * 10) / 10)} %` : null)}` : null],
        [th("community.stat.dropouts"), st.dropouts_per_month !== null ? `${num1(st.dropouts_per_month)}${yours(own?.dropouts_per_month ?? null)}` : null],
        [th("community.stat.lqi"), st.lqi !== null ? `${Math.round(st.lqi)}${yours(typeof mt.lqi_24h === "number" ? Math.round(mt.lqi_24h) : null)}` : null],
        [th("community.stat.battery"), st.battery_months !== null ? `${t("community.months", { n: num1(st.battery_months) })}${yours(own?.battery_life_days ? t("community.months", { n: num1(own.battery_life_days / 30.44) }) : null)}` : null],
      ])}`
      : "";
    const fw = m?.best_firmware ? kv([[th("community.best_firmware"), `${m.best_firmware}${yours(d.software_build_id || null)}`]]) : "";
    const tags = m && Object.keys(m.tags || {}).length
      ? `<div class="sub-h">${th("community.people_say")}</div><div class="cm-tags">${Object.entries(m.tags).map(([k, n]) => `<span class="cm-tag${CM_BAD.includes(k) ? " bad" : ""}">${th(`community.tag.${k}`)} ${n}</span>`).join("")}</div>`
      : "";
    const quotes = (m?.comments || []).map((q) => `<div class="cm-quote">${esc(q.text)}<small>${esc([t(`community.choice.${q.verdict}`), q.firmware ? t("community.firmware", { v: q.firmware }) : null, q.adapter, q.date ? fmtDate(`${q.date}T12:00:00`, false) : null].filter(Boolean).join(" · "))}</small></div>`).join("");
    const sharing = state.share?.ieee === d.ieee;
    return `${hero}${stats}${fw}${tags}${quotes}${fwCommunity(d)}
      <div class="row-actions" style="padding-top:12px">${m ? `<a class="btn" href="${esc(cmIssues(m))}" target="_blank" rel="noopener">${ic("open-in-new", "s18")}${th("community.see_all")}</a>` : ""}<span class="spacer"></span>${sharing ? "" : `<button class="btn filled" data-act="cm-share">${th("community.share")}</button>`}</div>
      ${sharing ? cmShareForm(d) : ""}
      <p class="cm-note">${th(c.updated ? "community.updated" : "community.updated_never", { date: esc(c.updated ? fmtDate(c.updated, false) : "") })}${c.fetch === false ? ` ${th("community.fetch_off")}` : ""}</p>`;
  };
  const cmShareForm = (d) => {
    const sh = state.share, r = sh.result;
    const verdicts = CM_VERDICTS.map((v) => `<button type="button" class="chip" data-act="cm-verdict" data-v="${v}" aria-pressed="${sh.verdict === v}">${ic("check", "s18")}${th(`community.choice.${v}`)}</button>`).join("");
    const tags = [...CM_GOOD, ...CM_BAD].map((k) => `<button type="button" class="chip" data-act="cm-tag" data-v="${k}" aria-pressed="${sh.tags.includes(k)}">${ic("check", "s18")}${th(`community.tag.${k}`)}</button>`).join("");
    const ready = r && !r.problems.length;
    return `<div class="cm-share" role="group" aria-labelledby="cmShareTitle">
      <div class="sub-h" id="cmShareTitle">${th("community.would_you")}</div>
      <div class="chips" role="group" aria-label="${esc(t("community.would_you"))}">${verdicts}</div>
      <div class="sub-h">${th("community.tags")} <span class="muted">${th("community.tags_hint")}</span></div>
      <div class="chips" role="group" aria-label="${esc(t("community.tags"))}">${tags}</div>
      <div class="sub-h"><label for="cmComment">${th("community.comment")}</label> <span class="muted">${th("community.comment_hint")}</span></div>
      <textarea class="field" id="cmComment" maxlength="500" placeholder="${esc(t("community.comment_placeholder"))}">${esc(sh.comment)}</textarea>
      <div class="set-row"><div class="text"><div class="t1">${th("community.attach")}</div><div class="t2">${th("community.attach_desc")}</div></div>
        <div class="ctl"><label class="switch"><input type="checkbox" id="cmStats" ${sh.stats ? "checked" : ""} aria-label="${esc(t("community.attach"))}"><span class="track"></span><span class="thumb"></span></label></div></div>
      <div class="sub-h">${th("community.preview")}</div>
      <pre id="cmPreview" aria-live="polite">${esc(r ? cmPreviewText(r) : t("common.loading"))}</pre>
      <div class="row-actions"><button class="btn" data-act="cm-cancel">${th("common.cancel")}</button>
        <button class="btn" id="cmCopy" data-act="cm-copy" ${ready ? "" : "disabled"}>${ic("content-copy", "s18")}${th("community.copy")}</button>
        <a class="btn filled" id="cmGo" href="${esc(ready ? r.url : "#")}" target="_blank" rel="noopener" aria-disabled="${!ready}">${ic("open-in-new", "s18")}${th("community.continue")}</a></div>
      <p class="cm-note" style="padding:0">${th(r && r.problems.length ? "community.pick_verdict" : "community.github_note")}</p>
      <p class="cm-tip muted" style="padding:4px 0 0">${th("community.copy_note")}</p>
    </div>`;
  };
  const cmPreviewText = (r) => (r.comment ? `${r.text}\n\n${t("community.comment")}:\n${r.comment}` : r.text);
  // Laid out like the issue form's own body, so a pasted copy reads the same as a pre-filled one.
  const cmIssueBody = (r) => `### Report\n\n\`\`\`yaml\n${r.text}\n\`\`\`\n\n### Comment\n\n${r.comment || "_No response_"}\n`;
  let cmTimer = null, cmSeq = 0;
  const cmRefresh = async () => {
    const sh = state.share;
    if (!sh) return;
    const seq = ++cmSeq;
    try {
      const r = await api("api/community/report", { ieee: sh.ieee, choice: { verdict: sh.verdict, tags: sh.tags, comment: sh.comment, stats: sh.stats } });
      if (seq !== cmSeq || state.share !== sh) return;
      sh.result = r;
      const pre = document.getElementById("cmPreview"), go = document.getElementById("cmGo");
      if (pre) pre.textContent = cmPreviewText(r);
      if (go) { const ok = !r.problems.length; go.href = ok ? r.url : "#"; go.setAttribute("aria-disabled", String(!ok)); }
      const copy = document.getElementById("cmCopy");
      if (copy) copy.disabled = !!r.problems.length;
      const note = go?.closest(".cm-share")?.querySelector(":scope > .cm-note");
      if (note) note.textContent = t(r.problems.length ? "community.pick_verdict" : "community.github_note");
    } catch (err) { if (seq === cmSeq) snack(err.message, ERR_MS); }
  };
  document.addEventListener("input", (e) => {
    if (e.target.id !== "cmComment" || !state.share) return;
    state.share.comment = e.target.value;
    clearTimeout(cmTimer); cmTimer = setTimeout(cmRefresh, 300);
  });
  document.addEventListener("change", (e) => {
    if (e.target.id !== "cmStats" || !state.share) return;
    state.share.stats = e.target.checked; cmRefresh();
  });
  document.addEventListener("click", (e) => {
    const go = e.target.closest("#cmGo");
    if (!go) return;
    if (go.getAttribute("aria-disabled") === "true") { e.preventDefault(); return; }
    // The link opens GitHub in a new tab; the form closes here, and the report counts once it's submitted there.
    setTimeout(() => { state.share = null; renderMore(true); snack(t("community.opened"), 5000); }, 0);
  });
  // Should I buy it?: the search lives in a dialog (advice.js, loaded on demand).
  const adviceCard = () => `<div class="card"><div class="card-header">${ic("magnify")}<div><h2 class="ch">${th("buy.title")}</h2><small>${th("buy.card")}</small></div></div><div class="row-actions"><button class="btn outlined" data-act="advice-open">${th("buy.open")}</button></div></div>`;
  // ------------------------------------------------------------ community firmware reports
  // What others say of the update waiting for a device, and of the one it got last (state.data.community.firmware,
  // firmware_reports.py). Only counts: how many it worked for, and how many it broke something for.
  const FW_FAULTS = ["drops_off", "stopped_working", "lost_feature", "wrong_readings", "slow_response", "battery_drain", "lost_settings"];
  const fwOffered = (d) => state.data.community?.firmware?.offered?.[d?.ieee] || null;
  const fwInstalled = (d) => state.data.community?.firmware?.installed?.[d?.ieee] || null;
  const fwName = (f) => (f.build && f.build !== f.version ? `${f.version} (${f.build})` : f.version);
  const fwFaults = (f) => Object.entries(f.faults || {}).filter(([k]) => FW_FAULTS.includes(k)).map(([k, n]) => `${t(`fwreport.fault.${k}`)} (${n})`).join(", ");
  const fwSaid = (f) => (f ? `<div class="fw-said"><b>${th("fwreport.others")}</b> ${th("fwreport.counts", { worked: f.worked, broke: f.broke })}${fwFaults(f) ? ` · ${esc(fwFaults(f))}` : ""}</div>` : "");
  const fwReportBtn = (d) => `<button class="btn" data-act="fwrep-open" data-ieee="${esc(d.ieee)}">${th("fwreport.open")}</button>`;
  // The Community tab of a device that Shepherd saw updated: how that went for others, and the way to say how it went here.
  const fwCommunity = (d) => {
    const f = fwInstalled(d);
    return f ? `<div class="sub-h">${th("fwreport.last", { version: esc(fwName(f)) })}</div><div class="cm-note">${f.said ? fwSaid(f.said) : th("fwreport.none")}</div><div class="row-actions">${fwReportBtn(d)}</div>` : "";
  };
  // The updates in a history list that can be reported on: each device's last one, once per model and version.
  const fwReportable = (history) => {
    const seen = new Set(), out = new Set();
    for (const h of history) {
      const d = state.byIeee.get(h.ieee), f = fwInstalled(d);
      if (!f || h.result !== "ok" || String(h.to) !== f.version) continue;
      const key = [d.vendor || d.manufacturer, d.model || d.model_id, f.version].join("|");
      if (!seen.has(key)) { seen.add(key); out.add(h); }
    }
    return out;
  };
  // Health card: models on this install's networks first, worst first; "Browse all" adds every rated model.
  const CM_LIMIT = 50;
  const communityCard = () => {
    const c = state.data.community;
    if (!c) return "";
    const owned = Object.values(c.models || {}).sort((a, b) => (CM_ORDER[a.verdict] ?? 3) - (CM_ORDER[b.verdict] ?? 3) || b.reports - a.reports || cmName(a).localeCompare(cmName(b)));
    const row = (m, mine) => {
      const facts = [cmVerdict(m), t("community.reports", { n: m.reports }), ...cmTopTags(m)].join(" · ");
      const inner = `<span class="state-ic" style="color:${cmTone(m.verdict)}">${ic(cmIcon(m.verdict))}</span><span class="text"><span class="t1">${esc(cmName(m))}</span><span class="t2">${esc(facts)}</span></span>`;
      return mine
        ? `<button type="button" class="row click open-btn" data-act="cm-open" data-ieee="${esc(m.ieees[0])}">${inner}<span class="badge">${th("community.you_have", { n: m.ieees.length })}</span></button>`
        : `<a class="row click open-btn cm-row" href="${esc(cmIssues(m))}" target="_blank" rel="noopener">${inner}</a>`;
    };
    let rest = "";
    if (state.cmAll) {
      const ownKeys = new Set(Object.keys(c.models || {}));
      const q = (state.cmQuery || "").trim().toLowerCase();
      const all = Object.entries(state.cmAll.models || {}).filter(([k, m]) => !ownKeys.has(k) && (!q || cmName(m).toLowerCase().includes(q)))
        .map(([, m]) => m).sort((a, b) => (CM_ORDER[a.verdict] ?? 3) - (CM_ORDER[b.verdict] ?? 3) || b.reports - a.reports);
      rest = `<div class="sub-h">${th("community.other_models")}</div>
        <div class="cm-search"><input class="field" id="cmSearch" type="search" autocomplete="off" value="${esc(state.cmQuery || "")}" placeholder="${esc(t("community.search"))}" aria-label="${esc(t("community.search"))}"></div>
        <div id="cmRest">${cmRestRows(all, row)}</div>`;
    }
    const unrated = cmUnrated();
    const rate = unrated.length ? `<div class="sub-h">${th("community.rate_title")}</div><p class="cm-note" style="padding-top:0">${th("community.rate_text")}</p>
      ${unrated.map((u) => `<button type="button" class="row click open-btn" data-act="cm-open" data-ieee="${esc(u.ieees[0])}"><span class="state-ic" style="color:var(--primary)">${ic("account-group-outline")}</span><span class="text"><span class="t1">${esc(u.name)}</span><span class="t2">${th("community.not_rated")} · ${th("community.you_have", { n: u.ieees.length })}</span></span><span class="badge">${th("community.rate")}</span></button>`).join("")}
      ${owned.length ? `<div class="sub-h">${th("community.your_rated")}</div>` : ""}` : "";
    const empty = !c.total && !unrated.length ? `<div class="card-content">${emptyState("account-group-outline", th("community.none_yet"), th("community.none_yet_text"))}</div>` : "";
    return `<div class="card" id="cmCard"><div class="card-header">${ic("account-group-outline")}<div><h2 class="ch">${th("community.title")}</h2><small>${th("community.subtitle", { n: owned.length, total: c.total })}</small></div></div>
      ${empty}${rate}${owned.map((m) => row(m, true)).join("")}${rest}
      ${c.total && !state.cmAll ? `<div class="card-actions"><button class="btn" data-act="cm-all">${th("community.browse_all", { n: c.total })}</button></div>` : ""}</div>`;
  };
  const cmRestRows = (all, row) => (all.length ? all.slice(0, CM_LIMIT).map((m) => row(m, false)).join("") + (all.length > CM_LIMIT ? `<div class="models-note">${th("community.more_results", { n: all.length - CM_LIMIT })}</div>` : "") : `<div class="models-note">${th("community.no_results")}</div>`);
  $("#view").addEventListener("input", (e) => {
    if (e.target.id !== "cmSearch") return;
    state.cmQuery = e.target.value;
    // Only the list below the box is redrawn, so typing keeps focus.
    const box = document.getElementById("cmRest");
    const tmp = document.createElement("div");
    tmp.innerHTML = communityCard();
    const fresh = tmp.querySelector("#cmRest");
    if (box && fresh) box.innerHTML = fresh.innerHTML;
  });
  // ------------------------------------------------------------ maintenance tasks
  // Recurring jobs per device (test a smoke alarm monthly). The app works out each task's due date and
  // its days until then (state.data.maintenance, negative when overdue); this only draws them.
  const MT_SOON = 14;
  const MT_UNITS = { days: 3650, weeks: 521, months: 120, years: 10 };
  const mtEvery = (x) => t(`maint.every.${x.unit}`, { n: x.every });
  const mtDate = (iso) => fmtDate(`${iso}T12:00:00`, false);
  const mtDue = (x) => (x.days < 0 ? t("maint.overdue", { n: -x.days }) : x.days === 0 ? t("maint.due_today") : x.days <= MT_SOON ? t("maint.due_in", { n: x.days }) : t("maint.due_on", { date: mtDate(x.due) }));
  const mtTone = (x) => (x.days < 0 ? "var(--warning)" : x.days <= MT_SOON ? "var(--info)" : "var(--text-2)");
  const mtDoneBtn = (x) => `<button class="btn" data-act="mt-done" data-ieee="${esc(x.ieee)}" data-id="${esc(x.id)}">${ic("check", "s18")}${th("maint.done")}</button>`;
  // Quick picks by what the device is; free text is always allowed.
  const MT_SUGGEST = [
    [/smoke|fire alarm|carbon monoxide/, [["maint.s.smoke_test", 1, "months"], ["maint.s.smoke_vacuum", 6, "months"]]],
    [/water_leak|leak|flood/, [["maint.s.leak_test", 6, "months"], ["maint.s.leak_clean", 6, "months"]]],
    [/contact|door|window/, [["maint.s.door_magnet", 1, "years"]]],
    [/occupancy|motion|presence/, [["maint.s.motion_lens", 6, "months"], ["maint.s.motion_test", 1, "years"]]],
    [/radiator|thermostat|trv/, [["maint.s.thermostat", 1, "years"]]],
  ];
  const mtSuggestions = (d) => {
    const text = `${d.description || ""} ${d.model || ""} ${(d.features || []).join(" ")}`.toLowerCase();
    return MT_SUGGEST.filter(([re]) => re.test(text)).flatMap(([, list]) => list);
  };
  const maintenanceCard = () => {
    const all = state.data.maintenance || [];
    if (!all.length) return warrantyCard();
    const due = all.filter((x) => x.days <= MT_SOON);
    const overdue = due.filter((x) => x.days < 0).length;
    const sub = due.length ? [overdue ? t("maint.n_overdue", { n: overdue }) : null, due.length - overdue ? t("maint.n_soon", { n: due.length - overdue }) : null].filter(Boolean).join(" · ")
      : t("maint.card_clear", { title: all[0].title, date: mtDate(all[0].due) });
    const row = (x) => `<div class="row"><span class="state-ic" style="color:${mtTone(x)}">${ic("calendar-clock")}</span>
      <div class="text"><div class="t1">${esc(x.title)}</div><div class="t2"><a href="#${esc(x.ieee)}" data-open="${esc(x.ieee)}">${esc(x.name)}</a> · ${esc(mtDue(x))} · ${esc(mtEvery(x))}</div></div>
      <span class="acts">${mtDoneBtn(x)}</span></div>`;
    return `<div class="card"><div class="card-header">${ic("calendar-clock")}<div><h2 class="ch">${th("maint.title")}</h2><small>${esc(sub)}</small></div></div>${due.map(row).join("")}</div>${warrantyCard()}`;
  };
  // Holiday check: the dates and the report live in a dialog (holiday.js, loaded on demand).
  const holidayCard = () => ((state.data.devices || []).some((d) => d.status === "active" && d.type !== "Coordinator")
    ? `<div class="card"><div class="card-header">${ic("calendar-clock")}<div><h2 class="ch">${th("holiday.title")}</h2><small>${th("holiday.card")}</small></div></div><div class="row-actions"><button class="btn outlined" data-act="holiday-open">${th("holiday.open")}</button></div></div>` : "");
  // Moving between ZHA and Zigbee2MQTT: the plan lives in a dialog (migration.js, loaded on demand). In Simple mode
  // only while a move runs or both are read.
  const migrationCard = () => {
    const m = state.data.migration, nets = state.data.instances || [], zha = nets.includes("zha"), z2m = nets.some((n) => stackOfNet(n) === "z2m");
    if (state.data.demo || !(m || (isSimple() ? zha && z2m : zha || z2m))) return "";
    const c = m?.counts, total = c ? c.waiting + c.seen + c.carried + c.done : 0;
    const sub = m ? [t("migration.progress", { n: c.carried + c.done, total }), c.seen ? t("migration.n_seen", { n: c.seen }) : null, m.paused ? t("migration.paused_short") : null].filter(Boolean).join(" · ") : t("migration.card");
    return `<div class="card"><div class="card-header">${ic("swap-horizontal")}<div><h2 class="ch">${th("migration.title")}</h2><small>${esc(sub)}</small></div></div><div class="row-actions"><button class="btn outlined" data-act="migration-open">${th(m ? "migration.show" : "migration.open")}</button></div></div>`;
  };
  // ------------------------------------------------------------ warranties
  // state.data.warranties: devices whose warranty (asset details) ends in the next 60 days or ended
  // in the last 90, with days until then (negative once ended). Within 30 days is a Health row too.
  const WARRANTY_SOON = 30;
  const warrantySoon = () => (state.data.warranties || []).filter((w) => w.days >= 0 && w.days <= WARRANTY_SOON);
  const warrantyWhen = (days, until) => (days < 0 ? t("warranty.ended_on", { date: mtDate(until) }) : days === 0 ? t("warranty.ends_today") : days <= WARRANTY_SOON ? t("warranty.ends_in", { n: days }) : t("warranty.ends_on", { date: mtDate(until) }));
  const warrantyCard = () => {
    const all = state.data.warranties || [];
    if (!all.length) return "";
    const soon = warrantySoon().length;
    const bought = (w) => (/^\d{4}-\d{2}/.test(w.purchase_date) ? t("warranty.bought", { date: intl((l) => new Date(`${w.purchase_date.slice(0, 7)}-15T12:00:00`).toLocaleDateString(l, { month: "short", year: "numeric" })) }) : null);
    const row = (w) => `<div class="row"><span class="state-ic" style="color:${w.days < 0 ? "var(--text-2)" : w.days <= WARRANTY_SOON ? "var(--warning)" : "var(--info)"}">${ic("calendar-clock")}</span>
      <div class="text"><div class="t1"><a href="#${esc(w.ieee)}" data-open="${esc(w.ieee)}">${esc(w.name)}</a></div><div class="t2">${esc([warrantyWhen(w.days, w.until), bought(w)].filter(Boolean).join(" · "))}</div></div>
      <span class="acts"><button class="btn" data-act="open-notes" data-ieee="${esc(w.ieee)}">${th("warranty.details")}</button></span></div>`;
    return `<div class="card"><div class="card-header">${ic("calendar-clock")}<div><h2 class="ch">${th("warranty.title")}</h2><small>${soon ? th("warranty.n_ending", { n: soon }) : th("warranty.subtitle")}</small></div></div>${all.map(row).join("")}</div>`;
  };
  // ------------------------------------------------------------ after a power cut
  // state.data.power_on (power_on.py): one row per power-on setting of a mains Zigbee2MQTT device, with its
  // behaviour ("group"), and one "fixed" row for a light or switch without the setting. Empty when none has it.
  const PO = { picked: new Set(), open: new Set(["on", "unknown"]) };
  const PO_GROUPS = [["on", "lightbulb-on-outline"], ["off", "power-plug-outline"], ["previous", "history"], ["other", "tune"], ["unknown", "help-circle-outline"], ["fixed", "power-plug"]];
  const poId = (r) => `${r.ieee}|${r.key || ""}`;
  const poRows = () => state.data.power_on || [];
  const poName = (r) => { const n = nameOf(state.byIeee.get(r.ieee)) || r.ieee; return r.endpoint ? `${n} (${r.endpoint})` : n; };
  const poArea = (r) => state.byIeee.get(r.ieee)?.area || "";
  // By room, devices without one last, then by name.
  const poSort = (rows) => [...rows].sort((a, b) => (!poArea(a) - !poArea(b)) || poArea(a).localeCompare(poArea(b)) || poName(a).localeCompare(poName(b)));
  const poPicked = () => poRows().filter((r) => r.key && PO.picked.has(poId(r)));
  const poSetRow = (r) => Object.keys(r.choices || {}).length > 0;
  const powerOnCard = () => {
    const all = poRows();
    if (!all.length) return "";
    const own = all.filter((r) => r.group !== "fixed"), on = own.filter((r) => r.group === "on").length;
    const row = (r) => {
      const name = poName(r), off = state.byIeee.get(r.ieee)?.availability === "offline";
      const facts = [poArea(r), r.group === "other" ? t("poweron.value", { value: String(r.value) }) : null, off ? t("poweron.offline") : null, r.key && !poSetRow(r) ? t("poweron.read_only") : null].filter(Boolean).join(" · ");
      const tick = r.key && poSetRow(r) && !off ? `<label class="tick"><input type="checkbox" id="po-${esc(r.ieee)}-${esc(r.key)}" data-popick="${esc(poId(r))}" ${PO.picked.has(poId(r)) ? "checked" : ""} aria-label="${esc(t("select.one", { name }))}"></label>` : `<span class="tick" aria-hidden="true"></span>`;
      return `<div class="row po-row">${tick}<div class="text"><div class="t1"><a href="#${esc(r.ieee)}" data-open="${esc(r.ieee)}">${esc(name)}</a></div>${facts ? `<div class="t2">${esc(facts)}</div>` : ""}</div></div>`;
    };
    const groups = PO_GROUPS.map(([key, icon]) => {
      const rows = poSort(all.filter((r) => r.group === key));
      if (!rows.length) return "";
      const open = PO.open.has(key), ticks = rows.filter((r) => poSetRow(r) && state.byIeee.get(r.ieee)?.availability !== "offline");
      const acts = [ticks.length > 1 ? `<button class="btn" data-act="po-all" data-group="${key}">${th(ticks.every((r) => PO.picked.has(poId(r))) ? "poweron.untick_all" : "poweron.tick_all")}</button>` : "",
        key === "unknown" && rows.some((r) => r.readable) ? `<button class="btn" data-act="po-read">${ic("refresh", "s18")}${th("poweron.read")}</button>` : ""].join("");
      const names = rows.map(poName);
      return `<button type="button" class="ib-group ib-fold" id="po-g-${key}" data-act="po-fold" data-group="${key}" aria-expanded="${open}">${ic(open ? "chevron-down" : "chevron-right", "s18")}${ic(icon, "s18")}<b>${th(`poweron.group.${key}`)}</b><span class="badge">${rows.length}</span><span class="ib-names">${esc(open ? "" : names.length > 3 ? t("changes.names_more", { names: names.slice(0, 3).join(", "), n: names.length - 3 }) : names.join(", "))}</span></button>
        ${open ? `<p class="tnote">${th(`poweron.hint.${key}`)}</p>${acts ? `<div class="row-actions">${acts}</div>` : ""}${rows.map(row).join("")}` : ""}`;
    }).join("");
    const n = poPicked().length;
    const bar = n ? `<div class="po-bar" role="group" aria-label="${esc(t("poweron.change"))}"><b>${th("poweron.n_ticked", { n })}</b>${["off", "previous", "on"].map((b) => `<button class="btn outlined" data-act="po-set" data-to="${b}">${th(`poweron.to.${b}`)}</button>`).join("")}<button class="btn" data-act="po-clear">${th("poweron.clear")}</button></div>` : "";
    return `<div class="card"><div class="card-header">${ic("power-plug-outline")}<div><h2 class="ch">${th("poweron.title")}</h2><small>${th("poweron.summary", { on, n: own.length })}</small></div></div>${groups}${bar}</div>`;
  };
  // Send items ({ieee, key, value}) in parts the app accepts, one after the other.
  const poSend = async (items) => {
    const out = [];
    for (let i = 0; i < items.length; i += 50) {
      snack(t("poweron.sending", { n: Math.min(i + 50, items.length), total: items.length }), 60000);
      out.push(...(await api("api/power_on/set", { items: items.slice(i, i + 50) })).results);
    }
    return out;
  };
  const poDoneText = (results) => {
    const count = (kind) => results.filter((r) => r.result === kind).length;
    const refused = results.filter((r) => r.result === "refused");
    const failed = results.filter((r) => r.result === "failed"), whys = (list) => list.map((r) => `${nameOf(state.byIeee.get(r.ieee)) || r.ieee}: ${r.error}`).slice(0, 3).join("; ");
    return [t("poweron.done", { n: count("done") + count("same") }), count("sent") ? t("poweron.no_answer", { n: count("sent") }) : "",
      failed.length ? t("poweron.failed", { n: failed.length, names: whys(failed) }) : "",
      refused.length ? t("poweron.refused", { n: refused.length, names: whys(refused) }) : ""].filter(Boolean).join(" ");
  };
  // Change the ticked rows to one behaviour, after a confirm that says how many change and how many can't.
  const poSet = async (to) => {
    const picked = poPicked(), todo = picked.filter((r) => r.choices[to] !== undefined && r.group !== to);
    const cant = picked.filter((r) => r.choices[to] === undefined);
    if (!todo.length) { snack(t(cant.length ? "poweron.none_can" : "poweron.already"), ERR_MS); return; }
    const names = poSort(todo).map(poName);
    const ok = await confirmDialog({ title: t("poweron.confirm_title", { n: todo.length }), ok: t(`poweron.to.${to}`), filled: true,
      html: `<p>${th(`poweron.confirm.${to}`)}</p><p>${esc(names.length > 8 ? t("changes.names_more", { names: names.slice(0, 8).join(", "), n: names.length - 8 }) : names.join(", "))}</p>${cant.length ? `<p>${th("poweron.cant", { n: cant.length })}</p>` : ""}` });
    if (!ok) return;
    try {
      const results = await poSend(todo.map((r) => ({ ieee: r.ieee, key: r.key, value: r.choices[to] })));
      results.forEach((r) => { if (r.result !== "refused" && r.result !== "failed") PO.picked.delete(`${r.ieee}|${r.key}`); });
      const back = results.filter((r) => r.result !== "refused" && r.result !== "failed" && r.result !== "same" && r.before !== null && r.before !== undefined).map((r) => ({ ieee: r.ieee, key: r.key, value: r.before }));
      const trouble = results.some((r) => ["refused", "sent", "failed"].includes(r.result));
      snack(poDoneText(results), trouble ? UNDO_MS : 0, back.length ? async () => { snack(poDoneText(await poSend(back)), 5000); load(); } : null);
    } catch (err) { snack(err.message, ERR_MS); }
    load();
  };
  const poRead = async () => {
    try { const r = await api("api/power_on/read", {}); snack(r.asked ? t(r.later ? "poweron.asked_some" : "poweron.asked", { n: r.asked, later: r.later }) : t("poweron.asked_none"), 5000); setTimeout(load, 3000); }
    catch (err) { snack(err.message, ERR_MS); }
  };
  const poToggle = (set, key) => { if (!set.delete(key)) set.add(key); render(); };
  const poAll = (group) => {
    const ids = poRows().filter((r) => r.group === group && poSetRow(r) && state.byIeee.get(r.ieee)?.availability !== "offline").map(poId), all = ids.every((id) => PO.picked.has(id));
    ids.forEach((id) => (all ? PO.picked.delete(id) : PO.picked.add(id)));
    render(); document.querySelector(`[data-act="po-all"][data-group="${CSS.escape(group)}"]`)?.focus();
  };
  // ------------------------------------------------------------ safety tests
  // state.data.safety (tracker_safety.py): the smoke, gas, CO and leak sensors with their last tests (newest
  // first) and reminder, and the running test. Null without such a sensor. A test only listens.
  const ST = { picked: new Set(), minutes: 10 };
  const ST_TITLE = { smoke: "maint.s.smoke_test", gas: "safety.task.gas", carbon_monoxide: "safety.task.co", water_leak: "maint.s.leak_test" };
  const stRows = () => (state.data.safety?.devices || []).map((r) => ({ ...r, name: nameOf(state.byIeee.get(r.ieee)) || r.ieee }))
    .sort((a, b) => (a.days ?? 1e9) - (b.days ?? 1e9) || a.name.localeCompare(b.name));
  const stPicked = () => stRows().filter((r) => ST.picked.has(r.ieee));
  const stResult = (e) => (e ? t(`safety.result.${e.result}`, { date: fmtDate(e.at) }) : t("safety.never"));
  const stTone = (r) => (r.alarm ? "var(--error)" : r.days !== null && r.days < 0 ? "var(--warning)" : r.log[0]?.result === "ok" ? "var(--success)" : "var(--text-2)");
  const safetyCard = () => {
    const rows = stRows(), run = state.data.safety?.running;
    if (!rows.length) return "";
    const due = rows.filter((r) => r.days !== null && r.days <= 0).length;
    const row = (r) => {
      const heard = run && r.ieee in run.devices ? run.devices[r.ieee] : undefined;
      const facts = [r.kinds.map((k) => t(`safety.kind.${k}`)).join(", "), stResult(r.log[0]),
        r.due ? `${mtDue(r)} (${mtEvery({ unit: r.every.unit, every: r.every.n })})` : t("safety.no_reminder")].join(" · ");
      const tick = run ? `<span class="state-ic" style="color:${stTone(r)}">${ic("smoke-detector")}</span>`
        : `<label class="tick"><input type="checkbox" id="st-${esc(r.ieee)}" data-stpick="${esc(r.ieee)}" ${ST.picked.has(r.ieee) ? "checked" : ""} aria-label="${esc(t("select.one", { name: r.name }))}"></label>`;
      const log = r.log.length > 1 ? `<details class="st-log"><summary>${th("safety.earlier", { n: r.log.length - 1 })}</summary>${r.log.slice(1).map((e) => `<div>${esc(stResult(e))}</div>`).join("")}</details>` : "";
      return `<div class="row po-row st-row">${tick}<div class="text"><div class="t1"><a href="#${esc(r.ieee)}" data-open="${esc(r.ieee)}">${esc(r.name)}</a>${r.alarm ? ` <span class="badge warn">${th("safety.alarm_now")}</span>` : ""}</div><div class="t2">${esc(facts)}</div>${log}</div>
        ${heard === undefined ? "" : `<span class="pill ${heard ? "ok" : "warn"}">${heard ? ic("check", "s18") : ""}${th(heard ? "safety.heard" : "safety.waiting")}</span>`}</div>`;
    };
    const n = stPicked().length;
    const heardN = run ? Object.values(run.devices).filter(Boolean).length : 0;
    const top = run
      ? `<div class="st-run" role="status"><b>${th("safety.running", { time: esc(fmtTime(run.ends)) })}</b><span>${th("safety.progress", { n: heardN, total: Object.keys(run.devices).length })}</span><span>${th("safety.press")}</span></div><div class="row-actions"><button class="btn outlined" data-act="st-stop">${ic("close", "s18")}${th("safety.stop")}</button></div>`
      : `<div class="row-actions"><button class="btn" data-act="st-all">${th(rows.every((r) => ST.picked.has(r.ieee)) ? "poweron.untick_all" : "poweron.tick_all")}</button></div>`;
    const bar = n && !run ? `<div class="po-bar" role="group" aria-label="${esc(t("safety.title"))}"><b>${th("poweron.n_ticked", { n })}</b><button class="btn outlined" data-act="st-start">${th("safety.start")}</button><button class="btn outlined" data-act="st-remind">${th("safety.remind")}</button><button class="btn" data-act="st-clear">${th("poweron.clear")}</button></div>` : "";
    return `<div class="card"><div class="card-header">${ic("smoke-detector")}<div><h2 class="ch">${th("safety.title")}</h2><small>${due ? th("safety.n_due", { n: due }) : th("safety.n_sensors", { n: rows.length })}</small></div></div>
      <p class="tnote">${th("safety.note")}</p>${top}${rows.map(row).join("")}${bar}</div>`;
  };
  const stStart = async () => {
    const picked = stPicked();
    if (!picked.length) return;
    const ok = await confirmDialog({ title: t("safety.start_title", { n: picked.length }), ok: t("safety.start"), filled: true,
      html: `<p><b>${th("safety.warn")}</b></p><p>${th("safety.how")}</p><p>${th("safety.limits")}</p>
        <div class="form"><label class="wide">${th("safety.minutes")}<select class="field" id="stMinutes">${[5, 10, 30, 60].map((m) => `<option value="${m}" ${m === ST.minutes ? "selected" : ""}>${m}</option>`).join("")}</select></label></div>` });
    if (!ok) return;
    ST.minutes = Number($("#stMinutes").value);
    try { await api("api/safety/start", { devices: picked.map((r) => r.ieee), minutes: ST.minutes }); ST.picked.clear(); snack(t("safety.started")); }
    catch (err) { snack(err.message, ERR_MS); }
    load();
  };
  const stRemind = async () => {
    const picked = stPicked();
    if (!picked.length) return;
    const now = picked.find((r) => r.every?.unit === "days")?.every.n || 30;
    const ok = await confirmDialog({ title: t("safety.remind_title", { n: picked.length }), ok: t("safety.remind"), filled: true,
      html: `<p>${th("safety.remind_text")}</p><div class="form"><label class="wide">${th("safety.days")}<input class="field" id="stDays" type="number" min="1" max="3650" step="1" inputmode="numeric" value="${now}"></label></div>` });
    if (!ok) return;
    const days = Number($("#stDays").value);
    if (!Number.isInteger(days) || days < 1 || days > 3650) { snack(t("maint.range"), ERR_MS); return; }
    // One request per kind of sensor: each kind's task has its own title.
    const titles = new Map();
    picked.forEach((r) => { const k = ST_TITLE[r.kinds[0]]; titles.set(k, [...(titles.get(k) || []), r.ieee]); });
    try {
      let set = 0;
      for (const [k, devices] of titles) set += (await api("api/safety/reminder", { devices, title: t(k), days })).set;
      ST.picked.clear(); snack(t("safety.reminded", { n: set }));
    } catch (err) { snack(err.message, ERR_MS); }
    load();
  };
  const stStop = async () => {
    try { await api("api/safety/stop", {}); snack(t("safety.stopped")); } catch (err) { snack(err.message, ERR_MS); }
    load();
  };
  const stAll = () => {
    const ids = stRows().map((r) => r.ieee), all = ids.every((i) => ST.picked.has(i));
    ids.forEach((i) => (all ? ST.picked.delete(i) : ST.picked.add(i)));
    render(); document.querySelector('[data-act="st-all"]')?.focus();
  };
  // The device panel's Maintenance section (Notes tab): its tasks, then a form to add one or edit the chosen one.
  const maintSection = (d) => {
    if (d.type === "Coordinator") return "";
    const tasks = d.maintenance || [];
    const active = d.status !== "removed";
    if (!tasks.length && !active) return "";
    const info = new Map((state.data.maintenance || []).filter((x) => x.ieee === d.ieee).map((x) => [x.id, x]));
    const edit = state.mtEdit?.ieee === d.ieee ? tasks.find((x) => x.id === state.mtEdit.id) : null;
    const rows = tasks.map((task) => {
      const x = info.get(task.id);
      const facts = [mtEvery(task), x ? mtDue(x) : null, task.last_done ? t("maint.last_done", { date: mtDate(task.last_done) }) : null].filter(Boolean).join(" · ");
      return `<div class="mt-item"><span class="mt-text"><span class="mt-title">${esc(task.title)}${x && x.days < 0 ? `<span class="badge warn">${th("maint.overdue_tag")}</span>` : ""}</span><span class="muted">${esc(facts)}</span>${task.note ? `<span class="muted">${esc(task.note)}</span>` : ""}</span>
        ${active ? `<span class="lost-act">${mtDoneBtn({ ieee: d.ieee, id: task.id })}<button class="icon-btn" data-act="mt-edit" data-id="${esc(task.id)}" aria-label="${esc(t("maint.edit"))}" title="${esc(t("maint.edit"))}">${ic("pencil", "s20")}</button><button class="icon-btn" data-act="mt-remove" data-id="${esc(task.id)}" aria-label="${esc(t("maint.remove"))}" title="${esc(t("maint.remove"))}">${ic("delete", "s20")}</button></span>` : ""}</div>`;
    }).join("");
    const f = edit || { title: "", every: 1, unit: "months", last_done: "", note: "" };
    const picks = edit ? [] : mtSuggestions(d);
    const form = !active || (tasks.length >= 20 && !edit) ? "" : `
      ${edit ? `<div class="card-content muted">${th("maint.editing", { title: esc(edit.title) })}</div>` : ""}
      ${picks.length ? `<div class="chips mt-picks" role="group" aria-label="${esc(t("maint.suggestions"))}">${picks.map(([k, n, u], i) => `<button class="chip" data-act="mt-pick" data-i="${i}">${th(k)} · ${esc(t(`maint.every.${u}`, { n }))}</button>`).join("")}</div>` : ""}
      <form class="form" id="mtForm">
        <label class="wide">${th("maint.task")}<input class="field" name="title" maxlength="80" value="${esc(f.title)}" placeholder="${esc(t("maint.task_placeholder"))}" autocomplete="off"></label>
        <label>${th("maint.repeat")}<input class="field" name="every" type="number" min="1" max="3650" step="1" inputmode="numeric" value="${esc(f.every)}"></label>
        <label>${th("maint.unit")}<select class="field" name="unit">${Object.keys(MT_UNITS).map((u) => `<option value="${u}" ${u === f.unit ? "selected" : ""}>${th(`maint.unit.${u}`)}</option>`).join("")}</select></label>
        <label class="wide">${th("maint.last_done_label")}<input class="field" name="last_done" type="date" max="${todayIso()}" value="${esc(f.last_done || "")}"></label>
        <label class="wide">${th("maint.note")}<input class="field" name="note" maxlength="500" value="${esc(f.note || "")}" autocomplete="off"></label>
      </form>
      <div class="row-actions"><button class="btn" data-act="mt-save">${ic(edit ? "check" : "plus", "s18")}${th(edit ? "maint.save" : "maint.add")}</button>${edit ? `<button class="btn" data-act="mt-cancel">${th("common.cancel")}</button>` : ""}</div>`;
    return `<div class="sub-h">${th("maint.title")}</div>
      ${rows ? `<div class="rep-list">${rows}</div>` : `<div class="card-content muted">${th("maint.none")}</div>`}${form}`;
  };

  // ------------------------------------------------------------ device age
  // Upkeep → Models, "By device age": state.data.device_ages, oldest first. Age counts from the purchase
  // date, else the day the tracker first saw the device; `stale` = firmware unchanged for 2+ years.
  const AGES_LIMIT = 25;
  const ageText = (days) => {
    const months = Math.floor(days / 30.44), y = Math.floor(months / 12), m = months % 12;
    return y ? (m ? t("age.ym", { y, m }) : t("age.y", { n: y })) : months ? t("age.m", { n: months }) : t("age.d", { n: Math.max(0, days) });
  };
  const ageSince = (iso) => intl((l) => new Date(`${iso}T12:00:00`).toLocaleDateString(l, { day: "numeric", month: "short", year: "numeric" }));
  // The device's age on its Notes tab.
  const ageLine = (d) => {
    const age = (state.data.device_ages || []).find((x) => x.ieee === d.ieee);
    return age ? `<div class="card-content muted" style="font-size:13px">${th(age.source === "bought" ? "age.line_bought" : "age.line_seen", { age: esc(ageText(age.age_days)), date: esc(ageSince(age.since)) })}</div>` : "";
  };
  const modelsTabs = () => `<div class="chips models-view" role="group" aria-label="${esc(t("age.view"))}">${[["model", "age.by_model"], ["age", "age.by_age"]].map(([k, l]) => `<button class="chip" data-act="models-view" data-v="${k}" aria-pressed="${(state.modelsView || "model") === k}">${ic("check", "s18")}${th(l)}</button>`).join("")}</div>`;
  const agesCard = () => {
    const all = state.data.device_ages || [];
    if (!all.length) return "";
    const stale = all.filter((x) => x.stale).length;
    const shown = state.agesAll ? all : all.slice(0, AGES_LIMIT);
    const fw = (x) => (x.firmware_changed ? esc(relTime(x.firmware_changed)) : `<span class="muted">${th("age.fw_not_seen")}</span>`);
    const rows = shown.map((x) => {
      const d = state.byIeee.get(x.ieee);
      return `<tr data-open="${esc(x.ieee)}" tabindex="0"><td class="type"><div class="name">${esc((d && nameOf(d)) || x.name)}</div><div class="name-2">${esc(t(x.source === "bought" ? "age.bought" : "age.first_seen", { date: ageSince(x.since) }))}</div></td><td class="num">${esc(ageText(x.age_days))}</td><td class="mono" data-l="${esc(t("age.col_firmware"))}">${esc(x.firmware ?? "—")}</td><td>${x.stale ? `<span class="pill warn">${th("age.not_updated")}</span> ` : ""}${fw(x)}</td></tr>`;
    }).join("");
    return `<div class="card"><div class="card-header">${ic("history")}<div><h2 class="ch">${th("age.title")}</h2><small>${stale ? th("age.n_stale", { n: stale }) : th("age.subtitle", { n: all.length })}</small></div></div>
      <div class="table-wrap"><table class="dt stock ages"><thead><tr><th scope="col">${th("age.col_device")}</th><th scope="col" class="num">${th("age.col_age")}</th><th scope="col">${th("age.col_firmware")}</th><th scope="col">${th("age.col_changed")}</th></tr></thead><tbody>${rows}</tbody></table></div>
      <div class="models-note">${th("age.note")}</div>
      ${shown.length < all.length ? `<div class="card-actions"><button class="btn" data-act="ages-all">${th("models.show_all", { n: all.length })}</button></div>` : ""}</div>`;
  };
  // Spares in the drawer per battery type (state.data.battery_stock), matched without regard to case.
  const stockKey = (type) => Object.keys(state.data.battery_stock || {}).find((k) => k.toLowerCase() === String(type).toLowerCase());
  const stockOf = (type) => { const k = stockKey(type); return k === undefined ? 0 : state.data.battery_stock[k]; };
  // The stock stepper: each tap shows at once, and the taps on a type go to the app as one change
  // after a short pause, one request per type at a time. dirty holds the count shown for a type
  // with a change not yet written (or written but not yet reloaded): load() keeps it over an older snapshot.
  const MAX_STOCK = 9999, STOCK_WAIT_MS = 400;
  const STOCK = { pending: new Map(), busy: new Set(), timers: new Map(), dirty: new Map() };
  const stockId = (type) => String(type).toLowerCase();
  const setStockShown = (type, n) => {
    const s = { ...(state.data.battery_stock || {}) }, k = stockKey(type);
    if (k !== undefined) delete s[k];
    s[k === undefined ? type : k] = n;
    state.data.battery_stock = s;
  };
  // Put the counts still being written over a freshly loaded payload.
  const keepDirtyStock = (data) => {
    if (!STOCK.dirty.size) return;
    const s = { ...(data.battery_stock || {}) };
    for (const [id, x] of STOCK.dirty) { Object.keys(s).filter((k) => stockId(k) === id).forEach((k) => delete s[k]); s[x.type] = x.count; }
    data.battery_stock = s;
  };
  const stockRedraw = () => { if (state.view === "upkeep") render(); };
  const stockSettled = (id) => !STOCK.pending.has(id) && !STOCK.busy.has(id) && !STOCK.timers.has(id);
  const stockFlush = async (id) => {
    STOCK.timers.delete(id);
    const p = STOCK.pending.get(id);
    if (!p || STOCK.busy.has(id)) return;
    STOCK.pending.delete(id);
    STOCK.busy.add(id);
    try {
      const r = await api("api/battery_stock", p.count !== undefined ? { type: p.type, count: p.count } : { type: p.type, delta: p.delta });
      STOCK.busy.delete(id);
      if (STOCK.pending.has(id)) { if (!STOCK.timers.has(id)) stockFlush(id); return; }
      setStockShown(r.type, r.count);
      STOCK.dirty.set(id, { type: r.type, count: r.count });
      stockRedraw();
      await load();
    } catch (err) {
      STOCK.busy.delete(id);
      snack(err.message, ERR_MS);
      if (STOCK.pending.has(id)) { if (!STOCK.timers.has(id)) stockFlush(id); return; }
      STOCK.dirty.delete(id);
      await load();
      return;
    }
    if (stockSettled(id)) STOCK.dirty.delete(id);
  };
  // A change to the shown count: `delta` from a tap, or `count` typed in. Typed counts go at once.
  const stockChange = (type, { delta, count }) => {
    const id = stockId(type), shown = stockOf(type);
    const next = Math.max(0, Math.min(MAX_STOCK, count !== undefined ? count : shown + delta));
    if (next === shown && count === undefined) return;
    const p = STOCK.pending.get(id) || { type, delta: 0 };
    if (count !== undefined || p.count !== undefined) p.count = next;
    else p.delta += next - shown;
    STOCK.pending.set(id, p);
    setStockShown(type, next);
    STOCK.dirty.set(id, { type: stockKey(type) ?? type, count: next });
    stockRedraw();
    clearTimeout(STOCK.timers.get(id));
    if (count !== undefined) { STOCK.timers.delete(id); stockFlush(id); }
    else STOCK.timers.set(id, setTimeout(() => stockFlush(id), STOCK_WAIT_MS));
  };
  // Tap the count to type it: the number becomes a field. Enter or leaving the field saves, Escape cancels.
  // o (the Spares card): old count, max, aria label and what saves the number, in place of the battery stock's.
  const stockEdit = (btn, o = {}) => {
    const type = btn.dataset.type, old = o.old ?? stockOf(type), max = o.max ?? MAX_STOCK;
    const again = `[data-act="${btn.dataset.act}"][data-type="${CSS.escape(type)}"]`;
    const input = document.createElement("input");
    Object.assign(input, { type: "number", inputMode: "numeric", min: "0", max: String(max), step: "1", value: String(old), className: "field num qty-input" });
    input.setAttribute("aria-label", o.label ?? t("shop.set_count_of", { type }));
    let done = false;
    const finish = (save) => {
      if (done) return;
      done = true;
      const raw = input.value.trim(), n = Number(raw);
      if (!save || (raw !== "" && n === old)) { stockRedraw(); return; }
      if (raw === "" || !Number.isInteger(n) || n < 0 || n > max) { snack(t("shop.set_count_bad", { max }), ERR_MS); stockRedraw(); return; }
      if (o.save) o.save(n); else stockChange(type, { count: n });
      document.querySelector(again)?.focus({ preventScroll: true });
    };
    input.addEventListener("keydown", (e) => {
      if (e.key === "Enter") { e.preventDefault(); e.stopPropagation(); finish(true); }
      else if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); finish(false); document.querySelector(again)?.focus({ preventScroll: true }); }
    });
    input.addEventListener("blur", () => finish(true));
    btn.replaceWith(input);
    input.focus();
    input.select();
  };
  // Spare devices on the shelf (state.data.device_spares, built by spares.py): rows per model with count,
  // used (devices of that model) and hint (5 or more in use, none on the shelf, one offline).
  // Each tap shows at once; the changes go to the app one after another, and load() keeps the
  // shown counts over an older snapshot while any is on its way.
  const MAX_SPARES = 99;
  const SPARES = { busy: 0, chain: Promise.resolve() };
  const spareRows = () => state.data?.device_spares?.rows || [];
  // "<vendor> <model>" the way spares.py names a device's model.
  const spareModelOf = (d) => (d && (d.model || d.model_id) ? [d.vendor || d.manufacturer, d.model || d.model_id].filter(Boolean).join(" ").replace(/\s+/g, " ").trim().slice(0, 80) : "");
  const spareRow = (model) => { const want = String(model || "").toLowerCase(); return want ? spareRows().find((r) => r.model.toLowerCase() === want) : undefined; };
  const spareOf = (model) => { const r = spareRow(model); return r && r.listed ? r.count : 0; };
  const keepDirtySpares = (data) => { if (SPARES.busy && state.data?.device_spares) data.device_spares = state.data.device_spares; };
  const spareSend = (body) => {
    SPARES.busy += 1;
    const sent = SPARES.chain.then(() => api("api/device_spares", body));
    SPARES.chain = sent.catch((err) => { snack(err.message, ERR_MS); }).then(() => { SPARES.busy -= 1; if (!SPARES.busy) return load(); });
    return sent;
  };
  const spareShow = (model, change) => {
    const all = state.data.device_spares || { rows: [], models: [] };
    state.data.device_spares = { ...all, rows: all.rows.map((r) => (r.model === model ? change(r) : r)).filter(Boolean) };
    stockRedraw();
  };
  const spareChange = (model, { delta, count }) => {
    const r = spareRow(model);
    if (!r) return;
    const next = Math.max(0, Math.min(MAX_SPARES, count !== undefined ? count : r.count + delta));
    if (next === r.count && r.listed) return;
    spareShow(r.model, (x) => ({ ...x, count: next, listed: true, hint: x.hint && next === 0 }));
    spareSend(count !== undefined || !r.listed ? { model: r.model, count: next } : { model: r.model, delta: next - r.count }).catch(() => {});
  };
  const spareRemove = (model) => {
    const r = spareRow(model);
    if (!r) return;
    spareShow(r.model, () => null);
    spareSend({ model: r.model, remove: true }).catch(() => {});
  };
  const sparesCard = () => {
    const sp = state.data.device_spares;
    if (!sp || (!sp.rows.length && !sp.models.length)) return "";
    const rows = sp.rows;
    const total = rows.reduce((n, r) => n + r.count, 0), hints = rows.filter((r) => r.hint).length;
    const sub = hints ? th("spares.subtitle_hint", { n: hints }) : rows.length ? th("spares.subtitle", { n: total }) : th("spares.subtitle_none");
    const stepper = (r) => `<span class="qty-step" role="group" aria-label="${esc(t("spares.on_shelf_of", { model: r.model }))}"><button data-act="spare" data-type="${esc(r.model)}" data-delta="-1" aria-label="${esc(t("shop.one_less"))}" ${r.count ? "" : "disabled"}>${ic("minus", "s18")}</button><button class="qty-n" data-act="spare-edit" data-type="${esc(r.model)}" ${r.count ? "" : `style="color:var(--error-text)"`} aria-label="${esc(t("spares.set_count_of", { model: r.model }))}" title="${esc(t("spares.set_count"))}">${r.count}</button><button data-act="spare" data-type="${esc(r.model)}" data-delta="1" aria-label="${esc(t("shop.one_more"))}" ${r.count >= MAX_SPARES ? "disabled" : ""}>${ic("plus", "s18")}</button></span>`;
    const usedBy = (r) => (r.used ? `<button class="link-btn" type="button" data-act="model-filter" data-q="${esc(r.model)}">${th("spares.used_by", { n: r.used })}</button>` : `<span class="muted">${th("spares.not_used")}</span>`);
    return `<div class="card"><div class="card-header">${ic("archive-outline")}<div><h2 class="ch">${th("spares.title")}</h2><small>${sub}</small></div></div>
      ${rows.length ? `<div class="table-wrap"><table class="dt stock"><thead><tr><th scope="col">${th("spares.col_model")}</th><th scope="col">${th("spares.col_shelf")}</th><th scope="col">${th("spares.col_used")}</th><th scope="col" class="num"><span class="sr">${th("spares.remove")}</span></th></tr></thead><tbody>
        ${rows.map((r) => `<tr><td class="type"><div>${esc(r.model)}</div>${r.hint ? `<div class="name-2"><span class="pill err" title="${esc(t("spares.hint_title", { used: r.used, n: r.offline }))}">${th("spares.none")}</span> ${th("spares.offline", { n: r.offline })}</div>` : ""}</td><td>${stepper(r)}</td><td>${usedBy(r)}</td><td class="num">${r.listed ? `<button class="icon-btn" data-act="spare-remove" data-type="${esc(r.model)}" title="${esc(t("spares.remove"))}" aria-label="${esc(t("spares.remove_of", { model: r.model }))}">${ic("delete")}</button>` : ""}</td></tr>`).join("")}
      </tbody></table></div>` : ""}
      <div class="models-note">${th("spares.note")}</div>
      <div class="stock-add"><input class="field" id="spareModel" list="spareModels" placeholder="${esc(t("spares.add_placeholder"))}" aria-label="${esc(t("spares.col_model"))}" maxlength="80" autocomplete="off"><input class="field num" id="spareN" type="number" inputmode="numeric" min="0" max="${MAX_SPARES}" value="1" aria-label="${esc(t("shop.add_count"))}"><button class="btn" data-act="spare-add">${ic("plus", "s18")}${th("spares.add")}</button>
        <datalist id="spareModels">${sp.models.map((x) => `<option value="${esc(x)}"></option>`).join("")}</datalist></div>
    </div>`;
  };
  const shoppingCard = () => {
    const groups = state.data.battery_shopping || [];
    const stock = state.data.battery_stock || {};
    const hasBattery = state.data.devices.some((d) => d.battery_record && d.status === "active" && !d.frozen);
    if (!groups.length && !hasBattery && !Object.values(stock).some((n) => n > 0)) return "";
    const unknown = (g) => g.type === "Unknown type";
    const btype = (g) => (unknown(g) ? t("shop.unknown_type") : g.type);
    const facts = (x) => [x.battery !== null && x.battery !== undefined ? `${Math.round(x.battery)} %` : t("shop.low"), x.days !== null && x.days !== undefined ? t("shop.about_days", { n: Math.max(0, Math.round(x.days)) }) : null, x.quantity > 1 ? t("shop.takes", { n: x.quantity }) : null].filter(Boolean).join(", ");
    const needed = new Set(groups.map((g) => g.type.toLowerCase()));
    const rows = [
      ...groups.map((g) => { const have = unknown(g) ? 0 : stockOf(g.type); return { g, type: g.type, need: g.count, have, buy: Math.max(0, g.count - have) }; }),
      ...Object.entries(stock).filter(([k, n]) => n > 0 && !needed.has(k.toLowerCase())).sort((a, b) => collator.compare(a[0], b[0])).map(([k, n]) => ({ g: null, type: k, need: 0, have: n, buy: 0 })),
    ];
    const toBuy = rows.filter((r) => r.buy > 0).map((r) => `${r.buy}× ${r.g ? btype(r.g) : r.type}`).join(", ");
    const sub = toBuy ? th("shop.subtitle_buy", { total: esc(toBuy) }) : groups.length ? th("shop.subtitle_enough") : th("shop.subtitle_none");
    const stepper = (r) => (r.g && unknown(r.g) ? `<span class="t2">–</span>` : `<span class="qty-step" role="group" aria-label="${esc(t("shop.in_stock_of", { type: r.type }))}"><button data-act="stock" data-type="${esc(r.type)}" data-delta="-1" aria-label="${esc(t("shop.one_less"))}" ${r.have ? "" : "disabled"}>${ic("minus", "s18")}</button><button class="qty-n" data-act="stock-edit" data-type="${esc(r.type)}" aria-label="${esc(t("shop.set_count_of", { type: r.type }))}" title="${esc(t("shop.set_count"))}">${r.have}</button><button data-act="stock" data-type="${esc(r.type)}" data-delta="1" aria-label="${esc(t("shop.one_more"))}">${ic("plus", "s18")}</button></span>`);
    const devs = (g) => (g ? `<div class="name-2">${g.devices.map((x) => `<a href="#${esc(x.ieee)}" data-open="${esc(x.ieee)}">${esc(x.name)}</a> (${esc(facts(x))})`).join(" · ")}</div>` : "");
    const types = [...new Set(["CR2032", "CR2450", "CR2477", "CR1632", "CR123A", "AAA", "AA", ...state.data.devices.map((d) => d.battery_record?.type).filter(Boolean)])].filter((x) => !rows.some((r) => r.type.toLowerCase() === x.toLowerCase()));
    return `<div class="card"><div class="card-header">${ic("battery-alert-variant-outline")}<div><h2 class="ch">${th("shop.title")}</h2><small>${sub}</small></div></div>
      ${rows.length ? `<div class="table-wrap"><table class="dt stock"><thead><tr><th scope="col">${th("shop.col_type")}</th><th scope="col">${th("shop.col_stock")}</th><th scope="col" class="num">${th("shop.col_need")}</th><th scope="col" class="num"><span class="sr">${th("shop.col_buy")}</span></th></tr></thead><tbody>
        ${rows.map((r) => `<tr><td class="type"><div>${esc(r.g ? btype(r.g) : r.type)}</div>${devs(r.g)}</td><td>${stepper(r)}</td><td class="num">${r.need}</td><td class="num">${r.g && unknown(r.g) ? `<span class="pill">${th("shop.set_type")}</span>` : r.buy ? `<span class="buy-cell"><span class="pill warn">${th("shop.buy", { n: r.buy })}</span>${r.g && !unknown(r.g) && shopLink(r.type) ? `<a class="icon-btn" href="${esc(shopLink(r.type))}" target="_blank" rel="noopener" title="${esc(t("shop.search", { type: r.type }))}" aria-label="${esc(t("shop.search", { type: r.type }))}">${ic("cart-outline")}</a>` : ""}</span>` : `<span class="pill ok">${th("shop.enough")}</span>`}</td></tr>`).join("")}
      </tbody></table></div>` : ""}
      <div class="stock-add"><input class="field" id="stockType" list="stockTypes" placeholder="${esc(t("shop.add_placeholder"))}" aria-label="${esc(t("battery.type"))}" maxlength="40" autocomplete="off"><input class="field num" id="stockN" type="number" inputmode="numeric" min="1" max="999" value="1" aria-label="${esc(t("shop.add_count"))}"><button class="btn" data-act="stock-add">${ic("plus", "s18")}${th("shop.add")}</button>
        <datalist id="stockTypes">${types.map((x) => `<option value="${esc(x)}"></option>`).join("")}</datalist></div>
    </div>`;
  };

  // Battery day: the walk round the house lives in a dialog (batteryday.js, loaded on demand).
  const batteryDayCard = () => (state.data.devices.some((d) => d.battery_record && d.status === "active" && !d.frozen)
    ? `<div class="card"><div class="card-header">${ic("calendar-clock")}<div><h2 class="ch">${th("batday.title")}</h2><small>${th("batday.card")}</small></div></div><div class="row-actions"><button class="btn outlined" data-act="batday-open">${th("batday.open")}</button></div></div>` : "");

  // Rechargeable devices due soon: charged, not bought, so kept out of the shopping list.
  const chargingCard = () => {
    const rows = state.data.battery_charging || [];
    if (!rows.length) return "";
    const facts = (x) => [x.battery !== null && x.battery !== undefined ? `${Math.round(x.battery)} %` : t("shop.low"), x.days !== null && x.days !== undefined ? t("shop.about_days", { n: Math.max(0, Math.round(x.days)) }) : null].filter(Boolean).join(", ");
    return `<div class="card"><div class="card-header">${ic("battery-sync")}<div><h2 class="ch">${th("charge.title")}</h2><small>${th("charge.subtitle", { n: rows.length })}</small></div></div>
      <div class="table-wrap"><table class="dt stock"><thead><tr><th scope="col">${th("batlist.col_device")}</th><th scope="col">${th("charge.col_state")}</th></tr></thead><tbody>
        ${rows.map((x) => { const d = state.byIeee.get(x.ieee); return `<tr><td class="type"><a href="#${esc(x.ieee)}" data-open="${esc(x.ieee)}">${esc((d && nameOf(d)) || x.name)}</a></td><td>${esc(facts(x))}</td></tr>`; }).join("")}
      </tbody></table></div></div>`;
  };

  // Numbered rechargeable cells (state.data.battery_cells, battery_cells.py). Nothing of this shows until the first
  // one is added in Settings. Picking them at a battery change and a cell's own page are in cells.js, loaded on demand.
  const cellList = () => state.data?.battery_cells || [];
  const cellName = (c) => t(c.count > 1 ? "cells.set_n" : "cells.cell_n", { name: c.name });
  const cellNameOf = (id) => { const c = cellList().find((x) => x.id === id); return c ? c.name : null; };
  const cellFacts = (c) => [c.count > 1 ? `${c.count}× ${c.size}` : c.size, c.brand, c.capacity ? `${c.capacity} mAh` : null].filter(Boolean).join(" · ");
  const cellPlace = (c) => { const d = state.byIeee.get(c.ieee); return (d && nameOf(d)) || c.device || c.ieee; };
  // "AA" fits "AA", "Rechargeable AA" and "AA NiMH", never "AAA".
  const cellFits = (c, type) => { const words = (x) => String(x || "").toLowerCase().split(/[^a-z0-9]+/).filter(Boolean); const has = words(type); return words(c.size).every((w) => has.includes(w)); };
  // Whether a battery change of this device should ask for cells: one is in it, one fits it, or its type isn't known.
  const cellsAsk = (d) => Boolean(d) && cellList().some((c) => (c.state === "in" && c.ieee === d.ieee) || (c.state !== "retired" && (!d.battery_record?.type || cellFits(c, d.battery_record.type))));
  const cellWhy = (c) => {
    const w = c.worn, d = state.byIeee.get(w.ieee), days = (n) => t("unit.days", { n });
    return [t(`cells.why.${w.basis}`, { days: days(w.days), usual: days(w.usual), device: (d && nameOf(d)) || w.name, model: w.model }),
      w.alone ? t("cells.why.alone") : null, w.with.length ? t("cells.why.with", { cells: w.with.map(cellNameOf).filter(Boolean).join(", ") }) : null].filter(Boolean).join(" ");
  };
  const cellRow = (c, acts = "") => {
    const where = c.state === "in" ? t(c.gone ? "cells.in_gone" : "cells.in_since", { device: cellPlace(c), date: fmtDate(c.since, false) }) : c.worn ? t(`cells.state.${c.state}`) : null;
    return `<div class="row hc-row bd-row"><span class="state-ic" style="color:${c.worn ? "var(--warning)" : c.state === "ready" ? "var(--success)" : "var(--text-2)"}">${ic(c.worn ? "battery-alert-variant-outline" : c.state === "charge" ? "battery-sync" : "battery")}</span><div class="text"><div class="t1"><button class="link-btn" type="button" data-act="cell-open" data-id="${esc(c.id)}">${esc(cellName(c))}</button></div>
      <div class="t2">${esc([cellFacts(c), where, t("cells.charged_n", { n: c.charges })].filter(Boolean).join(" · "))}</div>${c.worn ? `<div class="t2">${esc(cellWhy(c))}</div>` : ""}</div>${acts ? `<span class="acts">${acts}</span>` : ""}</div>`;
  };
  const cellsCard = () => {
    const all = cellList();
    if (!all.length) return "";
    const by = (s) => all.filter((c) => c.state === s && !c.worn).sort((a, b) => collator.compare(a.name, b.name));
    const count = (s) => all.filter((c) => c.state === s).length;
    const btn = (c, action, label) => `<button class="btn outlined" data-act="cell-state" data-action="${action}" data-id="${esc(c.id)}" aria-label="${esc(`${t(label)}: ${cellName(c)}`)}">${th(label)}</button>`;
    const group = (title, rows) => (rows.length ? `<div class="sub-h">${th(title)}</div>${rows.join("")}` : "");
    const charge = by("charge"), retired = by("retired");
    return `<div class="card"><div class="card-header">${ic("battery-sync")}<div><h2 class="ch">${th("cells.title")}</h2><small>${th("cells.subtitle", { ready: count("ready"), charge: count("charge"), used: count("in") })}</small></div></div>
      ${group("cells.worn_title", all.filter((c) => c.worn).map((c) => cellRow(c, btn(c, "retire", "cells.retire"))))}
      ${group("cells.state.charge", charge.map((c) => cellRow(c, btn(c, "charged", "cells.mark_charged"))))}${count("charge") > 1 ? `<div class="row-actions"><button class="btn" data-act="cell-state" data-action="charged">${th("cells.all_charged")}</button></div>` : ""}
      ${group("cells.state.ready", by("ready").map((c) => cellRow(c)))}${group("cells.state.in", by("in").map((c) => cellRow(c)))}
      ${retired.length ? `<details class="cells-old"><summary>${th("cells.retired_n", { n: retired.length })}</summary>${retired.map((c) => cellRow(c)).join("")}</details>` : ""}
      <div class="row-actions"><button class="btn outlined" data-act="cell-add">${ic("plus", "s18")}${th("cells.add")}</button></div></div>`;
  };

  // Next battery: the device's own estimate, or its model's typical life (battery_est_source "model").
  const batMonth = (iso) => intl((l) => new Date(`${iso.slice(0, 7)}-15T12:00:00`).toLocaleDateString(l, { month: "short", year: "numeric" }));
  const batDue = (m) => (m.battery_est_source === "time" && m.battery_time?.due ? m.battery_time.due : m.battery_est_source === "model" && m.battery_model?.due ? m.battery_model.due : new Date(Date.now() + m.battery_estimate_days * 86400000).toISOString().slice(0, 10));
  const batLife = (bm) => { const lo = Math.max(1, Math.round(bm.low_days / 30.44)), hi = Math.max(1, Math.round(bm.high_days / 30.44)); return lo === hi ? t("battery.life_about", { n: lo }) : t("battery.life_range", { low: lo, high: hi }); };
  // A level that can't be trusted (metrics.battery_trust, see battery_trust.py): the pill, and one line
  // saying why and what the estimate is now based on (battery_time: how long the last battery lasted).
  const batSpan = (n) => (n < 14 ? t("battery.span_days", { n }) : n < 60 ? t("battery.span_weeks", { n: Math.round(n / 7) }) : t("battery.span_months", { n: Math.round(n / 30.44) }));
  const batTrustPill = (d) => (d.metrics?.battery_trust ? `<span class="pill warn">${th("battery.untrusted")}</span>` : "");
  const batTrustLine = (d) => {
    const m = d.metrics || {}, bt = m.battery_time, why = t(`battery.untrusted_why.${m.battery_trust.reason}`);
    if (!bt) return `${why} ${t("battery.untrusted_none")}`;
    const left = bt.days_left <= 0 ? t("battery.untrusted_due") : t("battery.untrusted_left", { span: batSpan(bt.days_left) });
    return `${why} ${t(bt.from === "model" ? "battery.untrusted_model" : "battery.untrusted_device", { left })}`;
  };
  const batFrom = (d) => { const m = d.metrics || {}; return m.battery_trust ? (m.battery_time ? `<span class="pill">${th(m.battery_time.from === "model" ? "batlist.from_model_avg" : "batlist.from_last")}</span>` : `<span class="pill">${th("batlist.no_match")}</span>`) : d.battery_record?.unreliable ? `<span class="pill">${th("battery.unreliable_short")}</span>` : m.battery_est_source === "model" ? `<span class="pill" title="${esc(t("battery.based_on_value", { model: m.battery_model.model, type: m.battery_model.type, n: m.battery_model.devices, life: batLife(m.battery_model) }))}">${th("batlist.from_model", { n: m.battery_model.devices })}</span>` : m.battery_est_source === "device" ? `<span class="pill ok">${th("batlist.from_device")}</span>` : `<span class="pill">${th("batlist.no_match")}</span>`; };
  // Upkeep > Batteries: every battery device's next battery and where the date comes from.
  const nextBatteryCard = () => {
    const devs = state.data.devices.filter((d) => d.battery_record && d.status === "active" && !d.frozen);
    if (!devs.length) return "";
    const est = (d) => d.metrics?.battery_estimate_days;
    devs.sort((a, b) => (est(a) ?? Infinity) - (est(b) ?? Infinity) || collator.compare(nameOf(a) || a.ieee, nameOf(b) || b.ieee));
    const due = (d) => { const m = d.metrics || {}; return m.battery_estimate_days == null ? `<span class="muted">${th(m.battery_trust ? "battery.no_estimate_yet" : "batlist.learning")}</span>` : m.battery_estimate_days <= 0 ? th("trends.now") : esc(batMonth(batDue(m))); };
    return `<div class="card"><div class="card-header">${ic("battery")}<div><h2 class="ch">${th("batlist.title")}</h2><small>${th("batlist.subtitle")}</small></div></div>
      <div class="table-wrap"><table class="dt stock next"><thead><tr><th scope="col">${th("batlist.col_device")}</th><th scope="col" class="num">${th("devices.col.battery")}</th><th scope="col">${th("batlist.col_due")}</th><th scope="col">${th("batlist.col_from")}</th></tr></thead><tbody>
        ${devs.map((d) => `<tr><td class="type"><a href="#${esc(d.ieee)}" data-open="${esc(d.ieee)}">${esc(nameOf(d) || d.ieee)}</a>${d.metrics?.battery_trust ? ` ${batTrustPill(d)}<div class="name-2">${esc(batTrustLine(d))}</div>` : ""}</td><td class="num tnum">${typeof d.battery === "number" ? `${Math.round(d.battery)} %` : "—"}</td><td>${due(d)}</td><td>${batFrom(d)}</td></tr>`).join("")}
      </tbody></table></div></div>`;
  };

  // Battery brands: the saved list (Settings > Battery brands) and the last one used per battery type (to prefill).
  const brandList = () => state.data?.battery_brand_list || [];
  const lastBrandFor = (type) => {
    const last = state.data.battery_brands?.last_brand || {}, want = String(type || "Unknown type").toLowerCase();
    const k = Object.keys(last).find((x) => x.toLowerCase() === want);
    return k === undefined ? "" : last[k];
  };
  // keep: a brand already on the record stays selectable even when it has left the list, so saving doesn't clear it.
  const brandField = (value, keep = false) => {
    const list = brandList(), match = list.find((x) => x.toLowerCase() === String(value || "").toLowerCase());
    const opts = [...list];
    if (!match && value && keep) opts.unshift(value);
    const sel = match || (keep ? value : "");
    return `<label>${th("battery.brand")}<select class="field" id="cBrand"><option value="">${th("battery.no_brand")}</option>${opts.map((x) => `<option value="${esc(x)}" ${x === sel ? "selected" : ""}>${esc(x)}</option>`).join("")}</select></label>
    <button class="link-btn manage-brands" type="button" data-act="manage-brands">${th("battery.manage_brands")}</button>`;
  };
  // Average life per brand and battery type, from batteries that ran out (change to next change on one device).
  // What one battery costs a month is small change: under 0.10 it shows two figures that count, not two decimals.
  const brandMoney = (n) => money(n, undefined, n < 0.1 ? { maximumSignificantDigits: 2 } : undefined);
  // Which brand does better, only from device models that used up both (battery_verdict.py).
  const brandCompare = (g) => {
    if (g.brands.length < 2) return "";
    if (!(g.compare || []).length) return `<p class="tnote">${th("brands.compare_none")}</p>`;
    const line = (c) => {
      const best = c.best, other = c.other, longer = c.life_pct >= 0;
      const say = !c.clear ? t("brands.compare_unclear", { best, other })
        : c.basis === "cost" ? `${t("brands.compare_cost", { best, other, pct: c.cost_pct })} ${c.life_pct ? t(longer ? "brands.compare_longer" : "brands.compare_shorter", { pct: Math.abs(c.life_pct) }) : ""}`
          : `${t("brands.compare_life", { best, other, pct: c.life_pct })} ${t("brands.compare_no_price")}`;
      return `<div class="row hc-row"><span class="state-ic" style="color:${c.clear ? "var(--success)" : "var(--text-2)"}">${ic(c.clear ? "check" : "help-circle-outline")}</span><div class="text"><div class="t1">${esc(say)}</div><div class="t2">${esc(t("brands.compare_from", { best, other, a: c.best_lives, b: c.other_lives }))} ${th("brands.compare_models", { n: c.models })}</div></div></div>`;
    };
    return g.compare.map(line).join("");
  };
  const brandCard = () => {
    const types = state.data.battery_brands?.types || [];
    if (!types.length) return "";
    const price = (g, b) => (g.type === "Unknown type" ? "" : `<button class="link-btn" type="button" data-act="brand-price" data-type="${esc(g.type)}" data-brand="${esc(b.brand)}" aria-label="${esc(t("brands.price_of", { brand: b.brand, type: g.type }))}">${b.price == null ? th("brands.price_set") : th(b.own_price ? "brands.price_own" : "brands.price_type", { price: esc(money(b.price)) })}</button>`);
    const row = (g, b, top) => {
      const facts = [b.intervals ? t("brands.used_up", { n: b.intervals }) : null, b.early ? t("brands.early", { n: b.early }) : null, b.in_use ? t("brands.in_use", { n: b.in_use }) : null, b.month_cost == null ? null : t("brands.month_cost", { price: brandMoney(b.month_cost) })];
      if (b.average_days !== null && b.average_days !== undefined && b.shortest_days !== b.longest_days) facts.splice(1, 0, t("brands.range", { min: b.shortest_days, max: t("unit.days", { n: b.longest_days }) }));
      const enough = b.average_days !== null && b.average_days !== undefined;
      const pct = enough && top ? Math.max(4, Math.round((b.average_days / top) * 100)) : 0;
      return `<div class="brand-row"><div class="top"><span>${esc(b.brand)}</span><b>${enough ? th("brands.average", { n: b.average_days }) : `<span class="muted">${th("brands.not_enough")}</span>`}</b></div>
        ${enough ? `<div class="bar" aria-hidden="true"><i style="width:${pct}%"></i></div>` : ""}<div class="t2">${esc(facts.filter(Boolean).join(" · "))}</div>${price(g, b)}</div>`;
    };
    return `<div class="card"><div class="card-header">${ic("battery")}<div><h2 class="ch">${th("brands.title")}</h2><small>${th("brands.subtitle")}</small></div></div>
      ${types.map((g) => { const top = Math.max(0, ...g.brands.map((b) => b.average_days || 0)); return `<div class="brand-type">${esc(g.type === "Unknown type" ? t("shop.unknown_type") : g.type)}</div>${g.brands.map((b) => row(g, b, top)).join("")}${brandCompare(g)}`; }).join("")}
    </div>`;
  };

  // ------------------------------------------------------------ broken automations in Home Assistant
  // state.data.broken_automations (automation_refs.py), null without Home Assistant: automations, scripts and scenes that name a device or
  // entity that is gone or disabled. Shepherd only lists them; Open goes to Home Assistant's own editor.
  const autoRef = (r) => {
    const d = r.ieee && state.byIeee.get(r.ieee);
    const link = d ? ` <a href="#${esc(d.ieee)}" data-open="${esc(d.ieee)}">${th("autos.show_device")}</a>` : "";
    const name = r.type === "entity" && /\./.test(r.ref) ? r.ref : r.entity_id || r.name || "";
    const shown = name ? `<b translate="no">${esc(name)}</b>` : "";
    const why = r.now ? th("autos.renamed", { now: `<b translate="no">${esc(r.now)}</b>` })
      : th(`autos.${r.type}_${r.why === "disabled" ? "disabled" : "missing"}`);
    const unnamed = () => `${th(r.type === "device" ? "autos.unnamed_device" : "autos.unnamed_entity")} <span class="muted">(${th("autos.id", { id: esc(r.ref.slice(0, 8)) })})</span>`;
    return `<div class="t2">${shown ? `${shown} · ${why}` : unnamed()}${link}</div>`;
  };
  const automationsCard = () => {
    const a = state.data.broken_automations;
    if (!a) return "";
    const n = a.items.length;
    const sub = !a.at ? t("autos.not_checked") : n ? t("autos.subtitle", { n }) : t("autos.none");
    const row = (x) => `<div class="row auto-row"><span class="state-ic" style="color:${x.off ? "var(--text-2)" : "var(--warning)"}">${ic("robot-outline")}</span>
      <div class="text"><div class="t1">${esc(x.name)} <span class="pill">${th(`used_by.type_${x.kind}`)}</span>${x.off ? ` <span class="pill">${th("autos.off")}</span>` : ""}</div>${x.refs.map(autoRef).join("")}${x.more ? `<div class="t2">${th("autos.more", { n: x.more })}</div>` : ""}${x.id ? "" : `<div class="t2">${th("used_by.no_editor")}</div>`}</div>
      <span class="acts">${x.id ? `<a class="btn" href="/config/${esc(x.kind)}/edit/${esc(encodeURIComponent(x.id))}" target="_top" aria-label="${esc(t("autos.open_name", { name: x.name }))}">${th("common.open")}${ic("open-in-new", "s18")}</a>` : ""}<button class="btn" data-act="ghost-ignore" data-key="broken_automation:${esc(x.entity_id)}" data-name="${esc(x.name)}" aria-label="${esc(t("autos.ignore_name", { name: x.name }))}">${th("common.ignore")}</button></span></div>`;
    const notes = [a.at ? th("autos.checked", { when: esc(relTime(a.at, true)) }) : null, a.waiting ? th("autos.waiting", { n: a.waiting }) : null, a.ignored ? th("autos.ignored", { n: a.ignored }) : null].filter(Boolean);
    return `<div class="card"><div class="card-header">${ic("robot-outline")}<div><h2 class="ch">${th("autos.title")}</h2><small>${esc(sub)}</small></div></div>
      ${a.items.map(row).join("")}${notes.length ? `<p class="tnote">${notes.join(" ")}</p>` : ""}
      <div class="card-actions"><button class="btn" data-act="autos-check">${ic("refresh", "s18")}${th("autos.check")}</button></div></div>`;
  };

  // ------------------------------------------------------------ automations at risk
  // state.data.automations_at_risk (automation_risk.py), null without Home Assistant: the automations that lean on a device with a
  // problem, worst first. Simple mode leaves out the small risks and only counts them.
  const RISK_LIMIT = 5;
  const RISK_TONE = { now: ["var(--error)", "err"], likely: ["var(--warning)", "warn"], maybe: ["var(--text-2)", ""] };
  const riskDevice = (ieee) => {
    const d = state.byIeee.get(ieee);
    return d ? `<a href="#${esc(ieee)}" data-open="${esc(ieee)}">${esc(nameOf(d) || ieee)}</a>` : `<b>${esc(ieee)}</b>`;
  };
  const riskWhy = (r) => {
    if (r.k === "router") return th("autorisk.why.router", { name: riskDevice(r.router) });
    if (r.k === "outages") return th(r.pct ? "autorisk.why.outages" : "autorisk.why.outages_short", { n: r.n, pct: r.pct });
    if (r.k === "battery_soon" && r.n) return th("autorisk.why.battery_days", { n: r.n });
    return th(`autorisk.why.${r.k}`);
  };
  const automationRiskCard = () => {
    const a = state.data.automations_at_risk;
    if (!a) return "";
    const items = isSimple() ? a.items.filter((x) => x.level !== "maybe") : a.items;
    const small = a.items.length - items.length;
    const shown = state.autoRiskAll ? items : items.slice(0, RISK_LIMIT);
    const sub = !a.at ? t("autos.not_checked") : items.length ? t("autorisk.subtitle", { n: items.length }) : t(!a.checked ? "autorisk.no_use" : small ? "autorisk.none_big" : "autorisk.none");
    const row = (x) => `<div class="row auto-row"><span class="state-ic" style="color:${RISK_TONE[x.level][0]}">${ic("robot-outline")}</span>
      <div class="text"><div class="t1">${esc(x.name)} <span class="pill">${th(`used_by.type_${x.kind}`)}</span> <span class="pill ${RISK_TONE[x.level][1]}">${th(`autorisk.level.${x.level}`)}</span></div>
      <div class="t2">${riskDevice(x.ieee)}: ${x.reasons.map(riskWhy).join("; ")}</div>
      <div class="t2">${x.role === "uses" ? "" : `${th(`autorisk.role.${x.kind === "scene" ? "scene" : x.role}`)} `}${th(`autorisk.do.${x.reasons[0].k}`)}</div>${x.more ? `<div class="t2">${th("autorisk.more", { n: x.more })}</div>` : ""}</div>
      ${x.id ? `<span class="acts"><a class="btn" href="/config/${esc(x.kind)}/edit/${esc(encodeURIComponent(x.id))}" target="_top" aria-label="${esc(t("autos.open_name", { name: x.name }))}">${th("common.open")}${ic("open-in-new", "s18")}</a></span>` : ""}</div>`;
    const notes = !a.at ? [] : [a.checked ? th("autorisk.checked", { n: a.checked, fine: a.fine }) : null, a.unknown ? th("autorisk.unknown", { n: a.unknown }) : null,
      small ? th("autorisk.small", { n: small }) : null, a.off ? th("autorisk.off", { n: a.off }) : null, th("autorisk.read", { when: esc(relTime(a.at, true)) })].filter(Boolean);
    return `<div class="card"><div class="card-header">${ic("robot-outline")}<div><h2 class="ch">${th("autorisk.title")}</h2><small>${esc(sub)}</small></div></div>
      ${shown.map(row).join("")}${notes.length ? `<p class="tnote">${notes.join(" ")}</p>` : ""}
      ${shown.length < items.length ? `<div class="card-actions"><button class="btn" data-act="autorisk-all">${th("autorisk.show_all", { n: items.length })}</button></div>` : ""}</div>`;
  };

  // ------------------------------------------------------------ leftovers in Home Assistant
  // Zigbee2MQTT devices still in HA after leaving Zigbee2MQTT. Removing them always goes through the dialog.
  const leftoverLine = (x) => [x.successor ? t("leftover.replaced_by", { name: x.successor.name }) : x.removed_at ? t("leftover.removed_on", { date: fmtDate(x.removed_at, false) }) : t("leftover.not_in_z2m"),
    t("leftover.entities", { n: x.entities })].join(" · ");
  const leftoverUse = (x) => [x.automations ? t("leftover.automations", { n: x.automations }) : null, x.scripts ? t("leftover.scripts", { n: x.scripts }) : null].filter(Boolean);
  const leftoverIc = (x) => { const d = state.byIeee.get(x.ieee); return d ? stateIc(d) : `<span class="state-ic off">${ic("zigbee")}</span>`; };
  const leftoverCard = () => {
    // A leftover on a tracked network shows under that network; one the tracker doesn't know, or from a
    // network it no longer tracks, shows on every network.
    const shown = new Set(netsShown());
    const list = (state.data.ha_leftovers || []).filter((x) => { const d = state.byIeee.get(x.ieee); return !d?.instance || !state.data.instances.includes(d.instance) || shown.has(d.instance); });
    if (!list.length) return "";
    return `<div class="card"><div class="card-header">${ic("home-assistant")}<div><h2 class="ch">${th("leftover.title")}</h2><small>${th("leftover.subtitle", { n: list.length })}</small></div></div>
      ${list.map((x) => `<div class="row">${leftoverIc(x)}<div class="text"><div class="t1">${esc(x.name)}</div><div class="t2">${esc(leftoverLine(x))}</div></div></div>`).join("")}
      <div class="card-actions"><button class="btn" data-act="leftovers">${ic("delete", "s18")}${th("leftover.review")}</button></div></div>`;
  };
  const leftoverNone = () => `<div class="card"><div class="card-header">${ic("home-assistant")}<div><h2 class="ch">${th("leftover.title")}</h2><small>${th("leftover.none_text")}</small></div></div></div>`;

  // ------------------------------------------------------------ stale retained messages (Network > Broker)
  const RET_REASONS = ["old_name", "removed", "discovery"];
  const RET_PAGE = 10;
  const retWhy = (x) => {
    const when = x.since ? t(x.reason === "old_name" ? "ret.renamed_ago" : "ret.removed_ago", { when: relTime(x.since, true) }) : null;
    const who = x.name || x.ieee;
    const why = x.reason === "old_name"
      ? (x.availability ? th("ret.old_name_state", { name: `<b>${esc(who)}</b>`, state: esc(t(x.availability === "online" ? "more.availability.online" : "more.availability.offline")) }) : th("ret.old_name", { name: `<b>${esc(who)}</b>` }))
      : x.reason === "removed" ? (x.name ? th("ret.removed", { name: esc(x.name) }) : th("ret.removed_unnamed"))
      : th("ret.discovery", { name: esc(who) });
    return [why, when ? esc(when) : null].filter(Boolean).join(" · ");
  };
  const retShown = () => { const list = state.data.retained?.stale || []; return state.retFilter === "all" ? list : list.filter((x) => x.reason === state.retFilter); };
  const retainedCard = () => {
    const r = state.data.retained || {};
    const list = r.stale || [], n = r.total || 0, c = r.counts || {};
    const shown = retShown(), rows = state.retAll ? shown : shown.slice(0, RET_PAGE);
    const when = r.scanned_at ? new Date(r.scanned_at * 1000).toISOString() : null;
    const status = r.running ? t("ret.scanning") : r.error ? t("ret.failed", { error: r.error }) : when ? t("ret.last_scan", { when: relTime(when, true) }) : t("ret.not_scanned");
    const chip = (k, count) => `<button class="chip" data-act="ret-filter" data-kind="${k}" aria-pressed="${state.retFilter === k}">${ic("check")}${th(`ret.chip.${k}`)} <span class="n">${count}</span></button>`;
    const row = (x) => `<div class="row"><span class="state-ic warn">${ic("content-copy")}</span><div class="text"><div class="t1 mono">${esc(x.topic)}</div><div class="t2"><span translate="no" class="mono">${esc(x.payload)}</span> · ${retWhy(x)}</div></div>
      <div class="acts"><button class="btn danger" data-act="ret-clear" data-topic="${esc(x.topic)}">${th("ret.clear")}</button></div></div>`;
    const body = !n ? (r.ready ? emptyState("check", th("ret.none"), `<p>${th("ret.none_text")}</p>`) : "")
      : `<div class="chips" role="group" aria-label="${esc(t("ret.title"))}" style="padding:0 16px 8px">${chip("all", n)}${RET_REASONS.filter((k) => c[k]).map((k) => chip(k, c[k])).join("")}</div>${rows.map(row).join("")}`;
    return `<div class="card"><div class="card-header">${ic("content-copy")}<div><h2 class="ch">${th("ret.title")}${n ? ` <span class="badge warn">${n}</span>` : ""}</h2><small>${th("ret.subtitle")}</small></div></div>
      <p class="tnote">${esc(status)}${r.truncated ? ` ${th("ret.truncated")}` : ""}</p>
      ${body}
      ${n ? `<p class="tnote">${th("ret.note")}</p>` : ""}
      <div class="card-actions">${shown.length > rows.length ? `<button class="btn" data-act="ret-more">${th("ret.show_all", { n: shown.length })}</button>` : ""}<button class="btn${r.running ? " busy" : ""}" data-act="ret-scan" ${r.running ? "disabled" : ""}>${ic("refresh", "s18")}${th("ret.rescan")}</button>${shown.length ? `<button class="btn filled" data-act="ret-clear-all">${th("ret.clear_all", { n: shown.length })}</button>` : ""}</div></div>`;
  };
  const retClear = async (topics) => {
    const ok = await confirmDialog({ title: t("ret.confirm_title", { n: topics.length }), ok: t("ret.clear"), danger: true, filled: true,
      html: `<p>${th("ret.confirm_text")}</p>${topics.length <= 5 ? `<p>${topics.map((x) => `<span translate="no" class="mono">${esc(x)}</span>`).join("<br>")}</p>` : ""}` });
    if (!ok) return;
    try { const r = await api("api/retained/clear", { topics }); snack(t("ret.cleared", { n: r.cleared.length })); load(); } catch (err) { snack(err.message, 5000); }
  };
  // ------------------------------------------------------------ MQTT broker statistics (Network > Broker)
  // Mosquitto's $SYS topics: fetched on their own (api/broker) while the tab is open, since they change
  // every few seconds and would otherwise reload the whole device list.
  const brokerNow = () => state.broker?.data || state.data.broker || null;
  const loadBroker = async () => {
    if (state.broker?.busy) return;
    state.broker = { ...(state.broker || {}), busy: true };
    try { state.broker = { data: await api("api/broker"), at: Date.now() }; } catch (e) { state.broker = { ...(state.broker || {}), busy: false, at: Date.now() }; return; }
    if (state.view === "network" && state.sub.network === "broker" && !$("#confirmDlg").open && partReady("network")) renderNetwork();
  };
  const fmtUptime = (s) => { const d = Math.floor(s / 86400), h = Math.floor((s % 86400) / 3600); return d ? t("broker.uptime_dh", { d, h }) : span(s); };
  const fmtNum = (n) => num1(Number(n));
  const brokerCard = () => {
    const b = brokerNow();
    if (!state.broker?.at || Date.now() - state.broker.at > 25000) setTimeout(loadBroker, 0);
    const head = (small) => `<div class="card-header">${ic("signal")}<div><h2 class="ch">${th("broker.title")}</h2><small>${small}</small></div></div>`;
    if (!b || b.state === "waiting") return `<div class="card">${head(th("broker.subtitle"))}<p class="tnote">${th("broker.waiting")}</p></div>`;
    if (b.state === "off") return `<div class="card">${head(th("broker.subtitle"))}<p class="tnote">${th("broker.off")}</p><div class="card-actions"><button class="btn" data-view="settings">${th("broker.open_settings")}</button></div></div>`;
    if (b.state === "none") return `<div class="card">${head(th("broker.subtitle"))}<p class="tnote">${th("broker.none")}</p></div>`;
    const cell = (label, value, bad = false) => `<div><small>${label === "broker.retained" ? term("retained", th(label)) : th(label)}</small><b${bad ? ' style="color:var(--error-text)"' : ""}>${value ?? "–"}</b></div>`;
    const hours = b.hours || [];
    const now = Math.floor(Date.now() / 3600000) * 3600;
    const slots = Array.from({ length: 24 }, (_, i) => now - (23 - i) * 3600);
    const byHour = new Map(hours.map((h) => [h.hour, h]));
    const vals = hours.map((h) => h.per_min).filter((v) => v !== null);
    const hi = Math.max(1, ...vals);
    const hov = slots.map((ts) => { const h = byHour.get(ts); return [null, null, fmtHover(ts, true), !h || h.per_min === null ? t("chart.no_data") : `${t("broker.per_min", { n: fmtNum(h.per_min) })}${h.dropped ? ` · ${t("broker.dropped_n", { n: h.dropped })}` : ""}`]; });
    const bars = slots.map((ts, i) => {
      const h = byHour.get(ts), label = esc(`${hov[i][2]}: ${hov[i][3]}`);
      if (!h || h.per_min === null) return `<i class="gap" role="img" aria-label="${label}"></i>`;
      return `<i class="${h.dropped ? "bad" : ""}" style="height:${Math.max(2, (h.per_min / hi) * 100).toFixed(1)}%" role="img" aria-label="${label}"></i>`;
    }).join("");
    const drop = b.last_drop;
    const sub = [b.version ? esc(b.version) : null, b.seen_at ? esc(t("broker.updated", { when: relTime(b.seen_at, true) })) : null].filter(Boolean).join(" · ");
    return `<div class="card">${head(sub || th("broker.subtitle"))}
      ${b.state === "stale" ? `<p class="tnote">${th("broker.stale")}</p>` : ""}
      <div class="info-grid four">${cell("broker.clients", b.clients !== undefined ? fmtNum(b.clients) : null)}${cell("broker.retained", b.retained !== undefined ? fmtNum(b.retained) : null)}${cell("broker.dropped_24h", fmtNum(b.dropped_24h || 0), b.dropped_24h > 0)}${cell("broker.uptime", b.uptime !== undefined ? esc(fmtUptime(b.uptime)) : null)}</div>
      <div class="sub-h">${th("broker.chart_title")}${b.received_1min !== undefined ? ` · ${th("broker.now", { n: esc(fmtNum(b.received_1min)) })}` : ""}</div>
      ${vals.length ? `<div class="ping-bars" role="group" aria-label="${esc(t("broker.chart_title"))}" ${hoverAttrs("broker", { bars: true, p: hov })}>${bars}</div>
      <div class="chart-axis"><span>${esc(fmtTick(slots[0], 86400))}</span><span>${esc(fmtTick(slots[23], 86400))}</span></div>` : `<p class="tnote">${th("broker.chart_empty")}</p>`}
      ${drop ? `<div class="alerts" style="padding:0 16px 16px"><div class="alert" style="--a:var(--error)">${ic("alert")}<div class="body"><b>${th("broker.drop_head", { n: drop.n, time: esc(fmtTime(drop.at)) })}</b> ${th("broker.drop_text")}</div></div></div>` : ""}
    </div>`;
  };
  const leftoverOk = () => { const n = document.querySelectorAll('#cText input[name="lo"]:checked').length; $("#cOk").textContent = t("leftover.remove_n", { n }); $("#cOk").disabled = !n; };

