// Shepherd sidebar script (holiday): what is likely to fail while nobody is home. Loaded on demand (lazy.js).
// Plain scripts with no build step: they share one global scope and index.html loads them in order.
"use strict";
  // ------------------------------------------------------------ holiday check
  // The trip dates live in state.holiday for as long as this page is open: never in the address or the browser's
  // storage. The app gets them with the request (api/holiday, holiday.py) and keeps nothing.
  const HC_MAX_DAYS = 366;
  const HC_ICON = { network_offline: "wifi-off", offline: "wifi-off", battery_low: "battery-alert-variant-outline", battery_out: "battery-alert-variant-outline", battery_close: "battery-alert-variant-outline", battery_level: "battery-alert-variant-outline", dropping: "swap-horizontal", weak_signal: "signal", signal_drop: "signal", only_path: "router-wireless", maintenance: "calendar-clock" };
  const hcIso = (plus = 0) => { const d = new Date(); d.setDate(d.getDate() + plus); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`; };
  // What is wrong with the dates, as a text key; null when they are fine. holiday.trip has the same rules.
  const hcProblem = (leave, back, today, last) => (!leave || !back ? "both" : leave < today ? "past" : back < leave ? "order" : back > last ? "far" : null);
  const hcName = (r) => (r.network ? netLabel(r.network) : nameOf(state.byIeee.get(r.ieee)) || r.ieee);
  const hcReason = (r, x) => {
    if (x.issue) return issueDetail({ ...x.issue, kind: x.kind, ieee: r.ieee });
    if (x.kind === "maintenance") return t(x.days < 0 ? "holiday.r.task_overdue" : "holiday.r.task", { title: x.title, n: Math.abs(x.days) });
    if (x.kind === "battery_out") return t(x.days <= 0 ? "holiday.r.battery_now" : x.before ? "holiday.r.battery_before" : "holiday.r.battery_out", { span: batSpan(x.days) });
    if (x.kind === "battery_close") return t("holiday.r.battery_close", { span: batSpan(x.days) });
    if (x.kind === "battery_low") return x.level === null ? t("holiday.r.battery_low_flag") : t("holiday.r.battery_low", { level: x.level });
    if (x.kind === "dropping" && x.n < 2) return t("holiday.r.dropping_now");
    return t(`holiday.r.${x.kind}`, { n: x.n ?? 0, level: x.level ?? "" });
  };
  const hcRow = (r) => {
    const charge = r.reasons.some((x) => x.charge), area = state.byIeee.get(r.ieee)?.area;
    const tone = r.rank > 2 ? "var(--error)" : "var(--warning)";
    const name = r.ieee ? `<a href="#${esc(r.ieee)}" data-hc-open="${esc(r.ieee)}">${esc(hcName(r))}</a>` : esc(hcName(r));
    return `<div class="row hc-row"><span class="state-ic" style="color:${tone}">${ic(HC_ICON[r.reasons[0].kind] || "alert")}</span><div class="text"><div class="t1">${name}${area ? ` <span class="muted">${esc(area)}</span>` : ""}</div>
      ${r.reasons.map((x) => `<div class="t2">${esc(hcReason(r, x))}</div>`).join("")}${charge ? `<div class="t2">${th("holiday.charge")}</div>` : ""}</div></div>`;
  };
  const hcGroup = (key, rows) => (rows.length ? `<div class="sub-h">${th(`holiday.group.${key}`)} <span class="badge">${rows.length}</span></div>${rows.map(hcRow).join("")}` : "");
  const hcUnknown = (rows) => (rows.length ? `<div class="sub-h">${th("holiday.group.unknown")} <span class="badge">${rows.length}</span></div><p class="tnote">${th("holiday.unknown_note")}</p>
    ${rows.map((r) => `<div class="row hc-row"><span class="state-ic" style="color:var(--text-2)">${ic("help-circle-outline")}</span><div class="text"><div class="t1"><a href="#${esc(r.ieee)}" data-hc-open="${esc(r.ieee)}">${esc(hcName(r))}</a>${r.safety ? ` <span class="pill warn">${th("holiday.safety")}</span>` : ""}</div><div class="t2">${th(`holiday.why.${r.why}`, { level: r.level ?? "" })}</div></div></div>`).join("")}` : "");
  // What the check looked at and what it couldn't: an empty report must not read as a promise.
  const hcChecked = (x) => {
    const c = x.checked, nets = (list) => esc(listOf(list.map(netLabel)));
    const lines = [th("holiday.c.devices", { n: c.devices }), th("holiday.c.batteries", { n: c.batteries }), th("holiday.c.safety", { n: c.safety }), th("holiday.c.tasks", { n: c.tasks }),
      x.no_scan.length ? th("holiday.c.no_scan", { names: nets(x.no_scan) }) : null, x.checks_off.length ? th("holiday.c.off", { names: esc(listOf(x.checks_off.map((k) => t(`issue.${k}.title`)))) }) : null,
      c.resting ? th("holiday.c.resting", { n: c.resting }) : null, x.ignored ? th("holiday.c.ignored", { n: x.ignored }) : null, x.long ? th("holiday.c.long") : null].filter(Boolean);
    return `<div class="sub-h">${th("holiday.checked")}</div><ul class="rp-skips">${lines.map((l) => `<li>${l}</li>`).join("")}</ul><p class="tnote">${th("holiday.no_promise")}</p>`;
  };
  const hcResult = (h) => {
    if (h.busy) return `<p class="tnote">${th("holiday.running")}</p>`;
    if (h.error) return `<div class="alert" style="--a: var(--error)">${ic("alert-circle")}<div class="body">${esc(h.error)}</div></div>`;
    const x = h.result;
    if (!x) return "";
    const safety = x.rows.filter((r) => r.safety), rest = x.rows.filter((r) => !r.safety);
    return `<h3 class="rp-head" id="hcHead" tabindex="-1">${x.rows.length ? th("holiday.found", { n: x.rows.length }) : th("holiday.none")}</h3>
      ${hcGroup("safety", safety)}${hcGroup("fix", rest.filter((r) => r.rank > 2))}${hcGroup("look", rest.filter((r) => r.rank <= 2))}${hcUnknown(x.unknown)}${hcChecked(x)}`;
  };
  const renderHoliday = () => {
    const h = state.holiday, dis = h.busy ? "disabled" : "";
    const date = (key) => `<label class="hc-date"><span>${th(`holiday.${key}`)}</span><input class="field" type="date" id="hc-${key}" data-hc="${key}" min="${hcIso()}" max="${hcIso(HC_MAX_DAYS)}" value="${esc(h[key])}" ${dis}></label>`;
    $("#holidayDlg").innerHTML = `
      <div class="more-head"><button class="icon-btn" data-act="holiday-close" aria-label="${esc(t("common.close"))}">${ic("close")}</button><div class="titles"><h2 id="hcTitle">${th("holiday.title")}</h2></div></div>
      <div class="more-body"><p class="tnote rp-intro">${th("holiday.intro")}</p><div class="hc-dates">${date("leave")}${date("back")}</div><p class="tnote">${th("holiday.private")}</p>
      <div class="rp-result" aria-live="polite" aria-busy="${h.busy}">${hcResult(h)}</div></div>
      <div class="rep-foot"><button class="btn" data-act="holiday-close">${th("common.close")}</button><button class="btn filled" data-act="holiday-run" ${dis}>${th("holiday.run")}</button></div>`;
  };
  const holidayRun = async () => {
    const h = state.holiday;
    if (!h || h.busy) return;
    const wrong = hcProblem(h.leave, h.back, hcIso(), hcIso(HC_MAX_DAYS));
    h.result = null; h.error = wrong ? t(`holiday.bad.${wrong}`) : null;
    if (wrong) { renderHoliday(); $(wrong === "past" || (wrong === "both" && !h.leave) ? "#hc-leave" : "#hc-back").focus(); return; }
    h.busy = true; renderHoliday();
    try { h.result = await api("api/holiday", { leave: h.leave, back: h.back }); } catch (err) { h.error = err.message; }
    h.busy = false;
    if (!$("#holidayDlg").open) return;
    renderHoliday();
    const head = $("#hcHead");
    if (head) { head.scrollIntoView({ block: "start" }); head.focus({ preventScroll: true }); }
  };
  Object.assign(actions, {
    "holiday-open"() {
      const dlg = $("#holidayDlg");
      if (dlg.open) return;
      // The dates typed earlier stay; a report from before is dropped, as the network has moved on.
      state.holiday = { leave: state.holiday?.leave || "", back: state.holiday?.back || "", busy: false, result: null, error: null };
      renderHoliday();
      dlg.showModal();
    },
    "holiday-close"() { $("#holidayDlg").close(); },
    "holiday-run"() { return holidayRun(); },
  });
  $("#holidayDlg").addEventListener("input", (e) => {
    const h = state.holiday, key = e.target.dataset.hc;
    if (!h || h.busy || !key) return;
    h[key] = e.target.value;
    // The report belongs to the dates it was made with.
    h.result = h.error = null;
    $("#holidayDlg .rp-result").innerHTML = "";
    if (key === "leave") $("#hc-back").min = h.leave || hcIso();
  });
  $("#holidayDlg").addEventListener("click", (e) => {
    const link = e.target.closest("[data-hc-open]");
    if (!link) return;
    e.preventDefault();
    $("#holidayDlg").close();
    openDevice(link.dataset.hcOpen);
  });
