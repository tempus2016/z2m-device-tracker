"""Scan after a change: when the scan runs (a pure function on a fake clock), and what the tracker stores."""

from __future__ import annotations

import json

import pytest
from conftest import coordinator, events_of, send, z2m_device
from scan_after_change import (
    DAILY_LIMIT,
    MAX_WAIT_SECONDS,
    RECENT_SCAN_SECONDS,
    WAIT_SECONDS,
    changes,
    clean_trigger,
    decide,
    describe,
)
from tracker_base import _clean_scans

T0 = 1_780_000_000.0
MIN = 60

COORD = "0xf00dcafe00000001"
HALL = "0xf00dcafe00000002"
LANDING = "0xf00dcafe00000003"
PORCH = "0xf00dcafe00000004"
DOOR = "0xf00dcafe00000005"


# ------------------------------------------------------------------ decide


def test_nothing_waits_without_a_trigger():
    assert decide(T0, [], None, 0)["action"] == "idle"


def test_scan_is_due_30_minutes_after_one_trigger():
    assert decide(T0 + 29 * MIN, [T0], None, 0) == {"action": "wait", "at": T0 + WAIT_SECONDS, "reason": None}
    assert decide(T0 + 30 * MIN, [T0], None, 0) == {"action": "scan", "at": T0 + WAIT_SECONDS, "reason": None}


def test_later_triggers_push_the_scan_to_30_minutes_after_the_last():
    triggers = [T0, T0 + 10 * MIN, T0 + 25 * MIN]
    assert decide(T0 + 54 * MIN, triggers, None, 0)["action"] == "wait"
    assert decide(T0 + 54 * MIN, triggers, None, 0)["at"] == T0 + 55 * MIN
    assert decide(T0 + 55 * MIN, triggers, None, 0)["action"] == "scan"


def test_scan_is_never_later_than_60_minutes_after_the_first_trigger():
    triggers = [T0, T0 + 20 * MIN, T0 + 40 * MIN, T0 + 59 * MIN]
    verdict = decide(T0 + 59 * MIN, triggers, None, 0)
    assert verdict == {"action": "wait", "at": T0 + MAX_WAIT_SECONDS, "reason": None}
    assert decide(T0 + 60 * MIN, triggers, None, 0)["action"] == "scan"


def test_trigger_order_does_not_matter():
    assert decide(T0 + 40 * MIN, [T0 + 10 * MIN, T0], None, 0)["action"] == "scan"
    assert decide(T0 + 39 * MIN, [T0 + 10 * MIN, T0], None, 0)["action"] == "wait"


@pytest.mark.parametrize(
    ("flags", "reason"),
    [
        ({"enabled": False}, "off"),
        ({"scans_off": True}, "scans_off"),
        ({"running": True}, "running"),
        ({"pairing": True}, "pairing"),
    ],
)
def test_flags_skip_the_scan(flags, reason):
    verdict = decide(T0 + WAIT_SECONDS, [T0], None, 0, **flags)
    assert (verdict["action"], verdict["reason"]) == ("skip", reason)


def test_setting_off_drops_triggers_at_once_but_gates_wait_until_due():
    assert decide(T0 + 1, [T0], None, 0, enabled=False)["action"] == "skip"
    assert decide(T0 + 1, [T0], None, 0, scans_off=True)["action"] == "skip"
    # Pairing open or a scan running now says nothing about 30 minutes from now.
    assert decide(T0 + 1, [T0], None, 0, pairing=True, running=True)["action"] == "wait"


def test_a_scan_in_the_last_20_minutes_skips_this_one():
    due = T0 + WAIT_SECONDS
    assert decide(due, [T0], due - RECENT_SCAN_SECONDS + 1, 0)["reason"] == "recent"
    assert decide(due, [T0], due - RECENT_SCAN_SECONDS, 0)["action"] == "scan"
    assert decide(due, [T0], T0 - 3600, 0)["action"] == "scan"


def test_no_more_than_4_automatic_scans_in_24_hours():
    due = T0 + WAIT_SECONDS
    assert decide(due, [T0], None, DAILY_LIMIT - 1)["action"] == "scan"
    verdict = decide(due, [T0], None, DAILY_LIMIT)
    assert (verdict["action"], verdict["reason"]) == ("skip", "limit")


# ----------------------------------------------------------- changes, describe


def scan(at: str, parents: dict) -> dict:
    return {"at": at, "parents": {k: [v, 100] for k, v in parents.items()}, "links": []}


def test_changes_counts_moved_devices_and_those_without_a_route():
    before = scan("a", {HALL: COORD, LANDING: COORD, PORCH: HALL, DOOR: HALL})
    after = scan("b", {LANDING: COORD, DOOR: LANDING})
    found = changes(before, after, {HALL, LANDING, PORCH, DOOR}, {HALL})
    assert found == {"first": False, "moved": [DOOR], "no_route": [PORCH]}
    # A device that is no longer active (removed) has no route to miss.
    assert changes(before, after, {LANDING, DOOR}, set())["no_route"] == []


def test_changes_with_no_earlier_scan():
    assert changes(None, scan("b", {DOOR: COORD}), {DOOR}) == {"first": True, "moved": [], "no_route": []}


def test_describe_matches_the_wording_on_the_map():
    trigger = {"kind": "offline", "name": "Sim Plug Hall", "more": 0}
    assert describe(trigger, False, 4, ["Sim Motion Porch"]) == (
        "After Sim Plug Hall went offline: 4 devices moved to another router, 1 has no route: Sim Motion Porch"
    )
    assert describe({**trigger, "more": 2}, False, 1, []) == (
        "After Sim Plug Hall went offline and 2 more changes: 1 device moved to another router"
    )
    assert describe(trigger, False, 0, []) == "After Sim Plug Hall went offline: nothing moved"
    assert describe(trigger, True, 0, []) == "After Sim Plug Hall went offline: no earlier scan to compare with"
    names = [f"Sim Motion {n}" for n in range(5)]
    assert describe({"kind": "joined", "name": "Sim Door"}, False, 0, names, 7).endswith(
        "7 have no route: " + ", ".join(names) + " and 2 more"
    )


def test_clean_trigger_keeps_only_known_kinds():
    assert clean_trigger({"kind": "reboot", "name": "Sim Plug Hall"}) is None
    assert clean_trigger("offline") is None
    assert clean_trigger({"kind": "offline", "ieee": HALL, "name": "Sim Plug Hall", "more": "x", "extra": 1}) == {
        "kind": "offline",
        "ieee": HALL,
        "name": "Sim Plug Hall",
        "more": 0,
    }


def test_old_scan_files_load_and_new_keys_survive():
    old = {"at": "2026-06-01T03:00:00+00:00", "parents": {PORCH: [HALL, 90]}, "links": []}
    new = {**old, "reason": "change", "trigger": {"kind": "offline", "ieee": HALL, "name": "Sim Plug Hall", "more": 1}}
    bad = {**old, "reason": "change", "trigger": {"kind": "nonsense"}}
    cleaned = _clean_scans([old, new, bad])
    assert cleaned[0] == old
    assert "reason" not in cleaned[0]
    assert cleaned[1]["reason"] == "change"
    assert cleaned[1]["trigger"]["name"] == "Sim Plug Hall"
    assert "reason" not in cleaned[2]
    assert "trigger" not in cleaned[2]


# ------------------------------------------------------------------ tracker


def network(tracker) -> None:
    send(
        tracker,
        "bridge/devices",
        [
            coordinator(COORD),
            z2m_device(HALL, "Sim Plug Hall", "Router"),
            z2m_device(LANDING, "Sim Plug Landing", "Router"),
            z2m_device(PORCH, "Sim Motion Porch"),
            z2m_device(DOOR, "Sim Door Back"),
        ],
    )
    for name in ("Sim Plug Hall", "Sim Plug Landing", "Sim Motion Porch"):
        send(tracker, f"{name}/availability", {"state": "online"})


def answer(parents: dict) -> dict:
    nodes = [{"ieeeAddr": i} for i in (COORD, HALL, LANDING, PORCH, DOOR)]
    links = [
        {"sourceIeeeAddr": child, "targetIeeeAddr": parent, "relationship": 1, "lqi": 120}
        for child, parent in parents.items()
    ]
    return {"status": "ok", "data": {"type": "raw", "routes": False, "value": {"nodes": nodes, "links": links}}}


def run_scan(tracker, parents: dict, cause: dict | None = None) -> None:
    """A scan the way main.py runs it, with Zigbee2MQTT answering while the tracker waits."""

    def fake_request(topic, path, payload, timeout=30.0):
        send(tracker, "bridge/response/networkmap", answer(parents))
        return {"status": "ok"}

    tracker.request = fake_request
    tracker.scan_networkmap("zigbee2mqtt", timeout=60, cause=cause)


def due(tracker, clock, **flags) -> list:
    return tracker.change_scans_due(clock.time(), **{"enabled": True, "scans_off": False, "running": False, **flags})


def test_router_offline_schedules_one_scan_and_the_record_says_why(tracker, clock, data_dir):
    tracker.load_scans(str(data_dir / "scans.json"))
    network(tracker)
    run_scan(tracker, {HALL: COORD, LANDING: COORD, PORCH: HALL, DOOR: HALL})
    assert "reason" not in tracker.scans["zigbee2mqtt"][-1]
    assert "after_change" not in tracker.data["networkmap"]["zigbee2mqtt"]

    clock.advance(hours=2)
    send(tracker, "Sim Plug Hall/availability", {"state": "offline"})
    clock.advance(minutes=29)
    assert due(tracker, clock) == []
    clock.advance(minutes=1)
    scans = due(tracker, clock)
    assert [(topic, cause["kind"], cause["name"], cause["more"]) for topic, cause in scans] == [
        ("zigbee2mqtt", "offline", "Sim Plug Hall", 0)
    ]
    # Asked once: the triggers are gone.
    assert due(tracker, clock) == []

    run_scan(tracker, {LANDING: COORD, DOOR: LANDING}, scans[0][1])
    record = tracker.scans["zigbee2mqtt"][-1]
    assert record["reason"] == "change"
    assert record["trigger"] == {"kind": "offline", "ieee": HALL, "name": "Sim Plug Hall", "more": 0}
    after = tracker.data["networkmap"]["zigbee2mqtt"]["after_change"]
    assert after["at"] == record["at"]
    assert after["before"] == tracker.scans["zigbee2mqtt"][-2]["at"]
    assert (after["moved"], after["no_route"], after["no_route_count"]) == (1, ["Sim Motion Porch"], 1)
    assert events_of(tracker, "routing scanned")[-1]["detail"] == (
        "After Sim Plug Hall went offline: 1 device moved to another router, 1 has no route: Sim Motion Porch"
    )
    # Saved with the optional keys, and they load again.
    saved = json.loads((data_dir / "scans.json").read_text())["zigbee2mqtt"][-1]
    assert saved["reason"] == "change"
    tracker.load_scans(str(data_dir / "scans.json"))
    assert tracker.scans["zigbee2mqtt"][-1]["trigger"]["name"] == "Sim Plug Hall"

    # A later plain scan keeps the row and is not marked itself.
    clock.advance(hours=5)
    run_scan(tracker, {LANDING: COORD, DOOR: LANDING})
    assert "reason" not in tracker.scans["zigbee2mqtt"][-1]
    assert tracker.data["networkmap"]["zigbee2mqtt"]["after_change"]["at"] == record["at"]
    assert events_of(tracker, "routing scanned")[-1]["detail"] == "5 nodes, 2 links"


def test_several_changes_make_one_scan_named_after_the_first(tracker, clock):
    network(tracker)
    send(tracker, "Sim Plug Hall/availability", {"state": "offline"})
    clock.advance(minutes=20)
    send(tracker, "Sim Plug Hall/availability", {"state": "online"})
    clock.advance(minutes=20)
    send(
        tracker,
        "bridge/event",
        {
            "type": "device_interview",
            "data": {"ieee_address": DOOR, "friendly_name": "Sim Door Back", "status": "successful"},
        },
    )
    clock.advance(minutes=19)
    assert due(tracker, clock) == []
    # 60 minutes after the first, though the last was 20 minutes ago.
    clock.advance(minutes=1)
    scans = due(tracker, clock)
    assert len(scans) == 1
    assert (scans[0][1]["kind"], scans[0][1]["more"]) == ("offline", 2)


def test_only_routers_going_offline_count(tracker, clock):
    network(tracker)
    send(tracker, "Sim Motion Porch/availability", {"state": "offline"})
    assert tracker.scan_triggers == {}


def test_removed_device_is_a_trigger(tracker, clock):
    network(tracker)
    send(
        tracker,
        "bridge/devices",
        [
            coordinator(COORD),
            z2m_device(HALL, "Sim Plug Hall", "Router"),
            z2m_device(LANDING, "Sim Plug Landing", "Router"),
        ],
    )
    kinds = sorted((t["kind"], t["name"]) for t in tracker.scan_triggers["zigbee2mqtt"])
    assert kinds == [("removed", "Sim Door Back"), ("removed", "Sim Motion Porch")]


def test_setting_off_collects_nothing(make_tracker, clock):
    tracker = make_tracker(options={"scan_after_change": False})
    network(tracker)
    send(tracker, "Sim Plug Hall/availability", {"state": "offline"})
    assert tracker.scan_triggers == {}


def test_gates_skip_and_drop_the_triggers(tracker, clock):
    network(tracker)
    for flags in ({"scans_off": True}, {"running": True}, {"enabled": False}):
        send(tracker, "Sim Plug Hall/availability", {"state": "offline"})
        send(tracker, "Sim Plug Hall/availability", {"state": "online"})
        clock.advance(minutes=30)
        assert due(tracker, clock, **flags) == []
        assert tracker.scan_triggers == {}


def test_pairing_open_skips(tracker, clock):
    network(tracker)
    send(tracker, "Sim Plug Hall/availability", {"state": "offline"})
    clock.advance(minutes=30)
    send(tracker, "bridge/info", {"permit_join": True, "permit_join_timeout": 200})
    assert due(tracker, clock) == []
    assert tracker.scan_triggers == {}


def test_recent_scan_skips(tracker, clock):
    network(tracker)
    send(tracker, "Sim Plug Hall/availability", {"state": "offline"})
    clock.advance(minutes=15)
    run_scan(tracker, {LANDING: COORD})
    clock.advance(minutes=15)
    assert due(tracker, clock) == []
    assert tracker.scan_triggers == {}


def test_four_automatic_scans_a_day(tracker, clock):
    network(tracker)
    ran = 0
    for _ in range(6):
        send(tracker, "Sim Plug Hall/availability", {"state": "offline"})
        send(tracker, "Sim Plug Hall/availability", {"state": "online"})
        clock.advance(minutes=30)
        for _topic, cause in due(tracker, clock):
            ran += 1
            run_scan(tracker, {LANDING: COORD}, cause)
        clock.advance(minutes=30)
    assert ran == 4
    # The first of them is over a day old: one more may run.
    clock.advance(hours=19)
    send(tracker, "Sim Plug Hall/availability", {"state": "offline"})
    clock.advance(minutes=30)
    assert len(due(tracker, clock)) == 1


def test_the_option_is_in_the_app_configuration():
    import yaml
    from conftest import FIXTURES

    config = yaml.safe_load((FIXTURES.parent.parent / "z2m_tracker" / "config.yaml").read_text())
    assert config["options"]["scan_after_change"] is True
    assert config["schema"]["scan_after_change"] == "bool?"
