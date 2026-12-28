"""POST routes for the devices and entities picked from Home Assistant: search, pick, limit, remove.

Part of the app that main.py starts: it reads the state main.py builds (tracker, options and the rest).
"""

from __future__ import annotations

import picked
from main import _LOGGER, SOURCES, home_assistant, tracker
from routes import post

catalog = picked.Catalog(home_assistant._ws_call)


def _refusal() -> str | None:
    if picked.PICKED_INSTANCE not in SOURCES:
        return "Picked devices are switched off. Turn on picked in the app's Configuration tab."
    return None if home_assistant.available else "Shepherd has no access to Home Assistant"


@post("/api/picks/search")
def _post_picks_search(body: dict, ieee: str) -> tuple[int, dict]:
    error = _refusal()
    if error:
        return 409, {"ok": False, "error": error}
    try:
        found = catalog.get()
    except Exception as err:  # noqa: BLE001 - whatever went wrong, Home Assistant didn't answer
        _LOGGER.warning("Reading Home Assistant's devices for the picker failed (%s)", type(err).__name__)
        return 502, {"ok": False, "error": "Home Assistant didn't answer. Try again."}
    return 200, {
        "ok": True,
        **picked.search(found, body.get("query"), tracker.tracked_elsewhere(), tracker.pick_list()),
    }


@post("/api/picks/add")
def _post_picks_add(body: dict, ieee: str) -> tuple[int, dict]:
    """Pick one thing. Only what Home Assistant has right now, and no other source tracks, can be picked."""
    error = _refusal()
    if error:
        return 409, {"ok": False, "error": error}
    try:
        every = picked.clean_every(body.get("every"))
    except ValueError as err:
        return 400, {"ok": False, "error": str(err)}
    kind, id_ = body.get("kind"), body.get("id")
    if kind not in picked.KINDS or not isinstance(id_, str) or not 0 < len(id_) <= picked.MAX_ID:
        return 400, {"ok": False, "error": "Pick a device or an entity from the list"}
    try:
        thing = catalog.find(kind, id_)
        devices = catalog.get()["devices"]
    except Exception as err:  # noqa: BLE001 - whatever went wrong, Home Assistant didn't answer
        _LOGGER.warning("Reading Home Assistant's devices for the picker failed (%s)", type(err).__name__)
        return 502, {"ok": False, "error": "Home Assistant didn't answer. Try again."}
    if thing is None:
        return 404, {"ok": False, "error": "Home Assistant doesn't have that device or entity"}
    label = picked.covered(devices, tracker.tracked_elsewhere()).get(thing["device_id"])
    if label:
        return 409, {"ok": False, "error": f"{label} tracks that device already"}
    if picked.picked_already(thing, tracker.pick_list()):
        return 409, {"ok": False, "error": "That is picked already"}
    pick, error = tracker.add_pick(kind, id_, thing["name"], thing["entity_id"], every)
    if pick is None:
        return 409, {"ok": False, "error": error}
    return 200, {"ok": True, "pick": pick}


@post("/api/picks/limit")
def _post_picks_limit(body: dict, ieee: str) -> tuple[int, dict]:
    """After how many hours without a change a pick counts as offline. 0 for never."""
    try:
        every = picked.clean_every(body.get("every"))
    except ValueError as err:
        return 400, {"ok": False, "error": str(err)}
    ok = tracker.set_pick_every(ieee, every)
    return (200, {"ok": True}) if ok else (404, {"ok": False, "error": "That isn't picked"})


@post("/api/picks/remove")
def _post_picks_remove(body: dict, ieee: str) -> tuple[int, dict]:
    ok = tracker.remove_pick(ieee)
    return (200, {"ok": True}) if ok else (404, {"ok": False, "error": "That isn't picked"})
