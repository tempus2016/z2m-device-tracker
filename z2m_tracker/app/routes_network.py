"""POST routes for the network: pairing, Touchlink, updates, leftovers, retained messages, floor plan, import.

Part of the app that main.py starts: it reads the state main.py builds (tracker, options and the rest).
"""

from __future__ import annotations

import app_migration
from app_alerts import alerts
from app_jobs import refresh_leftovers
from app_summary import send_daily_summary, send_weekly_summary
from install_code import check_install_code
from main import (
    clear_retained,
    clear_retained_commands,
    home_assistant,
    mqtt_topics,
    ota_manager,
    scan_retained,
    tracker,
    zha_control,
    zha_devices,
    zha_pairing,
)
from routes import post
from zha import ZHA_INSTANCE
from zha_code import check_zha_code
from zha_control import NOT_ALLOWED
from zwave import ZWAVE_INSTANCE


@post("/api/signal_marks")
def _post_signal_mark(body: dict, ieee: str) -> tuple[int, dict]:
    """Mark a moment or a period in the interference log: {"label", "start", "end", "lasting"}, times in
    epoch seconds. No start means now; no end means still going."""
    result = tracker.add_signal_mark(body.get("label"), body.get("start"), body.get("end"), body.get("lasting"))
    return 200 if result["ok"] else 400, result


@post("/api/signal_marks/end")
def _post_signal_mark_end(body: dict, ieee: str) -> tuple[int, dict]:
    result = tracker.end_signal_mark(body.get("id"))
    return 200 if result["ok"] else 409, result


@post("/api/signal_marks/delete")
def _post_signal_mark_delete(body: dict, ieee: str) -> tuple[int, dict]:
    result = tracker.delete_signal_mark(body.get("id"))
    return 200 if result["ok"] else 404, result


@post("/api/removal/start")
def _post_removal_start(body: dict, ieee: str) -> tuple[int, dict]:
    """Can I do without this router? Nothing is sent to it: the user unplugs it."""
    result = tracker.start_removal_test(ieee)
    return 200 if result["ok"] else 409, result


@post("/api/removal/unplugged")
def _post_removal_unplugged(body: dict, ieee: str) -> tuple[int, dict]:
    result = tracker.removal_unplugged(ieee)
    return 200 if result["ok"] else 409, result


@post("/api/network_change/start")
def _post_network_change_start(body: dict, ieee: str) -> tuple[int, dict]:
    """Note how every device is before a new channel or coordinator. The user makes the change."""
    net, kind = body.get("net"), body.get("kind")
    if net == "zha" and net in tracker.base_topics and not zha_control.read_network():
        return 502, {"ok": False, "error": "ZHA didn't answer. Check that it is running and try again"}
    result = tracker.start_net_change(net, kind, body.get("target"))
    return 200 if result["ok"] else 409, result


@post("/api/network_change/changed")
def _post_network_change_changed(body: dict, ieee: str) -> tuple[int, dict]:
    result = tracker.net_changed(body.get("net"))
    return 200 if result["ok"] else 409, result


@post("/api/network_change/stop")
def _post_network_change_stop(body: dict, ieee: str) -> tuple[int, dict]:
    result = tracker.stop_net_change(body.get("net"))
    return 200 if result["ok"] else 409, result


@post("/api/removal/stop")
def _post_removal_stop(body: dict, ieee: str) -> tuple[int, dict]:
    result = tracker.stop_removal_test(ieee)
    return 200 if result["ok"] else 409, result


@post("/api/walk/start")
def _post_walk_start(body: dict, ieee: str) -> tuple[int, dict]:
    """Walk test: carry this device round the home (tracker_walk.py)."""
    result = tracker.start_walk(ieee)
    return 200 if result["ok"] else 409, result


@post("/api/walk/look")
def _post_walk_look(body: dict, ieee: str) -> tuple[int, dict]:
    """The page is open: a mains device may be asked once more. Without these calls nothing is sent."""
    result = tracker.walk_look(body.get("id"))
    return 200 if result["ok"] else 409, result


@post("/api/walk/room")
def _post_walk_room(body: dict, ieee: str) -> tuple[int, dict]:
    result = tracker.walk_room(body.get("id"), body.get("room"))
    return 200 if result["ok"] else 409, result


@post("/api/walk/unheard")
def _post_walk_unheard(body: dict, ieee: str) -> tuple[int, dict]:
    result = tracker.walk_unheard(body.get("id"))
    return 200 if result["ok"] else 409, result


@post("/api/walk/stop")
def _post_walk_stop(body: dict, ieee: str) -> tuple[int, dict]:
    result = tracker.stop_walk(body.get("id"), body.get("keep") is not False)
    return 200 if result["ok"] else 409, result


@post("/api/walk/delete")
def _post_walk_delete(body: dict, ieee: str) -> tuple[int, dict]:
    result = tracker.delete_walk(body.get("id"))
    return 200 if result["ok"] else 404, result


@post("/api/migration/start")
def _post_migration_start(body: dict, ieee: str) -> tuple[int, dict]:
    """Plan a move between ZHA and Zigbee2MQTT: {"from", "to", "devices": [ieee]}. Nothing is sent to a device."""
    result = app_migration.start(body.get("from"), body.get("to"), body.get("devices"))
    return 200 if result["ok"] else 400, result


@post("/api/migration/device")
def _post_migration_device(body: dict, ieee: str) -> tuple[int, dict]:
    """What the user says about one device of the plan: {"ieee", "do": "now", "skip", "unskip" or "done"}."""
    does = {
        "now": tracker.migration_now,
        "skip": lambda i: tracker.migration_skip(i, True),
        "unskip": lambda i: tracker.migration_skip(i, False),
        "done": tracker.migration_tick,
    }
    act = does.get(body["do"]) if isinstance(body.get("do"), str) else None
    if act is None:
        return 400, {"ok": False, "error": "Unknown action"}
    result = act(ieee)
    return 200 if result["ok"] else 409, result


@post("/api/migration/carry")
def _post_migration_carry(body: dict, ieee: str) -> tuple[int, dict]:
    """The user confirmed one device: {"ieee", "carry": {"name", "area", "entity_ids"}}."""
    result = app_migration.carry(ieee, body.get("carry") if isinstance(body.get("carry"), dict) else {})
    return 200 if result["ok"] else 409, result


@post("/api/migration/pause")
def _post_migration_pause(body: dict, ieee: str) -> tuple[int, dict]:
    result = tracker.pause_migration(body.get("paused") is True)
    return 200 if result["ok"] else 409, result


@post("/api/migration/end")
def _post_migration_end(body: dict, ieee: str) -> tuple[int, dict]:
    result = tracker.end_migration()
    return 200 if result["ok"] else 409, result


@post("/api/pairing")
def _post_pairing(body: dict, ieee: str) -> tuple[int, dict]:
    instance = body.get("instance") if body.get("instance") in mqtt_topics else (mqtt_topics or [""])[0]
    result = tracker.start_pairing(
        instance,
        int(body.get("seconds") or 0),
        str(body.get("via") or "") or None,
        str(body.get("target") or "") or None,
    )
    if result["ok"] and not body.get("seconds"):
        alerts.check()
    return 200 if result["ok"] else 502, result


@post("/api/pairing/install_code")
def _post_pairing_install_code(body: dict, ieee: str) -> tuple[int, dict]:
    """Check an install code ("check": true, nothing is sent) or add it and open pairing."""
    if body.get("check"):
        checked = check_install_code(body.get("code"))
        return 200, {k: checked[k] for k in ("ok", "code", "kind", "length", "message")}
    instance = str(body.get("instance") or "")
    if instance not in mqtt_topics:
        return 400, {"ok": False, "error": "Install codes only work on a Zigbee2MQTT network"}
    try:
        seconds = int(body.get("seconds") or 180)
    except (TypeError, ValueError):
        seconds = 180
    result = tracker.add_install_code(instance, body.get("code"), seconds, str(body.get("via") or "") or None)
    return 200 if result["ok"] else (502 if result["added"] else 400), result


@post("/api/zha/pairing")
def _post_zha_pairing(body: dict, ieee: str) -> tuple[int, dict]:
    """Pairing on the ZHA network: {"seconds", "via"} opens it, 0 seconds closes it, "code" (with "address")
    opens it for a device with an install code, and "check": true only looks at the code."""
    if body.get("check"):
        checked = check_zha_code(body.get("code"))
        return 200, {k: checked[k] for k in ("ok", "code", "kind", "length", "message")}
    with_code = "code" in body
    if not with_code and body.get("seconds") in (0, "0", None):
        result = zha_pairing.close()
        return 200 if result["ok"] else 502 if zha_control.allowed else 403, result
    if not zha_control.allowed:
        return 403, {"ok": False, "error": NOT_ALLOWED}
    via = str(body.get("via") or "") or None
    result = zha_pairing.open(body.get("seconds"), via, body.get("code"), body.get("address"), with_code)
    return 200 if result["ok"] else 502 if result["sent"] else 400, result


def _touchlink_network(body: dict) -> str | None:
    instance = str(body.get("instance") or "")
    return instance if instance in mqtt_topics else None


@post("/api/pairing/touchlink/scan")
def _post_touchlink_scan(body: dict, ieee: str) -> tuple[int, dict]:
    """Search for Touchlink devices near the coordinator. Can take up to a minute."""
    instance = _touchlink_network(body)
    if instance is None:
        return 400, {"ok": False, "found": [], "error": "Touchlink only works on a Zigbee2MQTT network"}
    result = tracker.touchlink_scan(instance)
    return 200 if result["ok"] else 502, result


@post("/api/pairing/touchlink/identify")
def _post_touchlink_identify(body: dict, ieee: str) -> tuple[int, dict]:
    """Blink a device the latest search found."""
    instance = _touchlink_network(body)
    if instance is None:
        return 400, {"ok": False, "error": "Touchlink only works on a Zigbee2MQTT network"}
    result = tracker.touchlink_identify(instance, body.get("ieee"), body.get("channel"))
    return 200 if result["ok"] else (502 if result["sent"] else 400), result


@post("/api/pairing/touchlink/reset")
def _post_touchlink_reset(body: dict, ieee: str) -> tuple[int, dict]:
    """Factory reset a device the latest search found. Never the "closest device" form."""
    instance = _touchlink_network(body)
    if instance is None:
        return 400, {"ok": False, "error": "Touchlink only works on a Zigbee2MQTT network"}
    result = tracker.touchlink_reset(instance, body.get("ieee"), body.get("channel"))
    return 200 if result["ok"] else (502 if result["sent"] else 400), result


@post("/api/ota")
def _post_ota(body: dict, ieee: str) -> tuple[int, dict]:
    if body.get("action") == "update":
        # The page asks first, and says so. An automation's request leaves out a lock, an alarm and a
        # sleeping node on Z-Wave.
        force = tracker.instance_of(ieee) != ZWAVE_INSTANCE or body.get("confirmed") is True
        result = ota_manager.enqueue([ieee], force=force, confirmed=body.get("confirmed") is True)
        result["ok"] = bool(result["queued"])
        if not result["ok"]:
            result["error"] = (result["skipped"] or [{}])[0].get("reason") or "Already queued"
    elif body.get("action") == "stop":
        result = ota_manager.stop(ieee)
    elif body.get("action") == "schedule":
        result = ota_manager.schedule(ieee, body.get("force") is True)
    elif body.get("action") == "unschedule":
        result = ota_manager.unschedule(ieee)
    elif body.get("action") == "older":
        result = ota_manager.find_older(ieee)
    elif body.get("action") == "stay":
        ota_manager.forget_older(ieee)
        result = {"ok": True}
    elif body.get("action") == "go_back":
        result = ota_manager.enqueue([ieee], force=body.get("force") is True, older=True)
        result["ok"] = bool(result["queued"])
        if not result["ok"]:
            result["error"] = (result["skipped"] or [{}])[0].get("reason") or "Already queued"
    elif body.get("action") == "check" and tracker.instance_of(ieee) == ZHA_INSTANCE:
        result = zha_devices.check()
    else:
        result = tracker.ota(ieee, str(body.get("action") or ""))
    return 200 if result["ok"] else 502, result


@post("/api/ota/check")
def _post_ota_check(body: dict, ieee: str) -> tuple[int, dict]:
    result = ota_manager.check_all()
    return 200 if result["ok"] else 409, result


@post("/api/ota/queue")
def _post_ota_queue(body: dict, ieee: str) -> tuple[int, dict]:
    force = body.get("force") is True
    if body.get("all") is True:
        result = ota_manager.enqueue_all(force)
    else:
        ieees = [str(x) for x in body.get("ieees") or [] if isinstance(x, str)][:500]
        # A lock, an alarm or a critical ZHA device only goes in when the page asked about that one device.
        result = ota_manager.enqueue(ieees, force, confirmed=body.get("confirmed") is True and len(ieees) == 1)
    return 200, result


@post("/api/ota/cancel")
def _post_ota_cancel(body: dict, ieee: str) -> tuple[int, dict]:
    result = ota_manager.cancel(ieee)
    return 200 if result["ok"] else 404, result


@post("/api/ota/rollout")
def _post_ota_rollout(body: dict, ieee: str) -> tuple[int, dict]:
    """Staged rollout of one model's update: "start" (with the first device), "rest" or "stop"."""
    key, action = str(body.get("key") or ""), body.get("action")
    if action == "start":
        result = ota_manager.rollout_start(key, ieee)
    elif action == "rest":
        result = ota_manager.rollout_rest(key)
    elif action == "stop":
        result = ota_manager.rollout_stop(key)
    else:
        return 400, {"ok": False, "error": "Unknown action"}
    return 200 if result["ok"] else 409, result


@post("/api/ha/remove_leftovers")
def _post_ha_remove_leftovers(body: dict, ieee: str) -> tuple[int, dict]:
    ids = body.get("device_ids")
    ready, known = tracker.leftover_context()
    if not isinstance(ids, list) or not ids:
        return 400, {"ok": False, "error": "No devices chosen"}
    elif not ready or not home_assistant.available:
        return 409, {"ok": False, "error": "Not ready yet, try again in a minute"}
    else:
        result = home_assistant.remove_leftovers([str(x) for x in ids[:500]], known)
        try:
            refresh_leftovers()
        except Exception:  # noqa: BLE001 - the next refresh catches up
            pass
        return 200, result


@post("/api/retained/clear")
def _post_retained_clear(body: dict, ieee: str) -> tuple[int, dict]:
    topics = body.get("topics")
    if not isinstance(topics, list) or not topics:
        return 400, {"ok": False, "error": "No topics chosen"}
    else:
        result = clear_retained([str(t) for t in topics[:2000]])
        return 200 if result["ok"] else 409, result


@post("/api/retained/scan")
def _post_retained_scan(body: dict, ieee: str) -> tuple[int, dict]:
    started = scan_retained()
    return (200 if started else 409, {"ok": started, "error": None if started else "A scan is already running"})


@post("/api/retained_command/clear")
def _post_retained_command_clear(body: dict, ieee: str) -> tuple[int, dict]:
    result = clear_retained_commands(ieee)
    return 200 if result["ok"] else 404 if "topics" not in result else 502, result


@post("/api/summary")
def _post_summary(body: dict, ieee: str) -> tuple[int, dict]:
    return 200, {"ok": True, **(send_daily_summary() if body.get("daily") else send_weekly_summary())}


@post("/api/floorplan/floor")
def _post_floorplan_floor(body: dict, ieee: str) -> tuple[int, dict]:
    floor, error = tracker.floorplan_save_floor(body)
    return (400, {"ok": False, "error": error}) if error else (200, {"ok": True, "floor": floor})


@post("/api/floorplan/floor/remove")
def _post_floorplan_floor_remove(body: dict, ieee: str) -> tuple[int, dict]:
    ok = tracker.floorplan_remove_floor(body.get("id"))
    return (200 if ok else 404), {"ok": ok}


@post("/api/floorplan/image")
def _post_floorplan_image(body: dict, ieee: str) -> tuple[int, dict]:
    error = tracker.floorplan_set_image(body.get("id"), body.get("data"))
    return (400, {"ok": False, "error": error}) if error else (200, {"ok": True})


@post("/api/floorplan/place")
def _post_floorplan_place(body: dict, ieee: str) -> tuple[int, dict]:
    error = tracker.floorplan_place(body.get("id"), ieee, body.get("x"), body.get("y"))
    return (400, {"ok": False, "error": error}) if error else (200, {"ok": True})


@post("/api/floorplan/unplace")
def _post_floorplan_unplace(body: dict, ieee: str) -> tuple[int, dict]:
    return 200, {"ok": tracker.floorplan_unplace(ieee)}


@post("/api/import")
def _post_import(body: dict, ieee: str) -> tuple[int, dict]:
    return 200, tracker.import_history()
