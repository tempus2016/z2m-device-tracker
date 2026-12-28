"""What Shepherd changes on a ZHA device, through Home Assistant: install firmware, reconfigure, rename, ping.

All of it needs the setting "Allow changes to ZHA" (`zha_actions`, zha_control.py). A lock, an alarm or a
device marked critical also needs `confirmed`: the page sends it after a dialog that names what the device is.

What Home Assistant offers, and what each answer proves:

- `update.install` answers when the update has ended; an error answer says why it failed.
- `zha/devices/reconfigure` answers at once and then sends an event for each cluster it bound or set up
  reporting for, and one when it is done. "Done" also comes when the device never answered, so only the
  events in between count as a confirmation. They don't name the device: if another one is being paired at
  that moment, its events look the same.
- `config/device_registry/update` returns the device with its new name. Entity ids stay as they are.
- `zha/devices/clusters/attributes/value` reads from the device itself, never from ZHA's cache, and gives an
  error when nothing came back. That makes it the ping.
"""

from __future__ import annotations

import json
import logging
import threading
from collections.abc import Callable
from contextlib import contextmanager
from time import monotonic as _monotonic
from typing import Any

from tracker_base import STATUS_ACTIVE, name_problem
from zha_control import NOT_ALLOWED, ZHA

_LOGGER = logging.getLogger("z2m_tracker")

ASK_FIRST = "This is a lock, an alarm or a critical device: update it on its own and confirm it"
CALL_TIMEOUT = 15
# ZHA interviews the device again before it sets it up, which takes a slow device a while.
RECONFIGURE_TIMEOUT = 90
PING_TIMEOUT = 30
# How often a wait on Home Assistant looks up.
STEP_SECONDS = 5
# How long a rename waits for the new name to reach Shepherd's own list.
RENAME_WAIT = 10
BASIC_CLUSTER = 0
ZCL_VERSION = 0
NO_REPLY = "Failed to send request"


class Refused(RuntimeError):
    """Home Assistant answered with an error."""


def colon_ieee(ieee: str) -> str:
    """ "0xf00dcafe00000001" as ZHA writes it: "f0:0d:ca:fe:00:00:00:01"."""
    digits = ieee[2:]
    return ":".join(digits[i : i + 2] for i in range(0, len(digits), 2))


def _is_timeout(err: Exception) -> bool:
    # websocket-client raises its own WebSocketTimeoutException; tests use TimeoutError.
    return isinstance(err, TimeoutError) or type(err).__name__.endswith("TimeoutException")


class Session:
    """One connection to Home Assistant for one action."""

    def __init__(self, ws: Any) -> None:
        self.ws = ws
        self.last_id = 0

    def send(self, message: dict) -> int:
        self.last_id += 1
        self.ws.send(json.dumps({"id": self.last_id, **message}))
        return self.last_id

    def receive(self, wanted: int, deadline: float) -> dict | None:
        """The next message for this request, or None once the deadline passed."""
        while (left := deadline - _monotonic()) > 0:
            self.ws.settimeout(max(0.1, min(STEP_SECONDS, left)))
            try:
                message = json.loads(self.ws.recv())
            except Exception as err:
                if _is_timeout(err):
                    continue
                raise
            if message.get("id") == wanted:
                return message
        return None

    def call(self, message: dict, timeout: float = CALL_TIMEOUT) -> Any:
        """The result of one command. Refused for an error answer, TimeoutError without one."""
        reply = self.receive(self.send(message), _monotonic() + timeout)
        if reply is None:
            raise TimeoutError("Home Assistant didn't answer")
        return result_of(reply)


def result_of(reply: dict) -> Any:
    if not reply.get("success"):
        raise Refused(str((reply.get("error") or {}).get("message") or "Home Assistant returned an error")[:300])
    return reply.get("result")


def tally(event: Any) -> tuple[int, int]:
    """(confirmed, failed) parts in one reconfigure event."""
    data = event.get("zha_channel_msg_data") if isinstance(event, dict) else None
    if not isinstance(data, dict):
        return 0, 0
    if event.get("type") == "zha_channel_bind":
        return (1, 0) if data.get("success") is True else (0, 1)
    if event.get("type") == "zha_channel_configure_reporting" and isinstance(data.get("attributes"), dict):
        states = [a.get("status") for a in data["attributes"].values() if isinstance(a, dict)]
        good = states.count("SUCCESS")
        return good, len(states) - good
    return 0, 0


class ZhaDevices:
    """`control` is the ZhaControl: it knows whether changes are allowed and holds the running ZhaSource."""

    def __init__(self, tracker: Any, control: Any) -> None:
        self.tracker = tracker
        self.control = control
        self.reconfiguring = threading.Lock()

    @contextmanager
    def _session(self):
        ws = self.control.connect()
        try:
            yield Session(ws)
        finally:
            ws.close()

    def must_confirm(self, record: dict) -> bool:
        return bool(record.get("critical")) or record.get("ieee") in self.tracker.zha_guarded

    def refusal(self, record: dict | None, confirmed: bool = False) -> str | None:
        """Why nothing is sent to this device now, or None. Caller holds the tracker's lock."""
        if not self.control.allowed:
            return NOT_ALLOWED
        if record is None or record.get("instance") != ZHA or record["status"] != STATUS_ACTIVE:
            return "Device is not active in ZHA"
        if record.get("type") == "Coordinator":
            return "Not for the coordinator"
        if self.control.source is None or not self.control.source.online:
            return "ZHA isn't available in Home Assistant right now"
        return ASK_FIRST if self.must_confirm(record) and not confirmed else None

    def _refused(self, ieee: str, confirmed: bool = False) -> str | None:
        with self.tracker.lock:
            return self.refusal(self.tracker.data["devices"].get(ieee), confirmed)

    # ------------------------------------------------------------ firmware

    def firmware_refusal(self, record: dict, confirmed: bool = False) -> str | None:
        """Like refusal(), for a firmware update. Caller holds the tracker's lock."""
        reason = self.refusal(record, confirmed)
        if reason is None and record["ieee"] not in self.tracker.zha_updates:
            return "ZHA has no firmware entity for this device in Home Assistant"
        return reason

    def check(self) -> dict:
        """Have ZHA tell every device to ask for updates (homeassistant.update_entity on one entity does it
        for the whole network). The answers come in later, as changes of the update entities."""
        with self.tracker.lock:
            entity_id = min(self.tracker.zha_updates.values(), default=None)
        if not self.control.allowed:
            return {"ok": False, "error": NOT_ALLOWED}
        if entity_id is None:
            return {"ok": False, "error": "ZHA has no device with a firmware entity in Home Assistant"}
        message = {
            "type": "call_service",
            "domain": "homeassistant",
            "service": "update_entity",
            "service_data": {"entity_id": [entity_id]},
        }
        try:
            with self._session() as session:
                session.call(message, timeout=CALL_TIMEOUT)
        except Exception as err:  # noqa: BLE001 - shown to the user
            return {"ok": False, "error": f"Home Assistant couldn't ask ZHA: {self._text(err)}"}
        return {"ok": True, "asked": True, "error": None}

    def install(
        self, ieee: str, timeout: float, keep_waiting: Callable[[], float | None], confirmed: bool = False
    ) -> dict:
        """Install the update on offer and wait until it has ended. Answers like Zigbee2MQTT does:
        {"status": "ok"} or {"status": "error", "error"}. Called by the update queue (ota.py)."""
        with self.tracker.lock:
            record = self.tracker.data["devices"].get(ieee)
            reason = self.firmware_refusal(record, confirmed) if record else "Unknown device"
            entity_id = self.tracker.zha_updates.get(ieee)
        if reason or not entity_id:
            return {"status": "error", "error": reason}
        message = {
            "type": "call_service",
            "domain": "update",
            "service": "install",
            "target": {"entity_id": entity_id},
        }
        sent = False
        try:
            with self._session() as session:
                wanted = session.send(message)
                sent = True
                while True:
                    reply = session.receive(wanted, _monotonic() + timeout)
                    if reply is not None:
                        result_of(reply)
                        return {"status": "ok"}
                    timeout = keep_waiting() or 0
                    if not timeout:
                        error = "ZHA didn't say how the update ended. Check the device's firmware version"
                        return {"status": "error", "error": error}
        except Refused as err:
            return {"status": "error", "error": str(err)}
        except Exception as err:  # noqa: BLE001 - reported as a failed update
            _LOGGER.warning("Firmware update of %s: %s", ieee, type(err).__name__)
            if sent:
                error = (
                    "The connection to Home Assistant was lost during the update, so its result isn't known. "
                    "Check the device's firmware version"
                )
            else:
                error = "Home Assistant couldn't be reached"
            return {"status": "error", "error": error}

    # ------------------------------------------------------------ reconfigure, rename, ping

    @staticmethod
    def _text(err: Exception) -> str:
        """An error for the page: what Home Assistant answered, or that it didn't."""
        if isinstance(err, Refused):
            return str(err)
        return "no answer from Home Assistant" if _is_timeout(err) else "the connection failed"

    def reconfigure(self, ieee: str, confirmed: bool = False) -> dict:
        """ZHA interviews the device again and sets up its bindings and reporting. {"ok", "error",
        "confirmed", "failed"}: how many parts the device confirmed and how many it didn't."""
        reason = self._refused(ieee, confirmed)
        if reason:
            return {"ok": False, "refused": True, "error": reason}
        if not self.reconfiguring.acquire(blocking=False):
            return {"ok": False, "refused": True, "error": "ZHA is already reconfiguring a device"}
        good = bad = 0
        done = False
        error = None
        try:
            with self._session() as session:
                deadline = _monotonic() + RECONFIGURE_TIMEOUT
                wanted = session.send({"type": "zha/devices/reconfigure", "ieee": colon_ieee(ieee)})
                while not done and (message := session.receive(wanted, deadline)) is not None:
                    if message.get("type") != "event":
                        result_of(message)
                        continue
                    event = message.get("event") or {}
                    done = event.get("type") == "zha_channel_cfg_done"
                    confirmed_now, failed_now = tally(event)
                    good, bad = good + confirmed_now, bad + failed_now
        except Exception as err:  # noqa: BLE001 - shown to the user
            error = f"ZHA couldn't finish it: {self._text(err)}"
        finally:
            self.reconfiguring.release()
        if error is None and not done:
            error = f"ZHA hadn't finished after {RECONFIGURE_TIMEOUT} seconds. It may still go on"
        elif error is None and not good:
            error = "The device confirmed nothing. It may be asleep or out of reach: wake it and try again"
        self.tracker.note_reconfigured(ieee, error)
        return {"ok": error is None, "error": error, "confirmed": good, "failed": bad}

    def rename(self, ieee: str, new_name: str) -> dict:
        """Give the device a name in Home Assistant's device registry, which ZHA shows. Entity ids stay."""
        new_name = (new_name or "").strip()
        reason = name_problem(new_name) or self._refused(ieee, confirmed=True)
        if reason:
            return {"ok": False, "error": reason}
        try:
            with self._session() as session:
                device = session.call({"type": "zha/device", "ieee": colon_ieee(ieee)})
                device_id = device.get("device_reg_id") if isinstance(device, dict) else None
                if not device_id:
                    return {"ok": False, "error": "This device isn't in Home Assistant's device list"}
                entry = session.call(
                    {"type": "config/device_registry/update", "device_id": device_id, "name_by_user": new_name}
                )
        except Exception as err:  # noqa: BLE001 - shown to the user
            return {"ok": False, "error": f"Home Assistant couldn't rename it: {self._text(err)}"}
        if not isinstance(entry, dict) or entry.get("name_by_user") != new_name:
            return {"ok": False, "error": "Home Assistant didn't confirm the new name"}
        source = self.control.source
        if source is not None:
            source.read_now(RENAME_WAIT)
        return {"ok": True, "error": None}

    def ping(self, ieee: str) -> dict:
        """Read the ZCL version of the Basic cluster from the device and time the answer. The time is the
        whole way through Home Assistant and ZHA. Answers like Tracker.ping."""
        with self.tracker.lock:
            record = self.tracker.data["devices"].get(ieee)
            problem = self.refusal(record, confirmed=True) or self.tracker.can_ping(record)
        if problem:
            return {"ok": False, "error": problem}
        address = colon_ieee(ieee)
        try:
            with self._session() as session:
                clusters = session.call({"type": "zha/devices/clusters", "ieee": address}) or []
                endpoints = [
                    c["endpoint_id"]
                    for c in clusters
                    if isinstance(c, dict)
                    and c.get("type") == "in"
                    and c.get("id") == BASIC_CLUSTER
                    and isinstance(c.get("endpoint_id"), int)
                ]
                if not endpoints:
                    return {"ok": False, "error": "This device has nothing ZHA can ask it for"}
                read = {
                    "type": "zha/devices/clusters/attributes/value",
                    "ieee": address,
                    "endpoint_id": min(endpoints),
                    "cluster_id": BASIC_CLUSTER,
                    "cluster_type": "in",
                    "attribute": ZCL_VERSION,
                }
                started = _monotonic()
                try:
                    session.call(read, timeout=PING_TIMEOUT)
                except (Refused, TimeoutError) as err:
                    # Home Assistant's text when nothing came back from the device; any other error isn't about it.
                    if isinstance(err, Refused) and not str(err).startswith(NO_REPLY):
                        raise
                    seconds = max(1, round(_monotonic() - started))
                    return {"ok": False, "timeout": True, "seconds": seconds, "detail": str(err)}
                return {"ok": True, "ms": round((_monotonic() - started) * 1000)}
        except Exception as err:  # noqa: BLE001 - shown to the user
            return {"ok": False, "error": f"Home Assistant couldn't ping it: {self._text(err)}"}
