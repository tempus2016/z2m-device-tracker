"""The rules behind the integration's battery sensors and network names (batteries.py is plain
Python, loaded without Home Assistant)."""

from __future__ import annotations

import importlib.util
import sys
import types
from pathlib import Path

import pytest


@pytest.fixture(scope="module")
def batteries():
    root = Path(__file__).parent.parent / "custom_components" / "z2m_tracker"
    pkg = types.ModuleType("z2mt_batt")
    pkg.__path__ = [str(root)]
    sys.modules["z2mt_batt"] = pkg
    spec = importlib.util.spec_from_file_location("z2mt_batt.batteries", root / "batteries.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules["z2mt_batt.batteries"] = module
    spec.loader.exec_module(module)
    yield module
    for name in [n for n in sys.modules if n.startswith("z2mt_batt")]:
        sys.modules.pop(name, None)


def _device(ieee: str, name: str, **extra) -> dict:
    return {"ieee": ieee, "friendly_name": name, "status": "active", "battery_record": {"type": "CR2032"}, **extra}


def _data(*devices: dict) -> dict:
    return {"devices": {d["ieee"]: d for d in devices}}


def test_due_by_estimate_soonest_first(batteries):
    data = _data(
        _device("a", "Sim Door Hall", battery=40, metrics={"battery_estimate_days": 20.4}),
        _device("b", "Sim Motion Landing", battery=30, metrics={"battery_estimate_days": 9.2}),
        _device("c", "Sim Leak Bathroom", battery=80, metrics={"battery_estimate_days": 200}),
    )
    due = batteries.due_within(data, 30, 15)
    assert [(d["name"], d["days"]) for d in due] == [("Sim Motion Landing", 9), ("Sim Door Hall", 20)]


def test_low_battery_is_due_now_without_an_estimate(batteries):
    data = _data(
        _device("a", "Sim Button Desk", battery_low=True),
        _device("b", "Sim Door Back", battery=9),
        _device("c", "Sim Contact Window", battery=64),
    )
    assert [(d["name"], d["days"]) for d in batteries.due_within(data, 30, 15)] == [
        ("Sim Button Desk", 0),
        ("Sim Door Back", 0),
    ]


def test_a_device_limit_overrides_the_alert_percent(batteries):
    data = _data(_device("a", "Sim Door Back", battery=18, limits={"battery_percent": 20}))
    assert len(batteries.due_within(data, 30, 15)) == 1
    assert batteries.due_within(_data(_device("a", "Sim Door Back", battery=18)), 30, 15) == []


def test_removed_frozen_and_mains_devices_are_left_out(batteries):
    data = _data(
        _device("a", "Sim Old", battery=5, status="removed"),
        _device("b", "Sim Frozen", battery=5, frozen=True),
        {"ieee": "c", "friendly_name": "Sim Plug Kitchen", "status": "active", "battery": 5},
    )
    assert batteries.due_within(data, 30, 15) == []


def test_quantity_and_type_come_from_the_battery_record(batteries):
    data = _data(_device("a", "Sim Remote", battery=5, battery_record={"type": "AAA", "quantity": 2}))
    assert batteries.due_within(data, 30, 15)[0] | {} == {
        "ieee": "a",
        "name": "Sim Remote",
        "days": 0,
        "type": "AAA",
        "quantity": 2,
        "rechargeable": False,
    }


def test_rechargeable_flag_comes_from_the_battery_record(batteries):
    data = _data(
        _device("a", "Sim Remote", battery=5, battery_record={"type": "Rechargeable", "rechargeable": True}),
    )
    assert batteries.due_within(data, 30, 15)[0]["rechargeable"] is True


def test_batteries_to_replace_leaves_rechargeable_devices_out(batteries):
    data = _data(
        _device("a", "Sim Toothbrush", battery=5, battery_record={"type": "Rechargeable", "rechargeable": True}),
        _device("b", "Sim Door Hall", battery=40, metrics={"battery_estimate_days": 12}),
    )
    assert [d["name"] for d in batteries.due_within(data, 30, 15)] == ["Sim Toothbrush", "Sim Door Hall"]
    assert [d["name"] for d in batteries.to_replace_within(data, 30, 15)] == ["Sim Door Hall"]


@pytest.mark.parametrize(
    ("topic", "label"),
    [
        ("zigbee2mqtt", "Main"),
        ("zha", "ZHA"),
        ("matter", "Matter"),
        ("wifi", "Wi-Fi"),
        ("zigbee2mqtt_garage", "Garage"),
        ("zigbee2mqtt-upstairs", "Upstairs"),
        ("workshop", "Workshop"),
    ],
)
def test_network_label(batteries, topic, label):
    assert batteries.network_label(topic) == label
