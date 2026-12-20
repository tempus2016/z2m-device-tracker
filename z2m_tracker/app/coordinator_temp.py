"""Coordinator temperature: which Home Assistant sensors belong to a network's coordinator, and how
long it has been hot.

Network coordinators such as the SMLIGHT SLZB-06 have their own Home Assistant integration (`smlight`)
with a core chip and a Zigbee chip temperature sensor. Shepherd finds them by itself: the address
Zigbee2MQTT connects to (`tcp://<host>:6638`) is matched against the SMLIGHT device's configuration
URL, and with exactly one SMLIGHT device and one Zigbee network no match is needed. Any other
coordinator gets a temperature sensor picked by hand, per network.

Pure functions only: registries, states and the clock come in as arguments.

  candidate   {"device_id", "name", "host", "main", "radio"}: one SMLIGHT device, its entity ids
  reading     {"value", "unit", "celsius"}: a sensor state, in its own unit and in °C
  hours       [[hour start (epoch seconds), lowest °C, highest °C], ...], oldest first, 7 days at most
"""

from __future__ import annotations

import math
import re
from typing import Any

DEFAULT_LIMIT = 70
LIMIT_MIN, LIMIT_MAX = 40, 100
# The coordinator_hot check waits until the temperature has stayed at or above the limit this long.
HELD_SECONDS = 3 * 3600
HISTORY_HOURS = 7 * 24
# A reading older than this no longer says anything about now.
STALE_SECONDS = 2 * 3600
HOUR = 3600

SMLIGHT_PLATFORM = "smlight"
# The smlight integration's sensor keys (its unique ids end in them, and they are its translation keys).
MAIN_KEYS = ("core_temperature",)
RADIO_KEYS = ("zigbee_temperature",)

_ENTITY_RE = re.compile(r"^sensor\.[a-z0-9_]+$")
MAX_LISTED = 500


def clean_entity(value: Any) -> str:
    """The manual setting: a sensor entity id, or "" for automatic."""
    value = str(value or "").strip().lower()
    if value and (len(value) > 255 or not _ENTITY_RE.match(value)):
        raise ValueError("pick a sensor, like sensor.coordinator_temperature")
    return value


def to_celsius(value: float, unit: Any) -> float:
    """A temperature in °C. °F and K are converted; anything else is taken as °C."""
    text = str(unit or "").strip().upper().replace("°", "")
    if text == "F":
        return (value - 32) * 5 / 9
    if text == "K":
        return value - 273.15
    return value


def reading(state: Any) -> dict | None:
    """A Home Assistant state as {value, unit, celsius}, or None when it holds no number."""
    if not isinstance(state, dict):
        return None
    try:
        value = float(state.get("state"))
    except (TypeError, ValueError):
        return None
    if not math.isfinite(value):
        return None
    attrs = state.get("attributes") if isinstance(state.get("attributes"), dict) else {}
    unit = str(attrs.get("unit_of_measurement") or "°C")[:8]
    return {"value": round(value, 1), "unit": unit, "celsius": round(to_celsius(value, unit), 1)}


def host_of(address: Any) -> str | None:
    """The host of "host:port", "tcp://host:port" or a URL, lower case, without a trailing ".local"."""
    if not isinstance(address, str) or not address.strip():
        return None
    rest = address.strip().partition("://")[2] or address.strip()
    rest = rest.split("/", 1)[0].rpartition("@")[2]
    if rest.startswith("["):  # [IPv6]:port
        host = rest[1:].split("]", 1)[0]
    else:
        host = rest.rsplit(":", 1)[0] if rest.count(":") == 1 else rest
    host = host.strip().lower().rstrip(".")
    if host.endswith(".local"):
        host = host[: -len(".local")]
    return host or None


def _key_of(entity: dict) -> str:
    return f"{entity.get('translation_key') or ''}|{entity.get('unique_id') or ''}".lower()


def _is(entity: dict, keys: tuple[str, ...]) -> bool:
    text = _key_of(entity)
    return any(text.startswith(f"{key}|") or text.endswith(f"_{key}") or text.endswith(f"|{key}") for key in keys)


def smlight_candidates(devices: list[dict], entities: list[dict]) -> list[dict]:
    """Every SMLIGHT device with a core temperature sensor, from HA's device and entity registries."""
    by_device: dict[str, dict[str, str]] = {}
    for entity in entities or []:
        entity_id = str(entity.get("entity_id") or "")
        if (
            entity.get("platform") != SMLIGHT_PLATFORM
            or not entity_id.startswith("sensor.")
            or entity.get("disabled_by")
            or not entity.get("device_id")
        ):
            continue
        slot = "main" if _is(entity, MAIN_KEYS) else "radio" if _is(entity, RADIO_KEYS) else None
        if slot:
            by_device.setdefault(entity["device_id"], {}).setdefault(slot, entity_id)
    names = {d.get("id"): d for d in devices or []}
    out = []
    for device_id, found in by_device.items():
        if "main" not in found:
            continue
        device = names.get(device_id) or {}
        out.append(
            {
                "device_id": device_id,
                "name": str(device.get("name_by_user") or device.get("name") or "")[:80],
                "host": host_of(device.get("configuration_url")),
                "main": found["main"],
                "radio": found.get("radio"),
            }
        )
    return sorted(out, key=lambda c: c["device_id"])


def pick(candidates: list[dict], address: Any, zigbee_networks: int) -> dict | None:
    """The SMLIGHT device that is this network's coordinator, or None.

    `address` is what the network connects to (Zigbee2MQTT's serial port target). A device whose
    configuration URL has the same host wins. Without a match, the only SMLIGHT device is used when
    there is also only one Zigbee network. Two devices on one host match nothing.
    """
    host = host_of(address)
    if host:
        same = [c for c in candidates if c.get("host") == host]
        if len(same) == 1:
            return same[0]
        if same:
            return None
    if len(candidates) == 1 and zigbee_networks == 1:
        return candidates[0]
    return None


def temperature_sensors(states: list[dict]) -> list[dict]:
    """HA's temperature sensors for the manual pick list: [{entity_id, name, unit}], by name."""
    out = []
    for state in states or []:
        entity_id = str(state.get("entity_id") or "")
        attrs = state.get("attributes") if isinstance(state.get("attributes"), dict) else {}
        if not _ENTITY_RE.match(entity_id) or attrs.get("device_class") != "temperature":
            continue
        out.append(
            {
                "entity_id": entity_id,
                "name": str(attrs.get("friendly_name") or entity_id)[:120],
                "unit": str(attrs.get("unit_of_measurement") or "")[:8],
            }
        )
    out.sort(key=lambda s: (s["name"].lower(), s["entity_id"]))
    return out[:MAX_LISTED]


def record_hour(hours: list, now: float, celsius: float) -> list[list]:
    """`hours` with this reading folded into its hour, trimmed to the last 7 days."""
    start = int(now // HOUR) * HOUR
    out = [list(h) for h in hours or [] if isinstance(h, (list, tuple)) and len(h) == 3 and h[0] < start]
    last = next((h for h in hours or [] if isinstance(h, (list, tuple)) and len(h) == 3 and h[0] == start), None)
    low, high = (min(last[1], celsius), max(last[2], celsius)) if last else (celsius, celsius)
    out.append([start, round(low, 1), round(high, 1)])
    return [h for h in out if h[0] > start - HISTORY_HOURS * HOUR]


def held_seconds(hours: list, limit: float, now: float) -> int:
    """How long the temperature has stayed at or above `limit` up to now, in seconds (0 when it hasn't).

    Counts back over hours with no gap whose lowest reading was at or above the limit, so the hour in
    which it crossed the limit doesn't count. Nothing is held when the newest reading is stale.
    """
    rows = [h for h in hours or [] if isinstance(h, (list, tuple)) and len(h) == 3]
    if not rows or now - rows[-1][0] > STALE_SECONDS:
        return 0
    since = None
    expected = rows[-1][0]
    for start, low, _high in reversed(rows):
        if start != expected or low < limit:
            break
        since = start
        expected = start - HOUR
    return max(0, int(now - since)) if since is not None else 0


def limit_of(options: dict) -> int:
    """The coordinator_hot_celsius setting, kept inside 40 to 100."""
    value = (options or {}).get("coordinator_hot_celsius", DEFAULT_LIMIT)
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return DEFAULT_LIMIT
    return int(min(LIMIT_MAX, max(LIMIT_MIN, value)))


def hot_issue(temp: Any, limit: float, now: float) -> dict | None:
    """Params for the coordinator_hot check: held at or above the limit for 3 hours, else None."""
    if not isinstance(temp, dict) or not isinstance(temp.get("celsius"), (int, float)):
        return None
    if temp["celsius"] < limit:
        return None
    held = held_seconds(temp.get("hours") or [], limit, now)
    if held < HELD_SECONDS:
        return None
    return {"value": temp.get("value"), "unit": temp.get("unit") or "°C", "limit": int(limit), "hours": held // HOUR}
