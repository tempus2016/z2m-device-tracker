// Shepherd sidebar script (setup): the first-run setup guide. Loaded on demand (lazy.js), after actions.js.
// Plain scripts with no build step: they share one global scope and index.html loads them in order.
"use strict";
  // ------------------------------------------------------------ setup guide
  // Three short steps: what was found, which devices matter most, where alerts go. It opens by itself
  // once on a new install (the app says so with setup_guide in its data) and from the menu at any time.
  // Closing it any way (Finish, Skip, the close button, Escape) tells the app, so no other browser opens it.
  const TROUBLE_GUIDE = "https://tempus2016.github.io/z2m-device-tracker/troubleshooting.html";
  const SETUP_STEPS = ["setup.step.found", "setup.step.matters", "setup.step.alerts"];
  const SAFETY_FEATURES = new Set(["smoke", "carbon_monoxide", "co", "gas", "water_leak"]);
  const SAFETY_TEXT = /smoke|carbon monoxide|\bco (alarm|detector|sensor)|gas (alarm|detector|sensor|leak)|\bleak|flood|heat alarm/;
  const CONTACT_TEXT = /contact|door|window/;
  // 0: smoke, CO, gas and water-leak sensors. 1: door and window contacts. 2: everything else.
  const setupRank = (d) => {
    const feats = d.features || [];
    const text = `${d.description || ""} ${d.model || ""} ${nameOf(d) || ""}`.toLowerCase();
    if (feats.some((f) => SAFETY_FEATURES.has(f)) || SAFETY_TEXT.test(text)) return 0;
    if (feats.includes("contact") || CONTACT_TEXT.test(text)) return 1;
    return 2;
  };
  const setupDevices = () => (state.data?.devices || []).filter((d) => d.status !== "removed" && !d.frozen && d.type !== "Coordinator");
  const setupTicked = (s, d) => (s.picks.has(d.ieee) ? s.picks.get(d.ieee) : !!d.critical || setupRank(d) === 0);
  const setupNetIcon = (bt) => (HUBS[bt] ? "lightbulb" : bt === "picked" ? "home-assistant" : bt === "wifi" ? "wifi" : bt === "bluetooth" ? "bluetooth" : bt === "matter" || bt === "zwave" ? "router-wireless" : "zigbee");
  const setupStepper = (n) => `<div class="stepper" role="group" aria-label="${esc(t("setup.step_of", { n, total: SETUP_STEPS.length }))}">${SETUP_STEPS.map((l, i) => `<span class="s ${i + 1 < n ? "done" : i + 1 === n ? "cur" : ""}" ${i + 1 === n ? 'aria-current="step"' : ""}><i>${i + 1 < n ? ic("check") : i + 1}</i><span>${th(l)}</span></span>`).join("<hr>")}</div>`;
  const setupNote = (tone, icon, html) => `<div class="alert" style="--a:var(--${tone})">${ic(icon)}<div class="body">${html}</div></div>`;

  const setupFound = () => {
    const d = state.data, devs = setupDevices(), B = d.bridges || {};
    const rows = (d.instances || []).map((bt) => {
      const n = devs.filter((x) => x.instance === bt).length;
      return `<div class="row"><span class="state-ic">${ic(setupNetIcon(bt))}</span><div class="text"><div class="t1">${esc(netLabel(bt))}</div><div class="t2">${n ? th("setup.found.devices", { n }) : th("setup.found.none_here")}</div></div></div>`;
    }).join("");
    const notes = [];
    (d.instances || []).filter((bt) => B[bt]?.state === "offline").forEach((bt) => notes.push(setupNote("warning", "alert", th("setup.found.offline", { name: esc(netLabel(bt)) }))));
    Object.entries(state.settings?.hubs_found || {}).filter(([hub]) => HUBS[hub] && !(d.instances || []).includes(hub)).forEach(([hub, n]) => notes.push(setupNote("info", "lightbulb", th("setup.found.hub_off", { hub: esc(HUBS[hub]), n }))));
    if (!devs.length) notes.push(setupNote("info", "information-outline", `${th("setup.found.no_devices")} <a href="${TROUBLE_GUIDE}" target="_blank" rel="noopener">${th("setup.found.troubleshooting")}</a>`));
    return `<p class="rep-intro">${th("setup.found.intro")}</p>${rows}${notes.length ? `<div class="alerts setup-notes">${notes.join("")}</div>` : ""}${isSimple() ? `<p class="rep-intro">${th("mode.setup_note")}</p>` : ""}`;
  };
  const setupMatters = (s) => {
    const all = setupDevices().map((d) => ({ d, rank: setupRank(d), name: nameOf(d) || d.ieee })).sort((a, b) => a.rank - b.rank || a.name.localeCompare(b.name));
    const likely = all.filter((r) => r.rank < 2 || r.d.critical);
    // Nothing that looks like a safety or door sensor: the short list would be empty, so show them all.
    const list = s.showAll || !likely.length ? all : likely;
    if (!all.length) return `<p class="rep-intro">${th("setup.matters.intro")}</p><div class="card-content muted">${th("setup.matters.none")}</div>`;
    return `<p class="rep-intro">${th("setup.matters.intro")}</p>
      <div class="picks" role="group" aria-label="${esc(t("setup.matters.list"))}">${list.map(({ d, name }) => `<label class="pick"><input type="checkbox" data-setup-pick="${esc(d.ieee)}" ${setupTicked(s, d) ? "checked" : ""}>${stateIc(d)}<div class="text"><div class="t1">${esc(name)}</div><div class="t2">${esc([d.description || deviceLine(d), d.area].filter(Boolean).join(" · "))}</div></div></label>`).join("")}</div>`;
  };
  // The short list hides some devices: the footer offers the rest, as the Replace wizard does.
  const setupAllToggle = (s) => {
    const all = setupDevices(), likely = all.filter((d) => setupRank(d) < 2 || d.critical);
    return likely.length && all.length > likely.length ? `<label class="opt"><input type="checkbox" id="setupAll" ${s.showAll ? "checked" : ""}>${th("setup.matters.show_all", { n: all.length })}</label>` : "";
  };
  const setupAlerts = (s) => {
    const S = state.settings;
    if (!S) return `<p class="rep-intro">${th(s.settingsError ? "setup.alerts.no_settings" : "common.loading")}</p>`;
    const cur = s.svc ?? S.settings.notify_service ?? "";
    const ha = S.home_assistant !== false;
    return `<p class="rep-intro">${th("setup.alerts.intro")}</p>
      ${ha ? `<div class="form"><label class="wide" for="setupSvc">${th("settings.mobile")}<input class="field" id="setupSvc" autocomplete="off" autocapitalize="off" autocorrect="off" spellcheck="false" value="${esc(cur)}" placeholder="notify.mobile_app_…" aria-describedby="setupSvcHint"></label><p class="field-hint" id="setupSvcHint">${th("setup.alerts.hint", { example: '<span translate="no" class="mono">notify.mobile_app_your_phone</span>' })}</p></div>
        <div class="more-actions"><button class="btn outlined" data-act="setup-test" ${s.busy ? "disabled" : ""}>${ic("bell", "s18")}${th("setup.alerts.test")}</button></div>`
        : `<div class="alerts setup-notes">${setupNote("info", "information-outline", th("setup.alerts.no_ha"))}</div>`}
      <div class="card-content muted" role="status" id="setupStatus">${esc(s.status || "")}</div>
      <div class="card-content muted">${th("setup.alerts.others")}</div>`;
  };
  const renderSetup = (focus = false) => {
    const dlg = $("#setupDlg"), s = state.setup;
    if (!s || !state.data) return;
    const body = s.step === 1 ? setupFound() : s.step === 2 ? setupMatters(s) : setupAlerts(s);
    const last = s.step === SETUP_STEPS.length;
    const dis = s.busy ? "disabled" : "";
    const scroll = dlg.querySelector(".more-body")?.scrollTop || 0;
    s.drawn = body;
    dlg.innerHTML = `
      <div class="more-head"><button class="icon-btn" data-act="setup-close" aria-label="${esc(t("common.close"))}">${ic("close")}</button><div class="titles"><h2 id="setupTitle">${th("setup.title")}</h2><small>${th("setup.subtitle")}</small></div></div>
      <div class="more-body">${setupStepper(s.step)}<h3 class="sr" id="setupStep" tabindex="-1">${th("setup.step_of", { n: s.step, total: SETUP_STEPS.length })}: ${th(SETUP_STEPS[s.step - 1])}</h3>${body}</div>
      <div class="rep-foot">${s.step === 2 ? setupAllToggle(s) : ""}<button class="btn" data-act="setup-skip" ${dis}>${th("setup.skip")}</button>${s.step > 1 ? `<button class="btn" data-act="setup-back" ${dis}>${th("setup.back")}</button>` : ""}<button class="btn filled" data-act="setup-next" ${dis}>${th(last ? "setup.finish" : "setup.next")}</button></div>`;
    dlg.querySelector(".more-body").scrollTop = focus ? 0 : scroll;
    if (focus) $("#setupStep")?.focus();
  };
  // New data while the first step shows (devices still arriving on a new install): draw it again, but only when it differs.
  const refreshSetup = () => { const s = state.setup; if (s && s.step === 1 && !s.busy && $("#setupDlg").open && setupFound() !== s.drawn) renderSetup(); };
  const setupGo = (step) => { const s = state.setup; if (!s) return; if (step > SETUP_STEPS.length) { $("#setupDlg").close(); return; } s.step = Math.max(1, step); s.status = ""; renderSetup(true); };
  const setupKeepField = () => { const el = $("#setupSvc"), s = state.setup; if (el && s) s.svc = el.value.trim(); };
  // Ticks that differ from what is stored now. Only devices in the list are touched.
  const setupSaveCritical = async (s) => {
    const changes = setupDevices().map((d) => ({ ieee: d.ieee, critical: setupTicked(s, d), was: !!d.critical }))
      .filter((c) => c.critical !== c.was && (s.picks.has(c.ieee) || $(`#setupDlg [data-setup-pick="${CSS.escape(c.ieee)}"]`)));
    for (const c of changes) {
      await api("api/critical", { ieee: c.ieee, critical: c.critical });
      const d = state.byIeee.get(c.ieee); if (d) d.critical = c.critical || undefined;
    }
    return changes.length;
  };
  const setupSaveService = async (s) => {
    setupKeepField();
    if (s.svc === null || s.svc === undefined || !state.settings || s.svc === (state.settings.settings.notify_service || "")) return;
    state.settings = await api("api/settings", { changes: { notify_service: s.svc } });
    s.svc = state.settings.settings.notify_service || "";
  };
  const setupBusy = async (work) => {
    const s = state.setup;
    if (!s || s.busy) return;
    setupKeepField();
    // Drawing again replaces the buttons: remember which one had the focus and give it back.
    const act = document.activeElement?.closest?.("#setupDlg [data-act]")?.dataset.act;
    let next = null;
    s.busy = true; s.status = ""; renderSetup();
    try { next = await work(s); } catch (err) { s.status = err.message; }
    s.busy = false;
    if (state.setup !== s || !$("#setupDlg").open) return;
    if (next) { setupGo(next); return; }
    renderSetup();
    (act ? $(`#setupDlg [data-act="${act}"]`) : $("#setupStep"))?.focus();
  };
  const openSetup = async () => {
    const dlg = $("#setupDlg");
    if (dlg.open || !state.data) return;
    state.setup = { step: 1, showAll: false, picks: new Map(), svc: null, busy: false, status: "", drawn: "", settingsError: false };
    renderSetup();
    dlg.showModal();
    $("#setupStep")?.focus();
    const s = state.setup;
    try { state.settings = await api("api/settings"); } catch (err) { s.settingsError = !state.settings; }
    if (state.setup !== s) return;
    if (s.step === 3) renderSetup();
    // The first step also names the hubs Home Assistant has that aren't read.
    else if (s.step === 1 && Object.keys(state.settings?.hubs_found || {}).length) { renderSetup(); $("#setupStep")?.focus(); }
  };
  Object.assign(actions, {
    "setup-open"() { return openSetup(); },
    "setup-close"() { $("#setupDlg").close(); },
    "setup-back"() { setupKeepField(); setupGo(state.setup.step - 1); },
    "setup-skip"() { const s = state.setup; if (s && !s.busy) { if (s.step === 3) s.svc = null; setupGo(s.step + 1); } },
    "setup-next"() {
      const step = state.setup?.step;
      if (step === 1) return setupGo(2);
      return setupBusy(async (s) => {
        if (step === 2) { await setupSaveCritical(s); s.picks.clear(); load(true); }
        else await setupSaveService(s);
        return step + 1;
      });
    },
    "setup-test"() {
      return setupBusy(async (s) => {
        await setupSaveService(s);
        const r = await api("api/test-notification", {});
        s.status = r.channels.length ? t("snack.test_sent", { channels: r.channels.join(", ") }) : t("snack.all_off");
      });
    },
  });
  $("#setupDlg").addEventListener("change", (e) => {
    const s = state.setup; if (!s) return;
    if (e.target.id === "setupAll") { s.showAll = e.target.checked; renderSetup(); $("#setupAll")?.focus(); }
    else if (e.target.dataset.setupPick) s.picks.set(e.target.dataset.setupPick, e.target.checked);
  });
  $("#setupDlg").addEventListener("keydown", (e) => { if (e.key === "Enter" && e.target.id === "setupSvc") { e.preventDefault(); actions["setup-next"](); } });
  // Every way out counts as done: the guide never opens by itself again, here or in another browser.
  $("#setupDlg").addEventListener("close", async () => {
    state.setup = null;
    if (!state.data?.setup_guide) return;
    state.data.setup_guide = false;
    try { await api("api/setup_done", { done: true }); } catch (err) { snack(err.message, ERR_MS); }
  });
