"""The app's options: their defaults, and the validators for the settings the web UI may change.

Imports nothing from main.py: main.py reads these while it builds its state.
"""

from __future__ import annotations

import re

import coordinator_temp
import energy_use
import outbound
import saved_views
import wifi
from battery_library import clean_shop_url
from health import CHECKS, DEFAULT_NOTIFY
from naming import clean_pattern
from ota import parse_window

DEFAULT_OPTIONS = {
    "zigbee2mqtt": True,
    "zha": False,
    "matter": False,
    "wifi": False,
    "wifi_integrations": ["esphome", "shelly"],
    "zwave": False,
    "zwave_dropped_percent": 5,
    "bluetooth": False,
    "hue": False,
    "deconz": False,
    "picked": False,
    "base_topics": ["zigbee2mqtt"],
    "z2m_panels": [],
    "persistent_notifications": True,
    "notify_service": "",
    "alert_actions": True,
    "alert_on_join": True,
    "offline_alert_minutes": 60,
    "critical_offline_minutes": 5,
    "alert_repeat_hours": 24,
    "frozen_alert_hours": 24,
    "stuck_measurement_enabled": True,
    "stuck_battery_voltage": False,
    "stuck_measurement_days": 5,
    "battery_alert_percent": 15,
    "networkmap_hour": 3,
    "networkmap_timeout_minutes": 60,
    "scan_after_change": True,
    "zha_actions": False,
    "zwave_actions": False,
    "ha_entities": True,
    "weekly_summary": True,
    "summary_day": 0,
    "summary_hour": 9,
    "daily_summary": False,
    "alerts_enabled": True,
    "fire_events": True,
    "ha_repairs": True,
    "disabled_checks": [],
    "notify_checks": list(DEFAULT_NOTIFY),
    "wifi_channels": "",
    "chatty_per_hour": 1200,
    "weak_signal_lqi": 30,
    "coordinator_hot_celsius": coordinator_temp.DEFAULT_LIMIT,
    "ota_window": "",
    "ota_min_battery": 30,
    "battery_auto_detect": True,
    "battery_cold_cause": True,
    "odd_battery_drop": 8,
    "battery_confirm_detected": False,
    "quiet_hours": False,
    "learn_rhythm": True,
    "group_silences": True,
    "learn_from_model": True,
    "late_from_history": True,
    "expected_outages": True,
    "storage_auto_resume": True,
    "long_offline_days": 14,
    "problem_history": True,
    "history_fair_share": True,
    "hide_empty_incidents": True,
    "quiet_start": "23:00",
    "quiet_end": "07:00",
    "escalate_enabled": False,
    "escalate_hours": 2,
    "escalate_service": "",
    "escalate_critical_only": True,
    "naming_pattern": "",
    "battery_shop_url": "",
    "retained_autoclear": False,
    "broker_stats": True,
    "impossible_temp_min": -30,
    "impossible_temp_max": 60,
    "humidity_stuck_hours": 6,
    "energy_price": 0,
    "community_ratings_fetch": True,
    "z2m_update_card": True,
    "z2m_update_notify": True,
    "saved_views": [],
    "share_summary": False,
    "other_home_alert": False,
    **outbound.DEFAULTS,
}


CHECK_KEYS = {key for key, _, _, _ in CHECKS}


# Settings the web UI may change, with validators returning the clean value (or raising ValueError).
def _bool(value):
    if isinstance(value, bool):
        return value
    raise ValueError("must be true or false")


def _int(low, high):
    def check(value):
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not low <= int(value) <= high:
            raise ValueError(f"must be a number from {low} to {high}")
        return int(value)

    return check


def _service(value):
    """A notify service, as notify.<name> (a bare name gets notify. added). Nothing else may be called."""
    value = str(value or "").strip()
    if value and "." not in value:
        value = f"notify.{value}"
    if value and not re.fullmatch(r"notify\.[a-z0-9_]+", value):
        raise ValueError("must be a notify service, like notify.mobile_app_phone")
    return value


def _wifi(value):
    parts = [p.strip() for p in str(value or "").replace(";", ",").split(",") if p.strip()]
    if len(parts) > 6 or any(not p.isdigit() or not 1 <= int(p) <= 14 for p in parts):
        raise ValueError("enter 2.4 GHz Wi-Fi channels from 1 to 14, separated by commas")
    return ", ".join(str(int(p)) for p in dict.fromkeys(parts))


def _ota_window(value):
    value = str(value or "").replace(" ", "")
    if value and parse_window(value) is None:
        raise ValueError("enter a time range like 02:00-05:00, or leave it empty")
    return value


def _clock(value):
    value = str(value or "").strip()
    if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", value):
        raise ValueError("enter a time like 23:00")
    return value


def _kinds(value):
    if not isinstance(value, list) or any(item not in CHECK_KEYS for item in value):
        raise ValueError("unknown check")
    return sorted(set(value))


SETTINGS = {
    "alerts_enabled": _bool,
    "persistent_notifications": _bool,
    "fire_events": _bool,
    "ha_repairs": _bool,
    "notify_service": _service,
    "offline_alert_minutes": _int(0, 10080),
    "critical_offline_minutes": _int(0, 1440),
    "alert_repeat_hours": _int(0, 168),
    "frozen_alert_hours": _int(0, 720),
    "stuck_measurement_enabled": _bool,
    "stuck_battery_voltage": _bool,
    "stuck_measurement_days": _int(1, 60),
    "battery_alert_percent": _int(0, 100),
    "networkmap_hour": _int(-1, 23),
    "networkmap_timeout_minutes": _int(5, 240),
    "scan_after_change": _bool,
    "alert_actions": _bool,
    "zha_actions": _bool,
    "zwave_actions": _bool,
    "ha_entities": _bool,
    "weekly_summary": _bool,
    "summary_day": _int(0, 6),
    "summary_hour": _int(0, 23),
    "daily_summary": _bool,
    "wifi_channels": _wifi,
    "chatty_per_hour": _int(60, 36000),
    "weak_signal_lqi": _int(1, 255),
    "coordinator_hot_celsius": _int(coordinator_temp.LIMIT_MIN, coordinator_temp.LIMIT_MAX),
    "disabled_checks": _kinds,
    "notify_checks": _kinds,
    "ota_window": _ota_window,
    "ota_min_battery": _int(0, 100),
    "battery_auto_detect": _bool,
    "battery_cold_cause": _bool,
    "odd_battery_drop": _int(0, 50),
    "battery_confirm_detected": _bool,
    "quiet_hours": _bool,
    "learn_rhythm": _bool,
    "group_silences": _bool,
    "learn_from_model": _bool,
    "late_from_history": _bool,
    "expected_outages": _bool,
    "storage_auto_resume": _bool,
    "long_offline_days": _int(0, 365),
    "problem_history": _bool,
    "history_fair_share": _bool,
    "hide_empty_incidents": _bool,
    "quiet_start": _clock,
    "quiet_end": _clock,
    "escalate_enabled": _bool,
    "escalate_hours": _int(1, 168),
    "escalate_service": _service,
    "escalate_critical_only": _bool,
    "naming_pattern": clean_pattern,
    "battery_shop_url": clean_shop_url,
    "retained_autoclear": _bool,
    "broker_stats": _bool,
    "impossible_temp_min": _int(-100, 100),
    "impossible_temp_max": _int(-100, 100),
    "humidity_stuck_hours": _int(1, 168),
    "energy_price": energy_use.clean_price,
    "community_ratings_fetch": _bool,
    "z2m_update_card": _bool,
    "z2m_update_notify": _bool,
    # Read on every Wi-Fi poll: a change counts from the next one, no restart.
    "wifi_integrations": wifi.clean_domains,
    "zwave_dropped_percent": _int(1, 100),
    # The Devices tab's saved views (saved_views.py): they follow the user to every browser.
    "saved_views": saved_views.clean_views,
    # Other homes (app_homes.py). The homes and the tokens are not settings: they are in files of their own.
    "share_summary": _bool,
    "other_home_alert": _bool,
    # Places alerts are posted to without Home Assistant (outbound.py). Their secrets never go back to the page.
    **outbound.VALIDATORS,
}
