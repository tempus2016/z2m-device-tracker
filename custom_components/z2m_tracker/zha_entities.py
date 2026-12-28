"""Shepherd's entities on ZHA devices, shown on the ZHA device's own page.

They are attached the way Home Assistant's helpers (derivative, threshold) do it: `device_entry` is set
on the entity and there is no `device_info`. That links the entity to the device without making this
integration's config entry an owner of it. Never add `device_info` here: with ZHA's identifiers it would
co-own the device. Home Assistant only unlinks such an entity when its device is removed, so removing it
is done here. Which entities a device gets is in zha_sensors.py."""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.components.button import ButtonEntity
from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.const import MAJOR_VERSION, MINOR_VERSION, PERCENTAGE, EntityCategory, Platform, UnitOfTime
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from . import zha_sensors as rules
from .const import SIGNAL_UPDATED
from .services import async_require_admin
from .tracker import TrackerAppError, Z2MTracker

_LOGGER = logging.getLogger(__name__)


def _zha_devices(hass: HomeAssistant) -> dict[str, dr.DeviceEntry]:
    """ZHA's own devices by the app's address. Looked up through ZHA's config entry: only that entry's
    device is the one to attach to, whatever else knows the same address."""
    registry = dr.async_get(hass)
    found: dict[str, dr.DeviceEntry] = {}
    for entry in hass.config_entries.async_entries(rules.ZHA):
        for device in dr.async_entries_for_config_entry(registry, entry.entry_id):
            if ieee := rules.zha_ieee(device.identifiers):
                found[ieee] = device
    return found


@callback
def async_setup_zha_entities(
    hass: HomeAssistant, entry, domain: Platform, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Keep one platform's entities in step with the app's ZHA devices and Home Assistant's."""
    tracker: Z2MTracker = entry.runtime_data
    classes = {key: cls for key, cls in ENTITIES.items() if cls.domain == domain}
    registry = er.async_get(hass)
    can_attach = rules.supported(MAJOR_VERSION, MINOR_VERSION)
    if not can_attach:
        _LOGGER.debug("No entities on ZHA devices: they need Home Assistant %d.%d or newer", *rules.MIN_HA)
    # Unique id -> the Home Assistant device its entity is on.
    added: dict[str, str] = {}

    @callback
    def _remove(unique_id: str) -> None:
        added.pop(unique_id, None)
        if entity_id := registry.async_get_entity_id(domain, entry.domain, unique_id):
            registry.async_remove(entity_id)

    @callback
    def _sync() -> None:
        if not tracker.available:
            # Nothing is known about the devices: leave what is there.
            return
        devices = _zha_devices(hass) if can_attach else {}
        wanted = {
            unique_id: (ieee, key)
            for unique_id, (ieee, key) in rules.wanted(tracker.data).items()
            if key in classes and ieee in devices
        }
        # From the registry rather than from `added`: a device can go while this integration isn't loaded.
        for entity in er.async_entries_for_config_entry(registry, entry.entry_id):
            if (
                entity.domain == domain
                and entity.unique_id.startswith(rules.UNIQUE_PREFIX)
                and entity.unique_id not in wanted
            ):
                _remove(entity.unique_id)
        new = []
        for unique_id, (ieee, key) in wanted.items():
            if unique_id not in added:
                added[unique_id] = devices[ieee].id
                new.append(classes[key](tracker, devices[ieee], unique_id, ieee, key))
        if new:
            async_add_entities(new)

    @callback
    def _device_changed(event: Event[dr.EventDeviceRegistryUpdatedData]) -> None:
        action, device_id = event.data["action"], event.data["device_id"]
        if action == "remove":
            # Home Assistant unlinks the entities first, in events that are still on their way to them now:
            # an entity already gone from the registry would trip over its own.
            for unique_id in [uid for uid, on in added.items() if on == device_id]:
                hass.loop.call_soon(_remove, unique_id)
        elif action == "create":
            device = dr.async_get(hass).async_get(device_id)
            if device and rules.zha_ieee(device.identifiers):
                _sync()

    _sync()
    entry.async_on_unload(async_dispatcher_connect(hass, SIGNAL_UPDATED, _sync))
    entry.async_on_unload(hass.bus.async_listen(dr.EVENT_DEVICE_REGISTRY_UPDATED, _device_changed))


class _ZhaDeviceEntity(Entity):
    """An entity on a ZHA device. No device_info, see the top of this file."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    domain: Platform

    def __init__(self, tracker: Z2MTracker, device: dr.DeviceEntry, unique_id: str, ieee: str, key: str) -> None:
        self._tracker = tracker
        self._ieee = ieee
        self._key = key
        self.device_entry = device
        self._attr_unique_id = unique_id
        self._attr_translation_key = f"zha_{key}"
        self._read()
        self._shown = self._showing()

    @property
    def _record(self) -> dict:
        return self._tracker.data["devices"].get(self._ieee) or {}

    @property
    def available(self) -> bool:
        return self._tracker.available and bool(self._record)

    def _value(self) -> Any:
        return rules.value(self._key, self._record, self._tracker.data["devices"])

    def _read(self) -> None:
        """Take the entity's state from the app's data."""

    def _showing(self) -> Any:
        """Everything the state is made of, to tell whether it changed."""
        return self.available

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(async_dispatcher_connect(self.hass, SIGNAL_UPDATED, self._refresh))

    @callback
    def _refresh(self) -> None:
        """Write the state only when it changed, as the app does for its MQTT entities: the signal comes
        for every device whenever anything changed."""
        self._read()
        showing = self._showing()
        if showing != self._shown:
            self._shown = showing
            self.async_write_ha_state()


class _ZhaBinarySensor(_ZhaDeviceEntity, BinarySensorEntity):
    domain = Platform.BINARY_SENSOR
    _attr_device_class = BinarySensorDeviceClass.PROBLEM

    def _read(self) -> None:
        self._attr_is_on = self._value()

    def _showing(self) -> Any:
        return self.available, self._attr_is_on


class AttentionSensor(_ZhaBinarySensor):
    """On while the device has a warning."""

    # Texts with ages in them: fine to show, not worth keeping a history of.
    _unrecorded_attributes = frozenset({"issues"})

    def _read(self) -> None:
        super()._read()
        self._attr_extra_state_attributes = {"issues": rules.issue_texts(self._record)}

    def _showing(self) -> Any:
        return *super()._showing(), self._attr_extra_state_attributes["issues"]


class FrozenSensor(_ZhaBinarySensor):
    """On while a reading is frozen."""

    _attr_icon = "mdi:snowflake-alert"


class _ZhaSensor(_ZhaDeviceEntity, SensorEntity):
    domain = Platform.SENSOR
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_entity_registry_enabled_default = False

    def _read(self) -> None:
        self._attr_native_value = self._value()

    def _showing(self) -> Any:
        return self.available, self._attr_native_value


class SignalSensor(_ZhaSensor):
    _attr_icon = "mdi:signal"
    _attr_state_class = SensorStateClass.MEASUREMENT


class UptimeSensor(_ZhaSensor):
    _attr_icon = "mdi:percent-circle-outline"
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_state_class = SensorStateClass.MEASUREMENT


class BatteryDaysSensor(_ZhaSensor):
    _attr_icon = "mdi:battery-clock"
    _attr_device_class = SensorDeviceClass.DURATION
    _attr_native_unit_of_measurement = UnitOfTime.DAYS
    _attr_state_class = SensorStateClass.MEASUREMENT


class BatteryLastReplacedSensor(_ZhaSensor):
    _attr_icon = "mdi:battery-clock-outline"
    _attr_device_class = SensorDeviceClass.DATE
    _attr_entity_registry_enabled_default = True


class BatteryTypeSensor(_ZhaSensor):
    _attr_icon = "mdi:battery-unknown"


class ParentSensor(_ZhaSensor):
    _attr_icon = "mdi:router-wireless"


class BatteryReplacedButton(_ZhaDeviceEntity, ButtonEntity):
    """Records a battery change dated today."""

    domain = Platform.BUTTON
    _attr_icon = "mdi:battery-sync"
    _attr_entity_category = EntityCategory.CONFIG
    _sending = False

    async def async_press(self) -> None:
        # An admin action, like the battery_replaced action and the to-do list.
        await async_require_admin(self.hass, self._context.user_id if self._context else None)
        today = dt_util.now().date().isoformat()
        if self._sending or rules.button_pressed_on(self._record, today):
            _LOGGER.info("The battery change of %s is already recorded today", self.entity_id)
            return
        self._sending = True
        try:
            await self._tracker.async_battery_replaced(self._ieee, today, rules.BUTTON_NOTE)
        except TrackerAppError as err:
            raise HomeAssistantError(f"Shepherd app error: {err}") from err
        finally:
            self._sending = False


ENTITIES: dict[str, Callable[..., _ZhaDeviceEntity]] = {
    rules.ATTENTION: AttentionSensor,
    rules.FROZEN: FrozenSensor,
    rules.LQI_24H: SignalSensor,
    rules.UPTIME_30D: UptimeSensor,
    rules.BATTERY_DAYS: BatteryDaysSensor,
    rules.BATTERY_LAST_REPLACED: BatteryLastReplacedSensor,
    rules.BATTERY_TYPE: BatteryTypeSensor,
    rules.PARENT: ParentSensor,
    rules.BATTERY_REPLACED: BatteryReplacedButton,
}
