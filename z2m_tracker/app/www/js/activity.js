// Shepherd sidebar script, part 7 of 12 (activity): the Activity view.
// Plain scripts with no build step: they share one global scope. lazy.js loads this one on demand.
"use strict";
  // The Problems view can be switched off in Settings: a browser that remembers it then shows all events.
  const problemsOn = () => state.data?.options?.problem_history !== false;
  const logModeNow = () => (state.logMode === "problems" && !problemsOn() ? "all" : state.logMode);
  // Incidents view: the server groups related problem events per network (incidents.py) and names a likely cause.
  const logModeChips = () => `<div class="chips log-mode" role="group" aria-label="${esc(t("incident.view"))}">${[["all", "incident.mode_all"], ["incidents", "incident.mode_incidents"], ...(problemsOn() ? [["problems", "incident.mode_problems"]] : [])].map(([m, l]) => `<button class="chip" data-act="log-mode" data-mode="${m}" aria-pressed="${logModeNow() === m}">${ic("check", "s18")}${th(l)}</button>`).join("")}</div>`;
  // "z2m_down" is the server's code for any network-level outage. Only a Zigbee2MQTT network has a Zigbee2MQTT to blame.
  const incidentCause = (inc) => inc.cause === "z2m_down" && OTHER_NETS.includes(inc.instance) ? th("incident.cause.network_down", { network: esc(netLabel(inc.instance)) })
    : inc.cause === "router_offline" && inc.router ? th("incident.cause.router_offline", { name: esc(inc.router.name || inc.router.ieee) })
    : inc.cause === "power_loss" && inc.power ? th("incident.cause.power_loss", { area: esc(inc.power.area) })
    : th(`incident.cause.${["z2m_down", "network_wide"].includes(inc.cause) ? inc.cause : "unknown"}`);
  const renderIncidents = () => {
    const list = Array.isArray(state.data.incidents) ? state.data.incidents : [];
    if (!list.length) return `<div class="card">${logModeChips()}${emptyState("check", th("incident.empty"), th("incident.empty_text"))}</div>`;
    const sameDay = (a, b) => fmtDate(a, false) === fmtDate(b, false);
    return `<div class="card">${logModeChips()}${list.map((inc) => {
      const open = state.openIncidents.has(inc.id);
      const when = inc.ongoing ? th("incident.since", { time: esc(fmtTime(inc.start)) })
        : `${esc(fmtTime(inc.start))}–${esc(inc.end && !sameDay(inc.start, inc.end) ? fmtDate(inc.end) : fmtTime(inc.end || inc.last))}`;
      const secs = ((inc.ongoing ? Date.now() : Date.parse(inc.end || inc.last)) - Date.parse(inc.start)) / 1000;
      const counts = inc.affected ? (inc.recovered >= inc.affected ? th("incident.all_back", { n: inc.affected }) : th("incident.some_back", { n: inc.affected, back: inc.recovered })) : th("incident.network_only");
      const color = inc.ongoing ? "var(--error)" : "var(--warning)";
      const evs = Array.isArray(inc.events) ? inc.events : [];
      const members = evs.map((e) => {
        const d = state.byIeee.get(e.ieee);
        const [icon, c] = EVENT_ICON(String(e.kind || ""));
        const who = e.ieee === "network" ? esc(t("net.network", { name: netLabel(e.instance) })) : d ? devLink(e.ieee) : esc(e.name && !IEEE_RE.test(e.name) ? e.name : e.ieee);
        return `<div class="inc-ev"><span class="inc-ic" style="color:${c}">${ic(icon, "s18")}</span><span class="text">${who} ${esc(eventKind(netKind(e)))}</span><time datetime="${esc(e.time)}">${esc(fmtTime(e.time))}</time></div>`;
      }).join("");
      const more = (inc.events_total || 0) > evs.length ? `<div class="inc-ev muted">${th("incident.more_events", { n: inc.events_total - evs.length })}</div>` : "";
      return `<div class="inc${inc.ongoing ? " ongoing" : ""}">
        <button class="log inc-head" type="button" data-act="toggle-incident" data-inc="${esc(inc.id)}" aria-expanded="${open}"><span class="state-ic" style="color:${color}">${ic(inc.ongoing ? "alert-circle" : "history")}</span>
        <span class="text"><span class="t1">${inc.ongoing ? `<span class="pill err">${th("incident.ongoing")}</span> ` : ""}<b>${incidentCause(inc)}</b></span><span class="t2">${esc(fmtDate(inc.start, false))} · ${when}${secs > 0 ? ` · ${esc(span(secs))}` : ""}</span><span class="t2">${counts} · ${th("net.network", { name: esc(netLabel(inc.instance)) })}</span>${inc.cause === "power_loss" && inc.power ? `<span class="t2">${th("incident.power_detail", { n: inc.power.n, area: esc(inc.power.area), seconds: inc.power.seconds })}${inc.power.back_together ? ` ${th("incident.power_back_together")}` : ""}</span>` : ""}</span>
        ${ic(open ? "chevron-up" : "chevron-down", "s18")}</button>
        ${open ? `<div class="inc-events">${members}${more}</div>` : ""}</div>`;
    }).join("")}</div>`;
  };
  // Problems view: every warning with when it opened, when it cleared and how long it lasted (api/problems,
  // problem_history.py). Asked for when it's opened, then again at most once a minute.
  const PH = { data: null, err: null, at: 0, busy: false };
  const problemsLoad = async () => {
    if (PH.busy) return;
    PH.busy = true;
    try { PH.data = await api("api/problems"); PH.err = null; } catch (err) { PH.err = err.message; }
    PH.busy = false; PH.at = Date.now();
    if (state.view === "activity" && logModeNow() === "problems") renderActivity();
  };
  const renderProblems = () => {
    if (Date.now() - PH.at > 60000) queueMicrotask(problemsLoad);
    const card = (body) => `<div class="card">${logModeChips()}${body}</div>`;
    if (!PH.data) return card(PH.err ? `<div class="card-content muted">${esc(PH.err)}</div>` : emptyState("refresh", th("common.loading"), ""));
    const { items, repeats } = PH.data;
    if (!items.length) return card(emptyState("check", th("problems.empty"), th("problems.empty_text")));
    const who = (p) => (p.kind === "reliability_goal" ? p.name : String(p.ieee || "").startsWith("network:") && p.instance ? t("net.network", { name: netLabel(p.instance) }) : nameOf(state.byIeee.get(p.ieee)) || p.name || p.ieee);
    const row = (p, sub, when) => {
      const d = state.byIeee.get(p.ieee), tag = d ? "button" : "div";
      return `<${tag} class="log${d ? " open-btn" : ""}" ${d ? `type="button" data-open="${esc(p.ieee)}"` : ""}><span class="state-ic${p.cleared === null ? " warn" : ""}">${ic(KIND_ICON[p.kind] || "alert")}</span>
        <span class="text"><span class="t1"><b>${esc(who(p))}</b> ${esc(issueLabel(p))}</span><span class="t2">${esc(sub)}</span></span>${when ? `<time datetime="${esc(when)}">${esc(fmtTime(when))}</time>` : ""}</${tag}>`;
    };
    const net = (p) => (multiNet() && p.instance ? netLabel(p.instance) : null);
    const line = (p) => row(p, [p.first ? t("problems.opened", { time: fmtDate(p.first) }) : t("problems.unknown"), p.seconds == null ? null : t(p.cleared ? "problems.lasted" : "problems.so_far", { duration: span(p.seconds) }), net(p)].filter(Boolean).join(" · "), p.cleared);
    const shown = items.slice(0, state.logLimit || LOG_PAGE);
    let day = null;
    const list = shown.map((p) => {
      const head = p.cleared ? fmtDate(p.cleared, false) : t("problems.open"), first = head !== day;
      day = head;
      return `${first ? `<div class="logday">${esc(head)}</div>` : ""}${line(p)}`;
    }).join("");
    return card(`${repeats.length ? `<div class="logday">${th("problems.repeats")}</div>${repeats.map((r) => row(r, [t("problems.times", { n: r.n, duration: span(r.seconds) }), net(r)].filter(Boolean).join(" · "))).join("")}` : ""}${list}
      ${shown.length < items.length ? `<div class="row-actions" style="justify-content:center;padding-top:12px"><button class="btn outlined" data-act="log-more">${th("activity.show_more", { n: Math.min(LOG_PAGE, items.length - shown.length) })}</button></div>` : ""}<p class="tnote">${th("problems.kept")}</p>`);
  };
  const backToHealth = () => `<div class="crumb"><button class="btn" data-view="health">${ic("arrow-left", "s18")}${th("tabs.health")}</button></div>`;
  const renderActivity = () => {
    if (logModeNow() === "problems") { $("#view").innerHTML = backToHealth() + renderProblems(); return; }
    if (state.logMode === "incidents") { $("#view").innerHTML = backToHealth() + renderIncidents(); return; }
    // Opened from a score's "What changed" (one network) or from "Since you last looked" (every network):
    // only the events in that window, until cleared.
    const w = state.logWindow, inWindow = (e) => { const at = Date.parse(e.time); return (!w.net || e.instance === w.net) && at >= w.since && at <= w.until; };
    const windowBar = w ? `<div class="log-window"><span>${w.net ? th("activity.window", { name: esc(netLabel(w.net)), since: esc(chgWhen(w.since)), until: esc(chgWhen(w.until)) }) : th("activity.window_span", { since: esc(chgWhen(w.since)), until: esc(chgWhen(w.until)) })}</span><button class="btn" data-act="log-window-clear">${ic("close", "s18")}${th("activity.window_clear")}</button></div>` : "";
    const all = [...(state.data.events || [])].filter((e) => !w || inWindow(e)).reverse().slice(0, 500);
    const events = all.slice(0, state.logLimit || LOG_PAGE);
    if (!events.length) { $("#view").innerHTML = `${backToHealth()}<div class="card">${logModeChips()}${windowBar}${emptyState("history", th("activity.empty"), th("activity.empty_text"))}</div>`; return; }
    const groups = [];
    events.forEach((e) => { const day = fmtDate(e.time, false); if (!groups.length || groups[groups.length - 1].day !== day) groups.push({ day, items: [] }); groups[groups.length - 1].items.push(e); });
    $("#view").innerHTML = `${backToHealth()}<div class="card">${logModeChips()}${windowBar}${groups.map((g) => `<div class="logday">${esc(g.day)}</div>` + g.items.map((e) => {
      const d = state.byIeee.get(e.ieee);
      const who = e.ieee === "network" ? t("net.network", { name: netLabel(e.instance) }) : e.name && !IEEE_RE.test(e.name) ? e.name : nameOf(d) || e.ieee;
      const [icon, color] = EVENT_ICON(e.kind);
      const tag = d ? "button" : "div";
      // A network's own event already names the network on its first line.
      // Why the network dropped is known some minutes after it is back, so it comes from the outage itself.
      const drop = e.kind === "network online" ? (state.data.bridges?.[e.instance]?.outages || []).find((o) => o.end === e.time && o.cause) : null;
      const sub = [e.detail ? eventDetail(e) : null, drop ? t("drop.cause", { cause: t(`drop.${drop.cause}`) }) : null, e.ieee === "network" ? null : t("net.network", { name: netLabel(e.instance) }), d?.area].filter(Boolean).join(" · ");
      return `<${tag} class="log${d ? " open-btn" : ""}" ${d ? `type="button" data-open="${esc(e.ieee)}"` : ""}><span class="state-ic" style="color:${color}">${ic(icon)}</span>
        <span class="text"><span class="t1"><b>${esc(who)}</b> ${esc(eventKind(netKind(e)))}</span>${sub ? `<span class="t2">${esc(sub)}</span>` : ""}</span>
        <time datetime="${esc(e.time)}">${esc(fmtTime(e.time))}</time></${tag}>`;
    }).join("")).join("")}${events.length < all.length ? `<div class="row-actions" style="justify-content:center;padding-top:12px"><button class="btn outlined" data-act="log-more">${th("activity.show_more", { n: Math.min(LOG_PAGE, all.length - events.length) })}</button></div>` : ""}</div>`;
  };

