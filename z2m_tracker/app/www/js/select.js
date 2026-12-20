// Shepherd sidebar script (select): which ticked devices a bulk action applies to. No page access, so node can test it.
// Plain scripts with no build step: they share one global scope and index.html loads them in order.
"use strict";
  // selPlan(action, items, arg) -> { todo: [item], skipped: [[reason, count]] }.
  // Each item holds only the facts the rules need: { ieee, status, type, profile, critical, open: [kind],
  // muted: [[kind, until]], suggests: [task key], tasks: [title] }. arg is the profile to set ("profile"),
  // or { key, title } of the suggested task ("task"). Reasons, in the order they are reported:
  // removed, same, no_problems, not_muted, not_kind, has_task.
  const SEL_REASONS = ["removed", "same", "no_problems", "not_muted", "not_kind", "has_task"];
  const selWhy = (action, x, arg) => {
    const gone = x.status === "removed" || x.type === "Coordinator";
    if (action === "profile") return gone ? "removed" : (x.profile || "default") === arg ? "same" : "";
    if (action === "critical") return gone ? "removed" : x.critical ? "same" : "";
    if (action === "uncritical") return gone ? "removed" : x.critical ? "" : "same";
    if (action === "mute") return (x.open || []).length ? "" : "no_problems";
    if (action === "unmute") return (x.muted || []).length ? "" : "not_muted";
    if (action === "task") return gone ? "removed" : !(x.suggests || []).includes(arg.key) ? "not_kind" : (x.tasks || []).includes(arg.title) ? "has_task" : "";
    return "removed";
  };
  const selPlan = (action, items, arg) => {
    const todo = [], counts = new Map();
    for (const x of items) {
      const why = selWhy(action, x, arg);
      if (why) counts.set(why, (counts.get(why) || 0) + 1); else todo.push(x);
    }
    return { todo, skipped: SEL_REASONS.filter((r) => counts.has(r)).map((r) => [r, counts.get(r)]) };
  };
  // Days left on an ignore that ended at `until` (ISO time), for putting it back: null = forever, 0 = already over.
  const selDaysLeft = (until, now) => (until ? Math.max(0, (new Date(until).getTime() - now) / 86400000) : null);
  if (typeof module !== "undefined") module.exports = { selPlan, selDaysLeft };
