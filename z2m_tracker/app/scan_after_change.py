"""Scan after a change: when to run one routing scan after the mesh changed, and what it found.

A join, a move, a router going offline or coming back, or a removal is a trigger. One scan runs 30
minutes after the last trigger and never later than 60 minutes after the first, so a burst of changes
costs one scan. A scan disturbs battery devices and takes a while on a big network, so it is skipped
when one ran a moment ago, one is running, pairing is open, scans are off, or 4 already ran today.

Everything here is a pure function: the caller passes the time and the state in.
"""

from __future__ import annotations

from typing import Any

# One scan this long after the last trigger...
WAIT_SECONDS = 30 * 60
# ...but never later than this after the first one.
MAX_WAIT_SECONDS = 60 * 60
# No scan when one finished this recently: it already shows the change.
RECENT_SCAN_SECONDS = 20 * 60
# Automatic scans per network in any 24 hours.
DAILY_LIMIT = 4
DAY_SECONDS = 24 * 3600

# The changes that start the wait.
KINDS = ("joined", "moved", "offline", "online", "removed")
# Devices named in "has no route" before the list is cut.
MAX_NAMED = 5

_PHRASES = {
    "joined": "{name} joined",
    "moved": "{name} was moved to another router",
    "offline": "{name} went offline",
    "online": "{name} came back",
    "removed": "{name} was removed",
}


def decide(
    now: float,
    triggers: list[float],
    last_scan: float | None,
    scans_24h: int,
    *,
    enabled: bool = True,
    scans_off: bool = False,
    running: bool = False,
    pairing: bool = False,
) -> dict:
    """What to do about the triggers (epoch seconds) of one network at `now`.

    Returns {"action", "at", "reason"}:
    - "idle": no trigger waits.
    - "wait": too early; "at" is when the scan is due.
    - "scan": run it now; "at" is when it became due.
    - "skip": drop the triggers without a scan; "reason" is one of "off" (the setting), "scans_off"
      (the nightly scan is off), "running", "pairing", "recent" (a scan ran in the last 20 minutes)
      or "limit" (4 automatic scans in the last 24 hours).
    """
    if not triggers:
        return {"action": "idle", "at": None, "reason": None}
    if not enabled:
        return {"action": "skip", "at": None, "reason": "off"}
    if scans_off:
        return {"action": "skip", "at": None, "reason": "scans_off"}
    due = min(max(triggers) + WAIT_SECONDS, min(triggers) + MAX_WAIT_SECONDS)
    if now < due:
        return {"action": "wait", "at": due, "reason": None}
    if running:
        reason = "running"
    elif pairing:
        reason = "pairing"
    elif last_scan is not None and 0 <= now - last_scan < RECENT_SCAN_SECONDS:
        reason = "recent"
    elif scans_24h >= DAILY_LIMIT:
        reason = "limit"
    else:
        return {"action": "scan", "at": due, "reason": None}
    return {"action": "skip", "at": due, "reason": reason}


def clean_trigger(value: Any) -> dict | None:
    """The stored `trigger` of a scan with only what the page shows, or None if it isn't one."""
    if not isinstance(value, dict) or value.get("kind") not in KINDS:
        return None
    more = value.get("more")
    return {
        "kind": value["kind"],
        "ieee": str(value.get("ieee") or "")[:40],
        "name": str(value.get("name") or "")[:120],
        "more": more if isinstance(more, int) and not isinstance(more, bool) and 0 <= more <= 1000 else 0,
    }


def changes(before: dict | None, after: dict, active: set[str], ignore: set[str] = frozenset()) -> dict:
    """What moved between two scan records ({"parents": {ieee: [parent, lqi]}}).

    `moved`: devices with a parent in both scans, and not the same one. `no_route`: devices that had a
    parent before and have none now, of those still `active`; `ignore` (the device that set the scan
    off) is left out. With no earlier scan both are empty and `first` is True.
    """
    if not before:
        return {"first": True, "moved": [], "no_route": []}
    old = before.get("parents") or {}
    new = after.get("parents") or {}
    moved = sorted(ieee for ieee, parent in new.items() if ieee in old and old[ieee][0] != parent[0])
    no_route = sorted(ieee for ieee in old if ieee not in new and ieee in active and ieee not in ignore)
    return {"first": False, "moved": moved, "no_route": no_route}


def describe(trigger: dict, first: bool, moved: int, no_route: list[str], no_route_count: int | None = None) -> str:
    """One English line for Activity: "After Sim Plug Hall went offline: 4 devices moved to another
    router, 1 has no route: Sim Motion Porch". `no_route` holds names."""
    count = len(no_route) if no_route_count is None else no_route_count
    cause = _PHRASES.get(trigger.get("kind") or "", "a change").format(name=trigger.get("name") or "a device")
    more = trigger.get("more") or 0
    if more:
        cause += f" and {more} more change{'' if more == 1 else 's'}"
    if first:
        return f"After {cause}: no earlier scan to compare with"
    if not moved and not count:
        return f"After {cause}: nothing moved"
    parts = []
    if moved:
        parts.append(f"{moved} device{' moved' if moved == 1 else 's moved'} to another router")
    if count:
        names = ", ".join(no_route[:MAX_NAMED])
        extra = count - min(len(no_route), MAX_NAMED)
        if extra > 0:
            names += f" and {extra} more"
        parts.append(f"{count} {'has' if count == 1 else 'have'} no route: {names}")
    return f"After {cause}: {', '.join(parts)}"
