"""Replacing a device: its settings (config exposes) and Zigbee2MQTT options go to the new device."""

from __future__ import annotations

from conftest import SENSOR, send, z2m_device

NEW = "0x00158d0000700001"
OK = {"status": "ok", "data": {}}


def config(prop: str, kind: str = "numeric", access: int = 7, **extra) -> dict:
    return {"type": kind, "property": prop, "name": prop, "access": access, "category": "config", **extra}


SETTINGS = [
    config("occupancy_timeout", value_min=0, value_max=65535),
    config("motion_sensitivity", "enum", values=["low", "medium", "high"]),
    config("led_indicator", "binary", value_on=True, value_off=False),
    config("identify", "enum", access=2, values=["identify"]),
    config("factory_reset", "binary", value_on="ON", value_off="OFF"),
    {"type": "numeric", "property": "illuminance", "access": 5},
]


def device(ieee: str, name: str, exposes: list, options: list | None = None, model: str = "FK-1") -> dict:
    entry = z2m_device(ieee, name)
    entry["definition"] = {**entry["definition"], "model": model, "exposes": exposes, "options": options or []}
    return entry


def requests(tracker, monkeypatch, answer=OK):
    seen, sent = [], []

    def fake(base, path, payload, timeout=30.0):
        seen.append((path, payload))
        return answer

    monkeypatch.setattr(tracker, "request", fake)
    monkeypatch.setattr(tracker, "publish", lambda topic, payload: sent.append((topic, payload)))
    return seen, sent


def test_only_settings_are_remembered(tracker):
    send(tracker, "bridge/devices", [device(SENSOR, "Hall", SETTINGS)])
    send(
        tracker,
        "Hall",
        {"occupancy_timeout": 90, "motion_sensitivity": "high", "illuminance": 12, "led_indicator": False},
    )

    assert tracker.data["devices"][SENSOR]["device_settings"] == {
        "occupancy_timeout": 90,
        "motion_sensitivity": "high",
        "led_indicator": False,
    }
    assert set(tracker.setting_specs[SENSOR]) == {"occupancy_timeout", "motion_sensitivity", "led_indicator"}


def test_options_are_remembered_after_the_device_goes(tracker):
    send(tracker, "bridge/devices", [device(SENSOR, "Hall", SETTINGS)])
    send(
        tracker,
        "bridge/info",
        {"config": {"devices": {SENSOR: {"friendly_name": "Hall", "temperature_calibration": -1.5, "retain": True}}}},
    )
    send(tracker, "bridge/info", {"config": {"devices": {}}})

    assert tracker.data["devices"][SENSOR]["z2m_options"] == {"temperature_calibration": -1.5, "retain": True}


def test_copy_sends_what_the_new_device_takes(tracker, monkeypatch):
    options = [{"type": "numeric", "property": "temperature_calibration", "name": "temperature_calibration"}]
    other = [
        config("occupancy_timeout", value_min=0, value_max=60),
        config("motion_sensitivity", "enum", values=["low", "high"]),
    ]
    send(
        tracker,
        "bridge/devices",
        [device(SENSOR, "Hall", SETTINGS), device(NEW, "0xnew", other, options, model="FK-2")],
    )
    send(tracker, "Hall", {"occupancy_timeout": 90, "motion_sensitivity": "high", "led_indicator": True})
    send(
        tracker,
        "bridge/info",
        {
            "config": {
                "devices": {
                    SENSOR: {
                        "friendly_name": "Hall",
                        "temperature_calibration": -1.5,
                        "retain": True,
                        "illuminance_offset": 3,
                    }
                }
            }
        },
    )
    seen, sent = requests(tracker, monkeypatch)

    result = tracker.copy_settings(SENSOR, NEW)

    assert sent == [(f"zigbee2mqtt/{NEW}/set", {"motion_sensitivity": "high"})]
    assert seen == [("device/options", {"id": NEW, "options": {"temperature_calibration": -1.5, "retain": True}})]
    assert result["ok"]
    # 90 s is past the new model's 60 s limit; it has no LED setting; illuminance_offset isn't one of its options.
    assert sorted(result["left_out"]) == ["illuminance_offset", "led_indicator", "occupancy_timeout"]


def test_failed_options_request_is_reported(tracker, monkeypatch):
    send(tracker, "bridge/devices", [device(SENSOR, "Hall", SETTINGS), device(NEW, "0xnew", SETTINGS)])
    send(tracker, "bridge/info", {"config": {"devices": {SENSOR: {"friendly_name": "Hall", "retain": True}}}})
    requests(tracker, monkeypatch, {"status": "error", "error": "boom"})

    result = tracker.copy_settings(SENSOR, NEW)

    assert not result["ok"] and result["error"]
    assert result["options"] == []


def test_options_from_bridge_info_before_the_device_list_are_kept(tracker):
    send(
        tracker,
        "bridge/info",
        {"config": {"devices": {SENSOR: {"friendly_name": "Hall", "temperature_calibration": 2}}}},
    )
    send(tracker, "bridge/devices", [device(SENSOR, "Hall", SETTINGS)])

    assert tracker.data["devices"][SENSOR]["z2m_options"] == {"temperature_calibration": 2}
