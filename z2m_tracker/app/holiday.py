"""Holiday check: what is likely to fail while nobody is home.

Pure functions over the page data (Tracker.snapshot_json, decoded) and two dates: no I/O, no clock.
Nothing is worked out twice: battery estimates, health issues, routers with no way around them and
maintenance due dates are the ones the page already shows.

The trip dates are sensitive. They come in with one request, are used here and are not kept: they
must never reach a log, a stored file, a notification or MQTT, and no error text repeats them.

One row per device, with every reason found
-------------------------------------------
Rank 3, likely to fail (or already has):
- offline         offline now, or silent for far longer than usual
- battery_low     the device says low, or its level is at or under its battery limit
- battery_out     the estimate ends on or before the return date
- network_offline a whole network is offline (a row without a device)
Rank 2, worth a look:
- dropping        flapping now, or DROPS or more outages in the last 30 days
- battery_close   the estimate ends soon after the return date: too close to count on
- battery_level   at or under LOW_LEVEL % with no estimate
- weak_signal, signal_drop   the health checks of the same names
- only_path       a router that is the only way to the coordinator for MANY or more devices
- maintenance     a task that is overdue or falls due before the return

Safety sensors (leak, smoke, gas, CO) come first, then rank, then critical devices, then what comes
soonest. Batteries that can't be judged are listed with why: they are never counted as fine. Devices
in storage or off duty are left out, and so is a problem the user ignored on a device (counted).
"""

from __future__ import annotations

import math
import re
from collections.abc import Callable, Iterable
from datetime import date, datetime
from typing import Any

from health import active_mutes, limit_of
from reporting_profiles import group_of
from storage import is_resting

MAX_DAYS = 366
# Past this many days to the return, a battery estimate is a rough guess.
LONG_DAYS = 90
LOW_LEVEL = 25
DROPS = 4
DROP_DAYS = 30
MANY = 5
SAFETY_GROUPS = frozenset({"leak", "smoke"})
ZIGBEE = frozenset({"zigbee"})

RANK = {
    "network_offline": 3,
    "offline": 3,
    "battery_low": 3,
    "battery_out": 3,
    "dropping": 2,
    "only_path": 2,
    "maintenance": 2,
    "battery_close": 2,
    "battery_level": 2,
    "weak_signal": 2,
    "signal_drop": 2,
}
_ORDER = {kind: turn for turn, kind in enumerate(RANK)}
# The health checks a reason can only come from: with the check off there is nothing to say about it.
_FROM_CHECKS = ("weak_signal", "signal_drop")


def trip(leave: Any, back: Any, today: date) -> tuple[tuple[int, int] | None, str | None]:
    """((days until leaving, days until the return), None), or (None, what is wrong).

    The texts name the rule and never the dates."""
    days = []
    for value in (leave, back):
        try:
            if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value, re.ASCII):
                raise ValueError
            days.append((date.fromisoformat(value) - today).days)
        except ValueError:
            return None, "Enter both dates"
    if days[0] < 0:
        return None, "The leaving date is in the past"
    if days[1] < days[0]:
        return None, "The return date is before the leaving date"
    if days[1] > MAX_DAYS:
        return None, "The return date is more than a year away"
    return (days[0], days[1]), None


def margin(until_back: int) -> int:
    """Days past the return that an estimate must still cover: a quarter of the time, at least a week."""
    return max(7, math.ceil(until_back / 4))


def _number(value: Any) -> float | None:
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) else None


def _drops(device: dict, now: float) -> int:
    count = 0
    for outage in device.get("outages") or []:
        try:
            age = now - datetime.fromisoformat(outage["start"]).timestamp()
        except (KeyError, TypeError, ValueError):
            continue
        if 0 <= age <= DROP_DAYS * 86400:
            count += 1
    return count


def _battery(device: dict, options: dict, leaving: int, back: int, fresh: bool) -> tuple[dict | None, dict | None]:
    """(reason, None), (None, why it can't be judged) or (None, None) when the estimate covers the trip."""
    info = device["battery_record"]
    metrics = device.get("metrics") or {}
    charge = bool(info.get("rechargeable"))
    if fresh:
        # Changed since its last reading: the old level says nothing about the new battery.
        return None, {"why": "new_battery"}
    if info.get("unreliable"):
        return None, {"why": "unreliable"}
    level, left = _number(device.get("battery")), _number(metrics.get("battery_estimate_days"))
    under = level is not None and level <= limit_of(device, options, "battery_percent")
    facts = {"charge": charge, "level": None if level is None else round(level)}
    if under or device.get("battery_low") is True:
        # The device's own low battery flag can be set while its level still reads high: then no level is given.
        return {"kind": "battery_low", **facts, "level": facts["level"] if under else None, "days": 0}, None
    if left is not None:
        days = max(0, round(left))
        if left <= back:
            return {"kind": "battery_out", **facts, "days": days, "before": left <= leaving}, None
        if left <= back + margin(back):
            return {"kind": "battery_close", **facts, "days": days}, None
        return None, None
    if metrics.get("battery_trust"):
        return None, {"why": "untrusted"}
    if level is None:
        return None, {"why": "no_level"}
    if level <= LOW_LEVEL:
        return {"kind": "battery_level", **facts}, None
    return None, {"why": "no_estimate", "level": round(level)}


def _reasons(device: dict, now: float, paths: dict[str, dict], tasks: dict[str, list[dict]], back: int) -> list[dict]:
    """Every reason but the battery's."""
    ieee = device["ieee"]
    issues = {issue["kind"]: issue for issue in device.get("issues") or []}
    out: list[dict] = []
    if device.get("availability") == "offline" or issues.keys() & {"offline", "silent"}:
        out.append({"kind": "offline"})
    drops = _drops(device, now)
    if drops >= DROPS or "flapping" in issues:
        out.append({"kind": "dropping", "n": drops})
    for kind in _FROM_CHECKS:
        if kind in issues:
            # The page has the words for the check's own message (Zigbee and Wi-Fi differ).
            out.append({"kind": kind, "issue": {k: issues[kind].get(k) for k in ("msg", "params", "detail")}})
    if ieee in paths:
        out.append({"kind": "only_path", "n": paths[ieee]["devices"] + len(paths[ieee]["routers"])})
    for task in tasks.get(ieee, []):
        if task["days"] <= back:
            out.append({"kind": "maintenance", "title": task["title"], "days": task["days"]})
    return out


# The health check whose "Ignore" on a device also silences the reason.
_MUTED_BY = {
    "offline": ("offline", "silent"),
    "dropping": ("flapping",),
    "battery_low": ("battery_low",),
    "battery_level": ("battery_low",),
    "battery_out": ("battery_soon",),
    "battery_close": ("battery_soon",),
    "weak_signal": ("weak_signal",),
    "signal_drop": ("signal_drop",),
    "only_path": ("single_point",),
    "maintenance": ("maintenance_due",),
}


def build(
    page: dict,
    leaving: int,
    back: int,
    now: float,
    options: dict,
    fresh: Iterable[str] = (),
    protocol_of: Callable[[Any], str] = lambda instance: "zigbee",
) -> dict[str, Any]:
    """The report for a trip that starts in `leaving` days and ends in `back` days (see trip()).

    page: the decoded page data. fresh: devices whose battery was changed since their last reading."""
    fresh = set(fresh)
    in_use = [
        d
        for d in page["devices"]
        if d.get("status") == "active" and d.get("type") != "Coordinator" and not d.get("frozen")
    ]
    devices = [d for d in in_use if not is_resting(d)]
    points = page.get("single_points") or {}
    paths = {x["ieee"]: x for rows in points.values() for x in rows if x["devices"] + len(x["routers"]) >= MANY}
    tasks: dict[str, list[dict]] = {}
    for task in page.get("maintenance") or []:
        tasks.setdefault(task["ieee"], []).append(task)

    rows, unknown = [], []
    counts = {"devices": len(devices), "batteries": 0, "safety": 0, "tasks": 0, "resting": len(in_use) - len(devices)}
    ignored = 0
    for device in devices:
        ieee = device["ieee"]
        safety = group_of(device.get("kind")) in SAFETY_GROUPS
        counts["safety"] += safety
        counts["tasks"] += len(tasks.get(ieee, []))
        found = _reasons(device, now, paths, tasks, back)
        why = None
        if device.get("battery_record"):
            counts["batteries"] += 1
            reason, why = _battery(device, options, leaving, back, ieee in fresh)
            if reason:
                found.append(reason)
        muted = set(active_mutes(device, now))
        kept = [r for r in found if not muted.intersection(_MUTED_BY[r["kind"]])]
        ignored += len(found) - len(kept)
        who = {"ieee": ieee, "safety": safety, "critical": bool(device.get("critical"))}
        if kept:
            kept.sort(key=lambda r: (-RANK[r["kind"]], _ORDER[r["kind"]], r.get("days", 0)))
            rows.append({**who, "rank": RANK[kept[0]["kind"]], "reasons": kept})
        if why:
            unknown.append({**who, **why})
    for bt in page.get("instances") or []:
        if ((page.get("bridges") or {}).get(bt) or {}).get("state") == "offline":
            rows.append(
                {
                    "ieee": None,
                    "network": bt,
                    "safety": False,
                    "critical": True,
                    "rank": RANK["network_offline"],
                    "reasons": [{"kind": "network_offline"}],
                }
            )

    def soonest(row: dict) -> float:
        return min((r["days"] for r in row["reasons"] if "days" in r), default=0)

    # A stable sort on top of the page's own device order, so equal rows never swap places.
    rows.sort(
        key=lambda r: (not r["safety"], -r["rank"], not r["critical"], _ORDER[r["reasons"][0]["kind"]], soonest(r))
    )
    unknown.sort(key=lambda r: (not r["safety"], not r["critical"], r["why"]))
    scans = page.get("networkmap") or {}
    zigbee = [bt for bt in page.get("instances") or [] if protocol_of(bt) in ZIGBEE]
    disabled = set(options.get("disabled_checks") or [])
    return {
        "rows": rows,
        "unknown": unknown,
        "checked": counts,
        "ignored": ignored,
        "days": back - leaving + 1,
        "long": back > LONG_DAYS,
        "no_scan": [bt for bt in zigbee if not (scans.get(bt) or {}).get("scanned_at")],
        "checks_off": [kind for kind in _FROM_CHECKS if kind in disabled],
    }
