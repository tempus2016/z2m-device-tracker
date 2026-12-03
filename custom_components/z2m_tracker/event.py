"""An event entity that fires for each thing the app records: a device joined, left, went offline,
came back, had its battery replaced and so on. One trigger for automations, and a logbook line."""

from __future__ import annotations

from homeassistant.components.event import EventEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .batteries import network_label
from .const import ACTIVITY_TYPES, DOMAIN, SIGNAL_UPDATED, VERSION, activity_type, event_marker, events_after
from .tracker import Z2MTracker


async def async_setup_entry(hass: HomeAssistant, entry, async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    async_add_entities([ActivityEvent(entry, entry.runtime_data)])


class ActivityEvent(EventEntity):
    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_translation_key = "activity"
    _attr_icon = "mdi:history"
    _attr_event_types = ACTIVITY_TYPES

    def __init__(self, entry, tracker: Z2MTracker) -> None:
        self._tracker = tracker
        self._attr_unique_id = f"{entry.entry_id}_activity"
        # The same fixed prefix as the summary sensors, so the ID in the docs fits every install.
        self.entity_id = "event.z2m_device_tracker_activity"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name="Shepherd",
            entry_type=DeviceEntryType.SERVICE,
            sw_version=VERSION,
        )
        # The newest event already seen. What the app recorded before the integration started
        # (or while Home Assistant was down) is history, not something to fire for now.
        events = tracker.data.get("events") or []
        self._marker: tuple | None = event_marker(events[-1]) if events else None
        self._primed = tracker.available

    @property
    def available(self) -> bool:
        return self._tracker.available

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(async_dispatcher_connect(self.hass, SIGNAL_UPDATED, self._refresh))

    @callback
    def _refresh(self) -> None:
        events = self._tracker.data.get("events") or []
        if not self._primed:
            # First data after starting without the app: take its newest event as seen.
            self._primed = self._tracker.available
            self._marker = event_marker(events[-1]) if events else None
            self.async_write_ha_state()
            return
        new = events_after(events, self._marker) if self._marker or events else []
        if events:
            self._marker = event_marker(events[-1])
        devices = self._tracker.data.get("devices") or {}
        for event in new:
            record = devices.get(str(event.get("ieee"))) or {}
            self._trigger_event(
                activity_type(event.get("kind")),
                {
                    "device": event.get("name") or record.get("friendly_name") or event.get("ieee"),
                    "ieee": event.get("ieee"),
                    "area": record.get("area") or None,
                    "network": network_label(str(event.get("instance") or "")) or None,
                    "critical": bool(record.get("critical")),
                    "kind": event.get("kind"),
                    "detail": event.get("detail") or "",
                    "time": event.get("time"),
                },
            )
            self.async_write_ha_state()
        if not new:
            self.async_write_ha_state()
