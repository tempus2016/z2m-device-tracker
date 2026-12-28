"""On/off sensors for Shepherd: whether anything needs attention, whether each network is up,
and whether the app still answers."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.const import EntityCategory, Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.util import slugify

from .batteries import network_label
from .const import DOMAIN, SIGNAL_UPDATED, VERSION
from .tracker import Z2MTracker
from .zha_entities import async_setup_zha_entities

MAX_NETWORK_SENSORS = 20
# How often "Shepherd connected" looks at the clock: nothing tells it that the app went quiet.
CONNECTED_CHECK = timedelta(seconds=30)


async def async_setup_entry(hass: HomeAssistant, entry, async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    tracker: Z2MTracker = entry.runtime_data
    async_add_entities([ProblemSensor(entry, tracker), ConnectedSensor(entry, tracker)])

    # One per network whose state the app knows; a network added later gets its own.
    known: set[str] = set()

    @callback
    def _add_networks() -> None:
        new = [
            str(net["topic"])
            for net in tracker.networks()
            if net.get("topic") and net.get("state") in ("online", "offline") and net["topic"] not in known
        ][: MAX_NETWORK_SENSORS - len(known)]
        if new:
            known.update(new)
            async_add_entities(NetworkSensor(entry, tracker, topic) for topic in new)

    _add_networks()
    entry.async_on_unload(async_dispatcher_connect(hass, SIGNAL_UPDATED, _add_networks))
    async_setup_zha_entities(hass, entry, Platform.BINARY_SENSOR, async_add_entities)


class _TrackerBinary(BinarySensorEntity):
    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, entry, tracker: Z2MTracker, key: str) -> None:
        self._tracker = tracker
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        # The same fixed prefix as the summary sensors, so the IDs in the docs fit every install.
        self.entity_id = f"binary_sensor.z2m_device_tracker_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name="Shepherd",
            entry_type=DeviceEntryType.SERVICE,
            sw_version=VERSION,
        )

    @property
    def available(self) -> bool:
        return self._tracker.available

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(async_dispatcher_connect(self.hass, SIGNAL_UPDATED, self._refresh))

    @callback
    def _refresh(self) -> None:
        self.async_write_ha_state()


class ProblemSensor(_TrackerBinary):
    """On while at least one device needs attention (the same count as the Issues sensor)."""

    _attr_translation_key = "problem"
    _attr_device_class = BinarySensorDeviceClass.PROBLEM

    def __init__(self, entry, tracker: Z2MTracker) -> None:
        super().__init__(entry, tracker, "problem")

    def _warnings(self) -> list[dict]:
        return [issue for issue in self._tracker.issues() if issue.get("severity") == "warning"]

    @property
    def is_on(self) -> bool:
        return bool(self._warnings())

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        warnings = self._warnings()
        return {
            "count": len(warnings),
            "critical": sum(1 for issue in warnings if issue.get("critical")),
            "devices": sorted({str(issue.get("name")) for issue in warnings if issue.get("name")})[:25],
        }


class ConnectedSensor(_TrackerBinary):
    """On while the app answers. Stays available and turns off when it has been silent for 5 minutes,
    so an automation in Home Assistant can say that Shepherd stopped: the app can't report its own death."""

    _attr_translation_key = "connected"
    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, entry, tracker: Z2MTracker) -> None:
        super().__init__(entry, tracker, "connected")

    @property
    def available(self) -> bool:
        return True

    @property
    def is_on(self) -> bool:
        return self._tracker.connected

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()

        @callback
        def _tick(_now: Any) -> None:
            self.async_write_ha_state()

        self.async_on_remove(async_track_time_interval(self.hass, _tick, CONNECTED_CHECK))


class NetworkSensor(_TrackerBinary):
    """On while the app sees this network online."""

    _attr_translation_key = "network"
    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY

    def __init__(self, entry, tracker: Z2MTracker, topic: str) -> None:
        super().__init__(entry, tracker, f"network_{slugify(topic)}")
        self._topic = topic
        self._attr_translation_placeholders = {"network": network_label(topic)}

    def _network(self) -> dict | None:
        return next((net for net in self._tracker.networks() if net.get("topic") == self._topic), None)

    @property
    def available(self) -> bool:
        net = self._network()
        return self._tracker.available and net is not None and net.get("state") in ("online", "offline")

    @property
    def is_on(self) -> bool | None:
        net = self._network()
        return net.get("state") == "online" if net else None
