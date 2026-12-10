"""Zigbee channel against 2.4 GHz Wi-Fi: channels.py, the radio view and the channel_overlap check."""

from __future__ import annotations

import channels
import pytest
from conftest import coordinator, send
from health import CHECKS
from sources import REGISTRY


def test_frequencies():
    assert [channels.zigbee_mhz(c) for c in (11, 13, 15, 20, 25, 26)] == [2405, 2415, 2425, 2450, 2475, 2480]
    assert [channels.wifi_mhz(n) for n in (1, 6, 11, 13, 14)] == [2412, 2437, 2462, 2472, 2484]
    assert channels.wifi_span(1) == (2401, 2423)
    assert channels.wifi_span(6) == (2426, 2448)


def test_overlap_is_the_zigbee_centre_inside_the_wifi_span():
    assert channels.overlapping(13, [1, 6, 11]) == [1]
    assert channels.overlapping(14, [1, 6, 11]) == [1]  # 2420 MHz, 3 MHz inside Wi-Fi 1's top edge
    assert channels.overlapping(15, [1, 6, 11]) == []  # 2425 MHz falls between 2423 and 2426
    assert channels.overlapping(18, [6, 5]) == [6, 5]  # closest first
    assert channels.overlapping(26, [13]) == [13]
    assert channels.overlapping(26, []) == []


def test_clear_channels_for_1_6_11():
    assert channels.clear_channels([1, 6, 11]) == [15, 20, 25, 26]
    assert channels.edge_of(15, [1, 6, 11]) == [6]
    assert channels.edge_of(20, [1, 6, 11]) == [11]
    assert channels.edge_of(25, [1, 6, 11]) == []
    assert channels.clear_channels([1, 6]) == [15, 20, 21, 22, 23, 24, 25, 26]
    assert channels.clear_channels([]) == list(range(11, 27))
    assert channels.clear_channels([1, 4, 7, 10, 13]) == []


@pytest.mark.parametrize(
    ("value", "out"),
    [("1, 6", [1, 6]), ("6;1;6", [6, 1]), ("", []), (None, []), ("0, 15, x, 11", [11]), ([1, "6"], [1, 6])],
)
def test_parse_wifi(value, out):
    assert channels.parse_wifi(value) == out


def test_join():
    assert channels.join([]) == ""
    assert channels.join([26]) == "26"
    assert channels.join([15, 25, 26]) == "15, 25 and 26"


# ------------------------------------------------------------------ tracker


def _network(tracker, channel=13):
    send(tracker, "bridge/devices", [coordinator()])
    send(tracker, "bridge/info", {"network": {"channel": channel, "pan_id": 6754}})


def _issues(tracker):
    return [i for i in tracker.evaluate_health()[0] if i["kind"] == "channel_overlap"]


def test_radio_lists_clear_and_edge_channels(make_tracker):
    tracker = make_tracker(options={"wifi_channels": "1, 6, 11"})
    _network(tracker)
    radio = tracker.radio()
    assert radio["networks"][0]["overlaps"] == [1]
    assert radio["clear"] == [15, 20, 25, 26]
    assert radio["edge"] == {15: [6], 20: [11]}
    assert [f["msg"] for f in radio["findings"]] == ["overlap"]


def test_radio_beside_when_the_zigbee_channel_touches_the_wifi_edge(make_tracker):
    tracker = make_tracker(options={"wifi_channels": "6"})
    _network(tracker, 15)
    assert [(f["msg"], f["sev"]) for f in tracker.radio()["findings"]] == [("beside", 1)]


def test_overlap_issue(make_tracker):
    tracker = make_tracker(options={"wifi_channels": "1, 6, 11"})
    _network(tracker)
    [issue] = _issues(tracker)
    assert issue["key"] == "channel_overlap:zigbee2mqtt"
    assert issue["severity"] == "info" and issue["ieee"] == "network:zigbee2mqtt"
    assert issue["msg"] == "channel_overlap"
    assert issue["params"] == {
        "net": "Main",
        "channel": 13,
        "mhz": 2415,
        "wifi": 1,
        "low": 2401,
        "high": 2423,
        "clear": "15, 20, 25 and 26",
        "wifi_all": "1, 6 and 11",
        "n": 4,
    }
    assert issue["detail"] == (
        "Main network is on Zigbee 13 (2415 MHz), inside Wi-Fi channel 1 (2401 to 2423 MHz). "
        "Zigbee 15, 20, 25 and 26 are clear of Wi-Fi 1, 6 and 11. Changing channel means re-pairing "
        "or a router-wide re-join, so only do it if devices drop out."
    )


def test_no_issue_when_clear_or_without_wifi_or_switched_off(make_tracker):
    tracker = make_tracker(options={"wifi_channels": "1, 6, 11"})
    _network(tracker, 25)
    assert _issues(tracker) == []
    tracker = make_tracker(options={"wifi_channels": ""})
    _network(tracker)
    assert _issues(tracker) == []
    tracker = make_tracker(options={"wifi_channels": "1", "disabled_checks": ["channel_overlap"]})
    _network(tracker)
    assert _issues(tracker) == []


def test_no_clear_channel_says_so(make_tracker):
    tracker = make_tracker(options={"wifi_channels": "1, 4, 7, 10, 13"})
    _network(tracker)
    [issue] = _issues(tracker)
    assert issue["msg"] == "channel_overlap_none"
    assert "No Zigbee channel is clear of Wi-Fi 1, 4, 7, 10 and 13." in issue["detail"]


def test_zha_network_channel(make_tracker):
    tracker = make_tracker(["zha"], options={"wifi_channels": "6"})
    tracker.set_network_info("zha", 18, 1)
    [issue] = _issues(tracker)
    assert issue["key"] == "channel_overlap:zha" and issue["params"]["net"] == "ZHA"


def test_snooze_hides_it_until_it_runs_out(make_tracker, clock):
    tracker = make_tracker(options={"wifi_channels": "1"})
    _network(tracker)
    assert _issues(tracker)
    assert tracker.dismiss_advice("channel_overlap:zigbee2mqtt", 7)
    assert _issues(tracker) == []
    clock.advance(hours=24 * 6)
    assert _issues(tracker) == []
    clock.advance(hours=25)
    assert len(_issues(tracker)) == 1


def test_only_zigbee_sources_list_the_check():
    assert "channel_overlap" in {c[0] for c in CHECKS}
    for key, source in REGISTRY.items():
        assert ("channel_overlap" in source.unused_checks) == (source.protocol != "zigbee"), key
