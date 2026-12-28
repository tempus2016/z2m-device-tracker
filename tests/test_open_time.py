"""Open longer than usual: what a contact sensor's openings teach, and when an open door is out of the ordinary."""

from __future__ import annotations

import json
from datetime import datetime, timezone

import health
import open_time
import pytest
import sources
from conftest import START, send, z2m_device
from metrics import Metrics

DOOR = "0xf00dcafe00000d01"
OTHER = "0xf00dcafe00000d02"
UTC = timezone.utc
DAY = 86400
MIDNIGHT = START - 12 * 3600


def _learn(store: dict, days: int = 10, openings=((8, 120), (13, 60), (20, 600)), start: float = MIDNIGHT) -> float:
    """`openings`: (hour, seconds open) of every day. Returns the midnight after the last day."""
    open_time.note(store, False, start, UTC)
    for day in range(days):
        for hour, seconds in openings:
            at = start + day * DAY + hour * 3600
            assert open_time.note(store, True, at, UTC)
            assert open_time.note(store, False, at + seconds, UTC)
    return start + days * DAY


# ------------------------------------------------------------------ pure


def test_usual_time_is_learned_per_part_of_the_day():
    store: dict = {}
    _learn(store)
    found = open_time.describe(store)
    assert found["learned"] and found["days"] == 10 and found["openings"] == 30
    assert found["usual"] == 600 and found["limit"] == 1800
    assert {k: v["usual"] for k, v in found["parts"].items()} == {"1": 120, "2": 60, "3": 600}


def test_too_little_seen_says_nothing():
    store: dict = {}
    end = _learn(store, days=6, openings=((8, 60),) * 1 + ((9, 60), (10, 60), (11, 60)))
    assert open_time.describe(store)["openings"] == 24 and not open_time.describe(store)["learned"]
    open_time.note(store, True, end, UTC)
    assert open_time.too_long(store, end + DAY, UTC) is None
    few: dict = {}
    _learn(few, days=15, openings=((8, 60),))
    assert not open_time.describe(few)["learned"]


def test_flagged_only_past_the_margin_of_that_part_of_the_day():
    store: dict = {}
    end = _learn(store, openings=((8, 120), (13, 60), (20, 3600)))
    morning = end + 8 * 3600
    open_time.note(store, True, morning, UTC)
    assert open_time.too_long(store, morning + 1799, UTC) is None
    assert open_time.too_long(store, morning + 1800, UTC) == {"seconds": 1800, "usual": 120, "part": 1}
    open_time.note(store, False, morning + 1900, UTC)
    assert open_time.too_long(store, morning + 9000, UTC) is None
    evening = end + 20 * 3600
    open_time.note(store, True, evening, UTC)
    assert open_time.too_long(store, evening + 3 * 3600 - 1, UTC) is None
    assert open_time.too_long(store, evening + 3 * 3600, UTC)["part"] == 3


def test_an_hour_never_seen_uses_all_hours_together():
    store: dict = {}
    end = _learn(store)
    open_time.note(store, True, end + 3600, UTC)
    assert open_time.too_long(store, end + 3600 + 1800, UTC) == {"seconds": 1800, "usual": 600, "part": None}


def test_a_door_normally_left_open_is_never_flagged():
    store: dict = {}
    end = _learn(store, openings=((7, 60), (8, 60), (9, 5 * 3600)))
    assert open_time.describe(store)["limit"] is None
    open_time.note(store, True, end + 9 * 3600, UTC)
    assert open_time.too_long(store, end + 5 * DAY, UTC) is None


def test_one_long_opening_does_not_move_the_usual_time():
    store: dict = {}
    end = _learn(store)
    open_time.note(store, True, end + 20 * 3600, UTC)
    open_time.note(store, False, end + 23 * 3600, UTC)
    assert open_time.describe(store)["usual"] == 600


def test_an_opening_whose_start_was_not_heard_is_not_learned():
    store: dict = {}
    assert open_time.note(store, True, START, UTC)
    open_time.note(store, False, START + 5000, UTC)
    assert not store.get("rows")
    open_time.note(store, True, START + 6000, UTC)
    assert not open_time.note(store, True, START + 6030, UTC)
    open_time.note(store, False, START + 6060, UTC)
    assert [row[2:] for row in store["rows"]] == [[1, 60]]


def test_rows_stay_bounded():
    store: dict = {}
    _learn(store, days=200, openings=tuple((h, 30) for h in range(24)))
    assert len(store["rows"]) <= open_time.PARTS * (open_time.KEEP_DAYS + 1)


def test_parts_follow_local_time():
    from zoneinfo import ZoneInfo

    assert open_time.slot(MIDNIGHT, UTC)[1] == 0
    assert open_time.slot(MIDNIGHT, ZoneInfo("America/New_York"))[1] == 3


@pytest.mark.parametrize("raw", [None, [], {}, {"rows": 5}, {"rows": [[1, 9, 1, 5], [1, 1, True, 5], [1, 1, 1, "x"]]}])
def test_damaged_stores_are_dropped(raw):
    assert open_time.clean(raw) is None


# --------------------------------------------------------------- the store


def _metrics(tmp_path) -> Metrics:
    metrics = Metrics(str(tmp_path / "metrics.json"))
    _learn(metrics.series.setdefault(DOOR, {}).setdefault("open", {}))
    return metrics


def test_a_restart_keeps_what_was_learned_but_not_the_clock(tmp_path):
    metrics = _metrics(tmp_path)
    metrics.note_open(DOOR, True, START + 20 * DAY)
    metrics.save(force=True)
    again = Metrics(metrics.path)
    again.load()
    assert again.open_info(DOOR)["learned"] and "since" not in again.open_info(DOOR)
    assert again.open_too_long(DOOR, START + 30 * DAY) is None
    later = START + 21 * DAY
    again.note_open(DOOR, True, later)
    assert again.open_too_long(DOOR, later + 1000) is None
    assert again.open_too_long(DOOR, later + 4000)["seconds"] == 4000


def test_forget_restore_and_replace_carry_it(tmp_path):
    metrics = _metrics(tmp_path)
    taken = metrics.forget(DOOR)
    assert metrics.open_info(DOOR) is None
    metrics.restore(DOOR, taken)
    metrics.merge_open(DOOR, OTHER)
    assert metrics.open_info(OTHER)["openings"] == 30
    metrics.merge_open(DOOR, OTHER)
    assert metrics.open_info(OTHER)["openings"] == 30


# -------------------------------------------------------------- the tracker


def _home(make_tracker, clock):
    tracker = make_tracker(options={"offline_alert_minutes": 0})
    exposes = [{"property": "contact"}, {"property": "battery"}, {"property": "linkquality"}]
    definition = {"model": "SW-1", "vendor": "SimCo", "description": "Contact sensor", "exposes": exposes}
    send(tracker, "bridge/state", "online")
    send(tracker, "bridge/devices", [z2m_device(DOOR, "Sim Door", definition=definition)])
    send(tracker, "Sim Door/availability", "online")
    _learn(tracker.metrics.series.setdefault(DOOR, {}).setdefault("open", {}), start=MIDNIGHT - 12 * DAY)
    say(tracker, clock, True)
    return tracker


def say(tracker, clock, contact: bool, seen: float | None = None) -> None:
    stamp = datetime.fromtimestamp(seen or clock.now, UTC).isoformat()
    send(tracker, "Sim Door", {"contact": contact, "linkquality": 90, "last_seen": stamp})


def flagged(tracker) -> list[dict]:
    tracker.evaluate_health()
    return [i for i in tracker.issues if i["kind"] == "left_open"]


def test_shown_while_open_and_cleared_when_closed(make_tracker, clock):
    tracker = _home(make_tracker, clock)
    clock.advance(60)
    say(tracker, clock, False)
    clock.advance(minutes=29)
    assert flagged(tracker) == []
    clock.advance(minutes=2)
    (issue,) = flagged(tracker)
    assert issue["severity"] == "info" and issue["msg"] == "left_open_part"
    assert issue["params"] == {"seconds": 1860, "usual": 60}
    device = next(d for d in json.loads(tracker.snapshot_json())["devices"] if d["ieee"] == DOOR)
    assert device["open_time"]["since"] == int(clock.now - 1860) and device["open_time"]["usual"] == 600
    say(tracker, clock, True)
    assert flagged(tracker) == []


def test_replayed_and_retained_states_say_nothing(make_tracker, clock):
    tracker = _home(make_tracker, clock)
    tracker.metrics.open_unknown(DOOR)
    sent = clock.now
    clock.advance(hours=1)
    raw = json.dumps({"contact": False, "last_seen": datetime.fromtimestamp(clock.now, UTC).isoformat()}).encode()
    tracker.handle_message("zigbee2mqtt", "zigbee2mqtt/Sim Door", raw, retained=True)
    assert "since" not in tracker.metrics.open_info(DOOR)
    # Zigbee2MQTT repeating its cache live, with the old last_seen.
    tracker._reported_values.clear()
    say(tracker, clock, False, seen=sent)
    assert "since" not in tracker.metrics.open_info(DOOR)
    clock.advance(hours=1)
    assert flagged(tracker) == []


@pytest.mark.parametrize("how", ["offline", "bridge", "mqtt"])
def test_time_not_heard_does_not_count(make_tracker, clock, how):
    tracker = _home(make_tracker, clock)
    clock.advance(60)
    say(tracker, clock, False)
    clock.advance(minutes=40)
    assert flagged(tracker)
    if how == "offline":
        send(tracker, "Sim Door/availability", "offline")
    elif how == "bridge":
        send(tracker, "bridge/state", "offline")
    else:
        tracker.mqtt_lost()
    assert flagged(tracker) == []
    clock.advance(minutes=40)
    send(tracker, "bridge/state", "online")
    send(tracker, "Sim Door/availability", "online")
    say(tracker, clock, False)
    clock.advance(minutes=20)
    assert flagged(tracker) == []
    before = tracker.metrics.open_info(DOOR)["openings"]
    say(tracker, clock, True)
    assert tracker.metrics.open_info(DOOR)["openings"] == before


def test_a_sensor_in_storage_is_neither_learned_nor_shown(make_tracker, clock):
    tracker = _home(make_tracker, clock)
    tracker.set_stored([DOOR], True)
    say(tracker, clock, False)
    assert "since" not in tracker.metrics.open_info(DOOR)
    clock.advance(hours=5)
    assert flagged(tracker) == []


def test_a_contact_key_the_device_does_not_expose_is_ignored(make_tracker, clock):
    tracker = _home(make_tracker, clock)
    send(tracker, "bridge/devices", [z2m_device(OTHER, "Sim Thermometer")])
    send(tracker, "Sim Thermometer", {"contact": False, "temperature": 20})
    assert tracker.metrics.open_info(OTHER) is None


def test_listed_as_info_for_zigbee2mqtt_only_and_not_notifying():
    assert ("left_open", False) in [(c[0], c[3]) for c in health.CHECKS]
    assert [k for k, s in sources.REGISTRY.items() if "left_open" not in s.unused_checks] == ["z2m"]
