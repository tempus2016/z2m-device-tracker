"""Ghost routers: a router other devices still hear that is not in the network's device list.

A router removed from Zigbee2MQTT (or ZHA) but left plugged in keeps relaying, and its neighbours keep
listing it. A routing scan shows it in one of two ways: as the end of a link with no node entry (what
Zigbee2MQTT's raw map does: nodes come from its own device list, links from the neighbour tables), or
as a node entry the device list doesn't have. Both are handled.

A router that lost its power can stay in its old neighbours' tables for days or longer, with LQI 0 on
every entry: nobody hears it, so it relays nothing. An address whose every entry says 0 is left out.

An address counts once it has shown in SCANS_NEEDED scans in a row: a device removed minutes ago is
still in its neighbours' tables. Pure functions; the tracker stores what track() returns with the scan.
"""

from __future__ import annotations

import re
from datetime import datetime, tzinfo
from typing import Any

SCANS_NEEDED = 2
# Bounds on what a scan can store: a made-up response can't fill history.json with strangers.
MAX_TRACKED = 20
MAX_SEEN_BY = 12

_IEEE_RE = re.compile(r"0x[0-9a-f]{16}$")
# Placeholders some devices put in their neighbour table.
_NOBODY = frozenset({"0x0000000000000000", "0xffffffffffffffff"})
# A link with this relationship says its source's parent is its target.
_CHILD = 1


def _ieee(value: Any) -> str | None:
    ieee = value.strip().lower() if isinstance(value, str) else ""
    return ieee if _IEEE_RE.match(ieee) and ieee not in _NOBODY else None


def _end(link: dict, side: str) -> str | None:
    nested = link.get(side)
    return _ieee(nested.get("ieeeAddr") if isinstance(nested, dict) else link.get(f"{side}IeeeAddr"))


def _silent(link: dict) -> bool:
    """The link says LQI 0: an old entry for something its owner no longer hears. A missing or
    unreadable LQI says nothing either way."""
    lqi = link.get("lqi", link.get("linkquality"))
    return isinstance(lqi, (int, float)) and not isinstance(lqi, bool) and lqi == 0


def strangers(value: Any, known: set[str]) -> dict[str, list[str]]:
    """Addresses in a network map that are not in `known` (the device list plus the coordinator) and
    look like routers, each with the known devices that list it as a neighbour.

    An end device that was removed can stay in its old parent's table for days without relaying
    anything, so an address only one device lists, and only as its child, is left out. So is a node
    the map itself calls an end device or the coordinator.

    An address that every known device lists at LQI 0 is left out too, whatever type the map gives it:
    it has no power. One link above 0, or without a readable LQI, is enough to keep it, and then the
    devices that list it at 0 are named as well."""
    if not isinstance(value, dict):
        return {}
    node_type: dict[str, str] = {}
    for node in value.get("nodes") or []:
        ieee = _ieee(node.get("ieeeAddr")) if isinstance(node, dict) else None
        if ieee and ieee not in known:
            node_type[ieee] = str(node.get("type") or "")
    seen_by: dict[str, set[str]] = {}
    heard: set[str] = set()
    router: set[str] = {ieee for ieee, kind in node_type.items() if kind == "Router"}
    for link in value.get("links") or []:
        if not isinstance(link, dict):
            continue
        source, target = _end(link, "source"), _end(link, "target")
        if not source or not target or source == target:
            continue
        for unknown, other, is_child in ((source, target, True), (target, source, False)):
            if unknown in known or other not in known:
                continue
            seen_by.setdefault(unknown, set()).add(other)
            if not _silent(link):
                heard.add(unknown)
            if not (is_child and link.get("relationship") == _CHILD):
                router.add(unknown)
    found = {}
    for ieee in sorted(seen_by):
        if ieee not in heard or node_type.get(ieee) in ("EndDevice", "Coordinator"):
            continue
        if ieee in router or len(seen_by[ieee]) > 1:
            found[ieee] = sorted(seen_by[ieee])
    return found


def track(previous: Any, found: dict[str, list[str]], when: str) -> dict[str, dict]:
    """What to store with a scan: every stranger in it, with how many scans in a row have shown it.
    One the scan no longer shows is dropped, which clears its issue."""
    previous = previous if isinstance(previous, dict) else {}
    tracked = {}
    for ieee in sorted(found, key=lambda i: (-len(found[i]), i))[:MAX_TRACKED]:
        before = previous.get(ieee) if isinstance(previous.get(ieee), dict) else {}
        scans = before.get("scans")
        tracked[ieee] = {
            "seen_by": found[ieee][:MAX_SEEN_BY],
            "count": len(found[ieee]),
            "scans": (scans if isinstance(scans, int) and scans > 0 else 0) + 1,
            "first": before.get("first") if isinstance(before.get("first"), str) else when,
        }
    return tracked


def ghosts(tracked: Any, records: dict[str, dict]) -> list[dict]:
    """The tracked strangers to report now: seen in enough scans in a row, not back in a device list,
    and not a removed device the history knows was an end device."""
    out = []
    for ieee, entry in (tracked if isinstance(tracked, dict) else {}).items():
        if not isinstance(entry, dict) or not isinstance(entry.get("scans"), int) or entry["scans"] < SCANS_NEEDED:
            continue
        record = records.get(ieee)
        if record and (record.get("status") == "active" or record.get("type") == "EndDevice"):
            continue
        seen_by = [i for i in entry.get("seen_by") or [] if isinstance(i, str)]
        count = entry.get("count") if isinstance(entry.get("count"), int) else len(seen_by)
        out.append({"ieee": ieee, "seen_by": seen_by, "count": max(count, len(seen_by)), "record": record})
    return sorted(out, key=lambda g: (-g["count"], g["ieee"]))


def _day(iso: Any, now: float, tz: tzinfo | None) -> str | None:
    try:
        when = datetime.fromisoformat(iso).astimezone(tz)
    except (TypeError, ValueError):
        return None
    year = "" if when.year == datetime.fromtimestamp(now, tz=when.tzinfo).year else f" {when.year}"
    return f"{when.day} {when:%b}{year}"


def issue(ghost: dict, instance: str, network: str, name: str | None, now: float, tz: tzinfo | None = None) -> dict:
    """The Health issue for one ghost from ghosts(). `name` is the removed device's name when the
    history has it, `network` the network's label."""
    ieee, count, record = ghost["ieee"], ghost["count"], ghost.get("record")
    devices = "1 device" if count == 1 else f"{count} devices"
    params: dict[str, Any] = {"n": count, "ieee": ieee, "seen_by": ghost["seen_by"]}
    if record:
        removed = record.get("removed_at")
        day = _day(removed, now, tz)
        msg = "ghost_router" if day else "ghost_router_undated"
        title = "A removed router is still relaying"
        # A device removed before it was ever named has its address as its name: don't repeat the address.
        label = name if name and name != ieee else "a device you never named"
        was = f"It was {label}, removed {day}." if day else f"It was {label}, since removed."
        advice = "Unplug it or pair it again."
        params["name"] = label
        if day:
            params["removed"] = removed
    else:
        msg = "ghost_router_unknown"
        title = "An unknown router is relaying"
        was = "Shepherd has never seen this address on your network."
        advice = "Find it and unplug it, or pair it."
    return {
        "key": f"ghost_router:{instance}:{ieee}",
        "kind": "ghost_router",
        "label": "Ghost router",
        "severity": "warning",
        "ieee": f"network:{instance}",
        "title": title,
        "detail": f"Seen as a neighbour by {devices}: {ieee}. {was} {advice}",
        "msg": msg,
        "params": params,
        "name": f"{network} network",
        "instance": instance,
        "ghost": ieee,
    }
