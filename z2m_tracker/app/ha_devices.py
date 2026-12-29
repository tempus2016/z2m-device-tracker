"""Devices of any Home Assistant integration, read from HA's registries and states.

The shared core of the sources read through Home Assistant's device registry (Wi-Fi, Bluetooth, the hubs of
hub_devices.py and the user's picks of picked.py). The functions here are pure: they take what the websocket
returned and give the shapes the tracker understands from Zigbee2MQTT, the way matter.py does for Matter.

Device keys: the tracker keys devices by a 64-bit Zigbee address. A device here gets a 2-byte prefix
no Zigbee radio uses (one per source) plus its MAC address, or 12 hex characters of a hash of its
Home Assistant device id when HA knows no MAC.
"""

from __future__ import annotations

import hashlib
import ipaddress
import json
import logging
import threading
import time
from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlsplit

import wifi_detail

_LOGGER = logging.getLogger(__name__)

POLL_SECONDS = 60
RETRY_SECONDS = 30
RECV_TIMEOUT = 5
CALL_TIMEOUT = 60
REGISTRY_REFRESH_SECONDS = 600
# Asks Home Assistant for the states of the chosen entities only (`ids`), in the shape get_states
# gives. Reading every state of the house each minute is megabytes on a large install.
STATES_TEMPLATE = (
    "{% set ns = namespace(out=[]) %}{% for e in ids %}{% set s = states[e] %}{% if s %}"
    "{% set ns.out = ns.out + [{'entity_id': e, 'state': s.state,"
    " 'last_reported': s.last_reported.isoformat() if s.last_reported else '',"
    " 'last_updated': s.last_updated.isoformat() if s.last_updated else '',"
    " 'last_changed': s.last_changed.isoformat() if s.last_changed else '',"
    " 'attributes': {'friendly_name': s.attributes.friendly_name | default('', true),"
    " 'device_class': s.attributes.device_class | default('', true),"
    " 'unit_of_measurement': s.attributes.unit_of_measurement | default('', true),"
    " 'source_type': s.attributes.source_type | default('', true), 'band': s.attributes.band | default('', true),"
    " 'connection': s.attributes.connection | default('', true),"
    " 'online_time': s.attributes.online_time | default('', true),"
    " 'battery_level': s.attributes.battery_level | default('', false),"
    " 'tx_rate': s.attributes.tx_rate | default('', true), 'rx_rate': s.attributes.rx_rate | default('', true),"
    " 'installed_version': s.attributes.installed_version | default(none),"
    " 'latest_version': s.attributes.latest_version | default(none),"
    " 'in_progress': s.attributes.in_progress | default(none),"
    " 'update_percentage': s.attributes.update_percentage | default(none)}}] %}"
    "{% endif %}{% endfor %}{{ ns.out | tojson }}"
)
DEAD_STATES = ("unavailable", "unknown", None)
# A timestamp sensor that says when the device last started, by entity id ending or by name/key.
BOOT_SUFFIXES = ("_uptime", "_last_restart")
BOOT_NAMES = ("uptime", "last_restart")


def _ts(value: Any) -> float | None:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    if isinstance(value, str) and value:
        try:
            return datetime.fromisoformat(value).timestamp()
        except ValueError:
            return None
    return None


def _iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, tz=timezone.utc).isoformat(timespec="seconds")


def _float(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number == number else None  # NaN is no reading


def owner_entries(device: dict) -> set[str]:
    """The config entries that own a device. HA 2026.8 gave each device one config_entry_id;
    config_entries goes in 2027.8."""
    owners = set(device.get("config_entries") or [])
    if device.get("config_entry_id"):
        owners.add(device["config_entry_id"])
    return owners


def domains_by_entry(entries: list[dict]) -> dict[str, str]:
    """Loaded config entries: entry_id to integration domain."""
    return {
        e["entry_id"]: e["domain"]
        for e in (entries if isinstance(entries, list) else [])
        if isinstance(e, dict) and e.get("state") == "loaded" and e.get("entry_id") and e.get("domain")
    }


def has_connection(device: dict, kind: str) -> str | None:
    """The value of a device's first [kind, value] connection, or None."""
    for conn in device.get("connections") or []:
        if isinstance(conn, (list, tuple)) and len(conn) == 2 and conn[0] == kind:
            return str(conn[1])
    return None


def device_key(prefix: str, device: dict, kind: str = "mac") -> str | None:
    """The tracker's key: prefix plus the MAC (12 hex) of the device's `kind` connection ("mac", or
    "bluetooth" for the Bluetooth source), else 12 hex of sha1 of the HA device id. A source that worked
    out its own key put it in "_key"."""
    if device.get("_key"):
        return device["_key"]
    mac = has_connection(device, kind)
    if mac:
        digits = "".join(c for c in mac.lower() if c in "0123456789abcdef")
        if len(digits) == 12:
            return prefix + digits
    if not device.get("id"):
        return None
    return prefix + hashlib.sha1(str(device["id"]).encode("utf-8"), usedforsecurity=False).hexdigest()[:12]


def _parent_finder(registry: list[dict]) -> Callable[[dict], dict | None]:
    """The device a sub-device hangs off: the one it is a part of (parent_device_id, see ha_parts.py), else
    its via_device_id, else the device whose identifier its own extends with "-<part>". A Shelly EM's "Channel 1" is ("shelly", "<MAC>-emeter_0") under
    ("shelly", "<MAC>"), with no via_device_id."""
    devices = [d for d in registry if isinstance(d, dict) and d.get("id")] if isinstance(registry, list) else []
    by_id = {d["id"]: d for d in devices}
    by_ident: dict[tuple[str, str], dict] = {}
    for d in devices:
        for ident in d.get("identifiers") or []:
            if isinstance(ident, (list, tuple)) and len(ident) == 2:
                by_ident.setdefault((str(ident[0]), str(ident[1])), d)

    def find(device: dict) -> dict | None:
        parent = by_id.get(device.get("parent_device_id")) or by_id.get(device.get("via_device_id"))
        if parent:
            return parent
        for ident in device.get("identifiers") or []:
            if isinstance(ident, (list, tuple)) and len(ident) == 2 and "-" in str(ident[1]):
                parent = by_ident.get((str(ident[0]), str(ident[1]).rsplit("-", 1)[0]))
                if parent and parent.get("id") != device.get("id"):
                    return parent
        return None

    return find


def _all_disabled(entities: list[dict] | None) -> set[str]:
    """The ids of devices that have entities and every one of them disabled: switched off in Home
    Assistant (a Shelly EM's unused second clamp), so never read."""
    seen: dict[str, bool] = {}
    for e in entities if isinstance(entities, list) else []:
        if isinstance(e, dict) and e.get("device_id"):
            seen[e["device_id"]] = seen.get(e["device_id"], True) and bool(e.get("disabled_by"))
    return {device_id for device_id, off in seen.items() if off}


def pick_devices(
    registry: list[dict],
    entry_domains: dict[str, str],
    domains: set[str],
    skip: Callable[[dict], bool],
    entities: list[dict] | None = None,
) -> list[dict]:
    """The registry's devices of the chosen integrations: not disabled, owned by a loaded entry whose
    domain is chosen, not skipped, and with entities not all disabled. Each gets "_domain", and a
    sub-device (a Shelly's "Channel 1") gets "_parent", the registry device it hangs off."""
    parent_of = _parent_finder(registry)
    unused = _all_disabled(entities)
    out = []
    for device in registry if isinstance(registry, list) else []:
        if not isinstance(device, dict) or device.get("disabled_by") or device.get("id") in unused:
            continue
        owned = sorted(entry_domains[e] for e in owner_entries(device) if entry_domains.get(e) in domains)
        if not owned or skip(device):
            continue
        parent = parent_of(device)
        out.append({**device, "_domain": owned[0], **({"_parent": parent} if parent else {})})
    return out


def source_ids(devices: list[dict], key_of: Callable[[dict], str | None]) -> dict[str, str]:
    """Home Assistant device id to tracker key, a merged device's other copies ("_also") included."""
    return {
        copy["id"]: key
        for device in devices
        for key in [key_of(device)]
        if key
        for copy in [device, *device.get("_also", [])]
        if copy.get("id")
    }


def _is_boot(entity: dict, attrs: dict) -> bool:
    # Home Assistant 2026.12 gave boot times their own class, "uptime": the time the device last
    # restarted, whatever the entity is called. Older cores use a timestamp sensor named for it.
    if attrs.get("device_class") == "uptime":
        return True
    if attrs.get("device_class") != "timestamp":
        return False
    entity_id = str(entity.get("entity_id") or "")
    names = {str(entity.get("original_name") or "").lower().replace(" ", "_"), str(entity.get("translation_key") or "")}
    return entity_id.endswith(BOOT_SUFFIXES) or bool(names & set(BOOT_NAMES))


UPTIME_UNITS = {"s": 1, "min": 60, "h": 3600, "d": 86400}


def _is_uptime(entity: dict, attrs: dict) -> bool:
    if attrs.get("device_class") != "duration" or attrs.get("unit_of_measurement") not in UPTIME_UNITS:
        return False
    names = {str(entity.get("original_name") or "").lower(), str(entity.get("translation_key") or "")}
    return str(entity.get("entity_id") or "").endswith("_uptime") or "uptime" in names


BANDS = {"2G": "2.4 GHz", "2.4G": "2.4 GHz", "5G": "5 GHz", "6G": "6 GHz"}


def router_link(state: dict) -> dict | None:
    """What a router's device_tracker says about a connected client (tplink_router and alike):
    the band, or "wired", the link rate in Mbit/s (the router gives kbit/s) and when this connection started (a timestamp,
    from the connection time the router counts). None when the tracker carries none of it."""
    attrs = state.get("attributes") or {}
    if attrs.get("source_type") not in (None, "", "router"):
        return None
    out: dict[str, Any] = {}
    connection = str(attrs.get("connection") or "").lower()
    band = BANDS.get(str(attrs.get("band") or "").upper())
    if connection == "wired":
        out["band"] = "wired"
    elif band:
        out["band"] = band
    rates = [r for r in (_float(attrs.get("tx_rate")), _float(attrs.get("rx_rate"))) if r]
    if rates:
        out["link_rate"] = round(max(rates) / 1000, 1)
    online = _float(attrs.get("online_time"))
    at = _ts(state.get("last_updated")) or _ts(state.get("last_reported"))
    if online is not None and online >= 0 and at:
        out["since"] = at - online
    return out or None


# A signal entity named like one of these is the Wi-Fi one when a device has several.
WIFI_SIGNAL_WORDS = ("wifi", "wi_fi", "wi-fi", "rssi")


def _signal(attrs: dict, value: Any) -> float | None:
    """A signal strength in dBm, from any integration. Percent scores (Tasmota's "RSSI") are not dBm."""
    if attrs.get("device_class") == "signal_strength" and attrs.get("unit_of_measurement") == "dBm":
        return _float(value)
    return None


def _wifi_named(entity: dict) -> bool:
    text = f"{entity.get('entity_id') or ''} {entity.get('original_name') or ''}".lower()
    return any(word in text for word in WIFI_SIGNAL_WORDS)


def readings(devices: list[dict], entities: list[dict], states: list[dict]) -> dict[str, dict]:
    """Per HA device id: last report, availability (None without entities that have a state), battery,
    Wi-Fi signal in dBm, boot time and whether a firmware update is waiting. "detail" has free memory
    (bytes), loop time (ms) and the last reset reason, one key per kind the device has an entity for
    (see wifi_detail.ENTITY_KINDS); the value is None while that entity says nothing.

    A device marked "_presence" (seen only by a router's client list) is read from its device_tracker
    alone: "home" is online and a report, "not_home" offline. Its other entities (traffic counters)
    update on every poll of the router whether the device is there or not. A signal sensor attached
    to it is still read for its value.

    With several dBm signal entities, one named for Wi-Fi wins, else the first in registry order."""
    by_device: dict[str, list[dict]] = {}
    for entity in entities if isinstance(entities, list) else []:
        if isinstance(entity, dict) and entity.get("device_id") and not entity.get("disabled_by"):
            by_device.setdefault(entity["device_id"], []).append(entity)
    state_of = {s.get("entity_id"): s for s in states if isinstance(s, dict)} if isinstance(states, list) else {}
    out: dict[str, dict] = {}
    for device in devices:
        reading: dict[str, Any] = {
            "last_reported": None,
            "available": None,
            "battery": None,
            "rssi": None,
            "boot": None,
            "update": None,
            "link": None,
            "detail": {},
        }
        live = dead = 0
        seen = []
        wifi_named = False
        presence = bool(device.get("_presence"))
        for entity in by_device.get(device.get("id"), []):
            state = state_of.get(entity.get("entity_id"))
            if not state:
                continue
            value = state.get("state")
            signal = _signal(state.get("attributes") or {}, value)
            if signal is not None and (reading["rssi"] is None or (not wifi_named and _wifi_named(entity))):
                reading["rssi"] = signal
                wifi_named = _wifi_named(entity)
            if str(entity.get("entity_id") or "").startswith("device_tracker.") and value == "home":
                link = router_link(state)
                if link:
                    reading["link"] = link
            if presence:
                if str(entity.get("entity_id") or "").startswith("device_tracker."):
                    if value == "home":
                        live += 1
                        at = _ts(state.get("last_reported")) or _ts(state.get("last_updated"))
                        if at:
                            seen.append(at)
                    elif value in ("not_home", "unavailable"):
                        dead += 1
                continue
            attrs = state.get("attributes") or {}
            # "unknown" (a button, an event, a sensor not reported yet) says nothing either way.
            if value == "unavailable":
                dead += 1
            elif value not in DEAD_STATES:
                live += 1
                at = _ts(state.get("last_reported")) or _ts(state.get("last_updated"))
                if at:
                    seen.append(at)
            if str(entity.get("entity_id") or "").startswith("update."):
                if value in ("on", "off"):
                    reading["update"] = bool(reading["update"]) or value == "on"
            elif attrs.get("device_class") == "battery" and attrs.get("unit_of_measurement") == "%":
                reading["battery"] = _float(value)
            elif attrs.get("device_class") == "signal_strength" and attrs.get("unit_of_measurement") == "dBm":
                pass  # read above, for router-only devices too
            elif _is_boot(entity, attrs):
                reading["boot"] = _ts(value)
            elif _is_uptime(entity, attrs):
                # ESPHome's default uptime sensor: seconds (or minutes, hours, days) since it started.
                seconds = _float(value)
                at = _ts(state.get("last_updated")) or _ts(state.get("last_reported"))
                if seconds is not None and at:
                    reading["boot"] = at - seconds * UPTIME_UNITS[attrs.get("unit_of_measurement")]
            else:
                kind = wifi_detail.kind_of(entity, attrs)
                # The first entity of a kind with a value wins (a device rarely has two).
                if kind and reading["detail"].get(kind) is None:
                    reading["detail"][kind] = wifi_detail.value_of(kind, value, attrs)
        if live or dead:
            reading["available"] = live > 0
        reading["last_reported"] = max(seen) if seen else None
        out[device.get("id")] = reading
    return out


def ip_of(device: dict) -> str | None:
    """The device's address from its configuration_url, when that is a local http(s) address."""
    url = device.get("configuration_url")
    if not isinstance(url, str):
        return None
    try:
        parts = urlsplit(url)
    except ValueError:
        return None
    host = parts.hostname
    if parts.scheme not in ("http", "https") or not host:
        return None
    if host.endswith(".local"):
        return host
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return None
    return host


def _own_name(device: dict) -> str:
    return str(device.get("name_by_user") or device.get("name") or device.get("model") or "Device")


def _name(device: dict) -> str:
    """A sub-device's name on its own ("Channel 1") says nothing, so it is led by its parent's name,
    unless it already starts with it."""
    own = _own_name(device)
    parent = device.get("_parent")
    if not isinstance(parent, dict):
        return own
    lead = _own_name(parent)
    return own if own.lower().startswith(lead.lower()) else f"{lead} {own}"


def parent_or_own(device: dict, key: str) -> Any:
    """A device's own value for key, else its parent's (a sub-device has no MAC, address or model)."""
    parent = device.get("_parent")
    return device.get(key) or (parent.get(key) if isinstance(parent, dict) else None)


def device_entries(devices: list[dict], prefix: str, kind: str = "mac") -> list[dict]:
    """The devices as Zigbee2MQTT's bridge/devices entries. Devices without a key are left out; a
    name two devices share gets the last 4 characters of the key."""
    keyed = [(device_key(prefix, d, kind), d) for d in devices]
    keyed = [(k, d) for k, d in keyed if k]
    names: dict[str, int] = {}
    for _, device in keyed:
        names[_name(device)] = names.get(_name(device), 0) + 1
    out = []
    for key, device in keyed:
        name = _name(device)
        if names[name] > 1:
            name = f"{name} ({key[-4:]})"
        out.append(
            {
                "ieee_address": key,
                "friendly_name": name,
                "type": "EndDevice",
                "interview_state": "SUCCESSFUL",
                "power_source": None,
                "manufacturer": parent_or_own(device, "manufacturer"),
                "model_id": parent_or_own(device, "model"),
                "software_build_id": parent_or_own(device, "sw_version"),
                "definition": {
                    "model": parent_or_own(device, "model"),
                    "vendor": parent_or_own(device, "manufacturer"),
                },
            }
        )
    return out


def _is_timeout(err: Exception) -> bool:
    return "timed out" in str(err).lower() or type(err).__name__ in ("TimeoutError", "WebSocketTimeoutException")


class HaDeviceSource:
    """Reads devices from Home Assistant's registries over its websocket and feeds the tracker as one
    network. Subclasses choose the devices (select) and feed them (apply). Read-only.

    The loop matches matter.MatterSource: a read every poll_seconds, the registries refreshed every
    REGISTRY_REFRESH_SECONDS, a failed read marks the network offline (once) and retries every
    RETRY_SECONDS, and the socket is read between polls so Home Assistant's pings are answered."""

    label = "Home Assistant devices"

    def __init__(
        self,
        tracker: Any,
        connect: Callable[[], Any],
        stop_event: threading.Event,
        instance: str,
        poll_seconds: int = POLL_SECONDS,
    ) -> None:
        self.tracker = tracker
        self.connect = connect
        self.stop_event = stop_event
        self.instance = instance
        self.poll_seconds = poll_seconds
        self._online: bool | None = None
        self._next_id = 0
        self._logged_down = False
        self._registry: tuple[float, list[dict], list[dict]] = (0.0, [], [])
        # None until tried; False once the short read failed, then every state is read.
        self.template_states: bool | None = None

    # ------------------------------------------------------------ for subclasses
    def select(
        self, entries: list[dict], registry: list[dict], entities: list[dict] | None = None
    ) -> tuple[list[dict], set[str]]:
        """The devices to read (from pick_devices) and the keys of devices known but not read now."""
        raise NotImplementedError

    def apply(self, devices: list[dict] | None, readings: dict[str, dict], paused: set[str]) -> None:
        """One read. None (a failed read) only marks the network offline."""
        raise NotImplementedError

    def other(self, message: dict) -> None:
        """A message that isn't the answer being waited for: a subscription's event. Ignored here; a
        source that holds subscriptions (Bluetooth) reads its events."""

    def _mark(self, online: bool) -> bool:
        """Tell the tracker the network's state when it changed. True when it did."""
        if self._online is online:
            return False
        self.tracker.set_bridge_state(self.instance, "online" if online else "offline")
        self._online = online
        return True

    # ------------------------------------------------------------ Home Assistant's websocket
    def run(self) -> None:
        while not self.stop_event.is_set():
            ws = None
            try:
                ws = self.connect()
                self._session(ws)
            except Exception as err:  # noqa: BLE001 - keep reading whatever went wrong
                if self.stop_event.is_set():
                    break
                if not self._logged_down:
                    _LOGGER.warning("Reading %s failed (%s: %s); retrying", self.label, type(err).__name__, err)
                    self._logged_down = True
                self.apply(None, {}, set())
            finally:
                if ws is not None:
                    try:
                        ws.close()
                    except Exception:  # noqa: BLE001 - already broken
                        pass
            self.stop_event.wait(RETRY_SECONDS)

    def _call(self, ws: Any, message: dict) -> Any:
        self._next_id += 1
        wanted = self._next_id
        ws.send(json.dumps({"id": wanted, **message}))
        deadline = time.monotonic() + CALL_TIMEOUT
        while not self.stop_event.is_set():
            if time.monotonic() >= deadline:
                raise TimeoutError(f"no reply to {message['type']}")
            try:
                reply = json.loads(ws.recv())
            except Exception as err:
                if _is_timeout(err):
                    continue
                raise
            if reply.get("id") != wanted:
                self.other(reply)
                continue
            if not reply.get("success"):
                raise RuntimeError((reply.get("error") or {}).get("message") or "error")
            return reply.get("result")
        return None

    def read(self, ws: Any) -> tuple[list[dict], list[dict], list[dict]]:
        """Config entries, device registry and entity registry (the registries cached)."""
        entries = self._call(ws, {"type": "config_entries/get"}) or []
        at, registry, entities = self._registry
        if time.monotonic() - at >= REGISTRY_REFRESH_SECONDS or not registry:
            registry = self._call(ws, {"type": "config/device_registry/list"}) or []
            entities = self._call(ws, {"type": "config/entity_registry/list"}) or []
            self._registry = (time.monotonic(), registry, entities)
        return entries, registry, entities

    def states(self, ws: Any, devices: list[dict], entities: list[dict]) -> list[dict]:
        """The chosen devices' entity states when Home Assistant can give those alone, every state otherwise."""
        if self.template_states is not False:
            device_ids = {d.get("id") for d in devices}
            ids = sorted(
                e["entity_id"]
                for e in entities
                if isinstance(e, dict)
                and e.get("device_id") in device_ids
                and isinstance(e.get("entity_id"), str)
                and not e.get("disabled_by")
            )
            if not ids:
                return []
            try:
                rows = self._render(ws, ids)
                if rows and not any(row.get("last_reported") for row in rows):
                    raise ValueError("no report times in the answer")
                self.template_states = True
                return rows
            except (RuntimeError, ValueError, TypeError, AttributeError, TimeoutError) as err:
                self.template_states = False
                _LOGGER.info("Reading only the %s states failed (%s); reading all states", self.label, err)
        return self._call(ws, {"type": "get_states"}) or []

    def _render(self, ws: Any, ids: list[str]) -> list[dict]:
        """One render of STATES_TEMPLATE: the first event of the subscription carries the result."""
        self._call(
            ws,
            {
                "type": "render_template",
                "template": STATES_TEMPLATE,
                "variables": {"ids": ids},
                "report_errors": True,
                "timeout": 10,
            },
        )
        sub = self._next_id
        result: Any = None
        try:
            deadline = time.monotonic() + CALL_TIMEOUT
            while not self.stop_event.is_set():
                if time.monotonic() >= deadline:
                    raise TimeoutError("no answer to render_template")
                try:
                    message = json.loads(ws.recv())
                except Exception as err:
                    if _is_timeout(err):
                        continue
                    raise
                if message.get("id") != sub:
                    self.other(message)
                    continue
                if message.get("type") == "event":
                    result = (message.get("event") or {}).get("result")
                    break
                if message.get("success") is False:
                    raise RuntimeError((message.get("error") or {}).get("message") or "error")
        finally:
            try:
                self._call(ws, {"type": "unsubscribe_events", "subscription": sub})
            except RuntimeError:
                pass
        rows = json.loads(result) if isinstance(result, str) else result
        if not isinstance(rows, list):
            raise ValueError("unexpected answer")
        return [row for row in rows if isinstance(row, dict)]

    def poll(self, ws: Any) -> int:
        """One read and feed. The number of devices read."""
        entries, registry, entities = self.read(ws)
        devices, paused = self.select(entries, registry, entities)
        # A merged device's other copies (its router entry) are read for what they add.
        every = devices + [a for d in devices for a in d.get("_also", [])]
        states = self.states(ws, every, entities)
        self.apply(devices, readings(every, entities, states), paused)
        return len(devices)

    def _session(self, ws: Any) -> None:
        ws.settimeout(RECV_TIMEOUT)
        while not self.stop_event.is_set():
            was_down = self._logged_down or self._online is not True
            count = self.poll(ws)
            if was_down:
                _LOGGER.info("Reading %s: %d devices", self.label, count)
            self._logged_down = False
            if self._idle(ws, self.poll_seconds):
                return

    def _idle(self, ws: Any, seconds: float) -> bool:
        """Wait between reads while still reading the socket (Home Assistant closes a websocket that
        doesn't answer its pings). True when the app is stopping."""
        deadline = time.monotonic() + seconds
        while not self.stop_event.is_set():
            if time.monotonic() >= deadline:
                return False
            try:
                message = ws.recv()
            except Exception as err:
                if _is_timeout(err):
                    continue
                raise
            try:
                parsed = json.loads(message)
            except (TypeError, ValueError):
                continue
            if isinstance(parsed, dict):
                self.other(parsed)
        return True
