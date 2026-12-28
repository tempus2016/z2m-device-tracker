// Shepherd sidebar script (repairs): adding to a device's repair log, and changing or removing an entry. Loaded on demand (lazy.js).
// Plain scripts with no build step: they share one global scope and index.html loads them in order.
"use strict";
  // ------------------------------------------------------------ repair log: the dialogs
  // The list itself is drawn by repairSection (device.js); the results are worked out by repair_log.py.
  const repairDay = (iso) => { const d = new Date(iso); return isNaN(d) ? todayIso() : `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`; };
  const repairFind = (b) => (state.byIeee.get(b.dataset.ieee)?.repairs || []).find((r) => r.id === b.dataset.id);
  const repairDialog = async (ieee, entry) => {
    const d = state.byIeee.get(ieee);
    if (!d) return;
    let form = { action: entry?.action || "", date: entry ? repairDay(entry.at) : todayIso(), outcome: entry?.outcome || "", note: entry?.note || "" }, problem = "";
    // A refused entry opens again with what was typed and the reason above it.
    for (;;) {
      const option = (v, label, now) => `<option value="${v}" ${v === now ? "selected" : ""}>${label}</option>`;
      const ok = await confirmDialog({ title: t(entry ? "repair.edit" : "repair.add"), ok: t("common.save"), filled: true,
        html: `${problem ? `<div class="alert" style="--a:var(--error)" role="alert">${ic("alert-circle")}<div class="body">${esc(problem)}</div></div>` : ""}<p>${th("repair.dialog_text", { name: esc(nameOf(d) || ieee) })}</p><div class="form">
          <label class="wide">${th("repair.what")}<select class="field" id="rlAction">${entry ? "" : option("", th("repair.choose"), form.action)}${REPAIR_ACTIONS.map((a) => option(a, th(`repair.action.${a}`), form.action)).join("")}</select></label>
          <label class="wide">${th("repair.date")}<input class="field" type="date" id="rlDate" value="${esc(form.date)}" min="2000-01-01" max="${todayIso()}"></label>
          <label class="wide">${th("repair.outcome")}<select class="field" id="rlOutcome">${option("", th("repair.outcome.auto"), form.outcome)}${option("worked", th("repair.outcome.worked"), form.outcome)}${option("failed", th("repair.outcome.failed"), form.outcome)}</select></label>
          <label class="wide">${th("repair.note")}<input class="field" id="rlNote" maxlength="200" autocomplete="off" value="${esc(form.note)}"></label>
          <p class="field-hint">${th("repair.note_private")}</p></div>` });
      if (!ok) return;
      form = { action: $("#rlAction").value, date: $("#rlDate").value, outcome: $("#rlOutcome").value, note: $("#rlNote").value.trim() };
      problem = !form.action ? t("repair.need_action") : form.action === "other" && !form.note ? t("repair.need_note") : !form.date || form.date > todayIso() ? t("repair.need_date") : "";
      if (problem) continue;
      try { await api("api/repairs", { ieee, entry: { ...form, outcome: form.outcome || null, ...(entry ? { id: entry.id } : {}) } }); snack(t("common.saved")); await load(); return; }
      catch (err) { problem = err.message; }
    }
  };
  Object.assign(actions, {
    "repair-add"(b) { return repairDialog(b.dataset.ieee, null); },
    "repair-edit"(b) { const entry = repairFind(b); return entry && repairDialog(b.dataset.ieee, entry); },
    async "repair-remove"(b) {
      const entry = repairFind(b);
      if (!entry) return;
      const text = `${th("repair.remove_text", { what: esc(repairName(entry)), date: esc(fmtDate(entry.at, false)) })}${entry.action === "battery" ? ` ${th("repair.remove_battery")}` : ""}`;
      if (!(await confirmDialog({ title: t("repair.remove_title"), ok: t("common.remove"), danger: true, html: `<p>${text}</p>` }))) return;
      try { await api("api/repairs/remove", { ieee: b.dataset.ieee, id: entry.id }); snack(t("repair.removed")); } catch (err) { snack(err.message, 5000); }
      await load();
    },
  });
