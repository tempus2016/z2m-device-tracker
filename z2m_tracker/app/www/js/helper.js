// Shepherd sidebar script (helper): a report about a device or network with the names left out. Loaded on demand (lazy.js).
// Plain scripts with no build step: they share one global scope and index.html loads them in order.
"use strict";
  // ------------------------------------------------------------ report for a helper
  // The app writes the text (api/helper_report, helper_report.py). Copy and Download use the very text on
  // screen, so nothing is shared that wasn't shown.
  const renderHelper = () => {
    const h = state.helper, dlg = $("#helperDlg");
    if (!h) return;
    const nets = state.data?.instances || [];
    const pick = !h.ieee && nets.length > 1 ? `<div class="hr-net"><label for="hrNet">${th("helper.network")}</label><select class="field" id="hrNet">${nets.map((n) => `<option value="${esc(n)}" ${n === h.net ? "selected" : ""}>${esc(netLabel(n))}</option>`).join("")}</select></div>` : "";
    const off = h.text ? "" : "disabled";
    const body = h.error ? `<div class="alerts"><div class="alert" style="--a: var(--error)" role="alert">${ic("alert-circle")}<div class="body">${th("helper.failed", { error: esc(h.error) })}</div></div></div>`
      : `<div class="sub-h">${th("helper.preview")}</div><pre class="hr-pre" aria-busy="${!h.text}">${h.text ? esc(h.text) : th("common.loading")}</pre>`;
    dlg.innerHTML = `
      <div class="more-head"><button class="icon-btn" data-act="helper-close" aria-label="${esc(t("common.close"))}">${ic("close")}</button><div class="titles"><h2 id="hrTitle">${th("helper.title")}</h2></div></div>
      <div class="more-body" tabindex="0" role="group" aria-label="${esc(t("helper.preview"))}"><p class="tnote rp-intro">${th(h.ieee ? "helper.intro_device" : "helper.intro_network")} ${th("helper.private")}</p>${pick}${body}</div>
      <p class="tnote hr-status" id="hrStatus" role="status"></p>
      <div class="rep-foot"><button class="btn" data-act="helper-close">${th("common.close")}</button><button class="btn outlined" data-act="helper-download" ${off}>${ic("download", "s18")}${th("helper.download")}</button><button class="btn filled" data-act="helper-copy" ${off}>${ic("content-copy", "s18")}${th("helper.copy")}</button></div>`;
  };
  const helperLoad = async () => {
    const h = state.helper = { ...state.helper, text: "", error: null };
    renderHelper();
    try { h.text = (await api(`api/helper_report?${h.ieee ? `ieee=${encodeURIComponent(h.ieee)}` : `net=${encodeURIComponent(h.net)}`}`)).markdown; }
    catch (err) { h.error = err.message; }
    // Closed, or another network picked meanwhile.
    if (state.helper !== h) return;
    renderHelper();
  };
  // The page's own message bar is behind this dialog, so the dialog says it itself.
  const helperSay = (key) => { const el = $("#hrStatus"); if (el) el.textContent = t(key); };
  // The dialog makes the page behind it inert, so the old way of copying has to select the text inside it.
  const helperCopy = async (text) => {
    try { if (navigator.clipboard && window.isSecureContext) { await navigator.clipboard.writeText(text); helperSay("helper.copied"); return; } } catch (e) { /* plain http: fall back */ }
    const range = document.createRange(), picked = getSelection();
    range.selectNodeContents($("#helperDlg .hr-pre"));
    picked.removeAllRanges(); picked.addRange(range);
    let ok = false; try { ok = document.execCommand("copy"); } catch (e) { ok = false; }
    if (ok) picked.removeAllRanges();
    helperSay(ok ? "helper.copied" : "feedback.copy_failed");
  };
  Object.assign(actions, {
    "helper-open"(b) {
      const dlg = $("#helperDlg"), nets = state.data?.instances || [];
      if (dlg.open) return;
      const picked = pickedNet();
      state.helper = { ieee: b.dataset.ieee || "", net: nets.includes(picked) ? picked : nets[0] || "" };
      dlg.showModal();
      return helperLoad();
    },
    "helper-close"() { $("#helperDlg").close(); },
    "helper-copy"() { if (state.helper?.text) return helperCopy(state.helper.text); },
    "helper-download"() {
      if (!state.helper?.text) return;
      const url = URL.createObjectURL(new Blob([state.helper.text], { type: "text/markdown;charset=utf-8" }));
      const a = document.createElement("a");
      a.href = url; a.download = state.helper.ieee ? "shepherd-device-report.md" : "shepherd-network-report.md";
      a.click();
      setTimeout(() => URL.revokeObjectURL(url), 10000);
    },
  });
  $("#helperDlg").addEventListener("change", (e) => {
    if (e.target.id !== "hrNet" || !state.helper) return;
    state.helper.net = e.target.value;
    helperLoad().then(() => $("#hrNet")?.focus());
  });
  $("#helperDlg").addEventListener("close", () => { state.helper = null; });
