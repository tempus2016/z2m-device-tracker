"""The settings file read at start (settings_file.py: managed, overlay, unmanaged, managed_status, refused)."""

from __future__ import annotations

import json

import outbound
import settings_file


def _int(low, high):
    def check(value):
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not low <= int(value) <= high:
            raise ValueError(f"must be a number from {low} to {high}")
        return int(value)

    return check


def _bool(value):
    if not isinstance(value, bool):
        raise ValueError("must be true or false")
    return value


def _kinds(value):
    if not isinstance(value, list) or any(item not in ("offline", "joined") for item in value):
        raise ValueError("unknown check")
    return sorted(set(value))


# A few of main.SETTINGS (main.py can't be imported in tests), with the real outbound validators.
VALIDATORS = {
    "weak_signal_lqi": _int(1, 255),
    "offline_alert_minutes": _int(0, 10080),
    "impossible_temp_min": _int(-100, 100),
    "impossible_temp_max": _int(-100, 100),
    "alerts_enabled": _bool,
    "notify_checks": _kinds,
    **outbound.VALIDATORS,
}
SAVED = {
    "weak_signal_lqi": 40,
    "offline_alert_minutes": 60,
    "impossible_temp_min": -30,
    "impossible_temp_max": 60,
    "alerts_enabled": True,
    "notify_checks": ["offline"],
    "alert_on_join": False,
    "ntfy_token": "",
    "mqtt_user": "sim-user",
}
SIM_TOKEN = "tk_sim0000000000000000000000000"
SHOWN = "/config/shepherd/settings.json"


def _file(**parts):
    return {"format": settings_file.FORMAT, "version": 1, **parts}


def _reasons(result):
    return {entry["key"]: entry["reason"] for entry in result["rejected"]}


def test_valid_keys_apply_and_any_subset_is_enough():
    result = settings_file.managed(_file(settings={"weak_signal_lqi": 55}), VALIDATORS, SAVED)
    assert result == {"error": None, "values": {"weak_signal_lqi": 55}, "rejected": [], "skipped": []}


def test_an_export_loads_as_it_is():
    exported = settings_file.build(SAVED, VALIDATORS, {}, "2026-12-20T10:00:00+00:00", "0.0.0")
    result = settings_file.managed(json.loads(json.dumps(exported)), VALIDATORS, SAVED)
    assert result["error"] is None and result["rejected"] == []
    assert result["values"]["weak_signal_lqi"] == 40 and result["values"]["notify_checks"] == ["offline"]
    # An export never holds a secret, so none becomes managed by loading one.
    assert "ntfy_token" not in result["values"]


def test_unknown_keys_and_wrong_types_are_rejected_with_the_reason_and_the_rest_applies():
    payload = _file(
        settings={
            "weak_signal_lqi": "strong",
            "offline_alert_minutes": 99999,
            "alerts_enabled": "yes",
            "made_up_setting": 1,
            "mqtt_user": "sim-other",
            "mqtt_password": "sim-not-applied",
            "impossible_temp_max": 50,
        },
        routes={"ntfy_enabled": True},
    )
    result = settings_file.managed(payload, VALIDATORS, SAVED)
    assert result["values"] == {"impossible_temp_max": 50, "ntfy_enabled": True}
    assert _reasons(result) == {
        "weak_signal_lqi": "must be a number from 1 to 255",
        "offline_alert_minutes": "must be a number from 0 to 10080",
        "alerts_enabled": "must be true or false",
        "made_up_setting": settings_file.NOT_A_SETTING,
        "mqtt_user": settings_file.APP_OPTION,
        "mqtt_password": settings_file.APP_OPTION,
    }
    assert "sim-not-applied" not in json.dumps(result)


def test_a_secret_is_applied_from_either_section_and_never_reported():
    for section in ("settings", "routes"):
        result = settings_file.managed(_file(**{section: {"ntfy_token": SIM_TOKEN}}), VALIDATORS, SAVED)
        assert result["values"] == {"ntfy_token": SIM_TOKEN}
        status = settings_file.managed_status(SHOWN, True, result)
        assert status["keys"] == ["ntfy_token"] and status["count"] == 1
        assert SIM_TOKEN not in json.dumps(status)


def test_a_rejected_secret_never_shows_its_value():
    bad = "http://sim.invalid/not a webhook " + "x" * 600
    result = settings_file.managed(
        _file(routes={"webhook_url": bad, "telegram_token": "sim-bad-token"}), VALIDATORS, {}
    )
    assert result["values"] == {}
    assert set(_reasons(result)) == {"webhook_url", "telegram_token"}
    text = json.dumps(settings_file.managed_status(SHOWN, True, result))
    assert "sim-bad-token" not in text and "not a webhook" not in text

    def echo(value):
        raise ValueError(f"{value} is wrong")

    result = settings_file.managed(_file(settings={"sim_token": "sim-echoed"}), {"sim_token": echo}, {})
    assert result["rejected"] == [{"key": "sim_token", "reason": settings_file.BAD_SECRET}]


def test_temperature_range_is_checked_against_the_saved_other_end():
    result = settings_file.managed(_file(settings={"impossible_temp_min": 70}), VALIDATORS, SAVED)
    assert result["values"] == {}
    assert _reasons(result) == {"impossible_temp_min": "the lowest temperature must be below the highest"}
    both = settings_file.managed(
        _file(settings={"impossible_temp_min": 70, "impossible_temp_max": 90}), VALIDATORS, SAVED
    )
    assert both["values"] == {"impossible_temp_min": 70, "impossible_temp_max": 90} and both["rejected"] == []


def test_a_file_that_is_not_a_settings_file_applies_nothing():
    for payload in ([], "text", {"settings": {"weak_signal_lqi": 55}}, _file(version=99), _file(devices="text")):
        result = settings_file.managed(payload, VALIDATORS, SAVED)
        assert result["error"] and result["values"] == {} and result["rejected"] == []
    status = settings_file.managed_status(SHOWN, True, settings_file.managed({}, VALIDATORS, SAVED))
    assert status["error"] == "This isn't a Shepherd settings file" and status["count"] == 0


def test_a_section_of_the_wrong_type_is_rejected_and_device_parts_are_named_as_skipped():
    payload = _file(
        settings=[1, 2],
        routes={"ntfy_enabled": False},
        devices={"0xf00dcafe00000001": {"note": "Sim Plug Hall"}},
        battery={"stock": {"CR2032": 4}},
    )
    result = settings_file.managed(payload, VALIDATORS, SAVED)
    assert result["values"] == {"ntfy_enabled": False}
    assert result["rejected"] == [{"key": "settings", "reason": "must be an object"}]
    assert result["skipped"] == ["devices", "battery"]


def test_overlay_merges_and_remembers_what_was_saved():
    values = {
        "weak_signal_lqi": 55,
        "ntfy_token": SIM_TOKEN,
        "ntfy_topic": "sim-topic",
        "notify_checks": ["joined", "offline"],
    }
    merged, before = settings_file.overlay(SAVED, values)
    assert merged["weak_signal_lqi"] == 55 and merged["ntfy_token"] == SIM_TOKEN
    assert merged["offline_alert_minutes"] == 60 and merged["mqtt_user"] == "sim-user"
    # The old alert_on_join option follows the file's alert list, as /api/settings does.
    assert merged["alert_on_join"] is True
    assert before == {"weak_signal_lqi": 40, "ntfy_token": "", "notify_checks": ["offline"], "alert_on_join": False}
    assert SAVED["weak_signal_lqi"] == 40 and "ntfy_topic" not in SAVED


def test_saving_never_copies_the_file_into_the_saved_options():
    values = {"weak_signal_lqi": 55, "ntfy_token": SIM_TOKEN, "ntfy_topic": "sim-topic", "notify_checks": ["joined"]}
    merged, before = settings_file.overlay(SAVED, values)
    merged["offline_alert_minutes"] = 90  # a setting the file doesn't hold, changed on the page
    saved = settings_file.unmanaged(merged, before, settings_file.shadowed_keys(values))
    assert saved == {**SAVED, "offline_alert_minutes": 90}
    assert SIM_TOKEN not in json.dumps(saved)
    # With no file nothing is held back.
    assert settings_file.unmanaged(merged, {}, frozenset()) == merged


def test_status_counts_and_caps_the_ignored_list():
    assert settings_file.managed_status(SHOWN, False) == {
        "path": SHOWN,
        "found": False,
        "keys": [],
        "count": 0,
        "error": None,
        "rejected": [],
        "rejected_count": 0,
        "skipped": [],
    }
    many = settings_file.managed(_file(settings={f"sim_unknown_{n}": n for n in range(30)}), VALIDATORS, SAVED)
    status = settings_file.managed_status(SHOWN, True, many)
    assert status["rejected_count"] == 30 and len(status["rejected"]) == settings_file.MAX_REJECTED
    unreadable = settings_file.managed_status(SHOWN, True, read_error="The file isn't valid JSON (line 2, column 1)")
    assert (
        unreadable["found"] and unreadable["error"].startswith("The file isn't valid JSON") and unreadable["keys"] == []
    )


def test_refused_names_the_managed_settings_and_the_file():
    keys = ["ntfy_token", "weak_signal_lqi"]
    assert settings_file.refused({"offline_alert_minutes": 5}, keys) == []
    assert settings_file.refused({"weak_signal_lqi": 9, "offline_alert_minutes": 5}, keys) == ["weak_signal_lqi"]
    assert settings_file.refused(None, keys) == []
    assert settings_file.refusal(["weak_signal_lqi"], SHOWN) == (
        f"weak_signal_lqi is set in {SHOWN}. Change the file, then restart Shepherd."
    )
    assert settings_file.refusal(keys, SHOWN).startswith("ntfy_token and weak_signal_lqi are set in ")


def test_where_the_file_is():
    assert settings_file.managed_path(False, "/data", "/homeassistant", {}) == (
        "/homeassistant/shepherd/settings.json",
        SHOWN,
    )
    assert settings_file.managed_path(True, "/data", "/homeassistant", {}) == (
        "/data/settings.json",
        "/data/settings.json",
    )
    env = {"SHEPHERD_SETTINGS_FILE": " /sim/shepherd.json "}
    assert settings_file.managed_path(True, "/data", "/homeassistant", env) == (
        "/sim/shepherd.json",
        "/sim/shepherd.json",
    )
    # The variable is for the Docker image: the Home Assistant app always reads its own place.
    assert settings_file.managed_path(False, "/data", "/homeassistant", env)[1] == SHOWN


def test_reading_the_file_never_raises_and_never_writes(tmp_path):
    assert settings_file.read_managed(str(tmp_path / "none.json")) == (None, None)
    assert settings_file.read_managed(str(tmp_path / "none" / "settings.json")) == (None, None)
    good = tmp_path / "settings.json"
    good.write_text("﻿" + json.dumps(_file(settings={"weak_signal_lqi": 55})), encoding="utf-8")
    stamp = good.stat().st_mtime_ns
    payload, error = settings_file.read_managed(str(good))
    assert error is None and payload["settings"] == {"weak_signal_lqi": 55}
    assert good.stat().st_mtime_ns == stamp and sorted(p.name for p in tmp_path.iterdir()) == ["settings.json"]
    broken = tmp_path / "broken.json"
    broken.write_text(
        '{"format": "shepherd-settings",\n "settings": {"ntfy_token": "' + SIM_TOKEN + "\n", encoding="utf-8"
    )
    payload, error = settings_file.read_managed(str(broken))
    assert payload is None and error.startswith("The file isn't valid JSON") and SIM_TOKEN not in error
    big = tmp_path / "big.json"
    big.write_bytes(b" " * (settings_file.MAX_BYTES + 1))
    assert settings_file.read_managed(str(big)) == (None, "The file is too large (1 MB at most)")
    assert settings_file.read_managed(str(tmp_path))[1].startswith("The file can't be read")
