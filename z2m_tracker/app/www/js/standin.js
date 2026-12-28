// Shepherd sidebar script (standin): giving a sensor a stand-in, and ending the pair. Loaded on demand (lazy.js).
// Plain scripts with no build step: they share one global scope and index.html loads them in order.
"use strict";
  // ------------------------------------------------------------ stand-ins: the dialogs
  // The card is drawn by standInCard (device.js); stand_in.py holds the rules for who can stand in for whom.
  const standInOptions = (reading) => {
    const near = reading.devices.filter((x) => x.near), far = reading.devices.filter((x) => !x.near);
    const twice = (x) => reading.devices.filter((o) => o.ieee === x.ieee).length > 1;
    const option = (x) => `<option value="${esc(x.ieee)}|${esc(x.key)}">${esc([x.name, twice(x) ? readingName(x.key) : "", x.near ? "" : x.area].filter(Boolean).join(" · "))}</option>`;
    const group = (label, list) => (list.length ? `<optgroup label="${esc(label)}">${list.map(option).join("")}</optgroup>` : "");
    return `<option value="">${th("standin.choose")}</option>${near.length ? group(t("standin.same_area"), near) + group(t("standin.elsewhere"), far) : far.map(option).join("")}`;
  };
  const standInDialog = async (ieee) => {
    const d = state.byIeee.get(ieee);
    if (!d) return;
    let choices;
    try { choices = await api(`api/stand_in?ieee=${encodeURIComponent(ieee)}`); } catch (err) { snack(err.message, 5000); return; }
    const readings = choices.readings.filter((r) => r.devices.length);
    if (!readings.length) { snack(t(choices.readings.length ? "standin.no_match" : "standin.all_taken"), 5000); return; }
    const nameFor = (r) => `${nameOf(d) || ieee} ${readingName(r.key).toLowerCase()}`;
    let form = { key: readings[0].key, other: "", name: nameFor(readings[0]) }, problem = "";
    // A refused choice opens again with what was picked and the reason above it.
    for (;;) {
      const now = readings.find((r) => r.key === form.key);
      const answer = confirmDialog({ title: t("standin.add"), ok: t("common.save"), filled: true,
        html: `${problem ? `<div class="alert" style="--a:var(--error)" role="alert">${ic("alert-circle")}<div class="body">${esc(problem)}</div></div>` : ""}<p>${th("standin.dialog_text", { name: esc(nameOf(d) || ieee) })}</p>${choices.entities ? "" : `<p>${th("standin.entities_off")}</p>`}<div class="form">
          <label class="wide">${th("standin.reading")}<select class="field" id="siKey">${readings.map((r) => `<option value="${esc(r.key)}" ${r.key === form.key ? "selected" : ""}>${esc(readingName(r.key))}</option>`).join("")}</select></label>
          <label class="wide">${th("standin.device")}<select class="field" id="siOther">${standInOptions(now)}</select></label>
          <label class="wide">${th("standin.name")}<input class="field" id="siName" maxlength="80" autocomplete="off" value="${esc(form.name)}"></label></div>` });
      $("#siOther").value = form.other;
      $("#siKey").addEventListener("change", (e) => {
        const r = readings.find((x) => x.key === e.target.value), name = $("#siName");
        // A name that was typed stays.
        if (readings.some((x) => nameFor(x) === name.value)) name.value = nameFor(r);
        $("#siOther").innerHTML = standInOptions(r);
      });
      if (!(await answer)) return;
      form = { key: $("#siKey").value, other: $("#siOther").value, name: $("#siName").value.trim() };
      problem = !form.other ? t("standin.need_device") : !form.name ? t("standin.need_name") : "";
      if (problem) continue;
      const [other, other_key] = form.other.split("|");
      try { await api("api/stand_in", { ieee, key: form.key, other, other_key, name: form.name }); snack(t("standin.added"), 5000); await load(); return; }
      catch (err) { problem = err.message; }
    }
  };
  Object.assign(actions, {
    "standin-add"(b) { return standInDialog(b.dataset.ieee); },
    async "standin-remove"(b) {
      const pair = (state.byIeee.get(b.dataset.ieee)?.stand_ins || []).find((p) => p.id === b.dataset.id);
      if (!pair) return;
      if (!(await confirmDialog({ title: t("standin.remove_title"), ok: t("common.remove"), danger: true, html: `<p>${th("standin.remove_text", { name: esc(pair.name) })}</p>` }))) return;
      try { await api("api/stand_in/remove", { ieee: b.dataset.ieee, id: pair.id }); snack(t("standin.removed")); } catch (err) { snack(err.message, 5000); }
      await load();
    },
  });
