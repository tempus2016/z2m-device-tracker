// Shepherd sidebar script (replay): try alert settings on the last 30 days before saving them. Loaded on demand (lazy.js).
// Plain scripts with no build step: they share one global scope and index.html loads them in order.
"use strict";
  // ------------------------------------------------------------ test alert settings
  // Settings saves each field at once, so the values to try live in this dialog (state.replay.draft).
  // Nothing is saved until Apply. The app does the replay (api/alerts/replay, alert_replay.py).
  const RP_NUMS = [
    ["offline_alert_minutes", "settings.offline_for", 0, 10080, "settings.unit_min"],
    ["critical_offline_minutes", "settings.critical_offline_for", 0, 1440, "settings.unit_min"],
    ["alert_repeat_hours", "settings.alert_repeat", 0, 168, "settings.unit_h"],
    ["battery_alert_percent", "settings.battery_at", 0, 100, null, "%"],
    ["weak_signal_lqi", "settings.weak_below", 1, 255, null, "LQI"],
  ];
  const RP_KEYS = ["alerts_enabled", "quiet_hours", "quiet_start", "quiet_end", "notify_checks", "disabled_checks", ...RP_NUMS.map(([k]) => k)];
  const rpSame = (a, b) => (Array.isArray(a) ? JSON.stringify([...a].sort()) === JSON.stringify([...(b || [])].sort()) : a === b);
  const rpChanges = (r) => Object.fromEntries(RP_KEYS.filter((k) => !rpSame(r.draft[k], r.saved[k])).map((k) => [k, r.draft[k]]));
  const rpLocked = (key) => (state.settings?.settings_file?.keys || []).includes(key);
  const rpNotifies = (r, key) => r.draft.notify_checks.includes(key) && !r.draft.disabled_checks.includes(key);
  const rpKind = (key) => { const c = (state.settings?.checks || []).find((x) => x.key === key); return c ? checkLabel(c) : key; };
  const rpKinds = (keys) => listOf(keys.map(rpKind));

  const rpForm = (r) => {
    const d = r.draft, dis = (key) => (r.busy || rpLocked(key) ? "disabled" : "");
    const sw = (key, title) => `<div class="set-row"><div class="text"><div class="t1">${th(title)}</div></div><div class="ctl"><label class="switch"><input type="checkbox" data-rp="${key}" ${d[key] ? "checked" : ""} ${dis(key)} aria-label="${esc(t(title))}"><span class="track"></span><span class="thumb"></span></label></div></div>`;
    const nums = RP_NUMS.map(([key, title, min, max, unit, sign]) => `<div class="set-row"><div class="text"><div class="t1">${th(title)}</div></div><div class="ctl"><input class="field num" type="number" inputmode="numeric" data-rp="${key}" min="${min}" max="${max}" value="${esc(d[key])}" ${dis(key)} aria-label="${esc(t(title))}"><span class="unit">${unit ? th(unit) : sign}</span></div></div>`).join("");
    const time = (key, title) => `<input class="field" type="time" data-rp="${key}" value="${esc(d[key])}" ${dis(key)} aria-label="${esc(t(title))}">`;
    const checks = state.settings.checks, on = checks.filter((c) => rpNotifies(r, c.key)).length;
    const lock = r.busy || rpLocked("notify_checks") || rpLocked("disabled_checks") ? "disabled" : "";
    return `${r.saved.alerts_enabled ? "" : sw("alerts_enabled", "settings.send_alerts")}${nums}
      ${sw("quiet_hours", "settings.quiet")}
      ${d.quiet_hours ? `<div class="set-row"><div class="text"><div class="t1">${th("settings.quiet_from")}</div></div><div class="ctl rp-times">${time("quiet_start", "settings.quiet_from")}<span class="muted">${th("settings.quiet_to")}</span>${time("quiet_end", "settings.quiet_to")}</div></div>` : ""}
      <details class="rp-checks" ${r.open ? "open" : ""}><summary>${th("replay.checks", { n: on })}</summary>
        ${checks.map((c) => `<label class="rp-check"><input type="checkbox" data-rp-check="${esc(c.key)}" ${rpNotifies(r, c.key) ? "checked" : ""} ${lock}><span>${esc(checkLabel(c))}</span></label>`).join("")}</details>`;
  };

  const rpDay = (iso) => intl((l) => new Date(`${iso}T12:00:00`).toLocaleDateString(l, { day: "numeric", month: "short" }));
  const rpChart = (x) => {
    const top = Math.max(1, ...x.before.daily, ...x.after.daily);
    const bar = (n, cls) => `<b class="${cls}" style="height:${n ? Math.max(3, (n / top) * 100).toFixed(1) : 0}%"></b>`;
    const hov = x.dates.map((day, i) => [null, null, rpDay(day), `${t("replay.now")}: ${x.before.daily[i]}`, `${t("replay.new")}: ${x.after.daily[i]}`]);
    return `<div class="sub-h">${th("replay.chart")}</div>
      <div class="rp-legend"><span><i class="was"></i>${th("replay.now")}</span><span><i></i>${th("replay.new")}</span></div>
      <div class="rp-bars" role="group" aria-label="${esc(t("replay.chart"))}" ${hoverAttrs("replay", { bars: true, p: hov })}>${x.dates.map((day, i) => `<i role="img" aria-label="${esc(t("replay.day", { date: rpDay(day), before: x.before.daily[i], after: x.after.daily[i] }))}">${bar(x.before.daily[i], "was")}${bar(x.after.daily[i], "will")}</i>`).join("")}</div>
      <div class="chart-axis"><span>${esc(rpDay(x.dates[0]))}</span><span>${esc(rpDay(x.dates[x.dates.length - 1]))}</span></div>`;
  };
  const RP_ICON = { gone: "bell-off", added: "bell", fewer: "chevron-down", more: "chevron-up", digest: "clock", at_once: "bell" };
  const rpDiffs = (x) => {
    if (!x.differences.length) return `<p class="tnote">${th("replay.no_difference")}</p>`;
    const rows = x.differences.map((d) => `<div class="rp-diff">${ic(RP_ICON[d.change] || "bell", "s18")}<div class="text"><div class="ln">${esc(d.name)} · ${esc(rpKind(d.kind))}</div><div class="ln muted">${th(`replay.change.${d.change}`, { before: d.before, after: d.after })}</div></div></div>`).join("");
    return `<div class="sub-h">${th("replay.differences")}</div>${rows}${x.more ? `<p class="tnote">${th("replay.and_more", { n: x.more })}</p>` : ""}`;
  };
  const rpSkips = (x) => `<div class="sub-h">${th("replay.not_tested")}</div><ul class="rp-skips">${x.not_tested.map((s) => `<li>${th(`replay.skip.${s.what}`, { days: s.days == null ? "" : num1(s.days), n: s.n ?? s.kinds?.length ?? 0, keep: s.keep ?? "", checks: s.kinds ? esc(rpKinds(s.kinds)) : "" })}</li>`).join("")}</ul>`;
  const rpChecksTable = (x) => {
    const kinds = [...new Set([...Object.keys(x.before.checks), ...Object.keys(x.after.checks)])].sort((a, b) => (x.before.checks[b] || 0) - (x.before.checks[a] || 0) || rpKind(a).localeCompare(rpKind(b)));
    if (!kinds.length) return "";
    return `<table class="upg-t rp-table"><thead><tr><th scope="col">${th("replay.check")}</th><th scope="col" class="num">${th("replay.now")}</th><th scope="col" class="num">${th("replay.new")}</th></tr></thead><tbody>${kinds.map((k) => `<tr><th scope="row">${esc(rpKind(k))}</th><td class="num">${x.before.checks[k] || 0}</td><td class="num">${x.after.checks[k] || 0}</td></tr>`).join("")}</tbody></table><p class="tnote">${th("replay.table_note")}</p>`;
  };
  const rpResult = (r) => {
    if (r.busy) return `<p class="tnote">${th("replay.running")}</p>`;
    if (r.error) return `<div class="alert" style="--a: var(--error)">${ic("alert-circle")}<div class="body">${esc(r.error)}</div></div>`;
    const x = r.result;
    if (!x) return "";
    const tile = (label, side) => `<div><small>${th(label)}</small><b>${side.alerts}</b><small>${side.digests ? th("replay.digests", { n: side.digests }) : "&nbsp;"}</small></div>`;
    return `<h3 class="rp-head" id="rpHead" tabindex="-1">${th("replay.result", { days: num1(x.days) })}</h3>
      <div class="info-grid rp-tiles">${tile("replay.now", x.before)}${tile("replay.new", x.after)}</div>
      ${rpChart(x)}${rpChecksTable(x)}${rpDiffs(x)}${rpSkips(x)}`;
  };
  const renderReplay = () => {
    const r = state.replay, dlg = $("#replayDlg");
    if (!r) return;
    const changed = Object.keys(rpChanges(r)).length > 0;
    const top = dlg.querySelector(".more-body")?.scrollTop || 0;
    dlg.innerHTML = `
      <div class="more-head"><button class="icon-btn" data-act="replay-close" aria-label="${esc(t("common.close"))}">${ic("close")}</button><div class="titles"><h2 id="rpTitle">${th("replay.title")}</h2></div></div>
      <div class="more-body"><p class="tnote rp-intro">${th("replay.intro")}</p>${rpForm(r)}<div class="rp-result" aria-live="polite" aria-busy="${r.busy}">${rpResult(r)}</div></div>
      <div class="rep-foot"><button class="btn" data-act="replay-close">${th("common.cancel")}</button><button class="btn outlined" data-act="replay-run" ${r.busy ? "disabled" : ""}>${th("replay.run")}</button><button class="btn filled" data-act="replay-apply" ${changed && !r.busy ? "" : "disabled"}>${th("replay.apply")}</button></div>`;
    dlg.querySelector(".more-body").scrollTop = top;
  };
  const rpValid = () => [...document.querySelectorAll("#replayDlg input")].every((el) => (el.type === "time" && !el.disabled && !el.value ? (el.focus(), false) : el.reportValidity()));
  const replayRun = async () => {
    const r = state.replay;
    if (!r || r.busy) return;
    if (!rpValid()) return;
    r.busy = true; r.error = r.result = null; renderReplay();
    try { r.result = await api("api/alerts/replay", { changes: rpChanges(r) }); } catch (err) { r.error = err.message; }
    r.busy = false;
    if (state.replay !== r || !$("#replayDlg").open) return;
    renderReplay();
    const head = $("#rpHead");
    if (head) { head.scrollIntoView({ block: "start" }); head.focus({ preventScroll: true }); }
    else $("#replayDlg .rp-result")?.scrollIntoView({ block: "nearest" });
  };
  const replayApply = async () => {
    const r = state.replay;
    if (!r || r.busy) return;
    if (!rpValid()) return;
    r.busy = true; r.error = null; renderReplay();
    try {
      const done = await api("api/settings", { changes: rpChanges(r) });
      $("#replayDlg").close();
      snack(t(done.persisted ? "common.saved" : "settings.not_persisted"), done.persisted ? 1600 : 5000);
      if (state.view === "settings") renderSettings();
      load();
    } catch (err) { r.busy = false; r.error = err.message; renderReplay(); }
  };
  Object.assign(actions, {
    "replay-open"(el) {
      const dlg = $("#replayDlg"), s = state.settings?.settings;
      if (dlg.open || !s) return;
      const values = () => Object.fromEntries(RP_KEYS.map((k) => [k, Array.isArray(s[k]) ? [...s[k]] : s[k] ?? (k.endsWith("_checks") ? [] : null)]));
      state.replay = { draft: values(), saved: values(), open: false, busy: false, result: null, error: null };
      // Opened from a suggestion: its change is filled in, ready to test.
      const tip = (state.settings.tuning || []).find((x) => x.id === el?.dataset?.id);
      if (tip) { Object.assign(state.replay.draft, tuneChanges(tip)); state.replay.open = tip.action === "stop"; }
      renderReplay();
      dlg.showModal();
    },
    "replay-close"() { $("#replayDlg").close(); },
    "replay-run"() { return replayRun(); },
    "replay-apply"() { return replayApply(); },
  });
  $("#replayDlg").addEventListener("toggle", (e) => { if (state.replay && e.target.matches?.(".rp-checks")) state.replay.open = e.target.open; }, true);
  const replayEdit = (e) => {
    const r = state.replay, el = e.target;
    const key = el.dataset.rp, check = el.dataset.rpCheck;
    if (!r || r.busy || !(key || check) || (el.type === "checkbox" && e.type === "input")) return;
    if (check) {
      r.draft.notify_checks = setMember(r.draft.notify_checks, check, el.checked);
      // A check that is off can't notify: ticking it turns it on as well.
      if (el.checked) r.draft.disabled_checks = setMember(r.draft.disabled_checks, check, false);
    } else if (el.type === "checkbox") r.draft[key] = el.checked;
    else if (el.value === "" || !el.checkValidity()) { if (e.type === "change") el.reportValidity(); return; }
    else if (el.type === "number") {
      if (r.draft[key] === Number(el.value)) return;
      r.draft[key] = Number(el.value);
    } else {
      if (r.draft[key] === el.value) return;
      r.draft[key] = el.value;
    }
    // The figures belong to the values they were worked out with.
    r.result = r.error = null;
    if (key === "quiet_hours") { renderReplay(); $(`#replayDlg [data-rp="quiet_hours"]`)?.focus(); return; }
    // Drawing it all again would take the field out from under the typing: only what depends on the values changes.
    $("#replayDlg .rp-result").innerHTML = "";
    $(`#replayDlg [data-act="replay-apply"]`).disabled = !Object.keys(rpChanges(r)).length;
    $("#replayDlg .rp-checks summary").textContent = t("replay.checks", { n: state.settings.checks.filter((c) => rpNotifies(r, c.key)).length });
  };
  $("#replayDlg").addEventListener("input", replayEdit);
  $("#replayDlg").addEventListener("change", replayEdit);
