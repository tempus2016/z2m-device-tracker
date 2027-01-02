// Shepherd sidebar script (devsettings): putting a device's settings back and copying them to others. Loaded on demand (lazy.js).
// Plain scripts with no build step: they share one global scope and index.html loads them in order.
"use strict";
  // ------------------------------------------------------------ settings that changed by themselves
  // The rows are drawn by settingsBody (device.js). The app sends the values and says what the device answered
  // (tracker_settings.py): "done" and "same" are settings it has now, "waiting" ones it hasn't confirmed,
  // "failed" ones Zigbee2MQTT (2.15 and newer) says it couldn't set, each with the reason.
  const dsDrift = (ieee, key) => (state.byIeee.get(ieee)?.settings_drift || []).filter((r) => !key || r.key === key);
  const dsFailed = (failed) => {
    const by = new Map();
    for (const [k, why] of Object.entries(failed || {})) by.set(why, [...(by.get(why) || []), setName(k)]);
    return [...by].map(([why, names]) => t("devset.r.failed", { names: listOf(names), why }));
  };
  const dsOutcome = (r) => {
    if (r.error) return t("devset.r.error", { error: r.error });
    const ok = r.done.length + r.same.length;
    return [ok ? t("devset.r.done", { n: ok }) : "", r.waiting.length ? t(r.sleepy ? "devset.r.sleepy" : "devset.r.waiting", { names: listOf(r.waiting.map(setName)) }) : "",
      ...dsFailed(r.failed),
      r.left_out.length ? t("devset.r.left_out", { names: listOf(r.left_out.map(setName)) }) : ""].filter(Boolean).join(" ");
  };
  const dsRestore = async (ieee, key) => {
    const rows = dsDrift(ieee, key).filter((r) => !r.blocked), name = nameOf(state.byIeee.get(ieee)) || ieee;
    if (!rows.length) return;
    const ok = await confirmDialog({ title: t("devset.restore_title", { name }), ok: t("devset.restore"), filled: true,
      html: `<p>${th("devset.restore_text")}</p><ul class="ds-list">${rows.map((r) => `<li>${esc(setName(r.key))}: ${esc(setValue(r.now))} → <b>${esc(setValue(r.was))}</b></li>`).join("")}</ul>` });
    if (!ok) return;
    snack(t("devset.sending"), 60000);
    try { const r = (await api("api/device_settings/restore", { ieee, keys: rows.map((x) => x.key) })).results[0]; snack(dsOutcome(r), r.error || r.waiting.length || dsFailed(r.failed).length ? ERR_MS : 4000); }
    catch (err) { snack(err.message, ERR_MS); }
    load();
  };
  const dsKeep = async (ieee, key) => {
    const keys = dsDrift(ieee, key).map((r) => r.key);
    if (!keys.length) return;
    try { await api("api/device_settings/keep", { ieee, keys }); snack(t("devset.kept", { n: keys.length })); }
    catch (err) { snack(err.message, ERR_MS); }
    load();
  };
  const dsCheck = async (ieee) => {
    snack(t("devset.asking"), 30000);
    try {
      const r = await api("api/device_settings/check", { ieee });
      // Only Zigbee2MQTT 2.15 and newer says what came of it ("answered").
      if (r.answered === undefined) snack(t(r.sleepy ? "devset.asked_sleepy" : "devset.asked"), 5000);
      else if (!r.answered) snack(t(r.sleepy ? "devset.no_answer_sleepy" : "devset.no_answer"), ERR_MS);
      else { const not = dsFailed(r.failed); snack(not.length ? [t("devset.answered_part"), ...not].join(" ") : t("devset.answered"), not.length ? ERR_MS : 4000); }
      setTimeout(load, r.answered === undefined ? 4000 : 500);
    }
    catch (err) { snack(err.message, ERR_MS); }
  };
  // ------------------------------------------------------------ copy settings to devices of the same model
  // state.devset: {ieee, data (api/device_settings), keys and targets ticked, results}. The table of what changes
  // is made from the values the app last heard from each device.
  const dsJobs = () => {
    const s = state.devset;
    return s.data.targets.filter((x) => s.targets.has(x.ieee)).map((x) => ({ ...x, change: [...s.keys].filter((k) => k in x.values && x.values[k] !== s.data.settings[k]) }));
  };
  const dsCount = () => dsJobs().reduce((n, x) => n + x.change.length, 0);
  const dsPreview = () => {
    const s = state.devset, jobs = dsJobs();
    if (!jobs.length || !s.keys.size) return `<p class="tnote">${th("devset.pick_both")}</p>`;
    return jobs.map((x) => `<div class="rp-diff">${ic(x.change.length ? "tune" : "check", "s18")}<div class="text"><b>${esc(x.name)}</b>${x.sleepy ? ` · ${th("devset.battery")}` : ""}<br>${x.change.length
      ? x.change.map((k) => `${esc(setName(k))}: ${x.values[k] === null ? th("common.unknown") : esc(setValue(x.values[k]))} → <b>${esc(setValue(s.data.settings[k]))}</b>`).join("<br>") : th("devset.same_already")}</div></div>`).join("");
  };
  const renderDevset = () => {
    const s = state.devset, dlg = $("#devsetDlg");
    if (!s) return;
    const name = nameOf(state.byIeee.get(s.ieee)) || s.ieee;
    let body = `<div class="card-content muted" role="status">${th("common.loading")}</div>`, foot = "";
    if (s.error) body = `<div class="alerts"><div class="alert" style="--a: var(--error)" role="alert">${ic("alert-circle")}<div class="body">${esc(s.error)}</div></div></div>`;
    else if (s.results) body = `<div class="sub-h" id="dsResults" tabindex="-1">${th("devset.results")}</div>${s.results.map((r) => `<div class="rp-diff">${ic(r.error || dsFailed(r.failed).length ? "alert-circle" : r.waiting.length ? "history" : "check", "s18")}<div class="text"><b>${esc(s.data.targets.find((x) => x.ieee === r.ieee)?.name || r.ieee)}</b><br>${esc(dsOutcome(r))}</div></div>`).join("")}`;
    else if (s.data) {
      const keys = Object.keys(s.data.settings), off = s.busy ? "disabled" : "";
      const setRow = (k) => `<label class="rp-check"><input type="checkbox" data-dskey="${esc(k)}" ${s.keys.has(k) ? "checked" : ""} ${off}><span>${esc(setName(k))} <span class="muted">${esc(setValue(s.data.settings[k]))}</span></span></label>`;
      const devRow = (x) => `<label class="rp-check"><input type="checkbox" data-dsto="${esc(x.ieee)}" ${s.targets.has(x.ieee) ? "checked" : ""} ${x.refused ? "disabled" : off}><span>${esc(x.name)} <span class="muted">${esc([x.area, x.refused].filter(Boolean).join(" · "))}</span></span></label>`;
      const left = s.data.left_out.length ? `<p class="tnote">${th("devset.left_out", { names: listOf(s.data.left_out.map((x) => setName(x.key))) })}</p>` : "";
      body = `<p class="tnote rp-intro">${th("devset.copy_intro", { name })}</p>
        <div class="sub-h">${th("devset.which")}</div>${keys.map(setRow).join("") || `<p class="tnote">${th("devset.none_to_copy")}</p>`}${left}
        <div class="sub-h">${th("devset.to")}</div>${s.data.targets.map(devRow).join("") || `<p class="tnote">${th("devset.no_targets")}</p>`}
        <div class="sub-h">${th("devset.changes")}</div><div id="dsPreview">${dsPreview()}</div>`;
      foot = `<button class="btn filled" data-act="devset-send" id="dsSend">${th("devset.send")}</button>`;
    }
    dlg.innerHTML = `
      <div class="more-head"><button class="icon-btn" data-act="devset-close" aria-label="${esc(t("common.close"))}">${ic("close")}</button><div class="titles"><h2 id="dsTitle">${th("devset.copy_title")}</h2></div></div>
      <div class="more-body">${body}</div>
      <div class="rep-foot"><button class="btn" data-act="devset-close">${th("common.close")}</button>${foot}</div>`;
    dsButton();
  };
  const dsButton = () => {
    const b = $("#dsSend"), s = state.devset;
    if (!b || !s) return;
    b.disabled = s.busy || !dsCount();
    b.textContent = t(s.busy ? "devset.sending" : "devset.send");
  };
  Object.assign(actions, {
    "devset-restore"(b) { return dsRestore(b.dataset.ieee, b.dataset.key); },
    "devset-keep"(b) { return dsKeep(b.dataset.ieee, b.dataset.key); },
    "devset-check"(b) { return dsCheck(b.dataset.ieee); },
    async "devset-copy"(b) {
      const dlg = $("#devsetDlg"), s = { ieee: b.dataset.ieee, data: null, keys: new Set(), targets: new Set(), results: null, error: null, busy: false };
      if (dlg.open) return;
      state.devset = s;
      renderDevset();
      dlg.showModal();
      try { s.data = await api(`api/device_settings?ieee=${encodeURIComponent(s.ieee)}`); }
      catch (err) { s.error = err.message; }
      if (state.devset === s) renderDevset();
    },
    "devset-close"() { $("#devsetDlg").close(); },
    async "devset-send"() {
      const s = state.devset, jobs = dsJobs();
      if (!s || s.busy || !dsCount()) return;
      s.busy = true; renderDevset();
      try { s.results = (await api("api/device_settings/copy", { ieee: s.ieee, keys: [...s.keys], targets: jobs.map((x) => x.ieee) })).results; }
      catch (err) { s.error = err.message; }
      s.busy = false;
      if (state.devset === s) { renderDevset(); $("#dsResults")?.focus(); }
      load();
    },
  });
  $("#devsetDlg").addEventListener("change", (e) => {
    const s = state.devset, { dskey, dsto } = e.target.dataset;
    if (!s || s.busy || !(dskey || dsto)) return;
    const set = dskey ? s.keys : s.targets, id = dskey || dsto;
    if (e.target.checked) set.add(id); else set.delete(id);
    // Only the preview is drawn again, so the ticked box keeps the focus.
    $("#dsPreview").innerHTML = dsPreview();
    dsButton();
  });
  $("#devsetDlg").addEventListener("close", () => { state.devset = null; });
