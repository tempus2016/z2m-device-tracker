// Shepherd sidebar script (zhanet): making and changing ZHA groups, and binding ZHA devices. Loaded on demand (lazy.js).
// Plain scripts with no build step: they share one global scope and index.html loads them in order.
"use strict";
  // ------------------------------------------------------------ asking ZHA for a change
  // The rows are drawn by groupListCard (upkeep.js) and bindingsBody (device.js); the rules are in zha_network.py.
  // A critical device, a lock or an alarm in it: the app answers with their names and nothing is sent until confirmed.
  const zhaAsk = async (path, body) => {
    snack(t("zhanet.asking"), 120000);
    let r = await api(path, body);
    if (r.confirm) {
      const ok = await confirmDialog({ title: t("zhanet.guard_title"), ok: t("zhanet.guard_ok"), danger: true, filled: true, html: `<div class="alert" style="--a:var(--warning)">${ic("alert")}<div class="body">${th("zhanet.guard_text", { names: esc(listOf(r.confirm)) })}</div></div>` });
      if (!ok) { snack(t("zhanet.nothing_sent")); return null; }
      snack(t("zhanet.asking"), 120000);
      r = await api(path, { ...body, confirm: true });
    }
    return r;
  };
  const zhaProblem = (text) => (text ? `<div class="alert" style="--a:var(--error)" role="alert">${ic("alert-circle")}<div class="body">${esc(text)}</div></div>` : "");

  // ------------------------------------------------------------ groups
  const zgKey = (x) => `${x.ieee}/${x.endpoint}`;
  const zgPick = (x, on) => {
    const hints = [x.many ? t("bindings.endpoint", { ep: x.endpoint }) : "", state.byIeee.get(x.ieee)?.area, x.available ? "" : t("zhanet.not_reachable")].filter(Boolean).join(" · ");
    return `<label class="pick"><input type="checkbox" name="zg" value="${esc(zgKey(x))}" ${on ? "checked" : ""}><span class="text"><span class="t1">${esc(x.name)}</span>${hints ? `<br><span class="t2">${esc(hints)}</span>` : ""}</span></label>`;
  };
  // One dialog for a new group and for the members of one that exists. A refusal opens it again as it was left.
  const zhaGroupDialog = async (gid, gname) => {
    let list;
    try { list = (await api(`api/zha/groupable${gid ? `?group=${encodeURIComponent(gid)}` : ""}`)).items; } catch (err) { snack(err.message, ERR_MS); return; }
    if (!list.length) { snack(t("zhanet.no_devices"), ERR_MS); return; }
    const before = new Set(list.filter((x) => x.member).map(zgKey));
    let on = new Set(before), name = "", problem = "";
    for (;;) {
      const answer = confirmDialog({ title: gid ? t("zhanet.edit_title", { name: gname }) : t("zhanet.new"), ok: t(gid ? "common.save" : "zhanet.create"), filled: true,
        html: `${zhaProblem(problem)}<p>${th(gid ? "zhanet.edit_text" : "zhanet.new_text")}</p>
          ${gid ? "" : `<div class="form"><label class="wide">${th("zhanet.name")}<input class="field" id="zgName" maxlength="64" autocomplete="off" value="${esc(name)}"></label></div>`}
          <div class="lo-list" role="group" aria-label="${esc(t("zhanet.members"))}">${list.map((x) => zgPick(x, on.has(zgKey(x)))).join("")}</div>` });
      if (!(await answer)) return;
      on = new Set([...document.querySelectorAll('#cText input[name="zg"]:checked')].map((x) => x.value));
      name = $("#zgName")?.value.trim() || "";
      const members = (keep) => list.filter((x) => keep(zgKey(x))).map(({ ieee, endpoint }) => ({ ieee, endpoint }));
      const add = members((k) => on.has(k) && !before.has(k)), remove = members((k) => before.has(k) && !on.has(k));
      problem = gid ? "" : !name ? t("zhanet.need_name") : !on.size ? t("zhanet.need_member") : "";
      if (problem) continue;
      if (gid && !add.length && !remove.length) return;
      try {
        const r = await (gid ? zhaAsk("api/zha/group/members", { group: gid, add, remove }) : zhaAsk("api/zha/group", { name, members: add }));
        if (!r) return;
        const title = gid ? gname : name;
        snack(r.failed.length ? t(gid ? "zhanet.changed_partly" : "zhanet.created_partly", { name: title, names: listOf(r.failed) }) : t(gid ? "zhanet.changed" : "zhanet.created", { name: title }), r.failed.length ? 12000 : 4000);
        load();
        return;
      } catch (err) { problem = err.message; snack(t("zhanet.failed"), 4000); }
    }
  };
  const zhaGroupDelete = async (gid, name) => {
    const ok = await confirmDialog({ title: t("zhanet.delete_title", { name }), ok: t("zhanet.delete"), danger: true, filled: true, html: `<p>${th("zhanet.delete_text")}</p>` });
    if (!ok) return;
    try {
      const r = await zhaAsk("api/zha/group/delete", { group: gid });
      if (r) snack(r.failed.length ? t("zhanet.deleted_partly", { name, names: listOf(r.failed) }) : t("zhanet.deleted", { name }), r.failed.length ? 12000 : 4000);
    } catch (err) { snack(err.message, 8000); }
    load();
  };

  // ------------------------------------------------------------ bindings
  // ZHA says "done" whether or not the device answered, so every message here says "asked".
  const zhaWake = (d) => (d?.power_source === "Battery" || typeof d?.battery === "number" ? `<div class="alert" style="--a:var(--info)">${ic("information-outline")}<div class="body">${th("zhanet.wake", { source: esc(nameOf(d) || d.ieee) })}</div></div>` : "");
  const zhaSendBind = async (d, target, from, clusters) => {
    try {
      const r = await zhaAsk("api/zha/bind", { ieee: d.ieee, target, from_endpoint: from, clusters });
      if (r) snack(t("zhanet.bind_asked", { source: nameOf(d) || d.ieee, target: bindName(d, target) }), 8000);
    } catch (err) { snack(t("bindings.bind_failed", { error: err.message }), 8000); }
    load();
  };
  const zhaBind = async (ieee, target) => {
    const d = state.byIeee.get(ieee);
    let view = null;
    try { view = await api(`api/binding?ieee=${encodeURIComponent(ieee)}`); } catch (err) { snack(err.message, ERR_MS); return; }
    const x = view.targets.find((y) => y.target === target), first = x?.pairs.find((p) => p.offer.length);
    if (!d || !first) { snack(t("bindings.gone")); return; }
    const group = x.kind === "group", name = bindName(d, target);
    const caps = BIND_CAPS.filter((c) => x.pairs.some((p) => p.offer.includes(c) || p.bound.includes(c)));
    // Only a binding to a group can be picked apart; between two devices ZHA binds all that matches.
    if (group) bindCtx = { d, x, from: first.from_ep, to: first.to_ep };
    const ok = await confirmDialog({ title: t("bindings.bind_title", { source: nameOf(d) || ieee, target: name }), ok: t("bindings.bind"), filled: true,
      html: `${group ? bindForm() : `<p>${th("bindings.bind_intro_zha", { source: esc(nameOf(d) || ieee), target: esc(name) })}</p><p>${th("zhanet.bind_all")}</p><p class="bind-caps">${capPills(caps)}</p>${zhaWake(d)}`}<p>${th("zhanet.bind_unknown")}</p>` });
    const clusters = [...document.querySelectorAll("#cText .chip[data-bc][aria-pressed=true]")].map((c) => c.dataset.bc);
    const from = bindCtx?.from ?? first.from_ep;
    bindCtx = null;
    if (ok && (!group || clusters.length)) await zhaSendBind(d, target, from, clusters);
  };
  // The stored bindings of one row: its button and what it is bound to.
  const zhaRow = (b) => {
    const d = state.byIeee.get(b.dataset.ieee), target = b.dataset.target;
    return { d, target, ep: b.dataset.ep, clusters: (d?.bindings || []).filter((x) => x.ep === b.dataset.ep && x.target === target).map((x) => x.cluster) };
  };
  Object.assign(actions, {
    "zgroup-new"() { return zhaGroupDialog("", ""); },
    "zgroup-edit"(b) { return zhaGroupDialog(b.dataset.group, b.dataset.name); },
    "zgroup-delete"(b) { return zhaGroupDelete(b.dataset.group, b.dataset.name); },
    zbind(b) { return zhaBind(b.dataset.ieee, b.dataset.target); },
    async "zbind-again"(b) {
      const { d, target, ep, clusters } = zhaRow(b);
      if (!clusters.length) return;
      const ok = await confirmDialog({ title: t("bindings.bind_title", { source: nameOf(d) || d.ieee, target: bindName(d, target) }), ok: t("zhanet.ask_again"), filled: true, html: `<p>${th("zhanet.again_text")}</p>${zhaWake(d)}` });
      if (ok) await zhaSendBind(d, target.startsWith("group:") ? target : target.split("/")[0], ep, clusters);
    },
    async zunbind(b) {
      const { d, target, ep, clusters } = zhaRow(b);
      if (!clusters.length) return;
      const source = nameOf(d) || d.ieee, name = bindName(d, target);
      const ok = await confirmDialog({ title: t("bindings.unbind_title", { source }), ok: t("bindings.unbind"), danger: true, filled: true,
        html: `<p>${th(target.startsWith("group:") ? "zhanet.unbind_group" : "zhanet.unbind_all", { source: esc(source), target: esc(name) })}</p>${zhaWake(d)}<p>${th("zhanet.unbind_unknown")}</p>` });
      if (!ok) return;
      try {
        const r = await zhaAsk("api/zha/unbind", { ieee: d.ieee, target, from_endpoint: ep });
        if (r) snack(t(r.forgotten ? "zhanet.forgotten" : "zhanet.unbind_asked", { source, target: name }), 10000);
      } catch (err) { snack(t("bindings.unbind_failed", { error: err.message }), 8000); }
      load();
    },
  });
