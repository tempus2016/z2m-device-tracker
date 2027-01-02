// Shepherd sidebar script (zlog): Zigbee2MQTT's log on Network > Coordinator, debug logging for a while and the check of the adapter's routers. Loaded with the Network part (lazy.js).
// Plain scripts with no build step: they share one global scope and index.html loads them in order.
"use strict";
  // ZLOG.nets[net] = { busy, lines, err, at }, loaded when the card is first drawn and again every 15 seconds.
  const ZLOG = { nets: {}, show: "all", all: false };
  const ZL_FRESH = 15000, ZL_SHOWN = 20;
  const zlOnPage = () => state.view === "network" && state.sub.network === "coordinator" && pickedNet() !== "all";
  const zlLoad = async (net) => {
    const old = ZLOG.nets[net];
    if (old?.busy) return;
    ZLOG.nets[net] = { ...old, busy: true };
    try { ZLOG.nets[net] = { lines: (await api(`api/z2m_log?net=${encodeURIComponent(net)}`)).lines, at: Date.now() }; }
    catch (err) { ZLOG.nets[net] = { err: err.message, at: Date.now() }; }
    const was = JSON.stringify([old?.lines, old?.err]), now = JSON.stringify([ZLOG.nets[net].lines, ZLOG.nets[net].err]);
    if (zlOnPage() && was !== now) render();
  };
  setInterval(() => { if (state.data && zlOnPage() && document.visibilityState === "visible") for (const net of Object.keys(ZLOG.nets)) if (netsShown().includes(net)) zlLoad(net); }, ZL_FRESH);
  // Debug logging: how long it still runs, or that it is on without an end.
  const zlDebug = (net) => {
    const session = (state.data.debug_log || {})[net], level = state.data.bridges?.[net]?.info?.log_level;
    const off = (key) => `<button class="btn" data-act="zl-debug-off" data-net="${esc(net)}">${th(key)}</button>`;
    if (session) {
      const left = Math.round(session.until - Date.now() / 1000);
      return `<div class="alert" style="--a:var(--info)">${ic("bug-outline")}<div class="body">${th(left > 30 ? "zlog.debug_on" : "zlog.debug_ending", { left: esc(span(Math.max(60, left))) })}</div>${off("zlog.debug_off")}</div>`;
    }
    return level === "debug" ? `<div class="alert" style="--a:var(--warning)">${ic("bug-outline")}<div class="body">${th("zlog.debug_always")}</div>${off("zlog.debug_info")}</div>` : "";
  };
  const zlogCard = () => (state.data.demo ? [] : netsShown().filter((n) => stackOfNet(n) === "z2m")).map((net) => {
    const c = ZLOG.nets[net], level = state.data.bridges?.[net]?.info?.log_level;
    if (!c) zlLoad(net);
    const lines = c?.lines || [], count = (k) => lines.filter((l) => l.level === k).length;
    const wanted = ZLOG.show === "all" ? lines : lines.filter((l) => l.level === ZLOG.show), shown = ZLOG.all ? wanted : wanted.slice(0, ZL_SHOWN);
    const chip = (k, label) => `<button class="chip" data-act="zl-show" data-kind="${k}" aria-pressed="${ZLOG.show === k}">${th(label, { n: k === "all" ? lines.length : count(k) })}</button>`;
    const body = c?.err ? `<p class="tnote">${esc(c.err)}</p>` : !c?.lines ? `<p class="tnote">${th("common.loading")}</p>` : !lines.length ? `<p class="tnote">${th("zlog.none")}</p>`
      : `<div class="msg-bar"><div class="chips" role="group" aria-label="${esc(t("zlog.filter"))}">${chip("all", "zlog.all")}${chip("error", "zlog.errors")}${chip("warning", "zlog.warnings")}</div></div>
        ${shown.length ? `<div class="zlog">${shown.map((l) => zlRow(l, true)).join("")}</div>` : `<p class="tnote">${th("zlog.none_kind")}</p>`}
        ${wanted.length > ZL_SHOWN ? `<div class="row-actions"><button class="btn" data-act="zl-all" aria-expanded="${ZLOG.all}">${ZLOG.all ? th("marks.show_less") : th("marks.show_all", { n: wanted.length })}</button></div>` : ""}`;
    const debug = (state.data.debug_log || {})[net] || level === "debug";
    return `<div class="card"><div class="card-header">${ic("note-text-outline")}<div><h2 class="ch">${th("zlog.title")}</h2><small>${th("zlog.sub")}</small></div></div>
      ${zlDebug(net)}${level === "error" ? `<p class="tnote">${th("zlog.only_errors")}</p>` : ""}${body}
      <div class="row-actions">${debug ? "" : `<button class="btn outlined" data-act="zl-debug" data-net="${esc(net)}">${ic("bug-outline", "s18")}${th("zlog.debug")}</button>`}${lines.length ? `<button class="btn" data-act="zl-copy" data-net="${esc(net)}">${ic("content-copy", "s18")}${th("msgs.copy")}</button><button class="btn" data-act="zl-clear" data-net="${esc(net)}">${ic("delete-sweep", "s18")}${th("zlog.clear")}</button>` : ""}</div></div>`;
  }).join("");
  const zlStart = async (net) => {
    const pick = (n, on) => `<label class="pick"><input type="radio" name="zlFor" value="${n}"${on ? " checked" : ""}><span class="text"><span class="t1">${th("zlog.minutes", { n })}</span></span></label>`;
    let minutes = 10;
    const note = (e) => { if (e.target.name === "zlFor") minutes = Number(e.target.value); };
    $("#confirmDlg").addEventListener("change", note);
    const ok = await confirmDialog({ title: t("zlog.debug"), ok: t("zlog.debug_start"), filled: true,
      html: `<p>${th("zlog.debug_text")}</p><div class="lo-list" role="radiogroup" aria-label="${esc(t("zlog.how_long"))}">${pick(10, true)}${pick(30)}${pick(60)}</div><p>${th("zlog.debug_where")}</p>` });
    $("#confirmDlg").removeEventListener("change", note);
    if (!ok) return;
    try { await api("api/z2m/debug", { instance: net, minutes }); snack(t("zlog.debug_started", { n: minutes }), 5000); }
    catch (err) { snack(err.message, ERR_MS); }
    load(); setTimeout(load, 1500);
  };
  const zlRouters = async (b) => {
    b.disabled = true; b.classList.add("busy");
    snack(t("zrouters.checking"), 60000);
    try { const r = await api("api/z2m/routers", { instance: b.dataset.net }); snack(r.missing.length ? t("zrouters.missing_n", { n: r.missing.length }) : t("zrouters.fine"), 5000); }
    catch (err) { snack(err.message, ERR_MS); }
    b.disabled = false; b.classList.remove("busy"); load();
  };
  Object.assign(actions, {
    "zl-show"(b) { ZLOG.show = b.dataset.kind; ZLOG.all = false; render(); document.querySelector(`[data-act="zl-show"][data-kind="${b.dataset.kind}"]`)?.focus(); },
    "zl-all"() { ZLOG.all = !ZLOG.all; render(); document.querySelector('[data-act="zl-all"]')?.focus(); },
    "zl-copy"(b) { fbCopy((ZLOG.nets[b.dataset.net]?.lines || []).filter((l) => ZLOG.show === "all" || l.level === ZLOG.show).map(zlText).join("\n")); },
    async "zl-clear"(b) {
      const net = b.dataset.net;
      try { await api("api/z2m/log/clear", { instance: net }); ZLOG.nets[net] = { lines: [], at: Date.now() }; render(); } catch (err) { snack(err.message, ERR_MS); }
    },
    "zl-debug": (b) => zlStart(b.dataset.net),
    async "zl-debug-off"(b) {
      b.disabled = true;
      try { await api("api/z2m/debug", { instance: b.dataset.net, minutes: 0 }); snack(t("zlog.debug_is_off"), 4000); } catch (err) { b.disabled = false; snack(err.message, ERR_MS); }
      load(); setTimeout(load, 1500);
    },
    "zl-routers": zlRouters,
  });
