"""Actions (services) for automations: thin wrappers around the app's API."""

from __future__ import annotations

import re
from datetime import date as date_cls
from datetime import timedelta
from typing import Any

import voluptuous as vol
from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError, Unauthorized
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr

from .answers import battery_answer, device_report, device_rows, issue_rows
from .const import DOMAIN, STATUS_ACTIVE, STATUS_REMOVED, VERSION
from .tracker import TrackerAppError, Z2MTracker

ATTR_DEVICE_ID = "device_id"
ATTR_IEEE = "ieee"

# Z2M's MQTT discovery sets the device identifier to "zigbee2mqtt_<ieee>".
IDENT_RE = re.compile(r"zigbee2mqtt_(0x[0-9a-f]{16})$")
IEEE_RE = re.compile(r"0x[0-9a-f]{16}")

# Longest pause the app accepts, in minutes (30 days).
PAUSE_LIMIT = 43200

# Checks that belong to one device and can be muted for it (network-wide checks can't).
DEVICE_CHECKS = [
    "offline",
    "silent",
    "late",
    "frozen",
    "stuck_measurement",
    "impossible_reading",
    "battery_low",
    "battery_soon",
    "battery_drain",
    "weak_signal",
    "signal_drop",
    "lqi_stuck",
    "unidentified",
    "update",
    "replacement",
    "flapping",
    "chatty",
    "binding_lost",
    "binding_removed_target",
    "single_point",
    "router_filling",
    "router_hopping",
    "slow_router",
    "maintenance_due",
    "reboots",
    "reconnects",
    "zwave_dropped",
    "single_receiver",
    "warranty_ending",
    "replacement_silent",
    "slow_commands",
    "missed_commands",
    "reporting_config",
    "naming",
    "firmware_note",
    "retained_command",
    "availability_mismatch",
    "payload_changed",
    "odd_behaviour",
    "community_avoid",
]

DEVICE_FIELDS = {
    vol.Optional(ATTR_DEVICE_ID): cv.string,
    vol.Optional(ATTR_IEEE): cv.string,
}

SCHEMAS: dict[str, vol.Schema] = {
    "battery_replaced": vol.Schema(
        {
            **DEVICE_FIELDS,
            vol.Optional("date"): cv.date,
            vol.Optional("battery_type"): vol.All(cv.string, vol.Length(max=40)),
            vol.Optional("brand"): vol.All(cv.string, vol.Length(max=40)),
        }
    ),
    "mute_device": vol.Schema(
        {
            **DEVICE_FIELDS,
            vol.Optional("checks"): vol.All(cv.ensure_list, [vol.In(DEVICE_CHECKS)]),
            vol.Optional("duration"): cv.positive_time_period_dict,
        }
    ),
    "run_network_scan": vol.Schema({vol.Optional("base_topic"): cv.string}),
    "reconfigure": vol.Schema(DEVICE_FIELDS),
    "ota_update": vol.Schema(DEVICE_FIELDS),
    "add_note": vol.Schema({**DEVICE_FIELDS, vol.Required("text"): vol.All(cv.string, vol.Length(min=1))}),
    "pause_alerts": vol.Schema({vol.Optional("minutes"): vol.All(vol.Coerce(int), vol.Range(min=1, max=PAUSE_LIMIT))}),
    "resume_alerts": vol.Schema({}),
    "store_device": vol.Schema({**DEVICE_FIELDS, vol.Optional("group"): cv.string}),
    "resume_device": vol.Schema({**DEVICE_FIELDS, vol.Optional("group"): cv.string}),
    "set_critical": vol.Schema({**DEVICE_FIELDS, vol.Optional("critical", default=True): cv.boolean}),
    "forget_device": vol.Schema(DEVICE_FIELDS),
    "adjust_battery_stock": vol.Schema(
        {
            vol.Required("battery_type"): vol.All(cv.string, vol.Length(min=1, max=40)),
            vol.Optional("count"): vol.All(vol.Coerce(int), vol.Range(min=0, max=9999)),
            vol.Optional("change"): vol.All(vol.Coerce(int), vol.Range(min=-9999, max=9999)),
        }
    ),
    "get_issues": vol.Schema({vol.Optional("severity", default="warning"): vol.In(["warning", "info", "all"])}),
    "get_devices": vol.Schema(
        {
            vol.Optional("state", default="all"): vol.In(["all", "online", "offline", "removed"]),
            vol.Optional("area"): cv.string,
            vol.Optional("network"): cv.string,
        }
    ),
    "get_device_report": vol.Schema({**DEVICE_FIELDS, vol.Optional("redact", default=True): cv.boolean}),
    "get_batteries_due": vol.Schema(
        {vol.Optional("days", default=30): vol.All(vol.Coerce(int), vol.Range(min=1, max=365))}
    ),
}

NOTE_LIMIT = 2000


def _tracker(hass: HomeAssistant) -> Z2MTracker:
    tracker: Z2MTracker | None = hass.data.get(DOMAIN)
    if tracker is None:
        raise ServiceValidationError(translation_domain=DOMAIN, translation_key="not_loaded")
    if not tracker.available:
        raise HomeAssistantError(translation_domain=DOMAIN, translation_key="app_unreachable")
    return tracker


def ieee_from_device(hass: HomeAssistant, device_id: str, tracker: Z2MTracker) -> str:
    """Map a Home Assistant device id to the Zigbee IEEE address Z2M gave it."""
    device = dr.async_get(hass).async_get(device_id)
    if device is None:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="unknown_device_id",
            translation_placeholders={"device": device_id},
        )
    # Home Assistant 2026.9 and newer: a part of a device (one side of a double switch) stands for the device.
    whole = getattr(device, "parent_device_id", None)
    if whole and (parent := dr.async_get(hass).async_get(whole)):
        device, device_id = parent, whole
    for domain, identifier in device.identifiers:
        if domain == "zha":
            # ZHA writes the IEEE address as "aa:bb:cc:dd:ee:ff:00:11".
            parts = str(identifier).lower().split(":")
            if len(parts) == 8 and all(len(p) == 2 for p in parts):
                candidate = "0x" + "".join(parts)
                if IEEE_RE.fullmatch(candidate):
                    return candidate
            continue
        match = IDENT_RE.search(str(identifier).lower())
        if match:
            return match.group(1)
    for ieee, record in tracker.data["devices"].items():
        if record.get("ha_device_id") == device_id:
            return ieee
    raise ServiceValidationError(
        translation_domain=DOMAIN,
        translation_key="not_zigbee",
        translation_placeholders={"device": device.name_by_user or device.name or device_id},
    )


def resolve_ieee(hass: HomeAssistant, call: ServiceCall, tracker: Z2MTracker, *, active: bool = False) -> str:
    """The IEEE address for a call's device_id (preferred) or raw ieee field."""
    if call.data.get(ATTR_DEVICE_ID):
        ieee = ieee_from_device(hass, call.data[ATTR_DEVICE_ID], tracker)
    elif call.data.get(ATTR_IEEE):
        ieee = str(call.data[ATTR_IEEE]).strip().lower()
        if not IEEE_RE.fullmatch(ieee):
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="bad_ieee", translation_placeholders={"ieee": ieee}
            )
    else:
        raise ServiceValidationError(translation_domain=DOMAIN, translation_key="no_device")
    record = tracker.data["devices"].get(ieee)
    if record is None:
        raise ServiceValidationError(
            translation_domain=DOMAIN, translation_key="unknown_ieee", translation_placeholders={"ieee": ieee}
        )
    if active and record.get("status") != STATUS_ACTIVE:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="not_active",
            translation_placeholders={"name": record.get("friendly_name") or ieee},
        )
    return ieee


def _app_error(err: TrackerAppError) -> HomeAssistantError:
    return HomeAssistantError(
        translation_domain=DOMAIN, translation_key="app_error", translation_placeholders={"error": str(err)}
    )


async def _battery_replaced(hass: HomeAssistant, call: ServiceCall) -> None:
    tracker = _tracker(hass)
    ieee = resolve_ieee(hass, call, tracker)
    when: date_cls | None = call.data.get("date")
    try:
        brand = (call.data.get("brand") or "").strip()
        await tracker.async_battery_replaced(ieee, when.isoformat() if when else None, brand=brand)
        if call.data.get("battery_type"):
            await tracker.async_set_battery_type(ieee, call.data["battery_type"].strip())
    except TrackerAppError as err:
        raise _app_error(err) from err


async def _mute_device(hass: HomeAssistant, call: ServiceCall) -> None:
    tracker = _tracker(hass)
    ieee = resolve_ieee(hass, call, tracker)
    duration: timedelta | None = call.data.get("duration")
    days = duration.total_seconds() / 86400 if duration and duration.total_seconds() > 0 else None
    try:
        await tracker.async_mute(ieee, call.data.get("checks") or DEVICE_CHECKS, days)
    except TrackerAppError as err:
        raise _app_error(err) from err


async def _run_network_scan(hass: HomeAssistant, call: ServiceCall) -> None:
    tracker = _tracker(hass)
    raw = call.data.get("base_topic") or ""
    # A base topic may end in a space ("Z2MQTT "), so only trim when the exact text isn't a known topic.
    base_topic = (raw if raw in tracker.base_topics else raw.strip()) or None
    if base_topic and base_topic not in tracker.base_topics:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="unknown_base_topic",
            translation_placeholders={"base_topic": base_topic, "known": ", ".join(tracker.base_topics) or "none"},
        )
    try:
        await tracker.async_network_scan(base_topic)
    except TrackerAppError as err:
        raise _app_error(err) from err


async def _reconfigure(hass: HomeAssistant, call: ServiceCall) -> None:
    tracker = _tracker(hass)
    ieee = resolve_ieee(hass, call, tracker, active=True)
    try:
        await tracker.async_reconfigure(ieee)
    except TrackerAppError as err:
        raise _app_error(err) from err


async def _ota_update(hass: HomeAssistant, call: ServiceCall) -> ServiceResponse:
    tracker = _tracker(hass)
    if call.data.get(ATTR_DEVICE_ID) or call.data.get(ATTR_IEEE):
        ieee = resolve_ieee(hass, call, tracker, active=True)
        record = tracker.data["devices"][ieee]
        if (record.get("update") or {}).get("state") != "available":
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="no_update",
                translation_placeholders={"name": record.get("friendly_name") or ieee},
            )
        targets = [ieee]
    else:
        # Without a device, ZHA is left alone: its devices are only updated when one is named.
        targets = [
            ieee
            for ieee, record in tracker.data["devices"].items()
            if record.get("status") == STATUS_ACTIVE
            and record.get("instance") != "zha"
            and (record.get("update") or {}).get("state") == "available"
        ]
    started: list[str] = []
    failed: dict[str, str] = {}
    for ieee in targets:
        name = tracker.data["devices"].get(ieee, {}).get("friendly_name") or ieee
        try:
            await tracker.async_ota_update(ieee)
            started.append(name)
        except TrackerAppError as err:
            if len(targets) == 1:
                raise _app_error(err) from err
            failed[name] = str(err)
    return {"started": started, "failed": failed}


async def _add_note(hass: HomeAssistant, call: ServiceCall) -> None:
    tracker = _tracker(hass)
    ieee = resolve_ieee(hass, call, tracker)
    current = str(tracker.data["devices"][ieee].get("note") or "").rstrip()
    text = call.data["text"].strip()
    note = f"{current}\n{text}" if current else text
    if len(note) > NOTE_LIMIT:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="note_too_long",
            translation_placeholders={"limit": str(NOTE_LIMIT)},
        )
    try:
        await tracker.async_set_note(ieee, note)
    except TrackerAppError as err:
        raise _app_error(err) from err


async def _pause_alerts(hass: HomeAssistant, call: ServiceCall) -> None:
    tracker = _tracker(hass)
    try:
        await tracker.async_pause_alerts(call.data.get("minutes"))
    except TrackerAppError as err:
        raise _app_error(err) from err


async def _resume_alerts(hass: HomeAssistant, call: ServiceCall) -> None:
    tracker = _tracker(hass)
    try:
        await tracker.async_resume_alerts()
    except TrackerAppError as err:
        raise _app_error(err) from err


def _storage_group(tracker: Z2MTracker, name: str) -> str:
    """The id of the storage group called `name` (or with that id), compared without regard to case."""
    wanted = name.strip().casefold()
    groups = [g for g in tracker.data.get("storage_groups") or [] if isinstance(g, dict)]
    for group in groups:
        if wanted in (str(group.get("name") or "").casefold(), str(group.get("id") or "").casefold()):
            return str(group["id"])
    raise ServiceValidationError(
        translation_domain=DOMAIN,
        translation_key="unknown_group",
        translation_placeholders={
            "group": name.strip(),
            "known": ", ".join(str(g.get("name")) for g in groups) or "none",
        },
    )


async def _set_stored(hass: HomeAssistant, call: ServiceCall, stored: bool) -> None:
    tracker = _tracker(hass)
    group = (call.data.get("group") or "").strip()
    has_device = bool(call.data.get(ATTR_DEVICE_ID) or call.data.get(ATTR_IEEE))
    if bool(group) == has_device:
        raise ServiceValidationError(translation_domain=DOMAIN, translation_key="device_or_group")
    try:
        if group:
            await tracker.async_store_group(_storage_group(tracker, group), stored)
        else:
            await tracker.async_set_stored([resolve_ieee(hass, call, tracker)], stored)
    except TrackerAppError as err:
        raise _app_error(err) from err


async def _store_device(hass: HomeAssistant, call: ServiceCall) -> None:
    await _set_stored(hass, call, True)


async def _resume_device(hass: HomeAssistant, call: ServiceCall) -> None:
    await _set_stored(hass, call, False)


async def _set_critical(hass: HomeAssistant, call: ServiceCall) -> None:
    tracker = _tracker(hass)
    ieee = resolve_ieee(hass, call, tracker)
    try:
        await tracker.async_set_critical(ieee, call.data["critical"])
    except TrackerAppError as err:
        raise _app_error(err) from err


async def _forget_device(hass: HomeAssistant, call: ServiceCall) -> None:
    tracker = _tracker(hass)
    ieee = resolve_ieee(hass, call, tracker)
    record = tracker.data["devices"][ieee]
    # Forgetting deletes the device's whole history, so an automation may only do it to a device
    # that has already left its network. A device still on one is forgotten from the app, by hand.
    if record.get("status") != STATUS_REMOVED:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="not_removed",
            translation_placeholders={"name": record.get("friendly_name") or ieee},
        )
    try:
        await tracker.async_forget(ieee)
    except TrackerAppError as err:
        raise _app_error(err) from err


async def _adjust_battery_stock(hass: HomeAssistant, call: ServiceCall) -> ServiceResponse:
    tracker = _tracker(hass)
    count, change = call.data.get("count"), call.data.get("change")
    if (count is None) == (change is None):
        raise ServiceValidationError(translation_domain=DOMAIN, translation_key="count_or_change")
    try:
        result = await tracker.async_set_battery_stock(call.data["battery_type"].strip(), count, change)
    except TrackerAppError as err:
        raise _app_error(err) from err
    return {"battery_type": result.get("type"), "count": result.get("count")}


async def _get_issues(hass: HomeAssistant, call: ServiceCall) -> ServiceResponse:
    rows = issue_rows(_tracker(hass).data, call.data["severity"])
    return {"count": len(rows), "issues": rows}


async def _get_devices(hass: HomeAssistant, call: ServiceCall) -> ServiceResponse:
    rows = device_rows(
        _tracker(hass).data, call.data["state"], call.data.get("area") or "", call.data.get("network") or ""
    )
    return {"count": len(rows), "devices": rows}


async def _get_batteries_due(hass: HomeAssistant, call: ServiceCall) -> ServiceResponse:
    tracker = _tracker(hass)
    answer = battery_answer(tracker.data, call.data["days"], tracker.battery_alert_percent())
    return {"count": len(answer["devices"]), **answer}


async def _get_device_report(hass: HomeAssistant, call: ServiceCall) -> ServiceResponse:
    tracker = _tracker(hass)
    ieee = resolve_ieee(hass, call, tracker)
    return device_report(tracker.data, ieee, tracker.app_version, VERSION, call.data["redact"])


HANDLERS: dict[str, Any] = {
    "battery_replaced": (_battery_replaced, SupportsResponse.NONE),
    "mute_device": (_mute_device, SupportsResponse.NONE),
    "run_network_scan": (_run_network_scan, SupportsResponse.NONE),
    "reconfigure": (_reconfigure, SupportsResponse.NONE),
    "ota_update": (_ota_update, SupportsResponse.OPTIONAL),
    "add_note": (_add_note, SupportsResponse.NONE),
    "pause_alerts": (_pause_alerts, SupportsResponse.NONE),
    "resume_alerts": (_resume_alerts, SupportsResponse.NONE),
    "store_device": (_store_device, SupportsResponse.NONE),
    "resume_device": (_resume_device, SupportsResponse.NONE),
    "set_critical": (_set_critical, SupportsResponse.NONE),
    "forget_device": (_forget_device, SupportsResponse.NONE),
    "adjust_battery_stock": (_adjust_battery_stock, SupportsResponse.OPTIONAL),
    "get_issues": (_get_issues, SupportsResponse.ONLY),
    "get_devices": (_get_devices, SupportsResponse.ONLY),
    "get_batteries_due": (_get_batteries_due, SupportsResponse.ONLY),
    "get_device_report": (_get_device_report, SupportsResponse.ONLY),
}


async def async_require_admin(hass: HomeAssistant, user_id: str | None) -> None:
    """Raise Unauthorized unless the caller is an admin; calls with no user (automations, scripts) pass.

    These actions push firmware, mute checks, pause alerts and change history, so a non-admin
    account must not reach them through the websocket or REST API.
    """
    if not user_id:
        return
    user = await hass.auth.async_get_user(user_id)
    if user is None or not user.is_admin:
        raise Unauthorized(user_id=user_id)


def async_register_services(hass: HomeAssistant) -> None:
    """Register the automation actions once; they look up the loaded tracker on each call."""
    for name, (handler, supports_response) in HANDLERS.items():
        if hass.services.has_service(DOMAIN, name):
            continue

        async def _call(call: ServiceCall, _handler=handler) -> ServiceResponse:
            await async_require_admin(hass, call.context.user_id)
            return await _handler(hass, call)

        hass.services.async_register(DOMAIN, name, _call, schema=SCHEMAS[name], supports_response=supports_response)
