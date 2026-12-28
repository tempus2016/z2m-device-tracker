// Shepherd sidebar script (goals): the Reliability goals card on Upkeep > Review and its dialog. Loaded on demand (lazy.js).
// Plain scripts with no build step: they share one global scope and index.html loads them in order.
"use strict";
  // ------------------------------------------------------------ reliability goals
  // api/goals (reliability_goals.py) does the sums. The answer is kept for a minute in state.goals.
  const RG_KEEP_MS = 60000, RG_START = 99.5;
  const RG_PILL = { on_course: "ok", behind: "warn", close: "warn", missed: "err", early: "" };
  const rgLoad = async () => {
    const s = (state.goals ||= {});
    if (s.busy) return;
    s.busy = true;
    try { s.data = await api("api/goals"); s.error = null; } catch (err) { s.error = err.message; }
    s.busy = false; s.at = Date.now();
    if (state.view === "upkeep" && state.sub.upkeep === "review") render();
  };
  const rgShown = (g) => goalName(g.kind, g.name);
  const rgKind = (g) => (["area", "z2m", "storage"].includes(g.kind) ? t(`goals.kind.${g.kind}`) : "");
  // A past month as met or missed, in words as well as in colour.
  const rgMonth = (m) => {
    const said = m.met === null ? t("goals.month_unknown") : t(m.met ? "goals.month_met" : "goals.month_missed", { percent: num2(m.percent), goal: num2(m.goal) });
    const worst = m.worst.length ? t("goals.month_worst", { names: listOf(m.worst.map((w) => `${w.name} (${spanExact(w.seconds)})`)) }) : "";
    return `<li><span class="pill ${m.met === null ? "" : m.met ? "ok" : "err"}">${ic(m.met === null ? "help-circle-outline" : m.met ? "check" : "close")}${esc(rvMonth(m.month))}</span><span>${esc([said, worst].filter(Boolean).join(" "))}</span></li>`;
  };
  const rgGoal = (g) => {
    const n = g.now, name = rgShown(g), empty = !n || (!n.counting && !n.devices);
    const head = `<div class="rg-head"><div class="text"><h3 class="t1">${esc(name)}${n && !empty ? ` <span class="pill ${RG_PILL[n.status]}">${th(`goals.status.${n.status}`)}</span>` : ""}</h3>
        <div class="t2">${esc([rgKind(g), t("goals.goal", { goal: num2(g.percent) }), n && !empty ? t("goals.devices", { n: n.counting }) : ""].filter(Boolean).join(" · "))}</div></div>
      <span class="acts"><button class="btn" data-act="goal-edit" data-id="${esc(g.id)}" aria-label="${esc(`${t("goals.edit")}: ${name}`)}">${th("goals.edit")}</button><button class="btn" data-act="goal-remove" data-id="${esc(g.id)}" aria-label="${esc(`${t("common.remove")}: ${name}`)}">${th("common.remove")}</button></span></div>`;
    let body = `<p class="rg-line">${th(g.month ? "goals.empty" : "goals.waiting")}</p>`;
    if (!empty) {
      const used = n.allowed ? Math.min(100, (100 * n.down) / n.allowed) : 0;
      const month = rvMonth(g.month), over = n.down - n.allowed;
      const left = n.status === "missed" ? t("goals.over", { span: spanExact(Math.max(60, over)), allowed: spanExact(n.allowed) }) : t("goals.left", { span: spanExact(n.left), allowed: spanExact(n.allowed) });
      body = `<p class="rg-line"><b>${esc(n.percent === null ? t("goals.no_percent") : t("goals.online", { percent: num2(n.percent) }))}</b> <span class="muted">${esc(t("goals.so_far", { month }))}</span></p>
        <div class="bar" role="img" aria-label="${esc(t("goals.used", { percent: Math.round(used) }))}"><i class="${RG_PILL[n.status]}" style="width:${used.toFixed(1)}%"></i></div>
        <p class="rg-line">${esc(left)}${n.counting > 1 ? ` <span class="muted">${th("goals.together")}</span>` : ""}</p>
        ${n.worst.length ? `<div class="rg-sub">${th("goals.worst")}</div><ul class="rg-list">${n.worst.map((w) => `<li><button type="button" class="link-btn open-btn" data-open="${esc(w.ieee)}">${esc(w.name)}</button><span class="tnum">${esc(w.seconds < 60 ? t("goals.under_minute") : spanExact(w.seconds))}</span></li>`).join("")}${n.more ? `<li class="muted">${th("health.n_more", { n: n.more })}</li>` : ""}</ul>` : ""}
        ${n.unknown >= 600 ? `<p class="rg-line muted">${th("goals.unknown", { span: esc(spanExact(n.unknown)) })}</p>` : ""}`;
    }
    const met = g.months.filter((m) => m.met).length, judged = g.months.filter((m) => m.met !== null).length;
    const past = g.months.length ? `<details class="rg-past" ${state.goals.open?.has(g.id) ? "open" : ""} data-goal="${esc(g.id)}"><summary>${esc(judged ? t("goals.past", { met, n: judged }) : t("goals.past_none"))}</summary><ul class="rg-months">${g.months.map(rgMonth).join("")}</ul></details>` : "";
    return `<div class="rg-goal">${head}${body}${past}</div>`;
  };
  const goalsCard = () => {
    const s = (state.goals ||= {}), d = s.data;
    if (!s.at || Date.now() - s.at > RG_KEEP_MS) rgLoad();
    const list = d?.goals || [];
    const body = !d ? `<div class="card-content muted">${s.error ? esc(s.error) : th("common.loading")}</div>`
      : list.length ? list.map(rgGoal).join("") : `<div class="card-content muted">${th("goals.none")}</div>`;
    const full = d && list.length >= d.max, can = d && !full && d.groups.length;
    return `<div class="card" id="goalsCard"><div class="card-header">${ic("heart-pulse")}<div><h2 class="ch">${th("goals.title")}</h2><small>${th("goals.sub")}</small></div></div>${body}
      ${list.length ? `<p class="tnote">${th("goals.how")}</p>` : ""}${full ? `<p class="tnote">${th("goals.full", { n: d.max })}</p>` : ""}
      ${can ? `<div class="card-actions"><button class="btn" data-act="goal-add">${ic("plus", "s18")}${th("goals.add")}</button></div>` : ""}</div>`;
  };
  // What a percentage means: the offline time it leaves in a 30-day month.
  const rgHint = (value, n) => {
    const p = Number(value), [low, high] = state.goals.data.range;
    if (!value || !(p >= low && p <= high)) return t("goals.range", { low: num2(low), high: num2(high) });
    const each = (30 * 86400 * (100 - p)) / 100;
    return n > 1 ? t("goals.hint_many", { each: spanExact(each), all: spanExact(each * n), n }) : t("goals.hint", { each: spanExact(each) });
  };
  const goalDialog = async (goal) => {
    const d = state.goals?.data;
    if (!d) return;
    const groups = d.groups, form = { pick: 0, percent: goal ? goal.percent : RG_START };
    const option = (g, i) => `<option value="${i}">${esc(goalName(g.kind, g.name))} (${g.n})</option>`;
    const under = (kinds, label) => { const own = groups.map((g, i) => [g, i]).filter(([g]) => kinds.includes(g.kind)); return !own.length ? "" : label ? `<optgroup label="${esc(label)}">${own.map(([g, i]) => option(g, i)).join("")}</optgroup>` : own.map(([g, i]) => option(g, i)).join(""); };
    let problem = "";
    // A refused choice opens again with what was picked and the reason above it.
    for (;;) {
      const count = () => (goal ? goal.now?.counting || 1 : groups[form.pick].n);
      const answer = confirmDialog({ title: goal ? t("goals.edit_title", { name: rgShown(goal) }) : t("goals.add"), ok: t("common.save"), filled: true,
        html: `${problem ? `<div class="alert" style="--a:var(--error)" role="alert">${ic("alert-circle")}<div class="body">${esc(problem)}</div></div>` : ""}<div class="form">
          ${goal ? "" : `<label class="wide">${th("goals.for")}<select class="field" id="rgGroup">${under(["all", "critical"])}${under(["area"], t("goals.kind.area"))}${under(["z2m"], t("goals.kind.z2m"))}${under(["storage"], t("goals.kind.storage"))}</select></label>`}
          <label class="wide">${th("goals.percent")}<input class="field" id="rgPercent" type="number" inputmode="decimal" min="${d.range[0]}" max="${d.range[1]}" step="0.01" value="${esc(form.percent)}" aria-describedby="rgHint"></label></div>
          <p class="muted" id="rgHint" aria-live="polite">${esc(rgHint(form.percent, count()))}</p>` });
      const pick = $("#rgGroup"), percent = $("#rgPercent");
      const hint = () => { if (pick) form.pick = Number(pick.value); form.percent = percent.value; $("#rgHint").textContent = rgHint(form.percent, count()); };
      if (pick) { pick.value = String(form.pick); pick.addEventListener("change", hint); }
      percent.addEventListener("input", hint);
      if (!(await answer)) return;
      const { kind, net, target } = goal || groups[form.pick];
      try { await api("api/goals", { kind, net, target, percent: form.percent === "" ? null : Number(form.percent) }); snack(t("common.saved")); state.goals.at = 0; await rgLoad(); return; }
      catch (err) { problem = err.message; }
    }
  };
  const rgOf = (b) => state.goals?.data?.goals.find((g) => g.id === b.dataset.id);
  Object.assign(actions, {
    "goal-add"() { return goalDialog(null); },
    "goal-edit"(b) { const g = rgOf(b); return g && goalDialog(g); },
    async "goal-remove"(b) {
      const g = rgOf(b);
      if (!g || !(await confirmDialog({ title: t("goals.remove_title"), ok: t("common.remove"), danger: true, html: `<p>${th("goals.remove_text", { name: esc(rgShown(g)) })}</p>` }))) return;
      try { await api("api/goals/remove", { id: g.id }); snack(t("goals.removed")); } catch (err) { snack(err.message, ERR_MS); }
      await rgLoad();
    },
  });
  // The page is drawn again every minute: past months that were opened stay open.
  document.addEventListener("toggle", (e) => {
    const id = e.target.dataset?.goal;
    if (!id) return;
    const open = (state.goals.open ||= new Set());
    if (e.target.open) open.add(id); else open.delete(id);
  }, true);
