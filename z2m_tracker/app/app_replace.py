"""Replacing a device: battery changes, entity ids kept, the replace check and the swap itself.

Part of the app that main.py starts: it reads the state main.py builds (tracker, options and the rest).
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from datetime import datetime
from typing import Any

from app_jobs import refresh_home_assistant
from ha import plan_entity_ids
from main import _LOGGER, discovery, home_assistant, tracker
from tracker_base import _display_name as tracker_display_name


def record_battery_replaced(
    ieee: str,
    date: str,
    source: str,
    note: str,
    brand: str | None = None,
    early: bool = False,
    cells: list[str] | None = None,
) -> dict | None:
    entry = tracker.add_battery_replacement(ieee, date, source, note, brand, early, cells)
    if entry is None:
        return None
    device_id = tracker.ha_device_ids.get(ieee)
    if device_id and ieee in tracker.ha_battery:
        when = (
            f"{date}T12:00:00"
            if date != datetime.now(tracker.local_tz).date().isoformat()
            else datetime.now(tracker.local_tz).isoformat(timespec="seconds")
        )
        entry["battery_notes_synced"] = home_assistant.battery_notes_replaced(device_id, when)
        if entry["battery_notes_synced"]:
            tracker.ha_battery.setdefault(ieee, {})["last_replaced"] = when
    threading.Thread(target=discovery.sync, daemon=True).start()
    return entry


REPLACE_CARRY = ("name", "area", "bindings", "groups", "settings", "notes", "battery", "remove", "rename_old")


def settled_entity_ids(ieee: str, base_topic: str, before: dict[str, str], timeout: float = 20.0) -> dict[str, str]:
    """The new device's entities once Home Assistant has re-created them after the rename (see settle)."""
    return settle(lambda: home_assistant.device_entity_ids(ieee, base_topic), before, timeout)


def settle(read: Callable[[], Any], before: Any, timeout: float = 20.0) -> Any:
    """What `read` gives once it changed from before and is the same on two reads in a row. Whatever is
    there when the time runs out otherwise."""
    deadline = time.monotonic() + timeout
    last = None
    while True:
        current = read()
        if current and current != before and current == last:
            return current
        if time.monotonic() >= deadline:
            return current
        last = current
        time.sleep(2)


def keep_entity_ids(
    old_entities: dict[str, str], old: tuple[str, str], new: tuple[str, str], before: dict[str, str]
) -> dict:
    """Give the new device the old device's entity IDs, so automations and dashboards keep working.

    old and new are (ieee, base topic). Home Assistant makes new IDs when the new device is renamed, and
    can put the area in front ("living_room_living_room_lamp_plug" when the name already starts with
    the area). An ID the old device still holds (a disabled entity, or a kept old device) moves to
    "<id>_old" first.
    """
    if not old_entities:
        return {"ok": True, "kept": 0, "detail": "The old device has no entities in Home Assistant"}
    moves = plan_entity_ids(old_entities, settled_entity_ids(*new, before))
    if not moves:
        return {"ok": True, "kept": 0, "detail": "Already the same"}
    kept, failed = take_entity_ids(moves, set(home_assistant.device_entity_ids(*old).values()))
    parts = [f"Kept {kept} entity ID{'' if kept == 1 else 's'}"] if kept else []
    return {"ok": not failed, "kept": kept, "detail": ". ".join(parts + failed)}


def take_entity_ids(moves: list[tuple[str, str]], held: set[str]) -> tuple[int, list[str]]:
    """Give each entity the ID it should take: (how many worked, what went wrong with the others).
    held: the IDs the old device still has, which are freed first."""
    kept, failed = 0, []
    for current, wanted in moves:
        try:
            if wanted in held:
                free_entity_id(wanted)
            home_assistant.set_entity_id(current, wanted)
            kept += 1
        except Exception as err:  # noqa: BLE001 - reported per entity
            failed.append(f"{wanted}: {err}")
    return kept, failed


def free_entity_id(entity_id: str) -> None:
    """Move an entity to "<id>_old" (or "_old_2", ...) so its ID is free."""
    error: Exception | None = None
    for n in range(1, 10):
        try:
            home_assistant.set_entity_id(entity_id, f"{entity_id}_old" if n == 1 else f"{entity_id}_old_{n}")
            return
        except RuntimeError as err:
            if "already registered" not in str(err):
                raise
            error = err
    raise RuntimeError(f"No free ID to move the old entity to: {error}")


def replace_check(old_ieee: str, new_ieee: str) -> dict:
    """tracker.replace_check, plus from Home Assistant (when it answers): for each key the new device
    doesn't send, the automations and scripts that use the old device's entity for it; and in
    device_refs, the automations and scripts that name the old device itself by its device id."""
    result = tracker.replace_check(old_ieee, new_ieee)
    if not home_assistant.available:
        return result
    device_id = tracker.ha_device_ids.get(old_ieee)
    if device_id:
        try:
            result["device_refs"] = home_assistant.device_references(device_id)
        except Exception as err:  # noqa: BLE001 - the check still shows the rest
            _LOGGER.warning("Looking up automations that use the old device failed: %s", err)
    if not result["missing"]:
        return result
    with tracker.lock:
        instance = (tracker.data["devices"].get(old_ieee) or {}).get("instance")
    try:
        entities = home_assistant.device_entity_ids(old_ieee, instance) if instance else {}
        wanted = {item["key"]: entities[item["key"]] for item in result["missing"] if item["key"] in entities}
        usage = home_assistant.entity_usage(list(wanted.values())) if wanted else {}
    except Exception as err:  # noqa: BLE001 - the check still shows the keys without their use
        _LOGGER.warning("Looking up what uses the old device's entities failed: %s", err)
        return result
    for item in result["missing"]:
        entity_id = wanted.get(item["key"])
        if entity_id:
            found = usage.get(entity_id) or {}
            item["entity_id"] = entity_id
            item["used_by"] = [
                {"kind": kind[:-1], "name": x["name"], "id": x.get("id")}
                for kind in ("automations", "scripts")
                for x in found.get(kind) or []
            ][:10]
    return result


def replace_device(old_ieee: str, new_ieee: str, carry: dict) -> dict:
    """Swap a device (dead, or working and swapped on purpose) for a new one: carry over what was chosen, then link both histories.

    The old device either goes (remove) or stays under "<name> (old)" (rename_old), so its name is free for the new one.
    """
    problem = tracker.replace_problem(old_ieee, new_ieee)
    if problem:
        return {"ok": False, "error": problem, "steps": []}
    started = time.time()
    want = {key: bool(carry.get(key)) for key in REPLACE_CARRY}
    with tracker.lock:
        old = dict(tracker.data["devices"][old_ieee])
        new_instance = tracker.data["devices"][new_ieee]["instance"]
    old_name = tracker_display_name(old)
    steps: list[dict] = []
    carried: list[str] = []

    def step(key: str, label: str, ok: bool, detail: str = "") -> None:
        steps.append({"key": key, "label": label, "ok": ok, "detail": detail})

    # Read before the old device is removed or renamed: both change or drop its entity IDs.
    old_entities: dict[str, str] | None = None
    new_before: dict[str, str] = {}
    if want["name"] and old_name:
        try:
            old_entities = home_assistant.device_entity_ids(old_ieee, old["instance"])
            new_before = home_assistant.device_entity_ids(new_ieee, new_instance)
        except Exception as err:  # noqa: BLE001 - reported as its own step
            _LOGGER.warning("Reading the entity IDs to keep failed: %s", err)
            step("entity_ids", "Entity IDs", False, f"Couldn't read them from Home Assistant: {err}")

    # Removing the old device takes it out of its groups: read them first.
    groups = tracker.replacement_groups(old_ieee) if want["groups"] else []

    if want["remove"]:
        if old["status"] != "active":
            step("remove", "Remove the old device", True, "Already gone from Zigbee2MQTT")
        else:
            # A working device is asked to leave the network; a dead one can't answer, so it's force-removed.
            result = tracker.remove_from_z2m(old_ieee, leave=old.get("availability") != "offline")
            if not result["ok"]:
                detail = result["error"]
            elif result.get("forced") and old.get("availability") != "offline":
                detail = (
                    "It didn't answer, so it was force-removed. Factory-reset it, or it stays paired to the network"
                )
            else:
                detail = "Removed from Zigbee2MQTT"
            step("remove", "Remove the old device", result["ok"], detail)
            if result["ok"]:
                # Give Home Assistant a moment to drop the old entities so their IDs are free for the new device.
                time.sleep(3)
    elif want["rename_old"] and old["status"] == "active" and old_name:
        old_new_name = tracker.old_name_for(old_ieee)
        result = (
            tracker.rename(old_ieee, old_new_name)
            if old_new_name
            else {"ok": False, "error": "No free name for the old device"}
        )
        step(
            "rename_old",
            "Rename the old device",
            result["ok"],
            f"Renamed to {old_new_name}" if result["ok"] else result["error"],
        )
        if result["ok"]:
            # Give Home Assistant a moment to rename the old entities so their IDs are free for the new device.
            time.sleep(3)
    new_name = None
    if want["name"]:
        if not old_name:
            step("name", "Name", False, "The old device never had a name")
        else:
            result = tracker.rename(new_ieee, old_name)
            if result["ok"]:
                new_name = old_name
                carried.append("name")
            step("name", "Name", result["ok"], f"Renamed to {old_name}" if result["ok"] else result["error"])
    if want["area"]:
        area_name = old.get("area")
        if not area_name:
            step("area", "Area", False, "The old device had no area")
        else:
            try:
                if new_ieee not in tracker.ha_device_ids:
                    refresh_home_assistant()
                device_id = tracker.ha_device_ids.get(new_ieee)
                area_id = next((a["id"] for a in home_assistant.list_areas() if a["name"] == area_name), None)
                if not device_id:
                    step("area", "Area", False, "The new device isn't in Home Assistant yet. Set the area later.")
                elif not area_id:
                    step("area", "Area", False, f"Home Assistant has no area called {area_name} any more")
                else:
                    home_assistant.set_device_area(device_id, area_id)
                    with tracker.lock:
                        record = tracker.data["devices"].get(new_ieee)
                        if record is not None:
                            record["area"] = area_name
                            tracker._changed(structural=True)
                    carried.append("area")
                    step("area", "Area", True, f"Set to {area_name}")
            except Exception as err:  # noqa: BLE001 - HA errors are reported per step
                step("area", "Area", False, str(err))
    if new_name and old_entities is not None:
        # After the area: Home Assistant may re-create the entities once more when it changes.
        try:
            kept = keep_entity_ids(old_entities, (old_ieee, old["instance"]), (new_ieee, new_instance), new_before)
            if kept["kept"]:
                carried.append("entity IDs")
            step("entity_ids", "Entity IDs", kept["ok"], kept["detail"])
        except Exception as err:  # noqa: BLE001 - HA errors are reported per step
            step("entity_ids", "Entity IDs", False, str(err))
    if want["bindings"]:
        if old.get("instance") != new_instance:
            step("bindings", "Bindings", False, "The new device is on a different network")
        else:
            result = tracker.rebind(old_ieee, new_ieee)
            parts = []
            if result.get("done"):
                parts.append(f"{result['done']} re-created")
            for failure in result.get("failed") or []:
                parts.append(f"{'; '.join(failure['labels'])}: {failure['error']}")
            if result.get("skipped"):
                parts.append(f"{result['skipped']} skipped because the target is no longer in Zigbee2MQTT")
            if result.get("unfit"):
                parts.append(f"{result['unfit']} don't fit the new model's endpoints. Set them up in Zigbee2MQTT")
            if result.get("error"):
                parts.append(result["error"])
            if result.get("done"):
                carried.append("bindings")
            step(
                "bindings", "Bindings", result["ok"], ". ".join(p.rstrip(".") for p in parts) or "Nothing to re-create"
            )
    if want["groups"]:
        if old.get("instance") != new_instance:
            step("groups", "Groups", False, "The new device is on a different network")
        elif not groups:
            step("groups", "Groups", True, "Nothing to join")
        else:
            result = tracker.rejoin_groups(old_ieee, new_ieee, groups)
            parts = [f"Joined {', '.join(result['joined'])}"] if result.get("joined") else []
            parts += [f"{f['name']}: {f['error']}" for f in result.get("failed") or []]
            if result.get("unfit"):
                parts.append(
                    f"Not joined, because the new device's endpoints don't match: {', '.join(result['unfit'])}. "
                    "Add it in Zigbee2MQTT"
                )
            if result.get("error"):
                parts.append(result["error"])
            if result.get("joined"):
                carried.append("groups")
            step("groups", "Groups", result["ok"], ". ".join(parts))
    if want["settings"]:
        result = tracker.copy_settings(old_ieee, new_ieee)
        parts = []
        done = result.get("sent", []) + result.get("options", [])
        if done:
            parts.append(f"{len(done)} copied: {', '.join(k.replace('_', ' ') for k in done)}")
        if result.get("left_out"):
            parts.append(
                f"{len(result['left_out'])} left out, because the new device doesn't have them or takes other values: "
                + ", ".join(k.replace("_", " ") for k in result["left_out"])
            )
        if result.get("failed"):
            parts.append(
                "The new device didn't take: "
                + ", ".join(f"{k.replace('_', ' ')} ({why})" for k, why in result["failed"].items())
            )
        if result.get("error"):
            parts.append(result["error"])
        if done:
            carried.append("device settings")
        step("settings", "Device settings", result["ok"], ". ".join(parts) or "Nothing to copy")
    keep_old = old["status"] == "active" and not want["remove"]
    copied = tracker.carry_over(old_ieee, new_ieee, want["notes"], want["battery"], keep_old=keep_old)
    if want["notes"]:
        got = [x for x in copied if x in ("note", "asset", "repair log", "photo")]
        carried += ["notes"] if got else []
        step("notes", "Notes and asset details", True, "Copied" if got else "Nothing to copy")
    if want["battery"]:
        carried += ["battery record"] if "battery" in copied else []
        step("battery", "Battery record", True, "Copied" if "battery" in copied else "Nothing to copy")
    if "stand_in" in copied:
        carried.append("stand-in")
    linked = tracker.link_replacement(old_ieee, new_ieee, carried, new_name)
    tracker.mark_replaced(new_ieee)
    step("link", "Link both histories", linked, "Each logbook points to the other" if linked else "Couldn't link")
    if linked:
        # The new device came off the shelf: count it out of the spares (Upkeep > Models > Spares).
        taken = tracker.take_spare(new_ieee)
        if taken:
            step("spare", "Spares", True, f"Took one {taken['model']} off the shelf. {taken['left']} left")
    if want["battery"]:
        threading.Thread(target=discovery.sync, daemon=True).start()
    _LOGGER.info("Replaced %s with %s: %s", old_ieee, new_ieee, ", ".join(carried) or "history only")
    return {"ok": all(s["ok"] for s in steps), "steps": steps, "started": started}
