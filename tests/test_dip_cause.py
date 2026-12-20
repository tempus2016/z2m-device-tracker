"""Likely causes of a daily signal dip: dip_cause.causes and what the signal_dip issue carries."""

from __future__ import annotations

from conftest import coordinator, send, z2m_device
from dip_cause import causes
from test_signal_dips import seed

DIP = {"start": 18, "hours": 2}
PLUG = "0xf00dcafe000000a1"
BULB = "0xf00dcafe000000a2"


def dev(i: int, parent: str | None = None, parent_name: str | None = None, area: str | None = None) -> dict:
    return {
        "ieee": f"0xf00dcafe000001{i:02d}",
        "name": f"Sim Sensor {i}",
        "parent": parent,
        "parent_name": parent_name,
        "area": area,
    }


def kinds(out: list[dict]) -> list[str]:
    return [c["kind"] for c in out]


def test_one_router_named_with_all_devices():
    out = causes(DIP, [dev(i, PLUG, "Sim Plug Kitchen") for i in range(6)])
    assert kinds(out) == ["router", "time"]
    top = out[0]
    assert top["confidence"] == "likely" and top["msg"] == "router_likely_all"
    assert top["params"] == {"name": "Sim Plug Kitchen", "ieee": PLUG, "k": 6, "n": 6}
    assert top["text"] == (
        "Likely cause: Sim Plug Kitchen or something near it. All 6 devices that dip route through it."
    )


def test_router_share_between_60_and_80_is_only_possibly():
    rows = [dev(i, PLUG, "Sim Plug Kitchen") for i in range(3)] + [dev(3, BULB, "Sim Bulb Lounge"), dev(4)]
    top = causes(DIP, rows)[0]
    assert (top["kind"], top["confidence"], top["msg"]) == ("router", "possibly", "router_possibly")
    assert top["text"].startswith("Possibly Sim Plug Kitchen or something near it. 3 of the 5 devices")


def test_router_below_60_percent_is_not_a_cause():
    rows = [dev(i, PLUG, "Sim Plug Kitchen") for i in range(2)] + [dev(i, BULB, "Sim Bulb Lounge") for i in (2, 3)]
    assert kinds(causes(DIP, rows)) == ["nothing", "time"]


def test_two_devices_are_never_likely():
    top = causes(DIP, [dev(0, PLUG, "Sim Plug Kitchen"), dev(1, PLUG, "Sim Plug Kitchen")])[0]
    assert (top["kind"], top["confidence"]) == ("router", "possibly")


def test_one_device_shares_nothing():
    assert kinds(causes(DIP, [dev(0, PLUG, "Sim Plug Kitchen", "Kitchen")])) == ["nothing", "time"]


def test_one_area_named():
    rows = [dev(i, area="Kitchen") for i in range(4)] + [dev(4, area="Hall")]
    out = causes(DIP, rows)
    assert kinds(out) == ["area", "time"]
    assert out[0]["confidence"] == "likely"
    assert out[0]["text"] == "Likely cause: something in Kitchen. 4 of the 5 devices that dip are in that area."


def test_router_and_area_larger_share_first():
    rows = [dev(i, PLUG, "Sim Plug Kitchen", "Kitchen") for i in range(4)] + [
        dev(4, BULB, "Sim Bulb Lounge", "Kitchen")
    ]
    out = causes(DIP, rows)
    assert kinds(out) == ["area", "router", "time"]
    # On a tie the router leads.
    assert kinds(causes(DIP, rows[:4])) == ["router", "area", "time"]


def test_wifi_is_a_contributing_factor_next_to_a_router():
    out = causes(DIP, [dev(i, PLUG, "Sim Plug Kitchen") for i in range(6)], 11, [1, 6])
    assert kinds(out) == ["router", "wifi", "time"]
    wifi = out[1]
    assert wifi["msg"] == "wifi_also" and wifi["confidence"] == "possibly"
    assert wifi["params"] == {"channel": 11, "wifi": 1}
    assert wifi["text"] == "Zigbee channel 11 also overlaps your Wi-Fi channel 1, which may add to it."


def test_wifi_leads_only_when_router_and_area_fail():
    out = causes(DIP, [dev(i) for i in range(5)], 11, [1])
    assert kinds(out) == ["wifi", "time"]
    assert out[0]["msg"] == "wifi_only" and out[0]["confidence"] == "possibly"
    assert out[0]["text"].startswith("Possibly Wi-Fi: Zigbee channel 11 overlaps your Wi-Fi channel 1")


def test_wifi_that_does_not_overlap_is_left_out():
    assert kinds(causes(DIP, [dev(i) for i in range(5)], 25, [1, 6])) == ["nothing", "time"]


def test_nothing_stands_out_says_so():
    out = causes(DIP, [dev(i) for i in range(5)])
    assert out[0]["kind"] == "nothing" and out[0]["confidence"] == "none"
    assert out[0]["text"].startswith("Nothing stands out as the cause")


def test_time_hint_is_neutral_and_always_last():
    out = causes({"start": 23, "hours": 2}, [dev(i) for i in range(5)])
    hint = out[-1]
    assert hint["kind"] == "time" and hint["confidence"] == "none"
    assert hint["params"] == {"start": "23:00", "end": "01:00", "n": 2}
    assert hint["text"] == (
        "It happens from 23:00 to 01:00, about 2 hours. "
        "The same time every day points at something that runs on a schedule or a routine."
    )
    assert "about 1 hour." in causes({"start": 7, "hours": 1}, [])[-1]["text"]


def test_wording_never_claims_certainty_or_guesses_a_source():
    rows = [dev(i, PLUG, "Sim Plug Kitchen", "Kitchen") for i in range(6)]
    for out in (causes(DIP, rows, 11, [1]), causes(DIP, [dev(i) for i in range(5)], 11, [1]), causes(DIP, [])):
        for cause in out:
            text = cause["text"].lower()
            for word in ("microwave", "cooking", "neighbour", "certain", "definitely", "is caused by"):
                assert word not in text
            if cause["kind"] in ("router", "area", "wifi") and cause["msg"] != "wifi_also":
                assert cause["text"].startswith(("Likely", "Possibly"))


def _dip_network(tracker):
    """Six sensors behind one plug in the Kitchen dip together; two more elsewhere don't."""
    sensors = [f"0xf00dcafe000002{i:02d}" for i in range(8)]
    send(
        tracker,
        "bridge/devices",
        [coordinator(), z2m_device(PLUG, "Sim Plug Kitchen", "Router")]
        + [z2m_device(ieee, f"Sim Sensor {i}") for i, ieee in enumerate(sensors)],
    )
    for i, ieee in enumerate(sensors):
        seed(tracker.metrics, ieee, 80 + i * 10, dip_hours=(18, 19) if i < 6 else ())
        record = tracker.data["devices"][ieee]
        if i < 6:
            record["routing"] = {"parent": {"ieee": PLUG}}
            record["area"] = "Kitchen" if i < 3 else None
    return sensors


def test_issue_carries_cause_and_devices(make_tracker):
    tracker = make_tracker(options={"wifi_channels": "1"})
    sensors = _dip_network(tracker)
    tracker.data.setdefault("bridges", {}).setdefault("zigbee2mqtt", {})["info"] = {"channel": 11}
    issue = next(i for i in tracker.evaluate_health()[0] if i["kind"] == "signal_dip")
    assert [c["kind"] for c in issue["causes"]] == ["router", "wifi", "time"]
    assert issue["causes"][0]["text"].startswith("Likely cause: Sim Plug Kitchen or something near it. All 6 devices")
    assert [d["ieee"] for d in issue["dip_devices"]] == sensors[:6]
    assert issue["dip_devices"][0] == {
        "ieee": sensors[0],
        "name": "Sim Sensor 0",
        "parent": PLUG,
        "parent_name": "Sim Plug Kitchen",
        "area": "Kitchen",
    }


def test_issue_without_scan_or_areas_says_nothing_stands_out(tracker):
    sensors = [f"0xf00dcafe000003{i:02d}" for i in range(6)]
    send(tracker, "bridge/devices", [coordinator()] + [z2m_device(x, f"Sim Sensor {i}") for i, x in enumerate(sensors)])
    for i, ieee in enumerate(sensors):
        seed(tracker.metrics, ieee, 80 + i * 10, dip_hours=(18, 19) if i < 4 else ())
    issue = next(i for i in tracker.evaluate_health()[0] if i["kind"] == "signal_dip")
    assert [c["kind"] for c in issue["causes"]] == ["nothing", "time"]
    assert len(issue["dip_devices"]) == 4
