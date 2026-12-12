"""Replacing a device with another model: what the new one does differently, kept per model."""

from __future__ import annotations

from conftest import SENSOR, send, z2m_device

NEW = "0x00158d0000700001"


def device(ieee: str, name: str, model: str, exposes: list) -> dict:
    entry = z2m_device(ieee, name)
    entry["definition"] = {**entry["definition"], "model": model, "exposes": exposes}
    return entry


OLD_EXPOSES = [
    {"type": "binary", "property": "occupancy", "value_on": True, "value_off": False},
    {"type": "numeric", "property": "illuminance", "unit": "lx"},
    {"type": "numeric", "property": "device_temperature", "unit": "°C"},
    {"type": "enum", "property": "motion_sensitivity", "values": ["low", "medium", "high"]},
    {"type": "numeric", "property": "linkquality", "unit": "lqi"},
]
NEW_EXPOSES = [
    {"type": "binary", "property": "occupancy", "value_on": True, "value_off": False},
    {"type": "numeric", "property": "illuminance"},
    {"type": "enum", "property": "motion_sensitivity", "values": ["low", "high"]},
]


def test_check_lists_what_differs(tracker):
    send(
        tracker,
        "bridge/devices",
        [device(SENSOR, "Hall", "OLD-1", OLD_EXPOSES), device(NEW, "0xnew", "NEW-1", NEW_EXPOSES)],
    )

    result = tracker.replace_check(SENSOR, NEW)

    assert result["known"]
    assert result["missing"] == [{"key": "device_temperature"}]
    assert result["units"] == [{"key": "illuminance", "old": "lx", "new": ""}]
    assert result["values"] == [{"key": "motion_sensitivity", "old": ["low", "medium", "high"], "new": ["low", "high"]}]


def test_check_works_after_the_old_device_is_gone(tracker):
    send(
        tracker,
        "bridge/devices",
        [device(SENSOR, "Hall", "OLD-1", OLD_EXPOSES), device(NEW, "0xnew", "NEW-1", NEW_EXPOSES)],
    )
    send(tracker, "bridge/devices", [device(NEW, "0xnew", "NEW-1", NEW_EXPOSES)])

    assert tracker.data["devices"][SENSOR]["status"] != "active"
    assert tracker.replace_check(SENSOR, NEW)["missing"] == [{"key": "device_temperature"}]


def test_same_model_has_nothing_to_report(tracker):
    send(
        tracker,
        "bridge/devices",
        [device(SENSOR, "Hall", "OLD-1", OLD_EXPOSES), device(NEW, "0xnew", "OLD-1", OLD_EXPOSES)],
    )

    assert tracker.replace_check(SENSOR, NEW) == {"known": True, "missing": [], "units": [], "values": []}


def test_unknown_model_is_not_checked(tracker):
    send(tracker, "bridge/devices", [device(SENSOR, "Hall", "OLD-1", []), device(NEW, "0xnew", "NEW-1", NEW_EXPOSES)])

    assert tracker.replace_check(SENSOR, NEW)["known"] is False
