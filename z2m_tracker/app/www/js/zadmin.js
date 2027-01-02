// Shepherd sidebar script (zadmin): removing a device, interviewing it again and restarting Zigbee2MQTT. Loaded on demand (lazy.js).
// Plain scripts with no build step: they share one global scope and index.html loads them in order.
"use strict";
  const zaTick = (id, label, hint) => `<label class="pick"><input type="checkbox" id="${id}"><span class="text"><span class="t1">${th(label)}</span><br><span class="t2">${th(hint)}</span></span></label>`;
  const zaAlert = (icon, color, html) => `<div class="alert" style="--a:var(--${color})">${ic(icon)}<div class="body">${html}</div></div>`;
  // Devices whose route runs through this one at the last scan: they have to find another way.
  const zaThrough = (d) => state.data.devices.filter((x) => x.status === "active" && x.routing?.parent?.ieee === d.ieee);
  const zaRemove = async (ieee) => {
    const d = state.byIeee.get(ieee), name = nameOf(d) || ieee, n = d ? zaThrough(d).length : 0;
    const ok = await confirmDialog({ title: t("gone.title", { name }), ok: t("common.remove"), danger: true,
      html: `<p>${th("gone.text")}</p>${n ? zaAlert("router-wireless", "warning", th("zadmin.through", { n })) : ""}
        <div class="lo-list">${zaTick("zaKeep", "zadmin.keep", "zadmin.keep_hint")}${zaTick("zaBlock", "zadmin.block", "zadmin.block_hint")}${expertOn(d) ? zaTick("zaCache", "zadmin.cache", "zadmin.cache_hint") : ""}</div>` });
    if (!ok) return;
    const tick = (id) => $(`#${id}`)?.checked === true;
    const body = { ieee, keep_config: tick("zaKeep"), block: tick("zaBlock"), clear_cache: tick("zaCache") };
    try {
      snack(t("zadmin.removing", { name }), 60000);
      let r = await api("api/device/remove", body);
      if (r.can_force) {
        snack(t("zadmin.no_answer", { name }), 4000);
        const force = await confirmDialog({ title: t("zadmin.force_title", { name }), ok: t("zadmin.force"), danger: true,
          html: `<p>${esc(r.error)}</p><p>${th("zadmin.force_text")}</p>` });
        if (!force) return;
        snack(t("zadmin.removing", { name }), 60000);
        r = await api("api/device/remove", { ...body, force: true });
      }
      snack(t("gone.done"), 4000);
    } catch (err) { snack(err.message, ERR_MS); }
    load();
  };
  const zaUnblock = async (b) => {
    b.disabled = true;
    try {
      const r = await api("api/device/unblock", { ieee: b.dataset.ieee });
      snack(t(r.restart_required ? "zadmin.unblocked_restart" : "zadmin.unblocked"), 6000);
      setTimeout(load, 1500);
    } catch (err) { b.disabled = false; snack(err.message, ERR_MS); }
  };
  const zaInterview = async (b) => {
    const ieee = b.dataset.ieee, d = state.byIeee.get(ieee), name = nameOf(d) || ieee;
    const ok = await confirmDialog({ title: t("zadmin.interview_title", { name }), ok: t("zadmin.interview"), filled: true,
      html: `<p>${th("zadmin.interview_text")}</p>${statusOf(d) === "offline" ? zaAlert("wifi-off", "error", th("reconfigure.offline", { when: esc(relTime(d.last_seen, true)) })) : ""}${d && isBattery(d) ? zaAlert("alert", "warning", th("zadmin.interview_battery")) : ""}` });
    if (!ok) return;
    b.disabled = true; b.classList.add("busy");
    snack(t("zadmin.interviewing", { name }), 120000);
    try { await api("api/device/interview", { ieee }); snack(t("zadmin.interviewed", { name }), 4000); }
    catch (err) { snack(t("zadmin.interview_failed", { error: err.message }), 8000); }
    b.disabled = false; b.classList.remove("busy"); load();
  };
  const zaRestart = async (net) => {
    const ok = await confirmDialog({ title: t("zadmin.restart_title"), ok: t("zadmin.restart"), filled: true,
      html: `<p>${th("zadmin.restart_text", { network: esc(netLabel(net)) })}</p>` });
    if (!ok) return;
    try { snack(t("zadmin.restart_asking"), 30000); await api("api/z2m/restart", { instance: net }); snack(t("zadmin.restarting"), 6000); }
    catch (err) { snack(err.message, ERR_MS); }
    for (const s of [5, 20, 60]) setTimeout(load, s * 1000);
  };
  Object.assign(actions, {
    "za-remove": (b) => zaRemove(b.dataset.ieee),
    "za-unblock": zaUnblock,
    "za-interview": zaInterview,
    "za-restart": (b) => zaRestart(b.dataset.net),
  });
