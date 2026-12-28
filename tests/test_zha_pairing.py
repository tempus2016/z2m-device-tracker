"""Pairing on a ZHA network (zha_pairing.py, zha_code.py): the request, the live steps, install codes. Invented data."""

from __future__ import annotations

import json
import queue
import re
import threading
import time
from pathlib import Path

import pytest
import zha_pairing
from install_code import crc16_x25
from zha import ZHA_BLOCKED_PATHS, ZhaSource
from zha_code import check_zha_code, zha_address
from zha_control import NOT_ALLOWED, ZhaControl
from zha_pairing import ZhaPairing, step_of

ROOT = Path(__file__).resolve().parents[1]
COORD, PLUG, NEW = ("f0:0d:ca:fe:00:00:00:0" + n for n in "129")
PLUG_ID, NEW_ID = "0xf00dcafe00000002", "0xf00dcafe00000009"
# The example code from the Zigbee specification.
CODE = "83FED3407A939723A5C639B26916D505C3B5"
HEX = NEW.replace(":", "").upper()
QR = f"Z:{HEX}$I:{CODE}"


def wait_for(check, seconds: float = 5) -> None:
    end = time.monotonic() + seconds
    while not check():
        assert time.monotonic() < end, "never happened"
        time.sleep(0.005)


class Socket:
    """A Home Assistant connection. `answer`: True, False, or None for silence."""

    def __init__(self, answer: bool | None = True) -> None:
        self.answer, self.sent, self.closed = answer, [], False
        self.inbox: queue.Queue = queue.Queue()

    def settimeout(self, seconds) -> None:
        pass

    def send(self, text: str) -> None:
        self.sent.append(json.loads(text))
        if self.answer is not None:
            self.reply(self.answer)

    def reply(self, ok: bool) -> None:
        error = {} if ok else {"error": {"code": "invalid_format", "message": f"couldn't convert qr code: {CODE}"}}
        self.inbox.put({"id": 1, "type": "result", "success": ok, **error})

    def event(self, kind: str, status: str | None = None, ieee: str = NEW, **info) -> None:
        info = {"ieee": ieee, "nwk": 4660, "pairing_status": status, **info}
        self.inbox.put({"id": 1, "type": "event", "event": {"type": kind, "device_info": info}})

    def recv(self) -> str:
        try:
            item = self.inbox.get(timeout=0.01)
        except queue.Empty:
            raise TimeoutError from None
        if isinstance(item, Exception):
            raise item
        return json.dumps(item)

    def close(self) -> None:
        self.closed = True


def zha_devices() -> list[dict]:
    kinds = ((COORD, "Coordinator"), (PLUG, "Router"))
    return [{"ieee": i, "name": f"Sim {i[-1]}", "device_type": k, "available": True} for i, k in kinds]


@pytest.fixture
def make(make_tracker, monkeypatch):
    monkeypatch.setattr(zha_pairing, "ANSWER_WAIT", 0.3)
    monkeypatch.setattr(zha_pairing, "CODE_ANSWER_WAIT", 0.3)
    made = []

    def factory(*answers, allowed: bool = True, online: bool = True):
        tracker = make_tracker(["zigbee2mqtt", "zha"], options={"zha_actions": allowed})
        sockets = [Socket(a) for a in answers or (True, True, True)]
        waiting = list(sockets)
        control = ZhaControl(tracker, tracker.options, None, lambda: waiting.pop(0))
        control.source = ZhaSource(tracker, lambda: None, threading.Event())
        if online:
            control.source.apply_devices(zha_devices())
        pairing = ZhaPairing(control)
        made.append(pairing)
        return tracker, pairing, sockets

    yield factory
    for pairing in made:
        if pairing.window:
            pairing.window.stop.set()


# ------------------------------------------------------------ install codes


@pytest.mark.parametrize("typed", [HEX, "0x" + HEX.lower(), NEW, "F00D-CAFE-0000-0009"])
def test_address_as_zha_writes_it(typed):
    assert zha_address(typed) == NEW


@pytest.mark.parametrize("typed", [None, "", "F00D", "0" * 16, "F" * 16, HEX + "00", "G" * 16])
def test_no_address(typed):
    assert zha_address(typed) is None


def test_typed_code_needs_the_address_only_when_starting():
    assert check_zha_code(CODE)["ok"]
    assert check_zha_code(CODE, "", starting=True)["code"] == "zha_address"
    expected = {"source_ieee": NEW, "install_code": CODE}
    assert check_zha_code(CODE, HEX, starting=True)["fields"] == expected
    # Without its checksum: ZHA wants one, so it is worked out.
    assert check_zha_code(CODE[:32], HEX, starting=True)["fields"] == expected


@pytest.mark.parametrize(
    ("code", "why"),
    [
        (CODE[:-1] + "4", "zha_crc"),
        ("AB" * 8, "zha_length"),
        ("AB" * 12, "zha_length"),
        ("AB", "bad_length"),
        ("", "empty"),
        (None, "empty"),
        (f"Z:{HEX}$I:{CODE[:-1]}4", "zha_crc"),
        (f"sim:DLK:{CODE}", "zha_qr"),
    ],
)
def test_codes_home_assistant_would_refuse_are_stopped_here(code, why):
    """Home Assistant logs a code it refuses."""
    result = check_zha_code(code, HEX, starting=True)
    assert not result["ok"] and result["code"] == why and result["fields"] is None
    assert not code or len(code) < 8 or code not in result["message"]


@pytest.mark.parametrize(
    ("text", "sent"),
    [
        (QR, QR),
        (f"{HEX}|{CODE}", f"{HEX}|{CODE}"),
        (f"G$M:751$S:1$D:{HEX}%Z$A:{HEX}$I:{CODE}", f"$A:{HEX}$I:{CODE}"),
        (f"RB01SG{'0' * 34}{HEX}DLK{CODE}", f"RB01SG{'0' * 34}{HEX}DLK{CODE}"),
        (f"RB01SG{'0' * 34}{HEX}DLK{'AB' * 16}", f"RB01SG{'0' * 34}{HEX}DLK{'AB' * 16}"),
    ],
)
def test_qr_codes_zha_reads(text, sent):
    result = check_zha_code(text, None, starting=True)
    assert result["ok"] and result["code"] == "zha_qr_ok" and result["fields"] == {"qr_code": sent}


def test_the_example_code_has_a_right_checksum():
    assert crc16_x25(bytes.fromhex(CODE[:32])) == int.from_bytes(bytes.fromhex(CODE[32:]), "little")


# ------------------------------------------------------------ opening and closing


def test_steps_and_nothing_else_is_read():
    info = {"ieee": NEW}
    assert step_of({"type": "device_joined", "device_info": info})[:2] == (NEW_ID, "interviewing")
    assert step_of({"type": "raw_device_initialized", "device_info": info})[1] == "configuring"
    done = {"type": "device_fully_initialized", "device_info": {**info, "pairing_status": "CONFIGURED"}}
    assert step_of(done)[1] == "configuring"
    done["device_info"]["pairing_status"] = "INITIALIZED"
    assert step_of(done)[1] == "successful"
    for other in (
        None,
        {"type": "log_output", "log_entry": {"message": CODE}},
        {"type": "device_removed", "device_info": info},
        {"type": "device_joined", "device_info": {"ieee": "no"}},
    ):
        assert step_of(other) is None


def test_open_follow_and_close(make):
    tracker, pairing, (first, second, _) = make()
    assert pairing.open(120) == {"ok": True, "sent": True, "error": None, "confirmed": True}
    assert first.sent == [{"id": 1, "type": "zha/devices/permit", "duration": 120}]
    assert tracker.permit["zha"]["on"] and tracker.permit["zha"]["end"]
    session = tracker.pairing_sessions["zha"]
    first.event("device_joined", "PAIRED")
    wait_for(lambda: session["progress"] == {NEW_ID: "interviewing"})
    first.event("raw_device_initialized", "INTERVIEW_COMPLETE", manufacturer="Sim", model="SW-1")
    wait_for(lambda: session["progress"] == {NEW_ID: "configuring"})
    assert session["about"] == {NEW_ID: "Sim SW-1"} and not pairing.control.source._read_soon.is_set()
    # Closed while the device is still being set up: Shepherd keeps listening for it.
    assert pairing.close() == {"ok": True, "error": None}
    assert second.sent == [{"id": 1, "type": "zha/devices/permit", "duration": 0}] and second.closed
    assert tracker.permit["zha"] == {"on": False, "end": None} and not session["active"]
    assert not first.closed
    first.event("device_fully_initialized", "INITIALIZED")
    wait_for(lambda: first.closed)
    assert session["progress"] == {NEW_ID: "successful"} and session["joined"] == [NEW_ID]
    assert pairing.control.source._read_soon.is_set()
    page = tracker.snapshot_json()
    page = json.loads(page if isinstance(page, str) else page.decode())
    assert page["pairing"]["zha"]["progress"] == {NEW_ID: "successful"} and page["permit"]["zha"]["on"] is False


def test_through_one_router(make):
    tracker, pairing, (first, *_) = make()
    assert pairing.open(60, PLUG_ID)["ok"]
    assert first.sent[0]["ieee"] == PLUG
    assert tracker.pairing_sessions["zha"]["via_name"] == "Sim 2"


@pytest.mark.parametrize("via", [NEW_ID, "zha", "0x../../x"])
def test_an_unknown_router_is_not_sent(make, via):
    _, pairing, sockets = make()
    assert pairing.open(60, via) == {"ok": False, "sent": False, "error": zha_pairing.BAD_ROUTER}
    assert not any(s.sent for s in sockets)


@pytest.mark.parametrize(("asked", "sent"), [(9999, 254), (-5, 1), ("x", 180), (None, 180), ("90", 90)])
def test_seconds_stay_in_range(make, asked, sent):
    _, pairing, (first, *_) = make()
    assert pairing.open(asked)["ok"] and first.sent[0]["duration"] == sent


def test_closes_by_itself_and_an_unready_device_is_unfinished(make, monkeypatch):
    monkeypatch.setattr(zha_pairing, "GRACE", 0.05)
    tracker, pairing, (first, *_) = make()
    assert pairing.open(1)["ok"]
    first.event("device_joined", "PAIRED")
    wait_for(lambda: first.closed)
    session = tracker.pairing_sessions["zha"]
    assert session["progress"] == {NEW_ID: "unfinished"} and not session["active"]
    assert tracker.permit["zha"]["on"] is False


def test_off_offline_or_refused(make):
    tracker, pairing, sockets = make(allowed=False)
    assert pairing.open(60)["error"] == pairing.close()["error"] == NOT_ALLOWED
    assert not any(s.sent for s in sockets)
    _, pairing, sockets = make(online=False)
    assert pairing.open(60)["error"] == zha_pairing.NO_ZHA and not any(s.sent for s in sockets)
    tracker, pairing, (first, *_) = make(False)
    assert pairing.open(60) == {"ok": False, "sent": True, "error": zha_pairing.REFUSED}
    assert "zha" not in tracker.pairing_sessions and "zha" not in tracker.permit
    wait_for(lambda: first.closed)


def test_close_works_after_the_setting_was_switched_off(make):
    tracker, pairing, _ = make()
    assert pairing.open(60)["ok"]
    tracker.options["zha_actions"] = False
    assert pairing.close()["ok"]
    assert pairing.close()["error"] == NOT_ALLOWED


def test_a_close_zha_does_not_confirm_stays_open(make):
    tracker, pairing, _ = make(True, False)
    assert pairing.open(60)["ok"]
    assert pairing.close() == {"ok": False, "error": zha_pairing.NOT_CLOSED}
    assert tracker.permit["zha"]["on"]


def test_silence_is_asked_not_confirmed_and_a_late_refusal_shows(make):
    tracker, pairing, (first,) = make(None)
    assert pairing.open(60)["confirmed"] is False
    session = tracker.pairing_sessions["zha"]
    assert session["confirmed"] is False and tracker.permit["zha"]["on"]
    first.reply(False)
    wait_for(lambda: first.closed)
    assert session["error"] == "refused" and tracker.permit["zha"]["on"] is False


def test_a_lost_connection_says_so_and_pairing_may_stay_open(make):
    tracker, pairing, (first, *_) = make()
    assert pairing.open(60)["ok"]
    first.inbox.put(ConnectionError("gone"))
    session = tracker.pairing_sessions["zha"]
    wait_for(lambda: session["lost"])
    assert tracker.permit["zha"]["on"]


def test_opening_again_replaces_the_first(make):
    tracker, pairing, (first, second, _) = make()
    assert pairing.open(60)["ok"] and pairing.open(90)["ok"]
    wait_for(lambda: first.closed)
    assert not second.closed and tracker.permit["zha"]["on"] and tracker.pairing_sessions["zha"]["seconds"] == 90


# ------------------------------------------------------------ the code is a secret


def test_code_is_sent_once_and_kept_nowhere(make, caplog):
    caplog.set_level("DEBUG")
    # No answer: as a coordinator that only answers when the time is up.
    tracker, pairing, (first,) = make(None)
    result = pairing.open(60, PLUG_ID, CODE, HEX, with_code=True)
    assert result["ok"] and result["confirmed"] is False
    sent = {"id": 1, "type": "zha/devices/permit", "duration": 60, "source_ieee": NEW, "install_code": CODE}
    assert first.sent == [sent]  # the whole network: no router goes with a code
    first.inbox.put({"id": 1, "type": "event", "event": {"type": "log_output", "log_entry": {"message": CODE}}})
    first.event("device_joined", "PAIRED")
    session = tracker.pairing_sessions["zha"]
    wait_for(lambda: session["joined"])
    page = tracker.snapshot_json()
    page = page if isinstance(page, str) else page.decode()
    for text in (page, json.dumps(tracker.data), json.dumps(session), json.dumps(result), caplog.text):
        assert CODE not in text and CODE[-4:] not in text
    event = tracker.data["events"][-1]
    assert (event["kind"], event["detail"]) == ("install code added", "")


def test_a_refused_code_is_not_repeated(make, caplog):
    caplog.set_level("DEBUG")
    tracker, pairing, _ = make(False)
    before = len(tracker.data["events"])
    result = pairing.open(60, None, QR, None, with_code=True)
    assert result == {"ok": False, "sent": True, "error": zha_pairing.CODE_REFUSED}
    assert CODE not in caplog.text and len(tracker.data["events"]) == before


def test_a_failed_send_does_not_log_the_code(make, caplog):
    caplog.set_level("DEBUG")
    _, pairing, (first,) = make(True)

    def fail(text):
        raise ConnectionError(text)

    first.send = fail
    assert pairing.open(60, None, QR, None, with_code=True)["error"] == zha_pairing.NO_ZHA
    assert CODE not in caplog.text and first.closed


# ------------------------------------------------------------ route, page


def test_route(monkeypatch):
    import main  # noqa: F401 - the routes read the state main builds, so main loads first
    import routes_network
    from routes import POST_ROUTES

    calls = []

    class Control:
        allowed = False

    class Pairing:
        def open(self, *args):
            calls.append(args)
            return {"ok": True, "sent": True, "error": None}

        def close(self):
            calls.append("close")
            return {"ok": True, "error": None}

    monkeypatch.setattr(routes_network, "zha_control", Control())
    monkeypatch.setattr(routes_network, "zha_pairing", Pairing())
    route = POST_ROUTES["/api/zha/pairing"]
    status, checked = route({"check": True, "code": CODE}, "")
    assert status == 200 and checked["ok"] and CODE not in json.dumps(checked)
    assert route({"seconds": 60}, "") == (403, {"ok": False, "error": NOT_ALLOWED}) and calls == []
    assert route({"seconds": 0}, "")[0] == route({}, "")[0] == 200
    Control.allowed = True
    assert route({"seconds": 60, "via": PLUG_ID}, "")[0] == 200
    # An empty code is a code that is missing, not a wish to pair without one.
    assert route({"seconds": 60, "code": "", "address": HEX}, "")[0] == 200
    assert calls == ["close", "close", (60, PLUG_ID, None, None, False), (60, None, "", HEX, True)]
    assert "/api/zha/pairing" not in ZHA_BLOCKED_PATHS


def test_refused_in_demo_mode():
    import demo

    assert demo.refuses_post("/api/zha/pairing")


def test_the_source_reads_at_once_when_asked(make):
    _, pairing, _ = make()
    source, asked = pairing.control.source, []

    def call(ws, message):
        asked.append(message["type"])
        if asked.count("zha/devices") == 2:
            source.stop_event.set()
        return zha_devices() if message["type"] == "zha/devices" else []

    source._call = call
    source.read_soon()
    source._session(Socket(None))
    assert asked.count("zha/devices") == 2 and not source._read_soon.is_set()


def test_page_texts_exist_and_the_button_shows_with_zha_only():
    app = ROOT / "z2m_tracker/app/www"
    texts = json.loads((app / "i18n/en.json").read_text(encoding="utf-8"))
    source = "".join(p.read_text(encoding="utf-8") for p in (app / "js").glob("*.js"))
    used = set(re.findall(r'"(pair\.(?:zha|step)\.[a-z_]+)"', source))
    used |= {f"pair.code.{k}" for k in ("zha_length", "zha_crc", "zha_qr", "zha_qr_ok")}
    assert len(used) >= 15 and used <= set(texts)
    assert '[data-act^="pair"]' not in (app / "app.css").read_text(encoding="utf-8")
