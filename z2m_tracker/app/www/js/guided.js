// Shepherd sidebar script (guided): one thing at a time to try on a device that is offline or has a weak signal. Loaded on demand (lazy.js).
// Plain scripts with no build step: they share one global scope and index.html loads them in order.
"use strict";
  // ------------------------------------------------------------ help me fix this
  // The app picks the steps and says whether one worked (api/guide and api/guide/check, guided_fix.py). The place
  // in the steps and what was tried live in state.guide while the dialog is open, and nowhere else.
  const GF_POLL = 4000;
  // A device that reports less often than this gets a note on how long to wait.
  const GF_SLOW = 900;
  const GF_ICON = { network: "lan-disconnect", area: "map-marker-outline", parent: "router-wireless", receiver: "bluetooth", ping: "radar", battery: "battery-sync", wake: "gesture-tap-button", closer: "signal", restart_battery: "restore", power: "power-plug", restart: "restore", reconfigure: "refresh", wifi: "wifi", integration: "home-assistant", shared: "router-wireless", change: "history", move: "signal", access_point: "wifi", proxy: "bluetooth", rejoin: "swap-horizontal", router: "router-wireless", coordinator: "zigbee", zwave_routes: "sitemap" };
  const gfDev = (g = state.guide) => state.byIeee.get(g.ieee) || { ieee: g.ieee };
  const gfName = (g) => nameOf(gfDev(g)) || g.ieee;
  const gfUnit = (g, v) => (v === null || v === undefined ? "?" : g.now.dbm ? `${Math.round(v)} dBm` : String(Math.round(v)));
  // A step's params with its names made into one phrase.
  const gfVars = (g, s) => {
    const p = { ...s.params, name: gfName(g), signal: gfUnit(g, s.params.signal), before: gfUnit(g, s.params.before) };
    if (p.names) p.names = p.more ? t("changes.names_more", { names: p.names.join(", "), n: p.more }) : listOf(p.names);
    return p;
  };
  const gfWhy = (g, s) => (s.why ? t(`guide.why.${s.why}`, gfVars(g, s)) : "");
  // Compared with the start of the whole walk for a device that was silent, with the start of the step for a signal.
  const gfQuery = (g, s) => {
    const b = s?.check === "signal" ? g.stepBase : g.base;
    const q = new URLSearchParams({ ieee: g.ieee, check: s?.check || "" });
    for (const k of ["seen", "signal", "level"]) if (b[k] !== null && b[k] !== undefined) q.set(k, b[k]);
    if (b.offline) q.set("offline", "1");
    if (s?.watch.length) q.set("watch", s.watch.join(","));
    return q;
  };
  const gfStep = (g) => g.steps?.[g.i] || null;
  const gfCheckLine = (g) => {
    const s = gfStep(g), r = g.result, line = (icon, tone, text) => `<span class="gf-dot ${tone}">${ic(icon, "s20")}</span><span>${esc(text)}</span>`;
    if (g.lost) return line("alert", "warn", t("guide.live.no_answer"));
    if (!s) return "";
    const at = r ? r.now.seen : g.now.seen, seen = at ? relTime(new Date(at * 1000).toISOString(), true) : "";
    if (g.problem === "weak") {
      if (r?.now.offline) return line("wifi-off", "warn", t("guide.live.went_offline"));
      const vars = { now: gfUnit(g, r?.now.reading), was: gfUnit(g, g.stepBase.signal), limit: gfUnit(g, g.now.limit) };
      if (!s.check) return line("help-circle-outline", "", t("guide.live.ask"));
      if (r?.done) return line("check-circle", "ok", t(s.check === "back" ? "guide.live.back" : "guide.live.better", vars));
      if (s.check === "back") return line("refresh", "", t("guide.live.wait_back"));
      return line("refresh", "", t(r?.message ? "guide.live.not_better" : "guide.live.wait_signal", vars));
    }
    if (!s.check) return line("help-circle-outline", "", `${t("guide.live.ask")} ${t("guide.live.still_watching")}`);
    if (r?.done && s.check !== "heard") return line("check-circle", "ok", t(s.check === "network" ? "guide.live.network_back" : "guide.live.back_wait"));
    return line("refresh", "", t(s.check === "back" ? "guide.live.wait_back" : s.check === "network" ? "guide.live.wait_network" : seen ? "guide.live.wait_heard" : "guide.live.wait_first", { when: seen }));
  };
  const gfTried = (g) => {
    const rows = g.steps.filter((s) => g.did.has(s.key));
    return rows.length ? `<div class="sub-h">${th("guide.tried")}</div><ul class="gf-tried">${rows.map((s) => { const did = g.did.get(s.key) === "done"; return `<li>${ic(did ? "check" : "minus", "s18")}<span>${esc(t(`guide.step.${s.key}.title`, gfVars(g, s)))}${did ? "" : ` <span class="muted">${th("guide.skipped")}</span>`}</span></li>`; }).join("")}</ul>` : "";
  };
  const gfButton = (act, icon, label, cls = "outlined", extra = "") => `<button class="btn ${cls}" data-act="${act}" ${extra}>${icon ? ic(icon, "s18") : ""}${th(label)}</button>`;
  const gfStepHtml = (g) => {
    const s = gfStep(g), p = gfVars(g, s), why = gfWhy(g, s), d = gfDev(g), every = d.reporting_profile?.every;
    const ACT = { ping: ["radar", "ping.button"], identify: ["lightbulb-on-outline", "identify.button"], reconfigure: ["refresh", "common.reconfigure"], battery: ["battery-sync", "battery.replaced"], rebuild: ["sitemap", "zwave.rebuild"] };
    const acts = s.acts.map((a) => gfButton("guide-do", ...ACT[a], "outlined", `data-do="${a}" ${g.busy ? "disabled" : ""}`)).join("")
      + (s.params.ieee && state.byIeee.get(s.params.ieee)?.type === "Router" ? gfButton("guide-router", "open-in-new", "guide.open_router", "outlined", `data-ieee="${esc(s.params.ieee)}"`) : "")
      + (["integration", "zwave_routes"].includes(s.key) && d.ha_device_id ? `<a class="btn outlined" href="/config/devices/device/${esc(d.ha_device_id)}" target="_top">${ic("home-assistant", "s18")}${th("more.device_page")}</a>` : "");
    return `<p class="gf-count">${th("guide.count", { n: g.i + 1, total: g.steps.length })}</p>
      <div class="gf-step"><span class="disc">${ic(GF_ICON[s.key] || "information-outline", "s20")}</span><div><h3 id="gfHead" tabindex="-1">${esc(t(`guide.step.${s.key}.title`, p))}</h3>
      ${why ? `<p class="gf-why">${esc(why)}</p>` : ""}<p>${esc(t(s.acts.includes("rebuild") ? "guide.step.zwave_routes.text_here" : `guide.step.${s.key}.text`, p))}</p></div></div>
      ${photoThumb(d)}
      ${acts ? `<div class="gf-acts">${acts}</div>` : ""}<p class="gf-said" id="gfSaid" role="status">${esc(g.said || "")}</p>
      <div class="gf-live" id="gfLive" role="status">${gfCheckLine(g)}</div>
      ${s.check === "heard" && every > GF_SLOW ? `<p class="tnote">${th("guide.every", { span: esc(span(every)) })}</p>` : ""}
      ${s.check === "signal" ? `<p class="tnote">${th("guide.signal_note")}</p>` : ""}`;
  };
  const gfEndHtml = (g) => {
    const d = gfDev(g), good = g.end === "fixed";
    const text = g.end === "none" ? "guide.none_text" : good ? (g.ms !== undefined ? "guide.fixed_ping" : g.problem === "weak" ? "guide.fixed_weak" : "guide.fixed_text") : g.problem === "weak" ? "guide.failed_weak" : "guide.failed_text";
    const z2m = !isZha() && !d.frozen && !viaHa(d), row = (title, desc, btn) => `<div class="set-row"><div class="text"><div class="t1">${th(title)}</div><div class="t2">${th(desc)}</div></div><div class="ctl">${btn}</div></div>`;
    const next = good || g.end === "none" ? "" : `<div class="sub-h">${th("guide.next")}</div>
      ${z2m ? row("guide.next.pair", "guide.next.pair_text", gfButton("guide-pair", "", "guide.next.pair_btn")) : row("guide.next.pair", "guide.next.pair_ha", d.ha_device_id ? `<a class="btn outlined" href="/config/devices/device/${esc(d.ha_device_id)}" target="_top">${th("more.device_page")}</a>` : "")}
      ${z2m && canSwap(d) ? row("guide.next.replace", "guide.next.replace_text", gfButton("guide-replace", "", "replace.button")) : ""}
      ${row("helper.title", "guide.next.helper_text", gfButton("guide-helper", "", "helper.make"))}`;
    return `<div class="gf-step"><span class="disc ${good ? "ok" : ""}">${ic(good ? "check-circle" : "information-outline", "s20")}</span><div><h3 id="gfHead" tabindex="-1">${th(g.end === "none" ? "guide.none" : good ? "guide.fixed" : "guide.failed")}</h3><p>${esc(t(text, { name: gfName(g), ms: g.ms ?? 0 }))}</p>
      ${good && g.problem === "offline" && g.result?.problem === "weak" ? `<p>${th("guide.now_weak")}</p>${gfButton("guide-again", "signal", "guide.fix_signal")}` : ""}</div></div>
      ${g.end === "failed" && g.problem === "offline" ? `<p class="tnote">${th("guide.live.still_watching")}</p>` : ""}${next}${gfTried(g)}`;
  };
  const renderGuide = (focus = false) => {
    const g = state.guide, dlg = $("#guideDlg");
    if (!g) return;
    const s = gfStep(g);
    const body = g.error ? `<div class="alerts"><div class="alert" style="--a: var(--error)" role="alert">${ic("alert-circle")}<div class="body">${th("guide.load_failed", { error: esc(g.error) })}</div></div></div>`
      : !g.steps ? `<p class="tnote rp-intro">${th("common.loading")}</p>` : g.end ? gfEndHtml(g) : gfStepHtml(g);
    const better = !g.end && g.problem === "weak" && g.result?.better;
    const foot = g.error || !g.steps || g.end ? `${g.end === "failed" ? gfButton("guide-again", "", "guide.again", "") : ""}${gfButton("guide-close", "", "common.close", "filled")}`
      : `${g.i ? gfButton("guide-back", "", "guide.back", "gf-back") : ""}${gfButton("guide-skip", "", "guide.skip", "")}${gfButton("guide-next", "", s.check ? "guide.next_step" : "guide.did_it", better ? "outlined" : "filled")}${better ? gfButton("guide-finish", "", "guide.finish", "filled") : ""}`;
    dlg.innerHTML = `
      <div class="more-head"><button class="icon-btn" data-act="guide-close" aria-label="${esc(t("common.close"))}">${ic("close")}</button><div class="titles"><h2 id="gfTitle">${th("guide.title")}</h2><div class="sub">${esc(gfName(g))}</div></div></div>
      <div class="more-body gf">${body}</div><div class="rep-foot">${foot}</div>`;
    if (focus) $("#gfHead")?.focus({ preventScroll: true });
  };
  const guideLoad = async () => {
    const g = state.guide = { ieee: state.guide.ieee, i: 0, did: new Map(), result: null };
    renderGuide();
    try {
      const got = await api(`api/guide?ieee=${encodeURIComponent(g.ieee)}`);
      Object.assign(g, { steps: got.steps, problem: got.problem, now: got.now, base: got.now, stepBase: got.now, end: got.problem ? null : "none" });
    } catch (err) { g.error = err.message; }
    if (state.guide !== g) return;
    renderGuide(true);
    guidePoll(g);
  };
  const guideEnd = (g, end) => { g.end = end; g.said = ""; renderGuide(true); };
  // One look at the device. Only what changed is drawn, so a button keeps the focus while someone reads.
  const guideLook = async (g) => {
    const s = g.end ? null : gfStep(g), had = Boolean(g.result?.better);
    let r = null;
    try { r = await api(`api/guide/check?${gfQuery(g, s)}`); } catch (err) { r = null; }
    // Closed, started again or moved on to another step meanwhile.
    if (state.guide !== g || s !== (g.end ? null : gfStep(g))) return;
    g.lost = !r;
    if (r) g.result = r;
    if (r?.heard && g.problem === "offline" && g.end !== "fixed") { guideEnd(g, "fixed"); return; }
    if (g.end) return;
    if (g.problem === "weak" && had !== Boolean(g.result?.better)) { renderGuide(); return; }
    const live = $("#gfLive"), html = gfCheckLine(g);
    if (live && g.html !== html) { live.innerHTML = html; g.html = html; }
  };
  const guidePoll = (g) => {
    clearTimeout(g.timer);
    if (state.guide !== g || g.error || g.end === "none" || g.end === "fixed" || (g.end && g.problem === "weak")) return;
    g.timer = setTimeout(async () => { if (!document.hidden) await guideLook(g); guidePoll(g); }, GF_POLL);
  };
  const guideMove = (by, mark = null) => {
    const g = state.guide;
    if (!g?.steps || g.end) return;
    if (mark) g.did.set(gfStep(g).key, mark);
    // The next step's signal is compared with the reading of now; the first average stays the mark to beat.
    if (g.result) g.stepBase = { ...g.base, seen: g.result.now.seen };
    g.i += by; g.said = ""; g.html = null; g.busy = false;
    if (g.result) g.result = { ...g.result, done: null, better: false, message: false };
    if (g.i >= g.steps.length) { g.i = g.steps.length - 1; guideEnd(g, "failed"); } else renderGuide(true);
    guidePoll(g);
  };
  // The dialog closes first: the next one opens over the page, as it does from the device's own buttons.
  const guideHand = (act, ieee) => { $("#guideDlg").close(); const b = document.createElement("button"); b.dataset.act = act; b.dataset.ieee = ieee; b.hidden = true; document.body.append(b); b.click(); b.remove(); };
  Object.assign(actions, {
    "guide-open"(b) {
      const dlg = $("#guideDlg");
      state.guide = { ieee: b.dataset.ieee };
      if (!dlg.open) dlg.showModal();
      return guideLoad();
    },
    "guide-close"() { $("#guideDlg").close(); },
    "guide-again"() { clearTimeout(state.guide?.timer); return guideLoad(); },
    "guide-back"() { guideMove(-1); },
    "guide-skip"() { guideMove(1, "skipped"); },
    "guide-next"() { guideMove(1, "done"); },
    "guide-finish"() { const g = state.guide; g.did.set(gfStep(g).key, "done"); guideEnd(g, "fixed"); guidePoll(g); },
    "guide-pair"() { const g = state.guide, net = gfDev(g).instance; $("#guideDlg").close(); state.pairNet = net || state.pairNet; actions.pair(); },
    "guide-router"(b) { const { ieee } = b.dataset; $("#guideDlg").close(); openDevice(ieee); },
    "guide-replace"() { guideHand("replace", state.guide.ieee); },
    "guide-helper"() { guideHand("helper-open", state.guide.ieee); },
    async "guide-do"(b) {
      const g = state.guide, what = b.dataset.do, step = gfStep(g);
      if (!g || g.busy) return;
      // Recording a battery change asks for the date and the brand, over this dialog.
      if (what === "battery") { await actions["battery-replaced"]({ dataset: { ieee: g.ieee } }); return; }
      if (what === "rebuild" && !(await confirmRebuild(gfDev(g)))) return;
      const here = () => state.guide === g && !g.end && gfStep(g) === step;
      const say = (text, busy = false) => { if (!here()) return; g.busy = busy; g.said = text; $("#gfSaid").textContent = text; document.querySelectorAll("#guideDlg [data-do]").forEach((x) => { x.disabled = busy; }); };
      say(t(`guide.do.${what}`), true);
      try {
        const res = await api(what === "rebuild" ? "api/zwave/rebuild" : `api/${what}`, { ieee: g.ieee });
        if (what === "rebuild") { REBUILD.set(g.ieee, res); say(rebuildText(res)); return; }
        if (what === "ping") {
          PING.set(g.ieee, res);
          if (res.ms === undefined) { say(res.timeout ? t("ping.no_reply", { s: res.seconds || 10 }) : res.error || ""); return; }
          // A silent device that still answers has power and a network: its reports are what is missing.
          if (!g.base.offline) { say(t("guide.did.ping", { ms: res.ms })); return; }
          if (!here()) return;
          g.busy = false; g.ms = res.ms; g.did.set(step.key, "done"); guideEnd(g, "fixed"); guidePoll(g);
        } else say(t(`guide.did.${what}`));
      } catch (err) { say(err.message); }
    },
  });
  $("#guideDlg").addEventListener("close", () => { clearTimeout(state.guide?.timer); state.guide = null; });
