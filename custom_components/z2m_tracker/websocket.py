"""WebSocket API used by the Shepherd card."""

from __future__ import annotations

import re
from typing import Any

import voluptuous as vol
from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect

from .const import (
    DOMAIN,
    SIGNAL_UPDATED,
    VERSION,
    card_detail,
    card_device,
    card_floorplans,
    card_incidents,
    card_scores,
    card_updates,
    view_changes,
)
from .tracker import TrackerAppError

LANGUAGE_RE = re.compile(r"^[A-Za-z]{2,3}(-[A-Za-z0-9]{2,8})?$")
# Device record fields only admins get from z2m_tracker/devices.
PRIVATE_FIELDS = ("note", "asset", "maintenance")


def _tracker(hass: HomeAssistant):
    return hass.data.get(DOMAIN)


@callback
def async_register_websocket_commands(hass: HomeAssistant) -> None:
    websocket_api.async_register_command(hass, ws_devices)
    websocket_api.async_register_command(hass, ws_subscribe)
    websocket_api.async_register_command(hass, ws_device)
    websocket_api.async_register_command(hass, ws_set_note)
    websocket_api.async_register_command(hass, ws_forget)
    websocket_api.async_register_command(hass, ws_strings)


UNAVAILABLE = "The Shepherd app is not reachable"
# "cards": each device cut down to what the dashboard cards draw, and no event list.
VIEW = {vol.Optional("view"): vol.In(["cards"])}


def _payload(tracker, connection: websocket_api.ActiveConnection, view: str | None) -> dict[str, Any]:
    """The data behind z2m_tracker/devices, whole or as the cards' view."""
    # Frozen devices (a network the app no longer listens to) stay in the app's history only.
    devices = [d for d in tracker.data["devices"].values() if not d.get("frozen")]
    payload = {
        # The cards load their editors' file by this, so both files come from one release.
        "version": VERSION,
        "panel": tracker.panel,
        "battery_alert_percent": tracker.battery_alert_percent(),
        "networks": tracker.data.get("networks") or [],
        "community": tracker.data.get("community"),
        # For the score and incidents cards, cut down: no trend, no device or event lists.
        "mesh_scores": card_scores(tracker.data.get("mesh_scores")),
        "incidents": card_incidents(tracker.data.get("incidents")),
        "z2m_updates": card_updates(tracker.data.get("z2m_updates")),
        # For the floor plan card: each floor's name, image revision and device positions. The image
        # itself comes from the integration's own view (floorplan.py), never from the app's address.
        "floorplans": card_floorplans(tracker.data.get("floorplan"), tracker.data["devices"]),
    }
    if view == "cards":
        # The same for every user: none of the admin-only fields are in it.
        return {"devices": [card_device(d) for d in devices], **payload}
    if not connection.user.is_admin:
        # Notes and asset details (serials, prices, where a device is) are for admins; the cards don't use them.
        devices = [{k: v for k, v in d.items() if k not in PRIVATE_FIELDS} for d in devices]
    return {
        "devices": devices,
        "events": tracker.data["events"],
        "instances": tracker.base_topics,
        "imported": tracker.data.get("imported"),
        **payload,
    }


@websocket_api.websocket_command({vol.Required("type"): "z2m_tracker/devices", **VIEW})
@callback
def ws_devices(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    tracker = _tracker(hass)
    if tracker is None:
        connection.send_error(msg["id"], "not_loaded", "Shepherd is not loaded")
        return
    if not tracker.available and not tracker.data["devices"]:
        connection.send_error(msg["id"], "unavailable", UNAVAILABLE)
        return
    connection.send_result(msg["id"], _payload(tracker, connection, msg.get("view")))


@websocket_api.websocket_command({vol.Required("type"): "z2m_tracker/subscribe", **VIEW})
@callback
def ws_subscribe(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Without a view: an event that says only "something changed", and the caller fetches again.
    With one: the first event carries the data ("full"), each later one only what changed since
    ("devices", "removed", "rest"), so an open dashboard never fetches the whole list twice."""
    tracker = _tracker(hass)
    if tracker is None:
        connection.send_error(msg["id"], "not_loaded", "Shepherd is not loaded")
        return
    view = msg.get("view")
    sent: dict[str, Any] = {}

    @callback
    def _forward() -> None:
        if view is None:
            connection.send_message(websocket_api.event_message(msg["id"], {"changed": True}))
            return
        # Looked up each time: an options change reloads the entry with a new tracker.
        current = _tracker(hass)
        if current is None:
            return
        if not current.available and not current.data["devices"]:
            if "data" not in sent:
                connection.send_message(websocket_api.event_message(msg["id"], {"error": UNAVAILABLE}))
            return
        data = _payload(current, connection, view)
        event = view_changes(sent["data"], data) if "data" in sent else {"full": data}
        sent["data"] = data
        if event is not None:
            connection.send_message(websocket_api.event_message(msg["id"], event))

    # The signal, not this tracker object: an options change reloads the entry with a new tracker,
    # and an open card must keep hearing about changes.
    connection.subscriptions[msg["id"]] = async_dispatcher_connect(hass, SIGNAL_UPDATED, _forward)
    connection.send_result(msg["id"])
    if view is not None:
        _forward()


@websocket_api.websocket_command({vol.Required("type"): "z2m_tracker/device", vol.Required("ieee"): str})
@callback
def ws_device(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """What the single-device card shows beyond the cards' view. None of the admin-only fields."""
    tracker = _tracker(hass)
    if tracker is None:
        connection.send_error(msg["id"], "not_loaded", "Shepherd is not loaded")
        return
    record = tracker.data["devices"].get(msg["ieee"])
    if record is None or record.get("frozen"):
        connection.send_error(msg["id"], "not_found", "Shepherd doesn't know this device")
        return
    connection.send_result(msg["id"], card_detail(record, tracker.data["events"]))


@websocket_api.websocket_command(
    {
        vol.Required("type"): "z2m_tracker/set_note",
        vol.Required("ieee"): str,
        vol.Required("note"): vol.All(str, vol.Length(max=2000)),
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_set_note(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    tracker = _tracker(hass)
    if tracker is None:
        connection.send_error(msg["id"], "not_loaded", "Shepherd is not loaded")
        return
    try:
        await tracker.async_set_note(msg["ieee"], msg["note"])
    except TrackerAppError as err:
        connection.send_error(msg["id"], "app_error", str(err))
        return
    connection.send_result(msg["id"], {"ok": True})


@websocket_api.websocket_command({vol.Required("type"): "z2m_tracker/forget", vol.Required("ieee"): str})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_forget(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    tracker = _tracker(hass)
    if tracker is None:
        connection.send_error(msg["id"], "not_loaded", "Shepherd is not loaded")
        return
    try:
        await tracker.async_forget(msg["ieee"])
    except TrackerAppError as err:
        connection.send_error(msg["id"], "app_error", str(err))
        return
    connection.send_result(msg["id"], {"ok": True})


@websocket_api.websocket_command(
    {vol.Required("type"): "z2m_tracker/strings", vol.Required("language"): vol.All(str, vol.Match(LANGUAGE_RE))}
)
@websocket_api.async_response
async def ws_strings(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Card translations from the app, so the cards and the sidebar share one set of files."""
    tracker = _tracker(hass)
    if tracker is None:
        connection.send_error(msg["id"], "not_loaded", "Shepherd is not loaded")
        return
    try:
        result = await tracker.async_card_strings(msg["language"])
    except TrackerAppError as err:
        connection.send_error(msg["id"], "app_error", str(err))
        return
    connection.send_result(msg["id"], result)
