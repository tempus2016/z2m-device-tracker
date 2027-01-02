"""POST routes for what Zigbee2MQTT does on request: remove a device, interview it again, restart.

Part of the app that main.py starts: it reads the state main.py builds (tracker and the rest).
"""

from __future__ import annotations

from main import tracker
from routes import post


def _answer(result: dict) -> tuple[int, dict]:
    return 200 if result["ok"] else 400 if result.get("refused") else 502, result


@post("/api/device/remove")
def _post_device_remove(body: dict, ieee: str) -> tuple[int, dict]:
    result = tracker.remove_device(ieee, body)
    # A device that didn't answer is no failed request: the page asks whether to take it off anyway.
    return (200, result) if result.get("can_force") else _answer(result)


@post("/api/device/unblock")
def _post_device_unblock(body: dict, ieee: str) -> tuple[int, dict]:
    return _answer(tracker.unblock_device(ieee))


@post("/api/device/interview")
def _post_device_interview(body: dict, ieee: str) -> tuple[int, dict]:
    return _answer(tracker.interview(ieee))


@post("/api/z2m/restart")
def _post_z2m_restart(body: dict, ieee: str) -> tuple[int, dict]:
    return _answer(tracker.restart_z2m(str(body.get("instance") or "")))


@post("/api/z2m/update/hide")
def _post_z2m_update_hide(body: dict, ieee: str) -> tuple[int, dict]:
    """Hide the update card until a version newer than {version}; {version, restore: true} brings it back."""
    ok = tracker.hide_z2m_update(body.get("version"), body.get("restore") is True)
    return 200 if ok else 400, {"ok": ok}


@post("/api/device/options")
def _post_device_options(body: dict, ieee: str) -> tuple[int, dict]:
    """{ieee} reads them, {ieee, options: {key: value}} changes those."""
    if "options" in body:
        return _answer(tracker.set_device_options(ieee, body["options"]))
    return _answer(tracker.device_options(ieee))


@post("/api/device/binds/clear")
def _post_device_binds_clear(body: dict, ieee: str) -> tuple[int, dict]:
    return _answer(tracker.clear_bindings(ieee, body.get("reconfigure") is True))


@post("/api/device/reporting/read")
def _post_device_reporting_read(body: dict, ieee: str) -> tuple[int, dict]:
    return _answer(tracker.read_reporting(ieee))


@post("/api/z2m/log/clear")
def _post_z2m_log_clear(body: dict, ieee: str) -> tuple[int, dict]:
    return _answer(tracker.clear_z2m_log(str(body.get("instance") or "")))


@post("/api/z2m/debug")
def _post_z2m_debug(body: dict, ieee: str) -> tuple[int, dict]:
    """{instance, minutes} turns debug logging on for that long, {instance, minutes: 0} off."""
    network = str(body.get("instance") or "")
    if body.get("minutes") == 0:
        return _answer(tracker.end_debug(network))
    return _answer(tracker.start_debug(network, body.get("minutes")))


@post("/api/z2m/routers")
def _post_z2m_routers(body: dict, ieee: str) -> tuple[int, dict]:
    return _answer(tracker.check_routers(str(body.get("instance") or "")))


@post("/api/put_back")
def _post_put_back(body: dict, ieee: str) -> tuple[int, dict]:
    return _answer(tracker.put_back(ieee, body.get("ids"), body.get("again") is True, str(body.get("snap") or "")))


@post("/api/put_back/dismiss")
def _post_put_back_dismiss(body: dict, ieee: str) -> tuple[int, dict]:
    return _answer(tracker.put_back_dismiss(ieee))


@post("/api/setup_log/undo")
def _post_setup_undo(body: dict, ieee: str) -> tuple[int, dict]:
    """{id, confirm}: put back what one change of the list changed."""
    return _answer(tracker.undo_change(str(body.get("id") or ""), body.get("confirm") is True))


@post("/api/setups")
def _post_setups(body: dict, ieee: str) -> tuple[int, dict]:
    return _answer(tracker.take_setup(body.get("name")))


@post("/api/setups/delete")
def _post_setups_delete(body: dict, ieee: str) -> tuple[int, dict]:
    return _answer(tracker.delete_setup(str(body.get("id") or "")))
