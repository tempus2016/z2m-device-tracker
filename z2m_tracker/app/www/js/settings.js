// Shepherd sidebar script, part 8 of 12 (settings): Settings.
// Plain scripts with no build step: they share one global scope. lazy.js loads this one on demand.
"use strict";
  // ------------------------------------------------------------ settings
  // Settings card: what Shepherd stores on disk by kind, how fast each grows, and Trim… where a trim is safe.
  // The sizes come from api/storage after the page is drawn, so only this card's body is redrawn.
  // One muted line under the language picker when the language in use has machine-filled text (count from i18n/index.json).
  const machineNote = () => ((I18N.langs.find((l) => l.code === I18N.code) || {}).machine > 0 ? `<div class="t2" id="langMachine">${th("settings.language_machine")} <a href="${TRANSLATIONS_PAGE}#lang-${encodeURIComponent(I18N.code)}" target="_blank" rel="noopener">${th("settings.language_machine_help")}</a></div>` : "");
  const diskGrowth = (g) => (g == null ? th("disk.no_growth") : Math.abs(g) < 1024 ? th("disk.steady") : th(g > 0 ? "disk.grows" : "disk.shrinks", { size: esc(fmtSize(Math.abs(g))) }));
  const diskBody = () => {
    const D = state.disk;
    if (!D) return `<div class="card-content muted" role="status">${state.diskErr ? th("disk.load_failed", { error: esc(state.diskErr) }) : th("common.loading")}</div>`;
    const row = (title, size, growth, ctl) => `<div class="set-row"><div class="text"><div class="t1">${title}</div><div class="t2">${esc(fmtSize(size))} · ${diskGrowth(growth)}</div></div>${ctl ? `<div class="ctl">${ctl}</div>` : ""}</div>`;
    const trim = (g) => (g.trim && g.size ? `<button class="btn" data-act="disk-trim" data-group="${esc(g.key)}" aria-label="${esc(t("disk.trim_label", { name: t(`disk.group.${g.key}`) }))}">${th("disk.trim")}</button>` : "");
    return row(th("disk.total"), D.total, D.growth, "") + D.groups.map((g) => row(th(`disk.group.${g.key}`), g.size, g.growth, trim(g))).join("") + `<p class="tnote src-foot">${th("disk.note")}</p>`;
  };
  const diskCard = () => `<div class="card" data-section="disk"><div class="card-header"><div><h2 class="ch">${th("disk.title")}</h2><small>${th("disk.desc")}</small></div></div><div id="diskBody">${diskBody()}</div></div>`;
  const diskDraw = () => { const el = $("#diskBody"); if (!el) return; el.innerHTML = diskBody(); if (state.view === "settings" && setFiltering()) applySetSearch(); };
  const diskRefresh = async () => {
    try { state.disk = await api("api/storage"); state.diskErr = null; } catch (err) { state.diskErr = err.message; }
    diskDraw();
  };
  // Trim…: asks the app what each age would delete, shows exactly that, and deletes only after a confirm.
  const diskTrim = async (b) => {
    const group = b.dataset.group, D = state.disk;
    if (!D) return;
    let plans;
    b.disabled = true;
    try { plans = (await api(`api/storage/plan?group=${encodeURIComponent(group)}`)).plans; } catch (err) { snack(err.message, 5000); return; } finally { b.disabled = false; }
    const name = t(`disk.group.${group}`), age = (days) => t("disk.age", { n: Number(days) });
    const what = (days) => { const p = plans[days]; return p?.count ? t(`disk.what.${group}`, { n: p.count, age: age(days), size: fmtSize(p.bytes) }) : t("disk.nothing", { age: age(days) }); };
    // Starts on the oldest age that has something to delete: the smallest trim that does anything.
    const start = [...D.ages].reverse().find((a) => plans[a]?.count) ?? D.ages[D.ages.length - 1];
    const show = () => { const sel = $("#diskAge"); if (!sel) return; $("#diskWhat").textContent = what(sel.value); $("#cOk").disabled = !plans[sel.value]?.count; };
    const onAge = (e) => { if (e.target.id === "diskAge") show(); };
    const backup = group === "history" || group === "trends";
    $("#confirmDlg").addEventListener("change", onAge);
    const shown = confirmDialog({ title: t("disk.trim_title", { name }), ok: t("disk.delete"), danger: true, filled: true,
      html: `<p>${th(`disk.about.${group}`)}</p>
        <div class="form"><label class="wide">${th("disk.older_than")}<select class="field" id="diskAge">${D.ages.map((a) => `<option value="${a}" ${a === start ? "selected" : ""}>${esc(age(a))}</option>`).join("")}</select></label></div>
        <p id="diskWhat" aria-live="polite"></p>
        <p><b>${th(backup ? "disk.irreversible_backup" : "disk.irreversible")}</b></p>
        ${backup ? `<a class="btn outlined" href="api/backup" download>${ic("download", "s18")}${th("restore.download_current")}</a>` : ""}` });
    show();
    const ok = await shown;
    $("#confirmDlg").removeEventListener("change", onAge);
    const days = Number($("#diskAge")?.value);
    if (!ok || !plans[days]?.count) return;
    try {
      const r = await api("api/storage/trim", { group, days });
      state.disk = r.storage; diskDraw();
      snack(r.count ? t("disk.done", { n: r.count, size: fmtSize(r.bytes) }) : t("disk.done_none"), 4000);
      load();
    } catch (err) { snack(err.message, 5000); }
  };
  // Settings card: storage groups and the devices in storage now.
  const storageCard = (autoRow) => {
    const groups = state.data?.storage_groups || [];
    const devs = (state.data?.devices || []).filter((d) => d.stored && d.status !== "removed").sort((x, y) => (nameOf(x) || x.ieee).localeCompare(nameOf(y) || y.ieee));
    const gname = (id) => groups.find((g) => g.id === id)?.name;
    const gid = (g) => `data-id="${esc(g.id)}"`;
    const groupRows = groups.length ? groups.map((g) => `<div class="set-row"><div class="text"><div class="t1">${esc(g.name)}</div><div class="t2">${th("storage.group_count", { stored: g.stored, n: g.devices.length })}</div></div><div class="ctl">
        ${g.stored < g.active ? `<button class="btn" data-act="sg-store" ${gid(g)} data-v="1">${ic("archive-outline", "s18")}${th("storage.store_all")}</button>` : ""}
        ${g.stored ? `<button class="btn" data-act="sg-store" ${gid(g)} data-v="0">${ic("archive-arrow-up-outline", "s18")}${th("storage.back_all")}</button>` : ""}
        <button class="icon-btn" data-act="sg-edit" ${gid(g)} aria-label="${esc(t("storage.edit", { name: g.name }))}" title="${esc(t("storage.edit", { name: g.name }))}">${ic("pencil")}</button>
        <button class="icon-btn" data-act="sg-remove" ${gid(g)} aria-label="${esc(t("storage.remove", { name: g.name }))}" title="${esc(t("storage.remove", { name: g.name }))}">${ic("delete")}</button></div></div>`).join("")
      : `<div class="card-content muted">${th("storage.no_groups")}</div>`;
    const devRows = devs.map((d) => `<div class="set-row"><div class="text"><div class="t1">${esc(nameOf(d) || d.ieee)}</div><div class="t2">${[th("storage.since", { date: esc(fmtDate(d.stored.since, false)) }), d.stored.group && gname(d.stored.group) ? esc(gname(d.stored.group)) : ""].filter(Boolean).join(" · ")}</div></div><div class="ctl"><button class="btn" data-act="stored-back" data-ieee="${esc(d.ieee)}">${th("storage.back")}</button></div></div>`).join("");
    return `<div class="card" data-section="storage"><div class="card-header"><div><h2 class="ch">${th("storage.title")}</h2><small>${th("storage.desc")}</small></div></div>
        ${autoRow}
        <div class="set-row"><div class="text"><div class="t1">${th("storage.groups")}</div><div class="t2">${th("storage.groups_desc")}</div></div><div class="ctl"><button class="btn" data-act="sg-new">${ic("plus", "s18")}${th("storage.new_group")}</button></div></div>
        ${groupRows}
        <div class="set-row"><div class="text"><div class="t1">${th("storage.stored_now")}</div><div class="t2">${devs.length ? th("storage.stored_now_n", { n: devs.length }) : th("storage.stored_none")}</div></div></div>
        ${devRows}
      </div>`;
  };
  // Settings → Sources: what is read, and the Wi-Fi integration tick list (saved live, no restart).
  const SOURCE_ROWS = [["z2m", "Zigbee2MQTT", "zigbee"], ["zha", "ZHA", "zigbee"], ["matter", "Matter", "chip"], ["bluetooth", "Bluetooth", "bluetooth"], ["wifi", null, "wifi"], ["zwave", "Z-Wave", "router-wireless"], ...Object.entries(HUBS).map(([key, label]) => [key, label, "lightbulb"]), ["picked", null, "home-assistant"]];
  // Under the Picked devices row: what is picked, with its problem if it has one, its limit and the way out.
  const picksBlock = (P) => {
    const row = (p) => {
      const what = p.kind === "device" ? (p.problem || !p.read ? t("picks.device") : t("picks.device_n", { n: p.entities || 0 })) : p.entity_id;
      const line = [what, p.every ? t("picks.every_n", { n: p.every }) : ""].filter(Boolean).join(" · ");
      const bad = !p.read ? "" : p.problem ? th(`picks.problem.${p.problem}`) : p.covered ? th("picks.covered_note", { source: esc(p.covered) }) : "";
      return `<div class="set-row"><div class="text"><div class="t1">${esc(p.name)}</div><div class="t2 pick-id">${esc(line)}</div>${bad ? `<div class="t2 ob-bad">${bad}</div>` : !p.read ? `<div class="t2">${th("picks.waiting")}</div>` : ""}</div><div class="ctl"><button class="icon-btn" data-act="pick-limit" data-key="${esc(p.key)}" aria-label="${esc(t("picks.limit_of", { name: p.name }))}" title="${esc(t("picks.limit"))}">${ic("pencil", "s18")}</button><button class="icon-btn" data-act="pick-remove" data-key="${esc(p.key)}" aria-label="${esc(t("picks.remove_of", { name: p.name }))}" title="${esc(t("common.remove"))}">${ic("delete", "s18")}</button></div></div>`;
    };
    const rows = [...P.rows].sort((a, b) => Boolean(b.problem || b.covered) - Boolean(a.problem || a.covered) || collator.compare(a.name, b.name));
    const full = rows.length >= P.max;
    return `<div class="src-sub">${rows.map(row).join("")}<div class="row-actions pick-acts"><button class="btn" data-act="pick-open" ${full ? "disabled" : ""}>${ic("plus", "s18")}${th("picks.open")}</button></div><p class="tnote">${full ? `${th("picks.full", { max: P.max })} ` : ""}${th("picks.note")}</p></div>`;
  };
  const sourcesCard = (S, zhaSwitch = "", zwaveSwitch = "") => {
    const d = state.data;
    if (!d) return "";
    const on = new Set(S.sources || []), ticked = new Set(S.settings.wifi_integrations || []), E = srcEdit();
    const devs = d.devices.filter((x) => x.status === "active" && x.type !== "Coordinator");
    const choices = d.wifi?.choices || [];
    const ticks = !on.has("wifi") ? "" : choices.length
      ? `<div class="src-sub">${srcGroups(choices, ticked)}<p class="tnote">${th("sources.wifi_note")}</p></div>`
      : `<p class="tnote src-sub">${th("sources.wifi_waiting")}</p>`;
    // The Wi-Fi tick list sits right under its own row, not after the last source.
    // A hub is only listed while it is read, or when Home Assistant has devices of one.
    const hubs = S.hubs_found || {};
    const rows = SOURCE_ROWS.filter(([key]) => !HUBS[key] || on.has(key) || hubs[key]).map(([key, label, icon]) => {
      const nets = d.instances.filter((bt) => stackOfNet(bt) === key).length;
      const n = devs.filter((x) => stackOfNet(x.instance) === key).length;
      const rx = key === "bluetooth" ? d.bluetooth?.receivers || [] : [];
      const now = !on.has(key) ? (hubs[key] ? t("sources.hub_devices", { n: hubs[key] }) : t(key === "picked" ? "picks.off_line" : "sources.off_short")) : [key === "z2m" && nets > 1 ? t("sources.networks", { n: nets }) : null, t("sources.devices", { n }), rx.length ? t("sources.bt_receivers", { n: rx.length, names: rx.map((r) => r.name || r.source).join(", ") }) : null].filter(Boolean).join(" · ");
      const name = label || t(key === "picked" ? "net.picked" : "sources.wifi");
      // The demo home has nothing to switch: it says what is read, as before.
      const ctl = E ? `<div class="ctl"><label class="switch"><input type="checkbox" data-src="${key}" data-now="${esc(now)}" data-run="${on.has(key) ? 1 : ""}" aria-label="${esc(name)}"><span class="track"></span><span class="thumb"></span></label></div>` : `<span class="pill">${th(on.has(key) ? "sources.on" : "sources.off_short")}</span>`;
      return `<div class="set-row"><span class="src-ic">${ic(icon)}</span><div class="text"><div class="t1">${esc(name)}</div><div class="t2" data-srcline="${key}">${esc(now)}</div></div>${ctl}</div>${key === "z2m" && E ? netsBlock() : key === "wifi" ? ticks : key === "zha" && on.has("zha") ? zhaSwitch : key === "zwave" && on.has("zwave") ? zwaveSwitch : key === "picked" && on.has(key) && d.picks ? picksBlock(d.picks) : ""}`;
    }).join("");
    return `<div class="card sources" data-section="sources"><div class="card-header"><div><h2 class="ch">${th("sources.title")}</h2><small>${th("sources.desc")}</small></div></div>${rows}${E ? '<div class="src-bar" id="srcBar" hidden></div>' : ""}</div>`;
  };
  // What is read is only looked at when the app starts, so switches and networks are a draft
  // (state.src) until Save and restart. Every other setting on this page is saved as it is changed.
  const srcEdit = () => {
    const R = state.settings?.reading;
    if (!R) return null;
    if (!state.src) state.src = { on: { ...R.switches }, nets: R.networks.map((n) => ({ ...n })), busy: false, error: "" };
    return state.src;
  };
  const srcNetsChanged = (R, E) => JSON.stringify(R.networks.map((n) => [n.topic, n.app])) !== JSON.stringify(E.nets.map((n) => [n.topic, n.app]));
  const srcTopicsChanged = (R, E) => JSON.stringify(R.networks.map((n) => n.topic)) !== JSON.stringify(E.nets.map((n) => n.topic));
  const srcChanged = (R, E) => Object.keys(R.switches).filter((k) => R.switches[k] !== E.on[k]);
  const srcName = (key) => { const row = SOURCE_ROWS.find(([k]) => k === key); return row?.[1] || t(key === "picked" ? "net.picked" : "sources.wifi"); };
  const netRow = (n, i, only) => `<div class="src-net"><label><span>${th("sources.base_topic")}</span><input class="field" data-srcnet="${i}" data-f="topic" value="${esc(n.topic)}" maxlength="200" autocomplete="off" autocapitalize="off" autocorrect="off" spellcheck="false" placeholder="zigbee2mqtt"></label>
        <label><span>${th("sources.z2m_app")}</span><input class="field" data-srcnet="${i}" data-f="app" value="${esc(n.app)}" maxlength="200" autocomplete="off" autocapitalize="off" autocorrect="off" spellcheck="false" placeholder="45df7312_zigbee2mqtt"></label>
        <button type="button" class="icon-btn" data-act="src-net-remove" data-i="${i}" ${only ? "disabled" : ""} aria-label="${esc(t("sources.net_remove", { name: n.topic || i + 1 }))}" title="${esc(t("sources.net_remove", { name: n.topic || i + 1 }))}">${ic("delete")}</button></div>`;
  const netsBlock = () => {
    const E = srcEdit();
    return `<div class="src-sub src-nets" id="srcNets" role="group" aria-label="${esc(t("settings.networks"))}"><div class="src-nets-h">${th("settings.networks")}</div>${E.nets.map((n, i) => netRow(n, i, E.nets.length === 1)).join("")}
      <div class="row-actions pick-acts"><button type="button" class="btn" data-act="src-net-add">${ic("plus", "s18")}${th("sources.net_add")}</button></div><p class="tnote">${th("sources.nets_note", { path: '<span class="mono" translate="no">/app/</span>' })}</p></div>`;
  };
  // Puts the draft on the page: the switches, what each row says, and the bar with what waits.
  const srcSync = () => {
    const R = state.settings?.reading, E = srcEdit(), bar = $("#srcBar");
    if (!R || !bar) return;
    document.querySelectorAll("#view [data-src]").forEach((el) => {
      const on = E.on[el.dataset.src];
      el.checked = on; el.disabled = E.busy;
      $(`#view [data-srcline="${el.dataset.src}"]`).textContent = on === !!el.dataset.run ? el.dataset.now : t(on ? "sources.on_next" : "sources.off_next");
    });
    const nets = $("#srcNets");
    if (nets) { nets.hidden = !E.on.z2m; nets.querySelectorAll("input, button").forEach((el) => { el.disabled = E.busy || (el.dataset.act === "src-net-remove" && E.nets.length === 1); }); }
    const keys = srcChanged(R, E), netsCh = srcNetsChanged(R, E), draft = keys.length > 0 || netsCh;
    const restart = R.pending || keys.length > 0 || (srcTopicsChanged(R, E) && E.on.z2m);
    const what = [...keys.map((k) => t(E.on[k] ? "sources.turns_on" : "sources.turns_off", { name: srcName(k) })), netsCh ? t("sources.nets_changed") : null].filter(Boolean);
    bar.hidden = !draft && !R.pending && !E.busy;
    if (bar.hidden) { bar.innerHTML = ""; return; }
    const title = E.busy ? t("sources.restarting") : !restart ? t("sources.save_title") : draft ? t(R.can_restart ? "sources.apply_title" : "sources.apply_docker") : t(R.can_restart ? "sources.saved_waiting" : "sources.saved_docker");
    const note = E.busy ? t("sources.restarting_text") : [what.length ? `${listOf(what)}.` : "", restart && R.can_restart ? t("sources.apply_text") : ""].filter(Boolean).join(" ");
    const go = !draft ? (R.can_restart ? "sources.restart_now" : "") : restart && R.can_restart ? "sources.save_restart" : "common.save";
    const error = E.error || (R.restart_failed && !E.busy ? t("sources.restart_failed") : "");
    const html = `<div class="alert" style="--a: var(--${error ? "error" : "info"})">${ic(error ? "alert-circle" : "refresh")}<div class="body" role="status"><b>${esc(title)}</b>${note ? `<div class="t2">${esc(note)}</div>` : ""}${error ? `<div class="t2 ob-bad" role="alert">${esc(error)}</div>` : ""}</div>${E.busy ? "" : `<div class="alert-acts">${draft ? `<button type="button" class="btn" data-act="src-discard">${th("sources.discard")}</button>` : ""}${go ? `<button type="button" class="btn filled" data-act="src-save">${th(go)}</button>` : ""}</div>`}</div>`;
    // Typing in a network calls this for every letter: a bar that says the same is left alone.
    if (bar.dataset.html !== html) { bar.dataset.html = html; bar.innerHTML = html; }
  };
  const srcDraft = (fn) => { const E = srcEdit(); if (!E || E.busy) return; fn(E); E.error = ""; srcSync(); };
  const srcRedrawNets = (focus) => { const box = $("#srcNets"); if (box) box.outerHTML = netsBlock(); srcSync(); $(focus)?.focus(); };
  // Asks until another start answers, then loads the page again: every tab depends on what is read.
  const srcWait = async (boot) => {
    const E = state.src, until = Date.now() + SRC_WAIT_MS;
    while (Date.now() < until) {
      await new Promise((r) => setTimeout(r, 2000));
      let now = null;
      try { now = (await api("api/settings")).reading; } catch (e) { continue; /* it is stopped, or still starting */ }
      if (now && now.boot !== boot) { state.src = null; location.reload(); return; }
      if (now?.restart_failed) { state.settings.reading = now; break; }
    }
    E.busy = false;
    if (!state.settings.reading.restart_failed) E.error = t("sources.restart_slow");
    srcSync();
  };
  const SRC_WAIT_MS = 180000;
  $("#view").addEventListener("change", (e) => { const key = e.target.dataset?.src; if (key) srcDraft((E) => { E.on[key] = e.target.checked; }); });
  $("#view").addEventListener("input", (e) => { const i = e.target.dataset?.srcnet; if (i !== undefined) srcDraft((E) => { E.nets[Number(i)][e.target.dataset.f] = e.target.value; }); });
  Object.assign(actions, {
    "src-net-add"() { srcDraft((E) => { E.nets.push({ topic: "", app: "" }); }); srcRedrawNets(`#srcNets [data-srcnet="${srcEdit().nets.length - 1}"]`); },
    "src-net-remove"(b) { srcDraft((E) => { E.nets.splice(Number(b.dataset.i), 1); }); srcRedrawNets('#srcNets [data-act="src-net-add"]'); },
    "src-discard"() { state.src = null; srcRedrawNets('#view [data-src="z2m"]'); },
    async "src-save"() {
      const R = state.settings.reading, E = srcEdit();
      const keys = srcChanged(R, E), body = { restart: true };
      if (keys.length) body.switches = Object.fromEntries(keys.map((k) => [k, E.on[k]]));
      if (srcNetsChanged(R, E)) body.networks = E.nets;
      E.busy = true; E.error = ""; srcSync();
      try {
        const res = await api("api/sources", body);
        state.settings = res;
        if (res.restarting) { state.src = { on: { ...res.reading.switches }, nets: res.reading.networks.map((n) => ({ ...n })), busy: true, error: "" }; srcSync(); await srcWait(R.boot); return; }
        state.src = null;
        if (state.view === "settings") renderSettings(false);
        snack(t("common.saved"));
      } catch (err) { E.busy = false; E.error = err.message; srcSync(); $('#srcBar [data-act="src-save"]')?.focus({ preventScroll: true }); }
    },
  });
  // Integrations whose devices show a MAC or a local address first; the rest (cars, accounts, cloud
  // services, and cloud Wi-Fi like Tuya that records neither) fold away, open while one is ticked.
  // An app that predates the "network" flag sends none: everything stays in the first group.
  const srcGroups = (choices, ticked) => {
    const row = (c) => `<label class="set-row src-tick"><input type="checkbox" data-wifidom="${esc(c.domain)}" ${ticked.has(c.domain) ? "checked" : ""}><div class="text"><div class="t1">${esc(c.title)}</div><div class="t2">${esc(t(c.extras ? "sources.wifi_extras" : "sources.wifi_basic", { n: c.devices }))}</div></div>${c.extras ? `<span class="pill">${th("sources.extra_detail")}</span>` : ""}</label>`;
    const net = choices.filter((c) => c.network !== false), other = choices.filter((c) => c.network === false);
    const open = other.some((c) => ticked.has(c.domain)) ? " open" : "";
    return net.map(row).join("") + (other.length
      ? `<details class="src-other"${open}><summary>${th("sources.wifi_other")} <span class="n">${other.length}</span></summary><p class="tnote">${th("sources.wifi_other_note")}</p>${other.map(row).join("")}</details>`
      : "");
  };
  // Where alerts go: the places Shepherd posts to without Home Assistant (outbound.py). The page never
  // gets a secret back: a "saved" flag, and the webhook address cut down to its host.
  const outboundCard = (S) => {
    const O = S.outbound;
    if (!O) return "";
    const last = (p) => !p.last ? "" : p.last.ok ? th("outbound.last_ok", { when: esc(fmtDate(p.last.at)) }) : `<span class="ob-bad">${th("outbound.last_failed", { when: esc(fmtDate(p.last.at)), error: esc(p.last.text) })}</span>`;
    const head = (key, name, icon, p, shown) => `<div class="set-row"><span class="src-ic">${ic(icon)}</span><div class="text"><div class="t1" translate="no">${name}</div><div class="t2">${[p.ready ? shown : th("outbound.not_set_up"), last(p)].filter(Boolean).join(" · ")}</div></div><div class="ctl"><button class="btn" data-act="test-outbound" data-place="${key}" ${p.ready ? "" : "disabled"}>${th("outbound.send_test")}</button><label class="switch"><input type="checkbox" data-set="${key}_enabled" ${p.enabled ? "checked" : ""} ${p.ready || p.enabled ? "" : "disabled"} aria-label="${esc(t("outbound.switch", { place: name }))}"><span class="track"></span><span class="thumb"></span></label></div></div>`;
    // keep: an empty field means "leave it as it is" (the page doesn't have the value to show).
    const field = (key, title, desc, o = {}) => `<div class="set-row wide-ctl"><div class="text"><div class="t1">${th(title)}</div><div class="t2">${th(desc, o.vars)}</div></div><div class="ctl"><input class="field" data-ob="${key}" ${o.keep ? 'data-keep="1"' : ""} type="${o.hidden ? "password" : "text"}" autocomplete="${o.hidden ? "new-password" : "off"}" spellcheck="false" autocapitalize="off" maxlength="${o.max || 256}" value="${esc(o.value || "")}" placeholder="${esc(o.saved && o.hidden ? t("outbound.saved_hidden") : o.ph || "")}" aria-label="${esc(t(title))}">${o.saved ? `<button class="btn" data-act="clear-outbound" data-key="${key}">${th("outbound.remove")}</button>` : ""}${o.save ? `<button class="btn" data-act="save-outbound" data-place="${o.save}">${th("common.save")}</button>` : ""}</div></div>`;
    const w = O.webhook, n = O.ntfy, g = O.telegram;
    const none = !S.home_assistant && !(w.enabled || n.enabled || g.enabled);
    return `<div class="card" data-section="outbound"><div class="card-header"><div><h2 class="ch">${th("outbound.title")}</h2><small>${th("outbound.desc")}</small></div></div>
      ${none ? `<div class="card-content"><div class="alert" style="--a: var(--warning)">${ic("information-outline")}<div class="body">${th("outbound.no_ha")}</div></div></div>` : ""}
      ${head("ntfy", "ntfy", "bell-ring-outline", n, `<span translate="no">${esc(`${n.url}/${n.topic}`)}</span>`)}
      ${field("ntfy_url", "outbound.ntfy_url", "outbound.ntfy_url_desc", { value: n.url, ph: "https://ntfy.sh", max: 500 })}
      ${field("ntfy_topic", "outbound.ntfy_topic", "outbound.ntfy_topic_desc", { value: n.topic, max: 64 })}
      ${field("ntfy_token", "outbound.ntfy_token", "outbound.optional", { keep: true, hidden: true, saved: n.token_saved, save: "ntfy" })}
      ${head("telegram", "Telegram", "send-outline", g, [g.token_saved ? th("outbound.token_saved") : "", th("outbound.chat", { chat: `<span translate="no">${esc(g.chat_id)}</span>` })].filter(Boolean).join(" · "))}
      ${field("telegram_token", "outbound.telegram_token", "outbound.telegram_token_desc", { keep: true, hidden: true, saved: g.token_saved })}
      ${field("telegram_chat_id", "outbound.telegram_chat", "outbound.telegram_chat_desc", { value: g.chat_id, max: 33, save: "telegram" })}
      ${head("webhook", "Webhook", "webhook", w, `<span translate="no">${esc(w.url)}</span>`)}
      ${field("webhook_url", "outbound.webhook_url", "outbound.webhook_url_desc", { keep: true, saved: Boolean(w.url), ph: w.url || "https://…", max: 500 })}
      ${field("webhook_secret", "outbound.webhook_secret", "outbound.webhook_secret_desc", { keep: true, hidden: true, saved: w.secret_saved, save: "webhook", vars: { header: '<span translate="no" class="mono">X-Shepherd-Secret</span>' } })}
      <p class="tnote src-foot">${th("outbound.note")}</p></div>`;
  };
  // Other homes: sharing this home's summary (its token and port), and the homes shown on Health (app_homes.py).
  // The body is drawn apart, like the storage card's. The page only ever holds a token in the dialog that shows it.
  const homeBtn = (act, h, label, cls = "") => `<button class="btn ${cls}" data-act="${act}" data-id="${esc(h.id)}" aria-label="${esc(`${label}: ${h.name}`)}">${esc(label)}</button>`;
  const homesBody = () => {
    const D = HOMES.data;
    if (state.data?.demo) return "";
    if (!D) return `<div class="card-content muted" role="status">${HOMES.err ? esc(HOMES.err) : th("common.loading")}</div>`;
    const S = D.share, port = S.port;
    const now = !S.on ? "homes.share_off" : !S.token_created ? "homes.share_no_token" : S.open ? "homes.share_open" : S.failed ? "homes.share_failed" : "homes.share_off";
    const token = `<div class="set-row oh-row"><div class="text"><div class="t1">${th("homes.token")}</div><div class="t2">${S.token_created ? th("homes.token_made", { date: esc(fmtDate(new Date(S.token_created * 1000).toISOString())) }) : th("homes.token_none")} ${th(now, { port })}</div></div>
      <div class="ctl"><button class="btn" data-act="homes-token">${th(S.token_created ? "homes.token_replace" : "homes.token_make")}</button>${S.token_created ? `<button class="btn" data-act="homes-token-remove">${th("common.remove")}</button>` : ""}</div></div>`;
    const row = (h) => `<div class="set-row oh-row"><div class="text"><div class="t1">${esc(h.name)}</div><div class="t2"><span translate="no" class="mono">${esc(h.url)}</span></div><div class="t2">${homeStatus(h)}</div>
      ${h.error === "insecure" ? `<div class="alert" style="--a: var(--warning)">${ic("alert")}<div class="body">${th("homes.insecure_text")}</div></div>` : ""}</div>
      <div class="ctl">${h.error === "insecure" ? homeBtn("homes-http", h, t("homes.insecure_ok"), "danger") : homeBtn("homes-check", h, t("homes.check"))}${homeBtn("homes-edit", h, t("homes.edit_button"))}${homeBtn("homes-remove", h, t("common.remove"))}</div></div>`;
    return `${token}<div class="sub-h">${th("homes.shown")}</div>${D.homes.map(row).join("") || `<p class="tnote">${th("homes.none")}</p>`}
      <div class="card-actions"><button class="btn" data-act="homes-add" ${D.homes.length >= D.max ? "disabled" : ""}>${ic("plus", "s18")}${th("homes.add")}</button></div>`;
  };
  const homesSettings = (share, alert) => `<div class="card" data-section="homes"><div class="card-header"><div><h2 class="ch">${th("homes.title")}</h2><small>${th("homes.desc")}</small></div></div>${share}<div id="homesBody">${homesBody()}</div>${alert}</div>`;
  const homesDraw = (focus) => {
    const el = $("#homesBody");
    if (!el) return;
    el.innerHTML = homesBody();
    if (state.view === "settings" && setFiltering()) applySetSearch();
    if (focus) (el.querySelector(focus) || el.querySelector('[data-act="homes-add"]'))?.focus({ preventScroll: true });
  };
  const homesRefresh = async () => { await homesLoad(); homesDraw(); };
  const homesPost = async (path, body, focus) => {
    const res = await api(path, body);
    HOMES.data = { share: res.share, homes: res.homes, max: res.max }; HOMES.at = Date.now();
    homesDraw(focus);
    return res;
  };
  const homeOf = (b) => (HOMES.data?.homes || []).find((h) => h.id === b.dataset.id);
  const homeAct = (b, action) => homesPost("api/other_homes/action", { id: b.dataset.id, action }, `[data-act="homes-check"][data-id="${CSS.escape(b.dataset.id)}"]`).catch((err) => snack(err.message, ERR_MS));
  const homeDialog = async (h) => {
    let form = { name: h?.name || "", url: h?.url || "", open_url: h?.open_url || "", token: "" }, problem = "";
    const field = (key, o = {}) => `<label class="wide">${th(`homes.f_${key}`)}<input class="field" id="oh-${key}" type="${o.type || "text"}" maxlength="${o.max || 500}" autocomplete="${o.type ? "new-password" : "off"}" autocapitalize="off" spellcheck="false" placeholder="${esc(o.ph || "")}" value="${esc(form[key])}"></label><p class="field-hint">${th(`homes.f_${key}_hint`)}</p>`;
    // What the app refused opens again with everything that was typed but the token, and the reason on top.
    for (;;) {
      const answer = confirmDialog({ title: t(h ? "homes.edit" : "homes.add"), ok: t("common.save"), filled: true,
        html: `${problem ? `<div class="alert" style="--a: var(--error)" role="alert">${ic("alert-circle")}<div class="body">${esc(problem)}</div></div>` : ""}<div class="form oh-form">${field("name", { max: 60 })}${field("url", { ph: "http://192.0.2.10:9098" })}${field("token", { type: "password", max: 128, ph: h ? t("homes.token_keep") : "" })}${field("open_url", { ph: "https://…" })}</div>` });
      $("#oh-name")?.focus();
      // Enter saves. Left alone it would press the dialog's first button, Cancel.
      $(".oh-form")?.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); $("#cOk").click(); } });
      const ok = await answer;
      const typed = (key) => $(`#oh-${key}`)?.value.trim() || "";
      form = { name: typed("name"), url: typed("url"), open_url: typed("open_url"), token: "" };
      const token = typed("token");
      $("#cText").innerHTML = "";
      if (!ok) return;
      try {
        const res = await homesPost("api/other_homes/save", { ...form, token, ...(h ? { id: h.id } : {}) });
        const now = res.homes.find((x) => x.id === res.id);
        snack(t(now?.error ? "homes.saved_no_answer" : "homes.saved"), now?.error ? 5000 : 2600);
        return;
      } catch (err) { problem = err.message; }
    }
  };
  const homesToken = async () => {
    if (HOMES.data?.share.token_created && !(await confirmDialog({ title: t("homes.token_replace"), ok: t("homes.token_replace"), danger: true, html: `<p>${th("homes.token_replace_text")}</p>` }))) return;
    let token;
    try { ({ token } = await homesPost("api/summary_token", { action: "make" }, '[data-act="homes-token"]')); } catch (err) { snack(err.message, ERR_MS); return; }
    const shown = confirmDialog({ title: t("homes.token_title"), ok: t("common.done"), filled: true,
      html: `<p>${th("homes.token_once")}</p><div class="form"><label class="wide">${th("homes.token")}<input class="field mono" id="ohToken" readonly translate="no" value="${esc(token)}"></label></div><button type="button" class="btn outlined" data-act="homes-copy">${ic("content-copy", "s18")}${th("homes.copy")}</button>` });
    $("#ohToken").addEventListener("focus", (e) => e.target.select());
    await shown;
    // Shown once: it doesn't stay behind in the closed dialog.
    $("#cText").innerHTML = "";
  };
  Object.assign(actions, {
    "homes-token"() { return homesToken(); },
    async "homes-token-remove"() {
      if (!(await confirmDialog({ title: t("homes.token_remove_title"), ok: t("common.remove"), danger: true, html: `<p>${th("homes.token_remove_text")}</p>` }))) return;
      try { await homesPost("api/summary_token", { action: "remove" }, '[data-act="homes-token"]'); } catch (err) { snack(err.message, ERR_MS); }
    },
    async "homes-copy"() {
      const el = $("#ohToken");
      if (!el) return;
      try { if (navigator.clipboard && window.isSecureContext) { await navigator.clipboard.writeText(el.value); snack(t("feedback.copied")); return; } } catch (e) { /* plain http: fall back */ }
      // A modal dialog holds the focus, so the text is copied from its own field.
      el.focus(); el.select();
      let ok = false; try { ok = document.execCommand("copy"); } catch (e) { ok = false; }
      snack(t(ok ? "feedback.copied" : "feedback.copy_failed"));
    },
    "homes-add"() { return homeDialog(null); },
    "homes-edit"(b) { const h = homeOf(b); return h && homeDialog(h); },
    "homes-check"(b) { b.disabled = true; return homeAct(b, "check"); },
    async "homes-http"(b) {
      const h = homeOf(b);
      if (h && (await confirmDialog({ title: t("homes.insecure_title"), ok: t("homes.insecure_ok"), danger: true, html: `<p>${th("homes.insecure_text")}</p>` }))) await homeAct(b, "allow_http");
    },
    async "homes-remove"(b) {
      const h = homeOf(b);
      if (h && (await confirmDialog({ title: t("homes.remove_title"), ok: t("common.remove"), danger: true, html: `<p>${th("homes.remove_text", { name: esc(h.name) })}</p>` }))) await homeAct(b, "remove");
    },
  });
  // The Zigbee2MQTT update that waits, hidden on Health or not, and the last one of each network (z2m_update.py).
  const z2mUpdateRows = (S) => {
    const { waiting = [], last = [] } = S.z2m_updates || {}, many = S.networks.filter((n) => stackOfNet(n.topic) === "z2m").length > 1;
    const row = (title, sub, buttons) => `<div class="set-row"><div class="text"><div class="t1">${title}</div>${sub ? `<div class="t2">${sub}</div>` : ""}</div><div class="ctl">${buttons}</div></div>`;
    const changes = (net, old) => `<button class="btn" data-act="za-news" data-net="${esc(net)}"${old ? ' data-last="1"' : ""}>${th("zupd.changes")}</button>`;
    return waiting.map((u) => row(th("zupd.title", { version: esc(u.latest) }),
      [`${th("zupd.running", { version: esc(u.version) })}${u.hidden ? ` ${th("zupd.is_hidden")}` : ""}`, many ? esc(listOf(u.networks.map(netLabel))) : ""].filter(Boolean).join(" · "),
      `${u.hidden ? `<button class="btn" data-act="zupd-show" data-version="${esc(u.latest)}">${th("zupd.show")}</button>` : ""}${changes(u.networks[0])}`)).join("")
      + (last.length ? last.map((u) => row(th("zupd.last", { from: esc(u.from), to: esc(u.to) }), [esc(fmtDate(u.at, false)), many ? esc(netLabel(u.network)) : ""].filter(Boolean).join(" · "), changes(u.network, true))).join("")
        : `<div class="set-row"><div class="text"><div class="t2">${th("zupd.no_last")}</div></div></div>`);
  };
  // The settings file read at start (settings_file.py): one info row, and every control whose setting
  // the file decides is switched off with a note. The app refuses those changes too (HTTP 409).
  const managedRow = (S) => {
    const M = S.settings_file;
    if (!M) return "";
    const path = `<span class="mono" translate="no">${esc(M.path)}</span>`;
    const lines = [];
    if (!M.found) lines.push(th("managed.none", { path }));
    else if (M.error) lines.push(th("managed.error", { path, error: esc(M.error) }));
    else lines.push(th("managed.count", { n: M.count, path }), th("managed.read_at_start"));
    if (M.skipped?.length) lines.push(th("managed.skipped"));
    const ignored = M.rejected_count ? `<div class="t2">${th("managed.ignored", { n: M.rejected_count })}</div><ul class="managed-why">${M.rejected.map((r) => `<li><span class="mono" translate="no">${esc(r.key)}</span>: ${esc(r.reason)}</li>`).join("")}</ul>` : "";
    return `<div class="set-row" data-section="managed"><div class="text"><div class="t1">${th("managed.title")}</div><div class="t2">${lines.join(" ")}</div>${ignored}</div></div>`;
  };
  const MANAGED_IDS = { notify_service: "#notifySvc", escalate_service: "#escSvc", quiet_start: "#quietStart", quiet_end: "#quietEnd", summary_day: "#sumDay", summary_hour: "#sumHour", networkmap_hour: "#scanHour", wifi_channels: "#wifiCh", naming_pattern: "#namePattern", battery_shop_url: "#shopUrl", disabled_checks: "[data-checksel]", notify_checks: "[data-checksel]", wifi_integrations: "[data-wifidom]" };
  const MANAGED_SAVE = ["save-notify", "save-escalate", "save-wifi", "save-naming", "save-shop-url"];
  const markManaged = (S) => {
    const view = $("#view"), rows = new Set();
    (S.settings_file?.keys || []).forEach((key) => {
      if (!/^[a-z0-9_]+$/.test(key)) return;
      const sel = [`[data-set="${key}"]`, `[data-num="${key}"]`, `[data-ob="${key}"]`, `[data-act="clear-outbound"][data-key="${key}"]`, MANAGED_IDS[key]].filter(Boolean).join(",");
      view.querySelectorAll(sel).forEach((el) => { el.disabled = true; const row = el.closest(".set-row"); if (row) rows.add(row); });
    });
    rows.forEach((row) => {
      row.querySelectorAll(MANAGED_SAVE.map((a) => `[data-act="${a}"]`).join(",")).forEach((b) => { b.disabled = true; });
      const text = row.querySelector(".text");
      if (text && !text.querySelector(".managed-note")) text.insertAdjacentHTML("beforeend", `<div class="t2 managed-note">${th("managed.note")}</div>`);
    });
    // A place's Save button stays while one of its fields can still be changed.
    view.querySelectorAll('[data-act="save-outbound"]').forEach((b) => { b.disabled = [...view.querySelectorAll(`[data-ob^="${b.dataset.place}_"]`)].every((i) => i.disabled); });
  };

  // How alerts work right now: the alert settings as sentences (alertRules in rules.js builds them from
  // api/settings). Read-only: each link goes to the control that holds the setting.
  const rulesCard = (S) => {
    const d = state.data;
    const R = alertRules({ ...S, checks: S.checks.map((c) => ({ key: c.key, event: c.event, label: checkLabel(c) })),
      critical: d ? d.devices.filter((x) => x.critical && x.status === "active" && !x.stored).length : null, paused: d ? d.alerts_paused || null : null },
      t, { list: listOf, weekday: (i) => intl((l) => new Date(Date.UTC(2024, 0, 1 + i)).toLocaleDateString(l, { weekday: "long", timeZone: "UTC" })), time: (iso) => fmtDate(iso) });
    const link = (e, id) => `<button type="button" class="link-btn" data-act="rule-edit" data-to="${esc(e.to)}" aria-describedby="rule-${id}">${esc(e.label)}</button>`;
    const warns = R.warns.map((w, i) => `<div class="alert" style="--a: var(--warning)">${ic("alert")}<div class="body" id="rule-w-${i}">${esc(w.text)}</div><button type="button" class="btn" data-act="rule-edit" data-to="${esc(w.to)}" aria-describedby="rule-w-${i}">${th("rules.fix")}</button></div>`).join("");
    const rows = R.lines.map((l) => `<div class="set-row rule"><span class="src-ic">${ic(l.icon)}</span><div class="text"><div class="t1" id="rule-${l.id}">${esc(l.text)}</div>
        ${l.groups?.length ? `<details class="rule-more"><summary>${th("rules.show_list")}</summary>${l.groups.map((g) => `<p><b>${esc(g.label)}</b>${g.items.length ? `<br>${esc(listOf(g.items))}` : ""}</p>`).join("")}</details>` : ""}
        ${l.edits.length ? `<div class="rule-edits">${l.edits.map((e) => link(e, l.id)).join("")}</div>` : ""}</div></div>`).join("");
    return `<div class="card rules" data-section="rules"><div class="card-header"><div><h2 class="ch">${th("rules.title")}</h2><small>${th("rules.desc")}</small></div></div>
      ${warns ? `<div class="card-content rule-warns" role="status">${warns}</div>` : ""}${rows}<p class="tnote src-foot">${th("rules.note")}</p></div>`;
  };
  // An Edit link: open the section that holds the setting (on a phone, one section shows at a time),
  // scroll to its row and put the focus on the control. A control that is switched off can't take the
  // focus, so its row does.
  const ruleEdit = (to) => {
    if (setFiltering()) clearSetFilter();
    let el = null;
    try { el = $("#view").querySelector(to); } catch (e) { el = null; }
    const card = el?.closest(".card");
    if (!card) return;
    if (setPhone() && card.id.startsWith("set-") && state.setSec !== Number(card.id.slice(4))) openSetSec(Number(card.id.slice(4)));
    const row = el.closest(".set-row") || card;
    const ctl = el.matches("input, select, button") ? el : null;
    const quiet = matchMedia("(prefers-reduced-motion: reduce)").matches;
    window.scrollTo({ top: Math.max(0, row.getBoundingClientRect().top + window.scrollY - $(".toolbar").offsetHeight - 8), behavior: quiet ? "auto" : "smooth" });
    if (ctl && !ctl.disabled) ctl.focus({ preventScroll: true });
    else { row.setAttribute("tabindex", "-1"); row.focus({ preventScroll: true }); }
  };
  document.addEventListener("click", (e) => { const b = e.target.closest?.("[data-act='rule-edit']"); if (b && state.view === "settings") ruleEdit(b.dataset.to); });
  // Settings → what was changed. The defaults come from the app (api/settings "defaults", which reads
  // main.py's DEFAULT_OPTIONS): the page keeps no copy. A row whose value differs gets a "Changed" pill
  // and its default in words; every row with a default gets a reset button, off while it is at the default
  // or while the settings file decides it. A row with two controls (quiet hours, the temperature range)
  // is one setting here: it resets both.
  const SET_RESET = new Map();
  const SET_LISTS = ["disabled_checks", "notify_checks", "wifi_integrations"];
  const setMember = (list, key, on) => { const set = new Set(list || []); if (on) set.add(key); else set.delete(key); return [...set]; };
  // A value the way its control shows it: the option's text, On or Off, or the number with its unit.
  const defText = (el, v) => {
    if (el.type === "checkbox") return t(v ? "settings.on" : "settings.off");
    if (el.tagName === "SELECT") return ([...el.options].find((o) => o.value === String(v))?.textContent || String(v)).trim();
    const after = el.nextElementSibling?.matches("span.unit, span.muted") ? ` ${el.nextElementSibling.textContent.trim()}` : "";
    return (v === "" || v === null || v === undefined ? t("settings.default_empty") : String(v)) + after;
  };
  const markDefaults = (S) => {
    const view = $("#view"), D = S.defaults || {}, s = S.settings, locked = new Set(S.settings_file?.keys || []);
    const rows = new Map();
    const add = (el, id, changed, text, changes, before, lock) => {
      const row = el.closest(".set-row");
      if (!row) return;
      const r = rows.get(row) || { id, changed: false, text: [], changes: {}, before: {}, lock: false };
      r.changed = r.changed || changed; r.lock = r.lock || lock; r.text.push(text);
      Object.assign(r.changes, changes); Object.assign(r.before, before);
      rows.set(row, r);
    };
    Object.keys(D).forEach((key) => {
      if (SET_LISTS.includes(key) || !/^[a-z0-9_]+$/.test(key)) return;
      const sel = [`input[data-set="${key}"]`, `input[data-num="${key}"]`, `input[data-ob="${key}"]`, MANAGED_IDS[key]].filter(Boolean).join(",");
      const now = s[key] ?? D[key];
      view.querySelectorAll(sel).forEach((el) => add(el, key, String(now) !== String(D[key]), defText(el, D[key]), { [key]: D[key] }, { [key]: now }, locked.has(key)));
    });
    // A check's dropdown is two lists underneath: resetting one check leaves the others as they are.
    if (D.disabled_checks && D.notify_checks) view.querySelectorAll("select[data-checksel]").forEach((el) => {
      const key = el.dataset.checksel, off = D.disabled_checks.includes(key), notify = D.notify_checks.includes(key);
      const def = off ? "off" : notify ? "notify" : el.dataset.event === "1" ? "off" : "show";
      add(el, `check-${key}`, el.value !== def, defText(el, def),
        { disabled_checks: setMember(s.disabled_checks, key, off), notify_checks: setMember(s.notify_checks, key, notify) },
        { disabled_checks: s.disabled_checks || [], notify_checks: s.notify_checks || [] }, locked.has("disabled_checks") || locked.has("notify_checks"));
    });
    if (D.wifi_integrations) view.querySelectorAll("input[data-wifidom]").forEach((el) => {
      const dom = el.dataset.wifidom, def = D.wifi_integrations.includes(dom);
      add(el, `wifi-${dom}`, el.checked !== def, defText(el, def), { wifi_integrations: setMember(s.wifi_integrations, dom, def) }, { wifi_integrations: s.wifi_integrations || [] }, locked.has("wifi_integrations"));
    });
    SET_RESET.clear();
    let n = 0;
    rows.forEach((r, row) => {
      r.name = (row.querySelector(".t1")?.textContent || "").trim();
      r.def = r.text.join(" ");
      SET_RESET.set(r.id, r);
      row.dataset.setrow = r.id;
      if (r.changed) {
        row.dataset.changed = "1";
        // Rows that are switched off are not drawn, and Zigbee2MQTT-only sections are hidden with ZHA: neither counts.
        if (!row.classList.contains("disabled") && getComputedStyle(row.closest(".card") || row).display !== "none") n++;
        row.querySelector(".text")?.insertAdjacentHTML("beforeend", `<div class="t2 set-def"><span class="pill info">${th("settings.changed")}</span><span>${th("settings.default_is", { value: esc(r.def) })}</span></div>`);
      }
      const label = esc(t("settings.reset_label", { name: r.name, value: r.def }));
      (row.querySelector(":scope > .ctl") || row).insertAdjacentHTML("beforeend", `<button type="button" class="icon-btn set-reset" id="rst-${esc(r.id)}" data-act="set-reset" data-id="${esc(r.id)}" aria-label="${label}" title="${label}" ${r.changed && !r.lock ? "" : "disabled"}>${ic("restore")}</button>`);
    });
    state.setChangedN = n;
    const count = $("#setChangedN");
    if (count) count.textContent = String(n);
  };
  // Reset goes through the same save as the control itself; Undo saves what was there before.
  const resetSetting = async (id) => {
    const r = SET_RESET.get(id);
    if (!r || !r.changed || r.lock) return;
    const { name, def, changes, before } = r;
    const focus = () => {
      const row = document.querySelector(`#view [data-setrow="${CSS.escape(id)}"]`);
      (row && row.getClientRects().length ? row.querySelector("input:not(:disabled), select:not(:disabled)") : $("#setChanged"))?.focus({ preventScroll: true });
    };
    if (!(await saveSettings(changes))) return;
    focus();
    snack(t("settings.reset_done", { name, value: def }), 5000, async () => { if (await saveSettings(before)) focus(); });
  };
  // Settings search: a row shows when every word typed is in its title or description; a word in a
  // section's heading shows the whole section. The controls' own text (option lists) is not searched,
  // or "notify" would match every check. Neither is the "Changed · Default" line, or "default" would
  // match every changed setting. The Changed chip keeps only the rows that differ from their default.
  const SET_TEXT = ".t1, .t2:not(.set-def):not(.managed-note)";
  const setFiltering = () => !!state.setQuery.trim() || !!state.setChanged;
  const clearSetFilter = (focus = false) => {
    state.setQuery = ""; state.setChanged = false;
    const q = $("#setQ");
    if (q) q.value = "";
    applySetSearch();
    if (focus) q?.focus({ preventScroll: true });
  };
  // Wraps each word found in <mark>. Only text is touched, so links and code spans inside stay as they are.
  const markSetHits = (els, words) => {
    const re = new RegExp([...words].sort((a, b) => b.length - a.length).map((w) => w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|"), "gi");
    els.forEach((el) => {
      const walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT), nodes = [];
      while (walker.nextNode()) nodes.push(walker.currentNode);
      nodes.forEach((node) => {
        const text = node.nodeValue, hits = [...text.matchAll(re)];
        if (!hits.length) return;
        const frag = document.createDocumentFragment();
        let at = 0;
        hits.forEach((m) => {
          const mark = document.createElement("mark");
          mark.className = "set-hit"; mark.textContent = m[0];
          frag.append(text.slice(at, m.index), mark);
          at = m.index + m[0].length;
        });
        frag.append(text.slice(at));
        node.replaceWith(frag);
      });
    });
  };
  const applySetSearch = () => {
    const view = $("#view"), none = $("#setNone");
    if (!none) return;
    const words = state.setQuery.toLowerCase().split(/\s+/).filter(Boolean), only = !!state.setChanged, filtering = words.length > 0 || only;
    const textOf = (el) => (el?.textContent || "").toLowerCase();
    const has = (text) => words.every((w) => text.includes(w));
    const rowText = (r) => { const els = [...r.querySelectorAll(SET_TEXT)]; return els.length ? els.map(textOf).join(" ") : textOf(r); };
    view.querySelectorAll("mark.set-hit").forEach((m) => { const p = m.parentNode; m.replaceWith(m.textContent); p.normalize(); });
    // The phone's one-section-at-a-time classes hide cards: they go first, so what is drawn can be counted.
    applySetSec();
    let shown = 0, total = 0, hits = 0;
    const marks = [];
    view.querySelectorAll(":scope > .card:not(#setNone)").forEach((card) => {
      const rows = [...card.querySelectorAll(".set-row")], head = card.querySelector(":scope > .card-header");
      const whole = !words.length || (head && has(textOf(head))) || (!rows.length && has(textOf(card)));
      // Rows that are switched off (quiet hours while alerts are off) are not drawn, so they don't count.
      card.hidden = false;
      rows.forEach((r) => { r.hidden = false; });
      const live = rows.filter((r) => r.getClientRects().length);
      rows.forEach((r) => { r.hidden = !((whole || has(rowText(r))) && (!only || r.dataset.changed === "1")); });
      const seen = live.filter((r) => !r.hidden);
      const any = only ? seen.length > 0 : whole || seen.length > 0;
      card.hidden = !any;
      const chip = view.querySelector(`.set-nav [data-jump="${card.id}"]`);
      if (chip && card.id) chip.hidden = !any;
      total += live.length;
      if (!any) return;
      shown++; hits += seen.length;
      if (words.length) { if (head) marks.push(...head.querySelectorAll("h2, small")); seen.forEach((r) => marks.push(...[...r.querySelectorAll(SET_TEXT)].filter((el) => !el.hasAttribute("aria-live")))); }
    });
    if (words.length) markSetHits(marks, words);
    const nav = view.querySelector(".set-nav");
    if (nav) nav.hidden = filtering && !shown;
    const chip = $("#setChanged"), count = $("#setCount");
    if (chip) chip.setAttribute("aria-pressed", String(only));
    if (count) count.textContent = filtering ? t("settings.count", { n: hits, total }) : "";
    none.hidden = !filtering || shown > 0;
    if (!none.hidden) {
      const clear = `<button class="btn" data-act="set-clear">${ic("close", "s18")}${th(words.length ? "settings.clear_search" : "settings.show_all")}</button>`;
      none.innerHTML = words.length
        ? emptyState("magnify", th("settings.none_found"), `<p>${th(only ? "settings.no_match_changed" : "settings.no_match", { query: esc(state.setQuery.trim()) })}</p>${clear}`)
        : emptyState("check", th("settings.none_changed"), `<p>${th("settings.none_changed_text")}</p>${clear}`);
    }
    if (nav && !nav.hidden) { markSetNav(); fadeEdge(nav); }
  };
  document.addEventListener("click", (e) => {
    if (state.view !== "settings") return;
    const b = e.target.closest?.("[data-act='set-reset'], [data-act='set-changed'], [data-act='set-clear']");
    if (b) {
      e.preventDefault();
      if (b.dataset.act === "set-reset") resetSetting(b.dataset.id);
      else if (b.dataset.act === "set-changed") { state.setChanged = !state.setChanged; applySetSearch(); }
      else clearSetFilter(true);
      return;
    }
    // A section picked from the list (or the command palette) that the filter has hidden: show everything first.
    const jump = e.target.closest?.("#view .set-nav [data-jump]");
    if (jump && setFiltering() && document.getElementById(jump.dataset.jump)?.hidden) clearSetFilter();
  });
  // Esc in the search box empties it. With nothing typed it is left alone, so it still closes what it closed before.
  $("#view").addEventListener("keydown", (e) => {
    if (e.key !== "Escape" || e.target.id !== "setQ" || !e.target.value) return;
    e.preventDefault(); e.stopPropagation();
    state.setQuery = ""; e.target.value = "";
    applySetSearch();
  });
  // Phone only (the CSS decides): the list of sections, or the one section that is open. A search shows
  // every match, so it switches both off. The classes do nothing on a wider screen.
  const applySetSec = () => {
    const view = $("#view"), searching = setFiltering();
    const cur = state.setSec === null ? null : document.getElementById(`set-${state.setSec}`);
    if (!cur) state.setSec = null;
    view.classList.toggle("set-idx", !searching && !cur);
    view.classList.toggle("set-one", !searching && !!cur);
    view.querySelectorAll(":scope > .card.set-cur").forEach((c) => c.classList.remove("set-cur"));
    cur?.classList.add("set-cur");
  };
  // Opening a section adds a history entry, so Back (and the Android back gesture) returns to the list.
  const openSetSec = (n) => {
    if (setFiltering()) clearSetFilter();
    state.setIdxY = window.scrollY; state.setSec = n;
    history.pushState({ z2mt: 1, setSec: n }, "", location.href);
    applySetSec(); window.scrollTo(0, 0);
    $("#view .set-back .btn")?.focus({ preventScroll: true });
  };
  const closeSetSec = () => {
    const was = state.setSec; state.setSec = null;
    applySetSec(); window.scrollTo(0, state.setIdxY || 0);
    document.querySelector(`#view .set-nav [data-jump="set-${was}"]`)?.focus({ preventScroll: true });
  };
  // Quieter alerts suggested from the user's own ignores and from problems that clear within minutes (alert_tuning.py).
  const tuneCheck = (kind) => { const c = state.settings.checks.find((x) => x.key === kind); return c ? checkLabel(c) : kind; };
  const tuneRow = (x) => {
    const what = { check: esc(tuneCheck(x.kind)), name: esc(x.name || ""), to: x.value ?? "", from: x.current ?? "", days: th("unit.days", { n: x.for_days || 0 }) };
    const why = { n: x.n, minutes: 15, delay: x.current ?? "", check: what.check, span: th("unit.days", { n: x.days }), on: th("tune.devices", { n: x.devices }) };
    const btn = (act, label, cls = "") => `<button class="btn ${cls}" data-act="${act}" data-id="${esc(x.id)}">${label}</button>`;
    return `<div class="tune-row">${ic("lightbulb", "s18")}<div class="text"><div class="t1">${th(`tune.${x.action}`, what)}</div><div class="t2">${th(`tune.why_${x.why}${x.action === "mute" ? "_one" : ""}`, why)}${x.action === "stop" ? ` ${th("tune.stop_note")}` : ""}</div>
      <div class="tune-acts">${btn("tune-apply", th(`tune.do_${x.action}`, what), "outlined")}${x.action === "mute" ? "" : btn("replay-open", th("replay.open"))}${btn("tune-hide", th("tune.not_now"))}</div></div></div>`;
  };
  const tuningRows = (S) => (S.tuning?.length ? `<div class="tune" role="group" aria-labelledby="tuneH"><div class="sub-h" id="tuneH">${th("tune.title")}</div>${S.tuning.map(tuneRow).join("")}</div>` : "");
  // The settings a suggestion would change, for Apply and for the test window (replay.js).
  const tuneChanges = (x) => (x.action === "raise" ? { [x.setting]: x.value } : { notify_checks: setMember(state.settings.settings.notify_checks, x.kind, false) });
  const renderSettings = async (refetch = true) => {
    if (refetch || !state.settings) {
      if (!state.settings) $("#view").innerHTML = `<div class="card">${emptyState("cog", th("settings.loading"), "")}</div>`;
      try { state.settings = await api("api/settings"); } catch (err) {
        if (state.view !== "settings") return;
        $("#view").innerHTML = `<div class="card">${emptyState("alert-circle", th("settings.load_failed"), `<p>${th("settings.load_failed_text")}</p><button class="btn filled" data-act="settings-retry">${ic("refresh", "s18")}${th("ota.retry")}</button><p class="err-detail">${esc(err.message)}</p>`)}</div>`;
        return;
      }
    }
    if (state.view !== "settings") return;
    const S = state.settings, s = S.settings;
    const off = !s.alerts_enabled;
    const disabled = new Set(s.disabled_checks || []), notify = new Set(s.notify_checks || []);
    const sw = (key, checked, title, desc, dis = false) => `<div class="set-row ${dis ? "disabled" : ""}"><div class="text"><div class="t1">${esc(title)}</div><div class="t2">${desc}</div></div><div class="ctl"><label class="switch"><input type="checkbox" data-set="${key}" ${checked ? "checked" : ""} ${dis ? "disabled" : ""} aria-label="${esc(title)}"><span class="track"></span><span class="thumb"></span></label></div></div>`;
    const num = (key, title, desc, min, max, unit) => `<div class="set-row"><div class="text"><div class="t1">${esc(title)}</div><div class="t2">${desc}</div></div><div class="ctl"><input class="field num" type="number" ${min < 0 ? "" : 'inputmode="numeric" '}data-num="${key}" min="${min}" max="${max}" value="${esc(s[key])}" aria-label="${esc(title)}"><span class="unit">${unit}</span></div></div>`;
    const checks = S.checks.map((c) => {
      const cur = disabled.has(c.key) ? "off" : notify.has(c.key) ? "notify" : c.event ? "off" : "show";
      const opts = c.event ? [["off", t("settings.check.off")], ["notify", t("settings.check.notify")]] : [["off", t("settings.check.off")], ["show", t("settings.check.show")], ["notify", t("settings.check.show_notify")]];
      const rowDis = off && c.event;
      return `<div class="set-row ${rowDis ? "disabled" : ""}"><div class="text"><div class="t1">${esc(checkLabel(c))}</div><div class="t2">${esc(checkDesc(c))}</div></div><div class="ctl"><select class="field" data-checksel="${c.key}" data-event="${c.event ? 1 : 0}" aria-label="${esc(checkLabel(c))}" ${rowDis ? "disabled" : ""}>${opts.map(([v, l]) => `<option value="${v}" ${cur === v ? "selected" : ""} ${off && v === "notify" && cur !== "notify" ? "disabled" : ""}>${esc(l)}</option>`).join("")}</select></div></div>`;
    }).join("");
    const nm = S.networkmap || {};
    const scans = scanLine(S.networks.map((n) => n.topic), nm);
    const hours = [`<option value="-1" ${s.networkmap_hour < 0 ? "selected" : ""}>${th("settings.scan_off")}</option>`].concat([...Array(24).keys()].map((h) => `<option value="${h}" ${s.networkmap_hour === h ? "selected" : ""}>${th("settings.scan_daily", { time: `${String(h).padStart(2, "0")}:00` })}</option>`)).join("");
    // Why Scan after a change can't run: ZHA alone needs its switch, Zigbee2MQTT its schedule.
    const scanOff = S.stack === "zha" ? (s.zha_actions === true ? "" : "settings.scan_after_change_zha_off") : s.networkmap_hour < 0 ? "settings.scan_after_change_off" : "";
    const weekdays = [...Array(7).keys()].map((i) => intl((l) => new Date(Date.UTC(2024, 0, 1 + i)).toLocaleDateString(l, { weekday: "long", timeZone: "UTC" })));
    $("#view").innerHTML = `
      ${sourcesCard(S, sw("zha_actions", s.zha_actions === true, t("settings.zha_actions"), th("settings.zha_actions_desc")), sw("zwave_actions", s.zwave_actions === true, t("settings.zwave_actions"), th("settings.zwave_actions_desc")))}
      ${rulesCard(S)}
      <div class="card" data-section="alerts"><div class="card-header"><h2 class="ch">${th("settings.notifications")}</h2></div>
        ${off ? "" : tuningRows(S)}
        ${off ? `<div class="card-content"><div class="alert" style="--a: var(--warning)">${ic("bell-off")}<div class="body"><b>${th("settings.alerts_off")}</b> ${th("settings.alerts_off_text")}</div></div></div>` : ""}
        ${sw("alerts_enabled", s.alerts_enabled, t("settings.send_alerts"), th("settings.send_alerts_desc"))}
        ${sw("persistent_notifications", s.persistent_notifications, t("settings.ha_notifications"), th("settings.ha_notifications_desc"), off)}
        ${sw("fire_events", s.fire_events, t("settings.automation_event"), th("settings.automation_event_desc", { event: "<span class='mono'>z2m_tracker_alert</span>" }), off)}
        ${sw("ha_repairs", s.ha_repairs !== false, t("settings.ha_repairs"), th("settings.ha_repairs_desc"), off)}
        <div class="set-row wide-ctl ${off ? "disabled" : ""}"><div class="text"><div class="t1">${th("settings.mobile")}</div><div class="t2">${th("settings.mobile_desc", { example: '<span translate="no" class="mono">notify.mobile_app_your_phone</span>' })}</div></div>
          <div class="ctl"><input class="field" id="notifySvc" aria-label="${esc(t("settings.mobile"))}" autocomplete="off" value="${esc(s.notify_service || "")}" placeholder="notify.mobile_app_…" autocapitalize="off" autocorrect="off" spellcheck="false" ${off ? "disabled" : ""}><button class="btn" data-act="save-notify" ${off ? "disabled" : ""}>${th("common.save")}</button></div></div>
        ${sw("alert_actions", s.alert_actions !== false, t("settings.alert_actions"), th("settings.alert_actions_desc"), off || !s.notify_service)}
        ${sw("quiet_hours", s.quiet_hours, t("settings.quiet"), th("settings.quiet_desc"), off)}
        <div class="set-row ${off || !s.quiet_hours ? "disabled" : ""}"><div class="text"><div class="t1">${th("settings.quiet_from")}</div></div><div class="ctl">
          <input class="field" type="time" id="quietStart" style="width:120px" value="${esc(s.quiet_start || "23:00")}" aria-label="${esc(t("settings.quiet_from"))}" ${off || !s.quiet_hours ? "disabled" : ""}><span class="muted">${th("settings.quiet_to")}</span>
          <input class="field" type="time" id="quietEnd" style="width:120px" value="${esc(s.quiet_end || "07:00")}" aria-label="${esc(t("settings.quiet_to"))}" ${off || !s.quiet_hours ? "disabled" : ""}></div></div>
        <div class="set-row ${off || !s.quiet_hours ? "disabled" : ""}"><div class="text"><div class="t1">${th("settings.quiet_critical")}</div><div class="t2">${th("settings.quiet_critical_desc")}</div></div><span class="pill">${th("settings.quiet_not_held")}</span></div>
        ${sw("escalate_enabled", s.escalate_enabled, t("settings.escalate"), th("settings.escalate_desc"), off)}
        ${(() => { const dis = off || !s.escalate_enabled ? "disabled" : ""; return `<div class="set-row ${dis}"><div class="text"><div class="t1">${th("settings.escalate_after")}</div></div><div class="ctl"><input class="field num" type="number" inputmode="numeric" data-num="escalate_hours" min="1" max="168" value="${esc(s.escalate_hours ?? 2)}" aria-label="${esc(t("settings.escalate_after"))}" ${dis}><span class="unit">${th("settings.unit_h")}</span></div></div>
        <div class="set-row wide-ctl ${dis}"><div class="text"><div class="t1">${th("settings.escalate_to")}</div><div class="t2">${th("settings.escalate_to_desc", { example: '<span translate="no" class="mono">notify.mobile_app_partner</span>' })}</div></div>
          <div class="ctl"><input class="field" id="escSvc" aria-label="${esc(t("settings.escalate_to"))}" autocomplete="off" value="${esc(s.escalate_service || "")}" placeholder="notify.mobile_app_…" autocapitalize="off" autocorrect="off" spellcheck="false" ${dis}><button class="btn" data-act="save-escalate" ${dis}>${th("common.save")}</button></div></div>
        ${sw("escalate_critical_only", s.escalate_critical_only !== false, t("settings.escalate_critical"), th("settings.escalate_critical_desc"), Boolean(dis))}`; })()}
        <div class="card-actions"><button class="btn" data-act="test-notify" ${off ? "disabled" : ""}>${ic("bell", "s18")}${th("settings.test_notification")}</button><button class="btn" data-act="replay-open">${ic("history", "s18")}${th("replay.open")}</button></div>
      </div>
      ${outboundCard(S)}
      ${homesSettings(sw("share_summary", s.share_summary === true, t("homes.share"), th("homes.share_desc")), sw("other_home_alert", s.other_home_alert === true, t("homes.alert"), th("homes.alert_desc"), off))}
      <div class="card" data-section="summary"><div class="card-header"><div><h2 class="ch">${th("settings.weekly")}</h2><small>${th("settings.weekly_desc")}</small></div></div>
        ${sw("weekly_summary", s.weekly_summary, t("settings.weekly_send"), th("settings.weekly_send_desc", { event: "z2m_tracker_summary" }))}
        <div class="set-row ${s.weekly_summary ? "" : "disabled"}"><div class="text"><div class="t1">${th("settings.when")}</div><div class="t2">${th("settings.when_desc")}</div></div><div class="ctl">
          <select class="field" id="sumDay" aria-label="${esc(t("settings.when_day"))}" ${s.weekly_summary ? "" : "disabled"}>${weekdays.map((n, i) => `<option value="${i}" ${s.summary_day === i ? "selected" : ""}>${n}</option>`).join("")}</select>
          <select class="field" id="sumHour" aria-label="${esc(t("settings.when_hour"))}" ${s.weekly_summary ? "" : "disabled"}>${[...Array(24).keys()].map((h) => `<option value="${h}" ${s.summary_hour === h ? "selected" : ""}>${String(h).padStart(2, "0")}:00</option>`).join("")}</select></div></div>
        ${sw("daily_summary", s.daily_summary === true, t("settings.daily_send"), th("settings.daily_send_desc"))}
        <div class="card-actions"><button class="btn" data-act="send-summary">${th("settings.send_now")}</button><button class="btn" data-act="send-daily">${th("settings.send_daily_now")}</button></div>
      </div>
      <div class="card" data-section="checks"><div class="card-header"><div><h2 class="ch">${th("settings.checks")}</h2><small>${th("settings.checks_desc")}</small></div></div>${sw("learn_rhythm", s.learn_rhythm !== false, t("rhythm.setting"), th("rhythm.setting_desc"))}${sw("expected_outages", s.expected_outages !== false, t("settings.expected_outages"), th("settings.expected_outages_desc"))}
        ${sw("group_silences", s.group_silences !== false, t("settings.group_silences"), th("settings.group_silences_desc"))}
        ${sw("learn_from_model", s.learn_from_model !== false, t("rhythm.model"), th("rhythm.model_desc"))}
        ${sw("late_from_history", s.late_from_history !== false, t("rhythm.history"), th("rhythm.history_desc"))}${profileDefaults()}${checks}</div>
      <div class="card" data-section="thresholds"><div class="card-header"><h2 class="ch">${th("settings.thresholds")}</h2></div>
        ${num("offline_alert_minutes", t("settings.offline_for"), th("settings.offline_for_desc"), 0, 10080, th("settings.unit_min"))}
        ${num("critical_offline_minutes", t("settings.critical_offline_for"), th("settings.critical_offline_for_desc"), 0, 1440, th("settings.unit_min"))}
        ${num("alert_repeat_hours", t("settings.alert_repeat"), th("settings.alert_repeat_desc"), 0, 168, th("settings.unit_h"))}
        ${num("frozen_alert_hours", t("settings.frozen_for"), th("settings.frozen_for_desc"), 1, 720, th("settings.unit_h"))}
        ${sw("stuck_measurement_enabled", s.stuck_measurement_enabled !== false, t("settings.stuck_check"), th("settings.stuck_check_desc"))}
        ${num("stuck_measurement_days", t("settings.stuck_for"), th("settings.stuck_for_desc"), 1, 60, th("settings.unit_days"))}
        ${sw("stuck_battery_voltage", s.stuck_battery_voltage === true, t("settings.stuck_battery"), th("settings.stuck_battery_desc"))}
        ${num("battery_alert_percent", t("settings.battery_at"), th("settings.battery_at_desc"), 0, 100, "%")}
        ${num("odd_battery_drop", t("settings.odd_battery"), th("settings.odd_battery_desc"), 0, 50, "%")}
        ${num("chatty_per_hour", t("settings.chatty_above"), th("settings.chatty_above_desc"), 60, 36000, th("settings.unit_per_h"))}
        ${num("weak_signal_lqi", t("settings.weak_below"), th("settings.weak_below_desc"), 1, 255, "LQI")}
        ${(S.sources || []).includes("zwave") ? num("zwave_dropped_percent", t("settings.zwave_dropped"), th("settings.zwave_dropped_desc"), 1, 100, "%") : ""}
        <div class="set-row"><div class="text"><div class="t1">${th("report.title")}</div><div class="t2">${th("bulk.desc", { n: state.data ? state.data.devices.filter((d) => customEvery(d) && d.status !== "removed").length : 0 })}</div></div><div class="ctl"><button class="btn" data-act="bulk-open" ${state.data ? "" : "disabled"}>${th("bulk.open")}</button></div></div>
        <div class="card-actions"><button class="btn" data-act="replay-open">${ic("history", "s18")}${th("replay.open")}</button></div>
      </div>
      <div class="card"><div class="card-header"><div><h2 class="ch">${th("settings.limits")}</h2><small>${th("settings.limits_desc")}</small></div></div>
        <div class="set-row"><div class="text"><div class="t1">${th("settings.temp_range")}</div><div class="t2">${th("settings.temp_range_desc")}</div></div><div class="ctl">
          <input class="field num" type="number" data-num="impossible_temp_min" min="-100" max="100" value="${esc(s.impossible_temp_min ?? -30)}" aria-label="${esc(t("settings.temp_lowest"))}"><span class="unit">${th("settings.range_to")}</span>
          <input class="field num" type="number" data-num="impossible_temp_max" min="-100" max="100" value="${esc(s.impossible_temp_max ?? 60)}" aria-label="${esc(t("settings.temp_highest"))}"><span class="unit">°C</span></div></div>
        ${num("humidity_stuck_hours", t("settings.humidity_stuck"), th("settings.humidity_stuck_desc"), 1, 168, th("settings.unit_h"))}
        ${num("coordinator_hot_celsius", t("settings.coordinator_hot"), th("settings.coordinator_hot_desc"), 40, 100, "°C")}
      </div>
      <div class="card ${(S.sources || []).includes("zha") ? "" : "z2m-only"}"><div class="card-header"><div><h2 class="ch">${th("settings.routing_scan")}</h2><small>${th(S.stack === "zha" ? "settings.routing_scan_desc_zha" : "settings.routing_scan_desc")}</small></div></div>
        <div class="set-row"><div class="text"><div class="t1">${th("settings.wifi")}</div><div class="t2">${th("settings.wifi_desc")}</div></div><div class="ctl"><input class="field" id="wifiCh" aria-label="${esc(t("settings.wifi"))}" autocomplete="off" style="width:120px" value="${esc(s.wifi_channels || "")}" placeholder="${esc(t("settings.wifi_placeholder"))}"><button class="btn" data-act="save-wifi">${th("common.save")}</button></div></div>
        <div class="set-row z2m-only"><div class="text"><div class="t1">${th("settings.schedule")}</div><div class="t2">${th("settings.last_scans", { scans: esc(scans) })}</div></div><div class="ctl"><select class="field" id="scanHour" aria-label="${esc(t("settings.schedule"))}">${hours}</select></div></div>
        ${sw("scan_after_change", s.scan_after_change !== false && !scanOff, t("settings.scan_after_change"), th(scanOff || "settings.scan_after_change_desc"), Boolean(scanOff))}
        ${(S.sources || []).includes("z2m") ? num("networkmap_timeout_minutes", t("settings.scan_timeout"), th("settings.scan_timeout_desc"), 5, 240, th("settings.unit_min")) : ""}
        <div class="card-actions"><button class="btn" data-act="scan">${ic("sitemap", "s18")}${th("settings.scan_now")}</button></div>
      </div>
      <div class="card"><div class="card-header"><div><h2 class="ch">${th("settings.naming")}</h2><small>${th("settings.naming_desc")}</small></div></div>
        <div class="set-row wide-ctl"><div class="text"><div class="t1">${th("settings.naming_pattern")}</div><div class="t2">${th("settings.naming_tokens", NAME_TOKENS_HTML)}</div></div>
          <div class="ctl"><input class="field" id="namePattern" aria-label="${esc(t("settings.naming_pattern"))}" aria-describedby="nameExample" autocomplete="off" spellcheck="false" maxlength="80" value="${esc(s.naming_pattern || "")}" placeholder="{area} {type} {n}…"><button class="btn" data-act="save-naming">${th("common.save")}</button></div></div>
        <div class="set-row"><div class="text"><div class="t1">${th("settings.naming_example")}</div><div class="t2" id="nameExample" aria-live="polite">${esc(namingExample(s.naming_pattern))}</div></div></div>
      </div>
      <div class="card z2m-only"><div class="card-header"><h2 class="ch">${th("settings.broker")}</h2></div>
        ${sw("retained_autoclear", s.retained_autoclear, t("settings.retained_autoclear"), th("settings.retained_autoclear_desc"))}
        ${sw("broker_stats", s.broker_stats !== false, t("settings.broker_stats"), th("settings.broker_stats_desc"))}
      </div>
      <div class="card ${(S.sources || []).includes("zha") ? "" : "z2m-only"}"><div class="card-header"><h2 class="ch">${th("settings.entities")}</h2></div>
        ${sw("ha_entities", s.ha_entities, t("settings.entities_add"), [S.stack === "zha" ? "" : th("settings.entities_desc", { n: S.entities }), (S.sources || []).includes("zha") ? th("settings.entities_desc_zha") : ""].filter(Boolean).join(" "))}
      </div>
      <div class="card" data-section="history"><div class="card-header"><h2 class="ch">${th("settings.history")}</h2></div>
        ${sw("problem_history", s.problem_history !== false, t("settings.problem_history"), th("settings.problem_history_desc"))}
        ${sw("history_fair_share", s.history_fair_share !== false, t("settings.fair_history"), th("settings.fair_history_desc"))}
        ${sw("hide_empty_incidents", s.hide_empty_incidents !== false, t("settings.hide_empty"), th("settings.hide_empty_desc"))}
      </div>
      ${storageCard(sw("storage_auto_resume", s.storage_auto_resume !== false, t("storage.auto"), th("storage.auto_desc"))
        + num("long_offline_days", t("storage.long_offline"), th("storage.long_offline_desc"), 0, 365, th("settings.unit_days")))}
      <div class="card" data-section="ignored"><div class="card-header"><h2 class="ch">${th("settings.ignored")}</h2></div>
        ${S.muted.length ? S.muted.map((m) => { const c = S.checks.find((x) => x.key === m.kind); return `<div class="set-row"><div class="text"><div class="t1">${esc(m.name)}</div><div class="t2">${esc(c ? checkLabel(c) : m.kind)} · ${m.until ? th("settings.until", { date: esc(fmtDate(m.until)) }) : th("settings.forever")}</div></div><div class="ctl"><button class="btn" data-act="unmute" data-ieee="${esc(m.ieee)}" data-kind="${esc(m.kind)}"${m.key ? ` data-key="${esc(m.key)}"` : ""}>${th("common.stop_ignoring")}</button></div></div>`; }).join("") + `<div class="card-actions"><button class="btn" data-act="unmute-all">${th("settings.stop_ignoring_all")}</button></div>` : `<div class="set-row"><div class="text"><div class="t2">${th("settings.nothing_ignored")}</div></div></div>`}
      </div>
      <div class="card" data-section="batteries"><div class="card-header"><div><h2 class="ch">${th("settings.batteries")}</h2><small>${th("settings.batteries_desc")}</small></div></div>
        ${sw("battery_auto_detect", s.battery_auto_detect !== false, t("settings.battery_detect"), th("settings.battery_detect_desc"))}
        ${sw("battery_confirm_detected", s.battery_confirm_detected === true, t("settings.battery_confirm"), th("settings.battery_confirm_desc"), s.battery_auto_detect === false)}
        ${sw("battery_cold_cause", s.battery_cold_cause !== false, t("settings.battery_cold_cause"), th("settings.battery_cold_cause_desc"))}
        <div class="set-row"><div class="text"><div class="t1">${th("cells.settings")}</div><div class="t2">${th("cells.settings_desc")}</div></div><div class="ctl"><button class="btn" data-act="cell-add">${th("cells.add")}</button></div></div>
      </div>
      <div class="card" data-section="brands"><div class="card-header"><div><h2 class="ch">${th("brands.settings_title")}</h2><small>${th("brands.settings_desc")}</small></div></div>
        ${brandList().length ? brandList().map((b) => `<div class="set-row compact"><div class="text"><div class="t1">${esc(b)}</div></div><div class="ctl"><button class="icon-btn" data-act="brand-remove" data-brand="${esc(b)}" aria-label="${esc(t("brands.remove", { brand: b }))}">${ic("delete", "s20")}</button></div></div>`).join("") : `<div class="set-row"><div class="text"><div class="t2">${th("brands.none")}</div></div></div>`}
        <div class="stock-add"><input class="field" id="brandNew" maxlength="40" autocomplete="off" placeholder="${esc(t("battery.brand_placeholder"))}" aria-label="${esc(t("brands.new"))}"><button class="btn" data-act="brand-add">${ic("plus", "s18")}${th("shop.add")}</button></div>
        ${batteryPricesHtml()}
        <div class="set-row"><div class="text"><div class="t1">${th("costs.energy_price_title")}</div><div class="t2">${th("costs.energy_price_desc")}</div></div><div class="ctl"><input class="field num" type="number" id="energyPrice" min="0" max="100" step="0.001" inputmode="decimal" value="${esc(s.energy_price || "")}" placeholder="—" aria-label="${esc(t("costs.energy_price_title"))}"><button class="btn" data-act="save-energy-price">${th("common.save")}</button></div></div>
        <div class="set-row wide-ctl"><div class="text"><div class="t1">${th("shop.url_title")}</div><div class="t2">${th("shop.url_desc")}</div></div><div class="ctl"><input class="field" id="shopUrl" inputmode="url" autocomplete="off" autocapitalize="off" autocorrect="off" spellcheck="false" maxlength="200" value="${esc(s.battery_shop_url || "")}" placeholder="https://www.amazon.co.uk/s?k={type}+battery…" aria-label="${esc(t("shop.url_title"))}"><button class="btn" data-act="save-shop-url">${th("common.save")}</button></div></div>
      </div>
      <div class="card"><div class="card-header"><div><h2 class="ch">${th("community.title")}</h2><small>${th("settings.community_desc")}</small></div></div>
        ${sw("community_ratings_fetch", s.community_ratings_fetch !== false, t("settings.community_fetch"), th("settings.community_fetch_desc"))}
      </div>
      ${S.networks.some((n) => stackOfNet(n.topic) === "z2m") ? `<div class="card"><div class="card-header"><h2 class="ch">${th("zupd.settings")}</h2></div>
        ${sw("z2m_update_card", s.z2m_update_card !== false, t("zupd.switch"), th("zupd.switch_desc"))}
        ${sw("z2m_update_notify", s.z2m_update_notify !== false, t("zupd.notify"), th("zupd.notify_desc"), s.z2m_update_card === false)}
        ${z2mUpdateRows(S)}
      </div>` : ""}
      <div class="card"><div class="card-header"><h2 class="ch">${th("settings.appearance")}</h2></div>
        <div class="set-row"><div class="text"><div class="t1">${th("settings.language")}</div><div class="t2">${th("settings.language_desc")}</div>${machineNote()}</div><div class="ctl"><select class="field" id="langSel" aria-label="${esc(t("settings.language"))}"><option value="auto" ${I18N.pref === "auto" ? "selected" : ""}>${th("settings.language_auto", { code: esc(I18N.auto) })}</option>${I18N.langs.map((l) => `<option value="${esc(l.code)}" ${I18N.pref === l.code ? "selected" : ""}>${esc(l.name || l.code)}</option>`).join("")}</select></div></div>
        <div class="set-row"><div class="text"><div class="t1">${th("settings.theme")}</div><div class="t2">${th("settings.theme_desc")}</div></div><div class="ctl"><select class="field" id="themeSel" aria-label="${esc(t("settings.theme"))}">${THEMES.map((x) => `<option value="${x}" ${theme === x ? "selected" : ""}>${th(`theme.${x}`)}</option>`).join("")}</select></div></div>
        <div class="set-row"><div class="text"><div class="t1">${th("demo.title")}</div><div class="t2">${th("demo.desc")}</div></div><div class="ctl"><label class="switch"><input type="checkbox" data-demo ${S.demo?.on ? "checked" : ""} aria-label="${esc(t("demo.title"))}"><span class="track"></span><span class="thumb"></span></label></div></div>
        <div class="set-row"><div class="text"><div class="t1">${th("menu.import_history")}</div><div class="t2">${th("settings.import_desc")}</div></div><div class="ctl"><button class="btn" data-act="import">${th("common.import")}</button></div></div>
        <div class="set-row"><div class="text"><div class="t1">${th("settings.backup")}</div><div class="t2">${th("settings.backup_desc")} ${th("photo.backup")}</div></div><div class="ctl"><a class="btn" href="api/backup" download>${th("common.download")}</a><button class="btn" data-act="restore">${th("common.restore")}</button><input type="file" id="restoreFile" accept=".json,application/json" hidden></div></div>
        <div class="set-row"><div class="text"><div class="t1">${th("settings_file.title")}</div><div class="t2">${th("settings_file.desc")}</div></div><div class="ctl"><a class="btn" href="api/settings_file" download>${th("settings_file.export")}</a><button class="btn" data-act="settings-import">${th("common.import")}</button><input type="file" id="settingsFile" accept=".json,application/json" hidden></div></div>
        ${managedRow(S)}
        <div class="set-row"><div class="text"><div class="t1">${th("settings.export")}</div><div class="t2">${th("settings.export_desc")}</div></div><div class="ctl"><a class="btn" href="api/export.csv" download>${th("menu.export_csv")}</a></div></div>
        <div class="set-row"><div class="text"><div class="t1">${th("settings.networks")}</div><div class="t2">${th("settings.networks_list", { topics: S.networks.map((n) => esc(n.topic)).join(", ") })}</div></div><div class="ctl">${S.networks.filter((n) => n.panel).map((n) => `<a class="btn" href="${esc(n.panel)}" target="_top">${esc(netLabel(n.topic))}${ic("open-in-new", "s18")}</a>`).join("")}</div></div>
        <div class="set-row"><div class="text"><div class="t1">${th("mode.setting")}</div><div class="t2">${th("mode.setting_desc")}</div></div><div class="ctl"><select class="field" id="modeSel" aria-label="${esc(t("mode.setting"))}"><option value="simple" ${isSimple() ? "selected" : ""}>${th("mode.simple")}</option><option value="advanced" ${isSimple() ? "" : "selected"}>${th("mode.advanced")}</option></select></div></div>
        <div class="set-row"><div class="text"><div class="t1">${th("settings.details")}</div><div class="t2">${th("settings.details_desc")}</div></div><div class="ctl"><select class="field" id="layoutSel" aria-label="${esc(t("settings.details"))}"><option value="page" ${state.layout === "page" ? "selected" : ""}>${th("settings.full_page")}</option><option value="pane" ${state.layout === "pane" ? "selected" : ""}>${th("settings.side_panel")}</option><option value="dialog" ${state.layout === "dialog" ? "selected" : ""}>${th("settings.popup")}</option></select></div></div>
        <div class="set-row"><div class="text"><div class="t1">${th("settings.term_help")}</div><div class="t2">${th("settings.term_help_desc")}</div></div><div class="ctl"><label class="switch"><input type="checkbox" id="termHelp" ${termsOn() ? "checked" : ""} aria-label="${esc(t("settings.term_help"))}"><span class="track"></span><span class="thumb"></span></label></div></div>
        <div class="set-row links"><div class="text"><div class="t1">${th("settings.version")}</div><div class="t2">Shepherd ${esc(S.version)}</div></div><div class="ctl">${LINKS.map(([href, label]) => `<a class="btn" href="${href}" target="_blank" rel="noopener">${th(label)}${ic("open-in-new", "s18")}</a>`).join("")}<a class="btn support" href="${SUPPORT}" target="_blank" rel="noopener">${ic("heart-outline", "s18")}${th("links.support_short")}</a></div></div>
      </div>
      ${diskCard()}
      ${fbCard()}`;
    // Settings runs to many screens on a phone: a row of chips jumps to each section.
    // Hidden cards (Zigbee2MQTT-only ones with ZHA) get no chip. The phone's section classes come off
    // first: with one section open they hide every card, which would leave none numbered and close it.
    $("#view").classList.remove("set-idx", "set-one");
    const cards = [...$("#view").querySelectorAll(":scope > .card")].filter((c) => c.querySelector(":scope > .card-header") && getComputedStyle(c).display !== "none");
    const nav = document.createElement("nav");
    nav.className = "chips jump set-nav";
    nav.setAttribute("aria-label", t("tabs.settings"));
    cards.forEach((c, n) => {
      const h = c.querySelector(":scope > .card-header");
      c.id = `set-${n}`;
      const b = document.createElement("button");
      b.className = "chip"; b.type = "button"; b.dataset.jump = c.id;
      const title = (h.querySelector(":scope > div")?.firstChild?.textContent || h.firstChild?.textContent || "").trim();
      if (!title) return;
      // The description and the chevron only show in the phone's section list.
      b.innerHTML = `<span class="sn-t">${esc(title)}</span><span class="sn-d">${esc((h.querySelector("small")?.textContent || "").trim())}</span>${ic("chevron-right")}`;
      nav.append(b);
    });
    $("#view").prepend(nav);
    // Search sits above the section chips. It filters what is drawn, so it never asks the app for anything.
    const find = document.createElement("div");
    find.className = "set-find";
    find.innerHTML = `<label class="search">${ic("magnify")}<input id="setQ" type="search" placeholder="${esc(t("settings.search"))}" value="${esc(state.setQuery)}" autocomplete="off" spellcheck="false" aria-label="${esc(t("settings.search"))}"></label><button type="button" class="chip" id="setChanged" data-act="set-changed" aria-pressed="${!!state.setChanged}">${ic("filter-variant", "s18")}${th("settings.changed")} <span class="n" id="setChangedN"></span></button><span class="set-count" id="setCount" role="status"></span>`;
    const none = document.createElement("div");
    none.className = "card"; none.id = "setNone"; none.hidden = true; none.setAttribute("role", "status");
    const back = document.createElement("div");
    back.className = "crumb set-back";
    back.innerHTML = `<button class="btn" data-act="set-back">${ic("arrow-left", "s18")}${th("tabs.settings")}</button>`;
    $("#view").prepend(find);
    $("#view").prepend(back);
    $("#view").append(none);
    srcSync();
    markManaged(S);
    markDefaults(S);
    applySetSearch();
    fbRefresh();
    homesRefresh();
    if (refetch || !state.disk) diskRefresh();
    markSetNav();
    fadeEdges();
    if (state.jumpPrices) { state.jumpPrices = false; const to = $("#batteryPrices"); if (to) { window.scrollTo({ top: to.getBoundingClientRect().top + window.scrollY - $(".toolbar").offsetHeight - 8 }); $("[data-bprice]")?.focus({ preventScroll: true }); } }
    if (state.jumpZha) { state.jumpZha = false; const el = $('#view [data-set="zha_actions"]'); if (el) { window.scrollTo({ top: el.closest(".set-row").getBoundingClientRect().top + window.scrollY - $(".toolbar").offsetHeight - 8 }); el.focus({ preventScroll: true }); } }
    if (state.jumpBrands) { state.jumpBrands = false; const to = $("#view [data-section=brands]"); if (to) { window.scrollTo({ top: to.getBoundingClientRect().top + window.scrollY - $(".toolbar").offsetHeight - 8 }); $("#brandNew")?.focus({ preventScroll: true }); } }
  };
  // Settings → Help & feedback: a bug report or feature request, built by api/feedback as a
  // pre-filled GitHub "new issue" link. Nothing is sent from here: it is posted on GitHub.
  // Typing never re-renders the card; the draft is kept in localStorage until it is opened.
  const FB_KEY = "z2mt.feedback";
  const FB_FIELDS = { bug: [["what_happened", true, 4], ["expected", false, 2], ["steps", false, 3]], feature: [["problem", true, 4], ["solution", false, 3], ["alternatives", false, 2]] };
  const fbDraft = () => {
    if (state.fb) return state.fb;
    let saved = null;
    try { saved = JSON.parse(store.get(FB_KEY) || "null"); } catch (e) { saved = null; }
    const blank = { kind: "bug", setup: true, logs: true, bug: {}, feature: {} };
    state.fb = saved && typeof saved === "object" ? { ...blank, ...saved, kind: saved.kind === "feature" ? "feature" : "bug" } : blank;
    return state.fb;
  };
  const fbBrowser = () => {
    const ua = navigator.userAgent; let m, os = "";
    if ((m = /(?:iPhone|iPad|CPU) OS (\d+)[_.](\d+)/.exec(ua))) os = `iOS ${m[1]}.${m[2]}`;
    else if ((m = /Android (\d+)/.exec(ua))) os = `Android ${m[1]}`;
    else if (/Mac OS X/.test(ua)) os = "macOS"; else if (/Windows/.test(ua)) os = "Windows"; else if (/Linux/.test(ua)) os = "Linux";
    const name = /Home ?Assistant\//.test(ua) ? "Home Assistant app" : (m = /Edg\/(\d+)/.exec(ua)) ? `Edge ${m[1]}` : (m = /(?:Firefox|FxiOS)\/(\d+)/.exec(ua)) ? `Firefox ${m[1]}`
      : (m = /(?:Chrome|CriOS)\/(\d+)/.exec(ua)) ? `Chrome ${m[1]}` : (m = /Version\/(\d+).*Safari/.exec(ua)) ? `Safari ${m[1]}` : "";
    return [name, os].filter(Boolean).join(" on ");
  };
  const fbCard = () => {
    const d = fbDraft(), form = d[d.kind];
    const kinds = ["bug", "feature"].map((k) => `<button type="button" class="chip" data-act="fb-kind" data-v="${k}" aria-pressed="${d.kind === k}">${ic(k === "bug" ? "bug-outline" : "lightbulb", "s18")}${th(`feedback.kind_${k}`)}</button>`).join("");
    const text = ([key, req, rows]) => `<label class="wide">${th(`feedback.${d.kind}_${key}`)}${req ? " *" : ""}<textarea class="field" data-fb="${key}" rows="${rows}" maxlength="4000" ${req ? 'aria-required="true"' : ""} placeholder="${esc(t(`feedback.${d.kind}_${key}_hint`))}">${esc(form[key] || "")}</textarea></label>`;
    const sw2 = (key, label, desc) => `<div class="set-row"><div class="text"><div class="t1">${th(label)}</div><div class="t2">${th(desc)}</div></div><div class="ctl"><label class="switch"><input type="checkbox" data-fb-opt="${key}" ${d[key] !== false ? "checked" : ""} aria-label="${esc(t(label))}"><span class="track"></span><span class="thumb"></span></label></div></div>`;
    return `<div class="card fb" data-section="feedback"><div class="card-header"><div><h2 class="ch">${th("feedback.title")}</h2><small>${th("feedback.desc")}</small></div></div>
      <div class="chips fb-kinds" role="group" aria-label="${esc(t("feedback.title"))}">${kinds}</div>
      <div class="form">
        <label class="wide">${th("feedback.title_field")} *<input class="field" data-fb="title" maxlength="200" autocomplete="off" aria-required="true" value="${esc(form.title || "")}" placeholder="${esc(t(`feedback.${d.kind}_title_hint`))}"></label>
        ${FB_FIELDS[d.kind].map(text).join("")}
      </div>
      ${sw2("setup", "feedback.include_setup", "feedback.include_setup_desc")}
      ${d.kind === "bug" ? sw2("logs", "feedback.include_logs", "feedback.include_logs_desc") : ""}
      <div class="sub-h">${th("feedback.preview")}</div>
      <pre id="fbPreview" class="fb-pre" aria-live="polite">${esc(t("common.loading"))}</pre>
      <div class="row-actions"><button class="btn" data-act="fb-clear">${th("feedback.clear")}</button><span class="spacer"></span>
        <a class="btn" id="fbSearch" href="https://github.com/tempus2016/z2m-device-tracker/issues" target="_blank" rel="noopener">${ic("magnify", "s18")}${th("feedback.search")}</a>
        <button class="btn" data-act="fb-copy">${ic("content-copy", "s18")}${th("feedback.copy")}</button>
        <a class="btn filled" id="fbGo" href="#" target="_blank" rel="noopener" aria-disabled="true">${ic("open-in-new", "s18")}${th("feedback.open")}</a></div>
      <p class="cm-note" id="fbStatus" aria-live="polite"></p>
      <div class="set-row"><div class="text"><div class="t1">${th("helper.title")}</div><div class="t2">${th("helper.settings_desc")}</div></div><div class="ctl"><button class="btn" data-act="helper-open">${ic("note-text-outline", "s18")}${th("helper.make")}</button></div></div>
    </div>`;
  };
  let fbTimer = null, fbSeq = 0;
  const fbRefresh = async () => {
    const d = fbDraft();
    const seq = ++fbSeq;
    try {
      const r = await api("api/feedback", { kind: d.kind, form: d[d.kind], setup: d.setup !== false, logs: d.logs !== false, language: I18N.code, browser: fbBrowser() });
      if (seq !== fbSeq) return;
      state.fbResult = r;
      const pre = $("#fbPreview"), go = $("#fbGo"), status = $("#fbStatus"), search = $("#fbSearch");
      if (!pre) return;
      const preview = [r.setup, d.kind === "bug" && r.logs.length ? `${t("feedback.log_heading", { n: r.logs_used })}\n${r.logs.slice(r.logs.length - r.logs_used).join("\n")}` : ""].filter(Boolean).join("\n\n");
      pre.textContent = preview || t("feedback.preview_empty");
      go.href = r.url || "#"; go.setAttribute("aria-disabled", String(!r.url));
      search.href = r.search_url;
      status.textContent = r.missing.length ? t("feedback.missing", { fields: r.missing.map((k) => t(k === "title" ? "feedback.title_field" : `feedback.${d.kind}_${k}`)).join(", ") })
        : r.over ? t("feedback.too_long", { n: r.over })
        : [r.logs_dropped ? t("feedback.logs_trimmed", { n: r.logs_dropped }) : "", t("feedback.ready")].filter(Boolean).join(" ");
    } catch (err) { if (seq === fbSeq) { const s = $("#fbStatus"); if (s) s.textContent = err.message; } }
  };
  const fbSave = () => { store.set(FB_KEY, JSON.stringify(state.fb)); clearTimeout(fbTimer); fbTimer = setTimeout(fbRefresh, 300); };
  $("#view").addEventListener("input", (e) => {
    const key = e.target.dataset?.fb;
    if (!key || !state.fb) return;
    state.fb[state.fb.kind][key] = e.target.value;
    fbSave();
  });
  $("#view").addEventListener("change", (e) => {
    const key = e.target.dataset?.fbOpt;
    if (!key || !state.fb) return;
    state.fb[key] = e.target.checked;
    fbSave();
  });
  document.addEventListener("click", (e) => {
    const b = e.target.closest?.("[data-act^='fb-'], #fbGo");
    if (!b || !state.fb) return;
    if (b.id === "fbGo") {
      if (b.getAttribute("aria-disabled") === "true") { e.preventDefault(); $("#fbStatus")?.focus?.(); snack($("#fbStatus")?.textContent || ""); return; }
      // GitHub opens in a new tab with the report filled in; the draft is done with.
      setTimeout(() => { state.fb = null; store.set(FB_KEY, ""); renderSettings(false); snack(t("feedback.opened"), 5000); }, 0);
      return;
    }
    if (b.dataset.act === "fb-kind") { state.fb.kind = b.dataset.v === "feature" ? "feature" : "bug"; store.set(FB_KEY, JSON.stringify(state.fb)); renderSettings(false); }
    else if (b.dataset.act === "fb-copy") { if (state.fbResult) fbCopy(state.fbResult.markdown); }
    else if (b.dataset.act === "fb-clear") { state.fb = null; store.set(FB_KEY, ""); renderSettings(false); }
  });
  // Settings → Battery brands: a price per battery type for Upkeep → Costs. Types in use, plus any priced before.
  const batteryPricesHtml = () => {
    if (!state.data) return "";
    const prices = state.data.battery_prices || {};
    const types = [...new Set([...(state.data.running_costs?.types || []), ...Object.keys(prices)])].sort((a, b) => collator.compare(a, b));
    const rows = types.map((ty) => `<div class="set-row compact"><div class="text"><div class="t1">${esc(ty)}</div></div><div class="ctl"><input class="field num" type="number" min="0" max="1000" step="0.01" inputmode="decimal" data-bprice="${esc(ty)}" value="${prices[ty] ?? ""}" placeholder="—" aria-label="${esc(t("costs.price_of", { type: ty }))}"></div></div>`).join("");
    return `<div class="set-row" id="batteryPrices"><div class="text"><div class="t1">${th("costs.prices_title")}</div><div class="t2">${th("costs.prices_desc")}</div></div></div>
      ${rows || `<div class="set-row"><div class="text"><div class="t2">${th("costs.prices_none")}</div></div></div>`}
      ${rows ? `<div class="card-actions"><button class="btn" data-act="save-battery-prices">${th("common.save")}</button></div>` : ""}`;
  };

  // ------------------------------------------------------------ quieter alert suggestions
  const tuneOf = (b) => (state.settings?.tuning || []).find((x) => x.id === b.dataset.id);
  const tuneDone = async (msg, ms, undo) => {
    snack(msg, ms, async () => { await undo(); load(); if (state.view === "settings") await renderSettings(); });
    load();
    if (state.view !== "settings") return;
    await renderSettings();
    // The row that had the focus is gone: go to the next suggestion, or the test button when that was the last.
    $('#view .tune .btn, #view [data-section="alerts"] [data-act="replay-open"]')?.focus({ preventScroll: true });
  };
  Object.assign(actions, {
    async "tune-apply"(b) {
      const x = tuneOf(b);
      if (!x) return;
      b.disabled = true;
      try {
        if (x.action === "mute") {
          await api("api/mute", { ieee: x.ieee, kind: x.kind, muted: true, days: x.for_days });
          await tuneDone(t("mute.done_days", { n: x.for_days }), 0, () => api("api/mute", { ieee: x.ieee, kind: x.kind, muted: false }));
        } else {
          const done = await api("api/settings", { changes: tuneChanges(x) });
          // Undo changes this one setting back and leaves whatever else was changed since.
          const back = () => api("api/settings", { changes: x.action === "raise" ? { [x.setting]: x.current } : { notify_checks: setMember(state.settings.settings.notify_checks, x.kind, true) } });
          await tuneDone(t(done.persisted ? "common.saved" : "settings.not_persisted"), done.persisted ? 0 : 5000, back);
        }
      } catch (err) { b.disabled = false; snack(err.message, ERR_MS); }
    },
    async "tune-hide"(b) {
      const id = b.dataset.id;
      b.disabled = true;
      try { await api("api/alerts/tuning", { id }); await tuneDone(t("tune.hidden"), 0, () => api("api/alerts/tuning", { id, restore: true })); } catch (err) { b.disabled = false; snack(err.message, ERR_MS); }
    },
  });
