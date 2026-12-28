"""Which of Shepherd's entities a ZHA device gets, and what they show (no HA imports).

The same set, names and rules as the app gives a Zigbee2MQTT device through MQTT discovery
(discovery.py in the app). Reconfigure is missing: ZHA has no such command for the app to use.
zha_entities.py turns this into entities."""

from __future__ import annotations

import re
from collections.abc import Iterable
from datetime import date
from typing import Any

# The instance the app files ZHA's devices under.
ZHA = "zha"
UNIQUE_PREFIX = "zha_"
# What the "Battery replaced" button leaves as the note on the change it records.
BUTTON_NOTE = "Home Assistant"

# Before 2025.8 Home Assistant ignores an entity's device_entry, and removes an entity from a device
# that doesn't belong to the entity's own config entry. The only other way in is co-owning the device.
MIN_HA = (2025, 8)

ATTENTION = "attention"
FROZEN = "frozen"
LQI_24H = "lqi_24h"
UPTIME_30D = "uptime_30d"
BATTERY_DAYS = "battery_days"
BATTERY_LAST_REPLACED = "battery_last_replaced"
BATTERY_TYPE = "battery_kind"
PARENT = "parent"
BATTERY_REPLACED = "battery_replaced"

_IEEE_RE = re.compile(r"(?:[0-9a-f]{2}:){7}[0-9a-f]{2}")


def supported(major: int, minor: int) -> bool:
    """Whether this Home Assistant can show an entity on another integration's device without co-owning it."""
    return (major, minor) >= MIN_HA


def zha_ieee(identifiers: Iterable[tuple]) -> str | None:
    """The app's form (0x…) of a ZHA device's address. ZHA writes it as "aa:bb:cc:dd:ee:ff:00:11"."""
    for identifier in identifiers:
        if len(identifier) == 2 and identifier[0] == ZHA:
            text = str(identifier[1]).lower()
            if _IEEE_RE.fullmatch(text):
                return "0x" + text.replace(":", "")
    return None


def _number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def wanted_keys(record: dict) -> set[str]:
    """The entities one device record calls for. Empty for a device that isn't an active ZHA one the app reads."""
    if (
        record.get("instance") != ZHA
        or record.get("status") != "active"
        or record.get("type") == "Coordinator"
        # The app no longer reads ZHA.
        or record.get("frozen")
    ):
        return set()
    keys = {ATTENTION, LQI_24H, UPTIME_30D}
    if record.get("readings"):
        keys.add(FROZEN)
    if record.get("power_source") == "Battery" or _number(record.get("battery")):
        keys.add(BATTERY_DAYS)
    # The app fills this in for battery devices only.
    if record.get("battery_record"):
        keys |= {BATTERY_REPLACED, BATTERY_LAST_REPLACED, BATTERY_TYPE}
    if record.get("type") == "EndDevice":
        keys.add(PARENT)
    return keys


def wanted(data: dict) -> dict[str, tuple[str, str]]:
    """Every entity the app's data calls for: unique id -> (ieee, key).

    Follows the app's "Add entities to Zigbee devices" setting (ha_entities), like the MQTT entities."""
    if (data.get("options") or {}).get("ha_entities") is not True:
        return {}
    return {
        f"{UNIQUE_PREFIX}{ieee}_{key}": (ieee, key)
        for ieee, record in (data.get("devices") or {}).items()
        for key in wanted_keys(record)
    }


def value(key: str, record: dict, devices: dict[str, dict]) -> Any:
    """What an entity shows; None is unknown."""
    issues = record.get("issues") or []
    if key == ATTENTION:
        return any(issue.get("severity") == "warning" for issue in issues)
    if key == FROZEN:
        return any(issue.get("kind") == "frozen" for issue in issues)
    if key == UPTIME_30D:
        return record.get("uptime_30d")
    if key == LQI_24H:
        return (record.get("metrics") or {}).get("lqi_24h")
    if key == BATTERY_DAYS:
        return (record.get("metrics") or {}).get("battery_estimate_days")
    battery = record.get("battery_record") or {}
    if key == BATTERY_TYPE:
        return battery.get("label") or None
    if key == BATTERY_LAST_REPLACED:
        try:
            return date.fromisoformat(battery.get("last_replaced") or "")
        except (TypeError, ValueError):
            return None
    if key == PARENT:
        ieee = ((record.get("routing") or {}).get("parent") or {}).get("ieee")
        return ((devices.get(ieee) or {}).get("friendly_name") or ieee) if ieee else None
    return None


def issue_texts(record: dict) -> list[str]:
    """Every current problem of the device, for the "Needs attention" attribute."""
    return [f"{issue.get('label')}: {issue.get('detail')}" for issue in record.get("issues") or []]


def button_pressed_on(record: dict, day: str) -> bool:
    """Whether the button already recorded a battery change that day: a second press is not a second battery."""
    changes = (record.get("battery_record") or {}).get("replacements") or []
    return any(change.get("date") == day and change.get("note") == BUTTON_NOTE for change in changes)
