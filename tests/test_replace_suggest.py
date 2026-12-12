"""A new, unnamed device of the same model as an offline or removed one is suggested as its replacement."""

from __future__ import annotations

from conftest import SENSOR, send, z2m_device

NEW = "0x00158d0000700001"
OTHER = "0x00158d0000700002"


def issues(tracker, ieee):
    return [i for i in tracker.evaluate_health()[0] if i["kind"] == "replacement" and i["ieee"] == ieee]


def offline(tracker, clock, seconds):
    send(tracker, "Hall/availability", {"state": "offline"})
    clock.now += seconds


def test_new_device_of_the_same_model_is_suggested_both_ways(tracker, clock):
    send(tracker, "bridge/devices", [z2m_device(SENSOR, "Hall")])
    offline(tracker, clock, 7200)
    send(tracker, "bridge/devices", [z2m_device(SENSOR, "Hall"), z2m_device(NEW, NEW)])

    suggestions = tracker._suggestions()

    assert [(s["ieee"], s["reason"]) for s in suggestions[SENSOR]] == [(NEW, "model_new")]
    assert [(s["ieee"], s["reason"]) for s in suggestions[NEW]] == [(SENSOR, "model_old")]
    assert [i["msg"] for i in issues(tracker, SENSOR)] == ["replacement_model_new"]
    assert [i["msg"] for i in issues(tracker, NEW)] == ["replacement_model_old"]


def test_not_offline_long_enough_or_named_new_device_is_not_suggested(tracker, clock):
    send(tracker, "bridge/devices", [z2m_device(SENSOR, "Hall")])
    offline(tracker, clock, 600)
    send(tracker, "bridge/devices", [z2m_device(SENSOR, "Hall"), z2m_device(NEW, NEW), z2m_device(OTHER, "Porch")])
    assert tracker._suggestions() == {}
    clock.now += 3600
    assert set(tracker._suggestions()) == {SENSOR, NEW}


def test_other_model_is_not_suggested(tracker, clock):
    new = z2m_device(NEW, NEW)
    new["definition"] = {**new["definition"], "model": "OTHER-1"}
    send(tracker, "bridge/devices", [z2m_device(SENSOR, "Hall")])
    offline(tracker, clock, 7200)
    send(tracker, "bridge/devices", [z2m_device(SENSOR, "Hall"), new])
    assert tracker._suggestions() == {}


def test_removed_device_is_suggested_on_the_new_one(tracker, clock):
    send(tracker, "bridge/devices", [z2m_device(SENSOR, "Hall"), z2m_device(OTHER, "Porch")])
    send(tracker, "bridge/devices", [z2m_device(OTHER, "Porch")])
    clock.now += 86400
    send(tracker, "bridge/devices", [z2m_device(OTHER, "Porch"), z2m_device(NEW, NEW)])

    suggestions = tracker._suggestions()

    assert [s["reason"] for s in suggestions[NEW]] == ["model_old"]
    assert suggestions[NEW][0]["removed_at"]


def test_not_this_one_stops_the_suggestion(tracker, clock):
    send(tracker, "bridge/devices", [z2m_device(SENSOR, "Hall")])
    offline(tracker, clock, 7200)
    send(tracker, "bridge/devices", [z2m_device(SENSOR, "Hall"), z2m_device(NEW, NEW)])

    assert tracker.dismiss_replacement(SENSOR, NEW)
    assert tracker._suggestions() == {}


def test_stored_device_is_not_suggested(tracker, clock):
    send(tracker, "bridge/devices", [z2m_device(SENSOR, "Hall")])
    tracker.data["devices"][SENSOR]["stored"] = {"since": "2026-01-01T00:00:00+00:00", "group": None}
    offline(tracker, clock, 7200)
    send(tracker, "bridge/devices", [z2m_device(SENSOR, "Hall"), z2m_device(NEW, NEW)])

    assert tracker._suggestions() == {}
