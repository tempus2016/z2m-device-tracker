// Shepherd sidebar script (cells): numbered rechargeable cells, picking them at a battery change, and one cell's page. Loaded on demand (lazy.js).
// Plain scripts with no build step: they share one global scope and index.html loads them in order.
"use strict";
  // ------------------------------------------------------------ which cells went in
  // The list, the card and the words are in upkeep.js; battery_cells.py works out where a cell is and which is worn.
  const CELL_ORDER = { ready: 0, charge: 1, in: 2, retired: 3 };
  const cellNow = (c) => (c.state === "in" ? t("cells.now_in", { device: cellPlace(c) }) : t(`cells.state.${c.state}`));
  // picked: the cells noted on the change already. Without one, nothing is ticked and nothing has to be.
  const cellsField = (d, picked = []) => {
    const type = d?.battery_record?.type, offer = cellList().filter((c) => c.state !== "retired" || picked.includes(c.id))
      .sort((a, b) => CELL_ORDER[a.state] - CELL_ORDER[b.state] || collator.compare(a.name, b.name));
    const row = (c) => `<label class="pick"><input type="checkbox" name="cellPick" value="${esc(c.id)}" data-count="${c.count}" ${picked.includes(c.id) ? "checked" : ""}><div class="text"><div class="t1">${esc(cellName(c))}${c.worn ? ` <span class="pill warn">${th("cells.worn_tag")}</span>` : ""}</div><div class="t2">${esc([cellFacts(c), c.ieee === d?.ieee && c.state === "in" ? t("cells.now_here") : cellNow(c)].filter(Boolean).join(" · "))}</div></div></label>`;
    const near = offer.filter((c) => picked.includes(c.id) || cellFits(c, type) || (c.state === "in" && c.ieee === d?.ieee)), far = offer.filter((c) => !near.includes(c));
    const need = d?.battery_record?.quantity || 1;
    return `<div class="cells-pick" role="group" aria-label="${esc(t("cells.which"))}"><b>${th("cells.which")}</b>
      ${near.length ? `<div class="lo-list">${near.map(row).join("")}</div>` : ""}${far.length ? `<details${near.length ? "" : " open"}><summary>${th("cells.other_sizes")}</summary><div class="lo-list">${far.map(row).join("")}</div></details>` : ""}
      <p class="muted" id="cellCount" data-need="${need}" role="status">${cellCountText(need, offer.filter((c) => picked.includes(c.id)))}</p></div>`;
  };
  const cellCountText = (need, cells) => th("cells.picked", { n: cells.reduce((sum, c) => sum + c.count, 0), need });
  const cellsPicked = () => [...document.querySelectorAll("#cText [name=cellPick]:checked")].map((x) => x.value);
  // The cells that come out were not empty: their time in this device then says nothing about them.
  const cellsEarly = (d, on = false) => (cellList().some((c) => c.state === "in" && c.ieee === d?.ieee)
    ? `<div class="lo-list"><label class="pick"><input type="checkbox" id="cEarly" ${on ? "checked" : ""}><div class="text"><div class="t1">${th("cells.early")}</div><div class="t2">${th("cells.early_text")}</div></div></label></div>` : "");
  // A cell noted in another device is asked about, then moved. One that went in there after this change stays there.
  const cellsMove = async (ids, ieee, day) => {
    const moved = cellList().filter((c) => ids.includes(c.id) && c.state === "in" && c.ieee !== ieee && c.since <= day);
    if (!moved.length) return true;
    return confirmDialog({ title: t("cells.move_title"), ok: t("cells.move"),
      html: `<ul class="rp-skips">${moved.map((c) => `<li>${th("cells.move_row", { cell: esc(cellName(c)), device: esc(cellPlace(c)) })}</li>`).join("")}</ul><p>${th("cells.move_text")}</p>` });
  };
  // Battery day: false when the user backed out, else the cells that went in (none for a charge in place).
  const cellsForDay = async (d, row) => {
    const ok = await confirmDialog({ title: `${t(row.charge ? "batday.charged" : "battery.replaced")}: ${nameOf(d) || d.ieee}`, ok: t("common.save"), filled: true,
      html: `<p>${th(row.charge ? "cells.day_charge" : "cells.day_text")}</p>${cellsField(d)}${cellsEarly(d, row.early || (row.charge && row.days > 30))}` });
    if (!ok) return false;
    const cells = cellsPicked(), early = $("#cEarly")?.checked === true;
    return (await cellsMove(cells, d.ieee, todayIso())) && { cells, early };
  };
  const cellsEdit = async (b) => {
    const ieee = b.dataset.ieee, index = Number(b.dataset.index), d = state.byIeee.get(ieee), r = (d?.battery_record?.replacements || [])[index];
    if (!r) return;
    const ok = await confirmDialog({ title: t("cells.on_change"), ok: t("common.save"), html: `<p>${th("cells.on_change_text", { date: esc(fmtDate(r.date, false)) })}</p>${cellsField(d, r.cells || [])}` });
    if (!ok) return;
    const cells = cellsPicked();
    if (!(await cellsMove(cells.filter((id) => !(r.cells || []).includes(id)), ieee, r.date))) return;
    try { await api("api/battery/cells", { ieee, index, cells, move: true }); snack(t("common.saved")); } catch (err) { snack(err.message, ERR_MS); }
    await load();
  };
  $("#confirmDlg").addEventListener("change", (e) => {
    if (e.target.name !== "cellPick") return;
    const ids = cellsPicked(), at = $("#cellCount"), brand = $("#cBrand");
    at.innerHTML = cellCountText(at.dataset.need, cellList().filter((c) => ids.includes(c.id)));
    // The brand of numbered cells is known.
    if (brand) brand.disabled = ids.length > 0;
  });

  // ------------------------------------------------------------ adding and changing a cell
  const CELL_SIZES = ["AA", "AAA", "C", "D", "9V", "18650", "14500", "16340", "CR123A", "LIR2032", "LIR2450"];
  const cellForm = async (cell) => {
    let f = cell ? { ...cell, charges: cell.base } : { name: "", size: cellList().at(-1)?.size || "", count: 1, brand: cellList().at(-1)?.brand || "", capacity: cellList().at(-1)?.capacity || "", bought: "", charges: 0, amount: 1, ready: true }, problem = "";
    // A refused form opens again with what was typed and the reason above it.
    for (;;) {
      const num = (id, label, value, min, max) => `<label>${th(label)}<input class="field" type="number" inputmode="numeric" id="${id}" min="${min}" max="${max}" step="1" value="${esc(value ?? "")}"></label>`;
      const ok = await confirmDialog({ title: t(cell ? "cells.edit" : "cells.add"), ok: t("common.save"), filled: true,
        html: `${problem ? `<div class="alert" style="--a:var(--error)" role="alert">${ic("alert-circle")}<div class="body">${esc(problem)}</div></div>` : ""}${cell ? "" : `<p>${th("cells.add_text")}</p>`}<div class="form">
          <label>${th("cells.name")}<input class="field" id="clName" maxlength="20" autocomplete="off" value="${esc(f.name)}" placeholder="1"></label>
          <label>${th("cells.size")}<input class="field" id="clSize" maxlength="20" autocomplete="off" list="clSizes" value="${esc(f.size)}" placeholder="AA"></label>
          ${num("clCount", "cells.count", f.count, 1, 20)}${num("clCap", "cells.capacity", f.capacity, 1, 100000)}
          <label>${th("battery.brand")}<input class="field" id="clBrand" maxlength="40" autocomplete="off" list="clBrands" value="${esc(f.brand)}"></label>
          <label>${th("cells.bought")}<input class="field" type="date" id="clBought" max="${todayIso()}" value="${esc(f.bought)}"></label>
          ${num("clCharges", "cells.charges_before", f.charges, 0, 5000)}
          ${cell ? "" : `${num("clAmount", "cells.amount", f.amount, 1, 20)}<label class="wide">${th("cells.state_now")}<select class="field" id="clReady"><option value="1" ${f.ready ? "selected" : ""}>${th("cells.state.ready")}</option><option value="" ${f.ready ? "" : "selected"}>${th("cells.state.charge")}</option></select></label><p class="field-hint">${th("cells.amount_hint")}</p>`}</div>
          <datalist id="clSizes">${CELL_SIZES.map((x) => `<option value="${x}"></option>`).join("")}</datalist><datalist id="clBrands">${brandList().map((x) => `<option value="${esc(x)}"></option>`).join("")}</datalist>` });
      if (!ok) return null;
      const n = (id) => ($(id).value.trim() === "" ? null : Number($(id).value));
      const bad = [...$("#cText").querySelectorAll("input")].some((x) => x.validity.badInput);
      f = { name: $("#clName").value.trim(), size: $("#clSize").value.trim(), count: n("#clCount") ?? 1, capacity: n("#clCap"), brand: $("#clBrand").value.trim(), bought: $("#clBought").value, charges: n("#clCharges") ?? 0, ...(cell ? { id: cell.id } : { amount: n("#clAmount") ?? 1, ready: $("#clReady").value === "1" }) };
      if (bad) { problem = t("cells.bad_number"); continue; }
      const { amount, ...fields } = f;
      try { return await api("api/battery_cells", { cell: fields, amount: amount ?? 1 }); } catch (err) { problem = err.message; }
    }
  };

  // ------------------------------------------------------------ one cell
  const cellRun = (r) => {
    const d = state.byIeee.get(r.ieee), name = (d && nameOf(d)) || r.name || r.ieee;
    const mates = r.with.map(cellNameOf).filter(Boolean);
    return `<div><span>${d ? `<a href="#${esc(r.ieee)}" data-cell-dev="${esc(r.ieee)}">${esc(name)}</a>` : esc(name)} <span class="muted">· ${esc([r.end ? `${fmtDate(r.start, false)} – ${fmtDate(r.end, false)}` : t("cells.since", { date: fmtDate(r.start, false) }), r.how && r.how !== "change" ? t(`cells.how.${r.how}`) : null, mates.length ? t("cells.with", { cells: mates.join(", ") }) : null].filter(Boolean).join(" · "))}</span></span><b class="tnum">${th("unit.days", { n: r.days })}</b></div>`;
  };
  const cellDraw = () => {
    const s = state.cell, c = cellList().find((x) => x.id === s?.id);
    if (!c) { $("#cellDlg").close(); return; }
    const act = (action, label, icon) => `<button class="btn outlined" data-act="cell-state" data-id="${esc(c.id)}" data-action="${action}">${ic(icon, "s18")}${th(label)}</button>`;
    const facts = [["cells.size", c.count > 1 ? `${c.count}× ${c.size}` : c.size], ["cells.brand", c.brand], ["cells.capacity", c.capacity ? String(c.capacity) : ""], ["cells.bought_on", c.bought ? fmtDate(c.bought, false) : ""], ["cells.charged_times", String(c.charges)], ["cells.retired_on", c.retired ? fmtDate(c.retired, false) : ""]].filter(([, v]) => v);
    const h = s.history;
    $("#cellDlg").innerHTML = `
      <div class="more-head"><button class="icon-btn" data-act="cell-close" aria-label="${esc(t("common.close"))}">${ic("close")}</button><div class="titles"><h2 id="clTitle">${esc(cellName(c))}</h2><div class="sub">${esc(cellNow(c))}</div></div></div>
      <div class="more-body">${c.worn ? `<div class="alerts"><div class="alert" style="--a:var(--warning)">${ic("battery-alert-variant-outline")}<div class="body"><b>${th("cells.worn_title")}</b> ${esc(cellWhy(c))}</div></div></div>` : ""}
        <div class="kv">${facts.map(([k, v]) => `<div><span>${th(k)}</span><b>${esc(v)}</b></div>`).join("")}</div>
        <div class="row-actions">${c.state === "charge" ? act("charged", "cells.mark_charged", "battery-sync") : c.state === "ready" ? act("charge", "cells.mark_charge", "battery-sync") : c.state === "in" ? act("out", "cells.take_out", "arrow-up") : ""}${c.retired ? act("unretire", "cells.unretire", "restore") : act("retire", "cells.retire", "archive-outline")}<button class="btn outlined" data-act="cell-edit" data-id="${esc(c.id)}">${ic("pencil", "s18")}${th("cells.edit")}</button><button class="btn" data-act="cell-remove" data-id="${esc(c.id)}">${ic("delete", "s18")}${th("common.remove")}</button></div>
        ${c.state === "in" ? `<p class="tnote">${th("cells.take_out_note")}</p>` : ""}
        <div class="sub-h">${th("cells.history")}</div>
        ${s.error ? `<div class="card-content muted">${esc(s.error)}</div>` : !h ? `<div class="card-content muted">${th("common.loading")}</div>` : h.runs.length ? `<div class="rep-list">${h.runs.map(cellRun).join("")}</div>${h.older ? `<p class="tnote">${th("cells.older", { n: h.older })}</p>` : ""}` : `<div class="card-content muted">${th("cells.no_history")}</div>`}</div>
      <div class="rep-foot"><button class="btn" data-act="cell-close">${th("common.close")}</button></div>`;
  };
  const cellHistory = async (id) => {
    const s = state.cell = { id, history: state.cell?.id === id ? state.cell.history : null, error: null };
    cellDraw();
    try { s.history = await api(`api/battery_cells?id=${encodeURIComponent(id)}`); } catch (err) { s.error = err.message; }
    if (state.cell === s && $("#cellDlg").open) cellDraw();
  };
  const cellAgain = async () => { await load(); if ($("#cellDlg").open) await cellHistory(state.cell.id); };
  Object.assign(actions, {
    "cells-edit"(b) { return cellsEdit(b); },
    async "cell-add"() {
      const first = !cellList().length, res = await cellForm(null);
      if (!res) return;
      snack(first ? t("cells.first_added") : t("cells.added", { n: res.ids.length }), first ? 6000 : 2600);
      await load();
      if (state.view === "settings") renderSettings(false);
    },
    "cell-open"(b) { if (!cellList().some((c) => c.id === b.dataset.id)) return undefined; if (!$("#cellDlg").open) $("#cellDlg").showModal(); return cellHistory(b.dataset.id); },
    "cell-close"() { $("#cellDlg").close(); },
    async "cell-edit"(b) {
      const cell = cellList().find((c) => c.id === b.dataset.id);
      if (cell && await cellForm(cell)) { snack(t("common.saved")); await cellAgain(); }
    },
    async "cell-state"(b) {
      const ids = b.dataset.id ? [b.dataset.id] : cellList().filter((c) => c.state === "charge").map((c) => c.id);
      b.disabled = true;
      try { await api("api/battery_cells/state", { ids, action: b.dataset.action }); snack(t(`cells.did.${b.dataset.action}`)); } catch (err) { b.disabled = false; snack(err.message, ERR_MS); }
      await cellAgain();
    },
    async "cell-remove"(b) {
      const cell = cellList().find((c) => c.id === b.dataset.id);
      if (!cell || !(await confirmDialog({ title: t("cells.remove_title", { cell: cellName(cell) }), ok: t("common.remove"), danger: true, html: `<p>${th("cells.remove_text")}</p>` }))) return;
      try { await api("api/battery_cells/remove", { id: cell.id }); $("#cellDlg").close(); snack(t("cells.removed")); } catch (err) { snack(err.message, ERR_MS); }
      await load();
    },
  });
  $("#cellDlg").addEventListener("click", (e) => {
    const link = e.target.closest("[data-cell-dev]");
    if (!link) return;
    e.preventDefault();
    $("#cellDlg").close();
    openDevice(link.dataset.cellDev);
  });
