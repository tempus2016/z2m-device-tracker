"""Zigbee devices behind another maker's hub, a Philips Hue bridge or a deCONZ gateway, each kind as one
network ("hue", "deconz").

Read-only, through Home Assistant's registries and states (see ha_devices.py). The hub itself is never
contacted. Home Assistant gives no link quality, route or firmware update for these devices, so none is
shown. What it does give, from its hue and deconz integrations:

- both: name, maker, model, firmware version, area, and whether each entity is available. Their entities
  follow what the hub says about reaching the device.
- battery: a battery sensor. A Hue bridge of the first generation (API v1) gives a motion sensor's level
  only as the `battery_level` attribute. deCONZ also has "low battery" binary sensors.
- Hue API v2 only: a "Zigbee connectivity" sensor, switched off by default. It is always available, also
  when the device isn't, so it never counts as a sign of life.

The time shown is when a value last changed (`last_updated`), not when the device was last heard: a Hue v1
bridge is read every 5 seconds and "reports" the same values each time. So these devices have no reporting
rhythm and no check for silence.

Device keys: a prefix no Zigbee radio uses (one per kind of hub) plus 12 hex characters of a hash of the
device's Zigbee address. The same address in Zigbee2MQTT or ZHA is therefore always another device here. The
real address is kept as a detail.
"""

from __future__ import annotations

import hashlib
import re
import threading
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from ha_devices import (
    POLL_SECONDS,
    HaDeviceSource,
    _float,
    _iso,
    _ts,
    device_entries,
    has_connection,
    pick_devices,
    source_ids,
)
from ha_parts import whole_devices


@dataclass(frozen=True)
class Hub:
    instance: str  # the network's name, its switch in the app's options and its Home Assistant integration
    key_prefix: str
    label: str


HUBS: dict[str, Hub] = {
    "hue": Hub("hue", "0xff48", "Philips Hue"),
    "deconz": Hub("deconz", "0xff64", "deCONZ"),
}

_IEEE_RE = re.compile(r"(?:[0-9a-f]{2}:){7}[0-9a-f]{2}")
DECONZ_GROUP = "deCONZ group"
# The states of Hue's Zigbee connectivity sensor.
LINK_STATES = frozenset(
    {"connected", "disconnected", "connectivity_issue", "unidirectional_incoming", "pending_discovery"}
)
# With this many devices all unavailable at once the hub is down, not each device: one problem, not one each.
ALL_DOWN_MIN = 5


class HubUnavailable(RuntimeError):
    """The integration isn't loaded, or nothing behind the hub can be reached."""


def ieee_of(device: dict) -> str | None:
    """The device's Zigbee address: its "zigbee" connection, else the identifier of a Hue v1 device."""
    values = [has_connection(device, "zigbee")]
    values += [str(i[1]) for i in device.get("identifiers") or [] if isinstance(i, (list, tuple)) and len(i) == 2]
    return next((v.lower() for v in values if v and _IEEE_RE.fullmatch(v.lower())), None)


def _owned(device: Any, domain: str) -> bool:
    return isinstance(device, dict) and any(
        isinstance(i, (list, tuple)) and len(i) == 2 and i[0] == domain for i in device.get("identifiers") or []
    )


def _bridges(registry: list[dict], domain: str) -> set[str]:
    """The hubs' own registry devices: what the others hang off, and a Hue bridge with nothing on it."""
    mine = [d for d in registry if _owned(d, domain)]
    parents = {d.get("via_device_id") for d in mine} - {None}
    return parents | {d["id"] for d in mine if d.get("id") and has_connection(d, "mac")}


def _skipped(device: dict) -> bool:
    """Not a Zigbee device: a Hue room or zone, the deCONZ gateway (services), or a deCONZ group."""
    return device.get("entry_type") == "service" or device.get("model") == DECONZ_GROUP


def _list(value: Any) -> list[dict]:
    return [v for v in value if isinstance(v, dict)] if isinstance(value, list) else []


def found(registry: list[dict]) -> dict[str, int]:
    """How many devices each hub integration has in Home Assistant, for hubs with any."""
    registry, _ = whole_devices(registry, [])
    out = {}
    for domain in HUBS:
        bridges = _bridges(registry, domain)
        n = sum(
            _owned(d, domain) and d.get("id") not in bridges and not _skipped(d) and not d.get("disabled_by")
            for d in registry
        )
        if n:
            out[domain] = n
    return out


def with_keys(devices: list[dict], prefix: str) -> list[dict]:
    """Each device with its tracker key ("_key"). A second device with an address already used (the same
    one left behind on another bridge) gets its key from its Home Assistant id."""
    out, used = [], set()
    for device in devices:
        ieee = ieee_of(device)
        for source in (ieee, device.get("id")):
            if not source:
                continue
            key = prefix + hashlib.sha1(str(source).encode("utf-8"), usedforsecurity=False).hexdigest()[:12]
            if key not in used:
                used.add(key)
                out.append({**device, "_key": key, "_ieee": ieee})
                break
    return out


def own_entities(entities: list[dict], domain: str) -> list[dict]:
    """The switched-on entities of the hub's own integration. Another integration's helpers on the same
    device (a battery note, a power estimate) say nothing about reaching it."""
    return [
        e for e in _list(entities) if e.get("platform") == domain and e.get("device_id") and not e.get("disabled_by")
    ]


def hub_readings(entities: list[dict], states: list[dict]) -> dict[str, dict]:
    """Per Home Assistant device id, from own_entities(): available, battery (%), battery_low, link (Hue's
    connectivity state), values (entity id to state) and changed_at (when one of them last changed)."""
    state_of = {s.get("entity_id"): s for s in _list(states)}
    out: dict[str, dict] = {}
    for entity in entities:
        state = state_of.get(entity.get("entity_id"))
        if not state:
            continue
        reading = out.setdefault(
            entity["device_id"],
            {"available": None, "battery": None, "battery_low": None, "link": None, "values": {}, "changed_at": None},
        )
        value, attrs = state.get("state"), state.get("attributes") or {}
        if entity.get("translation_key") == "zigbee_connectivity":
            reading["link"] = value if value in LINK_STATES else None
            continue
        # "unknown" is an available entity without a value yet: a button nobody pressed since the restart.
        reading["available"] = bool(reading["available"]) or value != "unavailable"
        if value in ("unavailable", "unknown", None):
            continue
        reading["values"][entity["entity_id"]] = value
        at = _ts(state.get("last_updated"))
        if at:
            reading["changed_at"] = max(at, reading["changed_at"] or 0)
        if attrs.get("device_class") == "battery":
            if str(entity["entity_id"]).startswith("binary_sensor."):
                reading["battery_low"] = value == "on"
            elif attrs.get("unit_of_measurement") == "%":
                reading["battery"] = _float(value)
        elif reading["battery"] is None:
            reading["battery"] = _float(attrs.get("battery_level"))
    for reading in out.values():
        if reading["available"] is None and reading["link"]:
            reading["available"] = reading["link"] == "connected"
    return out


class HubSource(HaDeviceSource):
    """Feeds the tracker the devices of one kind of hub under its own network."""

    def __init__(
        self,
        hub: Hub,
        tracker: Any,
        connect: Callable[[], Any],
        stop_event: threading.Event,
        poll_seconds: int = POLL_SECONDS,
    ) -> None:
        super().__init__(tracker, connect, stop_event, hub.instance, poll_seconds)
        self.hub = hub
        self.label = f"{hub.label} devices"
        self.areas: dict[str, str] = {}
        self._areas_at: float | None = None
        self._last: dict[str, float] = {}
        self._values: dict[str, dict] = {}
        # After a gap (Home Assistant restarted) every entity looks just changed.
        self._after_gap = True

    def read(self, ws: Any) -> tuple[list[dict], list[dict], list[dict]]:
        entries, registry, entities = super().read(ws)
        if self._areas_at != self._registry[0]:
            rows = _list(self._call(ws, {"type": "config/area_registry/list"}))
            self.areas = {r["area_id"]: str(r.get("name") or "") for r in rows if r.get("area_id")}
            self._areas_at = self._registry[0]
        return entries, *whole_devices(registry, entities)

    def select(
        self, entries: list[dict], registry: list[dict], entities: list[dict] | None = None
    ) -> tuple[list[dict], set[str]]:
        """The hub's devices that have an entity of its integration switched on. Raises HubUnavailable when
        the integration is set up but not loaded: its devices are then unread, not offline."""
        domain = self.hub.instance
        # A discovered hub the user chose to ignore, or one switched off, isn't set up.
        mine = [
            e
            for e in _list(entries)
            if e.get("domain") == domain and e.get("source") != "ignore" and not e.get("disabled_by")
        ]
        if mine and not any(e.get("state") == "loaded" for e in mine):
            raise HubUnavailable(f"Home Assistant's {self.hub.label} integration isn't loaded")
        registry = _list(registry)
        bridges = _bridges(registry, domain)
        read = {e["device_id"] for e in own_entities(entities or [], domain)}
        picked = pick_devices(
            registry,
            {e["entry_id"]: domain for e in mine if e.get("entry_id")},
            {domain},
            lambda d: d.get("id") in bridges or d.get("id") not in read or _skipped(d),
        )
        # Their parent is the hub, whose name, model and firmware aren't theirs.
        return with_keys([{k: v for k, v in d.items() if k != "_parent"} for d in picked], self.hub.key_prefix), set()

    def poll(self, ws: Any) -> int:
        entries, registry, entities = self.read(ws)
        devices, paused = self.select(entries, registry, entities)
        own = own_entities(entities, self.hub.instance)
        readings = hub_readings(own, self.states(ws, devices, own))
        known = [r["available"] for d in devices if (r := readings.get(d["id"])) and r["available"] is not None]
        if len(known) >= ALL_DOWN_MIN and not any(known):
            raise HubUnavailable("every device is unavailable in Home Assistant")
        self.apply(devices, readings, paused)
        return len(devices)

    def apply(self, devices: list[dict] | None, readings: dict[str, dict], paused: set[str]) -> None:
        if devices is None:
            self._mark(False)
            self._after_gap = True
            return
        self._mark(True)
        name_of, tracker = self.instance, self.tracker
        tracker.set_source_ids(name_of, source_ids(devices, lambda d: d["_key"]))
        listed = device_entries(devices, self.hub.key_prefix)
        for entry, device in zip(listed, devices, strict=True):
            entry["model_id"] = device.get("model_id") or None
            reading = readings.get(device["id"]) or {}
            if reading.get("battery") is not None or reading.get("battery_low") is not None:
                entry["power_source"] = "Battery"
        tracker.apply_device_list(name_of, listed)
        for entry, device in zip(listed, devices, strict=True):
            key, name = entry["ieee_address"], entry["friendly_name"]
            reading = readings.get(device["id"]) or {}
            area = self.areas.get(device.get("area_id") or "") or None
            tracker.set_hub_detail(key, area, {"address": device["_ieee"], "link": reading.get("link")})
            if isinstance(reading.get("available"), bool):
                tracker.apply_availability(name_of, name, "online" if reading["available"] else "offline")
            at, values = reading.get("changed_at"), reading.get("values") or {}
            if not at or at == self._last.get(key):
                continue
            self._last[key] = at
            before = self._values.get(key)
            self._values[key] = values
            if self._after_gap and before == values:
                continue  # the same values set again when Home Assistant came back
            payload = {"last_seen": _iso(at)}
            payload |= {k: reading[k] for k in ("battery", "battery_low") if reading.get(k) is not None}
            tracker.apply_state(name_of, name, payload, rhythm=False)
        self._after_gap = False
