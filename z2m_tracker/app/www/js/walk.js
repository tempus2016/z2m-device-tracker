// Shepherd sidebar script (walk): the walk test, one device carried from room to room with a phone. Loaded on demand (lazy.js).
// Plain scripts with no build step: they share one global scope and index.html loads them in order.
"use strict";
  // ------------------------------------------------------------ deciding (pure: tests/test_walk.py runs it in node)
  const WK_RANK = { good: 0, weak: 1, none: 2 };
  const WK_POINTS = 10; // link quality points that count as a difference between two walks
  // The rooms of two walks side by side: better, worse or same in the later one, or only in one of them.
  const walkCompare = (before, after) => {
    const key = (r) => r.room.toLowerCase(), old = new Map(before.rooms.map((r) => [key(r), r]));
    const rows = after.rooms.map((b) => {
      const a = old.get(key(b)); old.delete(key(b));
      if (!a) return { room: b.room, a: null, b, change: "new" };
      const step = WK_RANK[a.verdict] - WK_RANK[b.verdict], lqi = a.lqi === null || b.lqi === null ? 0 : b.lqi - a.lqi;
      return { room: b.room, a, b, change: step ? (step > 0 ? "better" : "worse") : Math.abs(lqi) < WK_POINTS ? "same" : lqi > 0 ? "better" : "worse" };
    });
    return [...rows, ...[...old.values()].map((a) => ({ room: a.room, a, b: null, change: "gone" }))];
  };
  // The rooms to offer: Home Assistant's areas, the devices' areas and those of this walk, once each.
  const walkRooms = (...lists) => {
    const seen = new Map();
    for (const name of lists.flat()) if (name && !seen.has(name.toLowerCase())) seen.set(name.toLowerCase(), name);
    return [...seen.values()].sort((a, b) => a.localeCompare(b));
  };
  if (typeof module !== "undefined" && module.exports) module.exports = { walkCompare, walkRooms };

  // ------------------------------------------------------------ the page
  // The app holds the walk and its readings (api/walk, tracker_walk.py). It only asks the device while this
  // dialog calls api/walk/look, so closing it, or a phone that locks, stops the questions by itself.
  // state.walk = { data, pick, find, show, with, error, lost, busy, timer, drawn, said } while the dialog is open.
  const WK_POLL = 2000;
  const WK_ICON = { good: ["check-circle", "ok"], weak: ["alert", "warn"], none: ["alert-circle", "bad"] };
  const wkName = (ieee, name) => nameOf(state.byIeee.get(ieee)) || name || ieee;
  const wkSignal = (r) => [r.lqi === null ? null : t("walk.lqi", { n: r.lqi }), r.asked ? t("walk.answered", { n: r.answered, total: r.asked }) : null, r.ms === null ? null : `${r.ms} ms`].filter(Boolean).join(" · ");
  const wkVerdict = (r) => `<span class="wk-v ${WK_ICON[r.verdict][1]}">${ic(WK_ICON[r.verdict][0], "s18")}${th(`walk.v.${r.verdict}`)}</span>`;
  const wkVia = (ieee) => { const p = state.byIeee.get(ieee); return p?.type === "Coordinator" ? t("walk.coordinator") : wkName(ieee); };
  // What the result of a room means, and what it doesn't. The router it had in the room before is `was`.
  const wkWhy = (r, was) => [
    t(`walk.why.${r.why}`),
    r.verdict !== "good" ? t("walk.try_again") : "",
    r.parent && was && r.parent !== was ? t("walk.switched", { router: wkVia(r.parent) }) : "",
  ].filter(Boolean).join(" ");

  const wkAlert = (text, icon = "information-outline", tone = "info") => `<div class="alert" style="--a:var(--${tone})">${ic(icon)}<div class="body">${text}</div></div>`;
  const wkStart = (s) => {
    const d = s.data, devs = new Map(d.devices.map((x) => [x.ieee, x])), pick = devs.get(s.pick);
    const kept = d.walks.length ? `<div class="sub-h">${th("walk.kept")}</div><div class="wk-list">${d.walks.map((w) => `<button class="wk-pick" data-act="walk-show" data-id="${esc(w.id)}">${ic("history")}<span><b>${esc(fmtDate(w.from))}</b><small>${esc(wkName(w.ieee, w.name))} · ${th("walk.rooms_n", { n: w.rooms.length })}</small></span></button>`).join("")}</div><p class="tnote">${th("walk.kept_note", { n: d.max })}</p>` : "";
    if (pick) {
      return `<div class="wk-intro"><h3 id="wkHead" tabindex="-1">${esc(wkName(pick.ieee))}</h3>
        <ol>${[pick.mode === "ask" ? "walk.how.plug" : "walk.how.carry", "walk.how.tap", pick.mode === "ask" ? "walk.how.ask" : "walk.how.press"].map((k) => `<li>${th(k)}</li>`).join("")}</ol>
        <p>${th(pick.mode === "ask" ? "walk.from_ask" : "walk.from_wait")}</p>
        <p>${th(state.byIeee.get(pick.ieee)?.critical ? "walk.critical" : "walk.hold")}</p></div>
        <details class="wk-more"><summary>${th("walk.read")}</summary><p>${th("walk.read_hop")}</p><p>${th("walk.sticky")}</p></details>${kept}`;
    }
    const asked = s.pick ? wkAlert(th("walk.not_this")) : "";
    return `<div class="wk-intro"><h3 id="wkHead" tabindex="-1">${th("walk.choose")}</h3><p>${th("walk.intro")}</p></div>${asked ? `<div class="alerts">${asked}</div>` : ""}
      ${devs.size ? `<div class="wk-find"><input class="field" type="search" id="wkFind" aria-label="${esc(t("walk.find"))}" placeholder="${esc(t("walk.find"))}" value="${esc(s.find)}" autocomplete="off"></div><div class="wk-list" id="wkPicks">${wkPicks(s)}</div><p class="tnote">${th("walk.left_out")}</p>` : emptyState("signal", th("walk.no_devices"), `<p>${th("walk.no_devices_text")}</p>`)}${kept}`;
  };
  const wkPicks = (s) => {
    const q = s.find.trim().toLowerCase();
    const rows = s.data.devices.map((x) => ({ ...x, name: wkName(x.ieee), area: state.byIeee.get(x.ieee)?.area || "" }))
      .filter((x) => !q || `${x.name} ${x.area}`.toLowerCase().includes(q)).sort((a, b) => a.name.localeCompare(b.name));
    return rows.length ? rows.map((x) => `<button class="wk-pick" data-act="walk-pick" data-ieee="${esc(x.ieee)}">${ic(x.mode === "ask" ? "power-plug" : "gesture-tap-button")}<span><b>${esc(x.name)}</b><small>${[x.area ? esc(x.area) : "", th(`walk.mode.${x.mode}`)].filter(Boolean).join(" · ")}</small></span></button>`).join("") : `<p class="tnote">${th("walk.no_match")}</p>`;
  };

  // The table of one walk, or of two side by side.
  const wkCell = (r) => (r ? `${wkVerdict(r)}<small>${esc(wkSignal(r))}</small>` : "–");
  const wkTable = (w) => `<table class="wk-table"><thead><tr><th scope="col">${th("walk.room")}</th><th scope="col">${th("walk.result")}</th></tr></thead><tbody>${w.rooms.map((r) => `<tr><th scope="row">${esc(r.room)}</th><td>${wkCell(r)}</td></tr>`).join("")}</tbody></table>`;
  const wkBoth = (a, b) => `<table class="wk-table both"><thead><tr><th scope="col">${th("walk.room")}</th><th scope="col">${esc(fmtDate(a.from, false))}</th><th scope="col">${esc(fmtDate(b.from, false))}</th></tr></thead><tbody>${walkCompare(a, b).map((x) => `<tr><th scope="row">${esc(x.room)}<small class="wk-c ${x.change}">${th(`walk.change.${x.change}`)}</small></th><td>${wkCell(x.a)}</td><td>${wkCell(x.b)}</td></tr>`).join("")}</tbody></table>`;
  const wkResult = (s) => {
    const w = s.data.walks.find((x) => x.id === s.show), others = s.data.walks.filter((x) => x !== w), o = others.find((x) => x.id === s.with);
    const [a, b] = o && o.from > w.from ? [w, o] : [o, w];
    const pick = others.length ? `<label class="wk-with">${th("walk.compare")}<select class="field" id="wkWith"><option value="">${th("walk.compare_none")}</option>${others.map((x) => `<option value="${esc(x.id)}" ${x === o ? "selected" : ""}>${esc(`${fmtDate(x.from)} · ${wkName(x.ieee, x.name)}`)}</option>`).join("")}</select></label>` : "";
    return `<div class="wk-intro"><h3 id="wkHead" tabindex="-1">${esc(wkName(w.ieee, w.name))}</h3><p>${esc(fmtDate(w.from))} · ${th("walk.rooms_n", { n: w.rooms.length })}</p></div>${pick}
      ${o && o.ieee !== w.ieee ? `<div class="alerts">${wkAlert(th("walk.other_device"), "alert", "warning")}</div>` : ""}${o ? wkBoth(a, b) : wkTable(w)}
      <p class="tnote">${th("walk.sticky")} ${th("walk.read_hop")}</p>`;
  };

  // While walking. The number and the line under it change in place; the room buttons only when a result does.
  const wkCount = (r) => [t("walk.count", { n: r.room.n, need: r.room.need }), r.live ? `${t("walk.lqi", { n: Math.round(r.live.lqi) })}.` : ""].filter(Boolean).join(" ");
  const wkNow = (r) => {
    const room = r.room, last = r.rooms[r.rooms.length - 1], before = r.rooms[r.rooms.length - 2];
    if (!room && !last) return { tone: "", title: t("walk.go"), text: t(r.mode === "ask" ? "walk.go_ask" : "walk.go_wait") };
    if (!room) return { tone: WK_ICON[last.verdict][1], title: `${last.room}: ${t(`walk.v.${last.verdict}`)}`, text: `${wkSignal(last)}${wkSignal(last) ? ". " : ""}${wkWhy(last, before?.parent)}` };
    if (room.paused) return { tone: "warn", title: room.room, text: t("walk.paused") };
    if (room.error) return { tone: "warn", title: room.room, text: t("walk.refused", { error: room.error }) };
    if (r.mode === "wait") return { tone: "", title: room.room, text: `${t(r.battery ? "walk.press" : "walk.press_mains")}${room.n ? ` ${wkCount(r)}` : ""}` };
    return { tone: "", title: room.room, text: room.n ? wkCount(r) : t(room.tries ? "walk.no_reply_yet" : "walk.asking") };
  };
  const wkNumber = (r) => (r.live ? `<b>${Math.round(r.live.lqi)}</b><small>${th("walk.of")}<br>${r.live.age < 5 ? th("walk.just_now") : th("walk.ago", { span: esc(span(r.live.age)) })}</small>` : `<b>–</b><small>${th("walk.no_reading")}</small>`);
  const wkParent = (r) => (r.parent ? t("walk.via", { router: wkVia(r.parent) }) : t("walk.via_unknown"));
  const wkGrid = (r) => {
    const done = new Map(r.rooms.map((x) => [x.room.toLowerCase(), x])), here = r.room?.room.toLowerCase();
    return walkRooms(r.room ? [r.room.room] : [], r.rooms.map((x) => x.room), (state.areas || []).map((a) => a.name), state.data.devices.map((d) => d.area)).map((name) => {
      const x = done.get(name.toLowerCase()), on = name.toLowerCase() === here;
      return `<button class="wk-room ${on ? "on" : ""}" data-act="walk-room" data-room="${esc(name)}" aria-pressed="${on}"><b>${esc(name)}</b>${on ? `<span class="wk-v">${ic("map-marker-outline", "s18")}${th("walk.here")}</span>` : x ? wkVerdict(x) : ""}</button>`;
    }).join("");
  };
  const wkRunning = (s, r) => `<div class="wk-live" id="wkLive"><div class="wk-num" id="wkNum" aria-hidden="true"></div>
      <div class="wk-say" role="status" aria-live="polite" aria-atomic="true"><h3 id="wkHead" tabindex="-1"></h3><p id="wkText"></p></div>
      <p class="wk-via" id="wkVia"></p><button class="btn outlined" id="wkUnheard" data-act="walk-unheard" hidden>${th("walk.unheard")}</button></div>
    ${r.no_signal ? `<div class="alerts">${wkAlert(th("walk.no_signal"))}</div>` : ""}${r.critical ? `<div class="alerts">${wkAlert(th("walk.critical"), "alert", "warning")}</div>` : ""}
    <div class="sub-h">${th("walk.where")}</div><div class="wk-rooms" id="wkRooms"></div>
    <form class="wk-other" id="wkOther"><input class="field" id="wkRoom" maxlength="60" aria-label="${esc(t("walk.other"))}" placeholder="${esc(t("walk.other"))}" autocomplete="off"><button class="btn outlined" type="submit">${th("walk.measure")}</button></form>`;
  const wkSet = (id, html, text = false) => { const el = $(id); if (el && el[text ? "textContent" : "innerHTML"] !== html && el.wkWas !== html) { el[text ? "textContent" : "innerHTML"] = html; el.wkWas = html; } };
  const wkPatch = (s) => {
    const r = s.data.running, now = wkNow(r);
    $("#wkLive").className = `wk-live ${s.lost ? "" : now.tone}`;
    wkSet("#wkNum", wkNumber(r));
    wkSet("#wkHead", s.lost ? t("walk.lost") : now.title, true);
    wkSet("#wkText", s.lost ? t("walk.lost_text") : now.text, true);
    wkSet("#wkVia", wkParent(r), true);
    $("#wkUnheard").hidden = !(r.mode === "wait" && r.room && !r.room.paused && !r.room.n);
    const grid = wkGrid(r), box = $("#wkRooms");
    if (box.wkWas !== grid) {
      const at = box.contains(document.activeElement) ? document.activeElement.dataset.room : null;
      wkSet("#wkRooms", grid);
      if (at) box.querySelector(`[data-room="${CSS.escape(at)}"]`)?.focus({ preventScroll: true });
    }
  };

  const renderWalk = (focus = false) => {
    const s = state.walk, dlg = $("#walkDlg");
    if (!s) return;
    const d = s.data, r = d?.running, w = d && !r && d.walks.find((x) => x.id === s.show), dis = s.busy ? "disabled" : "";
    const pick = d && !r && !w && d.devices.some((x) => x.ieee === s.pick);
    // The same page as on screen: only what changed is touched, so typing, focus and the reader stay put.
    const page = !d ? "wait" : r ? `run ${r.id}` : w ? `show ${w.id}` : pick ? `pick ${s.pick}` : "list";
    if (r && s.drawn === page && !focus) { wkPatch(s); wkError(s); return; }
    const btn = (act, label, cls = "", extra = "") => `<button class="btn ${cls}" data-act="${act}" ${extra} ${dis}>${th(label)}</button>`;
    const foot = !d ? "" : r ? `${r.rooms.length ? "" : btn("walk-drop", "walk.cancel")}${btn("walk-stop", "walk.finish", "filled")}`
      : w ? `${btn("walk-delete", "walk.delete", "danger")}${btn("walk-back", "walk.all")}` : pick ? `${btn("walk-back", "walk.other_device_pick")}${btn("walk-start", "walk.start", "filled")}` : "";
    const top = s.drawn === page && !focus ? dlg.querySelector(".more-body")?.scrollTop || 0 : 0;
    dlg.innerHTML = `
      <div class="more-head"><button class="icon-btn" data-act="walk-close" aria-label="${esc(t("common.close"))}">${ic("close")}</button><div class="titles"><h2 id="wkTitle">${th("walk.title")}</h2>${r ? `<div class="sub">${esc(wkName(r.ieee, r.name))}</div>` : ""}</div></div>
      <div class="more-body wk">${state.data?.demo ? `<div class="alerts">${wkAlert(th("walk.demo"))}</div>` : !d ? (s.error ? "" : `<p class="tnote">${th("common.loading")}</p>`) : r ? wkRunning(s, r) : w ? wkResult(s) : wkStart(s)}</div>
      <div class="field-err wk-err" id="wkErr" role="alert"></div>${foot ? `<div class="rep-foot wk-foot">${foot}</div>` : ""}`;
    s.drawn = page;
    if (r) wkPatch(s);
    wkError(s);
    dlg.querySelector(".more-body").scrollTop = top;
    if (focus) (dlg.querySelector("#wkHead") || dlg.querySelector(".icon-btn")).focus({ preventScroll: true });
  };
  const wkError = (s) => wkSet("#wkErr", s.error || "", true);

  // Keep the screen on while walking. Browsers offer it on a secure page only, and may say no: then it just isn't.
  let wkLock = null;
  const wkAwake = async (on) => {
    try {
      if (on && !wkLock && !document.hidden && navigator.wakeLock) {
        const lock = await navigator.wakeLock.request("screen");
        if (!state.walk?.data?.running) { lock.release(); return; }
        wkLock = lock;
        lock.addEventListener("release", () => { if (wkLock === lock) wkLock = null; });
      } else if (!on && wkLock) { const lock = wkLock; wkLock = null; await lock.release(); }
    } catch (err) { /* not allowed here: the walk resumes after the phone was locked */ }
  };

  const walkLoad = async (focus = false) => {
    const s = state.walk;
    if (!s || state.data?.demo) return;
    clearTimeout(s.timer);
    const id = s.data?.running?.id, turn = s.turn;
    let data = null, error = null;
    // The page shows a stored copy: the app isn't reachable, so there is nothing to look at.
    try { if (state.stale) throw new Error(t("walk.lost")); data = id ? await api("api/walk/look", { id }) : await api("api/walk"); }
    catch (err) {
      error = err.message;
      // Ended elsewhere, or by its time limit: show what was kept. No answer at all: the phone lost its connection.
      if (id) { try { data = await api("api/walk"); error = null; } catch (e) { /* tried again below */ } }
    }
    if (state.walk !== s || turn !== s.turn) return;
    s.lost = Boolean(error && id);
    if (data) { s.error = null; if (id && !data.running) { s.show = id; focus = true; } s.data = data; }
    else if (!id) s.error = error;
    renderWalk(focus);
    wkAwake(Boolean(s.data?.running));
    walkPoll(s);
  };
  const walkPoll = (s) => {
    clearTimeout(s.timer);
    if (!s.data?.running) return;
    s.timer = setTimeout(() => { if (state.walk === s && !document.hidden && !s.busy) walkLoad(); }, WK_POLL);
  };
  const walkDo = async (what, body, then) => {
    const s = state.walk;
    if (!s || s.busy) return;
    // An answer still on its way describes the time before this tap.
    s.busy = true; s.error = null; s.turn += 1;
    let done = null;
    try { done = await api(`api/walk/${what}`, body); } catch (err) { s.error = err.message; }
    if (state.walk !== s) return;
    s.busy = false;
    if (done) then?.(s, done);
    const error = s.error;
    await walkLoad(Boolean(done) && what !== "room" && what !== "unheard");
    if (error && state.walk === s) { s.error = error; wkError(s); }
  };
  const walkRoom = (room) => {
    const r = state.walk?.data?.running;
    if (!r || !room) return;
    return walkDo("room", { id: r.id, room });
  };
  Object.assign(actions, {
    async "walk-open"(b) {
      const dlg = $("#walkDlg");
      state.walk = { data: null, pick: b.dataset.ieee || null, find: "", show: null, with: "", error: null, lost: false, busy: false, turn: 0 };
      renderWalk();
      if (!dlg.open) dlg.showModal();
      if (!state.data?.demo) await loadAreas();
      return walkLoad(true);
    },
    "walk-close"() { $("#walkDlg").close(); },
    "walk-pick"(b) { state.walk.pick = b.dataset.ieee; renderWalk(true); },
    "walk-back"() { Object.assign(state.walk, { pick: null, show: null, with: "" }); renderWalk(true); },
    "walk-show"(b) { state.walk.show = b.dataset.id; state.walk.with = ""; renderWalk(true); },
    "walk-start"() { return walkDo("start", { ieee: state.walk.pick }, () => load()); },
    "walk-room"(b) { return walkRoom(b.dataset.room); },
    "walk-unheard"() { return walkDo("unheard", { id: state.walk.data.running.id }); },
    "walk-stop"() { const id = state.walk.data.running.id; return walkDo("stop", { id }, (s, done) => { Object.assign(s, { data: null, pick: null, show: done.kept ? id : null }); load(); }); },
    "walk-drop"() { return walkDo("stop", { id: state.walk.data.running.id, keep: false }, (s) => { s.data = null; load(); }); },
    async "walk-delete"() {
      const id = state.walk.show;
      if (!(await confirmDialog({ title: t("walk.delete_title"), html: `<p>${th("walk.delete_text")}</p>`, ok: t("walk.delete"), danger: true }))) return;
      return walkDo("delete", { id }, (s) => { s.show = null; s.with = ""; });
    },
  });
  $("#walkDlg").addEventListener("input", (e) => { if (e.target.id === "wkFind") { state.walk.find = e.target.value; $("#wkPicks").innerHTML = wkPicks(state.walk); } });
  $("#walkDlg").addEventListener("change", (e) => { if (e.target.id === "wkWith") { state.walk.with = e.target.value; renderWalk(); $("#wkWith").focus(); } });
  $("#walkDlg").addEventListener("submit", (e) => { if (e.target.id !== "wkOther") return; e.preventDefault(); const el = $("#wkRoom"), room = el.value.trim(); if (room) { el.value = ""; el.blur(); walkRoom(room); } });
  $("#walkDlg").addEventListener("close", () => { clearTimeout(state.walk?.timer); state.walk = null; wkAwake(false); });
  // Back from a locked phone or another app: look at once. The app pauses the open room after a longer time away.
  document.addEventListener("visibilitychange", () => { if (state.walk?.data?.running && !document.hidden && !state.walk.busy) walkLoad(); });
