// Shepherd sidebar script (marks): the interference log on Network > Radio. Loaded with the Network part (lazy.js).
// Plain scripts with no build step: they share one global scope and index.html loads them in order.
"use strict";
  // ------------------------------------------------------------ interference log
  // The user marks a moment or a period; the app judges what link quality did (signal_marks.py). Per network:
  // SLOG.nets[net] = { busy, res, err, at }, loaded when the card is first drawn and again after a minute.
  const SLOG = { nets: {}, open: new Set(), all: false, form: null };
  const SL_FRESH = 60000, SL_SHOWN = 5;
  const SL_IDEAS = ["marks.idea.microwave", "marks.idea.ap", "marks.idea.channel"];
  const slogNets = () => { const ha = state.data.ha_instances || []; return state.data.demo ? [] : netsShown().filter((n) => n === "zha" || !ha.includes(n)); };
  const slogOnPage = () => state.view === "network" && state.sub.network === "radio" && pickedNet() !== "all";
  const slogLoad = async (net) => {
    const old = SLOG.nets[net];
    if (old?.busy) return;
    SLOG.nets[net] = { ...old, busy: true };
    try { SLOG.nets[net] = { res: await api(`api/signal_marks?net=${encodeURIComponent(net)}`), at: Date.now() }; }
    catch (err) { SLOG.nets[net] = { err: err.message, at: Date.now() }; }
    if (slogOnPage()) render();
  };
  // Every network again: a mark is judged on each of them.
  const slogReload = () => { SLOG.nets = {}; if (slogOnPage()) render(); };
  const slogWhen = (m) => {
    if (m.lasting) return t("marks.since", { start: fmtDate(m.start) });
    if (m.end === null) return t("marks.going", { start: fmtDate(m.start) });
    const day = new Date(m.start * 1000).toDateString() === new Date(m.end * 1000).toDateString();
    return `${fmtDate(m.start)} – ${day ? intl((l) => new Date(m.end * 1000).toLocaleTimeString(l, { hour: "2-digit", minute: "2-digit" })) : fmtDate(m.end)}`;
  };
  const slogTone = (r) => (r.verdict === "lower" ? "var(--warning)" : r.verdict === "higher" ? "var(--success)" : "var(--text-2)");
  // The answer in one line. An answer that can still change says so.
  const slogAnswer = (m) => {
    const r = m.result;
    if (r.verdict === "few") return t(m.end === null && !m.lasting ? "marks.few.going" : `marks.few.${r.why}`);
    return `${t(`marks.v.${r.verdict}`, { n: Math.abs(Math.round(r.shift)) })}${m.final ? "" : ` ${t("marks.so_far")}`}`;
  };
  const slogLines = (m) => {
    const r = m.result;
    if (r.verdict === "few") return [];
    const usual = (n) => (n === null ? "" : ` ${t("marks.usually", { n })}`);
    return [
      t(`marks.way.${r.way}`, { n: r.days }),
      t("marks.shift", { n: `${r.shift > 0 ? "+" : ""}${r.shift}`, usual: r.ordinary, devices: r.devices }),
      t("marks.lower", { n: r.lower, devices: r.devices }) + usual(r.lower_usual),
      t("marks.higher", { n: r.higher, devices: r.devices }) + usual(r.higher_usual),
      t(r.way === "days" ? "marks.drops_day" : "marks.drops", { n: r.drops }) + usual(r.drops_usual),
    ];
  };
  const slogRow = (m) => {
    const r = m.result, going = !m.lasting && m.end === null, lines = slogLines(m), open = SLOG.open.has(m.id);
    const more = lines.length ? `<button class="btn" data-act="slog-more" data-id="${esc(m.id)}" aria-expanded="${open}" aria-label="${esc(t("marks.details_for", { name: m.label }))}">${th("marks.details")}${ic(open ? "chevron-up" : "chevron-down", "s18")}</button>` : "";
    const worst = r.worst?.length ? `<div class="t2">${th("marks.worst")}</div><ul class="slog-list">${r.worst.map((w) => `<li>${devLink(w.ieee)} <span class="tnum">${esc(t("marks.from_to", { before: w.before, after: w.after }))}</span></li>`).join("")}</ul>` : "";
    return `<div class="slog-row"><span class="state-ic" style="color:${slogTone(r)}">${ic(r.verdict === "lower" ? "arrow-down" : r.verdict === "higher" ? "arrow-up" : r.verdict === "few" ? "help-circle-outline" : "minus")}</span><div class="text">
      <div class="t1">${esc(m.label)}</div><div class="t2">${esc(slogWhen(m))}</div><div class="slog-a">${esc(slogAnswer(m))}</div>
      ${m.with.length ? `<div class="t2">${th("marks.with", { names: esc(listOf(m.with)) })}</div>` : ""}
      ${open && lines.length ? `<ul class="slog-list">${lines.map((l) => `<li>${esc(l)}</li>`).join("")}</ul>${worst}` : ""}
      <div class="slog-acts">${going ? `<button class="btn outlined" data-act="slog-end" data-id="${esc(m.id)}">${th("marks.end")}</button>` : ""}${more}<button class="icon-btn" data-act="slog-delete" data-id="${esc(m.id)}" data-name="${esc(m.label)}" aria-label="${esc(t("marks.delete_name", { name: m.label }))}" title="${esc(t("marks.delete"))}">${ic("delete", "s18")}</button></div></div></div>`;
  };
  const slogRepeat = (g) => {
    const parts = [g.lower ? t("marks.rep_lower", { n: g.lower, of: g.judged }) : null, g.higher ? t("marks.rep_higher", { n: g.higher, of: g.judged }) : null].filter(Boolean);
    const text = !g.judged ? t("marks.rep_unjudged", { of: g.marks }) : parts.length ? listOf(parts) : t("marks.rep_none", { of: g.judged });
    return `<div><span>${esc(g.label)}</span><b>${esc(text)}</b></div>`;
  };
  const slogCard = () => slogNets().map((net) => {
    const c = SLOG.nets[net];
    if (!c || (!c.busy && Date.now() - c.at > SL_FRESH)) slogLoad(net);
    const res = c?.res, marks = res?.marks || [], shown = SLOG.all ? marks : marks.slice(0, SL_SHOWN);
    const body = c?.err ? `<p class="tnote">${esc(c.err)}</p>` : !res ? `<p class="tnote">${th("common.loading")}</p>` : !marks.length ? `<p class="tnote">${th("marks.empty")}</p>`
      : `${res.repeats.length ? `<div class="sub-h">${th("marks.repeats")}</div><div class="kv">${res.repeats.map(slogRepeat).join("")}</div>` : ""}${shown.map(slogRow).join("")}
        ${marks.length > SL_SHOWN ? `<div class="row-actions"><button class="btn" data-act="slog-all" aria-expanded="${SLOG.all}">${SLOG.all ? th("marks.show_less") : th("marks.show_all", { n: marks.length })}</button></div>` : ""}<p class="tnote">${th("marks.note")}</p>`;
    return `<div class="card slog"><div class="card-header">${ic("signal")}<div><h2 class="ch">${th("marks.title")}</h2><small>${th("marks.sub")}</small></div></div>
      ${body}<div class="row-actions"><button class="btn outlined" data-act="slog-add">${ic("plus", "s18")}${th("marks.add")}</button></div></div>`;
  }).join("");

  // ---- the form
  const slogLocal = (ts) => { const d = new Date(ts), p = (n) => String(n).padStart(2, "0"); return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(d.getHours())}:${p(d.getMinutes())}`; };
  const slogEpoch = (text) => { const ts = text ? new Date(text).getTime() : NaN; return Number.isNaN(ts) ? null : ts / 1000; };
  // What is wrong with the form, as a text key; null when it is fine. The app checks it all again.
  const slogProblem = (f, now) => {
    const start = f.start === "" ? now : slogEpoch(f.start), end = f.lasting || f.end === "" ? null : slogEpoch(f.end);
    if (!f.label.trim()) return "label";
    if (start === null || start > now + 60 || (end !== null && end > now + 60)) return "future";
    return end !== null && end - start < 60 ? "order" : null;
  };
  const slogForm = () => {
    const f = SLOG.form, used = Object.values(SLOG.nets).flatMap((c) => c.res?.marks || []).map((m) => m.label);
    const names = [...new Set([...used, ...SL_IDEAS.map((k) => t(k))])].slice(0, 6), dis = f.busy ? "disabled" : "", max = slogLocal(Date.now());
    const kind = (lasting, key) => `<label class="slog-kind"><input type="radio" name="slKind" value="${lasting ? "stays" : "period"}" ${f.lasting === lasting ? "checked" : ""} ${dis}><span><b>${th(`marks.${key}`)}</b><small>${th(`marks.${key}_text`)}</small></span></label>`;
    const at = (key, text) => `<label class="hc-date"><span>${th(text)}</span><input class="field" type="datetime-local" id="sl-${key}" data-sl="${key}" max="${max}" value="${esc(f[key])}" ${dis}></label>`;
    $("#marksDlg").innerHTML = `
      <div class="more-head"><button class="icon-btn" data-act="slog-close" aria-label="${esc(t("common.close"))}">${ic("close")}</button><div class="titles"><h2 id="slTitle">${th("marks.add_title")}</h2></div></div>
      <div class="more-body"><div class="hc-dates"><label class="hc-date"><span>${th("marks.what")}</span><input class="field" id="sl-label" data-sl="label" maxlength="60" autocomplete="off" value="${esc(f.label)}" ${dis}></label></div>
      <div class="chips slog-names" role="group" aria-label="${esc(t("marks.names"))}">${names.map((n) => `<button type="button" class="chip" data-sl-name="${esc(n)}" ${dis}>${esc(n)}</button>`).join("")}</div>
      <div class="slog-kinds" role="radiogroup" aria-label="${esc(t("marks.kind"))}">${kind(false, "period")}${kind(true, "stays")}</div>
      <div class="hc-dates">${at("start", "marks.start")}${f.lasting ? "" : at("end", "marks.stop")}</div><p class="tnote">${th(f.lasting ? "marks.when_stays" : "marks.when_period")}</p>
      <div class="field-err slog-err" role="alert">${f.error ? esc(f.error) : ""}</div></div>
      <div class="rep-foot"><button class="btn" data-act="slog-close">${th("common.cancel")}</button><button class="btn filled" data-act="slog-save" ${dis}>${th("marks.save")}</button></div>`;
  };
  Object.assign(actions, {
    "slog-add"() {
      if ($("#marksDlg").open) return;
      SLOG.form = { label: "", lasting: false, start: "", end: "", busy: false, error: null };
      slogForm(); $("#marksDlg").showModal(); $("#sl-label").focus();
    },
    "slog-close"() { $("#marksDlg").close(); },
    async "slog-save"() {
      const f = SLOG.form;
      if (f.busy) return;
      const wrong = slogProblem(f, Date.now() / 1000);
      if (wrong) { f.error = t(`marks.bad.${wrong}`); slogForm(); $(wrong === "label" ? "#sl-label" : wrong === "order" ? "#sl-end" : "#sl-start").focus(); return; }
      f.busy = true; f.error = null; slogForm();
      try {
        await api("api/signal_marks", { label: f.label, lasting: f.lasting, start: slogEpoch(f.start), end: f.lasting ? null : slogEpoch(f.end) });
        $("#marksDlg").close(); snack(t("marks.saved")); slogReload();
      } catch (err) { f.busy = false; f.error = err.message; slogForm(); }
    },
    async "slog-end"(b) {
      b.disabled = true;
      try { await api("api/signal_marks/end", { id: b.dataset.id }); } catch (err) { snack(err.message, ERR_MS); }
      slogReload();
    },
    async "slog-delete"(b) {
      const ok = await confirmDialog({ title: t("marks.delete_title", { name: b.dataset.name }), ok: t("marks.delete"), danger: true, html: `<p>${th("marks.delete_text")}</p>` });
      if (!ok) return;
      try { await api("api/signal_marks/delete", { id: b.dataset.id }); } catch (err) { snack(err.message, ERR_MS); }
      slogReload();
    },
    "slog-more"(b) { const id = b.dataset.id; if (!SLOG.open.delete(id)) SLOG.open.add(id); render(); },
    "slog-all"() { SLOG.all = !SLOG.all; render(); },
  });
  $("#marksDlg").addEventListener("input", (e) => {
    const f = SLOG.form;
    if (!f || f.busy) return;
    if (e.target.name === "slKind") { f.lasting = e.target.value === "stays"; f.error = null; slogForm(); $("#marksDlg input[name=slKind]:checked").focus(); return; }
    if (e.target.dataset.sl) f[e.target.dataset.sl] = e.target.value;
  });
  $("#marksDlg").addEventListener("click", (e) => {
    const chip = e.target.closest("[data-sl-name]");
    if (chip) { SLOG.form.label = $("#sl-label").value = chip.dataset.slName; $("#sl-label").focus(); }
  });
