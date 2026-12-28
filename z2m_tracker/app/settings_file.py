"""Settings only: a small file with the user's settings and device details, and no history.

For moving to new hardware or setting up a second Shepherd. The full backup (/api/backup) stays as
it is; this file leaves out history, metrics and floor plan images.

What the file holds, in groups the import dialog can tick one by one:

settings   thresholds and check switches: every sidebar setting that isn't an alert route
           (the Devices tab's saved views are one of them)
limits     each device's own battery, frozen and weak signal limits, and the most end devices a router takes
battery    each device's battery type, count and fit date; spare stock, brand list, prices and numbered rechargeable cells
details    each device's note, warranty, price, purchase date and other asset fields, critical mark,
              freezer or fridge mark, what is plugged into a metering plug
goals      the reliability goals: which group of devices and what percentage, without their results
picks      the devices and entities picked from Home Assistant (picked.py). Added to the ones here
routes     where alerts go: the notify service and the places without Home Assistant, never their secrets

Devices are keyed by IEEE address and matched by it on import; devices that aren't known here are
skipped. Secrets (passwords, tokens, webhook addresses) are never written. App options that are set
in the app's Configuration tab (MQTT login, sources) are listed under "reference" and never applied.

The functions here are pure: main.py passes in the settings validators (the ones /api/settings
uses) and the tracker reads and writes the device data.

Settings file read at start (repeatable installs)
-------------------------------------------------
The same file, with any part of its "settings" and "routes", can sit where the app finds it at
start (managed_path()). Its being there is the switch. Each setting in it is checked by the same
validators, laid over the saved settings in memory, and locked: /api/settings refuses to change it.
A value that fails its check is left out and reported with the reason; it never stops the app.
Unlike an export, this file may hold secrets (a token, a webhook address): they are applied, and
never sent to the page, logged or copied into the saved options. The file is only ever read.
"""

from __future__ import annotations

import copy
import json
import math
import re
from datetime import date
from typing import Any

import battery_cells
from appliance_power import clean as clean_appliance
from battery_verdict import clean_brand_prices
from cold_watch import clean as clean_cold
from costs import MAX_BATTERY_PRICE, MAX_BATTERY_TYPES
from health import LIMITS, clean_limits
from picked import MAX_PICKS
from picked import clean as clean_picks
from reliability_goals import MAX_GOALS, check_percent, check_target
from tracker_base import ASSET_FIELDS, MAX_BRAND, MAX_BRANDS, MAX_DEVICES, MAX_STOCK, _ieee

FORMAT = "shepherd-settings"
VERSION = 1
# The largest settings file an import reads. A large network's file is a few hundred KB.
MAX_BYTES = 1_000_000

GROUPS = ("settings", "limits", "battery", "details", "goals", "picks", "routes")
# Where alerts go is left unticked: its secrets must be entered again anyway.
DEFAULT_GROUPS = ("settings", "limits", "battery", "details", "goals", "picks")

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
    "hue",
    "deconz",
    "picked",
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
        "goals": stored.get("goals") or [],
        "picks": stored.get("picks") or [],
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
    if "cold_watch" in entry:
        mark = clean_cold(entry["cold_watch"])
        if mark is None:
            errors.append("details: cold_watch must have the kind freezer or fridge")
        else:
            details["cold_watch"] = mark
    if "appliance" in entry:
        raw = entry["appliance"]
        marks = clean_appliance(raw)
        if not isinstance(raw, dict) or len(marks) != len(raw):
            errors.append("details: appliance must have a known kind for each outlet")
        elif marks:
            details["appliance"] = {o: {"kind": m["kind"], "label": m["label"]} for o, m in marks.items()}
    if details:
        out["details"] = details
    return out, errors


def _clean_battery(raw: Any) -> tuple[dict, list[str]]:
    """The spare stock, brand list, prices and numbered cells."""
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
    if raw.get("brand_prices") is not None:
        out["brand_prices"] = clean_brand_prices(raw["brand_prices"])
        if out["brand_prices"] != raw["brand_prices"]:
            errors.append(f"battery brand prices must be from 0 to {MAX_BATTERY_PRICE:g}, by battery type and brand")
    cells = raw.get("cells")
    if cells is not None:
        checked = [battery_cells.check(c, date.max) for c in cells] if isinstance(cells, list) else []
        problem = next((error for _, error in checked if error), None)
        if not isinstance(cells, list) or len(cells) > battery_cells.MAX_CELLS:
            errors.append(f"battery cells must list at most {battery_cells.MAX_CELLS} cells")
        elif problem:
            errors.append(f"battery cells: {problem}")
        else:
            out["cells"] = list({fields["name"].casefold(): fields for fields, _ in checked}.values())
    return out, errors


def _clean_goals(raw: Any) -> tuple[list[dict], list[str]]:
    if not isinstance(raw, list) or len(raw) > MAX_GOALS:
        return [], [f"goals: must be a list of at most {MAX_GOALS}"]
    out, errors = [], []
    for item in raw:
        target = check_target(item)
        percent = check_percent(item.get("percent")) if target else None
        if percent is None:
            errors.append("goals: each needs a known group of devices and a percentage from 90 to 99.99")
            break
        out.append({**target, "percent": percent, "name": str(item.get("name") or "")[:MAX_ASSET]})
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


def file_error(payload: Any) -> str | None:
    """Why a file can't be read at all (wrong format, a newer version, a broken device list), or None."""
    if not isinstance(payload, dict) or payload.get("format") != FORMAT:
        return "This isn't a Shepherd settings file"
    version = payload.get("version")
    if isinstance(version, bool) or not isinstance(version, int) or version < 1:
        return "This settings file has no valid format version"
    if version > VERSION:
        return f"This settings file is format {version}, from a newer Shepherd. Update Shepherd first."
    raw_devices = payload.get("devices") or {}
    if not isinstance(raw_devices, dict):
        return "The settings file has an invalid device list"
    if len(raw_devices) > MAX_DEVICES:
        return f"The settings file lists more than {MAX_DEVICES} devices"
    return None


def plan(payload: Any, validators: dict, known: Any, options: dict) -> dict:
    """Check a settings file and work out what an import would do.

    `validators` are /api/settings's ({key: function}), `known` the IEEE addresses on this
    network, `options` the current settings (to count what changes). Returns {"ok": False,
    "error"} for a file that can't be read at all; otherwise each group's clean values, counts
    and errors. Nothing is changed here.
    """
    error = file_error(payload)
    if error:
        return {"ok": False, "error": error}
    raw_devices = payload.get("devices") or {}

    errors: dict[str, list[str]] = {group: [] for group in GROUPS}
    settings, errors["settings"] = _check_settings(payload.get("settings") or {}, validators, route=False)
    routes, errors["routes"] = _check_settings(payload.get("routes") or {}, validators, route=True)
    battery, errors["battery"] = _clean_battery(payload.get("battery") or {})
    goals, errors["goals"] = _clean_goals(payload.get("goals") or [])

    raw_picks = payload.get("picks") or []
    picks = clean_picks(raw_picks)
    if not isinstance(raw_picks, list) or len(picks) != len(raw_picks):
        errors["picks"].append(f"picked devices must be a list of at most {MAX_PICKS}, each with a kind and an id")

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
        "goals": goals,
        "devices": devices,
        "picks": picks,
        "unknown": unknown,
        "counts": {
            "settings": len(settings),
            "settings_changed": changed,
            "limits": sum(1 for d in devices.values() if d.get("limits")),
            "battery_devices": sum(1 for d in devices.values() if "battery" in d),
            "stock": len(battery.get("stock") or {}),
            "cells": len(battery.get("cells") or []),
            "details": sum(1 for d in devices.values() if "details" in d),
            "goals": len(goals),
            "picks": len(picks),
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
        # Most homes have nothing picked: the dialog then doesn't mention it.
        "groups": [g for g in GROUPS if g != "picks" or planned["counts"]["picks"] or planned["errors"].get(g)],
        "default_groups": list(DEFAULT_GROUPS),
        "counts": planned["counts"],
        "places": planned["places"],
        "unknown": planned["unknown"],
        "errors": planned["errors"],
        "reference": planned["reference"],
    }


def chosen_groups(raw: Any) -> set[str]:
    return {g for g in raw if g in GROUPS} if isinstance(raw, list) else set()


# ---------------------------------------------------------------- settings file read at start

MANAGED_NAME = "settings.json"
# The Home Assistant app reads <Home Assistant's config folder>/shepherd/settings.json, which the
# user reaches as /config/shepherd/settings.json (File editor, Samba, Studio Code Server).
HA_FOLDER = "shepherd"
HA_SHOWN = f"/config/{HA_FOLDER}/{MANAGED_NAME}"
PATH_ENV = "SHEPHERD_SETTINGS_FILE"
# How many ignored entries the page and the log list; the count is always the full number.
MAX_REJECTED = 20
MAX_REASON = 200
MAX_KEY = 60
TEMP_PAIR = ("impossible_temp_min", "impossible_temp_max")
NOT_A_SETTING = "not a setting Shepherd knows"
APP_OPTION = "an app option: set it in the app's Configuration tab, not in this file"
BAD_SECRET = "not a valid value"


def managed_path(standalone: bool, data_dir: str, config_dir: str, env: Any) -> tuple[str, str]:
    """Where the settings file read at start is: (the path to open, the path to show the user).

    Plain Docker: SHEPHERD_SETTINGS_FILE, or settings.json in the data folder. The Home Assistant
    app: shepherd/settings.json in Home Assistant's config folder, which the app sees read-only
    under another name than the user does.
    """
    if standalone:
        path = str(env.get(PATH_ENV) or "").strip() or f"{data_dir}/{MANAGED_NAME}"
        return path, path
    return f"{config_dir}/{HA_FOLDER}/{MANAGED_NAME}", HA_SHOWN


def read_managed(path: str) -> tuple[Any, str | None]:
    """The file's JSON and an error. (None, None) when there is no file. Opened for reading only."""
    try:
        with open(path, "rb") as handle:
            raw = handle.read(MAX_BYTES + 1)
    except (FileNotFoundError, NotADirectoryError):
        return None, None
    except OSError as err:
        return None, f"The file can't be read ({err.strerror or type(err).__name__})"
    if len(raw) > MAX_BYTES:
        return None, f"The file is too large ({MAX_BYTES // 1_000_000} MB at most)"
    try:
        return json.loads(raw.decode("utf-8-sig")), None
    except json.JSONDecodeError as err:
        return None, f"The file isn't valid JSON (line {err.lineno}, column {err.colno})"
    except (ValueError, RecursionError):
        return None, "The file isn't valid JSON"


def _reason(key: str, value: Any, err: Exception) -> str:
    """The validator's reason. A secret's own text never gets into it."""
    text = str(err)[:MAX_REASON] or "not a valid value"
    if is_secret(key) and isinstance(value, str) and len(value) >= 4 and value in text:
        return BAD_SECRET
    return text


def managed(payload: Any, validators: dict, current: dict) -> dict:
    """Check a settings file read at start: what to apply and what to ignore, with the reasons.

    `validators` are /api/settings's, `current` the saved settings (for the one check that needs
    two settings). Settings are taken from "settings" and "routes" alike, secrets included. Returns
    {"error", "values", "rejected": [{"key", "reason"}], "skipped": [sections not loaded at start]}.
    A reason never holds a value from the file's secrets.
    """
    error = file_error(payload)
    if error:
        return {"error": error, "values": {}, "rejected": [], "skipped": []}
    values: dict[str, Any] = {}
    rejected: list[dict] = []
    for section in ("settings", "routes"):
        raw = payload.get(section)
        if raw is None:
            continue
        if not isinstance(raw, dict):
            rejected.append({"key": section, "reason": "must be an object"})
            continue
        for key, value in raw.items():
            name = str(key)[:MAX_KEY]
            if key not in validators:
                app_option = key in REFERENCE_OPTIONS or is_secret(key)
                rejected.append({"key": name, "reason": APP_OPTION if app_option else NOT_A_SETTING})
                continue
            try:
                values[key] = validators[key](value)
            except (ValueError, TypeError, OverflowError) as err:
                values.pop(key, None)
                rejected.append({"key": name, "reason": _reason(key, value, err)})
    if set(TEMP_PAIR) & set(values):
        low, high = (values.get(key, current.get(key)) for key in TEMP_PAIR)
        numbers = all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in (low, high))
        if not numbers or not low < high:
            for key in TEMP_PAIR:
                if values.pop(key, None) is not None:
                    rejected.append({"key": key, "reason": "the lowest temperature must be below the highest"})
    # Device details and battery stock are for the import dialog: devices may not be known yet at start.
    skipped = [section for section in ("devices", "battery", "goals", "picks") if payload.get(section)]
    return {"error": None, "values": values, "rejected": rejected, "skipped": skipped}


def shadowed_keys(values: dict) -> frozenset:
    """Every option the file decides: its settings, plus the old alert_on_join that follows notify_checks."""
    return frozenset(values) | ({"alert_on_join"} if "notify_checks" in values else frozenset())


def overlay(options: dict, values: dict) -> tuple[dict, dict]:
    """Lay the file's settings over the saved ones.

    Returns (the options to run with, what the file's settings held before). The second is what
    keeps being saved (unmanaged()), so the file's values, secrets included, stay in the file.
    """
    keys = shadowed_keys(values)
    before = {key: copy.deepcopy(options[key]) for key in keys if key in options}
    merged = {**options, **values}
    if "notify_checks" in values:
        merged["alert_on_join"] = "joined" in values["notify_checks"]
    return merged, before


def unmanaged(current: dict, before: dict, keys: Any) -> dict:
    """The options to save: the file's settings go back to what was saved before the file."""
    out = dict(current)
    for key in keys:
        if key in before:
            out[key] = before[key]
        else:
            out.pop(key, None)
    return out


def managed_status(shown_path: str, found: bool, result: dict | None = None, read_error: str | None = None) -> dict:
    """What the Settings page shows about the file: names and reasons, never a value."""
    result = result or {}
    rejected = result.get("rejected") or []
    keys = sorted(result.get("values") or {})
    return {
        "path": shown_path,
        "found": found,
        "keys": keys,
        "count": len(keys),
        "error": read_error or result.get("error"),
        "rejected": rejected[:MAX_REJECTED],
        "rejected_count": len(rejected),
        "skipped": list(result.get("skipped") or []),
    }


def refused(changes: Any, managed_keys: Any) -> list[str]:
    """The settings in a change that the file decides."""
    return sorted(key for key in (changes or {}) if key in managed_keys)


def refusal(keys: list[str], shown_path: str) -> str:
    """The plain message for a change the settings API refuses (HTTP 409)."""
    names = keys[0] if len(keys) == 1 else f"{', '.join(keys[:-1])} and {keys[-1]}"
    verb = "is" if len(keys) == 1 else "are"
    return f"{names} {verb} set in {shown_path}. Change the file, then restart Shepherd."
