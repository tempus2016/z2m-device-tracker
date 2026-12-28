"""Safety tests: did a smoke, gas, CO or leak sensor's test signal reach Shepherd?

Pure functions, no I/O and no clock. tracker_safety.py holds the running test and the log.

What this checks is the way from the sensor over Zigbee and Zigbee2MQTT to Shepherd. It can't tell
whether the sensor detects smoke, gas or water, and it never sends anything to a device.

Rules for a signal
------------------
- The sensor's alarm reading, or its own "being tested" reading, has to turn on while a test runs. One
  that arrives outside a test is never counted: it may be a real alarm.
- Zigbee2MQTT repeats every reading it knows with each message, so only a change from off to on counts,
  never a reading that was on already.
- A retained message, a cached state sent again and a message whose last_seen is old don't count.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

# Zigbee2MQTT's names for the alarm readings. "gas" is also a gas meter's total: only on/off ones count.
ALARMS = ("smoke", "gas", "carbon_monoxide", "water_leak")
# On while the button on the sensor is pressed, on the models that have it.
TEST = "test"
STATE, SET = 1, 2
MAX_KEYS = 8

# Results: the signal arrived, nothing arrived, or Shepherd restarted meanwhile and may have missed it.
OK, NONE, CUT = "ok", "none", "cut"
RESULTS = (OK, NONE, CUT)
# Tests kept per device: two years of monthly ones.
MAX_LOG = 24

MINUTES = 10
MIN_MINUTES, MAX_MINUTES = 1, 60
MAX_DEVICES = 200


def signals(exposes: Any) -> dict[str, dict]:
    """The readings of a Zigbee2MQTT definition that show a test: {property: {"kind", "on"}}. Empty for a
    device that is no smoke, gas, CO or leak sensor."""
    found: dict[str, dict] = {}
    for item in exposes if isinstance(exposes, list) else []:
        if not isinstance(item, dict) or item.get("type") != "binary":
            continue
        prop, access = item.get("property"), item.get("access", STATE)
        kind = item.get("name") or prop
        if not isinstance(prop, str) or not prop or len(prop) > 60 or kind not in (*ALARMS, TEST):
            continue
        # A "test" that can be set is a command: it would only show our own or somebody's request.
        if not isinstance(access, int) or not access & STATE or (kind == TEST and access & SET):
            continue
        on = item.get("value_on", True)
        if isinstance(on, (bool, str, int)) and len(found) < MAX_KEYS:
            found[prop] = {"kind": kind, "on": on}
    return found if any(s["kind"] in ALARMS for s in found.values()) else {}


def is_on(signal: dict, value: Any) -> bool:
    # Same type too: 1 equals True in Python.
    return type(value) is type(signal["on"]) and value == signal["on"]


def observe(known: dict[str, bool], found: dict[str, dict], payload: dict) -> list[str]:
    """Update `known` ({property: on}) from a payload. Returns the readings that turned on with it."""
    turned = []
    for prop, signal in found.items():
        if payload.get(prop) is None:
            continue
        on = is_on(signal, payload[prop])
        if on and not known.get(prop):
            turned.append(prop)
        known[prop] = on
    return turned


def _time(value: Any) -> str | None:
    if not isinstance(value, str) or len(value) > 40:
        return None
    try:
        return value if datetime.fromisoformat(value).tzinfo else None
    except ValueError:
        return None


def clean_log(raw: Any) -> list[dict]:
    """A device's stored tests, oldest first."""
    out = []
    for entry in raw if isinstance(raw, list) else []:
        if isinstance(entry, dict) and entry.get("result") in RESULTS and _time(entry.get("at")):
            kind = entry.get("kind")
            out.append(
                {"at": entry["at"], "result": entry["result"], "kind": kind if kind in (*ALARMS, TEST) else None}
            )
    return out[-MAX_LOG:]


def clean_window(raw: Any) -> dict | None:
    """The stored running test: {"started", "ends", "cut", "devices": {ieee: heard at or None}}."""
    if not isinstance(raw, dict) or not isinstance(raw.get("devices"), dict):
        return None
    started, ends = _time(raw.get("started")), _time(raw.get("ends"))
    if not started or not ends:
        return None
    devices = {i: _time(at) for i, at in list(raw["devices"].items())[:MAX_DEVICES] if isinstance(i, str)}
    return {"started": started, "ends": ends, "cut": raw.get("cut") is True, "devices": devices} if devices else None
