"""A device paired again gets its online state back, though Zigbee2MQTT doesn't publish it a second time."""

from __future__ import annotations

import pytest
from conftest import PLUG, SENSOR, send, z2m_device

INFO = {"version": "2.7.1", "config": {"availability": {"enabled": True}}}


@pytest.fixture
def paired_again(make_tracker):
    def run(info: dict = INFO):
        tracker = make_tracker()
        plug, sensor = z2m_device(PLUG, "Freezer plug", "Router"), z2m_device(SENSOR, "Hall sensor")
        send(tracker, "bridge/info", info)
        send(tracker, "bridge/devices", [plug, sensor])
        send(tracker, "Freezer plug/availability", {"state": "online"})
        send(tracker, "bridge/devices", [sensor])
        send(tracker, "bridge/devices", [plug, sensor])
        record = tracker.data["devices"][PLUG]
        assert record["status"] == "active" and record["availability"] is None
        return tracker, record

    return run


def test_a_message_brings_the_state_back(paired_again, clock):
    tracker, record = paired_again()
    clock.advance(minutes=2)
    send(tracker, "Freezer plug", {"power": 54, "linkquality": 180})
    assert record["availability"] == "online"
    assert record["availability_since"] == clock.iso()
    # From here Zigbee2MQTT's own word counts, as always.
    send(tracker, "Freezer plug/availability", {"state": "offline"})
    assert record["availability"] == "offline"


def test_a_replayed_state_proves_nothing(paired_again):
    tracker, record = paired_again()
    tracker.handle_message("zigbee2mqtt", "zigbee2mqtt/Freezer plug", b'{"power": 54}', retained=True)
    assert record["availability"] is None


def test_stays_unknown_where_availability_is_off(paired_again):
    tracker, record = paired_again({"version": "2.7.1", "config": {"availability": {"enabled": False}}})
    send(tracker, "Freezer plug", {"power": 54})
    assert record["availability"] is None
