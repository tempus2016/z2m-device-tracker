// Shepherd sidebar script (migration): moving devices between ZHA and Zigbee2MQTT, with a checklist. Loaded on demand (lazy.js).
// Plain scripts with no build step: they share one global scope and index.html loads them in order.
"use strict";
  // ------------------------------------------------------------ moving between ZHA and Zigbee2MQTT
  // The app holds the plan and follows it (api/migration, migration.py): it goes on with this dialog closed.
  // state.migration = { data, pair, off, open, refs, error, busy } while the dialog is open. off: the devices
  // left out of a new plan. open: the rows whose checklist shows. refs: automations that pick a carried device itself.
  const MG_POLL = 10000;
  const MG_CARRY = ["name", "area", "entity_ids"];
  const MG_ICON = { waiting: "history", seen: "radar", carried: "check", done: "check-circle", skipped: "minus" };
  const MG_KINDS = ["router", "mains", "battery"];
  const mgName = (r) => nameOf(state.byIeee.get(r.ieee)) || r.name || r.ieee;
  const mgPairs = (d) => { const zha = d.nets.filter((n) => n.stack === "zha"), z2m = d.nets.filter((n) => n.stack === "z2m"); return zha.flatMap((a) => z2m.flatMap((b) => [[a.key, b.key], [b.key, a.key]])); };
  const mgVars = (m) => ({ from: esc(netLabel(m.from)), to: esc(netLabel(m.to)) });
  const mgAlert = (icon, tone, html) => `<div class="alert" style="--a:var(--${tone})">${ic(icon)}<div class="body">${html}</div></div>`;
  const mgFacts = (m) => `<ul class="slog-list rm-list"><li>${th("migration.fact.radio")}</li><li>${th("migration.fact.pair")}</li><li>${th("migration.fact.follow", mgVars(m))}</li><li>${th("migration.fact.children", mgVars(m))}</li></ul>`;

  // ------------------------------------------------------------ choosing
  const mgPick = (r) => `<label class="pick"><input type="checkbox" data-mg-pick="${esc(r.ieee)}" ${state.migration.off.has(r.ieee) ? "" : "checked"}><div class="text"><div class="t1">${esc(mgName(r))}</div><div class="t2">${esc([r.area, r.kind === "router" && r.hops !== null ? t("migration.hops", { n: r.hops }) : null].filter(Boolean).join(" · "))}</div></div></label>`;
  const mgChoose = (d) => {
    const s = state.migration, pairs = mgPairs(d);
    if (!pairs.length) return `<div class="rm-intro"><p>${th("migration.intro")}</p></div><div class="alerts">${mgAlert("information-outline", "info", th("migration.need_both"))}</div>`;
    const [from, to] = pairs[s.pair] || pairs[0], rows = d.choices[from] || [], n = rows.filter((r) => !s.off.has(r.ieee)).length;
    return `<div class="rm-intro"><p>${th("migration.intro")}</p></div>${mgFacts({ from, to })}
      <div class="hc-dates"><label class="hc-date"><span>${th("migration.direction")}</span><select class="field" id="mg-pair">${pairs.map(([a, b], i) => `<option value="${i}" ${i === s.pair ? "selected" : ""}>${th("migration.pair", mgVars({ from: a, to: b }))}</option>`).join("")}</select></label></div>
      ${rows.length ? `<div class="row-actions"><span class="muted" id="mgCount">${th("migration.chosen", { n, total: rows.length })}</span><button class="btn" data-act="migration-all" data-on="1">${th("migration.all")}</button><button class="btn" data-act="migration-all">${th("migration.none")}</button></div>
        ${MG_KINDS.map((k) => { const list = rows.filter((r) => r.kind === k); return list.length ? `<div class="sub-h">${th(`migration.kind.${k}`)} <span class="badge">${list.length}</span></div><div class="picks">${list.map(mgPick).join("")}</div>` : ""; }).join("")}`
        : `<p class="tnote">${th("migration.empty", mgVars({ from, to }))}</p>`}`;
  };

  // ------------------------------------------------------------ the running plan
  const mgState = (r, m) => {
    if (r.state === "waiting" && r.quiet_until) return th("migration.s.moving", { until: esc(fmtDate(r.quiet_until)) });
    if (r.state === "carried") return th(r.on_old ? "migration.s.carried" : "migration.s.carried_gone", mgVars(m));
    return th(`migration.s.${r.state}`, mgVars(m));
  };
  const mgUse = (u) => { const url = u.id && u.kind !== "scene" ? `/config/${u.kind}/edit/${encodeURIComponent(u.id)}` : ""; return url ? `<a href="${esc(url)}" target="_top">${esc(u.name)}</a>` : esc(u.name); };
  const mgUses = (list) => list.map(mgUse).join(", ");
  // What to do for one device: what a new pairing loses, how to pair it, and what is left on the old side.
  const mgTodo = (r, m) => {
    const d = state.byIeee.get(r.ieee) || {}, v = mgVars(m), fromZha = m.from === "zha";
    const docs = d.model && stackOfNet(d.instance) === "z2m" ? ` <a href="https://www.zigbee2mqtt.io/devices/${encodeURIComponent(String(d.model).replace(/\//g, "_"))}.html" target="_blank" rel="noopener">${th("pair.instructions")}</a>` : "";
    const items = [
      fromZha ? th("migration.todo.zha_unknown") : null,
      r.groups.length ? th("migration.todo.groups", { names: esc(listOf(r.groups)) }) : null,
      r.bindings.length ? th("migration.todo.bindings", { names: esc(r.bindings.join("; ")) }) : null,
      r.settings.length ? th("migration.todo.settings", { names: esc(r.settings.join("; ")) }) : null,
      r.uses === null ? th("migration.todo.uses_unknown") : r.uses.length ? `${th("migration.todo.uses")} ${mgUses(r.uses)}. ${th("migration.todo.uses_note")}` : null,
      th("migration.todo.dashboards"),
      r.state === "waiting" || r.state === "skipped" ? `${th(r.kind === "battery" ? "migration.todo.pair_battery" : "migration.todo.pair", v)}${docs}` : null,
      r.state !== "done" ? th("migration.todo.remove", v) : null,
    ].filter(Boolean);
    return `<ul class="slog-list rm-list">${items.map((x) => `<li>${x}</li>`).join("")}</ul>`;
  };
  const mgSteps = (r) => r.steps.map((s) => `<div class="mg-step"><span class="gf-dot ${s.ok ? "ok" : "warn"}">${ic(s.ok ? "check" : "alert-circle", "s18")}</span><span><b>${th(`migration.carry.${s.key}`)}</b> ${esc(s.detail)}</span></div>`).join("");
  const mgRow = (r, m) => {
    const s = state.migration, name = mgName(r), dis = s.busy ? "disabled" : "", refs = s.refs[r.ieee] || [];
    const btn = (act, what, label, cls = "") => `<button class="btn ${cls}" data-act="${act}" data-do="${what}" data-ieee="${esc(r.ieee)}" aria-label="${esc(`${t(label)}: ${name}`)}" ${dis}>${th(label)}</button>`;
    const acts = m.paused ? "" : r.state === "waiting" ? btn("migration-do", "now", r.quiet_until ? "migration.act.again" : "migration.act.now", "outlined") + btn("migration-do", "skip", "migration.act.skip")
      : r.state === "seen" ? btn("migration-carry", "one", "migration.act.carry", "filled") + btn("migration-do", "skip", "migration.act.skip")
      : r.state === "skipped" ? btn("migration-do", "unskip", "migration.act.unskip")
      : r.state === "carried" ? btn("migration-do", "done", "migration.act.done", "outlined") : "";
    const again = !m.paused && r.steps.some((x) => !x.ok) ? btn("migration-carry", "retry", "migration.act.retry") : "";
    const tone = r.state === "done" || r.state === "carried" ? "var(--success)" : r.state === "seen" ? "var(--primary)" : "var(--text-2)";
    return `<div class="row hc-row bd-row"><span class="state-ic" style="color:${tone}">${ic(MG_ICON[r.state])}</span><div class="text"><div class="t1">${devLink(r.ieee)}${r.watched ? ` <span class="pill warn">${th("migration.watched")}</span>` : ""}</div>
      <div class="t2">${r.area ? `${esc(r.area)} · ` : ""}${mgState(r, m)}</div></div><span class="acts">${acts}${again}</span></div>
      <div class="mg-more">${mgSteps(r)}${refs.length ? `<div class="mg-step"><span class="gf-dot warn">${ic("alert", "s18")}</span><span>${th("migration.refs")} ${mgUses(refs)}</span></div>` : ""}
      <details data-mg-open="${esc(r.ieee)}" ${s.open.has(r.ieee) ? "open" : ""}><summary aria-label="${esc(`${t("migration.todo.title")}: ${name}`)}">${th("migration.todo.title")}</summary>${mgTodo(r, m)}</details></div>`;
  };
  const mgRun = (d) => {
    const m = d.move, s = state.migration, rows = d.rows, v = mgVars(m), left = rows.filter((r) => r.state !== "skipped");
    const over = left.filter((r) => r.state === "carried" || r.state === "done").length, seen = rows.filter((r) => r.state === "seen").length;
    const off = (key) => d.nets.find((n) => n.key === key), dis = s.busy ? "disabled" : "";
    const notes = [
      m.paused ? mgAlert("pause", "info", th("migration.paused")) : "",
      !off(m.to) || off(m.to).offline ? mgAlert("alert", "warning", th(off(m.to) ? "migration.to_offline" : "migration.to_missing", v)) : "",
      left.length && over === left.length ? mgAlert("check-circle", "success", th("migration.all_over", v)) : "",
    ].join("");
    const pair = m.paused ? "" : m.to === "zha" ? `<a class="btn outlined" href="/config/zha/add" target="_top">${ic("open-in-new", "s18")}${th("migration.pair_zha")}</a>` : `<button class="btn outlined" data-act="migration-pair" data-net="${esc(m.to)}">${ic("plus", "s18")}${th("migration.pair_z2m", v)}</button>`;
    const group = (title, list) => (list.length ? `<div class="sub-h">${title} <span class="badge">${list.length}</span></div>${list.map((r) => mgRow(r, m)).join("")}` : "");
    return `<div class="rm-intro"><h3 id="mgHead" class="mg-head" tabindex="-1">${th("migration.progress", { n: over, total: left.length })}</h3><p>${th("migration.pair", v)}. ${th("migration.how", v)}</p></div>${notes ? `<div class="alerts">${notes}</div>` : ""}
      <div class="row-actions">${pair}${seen > 1 && !m.paused ? `<button class="btn filled" data-act="migration-carry" data-do="all" ${dis}>${th("migration.act.carry_all", { n: seen })}</button>` : ""}</div>
      ${group(th("migration.group.seen"), rows.filter((r) => r.state === "seen"))}
      ${MG_KINDS.map((k) => group(th(`migration.kind.${k}`), rows.filter((r) => r.state === "waiting" && r.kind === k))).join("")}
      ${group(th("migration.group.carried"), rows.filter((r) => r.state === "carried"))}${group(th("migration.group.done"), rows.filter((r) => r.state === "done"))}${group(th("migration.group.skipped"), rows.filter((r) => r.state === "skipped"))}`;
  };

  const renderMigration = (focus = false) => {
    const s = state.migration, dlg = $("#migrationDlg");
    if (!s) return;
    const d = s.data, m = d?.move, dis = s.busy ? "disabled" : "", pairs = d && !m ? mgPairs(d) : [];
    const from = pairs[s.pair]?.[0], any = (d?.choices[from] || []).some((r) => !s.off.has(r.ieee));
    const foot = m ? `<button class="btn" data-act="migration-end" ${dis}>${th("migration.end")}</button><button class="btn outlined" data-act="migration-pause" ${dis}>${th(m.paused ? "migration.resume" : "migration.pause")}</button>`
      : pairs.length ? `<button class="btn filled" data-act="migration-start" id="mgStart" ${s.busy || !any ? "disabled" : ""}>${th("migration.start")}</button>` : "";
    // Drawn again while someone reads: the place in the text and the focus stay.
    const top = dlg.querySelector(".more-body")?.scrollTop || 0, at = dlg.contains(document.activeElement) ? document.activeElement : null;
    const back = !at ? "" : at.id ? `#${at.id}` : at.dataset.do ? `[data-do="${at.dataset.do}"]${at.dataset.ieee ? `[data-ieee="${CSS.escape(at.dataset.ieee)}"]` : ""}` : at.dataset.act ? `[data-act="${at.dataset.act}"]` : at.dataset.open ? `[data-open="${CSS.escape(at.dataset.open)}"]` : at.closest("[data-mg-open]") ? `[data-mg-open="${CSS.escape(at.closest("[data-mg-open]").dataset.mgOpen)}"] summary` : "";
    dlg.innerHTML = `
      <div class="more-head"><button class="icon-btn" data-act="migration-close" aria-label="${esc(t("common.close"))}">${ic("close")}</button><div class="titles"><h2 id="mgTitle">${th("migration.title")}</h2></div></div>
      <div class="more-body" aria-busy="${!!s.busy}">${!d ? (s.error ? "" : `<p class="tnote rp-intro">${th("common.loading")}</p>`) : m ? mgRun(d) : mgChoose(d)}</div>
      ${s.said ? `<div class="tnote" role="status">${esc(s.said)}</div>` : ""}${s.error ? `<div class="field-err rm-err" role="alert">${esc(s.error)}</div>` : ""}<div class="rep-foot"><button class="btn" data-act="migration-close">${th("common.close")}</button>${foot}</div>`;
    dlg.querySelector(".more-body").scrollTop = focus ? 0 : top;
    if (focus) (dlg.querySelector("#mgHead") || dlg.querySelector(".more-head .icon-btn")).focus({ preventScroll: true });
    else if (at) (back && dlg.querySelector(back) || dlg.querySelector(".more-head .icon-btn")).focus({ preventScroll: true });
  };
  const migrationLoad = async (focus = false) => {
    const s = state.migration;
    if (!s) return;
    clearTimeout(s.timer);
    let data = null, error = null;
    try { data = await api("api/migration"); } catch (err) { error = err.message; }
    if (state.migration !== s) return;
    s.data = data || s.data;
    if (error) s.error = error;
    renderMigration(focus);
    migrationPoll(s);
  };
  const migrationPoll = (s) => {
    clearTimeout(s.timer);
    s.timer = setTimeout(() => { if (state.migration !== s) return; if (document.hidden || s.busy || !s.data?.move) migrationPoll(s); else migrationLoad(); }, MG_POLL);
  };
  // Send one thing and draw what it changed. The answer, or null when it was refused.
  const migrationSend = async (what, body, focus = false) => {
    const s = state.migration;
    if (!s || s.busy) return null;
    s.busy = true; s.error = null; renderMigration();
    let res = null;
    try { res = await api(`api/migration/${what}`, body); } catch (err) { s.error = err.message; }
    s.busy = false;
    if (state.migration === s) await migrationLoad(focus && res !== null);
    load();
    return res;
  };
  // Ask once for one device or for all that were seen, then carry them over one by one.
  const migrationCarry = async (list, retry = false) => {
    const s = state.migration, m = s?.data?.move;
    if (!m || s.busy || !list.length) return;
    const v = mgVars(m), failed = retry ? new Set(list[0].steps.filter((x) => !x.ok).map((x) => x.key)) : null;
    const ticks = MG_CARRY.map((k) => `<label class="ln"><input type="checkbox" data-mg-carry="${k}" ${!failed || failed.has(k) ? "checked" : ""}><div class="text"><b>${th(`migration.carry.${k}`)}</b><div class="t2">${th(`migration.carry.${k}_hint`, v)}</div></div></label>`).join("");
    const names = list.length > 1 ? `<div class="facts">${esc(listOf(list.map(mgName)))}</div>` : "";
    const ok = await confirmDialog({ title: list.length > 1 ? t("migration.confirm.title_n", { n: list.length }) : t("migration.confirm.title", { name: mgName(list[0]) }), ok: t(retry ? "migration.act.retry" : "migration.act.carry"), filled: true,
      html: `${names}${retry ? "" : `<p>${th("migration.confirm.text", v)}</p>`}<div class="carry">${ticks}</div>` });
    if (!ok || state.migration !== s) return;
    const carry = Object.fromEntries([...$("#confirmDlg").querySelectorAll("[data-mg-carry]")].map((el) => [el.dataset.mgCarry, el.checked]));
    s.busy = true; s.error = null;
    const errors = [];
    let n = 0;
    for (const r of list) {
      // Closed on the way: the rest wait, seen but not carried over.
      if (state.migration !== s) break;
      n += 1;
      s.said = t("migration.carrying", { name: mgName(r), n, total: list.length }); renderMigration();
      try { const res = await api("api/migration/carry", { ieee: r.ieee, carry }); s.refs[r.ieee] = res.refs || []; } catch (err) { errors.push(`${mgName(r)}: ${err.message}`); }
    }
    s.busy = false; s.said = ""; s.error = errors.join(" ") || null;
    await migrationLoad();
    load();
  };
  Object.assign(actions, {
    "migration-open"() {
      const dlg = $("#migrationDlg");
      if (dlg.open) return;
      state.migration = { data: null, pair: 0, off: new Set(), open: new Set(), refs: {}, error: null, busy: false, said: "" };
      renderMigration();
      dlg.showModal();
      return migrationLoad(true);
    },
    "migration-close"() { $("#migrationDlg").close(); },
    "migration-all"(b) { const s = state.migration, from = mgPairs(s.data)[s.pair][0]; s.off = new Set(b.dataset.on ? [] : s.data.choices[from].map((r) => r.ieee)); renderMigration(); },
    "migration-start"() {
      const s = state.migration, [from, to] = mgPairs(s.data)[s.pair];
      return migrationSend("start", { from, to, devices: s.data.choices[from].filter((r) => !s.off.has(r.ieee)).map((r) => r.ieee) }, true);
    },
    async "migration-do"(b) {
      const row = state.migration?.data?.rows.find((r) => r.ieee === b.dataset.ieee), what = b.dataset.do;
      if (!row) return;
      if (what === "now") state.migration.open.add(row.ieee);
      const res = await migrationSend("device", { ieee: row.ieee, do: what });
      if (res && what === "now") snack(res.quiet_until ? t("migration.quiet", { until: fmtDate(res.quiet_until) }) : t("migration.not_quiet"), 6000);
    },
    "migration-carry"(b) {
      const rows = state.migration?.data?.rows || [];
      return migrationCarry(rows.filter((r) => (b.dataset.do === "all" ? r.state === "seen" : r.ieee === b.dataset.ieee)), b.dataset.do === "retry");
    },
    "migration-pair"(b) { state.pairNet = b.dataset.net; return actions.pair(); },
    "migration-pause"() { return migrationSend("pause", { paused: !state.migration.data.move.paused }); },
    async "migration-end"() {
      const m = state.migration.data.move, over = Object.entries(m.counts).every(([k, n]) => !n || k === "done" || k === "skipped");
      if (!(await confirmDialog({ title: t(over ? "migration.end_done_title" : "migration.end_title"), ok: t("migration.end"), filled: true, html: `<p>${th(over ? "migration.end_done_text" : "migration.end_text", mgVars(m))}</p>` }))) return;
      return migrationSend("end", {}, true);
    },
  });
  $("#migrationDlg").addEventListener("change", (e) => {
    const s = state.migration, el = e.target;
    if (!s) return;
    if (el.id === "mg-pair") { s.pair = Number(el.value); s.off = new Set(); renderMigration(); }
    else if (el.dataset.mgPick) {
      s.off[el.checked ? "delete" : "add"](el.dataset.mgPick);
      const rows = s.data.choices[mgPairs(s.data)[s.pair][0]], n = rows.filter((r) => !s.off.has(r.ieee)).length;
      $("#mgCount").textContent = t("migration.chosen", { n, total: rows.length }); $("#mgStart").disabled = !n;
    }
  });
  // "toggle" doesn't bubble: caught on the way down.
  $("#migrationDlg").addEventListener("toggle", (e) => { const id = e.target.dataset?.mgOpen; if (id && state.migration) state.migration.open[e.target.open ? "add" : "delete"](id); }, true);
  $("#migrationDlg").addEventListener("click", (e) => { if (e.target.closest("[data-open]")) $("#migrationDlg").close(); });
  $("#migrationDlg").addEventListener("close", () => { clearTimeout(state.migration?.timer); state.migration = null; });
