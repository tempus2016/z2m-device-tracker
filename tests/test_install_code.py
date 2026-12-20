"""Install code pairing: checking the typed code, sending it to Zigbee2MQTT, and keeping it out of the log."""

from __future__ import annotations

import json

import pytest
from conftest import send
from install_code import check_install_code, crc16_x25, looks_like_qr, redact

# The example install code from the Zigbee specification: 16 bytes, then CRC 0xB5C3 low byte first.
SPEC = "83FED3407A939723A5C639B26916D505C3B5"
QR = "Z:F00DCAFE00000001$I:" + SPEC


def test_crc_matches_the_published_check_values():
    assert crc16_x25(b"123456789") == 0x906E
    assert crc16_x25(bytes.fromhex(SPEC[:32])) == 0xB5C3


def test_spec_code_is_accepted_with_its_checksum():
    result = check_install_code(SPEC)
    assert result["ok"]
    assert result["code"] == "hex_crc_ok"
    assert result["value"] == SPEC
    assert result["kind"] == "hex"
    assert result["length"] == 36
    assert result["tail"] == "C3B5"
    assert result["message"] == "Looks right: 36 characters, checksum matches."


@pytest.mark.parametrize(
    "typed",
    [
        "83fe d340 7a93 9723 a5c6 39b2 6916 d505 c3b5",
        "83:FE:D3:40:7A:93:97:23:A5:C6:39:B2:69:16:D5:05:C3:B5",
        "  83FE-D340-7A93-9723-A5C6-39B2-6916-D505-C3B5\n",
    ],
)
def test_spaces_and_separators_are_stripped(typed):
    result = check_install_code(typed)
    assert result["ok"]
    assert result["value"] == SPEC


@pytest.mark.parametrize("length", [12, 24, 32])
def test_codes_without_a_checksum_pass_without_claiming_one(length):
    result = check_install_code("AB" * (length // 2))
    assert result["ok"]
    assert result["code"] == "hex_ok"
    assert result["message"] == f"Looks right: {length} characters."
    assert "checksum" not in result["message"]


def test_sixteen_characters_can_be_either_so_a_wrong_checksum_is_not_flagged():
    assert check_install_code("AB" * 8)["code"] == "hex_ok"
    body = bytes.fromhex("0011223344AA")
    with_crc = body + crc16_x25(body).to_bytes(2, "little")
    assert check_install_code(with_crc.hex())["code"] == "hex_crc_ok"


def test_a_typo_in_a_full_code_is_flagged_but_still_sent():
    result = check_install_code(SPEC[:-1] + "4")
    assert result["ok"]
    assert result["code"] == "hex_crc_bad"
    assert "does not match" in result["message"]


@pytest.mark.parametrize("length", [2, 10, 14, 18, 30, 34, 38, 64])
def test_other_lengths_are_refused(length):
    result = check_install_code("A" * length)
    assert not result["ok"]
    assert result["code"] == "bad_length"
    assert str(length) in result["message"]
    assert result["value"] is None


@pytest.mark.parametrize("typed", ["83FED3407A939723A5C639B26916D5O5C3B5", "hello there", "not-a-code!"])
def test_text_that_is_neither_hex_nor_a_qr_code_is_refused(typed):
    result = check_install_code(typed)
    assert not result["ok"]
    assert result["code"] == "bad_chars"


@pytest.mark.parametrize("typed", ["", "   ", None])
def test_empty_is_refused(typed):
    assert check_install_code(typed)["code"] == "empty"


def test_too_long_is_refused():
    assert check_install_code("Z:" + "A" * 500)["code"] == "too_long"


@pytest.mark.parametrize(
    "text",
    [
        QR,
        "G$M:751$S:357S00001579$D:F00DCAFE00000002%Z$A:F00DCAFE00000002$I:" + SPEC,
        "RB01SG0D836591B3CC0010000000000000000000000DF00DCAFE00000003" + SPEC,
        "F00DCAFE00000004|" + SPEC + "|extra",
        "sim:DLK:" + SPEC,
    ],
)
def test_qr_text_goes_through_untouched(text):
    assert looks_like_qr(text)
    result = check_install_code(f"  {text}  ")
    assert result["ok"]
    assert result["code"] == "qr"
    assert result["kind"] == "qr"
    assert result["value"] == text


def test_redact_takes_the_code_out_of_an_error():
    assert redact(f"Invalid install code '{SPEC.lower()}'", SPEC) == "Invalid install code '…C3B5'"
    assert redact("Something else", SPEC) == "Something else"


# ------------------------------------------------------------------ tracker


@pytest.fixture
def z2m(tracker):
    """A fake Zigbee2MQTT that answers install_code/add and permit_join. `refuse` makes it say no."""
    state = {"published": [], "refuse": None, "silent": False}

    def publish(topic: str, payload: dict) -> None:
        state["published"].append((topic, payload))
        kind = topic.split("bridge/request/", 1)[1]
        if state["silent"]:
            return
        if kind == "install_code/add" and state["refuse"]:
            answer = {"status": "error", "error": state["refuse"], "data": {}}
        elif kind == "install_code/add":
            answer = {"status": "ok", "data": {"value": payload["value"]}}
        else:
            answer = {"status": "ok", "data": {"time": payload.get("time")}}
        send(tracker, f"bridge/response/{kind}", {**answer, "transaction": payload["transaction"]})

    tracker.publish = publish
    send(tracker, "bridge/info", {"version": "2.1.0", "permit_join": False})
    return state


def test_adds_the_code_then_opens_pairing(tracker, z2m):
    result = tracker.add_install_code("zigbee2mqtt", "83fe d340 7a93 9723 a5c6 39b2 6916 d505 c3b5", 180)
    assert result == {"ok": True, "added": True, "error": None}
    (topic_a, sent_a), (topic_b, sent_b) = z2m["published"]
    assert topic_a == "zigbee2mqtt/bridge/request/install_code/add"
    assert {k: v for k, v in sent_a.items() if k != "transaction"} == {"value": SPEC}
    assert topic_b == "zigbee2mqtt/bridge/request/permit_join"
    assert sent_b["time"] == 180
    assert tracker.pairing_sessions["zigbee2mqtt"]["active"]
    assert tracker.permit["zigbee2mqtt"]["on"]


def test_qr_text_is_sent_as_it_was_scanned(tracker, z2m):
    assert tracker.add_install_code("zigbee2mqtt", QR, 120)["ok"]
    assert z2m["published"][0][1]["value"] == QR


def test_the_code_never_reaches_the_log_or_the_stored_data(tracker, z2m):
    assert tracker.add_install_code("zigbee2mqtt", SPEC, 180)["ok"]
    event = tracker.data["events"][-1]
    assert event["kind"] == "install code added"
    assert event["ieee"] == "network"
    assert event["detail"] == "Ends in C3B5"
    stored = json.dumps(tracker.data).upper()
    assert SPEC not in stored
    assert SPEC[:-4] not in stored


def test_zigbee2mqtt_refusal_is_shown_and_pairing_stays_closed(tracker, z2m):
    z2m["refuse"] = f"Invalid install code '{SPEC}'"
    before = len(tracker.data["events"])
    result = tracker.add_install_code("zigbee2mqtt", SPEC, 180)
    assert result == {"ok": False, "added": False, "error": "Invalid install code '…C3B5'"}
    assert len(z2m["published"]) == 1
    assert len(tracker.data["events"]) == before
    assert "zigbee2mqtt" not in tracker.pairing_sessions


def test_a_bad_code_is_not_sent(tracker, z2m):
    result = tracker.add_install_code("zigbee2mqtt", "83FED3", 180)
    assert not result["ok"]
    assert "6" in result["error"]
    assert z2m["published"] == []


def test_no_answer_says_so(tracker, z2m, monkeypatch):
    z2m["silent"] = True
    real = tracker.request
    monkeypatch.setattr(tracker, "request", lambda bt, path, payload, timeout=30: real(bt, path, payload, timeout=0.01))
    result = tracker.add_install_code("zigbee2mqtt", SPEC, 180)
    assert not result["ok"]
    assert result["error"].startswith("No answer from Zigbee2MQTT")
    assert len(z2m["published"]) == 1


@pytest.mark.parametrize("network", ["zha", "matter", "zigbee2mqtt_unknown"])
def test_only_zigbee2mqtt_networks_take_a_code(tracker, z2m, network):
    result = tracker.add_install_code(network, SPEC, 180)
    assert result == {"ok": False, "added": False, "error": "Install codes only work on a Zigbee2MQTT network"}
    assert z2m["published"] == []
