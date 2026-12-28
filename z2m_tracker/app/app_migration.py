"""Moving a device between ZHA and Zigbee2MQTT: what is done in Home Assistant once the user confirms it.

Part of the app that main.py starts: it reads the state main.py builds (tracker, options and the rest).
The entity ID steps are the replace wizard's (app_replace.py).
"""

from __future__ import annotations

import threading
from typing import Any

import migration as mg
from app_jobs import refresh_home_assistant
from app_replace import settle, take_entity_ids
from main import _LOGGER, home_assistant, tracker
from sources import stack_of

# One device at a time: each reads Home Assistant's registry and then changes it.
_busy = threading.Lock()


def _entities(lists: tuple, ieee: str, stack: str) -> tuple[dict | None, list[list]]:
    devices, entities, states = lists
    device = mg.ha_device(devices, ieee, stack)
    return device, mg.entities_of(device["id"], stack, entities, states) if device else []


def start(old: Any, new: Any, ieees: Any) -> dict:
    """Make the plan and note the entities each device has now: the old side loses them later."""
    result = tracker.start_migration(old, new, ieees)
    if result["ok"] and home_assistant.available:
        try:
            lists = home_assistant.device_lists()
            tracker.set_migration_entities({ieee: _entities(lists, ieee, stack_of(old))[1] for ieee in set(ieees)})
        except Exception as err:  # noqa: BLE001 - read again when a device is carried over
            _LOGGER.warning("Reading the entities of the devices to move failed: %s", err)
    return result


def carry(ieee: str, want: dict) -> dict:
    """Carry one confirmed device over: its record first, then what was ticked of name, area and entity IDs."""
    if not _busy.acquire(blocking=False):
        return {"ok": False, "busy": True, "error": "Another device is being carried over"}
    try:
        return _carry(ieee, want)
    finally:
        _busy.release()


def _carry(ieee: str, want: dict) -> dict:
    problem = tracker.migration_problem(ieee)
    if problem:
        return {"ok": False, "error": problem}
    ticked = [key for key in mg.CARRY if want.get(key) is True]
    move = tracker.migration_brief() or {}
    old_stack, new_stack = stack_of(move.get("from")), stack_of(move.get("to"))
    lists, unread, refs = None, "Home Assistant isn't connected", []
    old_device, old_entities = None, []
    if home_assistant.available:
        try:
            lists = home_assistant.device_lists()
            old_device, old_entities = _entities(lists, ieee, old_stack)
        except Exception as err:  # noqa: BLE001 - reported with the steps that need it
            _LOGGER.warning("Reading Home Assistant's devices failed: %s", err)
            unread = f"Couldn't read Home Assistant's devices: {err}"
    taken = tracker.migration_take(ieee, old_entities)
    if not taken["ok"]:
        return taken
    new_device, before = _entities(lists, ieee, new_stack) if lists else (None, [])
    missing = unread if lists is None else "The device isn't in Home Assistant on the new side yet. Try again later"
    steps: list[dict] = []

    def step(key: str, ok: bool, detail: str = "") -> None:
        steps.append({"key": key, "ok": ok, "detail": detail})

    renamed = False
    for key in ticked:
        try:
            if key == "name":
                renamed = _name(ieee, taken["name"], new_stack, new_device, missing, step)
            elif new_device is None:
                step(key, False, missing)
            elif key == "area":
                _area(ieee, taken["area"], new_device["id"], step)
            else:
                held = {entity_id for entity_id, _ in old_entities}
                _entity_ids(ieee, new_stack, taken["entities"], before, held, renamed, step)
        except Exception as err:  # noqa: BLE001 - reported per step
            step(key, False, str(err))
    tracker.migration_steps(ieee, steps)
    if old_device is not None:
        try:
            refs = home_assistant.device_references(old_device["id"])
        except Exception as err:  # noqa: BLE001 - extra information
            _LOGGER.warning("Looking up automations that use the old device failed: %s", err)
    threading.Thread(target=refresh_home_assistant, daemon=True).start()
    _LOGGER.info("Carried %s over to %s", ieee, taken["to"])
    return {"ok": True, "complete": all(s["ok"] for s in steps), "steps": steps, "refs": refs}


def _name(ieee: str, name: str | None, stack: str, device: dict | None, missing: str, step: Any) -> bool:
    """True when Zigbee2MQTT renamed it, after which Home Assistant makes its entity IDs again."""
    if not name:
        step("name", False, "The device never had a name")
        return False
    if stack == "zha":
        if device is None:
            step("name", False, missing)
        else:
            home_assistant.set_device_name(device["id"], name)
            step("name", True, f"Renamed to {name}")
        return False
    with tracker.lock:
        same = (tracker.data["devices"].get(ieee) or {}).get("friendly_name") == name
    result = {"ok": True} if same else tracker.rename(ieee, name)
    step("name", result["ok"], f"Renamed to {name}" if result["ok"] else result["error"])
    return result["ok"] and not same


def _area(ieee: str, area: str | None, device_id: str, step: Any) -> None:
    if not area:
        step("area", True, "The device had no area")
        return
    area_id = next((a["id"] for a in home_assistant.list_areas() if a["name"] == area), None)
    if not area_id:
        step("area", False, f"Home Assistant has no area called {area} any more")
        return
    home_assistant.set_device_area(device_id, area_id)
    with tracker.lock:
        record = tracker.data["devices"].get(ieee)
        if record is not None:
            record["area"] = area
            tracker._changed(structural=True)
    step("area", True, f"Set to {area}")


def _entity_ids(
    ieee: str, stack: str, old: list[list], before: list[list], held: set[str], renamed: bool, step: Any
) -> None:
    if not old:
        step("entity_ids", False, "The old entities aren't known. Change the entity IDs in Home Assistant")
        return
    new = before
    if renamed:
        new = settle(lambda: _entities(home_assistant.device_lists(), ieee, stack)[1], before)
    moves, by_hand = mg.match_entities(old, new)
    kept, failed = take_entity_ids(moves, held)
    parts = [f"Kept {kept} entity ID{'' if kept == 1 else 's'}"] if kept else []
    if by_hand:
        parts.append(f"No sure match for {', '.join(by_hand)}. Change these in Home Assistant if you use them")
    step("entity_ids", not failed, ". ".join(parts + failed) or "Already the same")
