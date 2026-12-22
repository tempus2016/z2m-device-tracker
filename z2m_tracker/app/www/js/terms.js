// Shepherd sidebar script (terms): help on technical words. Loaded after core.js, before the views that call term().
// Plain scripts with no build step: they share one global scope and index.html loads them in order.
"use strict";
  // ------------------------------------------------------------ term help
  // A technical word used as a label becomes a real button with a dotted underline. Clicking it (or
  // Enter/Space, or resting a mouse on it) opens one shared box with a one-line meaning from the
  // glossary in i18n ("term.<id>.title" and "term.<id>.text"), this device's own number when the caller
  // gives one, and a link to the guide. Each id maps to the guide page that says more about it.
  // docs/guide/Glossary.md lists the same terms: tests/test_term_help.py keeps the three in step.
  const TERM_GUIDE = "https://tempus2016.github.io/z2m-device-tracker/";
  const TERMS = {
    signal: "health-checks.html#weak-signal-and-signal-dropping",
    lqi: "health-checks.html#weak-signal-and-signal-dropping",
    rssi: "health-checks.html#weak-signal-and-signal-dropping",
    coordinator: "network-map.html",
    router: "network-map.html",
    end_device: "network-map.html",
    parent: "network-map.html",
    children: "network-map.html",
    hops: "network-map.html",
    route: "network-map.html",
    mesh: "network-map.html",
    channel: "network-map.html#zigbee-channel-and-wi-fi",
    pan_id: "glossary.html",
    ieee: "glossary.html",
    interview: "pairing-and-moving-devices.html",
    firmware: "firmware-updates.html",
    ota: "firmware-updates.html",
    binding: "bindings.html",
    reporting: "glossary.html",
    retained: "glossary.html",
    matter: "zha-and-matter.html",
    thread: "thread.html",
    border_router: "thread.html",
    bt_proxy: "wi-fi-and-bluetooth.html",
  };
  const TERM_KEY = "z2mt.terms";
  const termsOn = () => store.get(TERM_KEY) !== "0";
  // term(id, label, value, note) -> HTML. `label` is HTML already (th(...)); `value` and `note` are plain
  // text for the "This device" line. With the setting off, or an id the glossary does not have, the
  // label comes back unchanged.
  const term = (id, label, value, note) => {
    if (!termsOn() || !Object.hasOwn(TERMS, id)) return label;
    const has = value !== null && value !== undefined && value !== "";
    return `<button type="button" class="term" data-term="${esc(id)}" aria-haspopup="dialog" aria-expanded="false"${has ? ` data-term-value="${esc(value)}"` : ""}${has && note ? ` data-term-note="${esc(note)}"` : ""}>${label}</button>`;
  };
  // The same help as a small icon button, for beside a label that is itself a button (a sortable column header).
  const termIcon = (id) => {
    if (!termsOn() || !Object.hasOwn(TERMS, id)) return "";
    return `<button type="button" class="term term-ic" data-term="${esc(id)}" aria-haspopup="dialog" aria-expanded="false" aria-label="${esc(t("term.about", { term: t(`term.${id}.title`) }))}">${ic("help-circle-outline")}</button>`;
  };
  // The term for a Zigbee device's type, for a "Type" label: its value is the word that needs explaining.
  const termOfType = (type) => ({ Coordinator: "coordinator", Router: "router", EndDevice: "end_device" })[type] || "";
  // [value, note] for a link quality figure against the weak signal limit (the device's own, or the setting).
  const termLqi = (d, lqi) => {
    if (lqi === null || lqi === undefined || !d || d.type === "Coordinator") return [];
    const limit = d.limits?.weak_lqi ?? state.data?.options?.weak_signal_lqi ?? 30;
    return [Math.round(lqi), t(lqi < limit ? "term.note.lqi_weak" : "term.note.lqi_ok", { limit })];
  };
  // [value, note] for a signal in dBm, judged by the same cut-offs as the signal bars.
  const termDbm = (dbm, cut = [-55, -67, -75]) => {
    if (dbm === null || dbm === undefined) return [];
    return [`${Math.round(dbm)} dBm`, t(dbm >= cut[1] ? "signal.strong" : dbm >= cut[2] ? "signal.fair" : "signal.weak")];
  };

  const TERM_POP = { el: null, anchor: null, id: null, nth: 0, hover: false, timer: 0 };
  const termPopOpen = () => !!TERM_POP.el?.isConnected && TERM_POP.el.classList.contains("open");
  // A redraw replaces the button the box hangs from: find the one that took its place.
  const termAnchor = () => {
    if (TERM_POP.anchor?.isConnected) return TERM_POP.anchor;
    return TERM_POP.id ? document.querySelectorAll(`.term[data-term="${CSS.escape(TERM_POP.id)}"]`)[TERM_POP.nth] || null : null;
  };
  const termPlace = () => {
    const pop = TERM_POP.el, a = termAnchor();
    if (!pop || !a) return;
    const r = a.getBoundingClientRect(), vw = document.documentElement.clientWidth, vh = window.innerHeight, gap = 6, edge = 8;
    pop.style.width = `${Math.min(300, vw - edge * 2)}px`;
    const w = pop.offsetWidth, h = pop.offsetHeight;
    const left = Math.max(edge, Math.min(r.left, vw - w - edge));
    // Below the word; above it when there is no room below; pinned to the top edge when neither fits.
    const top = r.bottom + gap + h <= vh - edge ? r.bottom + gap : Math.max(edge, r.top - gap - h);
    pop.style.left = `${Math.round(left)}px`;
    pop.style.top = `${Math.round(top)}px`;
  };
  const termClose = (refocus = false) => {
    clearTimeout(TERM_POP.timer);
    const pop = TERM_POP.el, a = termAnchor();
    if (pop?.isConnected) {
      try { if (pop.matches(":popover-open")) pop.hidePopover(); } catch (e) { /* no Popover API: the class hides it */ }
      pop.classList.remove("open");
    }
    document.querySelectorAll('.term[aria-expanded="true"]').forEach((b) => b.setAttribute("aria-expanded", "false"));
    TERM_POP.anchor = null; TERM_POP.id = null; TERM_POP.hover = false;
    if (refocus) a?.focus({ preventScroll: true });
  };
  const termOpen = (btn, hover = false) => {
    const id = btn.dataset.term;
    if (!Object.hasOwn(TERMS, id)) return;
    termClose();
    // Inside an open dialog the box must live in that dialog: everything outside a modal dialog is inert.
    const host = btn.closest("dialog[open]") || document.body;
    let pop = TERM_POP.el;
    if (!pop?.isConnected || pop.parentElement !== host) {
      pop?.remove();
      pop = TERM_POP.el = document.createElement("div");
      pop.className = "term-pop"; pop.id = "termPop"; pop.tabIndex = -1;
      pop.setAttribute("role", "dialog"); pop.setAttribute("aria-labelledby", "termPopTitle"); pop.setAttribute("aria-describedby", "termPopText");
      // The top layer, where the Popover API exists, so no card or dialog can clip it.
      if (typeof pop.showPopover === "function") pop.setAttribute("popover", "manual");
      host.append(pop);
    }
    const value = btn.dataset.termValue, note = btn.dataset.termNote;
    pop.innerHTML = `<div class="term-head"><b id="termPopTitle">${th(`term.${id}.title`)}</b><button type="button" class="icon-btn" data-term-close aria-label="${esc(t("common.close"))}">${ic("close", "s18")}</button></div>
      <p id="termPopText">${th(`term.${id}.text`)}</p>
      ${value !== undefined ? `<p class="term-value">${th("term.this_device", { value: `<b>${esc(value)}</b>` })}${note ? ` ${esc(note)}` : ""}</p>` : ""}
      <a class="btn" href="${TERM_GUIDE}${TERMS[id]}" target="_blank" rel="noopener">${th("term.more")}${ic("open-in-new", "s18")}</a>`;
    TERM_POP.anchor = btn; TERM_POP.id = id; TERM_POP.hover = hover;
    TERM_POP.nth = Math.max(0, [...document.querySelectorAll(`.term[data-term="${CSS.escape(id)}"]`)].indexOf(btn));
    btn.setAttribute("aria-expanded", "true");
    pop.classList.add("open");
    try { pop.showPopover?.(); } catch (e) { /* falls back to position: fixed */ }
    termPlace();
    // Opened by hand, focus moves in so a screen reader reads it and Tab reaches the link. Hover leaves focus alone.
    if (!hover) pop.focus({ preventScroll: true });
  };

  if (typeof document !== "undefined") {
    const inPop = (n) => !!(n && TERM_POP.el && TERM_POP.el.contains(n));
    // Capture phase, and the event stops here: a term inside a sortable header or a clickable row must
    // only open its help, never sort the table or open the row.
    document.addEventListener("click", (e) => {
      if (e.target.closest?.("[data-term-close]")) { e.preventDefault(); e.stopPropagation(); termClose(true); return; }
      const btn = e.target.closest?.(".term[data-term]");
      if (!btn) return;
      e.preventDefault(); e.stopPropagation();
      clearTimeout(TERM_POP.timer);
      if (termPopOpen() && termAnchor() === btn) {
        // A click on a box that only hover opened keeps it; a second click closes it.
        if (TERM_POP.hover) { TERM_POP.hover = false; TERM_POP.el.focus({ preventScroll: true }); } else termClose(true);
      } else termOpen(btn);
    }, true);
    document.addEventListener("pointerdown", (e) => {
      if (termPopOpen() && !inPop(e.target) && !e.target.closest?.(".term[data-term]")) termClose();
    }, true);
    // Escape closes the box only: not the dialog or device page it is shown over.
    window.addEventListener("keydown", (e) => {
      if (e.key !== "Escape" || !termPopOpen()) return;
      e.preventDefault(); e.stopPropagation();
      termClose(!TERM_POP.hover || inPop(document.activeElement));
    }, true);
    document.addEventListener("cancel", (e) => { if (termPopOpen() && e.target.contains?.(TERM_POP.el)) { e.preventDefault(); termClose(true); } }, true);
    document.addEventListener("scroll", (e) => { if (termPopOpen() && !inPop(e.target)) termClose(); }, { capture: true, passive: true });
    window.addEventListener("resize", () => { if (termPopOpen()) termClose(); });
    document.addEventListener("focusout", (e) => {
      if (!termPopOpen() || TERM_POP.hover || !inPop(e.target)) return;
      const to = e.relatedTarget;
      // No next target means a redraw or a click on nothing: pointerdown and the redraw deal with those.
      if (to && !inPop(to) && to !== termAnchor()) termClose();
    });
    // A mouse resting on a term opens it after a moment, and it stays while the pointer is on the word or the box.
    const fine = () => matchMedia("(hover: hover) and (pointer: fine)").matches;
    document.addEventListener("mouseover", (e) => {
      if (!fine()) return;
      const btn = e.target.closest?.(".term[data-term]");
      if (btn) {
        clearTimeout(TERM_POP.timer);
        if (!(termPopOpen() && termAnchor() === btn)) TERM_POP.timer = setTimeout(() => { if (btn.isConnected && !(termPopOpen() && !TERM_POP.hover)) termOpen(btn, true); }, 400);
      } else if (inPop(e.target)) clearTimeout(TERM_POP.timer);
    });
    document.addEventListener("mouseout", (e) => {
      if (!fine()) return;
      const from = e.target.closest?.(".term[data-term]") || (inPop(e.target) ? TERM_POP.el : null);
      if (!from) return;
      const to = e.relatedTarget;
      if (to && (inPop(to) || to.closest?.(".term[data-term]") === termAnchor())) return;
      clearTimeout(TERM_POP.timer);
      if (termPopOpen() && TERM_POP.hover) TERM_POP.timer = setTimeout(() => { if (termPopOpen() && TERM_POP.hover) termClose(); }, 300);
    });
    // The Settings switch. It is kept in this browser, like the theme.
    document.addEventListener("change", (e) => {
      if (e.target.id !== "termHelp") return;
      store.set(TERM_KEY, e.target.checked ? "1" : "0");
      termClose();
    });
  }
  if (typeof module !== "undefined") module.exports = { TERMS, TERM_GUIDE };
