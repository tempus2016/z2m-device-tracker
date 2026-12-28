// Shepherd sidebar script (picks): choosing devices and entities of Home Assistant to track. Loaded on demand (lazy.js).
// Plain scripts with no build step: they share one global scope and index.html loads them in order.
"use strict";
  // ------------------------------------------------------------ picked devices: the picker
  // The app searches Home Assistant (api/picks/search, picked.py) and leaves out what another source tracks.
  // The list of picks itself is drawn by picksBlock (settings.js).
  let pickTimer = 0;
  const pickRow = (r, n) => {
    const what = r.kind === "device" ? [t("picks.device_n", { n: r.entities }), r.maker] : [t("picks.entity"), r.entity_id];
    return `<div class="set-row"><div class="text"><div class="t1">${esc(r.name)}</div><div class="t2 pick-id">${esc([...what, r.area].filter(Boolean).join(" · "))}</div></div><div class="ctl">${r.picked ? `<span class="pill">${th("picks.picked")}</span>` : `<button class="btn" data-act="pick-add" data-n="${n}" aria-label="${esc(t("picks.add_name", { name: r.name }))}">${ic("plus", "s18")}${th("picks.add")}</button>`}</div></div>`;
  };
  const pickResults = (p) => {
    if (p.error) return `<div class="alerts"><div class="alert" style="--a:var(--error)" role="alert">${ic("alert-circle")}<div class="body">${esc(p.error)}</div></div></div>`;
    if (!p.found) return p.busy ? `<p class="tnote">${th("common.loading")}</p>` : "";
    const f = p.found;
    return f.results.map(pickRow).join("")
      + (f.results.length ? "" : `<p class="tnote">${th("picks.none")}</p>`)
      + (f.more ? `<p class="tnote">${th("picks.more", { n: f.more })}</p>` : "")
      + (f.covered ? `<p class="tnote">${th("picks.covered_n", { n: f.covered, sources: esc(listOf(f.covered_by)) })}</p>` : "");
  };
  const pickDraw = () => {
    const p = state.picker, box = $("#pkResults");
    if (!p || !box) return;
    box.innerHTML = pickResults(p);
    box.setAttribute("aria-busy", String(p.busy));
    $("#pkStatus").textContent = p.said || (p.found && !p.busy ? t("picks.found_n", { n: p.found.results.length }) : "");
  };
  const pickSearch = async () => {
    const p = state.picker;
    if (!p) return;
    const query = p.query.trim();
    if (query.replace(/\s/g, "").length < 2) { Object.assign(p, { found: null, error: "", busy: false }); pickDraw(); return; }
    p.busy = true; p.error = ""; pickDraw();
    let found = null, error = "";
    try { found = await api("api/picks/search", { query }); } catch (err) { error = err.message; }
    // Closed, or something else typed meanwhile.
    if (state.picker !== p || p.query.trim() !== query) return;
    Object.assign(p, { found, error, busy: false });
    pickDraw();
  };
  const pickReload = async () => { await load(); if (state.view === "settings") await renderSettings(); };
  const pickOf = (key) => (state.data?.picks?.rows || []).find((p) => p.key === key);
  Object.assign(actions, {
    "pick-open"() {
      const dlg = $("#picksDlg");
      if (dlg.open) return;
      state.picker = { query: "", found: null, error: "", busy: false, said: "" };
      dlg.innerHTML = `
        <div class="more-head"><button class="icon-btn" data-act="pick-close" aria-label="${esc(t("common.close"))}">${ic("close")}</button><div class="titles"><h2 id="pkTitle">${th("picks.dialog_title")}</h2></div></div>
        <div class="more-body"><p class="tnote rp-intro">${th("picks.intro")}</p>
          <label class="pk-find"><span>${th("picks.search")}</span><input class="field" id="pkQuery" type="search" maxlength="100" autocomplete="off" placeholder="${esc(t("picks.placeholder"))}"></label>
          <p class="tnote" id="pkStatus" role="status"></p><div id="pkResults"></div></div>
        <div class="rep-foot"><button class="btn filled" data-act="pick-close">${th("common.done")}</button></div>`;
      dlg.showModal();
      $("#pkQuery").focus();
    },
    "pick-close"() { $("#picksDlg").close(); },
    async "pick-add"(b) {
      const p = state.picker, r = p?.found?.results[Number(b.dataset.n)];
      if (!r) return;
      b.disabled = true; p.error = "";
      try {
        await api("api/picks/add", { kind: r.kind, id: r.id });
        r.picked = true; p.added = true; p.said = t("picks.added", { name: r.name });
        // Its entities come with a picked device.
        if (state.picker === p) { pickDraw(); $("#pkQuery")?.focus(); if (r.kind === "device") await pickSearch(); }
      } catch (err) {
        p.said = ""; p.error = err.message;
        if (state.picker === p) { pickDraw(); $("#pkQuery")?.focus(); }
      }
    },
    async "pick-limit"(b) {
      const pick = pickOf(b.dataset.key), max = state.data?.picks?.max_every || 720;
      if (!pick) return;
      let every = pick.every || "", problem = "";
      // A refused number opens again with the reason above it.
      for (;;) {
        const answer = confirmDialog({ title: t("picks.limit_title"), ok: t("common.save"), filled: true,
          html: `${problem ? `<div class="alert" style="--a:var(--error)" role="alert">${ic("alert-circle")}<div class="body">${esc(problem)}</div></div>` : ""}<p>${th("picks.limit_text", { name: esc(pick.name) })}</p><div class="form"><label class="wide">${th("picks.limit_label")}<input class="field" id="pkEvery" type="number" inputmode="numeric" min="0" max="${esc(max)}" step="1" value="${esc(every)}"></label></div>` });
        const field = $("#pkEvery");
        if (!(await answer)) return;
        every = field.value.trim();
        const n = every === "" && !field.validity?.badInput ? 0 : Number(every || NaN);
        if (!Number.isInteger(n) || n < 0 || n > max) { problem = t("picks.limit_bad", { max }); continue; }
        try { await api("api/picks/limit", { ieee: pick.key, every: n }); snack(t(n ? "picks.limit_saved" : "picks.limit_off", { n })); await pickReload(); return; }
        catch (err) { problem = err.message; }
      }
    },
    async "pick-remove"(b) {
      const pick = pickOf(b.dataset.key);
      if (!pick) return;
      if (!(await confirmDialog({ title: t("picks.remove_title"), ok: t("common.remove"), danger: true, html: `<p>${th("picks.remove_text", { name: esc(pick.name) })}</p>` }))) return;
      try { await api("api/picks/remove", { ieee: pick.key }); snack(t("picks.removed", { name: pick.name })); } catch (err) { snack(err.message, ERR_MS); }
      await pickReload();
    },
  });
  $("#picksDlg").addEventListener("input", (e) => {
    if (e.target.id !== "pkQuery" || !state.picker) return;
    state.picker.query = e.target.value; state.picker.said = "";
    clearTimeout(pickTimer);
    pickTimer = setTimeout(pickSearch, 300);
  });
  $("#picksDlg").addEventListener("close", () => {
    const added = state.picker?.added;
    clearTimeout(pickTimer);
    state.picker = null;
    if (added) pickReload();
  });
