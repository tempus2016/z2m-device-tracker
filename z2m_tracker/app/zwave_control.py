"""What Shepherd asks Z-Wave JS to do, through Home Assistant: ping a node, rebuild the routes of one node,
and install a node's firmware update.

Everything else about Z-Wave only reads (zwave.py). All of this needs the setting "Allow changes to Z-Wave"
(`zwave_actions`, off by default); without it nothing is sent.

What Home Assistant offers (homeassistant/components/zwave_js):
- ping: the node's Ping button entity (the zwave_js.ping action is deprecated). It gives no answer, so the
  node's statistics are watched meanwhile: a command that was acknowledged raises `commands_tx`, one that
  wasn't raises `commands_dropped_tx`.
- routes: `zwave_js/rebuild_node_routes` for one device. The answer is true or false, minutes later. Rebuilding
  the whole network (`zwave_js/begin_rebuilding_routes`) is never sent from here.
- firmware: update.install on the node's update entity, which answers when the install has ended.

A sleeping node can't be pinged. Z-Wave JS holds a rebuild or an update for it until it wakes up: Shepherd
says so and stops waiting after a short while.
"""

from __future__ import annotations

import json
import logging
import threading
import time
from collections.abc import Callable
from typing import Any

from ha_devices import _is_timeout
from zwave import NOT_ALLOWED, SETTING, STATUS_NAMES, ZWAVE_INSTANCE, firmware_of_state

_LOGGER = logging.getLogger("z2m_tracker")

ASLEEP = "This node is asleep. It only answers when it wakes up"
RECV_SECONDS = 2
CALL_SECONDS = 15
PING_SECONDS = 20
# The page waits this long for a rebuild before it says the result will be in the timeline.
REBUILD_ANSWER = 60
# A sleeping node may wake in a minute or tomorrow: after this Shepherd stops listening for the result.
REBUILD_LISTEN = 15 * 60
INSTALL_SECONDS = 3600
# A sleeping node that hasn't started its update by then holds up the queue no longer.
WAKE_WAIT = 120

# Requests made for Zigbee2MQTT that a Z-Wave node takes too.
PATHS = frozenset({"/api/ping", "/api/ota", "/api/ota/queue", "/api/ota/cancel", "/api/ota/rollout"})


def takes(path: str, network: str | None, via_ha: bool, allowed: bool) -> bool:
    """Is this request for a Z-Wave node, or for the update queue while that may hold Z-Wave nodes? The
    routes check the setting and each device themselves, so a refusal says what to turn on."""
    return path in PATHS and (network == ZWAVE_INSTANCE or (allowed and not via_ha))


class Talk:
    """One websocket conversation: numbered commands, and the events of its subscriptions kept in order."""

    def __init__(self, ws: Any) -> None:
        self.ws, self.last = ws, 0
        self.events: list[tuple[int, Any]] = []
        ws.settimeout(RECV_SECONDS)

    def send(self, message: dict) -> int:
        self.last += 1
        self.ws.send(json.dumps({"id": self.last, **message}))
        return self.last

    def read(self) -> dict | None:
        """The next result, or None when only an event (kept in `events`) or nothing came."""
        try:
            reply = json.loads(self.ws.recv())
        except Exception as err:
            if _is_timeout(err):
                return None
            raise
        if reply.get("type") == "event":
            self.events.append((reply.get("id"), reply.get("event")))
            return None
        return reply

    def call(self, message: dict, seconds: float = CALL_SECONDS) -> Any:
        wanted, until = self.send(message), time.monotonic() + seconds
        while time.monotonic() < until:
            reply = self.read()
            if reply and reply.get("id") == wanted:
                return answer_of(reply)
        raise TimeoutError("Home Assistant didn't answer")

    def take(self, sub: int) -> list[Any]:
        """The events of one subscription that came since the last look."""
        found = [event for mid, event in self.events if mid == sub]
        self.events = [(mid, event) for mid, event in self.events if mid != sub]
        return found


def answer_of(reply: dict) -> Any:
    if not reply.get("success"):
        raise RuntimeError((reply.get("error") or {}).get("message") or "Home Assistant returned an error")
    return reply.get("result")


def sent_counts(event: Any) -> tuple[int, int] | None:
    """(acknowledged, dropped) commands of a node statistics event."""
    if not isinstance(event, dict):
        return None
    counts = [event.get(key) for key in ("commands_tx", "commands_dropped_tx")]
    return tuple(c if isinstance(c, int) else 0 for c in counts)


def ping_answer(before: tuple[int, int], after: tuple[int, int]) -> bool | None:
    """Did the node acknowledge a command sent in between? None while nothing was sent.
    Counts that went down were reset, so they say nothing."""
    if after[0] > before[0]:
        return True
    return False if after[1] > before[1] else None


def follow(state: dict, event: Any, entity_id: str) -> dict:
    """An entity's {"state", "attributes"} after one `subscribe_entities` event: "a" is the whole
    entity, "c" what changed ("+") and which attributes went ("-")."""
    if not isinstance(event, dict):
        return state
    added = (event.get("a") or {}).get(entity_id)
    if isinstance(added, dict):
        return {"state": added.get("s"), "attributes": dict(added.get("a") or {})}
    change = (event.get("c") or {}).get(entity_id)
    if not isinstance(change, dict):
        return state
    plus, minus = change.get("+") or {}, change.get("-") or {}
    attributes = {**(state.get("attributes") or {}), **(plus.get("a") or {})}
    for gone in minus.get("a") or []:
        attributes.pop(gone, None)
    return {"state": plus.get("s", state.get("state")), "attributes": attributes}


class ZwaveControl:
    """`connect` is HomeAssistant's _ws_connect."""

    def __init__(self, tracker: Any, options: dict, connect: Callable[[], Any]) -> None:
        self.tracker, self.options, self.connect = tracker, options, connect
        self.lock = threading.Lock()
        self.rebuilding: dict[str, bool] = {}  # node -> asleep when it was asked

    @property
    def allowed(self) -> bool:
        return self.options.get(SETTING) is True and ZWAVE_INSTANCE in self.tracker.base_topics

    def _link(self, ieee: str) -> dict:
        with self.tracker.lock:
            return dict(self.tracker.zwave_links.get(ieee) or {})

    def _status(self, talk: Talk, device_id: str) -> str:
        """The node's state right now: the one on the page can be a minute old."""
        answer = talk.call({"type": "zwave_js/node_status", "device_id": device_id})
        return STATUS_NAMES.get(answer.get("status") if isinstance(answer, dict) else None, "unknown")

    # ------------------------------------------------------------ ping

    def ping(self, ieee: str) -> dict:
        """{"ok", "ms"}, {"timeout", "seconds"} when the node didn't acknowledge it, or {"error"} when it
        couldn't be asked or Home Assistant never said. The time is the whole trip through Home Assistant."""
        with self.tracker.lock:
            record = self.tracker.data["devices"].get(ieee)
            problem = self.tracker.can_ping(record) if record else "Unknown device"
        if problem:
            return {"ok": False, "error": problem}
        link, ws = self._link(ieee), None
        try:
            ws = self.connect()
            return self._ping(Talk(ws), link)
        except Exception as err:  # noqa: BLE001 - shown to the user
            return {"ok": False, "error": f"Home Assistant couldn't ping it: {err}"}
        finally:
            if ws is not None:
                ws.close()

    def _ping(self, talk: Talk, link: dict) -> dict:
        if self._status(talk, link["device_id"]) == "asleep":
            return {"ok": False, "error": ASLEEP}
        talk.call({"type": "zwave_js/subscribe_node_statistics", "device_id": link["device_id"]})
        sub, before, until = talk.last, None, time.monotonic() + CALL_SECONDS
        while before is None and time.monotonic() < until:
            before = next((c for c in map(sent_counts, talk.take(sub)) if c), None)
            if before is None:
                talk.read()
        if before is None:
            return {"ok": False, "error": "Home Assistant gives no statistics for this node"}
        started = time.monotonic()
        press = {"type": "call_service", "domain": "button", "service": "press"}
        talk.call({**press, "target": {"entity_id": link["ping"]}})
        while True:
            for counts in filter(None, map(sent_counts, talk.take(sub))):
                heard = ping_answer(before, counts)
                passed = time.monotonic() - started
                if heard:
                    return {"ok": True, "ms": max(1, round(passed * 1000))}
                if heard is False:
                    return {"ok": False, "timeout": True, "seconds": max(1, round(passed))}
                before = counts
            if time.monotonic() - started >= PING_SECONDS:
                return {"ok": False, "error": "Home Assistant didn't say whether the node answered"}
            talk.read()

    # ------------------------------------------------------------ routes of one node

    def rebuild(self, ieee: str, wait: float = REBUILD_ANSWER) -> dict:
        """Rebuild one node's routes. {"ok", "state"}: "done", "failed", "running" (no answer yet) or
        "asleep" (Z-Wave JS does it when the node wakes up). The result also goes in the node's timeline."""
        if not self.allowed:
            return {"ok": False, "error": NOT_ALLOWED}
        with self.tracker.lock:
            record = self.tracker.data["devices"].get(ieee)
            problem = self.tracker.can_rebuild(record) if record else "Unknown device"
        if problem:
            return {"ok": False, "error": problem}
        link = self._link(ieee)
        with self.lock:
            if ieee in self.rebuilding:
                return {"ok": False, "error": "Its routes are already being rebuilt"}
            if not all(self.rebuilding.values()):
                return {"ok": False, "error": "Another node's routes are being rebuilt. Try again when that is done"}
            self.rebuilding[ieee] = False
        ws = None
        try:
            ws = self.connect()
            talk = Talk(ws)
            asleep = self._status(talk, link["device_id"]) == "asleep"
            wanted = talk.send({"type": "zwave_js/rebuild_node_routes", "device_id": link["device_id"]})
        except Exception as err:  # noqa: BLE001 - shown to the user
            if ws is not None:
                ws.close()
            with self.lock:
                self.rebuilding.pop(ieee, None)
            return {"ok": False, "error": f"Home Assistant couldn't be asked: {err}"}
        with self.lock:
            self.rebuilding[ieee] = asleep
        result: dict = {}
        worker = threading.Thread(
            target=self._listen, args=(ieee, talk, wanted, result), name="zwave-rebuild", daemon=True
        )
        worker.start()
        worker.join(min(wait, 2) if asleep else wait)
        if result:
            return dict(result)
        return {"ok": True, "state": "asleep" if asleep else "running"}

    def _listen(self, ieee: str, talk: Talk, wanted: int, result: dict) -> None:
        """Wait for a rebuild's result and write it in the timeline."""
        found, until = None, time.monotonic() + REBUILD_LISTEN
        try:
            while found is None and time.monotonic() < until:
                reply = talk.read()
                if reply and reply.get("id") == wanted:
                    try:
                        found = {"ok": True, "state": "done" if answer_of(reply) is True else "failed"}
                    except RuntimeError as err:
                        found = {"ok": False, "error": f"Home Assistant refused: {err}"}
        except Exception as err:  # noqa: BLE001 - Z-Wave JS goes on by itself; only the result is lost
            _LOGGER.warning("Lost sight of a Z-Wave route rebuild: %s", type(err).__name__)
        finally:
            talk.ws.close()
            with self.lock:
                self.rebuilding.pop(ieee, None)
        if found is None:
            self.tracker.zwave_event(ieee, "rebuilding routes: no result seen")
            return
        done = found.get("state") == "done"
        self.tracker.zwave_event(ieee, "routes rebuilt" if done else "rebuilding routes failed")
        result.update(found)

    # ------------------------------------------------------------ firmware

    def install(self, ieee: str, keep_waiting: Callable[[], float | None]) -> dict:
        """Install the waiting update, for the queue in ota.py. {"status"}: "ok", "error" (with "error") or
        "waiting": it was asked for, and Home Assistant goes on with it without us."""
        if not self.allowed:
            return {"status": "error", "error": NOT_ALLOWED}
        link = self._link(ieee)
        if not link.get("update"):
            return {"status": "error", "error": "Home Assistant has no firmware update entity for this node"}
        asked: list[bool] = []
        ws = None
        try:
            ws = self.connect()
            return self._install(Talk(ws), ieee, link, keep_waiting, asked)
        except Exception as err:  # noqa: BLE001 - reported as a failed update
            if asked:
                _LOGGER.warning("Lost sight of a Z-Wave firmware update: %s", type(err).__name__)
                return {"status": "waiting"}
            return {"status": "error", "error": str(err)}
        finally:
            if ws is not None:
                ws.close()

    def _install(self, talk: Talk, ieee: str, link: dict, keep_waiting: Callable, asked: list) -> dict:
        entity_id = link["update"]
        asleep = self._status(talk, link["device_id"]) == "asleep"
        talk.call({"type": "subscribe_entities", "entity_ids": [entity_id]})
        sub, state, until = talk.last, {}, time.monotonic() + CALL_SECONDS
        while not state and time.monotonic() < until:
            for event in talk.take(sub):
                state = follow(state, event, entity_id)
            if not state:
                talk.read()
        before = firmware_of_state(state)
        if not before or before["state"] != "available":
            return {"status": "error", "error": "Home Assistant no longer offers this update"}
        wanted = talk.send(
            {"type": "call_service", "domain": "update", "service": "install", "target": {"entity_id": entity_id}}
        )
        asked.append(True)
        started = time.monotonic()
        until, moving, reply = started + INSTALL_SECONDS, False, None
        while True:
            for event in talk.take(sub):
                state = follow(state, event, entity_id)
                now = firmware_of_state(state)
                if now and now["state"] == "updating":
                    moving = moving or now["progress"] is not None
                    self.tracker.set_zwave_update(ieee, now)
            if reply:
                break
            if asleep and not moving and time.monotonic() - started >= WAKE_WAIT:
                return {"status": "waiting"}
            if time.monotonic() >= until:
                extra = keep_waiting()
                if not extra:
                    return {"status": "waiting"}
                until += extra
            reply = talk.read()
            reply = reply if reply and reply.get("id") == wanted else None
        if not reply.get("success"):
            return {"status": "error", "error": (reply.get("error") or {}).get("message") or "Unknown error"}
        # Home Assistant answers "done" too when it skipped an entity it can't reach: the version tells.
        now = firmware_of_state(state)
        if not now or now["installed_version"] == before["installed_version"]:
            return {"status": "error", "error": "Home Assistant didn't install it"}
        self.tracker.set_zwave_update(ieee, now)
        return {"status": "ok"}
