"""Pairing on a ZHA network: open it, follow what joins, close it.

Home Assistant's websocket command zha/devices/permit does both halves: it asks ZHA to let devices join
and then streams what ZHA says about them for as long as the connection is open. Shepherd keeps that
connection until the time is up and the devices that joined are ready, and fills the same pairing session
the dialog already shows for Zigbee2MQTT. Needs "Allow changes to ZHA" (zha_control.py).

What the steps rest on (homeassistant/components/zha/helpers.py):
    device_joined               it is on the network and ZHA starts asking it what it is  -> interviewing
    raw_device_initialized      ZHA knows what it is and sets it up                       -> configuring
    device_fully_initialized    with pairing_status INITIALIZED                           -> successful
ZHA never says that an interview failed. A device that isn't ready when Shepherd stops listening is
"unfinished", not "failed".

The stream also carries ZHA's debug log, which can hold keys. Only the three messages above are looked at,
and no message, error text or install code is ever logged.
"""

from __future__ import annotations

import json
import logging
import threading
import time
from datetime import datetime, timezone
from typing import Any

from tracker_base import STATUS_ACTIVE, _now, _text
from zha import _is_timeout, zha_ieee
from zha_code import check_zha_code
from zha_control import NOT_ALLOWED, ZHA

_LOGGER = logging.getLogger("z2m_tracker")

PERMIT = "zha/devices/permit"
MAX_SECONDS = 254
DEFAULT_SECONDS = 180
RECV_TIMEOUT = 1
# A router that sleeps through the request makes ZHA wait for it before it answers.
ANSWER_WAIT = 20
# With an install code some coordinators (Texas Instruments) answer only when the time is up. A refusal
# comes at once.
CODE_ANSWER_WAIT = 5
# How long after pairing closed a device that joined in time may take to get ready.
GRACE = 120
MAX_JOINED = 50

ORDER = ("interviewing", "configuring", "successful")

NO_ZHA = "ZHA isn't answering. Check that it is running in Home Assistant, then try again."
REFUSED = "ZHA couldn't open pairing. Check that ZHA is running and try again."
CODE_REFUSED = "ZHA didn't take the install code, so pairing stays closed. Check the code and the address."
LOST = "The connection to Home Assistant was lost. Pairing may be open: check ZHA in Home Assistant."
NOT_CLOSED = "ZHA didn't confirm that pairing closed. It closes by itself when the time is up."
BAD_ROUTER = "Choose a router or the coordinator on this network"
BUSY = "Shepherd is already asking ZHA to open pairing"


def step_of(event: Any) -> tuple[str, str, dict] | None:
    """(address, step, ZHA's facts about the device) of one streamed message; None for any other."""
    if not isinstance(event, dict) or not isinstance(event.get("device_info"), dict):
        return None
    info = event["device_info"]
    ieee = zha_ieee(info.get("ieee"))
    kind = event.get("type")
    if kind == "device_fully_initialized":
        step = "successful" if info.get("pairing_status") == "INITIALIZED" else "configuring"
    else:
        step = {"device_joined": "interviewing", "raw_device_initialized": "configuring"}.get(str(kind))
    return (ieee, step, info) if ieee and step else None


class _Window:
    """One time pairing is open: its connection, and the session the page shows."""

    def __init__(self, ws: Any, session: dict, seconds: int, with_code: bool) -> None:
        self.ws = ws
        self.session = session
        self.end = time.time() + seconds
        self.with_code = with_code
        self.open = True
        self.error: str | None = None
        self.answered = threading.Event()
        self.stop = threading.Event()

    @property
    def unfinished(self) -> list[str]:
        return [i for i, step in self.session["progress"].items() if step != "successful"]


class ZhaPairing:
    def __init__(self, control: Any) -> None:
        self.control = control  # ZhaControl: the setting, the connection and the running ZhaSource
        self.tracker = control.tracker
        self.lock = threading.Lock()
        self.window: _Window | None = None

    # ------------------------------------------------------------ what the page asks for

    def open(
        self, seconds: Any, via: str | None = None, code: object = None, address: object = None, with_code: bool = False
    ) -> dict:
        """Open pairing, through one router (`via`) or on the whole network. {"ok", "error", "sent"}.
        An install code always opens the whole network: ZHA has no other way."""
        if not self.control.allowed:
            return {"ok": False, "sent": False, "error": NOT_ALLOWED}
        try:
            seconds = max(1, min(MAX_SECONDS, int(seconds or DEFAULT_SECONDS)))
        except (TypeError, ValueError, OverflowError):
            seconds = DEFAULT_SECONDS
        message: dict[str, Any] = {"id": 1, "type": PERMIT, "duration": seconds}
        via_name = None
        if with_code:
            checked = check_zha_code(code, address, starting=True)
            if not checked["ok"]:
                return {"ok": False, "sent": False, "error": checked["message"]}
            message |= checked["fields"]
            via = None
        elif via:
            via_name = self._router(via)
            if via_name is None:
                return {"ok": False, "sent": False, "error": BAD_ROUTER}
            message["ieee"] = ":".join(via[2:][i : i + 2] for i in range(0, 16, 2))
        source = self.control.source
        if source is None or not source.online:
            return {"ok": False, "sent": False, "error": NO_ZHA}
        if not self.lock.acquire(blocking=False):
            return {"ok": False, "sent": False, "error": BUSY}
        try:
            return self._ask(message, seconds, via, via_name, with_code)
        finally:
            self.lock.release()

    def close(self) -> dict:
        """Close pairing now. Also with the setting switched off since, when Shepherd opened it."""
        if not self.control.allowed and not (self.window and self.window.open):
            return {"ok": False, "error": NOT_ALLOWED}
        try:
            ws = self.control.connect()
            try:
                ws.settimeout(RECV_TIMEOUT)
                ws.send(json.dumps({"id": 1, "type": PERMIT, "duration": 0}))
                ok = self._closed(ws)
            finally:
                ws.close()
        except Exception as err:  # noqa: BLE001 - said on the page; the text is left out
            _LOGGER.warning("Closing ZHA pairing failed: %s", type(err).__name__)
            ok = False
        if not ok:
            return {"ok": False, "error": NOT_CLOSED}
        with self.tracker.lock:
            if self.window:
                self.window.end = min(self.window.end, time.time())
                self._shut(self.window)
            else:
                self._permit(None)
        return {"ok": True, "error": None}

    # ------------------------------------------------------------ asking

    def _router(self, ieee: str) -> str | None:
        with self.tracker.lock:
            router = self.tracker.data["devices"].get(ieee)
            if (
                router is None
                or router.get("instance") != ZHA
                or router.get("type") not in ("Router", "Coordinator")
                or router["status"] != STATUS_ACTIVE
            ):
                return None
            return "Coordinator" if router["type"] == "Coordinator" else router.get("friendly_name") or ieee

    @staticmethod
    def _closed(ws: Any) -> bool:
        deadline = time.monotonic() + ANSWER_WAIT
        while time.monotonic() < deadline:
            try:
                reply = json.loads(ws.recv())
            except Exception as err:
                if _is_timeout(err):
                    continue
                raise
            if reply.get("type") == "result":
                return reply.get("success") is True
        return False

    def _ask(self, message: dict, seconds: int, via: str | None, via_name: str | None, with_code: bool) -> dict:
        session = {
            "started": _now(),
            "seconds": seconds,
            "active": True,
            "joined": [],
            "via": via,
            "via_name": via_name,
            "target": None,
            "rejoined": None,
            "progress": {},
            "zha": True,
            # False until ZHA answered; the page says so.
            "confirmed": False,
            "lost": False,
            "about": {},
        }
        ws = None
        try:
            ws = self.control.connect()
            ws.settimeout(RECV_TIMEOUT)
            ws.send(json.dumps(message))
        except Exception as err:  # noqa: BLE001 - said on the page; the text is left out, it may hold the code
            _LOGGER.warning("Asking ZHA to open pairing failed: %s", type(err).__name__)
            if ws is not None:
                ws.close()
            return {"ok": False, "sent": False, "error": NO_ZHA}
        window = _Window(ws, session, seconds, with_code)
        threading.Thread(target=self._listen, args=(window,), name="zha-pairing", daemon=True).start()
        window.answered.wait(CODE_ANSWER_WAIT if with_code else ANSWER_WAIT)
        with self.tracker.lock:
            if window.error:
                window.stop.set()
                return {"ok": False, "sent": True, "error": window.error}
            if self.window:
                self.window.stop.set()
            self.window = window
            self.tracker.pairing_sessions[ZHA] = session
            self._permit(window.end)
            if with_code:
                # Not even its last characters: the entry only says that it happened.
                self.tracker._add_event(_now(), ZHA, "network", "Network", "install code added", "")
                self.tracker._changed(structural=True)
        return {"ok": True, "sent": True, "error": None, "confirmed": session["confirmed"]}

    # ------------------------------------------------------------ following it

    def _permit(self, end: float | None) -> None:
        """What the page shows as open. Lock held."""
        when = datetime.fromtimestamp(end, tz=timezone.utc).isoformat(timespec="seconds") if end else None
        self.tracker.permit[ZHA] = {"on": end is not None, "end": when}
        self.tracker.revision += 1

    def _shut(self, window: _Window) -> None:
        """Pairing is no longer open. Lock held."""
        if window.open:
            window.open = False
            window.session["active"] = False
            if self.window is window:
                self._permit(None)

    def _listen(self, window: _Window) -> None:
        try:
            while not window.stop.is_set():
                now = time.time()
                if window.open and now >= window.end:
                    with self.tracker.lock:
                        self._shut(window)
                if not window.open and (not window.unfinished or now >= window.end + GRACE):
                    break
                try:
                    message = json.loads(window.ws.recv())
                except Exception as err:  # noqa: BLE001 - a quiet moment, or the connection is gone
                    if _is_timeout(err):
                        continue
                    self._lost(window)
                    break
                self._message(window, message)
        finally:
            try:
                window.ws.close()  # also ends ZHA's debug log
            except Exception:  # noqa: BLE001 - already broken
                pass
            with self.tracker.lock:
                self._shut(window)
                for ieee in window.unfinished:
                    window.session["progress"][ieee] = "unfinished"
                self.tracker.revision += 1

    def _lost(self, window: _Window) -> None:
        """Without the connection nothing more is heard, but ZHA keeps pairing open until the time is up."""
        with self.tracker.lock:
            window.session["lost"] = True
            if not window.answered.is_set():
                window.error = LOST
                window.answered.set()
                if self.window is not window:
                    return
            self.tracker.revision += 1
        window.stop.wait(max(0.0, window.end - time.time()))

    def _message(self, window: _Window, message: Any) -> None:
        if not isinstance(message, dict):
            return
        if message.get("type") == "result":
            self._answer(window, message.get("success") is True)
        elif message.get("type") == "event" and (found := step_of(message.get("event"))):
            self._progress(window, *found)

    def _answer(self, window: _Window, ok: bool) -> None:
        with self.tracker.lock:
            if ok:
                window.session["confirmed"] = True
            else:
                window.error = CODE_REFUSED if window.with_code else REFUSED
                # Refused after the page was told it was asked: say so there.
                window.session["error"] = "refused"
                window.end = min(window.end, time.time())
                self._shut(window)
            self.tracker.revision += 1
        window.answered.set()

    def _progress(self, window: _Window, ieee: str, step: str, info: dict) -> None:
        with self.tracker.lock:
            session = window.session
            before = session["progress"].get(ieee)
            if before is None and len(session["joined"]) >= MAX_JOINED:
                return
            if ieee not in session["joined"]:
                session["joined"].append(ieee)
            # Joining again starts over; otherwise a late message doesn't undo a step.
            if before is None or step == "interviewing" or ORDER.index(step) > ORDER.index(before):
                session["progress"][ieee] = step
            parts = [_text(info.get(k), 60) for k in ("manufacturer", "model")]
            line = " ".join(p for p in parts if p and not p.lower().startswith("unk_"))
            if line:
                session["about"] = {**session["about"], ieee: line}
            self.tracker.revision += 1
        if step == "successful" and self.control.source is not None:
            # The device list is read once a minute; the name and area form needs the device now.
            self.control.source.read_soon()
