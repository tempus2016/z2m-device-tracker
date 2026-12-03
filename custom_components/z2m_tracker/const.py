"""Constants for Shepherd, and the pure rules for what goes into Repairs (no HA imports)."""

from __future__ import annotations

import re

DOMAIN = "z2m_tracker"
VERSION = "2.7.1"

CONF_APP_URL = "app_url"
# The app's API token, entered by hand when there is no Supervisor to hand it over (plain Docker).
CONF_TOKEN = "token"
CONF_REPAIRS = "repairs"
# Off: no calendar or to-do entities, so Home Assistant adds no Calendar or To-do sidebar panel for them.
CONF_CALENDAR_TODO = "calendar_todo"
DEFAULT_APP_URL = "http://local-z2m-tracker:8099"
APP_SLUG_SUFFIX = "z2m_tracker"
APP_PORT = 8099
# Supervisor discovery service the app announces itself with (address and API token).
DISCOVERY_SERVICE = "z2m_tracker"

SIGNAL_UPDATED = f"{DOMAIN}_updated"

URL_BASE = "/z2m_tracker"
CARD_FILE = "z2m-tracker-card.js"
CARDS_FILE = "z2m-tracker-cards.js"
I18N_FILE = "z2m-tracker-i18n.js"

# What the dashboard cards read from a device record. The rest (history, readings, routing, notes)
# stays in the app: a card that gets the whole record downloads far more than it draws.
CARD_FIELDS = (
    "ieee",
    "instance",
    "friendly_name",
    "names",
    "ha_name",
    "area",
    "type",
    "status",
    "availability",
    "battery",
    "battery_low",
    "battery_record",
    "limits",
    "issues",
    "rssi",
    "rssi_summary",
    "reboots_week",
)

STATUS_ACTIVE = "active"
STATUS_REMOVED = "removed"


def serious_repair(issue: dict) -> str | None:
    """The Repairs translation key for a serious problem (a critical device offline, a Zigbee2MQTT
    network offline, a coordinator backup problem), or None for any other issue."""
    kind = issue.get("kind")
    if kind == "offline" and issue.get("critical"):
        return "critical_offline"
    if kind == "network_offline" and issue.get("expected"):
        # It goes offline at this time most days and comes back: listed in the app, not a repair.
        return None
    if kind in ("network_offline", "coordinator_backup"):
        return str(kind)
    return None


def repairs_on(options: dict) -> bool:
    """False while the app's alerts or its "Show problems in HA Repairs" switch are off."""
    return options.get("alerts_enabled") is not False and options.get("ha_repairs") is not False


def repairs_wanted(issues: list[dict], options: dict, limit: int) -> dict[str, dict]:
    """The app's issues to show in Repairs, by issue ID: warnings, checks set to notify and the
    serious problems. Serious ones come first, so a flood of other issues can't push them out.
    A device behind an offline router (or folded into another device's issue) is covered by that issue."""
    notify = set(options.get("notify_checks") or []) - set(options.get("disabled_checks") or [])
    keys = {str(issue.get("key", "")) for issue in issues}
    wanted: dict[str, dict] = {}
    for issue in sorted(issues, key=lambda issue: serious_repair(issue) is None):
        if issue.get("behind") and f"offline:{issue['behind']}" in keys:
            continue
        if len(wanted) >= limit:
            # A flood of (possibly spoofed) devices must not bury real problems in Settings > Repairs.
            break
        if serious_repair(issue) or issue.get("severity") == "warning" or issue.get("kind") in notify:
            wanted["issue_" + re.sub(r"[^a-z0-9_]+", "_", str(issue.get("key", "")).lower())] = issue
    return wanted


def card_device(record: dict) -> dict:
    """A device record cut down to what the dashboard cards draw."""
    item = {key: record[key] for key in CARD_FIELDS if key in record}
    estimate = (record.get("metrics") or {}).get("battery_estimate_days")
    if estimate is not None:
        item["metrics"] = {"battery_estimate_days": estimate}
    return item


def view_changes(old: dict, new: dict) -> dict | None:
    """What an open card needs to turn the data it has (`old`) into `new`: the devices that are new
    or different, the ones that are gone, and the other parts that changed. None when nothing did."""
    before = {device["ieee"]: device for device in old.get("devices") or []}
    after = {device["ieee"]: device for device in new.get("devices") or []}
    devices = [device for ieee, device in after.items() if before.get(ieee) != device]
    removed = [ieee for ieee in before if ieee not in after]
    rest = {key: value for key, value in new.items() if key != "devices" and old.get(key) != value}
    if not (devices or removed or rest):
        return None
    return {"devices": devices, "removed": removed, "rest": rest}
