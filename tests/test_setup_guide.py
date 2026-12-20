"""Setup guide: a new install gets it once, an install already in use never does."""

from __future__ import annotations

import json
from datetime import datetime, timezone

import setup_guide

NOW = datetime(2026, 12, 20, 12, 0, tzinfo=timezone.utc).timestamp()
H = 3600
DEFAULTS = {
    "alerts_enabled": True,
    "persistent_notifications": True,
    "notify_service": "",
    "offline_alert_minutes": 60,
    "critical_offline_minutes": 5,
    "quiet_hours": False,
    "escalate_enabled": False,
    "ntfy_enabled": False,
    "weak_signal_lqi": 30,
}


def iso(hours_ago: float) -> str:
    return datetime.fromtimestamp(NOW - hours_ago * H, timezone.utc).isoformat()


def device(hours_ago: float, **extra) -> dict:
    return {"ieee": "0xf00dcafe00000001", "friendly_name": "Sim Smoke Landing", "first_seen": iso(hours_ago), **extra}


def set_up(devices=(), events=(), options=None) -> bool:
    return setup_guide.already_set_up(
        devices, events, options if options is not None else dict(DEFAULTS), DEFAULTS, NOW
    )


def test_empty_install_is_new():
    assert not set_up()


def test_devices_seen_today_are_still_a_new_install():
    assert not set_up([device(0.1), device(23)], [{"time": iso(2), "kind": "joined"}])


def test_a_device_first_seen_over_a_day_ago_means_in_use():
    assert set_up([device(0.1), device(25)])


def test_an_event_over_a_day_ago_means_in_use():
    assert set_up([device(1)], [{"time": iso(1)}, {"time": iso(24 * 30)}])


def test_times_without_a_zone_and_with_z_are_read():
    old = datetime.fromtimestamp(NOW - 48 * H, timezone.utc)
    assert set_up([{"first_seen": old.strftime("%Y-%m-%dT%H:%M:%SZ")}])
    assert set_up([{"first_seen": old.replace(tzinfo=None).isoformat()}])


def test_bad_or_missing_times_are_ignored():
    devices = [{"first_seen": None}, {"first_seen": "soon"}, {"first_seen": 12}, {}, "junk"]
    assert not set_up(devices, [{"time": ""}, {}, None])


def test_a_changed_alert_setting_means_in_use():
    for key, value in (
        ("notify_service", "notify.mobile_app_sim_phone"),
        ("offline_alert_minutes", 30),
        ("alerts_enabled", False),
        ("quiet_hours", True),
        ("ntfy_enabled", True),
    ):
        assert set_up(options={**DEFAULTS, key: value}), key
        assert setup_guide.changed_alert_settings({**DEFAULTS, key: value}, DEFAULTS) == [key]


def test_other_settings_do_not_count():
    # Not an alert setting, and a key the defaults don't know.
    assert not set_up(options={**DEFAULTS, "weak_signal_lqi": 50, "telegram_enabled": True})
    assert setup_guide.changed_alert_settings({"notify_service": "notify.x"}, {}) == []


def test_a_critical_device_means_in_use():
    assert set_up([device(1, critical=True)])
    assert not set_up([device(1, critical=False)])


def test_decide_only_when_nothing_is_stored():
    assert setup_guide.decide(None, fresh=True) is False
    assert setup_guide.decide(None, fresh=False) is True
    # Already decided: a new install left closed for a week still gets its guide, a finished one stays finished.
    assert setup_guide.decide(False, fresh=False) is None
    assert setup_guide.decide(True, fresh=True) is None
    # Anything that isn't true or false was never a decision.
    assert setup_guide.decide("yes", fresh=True) is False


def test_page_data_asks_for_the_guide_only_while_it_is_due(tracker):
    assert "setup_guide" not in json.loads(tracker.snapshot_json())
    tracker.data["setup_done"] = False
    tracker._changed(structural=True)
    assert json.loads(tracker.snapshot_json())["setup_guide"] is True
    tracker.data["setup_done"] = True
    tracker._changed(structural=True)
    assert "setup_guide" not in json.loads(tracker.snapshot_json())


def test_the_answer_survives_a_save_and_load(tracker, make_tracker):
    tracker.data["setup_done"] = False
    tracker._changed(structural=True)
    tracker.save(force=True)
    again = make_tracker()
    again.load()
    assert again.data["setup_done"] is False
