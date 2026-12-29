"""Automations at risk: which automations, scripts and scenes lean on a device that is failing or unreliable.

Pure functions. needs() boils a read of Home Assistant (HomeAssistant.automation_sources, made for the broken
automations check) down to which tracked devices each automation uses and how. That is all that is kept: no
part of a config. rank() puts it beside what the tracker already knows about those devices.

How an automation uses a device:
  "reads"  a trigger, a condition or a wait names it: without it the automation doesn't start or decides wrong
  "acts"   only an action names it: the rest of the automation still runs
  "uses"   a blueprint input names it, which doesn't say what for
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

import automation_refs as refs
from ha_parts import parents
from health import uptime
from storage import is_resting

ROLES = ("reads", "uses", "acts")
# How sure it is to go wrong, worst first: it doesn't work now, it is likely to fail, it fails now and then.
LEVELS = ("now", "likely", "maybe")
MAX_NEEDS = 200
MAX_REASONS = 3

WINDOW_DAYS = 30
# Under a week of watching says nothing about how often a device drops out.
MIN_DAYS = 7
# One long outage is an event, not a habit: two are needed before uptime counts.
MIN_OUTAGES = 2
MANY_OUTAGES = 4
POOR_UPTIME = 95.0
FAIR_UPTIME = 99.0

# Problem kind -> (reason, level, weight inside the level). A problem of any other kind is no risk to an automation.
ALWAYS = {
    "offline": ("offline", "now", 9),
    "silent": ("silent", "now", 8),
    "late": ("silent", "now", 8),
    "replacement_silent": ("silent", "now", 8),
    "flapping": ("flapping", "likely", 9),
    "battery_low": ("battery_low", "likely", 8),
    "battery_soon": ("battery_soon", "maybe", 6),
    "weak_signal": ("weak_signal", "maybe", 5),
}
# Only matters to an automation that goes by what the device reports, or that sends it commands.
READING = {
    "impossible_reading": ("bad_reading", "likely", 7),
    "stuck_measurement": ("bad_reading", "likely", 7),
    "frozen": ("bad_reading", "likely", 7),
    "payload_changed": ("payload_changed", "likely", 7),
}
COMMAND = {"missed_commands": ("missed_commands", "likely", 7)}
# A router with one of these reasons puts what can only be reached through it at risk too.
ROUTER_TROUBLE = frozenset({"offline", "silent", "flapping", "outages"})

CONDITION_KEYS = ("if", "conditions", "while", "until", "wait_for_trigger")
LOGIC_KEYS = ("and", "or", "not")


# ------------------------------------------------------------ what each automation needs


def _action_reads(node: Any, out: refs.References, depth: int = 0) -> None:
    """The conditions and waits between an automation's actions."""
    if depth > refs.MAX_DEPTH:
        return
    if isinstance(node, list):
        for item in node:
            _action_reads(item, out, depth + 1)
        return
    if not isinstance(node, dict) or node.get("enabled") is False:
        return
    if node.get("action") or node.get("service"):
        return  # what is in its data is for the action, whatever the keys are called
    if "condition" in node or any(key in node for key in LOGIC_KEYS):
        refs.walk(node, out, depth)
        return
    for key, value in node.items():
        if key in CONDITION_KEYS:
            refs.walk(value, out, depth + 1)
        elif key not in refs.SKIP_KEYS and isinstance(value, (dict, list)):
            _action_reads(value, out, depth + 1)


def _named(found: refs.References) -> set[str]:
    return found.devices | found.entities | set(found.tied)


def roles(config: Any, services: Any = frozenset()) -> dict[str, str]:
    """Every device id and entity id a config names -> how it is used."""
    if not isinstance(config, dict):
        return {}
    reads = refs.References()
    for key in ("trigger", "triggers", "condition", "conditions"):
        refs.walk(config.get(key), reads, 0)
    for key in ("action", "actions", "sequence"):
        _action_reads(config.get(key), reads)
    out = dict.fromkeys(_named(refs.collect(config, services)), "acts")
    out.update(dict.fromkeys(_named(refs.collect({"use_blueprint": config.get("use_blueprint")}, services)), "uses"))
    out.update(dict.fromkeys(_named(reads), "reads"))
    return out


def needs(read: dict, ieees: dict[str, str], before: list[dict] | None = None) -> list[dict]:
    """The automations, scripts and scenes that use a tracked device: {"entity_id", "kind", "name", "id",
    "off", "needs": {ieee: role}}. ieees: HA device id or entity id -> the tracker's own device. An
    automation Home Assistant wouldn't give this time keeps its row from before."""
    entities = {e["entity_id"]: e for e in read["entities"] if isinstance(e, dict) and e.get("entity_id")}
    by_id = {e["id"]: e for e in entities.values() if e.get("id")}
    # A part of a device (one side of a double switch) is that device.
    ieees = ieees | {part: ieees[whole] for part, whole in parents(read.get("devices")).items() if whole in ieees}

    def owner(ref: str) -> str | None:
        if ref in ieees:
            return ieees[ref]
        entry = by_id.get(ref) or entities.get(ref) or {}
        return ieees.get(entry.get("device_id") or "") or ieees.get(entry.get("entity_id") or "")

    unread = set(read.get("unread") or [])
    out = [row for row in before or [] if row["entity_id"] in unread]
    for source in read["sources"]:
        if source["entity_id"] in unread:
            continue
        if source["kind"] == "scene":
            found = {e: "acts" for e in source.get("entities") or [] if isinstance(e, str)}
        else:
            found = roles(source.get("config"), read["services"])
        used: dict[str, str] = {}
        for ref, role in found.items():
            ieee = owner(ref)
            if ieee and (ieee not in used or ROLES.index(role) < ROLES.index(used[ieee])):
                used[ieee] = role
        if used:
            row = {key: source.get(key) for key in ("entity_id", "kind", "name", "id", "off")}
            out.append({**row, "needs": dict(sorted(used.items())[:MAX_NEEDS])})
    return out


def clean(raw: Any) -> list[dict] | None:
    """The stored rows, or None when Home Assistant hasn't been read for them yet."""
    if not isinstance(raw, list):
        return None
    return [
        row
        for row in raw
        if isinstance(row, dict)
        and isinstance(row.get("entity_id"), str)
        and row.get("kind") in refs.KINDS
        and isinstance(row.get("needs"), dict)
        and all(role in ROLES for role in row["needs"].values())
    ]


# ------------------------------------------------------------ how reliable a device is


def _since(value: Any) -> float | None:
    try:
        return datetime.fromisoformat(str(value)).timestamp()
    except ValueError:
        return None


def device_risk(record: dict, issues: list[dict], now: float) -> dict:
    """{"reasons": [{"k", "level", "w", "for", ...}], "known": bool}, worst reason first. "for" is the
    role a reason is limited to, or None. known: watched long enough to say it doesn't drop out."""
    found: dict[str, dict] = {}

    def add(reason: str, level: str, weight: int, only: str | None = None, **params: Any) -> None:
        found.setdefault(reason, {"k": reason, "level": level, "w": weight, "for": only, **params})

    if record.get("availability") == "offline":
        add(*ALWAYS["offline"])
    for issue in issues:
        kind = issue.get("kind")
        if kind in ALWAYS:
            n = (issue.get("params") or {}).get("n")
            days = {"n": n} if kind == "battery_soon" and isinstance(n, int) else {}
            add(*ALWAYS[kind], **days)
        elif kind in READING:
            add(*READING[kind], only="reads")
        elif kind in COMMAND:
            add(*COMMAND[kind], only="acts")
    first = _since(record.get("first_seen"))
    known = record.get("availability") is not None and first is not None and now - first >= MIN_DAYS * 86400
    if known:
        start = now - WINDOW_DAYS * 86400
        count = sum(1 for o in record.get("outages") or [] if (_since(o.get("start")) or 0) >= start)
        up = uptime(record, now, WINDOW_DAYS)
        if count >= MIN_OUTAGES and up is not None and (up < FAIR_UPTIME or count >= MANY_OUTAGES):
            level = "likely" if up < POOR_UPTIME else "maybe"
            add("outages", level, 6 if level == "likely" else 7, n=count, pct=round(100 - up))
    return {"reasons": sorted(found.values(), key=_severity), "known": known}


def _severity(reason: dict) -> tuple:
    return LEVELS.index(reason["level"]), -reason["w"]


def add_routers(risks: dict[str, dict], points: list[dict]) -> None:
    """Give what can only be reached through a troubled router that router as a reason. points: single_points
    of the networks. A single path alone is no reason: in a small home nearly everything has one."""
    for point in points:
        trouble = [r for r in (risks.get(point["ieee"]) or {}).get("reasons") or [] if r["k"] in ROUTER_TROUBLE]
        if not trouble:
            continue
        for ieee in [*(r["ieee"] for r in point["routers"]), *point["device_list"]]:
            risk = risks.get(ieee)
            if risk and not any(r["k"] == "router" for r in risk["reasons"]):
                reason = {"k": "router", "level": "maybe", "w": 8, "for": None, "router": point["ieee"]}
                risk["reasons"] = sorted([*risk["reasons"], reason], key=_severity)


# ------------------------------------------------------------ the ranking


def _applies(reason: dict, role: str) -> bool:
    return reason["for"] is None or role == "uses" or role == reason["for"]


def rank(rows: list[dict], risks: dict[str, dict]) -> dict:
    """The automations with a real risk, worst first, and how many have none.

    risks: device_risk per device in use. A device that isn't in it (removed, stored, off duty) doesn't
    count. "unknown": no risk found, but a device in it hasn't been watched long enough to say."""
    items = []
    out = {"checked": 0, "fine": 0, "unknown": 0, "off": 0}
    for row in rows:
        used = {ieee: role for ieee, role in row["needs"].items() if ieee in risks}
        if not used:
            continue
        if row.get("off"):
            out["off"] += 1
            continue
        out["checked"] += 1
        weak = []
        for ieee, role in used.items():
            reasons = [r for r in risks[ieee]["reasons"] if _applies(r, role)]
            if reasons:
                weak.append(((*_severity(reasons[0]), ROLES.index(role), ieee), ieee, role, reasons))
        if not weak:
            out["fine" if all(risks[ieee]["known"] for ieee in used) else "unknown"] += 1
            continue
        weak.sort(key=lambda w: w[0])
        order, ieee, role, reasons = weak[0]
        shown = [{k: v for k, v in r.items() if k not in ("level", "w", "for")} for r in reasons[:MAX_REASONS]]
        item = {key: row.get(key) for key in ("entity_id", "kind", "name", "id")}
        item.update(level=reasons[0]["level"], ieee=ieee, role=role, reasons=shown, more=len(weak) - 1)
        # The level first, then whether the automation goes by the device, then how bad it is.
        items.append(((order[0], order[2], order[1], -len(weak), str(row.get("name")).lower()), item))
    items.sort(key=lambda i: i[0])
    return {"items": [item for _, item in items], **out}


def risks_for(rows: list[dict], records: dict[str, dict], issues: list[dict], points: list[dict], now: float) -> dict:
    """device_risk for every device the rows use, with troubled routers taken into account."""
    used = {ieee for row in rows for ieee in row["needs"]}
    by_device: dict[str, list[dict]] = {}
    for issue in issues:
        by_device.setdefault(issue.get("ieee") or "", []).append(issue)
    wanted = used | {point["ieee"] for point in points}
    risks = {
        ieee: device_risk(record, by_device.get(ieee, []), now)
        for ieee in wanted
        if (record := records.get(ieee)) and record.get("status") == "active" and not is_resting(record)
    }
    add_routers(risks, points)
    return risks
