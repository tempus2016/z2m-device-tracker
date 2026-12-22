"""Defaults in /api/settings (settings_defaults.py): the Settings page's "Changed" marks and reset buttons."""

from __future__ import annotations

import ast
import json
from pathlib import Path

import outbound
import settings_defaults

APP = Path(__file__).resolve().parents[1] / "z2m_tracker" / "app"
MAIN = (APP / "main.py").read_text(encoding="utf-8")
OPTIONS = (APP / "app_options.py").read_text(encoding="utf-8")


def _dict_keys(name: str) -> set[str]:
    """The keys of a dict literal assigned at the top of app_options.py, read from the source like main.py."""
    tree = ast.parse(OPTIONS)
    node = next(n.value for n in tree.body if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", None) == name)
    keys = {k.value for k in node.keys if isinstance(k, ast.Constant)}
    spreads = [ast.unparse(v) for k, v in zip(node.keys, node.values, strict=True) if k is None]
    for spread in spreads:
        assert spread in ("outbound.DEFAULTS", "outbound.VALIDATORS"), spread
        keys |= set(outbound.DEFAULTS if spread.endswith("DEFAULTS") else outbound.VALIDATORS)
    return keys


def test_shown_gives_each_setting_its_default():
    defaults = {"frozen_alert_hours": 24, "alerts_enabled": True, "quiet_start": "23:00", "zigbee2mqtt": True}
    shown = settings_defaults.shown(defaults, ["frozen_alert_hours", "alerts_enabled", "quiet_start"])
    assert shown == {"frozen_alert_hours": 24, "alerts_enabled": True, "quiet_start": "23:00"}


def test_shown_leaves_out_what_is_not_a_page_setting():
    # An app option that isn't a setting (the sources) has no reset on the page.
    assert "zigbee2mqtt" not in settings_defaults.shown({"zigbee2mqtt": True, "ha_entities": True}, ["ha_entities"])
    # A setting with no default listed gets none, instead of a made-up one.
    assert settings_defaults.shown({}, ["ha_entities"]) == {}


def test_shown_leaves_out_secrets_and_the_users_own_targets():
    defaults = {
        **outbound.DEFAULTS,
        "notify_service": "",
        "escalate_service": "",
        "wifi_channels": "",
        "saved_views": [],
    }
    shown = settings_defaults.shown(defaults, defaults)
    assert not set(shown) & outbound.SECRETS
    for key in ("notify_service", "escalate_service", "wifi_channels", "saved_views", "ntfy_topic", "telegram_chat_id"):
        assert key not in shown
    assert shown == {
        "webhook_enabled": False,
        "ntfy_enabled": False,
        "ntfy_url": "https://ntfy.sh",
        "telegram_enabled": False,
    }


def test_shown_copies_lists_and_is_json():
    defaults = {"notify_checks": ["offline", "battery_low"], "disabled_checks": []}
    shown = settings_defaults.shown(defaults, defaults)
    shown["notify_checks"].append("joined")
    assert defaults["notify_checks"] == ["offline", "battery_low"]
    assert json.loads(json.dumps(shown)) == shown


def test_every_setting_has_one_default_in_main():
    """One source of truth: every setting the page can save has its default in DEFAULT_OPTIONS."""
    settings, defaults = _dict_keys("SETTINGS"), _dict_keys("DEFAULT_OPTIONS")
    assert sorted(settings - defaults) == []
    # Every setting without a reset is a real setting: a renamed one would be noticed here.
    assert sorted(settings_defaults.NO_DEFAULT - settings) == []


def test_settings_api_sends_the_defaults_from_default_options():
    assert '"defaults": settings_defaults.shown(DEFAULT_OPTIONS, SETTINGS)' in MAIN


def test_the_page_keeps_no_copy_of_the_defaults():
    page = (APP / "www" / "js" / "settings.js").read_text(encoding="utf-8")
    assert "S.defaults" in page
    # The fallbacks the page had before stay; no table of defaults is added next to them.
    assert "DEFAULT_OPTIONS = " not in page and "const DEFAULTS" not in page
