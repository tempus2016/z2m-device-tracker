// Shepherd sidebar script (znews): what a newer Zigbee2MQTT changes for the devices in this home (z2m_releases.py). Loaded on demand (lazy.js).
// Plain scripts with no build step: they share one global scope and index.html loads them in order.
"use strict";
  // The lines are Zigbee2MQTT's own release notes, in English.
  const newsLine = (i) => `<li><span translate="no">${esc(i.text).replace(/`([^`]+)`/g, "<code>$1</code>")}</span> <small class="muted">${i.url ? `<a href="${esc(i.url)}" target="_blank" rel="noopener" aria-label="${esc(t("znews.source", { version: i.version }))}">${esc(i.version)}</a>` : esc(i.version)}</small></li>`;
  const newsList = (items) => `<ul class="znews">${items.map(newsLine).join("")}</ul>`;
  const zaNews = async (b) => {
    const { net, last } = b.dataset;
    b.disabled = true; b.classList.add("busy");
    let r;
    try { r = await api(`api/z2m/news?instance=${encodeURIComponent(net)}${last ? "&last=1" : ""}`); } catch (err) { snack(err.message, ERR_MS); }
    b.disabled = false; b.classList.remove("busy");
    if (!r) return;
    const links = r.newer.map((v) => `<a href="${esc(v.url)}" target="_blank" rel="noopener">${esc(v.version)}</a>`).join(", ");
    const who = (m) => { const names = m.devices.map((d) => d.name); return names.length > 4 ? t("znews.and_more", { names: names.slice(0, 3).join(", "), n: names.length - 3 }) : listOf(names); };
    const html = !r.newer.length ? `<p>${th("znews.latest", { version: esc(r.version) })}</p>`
      : `<p>${r.updated ? th("znews.intro_last", { from: esc(r.updated.from), to: esc(r.updated.to), date: esc(fmtDate(r.updated.at, false)) }) : th("znews.intro", { version: esc(r.version), latest: esc(r.latest) })}</p>
        ${r.notes.length ? `<div class="sub-h">${th("znews.notes")}</div>${newsList(r.notes)}` : ""}
        ${r.own_code.length ? `<div class="alert" style="--a:var(--warning)">${ic("webhook")}<div class="body">${th("znews.own_code", { names: esc(listOf(r.own_code)) })}</div></div>` : ""}
        <div class="sub-h">${th("znews.devices")}</div>
        ${r.models.length ? r.models.map((m) => `<div class="znews-m"><b>${esc(`${m.vendor} ${m.model}`.trim())}</b><small class="muted">${esc(who(m))}</small>${newsList(m.lines)}</div>`).join("") : `<p class="muted">${th("znews.no_devices")}</p>`}
        ${r.adapter.length ? `<div class="sub-h">${th("znews.adapter")}</div>${newsList(r.adapter)}` : ""}
        <p class="muted small">${th("znews.other", { n: r.other })} ${th("znews.all_notes", { links })}${r.older ? ` ${th("znews.older")}` : ""}</p>`;
    await confirmDialog({ title: t(r.updated ? "znews.title_last" : "znews.title"), ok: t("common.close"), filled: true, info: true, html });
  };
  Object.assign(actions, { "za-news": zaNews });
