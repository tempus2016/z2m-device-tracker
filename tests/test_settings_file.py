"""Settings only export and import (settings_file.py + Tracker.settings_export / apply_settings_file)."""

from __future__ import annotations

import json
from pathlib import Path

import outbound
import settings_file
from conftest import send, z2m_device

ROOT = Path(__file__).resolve().parent.parent
SIM_A = "0xf00dcafe00000001"
SIM_B = "0xf00dcafe00000002"
SIM_GONE = "0xf00dcafe000000ff"


def _int(low, high):
    def check(value):
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not low <= int(value) <= high:
            raise ValueError(f"must be a number from {low} to {high}")
        return int(value)

    return check


# A few of main.SETTINGS (main.py can't be imported in tests): thresholds, a route and outbound places.
VALIDATORS = {
    "weak_signal_lqi": _int(1, 255),
    "offline_alert_minutes": _int(0, 10080),
    "alerts_enabled": outbound.clean_bool,
    "notify_service": lambda v: str(v or ""),
    **outbound.VALIDATORS,
}

OPTIONS = {
    "weak_signal_lqi": 30,
    "offline_alert_minutes": 60,
    "alerts_enabled": True,
    "notify_service": "notify.mobile_app_sim",
    "webhook_enabled": True,
    "webhook_url": "https://discord.example/api/webhooks/123/secretpart",
    "webhook_secret": "hush-webhook",
    "ntfy_enabled": True,
    "ntfy_url": "https://ntfy.sh",
    "ntfy_topic": "sim-topic",
    "ntfy_token": "tk_secret_ntfy",
    "telegram_enabled": False,
    "telegram_chat_id": "",
    "telegram_token": "123:secret-bot",
    "mqtt_host": "core-mosquitto",
    "mqtt_user": "sim",
    "mqtt_password": "hush-mqtt",
    "metrics_token": "hush-metrics",
    "base_topics": ["zigbee2mqtt"],
}


def _setup(tracker) -> None:
    send(tracker, "bridge/devices", [z2m_device(SIM_A, "Sim Sensor A"), z2m_device(SIM_B, "Sim Sensor B")])
    tracker.set_limits(SIM_A, {"battery_percent": 25, "weak_lqi": 40})
    tracker.set_battery_info(SIM_A, {"type": "CR2032", "quantity": 1, "installed": "2026-03-01"})
    tracker.set_note(SIM_A, "Behind the sofa")
    tracker.set_asset(SIM_A, {"purchase_date": "2025-12-01", "price": "12.50", "warranty_until": "2027-12-01"})
    tracker.set_critical(SIM_A, True)
    tracker.set_battery_stock("CR2032", count=6)
    tracker.add_brand("Simcell")
    tracker.set_battery_prices({"CR2032": 0.8})


def _export(tracker, options=OPTIONS) -> dict:
    content = settings_file.build(options, VALIDATORS, tracker.settings_export(), "2026-12-10T10:00:00+00:00", "9.9.9")
    # Through JSON, as the browser sends it back.
    return json.loads(json.dumps(content))


def _import(tracker, content: dict, groups: set[str], options=None) -> dict:
    planned = settings_file.plan(content, VALIDATORS, set(tracker.data["devices"]), options or {})
    assert planned["ok"], planned
    return planned, tracker.apply_settings_file(planned, groups)


def _wipe(tracker) -> None:
    for ieee in (SIM_A, SIM_B):
        tracker.set_limits(ieee, {"battery_percent": None, "weak_lqi": None})
        tracker.set_battery_info(ieee, {})
        tracker.set_note(ieee, "")
        tracker.set_asset(ieee, {})
        tracker.set_critical(ieee, False)
    tracker.data["battery_stock"] = {}
    tracker.data["battery_brand_list"] = []
    tracker.data["battery_prices"] = {}


def test_round_trip(tracker):
    _setup(tracker)
    content = _export(tracker)
    assert content["format"] == "shepherd-settings" and content["version"] == 1
    assert "history" not in content and "floorplan_images" not in content
    assert set(content["devices"]) == {SIM_A}
    _wipe(tracker)

    planned, counts = _import(tracker, content, set(settings_file.GROUPS))
    record = tracker.data["devices"][SIM_A]
    assert record["limits"] == {"battery_percent": 25, "weak_lqi": 40}
    assert record["battery_info"]["type"] == "CR2032" and record["battery_info"]["installed"] == "2026-03-01"
    assert record["note"] == "Behind the sofa"
    assert record["asset"]["price"] == "12.50"
    assert record["critical"] is True
    assert tracker.data["battery_stock"] == {"CR2032": 6}
    assert "Simcell" in tracker.data["battery_brand_list"]
    assert tracker.data["battery_prices"] == {"CR2032": 0.8}
    assert planned["settings"] == {"weak_signal_lqi": 30, "offline_alert_minutes": 60, "alerts_enabled": True}
    assert planned["routes"]["notify_service"] == "notify.mobile_app_sim"
    assert planned["routes"]["ntfy_topic"] == "sim-topic"
    assert counts == {"limits": 1, "battery": 1, "details": 1, "goals": 0, "picks": 0}
    # A device on this network but not in the file is left alone.
    assert "limits" not in tracker.data["devices"][SIM_B]


def test_secrets_never_exported(tracker):
    _setup(tracker)
    text = json.dumps(_export(tracker))
    for secret in ("hush-webhook", "secretpart", "tk_secret_ntfy", "secret-bot", "hush-mqtt", "hush-metrics"):
        assert secret not in text
    content = _export(tracker)
    for section in ("settings", "routes", "reference"):
        assert not any(settings_file.is_secret(k) for k in content[section])
    assert "webhook_url" not in content["routes"]
    # App options are listed for reference, and an import never applies them.
    assert content["reference"]["mqtt_user"] == "sim"
    planned = settings_file.plan(content, VALIDATORS, set(), {})
    assert "mqtt_user" not in planned["settings"] and "mqtt_user" not in planned["routes"]


def test_secrets_in_a_file_are_not_imported(tracker):
    _setup(tracker)
    content = _export(tracker)
    content["routes"]["webhook_url"] = "https://evil.example/hook"
    content["routes"]["ntfy_token"] = "tk_planted"
    planned = settings_file.plan(content, VALIDATORS, set(tracker.data["devices"]), {})
    assert "webhook_url" not in planned["routes"] and "ntfy_token" not in planned["routes"]


def test_unknown_devices_skipped(tracker):
    _setup(tracker)
    content = _export(tracker)
    content["devices"][SIM_GONE] = {"name": "Sim Gone", "note": "Not here", "limits": {"weak_lqi": 50}}
    planned, counts = _import(tracker, content, {"limits", "details"})
    assert planned["unknown"] == 1
    assert SIM_GONE not in tracker.data["devices"]
    assert settings_file.preview(planned)["unknown"] == 1


def test_invalid_values_rejected(tracker):
    _setup(tracker)
    content = _export(tracker)
    content["settings"]["weak_signal_lqi"] = 999
    content["devices"][SIM_A]["limits"] = {"battery_percent": 250}
    content["devices"][SIM_A]["battery"] = {"type": "x" * 100}
    content["battery"]["stock"] = {"CR2032": -3}
    content["devices"][SIM_A]["critical"] = "yes"
    planned = settings_file.plan(content, VALIDATORS, set(tracker.data["devices"]), {})
    assert planned["ok"]
    assert set(planned["errors"]) == {"settings", "limits", "battery", "details"}
    assert "weak_signal_lqi" not in planned["settings"]
    # Infinity (Python's json reads it) is an error, not a crash.
    content["settings"]["weak_signal_lqi"] = float("inf")
    planned = settings_file.plan(content, VALIDATORS, set(tracker.data["devices"]), {})
    assert any("weak_signal_lqi" in e for e in planned["errors"]["settings"])


def test_wrong_format_and_version(tracker):
    assert settings_file.plan({"format": "z2m-tracker-backup"}, VALIDATORS, set(), {})["error"].startswith("This isn't")
    newer = settings_file.plan({"format": "shepherd-settings", "version": 2}, VALIDATORS, set(), {})
    assert not newer["ok"] and "newer Shepherd" in newer["error"]
    bad = settings_file.plan({"format": "shepherd-settings", "version": "1"}, VALIDATORS, set(), {})
    assert not bad["ok"]
    broken = settings_file.plan(
        {"format": "shepherd-settings", "version": 1, "devices": {"not-an-ieee": {}}}, VALIDATORS, set(), {}
    )
    assert not broken["ok"]


def test_unticked_groups_untouched(tracker):
    _setup(tracker)
    content = _export(tracker)
    tracker.set_limits(SIM_A, {"battery_percent": 10, "weak_lqi": None})
    tracker.set_note(SIM_A, "Changed since")
    tracker.set_battery_stock("CR2032", count=2)
    tracker.set_battery_info(SIM_A, {"type": "AAA", "quantity": 2})

    _, counts = _import(tracker, content, {"limits"})
    record = tracker.data["devices"][SIM_A]
    assert record["limits"] == {"battery_percent": 25, "weak_lqi": 40}
    assert record["note"] == "Changed since"
    assert record["battery_info"]["type"] == "AAA"
    assert tracker.data["battery_stock"] == {"CR2032": 2}
    assert counts == {"limits": 1, "battery": 0, "details": 0, "goals": 0}


def test_preview_counts_and_defaults(tracker):
    _setup(tracker)
    content = _export(tracker)
    planned = settings_file.plan(content, VALIDATORS, set(tracker.data["devices"]), {**OPTIONS, "weak_signal_lqi": 50})
    shown = settings_file.preview(planned)
    assert shown["counts"]["settings_changed"] == 1
    assert shown["counts"]["limits"] == 1 and shown["counts"]["stock"] == 1
    assert shown["places"] == ["Home Assistant", "webhook", "ntfy"]
    assert "routes" not in shown["default_groups"]
    # The preview carries counts, not the values.
    assert "settings" not in shown and "devices" not in shown


def test_main_wires_routes_and_validators():
    source = (ROOT / "z2m_tracker/app/routes_settings.py").read_text(encoding="utf-8")
    assert '@post("/api/settings_file/preview")' in source
    assert '@post("/api/settings_file/import")' in source
    assert "settings_file.plan(payload, SETTINGS, known, options)" in source
    # Settings go through apply_settings, the /api/settings path.
    assert "applied = apply_settings(changes)" in source
