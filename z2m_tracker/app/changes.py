"""What changed before a bad day: everything recorded on one network in a window, likely causes first.

Pure functions over data the tracker already keeps: the daily score history (mesh_score.py), the event
list, the device records and the routing scans. Nothing here reads the clock; callers pass `now`.

The window
----------
drop_windows() lists every day of the last DROP_DAYS days whose score fell against the day before (or
the last day with a score, up to MAX_GAP_DAYS earlier), newest first. Each window is the 24 hours that
end when that day ends (or now, if the day is today). The tracker shows the newest fall that has
anything recorded in its window, so a fall with nothing behind it doesn't hide a later one that has.
Without a fall in those days the window is the last 24 hours.

Likely causes (the rule)
------------------------
A row is a likely cause when it is one of:
- a change to the network itself: Zigbee2MQTT updated, coordinator firmware updated, its adapter
  restarted or got new firmware, Zigbee2MQTT or
  network settings changed, Zigbee2MQTT restarted, the network went offline;
- a firmware update on a router or the coordinator;
- a router going offline, leaving or being removed.
Each likely cause also counts the devices that dropped out (went offline or left) after it and before
the window ends: for a router, only the devices that routed through it in the last routing scan before
the change; for a network-wide change, every device on the network. Likely causes are listed with the
most devices dropped first, then newest first. Everything else is "also changed", newest first.

Route changes come from the routing scans in the window, one row per scan ("5 devices changed route").
Offline end devices are one row too, and a power cut found by incidents.py is one row.
"""

from __future__ import annotations

from collections import Counter
from datetime import date, datetime, time, timedelta, timezone, tzinfo
from typing import Any

from incidents import build_incidents

DROP_DAYS = 7
MAX_GAP_DAYS = 2
WINDOW_SECONDS = 86400
MAX_ALSO = 60
NAMES_SHOWN = 2

NETWORK_IEEE = "network"
ROUTER_TYPES = ("Router", "Coordinator")
NETWORK_LIKELY = frozenset(
    {
        "zigbee2mqtt updated",
        "coordinator firmware updated",
        "adapter firmware updated",
        "adapter restarted",
        "settings changed",
        "zigbee2mqtt restarted",
        "network offline",
    }
)
ROUTER_LIKELY = frozenset({"firmware updated", "offline", "left", "removed"})
DROP_KINDS = frozenset({"offline", "left"})
# Recorded, but not a change worth listing: recoveries, scans (shown as route rows) and reminders.
SKIP_KINDS = frozenset(
    {
        "online",
        "network online",
        "routing scanned",
        "update available",
        "firmware update started",
        "firmware update stopped",
        "firmware update waits for the device",
        "maintenance done",
        "stand-in took over",
        "back from stand-in",
        "no stand-in left",
        "battery change suggested",
        "device list held",
        "interviewed again",
        "set up again",
        "interview again failed",
        "restart asked for",
    }
)


def _ts(value: Any) -> float | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.timestamp()


def _iso(seconds: float) -> str:
    return datetime.fromtimestamp(seconds, tz=timezone.utc).isoformat(timespec="seconds")


def drop_windows(history: list, now: float, tz: tzinfo) -> list[dict]:
    """Every fall of the last DROP_DAYS days as a window {since, until, day, from, to}, newest first.

    A fall is a day whose score is lower than the day before (or the last day with a score, up to
    MAX_GAP_DAYS earlier). Its window is the 24 hours that end when that day ends, or now for today.
    """
    today = datetime.fromtimestamp(now, tz=tz).date()
    first = (today - timedelta(days=DROP_DAYS - 1)).isoformat()
    rows = [r for r in history or [] if isinstance(r, list) and len(r) > 1 and isinstance(r[1], int | float)]
    out = []
    for prev, cur in zip(rows, rows[1:], strict=False):
        if cur[0] < first or cur[0] > today.isoformat():
            continue
        # A gap of more than a couple of days (the app was off) is not a fall "since the day before".
        if (date.fromisoformat(cur[0]) - date.fromisoformat(prev[0])).days > MAX_GAP_DAYS:
            continue
        if round(prev[1] - cur[1]) <= 0:
            continue
        day_end = datetime.combine(date.fromisoformat(cur[0]) + timedelta(days=1), time(0), tzinfo=tz).timestamp()
        until = min(day_end, now)
        out.append(
            {
                "since": _iso(until - WINDOW_SECONDS),
                "until": _iso(until),
                "day": cur[0],
                "from": round(prev[1]),
                "to": round(cur[1]),
            }
        )
    return out[::-1]


def recent_window(now: float) -> dict:
    """The last 24 hours, for a network whose score didn't fall."""
    return {"since": _iso(now - WINDOW_SECONDS), "until": _iso(now), "day": None, "from": None, "to": None}


def drop_window(history: list, now: float, tz: tzinfo) -> dict:
    """The newest fall's window (see drop_windows), or the last 24 hours without one."""
    falls = drop_windows(history, now, tz)
    return falls[0] if falls else recent_window(now)


def _parents_at(scans: list[dict], when: float) -> dict[str, str]:
    """Device -> parent in the last routing scan at or before `when` ({} without one)."""
    found: dict[str, str] = {}
    for scan in scans:
        at = _ts(scan.get("at"))
        if at is None or at > when:
            continue
        found = {ieee: p[0] for ieee, p in (scan.get("parents") or {}).items() if isinstance(p, list) and p}
    return found


def _name(devices: dict, ieee: str, fallback: Any = None) -> str:
    record = devices.get(ieee) or {}
    return str(record.get("friendly_name") or fallback or ieee)


def _route_rows(scans: list[dict], devices: dict, since: float, until: float) -> list[dict]:
    rows = []
    previous: dict[str, str] | None = None
    for scan in scans:
        at = _ts(scan.get("at"))
        parents = {ieee: p[0] for ieee, p in (scan.get("parents") or {}).items() if isinstance(p, list) and p}
        if at is not None and since <= at <= until and previous is not None:
            moved = sorted(
                (ieee for ieee, parent in parents.items() if ieee in previous and previous[ieee] != parent),
                key=lambda ieee: _name(devices, ieee).lower(),
            )
            if moved:
                via, count = Counter(parents[ieee] for ieee in moved).most_common(1)[0]
                rows.append(
                    {
                        "time": scan.get("at"),
                        "kind": "routes",
                        "n": len(moved),
                        "names": [_name(devices, ieee) for ieee in moved[:NAMES_SHOWN]],
                        "via": _name(devices, via) if count == len(moved) else None,
                    }
                )
        if at is not None and at <= until:
            previous = parents
    return rows


def _power_rows(events: list[dict], devices: dict, net: str, since: float, until: float) -> list[dict]:
    rows = []
    for inc in build_incidents(events, devices):
        start = _ts(inc.get("start"))
        if inc.get("instance") != net or inc.get("cause") != "power_loss" or start is None:
            continue
        if not since <= start <= until or not inc.get("power"):
            continue
        end = _ts(inc.get("end"))
        rows.append(
            {
                "time": inc["start"],
                "kind": "power_cut",
                "area": inc["power"]["area"],
                "n": inc["power"]["n"],
                "seconds": inc["power"]["seconds"],
                "minutes": None if end is None else max(1, round((end - start) / 60)),
            }
        )
    return rows


def _from_version(events: list[dict], index: int, ieee: str) -> str | None:
    """The version a firmware update started from: the newest "update available" before it, "A → B"."""
    for event in reversed(events[:index]):
        if event.get("ieee") == ieee and event.get("kind") == "update available":
            left = str(event.get("detail") or "").split(" → ")[0].strip()
            return left or None
    return None


def changes(
    events: list[dict], devices: dict, scans: list[dict], net: str, since: float, until: float
) -> dict[str, list[dict]]:
    """{likely, also}: rows for network `net` between `since` and `until` (epoch seconds). See the module docstring."""
    timed = []
    for index, event in enumerate(events or []):
        if not isinstance(event, dict) or event.get("instance") != net:
            continue
        ts = _ts(event.get("time"))
        if ts is not None and since <= ts <= until:
            timed.append((ts, index, event))
    drops = [(ts, str(e.get("ieee"))) for ts, _i, e in timed if e.get("kind") in DROP_KINDS]

    likely: list[dict] = []
    also: list[dict] = []
    offline: list[tuple[float, dict]] = []
    for ts, index, event in timed:
        kind = str(event.get("kind") or "")
        ieee = str(event.get("ieee") or "")
        if kind in SKIP_KINDS:
            continue
        row = {
            "time": event.get("time"),
            "kind": kind,
            "ieee": ieee,
            "name": event.get("name"),
            "detail": event.get("detail") or "",
        }
        if ieee == NETWORK_IEEE:
            if kind in NETWORK_LIKELY:
                row["dropped"] = len({who for at, who in drops if at > ts and who != NETWORK_IEEE})
                likely.append(row)
            else:
                also.append(row)
            continue
        record = devices.get(ieee) or {}
        row["type"] = record.get("type")
        if kind == "firmware updated":
            row["from"] = _from_version(events, index, ieee)
        if record.get("type") in ROUTER_TYPES and kind in ROUTER_LIKELY:
            parents = _parents_at(scans, ts)
            children = {child for child, parent in parents.items() if parent == ieee}
            row["children"] = len(children) if parents else None
            row["dropped"] = len({who for at, who in drops if at > ts and who in children})
            likely.append(row)
        elif kind == "offline":
            offline.append((ts, row))
        else:
            also.append(row)

    if offline:
        names = sorted({_name(devices, r["ieee"], r["name"]) for _ts_, r in offline}, key=str.lower)
        also.append(
            {"time": offline[-1][1]["time"], "kind": "offline_group", "n": len(names), "names": names[:NAMES_SHOWN]}
        )
    also.extend(_route_rows(scans or [], devices, since, until))
    also.extend(_power_rows([e for _ts_, _i, e in timed], devices, net, since, until))

    def newest(row: dict) -> float:
        return _ts(row.get("time")) or 0.0

    likely.sort(key=lambda r: (r.get("dropped") or 0, newest(r)), reverse=True)
    also.sort(key=newest, reverse=True)
    return {"likely": likely, "also": also[:MAX_ALSO]}
