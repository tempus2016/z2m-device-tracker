// Shepherd sidebar script (rules): "How alerts work right now", the alert settings said as sentences.
// Plain scripts with no build step: they share one global scope. lazy.js loads this one on demand.
"use strict";
  // alertRules is a pure function of what api/settings returns, plus two facts from the device list
  // (how many devices are critical, and the running pause). It draws nothing and asks for nothing, so
  // node can load this file and test it (tests/test_alert_rules.py).
  //   P    { settings, outbound, checks: [{key, label, event}], muted: [{ieee, kind}], home_assistant,
  //          critical: number or null (not known yet), paused: null or {until, pending} }
  //   t    (key, vars) => text, the page's translate function
  //   fmt  optional { list(items), weekday(0..6, 0 is Monday), time(iso) }
  // Returns { off, lines: [{id, icon, text, edits: [{label, to}], groups?: [{label, items}]}],
  //           warns: [{id, text, to}] }. "to" is a CSS selector inside Settings for the control to edit.
  // Secrets never get here: api/settings sends only "saved" flags and the webhook's host.
  const RULE_CLOCK = /^([01]?\d|2[0-3]):([0-5]\d)$/;
  const RULE_DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
  const RULE_TO = {
    master: '[data-set="alerts_enabled"]', service: "#notifySvc", places: '[data-section="outbound"]',
    quiet: "#quietStart", escalate: "#escSvc", escalateCritical: '[data-set="escalate_critical_only"]',
    offline: '[data-num="offline_alert_minutes"]', critical: '[data-num="critical_offline_minutes"]',
    battery: '[data-num="battery_alert_percent"]', repeat: '[data-num="alert_repeat_hours"]',
    checks: '[data-section="checks"]', offlineCheck: '[data-checksel="offline"]', batteryCheck: '[data-checksel="battery_low"]',
    summary: '[data-set="weekly_summary"]', muted: '[data-section="ignored"]',
  };
  const ruleMinutes = (clock) => { const m = RULE_CLOCK.exec(String(clock ?? "").trim()); return m ? Number(m[1]) * 60 + Number(m[2]) : null; };
  const alertRules = (P, t, fmt = {}) => {
    const s = P?.settings || {}, O = P?.outbound || {};
    const list = fmt.list || ((items) => new Intl.ListFormat("en", { type: "conjunction" }).format(items.map(String)));
    const weekday = fmt.weekday || ((i) => RULE_DAYS[i] || RULE_DAYS[0]);
    const time = fmt.time || ((iso) => String(iso));
    const clock = (h) => `${String(Number(h) || 0).padStart(2, "0")}:00`;
    const span = (minutes) => { const n = Math.max(0, Number(minutes) || 0); return n === 0 ? t("rules.at_once") : n >= 60 && n % 60 === 0 ? t("rules.for_hours", { n: n / 60 }) : t("rules.for_minutes", { n }); };
    const hours = (n) => t("rules.hours", { n });
    const lines = [], warns = [];
    const edit = (label, to) => ({ label: t(`rules.edit.${label}`), to: RULE_TO[to] });
    const warn = (id, to, vars) => warns.push({ id, text: t(`rules.warn.${id}`, vars), to: RULE_TO[to] });

    // What each check does, the same way Settings → Checks shows it.
    const disabled = new Set(s.disabled_checks || []), wanted = new Set(s.notify_checks || []);
    const checks = P?.checks || [];
    const stateOf = (c) => (disabled.has(c.key) ? "off" : wanted.has(c.key) ? "notify" : c.event ? "off" : "show");
    const by = { notify: [], show: [], off: [] };
    for (const c of checks) by[stateOf(c)].push(c);
    const does = (key) => { const c = checks.find((x) => x.key === key); return c ? stateOf(c) : disabled.has(key) ? "off" : wanted.has(key) ? "notify" : "show"; };
    const labels = (items) => items.map((c) => c.label || c.key);

    // The line about what is happening now: mutes and the pause. Shown whether alerts are on or off.
    // Ghost routers on one network share its ieee, so those count by their key.
    const nowLine = () => {
      const muted = P?.muted || [], devices = new Set(muted.map((m) => m.key || m.ieee)).size;
      const parts = [muted.length ? t("rules.muted", { n: devices }) : t("rules.muted_none")];
      const pause = P?.paused;
      parts.push(!pause ? t("rules.not_paused") : pause.until ? t("rules.paused_until", { time: time(pause.until) }) : t("rules.paused"));
      if (pause && Number(pause.pending) > 0) parts.push(t("rules.pause_pending", { n: Number(pause.pending) }));
      return { id: "now", icon: pause ? "bell-off" : "bell", text: parts.join(" "), edits: muted.length ? [edit("muted", "muted")] : [] };
    };

    if (s.alerts_enabled === false) {
      lines.push({ id: "off", icon: "bell-off", text: t("rules.off"), edits: [edit("one", "master")] });
      lines.push(nowLine());
      if (by.notify.length) warn("off_but_notify", "master", { n: by.notify.length });
      return { off: true, lines, warns };
    }

    // Where a message goes. The automation event is not a message, so it is only named when it is all there is.
    const places = [];
    if (s.notify_service) places.push(s.notify_service);
    for (const [key, name] of [["ntfy", "ntfy"], ["telegram", "Telegram"], ["webhook", "webhook"]]) {
      const p = O[key];
      if (p?.enabled && p.ready) places.push(key === "webhook" ? t("rules.webhook", { host: p.url || "" }).replace(/ \(\)$/, "") : name);
      else if (p?.enabled) warn("place_not_ready", "places", { place: name });
    }
    const phone = places.length > 0;
    if (s.persistent_notifications) places.push(t("rules.ha_notification"));
    const where = places.length ? t("rules.to", { places: list(places) }) : s.fire_events !== false ? t("rules.event_only") : t("rules.nowhere");
    if (!places.length) warn(s.fire_events !== false ? "event_only" : "nowhere", "service");
    else if (!phone) warn("ha_only", "service");
    if (P?.home_assistant === false && (s.notify_service || s.persistent_notifications)) warn("no_ha", "places");

    // Quiet hours. The app treats a window whose two times are the same as no window at all.
    const qs = ruleMinutes(s.quiet_start ?? "23:00"), qe = ruleMinutes(s.quiet_end ?? "07:00");
    const quiet = Boolean(s.quiet_hours) && qs !== null && qe !== null && qs !== qe;
    const when = quiet ? t("rules.held", { from: s.quiet_start ?? "23:00", to: s.quiet_end ?? "07:00" }) : t("rules.any_time");
    if (s.quiet_hours && !quiet) warn("quiet_same", "quiet");
    if (quiet) { const length = (qe - qs + 1440) % 1440; if (length >= 1080) warn("quiet_long", "quiet", { hours: Math.round(length / 60), to: s.quiet_end ?? "07:00" }); }

    // Escalation to a second person.
    const critical = typeof P?.critical === "number" ? P.critical : null;
    const escOn = Boolean(s.escalate_enabled), escAll = s.escalate_critical_only === false;
    const esc = escOn && s.escalate_service ? t("rules.then", { service: s.escalate_service, after: hours(Number(s.escalate_hours ?? 2)) }) : "";
    if (escOn && !s.escalate_service) warn("escalate_no_service", "escalate");
    else if (escOn && s.escalate_service === s.notify_service) warn("escalate_same", "escalate");
    if (escOn && !escAll && critical === 0) warn("escalate_no_critical", "escalateCritical");

    const sentence = (head, parts) => `${head}: ${parts.filter(Boolean).join(", ")}.`;
    const offline = does("offline");
    const delivery = [edit("where", "service")].concat(quiet || s.quiet_hours ? [edit("quiet", "quiet")] : [], escOn ? [edit("escalate", "escalate")] : []);

    if (critical) {
      if (offline === "notify") {
        lines.push({ id: "critical", icon: "alert", edits: [edit("delay", "critical"), edit("where", "service")].concat(escOn ? [edit("escalate", "escalate")] : []),
          text: sentence(t("rules.critical_head", { n: critical }), [t("rules.offline", { delay: span(s.critical_offline_minutes ?? 5) }), t(quiet ? "rules.even_quiet" : "rules.any_time"), where, esc]) });
        if (Number(s.critical_offline_minutes ?? 5) >= Number(s.offline_alert_minutes ?? 60)) warn("critical_not_sooner", "critical");
      } else {
        lines.push({ id: "critical", icon: "alert", text: t("rules.critical_silent", { n: critical }), edits: [edit("check", "offlineCheck")] });
        warn("critical_silent", "offlineCheck", { n: critical });
      }
    }
    const head = t(critical ? "rules.others_head" : "rules.all_head");
    if (offline === "notify") lines.push({ id: "offline", icon: "lan-disconnect", edits: [edit("delay", "offline")].concat(delivery), text: sentence(head, [t("rules.offline", { delay: span(s.offline_alert_minutes ?? 60) }), when, where, escAll ? esc : ""]) });
    else lines.push({ id: "offline", icon: "lan-disconnect", edits: [edit("check", "offlineCheck")], text: t(offline === "off" ? "rules.offline_off" : "rules.offline_show") });

    const battery = does("battery_low"), percent = Number(s.battery_alert_percent ?? 15), repeat = Number(s.alert_repeat_hours ?? 24);
    if (battery === "notify") lines.push({ id: "battery", icon: "battery-alert-variant-outline", edits: [edit("level", "battery"), edit("repeat", "repeat")], text: sentence(t("rules.battery_head", { percent }), [t("rules.battery_once"), repeat > 0 ? t("rules.battery_repeat", { after: hours(repeat) }) : t("rules.battery_every"), when, where]) });
    else lines.push({ id: "battery", icon: "battery-alert-variant-outline", edits: [edit("check", "batteryCheck")], text: t(battery === "off" ? "rules.battery_off" : "rules.battery_show", { percent }) });

    // Every other check, counted, with the names behind a "show" link.
    const rest = (items) => items.filter((c) => c.key !== "offline" && c.key !== "battery_low");
    const also = rest(by.notify), show = rest(by.show), off = rest(by.off);
    const groups = [["notify", also], ["show", show], ["off", off]].filter(([, items]) => items.length).map(([k, items]) => ({ label: t(`rules.group.${k}`, { n: items.length }), items: labels(items) }));
    if (s.expected_outages !== false && does("network_offline") === "notify") groups.push({ label: t("rules.group.expected"), items: [] });
    lines.push({ id: "checks", icon: "checkbox-marked-outline", edits: [edit("one", "checks")], groups,
      text: [also.length ? t("rules.also", { n: also.length }) : "", t("rules.show_only", { n: show.length }), off.length ? t("rules.switched_off", { n: off.length }) : ""].filter(Boolean).join(" ") });

    const hour = clock(s.summary_hour ?? 9);
    const summary = s.weekly_summary && s.daily_summary ? t("rules.summary_both", { day: weekday(Number(s.summary_day ?? 0)), time: hour })
      : s.weekly_summary ? t("rules.summary_weekly", { day: weekday(Number(s.summary_day ?? 0)), time: hour })
      : s.daily_summary ? t("rules.summary_daily", { time: hour }) : t("rules.summary_none");
    lines.push({ id: "summary", icon: "calendar-clock", text: summary, edits: [edit("one", "summary")] });
    lines.push(nowLine());
    return { off: false, lines, warns };
  };
  if (typeof module !== "undefined" && module.exports) module.exports = { alertRules, ruleMinutes, RULE_TO };
