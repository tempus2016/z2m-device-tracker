// /config/custom_components/z2m_tracker/www/z2m-tracker-cards.js
// Battery, health, network, single-device, mesh score, incidents, batteries due and floor plan cards for the
// Shepherd app. All of them read the same z2m_tracker/subscribe websocket data, fetched once and shared.
(() => {
  const IEEE_RE = /^0x[0-9a-f]{16}$/i;
  const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
  // Panel links stay inside Home Assistant: only a local path ("/app/...") is used, never a javascript: or outside URL.
  const localPath = (v) => (typeof v === "string" && /^\/(?![\/\\])/.test(v) ? v : "");
  const nameOf = (d) => {
    if (d.friendly_name && !IEEE_RE.test(d.friendly_name)) return d.friendly_name;
    const named = (d.names || []).filter((n) => n.name && !IEEE_RE.test(n.name));
    return named.length ? named[named.length - 1].name : d.ha_name || d.ieee;
  };
  const isNum = (v) => typeof v === "number" && Number.isFinite(v);
  const I18N = () => window.Z2MTrackerI18n;
  const T = (key, vars, fallback) => I18N()?.t(key, vars, fallback) ?? fallback ?? key;
  const netLabel = (bt) => I18N()?.netLabel(bt) ?? String(bt);
  const VIA_HA = new Set(["matter", "wifi", "zwave", "bluetooth", "hue", "deconz", "picked"]);
  const KIND_ICON = { offline: "mdi:wifi-off", silent: "mdi:wifi-off", late: "mdi:timer-sand", frozen: "mdi:thermometer-alert", stuck_measurement: "mdi:meter-electric", weak_signal: "mdi:signal-cellular-1", signal_drop: "mdi:signal-cellular-2", battery_low: "mdi:battery-alert-variant-outline", battery_soon: "mdi:battery-clock-outline", update: "mdi:chip", unidentified: "mdi:help-circle-outline", replacement: "mdi:link-variant", router_filling: "mdi:sitemap", router_hopping: "mdi:swap-horizontal", slow_router: "mdi:router-wireless", maintenance_due: "mdi:wrench-clock", slow_commands: "mdi:timer-sand", missed_commands: "mdi:gesture-tap-button", reporting_config: "mdi:tune", naming: "mdi:rename", community_avoid: "mdi:thumb-down-outline" };
  const C_BAD = "var(--error-color, #db4437)";
  const C_WARN = "var(--warning-color, #ffa600)";
  const C_OK = "var(--success-color, #43a047)";

  // "Today 03:00", "Yesterday 14:10", "3 days ago"
  const when = (iso, lang) => {
    if (!iso) return null;
    const t = new Date(iso);
    if (Number.isNaN(t.getTime())) return null;
    const now = new Date();
    const day = (d) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
    const days = Math.round((day(now) - day(t)) / 86400000);
    const time = t.toLocaleTimeString(lang || undefined, { hour: "2-digit", minute: "2-digit" });
    if (days <= 0) return T("card.network.today", { time });
    if (days === 1) return T("card.network.yesterday", { time });
    if (days < 30) return T("card.network.days_ago", { n: days });
    return t.toLocaleDateString(lang || undefined, { day: "numeric", month: "short", year: "numeric" });
  };
  const ageDays = (iso) => {
    const t = iso ? new Date(iso).getTime() : NaN;
    return Number.isNaN(t) ? null : (Date.now() - t) / 86400000;
  };

  // ------------------------------------------------------------ shared data

  const STORE = { hass: null, data: null, error: null, cards: new Set(), unsub: null, timer: null, loading: null };
  // What a z2m_tracker/subscribe event (view "cards") makes of the data so far: the first one
  // carries everything ("full"), later ones only the devices that changed or went and the other changed parts.
  const merged = (data, msg) => {
    if (msg.full) return msg.full;
    if (!data) return data;
    const gone = new Set(msg.removed || []);
    const fresh = new Map((msg.devices || []).map((d) => [d.ieee, d]));
    const devices = data.devices.filter((d) => !gone.has(d.ieee)).map((d) => { const n = fresh.get(d.ieee); fresh.delete(d.ieee); return n || d; });
    return { ...data, ...(msg.rest || {}), devices: [...devices, ...fresh.values()] };
  };
  const notify = () => STORE.cards.forEach((c) => c._render());
  const apply = (msg) => {
    if (msg.error) { if (!STORE.data) STORE.error = msg.error; }
    else { STORE.data = merged(STORE.data, msg); STORE.error = null; }
    notify();
  };
  // Only when live updates can't be had (an integration from before them, still running after an
  // update until Home Assistant restarts): fetch everything, and again every minute.
  const poll = () => { load(); if (!STORE.timer) STORE.timer = setInterval(load, 60000); };
  const load = () => {
    if (!STORE.hass) return Promise.resolve();
    if (STORE.loading) return STORE.loading;
    STORE.loading = STORE.hass
      .callWS({ type: "z2m_tracker/devices" })
      .then((data) => { STORE.data = data; STORE.error = null; })
      .catch((err) => { STORE.error = err?.message || T("card.unreachable"); })
      .finally(() => { STORE.loading = null; notify(); });
    return STORE.loading;
  };
  const attach = (card, hass) => {
    const first = !STORE.hass;
    STORE.hass = hass;
    STORE.cards.add(card);
    if (STORE.unsub) return;
    if (!hass.connection) { if (first) poll(); return; }
    // The data comes with the subscription and stays current through it: no fetch, no timer.
    STORE.unsub = hass.connection.subscribeMessage(apply, { type: "z2m_tracker/subscribe", view: "cards" }).catch(() => { poll(); return null; });
  };
  const detach = (card) => {
    STORE.cards.delete(card);
    if (STORE.cards.size) return;
    clearInterval(STORE.timer); STORE.timer = null;
    if (STORE.unsub) { STORE.unsub.then((fn) => fn && fn()).catch(() => {}); STORE.unsub = null; }
  };

  // The editors are in their own file, fetched the first time a card is edited: a dashboard
  // that is only looked at never loads them. The version keeps the two files from the same release.
  let editors = null;
  const editor = (type) => {
    editors = editors || import(`/z2m_tracker/z2m-tracker-cards-editor.js?v=${encodeURIComponent(STORE.data?.version || "")}`).catch((err) => { editors = null; throw err; });
    return editors.then(() => document.createElement(`${type}-editor`));
  };

  const go = (path) => { history.pushState(null, "", path); window.dispatchEvent(new CustomEvent("location-changed")); };

  // ------------------------------------------------------------- base class

  const BASE_CSS = `
    :host { display: block; }
    ha-card { overflow: hidden; height: 100%; }
    .head { display: flex; align-items: center; gap: 8px; padding: 16px 16px 8px; }
    .head h2 { flex: 1; min-width: 0; margin: 0; font-size: var(--ha-card-header-font-size, 24px); font-weight: 400; color: var(--ha-card-header-color, var(--primary-text-color)); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
    .pill { flex: none; font-size: 12px; font-weight: 500; padding: 2px 10px; border-radius: 12px; color: var(--c); background: color-mix(in srgb, var(--c) 14%, transparent); }
    .dot { flex: none; display: inline-flex; align-items: center; gap: 6px; font-size: 13px; color: var(--secondary-text-color); }
    .dot::before { content: ""; width: 8px; height: 8px; border-radius: 50%; background: var(--c); }
    .row { display: flex; align-items: center; gap: 12px; padding: 6px 16px; min-height: 44px; cursor: pointer; }
    .row:hover { background: rgba(var(--rgb-primary-text-color, 0, 0, 0), 0.04); }
    .row:focus-visible { outline: 2px solid var(--primary-color); outline-offset: -2px; }
    .row ha-icon { --mdc-icon-size: 22px; color: var(--c, var(--state-icon-color)); flex: none; }
    .t { flex: 1; min-width: 0; }
    .t1 { color: var(--primary-text-color); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
    .t2 { font-size: 12px; color: var(--secondary-text-color); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
    .empty { padding: 8px 16px 16px; color: var(--secondary-text-color); font-size: 14px; }
    .err { padding: 0 16px 16px; color: var(--error-color); }
    .more { display: block; padding: 4px 16px 12px; color: var(--primary-color); font-size: 14px; font-weight: 500; text-decoration: none; cursor: pointer; }
    .more:hover { text-decoration: underline; }
    .pad { height: 8px; }
  `;

  class Z2MBaseCard extends HTMLElement {
    setConfig(config) {
      this._config = { ...this.constructor.defaults, ...config };
      this._render();
    }

    set hass(hass) {
      this._hass = hass;
      this._lang = this._lang || (() => this._render());
      I18N()?.use(hass, this._lang);
      if (this.isConnected) attach(this, hass);
    }

    connectedCallback() { if (this._hass) attach(this, this._hass); this._render(); }
    disconnectedCallback() { detach(this); if (this._lang) I18N()?.forget(this._lang); }

    get _cfg() { const cfg = this._config || this.constructor.defaults; return { ...cfg, title: cfg.title || T(this.constructor.titleKey) }; }

    getGridOptions() { return { columns: 6, min_columns: 4, rows: "auto" }; }

    get _panel() { return localPath(this._config?.panel) || localPath(STORE.data?.panel) || "/app/local_z2m_tracker"; }

    _devices() {
      const all = (STORE.data?.devices || []).filter((d) => d.type !== "Coordinator" && d.status !== "removed");
      const areas = this._areas();
      return areas ? all.filter((d) => areas.has(String(d.area || "").toLowerCase())) : all;
    }

    // The names of the areas the card is limited to (`area`, or every area on `floor`), or null for
    // no limit. The app knows a device's area by name, so Home Assistant's area IDs become names here.
    _areas() {
      const { area, floor } = this._config || {};
      if (!area && !floor) return null;
      const known = Object.values(this._hass?.areas || {});
      const picked = known.filter((a) => (area ? a.area_id === area : a.floor_id === floor));
      const names = new Set(picked.map((a) => String(a.name || "").toLowerCase()));
      // In YAML an area can also be given by its name.
      if (area && !picked.length) names.add(String(area).toLowerCase());
      return names;
    }

    _shell(title, extraCss) {
      if (!this._root) {
        this._root = this.attachShadow({ mode: "open" });
        this._root.innerHTML = `<style>${BASE_CSS}${extraCss || ""}</style><ha-card><div id="body"></div></ha-card>`;
        this._root.addEventListener("click", (e) => this._click(e));
        this._root.addEventListener("keydown", (e) => { if ((e.key === "Enter" || e.key === " ") && e.target.closest?.("[data-ieee],[data-panel]")) { e.preventDefault(); this._click(e); } });
      }
      const body = this._root.getElementById("body");
      if (STORE.error && !STORE.data) { body.innerHTML = `<div class="head"><h2>${esc(title)}</h2></div><div class="err">${esc(STORE.error)}</div>`; return null; }
      if (!STORE.data) { body.innerHTML = `<div class="head"><h2>${esc(title)}</h2></div><div class="empty">${esc(T("card.loading"))}</div>`; return null; }
      return body;
    }

    _click(e) {
      const el = e.target.closest?.("[data-ieee],[data-panel]");
      if (!el) return;
      e.preventDefault();
      go(el.dataset.ieee ? `${this._panel}/${encodeURIComponent(el.dataset.ieee)}` : this._panel);
    }

    _row(ieee, icon, color, t1, t2, tail = "") {
      return `<div class="row" role="link" tabindex="0" data-ieee="${esc(ieee)}" style="--c:${color}"><ha-icon icon="${esc(icon)}"></ha-icon><div class="t"><div class="t1">${esc(t1)}</div>${t2 ? `<div class="t2">${esc(t2)}</div>` : ""}</div>${tail}</div>`;
    }

    _more(n) {
      return n > 0 ? `<a class="more" role="link" tabindex="0" data-panel href="${esc(this._panel)}">${esc(T("card.more", { n }))}</a>` : `<div class="pad"></div>`;
    }
  }

  // -------------------------------------------------------------- battery

  class Z2MTrackerBatteryCard extends Z2MBaseCard {
    static getConfigElement() { return editor("z2m-tracker-battery-card"); }
    static getStubConfig() { return { max_items: 8 }; }
    getCardSize() { return 1 + Math.min(this._shown || this._config?.max_items || 8, 12); }

    _render() {
      const cfg = this._cfg;
      const body = this._shell(cfg.title, `
        .bar { flex: none; width: 72px; height: 6px; border-radius: 3px; background: var(--divider-color, rgba(0,0,0,.12)); overflow: hidden; }
        .bar i { display: block; height: 100%; border-radius: 3px; background: var(--c); }
        .pct { flex: none; width: 40px; text-align: right; font-size: 14px; color: var(--primary-text-color); font-variant-numeric: tabular-nums; }
      `);
      if (!body) return;
      const low = Number(STORE.data.battery_alert_percent ?? 15);
      const devs = this._devices()
        .filter((d) => d.battery_record || isNum(d.battery) || d.battery_low === true)
        .map((d) => ({ d, pct: isNum(d.battery) ? d.battery : null }))
        .sort((a, b) => (a.pct ?? (a.d.battery_low === true ? -1 : 101)) - (b.pct ?? (b.d.battery_low === true ? -1 : 101)) || nameOf(a.d).localeCompare(nameOf(b.d)));
      const lowOf = (d) => (isNum(d.limits?.battery_percent) ? d.limits.battery_percent : low);
      const isLow = (x) => x.d.battery_low === true || (x.pct !== null && x.pct <= lowOf(x.d));
      const lowCount = devs.filter(isLow).length;
      const limit = cfg.show_all ? devs.length : Math.max(1, Number(cfg.max_items) || 8);
      const shown = devs.slice(0, limit);
      this._shown = shown.length;
      const rows = shown.map((x) => {
        const { d, pct } = x;
        const color = isLow(x) ? C_BAD : pct !== null && pct <= Math.max(lowOf(d) * 2, 30) ? C_WARN : C_OK;
        const est = d.metrics?.battery_estimate_days;
        const t2 = [d.battery_record?.label, isNum(est) ? T("card.battery.days_left", { n: Math.max(0, Math.round(est)) }) : null, d.area].filter(Boolean).join(" · ");
        const icon = isLow(x) ? "mdi:battery-alert-variant-outline" : pct === null ? "mdi:battery-unknown" : `mdi:battery${pct >= 95 ? "" : `-${Math.max(10, Math.round(pct / 10) * 10)}`}`;
        const tail = `<div class="bar" aria-hidden="true"><i style="width:${pct === null ? (d.battery_low === true ? 4 : 0) : Math.max(2, Math.min(100, pct))}%"></i></div><div class="pct">${pct === null ? (d.battery_low === true ? esc(T("card.battery.low")) : "–") : `${Math.round(pct)}%`}</div>`;
        return this._row(d.ieee, icon, color, nameOf(d), t2 || (pct === null && d.battery_low !== true ? T("card.battery.no_reading") : ""), tail);
      }).join("");
      body.innerHTML = `
        <div class="head"><h2>${esc(cfg.title)}</h2>${lowCount ? `<span class="pill" style="--c:${C_WARN}">${esc(T("card.battery.low_count", { n: lowCount }))}</span>` : ""}</div>
        ${devs.length ? rows + this._more(devs.length - shown.length) : `<div class="empty">${esc(T("card.battery.none"))}</div>`}`;
    }
  }
  Z2MTrackerBatteryCard.defaults = { max_items: 8, show_all: false };
  Z2MTrackerBatteryCard.titleKey = "card.battery.title";

  // --------------------------------------------------------------- health

  class Z2MTrackerHealthCard extends Z2MBaseCard {
    static getConfigElement() { return editor("z2m-tracker-health-card"); }
    static getStubConfig() { return { max_items: 5 }; }
    getCardSize() { return 3 + Math.min(this._shown ?? 3, 10); }

    _render() {
      const cfg = this._cfg;
      const body = this._shell(cfg.title, `
        .big { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 4px; padding: 0 12px 8px; }
        .big div { text-align: center; padding: 8px 4px; border-radius: 12px; cursor: pointer; }
        .big div:hover { background: rgba(var(--rgb-primary-text-color, 0, 0, 0), 0.04); }
        .big b { display: block; font-size: 28px; font-weight: 400; line-height: 1.2; color: var(--c, var(--primary-text-color)); }
        .big small { font-size: 12px; color: var(--secondary-text-color); }
      `);
      if (!body) return;
      const devs = this._devices();
      const warn = (d) => (d.issues || []).some((i) => i.severity === "warning");
      const attention = devs.filter(warn);
      const look = devs.filter((d) => !warn(d) && (d.issues || []).length);
      const fine = devs.length - attention.length - look.length;
      const byIeee = new Map(devs.map((d) => [d.ieee, d]));
      const issues = devs
        .flatMap((d) => (d.issues || []).map((i) => ({ ...i, device: d })))
        .filter((i) => cfg.show_info !== false || i.severity === "warning")
        .sort((a, b) => (a.severity === "warning" ? 0 : 1) - (b.severity === "warning" ? 0 : 1) || nameOf(a.device).localeCompare(nameOf(b.device)));
      const limit = Math.max(1, Number(cfg.max_items) || 5);
      const shown = issues.slice(0, limit);
      this._shown = shown.length;
      const rows = shown.map((i) => {
        const d = byIeee.get(i.ieee) || i.device;
        const i18n = I18N();
        const title = (i18n ? i18n.issueTitle(i) : i.title) || (i18n ? i18n.issueLabel(i) : i.label);
        const more = i18n ? i18n.issueDetail(i) : i.detail;
        // A title that already ends in a full stop doesn't get a second one.
        const detail = title && more ? T("card.health.line", { title, detail: more }).replace(/([.。])[.。]/g, "$1") : title || more;
        return this._row(d.ieee, KIND_ICON[i.kind] || "mdi:alert-circle-outline", i.severity === "warning" ? C_BAD : C_WARN, nameOf(d), detail);
      }).join("");
      body.innerHTML = `
        <div class="head"><h2>${esc(cfg.title)}</h2></div>
        <div class="big">
          <div data-panel role="link" tabindex="0" style="${attention.length ? `--c:${C_BAD}` : ""}"><b>${attention.length}</b><small>${esc(T("card.health.attention"))}</small></div>
          <div data-panel role="link" tabindex="0" style="${look.length ? `--c:${C_WARN}` : ""}"><b>${look.length}</b><small>${esc(T("card.health.look"))}</small></div>
          <div data-panel role="link" tabindex="0"><b>${fine}</b><small>${esc(T("card.health.fine"))}</small></div>
        </div>
        ${issues.length ? rows + this._more(issues.length - shown.length) : `<div class="empty">${esc(T("card.nothing"))}</div>`}`;
    }
  }
  Z2MTrackerHealthCard.defaults = { max_items: 5, show_info: true };
  Z2MTrackerHealthCard.titleKey = "card.health.title";

  // -------------------------------------------------------------- network

  class Z2MTrackerNetworkCard extends Z2MBaseCard {
    static getConfigElement() { return editor("z2m-tracker-network-card"); }
    static getStubConfig() { return {}; }
    getCardSize() { return 4 + 3 * Math.max(1, (STORE.data?.networks || []).length); }

    _render() {
      const cfg = this._cfg;
      const body = this._shell(cfg.title, `
        .grid { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 4px; padding: 0 12px 8px; }
        .grid > div { display: flex; flex-direction: column; align-items: center; gap: 2px; padding: 8px 4px; border-radius: 12px; cursor: pointer; text-align: center; }
        .grid > div:hover { background: rgba(var(--rgb-primary-text-color, 0, 0, 0), 0.04); }
        .grid ha-icon { --mdc-icon-size: 22px; color: var(--c, var(--state-icon-color)); }
        .grid b { font-size: 22px; font-weight: 400; line-height: 1.2; color: var(--primary-text-color); }
        .grid small { font-size: 12px; color: var(--secondary-text-color); }
        .sub { padding: 8px 16px 2px; font-size: 14px; font-weight: 500; color: var(--secondary-text-color); }
        .kv { padding: 0 16px 8px; }
        .kv div { display: flex; justify-content: space-between; gap: 12px; padding: 6px 0; font-size: 14px; border-top: 1px solid var(--divider-color); }
        .kv div:first-child { border-top: 0; }
        .kv span { color: var(--secondary-text-color); }
        .kv b { font-weight: 400; color: var(--c, var(--primary-text-color)); text-align: right; }
        .row { min-height: 40px; }
      `);
      if (!body) return;
      const lang = I18N()?.lang || this._hass?.locale?.language;
      const devs = this._devices();
      const routers = devs.filter((d) => d.type === "Router").length;
      const offline = devs.filter((d) => d.availability === "offline").length;
      const nets = STORE.data.networks || [];
      const weak = nets.flatMap((n) => (n.single_points || []).map((p) => ({ ...p, topic: n.topic })));
      const states = nets.map((n) => n.state).filter(Boolean);
      const status = !states.length ? "" : states.every((s) => s === "online") ? `<span class="dot" style="--c:${C_OK}">${esc(T("card.network.online"))}</span>` : states.every((s) => s === "offline") ? `<span class="dot" style="--c:${C_BAD}">${esc(T("card.network.offline"))}</span>` : `<span class="dot" style="--c:${C_WARN}">${esc(T("card.network.offline_count", { n: states.filter((s) => s === "offline").length }))}</span>`;
      const stat = (icon, n, label, color) => `<div data-panel role="link" tabindex="0" style="${n && color ? `--c:${color}` : ""}"><ha-icon icon="${icon}"></ha-icon><b>${n}</b><small>${esc(label)}</small></div>`;

      const channel = (n) => {
        if (!n.channel) return [T("card.network.not_known"), ""];
        if (n.wifi === "overlap") return [T("card.network.wifi_overlap", { channel: n.channel }), C_BAD];
        if (n.wifi === "near") return [T("card.network.wifi_near", { channel: n.channel }), C_WARN];
        if (n.wifi === "clear") return [T("card.network.wifi_clear", { channel: n.channel }), ""];
        return [T("card.network.wifi_unset", { channel: n.channel }), ""];
      };
      const backup = (n) => {
        const b = n.backup;
        if (!b) return [T("card.network.backup_no_folder"), ""];
        if (!b.exists) return [T("card.network.backup_missing"), C_BAD];
        if (b.error) return [T("card.network.backup_unreadable"), C_BAD];
        if (!b.has_key) return [T("card.network.backup_no_key"), C_BAD];
        const age = ageDays(b.date);
        return [when(b.date, lang) || T("card.network.unknown_date"), age !== null && age > 2 ? C_WARN : ""];
      };
      const scan = (n) => (n.scanning ? [T("card.network.scanning"), ""] : n.scanned_at ? [when(n.scanned_at, lang), ageDays(n.scanned_at) > 7 ? C_WARN : ""] : [T("card.network.never"), C_WARN]);
      const onlyRoute = (p) => {
        const parts = [p.routers ? T("card.network.routers_n", { n: p.routers }) : null, p.devices ? T("card.network.devices_n", { n: p.devices }) : null].filter(Boolean);
        if (!parts.length) return T("card.network.only_route_part");
        const what = (() => { try { return new Intl.ListFormat(lang || "en", { type: "conjunction" }).format(parts); } catch (e) { return parts.join(", "); } })();
        return T("card.network.only_route", { what });
      };
      const kv = (label, [value, color]) => `<div><span>${esc(label)}</span><b style="${color ? `--c:${color}` : ""}">${esc(value)}</b></div>`;
      // Networks Shepherd reads through Home Assistant (Matter, Wi-Fi, Z-Wave, Bluetooth, Philips Hue, deCONZ, picked devices) have no channel, coordinator backup or routing scan.
      const viaHa = (n) => VIA_HA.has(n.topic);
      const counted = (n) => (n ? [T("card.network.devices_count", { n }), C_WARN] : [T("card.network.none_yet"), ""]);
      const haRows = (n) => {
        const mine = devs.filter((d) => d.instance === n.topic);
        const on = mine.filter((d) => d.availability !== "offline").length;
        const rows = [kv(T("card.network.online"), [T("card.network.online_of", { n: on, total: mine.length }), on < mine.length ? C_BAD : ""])];
        if (n.topic === "wifi") {
          // Same line as the app's weak_signal check: a 24 h average (or the last reading) below -75 dBm.
          const weakSignal = mine.filter((d) => { const r = d.rssi_summary?.avg_24h ?? d.rssi; return isNum(r) && r < -75; }).length;
          rows.push(kv(T("card.network.weak_signal"), counted(weakSignal)), kv(T("card.network.restarted"), counted(mine.filter((d) => d.reboots_week > 0).length)));
        }
        if (n.topic === "bluetooth") {
          // Same line as the app's Bluetooth weak_signal check: below -90 dBm.
          const weakSignal = mine.filter((d) => { const r = d.rssi_summary?.avg_24h ?? d.rssi; return isNum(r) && r < -90; }).length;
          const rx = n.receivers || [];
          const up = rx.filter((r) => r.online !== false).length;
          const full = rx.filter((r) => r.online !== false && isNum(r.slots) && r.slots > 0 && r.free === 0).length;
          const line = rx.length ? [T("card.network.receivers_online", { n: up, total: rx.length }), full ? T("card.network.receivers_full", { n: full }) : null].filter(Boolean).join(" · ") : T("card.network.none_yet");
          rows.push(kv(T("card.network.weak_signal"), counted(weakSignal)), kv(T("card.network.receivers"), [line, up < rx.length ? C_BAD : full ? C_WARN : ""]));
        }
        return rows.join("");
      };
      const sections = nets.map((n) => `
        ${nets.length > 1 ? `<div class="sub">${esc(T(n.state === "offline" ? "card.network.section_offline" : "card.network.section", { name: netLabel(n.topic) }))}</div>` : ""}
        <div class="kv">${viaHa(n) ? haRows(n) : `${kv(T("card.network.channel"), channel(n))}${kv(T("card.network.backup"), backup(n))}${kv(T("card.network.last_scan"), scan(n))}`}</div>`).join("");
      const weakRows = cfg.show_weak_spots !== false && weak.length
        ? `<div class="sub">${esc(T("card.network.single_points"))}</div>` + weak.map((p) => this._row(p.ieee, "mdi:alert", C_WARN, p.name || p.ieee,
            `${onlyRoute(p)}${nets.length > 1 ? ` · ${netLabel(p.topic)}` : ""}`)).join("") + `<div class="pad"></div>`
        : "";

      body.innerHTML = `
        <div class="head"><h2>${esc(cfg.title)}</h2>${status}</div>
        <div class="grid">
          ${stat(nets.some(viaHa) ? "mdi:devices" : "mdi:zigbee", devs.length, T("card.network.devices"))}
          ${stat("mdi:router-wireless", routers, T("card.network.routers"))}
          ${stat("mdi:lan-disconnect", offline, T("card.network.offline"), C_BAD)}
          ${stat("mdi:alert", weak.length, T("card.network.weak_spots", { n: weak.length }), C_WARN)}
        </div>
        ${sections || `<div class="empty">${esc(T("card.network.none"))}</div>`}
        ${weakRows}`;
    }
  }
  Z2MTrackerNetworkCard.defaults = { show_weak_spots: true };
  Z2MTrackerNetworkCard.titleKey = "card.network.title";

  // --------------------------------------------------------------- device

  const DEVICE_ICON = { Plug: "mdi:power-plug", Bulb: "mdi:lightbulb", Temp: "mdi:thermometer", Door: "mdi:door", Motion: "mdi:motion-sensor", Presence: "mdi:motion-sensor", Leak: "mdi:water-alert", Button: "mdi:gesture-tap-button", Vibration: "mdi:vibrate", Repeater: "mdi:router-wireless", Smoke: "mdi:smoke-detector", Gas: "mdi:gas-cylinder", CO: "mdi:molecule-co", Thermostat: "mdi:thermostat", Blind: "mdi:blinds", Lock: "mdi:lock", Fan: "mdi:fan", Switch: "mdi:light-switch", Air: "mdi:air-filter" };
  const DETAIL_MS = 60000;
  const CONFIRM_MS = 4000;
  const cap = (v) => (v ? String(v).charAt(0).toUpperCase() + String(v).slice(1) : "");
  // "Just now", "2 min", "3 h", "4 days"
  const since = (iso) => {
    const t = iso ? new Date(iso).getTime() : NaN;
    if (Number.isNaN(t)) return null;
    const s = Math.max(0, (Date.now() - t) / 1000);
    if (s < 60) return T("card.device.just_now");
    return s < 3600 ? T("unit.minutes", { n: Math.round(s / 60) }) : s < 172800 ? T("unit.hours", { n: Math.round(s / 3600) }) : T("unit.days", { n: Math.round(s / 86400) });
  };
  // A line chart of [time in seconds, value] points, on a scale from 0 to max.
  const chart = (points, max, color, label, lang) => {
    const pts = (points || []).filter((p) => Array.isArray(p) && isNum(p[0]) && isNum(p[1]));
    if (pts.length < 2) return "";
    const t0 = pts[0][0];
    const span = pts[pts.length - 1][0] - t0 || 1;
    const line = pts.map((p, i) => `${i ? "L" : "M"}${(((p[0] - t0) / span) * 300).toFixed(1)},${(60 - (Math.max(0, Math.min(max, p[1])) / max) * 56).toFixed(1)}`).join(" ");
    const day = (t) => new Date(t * 1000).toLocaleDateString(lang || undefined, { day: "numeric", month: "short" });
    return `<svg class="chart" viewBox="0 0 300 64" preserveAspectRatio="none" role="img" aria-label="${esc(label)}"><path d="${line} L300,64 L0,64Z" fill="${color}" opacity=".12"/><path d="${line}" fill="none" stroke="${color}" stroke-width="2" vector-effect="non-scaling-stroke"/></svg>
      <div class="axis"><span>${esc(day(t0))}</span><span>${esc(label)}</span><span>${esc(day(pts[pts.length - 1][0]))}</span></div>`;
  };

  class Z2MTrackerDeviceCard extends Z2MBaseCard {
    static getConfigElement() { return editor("z2m-tracker-device-card"); }
    static getStubConfig() {
      const first = (STORE.data?.devices || []).find((d) => d.type !== "Coordinator" && d.status !== "removed");
      return { device: first?.ieee || "" };
    }
    getCardSize() { return 5; }

    get hass() { return this._hass; }
    set hass(hass) {
      const was = this._hass?.user?.is_admin;
      super.hass = hass;
      // The battery button depends on who is looking, which can arrive after the first draw.
      if (this._root && was !== hass?.user?.is_admin) this._draw();
    }

    connectedCallback() {
      super.connectedCallback();
      // Signal and last seen change with every message and aren't in the live updates: ask again each minute.
      this._tick = this._tick || setInterval(() => this._detail(true), DETAIL_MS);
    }
    disconnectedCallback() {
      super.disconnectedCallback();
      clearInterval(this._tick); this._tick = null;
      clearTimeout(this._disarm); this._armed = false;
    }

    // The device this card is for, by IEEE address or by name.
    _device() {
      const want = String(this._config?.device || "").trim();
      return want ? this._devices().find((d) => d.ieee === want || nameOf(d) === want) : undefined;
    }

    // Fetch what the shared data leaves out. Again when the device changed there, or when forced.
    _detail(force) {
      const d = this._device();
      const hass = this._hass;
      if (!d || !hass?.callWS || this._asking) return;
      const key = JSON.stringify(d);
      if (!force && this._key === key) return;
      this._key = key;
      const ieee = d.ieee;
      this._asking = hass
        .callWS({ type: "z2m_tracker/device", ieee })
        .then((more) => { this._more = more; })
        .catch(() => { if (this._more?.ieee !== ieee) this._more = null; })
        .finally(() => { this._asking = null; this._draw(); });
    }

    _render() { this._detail(false); this._draw(); }

    _click(e) {
      const act = e.target.closest?.("[data-act]");
      if (!act) return super._click(e);
      if (this._busy) return;
      if (!this._armed) {
        // The first tap asks, the second within a few seconds records the change.
        this._armed = true;
        clearTimeout(this._disarm);
        this._disarm = setTimeout(() => { this._armed = false; this._draw(); }, CONFIRM_MS);
        this._draw();
        this._root.querySelector("[data-act]")?.focus();
        return;
      }
      clearTimeout(this._disarm);
      this._armed = false;
      this._busy = true;
      this._draw();
      this._hass
        .callService("z2m_tracker", "battery_replaced", { ieee: act.dataset.act })
        .then(() => { this._said = T("card.device.saved"); this._detail(true); })
        .catch((err) => { this._said = err?.message || T("card.unreachable"); })
        .finally(() => { this._busy = false; this._draw(); setTimeout(() => { this._said = null; this._draw(); }, CONFIRM_MS); });
    }

    _draw() {
      const cfg = this._config || {};
      const body = this._shell(cfg.name || T("card.device.title"), `
        .who { display: flex; align-items: center; gap: 12px; padding: 16px 16px 8px; cursor: pointer; }
        .who:focus-visible { outline: 2px solid var(--primary-color); outline-offset: -2px; }
        .disc { flex: none; width: 40px; height: 40px; border-radius: 50%; display: grid; place-items: center; color: var(--c); background: color-mix(in srgb, var(--c) 16%, transparent); }
        .disc ha-icon { --mdc-icon-size: 22px; }
        .who .t1 { font-size: 16px; }
        .stats { display: grid; grid-template-columns: repeat(auto-fit, minmax(0, 1fr)); grid-auto-flow: column; gap: 8px; padding: 4px 16px 8px; }
        .stats div { min-width: 0; background: var(--secondary-background-color); border-radius: 8px; padding: 8px 10px; }
        .stats b { display: block; font-size: 18px; font-weight: 500; color: var(--c, var(--primary-text-color)); font-variant-numeric: tabular-nums; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
        .stats span { display: block; font-size: 12px; color: var(--secondary-text-color); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
        .chart { display: block; box-sizing: border-box; width: 100%; height: 64px; padding: 0 16px; }
        .axis { display: flex; justify-content: space-between; gap: 8px; padding: 2px 16px 8px; font-size: 12px; color: var(--secondary-text-color); }
        .log { padding: 0 16px 8px; font-size: 14px; }
        .log div { display: flex; gap: 12px; padding: 3px 0; }
        .log time { flex: none; min-width: 104px; white-space: nowrap; color: var(--secondary-text-color); }
        .acts { display: flex; flex-wrap: wrap; align-items: center; gap: 4px; padding: 4px 8px; border-top: 1px solid var(--divider-color); }
        .acts button { font: inherit; font-size: 14px; font-weight: 500; color: var(--primary-color); background: none; border: 0; border-radius: 4px; padding: 8px; cursor: pointer; }
        .acts button:hover { background: color-mix(in srgb, var(--primary-color) 8%, transparent); }
        .acts button:focus-visible { outline: 2px solid var(--primary-color); }
        .acts button[disabled] { color: var(--disabled-text-color); cursor: default; }
        .acts button.sure { color: var(--error-color); }
        .acts .said { font-size: 13px; color: var(--secondary-text-color); padding: 0 8px; }
      `);
      if (!body) return;
      const d = this._device();
      if (!d) {
        body.innerHTML = `<div class="head"><h2>${esc(cfg.name || T("card.device.title"))}</h2></div><div class="empty">${esc(T(String(cfg.device || "").trim() ? "card.device.missing" : "card.device.pick"))}</div>`;
        return;
      }
      const lang = I18N()?.lang || this._hass?.locale?.language;
      const more = this._more?.ieee === d.ieee ? this._more : {};
      const issues = d.issues || [];
      const bad = issues.some((i) => i.severity === "warning");
      const tone = d.availability === "offline" || bad ? C_BAD : issues.length ? C_WARN : "var(--primary-color)";
      const state = d.availability === "offline" ? `<span class="pill" style="--c:${C_BAD}">${esc(T("card.network.offline"))}</span>` : d.availability === "online" ? `<span class="pill" style="--c:${C_OK}">${esc(T("card.network.online"))}</span>` : "";
      const what = [d.area, [more.vendor, more.model].filter(Boolean).join(" ")].filter(Boolean).join(" · ");

      const hasBattery = Boolean(d.battery_record) || isNum(d.battery) || d.battery_low === true;
      const pct = isNum(d.battery) ? d.battery : null;
      const lowAt = isNum(d.limits?.battery_percent) ? d.limits.battery_percent : Number(STORE.data.battery_alert_percent ?? 15);
      const low = d.battery_low === true || (pct !== null && pct <= lowAt);
      const est = d.metrics?.battery_estimate_days;
      const tile = (value, label, color) => `<div style="${color ? `--c:${color}` : ""}"><b>${esc(value)}</b><span>${esc(label)}</span></div>`;
      const stats = [
        hasBattery ? tile(pct !== null ? `${Math.round(pct)}%` : d.battery_low === true ? T("card.battery.low") : "–", isNum(est) ? T("card.battery.days_left", { n: Math.max(0, Math.round(est)) }) : d.battery_record?.label || T("card.device.battery"), low ? C_BAD : pct !== null && pct <= Math.max(lowAt * 2, 30) ? C_WARN : "") : "",
        tile(isNum(more.lqi) ? Math.round(more.lqi) : "–", T("card.device.signal")),
        tile(since(more.last_seen) ?? "–", T("card.device.last_seen")),
      ].join("");

      const rows = issues.slice(0, 2).map((i) => {
        const i18n = I18N();
        const title = (i18n ? i18n.issueTitle(i) : i.title) || (i18n ? i18n.issueLabel(i) : i.label);
        return this._row(d.ieee, KIND_ICON[i.kind] || "mdi:alert-circle-outline", i.severity === "warning" ? C_BAD : C_WARN, title, i18n ? i18n.issueDetail(i) : i.detail);
      }).join("");

      const history = cfg.show_chart === false ? "" : hasBattery
        ? chart(more.battery_spark, 100, low ? C_BAD : C_OK, d.battery_record?.label ? T("card.device.battery_of", { type: d.battery_record.label }) : T("card.device.battery"), lang)
        : chart(more.lqi_spark, 255, "var(--primary-color)", T("card.device.signal"), lang);

      const events = cfg.show_events === false ? [] : (more.events || []).slice(0, 3);
      const log = events.length ? `<div class="log">${events.map((e) => `<div><time>${esc(when(e.time, lang) || "")}</time><span>${esc(cap(T(`event.kind.${String(e.kind).replace(/[ -]/g, "_")}`, null, String(e.kind))))}</span></div>`).join("")}</div>` : "";

      // Recording a battery change is for administrators, like the action behind it.
      const replace = hasBattery && this._hass?.user?.is_admin ? `<button type="button" data-act="${esc(d.ieee)}" class="${this._armed ? "sure" : ""}"${this._busy ? " disabled" : ""}>${esc(T(this._armed ? "card.device.confirm" : "card.device.replaced"))}</button>` : "";
      const acts = cfg.show_actions === false ? `<div class="pad"></div>` : `<div class="acts">${replace}<button type="button" data-ieee="${esc(d.ieee)}">${esc(T("card.device.open"))}</button>${this._said ? `<span class="said" role="status">${esc(this._said)}</span>` : ""}</div>`;

      body.innerHTML = `
        <div class="who" role="link" tabindex="0" data-ieee="${esc(d.ieee)}"><span class="disc" style="--c:${tone}"><ha-icon icon="${esc(DEVICE_ICON[more.kind] || "mdi:zigbee")}"></ha-icon></span><div class="t"><div class="t1">${esc(cfg.name || nameOf(d))}</div>${what ? `<div class="t2">${esc(what)}</div>` : ""}</div>${state}</div>
        <div class="stats">${stats}</div>
        ${rows}${history}${log}${acts}`;
    }
  }
  Z2MTrackerDeviceCard.defaults = { show_chart: true, show_events: true, show_actions: true };
  Z2MTrackerDeviceCard.titleKey = "card.device.title";

  // ---------------------------------------------------------------- score

  // Networks Shepherd reads through Home Assistant are scored the same way but aren't meshes.
  const scoreTone = (n) => (n >= 80 ? C_OK : n >= 60 ? C_WARN : C_BAD);
  // "5 min", "3 h", "4 days"
  const spanOf = (s) => (s < 3600 ? T("unit.minutes", { n: Math.max(1, Math.round(s / 60)) }) : s < 172800 ? T("unit.hours", { n: Math.round(s / 3600) }) : T("unit.days", { n: Math.round(s / 86400) }));
  // The part of the score that costs the most points (worked out by the integration), as an icon and a line.
  const scoreDrag = (m) => {
    if (m.worst === "online" && isNum(m.online) && isNum(m.total)) return ["mdi:lan-disconnect", T("card.score.offline", { n: Math.round(m.total - m.online), total: Math.round(m.total) })];
    if (m.worst === "lqi" && isNum(m.lqi)) return ["mdi:signal-cellular-1", T("card.score.lqi", { n: Math.round(m.lqi) })];
    if (m.worst === "lqi" && isNum(m.signal)) return ["mdi:signal-cellular-1", T("card.score.signal", { n: Math.round(m.signal) })];
    if (m.worst === "backup" && isNum(m.backup) && isNum(m.backup_of)) return ["mdi:router-wireless", T("card.score.backup", { n: Math.round(m.backup_of - m.backup) })];
    if (m.worst === "problems" && isNum(m.problems)) return ["mdi:alert-circle-outline", T("card.score.problems", { n: Math.round(m.problems) })];
    return m.worst ? null : ["mdi:check-circle-outline", T("card.score.full")];
  };

  class Z2MTrackerScoreCard extends Z2MBaseCard {
    static getConfigElement() { return editor("z2m-tracker-score-card"); }
    static getStubConfig() { return {}; }
    getCardSize() { return 3; }

    _render() {
      const scores = STORE.data?.mesh_scores || {};
      const topics = Object.keys(scores).filter((k) => isNum(scores[k]?.score));
      const want = String(this._config?.network || "").trim();
      // Without a network set: the one with the lowest score, the one that needs a look.
      const topic = want ? (topics.includes(want) ? want : null) : [...topics].sort((a, b) => scores[a].score - scores[b].score || a.localeCompare(b))[0] ?? null;
      const title = this._config?.title || T(topic && VIA_HA.has(topic) ? "card.score.title_net" : "card.score.title");
      const body = this._shell(title, `
        .score { display: block; text-align: center; padding: 0 16px 4px; cursor: pointer; }
        .score:focus-visible { outline: 2px solid var(--primary-color); outline-offset: -2px; }
        .score b { display: block; font-size: 56px; font-weight: 300; line-height: 1.1; color: var(--c); font-variant-numeric: tabular-nums; }
        .score small { display: block; font-size: 12px; color: var(--secondary-text-color); }
        .note { text-align: center; font-size: 14px; color: var(--secondary-text-color); padding: 0 16px 12px; }
        .why { display: flex; align-items: center; gap: 12px; padding: 12px 16px; border-top: 1px solid var(--divider-color); font-size: 14px; color: var(--primary-text-color); }
        .why ha-icon { --mdc-icon-size: 22px; color: var(--c, var(--state-icon-color)); flex: none; }
      `);
      if (!body) return;
      const head = `<div class="head"><h2>${esc(title)}</h2></div>`;
      if (!topic) { body.innerHTML = `${head}<div class="empty">${esc(T(want ? "card.score.missing" : "card.score.none"))}</div>`; return; }
      const m = scores[topic];
      const value = Math.round(m.score);
      const diff = isNum(m.week) ? value - Math.round(m.week) : null;
      const change = diff === null ? "" : diff === 0 ? T("card.score.same") : T(diff > 0 ? "card.score.up" : "card.score.down", { n: Math.abs(diff) });
      const note = [topics.length > 1 ? T("card.network.section", { name: netLabel(topic) }) : "", change].filter(Boolean).join(" · ");
      const drag = scoreDrag(m);
      body.innerHTML = `${head}
        <div class="score" role="link" tabindex="0" data-panel style="--c:${scoreTone(value)}"><b>${value}</b><small>${esc(T("card.score.out_of"))}</small></div>
        ${note ? `<div class="note">${esc(note)}</div>` : `<div class="pad"></div>`}
        ${drag ? `<div class="why" style="${m.worst ? `--c:${C_WARN}` : `--c:${C_OK}`}"><ha-icon icon="${drag[0]}"></ha-icon><span>${esc(drag[1])}</span></div>` : ""}`;
    }
  }
  Z2MTrackerScoreCard.defaults = {};
  Z2MTrackerScoreCard.titleKey = "card.score.title";

  // ------------------------------------------------------------ incidents

  const CAUSE_ICON = { z2m_down: "mdi:server-network-off", router_offline: "mdi:router-wireless-off", power_loss: "mdi:power-plug-off", network_wide: "mdi:access-point-network-off" };

  class Z2MTrackerIncidentsCard extends Z2MBaseCard {
    static getConfigElement() { return editor("z2m-tracker-incidents-card"); }
    static getStubConfig() { return { max_items: 5 }; }
    getCardSize() { return 1 + Math.min(this._shown || 1, 10); }

    _render() {
      const cfg = this._cfg;
      const body = this._shell(cfg.title);
      if (!body) return;
      const all = Array.isArray(STORE.data.incidents) ? STORE.data.incidents : [];
      const many = new Set(all.map((inc) => inc.instance)).size > 1;
      const open = all.filter((inc) => inc.ongoing).length;
      const limit = Math.max(1, Number(cfg.max_items) || 5);
      const shown = all.slice(0, limit);
      this._shown = shown.length;
      const rows = shown.map((inc) => {
        const what = inc.cause === "router_offline" && inc.router ? T("card.incidents.cause.router_offline", { name: inc.router })
          : inc.cause === "power_loss" && inc.area ? T("card.incidents.cause.power_loss", { area: inc.area })
          : T(`card.incidents.cause.${inc.cause === "z2m_down" || inc.cause === "network_wide" ? inc.cause : "unknown"}`);
        const start = Date.parse(inc.start);
        const end = Date.parse(inc.end);
        const age = Number.isNaN(start) ? null : Math.max(0, (Date.now() - start) / 1000);
        const ago = age === null ? null : age < 60 ? T("card.device.just_now") : T("card.incidents.ago", { time: spanOf(age) });
        const over = inc.ongoing ? null : Number.isNaN(start) || Number.isNaN(end) ? T("card.incidents.over") : T("card.incidents.over_after", { time: spanOf(Math.max(0, (end - start) / 1000)) });
        const t2 = [inc.affected ? T("card.network.devices_n", { n: inc.affected }) : null, many ? netLabel(inc.instance) : null, ago, over].filter(Boolean).join(" · ");
        const tail = inc.ongoing ? `<span class="pill" style="--c:${C_BAD}">${esc(T("card.incidents.ongoing"))}</span>` : "";
        return `<div class="row" role="link" tabindex="0" data-panel style="--c:${inc.ongoing ? C_BAD : "var(--state-icon-color)"}"><ha-icon icon="${CAUSE_ICON[inc.cause] || "mdi:help-circle-outline"}"></ha-icon><div class="t"><div class="t1">${esc(what)}</div><div class="t2">${esc(t2)}</div></div>${tail}</div>`;
      }).join("");
      body.innerHTML = `
        <div class="head"><h2>${esc(cfg.title)}</h2>${open ? `<span class="pill" style="--c:${C_BAD}">${esc(T("card.incidents.ongoing_count", { n: open }))}</span>` : ""}</div>
        ${all.length ? rows + this._more(all.length - shown.length) : `<div class="empty">${esc(T("card.incidents.none"))}</div>`}`;
    }
  }
  Z2MTrackerIncidentsCard.defaults = { max_items: 5 };
  Z2MTrackerIncidentsCard.titleKey = "card.incidents.title";

  // ------------------------------------------------------------ batteries due

  class Z2MTrackerDueCard extends Z2MBaseCard {
    static getConfigElement() { return editor("z2m-tracker-due-card"); }
    static getStubConfig() { return { max_items: 6 }; }
    getCardSize() { return 2 + Math.ceil((this._shown || 0) / 3); }

    _render() {
      const cfg = this._cfg;
      const body = this._shell(cfg.title, `
        .pills { display: flex; flex-wrap: wrap; gap: 8px; padding: 4px 16px 8px; }
        .pills .pill { box-sizing: border-box; max-width: 100%; font-size: 13px; padding: 4px 12px; cursor: pointer; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
        .pills .pill:focus-visible { outline: 2px solid var(--primary-color); outline-offset: 1px; }
        .pills .pill b { font-weight: 500; color: var(--primary-text-color); }
      `);
      if (!body) return;
      const low = Number(STORE.data.battery_alert_percent ?? 15);
      const days = Math.max(1, Number(cfg.days) || 60);
      // The same rule as the battery to-do list: low now, or the estimate says it runs out within `days`.
      const due = this._devices()
        .filter((d) => d.battery_record || isNum(d.battery) || d.battery_low === true)
        .map((d) => {
          const est = isNum(d.metrics?.battery_estimate_days) ? Math.max(0, Math.round(d.metrics.battery_estimate_days)) : null;
          const pct = isNum(d.battery) ? d.battery : null;
          const isLow = d.battery_low === true || (pct !== null && pct <= (isNum(d.limits?.battery_percent) ? d.limits.battery_percent : low));
          return { ieee: d.ieee, name: nameOf(d), est, pct, isLow };
        })
        .filter((x) => x.isLow || (x.est !== null && x.est <= days))
        .sort((a, b) => (a.est ?? 0) - (b.est ?? 0) || (a.pct ?? 0) - (b.pct ?? 0) || a.name.localeCompare(b.name));
      const limit = Math.max(1, Number(cfg.max_items) || 6);
      const shown = due.slice(0, limit);
      this._shown = shown.length;
      const pills = shown.map((x) => {
        const facts = [x.pct !== null ? `${Math.round(x.pct)}%` : x.isLow ? T("card.battery.low") : null, x.est !== null ? T("unit.days", { n: x.est }) : null].filter(Boolean).join(" · ");
        return `<span class="pill" role="link" tabindex="0" data-ieee="${esc(x.ieee)}" style="--c:${x.isLow ? C_BAD : C_WARN}"><b>${esc(x.name)}</b> ${esc(facts)}</span>`;
      }).join("");
      body.innerHTML = `
        <div class="head"><h2>${esc(cfg.title)}</h2>${due.length ? `<span class="pill" style="--c:${due.some((x) => x.isLow) ? C_BAD : C_WARN}">${due.length}</span>` : ""}</div>
        ${due.length ? `<div class="pills">${pills}</div>${this._more(due.length - shown.length)}` : `<div class="empty">${esc(T("card.due.none", { n: days }))}</div>`}`;
    }
  }
  Z2MTrackerDueCard.defaults = { max_items: 6, days: 60 };
  Z2MTrackerDueCard.titleKey = "card.due.title";

  // ------------------------------------------------------------ floor plan

  // The plans' images, fetched through Home Assistant with the user's sign-in (an <img> can't send
  // it) and kept as object URLs: "<floor id>:<revision>" -> { url } | { loading } | { failedAt }.
  const PLAN_IMAGES = new Map();
  const PLAN_RETRY_MS = 60000;
  const planImage = (floor) => {
    const key = `${floor.id}:${floor.image}`;
    const have = PLAN_IMAGES.get(key);
    if (have && (have.url || have.loading || Date.now() - have.failedAt < PLAN_RETRY_MS)) return have;
    const hass = STORE.hass;
    if (!hass) return {};
    const path = `/api/z2m_tracker/floorplan/${encodeURIComponent(floor.id)}?v=${encodeURIComponent(floor.image)}`;
    const token = hass.auth?.data?.access_token;
    const asked = hass.fetchWithAuth ? hass.fetchWithAuth(path) : fetch(path, { credentials: "same-origin", headers: token ? { Authorization: `Bearer ${token}` } : {} });
    const entry = { loading: true };
    PLAN_IMAGES.set(key, entry);
    asked
      .then((r) => { if (!r.ok) throw new Error(String(r.status)); return r.blob(); })
      .then((blob) => {
        // An older revision of the same floor is no longer drawn by anything.
        for (const [k, v] of PLAN_IMAGES) if (k !== key && k.startsWith(`${floor.id}:`)) { if (v.url) URL.revokeObjectURL(v.url); PLAN_IMAGES.delete(k); }
        PLAN_IMAGES.set(key, { url: URL.createObjectURL(blob) });
      })
      .catch(() => { PLAN_IMAGES.set(key, { failedAt: Date.now() }); })
      .finally(notify);
    return entry;
  };
  // "off" (offline), "look" (an open problem) or "ok", and the short line the tooltip shows.
  const planState = (d) => {
    if (d.availability === "offline") return ["off", T("card.network.offline")];
    const issues = d.issues || [];
    if (!issues.length) return ["ok", T("card.health.fine")];
    const i18n = I18N();
    const titles = issues.slice(0, 2).map((i) => (i18n ? i18n.issueTitle(i) : i.title) || (i18n ? i18n.issueLabel(i) : i.label)).filter(Boolean);
    return ["look", titles.join(" · ") || T("card.health.look")];
  };

  class Z2MTrackerFloorplanCard extends Z2MBaseCard {
    static getConfigElement() { return editor("z2m-tracker-floorplan-card"); }
    static getStubConfig() { return { show_legend: true }; }
    getCardSize() { return 6; }
    getGridOptions() { return { columns: 12, min_columns: 6, rows: "auto" }; }

    _floor() {
      const floors = Array.isArray(STORE.data?.floorplans) ? STORE.data.floorplans : [];
      const want = String(this._config?.plan || "").trim();
      if (want) return floors.find((f) => f.id === want || f.name === want) || null;
      // Without a plan set: the first one that has an image.
      return floors.find((f) => f.image) || floors[0] || null;
    }

    _render() {
      const floor = this._floor();
      const title = this._config?.title || floor?.name || T("card.floorplan.title");
      const body = this._shell(title, `
        .head small { display: block; font-size: 12px; line-height: 1.3; color: var(--secondary-text-color); }
        .plan { position: relative; margin: 0 16px 8px; line-height: 0; }
        .plan img { display: block; width: 100%; height: auto; border-radius: 8px; }
        .pt { position: absolute; width: 32px; height: 32px; margin: -16px 0 0 -16px; padding: 0; border: 0; border-radius: 50%; background: none; font: inherit; cursor: pointer; display: grid; place-items: center; -webkit-tap-highlight-color: transparent; touch-action: manipulation; }
        .pt:focus-visible { outline: 2px solid var(--primary-color); outline-offset: -2px; }
        .pt:hover .mark, .pt.on .mark { transform: scale(1.25); }
        .mark { position: relative; box-sizing: border-box; flex: none; display: inline-block; width: 16px; height: 16px; border-radius: 50%; background: var(--c); border: 2px solid var(--card-background-color, #fff); box-shadow: 0 0 0 1px rgba(0, 0, 0, 0.35); }
        /* Not colour alone: a filled dot is fine, a ring needs a look, a cross is offline. */
        .look .mark { background: var(--card-background-color, #fff); border: 4px solid var(--c); }
        .off .mark::before, .off .mark::after { content: ""; position: absolute; left: 1px; right: 1px; top: 5px; height: 2px; border-radius: 1px; background: var(--card-background-color, #fff); transform: rotate(45deg); }
        .off .mark::after { transform: rotate(-45deg); }
        .nm { position: absolute; top: 26px; left: 50%; transform: translateX(-50%); max-width: 96px; padding: 0 4px; border-radius: 4px; font-size: 11px; line-height: 16px; color: var(--primary-text-color); background: color-mix(in srgb, var(--card-background-color, #fff) 82%, transparent); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; pointer-events: none; }
        /* Near a side edge the name grows inwards, so it stays on the plan. */
        .pt.nl .nm { left: 4px; transform: none; }
        .pt.nr .nm { left: auto; right: 4px; transform: none; }
        .tip { position: absolute; z-index: 2; box-sizing: border-box; max-width: min(240px, 80%); padding: 6px 10px; border-radius: 8px; line-height: 1.35; background: var(--card-background-color, #fff); border: 1px solid var(--divider-color, rgba(0,0,0,.12)); box-shadow: 0 2px 8px rgba(0, 0, 0, 0.3); pointer-events: none; transform: translate(-50%, calc(-100% - 16px)); }
        .tip.low { transform: translate(-50%, 16px); }
        .tip.left { transform: translate(-12px, calc(-100% - 16px)); }
        .tip.left.low { transform: translate(-12px, 16px); }
        .tip.right { transform: translate(calc(-100% + 12px), calc(-100% - 16px)); }
        .tip.right.low { transform: translate(calc(-100% + 12px), 16px); }
        .tip b { display: block; font-size: 13px; font-weight: 500; color: var(--primary-text-color); overflow-wrap: anywhere; }
        .tip span { display: block; font-size: 12px; color: var(--secondary-text-color); overflow-wrap: anywhere; }
        .tip[hidden] { display: none; }
        .legend { display: flex; flex-wrap: wrap; gap: 4px 16px; padding: 4px 16px 16px; font-size: 13px; color: var(--secondary-text-color); }
        .legend span { display: inline-flex; align-items: center; gap: 6px; }
        .legend .mark { width: 14px; height: 14px; box-shadow: none; border-color: transparent; }
        .legend .look .mark { border: 3px solid var(--c); }
        .legend .off .mark::before, .legend .off .mark::after { left: 0; right: 0; top: 4px; }
      `);
      if (!body) return;
      if (!this._wired) {
        this._wired = true;
        // Hover with a mouse and keyboard focus show the tooltip; so does a first tap.
        this._root.addEventListener("pointerover", (e) => { const pt = e.target.closest?.("[data-pt]"); if (pt && e.pointerType === "mouse") this._tipFor(pt.dataset.pt, "hover"); });
        this._root.addEventListener("pointerout", (e) => { const pt = e.target.closest?.("[data-pt]"); if (pt && !pt.contains(e.relatedTarget) && this._tip?.by === "hover") this._tipFor(null); });
        this._root.addEventListener("focusin", (e) => { const pt = e.target.closest?.("[data-pt]"); if (pt && this._tip?.ieee !== pt.dataset.pt) this._tipFor(pt.dataset.pt, "focus"); });
        this._root.addEventListener("focusout", (e) => { if (!this._drawing && e.target.closest?.("[data-pt]") && this._tip && this._tip.by !== "hover") this._tipFor(null); });
        this._root.addEventListener("keydown", (e) => { if (e.key === "Escape" && this._tip) this._tipFor(null); });
      }
      const sub = this._config?.title && floor?.name && this._config.title !== floor.name ? floor.name : T("card.floorplan.sub");
      const head = `<div class="head"><h2>${esc(title)}<small>${esc(sub)}</small></h2></div>`;
      const empty = (key) => { this._points = new Map(); body.innerHTML = `${head}<div class="empty">${esc(T(key))}</div>`; };
      if (!floor) return empty(String(this._config?.plan || "").trim() ? "card.floorplan.missing" : "card.floorplan.none");
      if (!floor.image) return empty("card.floorplan.no_image");
      const image = planImage(floor);
      if (!image.url) return empty(image.failedAt ? "card.floorplan.image_failed" : "card.loading");

      const byIeee = new Map((STORE.data.devices || []).filter((d) => d.status !== "removed").map((d) => [d.ieee, d]));
      const points = Object.entries(floor.positions || {})
        .filter(([ieee, xy]) => byIeee.has(ieee) && Array.isArray(xy) && isNum(xy[0]) && isNum(xy[1]))
        .map(([ieee, xy]) => { const d = byIeee.get(ieee); const [state, text] = planState(d); return { ieee, x: Math.min(1, Math.max(0, xy[0])), y: Math.min(1, Math.max(0, xy[1])), name: nameOf(d), state, text }; });
      this._points = new Map(points.map((p) => [p.ieee, p]));
      const count = (state) => points.filter((p) => p.state === state).length;
      const tone = { ok: C_OK, look: C_WARN, off: C_BAD };
      const shown = this._config?.only_problems ? points.filter((p) => p.state !== "ok") : points;
      // Fine ones first, so a dot that needs a look is never under one that doesn't.
      const order = { ok: 0, look: 1, off: 2 };
      const dots = [...shown].sort((a, b) => order[a.state] - order[b.state]).map((p) => `<button type="button" class="pt ${p.state}${p.x < 0.15 ? " nl" : p.x > 0.85 ? " nr" : ""}" data-pt="${esc(p.ieee)}" style="left:${(p.x * 100).toFixed(2)}%;top:${(p.y * 100).toFixed(2)}%;--c:${tone[p.state]}" aria-label="${esc(T("card.floorplan.dot", { name: p.name, status: p.text }))}"><span class="mark"></span>${this._config?.show_names ? `<span class="nm" aria-hidden="true">${esc(p.name)}</span>` : ""}</button>`).join("");
      const part = (state, key) => `<span class="${state}" style="--c:${tone[state]}"><i class="mark"></i>${esc(T(key, { n: count(state) }))}</span>`;
      const legend = this._config?.show_legend === false ? `<div class="pad"></div>` : points.length
        ? `<div class="legend">${part("ok", "card.floorplan.fine")}${count("look") ? part("look", "card.floorplan.look") : ""}${count("off") ? part("off", "card.floorplan.offline") : ""}</div>`
        : `<div class="empty">${esc(T("card.floorplan.empty"))}</div>`;
      const focused = this._root.activeElement?.dataset?.pt;
      const tip = this._tip;
      // Some browsers send a focusout for the dot this replaces: that one must not close the tooltip.
      this._drawing = true;
      body.innerHTML = `${head}
        <div class="plan" role="group" aria-label="${esc(title)}"><img src="${esc(image.url)}" alt="" draggable="false">${dots}<div class="tip" role="tooltip" hidden></div></div>
        ${legend}`;
      this._drawing = false;
      this._tip = tip;
      // The data arrives while a tooltip is open or a dot has the focus: keep both.
      if (focused) [...this._root.querySelectorAll("[data-pt]")].find((el) => el.dataset.pt === focused)?.focus();
      if (this._tip) this._tipFor(this._tip.ieee, this._tip.by);
    }

    _tipFor(ieee, by) {
      const p = ieee ? this._points?.get(ieee) : null;
      const tip = this._root?.querySelector(".tip");
      this._tip = p ? { ieee, by } : null;
      if (!tip) return;
      this._root.querySelectorAll(".pt.on").forEach((el) => el.classList.remove("on"));
      const dot = p ? [...this._root.querySelectorAll("[data-pt]")].find((el) => el.dataset.pt === ieee) : null;
      // No dot: nothing asked for, or the device is no longer drawn.
      if (!dot) { tip.hidden = true; this._tip = null; return; }
      dot.classList.add("on");
      tip.innerHTML = `<b>${esc(p.name)}</b><span>${esc(p.text)}</span>`;
      tip.className = `tip${p.x < 0.3 ? " left" : p.x > 0.7 ? " right" : ""}${p.y < 0.3 ? " low" : ""}`;
      tip.style.left = `${(p.x * 100).toFixed(2)}%`;
      tip.style.top = `${(p.y * 100).toFixed(2)}%`;
      tip.hidden = false;
    }

    _click(e) {
      const pt = e.target.closest?.("[data-pt]");
      if (!pt) { if (this._tip) this._tipFor(null); return super._click(e); }
      const ieee = pt.dataset.pt;
      // Enter or Space (a click with no pointer), a click after a mouse hover, or a second tap: open the device.
      if (e.detail === 0 || (this._tip?.ieee === ieee && this._tip.by !== "focus")) { this._tipFor(null); go(`${this._panel}/${encodeURIComponent(ieee)}`); return; }
      this._tipFor(ieee, "tap");
    }
  }
  Z2MTrackerFloorplanCard.defaults = { show_legend: true, show_names: false, only_problems: false };
  Z2MTrackerFloorplanCard.titleKey = "card.floorplan.title";

  // ---------------------------------------------------- Zigbee2MQTT update

  // Takes no space until a newer Zigbee2MQTT is waiting. Home Assistant takes a card that is `hidden` off the
  // page but still hands it every new `hass`, so it goes on listening while it is off the page. When that
  // stops, its dashboard is gone: it lets go of the shared data two minutes later.
  const AWAY_MS = 120000;
  class Z2MTrackerUpdateCard extends Z2MBaseCard {
    static getConfigElement() { return editor("z2m-tracker-update-card"); }
    static getStubConfig() { return { max_items: 8 }; }
    getGridOptions() { return { columns: 12, min_columns: 6, rows: "auto" }; }
    getCardSize() { return this.hidden ? 0 : 2 + Math.min(this._shown || 1, 10); }

    set preview(on) { this._preview = on; this._render(); }
    get preview() { return this._preview; }

    set hass(hass) {
      super.hass = hass;
      if (this.isConnected) return;
      attach(this, hass);
      this._away();
    }
    connectedCallback() { clearTimeout(this._gone); super.connectedCallback(); }
    disconnectedCallback() { this._away(); }
    _away() {
      clearTimeout(this._gone);
      this._gone = setTimeout(() => { if (!this.isConnected) super.disconnectedCallback(); }, AWAY_MS);
    }

    _show(on) {
      if (this.hidden === !on) return;
      this.hidden = !on;
      this.dispatchEvent(new CustomEvent("card-visibility-changed", { detail: { value: on }, bubbles: true, composed: true }));
    }

    _render() {
      const cfg = this._cfg;
      const list = Array.isArray(STORE.data?.z2m_updates) ? STORE.data.z2m_updates : [];
      this._show(list.length > 0 || Boolean(this._preview));
      if (this.hidden) return;
      const body = this._shell(cfg.title, `
        .sub { padding: 0 16px 8px; font-size: 14px; color: var(--secondary-text-color); }
        .t2 { white-space: normal; overflow-wrap: anywhere; }
      `);
      if (!body) return;
      const head = `<div class="head"><h2>${esc(cfg.title)}</h2></div>`;
      if (!list.length) { body.innerHTML = `${head}<div class="empty">${esc(T("card.z2m_update.none"))}</div>`; return; }
      const say = (x) => {
        const kind = { new: "new", support: "new", fix: "fix", detect: "fix" }[x.kind];
        const more = x.more > 0 ? ` (${T("card.more", { n: x.more })})` : "";
        return `${kind ? `${T(`card.z2m_update.${kind}`)} · ` : ""}${String(x.text || "").replace(/`/g, "")}${more}`;
      };
      const plain = (icon, color, t1, x) => `<div class="row" role="link" tabindex="0" data-panel style="--c:${color}"><ha-icon icon="${icon}"></ha-icon><div class="t"><div class="t1">${esc(t1)}</div><div class="t2">${esc(say(x))}</div></div></div>`;
      const limit = Math.max(1, Number(cfg.max_items) || 8);
      this._shown = 0;
      const many = list.length > 1;
      body.innerHTML = head + list.map((u) => {
        const rows = [
          ...(u.notes ? [plain("mdi:alert", C_WARN, T("card.z2m_update.notes"), u.notes)] : []),
          ...u.models.map((m) => {
            const names = m.devices.map((x) => x.name).join(", ");
            return m.devices.length === 1 ? this._row(m.devices[0].ieee, "mdi:zigbee", "var(--state-icon-color)", names, say(m)) : plain("mdi:zigbee", "var(--state-icon-color)", names, m);
          }),
          ...(u.adapter ? [plain("mdi:router-wireless", "var(--state-icon-color)", T("card.z2m_update.adapter"), u.adapter)] : []),
        ];
        this._shown += Math.min(rows.length, limit);
        const nets = many ? ` · ${u.networks.map(netLabel).join(", ")}` : "";
        return `<div class="sub">${esc(T("card.z2m_update.waiting", { version: u.latest, old: u.version }) + nets)}</div>${rows.length ? rows.slice(0, limit).join("") + this._more(rows.length - limit) : `<div class="empty">${esc(T("card.z2m_update.nothing"))}</div>`}`;
      }).join("");
    }
  }
  Z2MTrackerUpdateCard.defaults = { max_items: 8 };
  Z2MTrackerUpdateCard.titleKey = "card.z2m_update.title";

  // ------------------------------------------------------------- register

  const CARDS = [
    ["z2m-tracker-battery-card", Z2MTrackerBatteryCard, "Shepherd batteries", "Battery devices, lowest first, with the app's low-battery threshold."],
    ["z2m-tracker-health-card", Z2MTrackerHealthCard, "Shepherd health", "How many devices need attention, are worth a look or are fine, and the top issues."],
    ["z2m-tracker-network-card", Z2MTrackerNetworkCard, "Shepherd network", "Devices, routers, offline, weak spots, channel, coordinator backup and last scan."],
    ["z2m-tracker-device-card", Z2MTrackerDeviceCard, "Shepherd device", "One device: online or offline, battery, signal, last seen, its history and latest events."],
    ["z2m-tracker-score-card", Z2MTrackerScoreCard, "Shepherd mesh score", "A network's score out of 100 as one big number, with what pulls it down most."],
    ["z2m-tracker-incidents-card", Z2MTrackerIncidentsCard, "Shepherd incidents", "The latest incidents: what happened, how long ago and whether it is over."],
    ["z2m-tracker-due-card", Z2MTrackerDueCard, "Shepherd batteries due", "The devices that need a battery soonest, with level and days left."],
    ["z2m-tracker-floorplan-card", Z2MTrackerFloorplanCard, "Shepherd floor plan", "A floor plan from the app with a dot for each device: fine, needs a look or offline."],
    ["z2m-tracker-update-card", Z2MTrackerUpdateCard, "Shepherd Zigbee2MQTT update", "What a waiting Zigbee2MQTT update changes for your devices. Hidden while there is none."],
  ];
  // What the editors' file needs from this one.
  window.Z2MTrackerCards = { STORE, T, nameOf, netLabel, types: CARDS.map((c) => c[0]) };
  window.customCards = window.customCards || [];
  for (const [type, Card, name, description] of CARDS) {
    if (customElements.get(type)) continue;
    customElements.define(type, Card);
    window.customCards.push({ type, name, description, preview: true });
  }
})();
