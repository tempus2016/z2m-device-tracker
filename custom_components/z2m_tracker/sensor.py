"""Summary sensors for Shepherd."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util
from homeassistant.util import slugify

from .batteries import due_within, to_replace_within
from .const import DOMAIN, SIGNAL_UPDATED, VERSION
from .tracker import Z2MTracker
from .zha_entities import async_setup_zha_entities


async def async_setup_entry(hass: HomeAssistant, entry, async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    tracker: Z2MTracker = entry.runtime_data
    async_add_entities(
        [
            CountSensor(entry, tracker, "active", "mdi:zigbee"),
            CountSensor(entry, tracker, "offline", "mdi:lan-disconnect"),
            CountSensor(entry, tracker, "removed", "mdi:archive-outline"),
            LastEventSensor(entry, tracker),
            IssuesSensor(entry, tracker),
            NextBatterySensor(entry, tracker),
            BatteriesDueSensor(entry, tracker),
        ]
    )

    # One stock sensor per battery type the app keeps a count for; a type added later gets its own.
    known: set[str] = set()

    @callback
    def _add_stock() -> None:
        new = [btype for btype in tracker.battery_stock() if btype not in known][: MAX_STOCK_SENSORS - len(known)]
        if new:
            known.update(new)
            async_add_entities(BatteryStockSensor(entry, tracker, btype) for btype in new)

    _add_stock()
    entry.async_on_unload(async_dispatcher_connect(hass, SIGNAL_UPDATED, _add_stock))
    async_setup_zha_entities(hass, entry, Platform.SENSOR, async_add_entities)


# A device that needs a battery within this many days counts as due.
DUE_DAYS = 30
MAX_STOCK_SENSORS = 40


class _TrackerEntity(SensorEntity):
    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, entry, tracker: Z2MTracker, key: str) -> None:
        self._tracker = tracker
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        # Fixed entity IDs, as before the rename to Shepherd, so new installs match the docs and older ones.
        # Existing installs keep whatever ID the entity registry already holds.
        object_id = f"{key}_devices" if key in ("active", "offline", "removed") else key
        self.entity_id = f"sensor.z2m_device_tracker_{object_id}"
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


class CountSensor(_TrackerEntity):
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = "devices"

    def __init__(self, entry, tracker: Z2MTracker, key: str, icon: str) -> None:
        super().__init__(entry, tracker, key)
        self._key = key
        # The name comes from the translations (entity.sensor.<key>_devices).
        self._attr_translation_key = f"{key}_devices"
        self._attr_icon = icon

    @property
    def native_value(self) -> int:
        return self._tracker.counts()[self._key]

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        if self._key == "offline":
            return {"devices": self._tracker.offline_names()}
        return None


class LastEventSensor(_TrackerEntity):
    _attr_translation_key = "last_event"
    _attr_icon = "mdi:history"

    def __init__(self, entry, tracker: Z2MTracker) -> None:
        super().__init__(entry, tracker, "last_event")

    @property
    def native_value(self) -> str | None:
        event = self._tracker.last_event()
        if not event:
            return None
        text = f"{event['kind']}: {event.get('name') or event['ieee']}"
        return text[:255]

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        return self._tracker.last_event()


class IssuesSensor(_TrackerEntity):
    """Devices that need attention, as found by the app's health checks."""

    _attr_translation_key = "issues"
    _attr_icon = "mdi:alert-circle-outline"
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = "issues"

    def __init__(self, entry, tracker: Z2MTracker) -> None:
        super().__init__(entry, tracker, "issues")

    @property
    def native_value(self) -> int:
        return sum(1 for issue in self._tracker.issues() if issue.get("severity") == "warning")

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        issues = self._tracker.issues()
        return {
            "warnings": [
                {
                    "device": i.get("name"),
                    "issue": i.get("label"),
                    "detail": i.get("detail"),
                    "critical": bool(i.get("critical")),
                }
                for i in issues
                if i.get("severity") == "warning"
            ][:25],
            "info_count": sum(1 for i in issues if i.get("severity") != "warning"),
        }


class NextBatterySensor(_TrackerEntity):
    """The day the next battery is due, with the device it is for."""

    _attr_translation_key = "next_battery_due"
    _attr_icon = "mdi:battery-clock-outline"
    _attr_device_class = SensorDeviceClass.DATE

    def __init__(self, entry, tracker: Z2MTracker) -> None:
        super().__init__(entry, tracker, "next_battery_due")

    def _next(self) -> dict | None:
        # A year ahead: far enough to always name the next one when any device has an estimate.
        due = due_within(self._tracker.data, 365, self._tracker.battery_alert_percent())
        return due[0] if due else None

    @property
    def native_value(self) -> date | None:
        item = self._next()
        return dt_util.now().date() + timedelta(days=item["days"]) if item else None

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        item = self._next()
        if not item:
            return None
        return {
            "device": item["name"],
            "battery_type": item["type"],
            "quantity": item["quantity"],
            "days": item["days"],
        }


class BatteriesDueSensor(_TrackerEntity):
    """How many devices need a new battery within DUE_DAYS days. Rechargeable devices don't count."""

    _attr_translation_key = "batteries_due"
    _attr_icon = "mdi:battery-alert-variant-outline"
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = "devices"

    def __init__(self, entry, tracker: Z2MTracker) -> None:
        super().__init__(entry, tracker, "batteries_due")

    def _due(self) -> list[dict]:
        return to_replace_within(self._tracker.data, DUE_DAYS, self._tracker.battery_alert_percent())

    @property
    def native_value(self) -> int:
        return len(self._due())

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        due = self._due()
        needed: dict[str, int] = {}
        for item in due:
            needed[item["type"]] = needed.get(item["type"], 0) + item["quantity"]
        return {
            "devices": [{"device": i["name"], "days": i["days"], "battery_type": i["type"]} for i in due][:25],
            "needed": needed,
        }


class BatteryStockSensor(_TrackerEntity):
    """Spare batteries of one type, as counted in the app."""

    _attr_translation_key = "battery_stock"
    _attr_icon = "mdi:package-variant-closed"
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = "batteries"

    def __init__(self, entry, tracker: Z2MTracker, btype: str) -> None:
        super().__init__(entry, tracker, f"battery_stock_{slugify(btype)}")
        self._type = btype
        self._attr_translation_placeholders = {"type": btype}

    @property
    def available(self) -> bool:
        # A type the app no longer counts has no number to show.
        return self._tracker.available and self._type in self._tracker.battery_stock()

    @property
    def native_value(self) -> int | None:
        return self._tracker.battery_stock().get(self._type)
