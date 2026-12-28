// Shepherd sidebar script, part 12 of 12 (boot): expected reporting, stored devices, events and start-up.
// Plain scripts with no build step: they share one global scope and index.html loads them in order.
"use strict";
  // ------------------------------------------------------------ expected reporting for many devices
  // Suggested limit: the device's usual gap between messages times a multiplier, rounded up to a tidy value (30 s to 7 days).
  const TIDY_SECONDS = [30, 45, 60, 120, 180, 300, 600, 900, 1200, 1800, 2700, 3600, 7200, 10800, 14400, 21600, 28800, 43200, 86400, 172800, 259200, 432000, 604800];
  // A device exposing none of these only sends when something happens (door, button, plain switch), so a gap-based limit would misfire.
  const PERIODIC = new Set(["temperature", "local_temperature", "humidity", "pressure", "power", "energy", "current", "co2", "voc", "formaldehyd", "pm25", "pm10", "aqi", "illuminance", "illuminance_lux", "soil_moisture"]);
  const BULK_MULTS = [2, 3, 5, 10];
  const isBattery = (d) => d.power_source === "Battery" || typeof d.battery === "number";
  const bulkRows = (b) => (state.data?.devices || [])
    .filter((d) => d.status !== "removed" && d.type !== "Coordinator" && (isBattery(d) ? b.battery : b.mains) && (!b.unset || !customEvery(d)))
    .map((d) => {
      // The 6-hour rate alone is only trusted with a dozen messages behind it; one message from a new device isn't a pattern.
      const m = d.metrics || {}, rate = m.msg_rate_prev || ((m.msg_24h || 0) >= 12 && m.msg_rate_6h);
      const gap = rate ? 3600 / rate : null;
      const onChange = (d.features || []).length > 0 && !d.features.some((f) => PERIODIC.has(f));
      const next = gap && !onChange ? TIDY_SECONDS.find((s) => s >= gap * b.mult) ?? TIDY_SECONDS.at(-1) : null;
      const now = customEvery(d);
      const picked = (next || now) && (b.picks.has(d.ieee) ? b.picks.get(d.ieee) : !!next);
      return { d, name: nameOf(d) || d.ieee, gap, now, next, why: onChange ? "on_change" : "no_data", picked: !!picked };
    })
    .sort((x, y) => x.name.localeCompare(y.name));
  const renderBulk = () => {
    const dlg = $("#bulkDlg"), b = state.bulk;
    if (!b) return;
    const rows = bulkRows(b);
    const applyN = rows.filter((r) => r.picked && r.next).length, offN = rows.filter((r) => r.picked && r.now).length;
    const group = b.mains && b.battery ? "all" : b.mains ? "mains" : b.battery ? "battery" : "";
    const chip = (act, v, on, label) => `<button class="chip" data-act="${act}" data-v="${v}" aria-pressed="${on}">${ic("check", "s18")}${label}</button>`;
    const table = `<div class="table-wrap"><table class="dt bulk"><thead><tr><th scope="col" class="cb"><span class="sr">${th("bulk.col.pick")}</span></th><th scope="col">${th("bulk.col.device")}</th><th scope="col" class="num">${th("bulk.col.gap")}</th><th scope="col" class="num">${th("bulk.col.now")}</th><th scope="col" class="num">${th("bulk.col.new")}</th></tr></thead><tbody>
      ${rows.map((r, i) => `<tr class="${r.next ? "" : "no-change"}"><td class="cb"><label><input type="checkbox" id="bulkPick${i}" data-bulk="${esc(r.d.ieee)}" ${r.picked ? "checked" : ""} ${r.next || r.now ? "" : "disabled"}></label></td><td><label class="name" for="bulkPick${i}">${esc(r.name)}</label></td><td class="num">${r.gap ? esc(span(r.gap)) : "—"}</td><td class="num">${r.now ? esc(span(r.now)) : th("report.off")}</td><td class="num ${r.next ? "new" : ""}">${r.next ? esc(span(r.next)) : th(`bulk.${r.why}`)}</td></tr>`).join("")}</tbody></table></div>`;
    const scroll = dlg.querySelector(".more-body")?.scrollTop || 0;
    dlg.innerHTML = `
      <div class="more-head"><button class="icon-btn" data-act="bulk-close" aria-label="${esc(t("common.close"))}">${ic("close")}</button><div class="titles"><h2 id="bulkTitle">${th("bulk.title")}</h2></div></div>
      <div class="more-body"><p class="rep-intro">${th("bulk.intro")}</p>
        <div class="chips bulk-chips" role="group" aria-label="${esc(t("bulk.title"))}">${BULK_MULTS.map((m) => chip("bulk-mult", m, b.mult === m, `${m}×`)).join("")}<span class="gap"></span>${["mains", "battery", "unset"].map((k) => chip("bulk-group", k, b[k], th(`bulk.${k}`))).join("")}</div>
        ${rows.length ? table : `<div class="card-content muted">${th(group ? "bulk.none" : "bulk.pick_group")}</div>`}</div>
      <div class="rep-foot"><span class="count">${group ? th(`bulk.count_${group}`, { n: applyN, total: rows.length }) : ""}</span>${offN ? `<button class="btn" data-act="bulk-off" ${b.busy ? "disabled" : ""}>${th("bulk.turn_off", { n: offN })}</button>` : ""}<button class="btn" data-act="bulk-close">${th("common.cancel")}</button><button class="btn filled" data-act="bulk-apply" ${applyN && !b.busy ? "" : "disabled"}>${th("bulk.apply", { n: applyN })}</button></div>`;
    dlg.querySelector(".more-body").scrollTop = scroll;
  };
  const bulkSend = async (want, seconds, doneKey) => {
    const b = state.bulk;
    if (!b || b.busy) return;
    const items = bulkRows(b).filter((r) => r.picked && want(r)).map((r) => ({ ieee: r.d.ieee, seconds: seconds(r) }));
    if (!items.length) return;
    b.busy = true; renderBulk();
    try {
      const res = await api("api/report_every", { items });
      snack(res.errors?.length ? t("bulk.partly", { n: res.applied, failed: res.errors.length, error: res.error || "" }) : t(doneKey, { n: res.applied }), 4000);
      $("#bulkDlg").close();
    } catch (err) { snack(err.message, 4000); b.busy = false; renderBulk(); }
    await load();
    if (state.view === "settings") renderSettings(false);
  };
  Object.assign(actions, {
    "bulk-open"() { state.bulk = { mult: 3, mains: true, battery: false, unset: false, picks: new Map(), busy: false }; renderBulk(); $("#bulkDlg").showModal(); },
    "bulk-close"() { $("#bulkDlg").close(); },
    // A page whose script did not arrive (lazy.js): ask for it again.
    "part-retry"(b) { partRetry(b.dataset.part); },
    "bulk-mult"(b) { state.bulk.mult = Number(b.dataset.v); renderBulk(); },
    "bulk-group"(b) { state.bulk[b.dataset.v] = !state.bulk[b.dataset.v]; renderBulk(); },
    "bulk-apply"() { return bulkSend((r) => r.next, (r) => r.next, "bulk.applied"); },
    "bulk-off"() { return bulkSend((r) => r.now, () => null, "bulk.turned_off"); },
  });
  $("#bulkDlg").addEventListener("close", () => { state.bulk = null; });

  // ------------------------------------------------------------ stored devices + storage groups
  const storageDone = async (msg) => { if (msg) snack(msg); await load(); if (state.view === "settings") renderSettings(false); };
  const groupById = (id) => (state.data?.storage_groups || []).find((g) => g.id === id);
  const saveGroup = async (group) => { const res = await api("api/storage_group", { group }); return res.id; };
  SEL_ACTIONS.push(["snooze-picked", "select.snooze", "bell-off", (n) => n > 0]);
  SEL_ACTIONS.push(["area-picked", "select.area", "map-marker-outline", (n) => n > 0]);
  SEL_ACTIONS.unshift(["mute-picked", "select.ignore", "bell-off", (n) => n > 0]);
  SEL_ACTIONS.push(["store-picked", "storage.store", "archive-outline", (n) => n > 0]);
  SEL_ACTIONS.push(["group-picked", "storage.add_to_group", "folder-plus-outline", (n) => n > 0]);
  Object.assign(actions, {
    async "store-picked"() {
      const items = pickedList().filter((ieee) => !state.byIeee.get(ieee)?.stored);
      try {
        const res = await api("api/stored", { items: pickedList(), stored: true }); state.picked.clear(); await storageDone();
        snack(t("storage.stored_n", { n: res.changed }), 0, async () => { await api("api/stored", { items, stored: false }); await storageDone(t("storage.back_n", { n: items.length })); });
      } catch (err) { snack(err.message, ERR_MS); }
    },
    async "group-picked"() {
      const groups = state.data?.storage_groups || [], picked = pickedList();
      const ok = await confirmDialog({ title: t("storage.add_title", { n: picked.length }), ok: t("storage.add_ok"), filled: true,
        html: `<label>${th("storage.group")}<select class="field" id="sgPick">${groups.map((g) => `<option value="${esc(g.id)}">${esc(g.name)}</option>`).join("")}<option value="">${th("storage.new_group")}…</option></select></label>
          <label>${th("storage.new_name")}<input class="field" id="sgName" maxlength="40" autocomplete="off" placeholder="${esc(t("storage.name_placeholder"))}"></label>` });
      if (!ok) return;
      const id = $("#sgPick")?.value, g = id ? groupById(id) : null;
      try {
        if (g) await saveGroup({ id: g.id, name: g.name, devices: [...new Set([...g.devices, ...picked])] });
        else await saveGroup({ name: $("#sgName")?.value || "", devices: picked });
        state.picked.clear();
        await storageDone(t("storage.added", { n: picked.length, name: g ? g.name : $("#sgName")?.value || "" }));
      } catch (err) { snack(err.message, ERR_MS); }
    },
    async "sg-new"() {
      const ok = await confirmDialog({ title: t("storage.new_group"), ok: t("common.save"), filled: true,
        html: `<p>${th("storage.new_text")}</p><label>${th("storage.new_name")}<input class="field" id="sgName" maxlength="40" autocomplete="off" placeholder="${esc(t("storage.name_placeholder"))}"></label>` });
      if (!ok) return;
      try { await saveGroup({ name: $("#sgName")?.value || "", devices: [] }); await storageDone(t("storage.created")); } catch (err) { snack(err.message, ERR_MS); }
    },
    async "sg-edit"(b) {
      const g = groupById(b.dataset.id);
      if (!g) return;
      const members = g.devices.map((ieee) => state.byIeee.get(ieee)).filter(Boolean);
      const ok = await confirmDialog({ title: t("storage.edit", { name: g.name }), ok: t("common.save"), filled: true,
        html: `<label>${th("storage.new_name")}<input class="field" id="sgName" maxlength="40" autocomplete="off" value="${esc(g.name)}"></label>
          <p>${members.length ? th("storage.members") : th("storage.no_members")}</p>
          ${members.length ? `<div class="lo-list">${members.map((d) => `<label class="pick"><input type="checkbox" name="sgm" value="${esc(d.ieee)}" checked><div class="text"><div class="t1">${esc(nameOf(d) || d.ieee)}</div><div class="t2">${esc([d.area, d.stored ? t("storage.tag") : null].filter(Boolean).join(" · "))}</div></div></label>`).join("")}</div>` : ""}` });
      if (!ok) return;
      const keep = [...document.querySelectorAll('#cText input[name="sgm"]:checked')].map((x) => x.value);
      try { await saveGroup({ id: g.id, name: $("#sgName")?.value || "", devices: keep }); await storageDone(t("storage.saved")); } catch (err) { snack(err.message, ERR_MS); }
    },
    async "sg-remove"(b) {
      const g = groupById(b.dataset.id);
      if (!g) return;
      const ok = await confirmDialog({ title: t("storage.remove", { name: g.name }), ok: t("common.remove"), danger: true, html: `<p>${th("storage.remove_text")}</p>` });
      if (!ok) return;
      try { await api("api/storage_group/remove", { id: g.id }); await storageDone(t("storage.removed")); } catch (err) { snack(err.message, ERR_MS); }
    },
    async "sg-store"(b) {
      const stored = b.dataset.v === "1", g = groupById(b.dataset.id);
      try { const res = await api("api/storage_group/store", { id: b.dataset.id, stored }); await storageDone(t(stored ? "storage.group_stored" : "storage.group_back", { n: res.changed, name: g?.name || "" })); } catch (err) { snack(err.message, ERR_MS); }
    },
    async "stored-back"(b) {
      try { await api("api/stored", { ieee: b.dataset.ieee, stored: false }); await storageDone(t("storage.back_one")); } catch (err) { snack(err.message, ERR_MS); }
    },
  });
  $("#bulkDlg").addEventListener("change", (e) => {
    const b = state.bulk, ieee = e.target.dataset?.bulk;
    if (!b || !ieee) return;
    b.picks.set(ieee, e.target.checked);
    renderBulk();
  });
  $("#replaceDlg").addEventListener("change", (e) => {
    const r = state.replace; if (!r) return;
    if (e.target.name === "repNew") { r.new = e.target.value; $("#replaceDlg [data-act=rep-next]")?.removeAttribute("disabled"); }
    else if (e.target.id === "repAll") { r.showAll = e.target.checked; renderReplace(); }
    else if (e.target.dataset.carry) {
      const k = e.target.dataset.carry;
      r.carry[k] = e.target.checked;
      // The old device either goes or stays under another name, not both.
      if (e.target.checked && (k === "remove" || k === "rename_old")) r.carry[k === "remove" ? "rename_old" : "remove"] = false;
      if (["name", "remove", "rename_old"].includes(k)) renderReplace();
    }
  });

  // ------------------------------------------------------------ events
  const menu = $("#menu"), menuBtn = $("#menuBtn");
  const closeMenu = () => { menu.hidden = true; menuBtn.setAttribute("aria-expanded", "false"); };
  const menuItems = () => [...menu.querySelectorAll('[role="menuitem"]')];
  menuBtn.addEventListener("click", (e) => { e.stopPropagation(); menu.hidden = !menu.hidden; menuBtn.setAttribute("aria-expanded", String(!menu.hidden)); if (!menu.hidden) menuItems()[0]?.focus(); });
  menu.addEventListener("keydown", (e) => {
    const items = menuItems(), i = items.indexOf(document.activeElement);
    if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); closeMenu(); menuBtn.focus(); return; }
    if (e.key === "Tab") { closeMenu(); return; }
    const next = { ArrowDown: i + 1, ArrowUp: i - 1, Home: 0, End: items.length - 1 }[e.key];
    if (next === undefined) return;
    e.preventDefault();
    items[(next + items.length) % items.length].focus();
  });
  // The device panel's More menu. Picking an item, clicking elsewhere, Tab or Escape closes it.
  const closeDevMenu = (refocus = false) => {
    const m = document.querySelector(".dev-more .menu:not([hidden])");
    if (!m) return;
    const b = m.previousElementSibling;
    m.hidden = true; b.setAttribute("aria-expanded", "false"); state.editing = false;
    if (refocus) b.focus();
  };
  const devMenuItems = (m) => [...m.querySelectorAll('[role="menuitem"]:not(:disabled)')];
  document.addEventListener("keydown", (e) => {
    const m = e.target.closest?.(".dev-more")?.querySelector(".menu:not([hidden])");
    if (!m) return;
    if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); closeDevMenu(true); return; }
    if (e.key === "Tab") { closeDevMenu(); return; }
    const items = devMenuItems(m), i = items.indexOf(document.activeElement);
    const next = { ArrowDown: i + 1, ArrowUp: i - 1, Home: 0, End: items.length - 1 }[e.key];
    if (next === undefined) return;
    e.preventDefault(); e.stopPropagation();
    items[(next + items.length) % items.length]?.focus();
  }, true);
  document.addEventListener("click", (e) => {
    if (!menu.hidden && !e.target.closest("#menu")) closeMenu();
    if (!e.target.closest(".dev-more")) closeDevMenu();
    else if (e.target.closest('.dev-more [role="menuitem"]')) closeDevMenu(true);
    const mz = e.target.closest("[data-mapzoom]"); if (mz) { MAP.sims[mz.dataset.net]?.zoom(Number(mz.dataset.mapzoom)); return; }
    const mr = e.target.closest("[data-mapreset]"); if (mr) { MAP.sims[mr.dataset.mapreset]?.reset(); return; }
    const mo = e.target.closest("[data-mapopts]"); if (mo) { const bt = mo.dataset.mapopts; MAP.opts[bt] = mo.getAttribute("aria-expanded") !== "true"; renderMap(true); return; }
    const mf = e.target.closest("[data-mapfilter]");
    if (mf) {
      const k = mf.dataset.mapfilter;
      if (!k) MAP.filter.clear(); else if (MAP.filter.has(k)) MAP.filter.delete(k); else MAP.filter.add(k);
      store.set("z2mt.mapFilter", [...MAP.filter].join(","));
      const card0 = mf.closest(".map-card");
      document.querySelectorAll(".map-card[data-net]").forEach((card) => { const lg = card.querySelector(".map-legend[role=group]"); const bt = card.dataset.net; if (lg) lg.outerHTML = mapLegend(bt, mapGraph(bt, true).devs); });
      Object.values(MAP.sims).forEach((s) => s.filter?.());
      (card0?.querySelector(`[data-mapfilter="${k}"]`) || card0?.querySelector("[data-mapfilter]"))?.focus();
      return;
    }
    if (e.target.closest("[data-maplinks]")) { MAP.allLinks = !MAP.allLinks; store.set("z2mt.mapAll", MAP.allLinks ? "1" : "0"); renderMap(true); return; }
    const mc = e.target.closest("[data-mapclose]"); if (mc) { MAP.sims[mc.dataset.mapclose]?.select(null); return; }
    const ms = e.target.closest("[data-mapsel]"); if (ms) { e.preventDefault(); MAP.sims[ms.dataset.net]?.select(ms.dataset.mapsel); document.getElementById(`map-${ms.dataset.net}`)?.scrollIntoView({ block: "center", behavior: glide() }); return; }
    const pf = e.target.closest("[data-pausefor]");
    if (pf) { pf.parentElement.querySelectorAll("[data-pausefor]").forEach((c) => c.setAttribute("aria-pressed", String(c === pf))); return; }
    if (e.target.closest(".pick-cell")) return;
    const act = e.target.closest("[data-act]");
    if (act && actions[act.dataset.act]) { e.preventDefault(); closeMenu(); actions[act.dataset.act](act); return; }
    // An action from a script that is loaded on demand (lazy.js): fetch it, then run it.
    if (act && ACT_PART[act.dataset.act]) { e.preventDefault(); closeMenu(); needPart(ACT_PART[act.dataset.act]).then((ok) => { if (ok) actions[act.dataset.act]?.(act); }); return; }
    if (e.target.closest("#menu a")) { closeMenu(); return; }
    const tab = e.target.closest("[data-tab]");
    if (tab) { flushNote(); const box = tab.closest("#more, #pane, #devicePage"); state.moreTab = tab.dataset.tab; store.set(TAB_KEY, state.moreTab); renderMore(true); if (document.activeElement === document.body || !document.activeElement || !box?.contains(document.activeElement)) box?.querySelector(`[data-tab="${CSS.escape(state.moreTab)}"]`)?.focus(); return; }
    const open = e.target.closest("[data-open]");
    // Phone in Select mode: a tap on a row ticks it. The mode is left with the Select button or the bar's close.
    if (open && state.selMode && selPhone() && open.closest(".dt")) { const box = open.closest("tr")?.querySelector("[data-pick]"); if (box) { box.checked = !box.checked; box.dispatchEvent(new Event("change", { bubbles: true })); return; } }
    if (open) { e.preventDefault(); openDevice(open.dataset.open); return; }
    const view = e.target.closest("[data-view]");
    if (view) { if ($("#more").open || (usePage() && state.open)) closeDevice(); if (view.dataset.net && multiNet()) state.net = view.dataset.net; go(view.dataset.view); return; }
    const sub = e.target.closest("[data-sub]");
    if (sub) { const [v, k] = sub.dataset.sub.split("/"); goSub(v, k); return; }
    const protoBtn = e.target.closest("[data-proto]");
    if (protoBtn) { setProto(protoBtn.dataset.proto); if (!state.open) syncHash(); render(); return; }
    const chip = e.target.closest("[data-chip]");
    if (chip) { setChip(chip.dataset.chip); state.view = "devices"; if (!state.open) syncHash(true); render(); return; }
    const th = e.target.closest("th[data-sort]");
    if (th) { const k = th.dataset.sort; if (state.sort === k) state.dir = -sortDir(); else { state.sort = k; state.dir = 0; } store.set("z2mt.sort", state.sort); store.set("z2mt.dir", String(state.dir)); renderDevices(); document.querySelector(`th[data-sort="${CSS.escape(k)}"] .sort-btn`)?.focus(); }
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && !menu.hidden) { closeMenu(); return; }
    // A row's "More actions" list or the filter list: Escape closes it and focus goes back to its button.
    const drop = e.key === "Escape" && !e.defaultPrevented && [...document.querySelectorAll("details.ib-more[open]")].pop();
    if (drop) { e.preventDefault(); const had = drop.contains(document.activeElement); drop.open = false; if (had) drop.querySelector("summary")?.focus({ preventScroll: true }); return; }
    // preventDefault: opening moves focus to the device's Back or Close button, and the same Enter would press it.
    if (e.key === "Enter" && e.target.matches("tr[data-open]")) { e.preventDefault(); openDevice(e.target.dataset.open); return; }
    if (e.key === "Enter" && e.target.matches("#stockType, #stockN")) { e.preventDefault(); actions["stock-add"](); return; }
    if (e.key === "Enter" && e.target.matches("#spareModel, #spareN")) { e.preventDefault(); actions["spare-add"](); return; }
    if (e.target.matches?.("#heatBox button.hm-c") && moveHeat(e, e.target)) return;
    const tl = e.target.matches?.('[role="tab"]') && e.target.closest('[role="tablist"]');
    if (tl && ["ArrowLeft", "ArrowRight", "Home", "End"].includes(e.key)) {
      const tabs = [...tl.querySelectorAll('[role="tab"]')], i = tabs.indexOf(e.target);
      const n = { ArrowRight: i + 1, ArrowLeft: i - 1, Home: 0, End: tabs.length - 1 }[e.key];
      const to = tabs[(n + tabs.length) % tabs.length];
      e.preventDefault();
      to.click();
      (to.isConnected ? to : (to.id && document.getElementById(to.id)) || document.querySelector(`#more [data-tab="${CSS.escape(to.dataset.tab || "")}"], #pane [data-tab="${CSS.escape(to.dataset.tab || "")}"], #devicePage [data-tab="${CSS.escape(to.dataset.tab || "")}"]`))?.focus();
      return;
    }
    const typing = ["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement?.tagName);
    if (!typing && usePane() && state.view === "devices" && (e.key === "ArrowDown" || e.key === "ArrowUp")) { e.preventDefault(); moveSelection(e.key === "ArrowDown" ? 1 : -1); return; }
    if (e.key === "Escape" && (usePane() || usePage()) && state.open && !typing && !$("#confirmDlg").open && !document.querySelector("dialog[open]")) { closeDevice(true); return; }
  });
  $("#view").addEventListener("change", async (e) => {
    const sc = e.target.closest("[data-mapscan], [data-mapcmp]");
    if (sc) {
      const bt = sc.dataset.mapscan || sc.dataset.mapcmp;
      await loadScanHistory(bt);
      if (sc.dataset.mapscan !== undefined) { MAP.scanSel[bt] = sc.value || null; MAP.cmpSel[bt] = null; } else MAP.cmpSel[bt] = sc.value || null;
      delete (MAP.pos || {})[bt];
      renderMap(true);
      return;
    }
    if (e.target.dataset.popick) { poToggle(PO.picked, e.target.dataset.popick); return; }
    if (e.target.dataset.stpick) { poToggle(ST.picked, e.target.dataset.stpick); return; }
    if (state.view !== "settings") return;
    const el = e.target;
    if (el.dataset.demo !== undefined) { el.disabled = true; setDemo(el.checked); }
    else if (el.dataset.set) saveSettings({ [el.dataset.set]: el.checked });
    else if (el.dataset.wifidom !== undefined) {
      // Integrations ticked earlier but not listed now (not loaded at the moment) stay ticked.
      const listed = new Set((state.data?.wifi?.choices || []).map((c) => c.domain));
      const kept = (state.settings.settings.wifi_integrations || []).filter((x) => !listed.has(x));
      const now = [...document.querySelectorAll("[data-wifidom]")].filter((x) => x.checked).map((x) => x.dataset.wifidom);
      saveSettings({ wifi_integrations: [...new Set([...kept, ...now])] });
    }
    else if (el.dataset.num) {
      const v = Number(el.value);
      if (!Number.isFinite(v) || v < Number(el.min) || v > Number(el.max)) { rangeError(el, state.settings.settings[el.dataset.num]); return; }
      saveSettings({ [el.dataset.num]: Math.round(v) });
    } else if (el.id === "scanHour") saveSettings({ networkmap_hour: Number(el.value) });
    else if (el.id === "themeSel") { theme = el.value; store.set("z2mt.theme", theme); applyTheme(); }
    else if (el.id === "langSel") { store.set("z2mt.lang", el.value); location.reload(); }
    else if (el.id === "sumDay") saveSettings({ summary_day: Number(el.value) });
    else if (el.id === "sumHour") saveSettings({ summary_hour: Number(el.value) });
    else if (el.id === "quietStart" || el.id === "quietEnd") { if (/^\d\d:\d\d$/.test(el.value)) saveSettings({ [el.id === "quietStart" ? "quiet_start" : "quiet_end"]: el.value }); }
    else if (el.id === "restoreFile" && el.files?.[0]) {
      const file = el.files[0];
      el.value = "";
      confirmDialog({ title: t("restore.title"), ok: t("common.restore"), danger: true, html: `<p>${th("restore.text", { file: `<b>${esc(file.name)}</b>` })}</p><p>${th("restore.save_first")}</p><a class="btn outlined" href="api/backup" download>${ic("download", "s18")}${th("restore.download_current")}</a>` }).then(async (ok) => {
        if (!ok) return;
        try { const body = JSON.parse(await file.text()); const r = await api("api/restore", body); snack(t("restore.done", { devices: r.devices, events: r.events }), 4000); load(); }
        catch (err) { snack(err instanceof SyntaxError ? t("restore.bad_json") : err.message, 5000); }
      });
    }
    else if (el.id === "settingsFile" && el.files?.[0]) { const file = el.files[0]; el.value = ""; importSettingsFile(file); }
    else if (el.id === "modeSel") setMode(el.value);
    else if (el.id === "layoutSel") { if (state.open) closeDevice(); state.layout = el.value; store.set("z2mt.layout", el.value); snack(t(`settings.layout_${el.value}`)); }
    else if (el.dataset.checksel) {
      const s = state.settings.settings;
      const disabled = new Set(s.disabled_checks || []), notify = new Set(s.notify_checks || []);
      const key = el.dataset.checksel, val = el.value;
      if (val === "off") { notify.delete(key); if (el.dataset.event !== "1") disabled.add(key); }
      else if (val === "show") { disabled.delete(key); notify.delete(key); }
      else { disabled.delete(key); notify.add(key); }
      saveSettings({ disabled_checks: [...disabled], notify_checks: [...notify] });
    }
  });
  // Back, Forward and a hand-edited address all arrive here. An empty hash is the Health tab.
  window.addEventListener("popstate", () => {
    const h = hashValue();
    histNav = true;
    try {
      if (IEEE_RE.test(h)) { if (h !== state.open && state.byIeee.has(h)) openDevice(h); return; }
      const to = h || "health";
      if (!parseView(to)) return;
      if (state.open) closeDevice();
      const was = filterQuery();
      if (parseView(to).view === "devices") readFilters(true);
      if (to !== viewHash()) go(to); else if (was !== filterQuery()) render();
      else if (state.view === "settings" && state.setSec !== (history.state?.setSec ?? null)) { if (history.state?.setSec === undefined || history.state?.setSec === null) closeSetSec(); else { state.setSec = history.state.setSec; applySetSec(); window.scrollTo(0, 0); } }
    } finally { histNav = false; }
  });

  // Deep links from the dashboard cards: /app/<slug>/<ieee>. HA's app panel passes the route
  // tail to the iframe once it subscribes to properties.
  if (window.parent !== window) {
    let routed = null;
    // HA pads its frame around the iPhone notch and home bar unless the app says it handles that itself.
    // We do, so HA sends the inset sizes and the tab bar can run to the bottom edge. Until they arrive
    // (or on an older HA that never sends them) the frame is still padded, so add nothing on top.
    const root = document.documentElement.style;
    const setInsets = (i = {}, narrow = false) => {
      root.setProperty("--sab", i.bottom || "0px");
      root.setProperty("--sal", i.left || "0px");
      root.setProperty("--sar", i.right || "0px");
      // On a narrow screen HA shows its own header above the frame, which already covers the top inset.
      root.setProperty("--sat", narrow ? "0px" : i.top || "0px");
    };
    setInsets();
    window.addEventListener("message", (e) => {
      if (e.source !== window.parent || e.data?.type !== "home-assistant/properties") return;
      if (e.data.safeAreaInsets) setInsets(e.data.safeAreaInsets, e.data.narrow);
      const ieee = decodeURIComponent(String(e.data.route?.path || "").replace(/^\//, "").split("/")[0]);
      // /app/<slug>/wall opens the wall view, once: leaving it must not bring it back at the next message.
      if (ieee === "wall") { if (routed !== "wall") { routed = "wall"; if (state.view !== "wall") go("wall"); } return; }
      if (!IEEE_RE.test(ieee)) { routed = null; return; }
      if (ieee === routed) return;
      routed = ieee;
      let tries = 0;
      const open = () => { if (state.byIeee?.has(ieee)) openDevice(ieee); else if (++tries < 20) setTimeout(open, 500); };
      open();
    });
    window.parent.postMessage({ type: "home-assistant/subscribe-properties", handleSafeArea: true }, "*");
  }

  (async () => {
    await loadI18n();
    translateStatic();
    applyTheme();
    Object.keys(SUBS).forEach((v) => { const k = store.get(`z2mt.sub.${v}`); if (SUBS[v].includes(k)) state.sub[v] = k; });
    const hv = parseView(hashValue());
    if (hv) { state.view = hv.view; if (hv.sub) state.sub[hv.view] = hv.sub; }
    if (hv?.view === "devices") readFilters();
    // The wall view hides the toolbar before the first answer arrives.
    wallMode();
    // The copy kept in this browser shows while the first answer is on its way (offline.js).
    offlineShow();
    await load();
    sinceCheck();
    const h = hashValue();
    if (IEEE_RE.test(h) && state.byIeee.has(h)) openDevice(h);
    // A new install: the setup guide opens once, unless a device was asked for by link.
    else if (state.data?.setup_guide && state.view !== "wall" && !document.querySelector("dialog[open]")) need("setup").then(() => openSetup(), () => {});
    preloadParts();
  })();
  // A hidden tab (a phone in a pocket, a wall tablet with the screen off) asks for nothing; coming back catches up.
  setInterval(() => { if (!document.hidden) poll(); }, 5000);
  document.addEventListener("visibilitychange", () => { if (document.hidden) return; if (Date.now() - (state.loadedAt || 0) > 60000) load(true); else poll(); });
  // The Messages tab is live: fetch the open device's messages every 2 s while it shows.
  setInterval(() => { if (state.open && state.moreTab === "messages" && !MSG.paused && document.visibilityState === "visible" && document.getElementById("msgList")) loadMessages(state.open); }, 2000);
  // The Reports tab refreshes about once a minute while it shows.
  setInterval(() => { if (state.open && !document.hidden && document.getElementById("heatBox")) refreshHeat(); }, 10000);
  setInterval(() => { if (!document.hidden) refresh(); }, 60000);
