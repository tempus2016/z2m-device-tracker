"""Identify: a Zigbee2MQTT device that exposes identify is asked over MQTT; any other device with an Identify
button in Home Assistant (ZHA, Matter) gets that button pressed."""

from __future__ import annotations

import pytest
from conftest import PLUG, SENSOR, coordinator, send, z2m_device
from ha import HomeAssistant

IDENTIFY = {"type": "enum", "name": "identify", "property": "identify", "access": 2, "values": ["identify"]}


def lamp(*exposes):
    device = z2m_device(PLUG, "Lamp", "Router")
    device["definition"]["exposes"] = [{"property": "state"}, *exposes]
    return device


def test_z2m_device_that_exposes_identify_is_asked_over_mqtt(tracker):
    sent = []
    tracker.publish = lambda topic, payload: sent.append((topic, payload))
    send(tracker, "bridge/devices", [coordinator(), lamp(IDENTIFY), z2m_device(SENSOR, "Sensor")])
    with tracker.lock:
        assert tracker.identify_route(tracker.data["devices"][PLUG]) == "z2m"
        assert tracker.identify_route(tracker.data["devices"][SENSOR]) is None
    assert tracker.identify(PLUG) == {"ok": True, "error": None}
    assert sent[-1] == ("zigbee2mqtt/Lamp/set", {"identify": "identify"})
    assert tracker.identify(SENSOR)["refused"] is True


def test_device_with_a_home_assistant_identify_button(tracker):
    send(tracker, "bridge/devices", [coordinator(), lamp()])
    tracker.ha_identify = {PLUG: "button.lamp_identify"}
    with tracker.lock:
        assert tracker.identify_route(tracker.data["devices"][PLUG]) == "ha"
    # Only MQTT identify goes through the tracker; the button press is main.py's.
    assert tracker.identify(PLUG)["refused"] is True


def test_removed_device_cannot_identify(tracker):
    send(tracker, "bridge/devices", [coordinator(), lamp(IDENTIFY)])
    send(tracker, "bridge/devices", [coordinator()])
    with tracker.lock:
        assert tracker.identify_route(tracker.data["devices"][PLUG]) is None


@pytest.fixture
def home(tmp_path) -> HomeAssistant:
    h = HomeAssistant(str(tmp_path))
    h.token = "token"
    return h


ZHA_DEVICE = {
    "id": "dev-zha",
    "identifiers": [["zha", "aa:bb:cc:00:00:00:00:03"]],
    "connections": [["zigbee", "aa:bb:cc:00:00:00:00:03"]],
    "area_id": None,
    "name": "Bulb",
}


def test_refresh_finds_identify_buttons(home):
    home.stack = "zha"
    entities = [
        {"entity_id": "button.bulb_identify", "device_id": "dev-zha", "original_device_class": "identify"},
        {"entity_id": "button.bulb_restart", "device_id": "dev-zha", "original_device_class": "restart"},
        {"entity_id": "sensor.bulb_identify", "device_id": "dev-zha", "original_device_class": None},
    ]
    home._ws_call = lambda messages: [[ZHA_DEVICE], [], entities]
    home.refresh()
    assert home.identify == {"0xaabbcc0000000003": "button.bulb_identify"}


def test_refresh_skips_disabled_buttons_and_reads_names_without_a_class(home):
    home.stack = "zha"
    entities = [
        {"entity_id": "button.bulb_identify", "device_id": "dev-zha", "disabled_by": "user"},
        {"entity_id": "button.bulb_2_identify", "device_id": "dev-zha"},
    ]
    home._ws_call = lambda messages: [[ZHA_DEVICE], [], entities]
    home.refresh()
    assert home.identify == {"0xaabbcc0000000003": "button.bulb_2_identify"}


def test_press_button_calls_the_service(home):
    sent = []
    home._ws_call = lambda messages: sent.extend(messages) or [None]
    home.press_button("button.bulb_identify")
    assert sent == [
        {
            "type": "call_service",
            "domain": "button",
            "service": "press",
            "target": {"entity_id": "button.bulb_identify"},
        }
    ]
