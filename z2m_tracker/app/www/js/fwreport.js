// Shepherd sidebar script (fwreport): telling others whether a firmware update worked. Loaded on demand (lazy.js).
// Plain scripts with no build step: they share one global scope and index.html loads them in order.
"use strict";
  // ------------------------------------------------------------ firmware report
  // The app writes the report (api/community/firmware, firmware_reports.py) and this shows it word for word.
  // Nothing is posted from here: Continue opens the pre-filled GitHub form a device rating uses.
  const FR_OUTCOMES = ["worked", "broke"];
  let frSeq = 0;
  const frReady = () => !!state.fwrep?.result && !state.fwrep.result.problems.length;
  const frNote = () => t(state.fwrep.result?.problems.length ? `fwreport.pick_${state.fwrep.result.problems[0]}` : "fwreport.github_note");
  const renderFwReport = () => {
    const s = state.fwrep, d = state.byIeee.get(s.ieee), dlg = $("#fwrepDlg"), top = dlg.querySelector(".more-body")?.scrollTop || 0;
    const chip = (act, k, on, label) => `<button type="button" class="chip" data-act="${act}" data-v="${k}" aria-pressed="${on}">${ic("check", "s18")}${th(label)}</button>`;
    const up = fwInstalled(d);
    dlg.innerHTML = `
      <div class="more-head"><button class="icon-btn" data-act="fwrep-close" aria-label="${esc(t("common.close"))}">${ic("close")}</button><div class="titles"><h2 id="frTitle">${th("fwreport.title")}</h2></div></div>
      <div class="more-body"><p class="tnote rp-intro">${th("fwreport.intro", { model: esc([d?.vendor || d?.manufacturer, d?.model || d?.model_id].filter(Boolean).join(" ")), version: esc(up ? fwName(up) : "") })}</p>
        <div class="cm-share fr-form">
          <div class="chips" role="group" aria-label="${esc(t("fwreport.title"))}">${FR_OUTCOMES.map((k) => chip("fwrep-outcome", k, s.outcome === k, `fwreport.${k}`)).join("")}</div>
          ${s.outcome === "broke" ? `<div class="sub-h">${th("fwreport.what")}</div><div class="chips" role="group" aria-label="${esc(t("fwreport.what"))}">${FW_FAULTS.map((k) => chip("fwrep-fault", k, s.faults.includes(k), `fwreport.fault.${k}`)).join("")}</div>` : ""}
          <div class="sub-h">${th("community.preview")}</div>
          <p class="t2" id="frName"></p><pre id="frPreview" aria-live="polite"></pre>
          <p class="cm-note" id="frNote" role="status"></p>
          <p class="cm-tip muted">${th("fwreport.private")}</p>
        </div></div>
      <div class="rep-foot"><button class="btn" data-act="fwrep-close">${th("common.cancel")}</button><button class="btn" id="frCopy" data-act="fwrep-copy">${ic("content-copy", "s18")}${th("community.copy")}</button>
        <a class="btn filled" id="frGo" target="_blank" rel="noopener">${ic("open-in-new", "s18")}${th("community.continue")}</a></div>`;
    frDraw();
    dlg.querySelector(".more-body").scrollTop = top;
  };
  // The report and the buttons under it. No link until every choice is made.
  const frDraw = () => {
    const r = state.fwrep.result, ok = frReady(), go = $("#frGo");
    $("#frName").textContent = r?.title || "";
    $("#frPreview").textContent = r?.text || t("common.loading");
    $("#frNote").textContent = r ? frNote() : "";
    $("#frCopy").disabled = !ok;
    go.setAttribute("aria-disabled", String(!ok));
    if (ok) go.href = r.url; else go.removeAttribute("href");
  };
  const frLoad = async () => {
    const s = state.fwrep, seq = ++frSeq;
    try {
      const r = await api("api/community/firmware", { ieee: s.ieee, choice: { outcome: s.outcome, faults: s.faults } });
      if (seq !== frSeq || state.fwrep !== s) return;
      s.result = r; frDraw();
    } catch (err) { if (seq === frSeq && state.fwrep === s) $("#frNote").textContent = err.message; }
  };
  const frPicked = (act, v) => {
    // The old report goes at once, so what is shown and what the button opens never differ.
    state.fwrep.result = null;
    renderFwReport();
    document.querySelector(`#fwrepDlg [data-act="${act}"][data-v="${CSS.escape(v)}"]`)?.focus({ preventScroll: true });
    return frLoad();
  };
  Object.assign(actions, {
    "fwrep-open"(b) {
      const dlg = $("#fwrepDlg");
      if (dlg.open || !state.byIeee.has(b.dataset.ieee)) return;
      state.fwrep = { ieee: b.dataset.ieee, outcome: "", faults: [], result: null };
      renderFwReport();
      dlg.showModal();
      return frLoad();
    },
    "fwrep-close"() { $("#fwrepDlg").close(); },
    "fwrep-outcome"(b) { state.fwrep.outcome = b.dataset.v; if (b.dataset.v !== "broke") state.fwrep.faults = []; return frPicked("fwrep-outcome", b.dataset.v); },
    "fwrep-fault"(b) {
      const s = state.fwrep, k = b.dataset.v;
      s.faults = s.faults.includes(k) ? s.faults.filter((x) => x !== k) : [...s.faults, k];
      return frPicked("fwrep-fault", k);
    },
    async "fwrep-copy"() {
      if (!frReady()) return;
      let ok = false;
      try { if (navigator.clipboard && window.isSecureContext) { await navigator.clipboard.writeText(state.fwrep.result.text); ok = true; } } catch (e) { /* plain http: fall back */ }
      if (!ok) {
        // The dialog makes the page behind it inert, so the old way of copying selects the text shown here.
        const range = document.createRange(), sel = getSelection();
        range.selectNodeContents($("#frPreview")); sel.removeAllRanges(); sel.addRange(range);
        try { ok = document.execCommand("copy"); } catch (e) { ok = false; }
      }
      const note = $("#frNote");
      if (note) note.textContent = t(ok ? "community.copied" : "feedback.copy_failed");
    },
  });
  $("#fwrepDlg").addEventListener("click", (e) => {
    const go = e.target.closest("#frGo");
    if (!go) return;
    if (!frReady()) { e.preventDefault(); return; }
    // The link opens GitHub in a new tab; the dialog closes here.
    setTimeout(() => { $("#fwrepDlg").close(); snack(t("community.opened"), 5000); }, 0);
  });
  $("#fwrepDlg").addEventListener("close", () => { state.fwrep = null; });
