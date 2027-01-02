// Shepherd sidebar script, part 11 of 12 (actions): actions, updates, pairing, compare, replacement, QR code, labels.
// Plain scripts with no build step: they share one global scope and index.html loads them in order.
"use strict";
  // ------------------------------------------------------------ actions
  const flash = (sel) => { const s = $(sel); if (!s) return; s.classList.add("show"); setTimeout(() => s.classList.remove("show"), 1600); };
  // ------------------------------------------------------------ ignoring a problem
  // The Ignore dialog: asks for how long, then hides it with send(days), 0 for good. undo brings it back.
  const ignoreFor = async (name, send, undo) => {
    const ok = await confirmDialog({ title: t("mute.title"), ok: t("common.ignore"),
      html: `<p>${th("mute.text", { name: esc(name) })}</p><label>${th("mute.for")}<select class="field" id="cDays">${[1, 7, 30].map((n) => `<option value="${n}" ${n === 7 ? "selected" : ""}>${th("unit.days", { n })}</option>`).join("")}<option value="0">${th("mute.forever")}</option></select></label>` });
    if (!ok) return;
    const days = Number($("#cDays").value);
    try { await send(days); snack(days ? t("mute.done_days", { n: days }) : t("mute.done_forever"), 0, undo); load(); } catch (err) { snack(err.message, ERR_MS); }
  };
  // Stop ignoring one entry of Settings > Ignored alerts: by its key when it has one, else device and check.
  const stopIgnoring = (m) => (m.key ? api("api/advice/dismiss", { key: m.key, restore: true }) : api("api/mute", { ieee: m.ieee, kind: m.kind, muted: false }));
  // ------------------------------------------------------------ ticked devices: bulk actions
  // The facts selPlan (select.js) needs about each ticked device. muted = api/settings' ignored list.
  const selItems = (muted = []) => pickedList().map((ieee) => {
    const d = state.byIeee.get(ieee);
    return { ieee, status: d.status, type: d.type, profile: d.reporting_profile?.profile || "default", every: d.report_every || null, critical: !!d.critical,
      open: warnings(d).filter((i) => i.kind && !i.muted).map((i) => i.kind), muted: muted.filter((m) => m.ieee === ieee).map((m) => [m.kind, m.until]),
      suggests: d.status === "removed" ? [] : mtSuggestions(d).map((s) => s[0]), tasks: (d.maintenance || []).map((x) => x.title) };
  });
  const selWhyText = (skipped) => skipped.map(([why, n]) => t(`select.why.${why}`, { n })).join(", ");
  // Run one bulk action: each(item) changes one device and back(item, result) puts it back as it was.
  // One request at a time, so the broker and Home Assistant aren't flooded. Devices the action doesn't
  // apply to are counted and named in the result; changed devices are unticked, the rest stay ticked.
  const selRun = async ({ todo, skipped }, each, back, doneText) => {
    const skippedN = skipped.reduce((n, x) => n + x[1], 0);
    if (!todo.length) { snack(t("select.none_apply", { why: selWhyText(skipped) }), ERR_MS); return; }
    const step = (i, total) => { if (total > 5) snack(t("select.progress", { n: i + 1, total }), 60000); };
    const done = [];
    let failed = 0, error = "";
    for (const [i, item] of todo.entries()) {
      step(i, todo.length);
      try { done.push([item, await each(item)]); state.picked.delete(item.ieee); } catch (err) { failed++; error = err.message; }
    }
    const undo = done.length ? async () => {
      for (const [i, [item, result]] of done.entries()) { step(i, done.length); await back(item, result); }
      snack(t("select.undone", { n: done.length })); load();
    } : null;
    const msg = [done.length ? doneText(done) : "", skippedN ? t("select.skipped", { n: skippedN, why: selWhyText(skipped) }) : "", failed ? t("select.failed", { n: failed, error }) : ""].filter(Boolean).join(" ");
    snack(msg, failed || skippedN ? UNDO_MS : 0, undo); load();
  };
  const selCritical = (critical) => selRun(selPlan(critical ? "critical" : "uncritical", selItems()),
    (x) => api("api/critical", { ieee: x.ieee, critical }), (x) => api("api/critical", { ieee: x.ieee, critical: !critical }),
    (done) => t(critical ? "select.critical_done" : "select.uncritical_done", { n: done.length }));
  SEL_ACTIONS.push(["unmute-picked", "select.unmute", "bell", (n) => n > 0], ["critical-picked", "select.critical", "alert", (n) => n > 0], ["uncritical-picked", "select.uncritical", "alert", (n) => n > 0],
    ["profile-picked", "select.profile", "tune", (n) => n > 0], ["task-picked", "select.task", "calendar-clock", (n) => n > 0]);
  const actions = {
    close: () => closeDevice(true),
    "view-apply": (b) => applyView(b.dataset.name),
    "view-save": () => saveView(),
    "view-edit": (b) => editView(b.dataset.name),
    "view-delete": (b) => deleteView(b.dataset.name),
    "toggle-coord": (b) => { const o = state.openCoords; if (!o.delete(b.dataset.bt)) o.add(b.dataset.bt); render(); },
    async "coord-temp-pick"(b) { try { const r = await api("api/coordinator/temp_sensors", {}); state.tempPick = { bt: b.dataset.bt, sensors: r.sensors || [] }; render(); } catch (err) { snack(err.message, ERR_MS); } },
    "coord-temp-cancel": () => { state.tempPick = null; render(); },
    async "coord-temp-save"(b) {
      try { await api("api/coordinator/temp_sensor", { net: b.dataset.bt, entity_id: b.closest(".coord-temp-pick").querySelector("select").value }); state.tempPick = null; snack(t("common.saved"), 1600); setTimeout(load, 1500); }
      catch (err) { snack(err.message, ERR_MS); }
    },
    // Open or close a cause group on Health; the choice is remembered, and focus stays on the header.
    "health-group": (b) => { const key = b.dataset.group; hgToggle(key, b.getAttribute("aria-expanded") === "true"); renderHealth(); document.querySelector(`.ib-fold[data-group="${CSS.escape(key)}"]`)?.focus(); },
    // Upkeep > Maintenance > After a power cut (upkeep.js).
    "po-fold": (b) => poToggle(PO.open, b.dataset.group),
    "po-all": (b) => poAll(b.dataset.group),
    "po-set": (b) => poSet(b.dataset.to),
    "po-read": () => poRead(),
    "po-clear": () => { PO.picked.clear(); render(); },
    // Upkeep > Maintenance > Safety tests (upkeep.js).
    "st-all": () => stAll(),
    "st-start": () => stStart(),
    "st-remind": () => stRemind(),
    "st-stop": () => stStop(),
    "st-clear": () => { ST.picked.clear(); render(); },
    "toggle-group": (b) => { const g = state.openGroups; if (!g.delete(b.dataset.ieee)) g.add(b.dataset.ieee); render(); },
    "toggle-score": (b) => { const o = state.openScores, bt = b.dataset.bt; if (!o.delete(bt)) { o.add(bt); delete CHG[bt]; } render(); },
    "changes-copy": (b) => fbCopy(changesText(b.dataset.bt), "changes.copied"),
    "changes-activity"(b) {
      const r = CHG[b.dataset.bt]?.res;
      if (!r) return;
      state.logWindow = { net: r.net, since: Date.parse(r.since), until: Date.parse(r.until) };
      state.logMode = "all"; state.logLimit = LOG_PAGE; go("activity");
    },
    // "Since you last looked": Show opens Activity for that span, on every network.
    "since-show"() {
      const r = SINCE.res;
      if (!r) return;
      state.logWindow = { net: null, since: Date.parse(r.since), until: Date.parse(r.until) };
      state.logMode = "all"; state.logLimit = LOG_PAGE; go("activity");
    },
    "since-dismiss"() { sinceDrop(); render(); },
    "log-window-clear"() { state.logWindow = null; state.logLimit = LOG_PAGE; renderActivity(); },
    "pick-net": (b) => { state.net = b.dataset.net; store.set("z2mt.net", state.net); render(); },
    "wifi-int": (b) => { state.wifiInt = b.dataset.int; render(); },
    "grp-open": (b) => { const o = state.openGrps; if (!o.delete(b.dataset.key)) o.add(b.dataset.key); render(); },
    "group-history": (b) => { const o = state.openGroupHist; if (!o.delete(b.dataset.key)) o.add(b.dataset.key); render(); },
    "dev-all"() { state.devAll = true; renderDevices(); },
    "models-all"() { state.modelsAll = true; render(); },
    "models-view": (b) => { state.modelsView = b.dataset.v; render(); document.querySelector(`[data-act="models-view"][data-v="${CSS.escape(b.dataset.v)}"]`)?.focus(); },
    "ages-all"() { state.agesAll = true; render(); },
    "models-sort": (b) => { state.modelsSort = b.dataset.v; render(); document.querySelector(`[data-act="models-sort"][data-v="${CSS.escape(b.dataset.v)}"]`)?.focus(); },
    "cm-share"() { state.share = { ieee: state.open, verdict: "", tags: [], comment: "", stats: true, result: null }; renderMore(true); cmRefresh(); document.querySelector('[data-act="cm-verdict"]')?.focus(); },
    "cm-cancel"() { state.share = null; renderMore(true); },
    "cm-copy"() { const r = state.share?.result; if (r && !r.problems.length) fbCopy(cmIssueBody(r), "community.copied"); },
    "cm-verdict": (b) => { if (!state.share) return; state.share.verdict = b.dataset.v; renderMore(true); cmRefresh(); document.querySelector(`[data-act="cm-verdict"][data-v="${CSS.escape(b.dataset.v)}"]`)?.focus(); },
    "cm-tag": (b) => {
      const sh = state.share; if (!sh) return;
      const k = b.dataset.v;
      sh.tags = sh.tags.includes(k) ? sh.tags.filter((x) => x !== k) : [...sh.tags, k];
      renderMore(true); cmRefresh(); document.querySelector(`[data-act="cm-tag"][data-v="${CSS.escape(k)}"]`)?.focus();
    },
    "cm-open": (b) => { state.moreTab = "community"; openDevice(b.dataset.ieee, "community"); },
    // Show the rest of a Health group, and put focus on the first row that was hidden.
    "ib-all"(b) {
      const quiet = !!b.closest(".inbox.quiet"), box = () => document.querySelector(quiet ? ".inbox.quiet" : ".inbox:not(.quiet)");
      const at = [...box().querySelectorAll(".inbox-row")].filter((r) => r.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING).length;
      state.ibAll.add(b.dataset.group); renderHealth();
      box()?.querySelectorAll(".inbox-row")[at]?.querySelector("button, summary, a")?.focus({ preventScroll: true });
    },
    "rv-period"(b) { const rv = rvState(); if (!RV_PERIODS.includes(b.dataset.period)) return; rv.period = b.dataset.period; rv.year = b.dataset.year || null; rv.error = null; store.set("z2mt.rvPeriod", rv.period); render(); },
    "rv-anon"() { const rv = rvState(); rv.anon = !rv.anon; render(); },
    "rv-copy"() { const rv = rvState(), r = rv.got[rvKey(rv)]?.r; if (r?.enough) fbCopy(rvText(r, rv.anon), "review.copied"); },
    "rv-image": () => rvImage(),
    "rv-pdf": () => rvPdf(),
    async "cm-all"() { try { state.cmAll = await api("api/community"); render(); document.getElementById("cmSearch")?.focus(); } catch (err) { snack(err.message, ERR_MS); } },
    "model-filter": (b) => { state.query = b.dataset.q || ""; setChip("all"); go("devices"); },
    "log-more"() { state.logLimit = (state.logLimit || LOG_PAGE) + LOG_PAGE; renderActivity(); },
    "log-mode"(b) { state.logMode = ["incidents", "problems"].includes(b.dataset.mode) ? b.dataset.mode : "all"; state.logLimit = LOG_PAGE; store.set("z2mt.logMode", state.logMode); renderActivity(); },
    "open-incident"(b) { state.logMode = "incidents"; store.set("z2mt.logMode", "incidents"); state.openIncidents.add(b.dataset.inc); go("activity"); },
    "toggle-incident"(b) { const o = state.openIncidents; if (!o.delete(b.dataset.inc)) o.add(b.dataset.inc); renderActivity(); },
    "msg-kind"(b) { const k = b.dataset.kind; if (!MSG.show.delete(k)) MSG.show.add(k); store.set("z2mt.msgKinds", JSON.stringify([...MSG.show])); renderMore(); document.querySelector(`[data-act="msg-kind"][data-kind="${CSS.escape(k)}"]`)?.focus(); },
    "msg-pause"() { MSG.paused = !MSG.paused; if (!MSG.paused && state.open) loadMessages(state.open); renderMore(); document.querySelector('[data-act="msg-pause"]')?.focus(); },
    async "msg-copy"() {
      const text = msgShown().map(([m]) => [msgTime(m.at), m.kind === "command" ? `/${m.topic || "set"}` : m.kind === "availability" ? "availability" : "", m.payload, msgOutcome(m)].filter(Boolean).join(" ")).join("\n");
      if (!text) { snack(t("msgs.none")); return; }
      try { await navigator.clipboard.writeText(text); snack(t("msgs.copied", { n: msgShown().length })); } catch (e) { snack(t("msgs.copy_failed")); }
    },
    async "last-seen-on"(b) {
      const net = b.dataset.net;
      const ok = await confirmDialog({ title: t("advice.last_seen_title"), ok: t("advice.turn_on"), filled: true,
        html: `<p>${th("advice.last_seen_text", { network: esc(netLabel(net)), setting: '<span translate="no" class="mono">advanced.last_seen: ISO_8601</span>' })}</p><p>${th("advice.last_seen_effect")}</p>` });
      if (!ok) return;
      b.disabled = true; b.classList.add("busy");
      try { const r = await api("api/z2m/last_seen", { instance: net }); snack(t(r.restart_required ? "advice.done_restart" : "advice.done"), 5000); setTimeout(load, 2500); if (r.restart_required) askRestart(net); }
      catch (err) { snack(t("advice.failed", { error: err.message }), 6000); b.disabled = false; b.classList.remove("busy"); }
    },
    async "disagree-calibrate"(b) {
      const i = (state.data?.issues || []).find((x) => x.key === b.dataset.key), p = i?.params;
      if (!p?.calibrate) return;
      const value = signedNum(p.total), unit = p.unit === "%" ? " %" : ` ${p.unit}`;
      const ok = await confirmDialog({ title: t("disagree.confirm_title"), ok: t("disagree.set", { value }), filled: true,
        html: `<p>${th("disagree.confirm_text", { name: esc(p.calibrate_name), value: esc(value + unit), option: `<span translate="no" class="mono">${esc(p.option)}</span>` })}</p><p>${th("disagree.confirm_added", { offset: esc(signedNum(p.offset) + unit) })}</p>` });
      if (!ok) return;
      b.disabled = true; b.classList.add("busy");
      try { const r = await api("api/disagree/calibrate", { key: b.dataset.key }); snack(t("disagree.done", { name: r.name }), 5000); load(); }
      catch (err) { snack(t("disagree.failed", { error: err.message }), 6000); b.disabled = false; b.classList.remove("busy"); }
    },
    // Who is dealing with it: give a Health problem to a person, with an optional reminder day.
    // Names are free text: Shepherd can't tell who is looking at the sidebar, so it doesn't guess.
    async assign(b) {
      const key = b.dataset.key, view = state.data?.assignments || {}, cur = view.by_key?.[key], people = view.people || [];
      const i = (state.data?.issues || []).find((x) => x.key === key);
      if (!i) return;
      const gone = [];
      const chips = people.map((p) => `<span class="who-chip"><button type="button" class="chip" data-who="${esc(p)}">${esc(p)}</button><button type="button" class="icon-btn" data-forget="${esc(p)}" aria-label="${esc(t("assign.forget", { who: p }))}" title="${esc(t("assign.forget", { who: p }))}">${ic("close", "s18")}</button></span>`).join("");
      const asked = confirmDialog({ title: t(cur ? "assign.change_title" : "assign.title"), ok: t("common.save"), filled: true,
        html: `<p>${th("assign.text", { name: esc(issueName(i)), what: esc(issueTitle(i)) })}</p>
          <label>${th("assign.who")}<input class="field" id="cWho" value="${esc(cur?.who || "")}" maxlength="30" autocomplete="off"></label>
          ${chips ? `<div class="who-list" role="group" aria-label="${esc(t("assign.names"))}">${chips}</div>` : ""}
          <label>${th("assign.remind")}<select class="field" id="cRemind">${cur?.remind ? `<option value="keep" selected>${th("assign.remind_keep", { day: esc(fmtDate(`${cur.remind}T12:00`, false)) })}</option>` : ""}<option value="">${th("assign.remind_none")}</option><option value="1">${th("assign.remind_1")}</option><option value="3">${th("assign.remind_3")}</option><option value="7">${th("assign.remind_7")}</option></select></label>
          <p class="muted">${th("assign.note")}</p>` });
      const input = $("#cWho");
      if (input) { input.focus(); input.select(); input.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); $("#cOk").click(); } }); }
      $("#cText .who-list")?.addEventListener("click", (e) => {
        const pick = e.target.closest("[data-who]"), drop = e.target.closest("[data-forget]");
        if (pick) { input.value = pick.dataset.who; input.focus(); }
        if (drop) { gone.push(drop.dataset.forget); drop.closest(".who-chip").remove(); input.focus(); }
      });
      if (!(await asked)) return;
      const who = ($("#cWho")?.value || "").trim().replace(/\s+/g, " "), r = $("#cRemind")?.value || "";
      if (!who) { snack(t("assign.need_name"), ERR_MS); return; }
      try {
        for (const name of gone) if (name.toLowerCase() !== who.toLowerCase()) await api("api/assign", { forget: name });
        await api("api/assign", { key, who, remind: r === "keep" ? "keep" : r ? Number(r) : null });
        snack(t("assign.saved", { who })); load();
      } catch (err) { snack(err.message, ERR_MS); load(); }
    },
    async "assign-done"(b) { try { await api("api/assign", { key: b.dataset.key, who: null, remind: null }); snack(t("assign.cleared")); load(); } catch (err) { snack(err.message, ERR_MS); } },
    async "advice-snooze"(b) { try { await api("api/advice/dismiss", { key: b.dataset.key, days: 7 }); snack(t("health.snoozed")); load(); } catch (err) { snack(err.message, ERR_MS); } },
    async "zupd-hide"(b) {
      const { version } = b.dataset;
      const undo = async () => { await api("api/z2m/update/hide", { version, restore: true }); load(); };
      try { await api("api/z2m/update/hide", { version }); snack(t("zupd.hidden"), 0, undo); load(); } catch (err) { snack(err.message, ERR_MS); }
    },
    async "zupd-show"(b) {
      try { await api("api/z2m/update/hide", { version: b.dataset.version, restore: true }); snack(t("zupd.shown")); await renderSettings(); load(); } catch (err) { snack(err.message, ERR_MS); }
    },
    async "advice-dismiss"(b) { const { key } = b.dataset; try { await api("api/advice/dismiss", { key }); snack(t("advice.dismissed"), 0, restoreAdvice(key)); load(); } catch (err) { snack(err.message, ERR_MS); } },
    async copy(b) { try { await navigator.clipboard.writeText(b.dataset.ieee); snack(t("snack.ieee_copied")); } catch (e) { snack(b.dataset.ieee); } },
    async reconfigure(b) {
      const ieee = b.dataset.ieee, d = state.byIeee.get(ieee);
      const battery = d?.power_source === "Battery" || typeof d?.battery === "number";
      const zha = d?.instance === "zha", guard = zhaGuard(d);
      const ok = await confirmDialog({ title: t("reconfigure.title", { name: nameOf(d) || ieee }), ok: t("common.reconfigure"), danger: !!guard,
        html: `<p>${th(zha ? "reconfigure.zha_text1" : "reconfigure.text1")}</p><p>${th(zha ? "reconfigure.zha_text2" : "reconfigure.text2")}</p>${guard}${statusOf(d) === "offline" ? `<div class="alert" style="--a:var(--error)">${ic("wifi-off")}<div class="body">${th("reconfigure.offline", { when: esc(relTime(d.last_seen, true)) })}</div></div>` : ""}${battery ? `<div class="alert" style="--a:var(--warning)">${ic("alert")}<div class="body">${th("reconfigure.battery")}</div></div>` : ""}` });
      if (!ok) return;
      b.disabled = true; b.classList.add("busy");
      snack(t("reconfigure.running", { name: nameOf(d) || ieee }), 8000);
      try {
        const r = await api("api/reconfigure", { ieee, confirmed: guard ? true : undefined });
        // ZHA says which parts the device confirmed: don't call it done when some weren't.
        if (r.failed) snack(t("reconfigure.zha_partly", { failed: r.failed, total: r.failed + r.confirmed }), 8000); else snack(t("reconfigure.done"));
      } catch (err) { snack(t("reconfigure.failed", { error: err.message }), 5000); }
      b.disabled = false; b.classList.remove("busy"); load();
    },
    async "reporting-fix"(b) {
      const { ieee, ep, cluster, attribute } = b.dataset, d = state.byIeee.get(ieee);
      const r = (d?.reporting_audit?.items || []).find((x) => x.ep === ep && x.cluster === cluster && x.attribute === attribute);
      if (!r?.recommended) { snack(t("reporting.gone")); return; }
      const rec = r.recommended;
      const battery = d?.power_source === "Battery" || typeof d?.battery === "number";
      const ok = await confirmDialog({ title: t("reporting.fix_title", { name: rptName(r) }), ok: t("reporting.use_recommended"), filled: true,
        html: `<p>${th("reporting.fix_text", { name: esc(nameOf(d) || ieee) })}</p><div class="facts">${th("reporting.now", { values: esc(rptWords(r)) })}<br>${th("reporting.new", { values: esc(rptWords(r, rec)) })}</div>${statusOf(d) === "offline" ? `<div class="alert" style="--a:var(--error)">${ic("wifi-off")}<div class="body">${th("reconfigure.offline", { when: esc(relTime(d.last_seen, true)) })}</div></div>` : ""}${battery ? `<div class="alert" style="--a:var(--warning)">${ic("alert")}<div class="body">${th("reconfigure.battery")}</div></div>` : ""}` });
      if (!ok) return;
      b.disabled = true; b.classList.add("busy");
      snack(t("reporting.sending", { name: rptName(r) }), 30000);
      try { await api("api/reporting", { ieee, ep, cluster, attribute, min: rec.min, max: rec.max, change: rec.change }); snack(t("reporting.done")); } catch (err) { snack(t("reporting.failed", { error: err.message }), 6000); }
      b.disabled = false; b.classList.remove("busy"); load();
    },
    async "restore-bindings"(b) {
      const ieee = b.dataset.ieee, key = b.dataset.key || null, d = state.byIeee.get(ieee);
      const lost = (d?.lost_bindings || []).filter((x) => !key || x.key === key);
      if (!lost.length) { snack(t("bindings.restore_nothing")); return; }
      const battery = d?.power_source === "Battery" || typeof d?.battery === "number";
      const ok = await confirmDialog({ title: t("bindings.restore_title", { n: lost.length }), ok: t("common.restore"),
        html: `<p>${th("bindings.restore_text", { n: lost.length, name: esc(nameOf(d) || ieee) })}</p><div class="facts">${lost.map((x) => esc(x.label || `${x.cluster} → ${x.target}`)).join("<br>")}</div><p>${th("bindings.restore_time")}</p>${statusOf(d) === "offline" ? `<div class="alert" style="--a:var(--error)">${ic("wifi-off")}<div class="body">${th("reconfigure.offline", { when: esc(relTime(d.last_seen, true)) })}</div></div>` : ""}${battery ? `<div class="alert" style="--a:var(--warning)">${ic("alert")}<div class="body">${th("bindings.restore_battery")}</div></div>` : ""}` });
      if (!ok) return;
      b.disabled = true; b.classList.add("busy");
      snack(t("bindings.restoring", { n: lost.length, name: nameOf(d) || ieee }), 60000);
      try {
        const r = await api("api/bindings/restore", key ? { ieee, keys: [key] } : { ieee });
        snack(t("bindings.restored", { n: r.restored }), 4000);
      } catch (err) { snack(t("bindings.restore_failed", { error: err.message }), 6000); }
      b.disabled = false; b.classList.remove("busy"); load();
    },
    async "clear-removed-bindings"(b) {
      const ieee = b.dataset.ieee, key = b.dataset.key || null, d = state.byIeee.get(ieee);
      const list = (d?.removed_target_bindings || []).filter((x) => !key || x.key === key);
      if (!list.length) { snack(t("bindings.clear_nothing")); return; }
      const battery = d?.power_source === "Battery" || typeof d?.battery === "number";
      const ok = await confirmDialog({ title: t("bindings.clear_title", { n: list.length }), ok: t("bindings.clear"),
        html: `<p>${th("bindings.clear_text", { n: list.length, name: esc(nameOf(d) || ieee) })}</p><div class="facts">${list.map((x) => esc(x.label || `${x.cluster} → ${x.target}`)).join("<br>")}</div><p>${th("bindings.clear_repair")}</p>${battery ? `<div class="alert" style="--a:var(--warning)">${ic("alert")}<div class="body">${th("bindings.restore_battery")}</div></div>` : ""}` });
      if (!ok) return;
      b.disabled = true; b.classList.add("busy");
      snack(t("bindings.clearing", { n: list.length, name: nameOf(d) || ieee }), 60000);
      try {
        const r = await api("api/bindings/clear_removed", key ? { ieee, keys: [key] } : { ieee });
        snack(t("bindings.cleared", { n: r.cleared }), 4000);
      } catch (err) { snack(t("bindings.clear_failed", { error: err.message }), 6000); }
      b.disabled = false; b.classList.remove("busy"); load();
    },
    async "group-remove-member"(b) {
      const { ieee, instance, group, name, gname } = b.dataset;
      const ok = await confirmDialog({ title: t("gaudit.remove_title", { name, group: gname }), ok: t("gaudit.remove"), danger: true, filled: true,
        html: `<p>${th("gaudit.remove_text", { name: esc(name), group: esc(gname) })}</p>` });
      if (!ok) return;
      b.disabled = true; b.classList.add("busy");
      try { await api("api/group/remove_member", { ieee, instance, group }); snack(t("gaudit.removed", { name, group: gname }), 4000); }
      catch (err) { snack(t("gaudit.remove_failed", { error: err.message }), 8000); }
      b.disabled = false; b.classList.remove("busy"); load();
    },
    bind(b) { openBind(b.dataset.ieee, b.dataset.target); },
    "bind-chip"(b) { state.bindChip = b.dataset.k; render(); },
    async unbind(b) {
      const ieee = b.dataset.ieee, target = b.dataset.target, d = state.byIeee.get(ieee);
      const source = nameOf(d) || ieee, name = bindName(d, target);
      const ok = await confirmDialog({ title: t("bindings.unbind_title", { source }), ok: t("bindings.unbind"), danger: true, filled: true,
        html: `<p>${th("bindings.unbind_text", { source: esc(source), target: esc(name) })}</p>` });
      if (!ok) return;
      b.disabled = true; b.classList.add("busy");
      // Undo binds the same controls to the same target again. Only controls the Bind dialog can set are offered it.
      const ep = b.dataset.ep, clusters = (d?.bindings || []).filter((x) => x.ep === ep && x.target === target).map((x) => x.cluster);
      const [toIeee, toEp] = target.split("/"), group = target.startsWith("group:");
      const rebind = clusters.length && clusters.every((c) => BIND_CAPS.includes(c)) && (group || toEp) ? async () => {
        snack(t("bindings.binding", { source, target: name }), 60000);
        try { await api("api/bind", { ieee, target: group ? target : toIeee, from_endpoint: ep, to_endpoint: group ? null : toEp, clusters }); snack(t("bindings.rebound", { source, target: name }), 4000); }
        catch (err) { snack(t("bindings.bind_failed", { error: err.message }), 8000); }
        load();
      } : null;
      try { await api("api/unbind", { ieee, target, from_endpoint: ep }); snack(t("bindings.unbound", { source, target: name }), 4000, rebind); }
      catch (err) { snack(t("bindings.unbind_failed", { error: err.message }), 8000); }
      b.disabled = false; b.classList.remove("busy"); load();
    },
    "rhythm-own"(b) { state.rhythmOwn = b.dataset.ieee; renderMore(true); $("#repProf")?.focus(); },
    async "rhythm-forget"(b) {
      const ok = await confirmDialog({ title: t("rhythm.forget_title"), ok: t("rhythm.forget"), danger: true, filled: true, html: `<p>${th("rhythm.forget_text")}</p>` });
      if (!ok) return;
      try { await api("api/rhythm_forget", { ieee: b.dataset.ieee }); snack(t("rhythm.forget_done")); load(); } catch (err) { snack(err.message, 5000); }
    },
    // Ticked devices: snooze every warning they show now for 7 days. Undo brings them all back.
    async "snooze-picked"() {
      const pairs = pickedList().flatMap((ieee) => warnings(state.byIeee.get(ieee)).filter((i) => i.kind && !i.muted).map((i) => [ieee, i.kind]));
      if (!pairs.length) { snack(t("select.snooze_none")); return; }
      let done = [];
      try { for (const [ieee, kind] of pairs) { await api("api/mute", { ieee, kind, muted: true, days: 7 }); done.push([ieee, kind]); } }
      catch (err) { snack(err.message, ERR_MS); if (!done.length) return; }
      state.picked.clear();
      snack(t("select.snoozed", { n: done.length }), 0, unmuteAll(done)); load();
    },
    // Ignore every open problem on the ticked devices, for a chosen time. Undo brings them all back.
    async "mute-picked"() {
      const plan = selPlan("mute", selItems()), n = plan.todo.reduce((sum, x) => sum + x.open.length, 0);
      if (!n) { snack(t("select.ignore_none")); return; }
      const ok = await confirmDialog({ title: t("select.ignore_title", { n }), ok: t("common.ignore"),
        html: `<p>${th("select.ignore_text", { n: plan.todo.length })}</p><label>${th("mute.for")}<select class="field" id="cDays">${[1, 7, 30].map((d) => `<option value="${d}" ${d === 7 ? "selected" : ""}>${th("unit.days", { n: d })}</option>`).join("")}<option value="0">${th("mute.forever")}</option></select></label>` });
      if (!ok) return;
      const days = Number($("#cDays").value);
      await selRun(plan, async (x) => { for (const kind of x.open) await api("api/mute", { ieee: x.ieee, kind, muted: true, days: days || null }); },
        async (x) => { for (const kind of x.open) await api("api/mute", { ieee: x.ieee, kind, muted: false }); },
        (done) => t("select.ignored", { n: done.reduce((sum, [x]) => sum + x.open.length, 0) }));
    },
    // Stop ignoring everything that is ignored on the ticked devices. Undo ignores each again until the time it had.
    async "unmute-picked"() {
      let muted;
      try { muted = (await api("api/settings")).muted || []; } catch (err) { snack(err.message, ERR_MS); return; }
      await selRun(selPlan("unmute", selItems(muted)), async (x) => { for (const [kind] of x.muted) await api("api/mute", { ieee: x.ieee, kind, muted: false }); },
        async (x) => { for (const [kind, until] of x.muted) { const days = selDaysLeft(until, Date.now()); if (days !== 0) await api("api/mute", { ieee: x.ieee, kind, muted: true, days }); } },
        (done) => t("select.unmute_done", { n: done.length }));
    },
    "critical-picked"() { return selCritical(true); },
    "uncritical-picked"() { return selCritical(false); },
    // One reporting profile for the ticked devices. Undo gives each its own profile (and custom interval) back.
    async "profile-picked"() {
      const n = pickedList().length;
      const opts = [["default", t("select.profile_default")], ["auto", t("profile.auto")], ...PROFILES.map((p) => [p, profLabel(p)]), ["off", t("profile.off")]];
      const ok = await confirmDialog({ title: t("select.profile_title", { n }), ok: t("select.profile_ok"), filled: true,
        html: `<label>${th("profile.title")}<select class="field" id="cProf">${opts.map(([k, l]) => `<option value="${k}" ${k === "regular" ? "selected" : ""}>${esc(l)}</option>`).join("")}</select></label><p class="muted">${th("select.profile_text")}</p>` });
      if (!ok) return;
      const profile = $("#cProf").value;
      await selRun(selPlan("profile", selItems(), profile), (x) => api("api/report_profile", { ieee: x.ieee, profile }),
        (x) => api("api/report_profile", { ieee: x.ieee, profile: x.profile, ...(x.profile === "custom" && x.every ? { seconds: x.every } : {}) }),
        (done) => t("select.profile_done", { n: done.length }));
    },
    // Add one suggested recurring task to every ticked device it suits. Undo removes the tasks it added.
    async "task-picked"() {
      const items = selItems(), picks = new Map();
      for (const d of pickedList().map((ieee) => state.byIeee.get(ieee))) { if (d.status !== "removed") for (const s of mtSuggestions(d)) picks.set(s[0], s); }
      if (!picks.size) { snack(t("select.task_none"), ERR_MS); return; }
      const count = (key) => items.filter((x) => x.suggests.includes(key)).length;
      const ok = await confirmDialog({ title: t("select.task_title"), ok: t("maint.add"), filled: true,
        html: `<label>${th("maint.task")}<select class="field" id="cTask">${[...picks.values()].map(([k, every, unit]) => `<option value="${esc(k)}">${th(k)} · ${esc(t(`maint.every.${unit}`, { n: every }))} (${esc(t("select.task_fits", { n: count(k) }))})</option>`).join("")}</select></label><p class="muted">${th("select.task_text")}</p>` });
      if (!ok) return;
      const [key, every, unit] = picks.get($("#cTask").value), title = t(key);
      await selRun(selPlan("task", items, { key, title }), (x) => api("api/maintenance", { ieee: x.ieee, task: { title, every, unit, last_done: "", note: "" } }),
        (x, r) => api("api/maintenance/remove", { ieee: x.ieee, id: r.task.id }),
        (done) => t("select.task_done", { n: done.length, title }));
    },
    // Move the ticked devices to one Home Assistant area. A device Home Assistant doesn't list is skipped
    // and stays ticked. Undo puts each device back where it was.
    async "area-picked"() {
      await loadAreas();
      if (!state.areas) { snack(t("rename.no_areas"), ERR_MS); return; }
      const picked = pickedList();
      const ok = await confirmDialog({ title: t("select.area_title", { n: picked.length }), ok: t("select.area_ok"), filled: true,
        html: `<label>${th("devices.col.area")}<select class="field" id="cArea"><option value="">${th("devices.no_area")}</option>${state.areas.map((a) => `<option value="${esc(a.id)}">${esc(a.name)}</option>`).join("")}</select></label><p class="muted">${th("select.area_text")}</p>` });
      if (!ok) return;
      const area = $("#cArea").value, idOf = (ieee) => state.areas.find((a) => a.name === state.byIeee.get(ieee)?.area)?.id || "";
      const todo = picked.map((ieee) => [ieee, idOf(ieee)]).filter(([, was]) => was !== area), done = [];
      let failed = 0;
      for (const [ieee, was] of todo) { try { await api("api/area", { ieee, area_id: area || null }); done.push([ieee, was]); state.picked.delete(ieee); } catch (err) { failed++; } }
      picked.filter((ieee) => idOf(ieee) === area).forEach((ieee) => state.picked.delete(ieee));
      const undo = done.length ? async () => { for (const [ieee, was] of done) await api("api/area", { ieee, area_id: was || null }); snack(t("select.area_undone")); load(); } : null;
      snack(failed ? t("select.area_some", { n: done.length, failed }) : t("select.area_done", { n: done.length }), failed ? ERR_MS : 0, undo); load();
    },
    async "rhythm-normal"(b) {
      b.disabled = true;
      try { await api("api/rhythm_normal", { ieee: b.dataset.ieee }); snack(t("rhythm.normal_done")); load(); } catch (err) { b.disabled = false; snack(err.message, 5000); }
    },
    async snooze(b) {
      const { ieee, kind } = b.dataset;
      try { await api("api/mute", { ieee, kind, muted: true, days: 7 }); snack(t("health.snoozed"), 0, unmuteAll([[ieee, kind]])); load(); } catch (err) { snack(err.message, ERR_MS); }
    },
    async mute(b) {
      const { ieee, kind } = b.dataset;
      await ignoreFor(nameOf(state.byIeee.get(ieee)) || ieee, (days) => api("api/mute", { ieee, kind, muted: true, days: days || null }), unmuteAll([[ieee, kind]]));
    },
    // A ghost router or a group is in no device list, so its own row is hidden by the problem's key.
    // A group's button carries its name; a ghost router is named from its address.
    async "ghost-snooze"(b) {
      const { key } = b.dataset;
      try { await api("api/advice/dismiss", { key, days: 7 }); snack(t("health.snoozed"), 0, restoreAdvice(key)); load(); } catch (err) { snack(err.message, ERR_MS); }
    },
    async "ghost-ignore"(b) {
      const { key, ieee, name } = b.dataset;
      await ignoreFor(name || nameOf(state.byIeee.get(ieee)) || ieee, (days) => api("api/advice/dismiss", { key, days }), restoreAdvice(key));
    },
    group(b) { state.group = !state.group; store.set("z2mt.group", state.group ? "1" : "0"); renderDevices(); },
    "dev-mode"(b) { setDevMode(b.dataset.mode); state.devAll = false; renderDevices(); document.querySelector(`[data-act="dev-mode"][data-mode="${state.devMode}"]`)?.focus({ preventScroll: true }); },
    "room-toggle"(b) { const k = b.dataset.room; if (!state.openRooms.delete(k)) state.openRooms.add(k); renderDevices(true); document.querySelector(`[data-act="room-toggle"][data-room="${CSS.escape(k)}"]`)?.focus({ preventScroll: true }); },
    async rename(b) {
      const ieee = b?.dataset.ieee || state.open, d = state.byIeee.get(ieee);
      if (!d) return;
      await loadAreas();
      const areaOpts = state.areas ? `<option value="">${th("devices.no_area")}</option>${state.areas.map((a) => `<option value="${esc(a.id)}" ${a.name === d.area ? "selected" : ""}>${esc(a.name)}</option>`).join("")}` : "";
      const ok = await confirmDialog({ title: t("more.rename"), ok: t("common.save"),
        html: `<p>${th(d.instance === "zha" ? "rename.zha_text" : "rename.text")}</p><label>${th("devices.col.name")}<input class="field" id="cName" value="${esc(b?.dataset.name || nameOf(d) || "")}" maxlength="120" autocomplete="off"></label>${state.areas ? `<label>${th("devices.col.area")}<select class="field" id="cArea">${areaOpts}</select></label>` : `<p>${th("rename.no_areas")}</p>`}` });
      if (!ok) return;
      const name = $("#cName").value.trim(), area = $("#cArea")?.value ?? null;
      const currentArea = state.areas?.find((a) => a.name === d.area)?.id || "";
      try {
        if (name && name !== nameOf(d)) { await api("api/rename", { ieee, name }); }
        if (state.areas && area !== null && area !== currentArea) { await api("api/area", { ieee, area_id: area || null }); }
        snack(t("common.saved")); load();
      } catch (err) { snack(err.message, 5000); }
    },
    async identify(b) {
      const ieee = b.dataset.ieee || state.open, d = state.byIeee.get(ieee);
      b.disabled = true;
      try { await api("api/identify", { ieee }); snack(t("identify.sent", { name: nameOf(d) || ieee }), 5000); } catch (err) { snack(t("identify.failed", { error: err.message }), 6000); }
      b.disabled = false;
    },
    async ping(b) {
      const ieee = b.dataset.ieee || state.open;
      PING.set(ieee, { busy: true }); renderMore();
      try { PING.set(ieee, await api("api/ping", { ieee })); } catch (err) { PING.set(ieee, { error: err.message }); }
      if (state.open === ieee) renderMore();
    },
    async "zwave-rebuild"(b) {
      const ieee = b.dataset.ieee, d = state.byIeee.get(ieee);
      if (!d || !(await confirmRebuild(d))) return;
      REBUILD.set(ieee, { busy: true }); renderMore();
      try { REBUILD.set(ieee, await api("api/zwave/rebuild", { ieee })); } catch (err) { REBUILD.set(ieee, { error: err.message }); }
      if (state.open === ieee) renderMore(); else snack(rebuildText(REBUILD.get(ieee)), 5000);
    },
    async "ota-check"(b) {
      b.disabled = true; b.classList.add("busy"); snack(t("ota.checking"), 6000);
      try { const r = await api("api/ota", { ieee: state.open, action: "check" }); snack(r.asked ? t("ota.zha_asked") : r.available ? t("ota.available") : t("ota.none"), r.asked ? 8000 : undefined); load(); } catch (err) { snack(err.message, 5000); }
      b.disabled = false; b.classList.remove("busy");
    },
    async "ota-update"() {
      const d = state.byIeee.get(state.open), u = d.update || {}, guard = zhaGuard(d);
      const ok = await confirmDialog({ title: t("ota.title", { name: nameOf(d) || d.ieee }), ok: t(guard ? "ota.update_anyway" : "common.update"), danger: !!guard,
        html: `<p>${th("ota.text1", { latest: esc(u.latest_version), installed: esc(u.installed_version) })}</p>${fwSaid(fwOffered(d))}<p>${th("ota.text2")}</p>${guard}${zwFwNotes(d)}` });
      if (!ok) return;
      try { await api("api/ota", { ieee: d.ieee, action: "update", confirmed: guard || isZwave(d) ? true : undefined }); snack(t("ota.started")); load(); } catch (err) { snack(err.message, 5000); }
    },
    "ret-filter"(b) { state.retFilter = b.dataset.kind; state.retAll = false; render(); },
    "ret-more"() { state.retAll = true; render(); },
    "ret-clear"(b) { retClear([b.dataset.topic]); },
    "ret-clear-all"() { retClear(retShown().map((x) => x.topic)); },
    "autorisk-all"() { state.autoRiskAll = true; render(); },
    async "autos-check"(b) {
      b.disabled = true; b.classList.add("busy");
      try {
        const r = await api("api/automations/check", {});
        snack(r.waiting ? t("autos.check_waiting", { n: r.waiting }) : t("autos.check_done"), r.waiting ? 6000 : 3000);
      } catch (err) { snack(err.message, ERR_MS); }
      b.disabled = false; b.classList.remove("busy");
      load();
    },
    async "ret-scan"(b) {
      b.disabled = true;
      try { await api("api/retained/scan", {}); snack(t("ret.scan_started")); } catch (err) { snack(err.message, 5000); }
      setTimeout(load, 4000);
    },
    async "bt-forget"(b) {
      b.disabled = true;
      try { await api("api/bluetooth/forget_receiver", { source: b.dataset.source }); load(); } catch (err) { b.disabled = false; snack(err.message, 5000); }
    },
    async "retcmd-clear"(b) {
      const d = state.byIeee.get(b.dataset.ieee);
      const i = (d?.issues || []).find((x) => x.kind === "retained_command");
      const topics = i?.params?.topics || [];
      const ok = await confirmDialog({ title: t("retcmd.confirm_title", { n: topics.length || 1 }), ok: t("retcmd.clear"), danger: true, filled: true,
        html: `<p>${th("retcmd.confirm_text")}</p><p>${topics.map((x) => `<span translate="no" class="mono">${esc(x)}</span>`).join("<br>")}</p>` });
      if (!ok) return;
      try { const r = await api("api/retained_command/clear", { ieee: b.dataset.ieee }); snack(t("retcmd.cleared", { n: r.cleared.length })); load(); } catch (err) { snack(err.message, 5000); }
    },
    async leftovers(b) {
      b.disabled = true; b.classList.add("busy");
      let list;
      try { const r = await api("api/ha/leftovers"); list = r.ready ? r.leftovers : null; if (!r.ready) snack(t("leftover.not_ready"), 5000); }
      catch (err) { snack(err.message, 5000); }
      b.disabled = false; b.classList.remove("busy");
      if (!list) return;
      if (!list.length) { snack(t("leftover.none")); load(); return; }
      const used = list.filter((x) => leftoverUse(x).length).length;
      const html = `<p>${th("leftover.text")}</p>${used ? `<p>${th("leftover.used_text")}</p>` : ""}
        <div class="lo-list">${list.map((x) => { const use = leftoverUse(x); return `<label class="pick"><input type="checkbox" name="lo" value="${esc(x.device_id)}" ${use.length ? "" : "checked"}>${leftoverIc(x)}<div class="text"><div class="t1">${esc(x.name)}</div><div class="t2">${esc(leftoverLine(x))}</div>${use.length ? `<div class="t2 warn">${esc(t("leftover.used_in", { what: listOf(use) }))}</div>` : ""}</div></label>`; }).join("")}</div>`;
      const pending = confirmDialog({ title: t("leftover.dialog_title", { n: list.length }), html, ok: "", danger: true, filled: true });
      leftoverOk();
      if (!(await pending)) return;
      const ids = [...document.querySelectorAll('#cText input[name="lo"]:checked')].map((x) => x.value);
      if (!ids.length) return;
      try {
        const r = await api("api/ha/remove_leftovers", { device_ids: ids });
        const missed = r.failed.length + r.refused.length;
        snack(missed ? t("leftover.partly", { n: r.removed.length, missed }) : t("leftover.removed", { n: r.removed.length }), missed ? 6000 : 3000);
        load();
      } catch (err) { snack(err.message, 5000); }
    },
    pair() { state.move = null; state.pairNet = pairNets().includes(state.pairNet) ? state.pairNet : pairNets()[0]; renderPair(); const dlg = $("#pairDlg"); if (!dlg.open) dlg.showModal(); },
    "ghost-pair"(b) { state.pairNet = b.dataset.net || state.pairNet; actions.pair(); },
    move(b) { state.move = { target: b.dataset.ieee || state.open, via: b.dataset.via || null }; renderPair(); const dlg = $("#pairDlg"); if (!dlg.open) dlg.showModal(); },
    "pair-allow"() { $("#pairDlg").close(); actions["zha-allow"](); },
    "pair-close"() { $("#pairDlg").close(); },
    async "pair-start"(b) {
      const move = state.move ? state.byIeee.get(state.move.target) : null;
      const net = move ? move.instance : $("#pairNet")?.value || state.pairNet;
      if (!move) state.pairNet = net;
      const via = $("#pairVia")?.value || "";
      if (move && !via) { snack(t("pair.choose_router")); return; }
      b.disabled = true;
      try {
        const seconds = Number($("#pairSecs")?.value || 180);
        const r = net === "zha" ? await api("api/zha/pairing", { seconds, via: via || null }) : await api("api/pairing", { instance: net, seconds, via: via || null, target: move ? move.ieee : null });
        snack(move ? t("pair.open_move", { name: nameOf(move) }) : t(r.confirmed === false ? "pair.zha.asked" : "pair.open_new"), 5000);
        await load();
      } catch (err) { snack(err.message, 5000); }
      b.disabled = false;
    },
    async "pair-code"(b) {
      const pc = (state.pairCode ||= {});
      const net = $("#pairNet")?.value || state.pairNet;
      const input = $("#pairCodeIn");
      pc.value = input ? input.value : pc.value || "";
      state.pairNet = net;
      b.disabled = true;
      try {
        const sent = { code: pc.value, seconds: Number($("#pairSecs")?.value || 180) };
        const r = net === "zha" ? await api("api/zha/pairing", { ...sent, address: pc.address || "" }) : await api("api/pairing/install_code", { ...sent, instance: net, via: $("#pairVia")?.value || null });
        state.pairCode = {};
        snack(t(r.confirmed === false ? "pair.zha.asked" : "pair.code.added"), 5000);
        await load();
      } catch (err) {
        clearTimeout(pairCodeTimer);
        pc.error = err.message;
        const el = $("#pairCodeHint"); if (el) el.innerHTML = pairCodeHint();
        input?.focus();
        b.disabled = false;
        // The code may have been added while pairing failed to open: show what the network says now.
        load();
      }
    },
    async "pair-stop"(b) { const net = b?.dataset.net || (state.move ? state.byIeee.get(state.move.target)?.instance : state.pairNet); try { await (net === "zha" ? api("api/zha/pairing", { seconds: 0 }) : api("api/pairing", { instance: net, seconds: 0 })); snack(t("pair.closed")); await load(); } catch (err) { snack(err.message, ERR_MS); } },
    async "pair-save"(b) {
      const ieee = b.dataset.ieee, d = state.byIeee.get(ieee), box = b.closest(".pair-dev");
      const name = box.querySelector("[name=name]")?.value.trim() || "", area = box.querySelector("[name=area]")?.value || "", btype = box.querySelector("[name=btype]")?.value.trim();
      b.disabled = true;
      try {
        if (name && name !== nameOf(d)) await api("api/rename", { ieee, name });
        if (area) await api("api/area", { ieee, area_id: area });
        if (btype) await api("api/battery", { ieee, info: { type: btype.replace(/^\d+\s*[x×]\s*/i, ""), quantity: (btype.match(/^(\d+)\s*[x×]/i) || [])[1] || 1, installed: todayIso() } });
        delete state.pairForm[ieee];
        snack(t("common.saved")); await load();
      } catch (err) { snack(err.message, 5000); }
      b.disabled = false;
    },
    async "save-wifi"(b) { await saveSettings({ wifi_channels: b.closest(".set-row").querySelector("input").value.trim() }); },
    async "send-summary"() { try { const r = await api("api/summary", {}); snack(r.title, 4000); } catch (err) { snack(err.message, ERR_MS); } },
    async "send-daily"() { try { const r = await api("api/summary", { daily: true }); snack(r.title || t("settings.daily_nothing"), 4000); } catch (err) { snack(err.message, ERR_MS); } },
    restore() { $("#restoreFile").click(); },
    "settings-import"() { $("#settingsFile").click(); },
    "disk-trim"(b) { diskTrim(b); },
    // Phone: show or hide the tick boxes. Leaving the mode unticks everything.
    // Ticking is done in the list: Select devices in Rooms goes to List first.
    "select-mode"() { const on = !selOn(); state.selMode = on; if (!on) state.picked.clear(); if (on && devMode() === "rooms") { setDevMode("list"); renderDevices(); document.querySelector(".sel-toggle")?.focus({ preventScroll: true }); } syncPicks(); },
    // Back to the list of sections. Use the history entry the section added when there is one.
    "set-back"() { if (history.state?.setSec !== undefined && history.state?.setSec !== null) history.back(); else closeSetSec(); },
    skip() { const v = $("#view"); v.tabIndex = -1; v.focus({ preventScroll: true }); window.scrollTo(0, 0); },
    "settings-retry"(b) { b.disabled = true; renderSettings(); },
    async unmute(b) { try { await stopIgnoring(b.dataset); snack(t("snack.unmuted")); if (state.view === "settings") await renderSettings(); load(); } catch (err) { snack(err.message, ERR_MS); } },
    async "unmute-all"() { for (const m of state.settings?.muted || []) { try { await stopIgnoring(m); } catch (e) { /* keep going */ } } snack(t("snack.unmuted_all")); await renderSettings(); load(); },
    async "bindings-ack"(b) { try { await api("api/bindings/ack", { ieee: b.dataset.ieee }); snack(t("snack.bindings_dismissed")); load(); } catch (err) { snack(err.message, ERR_MS); } },
    async link(b) { try { await api("api/link", { old: b.dataset.old, new: b.dataset.new }); snack(t("snack.linked_carried")); load(); } catch (err) { snack(err.message, ERR_MS); } },
    async "link-sel"() { const old = $("#linkSel")?.value; if (!old) { snack(t("snack.choose_removed")); return; } try { await api("api/link", { old, new: state.open }); snack(t("snack.linked")); load(); } catch (err) { snack(err.message, ERR_MS); } },
    async unlink(b) { try { await api("api/unlink", { old: b.dataset.old, new: b.dataset.new }); snack(t("snack.unlinked")); load(); } catch (err) { snack(err.message, ERR_MS); } },
    async pause() {
      const morning = new Date().getHours() < 8 ? "pause.morning_today" : "pause.morning";
      const html = `<p>${th("pause.text")}</p><div class="chips pause-chips" role="group" aria-label="${esc(t("pause.title"))}">${PAUSES.map(([k, l]) => `<button type="button" class="chip" data-pausefor="${k}" aria-pressed="${k === "60"}">${ic("check", "s18")}${th(k === "at" ? morning : l)}</button>`).join("")}</div>`;
      if (!(await confirmDialog({ title: t("pause.title"), ok: t("pause.pause"), filled: true, html }))) return;
      const pick = $("#cText [data-pausefor][aria-pressed=true]")?.dataset.pausefor || "60";
      const body = pick === "forever" ? { minutes: null } : pick === "at" ? { at: "08:00" } : { minutes: Number(pick) };
      try { await api("api/alerts/pause", body); snack(t("pause.paused")); load(); } catch (err) { snack(err.message, 4000); }
    },
    "demo-off"() { setDemo(false); },
    async "resume-alerts"() { try { await api("api/alerts/resume", {}); snack(t("pause.resumed")); load(); } catch (err) { snack(err.message, 4000); } },
    // Settings, at the switch that lets Shepherd ask ZHA for something.
    "zha-allow"() { if ($("#more").open || (usePage() && state.open)) closeDevice(); state.jumpZha = true; go("settings"); },
    async "zha-backup"(b) {
      b.disabled = true; b.classList.add("busy"); snack(t("copies.zha_running"), 0);
      try { const r = await api("api/zha/backup", {}); snack(t(r.kept ? "copies.zha_done" : "copies.zha_same"), 5000); load(); }
      catch (err) { snack(err.message, ERR_MS); }
      finally { b.disabled = false; b.classList.remove("busy"); }
    },
    async scan() { try { await api("api/networkmap", scanNetZha() ? { instance: "zha" } : {}); snack(t("snack.scan_started"), 4000); setTimeout(load, 1500); } catch (err) { snack(err.message, ERR_MS); } },
    async import() { try { const r = await api("api/import", {}); snack(t("snack.import_done", { devices: r.new_devices, events: r.new_events }), 4000); load(); } catch (err) { snack(err.message, ERR_MS); } },
    theme() { theme = THEMES[(THEMES.indexOf(theme) + 1) % THEMES.length]; store.set("z2mt.theme", theme); applyTheme(); snack(t("menu.theme", { theme: t(`theme.${theme}`) })); if (state.view === "settings") renderSettings(false); },
    "profile-edit"() { state.profEdit = !state.profEdit; renderSettings(false); },
    async "save-report-every"() {
      const n = Number($("#repN").value), size = REPORT_UNITS.find(([k]) => k === $("#repU").value)?.[1] || 60;
      const seconds = Math.round(n * size);
      if (!n || seconds < 30 || seconds > 604800) { snack(t("report.range")); return; }
      try { await api("api/report_every", { ieee: state.open, seconds }); snack(t("report.saved", { every: span(seconds) })); await redrawSheet(); } catch (err) { snack(err.message, ERR_MS); }
    },
    async "clear-report-every"() { try { await api("api/report_every", { ieee: state.open, seconds: null }); snack(t("report.cleared")); await redrawSheet(); } catch (err) { snack(err.message, ERR_MS); } },
    async "save-note"() { const note = $("#note").value; try { await api("api/note", { ieee: state.open, note }); state.byIeee.get(state.open).note = note; flash("#savedNote"); state.editing = false; } catch (err) { snack(err.message, ERR_MS); } },
    async "save-asset"() { const asset = Object.fromEntries(new FormData($("#assetForm")).entries()); try { await api("api/asset", { ieee: state.open, asset }); state.byIeee.get(state.open).asset = asset; flash("#savedAsset"); state.editing = false; load(); } catch (err) { snack(err.message, ERR_MS); } },
    async "save-limits"() {
      const body = { ieee: state.open };
      document.querySelectorAll("[data-limit]").forEach((el) => { body[el.dataset.limit] = el.value.trim() === "" ? null : Number(el.value); });
      try { await api("api/limits", body); flash("#savedLimits"); state.editing = false; load(); } catch (err) { snack(err.message, ERR_MS); }
    },
    async "check-notify"(b) {
      try {
        // The saved lists, not the page's copy: another tab may have changed them.
        const s = (await api("api/settings")).settings, { kind, done } = b.dataset, without = (list) => (list || []).filter((k) => k !== kind);
        await api("api/settings", { changes: { notify_checks: [...without(s.notify_checks), kind], disabled_checks: without(s.disabled_checks) } });
        state.settings = null; snack(t(done)); await load(); renderMore(true);
      } catch (err) { snack(t("settings.save_failed", { error: err.message }), ERR_MS); }
    },
    // Opened in place, not redrawn: text being typed in another row stays.
    "app-open"(b) {
      const o = state.openApps, { key } = b.dataset, open = !o.delete(key);
      if (open) o.add(key);
      b.setAttribute("aria-expanded", open); b.nextElementSibling.hidden = !open;
    },
    async "app-relearn"(b) {
      const { ieee, outlet } = b.dataset, a = (state.byIeee.get(ieee)?.appliance || []).find((x) => x.outlet === outlet);
      if (!a || !(await confirmDialog({ title: t("appliance.relearn_title"), ok: t("appliance.relearn_do"), danger: true, filled: true, html: `<p>${th("appliance.relearn_text")}</p>` }))) return;
      try { await api("api/appliance", { ieee, outlet, kind: a.kind, label: a.label, relearn: true }); snack(t("appliance.relearn_done")); await load(); renderMore(true); } catch (err) { snack(err.message, ERR_MS); }
    },
    async "limits-reset"() {
      try { await api("api/limits", { ieee: state.open, battery_percent: null, frozen_hours: null, weak_lqi: null, max_children: null }); state.editing = false; snack(t("common.saved")); load(); } catch (err) { snack(err.message, ERR_MS); }
    },
    async "save-battery"() { const info = Object.fromEntries(new FormData($("#batForm")).entries()); try { await api("api/battery", { ieee: state.open, info }); flash("#savedBat"); state.editing = false; load(); } catch (err) { snack(err.message, ERR_MS); } },
    "dev-more"(b) {
      const m = b.nextElementSibling;
      if (!m.hidden) { closeDevMenu(true); return; }
      m.hidden = false; b.setAttribute("aria-expanded", "true"); state.editing = true;
      // Right-aligned to its button, the menu can start past the left edge of the screen: move it back in.
      m.style.right = "";
      const left = m.getBoundingClientRect().left;
      if (left < 8) m.style.right = `${left - 8}px`;
      devMenuItems(m)[0]?.focus();
      m.scrollIntoView({ block: "nearest" });
    },
    async "battery-replaced"(b) {
      const ieee = b?.dataset?.ieee || state.open, d = state.byIeee.get(ieee);
      const ask = cellsAsk(d) && await needPart("cells");
      const ok = await confirmDialog({ title: t("battery.replaced"), ok: t("common.save"),
        html: `<p>${th(d?.battery_notes ? "battery.records_bn" : "battery.records", { name: esc(nameOf(d) || ieee) })}</p>${photoThumb(d)}<label>${th("battery.replaced_on")}<input class="field" type="date" id="cDate" value="${todayIso()}" max="${todayIso()}"></label>${brandField(lastBrandFor(d?.battery_record?.type))}<label>${th("battery.note")}<input class="field" id="cNote" maxlength="200" autocomplete="off"></label>${ask ? cellsField(d) + cellsEarly(d) : ""}` });
      if (!ok) return;
      // Read before a question about moved cells takes the dialog over.
      const entry = { ieee, date: $("#cDate").value || todayIso(), note: $("#cNote").value, brand: $("#cBrand").value.trim(), early: $("#cEarly")?.checked === true };
      const cells = ask ? cellsPicked() : [];
      if (cells.length && !(await cellsMove(cells, ieee, entry.date))) return;
      try { const res = await api("api/battery/replaced", cells.length ? { ...entry, cells, move: true } : entry); snack(res.entry?.battery_notes_synced ? t("battery.saved_bn") : t("common.saved")); load(); } catch (err) { snack(err.message, 4000); }
    },
    stock(b) { stockChange(b.dataset.type, { delta: Number(b.dataset.delta) }); },
    "stock-edit"(b) { stockEdit(b); },
    async "stock-add"() {
      const type = $("#stockType")?.value.trim(), n = Math.round(Number($("#stockN")?.value || 1));
      if (!type) { $("#stockType")?.focus(); return; }
      if (!(n > 0)) { snack(t("shop.add_count_bad")); return; }
      try {
        const r = await api("api/battery_stock", { type, delta: n });
        state.data.battery_stock = { ...(state.data.battery_stock || {}), [r.type]: r.count };
        snack(t("shop.added", { n, type: r.type }));
        if (state.view === "upkeep") render();
        load();
      } catch (err) { snack(err.message, ERR_MS); }
    },
    spare(b) { spareChange(b.dataset.type, { delta: Number(b.dataset.delta) }); },
    "spare-edit"(b) { const model = b.dataset.type; stockEdit(b, { old: spareOf(model), max: MAX_SPARES, label: t("spares.set_count_of", { model }), save: (n) => spareChange(model, { count: n }) }); },
    "spare-remove"(b) { spareRemove(b.dataset.type); },
    async "spare-add"() {
      const model = $("#spareModel")?.value.replace(/\s+/g, " ").trim(), raw = $("#spareN")?.value.trim() || "1", n = Number(raw);
      if (!model) { $("#spareModel")?.focus(); return; }
      if (!Number.isInteger(n) || n < 0 || n > MAX_SPARES) { snack(t("shop.set_count_bad", { max: MAX_SPARES }), ERR_MS); return; }
      const have = spareRow(model);
      try {
        const r = await spareSend(have?.listed ? { model, delta: n } : { model, count: n });
        snack(t("spares.added", { n, model: r.model }));
      } catch { /* spareSend showed the error */ }
    },
    async "bat-brand"(b) {
      const ieee = state.open, index = Number(b.dataset.index);
      const r = (state.byIeee.get(ieee)?.battery_record?.replacements || [])[index];
      if (!r) return;
      const ok = await confirmDialog({ title: t(r.brand ? "battery.brand_edit" : "battery.brand_add"), ok: t("common.save"),
        html: `<p>${th("battery.brand_text", { date: esc(fmtDate(r.date, false)) })}</p>${brandField(r.brand || "", true)}` });
      if (!ok) return;
      try { await api("api/battery/brand", { ieee, index, brand: $("#cBrand").value.trim() }); snack(t("common.saved")); load(); } catch (err) { snack(err.message, ERR_MS); }
    },
    async "brand-price"(b) {
      const { type, brand } = b.dataset, was = (state.data.battery_brands?.types || []).find((g) => g.type === type)?.brands.find((x) => x.brand === brand);
      const ok = await confirmDialog({ title: t("brands.price_of", { brand, type }), ok: t("common.save"),
        html: `<p>${th("brands.price_text")}</p><label>${th("brands.price_label")}<input class="field" type="number" id="cPrice" min="0" max="1000" step="0.01" inputmode="decimal" value="${was?.own_price ? esc(was.price) : ""}"></label>` });
      if (!ok) return;
      const field = $("#cPrice"), n = field.value.trim();
      if (field.validity.badInput || (n && !(Number(n) >= 0 && Number(n) <= 1000))) { snack(t("brands.price_bad"), ERR_MS); return; }
      try { await api("api/battery_brands/price", { type, brand, price: n ? Number(n) : null }); snack(t("common.saved")); load(); } catch (err) { snack(err.message, ERR_MS); }
    },
    "manage-brands"() {
      const dlg = $("#confirmDlg"); if (dlg.open) dlg.close("cancel");
      if ($("#more").open || (usePage() && state.open)) closeDevice();
      state.jumpBrands = true; go("settings");
    },
    async "brand-add"() {
      const input = $("#brandNew"), brand = input?.value.trim();
      if (!brand) { input?.focus(); return; }
      try { const r = await api("api/battery_brands/add", { brand }); state.data.battery_brand_list = r.brands; renderSettings(false); $("#brandNew")?.focus(); snack(t("brands.added", { brand })); } catch (err) { snack(err.message, 4000); }
    },
    async "brand-remove"(b) {
      try { const r = await api("api/battery_brands/remove", { brand: b.dataset.brand }); state.data.battery_brand_list = r.brands; renderSettings(false); snack(t("brands.removed", { brand: b.dataset.brand })); } catch (err) { snack(err.message, 4000); }
    },
    "mt-pick"(b) {
      const d = state.byIeee.get(state.open), pick = d && mtSuggestions(d)[Number(b.dataset.i)], form = $("#mtForm");
      if (!pick || !form) return;
      form.elements.title.value = t(pick[0]); form.elements.every.value = pick[1]; form.elements.unit.value = pick[2];
      state.editing = true;
      form.elements.title.focus();
    },
    async "mt-save"() {
      const form = $("#mtForm");
      if (!form) return;
      const v = Object.fromEntries(new FormData(form).entries());
      const every = Number(v.every), title = v.title.trim();
      if (!title) { snack(t("maint.need_title")); form.elements.title.focus(); return; }
      if (!Number.isInteger(every) || every < 1 || every > (MT_UNITS[v.unit] || 0)) { snack(t("maint.range")); form.elements.every.focus(); return; }
      const edit = state.mtEdit?.ieee === state.open ? state.mtEdit.id : null;
      const task = { title, every, unit: v.unit, last_done: v.last_done, note: v.note.trim(), ...(edit ? { id: edit } : {}) };
      try {
        await api("api/maintenance", { ieee: state.open, task });
        snack(t(edit ? "maint.saved" : "maint.added"));
        state.mtEdit = null; state.editing = false;
        load();
      } catch (err) { snack(err.message, 4000); }
    },
    "mt-edit"(b) { state.mtEdit = { ieee: state.open, id: b.dataset.id }; state.editing = false; renderMore(); $("#mtForm")?.elements.title.focus(); },
    "mt-cancel"() { state.mtEdit = null; state.editing = false; renderMore(); },
    async "mt-remove"(b) {
      const d = state.byIeee.get(state.open), task = (d?.maintenance || []).find((x) => x.id === b.dataset.id);
      if (!task || !(await confirmDialog({ title: t("maint.remove_title"), ok: t("common.remove"), danger: true, html: `<p>${th("maint.remove_text", { title: esc(task.title) })}</p>` }))) return;
      try {
        await api("api/maintenance/remove", { ieee: state.open, id: task.id });
        if (state.mtEdit?.id === task.id) state.mtEdit = null;
        snack(t("maint.removed")); load();
      } catch (err) { snack(err.message, ERR_MS); }
    },
    async "mt-done"(b) {
      b.disabled = true;
      try {
        const r = await api("api/maintenance/done", { ieee: b.dataset.ieee, id: b.dataset.id });
        snack(t("maint.marked", { title: r.task.title })); load();
      } catch (err) { b.disabled = false; snack(err.message, ERR_MS); }
    },
    async "bat-pending"(b) {
      const yes = b.dataset.action === "confirm";
      try { await api("api/battery/pending", { ieee: state.open, action: b.dataset.action }); snack(t(yes ? "battery.pending_confirmed" : "battery.pending_dismissed")); load(); } catch (err) { snack(err.message, ERR_MS); }
    },
    async "bat-recharge-auto"(b) {
      try { await api("api/battery/rechargeable", { ieee: b.dataset.ieee, rechargeable: null }); snack(t("battery.rechargeable_auto_done")); await load(); renderMore(true); $("#batRechargeSw")?.focus({ preventScroll: true }); } catch (err) { snack(err.message, ERR_MS); }
    },
    async "bat-remove"(b) {
      if (!(await confirmDialog({ title: t("battery.remove_title"), ok: t("common.remove"), danger: true, html: `<p>${th("battery.remove_text")}</p>` }))) return;
      try { await api("api/battery/remove", { ieee: state.open, index: Number(b.dataset.index) }); load(); } catch (err) { snack(err.message, ERR_MS); }
    },
    async forget() {
      const ieee = state.open, d = state.byIeee.get(ieee);
      const events = (state.data.events || []).filter((e) => e.ieee === ieee).length;
      const ok = await confirmDialog({ title: nameOf(d) ? t("forget.title", { name: nameOf(d) }) : t("forget.title_unnamed"), ok: t("forget.ok"), danger: true,
        html: `<p>${th("forget.text")}</p><div class="facts"><span translate="no" class="mono">${esc(ieee)}</span><br>${esc([t("forget.names", { n: formerOf(d).length }), t("forget.events", { n: events }), d?.note ? t("forget.note") : null, d?.photo ? t("photo.a_photo") : null].filter(Boolean).join(" · "))}</div>${d?.status !== "removed" ? `<p>${th("forget.still_in_z2m")}</p>` : ""}` });
      if (!ok) return;
      try { await api("api/forget", { ieee }); closeDevice(true); snack(t("forget.done"), 2600, unforget([ieee])); load(); } catch (err) { snack(err.message, ERR_MS); }
    },
    // The answers to "What became of it?" on a device that has been offline for long (health.js).
    async "gone-store"(b) {
      const ieee = b.dataset.ieee;
      try {
        await api("api/stored", { ieee, stored: true });
        snack(t("storage.stored_one"), 0, async () => { await api("api/stored", { ieee, stored: false }); await load(); }); load();
      } catch (err) { snack(err.message, ERR_MS); }
    },
    async "gone-remove"(b) {
      const ieee = b.dataset.ieee, d = state.byIeee.get(ieee);
      const ok = await confirmDialog({ title: t("gone.title", { name: nameOf(d) || ieee }), ok: t("common.remove"), danger: true, html: `<p>${th("gone.text")}</p>` });
      if (!ok) return;
      b.disabled = true;
      try { await api("api/remove_long_offline", { ieee }); snack(t("gone.done"), 4000); load(); } catch (err) { b.disabled = false; snack(err.message, ERR_MS); }
    },
    async "forget-removed"() {
      const ieees = filtered().filter((d) => d.status === "removed").map((d) => d.ieee);
      if (!ieees.length) return;
      const ok = await confirmDialog({ title: t("forget.all_title", { n: ieees.length }), ok: t("forget.ok"), danger: true, html: `<p>${th("forget.all_text")}</p>` });
      if (!ok) return;
      try { const r = await api("api/forget_removed", { ieees }); snack(t("forget.all_done", { n: r.forgotten.length }), 2600, r.forgotten.length ? unforget(r.forgotten) : null); load(); } catch (err) { snack(err.message, ERR_MS); }
    },
    async "save-notify"() { await saveSettings({ notify_service: $("#notifySvc").value.trim() }); },
    async "save-outbound"(b) { const ch = {}; document.querySelectorAll(`#view [data-ob^="${b.dataset.place}_"]`).forEach((i) => { const v = i.value.trim(); if (!i.disabled && (v || !i.dataset.keep)) ch[i.dataset.ob] = v; }); await saveSettings(ch); },
    async "clear-outbound"(b) { await saveSettings({ [b.dataset.key]: "" }); },
    async "test-outbound"(b) { b.disabled = true; try { const r = await api("api/outbound/test", { place: b.dataset.place }); if (state.settings) state.settings.outbound = r.outbound; if (state.view === "settings") renderSettings(false); snack(r.result.ok ? t("outbound.test_ok") : t("outbound.test_failed", { error: r.result.text }), r.result.ok ? 2500 : ERR_MS); } catch (err) { snack(err.message, ERR_MS); b.disabled = false; } },
    async "save-escalate"() { await saveSettings({ escalate_service: $("#escSvc").value.trim() }); },
    async "naming-bulk"(b) {
      const list = namingRenames();
      if (!list.length) { snack(t("naming.none")); return; }
      const html = `<p>${th("naming.bulk_text", { pattern: `<span translate="no" class="mono">${esc(state.data.options?.naming_pattern || "")}</span>` })}</p>
        <div class="lo-list">${list.map((i) => { const d = state.byIeee.get(i.ieee); return `<label class="pick"><input type="checkbox" name="nm" value="${esc(i.ieee)}" checked>${d ? stateIc(d) : `<span class="state-ic">${ic("zigbee")}</span>`}<div class="text"><div class="t1">${esc(d?.friendly_name || i.ieee)}</div><div class="t2">${th("naming.to", { name: `<span class="to">${esc(i.params.suggested)}</span>` })}${d?.area ? ` · ${esc(d.area)}` : ""}</div></div></label>`; }).join("")}</div>`;
      const pending = confirmDialog({ title: t("naming.bulk_title", { n: list.length }), html, ok: "", filled: true });
      namingOk();
      if (!(await pending)) return;
      const picked = new Set([...document.querySelectorAll('#cText input[name="nm"]:checked')].map((x) => x.value));
      const todo = list.filter((i) => picked.has(i.ieee));
      if (!todo.length) return;
      b.disabled = true; b.classList.add("busy");
      let done = 0;
      const failed = [];
      // One at a time: each rename waits for Zigbee2MQTT's reply (it also renames in Home Assistant).
      for (const i of todo) {
        snack(t("naming.progress", { n: done + failed.length + 1, total: todo.length }), 20000);
        try { await api("api/rename", { ieee: i.ieee, name: i.params.suggested }); done++; }
        catch (err) { failed.push(`${state.byIeee.get(i.ieee)?.friendly_name || i.ieee}: ${err.message}`); }
      }
      b.disabled = false; b.classList.remove("busy");
      snack(failed.length ? t("naming.partly", { n: done, failed: failed.length, error: failed[0] }) : t("naming.done", { n: done }), failed.length ? 8000 : 3000);
      load();
    },
    async "save-battery-prices"() {
      const prices = {};
      for (const el of document.querySelectorAll("[data-bprice]")) {
        const v = el.value.trim();
        if (v === "") continue;
        const n = Number(v);
        if (!Number.isFinite(n) || n < 0 || n > 1000) { snack(t("costs.price_bad", { type: el.dataset.bprice })); el.focus(); return; }
        prices[el.dataset.bprice] = n;
      }
      try { const r = await api("api/battery_prices", { prices }); state.data.battery_prices = r.prices; snack(t("common.saved")); load(); } catch (err) { snack(err.message, 4000); }
    },
    "battery-prices"() {
      state.jumpPrices = true; go("settings");
    },
    async "save-energy-price"() {
      const el = $("#energyPrice");
      const n = el.value.trim() === "" ? 0 : Number(el.value);
      if (!Number.isFinite(n) || n < 0 || n > 100) { snack(t("costs.energy_price_bad")); el.focus(); return; }
      await saveSettings({ energy_price: n });
      load();
    },
    async "save-shop-url"() { await saveSettings({ battery_shop_url: $("#shopUrl").value.trim() }); },
    async "save-naming"() { await saveSettings({ naming_pattern: $("#namePattern").value.trim() }); },
    async "test-notify"(b) { b.disabled = true; try { const r = await api("api/test-notification", {}); snack(r.channels.length ? t("snack.test_sent", { channels: r.channels.join(", ") }) : t("snack.all_off"), 4000); } catch (err) { snack(err.message, ERR_MS); } b.disabled = false; },
  };

  // ------------------------------------------------------------ Z-Wave: what is said before anything is sent
  const confirmRebuild = (d) => confirmDialog({ title: t("zwave.rebuild_title", { name: nameOf(d) || d.ieee }), ok: t("zwave.rebuild"),
    html: `<p>${th("zwave.rebuild_text")}</p>${zwSleeps(d) ? `<p>${th("zwave.rebuild_sleeps")}</p>` : ""}${d.guard ? `<p>${th("zwave.rebuild_guard")}</p>` : ""}` });
  const zwFwNotes = (d) => (!isZwave(d) ? "" : [zwSleeps(d) && "zwave.fw_sleeps", d.guard && "zwave.fw_guard", d.critical && "zwave.fw_critical"].filter(Boolean)
    .map((key) => `<div class="alert" style="--a:var(--warning)">${ic("alert")}<div class="body">${th(key)}</div></div>`).join(""));

  // ------------------------------------------------------------ updates (OTA)
  const otaList = () => visible().filter((d) => d.status !== "removed" && (["available", "scheduled", "updating"].includes(d.update?.state) || ["queued", "updating"].includes(state.ota?.status?.[d.ieee]?.state)));
  const otaVer = (v) => (v === null || v === undefined || v === -1 || v === "" ? "—" : String(v));
  const otaWin = (w) => String(w || "").replace("-", "–");
  // The app sends English reasons; translate the ones it can send, keep anything else as it came.
  const OTA_REASONS = [[/^Battery below (\d+)%$/, "battery_below", "limit"], [/^Battery is low$/, "battery_low"], [/^Device is not active in Zigbee2MQTT$/, "not_active"],
    [/^Device is offline$/, "offline"], [/^No update available$/, "no_update"], [/^Already queued$/i, "already_queued"],
    [/^You noted problems with (.+)$/, "noted", "version"], [/^You went back from (.+)$/, "went_back", "version"], [/^This device no longer has that update waiting$/, "no_update"], [/^A device of this model is already queued or updating$/, "model_busy"],
    [/^It sleeps, so you have to wake it up$/, "sleeps"], [/^It is a lock or an alarm$/, "guard"], [/^It is marked critical$/, "critical"],
    [/^Turn on Allow changes to ZHA in Settings first$/, "zha_off"], [/^This is a lock, an alarm or a critical device/, "guarded"], [/^ZHA has no firmware entity for this device/, "zha_no_entity"]];
  const otaReason = (text) => {
    const s = String(text || "");
    for (const [re, key, name] of OTA_REASONS) { const m = s.match(re); if (m) return t(`ota.reason.${key}`, name ? { [name]: m[1] } : undefined); }
    return s;
  };
  const otaPost = async (b, body, done) => {
    b.disabled = true;
    try { await api("api/ota", { ieee: b.dataset.ieee, ...body }); if (done) snack(t(done), 5000); } catch (err) { snack(otaReason(err.message), 8000); }
    b.disabled = false; load(); if (state.view === "updates") loadOta();
  };
  const loadOta = async () => {
    state.otaAt = Date.now();
    try { state.ota = await api("api/ota"); } catch (err) { snack(err.message, 4000); }
    if (state.view === "updates") renderUpdates();
  };
  // Zigbee2MQTT's own extras: stop, wait for the device, go back a version (ota.py). ZHA and Z-Wave have none of them.
  // After a change Zigbee2MQTT uses only once restarted: offer that at once (zadmin.js asks first).
  const askRestart = async (net) => { if (await needPart("zadmin")) actions["za-restart"]({ dataset: { net } }); };
  const otaDirect = (d) => !d.frozen && !viaHa(d);
  const otaBtn = (d, act, text) => `<button class="btn" data-act="${act}" data-ieee="${esc(d.ieee)}">${th(text)}</button>`;
  // A sleeping device rarely answers "Update now": its update can wait until it asks.
  const otaLater = (d) => (otaDirect(d) && isBattery(d) ? otaBtn(d, "ota-schedule", "ota.when_wakes") : "");
  const otaStatus = (d) => {
    const O = state.ota || {}, s = O.status?.[d.ieee], u = d.update || {};
    if (zwWaits(d) && s?.state !== "updating") return [`<span class="st" style="--c:var(--primary)">${th("zwave.fw_waits")}</span>`, ""];
    if (u.state === "updating") {
      const p = typeof u.progress === "number" ? Math.round(u.progress) : null;
      return [`<span class="st" style="--c:var(--primary)">${p !== null ? th("ota.updating_pct", { p }) : th("ota.updating")}</span>${u.remaining ? `<div class="muted" style="font-size:12px">${th("ota.time_left", { time: esc(span(u.remaining)) })}</div>` : ""}<div class="bar"><i style="width:${Math.max(2, Math.min(100, p || 0))}%"></i></div>`, otaDirect(d) ? otaBtn(d, "ota-stop", "ota.stop") : ""];
    }
    if (s?.state === "queued") return [`<span class="st" style="--c:var(--text-2)">${th("ota.queued")}</span>`, `<button class="btn" data-act="ota-cancel" data-ieee="${esc(d.ieee)}">${th("common.cancel")}</button>`];
    if (s?.state === "updating") return [`<span class="st" style="--c:var(--primary)">${th("ota.starting")}</span>`, ""];
    if (u.state === "scheduled") return [`<span class="st" style="--c:var(--primary)">${th("ota.waits")}</span><div class="muted" style="font-size:12px">${th("ota.waits_hint")}</div>`, otaBtn(d, "ota-unschedule", "common.cancel")];
    if (u.state !== "available") return [`<span class="st" style="--c:var(--success)">${th("ota.up_to_date")}</span>`, ""];
    if (zhaListed(d)) return [`<span class="st" style="--c:var(--text-2)">${th("ota.zha_listed")}</span>`, ""];
    // The overnight run leaves ZHA devices and Z-Wave nodes alone (ota.py).
    const nightly = O.window && O.window_valid && d.instance !== "zha" && !isZwave(d);
    const fails = O.failures?.[d.ieee] || 0;
    const noted = O.note_blocked?.[d.ieee];
    // A note on the offered version wins over a stored failure from an earlier run; one that failed just now still shows.
    if (s?.state === "failed" || (fails && !s && !noted)) {
      const reason = s?.reason || (O.history || []).find((h) => h.ieee === d.ieee && h.result === "failed")?.error;
      const label = th(["zha", "zwave"].includes(d.instance) ? "ota.failed" : fails > (O.auto_retries ?? 1) ? "ota.failed_twice" : nightly ? "ota.failed_tonight" : "ota.failed");
      return [`<span class="st" style="--c:var(--error)">${label}</span>${reason ? `<div class="muted" style="font-size:12px">${esc(otaReason(reason))}</div>` : ""}`, `<button class="btn" data-act="ota-now" data-ieee="${esc(d.ieee)}" data-force="1">${th("ota.retry")}</button>${otaLater(d)}`];
    }
    if (noted && s?.state !== "skipped") return [`<span class="st" style="--c:var(--warning)">${esc(otaReason(noted))}.</span><div class="muted" style="font-size:12px">${th(/^You went back/.test(noted) ? "ota.went_back_hint" : "fwnote.left_out")}</div>`, `<button class="btn" data-act="ota-now" data-ieee="${esc(d.ieee)}" data-force="1">${th("ota.update_anyway")}</button>`];
    const block = s?.state === "skipped" ? s.reason : O.battery_blocked?.[d.ieee];
    if (block) {
      const force = /battery|noted|sleeps|lock|critical/i.test(block);
      return [`<span class="st" style="--c:var(--warning)">${th("ota.skipped", { reason: esc(otaReason(block)) })}</span>`, force || s?.state === "skipped" ? `<button class="btn" data-act="ota-now" data-ieee="${esc(d.ieee)}" data-force="1">${th(force ? "ota.update_anyway" : "ota.try_again")}</button>` : ""];
    }
    // Only by itself, after a question that says what to expect: never in Update all.
    if (O.alone?.[d.ieee]) return [`<span class="st" style="--c:var(--text-2)">${th("zwave.fw_alone")}</span><div class="muted" style="font-size:12px">${esc(otaReason(O.alone[d.ieee]))}</div>`, `<button class="btn" data-act="ota-now" data-ieee="${esc(d.ieee)}" data-force="1">${th("ota.update_now")}</button>`];
    if (O.held?.includes(d.ieee)) return [`<span class="st" style="--c:var(--text-2)">${th("rollout.held")}</span>`, `<button class="btn" data-act="ota-now" data-ieee="${esc(d.ieee)}">${th("ota.update_now")}</button>`];
    const label = th(nightly ? (O.window_open ? "ota.next_tonight" : "ota.queued_tonight") : "ota.ready");
    return [`<span class="st" style="--c:var(--text-2)">${label}</span>`, `<button class="btn" data-act="ota-now" data-ieee="${esc(d.ieee)}">${th("ota.update_now")}</button>${otaLater(d)}`];
  };
  // Firmware notes (firmware_notes.py): your notes against a model + firmware version.
  const fwNotes = () => (Array.isArray(state.data?.firmware_notes) ? state.data.firmware_notes : []);
  const fwMatches = () => state.data?.firmware_note_devices || {};
  // Updates the Upkeep and Updates badges count: one on offer to a version you noted problems with is left out,
  // unless it is updating or you queued it (Update anyway). firmware_note_devices is in the main data, so this
  // is right before the Updates view has loaded state.ota.
  const otaBadgeCount = () => otaList().filter((d) => {
    const u = d.update?.state, s = state.ota?.status?.[d.ieee]?.state;
    if (u === "updating" || (u === "available" && (s === "queued" || s === "updating"))) return true;
    return u === "available" && !fwMatches()[d.ieee]?.offered?.length && d.ota_left !== d.update.latest_version;
  }).length;
  const notesFor = (d) => { const m = fwMatches()[d.ieee] || {}, byId = new Map(fwNotes().map((n) => [n.id, n])); return { runs: (m.runs || []).map((id) => byId.get(id)).filter(Boolean), offered: (m.offered || []).map((id) => byId.get(id)).filter(Boolean) }; };
  const firmwareNotesCard = () => {
    const notes = [...fwNotes()].sort((a, b) => collator.compare(a.model, b.model) || collator.compare(a.version, b.version));
    const M = fwMatches();
    const rows = notes.map((n) => {
      const on = [], offer = [];
      for (const [ieee, m] of Object.entries(M)) {
        const d = state.byIeee.get(ieee);
        if (!d) continue;
        if ((m.runs || []).includes(n.id)) on.push(t("fwnote.on_version", { name: nameOf(d) || ieee, version: n.version }));
        if ((m.offered || []).includes(n.id)) offer.push(t("fwnote.update_offered", { name: nameOf(d) || ieee }));
      }
      const applies = [...on, ...offer];
      return `<div class="row"><span class="state-ic ${on.length ? "warn" : ""}">${ic("note-text-outline")}</span>
        <div class="text"><div class="t1">${th("fwnote.row_title", { model: esc(n.model), version: esc(n.version) })}</div><div class="t2">“${esc(n.text)}” ${th("fwnote.added", { date: esc(fmtDate(n.added, false)) })}</div>
        <div class="t2">${applies.length ? th("fwnote.applies", { list: esc(listFmt.format(applies)) }) : th("fwnote.applies_none")}</div></div>
        <div class="acts"><button class="btn" data-act="fwnote-edit" data-id="${esc(n.id)}">${th("fwnote.edit")}</button><button class="btn danger" data-act="fwnote-delete" data-id="${esc(n.id)}">${th("fwnote.delete")}</button></div></div>`;
    }).join("");
    return `<h2 class="section-title">${th("fwnote.title")} <span>${notes.length}</span></h2>
      <div class="card">${rows || `<div class="card-content muted" style="padding-top:16px">${th("fwnote.empty")}</div>`}
        <div class="card-actions"><button class="btn" data-act="fwnote-edit">${ic("plus", "s18")}${th("fwnote.add")}</button></div></div>`;
  };
  const fwNoteDialog = async (note) => {
    const devs = state.data.devices.filter((d) => d.status !== "removed" && d.type !== "Coordinator" && d.model);
    const models = [...new Set(devs.map((d) => d.model))].sort(collator.compare);
    if (note && !models.includes(note.model)) models.unshift(note.model);
    // Suggestions for the picked model, each labelled with what it is: a build installed on a device, its OTA file
    // version, or the file version of an update on offer. An offered update only comes with its file version.
    const known = (v) => v !== null && v !== undefined && v !== -1 && v !== "";
    const versionOpts = (model) => {
      const found = new Map();
      const add = (v, label) => { if (!known(v)) return; const k = String(v); if (!found.has(k)) found.set(k, []); if (!found.get(k).includes(label)) found.get(k).push(label); };
      devs.filter((d) => d.model === model).forEach((d) => {
        const name = nameOf(d) || d.ieee, inst = d.update?.installed_version, latest = d.update?.latest_version;
        add(d.software_build_id, t("fwnote.opt_installed", { name }));
        add(inst, t("fwnote.opt_installed_file", { name }));
        if (known(latest) && String(latest) !== String(inst)) add(latest, t("fwnote.opt_offered", { name }));
      });
      return [...found.entries()].sort((a, b) => collator.compare(a[0], b[0]))
        .map(([v, labels]) => `<option value="${esc(v)}" label="${esc(`${v} · ${labels.join(", ")}`)}">${esc(`${v} · ${labels.join(", ")}`)}</option>`).join("");
    };
    const onModel = (e) => { if (e.target.id === "fwModel") $("#fwVersions").innerHTML = versionOpts(e.target.value); };
    if (!models.length) { snack(t("fwnote.no_models"), 4000); return; }
    $("#confirmDlg").addEventListener("change", onModel);
    const shown = confirmDialog({ title: t(note ? "fwnote.edit_title" : "fwnote.add_title"), ok: t("common.save"), filled: true,
      html: `<p>${th("fwnote.dialog_text")}</p><div class="form">
        <label class="wide">${th("fwnote.model")}<select class="field" id="fwModel">${models.map((m) => `<option ${note?.model === m ? "selected" : ""}>${esc(m)}</option>`).join("")}</select></label>
        <label class="wide">${th("fwnote.version")}<input class="field" id="fwVersion" maxlength="40" autocomplete="off" spellcheck="false" list="fwVersions" value="${esc(note?.version || "")}" placeholder="2.1.4…"></label>
        <datalist id="fwVersions">${versionOpts(note?.model || models[0])}</datalist>
        <p class="field-hint">${th("fwnote.version_hint")}</p>
        <label class="wide">${th("fwnote.text")}<textarea class="field" id="fwText" rows="3" maxlength="500" placeholder="${esc(t("fwnote.text_placeholder"))}">${esc(note?.text || "")}</textarea></label></div>` });
    const ok = await shown;
    $("#confirmDlg").removeEventListener("change", onModel);
    if (!ok) return;
    const body = { id: note?.id, model: $("#fwModel").value, version: $("#fwVersion").value.trim(), text: $("#fwText").value.trim() };
    try { await api("api/firmware_notes", { note: body }); snack(t("common.saved")); } catch (err) { snack(err.message, 5000); }
    await load(); loadOta();
  };
  Object.assign(actions, {
    "fwnote-edit"(b) { fwNoteDialog(b.dataset.id ? fwNotes().find((n) => n.id === b.dataset.id) : null); },
    async "fwnote-delete"(b) {
      const n = fwNotes().find((x) => x.id === b.dataset.id);
      if (!n) return;
      if (!(await confirmDialog({ title: t("fwnote.delete_title"), ok: t("fwnote.delete"), danger: true, html: `<p>${th("fwnote.row_title", { model: esc(n.model), version: esc(n.version) })}</p>` }))) return;
      try { await api("api/firmware_notes/delete", { id: n.id }); } catch (err) { snack(err.message, 5000); }
      await load(); loadOta();
    },
  });
  // Staged rollouts (rollout.py): one device of a model gets the update first, the others wait 48 hours for the user's word.
  const rolloutName = (r) => esc([r.vendor, r.model].filter(Boolean).join(" "));
  const rolloutReason = (r) => {
    const key = `rollout.reason.${r.code}`;
    if (r.code === "failed") return t(key, { error: r.text ? otaReason(r.text) : t("ota.unknown_error") });
    return t(hasT(key) ? key : "rollout.reason.odd", { from: r.from, to: r.to, n: r.n, percent: r.percent });
  };
  const rolloutBtn = (act, r, label, cls = "") => `<button class="btn ${cls}" data-act="${act}" data-key="${esc(r.key)}" aria-label="${esc(`${label}: ${[r.vendor, r.model].filter(Boolean).join(" ")}`)}">${esc(label)}</button>`;
  const rolloutRow = (r) => {
    const name = `<button type="button" class="link-btn" data-open="${esc(r.first)}">${esc(nameOf(state.byIeee.get(r.first)) || r.name)}</button>`;
    const stop = rolloutBtn("rollout-stop", r, t("rollout.stop"));
    const thin = (r.reasons || []).some((x) => ["thin", "not_watched", "interrupted"].includes(x.code));
    let icon = "update", color = "var(--primary)", text = "", bar = "", acts = stop;
    if (r.state === "updating") {
      const u = state.byIeee.get(r.first)?.update || {}, p = u.state === "updating" && typeof u.progress === "number" ? Math.round(u.progress) : null;
      text = th(p !== null ? "rollout.updating_pct" : "rollout.updating", { device: name, p });
      bar = p !== null ? pbar(p, t("ota.updating_pct", { p })) : "";
    } else if (r.state === "watching") {
      const from = new Date(r.from).getTime(), until = new Date(r.until).getTime(), left = Math.max(0, (until - Date.now()) / 1000);
      icon = "calendar-clock";
      text = th("rollout.watching", { device: name, when: esc(fmtDate(r.until)) });
      bar = pbar(Math.min(100, Math.max(0, Math.round(((Date.now() - from) / (until - from)) * 100))), t("rollout.time_left", { time: span(left) }));
    } else if (r.state === "ready") {
      icon = "check-circle"; color = "var(--success)";
      text = th("rollout.ready", { device: name });
      acts = (r.rest ? rolloutBtn("rollout-rest", r, t("rollout.update_rest", { n: r.rest }), "filled") : "") + stop;
    } else if (r.state === "look") {
      icon = "alert"; color = "var(--warning)";
      text = `${th(thin ? "rollout.look_thin" : "rollout.look", { device: name })}<ul class="roll-why">${(r.reasons || []).map((x) => `<li>${esc(rolloutReason(x))}</li>`).join("")}</ul>`;
      acts = (r.rest ? rolloutBtn("rollout-rest", r, t("rollout.rest_anyway", { n: r.rest })) : "") + stop;
    } else {
      const done = Math.max(0, (r.total || 0) - r.rest);
      icon = r.rest ? "update" : "check-circle"; color = r.rest ? "var(--primary)" : "var(--success)";
      text = th("rollout.done", { done, total: r.total || 0 });
      bar = r.rest && r.total ? pbar(Math.round((done / r.total) * 100), t("rollout.done", { done, total: r.total })) : "";
      acts = (r.rest && !r.queued ? rolloutBtn("rollout-rest", r, t("rollout.update_rest", { n: r.rest })) : "") + rolloutBtn("rollout-hide", r, t("rollout.hide"));
    }
    return `<div class="row roll"><span style="color:${color}">${ic(icon)}</span><div class="text"><div class="t1">${rolloutName(r)} <span class="muted" translate="no">→ ${esc(otaVer(r.to))}</span></div>
      <div class="t2">${text}${["updating", "watching", "ready", "look"].includes(r.state) && r.rest ? ` ${th("rollout.waiting", { n: r.rest })}` : ""}</div>${bar}</div><div class="roll-acts">${acts}</div></div>`;
  };
  const pbar = (p, label) => `<div class="bar" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${p}" aria-label="${esc(label)}"><i style="width:${Math.max(2, p)}%"></i></div>`;
  const rolloutCard = () => {
    const rows = state.ota?.rollouts || [], tips = state.ota?.rollout_offers || [];
    if (!rows.length && !tips.length) return "";
    return `<div class="card"><div class="card-header">${ic("chip")}<div><h2 class="ch">${th("rollout.title")}</h2><small>${th("rollout.subtitle")}</small></div></div>
      ${rows.map(rolloutRow).join("")}
      ${tips.map((o) => `<div class="row roll"><span class="muted">${ic("update")}</span><div class="text"><div class="t1">${rolloutName(o)} <span class="muted" translate="no">→ ${esc(otaVer(o.to))}</span></div>
        <div class="t2">${o.replaced ? `${th("rollout.replaced")} ` : ""}${th("rollout.offer", { n: o.count })}</div></div><div class="roll-acts">${rolloutBtn("rollout-start", o, t("rollout.try_one"), "outlined")}</div></div>`).join("")}</div>`;
  };
  const rolloutChoice = (c, best) => [c.name, best ? t("rollout.suggested") : null, c.mains ? null : typeof c.battery === "number" ? `${Math.round(c.battery)} %` : null,
    c.lqi ? t("rollout.lqi", { n: c.lqi }) : null, c.critical ? t("rollout.critical") : null, c.relays ? t("rollout.relays", { n: c.relays }) : null].filter(Boolean).join(" · ");
  const rolloutPost = async (body, done) => {
    try { const r = await api("api/ota/rollout", body); snack(done(r), 4000); } catch (err) { snack(otaReason(err.message), 5000); }
    await load(); loadOta();
  };
  Object.assign(actions, {
    async "rollout-start"(b) {
      const o = (state.ota?.rollout_offers || []).find((x) => x.key === b.dataset.key);
      if (!o) return;
      const ok = await confirmDialog({ title: t("rollout.start_title", { model: o.model }), ok: t("rollout.start_ok"),
        html: `<p>${th("rollout.start_text", { version: esc(otaVer(o.to)), n: o.count - 1 })}</p><div class="form"><label class="wide">${th("rollout.first")}
          <select class="field" id="rollFirst">${o.choices.map((c, i) => `<option value="${esc(c.ieee)}">${esc(rolloutChoice(c, i === 0))}</option>`).join("")}</select></label></div><p class="field-hint">${th("ota.text2")}</p>` });
      if (!ok) return;
      await rolloutPost({ action: "start", key: o.key, ieee: $("#rollFirst").value }, () => t("rollout.started"));
    },
    async "rollout-rest"(b) {
      const r = (state.ota?.rollouts || []).find((x) => x.key === b.dataset.key);
      if (!r) return;
      const why = r.state === "look" ? `<div class="alert" style="--a:var(--warning)">${ic("alert")}<div class="body">${(r.reasons || []).map((x) => esc(rolloutReason(x))).join("<br>")}</div></div>` : "";
      if (!(await confirmDialog({ title: t("ota.update_n_title", { n: r.rest }), ok: t("rollout.update_rest", { n: r.rest }), html: `${why}<p>${th("ota.update_all_text")}</p>` }))) return;
      await rolloutPost({ action: "rest", key: r.key }, (x) => (x.skipped.length ? t("ota.queued_skipped", { queued: x.queued.length, skipped: x.skipped.length }) : t("ota.queued_n", { queued: x.queued.length })));
    },
    async "rollout-stop"(b) {
      const r = (state.ota?.rollouts || []).find((x) => x.key === b.dataset.key);
      if (!r) return;
      const running = r.state === "updating" && state.ota?.current === r.first;
      if (!(await confirmDialog({ title: t("rollout.stop_title", { model: r.model }), ok: t("rollout.stop"), html: `<p>${th("rollout.stop_text")}</p>${running ? `<p>${th("rollout.stop_running")}</p>` : ""}` }))) return;
      await rolloutPost({ action: "stop", key: r.key }, () => t("rollout.stopped"));
    },
    async "rollout-hide"(b) { await rolloutPost({ action: "stop", key: b.dataset.key }, () => t("rollout.hidden")); },
  });
  const renderUpdates = () => {
    const O = state.ota;
    if (!O) { $("#view").innerHTML = `${subNav("upkeep")}<div class="card">${emptyState("update", th("ota.loading"), th("ota.loading_text"))}</div>`; loadOta(); return; }
    if (Date.now() - (state.otaAt || 0) > 30000) loadOta();
    const list = otaList().sort((a, b) => { const r = (d) => (d.update?.state === "updating" ? 0 : O.status?.[d.ieee]?.state === "queued" ? 1 : 2); return r(a) - r(b) || collator.compare(nameOf(a) || a.ieee, nameOf(b) || b.ieee); });
    const avail = list.filter((d) => ["available", "updating"].includes(d.update?.state)).length;
    const ready = list.filter((d) => d.update?.state === "available" && !O.status?.[d.ieee] && !O.battery_blocked?.[d.ieee] && !O.note_blocked?.[d.ieee] && !O.zha_blocked?.[d.ieee] && !O.alone?.[d.ieee] && !O.held?.includes(d.ieee)).length;
    const chk = O.check || {};
    const nextWin = O.next_window ? new Date(O.next_window) : null;
    const when = !nextWin ? "" : nextWin.getHours() < 6 || nextWin.getHours() >= 20 ? "ota.next_run_tonight" : nextWin.toDateString() === new Date().toDateString() ? "ota.next_run_today" : "ota.next_run_tomorrow";
    const sched = !O.window ? th("ota.window_off") : !O.window_valid ? th("ota.window_invalid", { window: esc(O.window) }) : O.window_open ? th("ota.window_running", { time: esc(O.window.split("-")[1]) }) : th(when || "ota.next_run", { window: esc(otaWin(O.window)) });
    const checked = chk.running ? th("ota.checking_progress", { done: esc(chk.done), total: esc(chk.total) }) : O.last_check ? th("ota.last_checked", { when: esc(relTime(O.last_check, true)) }) : th("ota.never_checked");
    const power = (d) => (typeof d.battery === "number" ? `<span class="bat" style="--c:${batColor(d.battery, batLow(d))}">${Math.round(d.battery)} %</span>` : powerOf(d) ? `<span class="muted" title="${esc(powerOf(d))}">${ic("power-plug", "s18")}</span>` : d.power_source === "Battery" ? `<span class="muted">${th("devices.chip.battery")}</span>` : '<span class="muted">—</span>');
    const rows = list.map((d) => {
      const u = d.update || {}, [st, act] = otaStatus(d);
      return `<tr><td class="ic-cell">${stateIc(d)}</td>
        <td class="dev"><button type="button" class="row-open open-btn" data-open="${esc(d.ieee)}"><span class="name">${esc(nameOf(d) || d.ieee)}</span><span class="name-2">${esc(deviceLine(d) || d.ieee)}</span><span class="name-2 mono ota-ver">${esc(otaVer(u.installed_version))} → ${esc(otaVer(u.latest_version))}</span></button></td>
        <td class="nw c-ver"><span translate="no" class="mono">${esc(otaVer(u.installed_version))}</span>${d.software_build_id ? `<div class="name-2">${th("ota.build", { build: esc(d.software_build_id) })}</div>` : ""}</td>
        <td class="mono nw c-ver">${esc(otaVer(u.latest_version))}</td>
        <td class="nw c-pow">${power(d)}</td>
        <td class="wrap c-st">${st}${fwSaid(fwOffered(d))}</td>
        <td class="num nw c-act">${act}</td></tr>`;
    }).join("");
    const reportable = fwReportable((O.history || []).slice(0, 20));
    const hist = (O.history || []).slice(0, 20).map((h) => {
      const d = state.byIeee.get(h.ieee), ok = h.result === "ok", halted = h.result === "stopped";
      const from = h.from_build && h.to_build ? h.from_build : otaVer(h.from), to = h.from_build && h.to_build ? h.to_build : otaVer(h.to);
      const retry = !ok && d?.update?.state === "available" && !O.status?.[h.ieee] ? `<button class="btn" data-act="ota-now" data-ieee="${esc(h.ieee)}" data-force="1">${th("ota.retry")}</button>` : reportable.has(h) ? fwReportBtn(d) : "";
      const dur = h.duration ? ` · ${span(h.duration)}` : "";
      return `<div class="row" style="min-height:52px"><span style="color:${ok ? "var(--success)" : halted ? "var(--text-2)" : "var(--error)"}">${ic(ok ? "check" : halted ? "close" : "alert-circle")}</span>
        <button type="button" class="text row-open open-btn" data-open="${esc(h.ieee)}"><span class="ln">${esc((d && nameOf(d)) || h.name || h.ieee)} <span translate="no" class="mono muted">${esc(from)} → ${esc(to)}</span></span>${ok ? "" : `<span class="ln muted" style="font-size:14px">${halted ? th("ota.was_stopped") : th("ota.failed_error", { error: esc(h.error ? otaReason(h.error) : t("ota.unknown_error")) })}</span>`}</button>
        <span class="muted when">${esc(fmtDate(h.start))}${ok ? esc(dur) : ""}</span>${retry}</div>`;
    }).join("");
    const [wFrom, wTo] = (O.window_valid && O.window ? O.window : "02:00-05:00").split("-");
    // A rollout that is going on may need an answer, so it sits above the list; a suggestion sits below it.
    const rolling = (O.rollouts || []).length > 0;
    $("#view").innerHTML = `${subNav("upkeep")}
      ${rolling ? rolloutCard() : ""}
      <div class="card">
        <div class="ota-head"><div class="text"><div class="t1">${avail ? th("ota.available_n", { n: avail }) : th("ota.all_up_to_date")}</div><div class="t2">${checked} · ${sched}</div></div>
          ${isZha() && !hasZha() ? "" : `<button class="btn outlined ${chk.running ? "busy" : ""}" data-act="ota-check-all" ${chk.running || (isZha() && !zhaAllowed()) ? "disabled" : ""}>${ic("refresh", "s18")}${th(chk.running ? "ota.checking_short" : "ota.check_now")}</button>`}
          <button class="btn filled" data-act="ota-update-all" ${ready ? "" : "disabled"}>${ic("download", "s18")}${th("ota.update_all")}</button></div>
        ${hasZha() && !zhaAllowed() ? `<div class="zha-note"><span class="muted">${th("ota.zha_note")}</span><button class="btn" data-act="zha-allow">${th("zha.allow_open")}</button></div>` : ""}
        ${list.length ? `<div class="table-wrap"><table class="dt ota"><thead><tr><th scope="col" class="ic-cell"><span class="sr">${th("devices.col.type")}</span></th><th scope="col">${th("ota.col.device")}</th><th scope="col">${term("firmware", th("ota.col.installed"))}</th><th scope="col">${th("ota.col.available")}</th><th scope="col">${th("ota.col.power")}</th><th scope="col">${th("ota.col.status")}</th><th scope="col"><span class="sr">${th("ota.col.actions")}</span></th></tr></thead><tbody>${rows}</tbody></table></div>`
          : emptyState("check", th("ota.nothing"), th(!isZha() ? "ota.nothing_text" : hasZha() ? "ota.zha_nothing_text" : "zwave.fw_none"))}
      </div>
      ${rolling ? "" : rolloutCard()}
      ${firmwareNotesCard()}
      <h2 class="section-title">${th("ota.recent")} <span>${(O.history || []).length}</span></h2>
      <div class="card ota-hist">${hist || `<div class="card-content muted" style="padding-top:16px">${th("ota.no_history")}</div>`}</div>
      <h2 class="section-title">${th("settings.schedule")}</h2>
      <div class="card">
        <div class="set-row ota-row"><div class="text"><div class="t1">${th("ota.overnight")}</div><div class="t2">${th("ota.overnight_desc")}${hasZha() ? ` ${th("ota.zha_not_overnight")}` : ""}${(state.data?.instances || []).includes("zwave") ? ` ${th("zwave.fw_not_overnight")}` : ""}</div></div>
          <div class="ctl"><span class="ota-time"><input class="field" type="time" id="otaFrom" value="${esc(wFrom)}" ${O.window ? "" : "disabled"} aria-label="${esc(t("ota.start"))}"><span class="muted">${th("ota.to")}</span><input class="field" type="time" id="otaTo" value="${esc(wTo)}" ${O.window ? "" : "disabled"} aria-label="${esc(t("ota.end"))}"></span>
          <label class="switch"><input type="checkbox" id="otaOn" ${O.window ? "checked" : ""} aria-label="${esc(t("ota.overnight"))}"><span class="track"></span><span class="thumb"></span></label></div></div>
        <div class="set-row ota-row"><div class="text"><div class="t1">${th("ota.min_battery")}</div><div class="t2">${th("ota.min_battery_desc")}</div></div>
          <div class="ctl"><input class="field" type="number" inputmode="numeric" id="otaBat" min="0" max="100" value="${esc(O.min_battery)}" style="width:80px" aria-label="${esc(t("ota.min_battery_aria"))}"><span class="muted">%</span></div></div>
      </div>`;
  };
  const otaSave = async (changes) => {
    try { const r = await api("api/settings", { changes }); snack(t(r.persisted ? "common.saved" : "settings.not_persisted"), r.persisted ? 1600 : 5000); }
    catch (err) { snack(t("settings.save_failed", { error: err.message }), 4000); }
    loadOta();
  };
  $("#view").addEventListener("change", (e) => {
    if (state.view !== "updates") return;
    const id = e.target.id;
    if (id === "otaOn" || id === "otaFrom" || id === "otaTo") {
      const on = $("#otaOn").checked, from = $("#otaFrom").value, to = $("#otaTo").value;
      if (on && (!from || !to || from === to)) { snack(t("ota.choose_times")); return; }
      otaSave({ ota_window: on ? `${from}-${to}` : "" });
    } else if (id === "otaBat") {
      const v = Number(e.target.value);
      if (!Number.isFinite(v) || v < 0 || v > 100) { rangeError(e.target, state.ota?.min_battery ?? 30); return; }
      otaSave({ ota_min_battery: Math.round(v) });
    }
  });
  Object.assign(actions, {
    async "ota-check-all"(b) {
      b.disabled = true; b.classList.add("busy");
      try { const r = await api("api/ota/check", {}); snack(t("ota.checking_n", { n: r.total }), 5000); } catch (err) { snack(err.message, 5000); }
      loadOta();
    },
    async "ota-update-all"() {
      const open = otaList().filter((d) => d.update?.state === "available" && !state.ota?.status?.[d.ieee] && !state.ota?.note_blocked?.[d.ieee]);
      // Z-Wave nodes and guarded ZHA devices that are only updated by themselves.
      const alone = open.filter((d) => state.ota?.alone?.[d.ieee]), zhaAlone = open.filter((d) => zhaGuard(d)).length;
      const able = open.filter((d) => !state.ota?.alone?.[d.ieee] && !state.ota?.zha_blocked?.[d.ieee]);
      const avail = able.filter((d) => !state.ota?.held?.includes(d.ieee)), held = able.length - avail.length;
      const go = avail.filter((d) => !state.ota?.battery_blocked?.[d.ieee]), low = avail.filter((d) => state.ota?.battery_blocked?.[d.ieee]);
      const n = go.length, name = (d) => esc(nameOf(d) || d.ieee);
      // Each update takes 10 to 60 minutes and they run one at a time, so the total is n times that.
      const total = n === 1 ? t("ota.total_one") : n < 6 ? t("ota.total_mixed", { from: n * 10, to: n }) : t("ota.total_hours", { from: Math.round(n / 6), to: n });
      const ok = await confirmDialog({ title: t("ota.update_n_title", { n }), ok: t("ota.update_all"),
        html: `<div class="facts">${go.slice(0, 8).map(name).join("<br>")}${n > 8 ? `<br><span class="muted">${th("ota.and_more", { n: n - 8 })}</span>` : ""}</div>
          <p>${th("ota.update_all_total", { total: esc(total) })} ${th("ota.update_all_text")}</p>
          <p>${low.length ? th("ota.update_all_skipped", { n: low.length, pct: esc(state.ota?.min_battery ?? 30), names: esc(listFmt.format(low.map((d) => nameOf(d) || d.ieee))) }) : th("ota.update_all_battery", { pct: esc(state.ota?.min_battery ?? 30) })}</p>${held ? `<p>${th("rollout.update_all_held", { n: held })}</p>` : ""}${alone.length ? `<p>${th("zwave.fw_all_alone", { names: esc(listFmt.format(alone.map((d) => nameOf(d) || d.ieee))) })}</p>` : ""}${zhaAlone ? `<p>${th("ota.zha_alone", { n: zhaAlone })}</p>` : ""}` });
      if (!ok) return;
      try { const r = await api("api/ota/queue", { all: true }); snack(r.skipped.length ? t("ota.queued_skipped", { queued: r.queued.length, skipped: r.skipped.length }) : t("ota.queued_n", { queued: r.queued.length })); } catch (err) { snack(err.message, 5000); }
      load();
    },
    async "ota-now"(b) {
      const d = state.byIeee.get(b.dataset.ieee), u = d?.update || {}, force = b.dataset.force === "1", guard = zhaGuard(d);
      const low = force && state.ota?.battery_blocked?.[d.ieee];
      const ok = await confirmDialog({ title: t("ota.title", { name: nameOf(d) || b.dataset.ieee }), ok: t((force && low) || guard ? "ota.update_anyway" : "common.update"), danger: !!guard,
        html: `<p>${th("ota.text1", { latest: esc(otaVer(u.latest_version)), installed: esc(otaVer(u.installed_version)) })}</p>${low ? `<div class="alert" style="--a:var(--warning)">${ic("battery-alert-variant-outline")}<div class="body">${th("ota.low_battery_warn", { reason: esc(otaReason(low)) })}</div></div>` : ""}${guard}${d ? zwFwNotes(d) : ""}` });
      if (!ok) return;
      try { const r = await api("api/ota/queue", { ieees: [d.ieee], force: force || undefined, confirmed: guard ? true : undefined }); snack(r.queued.length ? t(state.ota?.current ? "ota.queued_after" : "ota.starting_now") : t("ota.not_queued", { reason: r.skipped[0]?.reason ? otaReason(r.skipped[0].reason) : t("ota.reason.already_queued") }), 4000); } catch (err) { snack(err.message, 5000); }
      load();
    },
    async "ota-stop"(b) {
      const d = state.byIeee.get(b.dataset.ieee);
      if (!(await confirmDialog({ title: t("ota.stop_title", { name: nameOf(d) || b.dataset.ieee }), ok: t("ota.stop"), danger: true, html: `<p>${th("ota.stop_text")}</p>` }))) return;
      await otaPost(b, { action: "stop" }, "ota.stopped_msg");
    },
    async "ota-schedule"(b) {
      const d = state.byIeee.get(b.dataset.ieee), low = state.ota?.battery_blocked?.[b.dataset.ieee];
      if (!(await confirmDialog({ title: t("ota.wait_title", { name: nameOf(d) || b.dataset.ieee }), ok: t("ota.when_wakes"),
        html: `<p>${th("ota.wait_text")}</p>${low ? `<div class="alert" style="--a:var(--warning)">${ic("battery-alert-variant-outline")}<div class="body">${th("ota.low_battery_warn", { reason: esc(otaReason(low)) })}</div></div>` : ""}` }))) return;
      await otaPost(b, { action: "schedule", force: low ? true : undefined }, "ota.wait_msg");
    },
    async "ota-unschedule"(b) { await otaPost(b, { action: "unschedule" }, "ota.wait_off"); },
    // Going back a version: ask Zigbee2MQTT first whether it has an older file, then the user.
    async "ota-older"(b) {
      const ieee = b.dataset.ieee, d = state.byIeee.get(ieee), name = nameOf(d) || ieee;
      b.disabled = true; b.classList.add("busy"); snack(t("ota.older_asking"), 60000);
      let r;
      try { r = await api("api/ota", { ieee, action: "older" }); } catch (err) { snack(err.message, 8000); } finally { b.disabled = false; b.classList.remove("busy"); }
      if (!r) return;
      if (r.older === null || r.older === undefined) { snack(t("ota.older_none"), 6000); return; }
      $("#snack").classList.remove("show");
      const low = typeof d?.battery === "number" && d.battery < (state.data.options?.ota_min_battery ?? 30);
      const ok = await confirmDialog({ title: t("ota.older_title", { name }), ok: t("ota.older_ok"), danger: true, filled: true,
        html: `<p>${th("ota.older_text", { older: esc(otaVer(r.older)), installed: esc(otaVer(r.installed)) })}</p><div class="alert" style="--a:var(--warning)">${ic("alert")}<div class="body">${th("ota.older_warn")}${low ? ` ${th("ota.low_battery_warn", { reason: esc(t("ota.reason.battery_low")) })}` : ""}</div></div><p>${th("ota.text2")}</p>` });
      await otaPost(b, ok ? { action: "go_back", force: true } : { action: "stay" }, ok ? (state.ota?.current ? "ota.queued_after" : "ota.starting_now") : null);
    },
    async "ota-cancel"(b) { try { await api("api/ota/cancel", { ieee: b.dataset.ieee }); snack(t("ota.removed_from_queue")); } catch (err) { snack(err.message, ERR_MS); } load(); },
  });

  // ------------------------------------------------------------ pairing assistant
  const loadAreas = async () => { if (state.areas) return; try { state.areas = (await api("api/areas")).areas; } catch (e) { state.areas = null; } };
  let pairTick;
  const routersFor = (net, prefArea) => state.data.devices
    .filter((d) => d.instance === net && d.status !== "removed" && (d.type === "Coordinator" || (d.type === "Router" && statusOf(d) === "active")))
    .sort((a, b) => (b.type === "Coordinator") - (a.type === "Coordinator") || ((prefArea && b.area === prefArea) - (prefArea && a.area === prefArea)) || (a.area ? 0 : 1) - (b.area ? 0 : 1) || collator.compare(a.area || "", b.area || "") || collator.compare(nameOf(a) || "", nameOf(b) || ""));
  const suggestRouter = (d) => {
    const cur = d.routing?.parent?.ieee;
    const same = routersFor(d.instance, d.area).filter((r) => r.type === "Router" && r.area && r.area === d.area && r.ieee !== cur);
    return same.sort((a, b) => (lqiOf(b) ?? 0) - (lqiOf(a) ?? 0))[0] || null;
  };
  const routerLabel = (r) => (r.type === "Coordinator" ? t("map.coordinator") : `${r.area ? `${r.area} · ` : ""}${nameOf(r) || r.ieee}`);
  const keepOpen = () => `<label>${th("pair.keep_open")}<select class="field" id="pairSecs">${[[120, 2], [180, 3], [254, 4]].map(([v, n]) => `<option value="${v}" ${v === 180 ? "selected" : ""}>${th("unit.minutes_long", { n })}</option>`).join("")}</select></label>`;
  const fmtLeft = (l) => `${Math.floor(l / 60)}:${String(l % 60).padStart(2, "0")}`;
  // Where a device that joined in this session has got to. Zigbee2MQTT's own interview state wins once it has one.
  // ZHA says nothing about an earlier interview, so there the session alone decides.
  const pairStep = (d, session) => (session?.zha ? session.progress?.[d.ieee] || "interviewing" : d.interview_state === "SUCCESSFUL" ? "successful" : d.interview_state === "FAILED" ? "failed" : session?.progress?.[d.ieee] || "joined");
  const PAIR_STEPS = ["joined", "interviewing", "successful"];
  const ZHA_STEPS = ["joined", "interviewing", "configuring", "successful"];
  const pairSteps = (step, zha) => {
    const steps = zha ? ZHA_STEPS : PAIR_STEPS, last = steps.length - 1;
    const at = step === "failed" || step === "unfinished" ? last : step === "announced" ? 0 : steps.indexOf(step);
    return `<ol class="pair-steps">${steps.map((k, n) => {
      const fail = (step === "failed" || step === "unfinished") && n === last;
      // Unfinished: how far it got after joining isn't known.
      const cls = fail ? "fail" : step === "unfinished" && n > 0 ? "" : n < at || (n === at && step === "successful") ? "done" : n === at ? "now" : "";
      return `<li class="${cls}" ${n === at ? 'aria-current="step"' : ""}>${ic(fail ? "close" : cls === "done" ? "check" : n === at ? "refresh" : "minus", "s18")}${th(fail ? `pair.step.${step}` : zha && k === "successful" ? "pair.step.ready" : `pair.step.${k}`)}</li>`;
    }).join("")}</ol>`;
  };
  const areaName = (id) => (id ? (state.areas || []).find((a) => a.id === id)?.name ?? null : null);
  // The pattern's name for a device still named by its address, or null (no pattern, or it already has a name).
  const pairPrefill = (d, area, taken) => {
    const pattern = state.data?.options?.naming_pattern;
    // A device that has only just joined may have no name yet; Zigbee2MQTT will call it by its address.
    const current = d.friendly_name || d.ieee || "";
    if (!pattern || !IEEE_RE.test(current)) return null;
    const own = new Set(taken); own.delete(current.toLowerCase());
    return renderPattern(pattern, { area: nameValue(area), type: nameValue(d.kind), model: nameValue(d.model) }, own);
  };
  // ------------------------------------------------------------ compare two devices
  // Side by side for exactly two ticked devices. A value is marked worse only when the gap matters:
  // 10+ link quality, a deeper route, a battery pack lasting 25% less, 0.5+ points of uptime.
  const lastPackDays = (d) => {
    const r = d.battery_record;
    if (!r) return null;
    const days = [...new Set([r.installed, ...(r.replacements || []).map((x) => x.date)].filter((x) => /^\d{4}-\d{2}-\d{2}/.test(x || "")).map((x) => x.slice(0, 10)))].sort();
    if (days.length < 2) return null;
    const [a, b] = days.slice(-2).map((x) => new Date(`${x}T12:00:00`));
    return Math.round((b - a) / 86400000);
  };
  const compareRows = (a, b) => {
    const worseLow = (x, y, gap) => (x === null || y === null || Math.abs(x - y) < gap ? [false, false] : [x < y, y < x]);
    const lqi = (d) => d.metrics?.lqi_7d ?? null;
    const depth = (d) => (typeof d.routing?.depth === "number" ? d.routing.depth : null);
    const parent = (d) => {
      const p = d.routing?.parent?.ieee;
      if (d.type === "Coordinator") return "—";
      const name = p ? (state.byIeee.get(p)?.type === "Coordinator" ? t("map.coordinator") : nameOf(state.byIeee.get(p)) || p) : t("compare.no_scan");
      return depth(d) !== null ? t("compare.hops", { name, n: depth(d) }) : name;
    };
    const pack = (d) => lastPackDays(d);
    const up = (d) => (typeof d.uptime_30d === "number" ? d.uptime_30d : null);
    const rate = (d) => (typeof d.metrics?.msg_24h === "number" ? d.metrics.msg_24h / 24 : null);
    const fwOf = (d) => [deviceLine(d) || t("common.unknown"), d.software_build_id || d.update?.installed_version].filter(Boolean).join(" · ");
    const packs = [pack(a), pack(b)];
    const packWorse = packs.includes(null) || Math.max(...packs) < Math.min(...packs) * 1.25 ? [false, false] : [packs[0] < packs[1], packs[1] < packs[0]];
    const depths = [depth(a), depth(b)];
    const depthWorse = depths.includes(null) || depths[0] === depths[1] ? [false, false] : [depths[0] > depths[1], depths[1] > depths[0]];
    const ups = [up(a), up(b)];
    return [
      ["compare.model", [fwOf(a), fwOf(b)], [false, false]],
      ["compare.lqi", [lqi(a), lqi(b)].map((v) => (v === null ? "—" : String(Math.round(v)))), worseLow(lqi(a), lqi(b), 10)],
      ["compare.parent", [parent(a), parent(b)], depthWorse],
      ["compare.battery", packs.map((v) => (v === null ? "—" : t("compare.months", { n: num1(v / 30.44) }))), packWorse],
      ["compare.uptime", ups.map((v) => (v === null ? "—" : `${num1(Math.floor(v * 10) / 10)} %`)), worseLow(ups[0], ups[1], 0.5)],
      ["compare.rate", [rate(a), rate(b)].map((v) => (v === null ? "—" : num1(v))), [false, false]],
    ];
  };
  const renderCompare = () => {
    const dlg = $("#compareDlg");
    const [a, b] = pickedList().slice(0, 2).map((ieee) => state.byIeee.get(ieee));
    if (!a || !b) { if (dlg.open) dlg.close(); return; }
    const cell = (v, bad) => `<td class="${bad ? "worse" : ""}">${esc(v)}${bad ? `<span class="sr"> ${th("compare.worse")}</span>` : ""}</td>`;
    const head = (d) => `<th scope="col"><a href="#${esc(d.ieee)}" data-act="compare-open" data-ieee="${esc(d.ieee)}">${esc(nameOf(d) || d.ieee)}</a></th>`;
    const rows = compareRows(a, b).map(([label, [x, y], [wx, wy]]) => `<tr><td>${th(label)}</td>${cell(x, wx)}${cell(y, wy)}</tr>`).join("");
    dlg.innerHTML = `
      <div class="more-head"><button class="icon-btn" data-act="compare-close" aria-label="${esc(t("common.close"))}">${ic("close")}</button><div class="titles"><h2 id="cmpTitle">${th("compare.title")}</h2></div></div>
      <div class="more-body"><div class="table-wrap"><table class="dt cmp"><thead><tr><th scope="col"><span class="sr">${th("compare.measure")}</span></th>${head(a)}${head(b)}</tr></thead><tbody>${rows}</tbody></table></div>
        <div class="cmp-note">${th("compare.note")}</div></div>
      <div class="rep-foot"><button class="btn" data-act="compare-close">${th("common.close")}</button></div>`;
  };
  SEL_ACTIONS.push(["compare-open-dlg", "compare.button", "swap-horizontal", (n) => n === 2]);
  Object.assign(actions, {
    "compare-open-dlg"() { renderCompare(); const dlg = $("#compareDlg"); if (!dlg.open) dlg.showModal(); },
    "compare-close"() { $("#compareDlg").close(); },
    "compare-open"(b) { $("#compareDlg").close(); openDevice(b.dataset.ieee); },
  });

  // Install code pairing (Zigbee2MQTT and ZHA networks). The typed code lives in state.pairCode only while the
  // dialog is open, so the live re-renders keep it; the server checks it (api/pairing/install_code, api/zha/pairing).
  // ZHA also wants the device's address with a typed code.
  const isZ2mNet = (net) => !!net && !(state.data?.ha_instances || ["zha", "matter"]).includes(net);
  const pairCodeHint = () => {
    const pc = state.pairCode || {};
    if (pc.error) return `<div class="field-err">${esc(pc.error)}</div>`;
    const h = pc.hint;
    if (!h || h.code === "empty") return "";
    const text = tx(`pair.code.${h.code}`, { length: h.length }, h.message);
    return `<div class="${h.ok && h.code !== "hex_crc_bad" ? "field-hint" : "field-err"}">${esc(text)}</div>`;
  };
  const pairCodeSection = (zha) => {
    const pc = (state.pairCode ||= {});
    return `<details class="used-by pair-code" id="pairCode"${pc.open ? " open" : ""}><summary>${ic("link-variant", "s18")}<span>${th("pair.code.summary")}</span>${ic("chevron-down", "s18 chev")}</summary>
      <p>${th("pair.code.explain")}${zha ? ` ${th("pair.zha.code_net")}` : ""}</p>
      <div class="form"><label class="wide">${th("pair.code.label")}<input class="field mono" id="pairCodeIn" value="${esc(pc.value || "")}" autocomplete="off" autocapitalize="characters" autocorrect="off" spellcheck="false" maxlength="400" aria-describedby="pairCodeHint"></label>
        <div class="wide" id="pairCodeHint" role="status">${pairCodeHint()}</div>
        ${zha ? `<label class="wide">${th("pair.zha.address")}<input class="field mono" id="pairCodeAddr" value="${esc(pc.address || "")}" autocomplete="off" autocapitalize="characters" autocorrect="off" spellcheck="false" maxlength="40"></label>` : ""}</div>
      <p class="muted">${th(zha ? "pair.zha.secret" : "pair.code.secret")}</p>
      <div class="more-actions"><button class="btn filled" data-act="pair-code">${ic("plus", "s18")}${th("pair.code.add")}</button></div></details>`;
  };
  // Touchlink (Zigbee2MQTT networks only): search near the coordinator, blink or factory reset what was found.
  // What was found lives in state.pairTouch while the dialog is open; the server keeps its own copy and
  // only acts on a device its latest search found (api/pairing/touchlink/...).
  const pairTouchName = (x) => (x.on_network ? x.name || x.ieee : t("pair.touch.unknown"));
  const pairTouchSection = (net) => {
    const pt = (state.pairTouch ||= {});
    const found = pt.net === net ? pt.found : null;
    const rows = (found || []).map((x) => `<div class="row"><span class="state-ic">${ic("lightbulb")}</span><div class="text"><div class="t1">${esc(pairTouchName(x))}</div><div class="t2">${x.on_network ? `${th("pair.touch.own")} · ` : ""}<span translate="no" class="mono">${esc(x.ieee)}</span> · ${th("pair.touch.channel", { channel: esc(x.channel) })}</div></div></div>
      <div class="row-actions"><button class="btn outlined" data-act="touch-blink" data-ieee="${esc(x.ieee)}" data-channel="${esc(x.channel)}"${pt.busy ? " disabled" : ""}>${th("pair.touch.blink")}</button><button class="btn outlined danger" data-act="touch-reset" data-ieee="${esc(x.ieee)}" data-channel="${esc(x.channel)}"${pt.busy ? " disabled" : ""}>${th("pair.touch.reset")}</button></div>`).join("");
    const done = pt.net === net && pt.done ? `<div class="alert" style="--a:var(--success)">${ic("check")}<div class="body">${th(pt.done.on_network ? "pair.touch.done_own" : "pair.touch.done", { name: esc(pt.done.name) })}</div><button class="btn filled" data-act="pair-start">${th("pair.start_pairing")}</button></div>` : "";
    const status = pt.busy === "scan" ? `<p class="muted">${th("pair.touch.searching")}</p>`
      : pt.error && pt.net === net ? `<div class="field-err">${esc(pt.error)}</div>`
        : found && !found.length && !done ? `<p class="muted">${th("pair.touch.none")}</p>` : "";
    return `<details class="used-by pair-code pair-touch" id="pairTouch"${pt.open ? " open" : ""}><summary>${ic("lightbulb", "s18")}<span>${th("pair.touch.summary")}</span>${ic("chevron-down", "s18 chev")}</summary>
      <p>${th("pair.touch.explain")}</p>
      <div id="pairTouchList" role="status">${done}${rows}${status}</div>
      <div class="more-actions"><button class="btn outlined${pt.busy === "scan" ? " busy" : ""}" data-act="touch-scan"${pt.busy ? " disabled" : ""}>${ic(found ? "refresh" : "magnify", "s18")}${th(found ? "pair.touch.search_again" : "pair.touch.search")}</button></div></details>`;
  };
  // Redraws only this section, so a code being typed above it keeps its caret. Focus stays on the same button.
  const pairTouchRedraw = (net) => {
    const el = $("#pairTouch");
    if (!el) return;
    const a = document.activeElement;
    const key = el.contains(a) && a.dataset.act ? `[data-act="${a.dataset.act}"]${a.dataset.ieee ? `[data-ieee="${a.dataset.ieee}"]` : ""}` : null;
    el.outerHTML = pairTouchSection(net);
    if (!key) return;
    const again = $(`#pairTouch ${key}`);
    (again && !again.disabled ? again : $("#pairTouch summary"))?.focus({ preventScroll: true });
  };
  // One request at a time. `pt` is checked after each wait: closing the dialog starts a new, empty state.
  const pairTouchRun = async (kind, body, after) => {
    const pt = (state.pairTouch ||= {});
    if (pt.busy) return;
    const net = $("#pairNet")?.value || state.pairNet;
    state.pairNet = net;
    if (pt.net !== net) { pt.found = null; pt.done = null; }
    pt.net = net; pt.busy = kind; pt.error = null;
    if (kind !== "identify") pt.done = null;
    pairTouchRedraw(net);
    let result = null, error = null;
    try { result = await api(`api/pairing/touchlink/${kind}`, { instance: net, ...body }); } catch (err) { error = err.message; }
    if (state.pairTouch !== pt) return;
    pt.busy = null; pt.error = error;
    if (result) after(pt, result);
    pairTouchRedraw(net);
  };
  Object.assign(actions, {
    "touch-scan"() { return pairTouchRun("scan", {}, (pt, r) => { pt.found = r.found || []; }); },
    "touch-blink"(b) { return pairTouchRun("identify", { ieee: b.dataset.ieee, channel: Number(b.dataset.channel) }, () => snack(t("pair.touch.blinked"), 4000)); },
    async "touch-reset"(b) {
      const pt = state.pairTouch || {};
      const x = (pt.found || []).find((f) => f.ieee === b.dataset.ieee && String(f.channel) === b.dataset.channel);
      if (!x || pt.busy) return;
      const name = pairTouchName(x);
      const html = `<p>${x.on_network ? th("pair.touch.confirm_own", { name: `<b>${esc(name)}</b>` }) : th("pair.touch.confirm_unknown", { ieee: `<span translate="no" class="mono">${esc(x.ieee)}</span>`, channel: esc(x.channel) })}</p>`;
      if (!(await confirmDialog({ title: t("pair.touch.confirm_title", { name }), html, ok: t("pair.touch.reset"), danger: true }))) return;
      if (state.pairTouch !== pt) return;
      await pairTouchRun("reset", { ieee: x.ieee, channel: x.channel }, (cur) => {
        cur.found = (cur.found || []).filter((f) => f.ieee !== x.ieee);
        cur.done = { name: x.on_network ? name : x.ieee, on_network: x.on_network };
        load();
      });
    },
  });
  let pairCodeTimer;
  const checkPairCode = () => {
    clearTimeout(pairCodeTimer);
    pairCodeTimer = setTimeout(async () => {
      const pc = (state.pairCode ||= {}), value = pc.value || "";
      let hint = null;
      if (value.trim()) { try { hint = await api(($("#pairNet")?.value || state.pairNet) === "zha" ? "api/zha/pairing" : "api/pairing/install_code", { check: true, code: value }); } catch (e) { hint = null; } }
      if ((state.pairCode?.value || "") !== value) return;
      pc.hint = hint;
      const el = $("#pairCodeHint"); if (el) el.innerHTML = pairCodeHint();
    }, 300);
  };
  const renderPair = () => {
    const dlg = $("#pairDlg");
    const move = state.move ? state.byIeee.get(state.move.target) : null;
    const net = move ? move.instance : state.pairNet || pairNets()[0];
    const permit = state.data.permit?.[net] || {};
    const session = state.data.pairing?.[net];
    const left = permit.on && permit.end ? Math.max(0, Math.round((new Date(permit.end) - Date.now()) / 1000)) : 0;
    if (!state.areas) loadAreas().then(() => { if (dlg.open) renderPair(); });
    if (dlg.contains(document.activeElement) && ["INPUT", "SELECT"].includes(document.activeElement.tagName)) return;
    const routers = routersFor(net, move?.area);
    const chosen = move ? state.move.via || suggestRouter(move)?.ieee || "" : state.pairVia || "";
    const viaSelect = (label, anyOption) => `<label class="wide">${label}<select class="field" id="pairVia">${anyOption ? `<option value="">${th("pair.any")}</option>` : ""}${routers.map((r) => `<option value="${esc(r.ieee)}" ${r.ieee === chosen ? "selected" : ""}>${esc(routerLabel(r))}${move && r.ieee === move.routing?.parent?.ieee ? ` ${th("history.current")}` : ""}${move && r.area && r.area === move.area ? ` · ${th("pair.same_room")}` : ""}</option>`).join("")}</select></label>`;
    const docs = move?.model ? `<a href="https://www.zigbee2mqtt.io/devices/${encodeURIComponent(String(move.model).replace(/\//g, "_"))}.html" target="_blank" rel="noopener">${th("pair.instructions")}</a>` : th("pair.its_instructions");
    let body;
    if (move) {
      const cur = move.routing?.parent;
      const done = session?.target === move.ieee && session?.rejoined;
      body = done
        ? `<div class="more-hero"><span class="state-ic" style="color:var(--success)">${ic("check")}</span><div class="big">${th("pair.rejoined")}</div><div class="sub">${th("pair.rejoined_text", { name: esc(nameOf(move)), via: esc(session.via_name || t("pair.chosen_router")) })}</div></div>
           <div class="card-content muted">${th("pair.rejoined_hint")}</div>
           <div class="more-actions"><button class="btn outlined" data-act="scan">${ic("sitemap", "s18")}${th("menu.run_scan")}</button><button class="btn filled" data-act="pair-close">${th("common.done")}</button></div>`
        : permit.on && session?.target === move.ieee
          ? `<div class="more-hero"><span class="state-ic" style="color:var(--primary)">${ic("cellphone-wireless")}</span><div class="big" id="pairLeft">${fmtLeft(left)}</div><div class="sub">${th("pair.open_through", { via: `<b>${esc(session.via_name || t("pair.chosen_router"))}</b>` })}</div></div>
             <div class="alerts"><div class="alert" style="--a:var(--info)">${ic("information-outline")}<div class="body"><b>${th("pair.now_put", { name: esc(nameOf(move)) })}</b> ${th("pair.how", { docs })}</div></div></div>
             <div class="card-content muted">${th("pair.waiting_rejoin")}</div>
             <div class="more-actions"><button class="btn outlined danger" data-act="pair-stop">${th("pair.stop")}</button></div>`
          : `<div class="card-content"><p style="margin:0 0 8px">${th("pair.move_explain", { name: esc(nameOf(move)), only: `<b>${th("pair.only_chosen")}</b>` })}</p>
               <p class="muted" style="margin:0">${th("pair.currently", { router: `<b>${esc(cur ? nameOf(state.byIeee.get(cur.ieee)) || cur.ieee : t("history.unknown_lower"))}</b>` })}${cur?.lqi !== undefined ? ` (LQI ${esc(cur.lqi)})` : ""}${move.area ? ` · ${th("pair.device_in", { area: esc(move.area) })}` : ""}.</p></div>
             <div class="form">${viaSelect(th("pair.move_to"), false)}${keepOpen()}</div>
             <div class="more-actions"><button class="btn filled" data-act="pair-start">${ic("swap-horizontal", "s18")}${th("pair.start")}</button></div>`;
    } else {
      const joined = (session?.joined || []).map((ieee) => state.byIeee.get(ieee) || { ieee });
      // Prefilled names stay unique across the devices in this list too.
      const taken = takenNames(null);
      const zha = net === "zha", blocked = zha && !zhaAllowed();
      const heroText = zha && session?.lost ? th("pair.zha.lost") : zha && session && !session.confirmed ? th("pair.zha.unconfirmed")
        : session?.via_name ? th("pair.open_on_via", { net: esc(netLabel(net)), via: `<b>${esc(session.via_name)}</b>` }) : th("pair.open_on", { net: esc(netLabel(net)) });
      body = `${permit.on ? `<div class="more-hero"><span class="state-ic" style="color:var(--primary)">${ic("cellphone-wireless")}</span><div class="big" id="pairLeft">${fmtLeft(left)}</div><div class="sub">${heroText}</div></div>
            <div class="more-actions"><button class="btn outlined danger" data-act="pair-stop">${th("pair.stop")}</button></div>`
          : `<div class="form"><label>${th("more.network")}<select class="field" id="pairNet">${pairNets().map((bt) => `<option value="${esc(bt)}" ${bt === net ? "selected" : ""}>${esc(netLabel(bt))}</option>`).join("")}</select></label>
              ${blocked ? "" : `${keepOpen()}
              ${viaSelect(th("pair.through"), true)}`}</div>
             ${session?.error ? `<div class="alerts"><div class="alert" style="--a:var(--error)">${ic("alert")}<div class="body">${th("pair.zha.refused")}</div></div></div>` : ""}
             ${blocked ? `<div class="zha-note"><span class="muted">${th("pair.zha.off")}</span><button class="btn" data-act="pair-allow">${th("zha.allow_open")}</button></div>`
              : `<div class="card-content muted">${th("pair.new_hint")}${zha ? ` ${th("pair.zha.what")}` : ""}</div>
             <div class="more-actions"><button class="btn filled" data-act="pair-start">${ic("plus", "s18")}${th("pair.start_pairing")}</button></div>
             ${isZ2mNet(net) ? pairCodeSection() + pairTouchSection(net) : zha ? pairCodeSection(true) : ""}`}`}
        <div class="sub-h">${th("pair.joined")}</div>
        ${joined.length ? joined.map((d) => {
          const step = pairStep(d, session);
          // ZHA's device list follows a moment after "ready": the form waits for it.
          const known = state.byIeee.has(d.ieee), ready = step === "successful" && known;
          const about = session?.about?.[d.ieee];
          const isBat = d.power_source === "Battery" || typeof d.battery === "number";
          const f = state.pairForm[d.ieee] || {};
          const areaId = f.area ?? (state.areas || []).find((a) => a.name === d.area)?.id ?? "";
          const name = ready ? (f.touched ? f.name : pairPrefill(d, areaName(areaId) ?? d.area, taken) || nameOf(d) || "") : "";
          if (ready && name) taken.add(name.toLowerCase());
          const line = ready ? esc(deviceLine(d) || about || t("pair.identified")) : step === "failed" ? th("pair.step.failed") : zha ? `${about && known ? `${esc(about)} · ` : ""}${th(step === "successful" ? "pair.zha.reading" : step === "unfinished" ? "pair.step.unfinished" : step === "configuring" ? "pair.zha.configuring" : "pair.interviewing")}` : th("pair.interviewing");
          return `<div class="pair-dev" data-ieee="${esc(d.ieee)}"><div class="row" style="border:0;min-height:56px">${d.type ? stateIc(d) : `<span class="state-ic">${ic("zigbee")}</span>`}<div class="text"><div class="t1">${esc(nameOf(d) || about || d.ieee)}</div><div class="t2">${line} · <span translate="no" class="mono">${esc(d.ieee)}</span></div></div></div>
            ${pairSteps(step, zha)}
            ${step === "unfinished" ? `<div class="alerts"><div class="alert" style="--a:var(--warning)">${ic("alert")}<div class="body">${th("pair.zha.unfinished")}</div></div></div>` : ""}
            ${step === "failed" ? `<div class="alerts"><div class="alert" style="--a:var(--warning)">${ic("alert")}<div class="body">${th("issue.unidentified.detail")} ${th("pair.failed_hint")}</div></div></div>` : ""}
            ${ready && d.put_back ? `<div class="alerts">${putBackNote(d)}</div>` : ""}
            ${ready ? `<div class="form">${zha ? "" : `<label>${th("devices.col.name")}<input class="field" name="name" value="${esc(name)}" autocomplete="off" maxlength="120"></label>`}
              <label>${th("devices.col.area")}<select class="field" name="area"><option value="">${th("common.choose")}</option>${(state.areas || []).map((a) => `<option value="${esc(a.id)}" ${a.id === areaId ? "selected" : ""}>${esc(a.name)}</option>`).join("")}</select></label>
              ${isBat ? `<label class="wide">${th("devices.col.battery")}<input class="field" name="btype" list="batTypes2" value="${esc(f.btype ?? (d.battery_record?.label || ""))}" placeholder="${esc(t("pair.battery_placeholder"))}"></label>` : ""}</div>
              <div class="row-actions"><button class="btn filled" data-act="pair-save" data-ieee="${esc(d.ieee)}">${th("pair.apply")}</button></div>` : ""}</div>`;
        }).join("") : `<div class="card-content muted">${permit.on ? th("pair.waiting_join") : th("pair.nothing_yet")}</div>`}
        <datalist id="batTypes2">${["CR2032", "CR2450", "CR2477", "CR1632", "CR123A", "AAA", "2× AAA", "AA", "2× AA", "4× AA"].map((t) => `<option value="${t}"></option>`).join("")}</datalist>`;
    }
    dlg.innerHTML = `
      <div class="more-head"><button class="icon-btn" data-act="pair-close" aria-label="${esc(t("common.close"))}">${ic("close")}</button><div class="titles"><h2 id="pairTitle">${move ? th("pair.move_title", { name: esc(nameOf(move) || move.ieee) }) : th("pair.title")}</h2><small>${move ? th("pair.move_subtitle") : th("pair.subtitle")}</small></div></div>
      <div class="more-body">${body}</div>`;
    clearInterval(pairTick);
    if (permit.on) pairTick = setInterval(() => { const el = $("#pairLeft"); if (!el) return; const l = Math.max(0, Math.round((new Date(permit.end) - Date.now()) / 1000)); el.textContent = fmtLeft(l); if (!l) { clearInterval(pairTick); load(); } }, 1000);
  };
  $("#pairDlg").addEventListener("close", () => { clearInterval(pairTick); clearTimeout(pairCodeTimer); state.move = null; state.pairForm = {}; state.pairCode = {}; state.pairTouch = {}; });
  $("#pairDlg").addEventListener("input", (e) => {
    const pc = (state.pairCode ||= {});
    if (e.target.id === "pairCodeAddr") { pc.address = e.target.value; return; }
    if (e.target.id !== "pairCodeIn") return;
    pc.value = e.target.value; pc.error = null;
    checkPairCode();
  });
  // toggle doesn't bubble: caught on the way down.
  $("#pairDlg").addEventListener("toggle", (e) => { if (e.target.id === "pairCode") (state.pairCode ||= {}).open = e.target.open; else if (e.target.id === "pairTouch") (state.pairTouch ||= {}).open = e.target.open; }, true);
  // Typed values survive the live re-renders; the name follows the area until it's edited by hand.
  $("#pairDlg").addEventListener("input", (e) => {
    const box = e.target.closest(".pair-dev");
    if (!box || !["name", "btype"].includes(e.target.name)) return;
    const f = (state.pairForm[box.dataset.ieee] ||= {});
    if (e.target.name === "name") { f.name = e.target.value; f.touched = true; } else f.btype = e.target.value;
  });
  $("#pairDlg").addEventListener("change", (e) => {
    const box = e.target.closest(".pair-dev");
    if (!box || e.target.name !== "area") return;
    const ieee = box.dataset.ieee, f = (state.pairForm[ieee] ||= {});
    f.area = e.target.value;
    const d = state.byIeee.get(ieee), input = box.querySelector("[name=name]");
    if (!d || !input || f.touched) return;
    const taken = takenNames(ieee);
    $("#pairDlg").querySelectorAll(".pair-dev [name=name]").forEach((el) => { if (el !== input && el.value.trim()) taken.add(el.value.trim().toLowerCase()); });
    const name = pairPrefill(d, areaName(f.area) ?? d.area, taken);
    if (name) input.value = name;
  });
  $("#pairDlg").addEventListener("change", (e) => { if (e.target.id === "pairVia") { if (state.move) state.move.via = e.target.value; else state.pairVia = e.target.value; } });
  $("#pairDlg").addEventListener("change", (e) => { if (e.target.id === "pairNet") { state.pairNet = e.target.value; Object.assign((state.pairCode ||= {}), { hint: null, error: null }); e.target.blur(); renderPair(); $("#pairNet")?.focus({ preventScroll: true }); if (state.pairCode.value) checkPairCode(); } });

  // ------------------------------------------------------------ replacement wizard
  const canReplace = (d) => d.type !== "Coordinator" && !d.successor && (["offline", "removed", "ghost"].includes(statusOf(d)) || (d.issues || []).some((i) => i.kind === "silent"));
  // Any device can be swapped on purpose (a test device, another brand); only broken ones get Replace… as the main button.
  const canSwap = (d) => d.type !== "Coordinator" && !d.successor;
  const logLine = (e) => {
    const ref = e.ref && state.byIeee.get(e.ref);
    if (!ref) return `<div class="t1">${esc(cap(eventKind(e.kind)))}${e.detail ? ` · ${esc(eventDetail(e))}` : ""}</div><div class="t2">${esc(fmtDate(e.time))}</div>`;
    const extra = (e.detail || "").split(". Carried over: ")[1];
    const carried = extra ? listOf(extra.split(", ").map((x) => tx(`replace.carried.${x.replace(/\W+/g, "_")}`, null, x))) : "";
    return `<div class="t1">${esc(cap(eventKind(e.kind)))} ${devLink(e.ref)}</div><div class="t2">${esc(fmtDate(e.time))}${carried ? ` · ${th("history.carried_over", { items: esc(carried) })}` : ""}</div>`;
  };
  const repBindings = (d) => {
    const all = [...(d.bindings || [])], keys = new Set(all.map((b) => b.key));
    (d.lost_bindings || []).forEach((b) => { if (!keys.has(b.key)) all.push(b); });
    return all.filter((b) => state.byIeee.get((b.target || "").split("/")[0])?.type !== "Coordinator");
  };
  const repBindLabel = (d, b) => { const tgt = b.target || ""; if (tgt.startsWith("group:")) { const g = tgt.slice(6), gn = state.data.groups?.[d.instance]?.[g]; return gn ? t("replace.group_named", { name: gn }) : t("bindings.group", { name: g }); } return nameOf(state.byIeee.get(tgt.split("/")[0])) || tgt.split("/")[0]; };
  // The groups the old device was in. A removed device counts those it left when it was removed (Zigbee2MQTT takes it out of them).
  const repGroups = (d) => {
    const names = state.data.groups?.[d.instance] || {}, since = d.removed_at ? Date.parse(d.removed_at) - 300000 : NaN;
    return Object.entries(d.groups || {}).filter(([g, e]) => names[g] && (!e?.left || (d.status !== "active" && Date.parse(e.left) >= since))).map(([g]) => names[g]).sort((a, b) => a.localeCompare(b));
  };
  // Step 2's check: what the new device does differently (see /api/replace/check). Loaded once per new device.
  const repLoadCheck = async (r) => {
    const key = r.new;
    if (!key || r.check?.new === key) return;
    r.check = { new: key, res: null };
    try {
      const res = await api(`api/replace/check?old=${encodeURIComponent(r.old)}&new=${encodeURIComponent(key)}`);
      if (state.replace === r && r.check?.new === key) { r.check.res = res; if (r.step === 2) renderReplace(); }
    } catch (err) { /* the check is extra: without it step 2 shows what it showed before */ }
  };
  // Automations and scripts that pick the old device itself (not its entities): they keep pointing at it.
  const repRefs = (c) => (c?.device_refs || []).map((x) => `<div class="ch-row">${x.id ? `<a href="/config/${x.kind}/edit/${esc(encodeURIComponent(x.id))}" target="_top">${esc(x.name)} ${ic("open-in-new", "s18")}</a>` : `<span>${esc(x.name)}</span>`}<span class="muted">${esc(listOf((x.places || []).map((p) => t(`replace.check.place_${p}`))))}</span></div>`).join("");
  const repCheckCard = (r) => {
    const c = r.check?.new === r.new ? r.check.res : null;
    if (!c) return "";
    const row = (key, right) => `<div class="ch-row"><span class="mono">${esc(key)}</span><span class="muted">${right}</span></div>`;
    const used = (m) => m.used_by?.length ? th("replace.check.used_by", { n: m.used_by.length, names: esc(listOf(m.used_by.map((u) => u.name))) }) : m.entity_id ? th("replace.check.not_used") : "";
    const noUnit = t("replace.check.no_unit");
    const secs = [
      ["replace.check.missing", c.missing.map((m) => row(m.key, used(m)))],
      ["replace.check.values", c.values.map((v) => row(v.key, th("replace.check.values_row", { old: esc(v.old.join(", ")), new: esc(v.new.join(", ")) })))],
      ["replace.check.units", c.units.map((u) => row(u.key, `${esc(u.old || noUnit)} → ${esc(u.new || noUnit)}`))],
    ].filter(([, rows]) => c.known && rows.length);
    const refs = repRefs(c);
    if (!secs.length && !refs) return "";
    return `<div class="check-card"><div class="ch-title">${ic("alert")}<b>${th("replace.check.title")}</b></div>${secs.map(([title, rows]) => `<div class="ch-sec"><div class="ch-h">${th(title)}</div>${rows.join("")}</div>`).join("")}${refs ? `<div class="ch-sec"><div class="ch-h">${th("replace.check.refs")}</div><div class="t2">${th("replace.check.refs_text")}</div>${refs}</div>` : ""}</div>`;
  };
  // After Apply: which of the new device's readings came in since (see /api/replace/proof), polled for 10 minutes.
  const repPollProof = async (r) => {
    const p = r.proof;
    if (!p || state.replace !== r || !$("#replaceDlg").open) return;
    try { p.data = await api(`api/replace/proof?ieee=${encodeURIComponent(r.new)}&since=${encodeURIComponent(p.since)}`); } catch (err) { /* tried again below */ }
    if (state.replace !== r) return;
    renderReplace();
    const all = p.data && p.data.keys.length && p.data.heard === p.data.keys.length;
    if (!all && Date.now() - p.started < 600000) p.timer = setTimeout(() => repPollProof(r), 3000);
  };
  const repProofCard = (r) => {
    const d = r.proof?.data;
    if (!d?.keys?.length) return "";
    const rows = d.keys.map((k) => `<div class="ln"><span style="color:${k.at ? "var(--success)" : "var(--text-2)"}">${ic(k.at ? "check" : "refresh", k.at ? "s20" : "s20 spin")}</span><div class="text"><b class="mono">${esc(k.key)}</b><div class="t2">${k.at ? esc(`${k.value} · ${relTime(new Date(k.at * 1000).toISOString(), true)}`) : th("replace.proof.waiting")}</div></div></div>`).join("");
    return `<div class="proof-card"><div class="ch-title">${ic("heart-pulse")}<b>${th("replace.proof.title")}</b><span class="muted">${th("replace.proof.count", { n: d.heard, total: d.keys.length })}</span></div><div class="t2">${th("replace.proof.text")}</div><div class="carry">${rows}</div></div>`;
  };
  const repRecent = (d) => IEEE_RE.test(d.friendly_name || "") && (ago(d.first_seen) ?? Infinity) < 7 * 86400;
  const repCandidates = (old, all) => state.data.devices
    .filter((d) => d.ieee !== old.ieee && d.status !== "removed" && d.type !== "Coordinator" && (all || repRecent(d)))
    .sort((a, b) => (!!(b.model && b.model === old.model) - !!(a.model && a.model === old.model)) || ((b.instance === old.instance) - (a.instance === old.instance)) || (repRecent(b) - repRecent(a)) || String(b.first_seen || "").localeCompare(String(a.first_seen || "")));
  const repStatus = (d) => { const st = statusOf(d); return st === "removed" ? t("replace.removed", { when: relTime(d.removed_at, true) }) : st === "offline" ? t("replace.offline_since", { date: fmtDate(d.availability_since || d.last_seen, false) || t("history.unknown_lower") }) : t("replace.last_seen", { when: relTime(d.last_seen, true) }); };
  const repStepper = (n) => `<div class="stepper">${["replace.stepper.pick", "replace.stepper.carry", "replace.stepper.apply"].map((l, i) => `<span class="s ${i + 1 < n ? "done" : i + 1 === n ? "cur" : ""}"><i>${i + 1 < n ? ic("check") : i + 1}</i><span>${th(l)}</span></span>`).join("<hr>")}</div>`;
  const repBox = (d, sub, isNew) => `<div class="devbox ${isNew ? "new" : ""}">${stateIc(d)}<div><div class="t1">${esc(nameOf(d) || d.ieee)}</div><div class="t2">${esc(sub)}</div><div class="t2 mono">${esc(d.ieee)}</div></div></div>`;
  const repItems = (old, neu) => {
    const a = old.asset || {}, rec = old.battery_record, binds = repBindings(old);
    const sameNet = !neu || neu.instance === old.instance;
    const assetBits = [a.purchase_date ? t("replace.bought", { date: a.purchase_date.slice(0, 7) }) : "", a.shop, a.location, old.note ? t("replace.a_note") : "", old.photo ? t("photo.a_photo") : "", old.repairs?.length ? t("replace.a_repair_log") : ""].filter(Boolean);
    const bindNames = [...new Set(binds.map((b) => repBindLabel(old, b)))];
    const groups = repGroups(old);
    const setNames = [...new Set([...Object.keys(old.device_settings || {}), ...Object.keys(old.z2m_options || {})])].map((k) => k.replace(/_/g, " "));
    return [
      ["name", t("replace.step.name"), nameOf(old), t("replace.hint.name_ids"), !nameOf(old)],
      ["area", t("replace.step.area"), old.area, old.area ? "" : t("replace.hint.no_area"), !old.area],
      ["bindings", t("replace.step.bindings"), binds.length ? t("replace.bindings_value", { n: binds.length, names: `${bindNames.slice(0, 2).join(", ")}${bindNames.length > 2 ? "…" : ""}` }) : "", t(!sameNet ? "replace.hint.other_network" : binds.length ? "replace.hint.bindings" : "replace.hint.no_bindings"), !binds.length || !sameNet],
      ["groups", t("replace.step.groups"), groups.join(", "), t(!sameNet ? "replace.hint.groups_other_network" : groups.length ? "replace.hint.groups" : "replace.hint.no_groups"), !groups.length || !sameNet],
      ["settings", t("replace.step.settings"), setNames.length ? t("replace.settings_value", { n: setNames.length, names: `${setNames.slice(0, 3).join(", ")}${setNames.length > 3 ? "…" : ""}` }) : "", t(setNames.length ? "replace.hint.settings" : "replace.hint.no_settings"), !setNames.length],
      ["notes", t("replace.step.notes"), assetBits.join(", "), t(assetBits.length ? "replace.hint.notes" : "replace.hint.nothing"), !assetBits.length],
      ["battery", t("replace.step.battery"), rec?.type ? [rec.label || rec.type, rec.last_replaced ? t("replace.battery_replaced", { date: rec.last_replaced }) : ""].filter(Boolean).join(", ") : "", t("replace.hint.battery"), !old.battery_info || !Object.keys(old.battery_info).length],
      ["remove", t("replace.step.remove"), "", t(old.status === "removed" ? "replace.hint.already_gone" : canReplace(old) ? "replace.hint.remove" : "replace.hint.remove_working"), old.status === "removed"],
      ["rename_old", t("replace.step.rename_old"), nameOf(old) ? t("replace.old_name", { name: nameOf(old) }) : "", t("replace.hint.rename_old"), old.status === "removed" || !nameOf(old)],
    ];
  };
  // ------------------------------------------------------------ QR code
  // A small QR code encoder for the device labels: byte mode, error correction level M, versions 1 to 20
  // (up to 331 bytes), the mask with the lowest penalty. Follows the QR standard as laid out in
  // Project Nayuki's reference encoder (MIT). qrGrid(text) returns rows of booleans (true = dark), or
  // null when the text is too long.
  const qrGrid = (() => {
    const ECC = [0, 10, 16, 26, 18, 24, 16, 18, 22, 22, 26, 30, 22, 22, 24, 24, 28, 28, 26, 26, 26];
    const BLOCKS = [0, 1, 1, 1, 2, 2, 4, 4, 4, 5, 5, 5, 8, 9, 9, 10, 10, 11, 13, 14, 16];
    const rawModules = (v) => { let r = (16 * v + 128) * v + 64; if (v >= 2) { const n = Math.floor(v / 7) + 2; r -= (25 * n - 10) * n - 55; if (v >= 7) r -= 36; } return r; };
    const dataCodewords = (v) => Math.floor(rawModules(v) / 8) - ECC[v] * BLOCKS[v];
    const gfMul = (x, y) => { let z = 0; for (let i = 7; i >= 0; i--) { z = (z << 1) ^ ((z >>> 7) * 0x11d); z ^= ((y >>> i) & 1) * x; } return z & 0xff; };
    const rsDivisor = (deg) => {
      const r = new Array(deg).fill(0); r[deg - 1] = 1; let root = 1;
      for (let i = 0; i < deg; i++) { for (let j = 0; j < deg; j++) { r[j] = gfMul(r[j], root); if (j + 1 < deg) r[j] ^= r[j + 1]; } root = gfMul(root, 2); }
      return r;
    };
    const rsRemainder = (data, div) => {
      const r = new Array(div.length).fill(0);
      for (const b of data) { const f = b ^ r.shift(); r.push(0); div.forEach((d, i) => { r[i] ^= gfMul(d, f); }); }
      return r;
    };
    const alignPos = (v, size) => {
      if (v === 1) return [];
      const n = Math.floor(v / 7) + 2, step = Math.ceil((v * 4 + 4) / (n * 2 - 2)) * 2, out = [6];
      for (let p = size - 7; out.length < n; p -= step) out.splice(1, 0, p);
      return out;
    };
    const MASKS = [(x, y) => (x + y) % 2 === 0, (x, y) => y % 2 === 0, (x) => x % 3 === 0, (x, y) => (x + y) % 3 === 0,
      (x, y) => (Math.floor(x / 3) + Math.floor(y / 2)) % 2 === 0, (x, y) => ((x * y) % 2) + ((x * y) % 3) === 0,
      (x, y) => (((x * y) % 2) + ((x * y) % 3)) % 2 === 0, (x, y) => (((x + y) % 2) + ((x * y) % 3)) % 2 === 0];
    const penalty = (m) => {
      const n = m.length; let p = 0, dark = 0;
      const lines = [...m, ...m.map((_, x) => m.map((row) => row[x]))];
      const finder = [true, false, true, true, true, false, true];
      for (const line of lines) {
        let run = 1;
        for (let i = 1; i <= n; i++) { if (i < n && line[i] === line[i - 1]) run++; else { if (run >= 5) p += run - 2; run = 1; } }
        for (let i = 0; i + 7 <= n; i++) {
          if (!finder.every((v, k) => line[i + k] === v)) continue;
          const light = (a, b) => { for (let k = a; k < b; k++) if (k >= 0 && k < n && line[k]) return false; return true; };
          if (light(i - 4, i) || light(i + 7, i + 11)) p += 40;
        }
      }
      for (let y = 0; y < n; y++) for (let x = 0; x < n; x++) {
        if (m[y][x]) dark++;
        if (x < n - 1 && y < n - 1 && m[y][x] === m[y][x + 1] && m[y][x] === m[y + 1][x] && m[y][x] === m[y + 1][x + 1]) p += 3;
      }
      return p + (Math.ceil(Math.abs(dark * 20 - n * n * 10) / (n * n)) - 1) * 10;
    };
    return (text) => {
      const bytes = [...new TextEncoder().encode(text)];
      let v = 1;
      while (v <= 20 && 4 + (v < 10 ? 8 : 16) + bytes.length * 8 > dataCodewords(v) * 8) v++;
      if (v > 20) return null;
      // Data bits: byte mode, length, the bytes, terminator, then pad bytes.
      const bits = [];
      const put = (val, len) => { for (let i = len - 1; i >= 0; i--) bits.push((val >>> i) & 1); };
      put(4, 4); put(bytes.length, v < 10 ? 8 : 16); bytes.forEach((b) => put(b, 8));
      const cap = dataCodewords(v) * 8;
      put(0, Math.min(4, cap - bits.length)); put(0, (8 - (bits.length % 8)) % 8);
      for (let pad = 0xec; bits.length < cap; pad ^= 0xec ^ 0x11) put(pad, 8);
      const data = []; for (let i = 0; i < bits.length; i += 8) data.push(parseInt(bits.slice(i, i + 8).join(""), 2));
      // Split into blocks, add error correction, interleave.
      const nb = BLOCKS[v], eccLen = ECC[v], raw = Math.floor(rawModules(v) / 8), short = nb - (raw % nb), shortLen = Math.floor(raw / nb);
      const div = rsDivisor(eccLen), blocks = [];
      for (let i = 0, k = 0; i < nb; i++) {
        const dat = data.slice(k, k + shortLen - eccLen + (i < short ? 0 : 1)); k += dat.length;
        const ecc = rsRemainder(dat, div);
        if (i < short) dat.push(0);
        blocks.push(dat.concat(ecc));
      }
      const words = [];
      for (let i = 0; i < blocks[0].length; i++) blocks.forEach((b, j) => { if (i !== shortLen - eccLen || j >= short) words.push(b[i]); });
      // Function patterns.
      const size = v * 4 + 17;
      const mod = Array.from({ length: size }, () => new Array(size).fill(false));
      const fn = Array.from({ length: size }, () => new Array(size).fill(false));
      const set = (x, y, dark) => { mod[y][x] = dark; fn[y][x] = true; };
      for (let i = 0; i < size; i++) { set(6, i, i % 2 === 0); set(i, 6, i % 2 === 0); }
      for (const [cx, cy] of [[3, 3], [size - 4, 3], [3, size - 4]]) for (let dy = -4; dy <= 4; dy++) for (let dx = -4; dx <= 4; dx++) {
        const d = Math.max(Math.abs(dx), Math.abs(dy)), x = cx + dx, y = cy + dy;
        if (x >= 0 && x < size && y >= 0 && y < size) set(x, y, d !== 2 && d !== 4);
      }
      const al = alignPos(v, size);
      al.forEach((ax, i) => al.forEach((ay, j) => {
        if ((i === 0 && j === 0) || (i === 0 && j === al.length - 1) || (i === al.length - 1 && j === 0)) return;
        for (let dy = -2; dy <= 2; dy++) for (let dx = -2; dx <= 2; dx++) set(ax + dx, ay + dy, Math.max(Math.abs(dx), Math.abs(dy)) !== 1);
      }));
      const format = (mask) => {
        const d = mask; let r = d; for (let i = 0; i < 10; i++) r = (r << 1) ^ ((r >>> 9) * 0x537);
        const b = ((d << 10) | r) ^ 0x5412, bit = (i) => ((b >>> i) & 1) === 1;
        for (let i = 0; i <= 5; i++) set(8, i, bit(i));
        set(8, 7, bit(6)); set(8, 8, bit(7)); set(7, 8, bit(8));
        for (let i = 9; i < 15; i++) set(14 - i, 8, bit(i));
        for (let i = 0; i < 8; i++) set(size - 1 - i, 8, bit(i));
        for (let i = 8; i < 15; i++) set(8, size - 15 + i, bit(i));
        set(8, size - 8, true);
      };
      format(0);
      if (v >= 7) {
        let r = v; for (let i = 0; i < 12; i++) r = (r << 1) ^ ((r >>> 11) * 0x1f25);
        const b = (v << 12) | r;
        for (let i = 0; i < 18; i++) { const dark = ((b >>> i) & 1) === 1, a = size - 11 + (i % 3), c = Math.floor(i / 3); set(a, c, dark); set(c, a, dark); }
      }
      // Codewords in the zigzag order.
      let i = 0;
      for (let right = size - 1; right >= 1; right -= 2) {
        if (right === 6) right = 5;
        for (let vert = 0; vert < size; vert++) for (let j = 0; j < 2; j++) {
          const x = right - j, y = ((right + 1) & 2) === 0 ? size - 1 - vert : vert;
          if (!fn[y][x] && i < words.length * 8) { mod[y][x] = ((words[i >>> 3] >>> (7 - (i & 7))) & 1) === 1; i++; }
        }
      }
      // Try each mask, keep the one with the lowest penalty.
      let best = null, bestScore = Infinity;
      MASKS.forEach((f, mask) => {
        const grid = mod.map((row, y) => row.map((dark, x) => (fn[y][x] ? dark : dark !== f(x, y))));
        const save = mod.map((row) => [...row]);
        mod.forEach((row, y) => row.forEach((_, x) => { mod[y][x] = grid[y][x]; }));
        format(mask);
        const score = penalty(mod);
        if (score < bestScore) { bestScore = score; best = mod.map((row) => [...row]); }
        save.forEach((row, y) => row.forEach((dark, x) => { mod[y][x] = dark; }));
      });
      return best;
    };
  })();
  // The grid as an SVG with the 4-module quiet zone, black on white whatever the theme.
  const qrSvg = (text) => {
    const g = qrGrid(text);
    if (!g) return "";
    const n = g.length + 8;
    const d = g.flatMap((row, y) => row.map((dark, x) => (dark ? `M${x + 4} ${y + 4}h1v1h-1z` : ""))).join("");
    return `<svg class="qr" viewBox="0 0 ${n} ${n}" shape-rendering="crispEdges" role="img" aria-label="${esc(t("labels.qr", { url: text }))}"><rect width="${n}" height="${n}" fill="#fff"/><path d="${d}" fill="#000"/></svg>`;
  };

  // ------------------------------------------------------------ print labels
  // One sticker per ticked device: name, IEEE, battery, install date and a QR code that opens the
  // device in this app. The link is Home Assistant's own page for the app (/app/<slug>/<ieee>, the
  // same deep link the cards use); opened outside Home Assistant's sidebar, it falls back to this
  // page's address plus #<ieee>, which only works while that ingress session lasts.
  MDI.printer = "M18,3H6V7H18M19,12A1,1 0 0,1 18,11A1,1 0 0,1 19,10A1,1 0 0,1 20,11A1,1 0 0,1 19,12M16,19H8V14H16M19,8H5A3,3 0 0,0 2,11V17H6V21H18V17H22V11A3,3 0 0,0 19,8Z";
  const LABEL_PRESETS = { avery: 65, tape: 1 };
  const deviceLink = (ieee) => {
    try {
      const top = window.parent.location;
      const m = window.parent !== window && top.pathname.match(/^\/app\/[a-z0-9_]+/i);
      if (m) return { url: `${top.origin}${m[0]}/${ieee}`, stable: true };
    } catch (e) { /* not inside Home Assistant */ }
    return { url: `${location.origin}${location.pathname}#${ieee}`, stable: false };
  };
  const labelHtml = (d) => {
    const bat = d.battery_record?.type ? t("labels.battery", { type: d.battery_record.type, n: d.battery_record.quantity || 1 }) : "";
    const since = d.first_seen ? t("labels.installed", { date: intl((l) => new Date(d.first_seen).toLocaleDateString(l, { dateStyle: "short" })) }) : "";
    return `<div class="lbl">${qrSvg(deviceLink(d.ieee).url)}<div class="lbl-t"><b>${esc(nameOf(d) || d.ieee)}</b><span translate="no" class="mono">${esc(d.ieee)}</span>${bat ? `<span>${esc(bat)}</span>` : ""}${since ? `<span>${esc(since)}</span>` : ""}</div></div>`;
  };
  const renderLabels = () => {
    const dlg = $("#labelsDlg"), L = state.labels;
    if (!L) return;
    const devs = pickedList().map((ieee) => state.byIeee.get(ieee));
    const link = deviceLink(devs[0]?.ieee || "0x");
    dlg.innerHTML = `
      <div class="more-head"><button class="icon-btn" data-act="labels-close" aria-label="${esc(t("common.close"))}">${ic("close")}</button><div class="titles"><h2 id="labelsTitle">${th("labels.title")}</h2><small>${th("labels.n", { n: devs.length })}</small></div></div>
      <div class="more-body">
        <div class="lbl-opts"><label>${th("labels.sheet")}<select class="field" id="lblPreset">${Object.keys(LABEL_PRESETS).map((k) => `<option value="${k}" ${L.preset === k ? "selected" : ""}>${th(`labels.preset_${k}`)}</option>`).join("")}</select></label>
          ${L.preset === "avery" ? `<label>${th("labels.start")}<input class="field num" id="lblStart" type="number" min="1" max="65" step="1" inputmode="numeric" value="${L.start}"></label>` : ""}</div>
        <div class="labels">${devs.map(labelHtml).join("")}</div>
        <div class="lbl-link">${th(link.stable ? "labels.link" : "labels.link_session")}</div>
      </div>
      <div class="rep-foot"><button class="btn" data-act="labels-close">${th("common.cancel")}</button><button class="btn filled" data-act="labels-print" ${devs.length ? "" : "disabled"}>${ic("printer", "s18")}${th("labels.print", { n: devs.length })}</button></div>`;
  };
  const printLabels = () => {
    const L = state.labels, per = LABEL_PRESETS[L.preset];
    const cells = [...Array(L.preset === "avery" ? L.start - 1 : 0).fill('<div class="lbl"></div>'), ...pickedList().map((ieee) => labelHtml(state.byIeee.get(ieee)))];
    const sheets = [];
    for (let i = 0; i < cells.length; i += per) sheets.push(`<div class="sheet">${cells.slice(i, i + per).join("")}</div>`);
    printOut({ cls: L.preset, html: sheets.join(""), page: `size: ${L.preset === "avery" ? "A4" : "62mm 29mm"}; margin: 0;` });
  };
  SEL_ACTIONS.push(["labels-open", "labels.button", "printer", (n) => n > 0]);
  Object.assign(actions, {
    "labels-open"() { state.labels = { preset: store.get("z2mt.labels") === "tape" ? "tape" : "avery", start: 1 }; renderLabels(); $("#labelsDlg").showModal(); },
    "labels-close"() { $("#labelsDlg").close(); },
    "labels-print"() { printLabels(); },
  });
  $("#labelsDlg").addEventListener("close", () => { state.labels = null; });
  $("#labelsDlg").addEventListener("change", (e) => {
    const L = state.labels;
    if (!L) return;
    if (e.target.id === "lblPreset") { L.preset = e.target.value; store.set("z2mt.labels", L.preset); renderLabels(); $("#lblPreset")?.focus(); }
    if (e.target.id === "lblStart") { const n = Math.round(Number(e.target.value)); L.start = n >= 1 && n <= 65 ? n : 1; e.target.value = L.start; }
  });

  const renderReplace = () => {
    const dlg = $("#replaceDlg"), r = state.replace;
    const old = r && state.byIeee.get(r.old);
    if (!old) { if (dlg.open) dlg.close(); return; }
    const neu = r.new ? state.byIeee.get(r.new) : null;
    const oldName = nameOf(old) || old.ieee;
    let body = "", foot = "";
    if (r.step === 1) {
      const list = repCandidates(old, r.showAll);
      if (r.new && !list.some((d) => d.ieee === r.new)) r.new = null;
      const spare = spareOf(spareModelOf(old));
      body = `<p class="rep-intro">${th("replace.intro", { name: esc(oldName) })}</p>${repStepper(1)}
        ${spare ? `<div class="card-content">${th("replace.spare", { n: spare, model: esc(spareRow(spareModelOf(old)).model) })}</div>` : ""}
        ${list.length ? `<div class="picks" role="radiogroup" aria-label="${esc(t("replace.new_device"))}">${list.map((d) => `<label class="pick"><input type="radio" name="repNew" value="${esc(d.ieee)}" ${d.ieee === r.new ? "checked" : ""}>${stateIc(d)}<div class="text"><div class="t1">${esc(nameOf(d) || d.ieee)}</div><div class="t2">${esc([deviceLine(d) || t("replace.unknown_model"), d.first_seen ? t("replace.joined", { when: relTime(d.first_seen, true) }) : "", d.instance !== old.instance ? t("net.network", { name: netLabel(d.instance) }) : ""].filter(Boolean).join(" · "))}</div></div>${d.model && d.model === old.model ? `<span class="tag">${th("replace.same_model")}</span>` : ""}</label>`).join("")}</div>`
          : `<div class="card-content muted">${th(r.showAll ? "replace.no_others" : "replace.no_new")}</div>${r.showAll ? "" : `<div class="more-actions"><button class="btn outlined" data-act="pair">${ic("plus", "s18")}${th("replace.pair")}</button></div>`}`}`;
      foot = `<label class="opt"><input type="checkbox" id="repAll" ${r.showAll ? "checked" : ""}>${th("replace.show_all")}</label><button class="btn" data-act="rep-close">${th("common.cancel")}</button><button class="btn filled" data-act="rep-next" ${r.new ? "" : "disabled"}>${th("replace.next")}</button>`;
    } else if (r.step === 2) {
      const items = repItems(old, neu);
      const clash = r.carry.name && nameOf(old) && old.status !== "removed" && !r.carry.remove && !r.carry.rename_old;
      body = `<p class="rep-intro">${th("replace.choose", { name: esc(oldName) })}</p>${repStepper(2)}
        <div class="swap">${repBox(old, [deviceLine(old), repStatus(old)].filter(Boolean).join(" · "), false)}${ic("swap-horizontal")}${repBox(neu, [deviceLine(neu), neu.first_seen ? t("replace.joined", { when: relTime(neu.first_seen, true) }) : ""].filter(Boolean).join(" · "), true)}</div>
        <div class="carry">${items.map(([k, title, value, hint, dis]) => `<label class="ln ${dis ? "dis" : ""} ${k === "remove" && !dis ? "danger" : ""}"><input type="checkbox" data-carry="${k}" ${r.carry[k] && !dis ? "checked" : ""} ${dis ? "disabled" : ""}><div class="text"><b>${esc(title)}</b>${value ? ` <span class="muted">${esc(value)}</span>` : ""}${hint ? `<div class="t2">${esc(hint)}</div>` : ""}</div></label>`).join("")}</div>
        ${clash ? `<div class="alerts"><div class="alert" style="--a:var(--warning)">${ic("alert")}<div class="body">${th("replace.clash", { name: esc(oldName) })}</div></div></div>` : ""}
        ${neu && (old.model || "") !== (neu.model || "") ? `<div class="alerts"><div class="alert" style="--a:var(--info)">${ic("information-outline")}<div class="body">${th("replace.other_model", { old: esc(old.model || t("replace.unknown_model")), new: esc(neu.model || t("replace.unknown_model")) })}</div></div></div>` : ""}
        ${repCheckCard(r)}
        <div class="card-content muted" style="font-size:13px">${th("replace.linked_note")}</div>`;
      foot = `<button class="btn" data-act="rep-back">${th("replace.back")}</button><button class="btn filled" data-act="rep-next">${th("replace.next")}</button>`;
    } else {
      const items = repItems(old, neu).filter(([k, , , , dis]) => r.carry[k] && !dis);
      const bat = neu && (neu.power_source === "Battery" || typeof neu.battery === "number");
      if (r.busy) {
        body = `${repStepper(3)}<div class="more-hero"><span class="state-ic" style="color:var(--primary)">${ic("refresh")}</span><div class="big">${th("replace.applying")}</div><div class="sub">${th("replace.applying_text")}</div></div>`;
      } else if (r.result) {
        const steps = r.result.steps || [];
        const ok = r.result.ok;
        body = `${repStepper(4)}<div class="more-hero"><span class="state-ic" style="color:${ok ? "var(--success)" : "var(--warning)"}">${ic(ok ? "check" : "alert")}</span><div class="big">${th(ok ? "replace.done" : "replace.partly")}</div><div class="sub">${ok ? th("replace.done_text", { new: esc(nameOf(neu) || neu.ieee), old: esc(oldName) }) : th("replace.partly_text")}</div></div>
          ${repRefs(r.check?.res) ? `<div class="check-card"><div class="ch-title">${ic("alert")}<b>${th("replace.check.refs")}</b></div><div class="ch-sec"><div class="t2">${th("replace.check.refs_after")}</div>${repRefs(r.check.res)}</div></div>` : ""}
          <div class="carry rep-steps">${steps.map((s) => `<div class="ln"><span style="color:${s.ok ? "var(--success)" : "var(--error)"}">${ic(s.ok ? "check" : "alert-circle", "s20")}</span><div class="text"><b>${esc(tx(`replace.step.${s.key}`, null, s.label))}</b>${s.detail ? `<div class="t2">${esc(s.detail)}</div>` : ""}</div></div>`).join("")}</div>${repProofCard(r)}`;
        foot = `<button class="btn" data-act="rep-close">${th("common.done")}</button><button class="btn filled" data-act="rep-open" data-ieee="${esc(r.new)}">${th("replace.open_new")}</button>`;
      } else {
        body = `<p class="rep-intro">${th("replace.ready", { old: esc(oldName), new: esc(nameOf(neu) || neu.ieee) })}</p>${repStepper(3)}
          <div class="carry rep-steps">${items.length ? items.map(([k, title, value, hint]) => k === "remove" ? `<div class="ln danger"><span>${ic("delete", "s20")}</span><div class="text"><b>${esc(title)}</b><div class="t2">${esc(hint)}</div></div></div>` : `<div class="ln"><span class="muted">${ic("check", "s20")}</span><div class="text"><b>${esc(title)}</b>${value ? ` <span class="muted">${esc(value)}</span>` : ""}</div></div>`).join("") : ""}<div class="ln"><span class="muted">${ic("link-variant", "s20")}</span><div class="text"><b>${th("replace.step.link")}</b></div></div></div>
          ${items.some(([k]) => k === "name") && !items.some(([k]) => k === "remove" || k === "rename_old") && old.status !== "removed" ? `<div class="alerts"><div class="alert" style="--a:var(--warning)">${ic("alert")}<div class="body">${th("replace.clash", { name: esc(oldName) })}</div></div></div>` : ""}
          ${bat && items.some(([k]) => k === "bindings" || k === "settings") ? `<div class="alerts"><div class="alert" style="--a:var(--warning)">${ic("alert")}<div class="body">${th("replace.battery_warn", { name: esc(nameOf(neu) || t("replace.the_new_device")) })}</div></div></div>` : ""}`;
        const removing = items.some(([k]) => k === "remove");
        foot = `<button class="btn" data-act="rep-back">${th("replace.back")}</button><button class="btn filled ${removing ? "danger" : ""}" data-act="rep-apply">${ic(removing ? "delete" : "swap-horizontal", "s18")}${th(removing ? "replace.apply_remove" : "replace.apply")}</button>`;
      }
    }
    const scroll = dlg.querySelector(".more-body")?.scrollTop || 0;
    dlg.innerHTML = `
      <div class="more-head"><button class="icon-btn" data-act="rep-close" aria-label="${esc(t("common.close"))}">${ic("close")}</button><div class="titles"><h2 id="repTitle">${th("replace.title", { name: esc(oldName) })}</h2><small>${esc([deviceLine(old), t("net.network", { name: netLabel(old.instance) })].filter(Boolean).join(" · "))}</small></div></div>
      <div class="more-body">${body}</div>${foot ? `<div class="rep-foot">${foot}</div>` : ""}`;
    dlg.querySelector(".more-body").scrollTop = r.step === 1 ? scroll : 0;
  };
  // What-if buttons on the map and the device panel (helpers next to the map code).
  Object.assign(actions, {
    // Scan after a change: open the comparison between that scan and the one before it.
    async "scan-change"(b) {
      const bt = b.dataset.net, a = state.data.networkmap?.[bt]?.after_change;
      if (!a?.before || !(await needPart("network"))) return;
      delete MAP.hist[bt];
      await loadScanHistory(bt);
      const hist = MAP.hist[bt] || [];
      if (!hist.some((x) => x.at === a.at) || !hist.some((x) => x.at === a.before)) { snack(t("scanchange.gone"), 4000); return; }
      MAP.scanSel[bt] = hist[hist.length - 1].at === a.at ? null : a.at;
      MAP.cmpSel[bt] = a.before;
      pbClose(bt);
      delete MAP.whatif[bt];
      delete (MAP.pos || {})[bt];
      renderMap(true);
      $(`.map-card[data-net="${CSS.escape(bt)}"] .sub-h`)?.scrollIntoView({ block: "center", behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
    },
    async whatif(b) {
      const ieee = b.dataset.ieee, bt = b.dataset.net || state.byIeee.get(ieee)?.instance;
      if (!ieee || !bt || !(await needPart("network"))) return;
      const job = { ieee, busy: true };
      MAP.whatif[bt] = job;
      const played = pbClose(bt), older = played || MAP.scanSel[bt] || MAP.cmpSel[bt];
      if (older) { MAP.scanSel[bt] = null; MAP.cmpSel[bt] = null; delete (MAP.pos || {})[bt]; }
      const other = multiNet() && pickedNet() !== bt;
      if (other) state.net = bt;
      if (!onMap()) { if ($("#more").open || (usePage() && state.open)) closeDevice(); go("network/map"); }
      else if (older || other) renderMap(true);
      updateWhatIf(bt, true);
      let next;
      try { next = { ieee, res: await api(`api/whatif?net=${encodeURIComponent(bt)}&ieee=${encodeURIComponent(ieee)}`) }; }
      catch (err) { next = { ieee, err: err.message }; }
      if (MAP.whatif[bt] !== job) return;
      MAP.whatif[bt] = next;
      updateWhatIf(bt, true);
    },
    "whatif-clear"(b) { delete MAP.whatif[b.dataset.net]; updateWhatIf(b.dataset.net); },
  });
  Object.assign(actions, {
    replace(b) {
      const old = state.byIeee.get(b.dataset.ieee || state.open);
      if (!old) return;
      const items = repItems(old, null);
      // Zigbee2MQTT won't let two devices share a name, so the old device either goes or is renamed "<name> (old)".
      // Removing can't be undone: it starts ticked for a dead (offline) device or a working one swapped on purpose.
      // A silent or ghost device may still work, so it's renamed instead.
      const removeIt = statusOf(old) === "offline" || !canReplace(old);
      const carry = Object.fromEntries(items.map(([k, , , , dis]) => [k, !dis && k !== "battery" && (k === "remove" ? removeIt : k === "rename_old" ? !removeIt : true)]));
      state.replace = { old: old.ieee, step: 1, new: null, showAll: false, carry, result: null, busy: false };
      if (!repCandidates(old, false).length) state.replace.showAll = repCandidates(old, true).some((d) => d.model && d.model === old.model);
      // From a suggestion: the new device is already known, so start at what carries over.
      const picked = b.dataset.new && state.byIeee.get(b.dataset.new);
      if (picked && repCandidates(old, true).some((d) => d.ieee === picked.ieee)) {
        Object.assign(state.replace, { new: picked.ieee, step: 2, showAll: !repCandidates(old, false).some((d) => d.ieee === picked.ieee) });
        repLoadCheck(state.replace);
      }
      renderReplace();
      const dlg = $("#replaceDlg"); if (!dlg.open) dlg.showModal();
    },
    "rep-close"() { $("#replaceDlg").close(); },
    async "rep-dismiss"(b) {
      try { await api("api/replace/dismiss", { old: b.dataset.old, new: b.dataset.new }); snack(t("replace.dismissed")); load(); } catch (err) { snack(err.message, 4000); }
    },
    "rep-back"() { const r = state.replace; if (r && r.step > 1 && !r.busy) { r.step -= 1; renderReplace(); } },
    "rep-next"() { const r = state.replace; if (!r || (r.step === 1 && !r.new)) return; r.step = Math.min(3, r.step + 1); renderReplace(); if (r.step === 2) repLoadCheck(r); },
    "open-notes"(b) { state.moreTab = "asset"; openDevice(b.dataset.ieee, "asset"); },
    // Open a device at one tab. On the full page the Overview holds some tabs as cards: scroll to that card.
    "open-tab"(b) { const tab = b.dataset.tab; if (EXPERT_TABS.has(tab)) UI.expert = b.dataset.ieee; if (state.open === b.dataset.ieee && usePage() && OVERVIEW_TABS.includes(tab)) { state.moreTab = "overview"; state.pageJump = tab; renderMore(true); return; } state.moreTab = tab; openDevice(b.dataset.ieee, tab); },
    // A headline strip tile: the matching card on the full page, the matching tab in the pane or sheet.
    // A tile with no card (Reports) opens its tab in every layout.
    "strip-jump"(b) {
      const { sec, tab } = b.dataset;
      if (sec && usePage()) { state.moreTab = "overview"; state.pageJump = sec; } else state.moreTab = tab;
      HEAT.jump = !sec;
      renderMore(true);
      if (!sec) drawHeat();
    },
    "heat-pick": pickHeat,
    "open-history"(b) { state.moreTab = "history"; openDevice(b.dataset.ieee, "history"); },
    mode(b) { return setMode(b.dataset.mode); },
    "mode-toggle"() { return setMode(isSimple() ? "advanced" : "simple"); },
    "dev-expert"(b) { UI.expert = b.dataset.ieee; renderMore(true); },
    // Simple mode leaves the reporting settings out: a button that asks for them shows them on this device.
    "open-reporting"(b) { UI.expert = b.dataset.ieee; if (state.open === b.dataset.ieee && usePage()) { state.moreTab = "overview"; state.pageJump = "reporting"; renderMore(true); return; } const tab = usePage() ? "reporting" : "health"; state.moreTab = tab; openDevice(b.dataset.ieee, tab); },
    "open-health"(b) { state.moreTab = "health"; openDevice(b.dataset.ieee, "health"); },
    "rep-open"(b) { $("#replaceDlg").close(); openDevice(b.dataset.ieee, "history"); },
    async "rep-apply"() {
      const r = state.replace; if (!r || r.busy) return;
      r.busy = true; renderReplace();
      const carry = Object.fromEntries(repItems(state.byIeee.get(r.old), state.byIeee.get(r.new)).map(([k, , , , dis]) => [k, !!r.carry[k] && !dis]));
      try { r.result = await api("api/replace", { old: r.old, new: r.new, carry }); if (r.result?.started) r.proof = { since: r.result.started, started: Date.now(), data: null }; }
      catch (err) { r.result = { ok: false, steps: [{ key: "replace", label: t("replace.step.replace"), ok: false, detail: err.message }] }; }
      r.busy = false;
      await load();
      if (state.replace === r) { renderReplace(); repPollProof(r); }
    },
  });
  $("#replaceDlg").addEventListener("close", () => { clearTimeout(state.replace?.proof?.timer); state.replace = null; });

