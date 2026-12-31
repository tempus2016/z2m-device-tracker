"""A device offline for weeks: Health asks what became of it, and can take it out of Zigbee2MQTT."""

from __future__ import annotations

import pytest
from conftest import PLUG, SENSOR, send, z2m_device


@pytest.fixture
def gone(tracker, clock, monkeypatch):
    """A plug last heard 15 days ago, next to a sensor that is fine, and the requests sent to Zigbee2MQTT."""
    send(tracker, "bridge/devices", [z2m_device(PLUG, "Sim plug", "Router"), z2m_device(SENSOR, "Sim sensor")])
    send(tracker, "Sim plug", {"power": 5, "linkquality": 120})
    send(tracker, "Sim plug/availability", {"state": "offline"})
    clock.advance(days=15)
    send(tracker, "Sim sensor", {"temperature": 20, "linkquality": 120})
    send(tracker, "Sim sensor/availability", {"state": "online"})
    sent = []

    def fake(base, path, payload, timeout=30.0):
        sent.append((path, payload))
        return {"status": "ok", "data": {}}

    monkeypatch.setattr(tracker, "request", fake)
    return tracker, sent


def offline(tracker) -> dict:
    issues, _ = tracker.evaluate_health()
    return next(i for i in issues if i["ieee"] == PLUG and i["kind"] == "offline")


def test_the_row_says_how_long_after_two_weeks(gone):
    tracker, _sent = gone
    assert offline(tracker)["long_days"] == 15


@pytest.mark.parametrize("limit", [0, 16])
def test_never_with_zero_and_not_before_the_limit(gone, limit):
    tracker, _sent = gone
    tracker.options["long_offline_days"] = limit
    assert "long_days" not in offline(tracker)
    assert not tracker.remove_long_offline(PLUG)["ok"]


def test_remove_takes_it_out_of_zigbee2mqtt_and_keeps_the_history(gone):
    tracker, sent = gone
    offline(tracker)
    assert tracker.remove_long_offline(PLUG) == {"ok": True, "error": None}
    assert sent == [("device/remove", {"id": PLUG, "force": True})]
    assert PLUG in tracker.data["devices"]


def test_a_device_that_is_back_is_never_removed(gone):
    tracker, sent = gone
    offline(tracker)
    # Heard again after Health was drawn: the page still has the button, the app says no.
    send(tracker, "Sim plug", {"power": 5, "linkquality": 120})
    assert not tracker.remove_long_offline(PLUG)["ok"]
    assert not tracker.remove_long_offline(SENSOR)["ok"]
    assert not tracker.remove_long_offline("0xdead")["ok"]
    assert sent == []


def test_other_networks_are_refused(gone):
    tracker, sent = gone
    offline(tracker)
    tracker.data["devices"][PLUG]["instance"] = "zha"
    assert not tracker.remove_long_offline(PLUG)["ok"]
    assert sent == []
