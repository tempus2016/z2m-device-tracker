// Shepherd sidebar script (netchange): a new Zigbee channel or a new coordinator, step by step: the check before and who came back. Loaded on demand (lazy.js), after removal.js.
// Plain scripts with no build step: they share one global scope and index.html loads them in order.
"use strict";
  // ------------------------------------------------------------ a new channel or coordinator
  // The app follows the change and judges it (api/network_change, network_change.py): it goes on with this dialog closed.
  // state.netchange = { net, kind, target, data, error, busy, fresh } while the dialog is open.
  // rmHead and rmList are removal.js's.
  const Z2M_DOCS = "https://www.zigbee2mqtt.io/guide/";
  const NC_DOCS = {
    z2m: { channel: `${Z2M_DOCS}configuration/zigbee-network.html#changing-the-zigbee-channel`, swap: `${Z2M_DOCS}faq/#how-do-i-migrate-from-one-adapter-to-another` },
    zha: { channel: "https://www.home-assistant.io/integrations/zha/#defining-the-zigbee-channel-to-use", swap: "https://www.home-assistant.io/integrations/zha/#migrating-to-a-new-zigbee-adapter-inside-zha" },
  };
  const NC_PATH_TONE = { keep: ["check-circle", "ok"], maybe: ["alert", "warn"], repair: ["alert-circle", "warn"], unknown: ["help-circle-outline", ""] };
  const ncDocs = (d) => `<p class="tnote"><a href="${NC_DOCS[d.stack][d.kind]}" target="_blank" rel="noopener">${th(`netchange.docs.${d.stack}`)}</a></p>`;
  const ncLine = (icon, tone, text) => `<div class="adv"><span class="state-ic" style="color:var(--${tone === "ok" ? "success" : tone === "warn" ? "warning" : "info"})">${ic(icon)}</span><div class="text">${text}</div></div>`;
  const ncWhy = (w) => t(`netchange.why.${w.why}`, w.why === "weak" ? { lqi: w.lqi } : w.why === "drops" ? { n: w.n } : { date: w.at ? fmtDate(w.at, false) : "", model: w.model || "" });
  // A long list opens on demand.
  const ncList = (title, rows, note = "") => {
    if (!rows.length) return "";
    const text = note ? `<p class="tnote">${note}</p>` : "";
    return rows.length <= 8 ? rmList(title, rows) + text
      : `<details class="sec-more"><summary>${title} (${rows.length})</summary><ul class="slog-list rm-list">${rows.map((r) => `<li>${r}</li>`).join("")}</ul></details>${text}`;
  };
  const ncBackup = (d) => {
    const b = d.backup;
    if (b.state === "ok") return ncLine("check-circle", "ok", th("netchange.backup.ok", { when: esc(relTime(b.date)) }));
    if (b.state === "problem") return ncLine("alert", "warn", th(`issue.${b.msg}.detail`, Object.fromEntries(Object.entries(b.params).map(([k, v]) => [k, typeof v === "string" ? esc(v) : v]))));
    return ncLine("help-circle-outline", "", th(`netchange.backup.unseen_${d.stack}`));
  };
  const ncTargets = (d) => {
    const pick = state.netchange.target, name = (k) => t(`netchange.target.${k}`);
    return `<div class="set-row"><div class="text"><div class="t1">${th("netchange.target.label")}</div><div class="t2">${th("netchange.target.now", { adapter: esc(ADAPTERS[d.now.adapter] || d.now.adapter || t("common.unknown")) })}</div></div>
      <div class="ctl"><select class="field" id="ncTarget" style="max-width:100%;min-width:0" aria-label="${esc(t("netchange.target.label"))}"><option value="">${th("netchange.target.choose")}</option>${Object.keys(d.paths).map((k) => `<option value="${k}" ${k === pick ? "selected" : ""}>${esc(name(k))}</option>`).join("")}</select></div></div>`;
  };
  const ncPath = (d, target) => {
    const way = target ? d.paths[target] : null;
    return way ? ncLine(...NC_PATH_TONE[way], th(`netchange.path.${d.stack}_${way}`)) : "";
  };
  const ncRisk = (d) => {
    const { risk, sleepy, devices } = d.before;
    const slow = sleepy.map((s) => `${devLink(s.ieee)}: ${s.wait ? th("netchange.sleepy_wait", { span: esc(span(s.wait)) }) : th("netchange.sleepy_never")}`);
    return ncList(th("netchange.risk"), risk.map((r) => `${devLink(r.ieee)}: ${esc(r.why.map(ncWhy).join(" "))}`), th(`netchange.risk_note_${d.kind}`))
      + (risk.length ? "" : `<div class="sub-h">${th("netchange.risk")}</div><p class="tnote rm-text">${th("netchange.risk_none", { n: devices })}</p>`)
      + ncList(th("netchange.sleepy"), slow, th(`netchange.sleepy_note_${d.stack}`));
  };
  const ncChannel = (d) => {
    const support = d.support === "yes" ? "" : ncLine(d.support === "no" ? "alert" : "help-circle-outline", d.support === "no" ? "warn" : "", th(`netchange.support.${d.support}`));
    const free = d.channels.length ? th(d.wifi ? "netchange.pick_clear" : "netchange.pick_no_wifi", { channels: esc(listOf(d.channels)) }) : th("netchange.pick_none");
    return support + ncLine("signal", "", free);
  };
  const ncBefore = (d, target) => `<div class="sub-h">${th("netchange.check")}</div><div class="advice">${d.kind === "swap" ? ncPath(d, target) : ncChannel(d)}${ncBackup(d)}</div>${ncRisk(d)}`;
  // What to do, in order. The user does it: Shepherd only watches.
  const ncSteps = (d, target) => {
    const way = d.kind === "swap" && d.stack === "z2m" ? (d.paths[target] === "repair" ? "swap_repair" : "swap_keep") : `${d.kind}`;
    const steps = { z2m: { channel: 3, swap_keep: 5, swap_repair: 3 }, zha: { channel: 3, swap: 4 } }[d.stack][way];
    return `<div class="rm-intro"><ol>${[...Array(steps).keys()].map((i) => `<li>${th(`netchange.do.${d.stack}_${way}.${i + 1}`, { ieee: esc(d.now.ieee || t("common.unknown")) })}</li>`).join("")}</ol></div>${ncDocs(d)}`;
  };
  // From and to: the channel, or what is different about the coordinator.
  const ncChange = (kind, was, now) => {
    if (kind === "channel") return was.channel && now.channel ? t("netchange.from_to", { from: was.channel, to: now.channel }) : "";
    return was.type && now.type && was.type !== now.type ? t("netchange.from_to", { from: was.type, to: now.type }) : "";
  };
  const ncModel = (r) => (r.model ? ` <span class="muted">${esc(r.model)}</span>` : "");
  const ncFindings = (r, ended) => {
    const wait = ended ? r.silent.map((i) => devLink(i)) : r.waiting.map((w) => `${devLink(w.ieee)}: ${w.due ? th("netchange.due", { date: esc(fmtDate(w.due)) }) : th("netchange.due_never")}`);
    return `<div class="kv"><div><span>${th("netchange.back")}</span><b class="tnum">${th("removal.of", { n: r.back, total: r.total })}</b></div></div>
      ${ncList(th("netchange.need"), r.check.map((c) => `${devLink(c.ieee)}${ncModel(c)}: ${th(`netchange.need.${c.why}`)}`))}
      ${r.check.length ? `<div class="rm-intro"><ol>${[1, 2, 3].map((i) => `<li>${th(`netchange.help.${i}`)}</li>`).join("")}</ol></div>` : ""}
      ${ncList(th("netchange.waiting"), wait, th("netchange.waiting_note"))}
      ${ncList(th("netchange.paired"), r.paired.map((p) => devLink(p.ieee) + ncModel(p)))}
      ${ncList(th("netchange.was_off"), r.off.map((i) => devLink(i)), th("netchange.was_off_note"))}
      ${r.away >= 3600 ? `<p class="tnote">${th("netchange.away", { span: esc(span(r.away)) })}</p>` : ""}`;
  };
  const ncNewNet = (yes) => (yes ? `<div class="alerts"><div class="alert" style="--a:var(--warning)">${ic("alert")}<div class="body">${th("netchange.new_network")}</div></div></div>` : "");
  const ncResult = (r) => {
    const open = r.check.length + r.silent.length, all = !open;
    return rmHead(all ? "check-circle" : "alert", all ? "ok" : "warn", all ? th("netchange.end.all") : th("netchange.end.some", { n: open }), [...(r.ended === "stopped" ? [th("netchange.end.stopped", { span: esc(span(r.to - r.at)) })] : []), ...(all ? [] : [th("netchange.end.some_text")])])
      + `<p class="tnote">${esc([ncChange(r.kind, r.was, r.became), `${fmtDate(r.at)} – ${fmtDate(r.to)}`].filter(Boolean).join(" · "))}</p>${ncNewNet(r.new_network && !all)}${ncFindings(r, true)}`;
  };
  const ncBody = (d) => {
    const s = state.netchange, run = d.test;
    if (run?.state === "waiting") {
      return rmHead("swap-horizontal", "", th(`netchange.now.${d.kind}`), [th(`netchange.now.${d.kind}_text`), th("netchange.now.wait")]) + ncSteps(d, run.target) + ncBefore(d, run.target);
    }
    if (run) {
      const stale = d.last_seen_off ? ncLine("information-outline", "", th("netchange.last_seen_off")) : "";
      return rmHead("refresh", "", th("netchange.running"), [[ncChange(d.kind, run.was, d.now), fmtDate(run.at)].filter(Boolean).map(esc).join(" · "), th("netchange.running_text", { ends: esc(fmtDate(run.ends)) })])
        + ncNewNet(run.new_network) + (stale ? `<div class="advice">${stale}</div>` : "") + ncFindings(run.so_far, false);
    }
    const [last, ...older] = d.results;
    const past = older.length ? `<div class="sub-h">${th("netchange.earlier")}</div><div class="kv">${older.map((r) => `<div><span>${esc(fmtDate(r.at))}</span><b>${th("netchange.earlier_row", { n: r.back, total: r.total })}</b></div>`).join("")}</div>` : "";
    const why = d.other ? th(`netchange.no.other_${d.other}`) : d.why_not ? th(`netchange.no.${d.why_not}`) : "";
    const no = why ? `<div class="alerts"><div class="alert" style="--a:var(--info)">${ic("information-outline")}<div class="body">${why}</div></div></div>` : "";
    if (last && !s.fresh) return ncResult(last) + no + past;
    return `<div class="rm-intro"><p>${th(`netchange.intro.${d.kind}`)}</p><p>${th("netchange.quiet")}</p></div>${no}${d.kind === "swap" ? ncTargets(d) : ""}${ncBefore(d, s.target)}${ncDocs(d)}${past}`;
  };
  const renderNetChange = (focus = false) => {
    const s = state.netchange, dlg = $("#changeDlg");
    if (!s) return;
    const d = s.data, run = d?.test, dis = s.busy ? "disabled" : "", can = d && !d.why_not && !d.other;
    const btn = (act, label, cls = "") => `<button class="btn ${cls}" data-act="${act}" ${dis}>${th(label)}</button>`;
    const foot = !d ? "" : run ? btn("netchange-stop", run.state === "waiting" ? "common.cancel" : "netchange.stop") + (run.state === "waiting" && d.kind === "swap" ? btn("netchange-changed", "netchange.did", "filled") : "")
      : !can ? "" : d.results.length && !s.fresh ? btn("netchange-fresh", "netchange.again") : btn("netchange-start", "netchange.start", "filled");
    // Drawn again while someone reads: the place in the text, the opened lists and the focus stay.
    const top = dlg.querySelector(".more-body")?.scrollTop || 0, at = dlg.contains(document.activeElement) ? document.activeElement : null;
    const back = at?.id ? `#${at.id}` : at?.dataset.open ? `[data-open="${CSS.escape(at.dataset.open)}"]` : at?.dataset.act ? `.rep-foot [data-act="${at.dataset.act}"]` : "";
    const opened = [...dlg.querySelectorAll("details[open]")].map((x) => x.querySelector("summary").textContent.replace(/ \(\d+\)$/, ""));
    dlg.innerHTML = `
      <div class="more-head"><button class="icon-btn" data-act="netchange-close" aria-label="${esc(t("common.close"))}">${ic("close")}</button><div class="titles"><h2 id="ncTitle">${th(`netchange.title.${s.kind}`)}</h2><div class="sub">${th("net.network", { name: esc(netLabel(s.net)) })}</div></div></div>
      <div class="more-body gf">${d ? ncBody(d) : s.error ? "" : `<p class="tnote rp-intro">${th("common.loading")}</p>`}</div>
      ${s.error ? `<div class="field-err rm-err" role="alert">${esc(s.error)}</div>` : ""}<div class="rep-foot"><button class="btn" data-act="netchange-close">${th("common.close")}</button>${foot}</div>`;
    dlg.querySelectorAll("details").forEach((x) => { if (opened.includes(x.querySelector("summary").textContent.replace(/ \(\d+\)$/, ""))) x.open = true; });
    dlg.querySelector(".more-body").scrollTop = focus ? 0 : top;
    if (focus) (dlg.querySelector("#rmHead") || dlg.querySelector(".more-head .icon-btn")).focus({ preventScroll: true });
    else if (back) dlg.querySelector(back)?.focus({ preventScroll: true });
  };
  const netChangeLoad = async (focus = false) => {
    const s = state.netchange;
    clearTimeout(s.timer);
    let data = null, error = null;
    try { data = await api(`api/network_change?net=${encodeURIComponent(s.net)}&kind=${s.kind}`); } catch (err) { error = err.message; }
    if (state.netchange !== s) return;
    s.data = data || s.data; s.error = error; s.busy = false;
    renderNetChange(focus);
    netChangePoll(s);
  };
  const netChangePoll = (s) => {
    clearTimeout(s.timer);
    s.timer = setTimeout(() => { if (state.netchange !== s) return; if (document.hidden || s.busy || !s.data?.test) netChangePoll(s); else netChangeLoad(); }, RM_POLL);
  };
  const netChangeDo = async (what) => {
    const s = state.netchange;
    if (!s || s.busy) return;
    s.busy = true; s.error = null; renderNetChange();
    try { await api(`api/network_change/${what}`, { net: s.net, kind: s.kind, target: s.target || null }); s.fresh = false; }
    catch (err) { if (state.netchange === s) { s.busy = false; s.error = err.message; renderNetChange(); } return; }
    load();
    if (state.netchange === s) await netChangeLoad(true);
  };
  Object.assign(actions, {
    "netchange-open"(b) {
      const dlg = $("#changeDlg");
      state.netchange = { net: b.dataset.net, kind: b.dataset.kind, target: "", data: null, error: null, busy: false, fresh: false };
      renderNetChange();
      if (!dlg.open) dlg.showModal();
      return netChangeLoad(true);
    },
    "netchange-close"() { $("#changeDlg").close(); },
    "netchange-start"() { return netChangeDo("start"); },
    "netchange-changed"() { return netChangeDo("changed"); },
    "netchange-stop"() { return netChangeDo("stop"); },
    "netchange-fresh"() { state.netchange.fresh = true; renderNetChange(true); },
  });
  $("#changeDlg").addEventListener("change", (e) => { if (e.target.id === "ncTarget") { state.netchange.target = e.target.value; renderNetChange(); } });
  $("#changeDlg").addEventListener("click", (e) => { if (e.target.closest("[data-open]")) $("#changeDlg").close(); });
  $("#changeDlg").addEventListener("close", () => { clearTimeout(state.netchange?.timer); state.netchange = null; });
