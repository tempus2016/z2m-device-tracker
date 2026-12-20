"""Settings only: a small file with the user's settings and device details, and no history.

For moving to new hardware or setting up a second Shepherd. The full backup (/api/backup) stays as
it is; this file leaves out history, metrics and floor plan images.

What the file holds, in groups the import dialog can tick one by one:

settings   thresholds and check switches: every sidebar setting that isn't an alert route
           (the Devices tab's saved views are one of them)
limits     each device's own battery, frozen and weak signal limits
battery    each device's battery type, count and fit date; spare stock, brand list and prices
details    each device's note, warranty, price, purchase date and other asset fields, critical mark
routes     where alerts go: the notify service and the places without Home Assistant, never their secrets

Devices are keyed by IEEE address and matched by it on import; devices that aren't known here are
skipped. Secrets (passwords, tokens, webhook addresses) are never written. App options that are set
in the app's Configuration tab (MQTT login, sources) are listed under "reference" and never applied.

The functions here are pure: main.py passes in the settings validators (the ones /api/settings
uses) and the tracker reads and writes the device data.
"""

from __future__ import annotations

import math
import re
from typing import Any

from costs import MAX_BATTERY_PRICE, MAX_BATTERY_TYPES
from health import LIMITS, clean_limits
from tracker_base import ASSET_FIELDS, MAX_BRAND, MAX_BRANDS, MAX_DEVICES, MAX_STOCK, _ieee

FORMAT = "shepherd-settings"
VERSION = 1
# The largest settings file an import reads. A large network's file is a few hundred KB.
MAX_BYTES = 1_000_000

GROUPS = ("settings", "limits", "battery", "details", "routes")
# Where alerts go is left unticked: its secrets must be entered again anyway.
DEFAULT_GROUPS = ("settings", "limits", "battery", "details")

# Settings that say where alerts go. Everything else editable in the sidebar is a threshold or switch.
ROUTE_KEYS = frozenset(
    {
        "notify_service",
        "persistent_notifications",
        "fire_events",
        "ha_repairs",
        "escalate_service",
        "webhook_enabled",
        "ntfy_enabled",
        "ntfy_url",
        "ntfy_topic",
        "telegram_enabled",
        "telegram_chat_id",
    }
)
# Never written to the file, whatever else changes: a webhook address is the whole credential for
# Discord or Slack. Any key that looks like a secret is left out too.
SECRET_KEYS = frozenset(
    {"mqtt_password", "metrics_token", "webhook_url", "webhook_secret", "ntfy_token", "telegram_token"}
)
_SECRET_RE = re.compile(r"password|token|secret", re.IGNORECASE)
# App options shown for reference only: set in the app's Configuration tab, never by an import.
REFERENCE_OPTIONS = (
    "zigbee2mqtt",
    "zha",
    "matter",
    "wifi",
    "zwave",
    "bluetooth",
    "wifi_integrations",
    "base_topics",
    "z2m_panels",
    "mqtt_host",
    "mqtt_port",
    "mqtt_user",
    "mqtt_ssl",
    "mqtt_ssl_verify",
    "alert_actions",
)

MAX_NOTE = 2000
MAX_ASSET = 200
MAX_BATTERY_TYPE = 40
DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}\Z")


def is_secret(key: str) -> bool:
    return key in SECRET_KEYS or bool(_SECRET_RE.search(key))


def build(options: dict, setting_keys: Any, stored: dict, created: str, app_version: str) -> dict:
    """The file's content. `stored` is Tracker.settings_export(): {"devices": {...}, "battery": {...}}."""
    keys = [k for k in setting_keys if not is_secret(k) and k in options]
    return {
        "format": FORMAT,
        "version": VERSION,
        "created": created,
        "app_version": app_version,
        "settings": {k: options[k] for k in keys if k not in ROUTE_KEYS},
        "routes": {k: options[k] for k in keys if k in ROUTE_KEYS},
        "devices": stored.get("devices") or {},
        "battery": stored.get("battery") or {},
        "reference": {k: options[k] for k in REFERENCE_OPTIONS if k in options and not is_secret(k)},
    }


def _whole(value: Any, low: int, high: int) -> int | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    if value != int(value) or not low <= value <= high:
        return None
    return int(value)


def _clean_battery_info(raw: Any) -> tuple[dict | None, str | None]:
    if not isinstance(raw, dict):
        return None, "battery must be an object"
    btype = raw.get("type") or ""
    if not isinstance(btype, str) or len(btype.strip()) > MAX_BATTERY_TYPE:
        return None, f"battery type must be text of at most {MAX_BATTERY_TYPE} characters"
    quantity = raw.get("quantity")
    if quantity is not None and _whole(quantity, 1, 20) is None:
        return None, "battery count must be a whole number from 1 to 20"
    installed = raw.get("installed") or ""
    if not isinstance(installed, str) or (installed and not DATE_RE.match(installed)):
        return None, "battery fit date must be a date like 2026-01-31"
    return {
        "type": btype.strip(),
        "quantity": None if quantity is None else int(quantity),
        "installed": installed,
    }, None


def _clean_asset(raw: Any) -> tuple[dict | None, str | None]:
    if not isinstance(raw, dict):
        return None, "device details must be an object"
    out = {}
    for field in ASSET_FIELDS:
        value = raw.get(field)
        if value in (None, ""):
            continue
        if isinstance(value, bool) or not isinstance(value, (str, int, float)):
            return None, f"{field} must be text"
        text = str(value).strip()
        if len(text) > MAX_ASSET:
            return None, f"{field} must be at most {MAX_ASSET} characters"
        if text:
            out[field] = text
    return out, None


def _clean_device(entry: dict) -> tuple[dict, list[str]]:
    """One device's entry checked group by group: {"limits": ..., "battery": ..., "details": ...}."""
    out: dict[str, Any] = {}
    errors: list[str] = []
    if "limits" in entry:
        raw = entry["limits"]
        if not isinstance(raw, dict):
            errors.append("limits: must be an object")
        else:
            limits, error = clean_limits({}, {k: raw[k] for k in LIMITS if k in raw})
            if error:
                errors.append(f"limits: {error}")
            else:
                out["limits"] = limits
    if "battery" in entry:
        info, error = _clean_battery_info(entry["battery"])
        if error:
            errors.append(f"battery: {error}")
        else:
            out["battery"] = info
    details: dict[str, Any] = {}
    if "note" in entry:
        note = entry["note"]
        if not isinstance(note, str) or len(note) > MAX_NOTE:
            errors.append(f"details: note must be text of at most {MAX_NOTE} characters")
        else:
            details["note"] = note
    if "asset" in entry:
        asset, error = _clean_asset(entry["asset"])
        if error:
            errors.append(f"details: {error}")
        else:
            details["asset"] = asset
    if "critical" in entry:
        if not isinstance(entry["critical"], bool):
            errors.append("details: critical must be true or false")
        else:
            details["critical"] = entry["critical"]
    if details:
        out["details"] = details
    return out, errors


def _clean_battery(raw: Any) -> tuple[dict, list[str]]:
    """The spare stock, brand list and prices."""
    if not isinstance(raw, dict):
        return {}, ["battery: must be an object"]
    out: dict[str, Any] = {}
    errors: list[str] = []
    stock = raw.get("stock")
    if stock is not None:
        if not isinstance(stock, dict) or len(stock) > MAX_BATTERY_TYPES:
            errors.append(f"battery stock must list at most {MAX_BATTERY_TYPES} battery types")
        else:
            clean = {}
            for name, count in stock.items():
                value = _whole(count, 0, MAX_STOCK)
                if not str(name).strip() or len(str(name).strip()) > MAX_BATTERY_TYPE or value is None:
                    errors.append(f"battery stock for {str(name)[:40]!r} must be a whole number from 0 to {MAX_STOCK}")
                    break
                clean[str(name).strip()] = value
            else:
                out["stock"] = clean
    brands = raw.get("brands")
    if brands is not None:
        if (
            not isinstance(brands, list)
            or len(brands) > MAX_BRANDS
            or any(not isinstance(b, str) or not b.strip() or len(b.strip()) > MAX_BRAND for b in brands)
        ):
            errors.append(f"battery brands must be at most {MAX_BRANDS} names of up to {MAX_BRAND} characters")
        else:
            out["brands"] = [b.strip() for b in brands]
    prices = raw.get("prices")
    if prices is not None:
        if not isinstance(prices, dict) or len(prices) > MAX_BATTERY_TYPES:
            errors.append(f"battery prices must list at most {MAX_BATTERY_TYPES} battery types")
        else:
            clean_prices = {}
            for name, price in prices.items():
                ok = isinstance(price, (int, float)) and not isinstance(price, bool) and math.isfinite(price)
                if not ok or not 0 <= price <= MAX_BATTERY_PRICE or not str(name).strip():
                    errors.append(f"battery price for {str(name)[:40]!r} must be from 0 to {MAX_BATTERY_PRICE:g}")
                    break
                clean_prices[str(name).strip()[:MAX_BATTERY_TYPE]] = round(float(price), 2)
            else:
                out["prices"] = clean_prices
    return out, errors


def _check_settings(raw: Any, validators: dict, route: bool) -> tuple[dict, list[str]]:
    if not isinstance(raw, dict):
        return {}, [f"{'routes' if route else 'settings'}: must be an object"]
    clean, errors = {}, []
    for key, value in raw.items():
        # A setting this version doesn't know (a newer file) or a secret is skipped, not an error.
        if key not in validators or is_secret(key) or (key in ROUTE_KEYS) != route:
            continue
        try:
            clean[key] = validators[key](value)
        except (ValueError, TypeError, OverflowError) as err:
            errors.append(f"{key}: {err}")
    return clean, errors


def plan(payload: Any, validators: dict, known: Any, options: dict) -> dict:
    """Check a settings file and work out what an import would do.

    `validators` are /api/settings's ({key: function}), `known` the IEEE addresses on this
    network, `options` the current settings (to count what changes). Returns {"ok": False,
    "error"} for a file that can't be read at all; otherwise each group's clean values, counts
    and errors. Nothing is changed here.
    """
    if not isinstance(payload, dict) or payload.get("format") != FORMAT:
        return {"ok": False, "error": "This isn't a Shepherd settings file"}
    version = payload.get("version")
    if isinstance(version, bool) or not isinstance(version, int) or version < 1:
        return {"ok": False, "error": "This settings file has no valid format version"}
    if version > VERSION:
        return {
            "ok": False,
            "error": f"This settings file is format {version}, from a newer Shepherd. Update Shepherd first.",
        }
    raw_devices = payload.get("devices") or {}
    if not isinstance(raw_devices, dict):
        return {"ok": False, "error": "The settings file has an invalid device list"}
    if len(raw_devices) > MAX_DEVICES:
        return {"ok": False, "error": f"The settings file lists more than {MAX_DEVICES} devices"}

    errors: dict[str, list[str]] = {group: [] for group in GROUPS}
    settings, errors["settings"] = _check_settings(payload.get("settings") or {}, validators, route=False)
    routes, errors["routes"] = _check_settings(payload.get("routes") or {}, validators, route=True)
    battery, errors["battery"] = _clean_battery(payload.get("battery") or {})

    known = set(known)
    devices: dict[str, dict] = {}
    unknown = 0
    for raw_ieee, entry in raw_devices.items():
        ieee = _ieee(raw_ieee)
        if ieee is None or not isinstance(entry, dict):
            return {"ok": False, "error": f"The settings file has an invalid device entry ({str(raw_ieee)[:40]})"}
        if ieee not in known:
            unknown += 1
            continue
        clean, device_errors = _clean_device(entry)
        for error in device_errors:
            group, _, text = error.partition(": ")
            errors[group].append(f"{ieee}: {text}")
        devices[ieee] = clean

    changed = sum(1 for k, v in settings.items() if options.get(k) != v)
    places = []
    if routes.get("notify_service"):
        places.append("Home Assistant")
    for place, label in (("webhook", "webhook"), ("ntfy", "ntfy"), ("telegram", "Telegram")):
        if routes.get(f"{place}_enabled"):
            places.append(label)
    reference = payload.get("reference") if isinstance(payload.get("reference"), dict) else {}
    return {
        "ok": True,
        "created": payload.get("created") if isinstance(payload.get("created"), str) else None,
        "settings": settings,
        "routes": routes,
        "battery": battery,
        "devices": devices,
        "unknown": unknown,
        "counts": {
            "settings": len(settings),
            "settings_changed": changed,
            "limits": sum(1 for d in devices.values() if d.get("limits")),
            "battery_devices": sum(1 for d in devices.values() if "battery" in d),
            "stock": len(battery.get("stock") or {}),
            "details": sum(1 for d in devices.values() if "details" in d),
            "routes": len(routes),
        },
        "places": places,
        "errors": {group: items[:20] for group, items in errors.items() if items},
        "reference": {k: reference[k] for k in REFERENCE_OPTIONS if k in reference and not is_secret(k)},
    }


def preview(planned: dict) -> dict:
    """What the import dialog shows: counts, errors and reference options, not the values."""
    if not planned.get("ok"):
        return planned
    return {
        "ok": True,
        "created": planned["created"],
        "groups": list(GROUPS),
        "default_groups": list(DEFAULT_GROUPS),
        "counts": planned["counts"],
        "places": planned["places"],
        "unknown": planned["unknown"],
        "errors": planned["errors"],
        "reference": planned["reference"],
    }


def chosen_groups(raw: Any) -> set[str]:
    return {g for g in raw if g in GROUPS} if isinstance(raw, list) else set()
