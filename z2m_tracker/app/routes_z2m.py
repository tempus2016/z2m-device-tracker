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
