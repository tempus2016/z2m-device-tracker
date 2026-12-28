"""POST routes for upkeep: batteries, maintenance, firmware notes, names, areas, advice, assignments.

Part of the app that main.py starts: it reads the state main.py builds (tracker, options and the rest).
"""

from __future__ import annotations

import threading
from datetime import datetime

from app_replace import record_battery_replaced
from main import automation_check, discovery, home_assistant, tracker, zha_devices
from routes import post
from zha import ZHA_INSTANCE


@post("/api/power_on/set")
def _post_power_on_set(body: dict, ieee: str) -> tuple[int, dict]:
    """Change what devices do after a power cut: {"items": [{"ieee", "key", "value"}]}."""
    result = tracker.set_power_on(body.get("items"))
    return 200 if result["ok"] else 409 if result.get("busy") else 400, result


@post("/api/power_on/read")
def _post_power_on_read(body: dict, ieee: str) -> tuple[int, dict]:
    result = tracker.read_power_on()
    return 200 if result["ok"] else 409 if result.get("busy") else 400, result


@post("/api/safety/start")
def _post_safety_start(body: dict, ieee: str) -> tuple[int, dict]:
    """Listen for the test signals of smoke, gas, CO and leak sensors: {"devices": [ieee], "minutes"}."""
    result = tracker.start_safety_test(body.get("devices"), body.get("minutes"))
    return 200 if result["ok"] else 409 if result.get("busy") or result.get("alarm") else 400, result


@post("/api/safety/stop")
def _post_safety_stop(body: dict, ieee: str) -> tuple[int, dict]:
    result = tracker.stop_safety_test()
    return 200 if result["ok"] else 409, result


@post("/api/safety/reminder")
def _post_safety_reminder(body: dict, ieee: str) -> tuple[int, dict]:
    """A recurring test task for the chosen devices: {"devices": [ieee], "title", "days"}."""
    result = tracker.set_safety_reminder(body.get("devices"), body.get("title"), body.get("days"))
    return 200 if result["ok"] else 400, result


@post("/api/holiday")
def _post_holiday(body: dict, ieee: str) -> tuple[int, dict]:
    """What is likely to fail while away: {"leave", "back"}. A POST so the dates are in no address, which a
    proxy may log. Nothing is saved."""
    result = tracker.holiday_check(body.get("leave"), body.get("back"))
    return 200 if result["ok"] else 400, result


@post("/api/goals")
def _post_goals(body: dict, ieee: str) -> tuple[int, dict]:
    """Set a reliability goal for a group of devices, or change it: {"kind", "net", "target", "percent"}."""
    result = tracker.save_goal(body)
    return 200 if result["ok"] else 400, result


@post("/api/goals/remove")
def _post_goals_remove(body: dict, ieee: str) -> tuple[int, dict]:
    ok = tracker.remove_goal(body.get("id"))
    return 200 if ok else 404, {"ok": ok}


@post("/api/battery_day")
def _post_battery_day(body: dict, ieee: str) -> tuple[int, dict]:
    """The batteries worth changing on one day: {"date", "months"} (1, 3 or 6). Nothing is saved."""
    result = tracker.battery_day(body.get("date"), body.get("months"))
    return 200 if result["ok"] else 400, result


@post("/api/battery")
def _post_battery(body: dict, ieee: str) -> tuple[int, dict]:
    ok = tracker.set_battery_info(ieee, body.get("info") if isinstance(body.get("info"), dict) else {})
    threading.Thread(target=discovery.sync, daemon=True).start()
    return 200 if ok else 404, {"ok": ok}


@post("/api/battery/replaced")
def _post_battery_replaced(body: dict, ieee: str) -> tuple[int, dict]:
    date = str(body.get("date") or datetime.now(tracker.local_tz).date().isoformat())
    brand = body.get("brand") if isinstance(body.get("brand"), str) else None
    cells = body.get("cells")
    if cells is not None:
        error = tracker.check_cells(ieee, cells, date, body.get("move") is True)
        if error:
            return 400, {"ok": False, "entry": None, "error": error}
    entry = record_battery_replaced(
        ieee, date, "Shepherd", str(body.get("note") or ""), brand, body.get("early") is True, cells
    )
    return (
        200 if entry else 400,
        {"ok": bool(entry), "entry": entry, "error": None if entry else "Invalid device or date"},
    )


@post("/api/battery_prices")
def _post_battery_prices(body: dict, ieee: str) -> tuple[int, dict]:
    result = tracker.set_battery_prices(body.get("prices"))
    return 200 if result["ok"] else 400, result


@post("/api/battery_brands/price")
def _post_battery_brands_price(body: dict, ieee: str) -> tuple[int, dict]:
    result = tracker.set_brand_price(body.get("type"), body.get("brand"), body.get("price"))
    return 200 if result["ok"] else 400, result


@post("/api/battery_stock")
def _post_battery_stock(body: dict, ieee: str) -> tuple[int, dict]:
    result = tracker.set_battery_stock(str(body.get("type") or ""), body.get("count"), body.get("delta"))
    return 200 if result["ok"] else 400, result


@post("/api/device_spares")
def _post_device_spares(body: dict, ieee: str) -> tuple[int, dict]:
    result = tracker.set_device_spare(
        body.get("model"), body.get("count"), body.get("delta"), remove=body.get("remove") is True
    )
    return 200 if result["ok"] else 400, result


@post("/api/battery_brands/add")
def _post_battery_brands_add(body: dict, ieee: str) -> tuple[int, dict]:
    result = tracker.add_brand(body.get("brand"))
    return 200 if result["ok"] else 400, result


@post("/api/battery_brands/remove")
def _post_battery_brands_remove(body: dict, ieee: str) -> tuple[int, dict]:
    result = tracker.remove_brand(body.get("brand"))
    return 200 if result["ok"] else 400, result


@post("/api/battery/brand")
def _post_battery_brand(body: dict, ieee: str) -> tuple[int, dict]:
    ok = tracker.set_battery_brand(ieee, body.get("index"), body.get("brand"))
    return 200 if ok else 400, {"ok": ok, "error": None if ok else "Invalid device, entry or brand"}


@post("/api/battery/cells")
def _post_battery_cells(body: dict, ieee: str) -> tuple[int, dict]:
    """Which numbered cells went in at a recorded change: {ieee, index, cells, move}."""
    result = tracker.set_replacement_cells(ieee, body.get("index"), body.get("cells"), body.get("move") is True)
    return 200 if result["ok"] else 400, result


@post("/api/battery_cells")
def _post_cells(body: dict, ieee: str) -> tuple[int, dict]:
    """Add numbered rechargeable cells, or change one: {"cell": {...}, "amount"}."""
    result = tracker.save_cell(body.get("cell"), body.get("amount", 1))
    return 200 if result["ok"] else 400, result


@post("/api/battery_cells/state")
def _post_cells_state(body: dict, ieee: str) -> tuple[int, dict]:
    """{"ids", "action"}: charged, charge, out, retire or unretire."""
    result = tracker.set_cells_state(body.get("ids"), body.get("action"))
    return 200 if result["ok"] else 400, result


@post("/api/battery_cells/remove")
def _post_cells_remove(body: dict, ieee: str) -> tuple[int, dict]:
    result = tracker.remove_cell(body.get("id"))
    return 200 if result["ok"] else 404, result


@post("/api/battery/pending")
def _post_battery_pending(body: dict, ieee: str) -> tuple[int, dict]:
    action = body.get("action")
    ok = action in ("confirm", "dismiss") and tracker.resolve_battery_pending(ieee, action == "confirm")
    threading.Thread(target=discovery.sync, daemon=True).start()
    return 200 if ok else 404, {"ok": ok}


@post("/api/battery/unreliable")
def _post_battery_unreliable(body: dict, ieee: str) -> tuple[int, dict]:
    ok = tracker.set_battery_unreliable(ieee, body.get("unreliable"))
    threading.Thread(target=discovery.sync, daemon=True).start()
    return 200 if ok else 400, {"ok": ok}


@post("/api/battery/rechargeable")
def _post_battery_rechargeable(body: dict, ieee: str) -> tuple[int, dict]:
    ok = tracker.set_battery_rechargeable(ieee, body.get("rechargeable"))
    threading.Thread(target=discovery.sync, daemon=True).start()
    return 200 if ok else 400, {"ok": ok}


@post("/api/battery/remove")
def _post_battery_remove(body: dict, ieee: str) -> tuple[int, dict]:
    ok = tracker.remove_battery_replacement(ieee, int(body.get("index", -1)))
    threading.Thread(target=discovery.sync, daemon=True).start()
    return 200 if ok else 404, {"ok": ok}


@post("/api/maintenance")
def _post_maintenance(body: dict, ieee: str) -> tuple[int, dict]:
    result = tracker.set_maintenance_task(ieee, body.get("task"))
    return 200 if result["ok"] else (404 if result["error"] == "Unknown device" else 400), result


@post("/api/repairs")
def _post_repairs(body: dict, ieee: str) -> tuple[int, dict]:
    """Add to a device's repair log, or change an entry: {"entry": {"id"?, "action", "date", "note", "outcome"}}."""
    result = tracker.save_repair(ieee, body.get("entry"))
    return 200 if result["ok"] else (404 if result["error"] in ("Unknown device", "Unknown entry") else 400), result


@post("/api/repairs/remove")
def _post_repairs_remove(body: dict, ieee: str) -> tuple[int, dict]:
    ok = tracker.remove_repair(ieee, str(body.get("id") or ""))
    return 200 if ok else 404, {"ok": ok}


@post("/api/firmware_notes")
def _post_firmware_notes(body: dict, ieee: str) -> tuple[int, dict]:
    result = tracker.save_firmware_note(body.get("note"))
    return 200 if result["ok"] else 400, result


@post("/api/firmware_notes/delete")
def _post_firmware_notes_delete(body: dict, ieee: str) -> tuple[int, dict]:
    ok = tracker.delete_firmware_note(str(body.get("id") or ""))
    return 200 if ok else 404, {"ok": ok}


@post("/api/maintenance/remove")
def _post_maintenance_remove(body: dict, ieee: str) -> tuple[int, dict]:
    ok = tracker.remove_maintenance_task(ieee, str(body.get("id") or ""))
    return 200 if ok else 404, {"ok": ok}


@post("/api/maintenance/done")
def _post_maintenance_done(body: dict, ieee: str) -> tuple[int, dict]:
    result = tracker.maintenance_done(ieee, str(body.get("id") or ""), body.get("date"))
    return 200 if result["ok"] else 400, result


@post("/api/rename")
def _post_rename(body: dict, ieee: str) -> tuple[int, dict]:
    actions = zha_devices if tracker.instance_of(ieee) == ZHA_INSTANCE else tracker
    result = actions.rename(ieee, str(body.get("name") or ""))
    return 200 if result["ok"] else 400, result


@post("/api/area")
def _post_area(body: dict, ieee: str) -> tuple[int, dict]:
    device_id = tracker.ha_device_ids.get(ieee)
    if not device_id:
        # The device list is only re-read every few hours, so a newly
        # paired device may be in HA already. Ask HA directly before giving up.
        device_id = home_assistant.find_device(ieee)
        if device_id:
            with tracker.lock:
                tracker.ha_device_ids[ieee] = device_id
                home_assistant.device_ids[ieee] = device_id
    if not device_id:
        return 400, {"ok": False, "error": "This device isn't in Home Assistant's device list"}
    else:
        area_id = body.get("area_id") or None
        home_assistant.set_device_area(device_id, area_id)
        names = {a["id"]: a["name"] for a in home_assistant.list_areas()}
        with tracker.lock:
            record = tracker.data["devices"].get(ieee)
            if record is not None:
                record["area"] = names.get(area_id) if area_id else None
                tracker._changed(structural=True)
        threading.Thread(target=discovery.sync, daemon=True).start()
        return 200, {"ok": True}


@post("/api/z2m/last_seen")
def _post_z2m_last_seen(body: dict, ieee: str) -> tuple[int, dict]:
    result = tracker.turn_on_last_seen(str(body.get("instance") or ""))
    if result["ok"]:
        # Zigbee2MQTT sends its new settings in bridge/info just after answering.
        threading.Timer(2, tracker.evaluate_health).start()
    return 200 if result["ok"] else (400 if result["error"] == "Unknown network" else 502), result


@post("/api/advice/dismiss")
def _post_advice_dismiss(body: dict, ieee: str) -> tuple[int, dict]:
    """Hide a problem by its key: {key} for good, {key, days} for some days. {key, restore: true} brings it back."""
    if body.get("restore") is True:
        ok = tracker.restore_advice(str(body.get("key") or ""))
        return 200 if ok else 404, {"ok": ok}
    try:
        days = float(body.get("days") or 0)
    except (TypeError, ValueError):
        days = -1.0
    if not 0 <= days <= 365:
        return 400, {"ok": False, "error": "days must be a number from 0 to 365"}
    ok = tracker.dismiss_advice(str(body.get("key") or ""), days or None)
    return 200 if ok else 404, {"ok": ok}


@post("/api/automations/check")
def _post_automations_check(body: dict, ieee: str) -> tuple[int, dict]:
    """Read Home Assistant's automations again now. Can take some seconds with hundreds of them."""
    if not home_assistant.available:
        return 409, {"ok": False, "error": "Home Assistant isn't connected"}
    result = automation_check.run()
    if result != "ok":
        error = {
            "busy": "A check is already running",
            "starting": "Home Assistant is still starting. Try again in a few minutes.",
        }.get(result, "Couldn't read Home Assistant's automations. The app log says why.")
        return 502 if result == "failed" else 409, {"ok": False, "error": error}
    return 200, {"ok": True, **{k: v for k, v in (tracker.broken_automations() or {}).items() if k != "items"}}


@post("/api/assign")
def _post_assign(body: dict, ieee: str) -> tuple[int, dict]:
    """Give a Health problem to someone: {key, who, remind}. who null clears it; remind is null, 1, 3,
    7 (days from today) or "keep". {forget: name} takes a name off the list instead."""
    if "forget" in body:
        if set(body) - {"forget"}:
            return 400, {"ok": False, "error": "forget takes no other keys"}
        result = tracker.forget_assignee(body["forget"])
    elif set(body) - {"key", "who", "remind"} or "key" not in body or "who" not in body:
        return 400, {"ok": False, "error": "send key, who and remind"}
    else:
        result = tracker.assign_issue(body["key"], body["who"], body.get("remind"))
    return 200 if result["ok"] else 400, result


@post("/api/disagree/calibrate")
def _post_disagree_calibrate(body: dict, ieee: str) -> tuple[int, dict]:
    result = tracker.calibrate_disagree(str(body.get("key") or ""))
    return 200 if result["ok"] else 400, result
