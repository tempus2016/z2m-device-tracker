// Shepherd sidebar script (playback): the network map played through its stored routing scans. Loaded with the Network part (lazy.js).
// Plain scripts with no build step: they share one global scope and index.html loads them in order.
"use strict";
  // ------------------------------------------------------------ map playback
  // PB[bt] exists while the player is open: { at: the scan picked, shown: the scan on the map, frames: Map of
  // loaded frames by scan time, devices and home (scan_playback.py), playing, timer, job, err }.
  // Frames come a few at a time from api/scans/frames, one request at a time, and stay loaded until it closes.
  const PB = {};
  const PB_STEP = 8;
  const PB_SPEED = { slow: 5000, normal: 2500, fast: 1000 };
  let pbSpeed = Object.hasOwn(PB_SPEED, store.get("z2mt.mapPlay") || "") ? store.get("z2mt.mapPlay") : "normal";
  // How a dot can be marked, and up to how many marked dots also show their name.
  const PB_DOTS = ["out", "gone", "in", "moved"];
  const PB_NAMES = 12;
  // Rows of one kind before the rest folds away.
  const PB_ROWS = 6;
  const pbOpen = (bt) => !!PB[bt] && MAP.layout !== "floor";
  const pbReady = (bt) => pbOpen(bt) && !!PB[bt].frames.get(PB[bt].shown);
  const pbTimes = (bt) => state.data.scan_times?.[bt] || [];
  // A scan that is no longer kept counts as the latest one.
  const pbIndex = (bt) => { const n = pbTimes(bt), i = n.indexOf(PB[bt].at); return i < 0 ? n.length - 1 : i; };
  const pbFrame = (bt) => PB[bt].frames.get(PB[bt].shown);
  const pbIsCoord = (ieee) => state.byIeee.get(ieee)?.type === "Coordinator";
  const pbShows = (bt, ieee) => !!ieee && (pbFrame(bt).present.has(ieee) || pbIsCoord(ieee) || !!pbFrame(bt).changes?.gone.includes(ieee));
  const pbNodeCol = (d) => (d.type === "Coordinator" ? "var(--text)" : d.type === "Router" ? "var(--primary)" : "var(--state-icon)");
  // A page of frames with the addresses put back.
  const pbUnpack = (r) => {
    const id = (i) => r.devices[i];
    return r.frames.map((f) => {
      const parents = new Map(f.parents.map(([d, p, lqi]) => [id(d), { ieee: id(p), lqi }]));
      const links = f.links.map(([a, b, lqi]) => ({ a: id(a), b: id(b), lqi, parent: false }));
      const c = f.changes, pair = ([a, b, lqi]) => ({ a: id(a), b: id(b), lqi });
      return { at: f.at, parents, links, present: new Set([...parents.keys(), ...[...parents.values()].map((p) => p.ieee), ...links.flatMap((l) => [l.a, l.b])]),
        changes: c && { moved: c.moved.map(([d, from, to, oldQ, newQ]) => ({ dev: id(d), from: id(from), to: id(to), oldQ, newQ })),
          new: c.new.map(id), back: c.back.map(id), gone: c.gone.map(id), links_new: c.links_new.map(pair), links_lost: c.links_lost.map(pair) } };
    });
  };
  // Everything the stored scans show, joined the way it was last: only used to lay the dots out.
  const pbGraph = (bt) => {
    const p = PB[bt], ids = new Set(p.devices), f = pbFrame(bt);
    const devs = state.data.devices.filter((d) => ids.has(d.ieee) || (d.instance === bt && d.type === "Coordinator"));
    return { devs, links: [...[...p.home].map(([a, b]) => ({ a, b, lqi: null, parent: true })), ...f.links], historic: true };
  };
  // A dot the map had no place for yet goes beside the router it used last.
  const pbPlace = (bt, ieee, saved, i) => {
    const near = saved[PB[bt].home.get(ieee)];
    if (!near) return undefined;
    const a = i * 2.4;
    return { x: near.x + Math.cos(a) * 60, y: near.y + Math.sin(a) * 60 };
  };
  const pbKey = (a, b) => [a, b].sort().join("|");
  const pbLines = (bt) => {
    const f = pbFrame(bt), c = f.changes;
    const moved = new Set(c?.moved.map((m) => m.dev)), fresh = new Set(c?.links_new.map((l) => pbKey(l.a, l.b)));
    const out = [...f.links.map((l) => (fresh.has(pbKey(l.a, l.b)) ? { ...l, mark: "new" } : l)),
      ...[...f.parents].map(([a, q]) => ({ a, b: q.ieee, lqi: q.lqi, parent: true, mark: moved.has(a) ? "moved" : undefined }))];
    if (c) out.push(...c.moved.map((m) => ({ a: m.dev, b: m.from, lqi: m.oldQ, mark: "was" })), ...c.links_lost.map((l) => ({ ...l, mark: "lost" })));
    return out;
  };
  const pbMarks = (bt) => {
    const f = pbFrame(bt), marks = new Map(), c = f.changes;
    PB[bt].devices.forEach((id) => { if (!f.present.has(id) && !pbIsCoord(id)) marks.set(id, "out"); });
    if (c) {
      c.gone.forEach((id) => { if (!pbIsCoord(id)) marks.set(id, "gone"); });
      [...c.new, ...c.back].forEach((id) => { if (!pbIsCoord(id)) marks.set(id, "in"); });
      c.moved.forEach((m) => marks.set(m.dev, "moved"));
    }
    return marks;
  };
  // A device's route in the scan on screen, for the box on the map; null when nothing is played back.
  const pbRouting = (bt, ieee) => {
    if (!pbReady(bt)) return null;
    const f = pbFrame(bt);
    return { parent: f.parents.get(ieee) || null, kids: [...f.parents].filter(([d, p]) => p.ieee === ieee && state.byIeee.get(d)?.type === "EndDevice").length };
  };
  const pbLegend = () => `<div class="map-legend lines">${[["moved", "moved"], ["was", "was"], ["new", "link_new"], ["lost", "link_lost"], ["same", "same"]].map(([k, l]) => `<span><b class="pb-${k}"></b>${th(`playback.key.${l}`)}</span>`).join("")}<span><i class="pb-in"></i>${th("playback.key.in")}</span><span><i class="pb-gone"></i>${th("playback.key.gone")}</span></div>`;

  // ---- what changed, as a list
  const pbChanges = (bt) => {
    const p = PB[bt], f = p.frames.get(p.at);
    const row = (icon, color, text) => `<div class="adv"><span class="state-ic" style="color:var(--${color})">${ic(icon)}</span><div class="text">${text}</div></div>`;
    if (p.err) return `<div class="adv" role="alert"><span class="state-ic" style="color:var(--error)">${ic("alert-circle")}</span><div class="text">${th("playback.failed", { error: esc(p.err) })}</div><button class="btn" data-act="pb-retry" data-net="${esc(bt)}">${ic("refresh", "s18")}${th("ota.retry")}</button></div>`;
    if (!f) return row("refresh", "info", th("common.loading"));
    const c = f.changes;
    if (!c) return row("information-outline", "info", th("playback.first"));
    const link = (id) => { const d = state.byIeee.get(id), name = esc(nameOf(d) || (pbIsCoord(id) ? t("map.coordinator") : id)); return d ? `<a href="#${esc(id)}" data-mapsel="${esc(id)}" data-net="${esc(bt)}">${name}</a>` : name; };
    const fold = (rows) => rows.slice(0, PB_ROWS).join("") + (rows.length > PB_ROWS ? `<details class="pb-more"><summary>${th("playback.more", { n: rows.length - PB_ROWS })}${ic("chevron-down", "s18")}</summary>${rows.slice(PB_ROWS).join("")}</details>` : "");
    const names = (ids, icon, color, key) => { const list = ids.filter((id) => !pbIsCoord(id)); return list.length ? row(icon, color, th(key, { n: list.length, names: list.map(link).join(", ") })) : ""; };
    const html = fold(c.moved.map((m) => row("swap-horizontal", "info", th("map.diff_moved", { device: `<b>${link(m.dev)}</b>`, from: link(m.from), old: esc(m.oldQ ?? "?"), to: link(m.to), new: esc(m.newQ ?? "?") }))))
      + names(c.new, "plus", "success", "playback.new") + names(c.back, "check", "success", "playback.back") + names(c.gone, "help-circle-outline", "warning", "playback.gone")
      + fold([...c.links_lost.map((l) => row("link-variant-off", "error", th("playback.link_lost", { a: link(l.a), b: link(l.b), lqi: esc(l.lqi ?? "?") }))),
        ...c.links_new.map((l) => row("link-variant", "success", th("playback.link_new", { a: link(l.a), b: link(l.b), lqi: esc(l.lqi ?? "?") })))]);
    return html || row("check", "success", th("playback.none"));
  };

  // ---- the player under the map
  const pbHtml = (bt) => {
    const times = pbTimes(bt), n = times.length;
    if (n < 2) return `<div class="adv"><span class="state-ic" style="color:var(--info)">${ic("information-outline")}</span><div class="text">${th("playback.need", { n })} ${th(bt === "matter" || bt === "zha" ? "playback.need_auto" : "playback.need_run")}</div></div>`;
    const btn = (act, icon, label, cls = "") => `<button class="icon-btn ${cls}" data-act="${act}" data-net="${esc(bt)}" aria-label="${esc(t(label))}">${ic(icon)}</button>`;
    return `<div class="pl-time pb-bar">${btn("pb-back", "chevron-right", "playback.back_one", "pb-flip")}${btn("pb-play", "play", "playback.play")}${btn("pb-next", "chevron-right", "playback.next_one")}
        <input type="range" data-pbscan="${esc(bt)}" min="0" max="${n - 1}" step="1" aria-label="${esc(t("playback.scan"))}"></div>
      <div class="pb-ends" aria-hidden="true"><span>${esc(fmtDate(times[0], false))}</span><span>${esc(fmtDate(times[n - 1], false))}</span></div>
      <div class="pb-now"><div class="text"><b class="pb-date"></b><small class="pb-pos"></small></div>
        <label>${th("playback.speed")}<select class="field" data-pbspeed>${Object.keys(PB_SPEED).map((k) => `<option value="${k}" ${pbSpeed === k ? "selected" : ""}>${th(`playback.speed_${k}`)}</option>`).join("")}</select></label></div>
      <div class="advice pb-changes"></div>`;
  };
  // Puts the picked scan in the player and, once it is loaded, on the map. Only what changes is redrawn, so the
  // slider under the finger and the focused button stay put.
  const pbShow = (bt) => {
    const p = PB[bt], box = document.getElementById(`pb-${bt}`), times = pbTimes(bt);
    if (!p || !box || times.length < 2) return;
    const i = pbIndex(bt), date = fmtDate(times[i]), pos = t("playback.position", { i: i + 1, n: times.length });
    if (p.frames.has(p.at) && p.shown !== p.at) { p.shown = p.at; MAP.sims[bt]?.frame?.(); }
    const range = box.querySelector("[data-pbscan]");
    range.value = i;
    range.setAttribute("aria-valuetext", `${date}, ${pos}`);
    box.querySelector(".pb-date").textContent = date;
    box.querySelector(".pb-pos").textContent = i < times.length - 1 ? `${pos} · ${t("playback.advice_latest")}` : pos;
    const act = (name, label, off) => { const b = box.querySelector(`[data-act="${name}"]`); b.setAttribute("aria-label", t(label)); b.title = t(label); b.setAttribute("aria-disabled", String(!!off)); return b; };
    act("pb-back", "playback.back_one", i === 0);
    act("pb-next", "playback.next_one", i === times.length - 1);
    act("pb-play", p.playing ? "playback.pause" : "playback.play").innerHTML = ic(p.playing ? "pause" : "play");
    // Read out when the user steps, not all the time while it plays.
    const list = box.querySelector(".pb-changes"), html = pbChanges(bt);
    list.setAttribute("aria-live", p.playing ? "off" : "polite");
    if (p.html !== html || !list.childElementCount) { p.html = html; list.innerHTML = html; }
  };
  const pbPause = (bt) => { const p = PB[bt]; if (!p) return; clearTimeout(p.timer); if (p.playing) { p.playing = false; pbShow(bt); } };
  const pbClose = (bt) => { if (!PB[bt]) return false; clearTimeout(PB[bt].timer); delete PB[bt]; return true; };
  const pbCloseAll = () => Object.keys(PB).forEach(pbClose);
  // Loads frames until the picked scan is there. The slider may move on meanwhile: only where it ends up counts.
  const pbFetch = async (bt, p) => {
    let laidOut = true;
    try {
      while (PB[bt] === p && !p.frames.has(p.at)) {
        const times = pbTimes(bt), i = pbIndex(bt), at = times[i];
        p.at = at;
        if (p.frames.has(at)) break;
        // Going back, or at the end: the frames before this one are the ones wanted next.
        const ahead = i + 1 < times.length && !p.frames.has(times[i + 1]);
        const from = times[ahead ? i : Math.max(0, i - PB_STEP + 1)];
        const r = await api(`api/scans/frames?net=${encodeURIComponent(bt)}&from=${encodeURIComponent(from)}`);
        if (PB[bt] !== p) return;
        pbUnpack(r).forEach((f) => p.frames.set(f.at, f));
        if (!p.frames.has(at)) throw new Error(t("playback.gone_scan"));
        const key = r.devices.join();
        if (p.key !== key) { p.key = key; p.devices = r.devices; p.home = new Map(r.home.map(([a, b]) => [r.devices[a], r.devices[b]])); laidOut = false; }
      }
      p.err = null;
    } catch (err) { p.err = err.message; p.playing = false; clearTimeout(p.timer); }
    p.job = null;
    if (PB[bt] !== p) return;
    // A device the map has no dot for yet: draw the map again with it.
    if (!laidOut && onMap() && p.frames.has(p.at)) { p.shown = p.at; pbRedraw(bt); }
    pbShow(bt);
  };
  // A full redraw replaces the player's buttons, so the focus goes back to the same one.
  const pbRedraw = (bt) => {
    const el = document.activeElement, box = document.getElementById(`pb-${bt}`);
    const find = !box?.contains(el) ? el?.dataset?.act === "playback" ? '[data-act="playback"]' : null : el.dataset.act ? `[data-act="${el.dataset.act}"]` : "pbscan" in el.dataset ? "[data-pbscan]" : null;
    renderMap(true);
    if (find) $(`.map-card[data-net="${CSS.escape(bt)}"] ${find}`)?.focus({ preventScroll: true });
  };
  const pbGo = async (bt, i) => {
    const p = PB[bt], times = pbTimes(bt);
    if (!p || !times.length) return;
    p.at = times[Math.max(0, Math.min(times.length - 1, i))];
    p.err = null;
    if (!p.frames.has(p.at)) p.job ||= pbFetch(bt, p);
    pbShow(bt);
    await p.job;
  };
  const pbNext = (bt) => {
    const p = PB[bt];
    clearTimeout(p.timer);
    p.timer = setTimeout(async () => {
      if (PB[bt] !== p || !p.playing) return;
      // Another tab of the app, or a hidden page: nobody is looking.
      if (document.hidden || !document.getElementById(`pb-${bt}`)) { pbPause(bt); return; }
      const i = pbIndex(bt) + 1, last = pbTimes(bt).length - 1;
      if (i <= last) await pbGo(bt, i);
      if (PB[bt] !== p || !p.playing) return;
      if (i >= last) pbPause(bt); else pbNext(bt);
    }, PB_SPEED[pbSpeed]);
  };
  Object.assign(actions, {
    playback(b) {
      const bt = b.dataset.net;
      if (pbOpen(bt)) pbClose(bt);
      else {
        // Playback has the map to itself: no older scan, comparison or what-if beside it, and dots, not rooms.
        // Your choice of Rooms is remembered for next time.
        MAP.layout = "graph";
        MAP.scanSel[bt] = MAP.cmpSel[bt] = null;
        delete MAP.whatif[bt];
        PB[bt] = { at: pbTimes(bt).at(-1), shown: null, frames: new Map(), devices: [], home: new Map(), playing: false };
      }
      pbRedraw(bt);
      if (PB[bt] && pbTimes(bt).length > 1) return pbGo(bt, pbTimes(bt).length - 1);
    },
    async "pb-play"(b) {
      const bt = b.dataset.net, p = PB[bt];
      if (!p) return;
      if (p.playing) { pbPause(bt); return; }
      p.playing = true;
      await pbGo(bt, pbIndex(bt) >= pbTimes(bt).length - 1 ? 0 : pbIndex(bt));
      if (PB[bt] === p && p.playing) pbNext(bt);
    },
    "pb-back"(b) { const bt = b.dataset.net; if (!PB[bt]) return; pbPause(bt); return pbGo(bt, pbIndex(bt) - 1); },
    "pb-next"(b) { const bt = b.dataset.net; if (!PB[bt]) return; pbPause(bt); return pbGo(bt, pbIndex(bt) + 1); },
    "pb-retry"(b) { const bt = b.dataset.net; if (PB[bt]) return pbGo(bt, pbIndex(bt)); },
  });
  $("#view").addEventListener("input", (e) => {
    const bt = e.target.dataset.pbscan;
    if (bt && PB[bt]) { pbPause(bt); pbGo(bt, Number(e.target.value)); }
  });
  $("#view").addEventListener("change", (e) => {
    if (!("pbspeed" in e.target.dataset)) return;
    pbSpeed = e.target.value; store.set("z2mt.mapPlay", pbSpeed);
    Object.keys(PB).forEach((bt) => { if (PB[bt].playing) pbNext(bt); });
  });
  document.addEventListener("visibilitychange", () => { if (document.hidden) Object.keys(PB).forEach(pbPause); });
