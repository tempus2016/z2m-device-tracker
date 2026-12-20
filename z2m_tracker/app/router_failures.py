"""Failed deliveries by router: counting and attribution, as pure functions.

The evidence is Zigbee2MQTT's own log, which it publishes on <base topic>/bridge/logging as
{"level": "error", "message": "...", "namespace": "z2m"}. A line counts when it says a message could
not be delivered:

  Publish 'set' 'state' to 'Sim Bulb Lounge' failed: '... failed (Delivery failed for '12345'.)'
  Failed to ping 'Sim Plug Hall' (attempt 1/1, ZCL command 0xf00dcafe00000002/1 ... 'MAC no ack' (233))
  ... failed (Data request failed with error: 'No network route' (205))

Plain timeouts are not counted: a sleeping battery device times out without any router being at fault.

A failure is blamed on the router the target device was behind in the latest routing scan (its parent).
The log line itself never names the router, so this is the best the tracker knows; a device that changed
router since the scan is blamed on the old one. When no parent is known (no scan yet, or the target is a
router, which has no parent) the failure is filed under the device itself and marked as such.

Stored per network, in history.json under "router_failures":

  {"days": {"2026-06-01": {"via": {router ieee: count}, "self": {device ieee: count}}}, "log_seen": "2026-06-01"}

Only the last DAYS days are kept. "log_seen" is the last day any log line arrived, so the sidebar can
tell "nothing failed" from "Zigbee2MQTT's log does not reach Shepherd".
"""

from __future__ import annotations

import re
from datetime import date, timedelta
from typing import Any

# Days counted and kept, today included.
DAYS = 7
# Routers (or devices) counted per day; a flood of made-up addresses can't grow the file past this.
MAX_KEYS = 300
# The router with the most failures is "worst" from this many in DAYS days.
WORST_MIN = 10
# A router with fewer failures than this in DAYS days is "fine".
FINE_BELOW = 5
# Log levels that carry every counted line. At "error" Zigbee2MQTT leaves out its warnings.
FULL_LEVELS = ("info", "debug", "warning", "warn")

_FAILURES = (
    ("no_route", re.compile(r"no network route|nwk_no_route|route[ _]error|no_route", re.I)),
    ("no_ack", re.compile(r"mac[ _]no[ _]ack|no_ack", re.I)),
    ("busy", re.compile(r"mac[ _]channel[ _]access[ _]failure", re.I)),
    ("delivery", re.compile(r"delivery[ _]failed", re.I)),
)
_IEEE = re.compile(r"0x[0-9a-fA-F]{16}")
_NAME = re.compile(r"(?:\bto|\bping|\bfrom|\bdevice) '([^']{1,200})'")
_DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_KEY = re.compile(r"^0x[0-9a-f]{16}$")


def parse(message: Any) -> dict | None:
    """What a log line says failed: {"kind", "ieee", "name"}, or None when it isn't a failed delivery.

    "ieee" is the first address in the line (the target of the command), "name" the quoted friendly
    name after "to" or "ping". Either may be None; the caller needs one of them.
    """
    if not isinstance(message, str) or not message:
        return None
    text = message[:2000]
    kind = next((name for name, pattern in _FAILURES if pattern.search(text)), None)
    if kind is None:
        return None
    ieee = _IEEE.search(text)
    name = _NAME.search(text)
    return {"kind": kind, "ieee": ieee.group(0).lower() if ieee else None, "name": name.group(1) if name else None}


def attribute(ieee: str, parents: dict) -> tuple[str, str]:
    """Where a failure for `ieee` is filed: ("via", router) or ("self", ieee) when no route is known.

    `parents` maps a device to its parent in the latest scan: an IEEE, or [IEEE, lqi] as scans store it.
    """
    parent = parents.get(ieee)
    if isinstance(parent, (list, tuple)):
        parent = parent[0] if parent else None
    if isinstance(parent, str) and parent and parent != ieee:
        return "via", parent
    return "self", ieee


def _trim(days: dict, today: date) -> bool:
    cutoff = (today - timedelta(days=DAYS - 1)).isoformat()
    old = [day for day in days if day < cutoff]
    for day in old:
        del days[day]
    return bool(old)


def record(store: dict, today: date, how: str, key: str) -> bool:
    """Count one failure today under "via" (a router) or "self" (the device). True when it was counted."""
    days = store.setdefault("days", {})
    _trim(days, today)
    bucket = days.setdefault(today.isoformat(), {}).setdefault("via" if how == "via" else "self", {})
    if key not in bucket and sum(len(part) for part in days[today.isoformat()].values()) >= MAX_KEYS:
        return False
    bucket[key] = bucket.get(key, 0) + 1
    return True


def saw_log(store: dict, today: date) -> bool:
    """Note that a log line arrived today. True when the stored day changed (so it needs saving)."""
    day = today.isoformat()
    if store.get("log_seen") == day:
        return False
    store["log_seen"] = day
    return True


def clean(raw: Any) -> dict[str, dict]:
    """Stored counters as written by record(); anything malformed is dropped."""
    out: dict[str, dict] = {}
    if not isinstance(raw, dict):
        return out
    for bt, store in raw.items():
        if not isinstance(store, dict):
            continue
        days: dict[str, dict] = {}
        stored_days = store.get("days") if isinstance(store.get("days"), dict) else {}
        for day in sorted((d for d in stored_days if isinstance(d, str) and _DAY.match(d)), reverse=True)[:DAYS]:
            parts = stored_days[day] if isinstance(stored_days[day], dict) else {}
            entry = {}
            for how in ("via", "self"):
                counts = {
                    key: count
                    for key, count in (parts.get(how) if isinstance(parts.get(how), dict) else {}).items()
                    if isinstance(key, str)
                    and _KEY.match(key)
                    and isinstance(count, int)
                    and not isinstance(count, bool)
                    and count > 0
                }
                if counts:
                    entry[how] = dict(list(counts.items())[:MAX_KEYS])
            if entry:
                days[day] = entry
        seen = store.get("log_seen")
        out[str(bt)] = {"days": days, "log_seen": seen if isinstance(seen, str) and _DAY.match(seen) else None}
    return out


def summary(store: dict | None, today: date, parents: dict, names: dict, log_level: str | None = None) -> dict:
    """The ranked list for one network.

    rows: most failures first, each {"ieee", "name", "failed", "behind", "route_known", "level"}.
      route_known False: these failures could not be tied to a router and are filed under the device.
      behind: devices whose parent is this router in the latest scan.
      level: "worst" for the top row from WORST_MIN failures, "fine" under FINE_BELOW, else None.
    log_seen: the last day a log line arrived (None: never, or not in the last DAYS days). log_full: False when Zigbee2MQTT's log
    level is known to leave lines out.
    """
    store = store if isinstance(store, dict) else {}
    cutoff = (today - timedelta(days=DAYS - 1)).isoformat()
    via: dict[str, int] = {}
    own: dict[str, int] = {}
    for day, parts in (store.get("days") or {}).items():
        if not (cutoff <= day <= today.isoformat()):
            continue
        for target, source in ((via, parts.get("via") or {}), (own, parts.get("self") or {})):
            for key, count in source.items():
                target[key] = target.get(key, 0) + count
    behind: dict[str, int] = {}
    for parent in parents.values():
        if isinstance(parent, (list, tuple)):
            parent = parent[0] if parent else None
        if isinstance(parent, str):
            behind[parent] = behind.get(parent, 0) + 1
    rows = [
        {
            "ieee": key,
            "name": names.get(key) or key,
            "failed": count,
            "behind": behind.get(key, 0),
            "route_known": known,
            "level": None,
        }
        for known, counts in ((True, via), (False, own))
        for key, count in counts.items()
    ]
    rows.sort(key=lambda r: (-r["failed"], not r["route_known"], r["name"].lower(), r["ieee"]))
    for index, row in enumerate(rows):
        if index == 0 and row["failed"] >= WORST_MIN:
            row["level"] = "worst"
        elif row["failed"] < FINE_BELOW:
            row["level"] = "fine"
    level = log_level.lower() if isinstance(log_level, str) and log_level else None
    seen = store.get("log_seen")
    return {
        "days": DAYS,
        "total": sum(r["failed"] for r in rows),
        "rows": rows,
        "log_seen": seen if isinstance(seen, str) and seen >= cutoff else None,
        "log_level": level,
        "log_full": level is None or level in FULL_LEVELS,
    }
