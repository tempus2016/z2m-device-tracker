// Shepherd sidebar script (btcoverage): Bluetooth coverage per room on Network > Signal. Loaded with the Network part (lazy.js).
// Plain scripts with no build step: they share one global scope and index.html loads them in order.
"use strict";
  // ------------------------------------------------------------ Bluetooth coverage
  // The app judges it (api/bt_coverage, bt_coverage.py); loaded when the card is first drawn and again after a minute.
  const BTC = { res: null, err: null, at: 0, busy: false, again: false, open: new Set() };
  const BC_FRESH = 60000;
  const BC_TONE = { good: ["check-circle", "var(--success)"], good_so_far: ["check-circle", "var(--success)"], help: ["alert", "var(--warning)"], single_weak: ["information-outline", "var(--info)"], waiting: ["calendar-clock", "var(--info)"], no_devices: ["information-outline", "var(--info)"], no_receivers: ["information-outline", "var(--info)"] };
  const BC_PILL = { weak: "warn", some_weak: "warn", one: "info", good: "ok", few: "", none: "" };
  const BC_ICON = { add: "plus", has_receiver: "map-marker-outline", one_device: "help-circle-outline", depends: "alert", idle: "minus" };
  const bcOnPage = () => state.view === "network" && state.sub.network === "signal" && listNet() === "bluetooth";
  const bcLoad = async () => {
    // Asked for again while an answer is on its way: that answer may be older than the question.
    if (BTC.busy) { BTC.again = true; return; }
    BTC.busy = true; BTC.again = false;
    try { BTC.res = await api("api/bt_coverage"); BTC.err = null; } catch (err) { BTC.err = err.message; }
    BTC.busy = false; BTC.at = BTC.again ? 0 : Date.now();
    if (bcOnPage()) render();
  };
  const bcDbm = (n) => `${n} dBm`;
  // A day of the app ("2026-06-03") as a date here, whatever the time zone.
  const bcDay = (iso) => fmtDate(`${iso}T12:00:00`, false);
  const bcRx = (source) => btRxName(source);
  // One piece of advice: its line, and the devices it is about.
  const bcAdvice = (a) => {
    const vars = { n: a.n, of: a.of, area: esc(a.area), level: a.level == null ? "" : esc(bcDbm(a.level)), name: esc(a.source ? bcRx(a.source) : ""), here: esc(a.here ? bcRx(a.here) : ""), pct: a.share == null ? "" : a.share > 0 && a.share < 0.01 ? "&lt; 1" : Math.round(a.share * 100) };
    const slots = a.kind === "idle" && a.slots ? ` ${th("btcov.advice.idle_slots", { n: a.slots })}` : "";
    return `<li class="slog-row"><span class="state-ic">${ic(BC_ICON[a.kind])}</span><div class="text"><div class="t1">${th(`btcov.advice.${a.kind}`, vars)}</div><div class="t2">${th(`btcov.advice.${a.kind}_text`, vars)}${slots}</div>${a.devices ? `<div class="t2">${a.devices.map((i) => devLink(i)).join(", ")}</div>` : ""}</div></li>`;
  };
  const bcFew = (d) => (!d.readings ? t("btcov.dev.none") : d.ready_on ? t("btcov.dev.few", { date: bcDay(d.ready_on) }) : t("btcov.dev.few_slow"));
  const bcDevice = (d) => {
    const name = nameOf(state.byIeee.get(d.ieee)) || t("devices.unnamed"), best = d.heard[0];
    const why = d.state === "few" ? bcFew(d) : d.state === "moves" ? t("btcov.dev.moves", { n: d.swing }) : d.state === "out" ? t("btcov.dev.out") : null;
    const others = d.heard.slice(1).map((h) => t("btcov.dev.other", { name: bcRx(h.source), pct: Math.max(1, Math.round(h.share * 100)), level: bcDbm(h.level) }));
    const lines = [
      best ? t("btcov.dev.best", { name: bcRx(best.source), pct: Math.round(best.share * 100), level: bcDbm(best.level) }) : null,
      others.length ? t("btcov.dev.others", { names: listOf(others) }) : null,
      d.readings ? t("btcov.dev.data", { n: d.readings, days: t("unit.days", { n: d.days }) }) : null,
      why,
    ].filter(Boolean);
    // Back to Shepherd's own judgement, except for a device it would leave out itself.
    const inside = d.state !== "moves" && d.state !== "out", next = !inside ? (d.state === "moves" ? "in" : "auto") : d.choice === "in" && d.swing >= BTC.res.limits.swing ? "auto" : "out";
    const label = t(inside ? "btcov.leave_out" : "btcov.count");
    return `<li class="bc-dev"><div class="text"><div class="t1">${devLink(d.ieee)}${d.level == null ? "" : ` ${dbmBars(d.level, BT_DBM)} <span class="tnum">${esc(bcDbm(d.level))}</span>`}</div>${lines.map((l) => `<div class="t2">${esc(l)}</div>`).join("")}</div>
      <button class="btn" data-act="btcov-place" data-ieee="${esc(d.ieee)}" data-choice="${next}" aria-label="${esc(`${label}: ${name}`)}">${esc(label)}</button></li>`;
  };
  const bcRoom = (r, i) => {
    const key = r.area ?? "", open = BTC.open.has(key), title = r.area ?? t("btcov.no_area"), left = r.devices.length - r.counted;
    const sub = [
      t("btcov.devices", { n: r.devices.length }),
      r.level == null ? null : t("btcov.middle", { level: bcDbm(r.level) }),
      r.main ? t("btcov.mostly", { name: bcRx(r.main) }) : null,
      r.weak ? t("btcov.weak_of", { n: r.weak, of: r.judged }) : null,
      left ? t("btcov.left_out", { n: left }) : null,
    ].filter(Boolean).join(" · ");
    const here = r.receivers.length ? `<div class="t2">${esc(t("btcov.here", { names: listOf(r.receivers.map(bcRx)) }))}</div>` : "";
    return `<li class="slog-row"><span class="state-ic">${ic(r.area === null ? "help-circle-outline" : "map-marker-outline")}</span><div class="text">
      <h3 class="t1 bc-room">${esc(title)} <span class="pill ${BC_PILL[r.state]}">${th(`btcov.room.${r.state}`)}</span></h3><div class="t2">${esc(sub)}</div>${here}
      ${r.area === null ? `<div class="t2">${th("btcov.no_area_hint")}</div>` : ""}
      <div class="slog-acts"><button class="btn" id="bcRoom${i}" data-act="btcov-open" data-area="${esc(key)}" aria-expanded="${open}" aria-label="${esc(t("btcov.show_for", { area: title }))}">${th("btcov.show")}${ic(open ? "chevron-up" : "chevron-down", "s18")}</button></div>
      ${open ? `<ul class="bc-list">${r.devices.map(bcDevice).join("")}</ul>` : ""}</div></li>`;
  };
  const bcBody = (c) => {
    const [icon, tone] = BC_TONE[c.verdict];
    const when = c.verdict !== "waiting" ? "" : ` ${c.ready_on ? th("btcov.ready_on", { date: esc(bcDay(c.ready_on)) }) : th("btcov.ready_unknown")}`;
    const notes = [
      c.receivers.length === 1 ? t("btcov.one_receiver", { name: bcRx(c.receivers[0].source) }) : null,
      c.away.length ? t("btcov.away", { names: listOf(c.away.map(bcRx)) }) : null,
      c.since ? t("btcov.since", { date: bcDay(c.since) }) : null,
      c.readings ? t("btcov.data", { n: c.readings, days: t("unit.days", { n: c.days }) }) : null,
      c.verdict === "no_devices" && !c.rooms.length ? null : t("btcov.how"),
    ].filter(Boolean);
    return `<div class="alerts"><div class="alert" style="--a:${tone}">${ic(icon)}<div class="body"><b>${th(`btcov.v.${c.verdict}`)}</b><div>${th(`btcov.v.${c.verdict}_text`, { days: c.limits.days, readings: c.limits.readings })}${when}</div></div></div></div>
      ${c.advice.length ? `<ul class="bc-list">${c.advice.map(bcAdvice).join("")}</ul>` : ""}
      ${c.rooms.length ? `<div class="sub-h">${th("btcov.rooms")}</div><ul class="bc-list">${c.rooms.map(bcRoom).join("")}</ul>` : ""}
      ${notes.map((n) => `<p class="tnote">${esc(n)}</p>`).join("")}`;
  };
  const btCoverageCard = () => {
    if (!state.data.devices.some((d) => d.instance === "bluetooth" && d.status === "active")) return "";
    if (!BTC.busy && Date.now() - BTC.at > BC_FRESH) bcLoad();
    const body = BTC.err ? `<p class="tnote" role="alert">${esc(BTC.err)}</p>` : BTC.res ? bcBody(BTC.res) : `<p class="tnote">${th("common.loading")}</p>`;
    return `<div class="card bc"><div class="card-header">${ic("map-marker-outline")}<div><h2 class="ch">${th("btcov.title")}</h2><small>${th("btcov.sub")}</small></div></div>${body}</div>`;
  };
  Object.assign(actions, {
    "btcov-open"(b) {
      const area = b.dataset.area, id = b.id;
      if (!BTC.open.delete(area)) BTC.open.add(area);
      render(); document.getElementById(id)?.focus({ preventScroll: true });
    },
    async "btcov-place"(b) {
      const { ieee, choice } = b.dataset;
      b.disabled = true;
      try { await api("api/bluetooth/place", { ieee, choice }); } catch (err) { b.disabled = false; snack(err.message, 5000); return; }
      snack(t("common.saved"));
      await bcLoad();
      document.querySelector(`[data-act="btcov-place"][data-ieee="${CSS.escape(ieee)}"]`)?.focus({ preventScroll: true });
    },
  });
