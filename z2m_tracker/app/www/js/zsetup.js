// Shepherd sidebar script (zsetup): what was changed from Shepherd, with Undo, and the setup snapshots, on Network > Coordinator. Loaded with the Network part (lazy.js).
// Plain scripts with no build step: they share one global scope and index.html loads them in order.
"use strict";
  // ZSET.nets[net] = { busy, d: { changes, snaps, max, error }, err, at }, asked for like the log's card (zlog.js).
  // ZSET.diff = { id, to, busy, d, err }: the one comparison that is open.
  const ZSET = { nets: {}, all: false, diff: null };
  const ZS_SHOWN = 5, ZS_LINES = 12;
  const zsLoad = async (net) => {
    const old = ZSET.nets[net];
    if (old?.busy) return;
    ZSET.nets[net] = { ...old, busy: true };
    try { ZSET.nets[net] = { d: await api(`api/setup_log?net=${encodeURIComponent(net)}`) }; }
    catch (err) { ZSET.nets[net] = { err: err.message }; }
    if (zlOnPage() && JSON.stringify([old?.d, old?.err]) !== JSON.stringify([ZSET.nets[net].d, ZSET.nets[net].err])) render();
  };
  const zsReload = () => Object.keys(ZSET.nets).forEach((net) => { if (netsShown().includes(net)) zsLoad(net); });
  setInterval(() => { if (state.data && zlOnPage() && document.visibilityState === "visible") zsReload(); }, ZL_FRESH);

  // ------------------------------------------------------------ one change in words
  const zsVal = (v) => v === null || v === undefined || v === "" || v.length === 0 ? t("zsetup.default") : Array.isArray(v) ? v.join(", ") : typeof v === "object" ? JSON.stringify(v) : v === true ? t("zsetup.on") : v === false ? t("zsetup.off") : String(v);
  const zsFromTo = (key, old, now) => t("zsetup.from_to", { key, old: zsVal(old), new: zsVal(now) });
  const ZS_ICON = { name: "pencil", options: "cog", settings: "cog", bound: "link-variant", unbound: "link-variant", removed: "delete", group_made: "lightbulb", group_deleted: "delete", group_name: "pencil", group_options: "cog", joined: "lightbulb", left: "lightbulb" };
  // What was done, and the details under it. Plain text: escaped where it is drawn.
  const zsWhat = (c) => {
    const values = () => Object.keys(c.new).map((k) => zsFromTo(k, c.old[k], c.new[k])).join(" · ");
    const names = () => listOf(c.labels);
    if (c.kind === "name" || c.kind === "group_name") return [t(`zsetup.k.${c.kind}`, { old: c.old, new: c.new }), ""];
    if (["options", "settings", "group_options"].includes(c.kind)) return [t(`zsetup.k.${c.kind}`, { name: c.name }), values()];
    if (["bound", "unbound", "joined", "left"].includes(c.kind)) return [t(`zsetup.k.${c.kind}`, { name: c.name }), names()];
    return [t(`zsetup.k.${c.kind}`, { name: c.kind === "group_deleted" ? c.old.name : c.name }), ""];
  };
  const zsChange = (c) => {
    const [what, more] = zsWhat(c);
    const note = c.undone ? t("zsetup.undone", { when: relTime(c.undone, true) }) : c.undo === "moved" ? t("zsetup.moved") : "";
    return `<div><span class="state-ic">${ic(ZS_ICON[c.kind], "s18")}</span><div class="text"><div class="t1">${esc(what)}</div>${more ? `<div class="t2">${esc(more)}</div>` : ""}<div class="t2"><span title="${esc(fmtDate(c.at))}">${esc(relTime(c.at))}</span>${note ? ` · ${esc(note)}` : ""}</div></div>
      ${c.undo === "yes" ? `<button class="btn" data-act="zs-undo" data-id="${esc(c.id)}" aria-label="${esc(t("zsetup.undo_this", { what }))}">${th("common.undo")}</button>` : ""}</div>`;
  };
  const zsChangesCard = (net, c) => {
    const all = c.d?.changes || [], shown = ZSET.all ? all : all.slice(0, ZS_SHOWN);
    const body = c.err ? `<p class="tnote">${esc(c.err)}</p>` : !c.d ? `<p class="tnote">${th("common.loading")}</p>` : !all.length ? `<p class="tnote">${th("zsetup.none")}</p>` : `<div class="zlog">${shown.map(zsChange).join("")}</div>`;
    return `<div class="card" id="zsChanges"><div class="card-header">${ic("history")}<div><h2 class="ch">${th("zsetup.title")}</h2><small>${th("zsetup.sub")}</small></div></div>${body}
      ${all.length > ZS_SHOWN ? `<div class="row-actions"><button class="btn" data-act="zs-all" aria-expanded="${ZSET.all}">${ZSET.all ? th("marks.show_less") : th("marks.show_all", { n: all.length })}</button></div>` : ""}</div>`;
  };

  // ------------------------------------------------------------ snapshots
  const zsSnapName = (s) => s.name || t(s.auto ? "zsetup.weekly" : "zsetup.own");
  const zsDiffText = (c) => {
    const side = c.old === null ? "added" : c.new === null ? "gone" : "";
    if (c.kind === "name") return zsFromTo(t("zsetup.name"), c.old, c.new);
    if (c.kind === "secret") return t("zsetup.secret", { key: c.key });
    if (c.kind === "binding") return t(`zsetup.binding_${side}`, { name: c.new ?? c.old });
    if (c.kind === "member") return t(`zsetup.member_${side}`, { name: c.name });
    if (c.kind === "scene" && side) return t(`zsetup.scene_${side}`, { name: c.new ?? c.old });
    if (c.kind === "scene") return zsFromTo(t("zsetup.scene"), c.old, c.new);
    return zsFromTo(c.key, c.old, c.new);
  };
  const zsDiffRow = (r, head, id) => {
    const lines = r.changes.map((c) => `<li>${esc(zsDiffText(c))}</li>`);
    const list = !lines.length ? "" : lines.length <= ZS_LINES ? `<ul class="znews">${lines.join("")}</ul>` : `<ul class="znews">${lines.slice(0, ZS_LINES).join("")}</ul><details class="sec-more"><summary>${th("marks.show_all", { n: lines.length })}</summary><ul class="znews">${lines.slice(ZS_LINES).join("")}</ul></details>`;
    return `<div><div class="text"><div class="t1">${head}${r.only ? ` <span class="pill">${th(`zsetup.only_${r.only}`)}</span>` : ""}</div>${list}</div>
      ${r.can ? `<button class="btn" data-act="put-back" data-ieee="${esc(r.ieee)}" data-snap="${esc(id)}" aria-label="${esc(t("zsetup.put_back_this", { name: r.name }))}">${th("zsetup.put_back")}</button>` : ""}</div>`;
  };
  const zsDiff = (snaps) => {
    const { d, err, id, to } = ZSET.diff;
    const pick = `<div class="zs-to"><label>${th("zsetup.with")} <select class="field" id="zsTo"><option value="">${th("zsetup.now")}</option>${snaps.filter((s) => s.id !== id).map((s) => `<option value="${esc(s.id)}" ${s.id === to ? "selected" : ""}>${esc(`${zsSnapName(s)}, ${fmtDate(s.at)}`)}</option>`).join("")}</select></label></div>`;
    if (err) return `${pick}<p class="tnote" role="alert">${esc(err)}</p>`;
    if (!d) return `${pick}<p class="tnote" role="status">${th("common.loading")}</p>`;
    const part = (title, rows, head) => rows.length ? `<div class="sub-h">${th(title, { n: rows.length })}</div><div class="zlog">${rows.map((r) => zsDiffRow(r, head(r), d.id)).join("")}</div>` : "";
    const many = Object.keys(ZSET.nets).length > 1 || state.data.instances.filter((n) => stackOfNet(n) === "z2m").length > 1;
    const inNet = (r) => (many ? ` <span class="muted">${esc(netLabel(r.net))}</span>` : "");
    const body = part("zsetup.devices", d.devices, (r) => (r.only === "old" ? esc(r.name) : devLink(r.ieee)) + inNet(r)) + part("zsetup.groups", d.groups, (r) => esc(r.name) + inNet(r)) + part("zsetup.nets", d.nets, (r) => esc(netLabel(r.net)));
    return `${pick}${d.missing.length ? `<p class="tnote">${th("zsetup.missing", { names: esc(listOf(d.missing.map(netLabel))) })}</p>` : ""}${body ? `<p class="tnote">${th("zsetup.reads", { from: esc(fmtDate(d.from)), to: esc(d.to ? fmtDate(d.to) : t("zsetup.now")) })}</p>${body}` : `<p class="tnote">${th("zsetup.same")}</p>`}`;
  };
  const zsSnapsCard = (c) => {
    const snaps = c.d?.snaps || [], own = snaps.filter((s) => !s.auto).length;
    const row = (s) => {
      const open = ZSET.diff?.id === s.id, label = `${zsSnapName(s)}, ${fmtDate(s.at)}`;
      return `<div><div class="text"><div class="t1">${esc(zsSnapName(s))}</div><div class="t2">${esc(fmtDate(s.at))} · ${th("zsetup.n_devices", { n: s.devices })}</div></div>
        <button class="btn" data-act="zs-compare" data-id="${esc(s.id)}" aria-expanded="${open}" aria-label="${esc(t("zsetup.compare_this", { name: label }))}">${th(open ? "common.close" : "zsetup.compare")}</button>
        <button class="icon-btn" data-act="zs-delete" data-id="${esc(s.id)}" aria-label="${esc(t("zsetup.delete_this", { name: label }))}">${ic("delete", "s18")}</button></div>${open ? `<div class="zs-diff">${zsDiff(snaps)}</div>` : ""}`;
    };
    const body = c.d?.error ? `<p class="tnote">${esc(c.d.error)}</p>` : snaps.length ? `<div class="zlog">${snaps.map(row).join("")}</div>` : `<p class="tnote">${th("zsetup.no_snaps")}</p>`;
    return `<div class="card" id="zsSnaps"><div class="card-header">${ic("content-copy")}<div><h2 class="ch">${th("zsetup.snaps")}</h2><small>${th("zsetup.snaps_sub")}</small></div></div>${body}
      <div class="row-actions"><button class="btn outlined" data-act="zs-save" ${own >= c.d.max ? "disabled" : ""}>${th("zsetup.save")}</button>${own >= c.d.max ? `<span class="muted">${th("zsetup.full", { n: c.d.max })}</span>` : ""}</div></div>`;
  };
  // The snapshots hold every Zigbee2MQTT network, so their card comes once.
  const zsetupCards = () => {
    const nets = state.data.demo ? [] : netsShown().filter((n) => stackOfNet(n) === "z2m");
    const got = nets.map((net) => { if (!ZSET.nets[net]) zsLoad(net); return [net, ZSET.nets[net]]; });
    const ready = got.find(([, c]) => c.d);
    return got.map(([net, c]) => zsChangesCard(net, c)).join("") + (ready ? zsSnapsCard(ready[1]) : "");
  };

  // ------------------------------------------------------------ actions
  const zsUndo = async (b) => {
    const c = Object.values(ZSET.nets).flatMap((n) => n.d?.changes || []).find((x) => x.id === b.dataset.id);
    if (!c) return;
    // The button says "Put back": in some languages "Undo" and "Cancel" are the same word.
    const [what, more] = zsWhat(c), warn = { group_made: "zsetup.warn_made", group_deleted: "zsetup.warn_deleted" }[c.kind];
    const ok = await confirmDialog({ title: t("zsetup.undo_title"), ok: t("putback.go"), danger: c.kind === "group_made", filled: true,
      html: `<p><b>${esc(what)}</b>${more ? `<br>${esc(more)}` : ""}</p><p>${th(warn || "zsetup.undo_text")}</p>` });
    if (!ok) return;
    b.disabled = true;
    try {
      const r = await grpAsk("api/setup_log/undo", { id: c.id });
      if (r) snack(r.failed?.length ? t("zsetup.partly", { names: listOf(r.failed) }) : t(r.waiting ? "zsetup.sent" : "zsetup.done"), r.failed?.length ? ERR_MS : 4000);
    } catch (err) { snack(err.message, ERR_MS); }
    b.disabled = false; load(); zsReload(); setTimeout(zsReload, 2500);
  };
  const zsCompare = async (id, to) => {
    const mine = ZSET.diff = { id, to };
    render();
    try { mine.d = await api(`api/setups/compare?id=${encodeURIComponent(id)}${to ? `&to=${encodeURIComponent(to)}` : ""}`); } catch (err) { mine.err = err.message; }
    if (ZSET.diff === mine && zlOnPage()) render();
  };
  Object.assign(actions, {
    "zs-undo": zsUndo,
    "zs-all"() { ZSET.all = !ZSET.all; render(); document.querySelector('[data-act="zs-all"]')?.focus(); },
    async "zs-compare"(b) {
      const id = b.dataset.id;
      if (ZSET.diff?.id === id) { ZSET.diff = null; render(); } else await zsCompare(id, "");
      document.querySelector(`[data-act="zs-compare"][data-id="${id}"]`)?.focus();
    },
    async "zs-save"() {
      const ok = await confirmDialog({ title: t("zsetup.save"), ok: t("common.save"), filled: true, html: `<p>${th("zsetup.save_text")}</p><div class="form"><label class="wide">${th("zsetup.save_name")}<input class="field" id="zsName" maxlength="60" autocomplete="off"></label></div>` });
      if (!ok) return;
      try { await api("api/setups", { name: $("#zsName").value }); snack(t("zsetup.saved"), 4000); } catch (err) { snack(err.message, ERR_MS); }
      zsReload();
    },
    async "zs-delete"(b) {
      const s = Object.values(ZSET.nets).flatMap((n) => n.d?.snaps || []).find((x) => x.id === b.dataset.id);
      if (!s || !(await confirmDialog({ title: t("zsetup.delete_title"), ok: t("marks.delete"), danger: true, filled: true, html: `<p>${esc(`${zsSnapName(s)}, ${fmtDate(s.at)}`)}</p>` }))) return;
      try { await api("api/setups/delete", { id: s.id }); if (ZSET.diff && [ZSET.diff.id, ZSET.diff.to].includes(s.id)) ZSET.diff = null; } catch (err) { snack(err.message, ERR_MS); }
      zsReload();
    },
  });
  document.addEventListener("change", (e) => { if (e.target.id === "zsTo" && ZSET.diff) zsCompare(ZSET.diff.id, e.target.value).then(() => $("#zsTo")?.focus()); });
