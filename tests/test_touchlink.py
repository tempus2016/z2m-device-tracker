"""Touchlink in the pairing helper: the checks, and the tracker's search, blink and factory reset."""

from __future__ import annotations

import json

import pytest
from conftest import coordinator, events_of, send, z2m_device
from touchlink import SCAN_MAX_AGE, check_target, clean_channel, clean_ieee, parse_found, scan_allows

OWN = "0xf00dcafe000000c2"
STRANGER = "0xf00dcafe000000c1"

# ------------------------------------------------------------------ pure checks


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (STRANGER, STRANGER),
        ("  0xF00DCAFE000000C1 ", STRANGER),
        ("f00dcafe000000c1", None),
        ("0xf00dcafe000000c", None),
        ("0xf00dcafe000000c1a", None),
        ("0xf00dcafe000000g1", None),
        ("0xf00dcafe000000c1/#", None),
        ("", None),
        (None, None),
        (0xF00DCAFE000000C1, None),
        (["0xf00dcafe000000c1"], None),
    ],
)
def test_clean_ieee(raw, expected):
    assert clean_ieee(raw) == expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (11, 11),
        (26, 26),
        ("15", 15),
        (20.0, 20),
        (10, None),
        (27, None),
        (0, None),
        (-11, None),
        (11.5, None),
        ("11.0", None),
        ("eleven", None),
        ("", None),
        (True, None),
        (None, None),
        ([11], None),
    ],
)
def test_clean_channel(raw, expected):
    assert clean_channel(raw) == expected


def test_check_target_accepts_a_good_address_and_channel():
    assert check_target("0xF00DCAFE000000C1", "11") == {"ok": True, "ieee": STRANGER, "channel": 11, "error": None}


def test_check_target_says_what_is_wrong():
    assert check_target("Sim Bulb", 11)["error"] == "That is not a Zigbee device address"
    result = check_target(STRANGER, 27)
    assert not result["ok"]
    assert "11 to 26" in result["error"]


def test_parse_found_drops_bad_entries_and_repeats():
    data = {
        "found": [
            {"ieee_address": STRANGER, "channel": 11},
            {"ieee_address": STRANGER, "channel": 11},
            {"ieee_address": OWN.upper().replace("0X", "0x"), "channel": 25},
            {"ieee_address": "nonsense", "channel": 11},
            {"ieee_address": "0xf00dcafe000000c3", "channel": 9},
            {"channel": 11},
            "text",
            None,
        ]
    }
    assert parse_found(data) == [{"ieee": STRANGER, "channel": 11}, {"ieee": OWN, "channel": 25}]


@pytest.mark.parametrize("data", [None, [], "found", {}, {"found": None}, {"found": {"ieee_address": STRANGER}}])
def test_parse_found_takes_anything(data):
    assert parse_found(data) == []


def test_parse_found_has_a_limit():
    many = [{"ieee_address": f"0xf00dcafe0000{n:04x}", "channel": 11} for n in range(200)]
    assert len(parse_found({"found": many})) == 50


def test_scan_allows_only_what_a_recent_search_found():
    scan = {"at": 1000.0, "found": [{"ieee": STRANGER, "channel": 11}]}
    assert scan_allows(scan, STRANGER, 11, 1000.0)
    assert scan_allows(scan, STRANGER, 11, 1000.0 + SCAN_MAX_AGE)
    assert not scan_allows(scan, STRANGER, 11, 1000.0 + SCAN_MAX_AGE + 1)
    assert not scan_allows(scan, STRANGER, 12, 1000.0)
    assert not scan_allows(scan, OWN, 11, 1000.0)
    assert not scan_allows(scan, STRANGER, 11, 999.0)
    assert not scan_allows(None, STRANGER, 11, 1000.0)
    assert not scan_allows({"found": [{"ieee": STRANGER, "channel": 11}]}, STRANGER, 11, 1000.0)


# ------------------------------------------------------------------ tracker


@pytest.fixture
def z2m(tracker):
    """A fake Zigbee2MQTT with one bulb of the user's and one stranger nearby. `refuse` makes it say no."""
    state = {"published": [], "refuse": None, "silent": False}
    state["found"] = [{"ieee_address": STRANGER, "channel": 11}, {"ieee_address": OWN, "channel": 25}]

    def publish(topic: str, payload: dict) -> None:
        state["published"].append((topic, payload))
        kind = topic.split("bridge/request/", 1)[1]
        if state["silent"]:
            return
        if state["refuse"]:
            answer = {"status": "error", "error": state["refuse"], "data": {}}
        elif kind == "touchlink/scan":
            answer = {"status": "ok", "data": {"found": state["found"]}}
        else:
            answer = {"status": "ok", "data": {k: v for k, v in payload.items() if k != "transaction"}}
        send(tracker, f"bridge/response/{kind}", {**answer, "transaction": payload["transaction"]})

    tracker.publish = publish
    send(tracker, "bridge/info", {"version": "2.1.0", "permit_join": False})
    send(tracker, "bridge/devices", [coordinator(), z2m_device(OWN, "Sim Bulb Lounge", "Router")])
    return state


def sent(z2m: dict) -> list[tuple[str, dict]]:
    return [(topic, {k: v for k, v in payload.items() if k != "transaction"}) for topic, payload in z2m["published"]]


def test_search_lists_what_is_near_and_names_the_users_own(tracker, z2m):
    result = tracker.touchlink_scan("zigbee2mqtt")
    assert result == {
        "ok": True,
        "error": None,
        "found": [
            {"ieee": STRANGER, "channel": 11, "on_network": False, "name": None},
            {"ieee": OWN, "channel": 25, "on_network": True, "name": "Sim Bulb Lounge"},
        ],
    }
    assert sent(z2m) == [("zigbee2mqtt/bridge/request/touchlink/scan", {})]


def test_search_shows_zigbee2mqtts_own_error(tracker, z2m):
    z2m["refuse"] = "Coordinator does not support Touchlink"
    result = tracker.touchlink_scan("zigbee2mqtt")
    assert result == {"ok": False, "found": [], "error": "Coordinator does not support Touchlink"}
    assert "zigbee2mqtt" not in tracker.touchlink_scans


def test_search_with_no_answer_says_so(tracker, z2m, monkeypatch):
    z2m["silent"] = True
    real = tracker.request
    monkeypatch.setattr(tracker, "request", lambda bt, path, payload, timeout=30: real(bt, path, payload, timeout=0.01))
    result = tracker.touchlink_scan("zigbee2mqtt")
    assert not result["ok"]
    assert result["error"].startswith("No answer from Zigbee2MQTT")
    assert tracker._touchlink_busy == set()


def test_a_second_search_waits_for_the_first(tracker, z2m):
    tracker._touchlink_busy.add("zigbee2mqtt")
    result = tracker.touchlink_scan("zigbee2mqtt")
    assert result["error"] == "A search is already running on this network"
    assert z2m["published"] == []


def test_blink_goes_to_a_found_device(tracker, z2m):
    tracker.touchlink_scan("zigbee2mqtt")
    result = tracker.touchlink_identify("zigbee2mqtt", STRANGER, 11)
    assert result["ok"]
    assert sent(z2m)[-1] == ("zigbee2mqtt/bridge/request/touchlink/identify", {"ieee_address": STRANGER, "channel": 11})
    assert events_of(tracker, "touchlink reset") == []


def test_reset_names_the_device_and_is_logged(tracker, z2m):
    tracker.touchlink_scan("zigbee2mqtt")
    result = tracker.touchlink_reset("zigbee2mqtt", STRANGER.upper().replace("0X", "0x"), "11")
    assert result["ok"]
    assert result["on_network"] is False
    assert sent(z2m)[-1] == (
        "zigbee2mqtt/bridge/request/touchlink/factory_reset",
        {"ieee_address": STRANGER, "channel": 11},
    )
    (event,) = events_of(tracker, "touchlink reset")
    assert event["ieee"] == "network"
    assert event["name"] == "Network"
    assert event["detail"] == f"{STRANGER} on channel 11"


def test_reset_of_the_users_own_device_is_logged_on_that_device(tracker, z2m):
    tracker.touchlink_scan("zigbee2mqtt")
    result = tracker.touchlink_reset("zigbee2mqtt", OWN, 25)
    assert result["ok"]
    assert result["on_network"] is True
    (event,) = events_of(tracker, "touchlink reset")
    assert event["ieee"] == OWN
    assert event["name"] == "Sim Bulb Lounge"


def test_a_reset_device_needs_a_new_search(tracker, z2m):
    tracker.touchlink_scan("zigbee2mqtt")
    assert tracker.touchlink_reset("zigbee2mqtt", STRANGER, 11)["ok"]
    again = tracker.touchlink_reset("zigbee2mqtt", STRANGER, 11)
    assert again == {
        "ok": False,
        "sent": False,
        "error": "Search again first: this device was not in a recent search",
    }
    assert len(events_of(tracker, "touchlink reset")) == 1


@pytest.mark.parametrize("action", ["touchlink_identify", "touchlink_reset"])
def test_nothing_is_sent_without_a_search(tracker, z2m, action):
    result = getattr(tracker, action)("zigbee2mqtt", STRANGER, 11)
    assert not result["ok"]
    assert result["sent"] is False
    assert z2m["published"] == []


@pytest.mark.parametrize(
    ("ieee", "channel"),
    [
        ("0xf00dcafe000000ff", 11),
        (STRANGER, 12),
        (STRANGER, 27),
        (STRANGER, None),
        ("Sim Bulb Lounge", 25),
        (None, None),
        ("", ""),
    ],
)
def test_only_what_the_search_found_can_be_reset(tracker, z2m, ieee, channel):
    tracker.touchlink_scan("zigbee2mqtt")
    result = tracker.touchlink_reset("zigbee2mqtt", ieee, channel)
    assert not result["ok"]
    assert result["sent"] is False
    assert len(z2m["published"]) == 1
    assert events_of(tracker, "touchlink reset") == []


def test_a_search_goes_stale_after_ten_minutes(tracker, z2m, clock):
    tracker.touchlink_scan("zigbee2mqtt")
    clock.advance(minutes=10, seconds=1)
    assert not tracker.touchlink_reset("zigbee2mqtt", STRANGER, 11)["ok"]
    assert not tracker.touchlink_identify("zigbee2mqtt", STRANGER, 11)["ok"]
    assert len(z2m["published"]) == 1


def test_a_new_search_replaces_the_old_one(tracker, z2m):
    tracker.touchlink_scan("zigbee2mqtt")
    z2m["found"] = [{"ieee_address": OWN, "channel": 25}]
    tracker.touchlink_scan("zigbee2mqtt")
    assert not tracker.touchlink_reset("zigbee2mqtt", STRANGER, 11)["ok"]


def test_a_search_on_one_network_does_not_cover_another(make_tracker, clock):
    tracker = make_tracker(["zigbee2mqtt", "zigbee2mqtt_two"])
    published = []
    tracker.publish = lambda topic, payload: published.append(topic)
    tracker.touchlink_scans["zigbee2mqtt"] = {"at": clock.time(), "found": [{"ieee": STRANGER, "channel": 11}]}
    assert not tracker.touchlink_reset("zigbee2mqtt_two", STRANGER, 11)["ok"]
    assert published == []


def test_refused_reset_shows_the_reason_and_logs_nothing(tracker, z2m):
    tracker.touchlink_scan("zigbee2mqtt")
    z2m["refuse"] = "Touchlink factory reset failed: no response"
    result = tracker.touchlink_reset("zigbee2mqtt", STRANGER, 11)
    assert result == {"ok": False, "sent": True, "error": "Touchlink factory reset failed: no response"}
    assert events_of(tracker, "touchlink reset") == []
    # Still allowed: the device was not reset.
    z2m["refuse"] = None
    assert tracker.touchlink_reset("zigbee2mqtt", STRANGER, 11)["ok"]


def test_reset_never_goes_out_without_a_target(tracker, z2m):
    tracker.touchlink_scan("zigbee2mqtt")
    tracker.touchlink_reset("zigbee2mqtt", STRANGER, 11)
    for topic, payload in sent(z2m):
        if topic.endswith("factory_reset"):
            assert set(payload) == {"ieee_address", "channel"}


@pytest.mark.parametrize("network", ["zha", "matter", "zigbee2mqtt_unknown"])
def test_only_zigbee2mqtt_networks(tracker, z2m, network):
    assert tracker.touchlink_scan(network)["error"] == "Touchlink only works on a Zigbee2MQTT network"
    assert tracker.touchlink_reset(network, STRANGER, 11)["error"] == "Touchlink only works on a Zigbee2MQTT network"
    assert z2m["published"] == []


def test_the_search_is_not_stored(tracker, z2m):
    tracker.touchlink_scan("zigbee2mqtt")
    assert STRANGER not in json.dumps(tracker.data)
