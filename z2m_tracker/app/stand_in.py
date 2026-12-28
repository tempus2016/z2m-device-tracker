"""Stand-in sensors: one Home Assistant entity fed by a sensor, or by its stand-in while that one can't be trusted.

Pure functions, no I/O and no clock. tracker_stand_in.py judges the devices and discovery.py publishes the entity.

Rules
-----
- Only readings of the same kind and unit are paired: a motion sensor with a motion sensor, °C with °C.
- A device that is a smoke, gas or CO alarm is never offered. One alarm must not hide behind another.
- The stand-in takes over at once when the first sensor is gone (offline, silent, removed, put away) or its
  reading is stuck or impossible.
- The first sensor gets its job back after HOLD_SECONDS of being fine, and only with a reading sent since it
  came back. It takes over sooner when the stand-in fails.
- Neither works: nobody is used and the entity is unavailable. An old value is never shown as the current one.
- Leak sensors: the entity is wet when either one says so, whichever is in use.
"""

from __future__ import annotations

import math
import re
from collections.abc import Container
from datetime import datetime
from typing import Any, NamedTuple

MAIN, STAND_IN = "main", "stand_in"
SIDES = (MAIN, STAND_IN)
MAX_PAIRS = 50
MAX_NAME = 80
MAX_READINGS = 20
# How long the first sensor has to be fine before it is used again.
HOLD_SECONDS = 15 * 60
# Values from before a longer silence of Shepherd or the broker are not shown: too much can have changed.
MAX_GAP_SECONDS = 15 * 60
ID_RE = re.compile(r"^[0-9a-f]{8,32}$")
IEEE_RE = re.compile(r"^0x[0-9a-f]{16}$")


class Kind(NamedTuple):
    device_class: str
    units: tuple[str, ...] = ()  # none: an on/off reading


# By the name Zigbee2MQTT gives the reading. A running total (energy) is left out: a jump from one meter's
# total to another's would be counted as use.
KINDS = {
    "temperature": Kind("temperature", ("°C",)),
    "humidity": Kind("humidity", ("%",)),
    "pressure": Kind("pressure", ("hPa", "kPa")),
    "illuminance": Kind("illuminance", ("lx",)),
    "power": Kind("power", ("W", "kW")),
    "current": Kind("current", ("A", "mA")),
    "co2": Kind("carbon_dioxide", ("ppm",)),
    "pm25": Kind("pm25", ("µg/m³",)),
    "pm10": Kind("pm10", ("µg/m³",)),
    "soil_moisture": Kind("moisture", ("%",)),
    "occupancy": Kind("motion"),
    "presence": Kind("occupancy"),
    "contact": Kind("door"),
    "vibration": Kind("vibration"),
    "water_leak": Kind("moisture"),
}
SAME_KIND = {"illuminance_lux": "illuminance"}
LEAK = "water_leak"

# Why a sensor isn't used. With one of GONE its last value is worthless too.
GONE = frozenset({"removed", "resting", "unfollowed", "no_reading", "offline", "silent"})
BRIDGE = "bridge"  # its Zigbee2MQTT is down: nothing is known about the sensor itself
REASONS = GONE | {BRIDGE, "stuck", "impossible"}


def _finite(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def is_binary(kind: str) -> bool:
    return not KINDS[kind].units


def readings(exposes: Any) -> dict[str, dict]:
    """The readings of a Zigbee2MQTT definition that can have a stand-in: {property: {"kind", "unit", "on"}}.
    Empty for a smoke, gas or CO alarm."""
    items = [i for i in exposes if isinstance(i, dict)] if isinstance(exposes, list) else []
    names = [(str(i.get("name") or i.get("property") or ""), i.get("type")) for i in items]
    # "gas" is also a gas meter's total: only an on/off one is an alarm.
    if any(n.startswith("smoke") or (n in ("gas", "carbon_monoxide") and t != "numeric") for n, t in names):
        return {}
    found: dict[str, dict] = {}
    for item, (name, kind_of) in zip(items, names, strict=True):
        prop, access = item.get("property"), item.get("access", 1)
        kind = SAME_KIND.get(name, name)
        if (
            kind not in KINDS
            or not isinstance(prop, str)
            or not 0 < len(prop) <= 60
            or not isinstance(access, int)
            or not access & 1
            or item.get("category") in ("config", "diagnostic")
            or len(found) >= MAX_READINGS
        ):
            continue
        if is_binary(kind):
            on = item.get("value_on", True)
            if kind_of == "binary" and isinstance(on, (bool, str, int)):
                found[prop] = {"kind": kind, "unit": None, "on": on}
        else:
            # Two Unicode characters look like the micro sign.
            unit = str(item.get("unit") or "").replace("μ", "µ")
            if kind_of == "numeric" and unit in KINDS[kind].units:
                found[prop] = {"kind": kind, "unit": unit}
    return found


def value_of(spec: dict, raw: Any) -> Any:
    """The reading in a payload as a number, or as on/off (on is open for a contact). None: no such value."""
    if raw is None:
        return None
    if not is_binary(spec["kind"]):
        return raw if _finite(raw) else None
    if spec["kind"] == "contact" and isinstance(raw, bool):
        # Zigbee2MQTT sends contact false for an open door.
        return not raw
    # Same type too: 1 equals True in Python.
    return type(raw) is type(spec["on"]) and raw == spec["on"]


def match(specs: dict[str, dict], key: str, kind: str, unit: str | None) -> str | None:
    """The property to read on a device: the one paired, or after a replacement another of the same kind."""
    fits = [k for k, s in specs.items() if s["kind"] == kind and s["unit"] == unit]
    return key if key in fits else next(iter(fits), None)


def decide(pair: dict, reasons: dict[str, str | None], now: float) -> str | None:
    """Who is used now. Keeps pair["ok_since"], since when the first sensor has been fine."""
    using, known = pair.get("using"), pair["seen"].get(MAIN) is not None
    fine = reasons[MAIN] is None
    if not fine or (using != MAIN and not known):
        pair["ok_since"] = None
    elif not _finite(pair.get("ok_since")) or pair["ok_since"] > now:
        pair["ok_since"] = now
    if reasons[STAND_IN] is not None:
        return MAIN if fine else None
    if not fine:
        return STAND_IN
    if using == MAIN or pair.get("since") is None:
        return MAIN
    if not known:
        return STAND_IN
    return MAIN if using is None or now - pair["ok_since"] >= HOLD_SECONDS else STAND_IN


def output(pair: dict) -> tuple[Any, list[str]]:
    """(value, the sides that report a leak) for the side in use. Value None: not known yet."""
    seen, using = pair["seen"], pair.get("using")
    if using is None:
        return None, []
    wet = [side for side in SIDES if seen.get(side) is True] if pair["kind"] == LEAK else []
    return (True if wet else seen.get(using)), wet


def _stamp(value: Any) -> bool:
    try:
        return datetime.fromisoformat(value).tzinfo is not None
    except (TypeError, ValueError):
        return False


def clean_name(value: Any) -> str:
    return " ".join(str(value or "").split())[:MAX_NAME]


def clean(raw: Any, devices: Container[str], live: bool) -> list[dict]:
    """The pairs from saved data or a backup, without broken ones and those of unknown devices. `live`: keep
    who is used and the last values too, which are about now and mean nothing in a backup."""
    out: list[dict] = []
    ids: set[str] = set()
    taken: set[tuple[str, str]] = set()
    for item in raw if isinstance(raw, list) else []:
        if not isinstance(item, dict) or len(out) >= MAX_PAIRS:
            continue
        kind, unit, pair_id = item.get("kind"), item.get("unit"), item.get("id")
        if not isinstance(kind, str) or kind not in KINDS or not isinstance(pair_id, str) or not ID_RE.match(pair_id):
            continue
        if unit not in (KINDS[kind].units or (None,)) or pair_id in ids:
            continue
        sides = {}
        for side in SIDES:
            entry = item.get(side) if isinstance(item.get(side), dict) else {}
            ieee, key = entry.get("ieee"), entry.get("key")
            if isinstance(ieee, str) and IEEE_RE.match(ieee) and ieee in devices and isinstance(key, str) and key:
                sides[side] = {"ieee": ieee, "key": key[:60]}
        if len(sides) < 2 or sides[MAIN]["ieee"] == sides[STAND_IN]["ieee"]:
            continue
        spot = (sides[MAIN]["ieee"], sides[MAIN]["key"])
        name = clean_name(item.get("name"))
        if spot in taken or not name:
            continue
        pair = {"id": pair_id, "name": name, "kind": kind, "unit": unit, **sides}
        pair |= {"using": None, "since": None, "ok_since": None, "seen": {}}
        if live and _stamp(item.get("since")):
            pair["since"] = item["since"]
            pair["using"] = item["using"] if item.get("using") in SIDES else None
            pair["ok_since"] = item["ok_since"] if _finite(item.get("ok_since")) else None
            seen = item.get("seen") if isinstance(item.get("seen"), dict) else {}
            good = (lambda v: isinstance(v, bool)) if is_binary(kind) else _finite
            pair["seen"] = {side: seen[side] for side in SIDES if good(seen.get(side))}
        ids.add(pair_id)
        taken.add(spot)
        out.append(pair)
    return out
