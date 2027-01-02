// Shepherd sidebar script, part 2 of 12 (devices): the Devices list, issue actions, used-by.
// Plain scripts with no build step: they share one global scope and index.html loads them in order.
"use strict";
  // ------------------------------------------------------------ views
  // title and text are HTML: pass th(...) or escaped text.
  const emptyState = (icon, title, text) => `<div class="empty">${ic(icon)}<b>${title}</b>${text}</div>`;

  const DEV_LIMIT = 200;
  // listOnly: the search text changed. Only the chips and the list are replaced, so the search box
  // (and a keyboard's composition in it) and the device panel beside the list stay as they are.
  // Hide the Devices table's Model column when the whole table doesn't fit its box; measured, so it works for every language.
  const fitDevTable = () => {
    const table = document.querySelector("#view .split-list .table-wrap > table.dt");
    if (!table) return;
    const wrap = table.parentElement;
    const overflows = () => wrap.scrollWidth > wrap.clientWidth + 1;
    // One step at a time, measuring again after each: hide Model, let the status wrap, fold Last seen under the status,
    // then drop the table's minimum width with narrower cells and names.
    table.classList.remove("fit-model", "fit-wrap", "fit-seen", "fit-tight");
    if (overflows()) table.classList.add("fit-model");
    if (overflows()) table.classList.add("fit-wrap");
    if (overflows()) table.classList.add("fit-seen");
    if (overflows()) table.classList.add("fit-tight");
  };

  // ------------------------------------------------------------ saved views
  // A view is a named search, filter chip, protocol, sort order and List or Rooms: { name, query?, filter?, protocol?, sort?, dir?, mode? }.
  // The list is the saved_views setting (saved_views.py checks it), so it follows the user to every browser.
  // A filter, protocol or sort this page doesn't know is ignored: the rest of the view still applies.
  const VIEW_MAX = 20, VIEW_NAME_MAX = 40, VIEW_QUERY_MAX = 100;
  const VIEW_SORTS = ["name", "area", "model", "status", "battery", "signal", "last_seen"];
  const VIEW_MODES = ["list", "rooms"];
  const savedViews = () => state.settings?.settings?.saved_views || [];
  const viewNamed = (name) => savedViews().find((v) => v.name === name);
  const viewWords = (q) => String(q || "").trim().toLowerCase().split(/\s+/).filter(Boolean);
  const viewChip = (v) => (CHIPS.some((c) => c[0] === v.filter) ? v.filter : "all");
  const viewProto = (v) => (multiProto() && (state.data.protocols || []).includes(v.protocol) ? v.protocol : "all");
  const viewSort = (v) => (VIEW_SORTS.includes(v.sort) ? v.sort : null);
  const viewDir = (v) => (v.dir === "asc" ? 1 : v.dir === "desc" ? -1 : DEFAULT_DIR[v.sort] || 1);
  // How many devices the view lists now.
  const viewCount = (v, all) => {
    const pred = CHIPS.find((c) => c[0] === viewChip(v))[2], proto = viewProto(v);
    return all.filter(pred).filter((d) => proto === "all" || d.protocol === proto).filter(matchesQuery(viewWords(v.query))).length;
  };
  // The view is on while the list shows exactly what it saved. Changing a filter by hand turns it off.
  const viewOn = (v) => viewWords(v.query).join(" ") === queryTerms().join(" ") && viewChip(v) === state.chip && viewProto(v) === protoNow()
    && (!viewSort(v) || (viewSort(v) === state.sort && viewDir(v) === sortDir()))
    && (!VIEW_MODES.includes(v.mode) || !hasAreas() || v.mode === devMode());
  const viewNow = () => {
    const view = { query: state.query.trim().replace(/\s+/g, " ").slice(0, VIEW_QUERY_MAX), sort: VIEW_SORTS.includes(state.sort) ? state.sort : "status", dir: sortDir() > 0 ? "asc" : "desc" };
    if (state.chip !== "all") view.filter = state.chip;
    if (protoNow() !== "all") view.protocol = protoNow();
    if (hasAreas()) view.mode = devMode();
    return view;
  };
  const viewsHtml = (all) => {
    const views = savedViews();
    const chip = (v) => `<span class="view"><button class="chip" data-act="view-apply" data-name="${esc(v.name)}" aria-pressed="${viewOn(v)}">${ic("check", "s18")}<span class="view-name">${esc(v.name)}</span> <span class="n">${viewCount(v, all)}</span></button><button class="chip view-edit" data-act="view-edit" data-name="${esc(v.name)}" aria-label="${esc(t("views.edit", { name: v.name }))}" title="${esc(t("views.edit", { name: v.name }))}">${ic("dots-vertical", "s18")}</button></span>`;
    return `<div class="views${views.length ? "" : " none"}">${views.length ? `<span class="views-h">${th("views.title")}</span>` : ""}<div class="chips" role="group" aria-label="${esc(t("views.title"))}">${views.map(chip).join("")}<button class="chip view-save" data-act="view-save">${ic("plus", "s18")}${th("views.save")}</button></div></div>`;
  };
  // The views arrive with the settings, which the Settings tab also reads. Asked for once; a failure leaves the row empty.
  const loadViews = async () => {
    if (state.settings || state.viewsAsked) return;
    state.viewsAsked = true;
    try { state.settings = await api("api/settings"); } catch (err) { return; }
    if (state.view === "devices" && !state.open && $("#view .views")) renderDevices(true);
  };
  // Every change starts from the server's list, so a view saved in another browser is not lost.
  const changeViews = async (change) => {
    try {
      const fresh = await api("api/settings");
      const list = change([...(fresh.settings.saved_views || [])]);
      if (!list) { state.settings = fresh; return false; }
      const res = await api("api/settings", { changes: { saved_views: list } });
      state.settings = res;
      if (!res.persisted) snack(t("settings.not_persisted"), 5000);
      return true;
    } catch (err) { snack(t("settings.save_failed", { error: err.message }), 4000); return false; }
    finally { if (state.view === "devices" && $("#view .views")) renderDevices(true); }
  };
  const applyView = (name) => {
    const v = viewNamed(name);
    if (!v) return;
    if (viewOn(v)) { state.query = ""; setChip("all"); setProto("all"); }
    else {
      state.query = v.query || ""; setChip(viewChip(v)); setProto(viewProto(v));
      if (viewSort(v)) { state.sort = v.sort; state.dir = v.dir ? viewDir(v) : 0; store.set("z2mt.sort", state.sort); store.set("z2mt.dir", String(state.dir)); }
      if (VIEW_MODES.includes(v.mode)) setDevMode(v.mode);
    }
    state.devAll = false;
    syncHash(true);
    renderDevices();
    document.querySelector(`.views [data-act="view-apply"][data-name="${CSS.escape(name)}"]`)?.focus({ preventScroll: true });
  };
  // The name field of the save and edit dialogs. Enter saves: the form's first button is Cancel.
  const viewNameDialog = (title, html, value, after = "") => {
    const asked = confirmDialog({ title, ok: t("common.save"), filled: true,
      html: `${html}<label>${th("views.name")}<input class="field" id="cView" value="${esc(value)}" maxlength="${VIEW_NAME_MAX}" autocomplete="off"></label>${after}` });
    const input = $("#cView");
    if (input) { input.focus(); input.select(); input.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); $("#cOk").click(); } }); }
    return asked.then((ok) => (ok ? ($("#cView")?.value || "").trim().replace(/\s+/g, " ") : null));
  };
  const saveView = async () => {
    if (savedViews().length >= VIEW_MAX) { snack(t("views.full", { max: VIEW_MAX }), 4000); return; }
    const view = viewNow();
    const name = await viewNameDialog(t("views.save"), `<p>${th("views.save_text")}</p>`, "");
    if (name === null) return;
    if (!name) { snack(t("views.need_name"), 4000); return; }
    const same = (v) => v.name.toLowerCase() === name.toLowerCase();
    const ok = await changeViews((list) => {
      const at = list.findIndex(same);
      if (at < 0 && list.length >= VIEW_MAX) { snack(t("views.full", { max: VIEW_MAX }), 4000); return null; }
      if (at < 0) list.push({ ...view, name }); else list[at] = { ...view, name };
      return list;
    });
    if (ok) snack(t("common.saved"));
  };
  const editView = async (old) => {
    if (!viewNamed(old)) return;
    const name = await viewNameDialog(t("views.edit_title"), "", old, `<p class="view-del"><button type="button" class="btn danger" data-act="view-delete" data-name="${esc(old)}">${ic("delete", "s18")}${th("views.delete")}</button></p>`);
    // The dialog's Delete button closes it as cancelled and deletes the view itself.
    if (name === null || name === old) return;
    if (!name) { snack(t("views.need_name"), 4000); return; }
    const ok = await changeViews((list) => {
      const at = list.findIndex((v) => v.name === old);
      if (at < 0) return null;
      if (list.some((v, i) => i !== at && v.name.toLowerCase() === name.toLowerCase())) { snack(t("views.name_taken"), 4000); return null; }
      list[at] = { ...list[at], name };
      return list;
    });
    if (ok) snack(t("common.saved"));
  };
  const deleteView = async (name) => {
    $("#confirmDlg").close("cancel");
    const ok = await changeViews((list) => (list.some((v) => v.name === name) ? list.filter((v) => v.name !== name) : null));
    if (ok) snack(t("views.deleted"));
  };

  // ------------------------------------------------------------ rooms
  // List or Rooms, remembered in this browser. Rooms needs at least one device with a Home Assistant area:
  // without one (no Home Assistant, or no areas given) the switch is hidden and the list shows.
  state.devMode = store.get("z2mt.devMode") === "rooms" ? "rooms" : "list";
  state.openRooms = new Set();
  const hasAreas = () => visible().some((d) => d.area);
  const devMode = () => (state.devMode === "rooms" && hasAreas() ? "rooms" : "list");
  const setDevMode = (mode) => { state.devMode = mode === "rooms" ? "rooms" : "list"; store.set("z2mt.devMode", state.devMode); };
  const ROOM_ICON = { bad: "alert-circle", warn: "alert", ok: "check", none: "minus" };
  // What roomsOf needs to know about a device. A device that is offline or never identified always gets a red line,
  // also before the check behind it has raised its problem.
  const roomItem = (d) => {
    const st = statusOf(d), gone = st === "removed" || st === "frozen";
    const lines = gone ? [] : warnings(d).map((i) => ({ kind: i.kind, level: severe(i, d) ? "bad" : "warn", label: issueLabel(i) + (i.kind === "battery_low" && typeof d.battery === "number" ? ` ${Math.round(d.battery)} %` : "") }));
    if (!gone && !d.stored && st !== "active" && st !== "offduty" && !lines.some((l) => l.level === "bad")) lines.unshift({ kind: st === "offline" ? "offline" : "unidentified", level: "bad", label: STATUS[st].label });
    return { ieee: d.ieee, name: nameOf(d) || t("devices.unnamed"), area: d.area, lines, gone, update: !gone && (d.issues || []).some((i) => i.kind === "update" && i.severity !== "warning") };
  };
  const roomsHtml = (list) => {
    const line = (l) => `<li><button type="button" class="open-btn room-l ${l.level}" data-open="${esc(l.ieee)}">${ic(KIND_ICON[l.kind] || "alert", "s18")}<span><b>${esc(l.name)}</b> ${esc(l.label)}</span></button></li>`;
    const dev = (ieee) => {
      const d = state.byIeee.get(ieee), st = statusOf(d), w = topWarning(d);
      const text = st !== "active" ? STATUS[st].label : w ? issueLabel(w) : STATUS.active.label;
      const c = st !== "active" ? STATUS[st].c : w ? (severe(w, d) ? "var(--error)" : "var(--warning)") : STATUS.active.c;
      return `<li><button type="button" class="open-btn room-dev" data-open="${esc(ieee)}"><span class="st" style="--c:${c}"><span class="name">${esc(nameOf(d) || t("devices.unnamed"))}</span></span><span class="muted">${esc(text)}</span></button></li>`;
    };
    const card = (r, n) => {
      const open = state.openRooms.has(r.area), top = roomTop(r);
      const rest = [
        top.more ? `<li class="room-l muted">${ic("plus", "s18")}<span>${th("rooms.more", { n: top.more })}</span></li>` : "",
        r.fine ? `<li class="room-l">${ic("check", "s18")}<span>${r.lines.length || r.gone ? th("rooms.fine", { n: r.fine }) : th("rooms.all_fine")}</span></li>` : "",
        r.updates ? `<li class="room-l muted">${ic("update", "s18")}<span>${th("rooms.updates", { n: r.updates })}</span></li>` : "",
        r.gone ? `<li class="room-l muted">${ic("archive-outline", "s18")}<span>${th("rooms.gone", { n: r.gone })}</span></li>` : "",
        r.area ? "" : `<li class="room-l muted">${ic("information-outline", "s18")}<span>${th("rooms.no_area_hint")}</span></li>`,
      ].join("");
      return `<section class="card room">
        <h2><button type="button" class="room-h" data-act="room-toggle" data-room="${esc(r.area)}" aria-expanded="${open}" aria-controls="room-${n}"><span class="room-dot ${r.level}">${ic(ROOM_ICON[r.level], "s18")}</span><span class="room-name"><span class="sr">${th(`rooms.level.${r.level}`)}: </span>${esc(r.area || t("devices.no_area"))}</span><span class="muted room-n">${th("rooms.devices", { n: r.count })}</span>${ic("chevron-down", "s18 chev")}</button></h2>
        <ul class="room-lines">${top.shown.map(line).join("")}${rest}</ul>
        <ul class="room-devs" id="room-${n}"${open ? "" : " hidden"}>${open ? r.ieees.map(dev).join("") : ""}</ul>
      </section>`;
    };
    return roomsOf(list.map(roomItem), collator.compare).map((r, n) => ({ id: `room ${r.area}`, html: card(r, n), sig: `${r.level} ${r.count} ${r.lines.length}` }));
  };

  // ------------------------------------------------------------ rows in place
  // rows-patch:start
  // What a background refresh must redraw in a list that is already on screen. was: the list as it was
  // drawn; now: as it would be drawn. Both { key, parts: { name: html }, rows: [{ id, html, sig }] }: key
  // is everything around the rows (filters, sort order, columns), parts are the small pieces that hold
  // counts, rows are the device rows (or room cards) in order. Returns null when the page must be drawn
  // again in full: something around the rows changed, or a row was added, removed or moved. Otherwise
  // { parts: [name], rows: [index], flash: [index] }: the pieces and rows whose markup changed, and
  // the rows whose sig (what a person would call a change, not a later "5 minutes ago") changed.
  const rowsPatch = (was, now) => {
    const ok = (x) => !!x && typeof x.key === "string" && Array.isArray(x.rows) && !!x.parts && typeof x.parts === "object";
    if (!ok(was) || !ok(now) || was.key !== now.key || was.rows.length !== now.rows.length) return null;
    const names = Object.keys(now.parts);
    if (names.length !== Object.keys(was.parts).length || names.some((n) => typeof was.parts[n] !== "string")) return null;
    const rows = [], flash = [];
    for (let i = 0; i < now.rows.length; i++) {
      const a = was.rows[i], b = now.rows[i];
      if (!a || !b || a.id !== b.id) return null;
      if (a.html === b.html) continue;
      rows.push(i);
      if (a.sig !== b.sig) flash.push(i);
    }
    return { parts: names.filter((n) => was.parts[n] !== now.parts[n]), rows, flash };
  };
  // rows-patch:end
  // The Devices list as last drawn, for rowsPatch. null: nothing to patch, draw in full.
  let devDrawn = null;
  const DEV_PARTS = { views: ".views", chips: ".tools > .chips", right: ".tools-right", count: ".count-line" };
  const devRowsBox = () => document.querySelector("#view .split-list .table-wrap > table.dt > tbody, #view .split-list > .rooms");
  const htmlToNodes = (html) => { const tpl = document.createElement("template"); tpl.innerHTML = html; return [...tpl.content.children]; };
  // Put fresh in old's place. Keyboard focus inside old moves to the same place in fresh, an open menu stays open.
  const swapKeep = (old, fresh) => {
    const a = document.activeElement, at = a && old.contains(a) ? [old, ...old.querySelectorAll("*")].indexOf(a) : -1;
    const open = old.querySelector("details.ib-more[open]") ? fresh.querySelector("details.ib-more") : null;
    if (open) open.open = true;
    old.replaceWith(fresh);
    const to = at < 0 ? null : [fresh, ...fresh.querySelectorAll("*")][at];
    if (to && to.tagName === a.tagName) to.focus({ preventScroll: true });
  };
  // Replace in place what rowsPatch says changed in a list that is on screen (Devices here, Health in
  // health.js). box: the element whose children are the rows; partEl(name): the element a part was drawn
  // as; rowKey(el): what a row element stands for, which must match its replacement; skip(el): leave this
  // one alone for now (an open menu), a later refresh replaces it. Returns null when it can't be done
  // safely and nothing was touched, else { todo, drawn }: what rowsPatch found, and the list as it is
  // on screen now (now, with what was skipped left as it was).
  const patchList = (was, now, { box, partEl, rowKey, skip = () => false }) => {
    const todo = rowsPatch(was, now);
    if (!todo || !box || box.children.length !== now.rows.length) return null;
    const parts = todo.parts.map((n) => [partEl(n), htmlToNodes(now.parts[n]), n]);
    const rows = htmlToNodes(todo.rows.map((i) => now.rows[i].html).join(""));
    if (parts.some(([old, fresh]) => !old || fresh.length !== 1) || rows.length !== todo.rows.length) return null;
    if (todo.rows.some((i, n) => rowKey(box.children[i]) !== rowKey(rows[n]))) return null;
    const drawn = { ...now, parts: { ...now.parts }, rows: now.rows.slice() };
    parts.forEach(([old, fresh, n]) => { if (skip(old)) drawn.parts[n] = was.parts[n]; else swapKeep(old, fresh[0]); });
    todo.rows.forEach((i, n) => {
      if (skip(box.children[i])) { drawn.rows[i] = was.rows[i]; return; }
      if (todo.flash.includes(i)) rows[n].classList.add("row-new");
      swapKeep(box.children[i], rows[n]);
    });
    return { todo, drawn };
  };
  // Redraw only what changed since the last draw. false: it can't be done safely, the caller draws in full.
  const patchDevices = (now) => {
    const view = $("#view"), box = devRowsBox();
    if (!view.querySelector("#q")) return false;
    const done = patchList(devDrawn, now, { box, partEl: (n) => view.querySelector(DEV_PARTS[n]), rowKey: (el) => el.dataset.open || el.querySelector("[data-room]")?.dataset.room || "" });
    if (!done) return false;
    const { todo } = done;
    // The selection bar is only touched when it changed, so its More menu stays open.
    if (devDrawn.sel !== now.sel) syncPicks();
    devDrawn = done.drawn;
    // A longer name can push the table past its box: only then is it measured again.
    const wrap = box.closest(".table-wrap");
    if (todo.rows.length && wrap && wrap.scrollWidth > wrap.clientWidth + 1) fitDevTable();
    return true;
  };

  // patch: a background refresh. Only the rows and counts that changed are replaced when the list is
  // otherwise the one on screen (rowsPatch), so scrolling, focus, a selection and an open menu stay.
  const renderDevices = (listOnly = false, patch = false) => {
    const all = visible();
    const list = filtered();
    const rooms = devMode() === "rooms";
    const gone = list.filter((d) => d.status === "removed");
    const warnCount = all.filter(CHIPS[1][2]).length;
    // Chip counts follow the search, so a search that finds nothing under one chip shows where its matches are.
    const matched = all.filter(matchesQuery(queryTerms()));
    const col = (k, key, cls = "") => {
      const label = th(key);
      const on = state.sort === k, up = on ? sortDir() > 0 : (DEFAULT_DIR[k] || 1) > 0;
      return `<th scope="col" class="sortable ${on ? "on" : ""} ${cls}" data-sort="${k}" aria-sort="${on ? (sortDir() > 0 ? "ascending" : "descending") : "none"}"><button type="button" class="sort-btn"><span class="h">${label}${ic(up ? "arrow-up" : "arrow-down")}</span></button>${k === "signal" ? termIcon("signal") : ""}</th>`;
    };
    const pane = usePane();
    if (state.group) list.sort((a, b) => (a.area ? 0 : 1) - (b.area ? 0 : 1) || collator.compare(a.area || "", b.area || ""));
    let lastArea;
    const shown = state.devAll || list.length <= DEV_LIMIT ? list : list.slice(0, DEV_LIMIT);
    // One entry per table row, area headings included: { id, html, sig } (see rowsPatch).
    const rowList = [];
    if (!rooms) for (const d of shown) {
      const noArea = t("devices.no_area");
      if (state.group && (d.area || noArea) !== lastArea) rowList.push({ id: `area ${d.area || noArea}`, html: `<tr class="grp"><td colspan="9">${esc(d.area || noArea)} <span>${list.filter((x) => (x.area || noArea) === (d.area || noArea)).length}</span></td></tr>`, sig: "" });
      lastArea = d.area || noArea;
      rowList.push(rowHtml(d));
    }
    function rowHtml(d) {
      const st = statusOf(d);
      const w = topWarning(d);
      const statusTxt = st !== "active" ? STATUS[st].label : w ? issueLabel(w) : STATUS.active.label;
      const statusC = st !== "active" ? STATUS[st].c : w ? (severe(w, d) || w.kind === "battery_low" ? "var(--error)" : "var(--warning)") : STATUS.active.c;
      const former = formerOf(d);
      const lqi = lqiOf(d);
      const power = powerOf(d);
      const bat = d.status !== "removed" && typeof d.battery === "number"
        ? `<span class="bat" style="--c:${batColor(d.battery, batLow(d))}">${Math.round(d.battery)} %</span>`
        : d.status !== "removed" && power ? `<span class="muted">${esc(power)}</span>` : `<span class="muted">—</span>`;
      const prev = former.length ? t("devices.previously", { names: former.join(", ") }) : null;
      const second = pane ? [d.area, prev || deviceLine(d)].filter(Boolean).join(" · ") : prev || d.ieee;
      const seen = esc(seenAgo(d)), seenTitle = `${isHub(d) ? `${th("hub.last_changed")}: ` : ""}${esc(fmtDate(d.last_seen) || seenAgo(d))}`;
      // Phones hide the battery, signal and last seen columns, so they move into the second line instead of the IEEE address.
      // A Wi-Fi device's name is whatever its integration gave it, so the model leads its line.
      const phoneLine = d.status === "removed" ? esc(second) : [(isWifi(d) || isHub(d)) && deviceLine(d) ? esc(deviceLine(d)) : null, typeof d.battery === "number" ? bat : power ? esc(power) : null, sigCell(d), `<span title="${seenTitle}">${seen}</span>`].filter(Boolean).join('<span class="sep"></span>');
      const html = `<tr class="${st === "removed" || st === "frozen" ? "removed" : ""}" data-open="${esc(d.ieee)}" tabindex="0" aria-selected="${state.open === d.ieee}">
        <td class="pick-cell"><label class="tick"><input type="checkbox" data-pick="${esc(d.ieee)}" ${state.picked.has(d.ieee) ? "checked" : ""} aria-label="${esc(t("select.one", { name: nameOf(d) || d.ieee }))}"></label></td>
        <td class="ic-cell">${stateIc(d)}</td>
        <td><div class="name">${esc(nameOf(d) || t("devices.unnamed"))}${protoChip(d)}${d.critical && d.status !== "removed" ? ` ${critTag()}` : ""}${d.stored && d.status !== "removed" ? ` ${storeTag()}` : ""}</div><div class="name-2 lg-only">${esc(second)}</div>${st === "active" && !w ? "" : `<div class="sm-only phone-st"><span class="st" style="--c:${statusC}">${esc(statusTxt)}</span></div>`}${phoneLine ? `<div class="name-2 sm-only phone-line">${phoneLine}</div>` : ""}</td>
        <td class="cell-sub hide-sm col-area">${esc(d.area || "—")}</td>
        <td class="cell-sub hide-md col-model">${esc(deviceLine(d) || (d.oui_vendor ? t("devices.radio_of", { vendor: d.oui_vendor }) : t("common.unknown")))}</td>
        <td class="hide-sm col-status"><span class="st" style="--c:${statusC}">${esc(statusTxt)}</span><span class="st-seen muted" title="${seenTitle}">${seen}</span></td>
        <td class="num hide-sm">${bat}</td>
        <td class="num hide-md">${sigCell(d) ?? '<span class="muted">—</span>'}</td>
        <td class="cell-sub hide-md col-seen" title="${seenTitle}">${seen}</td>
      </tr>`;
      // Signal and last seen change all day, so they are no reason to mark the row as changed.
      return { id: d.ieee, html, sig: [nameOf(d), d.area, statusTxt, statusC, bat, d.critical, d.stored].join("\n") };
    }
    const proto = protoNow();
    const chipBtn = ([k, l, p]) => `<button class="chip" data-chip="${k}" aria-pressed="${state.chip === k}">${ic("check", "s18")}${th(l)} <span class="n">${matched.filter(p).length}</span></button>`;
    // Critical and Stored only appear once a device is marked that way.
    const moreFilters = CHIPS.filter(([k, , p]) => !MAIN_CHIPS.includes(k) && (!["critical", "stored"].includes(k) || state.chip === k || all.some(p)));
    if (!state.settings) loadViews();
    if (rooms && list.length) rowList.push(...roomsHtml(list));
    function rightHtml() {
      return `<div class="tools-right">${moreFilters.length || multiProto() ? `<details class="ib-more flt"><summary class="chip${proto === "all" ? "" : " on"}" aria-label="${esc(proto === "all" ? t("devices.more_filters") : `${t("devices.more_filters")}: ${protoLabel(proto)}`)}">${ic("filter-variant", "s18")}<span>${proto === "all" ? th("devices.more_filters") : esc(protoLabel(proto))}</span>${ic("chevron-down", "s18")}</summary>
          <div class="ib-menu" role="menu">${moreFilters.length ? `<div class="flt-h">${th("devices.filter_show")}</div>${moreFilters.map(([k, l, p]) => `<button class="btn" role="menuitemradio" aria-checked="${state.chip === k}" data-chip="${state.chip === k ? "all" : k}">${ic("check", "s18")}<span>${th(l)}</span><span class="n">${matched.filter(p).length}</span></button>`).join("")}` : ""}
            ${multiProto() ? `<div class="flt-h">${th("devices.protocol.filter")}</div>${["all", ...state.data.protocols].map((p) => `<button class="btn" role="menuitemradio" aria-checked="${proto === p}" data-proto="${esc(p)}">${ic("check", "s18")}<span>${esc(p === "all" ? t("devices.protocol.all") : protoLabel(p))}</span>${p === "all" ? "" : `<span class="n">${all.filter((x) => x.protocol === p).length}</span>`}</button>`).join("")}` : ""}</div></details>` : ""}
          <button class="chip toggle sel-toggle" data-act="select-mode" aria-pressed="${selOn()}" aria-label="${esc(t("select.mode"))}" title="${esc(t("select.mode"))}">${ic("checkbox-marked-outline", "s18")}<span class="tg-text">${th("select.mode")}</span></button>${rooms ? "" : `<button class="chip toggle" data-act="group" aria-pressed="${state.group}" aria-label="${esc(t("devices.group_by_area"))}" title="${esc(t("devices.group_by_area"))}">${ic("map-marker-outline", "s18")}<span class="tg-text">${th("devices.group_by_area")}</span></button>`}${pairNets().length ? `<button class="btn outlined" data-act="pair">${ic("plus", "s18")}${th("devices.pair")}</button>` : ""}</div>`;
    }
    // The pieces that hold counts are built apart from the page around them, so a refresh can replace just those.
    const now = { key: "", sel: selBarHtml(), rows: rowList, parts: {
      views: viewsHtml(all),
      chips: `<div class="chips" role="group" aria-label="${esc(t("a11y.filters"))}">${[...CHIPS.filter(([k]) => state.chip === k && !MAIN_CHIPS.includes(k)), ...CHIPS.filter(([k]) => MAIN_CHIPS.includes(k))].map(chipBtn).join("")}</div>`,
      right: rightHtml(),
      count: `<div class="count-line" style="margin:8px 4px 0;text-align:right">${th("devices.count", { shown: list.length, n: all.length })}</div>`,
    } };
    const page = (p, rows, sel, selClass = selOn()) => `
      <div class="tools">
        ${p.views}
        <label class="search">${ic("magnify")}<input id="q" type="search" placeholder="${esc(t("devices.search"))}" value="${esc(state.query)}" autocomplete="off" spellcheck="false" aria-label="${esc(t("devices.search"))}"></label>
        ${p.chips}
        ${hasAreas() ? `<div class="chips dev-mode" role="group" aria-label="${esc(t("rooms.switch"))}">${[["list", "sort-alphabetical-ascending"], ["rooms", "door"]].map(([m, icon]) => `<button class="chip toggle" data-act="dev-mode" data-mode="${m}" aria-pressed="${devMode() === m}">${ic(icon, "s18")}${th(`rooms.mode.${m}`)}</button>`).join("")}</div>` : ""}
        ${p.right}
      </div>
      <div class="${pane ? "split" : ""}"><div class="split-list">
      ${state.chip === "removed" && gone.length ? `<div class="card forget-bar"><span class="muted">${th("forget.all_hint")}</span><button class="btn danger" data-act="forget-removed">${ic("delete-sweep", "s18")}${th("forget.all", { n: gone.length })}</button></div>` : ""}
      ${rooms && list.length ? `<div class="rooms">${rows}</div>` : `<div class="card">
        <div class="table-wrap">${list.length ? `<table class="dt ${pane ? "compact" : ""}${selClass ? " sel-on" : ""}"><thead><tr><th scope="col" class="pick-cell"><label class="tick"><input type="checkbox" id="pickAll" aria-label="${esc(t("select.all"))}"></label></th><th scope="col" class="ic-cell"><span class="sr">${th("devices.col.type")}</span></th>${col("name", "devices.col.name")}${col("area", "devices.col.area", "hide-sm col-area")}${col("model", "devices.col.model", "hide-md col-model")}${col("status", "devices.col.status", "col-status")}${col("battery", "devices.col.battery", "num hide-sm")}${col("signal", "devices.col.signal", "num hide-md")}${col("last_seen", "devices.col.last_seen", "hide-md col-seen")}</tr></thead><tbody>${rows}</tbody></table>`
          : emptyState("magnify", th("devices.none_found"), (state.query ? th("devices.no_match", { query: esc(state.query) }) : th("devices.empty_filter")) + (state.query && state.chip !== "all" && matched.filter(CHIPS[0][2]).length ? `<button class="btn outlined" data-chip="all" style="margin-top:12px">${th("devices.match_elsewhere", { n: matched.filter(CHIPS[0][2]).length })}</button>` : ""))}</div>
      </div>`}
      ${!rooms && shown.length < list.length ? `<div class="row-actions" style="justify-content:center;padding-top:12px"><button class="btn outlined" data-act="dev-all">${th("devices.show_all", { n: list.length })}</button></div>` : ""}
      ${p.count}
      <div class="sel-dock" id="selBar">${sel}</div>
      </div>${pane ? `<aside class="card pane" id="pane" aria-label="${esc(t("more.details"))}"></aside>` : ""}</div>`;
    // The key is the page with its counts, rows and selection bar left out (syncPicks keeps the table's
    // tick-box class right). An empty list has no rows to patch.
    now.key = page({ views: "", chips: "", right: "", count: "" }, "", "", false);
    if (patch && !listOnly && list.length && patchDevices(now)) { if (pane) renderMore(true, true); return; }
    const html = page(now.parts, rowList.map((r) => r.html).join(""), now.sel);
    devDrawn = list.length ? now : null;
    const view = $("#view");
    if (listOnly && view.querySelector("#q") && view.querySelector(".split-list")) {
      const fresh = document.createElement("template");
      fresh.innerHTML = html;
      for (const part of [".views", ".tools > .chips", ".split-list"]) view.querySelector(part).replaceWith(fresh.content.querySelector(part));
      syncPicks(); markSelected(); fitDevTable();
      return;
    }
    view.innerHTML = html;
    $("#page").classList.toggle("wide", pane);
    syncPicks();
    fitDevTable();
    if (pane) renderMore(true, true);
    const q = $("#q");
    q.addEventListener("input", () => { state.query = q.value; clearTimeout(q._t); q._t = setTimeout(() => { renderDevices(true); if (!state.open) syncHash(); }, 120); });
  };

  const restoreBindingsBtn = (ieee, lost) => `<button class="btn" data-act="restore-bindings" data-ieee="${esc(ieee)}">${ic("refresh", "s18")}${th(lost.length > 1 ? "bindings.restore_all" : "common.restore")}</button>`;

  // "Help me fix this" (guided.js): for a device that is offline, silent or has a weak signal. The app has the same
  // rule (tracker_guided_fix.py): nothing for one that is gone or off on purpose.
  const GUIDE_KINDS = new Set(["offline", "silent", "late", "weak_signal", "signal_drop"]);
  const canGuide = (d) => Boolean(d) && d.type !== "Coordinator" && d.status === "active" && !d.frozen && !d.stored && !d.off_duty;
  const guideBtn = (d) => `<button class="btn" data-act="guide-open" data-ieee="${esc(d.ieee)}">${th("guide.button")}</button>`;
  const issueActions = (i) => issueActionList(i).join("");
  const issueActionList = (i) => {
    const d = state.byIeee.get(i.ieee);
    const out = [];
    // Offline or silent: the steps lead. For a weak signal the map stays first and they follow it.
    const silent = ["offline", "silent", "late"].includes(i.kind);
    if (silent && canGuide(d)) out.push(guideBtn(d));
    // Never identified: asking it again is quickest, pairing it again the sure way; Snooze stays in the menu.
    if (i.kind === "unidentified" && d && otaDirect(d)) out.push(`<button class="btn" data-act="za-interview" data-ieee="${esc(i.ieee)}">${th("zadmin.interview")}</button>`);
    if (i.kind === "unidentified") out.push(`<button class="btn" data-act="pair">${th("health.pair_again")}</button>`);
    if (i.kind === "battery_low" && d && isBattery(d)) out.push(`<button class="btn" data-act="battery-replaced" data-ieee="${esc(i.ieee)}">${th("battery.replaced")}</button>`);
    if ((i.kind === "frozen" || i.kind === "stuck_measurement" || i.kind === "silent" || i.kind === "late") && (!viaHa(d) || d.zha_tools)) out.push(`<button class="btn" data-act="reconfigure" data-ieee="${esc(i.ieee)}">${th("common.reconfigure")}</button>`);
    if (i.kind === "late" && i.msg === "late_learned") out.push(`<button class="btn" data-act="rhythm-normal" data-ieee="${esc(i.ieee)}">${th("rhythm.normal")}</button>`);
    if (i.kind === "binding_removed_target" && d?.status === "active") {
      out.push(clearRemovedBtn(i.ieee, d.removed_target_bindings || []));
      return out;
    }
    if (i.kind === "binding_lost") {
      out.push(restoreBindingsBtn(i.ieee, d?.lost_bindings || []));
      out.push(`<button class="btn" data-act="bindings-ack" data-ieee="${esc(i.ieee)}">${th("health.intended")}</button>`);
      return out;
    }
    // Sensors that disagree: correct the one Zigbee2MQTT can calibrate, or say the gap is fine for good.
    if (i.kind === "sensor_disagree") {
      if (i.params?.calibrate && i.params.total != null) out.push(`<button class="btn" data-act="disagree-calibrate" data-key="${esc(i.key)}">${th("disagree.set", { value: signedNum(i.params.total) })}</button>`);
      out.push(`<button class="btn" data-act="advice-dismiss" data-key="${esc(i.key)}">${th("disagree.fine")}</button>`);
    }
    if (i.kind === "single_point" || i.kind === "router_filling") out.push(`<button class="btn" data-view="network/map" data-net="${esc(i.instance)}">${th("common.map")}</button>`);
    // Problems with somewhere to look get that as the lead, so the row points at a fix, not at Snooze:
    // a chatty device at its reporting settings, a weak or dropping link at the map or its history,
    // an update at the Updates list.
    if (i.kind === "chatty" && d) out.push(`<button class="btn" data-act="open-reporting" data-ieee="${esc(i.ieee)}">${th("page.review_settings")}</button>`);
    if ((i.kind === "weak_signal" || i.kind === "signal_drop") && d && !isWifi(d) && !viaHa(d)) out.push(`<button class="btn" data-view="network/map" data-net="${esc(d.instance)}">${th("health.show_map")}</button>`);
    if (!silent && GUIDE_KINDS.has(i.kind) && canGuide(d)) out.push(guideBtn(d));
    if (["receiver_offline", "receiver_full", "single_receiver"].includes(i.kind)) out.push(`<button class="btn" data-view="network/signal" data-net="bluetooth">${th("health.show_receivers")}</button>`);
    if (i.kind === "zwave_dropped") out.push(`<button class="btn" data-view="network/signal" data-net="zwave">${th("health.show_nodes")}</button>`);
    if ((i.kind === "flapping" || i.kind === "reboots") && !(state.open === i.ieee && state.moreTab === "history")) out.push(`<button class="btn" data-act="open-history" data-ieee="${esc(i.ieee)}">${th("more.tab.history")}</button>`);
    if ((i.kind === "update" && (!isZwave(d) || d?.update)) || i.kind === "firmware_note") out.push(`<button class="btn" data-view="updates">${th("tabs.updates")}</button>`);
    // A name is fixed by renaming: the dialog opens with the suggested name filled in.
    if (i.kind === "naming" && d && d.status === "active" && (d.zha_tools || (!isZha() && !d.frozen && !viaHa(d)))) out.push(`<button class="btn" data-act="rename" data-ieee="${esc(i.ieee)}" data-name="${esc(i.params?.suggested || "")}">${th("health.rename")}</button>`);
    // No map for a Wi-Fi device or one read from Home Assistant, and none helps with a dip or a stuck value: the signal chart does.
    const chart = ((i.kind === "weak_signal" || i.kind === "signal_drop") && d && (isWifi(d) || viaHa(d))) || i.kind === "signal_dip" || i.kind === "lqi_stuck";
    if (chart && d && !(state.open === i.ieee && state.moreTab === "trends")) out.push(`<button class="btn" data-act="open-tab" data-tab="trends" data-ieee="${esc(i.ieee)}">${th("more.tab.trends")}</button>`);
    if ((i.kind === "battery_soon" || i.kind === "battery_drain") && d && isBattery(d) && !(state.open === i.ieee && state.moreTab === "battery")) out.push(`<button class="btn" data-act="open-tab" data-tab="battery" data-ieee="${esc(i.ieee)}">${th("more.tab.battery")}</button>`);
    // Odd behaviour points at the chart that shows the change.
    if (i.kind === "odd_behaviour" && d) {
      const tab = i.msg === "odd_battery" ? (isBattery(d) ? "battery" : "") : "trends";
      if (tab && !(state.open === i.ieee && state.moreTab === tab)) out.push(`<button class="btn" data-act="open-tab" data-tab="${tab}" data-ieee="${esc(i.ieee)}">${th(`more.tab.${tab}`)}</button>`);
    }
    if (i.kind === "settings_drift" && d) {
      if ((d.settings_drift || []).some((r) => !r.blocked)) out.push(`<button class="btn" data-act="devset-restore" data-ieee="${esc(i.ieee)}">${th("devset.restore")}</button>`);
      out.push(`<button class="btn" data-act="devset-keep" data-ieee="${esc(i.ieee)}">${th("devset.keep")}</button>`);
    }
    if (i.kind === "reporting_config") out.push(`<button class="btn" data-act="open-reporting" data-ieee="${esc(i.ieee)}">${th("page.review_settings")}</button>`);
    if (i.kind === "community_avoid" && !(state.open === i.ieee && state.moreTab === "community")) out.push(`<button class="btn" data-act="cm-open" data-ieee="${esc(i.ieee)}">${th("more.tab.community")}</button>`);
    if (i.kind === "retained_command") out.push(`<button class="btn danger" data-act="retcmd-clear" data-ieee="${esc(i.ieee)}">${th("retcmd.clear")}</button>`);
    if ((i.kind === "router_hopping" || i.kind === "payload_changed") && !(state.open === i.ieee && state.moreTab === "history")) out.push(`<button class="btn" data-act="open-history" data-ieee="${esc(i.ieee)}">${th("more.tab.history")}</button>`);
    if (i.kind === "replacement" && d?.suggestions?.[0]) {
      const s = d.suggestions[0];
      // model_new: this device went offline and s joined; model_old: this device joined and s went.
      if (s.reason) {
        const [o, n] = s.reason === "model_new" ? [i.ieee, s.ieee] : [s.ieee, i.ieee];
        out.push(`<button class="btn" data-act="replace" data-ieee="${esc(o)}" data-new="${esc(n)}">${th("replace.button")}</button>`, `<button class="btn" data-act="rep-dismiss" data-old="${esc(o)}" data-new="${esc(n)}">${th("replace.not_this")}</button>`);
      } else out.push(`<button class="btn" data-act="link" data-old="${esc(s.ieee)}" data-new="${esc(i.ieee)}">${th("common.link")}</button>`);
    }
    out.push(`<button class="btn" data-act="snooze" data-ieee="${esc(i.ieee)}" data-kind="${esc(i.kind)}">${th("health.snooze")}</button>`);
    out.push(`<button class="btn" data-act="mute" data-ieee="${esc(i.ieee)}" data-kind="${esc(i.kind)}">${th("common.ignore")}</button>`);
    return out;
  };

  // What uses the device in HA (snapshot used_by): "Used by 2 automations and 1 script", opening to links.
  // Automations and scenes link by their "id" (none for YAML ones without one), scripts by object id.
  const USED_KINDS = [["automations", "automation"], ["scripts", "script"], ["scenes", "scene"]];
  const usedBy = (d) => {
    const u = d?.used_by;
    const counts = u ? USED_KINDS.filter(([k]) => u[k]?.length).map(([k, s]) => t(`used_by.${s}`, { n: u[k].length })) : [];
    if (!counts.length) return "";
    const item = (s, x) => `<li>${x.id ? `<a href="/config/${s}/edit/${esc(encodeURIComponent(x.id))}" target="_top">${esc(x.name)}</a>` : `<span class="name" title="${esc(t("used_by.no_editor"))}">${esc(x.name)}</span>`}<span class="kind">${th(`used_by.type_${s}`)}${x.role === "reads" ? ` · ${th("used_by.role_reads")}` : ""}</span></li>`;
    return `<details class="used-by" data-used="${esc(d.ieee)}"${state.usedOpen.has(d.ieee) ? " open" : ""}><summary>${ic("robot-outline", "s18")}<span>${th("used_by.summary", { what: esc(listOf(counts)) })}</span>${ic("chevron-down", "s18 chev")}</summary><ul>${USED_KINDS.flatMap(([k, s]) => (u[k] || []).map((x) => item(s, x))).join("")}</ul></details>`;
  };

  document.addEventListener("click", (e) => { document.querySelectorAll("details.ib-more[open]").forEach((m) => { if (!m.contains(e.target)) { m.open = false; return; } if (!e.target.closest(".ib-menu button, .ib-menu a")) return; const had = m.contains(document.activeElement); m.open = false; if (had) m.querySelector("summary")?.focus({ preventScroll: true }); }); });
  // Keep a "Used by" list open across re-renders. toggle doesn't bubble, so listen while capturing.
  document.addEventListener("toggle", (e) => {
    const el = e.target;
    if (!(el instanceof HTMLDetailsElement) || !el.dataset.used) return;
    if (el.open) state.usedOpen.add(el.dataset.used); else state.usedOpen.delete(el.dataset.used);
  }, true);

