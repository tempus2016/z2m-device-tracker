"""Wi-Fi and other devices: the devices of the Home Assistant integrations the user ticks, as one
network named "wifi".

Read-only, through Home Assistant's registries and states (see ha_devices.py). A device's last report
is the newest `last_reported` of its entities, it is offline when every entity is unavailable, and
its battery comes from a battery sensor. For ESPHome, Shelly and WLED devices Shepherd also reads the
Wi-Fi signal (dBm), restarts (an uptime or last-restart timestamp moving on) and the device's IP address.

Device keys start 0xff57 ("W"), then the MAC address, so they never clash with a Zigbee address.
"""

from __future__ import annotations

import re
import threading
from collections.abc import Callable
from typing import Any

from ha_devices import (
    POLL_SECONDS,
    HaDeviceSource,
    _iso,
    device_entries,
    device_key,
    domains_by_entry,
    has_connection,
    ip_of,
    owner_entries,
    pick_devices,
    source_ids,
)
from ha_parts import parents
from hub_devices import HUBS

WIFI_INSTANCE = "wifi"
KEY_PREFIX = "0xff57"
DEFAULT_INTEGRATIONS = ("esphome", "shelly")
# Integrations whose devices carry signal, restart and address detail. WLED's Wi-Fi RSSI and Uptime
# entities are off by default in Home Assistant; the user turns them on.
EXTRA_DOMAINS = frozenset({"esphome", "shelly", "wled"})
# Never read as Wi-Fi devices: other sources, Bluetooth, and Home Assistant's own services.
NEVER_DOMAINS = frozenset(
    {
        "mqtt",
        "zha",
        "matter",
        "zwave_js",
        "bluetooth",
        "private_ble_device",
        "ibeacon",
        "hassio",
        "sun",
        "backup",
        "homeassistant",
        "met",
        "shopping_list",
        "zone",
        "person",
        "z2m_tracker",
    }
)
# Integrations that see a device on the network without owning it (a router's client list, a ping).
# A device another ticked integration also has, by MAC, is that integration's device: the copy from
# one of these never names it or sets its integration.
PRESENCE_DOMAINS = frozenset(
    {
        "tplink_router",
        "tplink_omada",
        "unifi",
        "fritz",
        "asuswrt",
        "netgear",
        "mikrotik",
        "keenetic_ndms2",
        "luci",
        "ubus",
        "huawei_lte",
        "nmap_tracker",
        "ping",
        "upnp",
    }
)
# After a restart the reset-reason sensor can come back a read or two later than the uptime: the
# reason is taken from the first read that has one, for this long.
REASON_WAIT_SECONDS = 600
# A boot time that moves later by more than this is a restart; less is the sensor's own jitter.
REBOOT_MIN_SECONDS = 120
# Integration names people know, for the tick list; others show their domain.
TITLES = {
    "esphome": "ESPHome",
    "shelly": "Shelly",
    "wled": "WLED",
    "tplink": "TP-Link",
    "tasmota": "Tasmota",
    "tuya": "Tuya",
    "mobile_app": "Mobile App",
    "sonoff": "Sonoff",
    "unifi": "UniFi",
}


MAX_INTEGRATIONS = 50
_DOMAIN_RE = re.compile(r"^[a-z0-9_]+$")


def clean_domains(value: Any) -> list[str]:
    """The wifi_integrations setting: integration domains, sorted, each once."""
    if not isinstance(value, list) or len(value) > MAX_INTEGRATIONS:
        raise ValueError("a list of up to 50 integrations")
    if any(not isinstance(d, str) or not _DOMAIN_RE.match(d) for d in value):
        raise ValueError("integration names are lower case letters, digits and _")
    return sorted(set(value))


def bluetooth_only(device: dict) -> bool:
    """A Bluetooth device: a bluetooth connection and either no network MAC or a "MAC" that is the
    Bluetooth address itself (SwitchBot blinds list both). An ESPHome Bluetooth proxy has a Wi-Fi MAC
    of its own and is a Wi-Fi device."""
    bt = has_connection(device, "bluetooth")
    if bt is None:
        return False
    mac = has_connection(device, "mac")
    return mac is None or mac.lower() == bt.lower()


_ACCOUNT_RE = re.compile(r"\baccount\b", re.IGNORECASE)


def _skipped(device: dict) -> bool:
    if device.get("entry_type") == "service":
        return True  # a service (text to speech, a cloud account), not a device on the network
    if _ACCOUNT_RE.search(str(device.get("model") or "")):
        return True  # a cloud account an integration files as a device (Alexa Media's "Alexa Account")
    return bluetooth_only(device)


def skipped_ids(registry: list[dict]) -> set[str]:
    """The Home Assistant ids of the devices left out, and of their parts: a part says nothing of its own."""
    rows = [d for d in registry if isinstance(d, dict)] if isinstance(registry, list) else []
    out = {d.get("id") for d in rows if _skipped(d)}
    return out | {part for part, whole in parents(rows).items() if whole in out}


def claimed_domains(options: dict) -> set[str]:
    """Hub integrations read as their own network (hub_devices.py): their devices aren't read twice. With
    that source off, the integration can still be ticked here."""
    return {domain for domain in HUBS if options.get(domain) is True}


def ticked_domains(options: dict) -> set[str]:
    value = options.get("wifi_integrations")
    chosen = value if isinstance(value, list) else list(DEFAULT_INTEGRATIONS)
    return {d for d in chosen if isinstance(d, str)} - NEVER_DOMAINS - claimed_domains(options)


def random_mac(device: dict) -> bool:
    """A locally administered MAC: a phone, tablet or watch using a private Wi-Fi address, which it
    changes, so the same device turns up again and again under new addresses."""
    mac = has_connection(device, "mac") or ""
    digits = "".join(c for c in mac.lower() if c in "0123456789abcdef")
    return len(digits) == 12 and bool(int(digits[:2], 16) & 2)


def merge_same_device(devices: list[dict]) -> list[dict]:
    """One device per key. Home Assistant can hold the same hardware twice: a Shelly from the Shelly
    integration and again from the router's client list, both with its MAC. They would share one
    tracker key and overwrite each other. The owning integration's copy wins (any but a presence
    integration, an extra-detail one first); the others ride along under "_also". A name the user
    gave only the other copy still counts."""
    groups: dict[str, list[dict]] = {}
    order: list[list[dict]] = []
    for device in devices:
        key = device_key(KEY_PREFIX, device)
        if not key:
            order.append([device])
            continue
        if key not in groups:
            groups[key] = []
            order.append(groups[key])
        groups[key].append(device)
    out = []
    for group in order:
        group = sorted(
            group, key=lambda d: (d.get("_domain") in PRESENCE_DOMAINS, d.get("_domain") not in EXTRA_DOMAINS)
        )
        main = dict(group[0])
        if len(group) > 1:
            main["_also"] = group[1:]
            if not main.get("name_by_user"):
                renamed = next((d["name_by_user"] for d in group[1:] if d.get("name_by_user")), None)
                if renamed:
                    main["name_by_user"] = renamed
        out.append(main)
    return out


def integration_choices(
    entries: list[dict],
    registry: list[dict],
    ticked: set[str],
    names: dict[str, str] | None = None,
    claimed: set[str] | frozenset[str] = frozenset(),
) -> list[dict]:
    """One row per loaded integration that has devices Wi-Fi could read, most devices first. Titled
    with the integration's own name (names, from its manifest) where known."""
    names = names or {}
    entry_domains = {e: d for e, d in domains_by_entry(entries).items() if d not in NEVER_DOMAINS | claimed}
    counts: dict[str, int] = {}
    # Devices with a sign of being on the network: a MAC or a local address. Cloud integrations (Tuya,
    # Alexa) record neither for real Wi-Fi devices, so it sorts the list, it doesn't filter it.
    network: dict[str, int] = {}
    skipped = skipped_ids(registry)
    for device in registry if isinstance(registry, list) else []:
        if not isinstance(device, dict) or device.get("disabled_by") or device.get("id") in skipped:
            continue
        on_net = bool(has_connection(device, "mac") or ip_of(device))
        for domain in {entry_domains[e] for e in owner_entries(device) if e in entry_domains}:
            counts[domain] = counts.get(domain, 0) + 1
            network[domain] = network.get(domain, 0) + on_net
    return [
        {
            "domain": domain,
            "title": names.get(domain) or TITLES.get(domain, domain.replace("_", " ").capitalize()),
            "devices": count,
            "network": network.get(domain, 0) > 0,
            "extras": domain in EXTRA_DOMAINS,
            "ticked": domain in ticked,
        }
        for domain, count in sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    ]


class WifiSource(HaDeviceSource):
    """Feeds the tracker the devices of the ticked integrations under the "wifi" network."""

    label = "Wi-Fi devices"

    def __init__(
        self, tracker: Any, connect: Callable[[], Any], stop_event: threading.Event, poll_seconds: int = POLL_SECONDS
    ) -> None:
        super().__init__(tracker, connect, stop_event, WIFI_INSTANCE, poll_seconds)
        self._last: dict[str, float] = {}
        self._boot: dict[str, float] = {}
        self._since: dict[str, float] = {}
        # Restarts still waiting for their reason: key to (boot time, ISO time recorded).
        self._reason_due: dict[str, tuple[float, str]] = {}
        # The tick list for Settings, refreshed on every read.
        self.choices: list[dict] = []
        # Integration names from their manifests, by domain: fetched for domains not seen before.
        self.names: dict[str, str] = {}
        self._named: set[str] = set()

    def read(self, ws: Any) -> tuple[list[dict], list[dict], list[dict]]:
        entries, registry, entities = super().read(ws)
        domains = {e["domain"] for e in entries if isinstance(e, dict) and isinstance(e.get("domain"), str)}
        new = sorted(domains - self._named)
        if new:
            self._named |= set(new)
            try:
                for manifest in self._call(ws, {"type": "manifest/list", "integrations": new}) or []:
                    if isinstance(manifest, dict) and manifest.get("domain") and manifest.get("name"):
                        self.names[manifest["domain"]] = str(manifest["name"])
            except (RuntimeError, TimeoutError):
                pass  # titles fall back to the built-in list
        return entries, registry, entities

    def select(
        self, entries: list[dict], registry: list[dict], entities: list[dict] | None = None
    ) -> tuple[list[dict], set[str]]:
        # Read live: a change in Settings counts from the next poll.
        ticked = ticked_domains(self.tracker.options)
        loaded = domains_by_entry(entries)
        # Every entry, loaded or not: a device of a ticked integration whose entry failed to load
        # (a Shelly switched off across a restart) is read as offline, not frozen.
        every = {
            e["entry_id"]: e["domain"]
            for e in (entries if isinstance(entries, list) else [])
            if isinstance(e, dict) and e.get("entry_id") and e.get("domain")
        }
        skipped = skipped_ids(registry)
        picked = pick_devices(registry, every, ticked, lambda d: d.get("id") in skipped, entities)
        for device in picked:
            device["_loaded"] = any(e in loaded for e in owner_entries(device) if every.get(e) in ticked)
        picked = merge_same_device(picked)
        for device in picked:
            device["_presence"] = device.get("_domain") in PRESENCE_DOMAINS
        # Private-address devices only a router sees are noise unless the user named them in Home
        # Assistant. They count as read, so a tracked one leaves the list instead of freezing.
        hidden = {d.get("id") for d in picked if d["_presence"] and not d.get("name_by_user") and random_mac(d)}
        picked = [d for d in picked if d.get("id") not in hidden]
        self.choices = integration_choices(entries, registry, ticked, self.names, claimed_domains(self.tracker.options))
        self.tracker.wifi_choices = self.choices
        # Bluetooth devices and accounts were read as Wi-Fi before they were told apart: a tracked one
        # leaves the list rather than freezing.
        read = {d.get("id") for d in picked} | {a.get("id") for d in picked for a in d.get("_also", [])}
        read |= hidden | skipped
        # Known to Home Assistant but not read now (its integration unticked): frozen.
        paused = {
            key
            for d in (registry if isinstance(registry, list) else [])
            if isinstance(d, dict) and d.get("id") not in read
            for key in [device_key(KEY_PREFIX, d)]
            if key
        }
        return picked, paused

    def apply(self, devices: list[dict] | None, readings: dict[str, dict], paused: set[str]) -> None:
        if devices is None:
            self._mark(False)
            return
        self._mark(True)
        self.tracker.set_paused(WIFI_INSTANCE, paused)
        self.tracker.set_source_ids(WIFI_INSTANCE, source_ids(devices, lambda d: device_key(KEY_PREFIX, d)))
        entries = device_entries(devices, KEY_PREFIX)
        keyed = [d for d in devices if device_key(KEY_PREFIX, d)]
        for entry, device in zip(entries, keyed, strict=True):
            if (readings.get(device.get("id")) or {}).get("battery") is not None:
                entry["power_source"] = "Battery"
        self.tracker.apply_device_list(WIFI_INSTANCE, entries)
        for entry, device in zip(entries, keyed, strict=True):
            key, name = entry["ieee_address"], entry["friendly_name"]
            reading = readings.get(device.get("id")) or {}
            extras = device.get("_domain") in EXTRA_DOMAINS
            # The router's view: the device's own tracker, or the router copy merged into it.
            link = reading.get("link") or next(
                (
                    readings.get(a.get("id"), {}).get("link")
                    for a in device.get("_also", [])
                    if readings.get(a.get("id"), {}).get("link")
                ),
                None,
            )
            if device.get("_loaded") is False:
                self.tracker.apply_availability(WIFI_INSTANCE, name, "offline")
                continue
            if isinstance(reading.get("available"), bool):
                self.tracker.apply_availability(WIFI_INSTANCE, name, "online" if reading["available"] else "offline")
            at = reading.get("last_reported")
            if at and at != self._last.get(key):
                # The first read after a start replays a time from before we were listening: not a report.
                first = key not in self._last
                self._last[key] = at
                payload: dict[str, Any] = {"last_seen": _iso(at), "integration": device.get("_domain")}
                if device.get("_presence"):
                    payload["presence"] = True
                parent = device.get("_parent") or {}
                mac = has_connection(device, "mac") or has_connection(parent, "mac")
                if mac:
                    payload["mac"] = mac.lower()
                if reading.get("battery") is not None:
                    payload["battery"] = reading["battery"]
                if isinstance(reading.get("update"), bool):
                    payload["update_available"] = reading["update"]
                if link and link.get("band"):
                    payload["band"] = link["band"]
                if link and link.get("link_rate"):
                    payload["link_rate"] = link["link_rate"]
                # Any integration's dBm signal sensor; the owning copy's first, else a merged copy's.
                rssi = reading.get("rssi")
                if rssi is None:
                    rssi = next(
                        (
                            readings.get(a.get("id"), {}).get("rssi")
                            for a in device.get("_also", [])
                            if readings.get(a.get("id"), {}).get("rssi") is not None
                        ),
                        None,
                    )
                if rssi is not None:
                    payload["rssi"] = rssi
                if extras:
                    ip = ip_of(device) or ip_of(parent)
                    if ip:
                        payload["ip"] = ip
                    if reading.get("boot"):
                        payload["booted"] = _iso(reading["boot"])
                self.tracker.apply_state(WIFI_INSTANCE, name, payload, rhythm=not first)
            since = (link or {}).get("since")
            if since:
                before = self._since.get(key)
                self._since[key] = since
                # The connection time restarting, without the device itself restarting, is a rejoin.
                restarted = reading.get("boot") and abs(reading["boot"] - since) <= REBOOT_MIN_SECONDS
                if before and since - before > REBOOT_MIN_SECONDS and not restarted:
                    self.tracker.record_reconnect(key, _iso(since))
            boot = reading.get("boot")
            if extras and boot:
                before = self._boot.get(key)
                self._boot[key] = boot
                if before and boot - before > REBOOT_MIN_SECONDS:
                    self.tracker.record_reboot(key, _iso(boot))
                    self._reason_due[key] = (boot, _iso(boot))
            if not device.get("_presence"):
                detail = reading.get("detail") or {}
                self.tracker.record_wifi_detail(key, detail)
                due = self._reason_due.get(key)
                if due:
                    reason = detail.get("reset_reason")
                    seen = reading.get("last_reported") or due[0]
                    if reason:
                        self.tracker.record_reboot_reason(key, due[1], reason)
                        del self._reason_due[key]
                    elif seen - due[0] > REASON_WAIT_SECONDS:
                        del self._reason_due[key]
