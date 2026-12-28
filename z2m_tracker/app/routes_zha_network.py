"""POST routes for ZHA's groups and bindings (zha_network.py). Each needs "Allow changes to ZHA".

Part of the app that main.py starts: it reads the state main.py builds (tracker, options and the rest).
"""

from __future__ import annotations

from main import zha_control, zha_network
from routes import post
from zha_network import IEEE_RE, NOT_ALLOWED


def _answer(result: dict) -> tuple[int, dict]:
    """A question for the user ("confirm") is an answer, not an error."""
    if result["ok"] or result.get("confirm"):
        return 200, result
    return (400 if result.get("refused") else 502), result


def _text(body: dict, key: str) -> str:
    return str(body.get(key) or "")


@post("/api/zha/group")
def _post_zha_group(body: dict, ieee: str) -> tuple[int, dict]:
    if not zha_control.allowed:
        return 403, {"ok": False, "error": NOT_ALLOWED}
    return _answer(zha_network.create_group(body.get("name"), body.get("members"), body.get("confirm") is True))


@post("/api/zha/group/members")
def _post_zha_group_members(body: dict, ieee: str) -> tuple[int, dict]:
    if not zha_control.allowed:
        return 403, {"ok": False, "error": NOT_ALLOWED}
    confirm = body.get("confirm") is True
    return _answer(zha_network.change_members(body.get("group"), body.get("add"), body.get("remove"), confirm))


@post("/api/zha/group/delete")
def _post_zha_group_delete(body: dict, ieee: str) -> tuple[int, dict]:
    if not zha_control.allowed:
        return 403, {"ok": False, "error": NOT_ALLOWED}
    return _answer(zha_network.delete_group(body.get("group"), body.get("confirm") is True))


@post("/api/zha/bind")
def _post_zha_bind(body: dict, ieee: str) -> tuple[int, dict]:
    if not zha_control.allowed:
        return 403, {"ok": False, "error": NOT_ALLOWED}
    if not IEEE_RE.fullmatch(ieee):
        return 400, {"ok": False, "error": "Not a device address"}
    clusters = body.get("clusters") if isinstance(body.get("clusters"), list) else []
    return _answer(
        zha_network.bind(
            ieee,
            _text(body, "target"),
            _text(body, "from_endpoint"),
            [str(c) for c in clusters[:20]],
            body.get("confirm") is True,
        )
    )


@post("/api/zha/unbind")
def _post_zha_unbind(body: dict, ieee: str) -> tuple[int, dict]:
    if not zha_control.allowed:
        return 403, {"ok": False, "error": NOT_ALLOWED}
    if not IEEE_RE.fullmatch(ieee):
        return 400, {"ok": False, "error": "Not a device address"}
    confirm = body.get("confirm") is True
    return _answer(zha_network.unbind(ieee, _text(body, "target"), _text(body, "from_endpoint"), confirm))
