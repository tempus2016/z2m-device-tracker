// Shepherd sidebar script (photo): adding, changing, removing and enlarging the photo of where a device is. Loaded on demand (lazy.js).
// Plain scripts with no build step: they share one global scope and index.html loads them in order.
"use strict";
  // ------------------------------------------------------------ photo: the dialogs
  // The card and the thumbnails are drawn by device.js. The picture is drawn again on a canvas here, which makes
  // it small and leaves out the position and everything else the camera wrote. The app (device_photo.py) takes
  // nothing for granted and cleans the file once more.
  const PHOTO_SIDE = 1280, PHOTO_BYTES = 1000000;
  // The dialog that is open: { url: the new picture as a data URL or null, caption }.
  let PHOTO = null;
  const photoFit = (w, h) => { const k = Math.min(1, PHOTO_SIDE / Math.max(w, h)); return [Math.max(1, Math.round(w * k)), Math.max(1, Math.round(h * k))]; };
  const photoBytes = (url) => Math.floor((url.length - url.indexOf(",") - 1) * 3 / 4);
  const photoShrink = async (file) => {
    let bmp;
    try { bmp = await createImageBitmap(file); } catch (err) { throw new Error(t("photo.err_read")); }
    const canvas = document.createElement("canvas"), ctx = canvas.getContext("2d");
    [canvas.width, canvas.height] = photoFit(bmp.width, bmp.height);
    // A see-through picture gets a white ground: JPEG has no transparency.
    ctx.fillStyle = "#fff"; ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.imageSmoothingQuality = "high";
    ctx.drawImage(bmp, 0, 0, canvas.width, canvas.height);
    bmp.close();
    for (const quality of [0.82, 0.65, 0.45]) {
      const url = canvas.toDataURL("image/jpeg", quality);
      if (url.startsWith("data:image/jpeg;base64,") && photoBytes(url) <= PHOTO_BYTES) return url;
    }
    throw new Error(t("photo.err_read"));
  };
  const photoPreview = (d, say = "") => {
    const box = $("#phPreview"), src = PHOTO.url || (d.photo ? photoSrc(d) : "");
    box.innerHTML = src ? `<img src="${esc(src)}" alt="${esc(t(PHOTO.url ? "photo.preview" : "photo.alt", { name: nameOf(d) || d.ieee }))}">` : "";
    $("#phSay").textContent = say;
    $("#cOk").disabled = !src;
  };
  const photoPicked = async (input) => {
    const file = input.files?.[0], form = PHOTO, d = state.byIeee.get(form?.ieee);
    if (!file || !d) return;
    $("#cOk").disabled = true;
    $("#phSay").textContent = t("photo.preparing");
    let say = "";
    try { form.url = await photoShrink(file); } catch (err) { say = err.message; }
    if (PHOTO !== form || !$("#phPreview")) return;
    // The same file can be picked again.
    input.value = "";
    photoPreview(d, say);
  };
  const photoDialog = async (ieee) => {
    const d = state.byIeee.get(ieee);
    if (!d || $("#confirmDlg").open) return;
    const form = { ieee, url: null, caption: d.photo?.caption || "" };
    let problem = "";
    // A refused photo opens again with what was picked and the reason above it.
    for (;;) {
      const answer = confirmDialog({ title: t(d.photo ? "photo.edit" : "photo.add"), ok: t("common.save"), filled: true,
        html: `${problem ? `<div class="alert" style="--a:var(--error)" role="alert">${ic("alert-circle")}<div class="body">${esc(problem)}</div></div>` : ""}<p>${th("photo.dialog_text", { name: esc(nameOf(d) || ieee) })}</p>
          <div class="ph-preview" id="phPreview"></div>
          <div class="ph-pick"><button type="button" class="btn outlined ph-cam" data-act="photo-take">${th("photo.take")}</button><button type="button" class="btn outlined" data-act="photo-choose">${th("photo.choose")}</button></div>
          <input type="file" id="phCam" accept="image/*" capture="environment" aria-label="${esc(t("photo.take"))}" hidden><input type="file" id="phFile" accept="image/*" aria-label="${esc(t("photo.choose"))}" hidden>
          <p class="ph-say" id="phSay" role="status"></p>
          <label>${th("photo.caption")}<input class="field" id="phCaption" maxlength="120" autocomplete="off" placeholder="${esc(t("photo.caption_placeholder"))}" value="${esc(form.caption)}"></label>
          <p class="field-hint">${th("photo.private")}</p>` });
      PHOTO = form;
      photoPreview(d);
      // Save, which gets the focus otherwise, is off until there is a photo.
      if ($("#cOk").disabled) $('[data-act="photo-choose"]').focus();
      const ok = await answer;
      PHOTO = null;
      if (!ok) return;
      form.caption = $("#phCaption").value.trim();
      try {
        if (form.url) await api("api/photo", { ieee, data: form.url.split(",", 2)[1], caption: form.caption });
        else if (form.caption !== d.photo?.caption) await api("api/photo/caption", { ieee, caption: form.caption });
        snack(t("common.saved"));
        await load();
        return;
      } catch (err) { problem = err.message; }
    }
  };
  $("#confirmDlg").addEventListener("change", (e) => { if (PHOTO && ["phCam", "phFile"].includes(e.target.id)) photoPicked(e.target); });
  // Enter in the caption would press the form's first button, Cancel, and the photo would be gone.
  $("#confirmDlg").addEventListener("keydown", (e) => { if (PHOTO && e.key === "Enter" && e.target.id === "phCaption") { e.preventDefault(); if (!$("#cOk").disabled) $("#cOk").click(); } });
  $("#photoDlg").addEventListener("click", (e) => { if (e.target.id === "photoDlg") e.target.close(); });
  Object.assign(actions, {
    "photo-edit"(b) { return photoDialog(b.dataset.ieee); },
    "photo-take"() { $("#phCam").click(); },
    "photo-choose"() { $("#phFile").click(); },
    "photo-view"(b) {
      const d = state.byIeee.get(b.dataset.ieee), dlg = $("#photoDlg");
      if (!d?.photo || dlg.open) return;
      dlg.innerHTML = `
        <div class="more-head"><button class="icon-btn" data-act="photo-close" aria-label="${esc(t("common.close"))}">${ic("close")}</button><div class="titles"><h2 id="phTitle">${th("photo.title")}</h2><div class="sub">${esc([nameOf(d) || d.ieee, d.area].filter(Boolean).join(" · "))}</div></div></div>
        <div class="more-body ph-full"><img src="${esc(photoSrc(d))}" alt="${esc(photoAlt(d))}" width="${Number(d.photo.w)}" height="${Number(d.photo.h)}">${d.photo.caption ? `<p>${esc(d.photo.caption)}</p>` : ""}</div>
        <div class="rep-foot"><button class="btn filled" data-act="photo-close">${th("common.close")}</button></div>`;
      dlg.showModal();
    },
    "photo-close"() { $("#photoDlg").close(); },
    async "photo-remove"(b) {
      const { ieee } = b.dataset, d = state.byIeee.get(ieee);
      if (!d?.photo) return;
      if (!(await confirmDialog({ title: t("photo.remove_title"), ok: t("common.remove"), danger: true, html: `<p>${th("photo.remove_text", { name: esc(nameOf(d) || ieee) })}</p>` }))) return;
      try { await api("api/photo/remove", { ieee }); snack(t("photo.removed")); } catch (err) { snack(err.message, ERR_MS); }
      await load();
    },
  });
