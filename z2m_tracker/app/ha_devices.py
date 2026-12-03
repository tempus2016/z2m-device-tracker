"""Devices of any Home Assistant integration, read from HA's registries and states.

The shared core of the sources read through Home Assistant's device registry (Wi-Fi now, Bluetooth
next). The functions here are pure: they take what the websocket returned and give the shapes the
tracker understands from Zigbee2MQTT, the way matter.py does for Matter.

Device keys: the tracker keys devices by a 64-bit Zigbee address. A device here gets a 2-byte prefix
no Zigbee radio uses (one per source) plus its MAC address, or 12 hex characters of a hash of its
Home Assistant device id when HA knows no MAC.
"""

from __future__ import annotations

import hashlib
import ipaddress
from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlsplit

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


def device_key(prefix: str, device: dict) -> str | None:
    """The tracker's key: prefix plus the MAC (12 hex), else 12 hex of sha1 of the HA device id."""
    mac = has_connection(device, "mac")
    if mac:
        digits = "".join(c for c in mac.lower() if c in "0123456789abcdef")
        if len(digits) == 12:
            return prefix + digits
    if not device.get("id"):
        return None
    return prefix + hashlib.sha1(str(device["id"]).encode("utf-8"), usedforsecurity=False).hexdigest()[:12]


def pick_devices(
    registry: list[dict], entry_domains: dict[str, str], domains: set[str], skip: Callable[[dict], bool]
) -> list[dict]:
    """The registry's devices of the chosen integrations: not disabled, owned by a loaded entry whose
    domain is chosen, and not skipped. Each gets "_domain"."""
    out = []
    for device in registry if isinstance(registry, list) else []:
        if not isinstance(device, dict) or device.get("disabled_by"):
            continue
        owned = sorted(entry_domains[e] for e in owner_entries(device) if entry_domains.get(e) in domains)
        if not owned or skip(device):
            continue
        out.append({**device, "_domain": owned[0]})
    return out


def _is_boot(entity: dict, attrs: dict) -> bool:
    if attrs.get("device_class") != "timestamp":
        return False
    entity_id = str(entity.get("entity_id") or "")
    names = {str(entity.get("original_name") or "").lower().replace(" ", "_"), str(entity.get("translation_key") or "")}
    return entity_id.endswith(BOOT_SUFFIXES) or bool(names & set(BOOT_NAMES))


def readings(devices: list[dict], entities: list[dict], states: list[dict]) -> dict[str, dict]:
    """Per HA device id: last report, availability (None without entities that have a state), battery,
    Wi-Fi signal in dBm, boot time and whether a firmware update is waiting."""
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
        }
        live = with_state = 0
        seen = []
        for entity in by_device.get(device.get("id"), []):
            state = state_of.get(entity.get("entity_id"))
            if not state:
                continue
            with_state += 1
            value = state.get("state")
            attrs = state.get("attributes") or {}
            if value not in DEAD_STATES:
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
                reading["rssi"] = _float(value)
            elif _is_boot(entity, attrs):
                reading["boot"] = _ts(value)
        if with_state:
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


def _name(device: dict) -> str:
    return str(device.get("name_by_user") or device.get("name") or device.get("model") or "Device")


def device_entries(devices: list[dict], prefix: str) -> list[dict]:
    """The devices as Zigbee2MQTT's bridge/devices entries. Devices without a key are left out; a
    name two devices share gets the last 4 characters of the key."""
    keyed = [(device_key(prefix, d), d) for d in devices]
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
                "manufacturer": device.get("manufacturer"),
                "model_id": device.get("model"),
                "software_build_id": device.get("sw_version"),
                "definition": {"model": device.get("model"), "vendor": device.get("manufacturer")},
            }
        )
    return out
