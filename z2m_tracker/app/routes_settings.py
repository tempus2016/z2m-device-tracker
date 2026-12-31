"""POST routes for settings: storage trim, settings and the settings file, alerts, setup, test messages.

Part of the app that main.py starts: it reads the state main.py builds (tracker, options and the rest).
"""

from __future__ import annotations

import threading
import time

import alert_replay
import coordinator_temp
import disk_usage
import settings_file
import ui_mode
from app_alerts import alerts
from app_jobs import poll_coordinator_temps
from app_options import SETTINGS
from main import (
    _LOGGER,
    DATA_DIR,
    apply_settings,
    apply_sources,
    discovery,
    home_assistant,
    managed_settings,
    metrics,
    options,
    places,
    size_log,
    tracker,
)
from routes import post


def storage_payload() -> dict:
    """Settings > What Shepherd stores: sizes now and growth. Also notes today's sizes, once a day."""
    sizes = disk_usage.measure(DATA_DIR)
    return disk_usage.report(sizes, size_log.record(sizes, time.time()))


def storage_plan(group: str) -> dict[int, dict]:
    """What a trim of this group would delete, for each age on offer. Deletes nothing."""
    now = time.time()
    if group == "history":
        with tracker.lock:
            return disk_usage.plan_dated(tracker.data["events"], "time", now)
    if group == "trends":
        with metrics.lock:
            return disk_usage.plan_series(metrics.series, now)
    if group == "scans":
        with tracker.lock:
            return disk_usage.plan_dated([s for scans in tracker.scans.values() for s in scans], "at", now)
    return {days: tracker.backup_history.trim(now - days * 86400, apply=False) for days in disk_usage.AGES}


def storage_trim(group: str, days: int) -> dict:
    """Delete one group's data older than `days`. Only ever called from the route below, on request."""
    before = time.time() - days * 86400
    if group == "history":
        with tracker.lock:
            done = disk_usage.trim_dated(tracker.data["events"], "time", before)
            if done["count"]:
                tracker._changed(structural=True)
        tracker.save(force=True)
    elif group == "trends":
        with metrics.lock:
            done = disk_usage.trim_series(metrics.series, before)
            metrics.dirty = True
        metrics.save(force=True)
    elif group == "scans":
        with tracker.lock:
            done = {"count": 0, "bytes": 0}
            for scans in tracker.scans.values():
                part = disk_usage.trim_dated(scans, "at", before)
                done = {key: done[key] + part[key] for key in done}
            tracker._save_scans()
    else:
        done = tracker.backup_history.trim(before)
    return done


@post("/api/storage/trim")
def _post_storage_trim(body: dict, ieee: str) -> tuple[int, dict]:
    group, days = body.get("group"), body.get("days")
    if not disk_usage.valid_trim(group, days):
        return 400, {"ok": False, "error": "Unknown data group or age"}
    try:
        done = storage_trim(group, days)
    except OSError as err:
        _LOGGER.error("Trimming %s failed: %s", group, err)
        return 500, {"ok": False, "error": "Couldn't write the trimmed data"}
    if done["count"]:
        # The drop is a one-off, not a trend: growth for this group starts again from today.
        size_log.restart(group)
    _LOGGER.info("Storage: deleted %s older than %d days on request (%d items)", group, days, done["count"])
    return 200, {"ok": True, **done, "storage": storage_payload()}


@post("/api/settings")
def _post_settings(body: dict, ieee: str) -> tuple[int, dict]:
    changes = body.get("changes") if isinstance(body.get("changes"), dict) else {}
    locked = settings_file.refused(changes, managed_settings["keys"])
    if locked:
        return 409, {"ok": False, "error": settings_file.refusal(locked, managed_settings["path"]), "managed": locked}
    result = apply_settings(changes)
    return 200 if result["ok"] else 400, result


@post("/api/sources")
def _post_sources(body: dict, ieee: str) -> tuple[int, dict]:
    """Settings > Sources: {switches: {source: bool}, networks: [{topic, app}], restart: bool}.

    Switches and networks are optional: with neither, `restart` starts what was saved before."""
    result = apply_sources(body.get("switches"), body.get("networks"), body.get("restart") is True)
    return 200 if result["ok"] else 400, result


# One replay at a time: it is a second or two of work on a big network.
_replay_lock = threading.Lock()


@post("/api/alerts/replay")
def _post_alerts_replay(body: dict, ieee: str) -> tuple[int, dict]:
    """How many alerts the last 30 days would have given with these unsaved settings. Saves nothing."""
    changes = body.get("changes") if isinstance(body.get("changes"), dict) else {}
    clean, errors = {}, {}
    for key, value in changes.items():
        if key not in alert_replay.SETTINGS:
            errors[key] = "can't be tested"
            continue
        try:
            clean[key] = SETTINGS[key](value)
        except ValueError as err:
            errors[key] = str(err)
    if errors:
        return 400, {"ok": False, "errors": errors}
    if not _replay_lock.acquire(timeout=20):
        return 409, {"ok": False, "error": "Another test is still running"}
    try:
        current = dict(options)
        history = alert_replay.History(tracker.replay_history(), time.time(), tracker.local_tz, current)
        return 200, {"ok": True, **alert_replay.compare(history, current, {**current, **clean})}
    finally:
        _replay_lock.release()


@post("/api/alerts/tuning")
def _post_alerts_tuning(body: dict, ieee: str) -> tuple[int, dict]:
    """Put a suggestion for quieter alerts away for some months: {id}. {id, restore: true} brings it back."""
    hidden = body.get("restore") is not True
    ok = tracker.hide_tuning(str(body.get("id") or ""), hidden, managed_settings["keys"])
    return 200 if ok else 404, {"ok": ok}


def plan_settings_file(payload) -> dict:
    """Check an uploaded settings file against this network and the /api/settings validators."""
    with tracker.lock:
        known = set(tracker.data["devices"])
    return settings_file.plan(payload, SETTINGS, known, options)


@post("/api/settings_file/preview")
def _post_settings_file_preview(body: dict, ieee: str) -> tuple[int, dict]:
    result = settings_file.preview(plan_settings_file(body.get("file")))
    return 200 if result["ok"] else 400, result


@post("/api/settings_file/import")
def _post_settings_file_import(body: dict, ieee: str) -> tuple[int, dict]:
    groups = settings_file.chosen_groups(body.get("groups"))
    if not groups:
        return 400, {"ok": False, "error": "Tick at least one group to import"}
    planned = plan_settings_file(body.get("file"))
    if not planned["ok"]:
        return 400, planned
    # A bad value in a ticked group stops the whole import, so a broken file stores nothing.
    bad = {group: errors for group, errors in planned["errors"].items() if group in groups}
    if bad:
        first = next(iter(bad.values()))[0]
        return 400, {"ok": False, "error": f"The file has invalid values ({first})", "errors": bad}
    changes = {
        **(planned["settings"] if "settings" in groups else {}),
        **(planned["routes"] if "routes" in groups else {}),
    }
    # Settings the settings file read at start decides are left as they are.
    locked = settings_file.refused(changes, managed_settings["keys"])
    changes = {key: value for key, value in changes.items() if key not in locked}
    persisted = None
    if changes:
        # The same path as /api/settings: its checks run again and the options are saved.
        applied = apply_settings(changes)
        if not applied["ok"]:
            errors = [f"{key}: {error}" for key, error in applied["errors"].items()]
            return 400, {"ok": False, "error": f"The file has invalid values ({errors[0]})", "errors": errors}
        persisted = applied["persisted"]
    counts = tracker.apply_settings_file(planned, groups)
    if groups & {"battery", "details"}:
        threading.Thread(target=discovery.sync, daemon=True).start()
    _LOGGER.info(
        "Imported settings file: %s (%d settings, %d unknown devices skipped)",
        ", ".join(sorted(groups)),
        len(changes),
        planned["unknown"],
    )
    return 200, {
        "ok": True,
        "groups": sorted(groups),
        "settings": len(changes),
        "devices": counts,
        "unknown": planned["unknown"],
        "persisted": persisted,
        "managed": locked,
    }


@post("/api/coordinator/temp_sensor")
def _post_coordinator_temp_sensor(body: dict, ieee: str) -> tuple[int, dict]:
    try:
        entity_id = tracker.set_coordinator_sensor(str(body.get("net") or ""), body.get("entity_id"))
    except ValueError as err:
        return 400, {"ok": False, "error": str(err)}
    # Show the reading now rather than at the next 5-minute round.
    threading.Thread(target=poll_coordinator_temps, name="coordinator-temp", daemon=True).start()
    return 200, {"ok": True, "entity_id": entity_id}


@post("/api/coordinator/temp_sensors")
def _post_coordinator_temp_sensors(body: dict, ieee: str) -> tuple[int, dict]:
    """Home Assistant's temperature sensors, for the "Coordinator temperature sensor" pick list."""
    if not home_assistant.available:
        return 400, {"ok": False, "error": "Shepherd has no access to Home Assistant"}
    states = home_assistant._request("GET", "/states")
    if not isinstance(states, list):
        return 400, {"ok": False, "error": "Home Assistant didn't answer. Try again."}
    return 200, {"ok": True, "sensors": coordinator_temp.temperature_sensors(states)}


@post("/api/alerts/pause")
def _post_alerts_pause(body: dict, ieee: str) -> tuple[int, dict]:
    try:
        state = tracker.pause_alerts(body.get("minutes"), body.get("until"), body.get("at"))
    except ValueError as err:
        return 400, {"ok": False, "error": str(err)}
    else:
        return 200, {"ok": True, "alerts_paused": state}


@post("/api/alerts/resume")
def _post_alerts_resume(body: dict, ieee: str) -> tuple[int, dict]:
    resumed = tracker.resume_alerts()
    if resumed:
        # Send what is still wrong now rather than at the next health check.
        threading.Thread(target=alerts.check, name="alerts-resume", daemon=True).start()
    return 200, {"ok": True, "resumed": resumed}


@post("/api/setup_done")
def _post_setup_done(body: dict, ieee: str) -> tuple[int, dict]:
    """The setup guide was finished or skipped (done: false shows it again on the next load)."""
    done = body.get("done") is not False
    with tracker.lock:
        if tracker.data.get("setup_done") is not done:
            tracker.data["setup_done"] = done
            tracker._changed(structural=True)
    return 200, {"ok": True, "setup_done": done}


@post("/api/ui_mode")
def _post_ui_mode(body: dict, ieee: str) -> tuple[int, dict]:
    """Simple or Advanced, picked in the toolbar or in Settings (ui_mode.py)."""
    try:
        mode = ui_mode.clean(body.get("mode"))
    except ValueError as err:
        return 400, {"ok": False, "error": str(err)}
    with tracker.lock:
        if tracker.data.get("ui_mode") != mode:
            tracker.data["ui_mode"] = mode
            tracker._changed(structural=True)
    return 200, {"ok": True, "ui_mode": mode}


@post("/api/test-notification")
def _post_test_notification(body: dict, ieee: str) -> tuple[int, dict]:
    return 200, {"ok": True, "channels": alerts.test()}


@post("/api/outbound/test")
def _post_outbound_test(body: dict, ieee: str) -> tuple[int, dict]:
    result = places.test(str(body.get("place") or ""))
    return 200, {"ok": True, "result": result, "outbound": places.status()}
