// Shepherd sidebar script (groups): making, changing and switching Zigbee2MQTT groups, and their scenes. Loaded on demand (lazy.js).
// Plain scripts with no build step: they share one global scope and index.html loads them in order.
"use strict";
  // The rows are drawn by groupListCard (upkeep.js); what Zigbee2MQTT allows and answers is in tracker_group_edit.py.
  const grpOf = (b) => (state.data.group_health || []).find((g) => g.instance === b.dataset.instance && g.id === b.dataset.group);
  // Groups whose critical device, lock or alarm was already confirmed for switching: not asked at every press.
  const grpSure = new Set();
  // A critical device, a lock or an alarm in it: the app answers with their names and nothing is sent until confirmed.
  const grpAsk = async (path, body, quiet = false) => {
    if (!quiet) snack(t("gedit.asking"), 300000);
    const r = await api(path, body);
    if (!r.confirm) return r;
    const ok = await confirmDialog({ title: t("zhanet.guard_title"), ok: t("zhanet.guard_ok"), danger: true, filled: true, html: `<div class="alert" style="--a:var(--warning)">${ic("alert")}<div class="body">${th("zhanet.guard_text", { names: esc(listOf(r.confirm)) })}</div></div>` });
    if (!ok) { snack(t("zhanet.nothing_sent")); return null; }
    if (!quiet) snack(t("gedit.asking"), 300000);
    return { ...(await api(path, { ...body, confirm: true })), confirmed: true };
  };
  const grpProblem = (text) => (text ? `<div class="alert" style="--a:var(--error)" role="alert">${ic("alert-circle")}<div class="body">${esc(text)}</div></div>` : "");
  const grpBusy = async (b, work) => {
    b.disabled = true; b.classList.add("busy");
    try { await work(); } catch (err) { snack(err.message, 8000); }
    b.disabled = false; b.classList.remove("busy"); load();
  };

  // ------------------------------------------------------------ an open group
  const grpBtn = (g, act, text, icon = "", cls = " outlined", extra = "") => `<button class="btn${cls}" data-act="${act}" data-instance="${esc(g.instance)}" data-group="${esc(g.id)}"${extra} aria-label="${esc(`${t(text)}: ${g.name}`)}">${icon ? ic(icon, "s18") : ""}${th(text)}</button>`;
  const groupPanel = (g, chips) => {
    const c = new Set(g.controls), set = (v, text) => grpBtn(g, "grp-set", text, "", " outlined", ` data-v="${v}"`);
    const more = ["brightness", "color_temp", "color", "cover"].some((k) => c.has(k));
    const control = [c.has("state") ? set("ON", "gedit.on") + set("OFF", "gedit.off") : "", c.has("cover") ? set("OPEN", "gedit.open") + set("STOP", "gedit.stop") + set("CLOSE", "gedit.close") : "", more ? grpBtn(g, "grp-values", "gedit.set", "tune", "") : ""].join("");
    const scene = (s) => {
      const btn = (act, text, icon) => `<button class="icon-btn" data-act="${act}" data-instance="${esc(g.instance)}" data-group="${esc(g.id)}" data-scene="${s.id}" aria-label="${esc(`${t(text)}: ${s.name}`)}" title="${esc(t(text))}">${ic(icon)}</button>`;
      return `<div><span>${esc(s.name)}<small class="muted"> · ${th("gedit.scene_no", { n: s.id })}</small></span><span class="grp-sc">${btn("grp-recall", "gedit.recall", "play")}${btn("grp-scene", "gedit.scene_edit", "pencil")}${btn("grp-scene-delete", "zhanet.delete", "delete")}</span></div>`;
    };
    const scenes = c.has("scenes") || g.scenes.length ? `<div class="sub-h">${th("gedit.scenes")}</div>
      ${g.scenes.length ? `<div class="rep-list">${g.scenes.map(scene).join("")}</div>` : `<p class="muted">${th("gedit.no_scenes")}</p>`}
      ${g.total ? `<div class="grp-acts">${grpBtn(g, "grp-scene", "gedit.scene_new", "plus")}${g.scenes.length > 1 ? grpBtn(g, "grp-scenes-clear", "gedit.scenes_clear", "", "") : ""}</div>` : ""}` : "";
    return `<div class="grp-more">${g.total && control ? `<div class="grp-acts">${control}</div>` : ""}
      <div class="sub-h">${th("zhanet.members")}</div>${chips ? `<div class="members">${chips}</div>` : `<p class="muted">${th("zhanet.no_members")}</p>`}
      <div class="grp-acts">${grpBtn(g, "grp-members", "zhanet.edit")}</div>
      ${scenes}
      ${groupFollow(g)}
      <div class="grp-acts grp-foot">${grpBtn(g, "grp-settings", "gedit.settings", "cog", "")}${grpBtn(g, "grp-delete", "zhanet.delete", "delete", "")}</div></div>`;
  };

  // ------------------------------------------------------------ do the members follow?
  const groupFollow = (g) => {
    if (!g.controls.includes("state") || !g.total) return "";
    const f = g.follow, last = f?.last;
    const miss = f ? g.members.filter((m) => f.misses[m.ieee]).map((m) => t("gfollow.missed_n", { name: m.name, n: f.misses[m.ieee], checks: f.checks })) : [];
    const said = !f ? t("gfollow.off_text") : !last ? t("gfollow.waiting")
      : [last.missed.length ? t("gfollow.missed", { names: listOf(last.missed) }) : last.asked > last.silent.length ? t("gfollow.all") : "", last.silent.length ? t("gfollow.silent", { names: listOf(last.silent) }) : ""].filter(Boolean).join(" ");
    return `<div class="sub-h">${th("gfollow.title")}</div><p${last?.missed.length ? "" : ' class="muted"'}>${esc(said)}${last ? ` <span class="muted">${esc(fmtDate(last.at))}</span>` : ""}</p>
      ${miss.length ? `<p class="muted small">${esc(miss.join(" · "))}</p>` : ""}<div class="grp-acts">${grpBtn(g, "grp-watch", f ? "gfollow.turn_off" : "gfollow.turn_on", "", " outlined", ` data-v="${f ? "" : "1"}"`)}</div>`;
  };

  // ------------------------------------------------------------ what the devices themselves remember
  // state.data.group_memory: per network the last time its devices were asked (tracker_group_check.py), {} before that.
  const groupTools = (bt) => {
    const m = state.data.group_memory?.[bt];
    return `<button class="btn" data-act="grp-rooms" data-instance="${esc(bt)}">${ic("home-outline", "s18")}${th("groom.open")}</button>${m ? `<button class="btn${m.running ? " busy" : ""}" data-act="grp-ask" data-instance="${esc(bt)}" ${m.running ? "disabled" : ""}>${ic("refresh", "s18")}${m.running ? th("gmem.asking", { done: m.done, total: m.total }) : th("gmem.ask")}</button>` : ""}`;
  };
  const groupMemoryCard = () => {
    const nets = netsShown(), found = [], notes = [];
    let at = "", asked = 0;
    for (const bt of nets) {
      const m = state.data.group_memory?.[bt];
      if (!m?.at) continue;
      at = m.at > at ? m.at : at; asked += m.total;
      found.push(...m.found.map((f) => ({ ...f, instance: bt })));
      if (m.failed) notes.push(t("gmem.failed"));
      for (const k of ["silent", "offline", "asleep"]) if (m[k].length) notes.push(t(`gmem.${k}`, { names: listOf(m[k]), n: m[k].length }));
    }
    if (!at) return "";
    const row = (f) => {
      const group = f.group_name || t("gmem.group_no", { n: f.group });
      const btn = (action, text) => `<button class="btn" data-act="grp-mem" data-instance="${esc(f.instance)}" data-ieee="${esc(f.ieee)}" data-ep="${f.endpoint}" data-group="${esc(f.group)}" data-kind="${f.kind}" data-scene="${f.scene ?? ""}" data-v="${action}" aria-label="${esc(`${t(text)}: ${f.name}, ${group}`)}">${th(text)}</button>`;
      const acts = f.kind === "forgot" ? btn("add", "gmem.add_again") : f.kind === "scene" ? btn("store", "gmem.store") : (f.group_name ? btn("add", "gmem.add") : "") + btn("remove", "gmem.take_out");
      return `<div class="row"><span class="state-ic" style="color:var(--warning)">${ic(f.kind === "scene" ? "lightbulb-on-outline" : "lightbulb")}</span>
        <div class="text"><div class="t1">${devLink(f.ieee)}${f.label ? ` · ${th("bindings.endpoint", { ep: esc(f.label) })}` : ""}</div><div class="t2">${th(`gmem.${f.kind}${f.kind === "extra" && !f.group_name ? "_unknown" : ""}`, { group: esc(group), scene: esc(f.scene_name || "") })}</div></div><span class="grp-acts mem">${acts}</span></div>`;
    };
    return `<div class="card"><div class="card-header">${ic(found.length ? "alert-circle" : "check-circle")}<div><h2 class="ch">${th("gmem.title")}</h2><small>${found.length ? th("gmem.count", { n: found.length }) : th("gmem.none", { n: asked })} · ${esc(fmtDate(at))}</small></div></div>
      ${found.map(row).join("")}${notes.length ? `<p class="muted small pad">${esc(notes.join(" "))}</p>` : ""}</div>`;
  };
  const groupMemoryFix = async (b) => {
    const { instance, ieee, group, kind, v: action } = b.dataset, name = nameOf(state.byIeee.get(ieee)) || ieee;
    const body = { instance, ieee, group, kind, endpoint: Number(b.dataset.ep), action, ...(b.dataset.scene ? { scene: Number(b.dataset.scene) } : {}) };
    const ask = action === "remove" ? ["gmem.take_out_title", "gmem.take_out_text", "gmem.take_out"] : action === "store" ? ["gmem.store_title", "gmem.store_text", "gmem.store"] : null;
    if (ask && !(await confirmDialog({ title: t(ask[0], { name }), ok: t(ask[2]), filled: true, danger: action === "remove", html: `<p>${th(ask[1])}</p>` }))) return;
    await grpBusy(b, async () => { const r = await grpAsk("api/group/ask/fix", body); if (r) snack(t("gmem.fixed", { name }), 4000); });
  };

  // ------------------------------------------------------------ groups from rooms
  const groupRooms = async (instance) => {
    let rooms;
    try { rooms = (await api(`api/group/rooms?instance=${encodeURIComponent(instance)}`)).rooms; } catch (err) { snack(err.message, ERR_MS); return; }
    const open = rooms.filter((r) => !r.group), done = rooms.filter((r) => r.group);
    if (!open.length) { await confirmDialog({ title: t("groom.title"), ok: t("common.close"), filled: true, info: true, html: `<p>${done.length ? th("groom.all_done", { names: esc(listOf(done.map((r) => r.area))) }) : th("groom.none")}</p>` }); return; }
    const names = (list) => listOf(list.map((x) => (x.many ? `${x.name} (${x.label || x.endpoint})` : x.name)));
    const row = (r, i) => `<fieldset class="groom"><legend>${esc(r.area)}</legend><p class="muted small">${esc(names(r.members))}</p><div class="form">
      <label class="wide">${th("groom.do")}<select class="field" id="grDo${i}"><option value="">${th("groom.leave")}</option><option value="new"${r.part ? "" : " selected"}>${th("groom.make", { n: r.members.length })}</option>${r.part ? `<option value="part">${esc(t("groom.add", { names: names(r.part.missing), group: r.part.name }))}</option>` : ""}</select></label>
      <label class="wide" id="grNameL${i}"${r.part ? " hidden" : ""}>${th("groom.group_name")}<input class="field" id="grName${i}" maxlength="120" autocomplete="off" value="${esc(t("groom.name", { area: r.area }))}"></label></div></fieldset>`;
    const answer = confirmDialog({ title: t("groom.title"), ok: t("groom.go"), filled: true, html: `<p>${th("groom.text")}</p>${open.map(row).join("")}${done.length ? `<p class="muted small">${th("groom.have", { names: esc(listOf(done.map((r) => r.area))) })}</p>` : ""}` });
    if (!(await answer)) return;
    const plan = open.map((r, i) => ({ r, do: $(`#grDo${i}`).value, name: $(`#grName${i}`).value.trim() })).filter((p) => p.do);
    const bare = (list) => list.map(({ ieee, endpoint }) => ({ ieee, endpoint })), good = [], bad = [];
    for (const p of plan) {
      const title = p.do === "new" ? p.name || p.r.area : p.r.part.name;
      snack(t("groom.working", { name: title }), 300000);
      try {
        const res = await (p.do === "new" ? grpAsk("api/group", { instance, name: title, id: "", members: bare(p.r.members) }) : grpAsk("api/group/members", { instance, group: p.r.part.id, add: bare(p.r.part.missing), remove: [] }));
        if (res) (res.failed.length ? bad : good).push(res.failed.length ? t("groom.partly", { name: title, names: listOf(res.failed) }) : title);
      } catch (err) { bad.push(`${title}: ${err.message}`); }
    }
    $("#snack").classList.remove("show");
    if (bad.length) await confirmDialog({ title: t("groom.not_all"), ok: t("common.close"), filled: true, info: true, html: bad.map((x) => `<p>${esc(x)}</p>`).join("") });
    else if (good.length) snack(t("groom.done", { n: good.length, names: listOf(good) }), 5000);
    load();
  };

  // ------------------------------------------------------------ members
  const gmKey = (x) => `${x.ieee}/${x.endpoint}`;
  const gmPick = (x, on) => {
    const hints = [x.many ? t("bindings.endpoint", { ep: x.label || x.endpoint }) : "", state.byIeee.get(x.ieee)?.area, !x.available ? t("zhanet.not_reachable") : x.battery ? t("gedit.battery") : ""].filter(Boolean).join(" · ");
    return `<label class="pick"><input type="checkbox" name="gm" value="${esc(gmKey(x))}" ${on ? "checked" : ""}><span class="text"><span class="t1">${esc(x.name)}</span>${hints ? `<br><span class="t2">${esc(hints)}</span>` : ""}</span></label>`;
  };
  // One dialog for a new group and for the members of one that exists. A refusal opens it again as it was left.
  const grpDialog = async (instance, g) => {
    let list;
    try { list = (await api(`api/groupable?instance=${encodeURIComponent(instance)}${g ? `&group=${encodeURIComponent(g.id)}` : ""}`)).items; } catch (err) { snack(err.message, ERR_MS); return; }
    if (!list.length && g) { snack(t("gedit.no_devices"), ERR_MS); return; }
    const before = new Set(list.filter((x) => x.member).map(gmKey));
    let on = new Set(before), name = "", id = "", problem = "";
    for (;;) {
      const answer = confirmDialog({ title: g ? t("zhanet.edit_title", { name: g.name }) : t("zhanet.new"), ok: t(g ? "common.save" : "zhanet.create"), filled: true,
        html: `${grpProblem(problem)}<p>${th(g ? "zhanet.edit_text" : "gedit.new_text")}</p>
          ${g ? "" : `<div class="form"><label class="wide">${th("zhanet.name")}<input class="field" id="gmName" maxlength="120" autocomplete="off" value="${esc(name)}"></label><label class="wide">${th("gedit.number")}<input class="field" id="gmId" inputmode="numeric" maxlength="5" autocomplete="off" value="${esc(id)}"></label></div>`}
          <div class="lo-list" role="group" aria-label="${esc(t("zhanet.members"))}">${list.map((x) => gmPick(x, on.has(gmKey(x)))).join("")}</div>` });
      if (!(await answer)) return;
      on = new Set([...document.querySelectorAll('#cText input[name="gm"]:checked')].map((x) => x.value));
      name = $("#gmName")?.value.trim() || ""; id = $("#gmId")?.value.trim() || "";
      const members = (keep) => list.filter((x) => keep(gmKey(x))).map(({ ieee, endpoint }) => ({ ieee, endpoint }));
      const add = members((k) => on.has(k) && !before.has(k)), remove = members((k) => before.has(k) && !on.has(k));
      problem = !g && !name ? t("zhanet.need_name") : "";
      if (problem) continue;
      if (g && !add.length && !remove.length) return;
      try {
        const r = await (g ? grpAsk("api/group/members", { instance, group: g.id, add, remove }) : grpAsk("api/group", { instance, name, id, members: add }));
        if (!r) return;
        const title = g ? g.name : name;
        if (g) grpSure.delete(`${instance}:${g.id}`);
        if (!g && r.id) state.openGrps.add(`${instance}:${r.id}`);
        snack(r.failed.length ? t(g ? "zhanet.changed_partly" : "zhanet.created_partly", { name: title, names: listOf(r.failed) }) : t(g ? "zhanet.changed" : "zhanet.created", { name: title }), r.failed.length ? 12000 : 4000);
        load();
        return;
      } catch (err) { problem = err.message; snack(t("gedit.failed"), 4000); }
    }
  };
  const grpDelete = async (g) => {
    const body = { instance: g.instance, group: g.id };
    if (!(await confirmDialog({ title: t("zhanet.delete_title", { name: g.name }), ok: t("zhanet.delete"), danger: true, filled: true, html: `<p>${th("gedit.delete_text")}</p>` }))) return;
    try {
      let r = await grpAsk("api/group/delete", body);
      if (r?.can_force) {
        $("#snack").classList.remove("show");
        if (!(await confirmDialog({ title: t("gedit.force_title", { name: g.name }), ok: t("gedit.force_ok"), danger: true, filled: true, html: `${grpProblem(r.error)}<p>${th("gedit.force_text")}</p>` }))) { load(); return; }
        // Any critical device in it was confirmed a moment ago.
        r = await api("api/group/delete", { ...body, force: true, confirm: true });
      }
      if (r) snack(t("zhanet.deleted", { name: g.name }), 4000);
    } catch (err) { snack(err.message, 8000); }
    load();
  };

  // ------------------------------------------------------------ settings
  const grpSelect = (id, label, options, now) => `<label class="wide">${th(label)}<select class="field" id="${id}">${options.map(([v, text]) => `<option value="${v}" ${String(now) === v ? "selected" : ""}>${esc(t(text))}</option>`).join("")}</select></label>`;
  const grpTick = (id, label, hint, on) => `<label class="pick"><input type="checkbox" id="${id}" ${on ? "checked" : ""}><span class="text"><span class="t1">${th(label)}</span><br><span class="t2">${th(hint)}</span></span></label>`;
  const grpSettings = async (g) => {
    const o = g.options || { retain: false, optimistic: true, off_state: "all_members_off", transition: null, qos: null, filtered_attributes: [], ha_shown: true, ha_name: null, description: null };
    let f = { name: g.name, ...o, transition: o.transition ?? "", qos: o.qos ?? "", filtered_attributes: o.filtered_attributes.join(", ") }, problem = "";
    for (;;) {
      const text = (id, label, value, attrs = "") => `<label class="wide">${th(label)}<input class="field" id="${id}" value="${esc(value ?? "")}" autocomplete="off" ${attrs}></label>`;
      const answer = confirmDialog({ title: t("gedit.settings_title", { name: g.name }), ok: t("common.save"), filled: true,
        html: `${grpProblem(problem)}<div class="form">${text("gsName", "zhanet.name", f.name, 'maxlength="120"')}<p class="wide small">${th("gedit.rename_hint")}</p>
          ${text("gsDesc", "gedit.description", f.description, 'maxlength="200"')}${text("gsTrans", "gedit.transition", f.transition, 'type="number" min="0" max="6000" step="0.1"')}
          ${grpSelect("gsOff", "gedit.off_state", [["all_members_off", "gedit.off_all"], ["last_member_state", "gedit.off_last"]], f.off_state)}</div>
          <div class="lo-list">${grpTick("gsOpt", "gedit.optimistic", "gedit.optimistic_hint", f.optimistic)}${grpTick("gsHa", "gedit.ha_shown", "gedit.ha_shown_hint", f.ha_shown)}</div>
          <details class="grp-adv"><summary>${th("gedit.advanced")}</summary><div class="form">${text("gsHaName", "gedit.ha_name", f.ha_name, 'maxlength="120"')}
          ${grpSelect("gsQos", "gedit.qos", [["", "gedit.default"], ["0", "gedit.qos0"], ["1", "gedit.qos1"], ["2", "gedit.qos2"]], f.qos)}${text("gsFilter", "gedit.filtered", f.filtered_attributes)}</div>
          <div class="lo-list">${grpTick("gsRetain", "gedit.retain", "gedit.retain_hint", f.retain)}</div></details>` });
      if (!(await answer)) return;
      const val = (id) => $(`#${id}`).value.trim(), tick = (id) => $(`#${id}`).checked;
      f = { name: val("gsName"), description: val("gsDesc"), transition: val("gsTrans"), off_state: val("gsOff"), optimistic: tick("gsOpt"), retain: tick("gsRetain"), ha_shown: tick("gsHa"), ha_name: val("gsHaName"), qos: val("gsQos"), filtered_attributes: val("gsFilter") };
      const now = { description: f.description || null, transition: f.transition === "" ? null : Number(f.transition), off_state: f.off_state, optimistic: f.optimistic, retain: f.retain, qos: f.qos === "" ? null : Number(f.qos), filtered_attributes: f.filtered_attributes.split(",").map((x) => x.trim()).filter(Boolean) };
      // Only what changed is sent, so Zigbee2MQTT's own defaults stay out of its configuration.
      const options = Object.fromEntries(Object.entries(now).filter(([k, v]) => JSON.stringify(v) !== JSON.stringify(o[k] ?? null)));
      if (f.ha_shown !== o.ha_shown) options.ha_shown = f.ha_shown;
      if (f.ha_shown && (f.ha_name || null) !== (o.ha_name || null)) options.ha_name = f.ha_name || null;
      problem = f.name ? "" : t("zhanet.need_name");
      if (problem) continue;
      if (f.name === g.name && !Object.keys(options).length) return;
      try {
        snack(t("gedit.asking"), 60000);
        const r = await api("api/group/settings", { instance: g.instance, group: g.id, name: f.name, options });
        snack(r.restart ? t("gedit.saved_restart") : t("common.saved"), r.restart ? 12000 : 3000);
        load();
        if (r.restart) askRestart(g.instance);
        return;
      } catch (err) { problem = err.message; snack(t("gedit.failed"), 4000); }
    }
  };

  // ------------------------------------------------------------ brightness, colour and scenes
  // The fields for what to set a group or a scene to. An empty one is left as it is.
  const grpFields = (g, scene) => {
    const c = new Set(g.controls), num = (id, label, min, max, step = 1) => `<label>${th(label)}<input class="field" id="${id}" type="number" min="${min}" max="${max}" step="${step}" autocomplete="off"></label>`;
    const light = c.has("color") || c.has("color_temp");
    return `<div class="form">${scene && c.has("state") ? `<label>${th("gedit.state")}<select class="field" id="gvState"><option value="">${th("gedit.keep")}</option><option value="ON">${th("gedit.on")}</option><option value="OFF">${th("gedit.off")}</option></select></label>` : ""}
      ${c.has("brightness") ? num("gvBri", "gedit.brightness", 1, 100) : ""}${c.has("cover") ? num("gvPos", "gedit.position", 0, 100) : ""}
      ${light ? `<label>${th("gedit.colour")}<select class="field" id="gvCol"><option value="">${th("gedit.keep")}</option>${c.has("color_temp") ? `<option value="temp">${th("gedit.white")}</option>` : ""}${c.has("color") ? `<option value="hex">${th("gedit.a_colour")}</option>` : ""}</select></label>
      <label id="gvTempL" hidden>${th("gedit.kelvin")}<input class="field" id="gvTemp" type="number" min="2000" max="6500" step="100" value="2700"></label><label id="gvHexL" hidden>${th("gedit.pick_colour")}<input class="field" id="gvHex" type="color" value="#ffaa55"></label>` : ""}
      ${c.has("brightness") || light ? num("gvTrans", "gedit.transition", 0, 6000, 0.1) : ""}</div>`;
  };
  const grpValues = () => {
    const val = (id) => $(`#${id}`)?.value ?? "", out = {};
    if (val("gvState")) out.state = val("gvState");
    if (val("gvBri") !== "") out.brightness = Math.max(1, Math.round(Number(val("gvBri")) * 2.54));
    if (val("gvPos") !== "") out.position = Number(val("gvPos"));
    if (val("gvCol") === "temp") out.color_temp = Math.round(1e6 / (Number(val("gvTemp")) || 2700));
    if (val("gvCol") === "hex") out.color = val("gvHex");
    if (val("gvTrans") !== "") out.transition = Number(val("gvTrans"));
    return out;
  };
  $("#confirmDlg").addEventListener("change", (e) => {
    if (/^grDo\d+$/.test(e.target.id)) $(`#grNameL${e.target.id.slice(4)}`).hidden = e.target.value !== "new";
    if (e.target.id === "gvCol") { $("#gvTempL").hidden = e.target.value !== "temp"; $("#gvHexL").hidden = e.target.value !== "hex"; }
    if (e.target.name === "gsc") $("#gscValues").hidden = e.target.value !== "add";
    if (e.target.name === "gsc" && $("#gscWhoL")) $("#gscWhoL").hidden = e.target.value === "rename";
  });
  const grpSend = async (g, values) => {
    const key = `${g.instance}:${g.id}`;
    const r = await grpAsk("api/group/set", { instance: g.instance, group: g.id, values, confirm: grpSure.has(key) }, true);
    if (!r) return;
    if (r.confirmed) grpSure.add(key);
    snack(t(r.unsure ? "gedit.sent_unsure" : "gedit.sent", { name: g.name }), r.unsure ? 6000 : 2600);
  };
  const grpScene = async (b, g) => {
    const s = b.dataset.scene === undefined ? null : g.scenes.find((x) => String(x.id) === b.dataset.scene);
    const list = (await api(`api/groupable?instance=${encodeURIComponent(g.instance)}&group=${encodeURIComponent(g.id)}`)).items.filter((x) => x.member);
    const way = (v, label, on) => `<label class="pick"><input type="radio" name="gsc" value="${v}" ${on ? "checked" : ""}><span class="text"><span class="t1">${th(label)}</span></span></label>`;
    let name = s?.name || "", problem = "";
    for (;;) {
      const answer = confirmDialog({ title: s ? t("gedit.scene_title", { name: s.name }) : t("gedit.scene_new"), ok: t("common.save"), filled: true,
        html: `${grpProblem(problem)}<div class="form"><label class="wide">${th("zhanet.name")}<input class="field" id="gscName" maxlength="64" autocomplete="off" value="${esc(name)}"></label>
          ${s ? "" : `<label class="wide">${th("gedit.scene_number")}<input class="field" id="gscId" type="number" min="0" max="255" autocomplete="off"></label>`}</div>
          <div class="lo-list" role="radiogroup" aria-label="${esc(t("gedit.scene_how"))}">${s ? way("rename", "gedit.scene_rename", true) : ""}${way("store", "gedit.scene_store", !s)}${way("add", "gedit.scene_values", false)}</div>
          <div id="gscValues" hidden><p>${th("gedit.values_text")}</p>${grpFields(g, true)}</div>
          <div class="form" id="gscWhoL" ${s ? "hidden" : ""}><label class="wide">${th("gedit.scene_who")}<select class="field" id="gscWho"><option value="">${th("gedit.everyone")}</option>${list.map((x) => `<option value="${esc(gmKey(x))}">${esc(x.many ? `${x.name} · ${t("bindings.endpoint", { ep: x.label || x.endpoint })}` : x.name)}</option>`).join("")}</select></label></div>` });
      if (!(await answer)) return;
      const action = document.querySelector('#cText input[name="gsc"]:checked').value, [ieee, ep] = $("#gscWho").value.split("/"), number = $("#gscId")?.value ?? "";
      name = $("#gscName").value.trim();
      problem = name ? "" : t("zhanet.need_name");
      if (problem) continue;
      const id = s ? s.id : number === "" ? null : Number(number);
      if (!s && g.scenes.some((x) => x.id === id) && !(await confirmDialog({ title: t("gedit.scene_replace", { n: id }), ok: t("zhanet.guard_ok"), filled: true, html: `<p>${th("gedit.scene_replace_text", { name: esc(g.scenes.find((x) => x.id === id).name) })}</p>` }))) continue;
      if (action === "rename" && name === s.name) return;
      const body = { instance: g.instance, group: g.id, action, id, name, ...(action === "add" ? { values: grpValues() } : {}), ...(ieee && action !== "rename" ? { ieee, endpoint: Number(ep) } : {}) };
      try {
        const r = await grpAsk("api/group/scene", body);
        if (r) snack(r.unsure ? t("gedit.sent_unsure", { name: g.name }) : t("gedit.scene_saved", { name }), r.unsure ? 6000 : 4000);
        load();
        return;
      } catch (err) { problem = err.message; snack(t("gedit.failed"), 4000); }
    }
  };
  const grpSceneDrop = async (b, g, action, title, text, done) => {
    if (!(await confirmDialog({ title, ok: t("zhanet.delete"), danger: true, filled: true, html: `<p>${text}</p>` }))) return;
    await grpBusy(b, async () => {
      const r = await grpAsk("api/group/scene", { instance: g.instance, group: g.id, action, id: action === "remove" ? Number(b.dataset.scene) : null });
      if (r) snack(r.unsure ? t("gedit.sent_unsure", { name: g.name }) : done, 4000);
    });
  };
  const grpAct = (work) => async (b) => {
    const g = grpOf(b);
    if (!g) { snack(t("gedit.gone"), ERR_MS); load(); return; }
    try { await work(b, g); } catch (err) { snack(err.message, 8000); }
  };
  Object.assign(actions, {
    "grp-new": (b) => grpDialog(b.dataset.instance, null),
    "grp-rooms": (b) => groupRooms(b.dataset.instance),
    "grp-ask": (b) => grpBusy(b, async () => { await api("api/group/ask", { instance: b.dataset.instance }); }),
    "grp-mem": groupMemoryFix,
    "grp-watch": grpAct((b, g) => grpBusy(b, async () => { await api("api/group/watch", { instance: g.instance, group: g.id, on: b.dataset.v === "1" }); })),
    "grp-members": grpAct((b, g) => grpDialog(g.instance, g)),
    "grp-delete": grpAct((b, g) => grpDelete(g)),
    "grp-settings": grpAct((b, g) => grpSettings(g)),
    "grp-set": grpAct((b, g) => grpBusy(b, () => grpSend(g, { state: b.dataset.v }))),
    "grp-values": grpAct(async (b, g) => {
      if (!(await confirmDialog({ title: t("gedit.set_title", { name: g.name }), ok: t("gedit.set_ok"), filled: true, html: `<p>${th("gedit.values_text")}</p>${grpFields(g, false)}` }))) return;
      const values = grpValues();
      if (Object.keys(values).some((k) => k !== "transition")) await grpBusy(b, () => grpSend(g, values));
    }),
    "grp-scene": grpAct(grpScene),
    "grp-recall": grpAct((b, g) => grpBusy(b, async () => {
      const r = await grpAsk("api/group/scene", { instance: g.instance, group: g.id, action: "recall", id: Number(b.dataset.scene), confirm: grpSure.has(`${g.instance}:${g.id}`) }, true);
      if (r) snack(t(r.unsure ? "gedit.sent_unsure" : "gedit.sent", { name: g.name }), 2600);
    })),
    "grp-scene-delete": grpAct((b, g) => {
      const name = g.scenes.find((x) => String(x.id) === b.dataset.scene)?.name || "";
      return grpSceneDrop(b, g, "remove", t("zhanet.delete_title", { name }), th("gedit.scene_delete_text"), t("gedit.scene_deleted", { name }));
    }),
    "grp-scenes-clear": grpAct((b, g) => grpSceneDrop(b, g, "remove_all", t("gedit.scenes_clear_title", { name: g.name }), th("gedit.scene_delete_text"), t("gedit.scenes_cleared", { name: g.name }))),
    async "grp-leave-all"(b) {
      const ieee = b.dataset.ieee, name = nameOf(state.byIeee.get(ieee)) || ieee;
      if (!(await confirmDialog({ title: t("gedit.leave_title", { name }), ok: t("gedit.leave_ok"), danger: true, filled: true, html: `<p>${th("gedit.leave_text")}</p>` }))) return;
      await grpBusy(b, async () => { if (await grpAsk("api/group/leave_all", { ieee })) snack(t("gedit.left_all", { name }), 4000); });
    },
  });
