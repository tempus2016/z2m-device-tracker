"""How many end devices each router and coordinator carries, and whether it is about to run out of room.

Pure functions over the stored routing scans: no I/O, no clock.

A router keeps its battery devices in a child table of a fixed size. When it is full, a device that
wants to join through it is turned away. No network tells Shepherd how big that table is, so nothing
here is a measured limit: DEFAULT_LIMITS are cautious guides, and the user can set another number per
device (the "max_children" limit).

What counts
-----------
- A scan stores the parent of each device it saw. Only end devices count: a router's place in another
  router's table is not one of its child slots.
- A scan that saw clearly fewer end devices than the network's scans usually do is partial (a router
  didn't answer, or the scan was cut short) and is left out whole.
- `children` is the middle value of the last CURRENT_SCANS scans, so one odd scan changes nothing.
- The trend is the median slope between the days' counts (Theil-Sen), which one odd day can't bend.
  Days on which a router shows no device at all while other days show some are left out: far more
  often it didn't answer than that it lost every device.
- A guide the router has already passed was too low for it. It then says nothing about how much room
  is left, so only a limit the user set can still raise the problem.
"""

from __future__ import annotations

from datetime import datetime
from math import ceil
from statistics import median
from typing import Any

# Guides, not measurements. Thread: OpenThread's default child table. Zigbee tables differ per model.
DEFAULT_LIMITS = {"matter": {"Router": 10, "Coordinator": 10}, "zigbee": {"Router": 20, "Coordinator": 32}}
LIMIT_MIN, LIMIT_MAX = 1, 250

CURRENT_SCANS = 3
# "Nearly full" from this share of the limit.
NEAR_SHARE = 0.9
# A scan with fewer end devices than this share of the usual number is partial.
PARTIAL_SHARE = 0.7

TREND_DAYS = 60
TREND_MIN_DAYS = 5
TREND_MIN_SPAN = 7.0
# The count must have grown by at least this many, and be at least this share of the limit already.
TREND_MIN_GROWTH = 3
TREND_MIN_SHARE = 0.5
FORECAST_DAYS = 30
# Older scans say nothing about today.
STALE_DAYS = 30


def default_limit(protocol: str, kind: str) -> int:
    kinds = DEFAULT_LIMITS.get(protocol, DEFAULT_LIMITS["zigbee"])
    return kinds.get(kind, kinds["Router"])


def _ts(value: Any) -> float | None:
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def counts(scans: list[dict], types: dict[str, str]) -> list[tuple[float, dict[str, int]]]:
    """(time, {router: end devices on it}) per usable scan, oldest first."""
    rows = []
    for scan in scans:
        at = _ts(scan.get("at"))
        if at is None:
            continue
        row: dict[str, int] = {}
        for child, parent in (scan.get("parents") or {}).items():
            if types.get(child) == "EndDevice" and types.get(parent[0]) in ("Router", "Coordinator"):
                row[parent[0]] = row.get(parent[0], 0) + 1
        rows.append((at, row))
    rows.sort(key=lambda r: r[0])
    out = []
    totals = [sum(row.values()) for _, row in rows]
    for n, item in enumerate(rows):
        # Against the scans around it, so a network that grew isn't judged by what it was long ago.
        usual = median(totals[max(0, n - 4) : n + 5])
        if totals[n] and totals[n] >= usual * PARTIAL_SHARE:
            out.append(item)
    return out


def _daily(points: list[tuple[float, int]], now: float) -> list[tuple[float, float]]:
    """One (days ago, middle count) per day: a day with ten scans weighs no more than one with one."""
    days: dict[int, list[tuple[float, int]]] = {}
    for at, n in points:
        if n and now - at <= TREND_DAYS * 86400:
            days.setdefault(int(at // 86400), []).append((at, n))
    return [(median(a for a, _ in day) / 86400, median(n for _, n in day)) for _, day in sorted(days.items())]


def growth(points: list[tuple[float, int]], now: float) -> float | None:
    """Devices gained per day when the count keeps growing, else None."""
    days = _daily(points, now)
    if len(days) < TREND_MIN_DAYS or days[-1][0] - days[0][0] < TREND_MIN_SPAN:
        return None
    first, last = median(n for _, n in days[:2]), median(n for _, n in days[-2:])
    middle = days[len(days) // 2][1]
    # One batch of new devices long ago is not a trend: it must still be growing in the newer half.
    if last - first < TREND_MIN_GROWTH or last <= middle:
        return None
    slope = median((b[1] - a[1]) / (b[0] - a[0]) for i, a in enumerate(days) for b in days[i + 1 :] if b[0] > a[0])
    return slope if slope > 0 else None


def loads(
    scans: list[dict], types: dict[str, str], limits: dict[str, int], protocol: str, now: float
) -> dict[str, dict]:
    """{ieee: row} for every router and coordinator with end devices on it.

    types: {ieee: "Router" | "Coordinator" | "EndDevice"} for the network's devices. limits: the user's own.
    Each row: children, limit, own (the user set the limit), scans (used), state and days (to the limit,
    for "filling"). state: "few_scans", "room", "above_guide", "filling", "near" or "full".
    """
    rows = counts(scans, types)
    if not rows or now - rows[-1][0] > STALE_DAYS * 86400:
        return {}
    out: dict[str, dict] = {}
    for ieee in sorted({i for _, row in rows for i in row}):
        points = [(at, row.get(ieee, 0)) for at, row in rows]
        recent = sorted(n for _, n in points[-CURRENT_SCANS:])
        children = recent[(len(recent) - 1) // 2]
        if not children:
            continue
        own = ieee in limits
        limit = limits[ieee] if own else default_limit(protocol, types[ieee])
        row = {"children": children, "limit": limit, "own": own, "scans": len(points), "state": "room"}
        if len(points) < CURRENT_SCANS:
            row["state"] = "few_scans"
        elif children > limit and not own:
            row["state"] = "above_guide"
        elif children >= limit:
            row["state"] = "full"
        elif children >= ceil(limit * NEAR_SHARE):
            row["state"] = "near"
        elif children >= limit * TREND_MIN_SHARE and (slope := growth(points, now)):
            days = max(2, ceil((limit - children) / slope))
            if days <= FORECAST_DAYS:
                row.update(state="filling", days=days)
        out[ieee] = row
    return out


def problem(row: dict | None) -> dict | None:
    """The router_filling problem for one row: {"title", "detail", "msg", "params"}, or None."""
    if not row or row["state"] not in ("near", "full", "filling"):
        return None
    n, limit = row["children"], row["limit"]
    whose = "limit you set" if row["own"] else "guide limit"
    params = {"n": n, "limit": limit}
    fix = "Another router nearby gives new devices somewhere to go."
    if not row["own"]:
        fix += " The real limit depends on the model: set your own on the device's page."
    msg = "router_filling_soon" if row["state"] == "filling" else "router_filling"
    if row["state"] == "filling":
        params["days"] = row["days"]
        detail = (
            f"{n} end devices connect through it and the number keeps growing. At this pace it reaches the "
            f"{whose} of {limit} in about {row['days']} days. {fix}"
        )
    else:
        detail = f"{n} end device{'' if n == 1 else 's'} connect{'s' if n == 1 else ''} through it; the {whose} is {limit}. When a router is full, it turns new devices away. {fix}"
    return {
        "title": "Router filling up",
        "detail": detail,
        "msg": msg + ("_own" if row["own"] else ""),
        "params": params,
    }
