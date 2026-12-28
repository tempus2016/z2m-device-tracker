// Shepherd sidebar script (palette): "Jump to anything", the search that opens with Ctrl+K, Cmd+K or /.
// Plain scripts with no build step: they share one global scope. lazy.js loads this one on demand.
"use strict";
  // ------------------------------------------------------------ matching (pure: tests/test_palette.py runs it in node)
  // An item is { kind: "device" | "page" | "action", title, sub, keys }. keys is extra text to match that
  // is not shown (an address, a theme name).
  const PALETTE_MAX = 8;
  const PALETTE_KINDS = ["device", "page", "action"];
  const paletteWords = (query) => String(query ?? "").toLowerCase().split(/\s+/).filter(Boolean);
  // How well one typed word fits one text: 0 the text starts with it, 1 a word in the text starts with it,
  // 2 it is somewhere inside, -1 not there at all.
  const paletteFit = (text, word) => {
    const at = text.indexOf(word);
    if (at < 0) return -1;
    if (at === 0) return 0;
    for (let i = at; i >= 0; i = text.indexOf(word, i + 1)) if (!/[\p{L}\p{N}]/u.test(text[i - 1])) return 1;
    return 2;
  };
  // Every typed word must be in the title, the second line or the keys. A lower score is a better match:
  // a hit in the title beats one in the second line, and the start of a word beats the middle of one.
  // null: the item does not match.
  const paletteScore = (item, words) => {
    const title = String(item.title ?? "").toLowerCase(), rest = `${item.sub ?? ""} ${item.keys ?? ""}`.toLowerCase();
    let score = 0;
    for (const w of words) {
      const a = paletteFit(title, w), b = paletteFit(rest, w);
      if (a < 0 && b < 0) return null;
      score += a >= 0 ? a : 3 + b;
    }
    return score;
  };
  // The best matches, at most `limit`. Equal scores keep devices first, then pages, then actions, then by name.
  // With nothing typed: the pages and actions in the order given, so the list is a menu.
  const paletteSearch = (items, query, limit = PALETTE_MAX) => {
    const words = paletteWords(query);
    if (!words.length) return items.filter((x) => x.kind !== "device").slice(0, limit);
    const kind = (x) => { const k = PALETTE_KINDS.indexOf(x.kind); return k < 0 ? PALETTE_KINDS.length : k; };
    return items
      .map((item, n) => ({ item, n, score: paletteScore(item, words) }))
      .filter((x) => x.score !== null)
      .sort((a, b) => a.score - b.score || kind(a.item) - kind(b.item) || String(a.item.title).localeCompare(String(b.item.title)) || a.n - b.n)
      .slice(0, limit)
      .map((x) => x.item);
  };
  if (typeof module !== "undefined" && module.exports) module.exports = { paletteWords, paletteFit, paletteScore, paletteSearch, PALETTE_MAX };

  // ------------------------------------------------------------ the dialog
  if (typeof document !== "undefined") {
    const PAL = { items: [], shown: [], at: 0, opener: null, openerKey: null, secs: [] };
    // Menu entries the palette offers too. The others in the menu are links out or rarely wanted.
    const MENU_ACTS = new Set(["scan", "pause", "resume-alerts", "theme"]);
    const PAGE_ICONS = { health: "heart-pulse", devices: "zigbee", network: "sitemap", upkeep: "battery-sync", activity: "history", settings: "cog", wall: "tablet" };
    // Leave an open device first, the way a tab does.
    const leaveOpen = () => { if ($("#more").open || (usePage() && state.open)) closeDevice(); };
    // Settings has no table of its sections: they are the cards it draws. Their names are read from the
    // section list each time Settings is drawn, and kept for this browser so they can be found from any tab.
    const SECS_KEY = "z2mt.palSecs";
    const readSecs = () => {
      if (state.view !== "settings") return;
      const secs = [...document.querySelectorAll("#view .set-nav [data-jump]")].map((c) => [c.querySelector(".sn-t")?.textContent || "", c.querySelector(".sn-d")?.textContent || ""]).filter((x) => x[0]);
      if (!secs.length) return;
      PAL.secs = secs;
      store.set(SECS_KEY, JSON.stringify({ lang: document.documentElement.lang, secs }));
    };
    const storedSecs = () => {
      if (PAL.secs.length) return PAL.secs;
      try { const v = JSON.parse(store.get(SECS_KEY) || "null"); if (v?.lang === document.documentElement.lang && Array.isArray(v.secs)) PAL.secs = v.secs.filter((x) => Array.isArray(x) && typeof x[0] === "string").map((x) => [x[0], String(x[1] || "")]); } catch (e) { /* an unreadable list is rebuilt on the next visit to Settings */ }
      return PAL.secs;
    };
    new MutationObserver(readSecs).observe($("#view"), { childList: true });
    // Settings loads before it draws: wait for the section's chip, then use it like a tap on it.
    const openSec = (title) => {
      leaveOpen();
      if (state.view !== "settings") go("settings");
      let tries = 0;
      const find = () => {
        if (state.view !== "settings") return;
        const chip = [...document.querySelectorAll("#view .set-nav [data-jump]")].find((c) => c.querySelector(".sn-t")?.textContent === title);
        if (!chip) { if (++tries < 50) setTimeout(find, 100); return; }
        const n = Number(chip.dataset.jump.slice(4));
        if (setPhone()) { if (state.setSec !== n) openSetSec(n); } else chip.click();
      };
      find();
    };
    const paletteItems = () => {
      const page = t("palette.page"), action = t("palette.action");
      const tabs = [], subs = [], acts = [];
      // Pages come from the view tables the tabs use, so a new tab or sub-view shows up here by itself.
      for (const v of VIEWS) {
        // Updates is drawn as a sub-view of Upkeep.
        if (v === "updates") continue;
        const tab = t(`tabs.${v}`);
        const icon = ic(PAGE_ICONS[v] || "chevron-right", "s20");
        tabs.push({ kind: "page", title: tab, sub: page, icon, run() { leaveOpen(); go(v); } });
        if (!SUBS[v]) continue;
        for (const k of subsOf(v)) {
          // Simple mode: the pages it hides are not offered; "Switch to Advanced mode" below is.
          if (simpleHides(v, k)) continue;
          const isView = v === "upkeep" && k === "updates";
          subs.push({ kind: "page", title: t(isView ? "tabs.updates" : `sub.${k}`), sub: tab, icon, run() { leaveOpen(); if (isView) go("updates"); else { goSub(v, k); window.scrollTo(0, 0); } } });
        }
      }
      const settings = t("tabs.settings");
      for (const [title, desc] of storedSecs()) subs.push({ kind: "page", title, sub: settings, keys: desc, icon: ic("cog", "s20"), run() { openSec(title); } });
      // Actions are the menu's own entries: picking one presses it, so both always do the same thing.
      for (const el of document.querySelectorAll('#menu [role="menuitem"]')) {
        if (!(el.hasAttribute("download") || MENU_ACTS.has(el.dataset.act)) || (el.dataset.act === "scan" && !canScan())) continue;
        acts.push({ kind: "action", title: el.textContent.trim(), sub: action, keys: el.dataset.act === "theme" ? THEMES.map((x) => t(`theme.${x}`)).join(" ") : "", icon: (el.querySelector("svg")?.outerHTML || "").replace('class="mdi "', 'class="mdi s20"'), run() { el.click(); } });
      }
      acts.push({ kind: "action", title: t(isSimple() ? "mode.to_advanced" : "mode.to_simple"), sub: action, keys: `${t("mode.setting")} ${t("mode.simple")} ${t("mode.advanced")}`, icon: ic("tune", "s20"), run() { actions["mode-toggle"](); } });
      if (state.data?.instances?.length && !isZha()) acts.push({ kind: "action", title: t("pair.title"), sub: action, icon: ic("plus", "s20"), run() { actions.pair(); } });
      acts.push({ kind: "action", title: t("buy.title"), sub: action, keys: t("buy.card"), icon: ic("magnify", "s20"), run() { needPart("advice").then((ok) => ok && actions["advice-open"]()); } });
      // This order is what shows before anything is typed: the tabs, then the actions.
      const out = [...tabs, ...acts, ...subs];
      for (const d of state.data?.devices || []) {
        out.push({ kind: "device", title: nameOf(d) || d.ieee, sub: [d.area, [vendorOf(d), d.model].filter(Boolean).join(" ")].filter(Boolean).join(" · "), keys: [d.ieee, d.status === "removed" ? t("status.removed") : ""].join(" "), icon: ic(kindIcon(d), "s20"), run() { openDevice(d.ieee); } });
      }
      return out;
    };
    const paletteMark = () => {
      const q = $("#palQ");
      document.querySelectorAll("#palList [role=option]").forEach((el, n) => el.setAttribute("aria-selected", String(n === PAL.at)));
      const cur = document.getElementById(`pal-${PAL.at}`);
      if (cur) { q.setAttribute("aria-activedescendant", cur.id); cur.scrollIntoView({ block: "nearest" }); } else q.removeAttribute("aria-activedescendant");
    };
    // Only the list is redrawn while typing, so the field keeps the focus and what is typed.
    const paletteList = () => {
      const query = $("#palQ").value;
      PAL.shown = paletteSearch(PAL.items, query, PALETTE_MAX);
      PAL.at = 0;
      $("#palList").innerHTML = PAL.shown.map((x, n) => `<div class="pl-item" role="option" id="pal-${n}" data-pal="${n}" aria-selected="false">${x.icon}<span>${esc(x.title)}<small>${esc(x.sub || "")}</small></span></div>`).join("");
      const none = $("#palNone");
      none.hidden = PAL.shown.length > 0;
      none.textContent = PAL.shown.length ? "" : t("palette.none", { query: query.trim() });
      $("#palCount").textContent = PAL.shown.length ? t("palette.count", { n: PAL.shown.length }) : none.textContent;
      paletteMark();
    };
    const paletteFocusBack = () => {
      const el = PAL.opener?.isConnected && PAL.opener.getClientRects().length ? PAL.opener : PAL.openerKey ? document.querySelector(PAL.openerKey) : null;
      PAL.opener = PAL.openerKey = null;
      if (el && el !== document.activeElement) el.focus({ preventScroll: true });
    };
    const paletteOpen = () => {
      const dlg = $("#paletteDlg");
      if (dlg.open) return;
      // On top of the device dialog is fine: a result replaces or closes it. Not on top of a question or a wizard.
      if (document.querySelector("dialog[open]:not(#more)")) return;
      // The menu closes itself; a button inside it is hidden by then, so focus goes back to the menu's button.
      const at = document.activeElement;
      PAL.opener = at?.closest?.("#menu") ? $("#menuBtn") : at; PAL.openerKey = focusKey(PAL.opener);
      PAL.items = paletteItems();
      dlg.innerHTML = `
        <div class="more-head pal-head"><button class="icon-btn" data-act="palette-close" aria-label="${esc(t("common.close"))}">${ic("close")}</button>
          <h2 class="sr" id="palTitle">${th("palette.title")}</h2>
          <div class="search">${ic("magnify")}<input id="palQ" type="text" role="combobox" aria-expanded="true" aria-controls="palList" aria-autocomplete="list" aria-label="${esc(t("palette.title"))}" placeholder="${esc(t("palette.placeholder"))}" autocomplete="off" autocapitalize="off" spellcheck="false" enterkeyhint="go" maxlength="100"></div></div>
        <div class="more-body pal-body"><div class="pl-list" id="palList" role="listbox" aria-label="${esc(t("palette.results"))}"></div><p class="pl-hint" id="palNone" hidden></p>
          <p class="pl-hint pal-keys">${th("palette.keys")}</p><div class="sr" role="status" id="palCount"></div></div>`;
      paletteList();
      dlg.showModal();
      $("#palQ").focus();
    };
    const paletteRun = (n) => {
      const item = PAL.shown[n];
      if (!item) return;
      // Focus goes back first, so a result that moves it (a device page, a question) has the last word.
      const dlg = $("#paletteDlg");
      dlg.close(); paletteFocusBack();
      item.run();
    };
    Object.assign(actions, {
      palette() { paletteOpen(); },
      "palette-close"() { $("#paletteDlg").close(); },
    });
    const dlg = $("#paletteDlg");
    // Escape and the close button end here. After a result was picked the opener is already cleared.
    dlg.addEventListener("close", () => { paletteFocusBack(); PAL.items = []; PAL.shown = []; dlg.innerHTML = ""; });
    dlg.addEventListener("input", (e) => { if (e.target.id === "palQ") paletteList(); });
    dlg.addEventListener("click", (e) => {
      if (e.target === dlg) { dlg.close(); return; }
      const row = e.target.closest("[data-pal]");
      if (row) paletteRun(Number(row.dataset.pal));
    });
    dlg.addEventListener("keydown", (e) => {
      if (e.target.id !== "palQ" || e.isComposing) return;
      if (e.key === "ArrowDown" || e.key === "ArrowUp") {
        e.preventDefault();
        const n = PAL.shown.length;
        if (n) { PAL.at = (PAL.at + (e.key === "ArrowDown" ? 1 : -1) + n) % n; paletteMark(); }
      } else if (e.key === "Enter") { e.preventDefault(); paletteRun(PAL.at); }
    });
    // Ctrl+K or Cmd+K anywhere; "/" when not typing. Capture, so no other shortcut sees the key first.
    document.addEventListener("keydown", (e) => {
      const k = (e.ctrlKey || e.metaKey) && !e.altKey && !e.shiftKey && e.key.toLowerCase() === "k";
      const a = document.activeElement;
      const typing = ["INPUT", "TEXTAREA", "SELECT"].includes(a?.tagName) || a?.isContentEditable;
      const slash = e.key === "/" && !e.ctrlKey && !e.metaKey && !e.altKey && !typing;
      if (!k && !slash) return;
      if (dlg.open) { if (k) { e.preventDefault(); dlg.close(); } return; }
      if (document.querySelector("dialog[open]:not(#more)")) return;
      e.preventDefault();
      paletteOpen();
    }, true);
  }
