// Shepherd sidebar script (zoptions): a device's options in Zigbee2MQTT, its real reporting settings and clearing its bindings. Loaded on demand (lazy.js).
// Plain scripts with no build step: they share one global scope and index.html loads them in order.
"use strict";
  // ------------------------------------------------------------ options
  // The app lists every option with what it can be (tracker_device_options.py). Nothing typed means: as Zigbee2MQTT
  // does it by default. Only what changed is sent.
  const ZO_FIRST = new Set(["availability", "debounce", "throttle", "retain", "optimistic", "description"]);
  const zoName = (o) => (o.own ? setName(o.key) : t(`zopt.${o.key}`));
  const zoSelect = (id, rows, cur) => `<select class="field" id="${id}">${rows.map(([v, label]) => `<option value="${esc(v)}" ${v === cur ? "selected" : ""}>${esc(label)}</option>`).join("")}</select>`;
  // A choice's value in the list is its place in o.values, so a number never comes back as text.
  const zoField = (o, id, v) => {
    const none = ["", t("zopt.default")];
    if (o.type === "availability") return `${zoSelect(id, [none, ["off", t("zopt.never")], ["min", t("zopt.minutes")]], v.pick)}<input class="field" id="${id}n" type="number" min="1" max="43200" step="1" value="${esc(v.min)}" aria-label="${esc(t("zopt.minutes"))}" ${v.pick === "min" ? "" : "hidden"}>`;
    if (o.type === "binary" && !o.values) return zoSelect(id, [none, ["true", t("settings.on")], ["false", t("settings.off")]], v);
    if (o.values) return zoSelect(id, [none, ...o.values.map((x, n) => [String(n), setValue(x)])], v);
    if (o.type === "numeric") return `<input class="field" id="${id}" type="number" step="${o.step || "any"}" ${o.min != null ? `min="${esc(o.min)}"` : ""} ${o.max != null ? `max="${esc(o.max)}"` : ""} value="${esc(v)}" placeholder="${esc(t("zopt.default"))}">`;
    return `<input class="field" id="${id}" type="text" maxlength="${o.type === "list" ? 1000 : 200}" value="${esc(v)}" autocomplete="off">`;
  };
  const zoFill = (o) => {
    if (o.type === "availability") return { pick: o.value === false ? "off" : o.value == null ? "" : "min", min: o.value || "" };
    if (o.value == null) return "";
    if (o.values) { const n = o.values.indexOf(o.value); return n < 0 ? "" : String(n); }
    return o.type === "list" ? o.value.join(", ") : String(o.value);
  };
  const zoRead = (o, id) => {
    const v = $(`#${id}`).value.trim();
    return o.type === "availability" ? { pick: v, min: $(`#${id}n`).value.trim() } : v;
  };
  const zoValue = (o, v) => {
    if (o.type === "availability") return v.pick === "off" ? false : v.pick === "min" && v.min ? Number(v.min) : null;
    if (v === "") return null;
    if (o.values) return o.values[Number(v)];
    return o.type === "binary" ? v === "true" : o.type === "numeric" ? Number(v) : o.type === "list" ? v.split(",").map((x) => x.trim()).filter(Boolean) : v;
  };
  const zoOptions = async (ieee) => {
    const d = state.byIeee.get(ieee), name = nameOf(d) || ieee;
    let list;
    try { list = (await api("api/device/options", { ieee })).options; } catch (err) { snack(err.message, ERR_MS); return; }
    const before = list.map(zoFill), own = list.filter((o) => o.own).length;
    let now = before, problem = "";
    const row = (o, i) => {
      const hint = o.own ? o.help : t(`zopt.${o.key}_hint`);
      return `<label class="wide"><span class="zo-name"${o.own ? ' translate="no"' : ""}>${esc(zoName(o))}${o.unit ? ` (${esc(o.unit)})` : ""}</span>${zoField(o, `zo${i}`, now[i])}${hint ? `<span class="zo-hint"${o.own ? ' translate="no"' : ""}>${esc(hint)}</span>` : ""}</label>`;
    };
    for (;;) {
      const answer = confirmDialog({ title: t("zopt.title", { name }), ok: t("common.save"), filled: true,
        html: `${problem ? `<div class="alert" style="--a:var(--error)" role="alert">${ic("alert-circle")}<div class="body">${esc(problem)}</div></div>` : ""}<p>${th("zopt.intro")}</p>
          ${own ? `<div class="sub-h">${th("zopt.own")}</div><div class="form">${list.map((o, i) => (o.own ? row(o, i) : "")).join("")}</div>` : ""}
          <div class="sub-h">${th("zopt.common")}</div><div class="form">${list.map((o, i) => (!o.own && ZO_FIRST.has(o.key) ? row(o, i) : "")).join("")}</div>
          <details class="grp-adv"${list.some((o) => !o.own && !ZO_FIRST.has(o.key) && o.value != null) ? " open" : ""}><summary>${th("gedit.advanced")}</summary><div class="form">${list.map((o, i) => (!o.own && !ZO_FIRST.has(o.key) ? row(o, i) : "")).join("")}</div></details>` });
      // The list is long: start at its top, not at the Save button the dialog puts the focus on.
      const head = $("#cTitle"); head.tabIndex = -1; head.focus(); $("#confirmDlg").scrollTop = 0;
      list.forEach((o, i) => { if (o.type === "availability") $(`#zo${i}`).addEventListener("change", (e) => { $(`#zo${i}n`).hidden = e.target.value !== "min"; }); });
      if (!(await answer)) return;
      // A number field with something in it that is no number reads as empty: that isn't "back to the default".
      const bad = list.find((o, i) => $(`#zo${i}${o.type === "availability" ? "n" : ""}`).validity?.valid === false && !$(`#zo${i}${o.type === "availability" ? "n" : ""}`).hidden);
      now = list.map((o, i) => zoRead(o, `zo${i}`));
      const unset = list.find((o, i) => o.type === "availability" && now[i].pick === "min" && !now[i].min);
      problem = bad || unset ? t("zopt.bad", { name: zoName(bad || unset) }) : "";
      if (problem) continue;
      const options = Object.fromEntries(list.flatMap((o, i) => (JSON.stringify(now[i]) === JSON.stringify(before[i]) ? [] : [[o.key, zoValue(o, now[i])]])));
      if (!Object.keys(options).length) return;
      try {
        snack(t("gedit.asking"), 30000);
        const r = await api("api/device/options", { ieee, options });
        snack(t(r.restart_required ? "zopt.saved_restart" : "common.saved"), r.restart_required ? 6000 : 3000);
        setTimeout(load, 1500);
        if (r.restart_required) askRestart(d.instance);
        return;
      } catch (err) { problem = err.message; snack(t("gedit.failed"), 4000); }
    }
  };

  // ------------------------------------------------------------ reporting, as the device has it
  const zoReporting = async (b) => {
    const ieee = b.dataset.ieee, d = state.byIeee.get(ieee), name = nameOf(d) || ieee;
    const known = new Map((d.reporting_audit?.items || []).map((r) => [`${r.ep}|${r.cluster}|${r.attribute}`, r]));
    b.disabled = true; b.classList.add("busy");
    snack(t(isBattery(d) ? "zrep.asking_battery" : "zrep.asking", { name }), 120000);
    let r = null;
    try { r = await api("api/device/reporting/read", { ieee }); } catch (err) { snack(err.message, 8000); }
    b.disabled = false; b.classList.remove("busy");
    if (!r) return;
    const missed = r.failed.length ? ` ${t("zrep.missed", { n: r.failed.length })}` : "";
    load();
    if (!r.changed.length) { snack(t("zrep.same", { n: r.checked }) + missed, 6000); return; }
    snack(t("zrep.differs", { n: r.changed.length }) + missed, 4000);
    const row = (x) => { const k = known.get(`${x.ep}|${x.cluster}|${x.attribute}`) || x; return `<li><b>${esc(rptName(k))}</b><br>${th("zrep.was", { values: esc(rptWords(k, x.was)) })}<br>${x.now ? th("zrep.now", { values: esc(rptWords(k, x.now)) }) : th("zrep.gone")}</li>`; };
    const again = await confirmDialog({ title: t("zrep.title", { name }), ok: t("common.reconfigure"), filled: true, html: `<p>${th("zrep.text")}</p><ul class="ds-list">${r.changed.map(row).join("")}</ul><p>${th("zrep.fix")}</p>` });
    if (again) actions.reconfigure({ dataset: { ieee }, classList: b.classList });
  };

  // ------------------------------------------------------------ bindings
  const zoUnbindAll = async (b) => {
    const ieee = b.dataset.ieee, d = state.byIeee.get(ieee), name = nameOf(d) || ieee;
    const ok = await confirmDialog({ title: t("zbinds.title", { name }), ok: t("zbinds.ok"), danger: true,
      html: `<p>${th("zbinds.text")}</p>${isBattery(d) ? `<div class="alert" style="--a:var(--warning)">${ic("alert")}<div class="body">${th("zbinds.battery")}</div></div>` : ""}
        <div class="lo-list"><label class="pick"><input type="checkbox" id="zoAgain" checked><span class="text"><span class="t1">${th("zbinds.again")}</span><br><span class="t2">${th("zbinds.again_hint")}</span></span></label></div>` });
    if (!ok) return;
    b.disabled = true;
    snack(t("zbinds.asking", { name }), 90000);
    try {
      const r = await api("api/device/binds/clear", { ieee, reconfigure: $("#zoAgain").checked });
      snack(r.reconfigured === false ? t("zbinds.not_again", { error: /[.!?。]$/.test(r.error || "") ? r.error : `${r.error}.` }) : t("zbinds.done"), r.reconfigured === false ? 10000 : 4000);
    } catch (err) { snack(err.message, ERR_MS); }
    b.disabled = false; load();
  };
  Object.assign(actions, { "za-options": (b) => zoOptions(b.dataset.ieee), "za-reporting": zoReporting, "za-unbind-all": zoUnbindAll });
