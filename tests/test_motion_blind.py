"""Motion sensors that see nothing, or always see motion, going by what others in their area noticed."""

from __future__ import annotations

import json
from datetime import datetime, timezone

import health
import motion_blind as mb
import pytest
import sources
from conftest import START, send, z2m_device
from metrics import Metrics

UTC = timezone.utc
DAY, HOUR = 86400, 3600
PIR, DOOR, BUTTON, FAR = (f"0xf00dcafe00000e0{n}" for n in range(1, 5))


def binary(name, on=True, access=1):
    return {"type": "binary", "name": name, "property": name, "access": access, "value_on": on, "value_off": not on}


ACTION = {"type": "enum", "name": "action", "property": "action", "access": 1, "values": ["single"]}
LQI = {"type": "numeric", "name": "linkquality", "property": "linkquality", "access": 1}

# ------------------------------------------------------------------ pure


def test_only_readings_that_show_a_person_are_used():
    found = mb.signals([binary("occupancy"), binary("contact", False), LQI, binary("battery_low"), None])
    assert found == {"occupancy": {"kind": "motion", "on": True}, "contact": {"kind": "contact", "on": False}}
    assert mb.signals([ACTION]) == {"action": {"kind": "button", "on": None}}
    assert mb.signals([binary("state", "ON"), LQI]) == {} == mb.signals(None)
    assert mb.signals([binary("occupancy", access=2)]) == {}


@pytest.mark.parametrize("extra", [{"type": "lock"}, {"type": "climate"}, binary("vibration"), binary("presence")])
def test_an_action_that_is_no_hand_on_the_device_is_left_out(extra):
    assert "action" not in mb.signals([ACTION, extra])


def test_only_changes_are_a_sign_of_somebody():
    found = mb.signals([binary("occupancy"), binary("contact", False)])
    known: dict = {}
    # The first state heard may be hours old.
    assert mb.observe(known, found, {"occupancy": True, "contact": False}) == (False, True)
    assert mb.observe(known, found, {"occupancy": True, "contact": False}) == (False, True)
    assert mb.observe(known, found, {"occupancy": False}) == (False, False)
    assert mb.observe(known, found, {"occupancy": 1}) == (False, False)
    assert mb.observe(known, found, {"occupancy": True}) == (True, True)
    assert mb.observe(known, found, {"contact": True}) == (True, None)
    press = mb.signals([ACTION])
    assert mb.observe({}, press, {"action": "single"})[0]
    assert not mb.observe({}, press, {"action": ""})[0] and not mb.observe({}, press, {"action": None})[0]


def live_day(store, start, hours=(8, 13, 20), seen=True, report=True):
    """A day on which others notice somebody at each hour, and the sensor too when `seen`."""
    for hour in hours:
        at = start + hour * HOUR
        mb.chance(store, at, UTC)
        if seen:
            mb.heard(store, at + 60)
            mb.motion(store, True, at + 60, UTC)
            mb.motion(store, False, at + 180, UTC)
        elif report:
            mb.heard(store, at + 2 * HOUR)


def learned(days=10, **kwargs) -> tuple[dict, float]:
    store: dict = {"area": "Hall"}
    start = START - 12 * HOUR
    for day in range(days):
        live_day(store, start + day * DAY, **kwargs)
    return store, start + days * DAY


def test_learning_then_working():
    store, end = learned(days=6)
    found = mb.assess(store, end, UTC)
    assert found["state"] == "learning" and found["days"] == 6 and found["chances"] == 18 and "rate" not in found
    store, end = learned()
    found = mb.assess(store, end, UTC)
    assert found["state"] == "ok" and found["rate"] == 100 and found["missed"] == 0


def test_blind_after_enough_misses_and_over_at_the_next_motion():
    store, end = learned()
    live_day(store, end, seen=False)
    live_day(store, end + DAY, hours=(8, 13), seen=False)
    assert mb.assess(store, end + 2 * DAY, UTC)["state"] == "ok"
    live_day(store, end + DAY, hours=(20,), seen=False)
    found = mb.assess(store, end + 2 * DAY, UTC)
    assert found["state"] == "blind" and found["missed"] == 6
    assert mb.motion(store, True, end + 2 * DAY, UTC)
    assert mb.assess(store, end + 2 * DAY, UTC)["state"] == "ok"
    # It is more careful from now on, but the check isn't switched off.
    assert max(row[4] for row in store["rows"]) == 6


def test_many_misses_within_a_day_are_not_enough():
    store, end = learned()
    live_day(store, end, hours=range(1, 23), seen=False)
    assert mb.assess(store, end + DAY, UTC)["state"] == "ok"


def test_an_empty_room_never_triggers():
    store, end = learned()
    for day in range(30):
        mb.heard(store, end + day * DAY)
    assert mb.assess(store, end + 30 * DAY, UTC)["state"] == "ok"


def test_a_sensor_that_often_misses_people_is_never_flagged():
    store: dict = {}
    start = START - 12 * HOUR
    for day in range(20):
        live_day(store, start + day * DAY, seen=day % 2 == 0)
    for day in range(20, 30):
        live_day(store, start + day * DAY, seen=False)
    assert mb.assess(store, start + 30 * DAY, UTC)["state"] == "loose"


def test_a_longer_run_than_before_is_needed():
    store, end = learned(days=30)
    live_day(store, end, seen=False)
    live_day(store, end + DAY, hours=(8, 13), seen=False)
    live_day(store, end + 2 * DAY)
    for day in (3, 4, 5):
        live_day(store, end + day * DAY, seen=False)
    assert mb.assess(store, end + 6 * DAY, UTC)["state"] == "ok"
    live_day(store, end + 6 * DAY, seen=False)
    assert mb.assess(store, end + 7 * DAY, UTC)["state"] == "blind"


def test_a_sensor_out_of_reach_missed_nothing():
    store, end = learned()
    for day in range(4):
        live_day(store, end + day * DAY, seen=False, report=False)
    assert mb.assess(store, end + 4 * DAY, UTC)["missed"] == 0
    # Heard again after days of silence: it couldn't have told.
    mb.heard(store, end + 4 * DAY)
    assert mb.assess(store, end + 4 * DAY, UTC)["missed"] == 0
    mb.chance(store, end + 4 * DAY, UTC)
    mb.unheard(store)
    mb.heard(store, end + 4 * DAY + HOUR)
    assert mb.assess(store, end + 4 * DAY + HOUR, UTC)["missed"] == 0


def test_one_chance_an_hour_and_motion_just_before_counts():
    store: dict = {}
    mb.heard(store, START)
    mb.motion(store, True, START, UTC)
    mb.motion(store, False, START + 60, UTC)
    for minute in (5, 10, 40, 60):
        mb.chance(store, START + minute * 60, UTC)
    assert [row[2:4] for row in store["rows"]] == [[1, 1]]
    # Too late: that chance was missed, whatever comes next.
    mb.chance(store, START + 3 * HOUR, UTC)
    mb.heard(store, START + 3 * HOUR + 1000)
    assert mb.motion(store, True, START + 3 * HOUR + 1000, UTC)
    assert sum(row[2] for row in store["rows"]) == 2 and sum(row[3] for row in store["rows"]) == 1


def test_stuck_only_when_the_area_is_quiet_and_it_used_to_clear():
    store, end = learned()
    mb.motion(store, True, end, UTC)
    mb.heard(store, end + 23 * HOUR)
    now = end + 24 * HOUR
    assert mb.assess(store, now - 60, UTC, end)["state"] == "ok"
    found = mb.assess(store, now, UTC, end)
    assert found["state"] == "stuck" and found["on_since"] == end
    assert mb.assess(store, now, UTC, end + HOUR)["state"] == "ok"
    assert mb.assess(store, now, UTC, None)["state"] == "ok"
    assert mb.assess(store, now + 10 * DAY, UTC, end)["state"] == "ok"
    never_clears: dict = {}
    mb.heard(never_clears, end)
    mb.motion(never_clears, True, end, UTC)
    assert mb.assess(never_clears, now, UTC, end)["state"] == "learning"


def test_the_store_stays_small_and_is_checked_when_read():
    store, _ = learned(days=120, hours=range(24), seen=False)
    assert len(store["missed"]) == mb.MAX_MISSED
    store, _ = learned(days=120, hours=range(24))
    assert len(store["rows"]) <= mb.PARTS * (mb.KEEP_DAYS + 1)
    kept = mb.clean(json.loads(json.dumps(store)))
    assert kept["rows"] == store["rows"] and "now" not in kept
    assert mb.clean(None) is None and mb.clean({"rows": []}) is None
    bad = {
        "area": "Hall",
        "rows": [[1, 9, 1, 1, 0, 0, 0], [1, 1, 1, 2, 0, 0, 0], "x"],
        "missed": ["x", -1],
        "moved": "x",
    }
    assert mb.clean(bad) == {"area": "Hall"}


# -------------------------------------------------------------- the tracker


def _home(make_tracker, areas=("Hall", "Hall", "Hall", "Study")):
    tracker = make_tracker(options={"offline_alert_minutes": 0})
    kinds = (("Sim Motion", binary("occupancy")), ("Sim Door", binary("contact", False)), ("Sim Button", ACTION))
    devices = [
        z2m_device(ieee, name, definition={"model": "S-1", "vendor": "SimCo", "description": "", "exposes": [exp, LQI]})
        for ieee, (name, exp) in zip((PIR, DOOR, BUTTON, FAR), (*kinds, ("Sim Far", binary("occupancy"))), strict=True)
    ]
    send(tracker, "bridge/state", "online")
    send(tracker, "bridge/devices", devices)
    for (ieee, area), device in zip(zip((PIR, DOOR, BUTTON, FAR), areas, strict=True), devices, strict=True):
        tracker.data["devices"][ieee]["area"] = area
        send(tracker, f"{device['friendly_name']}/availability", "online")
    return tracker


def say(tracker, clock, name, seen=None, **payload):
    stamp = datetime.fromtimestamp(seen or clock.now, UTC).isoformat()
    send(tracker, name, {**payload, "linkquality": 90, "last_seen": stamp})


def live(tracker, clock, days, seen=True, far=True):
    for _ in range(days * 3):
        clock.advance(hours=8)
        if far:
            say(tracker, clock, "Sim Far", occupancy=True)
            say(tracker, clock, "Sim Far", occupancy=False)
        clock.advance(60)
        say(tracker, clock, "Sim Button", action="single")
        clock.advance(60)
        if seen:
            say(tracker, clock, "Sim Motion", occupancy=True)
            clock.advance(60)
        say(tracker, clock, "Sim Motion", occupancy=False)
        clock.advance(1200)
        say(tracker, clock, "Sim Motion", occupancy=False)


def flagged(tracker):
    tracker.evaluate_health()
    return [i for i in tracker.issues if i["kind"] == "motion_blind"]


def page(tracker, ieee=PIR):
    return next(d for d in json.loads(tracker.snapshot_json())["devices"] if d["ieee"] == ieee).get("motion_check")


def test_blind_sensor_is_listed_and_cleared_by_motion(make_tracker, clock):
    tracker = _home(make_tracker)
    live(tracker, clock, 10)
    assert flagged(tracker) == [] and page(tracker)["state"] == "ok"
    live(tracker, clock, 4, seen=False)
    (issue,) = flagged(tracker)
    assert issue["ieee"] == PIR and issue["severity"] == "info" and issue["msg"] == "motion_blind"
    assert issue["params"]["area"] == "Hall" and issue["params"]["percent"] == 100 and issue["params"]["n"] >= 6
    shown = page(tracker)
    assert shown["state"] == "blind" and shown["others"] == ["Sim Button", "Sim Door"]
    say(tracker, clock, "Sim Motion", occupancy=True)
    assert flagged(tracker) == [] and page(tracker)["state"] == "ok"


def test_a_holiday_with_one_rattling_contact_never_triggers(make_tracker, clock):
    tracker = _home(make_tracker)
    live(tracker, clock, 10)
    for hour in range(24 * 14):
        clock.advance(hours=1)
        say(tracker, clock, "Sim Door", contact=bool(hour % 2))
        say(tracker, clock, "Sim Motion", occupancy=False)
    # Only the first hours, while the last real sign of somebody was fresh, can count.
    assert page(tracker)["missed"] <= 3 and flagged(tracker) == []


def test_replayed_and_retained_messages_are_no_sign(make_tracker, clock):
    tracker = _home(make_tracker)
    live(tracker, clock, 1)
    before = page(tracker)["chances"]
    old = clock.now
    for hour in range(6):
        clock.advance(hours=2)
        say(tracker, clock, "Sim Far", occupancy=hour % 2 == 0)
        say(tracker, clock, "Sim Door", seen=old - DAY, contact=bool(hour % 2))
        raw = json.dumps({"action": "single"}).encode()
        tracker.handle_message("zigbee2mqtt", "zigbee2mqtt/Sim Button", raw, retained=True)
        clock.advance(hours=1)
        say(tracker, clock, "Sim Motion", occupancy=False)
    assert page(tracker)["chances"] == before and page(tracker)["missed"] == 0


def test_after_a_lost_connection_the_first_state_is_no_sign(make_tracker, clock):
    tracker = _home(make_tracker)
    say(tracker, clock, "Sim Far", occupancy=False)
    say(tracker, clock, "Sim Door", contact=True)
    tracker.mqtt_lost()
    say(tracker, clock, "Sim Far", occupancy=True)
    say(tracker, clock, "Sim Door", contact=False)
    assert tracker._presence_at == {}


def test_stuck_sensor_is_listed(make_tracker, clock):
    tracker = _home(make_tracker)
    live(tracker, clock, 10)
    clock.advance(hours=8)
    say(tracker, clock, "Sim Motion", occupancy=True)
    for _ in range(25):
        clock.advance(hours=1)
        say(tracker, clock, "Sim Motion", occupancy=True)
    (issue,) = flagged(tracker)
    assert issue["msg"] == "motion_stuck" and issue["params"]["seconds"] == 25 * HOUR
    say(tracker, clock, "Sim Motion", occupancy=False)
    assert flagged(tracker) == []


@pytest.mark.parametrize(
    ("areas", "state"),
    [
        ((None, "Hall", "Hall", "Study"), "no_area"),
        (("Loft", "Hall", "Hall", "Study"), "alone"),
        (("Hall", "Hall", "Hall", "Study"), "learning"),
    ],
)
def test_what_cannot_be_checked_is_said_on_the_page_only(make_tracker, clock, areas, state):
    tracker = _home(make_tracker, areas)
    assert page(tracker)["state"] == state and page(tracker, DOOR) is None
    assert flagged(tracker) == []


def test_needs_a_third_device_and_skips_devices_put_away(make_tracker, clock):
    tracker = _home(make_tracker)
    tracker.set_stored([BUTTON, FAR], True)
    assert page(tracker)["state"] == "few"
    tracker.set_stored([PIR], True)
    assert page(tracker) is None


def test_another_area_starts_afresh_and_a_restart_does_not(make_tracker, clock):
    tracker = _home(make_tracker)
    live(tracker, clock, 10)
    tracker.metrics.save(force=True)
    again = Metrics(tracker.metrics.path)
    again.load()
    with again.motion_store(PIR, "Hall", keep=False) as store:
        assert store["rows"] and "now" not in store
    tracker.data["devices"][PIR]["area"] = "Study"
    assert page(tracker)["state"] == "learning" and page(tracker)["chances"] == 0


def test_listed_as_info_for_zigbee2mqtt_only_and_not_notifying():
    assert ("motion_blind", False) in [(c[0], c[3]) for c in health.CHECKS]
    assert "motion_blind" not in health.ALERT_KINDS
    assert [k for k, s in sources.REGISTRY.items() if "motion_blind" not in s.unused_checks] == ["z2m"]
