// Shepherd sidebar script (removal): "Can I do without this router?", a day with one router unplugged. Loaded on demand (lazy.js).
// Plain scripts with no build step: they share one global scope and index.html loads them in order.
"use strict";
  // ------------------------------------------------------------ can I do without this router?
  // The app runs the test and judges it (api/removal, router_removal.py): it goes on with this dialog closed.
  // state.removal = { ieee, data, error, busy, said } while the dialog is open.
  const RM_POLL = 15000;
  const RM_TONE = { lost: ["alert-circle", "warn"], worse: ["alert", "warn"], fine: ["check-circle", "ok"], partly: ["help-circle-outline", ""], nothing: ["help-circle-outline", ""], early: ["information-outline", ""], failed: ["alert", "warn"] };
  const rmName = (ieee) => nameOf(state.byIeee.get(ieee) || { ieee }) || ieee;
  const rmList = (title, rows) => (rows.length ? `<div class="sub-h">${title}</div><ul class="slog-list rm-list">${rows.map((r) => `<li>${r}</li>`).join("")}</ul>` : "");
  const rmLostRow = (r) => `${devLink(r.ieee)}: ${th(`removal.lost.${r.why}`)}${r.often ? ` ${th("removal.lost.often")}` : ""}`;
  const rmWorseRow = (r) => `${devLink(r.ieee)}: ${th(`removal.worse.${r.why}`, r.why === "drops" ? { n: r.n, usual: r.usual } : { before: r.before, after: r.after })}`;
  // What was seen, with the reasons the answer may be less than sure.
  const rmFindings = (r) => {
    const notes = [
      r.children ? t("removal.children", { n: r.children_heard, total: r.children }) : null,
      r.blips ? t("removal.blips", { n: r.blips }) : null,
      r.ordinary ? t("removal.ordinary", { n: r.ordinary }) : null,
      r.few ? t("removal.few", { n: r.few }) : null,
      r.skipped ? t("removal.skipped", { n: r.skipped }) : null,
      r.away >= 3600 ? t("removal.away", { span: span(r.away) }) : null,
    ].filter(Boolean);
    return `<div class="kv"><div><span>${th("removal.heard")}</span><b class="tnum">${th("removal.of", { n: r.heard, total: r.devices })}</b></div></div>
      ${rmList(th("removal.lost"), r.lost.map(rmLostRow))}${rmList(th("removal.worse"), r.worse.map(rmWorseRow))}
      ${rmList(th("removal.unknown"), r.unknown.map((i) => devLink(i)))}${r.unknown.length ? `<p class="tnote">${th("removal.unknown_note")}</p>` : ""}
      ${rmList(th("removal.moved"), r.moved.map((m) => th("removal.moved_row", { device: devLink(m.ieee), to: devLink(m.to) })))}
      ${notes.length ? `<ul class="slog-list rm-list">${notes.map((n) => `<li>${esc(n)}</li>`).join("")}</ul>` : ""}`;
  };
  const rmHead = (icon, tone, title, text) => `<div class="gf-step"><span class="disc ${tone}">${ic(icon, "s20")}</span><div><h3 id="rmHead" tabindex="-1">${title}</h3>${text.map((x) => `<p>${x}</p>`).join("")}</div></div>`;
  const rmResult = (r) => {
    const [icon, tone] = RM_TONE[r.verdict], n = r.verdict === "lost" ? r.lost.length : r.verdict === "worse" ? r.worse.length : r.unknown.length;
    const ended = r.ended === "done" ? [] : [th(`removal.ended.${r.ended}`, { span: esc(span(r.to - r.from)) })];
    return rmHead(icon, tone, th(`removal.v.${r.verdict}`, { n }), [...ended, th(`removal.v.${r.verdict}_text`)])
      + `<p class="tnote">${esc(`${fmtDate(r.from)} – ${fmtDate(r.to)}`)}</p>${r.verdict === "failed" ? "" : rmFindings(r)}`;
  };
  const rmBefore = (b) => {
    const f = b.forecast, parts = f ? [f.moves ? t("removal.f.moves", { n: f.moves }) : null, f.rejoin ? t("removal.f.rejoin", { n: f.rejoin }) : null, f.orphans ? t("removal.f.orphans", { n: f.orphans }) : null].filter(Boolean) : [];
    return `<div class="sub-h">${th("removal.expected")}</div><p class="tnote rm-text">${esc(!f ? t("removal.f.no_scan") : parts.length ? parts.join(" ") : t("removal.f.none"))}</p>
      <div class="sub-h">${th("removal.now")}</div>${kv([[th("removal.devices"), b.devices], [th("removal.through"), f ? b.children : null], [th("removal.signal"), b.signal], [th("removal.off"), b.off || null]])}`;
  };
  const rmBody = (d) => {
    const test = d.test;
    if (test?.state === "waiting") {
      return rmHead("power-plug-outline", "", th("removal.unplug"), [th(d.tracked ? "removal.unplug_text" : "removal.unplug_untracked"), th("removal.unplug_wait")]) + rmBefore(d.before);
    }
    if (test) {
      const r = test.so_far;
      return rmHead("refresh", "", th("removal.running"), [th("removal.running_text", { ends: esc(fmtDate(test.ends)) }), ...(test.noticed || !d.tracked ? [] : [th("removal.not_noticed")])])
        + `<div class="sub-h">${th("removal.so_far")}</div>${rmFindings(r)}`;
    }
    const [last, ...older] = d.results;
    const past = older.length ? `<div class="sub-h">${th("removal.earlier")}</div><div class="kv">${older.map((r) => `<div><span>${esc(fmtDate(r.to))}</span><b>${th(`removal.short.${r.verdict}`)}</b></div>`).join("")}</div>` : "";
    const why = d.other ? th("removal.no.other", { device: devLink(d.other) }) : d.why_not ? th(`removal.no.${d.why_not}`) : "";
    const no = why ? `<div class="alerts"><div class="alert" style="--a:var(--info)">${ic("information-outline")}<div class="body">${why}</div></div></div>` : "";
    if (last && !state.removal.fresh) return rmResult(last) + no + past;
    return `<div class="rm-intro"><p>${th("removal.intro")}</p><ol><li>${th("removal.how.start")}</li><li>${th("removal.how.unplug")}</li><li>${th("removal.how.watch")}</li></ol><p>${th("removal.quiet")}</p></div>${no}${rmBefore(d.before)}${past}`;
  };
  const renderRemoval = (focus = false) => {
    const s = state.removal, dlg = $("#removalDlg");
    if (!s) return;
    const d = s.data, test = d?.test, dis = s.busy ? "disabled" : "", can = d && !d.why_not && !d.other;
    const btn = (act, label, cls = "") => `<button class="btn ${cls}" data-act="${act}" ${dis}>${th(label)}</button>`;
    const foot = !d ? "" : test ? btn("removal-stop", test.state === "waiting" ? "removal.cancel" : "removal.stop") + (test.state === "waiting" ? btn("removal-unplugged", "removal.did_unplug", "filled") : "")
      : !can ? "" : d.results.length && !s.fresh ? btn("removal-fresh", "removal.again") : btn("removal-start", "removal.start", "filled");
    // Drawn again while someone reads: the place in the text and the focus stay.
    const top = dlg.querySelector(".more-body")?.scrollTop || 0, at = dlg.contains(document.activeElement) ? document.activeElement : null;
    const back = at?.id ? `#${at.id}` : at?.dataset.open ? `[data-open="${CSS.escape(at.dataset.open)}"]` : at?.dataset.act ? `.rep-foot [data-act="${at.dataset.act}"]` : "";
    dlg.innerHTML = `
      <div class="more-head"><button class="icon-btn" data-act="removal-close" aria-label="${esc(t("common.close"))}">${ic("close")}</button><div class="titles"><h2 id="rmTitle">${th("removal.title")}</h2><div class="sub">${esc(rmName(s.ieee))}</div></div></div>
      <div class="more-body gf">${d ? rmBody(d) : s.error ? "" : `<p class="tnote rp-intro">${th("common.loading")}</p>`}</div>
      ${s.error ? `<div class="field-err rm-err" role="alert">${esc(s.error)}</div>` : ""}<div class="rep-foot"><button class="btn" data-act="removal-close">${th("common.close")}</button>${foot}</div>`;
    dlg.querySelector(".more-body").scrollTop = focus ? 0 : top;
    if (focus) (dlg.querySelector("#rmHead") || dlg.querySelector(".more-head .icon-btn")).focus({ preventScroll: true });
    else if (back) dlg.querySelector(back)?.focus({ preventScroll: true });
  };
  const removalLoad = async (focus = false) => {
    const s = state.removal;
    clearTimeout(s.timer);
    let data = null, error = null;
    try { data = await api(`api/removal?ieee=${encodeURIComponent(s.ieee)}`); } catch (err) { error = err.message; }
    if (state.removal !== s) return;
    s.data = data || s.data; s.error = error; s.busy = false;
    renderRemoval(focus);
    removalPoll(s);
  };
  const removalPoll = (s) => {
    clearTimeout(s.timer);
    s.timer = setTimeout(() => { if (state.removal !== s) return; if (document.hidden || s.busy || !s.data?.test) removalPoll(s); else removalLoad(); }, RM_POLL);
  };
  const removalDo = async (what) => {
    const s = state.removal;
    if (!s || s.busy) return;
    s.busy = true; s.error = null; renderRemoval();
    try { await api(`api/removal/${what}`, { ieee: s.ieee }); s.fresh = false; }
    catch (err) { if (state.removal === s) { s.busy = false; s.error = err.message; renderRemoval(); } return; }
    if (state.removal === s) await removalLoad(true);
  };
  Object.assign(actions, {
    "removal-open"(b) {
      const dlg = $("#removalDlg");
      state.removal = { ieee: b.dataset.ieee, data: null, error: null, busy: false, fresh: false };
      renderRemoval();
      if (!dlg.open) dlg.showModal();
      return removalLoad(true);
    },
    "removal-close"() { $("#removalDlg").close(); },
    "removal-start"() { return removalDo("start"); },
    "removal-unplugged"() { return removalDo("unplugged"); },
    "removal-stop"() { return removalDo("stop"); },
    "removal-fresh"() { state.removal.fresh = true; renderRemoval(true); },
  });
  $("#removalDlg").addEventListener("click", (e) => { if (e.target.closest("[data-open]")) $("#removalDlg").close(); });
  $("#removalDlg").addEventListener("close", () => { clearTimeout(state.removal?.timer); state.removal = null; });
