"""The Off Duty link: devices that are off on purpose get no checks, and their time off is no outage."""

from __future__ import annotations

import json
import threading
from pathlib import Path

import bluetooth
import ha_devices as hd
import off_duty
import wifi
from conftest import PLUG, SENSOR, events_of, send, z2m_device
from storage import is_resting

SINCE = "2026-06-01T08:00:00+00:00"
FIXTURES = Path(__file__).parent / "fixtures" / "ha_devices"


def setup(tracker):
    send(tracker, "bridge/devices", [z2m_device(SENSOR, "Door"), z2m_device(PLUG, "TV plug", "Router")])
    for name in ("Door", "TV plug"):
        send(tracker, f"{name}/availability", "online")
    tracker.ha_device_ids = {SENSOR: "ha-door", PLUG: "ha-tv"}


def mark(clock) -> dict:
    return {"ha-tv": {"since": clock.iso(), "reason": "Its plug is off"}}


def problems(tracker) -> set[str]:
    return {i["key"] for i in tracker.evaluate_health()[0]}


def row(**extra) -> dict:
    return {"state": "on", "device_id": "a", "rule": "plug_off", "since": SINCE, "reason": "Its plug is off", **extra}


def test_parse_reads_what_is_off_duty() -> None:
    marks, complete = off_duty.parse(json.dumps([row(), row(device_id="b", state="off"), row(device_id="")]), SINCE)
    assert marks == {"a": {"since": SINCE, "reason": "Its plug is off"}}
    assert complete


def test_parse_reads_the_devices_that_follow_another() -> None:
    other = row(device_id="b", reason="Set by hand")
    rows = [row(included=["spool", "b", "", 7]), other, row(device_id="c", state="off", included=["d"])]
    marks, complete = off_duty.parse(json.dumps(rows), SINCE)
    followed = {"since": SINCE, "reason": "Its plug is off"}
    # A device that has its own answer keeps it.
    assert marks == {"a": followed, "spool": followed, "b": {"since": SINCE, "reason": "Set by hand"}}
    assert complete
    for strange in (None, "spool", 5):
        assert off_duty.parse([row(included=strange)], SINCE) == ({"a": followed}, True)


def test_parse_leaves_out_a_must_stay_on_device_that_is_missing() -> None:
    assert off_duty.parse([row(rule="must_stay_on", since="", reason="")], SINCE) == ({}, True)


def test_parse_says_when_a_sensor_has_no_answer_yet() -> None:
    assert off_duty.parse([row(state="unavailable")], SINCE) == ({}, False)


def test_parse_of_no_or_a_strange_answer() -> None:
    assert off_duty.parse([], SINCE) == ({}, True)
    assert off_duty.parse([row(since="", reason="")], SINCE) == ({"a": {"since": SINCE, "reason": None}}, True)
    for answer in (None, "not json", {"message": "error"}, 5):
        assert off_duty.parse(answer, SINCE) is None
    assert off_duty.parse(["text", row(device_id=7)], SINCE) == ({}, True)


def test_a_device_off_duty_raises_nothing_and_has_no_outage(tracker, clock):
    setup(tracker)
    assert tracker.set_off_duty(mark(clock)) == 1
    send(tracker, "TV plug/availability", "offline")
    send(tracker, "Door/availability", "offline")
    clock.advance(hours=3)
    assert problems(tracker) == {f"offline:{SENSOR}"}
    record = tracker.data["devices"][PLUG]
    assert is_resting(record)
    assert record["outages"] == []
    send(tracker, "TV plug/availability", "online")
    assert record["outages"] == []
    assert [e["ieee"] for e in events_of(tracker) if e["kind"] in ("offline", "online")] == [SENSOR]


def test_going_offline_just_before_off_duty_is_known_is_no_outage(tracker, clock):
    setup(tracker)
    send(tracker, "TV plug/availability", "offline")
    clock.advance(seconds=40)
    tracker.set_off_duty(mark(clock))
    assert tracker.data["devices"][PLUG]["outages"] == []


def test_an_older_outage_ends_when_off_duty_begins(tracker, clock):
    setup(tracker)
    send(tracker, "TV plug/availability", "offline")
    began = clock.iso()
    clock.advance(hours=2)
    assert f"offline:{PLUG}" in problems(tracker)
    marks = mark(clock)
    tracker.set_off_duty(marks)
    assert f"offline:{PLUG}" not in problems(tracker)
    [outage] = tracker.data["devices"][PLUG]["outages"]
    assert (outage["start"], outage["end"]) == (began, marks["ha-tv"]["since"])


def test_back_on_duty_the_clock_starts_again(tracker, clock):
    setup(tracker)
    tracker.set_off_duty(mark(clock))
    send(tracker, "TV plug/availability", "offline")
    clock.advance(days=5)
    assert tracker.set_off_duty({}) == 1
    record = tracker.data["devices"][PLUG]
    assert "off_duty" not in record
    # Still offline: nothing yet, and a normal problem once the usual time has passed.
    assert f"offline:{PLUG}" not in problems(tracker)
    clock.advance(hours=2)
    assert f"offline:{PLUG}" in problems(tracker)
    assert len(record["outages"]) == 1


def test_late_and_silent_count_from_coming_back(tracker, clock):
    setup(tracker)
    record = tracker.data["devices"][PLUG]
    record.update(availability=None, last_seen=clock.iso())
    tracker.set_off_duty(mark(clock))
    clock.advance(days=5)
    tracker.set_off_duty({})
    assert not {k for k in problems(tracker) if k.endswith(PLUG) and k.split(":")[0] in ("silent", "late")}
    clock.advance(days=3)
    assert f"silent:{PLUG}" in problems(tracker)


def test_marks_stay_while_the_sensors_have_no_answer(tracker, clock):
    setup(tracker)
    tracker.set_off_duty(mark(clock))
    assert tracker.set_off_duty({}, complete=False) == 0
    assert "off_duty" in tracker.data["devices"][PLUG]
    assert tracker.set_off_duty(mark(clock)) == 0


def test_the_mark_survives_a_restart_and_a_bad_one_is_dropped(tracker, make_tracker, clock):
    setup(tracker)
    tracker.set_off_duty(mark(clock))
    tracker.data["devices"][SENSOR]["off_duty"] = {"since": 5}
    tracker.save()
    again = make_tracker()
    again.load()
    devices = again.data["devices"]
    assert devices[PLUG]["off_duty"]["reason"] == "Its plug is off"
    assert "off_duty" not in devices[SENSOR]


def test_wifi_devices_are_linked_by_their_home_assistant_id(make_tracker, clock):
    ha = {n: json.loads((FIXTURES / f"{n}.json").read_text()) for n in ("entries", "registry", "entities", "states")}
    tracker = make_tracker(["wifi"], {"wifi_integrations": ["esphome", "shelly"]})
    source = wifi.WifiSource(tracker, lambda: None, threading.Event())
    picked, paused = source.select(ha["entries"], ha["registry"], ha["entities"])
    source.apply(picked, hd.readings(picked, ha["entities"], ha["states"]), paused)
    device = picked[0]
    key = hd.device_key(wifi.KEY_PREFIX, device)
    assert tracker.set_off_duty({device["id"]: {"since": clock.iso(), "reason": None}}) == 1
    # Off Duty unloads its integration: offline here, and that is fine.
    device["_loaded"] = False
    source.apply(picked, hd.readings(picked, ha["entities"], ha["states"]), paused)
    clock.advance(hours=5)
    record = tracker.data["devices"][key]
    assert record["availability"] == "offline"
    assert record["outages"] == []
    assert not {k for k in problems(tracker) if k.endswith(key)}


def test_a_merged_devices_other_copies_count() -> None:
    device = {"id": "one", "connections": [["bluetooth", "AA:BB:CC:00:11:22"]], "_also": [{"id": "two"}, {}]}
    key = bluetooth.bt_key(device)
    assert hd.source_ids([device, {"connections": []}], bluetooth.bt_key) == {"one": key, "two": key}
