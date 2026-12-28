// Shepherd sidebar script (batteryday): one walk round the house to change every battery worth changing. Loaded on demand (lazy.js).
// Plain scripts with no build step: they share one global scope and index.html loads them in order.
"use strict";
  // ------------------------------------------------------------ battery day
  // The plan (api/battery_day, battery_day.py) lives in state.batday for as long as this page is open. The app
  // keeps neither the day nor the plan: each change is recorded as it is ticked, so a new plan is what is left.
  const BD_MONTHS = [1, 3, 6], BD_MAX_DAYS = 366;
  const bdIso = (plus) => { const d = new Date(); d.setDate(d.getDate() + plus); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`; };
  const bdName = (r) => nameOf(state.byIeee.get(r.ieee)) || r.ieee;
  const bdCells = (r) => (r.type ? (r.quantity > 1 ? `${r.quantity}× ${r.type}` : r.type) : t("shop.unknown_type"));
  // Every row of a plan, in the order it is shown.
  const bdRows = (p) => [...p.areas.flatMap((a) => a.rows), ...p.wait, ...p.unknown];
  // The battery types a brand can be picked for: every row that can be ticked as replaced.
  const bdTypes = (p) => [...new Map(bdRows(p).filter((r) => !r.charge && r.type).map((r) => [r.type.toLowerCase(), r.type])).values()].sort((a, b) => collator.compare(a, b));
  // Where a change this list recorded sits in the device's history: undo is the existing "remove entry".
  const bdIndex = (list, entry) => (list || []).findIndex((r) => r.recorded === entry.recorded && r.date === entry.date);
  const bdWhy = (r) => {
    if (r.why) return r.why === "offline" ? t("batday.r.offline") : [t(`holiday.why.${r.why}`, { level: r.level ?? "" }), r.offline ? t("batday.r.offline") : null].filter(Boolean).join(" ");
    const why = r.kind === "battery_out" ? (r.days <= 0 ? t("batday.r.now") : t(r.before ? "batday.r.before" : "batday.r.out", { span: batSpan(r.days) }))
      : r.kind === "battery_low" && r.level === null ? t("holiday.r.battery_low_flag") : t(`holiday.r.${r.kind}`, { level: r.level ?? "" });
    return [why, r.waste > 0 ? t("batday.waste", { span: batSpan(r.waste) }) : null, r.offline ? t("batday.r.offline") : null].filter(Boolean).join(" ");
  };
  const bdRow = (r) => {
    const s = state.batday, done = s.done[r.ieee], busy = s.saving.has(r.ieee), name = bdName(r);
    const icon = done ? "check" : r.charge ? "battery-sync" : r.why ? "help-circle-outline" : "battery-alert-variant-outline";
    const tone = done ? "var(--success)" : r.why || r.waste > 0 || r.charge ? "var(--text-2)" : "var(--warning)";
    const act = done ? "batday-undo" : "batday-done", label = done ? "common.undo" : r.charge ? "batday.charged" : "battery.replaced";
    return `<div class="row hc-row bd-row${done ? " done" : ""}"><span class="state-ic" style="color:${tone}">${ic(icon)}</span><div class="text"><div class="t1"><a href="#${esc(r.ieee)}" data-bd-open="${esc(r.ieee)}">${esc(name)}</a>${r.safety ? ` <span class="pill warn">${th("holiday.safety")}</span>` : ""}</div>
      <div class="t2"><b>${esc(r.charge ? t("batday.charge_it") : bdCells(r))}</b> · ${esc(done ? t(r.charge && !done.recorded ? "batday.done_charge" : "batday.done") : bdWhy(r))}</div>${photoLink(state.byIeee.get(r.ieee))}</div>
      <span class="acts"><button class="btn${done ? "" : " outlined"}" data-act="${act}" data-ieee="${esc(r.ieee)}" aria-label="${esc(`${t(label)}: ${name}`)}" ${busy ? "disabled" : ""}>${th(label)}</button></span></div>`;
  };
  const bdTake = (p) => (p.types.length ? `<div class="sub-h">${th("batday.take")}</div><div class="table-wrap"><table class="dt stock"><thead><tr><th scope="col">${th("shop.col_type")}</th><th scope="col" class="num">${th("shop.col_need")}</th><th scope="col" class="num">${th("shop.col_stock")}</th><th scope="col" class="num"><span class="sr">${th("shop.col_buy")}</span></th></tr></thead><tbody>
      ${p.types.map((x) => `<tr><td class="type">${x.type ? esc(x.type) : th("shop.unknown_type")}</td><td class="num">${x.need}</td><td class="num">${x.type ? x.stock : "–"}</td><td class="num">${!x.type ? `<span class="pill">${th("shop.set_type")}</span>` : x.buy ? `<span class="pill warn">${th("shop.buy", { n: x.buy })}</span>` : `<span class="pill ok">${th("shop.enough")}</span>`}</td></tr>`).join("")}</tbody></table></div>` : "");
  const bdBrands = (p) => {
    const types = brandList().length ? bdTypes(p) : [];
    if (!types.length) return "";
    return `<div class="sub-h">${th("batday.brands")}</div><div class="hc-dates">${types.map((ty) => { const sel = state.batday.brands[ty] ?? ""; return `<label class="hc-date"><span>${esc(ty)}</span><select class="field" data-bd-brand="${esc(ty)}"><option value="">${th("battery.no_brand")}</option>${brandList().map((b) => `<option value="${esc(b)}" ${b.toLowerCase() === sel.toLowerCase() ? "selected" : ""}>${esc(b)}</option>`).join("")}</select></label>`; }).join("")}</div>`;
  };
  const bdGroup = (title, rows, note = "") => (rows.length ? `<div class="sub-h">${title} <span class="badge">${rows.length}</span></div>${note ? `<p class="tnote">${note}</p>` : ""}${rows.map(bdRow).join("")}` : "");
  const bdResult = () => {
    const s = state.batday, p = s.plan;
    if (s.busy) return `<p class="tnote">${th("batday.running")}</p>`;
    if (s.error) return `<div class="alert" style="--a: var(--error)">${ic("alert-circle")}<div class="body">${esc(s.error)}</div></div>`;
    if (!p) return "";
    const c = p.counts, walk = p.areas.flatMap((a) => a.rows), ticked = walk.filter((r) => s.done[r.ieee]).length;
    const head = [c.change ? t("batday.found", { n: c.change }) : null, c.charge ? t("batday.found_charge", { n: c.charge }) : null].filter(Boolean).join(" · ") || t("batday.none");
    const left = [c.fine ? th("batday.fine", { n: c.fine }) : null, c.new ? th("batday.new", { n: c.new }) : null, c.resting ? th("holiday.c.resting", { n: c.resting }) : null].filter(Boolean);
    return `<h3 class="rp-head" id="bdHead" tabindex="-1">${esc(head)}</h3>${walk.length ? `<p class="tnote" id="bdProgress">${th("batday.progress", { n: ticked, total: walk.length })}</p>` : ""}
      ${bdTake(p)}${bdBrands(p)}${p.areas.map((a) => bdGroup(a.area ? esc(a.area) : th("batday.no_area"), a.rows)).join("")}
      ${bdGroup(th("batday.wait"), p.wait, th("batday.wait_note"))}${bdGroup(th("holiday.group.unknown"), p.unknown, th("batday.unknown_note"))}
      ${left.length ? `<div class="sub-h">${th("batday.not_listed")}</div><ul class="rp-skips">${left.map((l) => `<li>${l}</li>`).join("")}</ul>` : ""}`;
  };
  const renderBatday = () => {
    const s = state.batday, dis = s.busy ? "disabled" : "";
    const dlg = $("#batdayDlg"), top = dlg.querySelector(".more-body")?.scrollTop || 0;
    dlg.innerHTML = `
      <div class="more-head"><button class="icon-btn" data-act="batday-close" aria-label="${esc(t("common.close"))}">${ic("close")}</button><div class="titles"><h2 id="bdTitle">${th("batday.title")}</h2></div></div>
      <div class="more-body"><p class="tnote rp-intro">${th("batday.intro")}</p><div class="hc-dates">
        <label class="hc-date"><span>${th("batday.day")}</span><input class="field" type="date" id="bd-date" min="${bdIso(0)}" max="${bdIso(BD_MAX_DAYS)}" value="${esc(s.date)}" ${dis}></label>
        <label class="hc-date"><span>${th("batday.ahead")}</span><select class="field" id="bd-months" ${dis}>${BD_MONTHS.map((n) => `<option value="${n}" ${n === s.months ? "selected" : ""}>${th("batday.months", { n })}</option>`).join("")}</select></label></div>
      <p class="tnote">${th("batday.kept")}</p><div class="rp-result" aria-busy="${s.busy}">${bdResult()}</div></div>
      <div class="rep-foot"><button class="btn" data-act="batday-close">${th("common.close")}</button><button class="btn filled" data-act="batday-run" ${dis}>${th("batday.run")}</button></div>`;
    dlg.querySelector(".more-body").scrollTop = top;
  };
  // Redraw after a tick and leave the focus on the same row's button.
  const bdTicked = (ieee) => {
    if (!$("#batdayDlg").open) return;
    renderBatday();
    [...document.querySelectorAll("#batdayDlg .acts button")].find((b) => b.dataset.ieee === ieee)?.focus({ preventScroll: true });
  };
  const bdRun = async () => {
    const s = state.batday;
    if (!s || s.busy || s.saving.size) return;
    s.busy = true; s.plan = s.error = null; s.done = {}; renderBatday();
    try {
      s.plan = await api("api/battery_day", { date: s.date, months: s.months });
      for (const ty of bdTypes(s.plan)) s.brands[ty] ??= lastBrandFor(ty);
    } catch (err) { s.error = err.message; }
    s.busy = false;
    if (!$("#batdayDlg").open || state.batday !== s) return;
    renderBatday();
    const head = $("#bdHead");
    if (head) { head.scrollIntoView({ block: "start" }); head.focus({ preventScroll: true }); }
  };
  const bdSave = async (ieee, job) => {
    const s = state.batday;
    if (!s?.plan || s.saving.has(ieee)) return;
    const row = bdRows(s.plan).find((r) => r.ieee === ieee);
    if (!row) return;
    s.saving.add(ieee); bdTicked(ieee);
    try { await job(s, row); } catch (err) { snack(err.message, ERR_MS); }
    s.saving.delete(ieee);
    if (state.batday === s) bdTicked(ieee);
  };
  Object.assign(actions, {
    "batday-open"() {
      const dlg = $("#batdayDlg"), old = state.batday;
      if (dlg.open) return;
      // The day and the months stay; the list is made again, as batteries have been changed since.
      state.batday = { date: old?.date >= bdIso(0) ? old.date : bdIso(0), months: old?.months || 3, brands: {}, plan: null, error: null, busy: false, done: {}, saving: new Set() };
      renderBatday();
      dlg.showModal();
    },
    "batday-close"() { $("#batdayDlg").close(); },
    "batday-run"() { return bdRun(); },
    "batday-done"(b) {
      return bdSave(b.dataset.ieee, async (s, r) => {
        const d = state.byIeee.get(r.ieee);
        let early = r.early === true;
        if (cellsAsk(d) && await needPart("cells")) {
          const got = await cellsForDay(d, r);
          if (!got) return;
          if (got.cells.length) {
            s.done[r.ieee] = (await api("api/battery/replaced", { ieee: r.ieee, cells: got.cells, move: true, early: got.early })).entry;
            load();
            return;
          }
          early ||= got.early;
        }
        // A charge is only ticked off here: there is no battery change to record.
        if (r.charge) { s.done[r.ieee] = {}; return; }
        const brand = Object.entries(s.brands).find(([ty]) => ty.toLowerCase() === r.type.toLowerCase())?.[1] || "";
        // No date: the app uses its own today.
        const res = await api("api/battery/replaced", { ieee: r.ieee, brand, early });
        s.done[r.ieee] = res.entry;
        load();
      });
    },
    "batday-undo"(b) {
      return bdSave(b.dataset.ieee, async (s, r) => {
        const entry = s.done[r.ieee];
        if (entry.recorded) {
          await load();
          const index = bdIndex(state.byIeee.get(r.ieee)?.battery_record?.replacements, entry);
          if (index >= 0) await api("api/battery/remove", { ieee: r.ieee, index });
          load();
        }
        delete s.done[r.ieee];
      });
    },
  });
  $("#batdayDlg").addEventListener("change", (e) => {
    const s = state.batday, el = e.target;
    if (!s || s.busy) return;
    if (el.dataset.bdBrand !== undefined) { s.brands[el.dataset.bdBrand] = el.value; return; }
    if (el.id === "bd-date") s.date = el.value;
    else if (el.id === "bd-months") s.months = Number(el.value);
    else return;
    // The list belongs to the day it was made for. What was ticked is recorded already.
    s.plan = s.error = null;
    $("#batdayDlg .rp-result").innerHTML = "";
  });
  $("#batdayDlg").addEventListener("click", (e) => {
    const link = e.target.closest("[data-bd-open]");
    if (!link) return;
    e.preventDefault();
    $("#batdayDlg").close();
    openDevice(link.dataset.bdOpen);
  });
