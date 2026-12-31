"""POST routes for one device: notes, mutes, reports, storage, bindings, replace, ping, forget.

Part of the app that main.py starts: it reads the state main.py builds (tracker, options and the rest).
"""

from __future__ import annotations

import threading
import time

import demo
from app_alerts import acknowledge_alerts
from app_demo import demo_set
from app_feedback import feedback_report
from app_jobs import run_networkmap
from app_replace import replace_device
from main import base_topics, discovery, home_assistant, tracker, zha_control, zha_devices, zwave_control
from matter import MATTER_INSTANCE
from reporting import clean_fix as clean_reporting_fix
from routes import post
from tracker_photos import NO_PHOTO, UNKNOWN_DEVICE
from zha import ZHA_INSTANCE
from zha_control import NOT_ALLOWED
from zwave_control import NOT_ALLOWED as ZWAVE_NOT_ALLOWED


@post("/api/feedback")
def _post_feedback(body: dict, ieee: str) -> tuple[int, dict]:
    return 200, feedback_report(body)


@post("/api/community/report")
def _post_community_report(body: dict, ieee: str) -> tuple[int, dict]:
    choice = body.get("choice") if isinstance(body.get("choice"), dict) else {}
    result = tracker.community_report(ieee, choice)
    if result is None:
        return 404, {"error": "Unknown device or no model"}
    else:
        return 200, result


@post("/api/community/firmware")
def _post_firmware_report(body: dict, ieee: str) -> tuple[int, dict]:
    # Only writes the report and its link for the page to show: the user posts it on GitHub.
    choice = body.get("choice") if isinstance(body.get("choice"), dict) else {}
    result = tracker.firmware_report(ieee, choice)
    return (200, result) if result else (404, {"error": "No finished firmware update to report on"})


@post("/api/note")
def _post_note(body: dict, ieee: str) -> tuple[int, dict]:
    ok = tracker.set_note(ieee, str(body.get("note") or "")[:2000])
    return 200 if ok else 404, {"ok": ok}


@post("/api/photo")
def _post_photo(body: dict, ieee: str) -> tuple[int, dict]:
    """A photo of where the device is: {"ieee", "data": a JPEG as base64, "caption"}."""
    return _photo_answer(tracker.set_photo(ieee, body.get("data"), body.get("caption")))


@post("/api/photo/caption")
def _post_photo_caption(body: dict, ieee: str) -> tuple[int, dict]:
    return _photo_answer(tracker.set_photo_caption(ieee, body.get("caption")))


@post("/api/photo/remove")
def _post_photo_remove(body: dict, ieee: str) -> tuple[int, dict]:
    return _photo_answer(tracker.remove_photo(ieee))


def _photo_answer(result: dict) -> tuple[int, dict]:
    if result["ok"]:
        return 200, result
    missing = result["error"] in (UNKNOWN_DEVICE, NO_PHOTO)
    return 404 if missing else 507 if result.get("full") else 400, result


@post("/api/asset")
def _post_asset(body: dict, ieee: str) -> tuple[int, dict]:
    ok = tracker.set_asset(ieee, body.get("asset") if isinstance(body.get("asset"), dict) else {})
    return 200 if ok else 404, {"ok": ok}


@post("/api/mute")
def _post_mute(body: dict, ieee: str) -> tuple[int, dict]:
    days = body.get("days")
    ok = tracker.set_muted(
        ieee,
        str(body.get("kind") or ""),
        bool(body.get("muted")),
        float(days) if isinstance(days, (int, float)) and days > 0 else None,
    )
    return 200 if ok else 404, {"ok": ok}


@post("/api/report_every")
def _post_report_every(body: dict, ieee: str) -> tuple[int, dict]:
    # One device ({ieee, seconds}) or many ({items: [{ieee, seconds}, ...]}).
    items = body.get("items") if "items" in body else [{"ieee": ieee, "seconds": body.get("seconds")}]
    if not isinstance(items, list):
        return 400, {"ok": False, "error": "items must be a list"}
    result = tracker.set_report_every_many(items)
    if result["errors"]:
        result["error"] = result["errors"][0]["error"]
    return 200 if result["applied"] or not result["errors"] else 400, result


@post("/api/report_profile")
def _post_report_profile(body: dict, ieee: str) -> tuple[int, dict]:
    result = tracker.set_report_profile(ieee, body.get("profile"), body.get("seconds"))
    return 200 if result["ok"] else 400, result


@post("/api/rhythm_normal")
def _post_rhythm_normal(body: dict, ieee: str) -> tuple[int, dict]:
    result = tracker.rhythm_normal(ieee)
    return 200 if result["ok"] else 400, result


@post("/api/rhythm_forget")
def _post_rhythm_forget(body: dict, ieee: str) -> tuple[int, dict]:
    result = tracker.rhythm_forget(ieee)
    return 200 if result["ok"] else 400, result


@post("/api/report_defaults")
def _post_report_defaults(body: dict, ieee: str) -> tuple[int, dict]:
    result = tracker.set_report_defaults(body.get("defaults"))
    return 200 if result["ok"] else 400, result


@post("/api/stored")
def _post_stored(body: dict, ieee: str) -> tuple[int, dict]:
    # One device ({ieee, stored}) or many ({items: [ieee, ...], stored}).
    items = body.get("items") if "items" in body else [ieee]
    if not isinstance(items, list):
        return 400, {"ok": False, "error": "items must be a list"}
    changed = tracker.set_stored(items[:1000], bool(body.get("stored")))
    return 200, {"ok": True, "changed": changed}


@post("/api/storage_group")
def _post_storage_group(body: dict, ieee: str) -> tuple[int, dict]:
    result = tracker.save_storage_group(body.get("group"))
    return 200 if result["ok"] else 400, result


@post("/api/storage_group/remove")
def _post_storage_group_remove(body: dict, ieee: str) -> tuple[int, dict]:
    ok = tracker.remove_storage_group(str(body.get("id") or ""))
    return 200 if ok else 404, {"ok": ok}


@post("/api/storage_group/store")
def _post_storage_group_store(body: dict, ieee: str) -> tuple[int, dict]:
    changed = tracker.store_group(str(body.get("id") or ""), bool(body.get("stored")))
    if changed is None:
        return 404, {"ok": False, "error": "Unknown group"}
    return 200, {"ok": True, "changed": changed}


@post("/api/critical")
def _post_critical(body: dict, ieee: str) -> tuple[int, dict]:
    ok = tracker.set_critical(ieee, bool(body.get("critical")))
    return 200 if ok else 404, {"ok": ok}


@post("/api/cold")
def _post_cold(body: dict, ieee: str) -> tuple[int, dict]:
    result = tracker.set_cold(ieee, body.get("kind"), body.get("limit"))
    return 200 if result["ok"] else (404 if result["error"] == "Unknown device" else 400), result


@post("/api/appliance")
def _post_appliance(body: dict, ieee: str) -> tuple[int, dict]:
    result = tracker.set_appliance(
        ieee, body.get("outlet", ""), body.get("kind"), body.get("label"), body.get("relearn")
    )
    return 200 if result["ok"] else (404 if result["error"] == "Unknown device" else 400), result


@post("/api/stand_in")
def _post_stand_in(body: dict, ieee: str) -> tuple[int, dict]:
    """Give a sensor a stand-in: one entity in Home Assistant for the two of them."""
    result = tracker.add_stand_in(ieee, body.get("key"), body.get("other"), body.get("other_key"), body.get("name"))
    if result["ok"]:
        threading.Thread(target=discovery.sync, daemon=True).start()
    return 200 if result["ok"] else (404 if result["error"] == "Unknown device" else 400), result


@post("/api/stand_in/remove")
def _post_stand_in_remove(body: dict, ieee: str) -> tuple[int, dict]:
    result = tracker.remove_stand_in(body.get("id"))
    if result["ok"]:
        threading.Thread(target=discovery.sync, daemon=True).start()
    return 200 if result["ok"] else 404, result


@post("/api/limits")
def _post_limits(body: dict, ieee: str) -> tuple[int, dict]:
    changes = {k: body[k] for k in ("battery_percent", "frozen_hours", "weak_lqi", "max_children") if k in body}
    result = tracker.set_limits(ieee, changes)
    return 200 if result["ok"] else (404 if result["error"] == "Unknown device" else 400), result


@post("/api/group/remove_member")
def _post_group_remove_member(body: dict, ieee: str) -> tuple[int, dict]:
    result = tracker.remove_group_member(str(body.get("instance") or ""), str(body.get("group") or ""), ieee)
    return (200 if result["ok"] else 400 if result.get("refused") else 502), result


@post("/api/bindings/ack")
def _post_bindings_ack(body: dict, ieee: str) -> tuple[int, dict]:
    ok = tracker.acknowledge_bindings(ieee)
    return 200 if ok else 404, {"ok": ok}


@post("/api/bindings/restore")
def _post_bindings_restore(body: dict, ieee: str) -> tuple[int, dict]:
    keys = body.get("keys")
    result = tracker.restore_bindings(ieee, [str(k) for k in keys] if isinstance(keys, list) else None)
    return 200 if result["ok"] else 502, result


@post("/api/bind")
def _post_bind(body: dict, ieee: str) -> tuple[int, dict]:
    clusters = body.get("clusters")
    to_ep = body.get("to_endpoint")
    result = tracker.bind(
        ieee,
        str(body.get("target") or ""),
        str(body.get("from_endpoint") or ""),
        None if to_ep in (None, "") else str(to_ep),
        [str(c) for c in clusters] if isinstance(clusters, list) else [],
    )
    return (200 if result["ok"] else 400 if result.get("refused") else 502), result


@post("/api/unbind")
def _post_unbind(body: dict, ieee: str) -> tuple[int, dict]:
    result = tracker.unbind(ieee, str(body.get("target") or ""), str(body.get("from_endpoint") or ""))
    return (200 if result["ok"] else 400 if result.get("refused") else 502), result


@post("/api/bindings/clear_removed")
def _post_bindings_clear_removed(body: dict, ieee: str) -> tuple[int, dict]:
    keys = body.get("keys")
    result = tracker.clear_removed_target_bindings(ieee, [str(k) for k in keys] if isinstance(keys, list) else None)
    return (200 if result["ok"] else 400 if result.get("refused") else 502), result


@post("/api/link")
def _post_link(body: dict, ieee: str) -> tuple[int, dict]:
    result = tracker.link(str(body.get("old") or ""), str(body.get("new") or ""))
    return 200 if result["ok"] else 400, result


@post("/api/replace")
def _post_replace(body: dict, ieee: str) -> tuple[int, dict]:
    carry = body.get("carry") if isinstance(body.get("carry"), dict) else {}
    result = replace_device(str(body.get("old") or ""), str(body.get("new") or ""), carry)
    return 200 if result["ok"] or result["steps"] else 400, result


@post("/api/replace/dismiss")
def _post_replace_dismiss(body: dict, ieee: str) -> tuple[int, dict]:
    ok = tracker.dismiss_replacement(str(body.get("old") or ""), str(body.get("new") or ""))
    return (200, {"ok": True}) if ok else (400, {"ok": False, "error": "Both devices must be known"})


@post("/api/unlink")
def _post_unlink(body: dict, ieee: str) -> tuple[int, dict]:
    return 200, tracker.unlink(str(body.get("old") or ""), str(body.get("new") or ""))


@post("/api/reconfigure")
def _post_reconfigure(body: dict, ieee: str) -> tuple[int, dict]:
    if tracker.instance_of(ieee) == ZHA_INSTANCE:
        result = zha_devices.reconfigure(ieee, body.get("confirmed") is True)
        return 200 if result["ok"] else 409 if result.get("refused") else 502, result
    result = tracker.reconfigure(ieee)
    return 200 if result["ok"] else 502, result


@post("/api/reporting")
def _post_reporting(body: dict, ieee: str) -> tuple[int, dict]:
    # One configured reporting ({ieee, ep, cluster, attribute, min, max, change}) set through Z2M.
    fix, error = clean_reporting_fix(body)
    if fix is None:
        return 400, {"ok": False, "error": error}
    result = tracker.configure_reporting(ieee, fix)
    status = {None: 200, "unknown": 404, "invalid": 400}.get(result.get("reason"), 502)
    return status, result


@post("/api/networkmap")
def _post_networkmap(body: dict, ieee: str) -> tuple[int, dict]:
    instance = body.get("instance") if body.get("instance") in base_topics else None
    # Only Zigbee networks have a scan to start, and ZHA's only with the user's leave (zha_control.py).
    if instance == ZHA_INSTANCE or (instance is None and not tracker.mqtt_topics):
        if not zha_control.allowed:
            return 403, {"ok": False, "error": NOT_ALLOWED}
    elif instance is not None and instance not in tracker.mqtt_topics:
        return 400, {"ok": False, "error": "This network has no routing scan to start"}
    started = run_networkmap(instance, zha=True)
    return (200 if started else 409, {"ok": started, "error": None if started else "A scan is already running"})


@post("/api/zha/backup")
def _post_zha_backup(body: dict, ieee: str) -> tuple[int, dict]:
    """Have ZHA make a coordinator backup now. The answer never holds any of its content."""
    if not zha_control.allowed:
        return 403, {"ok": False, "error": NOT_ALLOWED}
    result = zha_control.back_up()
    return 200 if result["ok"] else 502, result


@post("/api/zwave/rebuild")
def _post_zwave_rebuild(body: dict, ieee: str) -> tuple[int, dict]:
    """Rebuild the routes of one Z-Wave node. There is no way to ask for the whole network."""
    if not zwave_control.allowed:
        return 403, {"ok": False, "error": ZWAVE_NOT_ALLOWED}
    result = zwave_control.rebuild(ieee)
    return 200 if result["ok"] else 400, result


def ping_matter(ieee: str) -> dict:
    """Ping a Matter device through Home Assistant (matter/ping_node). The time is the whole round trip
    through Home Assistant and the Matter server, not the radio alone."""
    with tracker.lock:
        record = tracker.data["devices"].get(ieee)
        problem = tracker.can_ping(record) if record else "Unknown device"
        device_id = tracker.ha_device_ids.get(ieee)
    if problem or not device_id:
        return {"ok": False, "error": problem or "Home Assistant hasn't linked this device yet"}
    started = time.monotonic()
    try:
        answers = home_assistant.ping_matter(device_id)
    except Exception as err:  # noqa: BLE001 - shown to the user
        return {"ok": False, "error": f"Home Assistant couldn't ping it: {err}"}
    ms = round((time.monotonic() - started) * 1000)
    detail = " · ".join(f"{addr}: {'replied' if ok else 'no reply'}" for addr, ok in answers.items())
    if any(answers.values()):
        return {"ok": True, "ms": ms, "addresses": answers, "detail": detail}
    return {"ok": False, "timeout": True, "seconds": max(1, round(ms / 1000)), "addresses": answers, "detail": detail}


@post("/api/identify")
def _post_identify(body: dict, ieee: str) -> tuple[int, dict]:
    # Blink or beep: over MQTT for a Zigbee2MQTT device that exposes identify, else Home Assistant's Identify button.
    with tracker.lock:
        record = tracker.data["devices"].get(ieee)
        route = tracker.identify_route(record) if record else None
        entity_id = tracker.ha_identify.get(ieee)
    if route == "z2m":
        result = tracker.identify(ieee)
        return (200 if result["ok"] else 400 if result.get("refused") else 502), result
    if route == "ha" and entity_id:
        try:
            home_assistant.press_button(entity_id)
        except Exception as err:  # noqa: BLE001 - shown to the user
            return 502, {"ok": False, "error": f"Home Assistant couldn't press {entity_id}: {err}"}
        return 200, {"ok": True, "error": None}
    return 400, {"ok": False, "refused": True, "error": "This device can't identify itself"}


@post("/api/ping")
def _post_ping(body: dict, ieee: str) -> tuple[int, dict]:
    acknowledge_alerts(ieee)
    if tracker.instance_of(ieee) == MATTER_INSTANCE:
        result = ping_matter(ieee)
        return 200 if result["ok"] or result.get("timeout") else 400, result
    result = zha_devices.ping(ieee) if tracker.instance_of(ieee) == ZHA_INSTANCE else tracker.ping(ieee)
    return 200 if result["ok"] or result.get("timeout") else 400, result


@post("/api/remove_long_offline")
def _post_remove_long_offline(body: dict, ieee: str) -> tuple[int, dict]:
    result = tracker.remove_long_offline(ieee)
    return 200 if result["ok"] else 409, result


@post("/api/forget")
def _post_forget(body: dict, ieee: str) -> tuple[int, dict]:
    ok = tracker.forget(ieee)
    return 200 if ok else 404, {"ok": ok}


@post("/api/bluetooth/forget_receiver")
def _post_bluetooth_forget_receiver(body: dict, ieee: str) -> tuple[int, dict]:
    source = body.get("source")
    if not isinstance(source, str) or not source.strip():
        return 400, {"ok": False, "error": "source must be a non-empty string"}
    ok = tracker.forget_bluetooth_receiver(source.strip())
    return 200 if ok else 404, {"ok": ok, **({} if ok else {"error": "No offline receiver with that source"})}


@post("/api/bluetooth/place")
def _post_bluetooth_place(body: dict, ieee: str) -> tuple[int, dict]:
    """Whether a Bluetooth device counts for its room on the coverage card: auto, in or out."""
    choice = body.get("choice")
    if choice not in ("auto", "in", "out"):
        return 400, {"ok": False, "error": "choice must be auto, in or out"}
    ok = tracker.set_bt_place(ieee, choice)
    return 200 if ok else 404, {"ok": ok, **({} if ok else {"error": "Not a Bluetooth device"})}


@post("/api/forget_removed")
def _post_forget_removed(body: dict, ieee: str) -> tuple[int, dict]:
    ieees = body.get("ieees")
    if not isinstance(ieees, list):
        return 400, {"ok": False, "error": "ieees must be a list"}
    return 200, tracker.forget_removed([str(i) for i in ieees[:5000]])


@post("/api/forget_undo")
def _post_forget_undo(body: dict, ieee: str) -> tuple[int, dict]:
    ieees = body.get("ieees")
    if not isinstance(ieees, list):
        return 400, {"ok": False, "error": "ieees must be a list"}
    return 200, tracker.restore_forgotten([str(i) for i in ieees[:5000]])


@post(demo.POST_PATH)
def _post_demo(body: dict, ieee: str) -> tuple[int, dict]:
    return demo_set(body.get("demo_mode") is True)


def _settings_answer(result: dict) -> tuple[int, dict]:
    return 200 if result["ok"] else 409 if result.get("busy") else 400, result


@post("/api/device_settings/restore")
def _post_settings_restore(body: dict, ieee: str) -> tuple[int, dict]:
    """Send the old values of settings that changed by themselves: {"ieee", "keys"}."""
    return _settings_answer(tracker.restore_settings(ieee, body.get("keys")))


@post("/api/device_settings/keep")
def _post_settings_keep(body: dict, ieee: str) -> tuple[int, dict]:
    return _settings_answer(tracker.keep_settings(ieee, body.get("keys")))


@post("/api/device_settings/check")
def _post_settings_check(body: dict, ieee: str) -> tuple[int, dict]:
    return _settings_answer(tracker.check_settings(ieee))


@post("/api/device_settings/copy")
def _post_settings_copy(body: dict, ieee: str) -> tuple[int, dict]:
    """Give one device's settings to others of its model: {"ieee", "keys", "targets"}."""
    return _settings_answer(tracker.copy_settings_to(ieee, body.get("keys"), body.get("targets")))
