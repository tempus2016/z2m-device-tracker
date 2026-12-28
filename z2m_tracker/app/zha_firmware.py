"""Firmware of ZHA devices as Home Assistant's `update` entities show it. Pure functions: no I/O.

ZHA learns that an update exists when the device asks for one, and gives each device that can be updated an
update entity. Its state is turned into the shape Zigbee2MQTT sends (`state`, `installed_version`,
`latest_version`, `progress`), so the Updates page, the queue and the staged rollout read one thing.
Installing is in zha_devices.py.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable
from typing import Any

# Entities that make a device a lock or an alarm: nothing is changed on one without its own confirmation.
GUARD_DOMAINS = {"lock": "lock", "alarm_control_panel": "alarm", "siren": "alarm"}
GUARD_CLASSES = frozenset({"smoke", "gas", "carbon_monoxide"})


def find(
    ieee_of: Callable[[dict, str], str | None], registry: Iterable[Any], states: Iterable[Any]
) -> tuple[dict[str, str], dict[str, str]]:
    """({entity id: IEEE} of the firmware entities, {IEEE: "lock" or "alarm"}) of ZHA's devices.

    `ieee_of(registry entry, address in its unique ID)` names the device, or None for one to leave out."""
    classes = {
        s.get("entity_id"): (s.get("attributes") or {}).get("device_class") for s in states if isinstance(s, dict)
    }
    updates: dict[str, str] = {}
    guarded: dict[str, str] = {}
    for entry in registry:
        if not isinstance(entry, dict) or entry.get("platform") != "zha":
            continue
        entity_id = str(entry.get("entity_id") or "")
        ieee = ieee_of(entry, str(entry.get("unique_id") or "").partition("-")[0])
        if not ieee:
            continue
        domain = entity_id.split(".")[0]
        if domain == "update":
            if not entry.get("disabled_by"):
                updates[entity_id] = ieee
        elif domain in GUARD_DOMAINS:
            # A lock stays a lock when its entity is disabled.
            if guarded.get(ieee) != "lock":
                guarded[ieee] = GUARD_DOMAINS[domain]
        elif domain == "binary_sensor" and classes.get(entity_id) in GUARD_CLASSES:
            guarded.setdefault(ieee, "alarm")
    return updates, guarded


def _version(value: Any) -> str | None:
    return value.strip()[:64] or None if isinstance(value, str) else None


def payload(state: Any, previous: Any) -> dict | None:
    """An update entity's state as Zigbee2MQTT's `update`, or None when it says nothing.

    `previous` is what the device's record holds. After a restart of Home Assistant ZHA doesn't know which
    versions exist until the device asks again (state "unknown"): an update known before stays on the list."""
    if not isinstance(state, dict) or state.get("state") in (None, "unavailable"):
        return None
    attributes = state.get("attributes") or {}
    before = previous if isinstance(previous, dict) else {}
    installed, latest = _version(attributes.get("installed_version")), _version(attributes.get("latest_version"))
    out = {"state": "idle", "installed_version": installed, "latest_version": latest}
    if attributes.get("in_progress") not in (None, False):
        percent = attributes.get("update_percentage")
        known = isinstance(percent, (int, float)) and not isinstance(percent, bool) and math.isfinite(percent)
        # Whole percents: ZHA reports steps of 0.02 %.
        out.update(state="updating", progress=int(max(0, min(100, percent))) if known else None)
    elif state["state"] == "on":
        out["state"] = "available"
    elif state["state"] == "unknown":
        if installed is None:
            installed = out["installed_version"] = before.get("installed_version")
        if installed is None:
            return None
        offered = before.get("latest_version")
        if before.get("state") in ("available", "updating") and offered and offered != installed:
            out.update(state="available", latest_version=offered)
    return out
