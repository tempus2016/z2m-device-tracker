"""POST routes for making, changing and switching Zigbee2MQTT groups (tracker_group_edit.py).

Part of the app that main.py starts: it reads the state main.py builds (tracker, options and the rest).
"""

from __future__ import annotations

from main import tracker
from routes import post


def _answer(result: dict) -> tuple[int, dict]:
    """A question for the user ("confirm", "can_force") is an answer, not an error."""
    if result["ok"] or result.get("confirm") or result.get("can_force"):
        return 200, result
    return (400 if result.get("refused") else 502), result


def _which(body: dict) -> tuple[str, str]:
    return str(body.get("instance") or ""), str(body.get("group") or "")


@post("/api/group")
def _post_group(body: dict, ieee: str) -> tuple[int, dict]:
    instance, _ = _which(body)
    confirm = body.get("confirm") is True
    return _answer(tracker.create_group(instance, body.get("name"), body.get("id"), body.get("members"), confirm))


@post("/api/group/members")
def _post_group_members(body: dict, ieee: str) -> tuple[int, dict]:
    confirm = body.get("confirm") is True
    return _answer(tracker.change_group_members(*_which(body), body.get("add"), body.get("remove"), confirm))


@post("/api/group/delete")
def _post_group_delete(body: dict, ieee: str) -> tuple[int, dict]:
    return _answer(tracker.delete_group(*_which(body), body.get("force") is True, body.get("confirm") is True))


@post("/api/group/settings")
def _post_group_settings(body: dict, ieee: str) -> tuple[int, dict]:
    return _answer(tracker.change_group(*_which(body), body.get("name"), body.get("options")))


@post("/api/group/leave_all")
def _post_group_leave_all(body: dict, ieee: str) -> tuple[int, dict]:
    return _answer(tracker.leave_all_groups(ieee, body.get("confirm") is True))


@post("/api/group/set")
def _post_group_set(body: dict, ieee: str) -> tuple[int, dict]:
    return _answer(tracker.set_group(*_which(body), body.get("values"), body.get("confirm") is True))


@post("/api/group/scene")
def _post_group_scene(body: dict, ieee: str) -> tuple[int, dict]:
    action = str(body.get("action") or "")
    return _answer(tracker.group_scene(*_which(body), action, {**body, "ieee": ieee}, body.get("confirm") is True))


@post("/api/group/ask")
def _post_group_ask(body: dict, ieee: str) -> tuple[int, dict]:
    return _answer(tracker.ask_groups(_which(body)[0]))


@post("/api/group/ask/fix")
def _post_group_ask_fix(body: dict, ieee: str) -> tuple[int, dict]:
    confirm = body.get("confirm") is True
    return _answer(tracker.fix_group_memory(_which(body)[0], {**body, "ieee": ieee}, body.get("action"), confirm))


@post("/api/group/watch")
def _post_group_watch(body: dict, ieee: str) -> tuple[int, dict]:
    return _answer(tracker.watch_group(*_which(body), body.get("on") is True))
