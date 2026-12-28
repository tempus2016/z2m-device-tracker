// Shepherd sidebar script (advice): "Should I buy it?", what is known about any device model. Loaded on demand (lazy.js).
// Plain scripts with no build step: they share one global scope and index.html loads them in order.
"use strict";
  // ------------------------------------------------------------ should I buy it?
  // The app searches its own files (api/model_advice, model_advice.py); what is typed goes no further than
  // the app. Each figure names its source and how many reports it rests on, and says so when there are none.
  const AV_WAIT = 250;
  let avTimer = null, avSeq = 0;
  // One line of an answer: what it is, the figure, and where it comes from. value and from are HTML.
  const avFact = (label, value, from) => `<div class="av-fact"><span class="av-l">${label}</span><div><div class="av-v">${value ?? `<span class="muted">${th("buy.unknown")}</span>`}</div>${from ? `<small>${from}</small>` : ""}</div></div>`;
  const avFaults = (faults, total) => Object.entries(faults).map(([k, n]) => `${th(`community.tag.${k}`)} ${th("buy.of", { n, total })}`).join("<br>");
  const avCells = (list) => list.map((b) => `${b.type === "MANUAL" ? th("buy.see_manual") : b.type === "Rechargeable" ? th("buy.rechargeable") : esc(b.type)}${b.quantity > 1 ? ` × ${esc(b.quantity)}` : ""}`).join(` ${th("buy.or")} `);
  const avOwn = (o) => {
    const facts = [
      t("buy.you_have", { n: o.devices }),
      o.uptime_30d === null ? null : t("buy.uptime", { pct: num1(Math.floor(o.uptime_30d * 10) / 10) }),
      o.dropouts_per_month === null ? null : t("buy.dropouts", { n: num1(o.dropouts_per_month) }),
      o.battery_life_days === null ? null : t("buy.own_battery", { months: num1(o.battery_life_days / 30.44), n: o.battery_samples }),
    ].filter(Boolean);
    return `${esc(facts.join(" · "))}${o.uptime_30d === null ? `<br><span class="muted">${th("buy.too_new")}</span>` : ""}`;
  };
  const avModel = (m, open, min) => {
    const r = m.rating, name = cmName(m), from = r ? th("buy.from_ratings", { n: r.reports }) : th("buy.from_ratings_none");
    const verdict = r ? (r.verdict ? t(`community.verdict.${r.verdict}`) : t("buy.no_verdict", { min })) : null;
    const votes = r ? CM_VERDICTS.map((v) => `${t(`community.choice.${v}`)} ${r.counts?.[v] || 0}`).join(" · ") : "";
    const life = r?.battery_months ?? null;
    const lifeFrom = life === null ? "" : r.battery_samples === null ? th("buy.life_up_to", { n: r.reports }) : th("buy.life_from", { n: r.battery_samples });
    const firmware = m.firmware.map((f) => `<div>${esc(fwName(f))}: ${th("fwreport.counts", { worked: f.worked, broke: f.broke })}${fwFaults(f) ? `<br><span class="muted">${esc(fwFaults(f))}</span>` : ""}</div>`).join("");
    const best = r?.best_firmware ? `<div>${th("community.best_firmware")}: ${esc(r.best_firmware)}</div>` : "";
    const quotes = (r?.comments || []).map((q) => `<div class="cm-quote">${esc(q.text)}<small>${esc([CM_VERDICTS.includes(q.verdict) ? t(`community.choice.${q.verdict}`) : null, q.firmware ? t("community.firmware", { v: q.firmware }) : null, q.date ? fmtDate(`${q.date}T12:00:00`, false) : null].filter(Boolean).join(" · "))}</small></div>`).join("");
    const own = m.own.reduce((n, o) => n + o.devices, 0);
    const line = [r ? t("community.reports", { n: r.reports }) : t("buy.no_ratings"), own ? t("buy.you_have", { n: own }) : null].filter(Boolean).join(" · ");
    return `<details class="av-model" ${open ? "open" : ""}><summary><span class="state-ic" style="color:${cmTone(r?.verdict)}">${ic(cmIcon(r?.verdict))}</span><span class="text"><span class="t1">${esc(name)}</span><span class="t2">${esc([m.name || null, r?.verdict ? verdict : null, line].filter(Boolean).join(" · "))}</span></span></summary>
      ${avFact(th("buy.rating"), r ? `<b>${esc(verdict)}</b><br>${esc(votes)}` : null, from)}
      ${avFact(th("buy.faults"), r ? avFaults(r.faults, r.reports) || th("buy.no_faults", { n: r.reports }) : null, r ? from : "")}
      ${avFact(th("buy.battery"), m.battery.length ? avCells(m.battery) : null, th(m.battery.length ? "buy.from_library" : "buy.not_in_library"))}
      ${avFact(th("community.stat.battery"), life === null ? null : esc(t("community.months", { n: num1(life) })), lifeFrom)}
      ${avFact(th("buy.firmware"), firmware + best || null, firmware ? th("buy.from_firmware") : best ? from : th("buy.no_firmware"))}
      ${avFact(th("buy.own"), m.own.length ? m.own.map(avOwn).join("<br>") : th("buy.not_owned"), m.own.length ? th("buy.from_own") : "")}
      ${quotes}${r ? `<div class="row-actions"><a class="btn" href="${esc(cmIssues(m))}" target="_blank" rel="noopener">${ic("open-in-new", "s18")}${th("community.see_all")}</a></div>` : ""}</details>`;
  };
  const avResults = () => {
    const s = state.advice, r = s.result;
    if (s.error) return `<div class="alert" style="--a: var(--error)" role="alert">${ic("alert-circle")}<div class="body">${esc(s.error)}</div></div>`;
    if (!r?.ready) return "";
    if (!r.total) return emptyState("magnify", th("buy.none", { query: esc(r.query) }), `<p>${th("buy.none_text")}</p>`);
    return `${r.results.map((m) => avModel(m, r.results.length === 1, r.min_reports)).join("")}${r.total > r.results.length ? `<p class="tnote">${th("buy.more", { n: r.total - r.results.length })}</p>` : ""}`;
  };
  // Only the answer is redrawn, so typing keeps the focus.
  const avDraw = () => {
    const s = state.advice, r = s.result;
    $("#adviceDlg .rp-result").innerHTML = avResults();
    $("#avCount").textContent = !s.error && r?.ready ? t("buy.found", { n: r.total }) : t("buy.hint");
    const src = $("#avSources");
    if (r) src.textContent = [t("buy.sources", { rated: r.rated, batteries: r.batteries }), r.updated ? t("buy.updated", { date: fmtDate(r.updated, false) }) : null].filter(Boolean).join(" ");
  };
  const avSearch = async () => {
    const s = state.advice, seq = ++avSeq;
    if (!s) return;
    let result = null, error = null;
    try { result = await api(`api/model_advice?q=${encodeURIComponent(s.query)}`); } catch (err) { error = err.message; }
    if (seq !== avSeq || state.advice !== s) return;
    s.result = result; s.error = error;
    avDraw();
  };
  Object.assign(actions, {
    "advice-open"() {
      const dlg = $("#adviceDlg");
      if (dlg.open) return;
      state.advice = { query: "", result: null, error: null };
      dlg.innerHTML = `
        <div class="more-head"><button class="icon-btn" data-act="advice-close" aria-label="${esc(t("common.close"))}">${ic("close")}</button><div class="titles"><h2 id="avTitle">${th("buy.title")}</h2></div></div>
        <div class="more-body"><p class="tnote rp-intro">${th("buy.intro")}</p>
          <div class="cm-search"><input class="field" id="avQ" type="search" autocomplete="off" spellcheck="false" maxlength="80" placeholder="${esc(t("buy.placeholder"))}" aria-label="${esc(t("buy.placeholder"))}"></div>
          <p class="tnote" id="avCount" role="status">${th("buy.hint")}</p><div class="rp-result"></div><p class="tnote rp-intro" id="avSources"></p></div>
        <div class="rep-foot"><button class="btn" data-act="advice-close">${th("common.close")}</button></div>`;
      dlg.showModal();
      $("#avQ").focus();
      return avSearch();
    },
    "advice-close"() { $("#adviceDlg").close(); },
  });
  $("#adviceDlg").addEventListener("input", (e) => {
    if (e.target.id !== "avQ" || !state.advice) return;
    state.advice.query = e.target.value;
    clearTimeout(avTimer); avTimer = setTimeout(avSearch, AV_WAIT);
  });
  $("#adviceDlg").addEventListener("close", () => { clearTimeout(avTimer); state.advice = null; });
