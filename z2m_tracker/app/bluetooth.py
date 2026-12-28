"""Bluetooth: the Home Assistant devices that have a Bluetooth connection, as one network named
"bluetooth", plus the receivers (adapters and proxies) that hear them.

Read-only, through Home Assistant's registries and states (see ha_devices.py). On top of the shared
core this source holds three of Home Assistant's Bluetooth subscriptions (all need an administrator):

- `bluetooth/subscribe_advertisements`: the best advert of each address, with its signal (RSSI, dBm)
  and the receiver (`source`) that heard it. Only the addresses of tracked devices are kept, and only
  in memory: passing phones and beacons are never stored.
- `bluetooth/subscribe_scanner_details`: the receivers Home Assistant has. One that goes away is offline.
- `bluetooth/subscribe_connection_allocations`: each receiver's connection slots, total and free.

Each is optional. Without adverts the signal comes from the device's own dBm signal sensor; without
the receiver list the receivers are the ones adverts name; without allocations slots are unknown.

Device keys start 0xff42 ("B"), then the 12 hex digits of the Bluetooth address.
"""

from __future__ import annotations

import logging
import re
import threading
import time
from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any

from ha_devices import (
    POLL_SECONDS,
    HaDeviceSource,
    _float,
    _iso,
    _ts,
    device_entries,
    device_key,
    domains_by_entry,
    has_connection,
    owner_entries,
    pick_devices,
    source_ids,
)

_LOGGER = logging.getLogger(__name__)

BLUETOOTH_INSTANCE = "bluetooth"
KEY_PREFIX = "0xff42"
CONNECTION = "bluetooth"
# Never read as Bluetooth devices: HA's own adapters (the bluetooth integration), people's phones and
# beacons, and the other sources' integrations.
NEVER_DOMAINS = frozenset(
    {"bluetooth", "private_ble_device", "ibeacon", "zha", "matter", "zwave_js", "z2m_tracker", "hassio"}
)
# Signal limits in dBm. A Bluetooth signal jumps about by 10 dB, so the checks use averages.
WEAK_DBM = -90
DROP_DB = 10
# Strong, fair and weak, for the map lines and bars.
LEVELS = (-70, -85)
# Heard-by history kept per device, in days.
HEARD_DAYS = 7
# single_receiver: samples needed over the week, and other devices its receiver must carry best.
SINGLE_MIN_SAMPLES = 60
SINGLE_MIN_LOAD = 3
# A receiver counts as offline after this long gone, and is out of connections after this long full.
OFFLINE_AFTER = 300
FULL_AFTER = 3600
# Away longer than this is no restart: "back" keeps when it returned.
AWAY_LONG = 3600
# A receiver gone this long is forgotten.
FORGET_AFTER = 14 * 86400
# Adverts are kept for tracked addresses only; before the first read, at most this many.
MAX_ADVERTS = 5000
_MAC_RE = re.compile(r"^[0-9A-F]{2}(:[0-9A-F]{2}){5}$")
_ADAPTER_RE = re.compile(r"^hci\d+$")
# Home Assistant names a receiver "<adapter> (<address>)", so a proxy's name changes with its address.
_NAME_ADDRESS_RE = re.compile(r"\s*\((?:[0-9a-f]{2}[:-]?){5}[0-9a-f]{2}\)\s*$", re.IGNORECASE)


def _address(value: Any) -> str | None:
    """A 12-hex address, upper case with colons, or None."""
    if not value:
        return None
    digits = "".join(c for c in str(value).upper() if c in "0123456789ABCDEF")
    if len(digits) != 12:
        return None
    return ":".join(digits[i : i + 2] for i in range(0, 12, 2))


def address_of(device: dict) -> str | None:
    """The device's Bluetooth address, upper case with colons, or None."""
    return _address(has_connection(device, CONNECTION))


def is_bluetooth(device: dict) -> bool:
    """A Bluetooth device: a bluetooth connection and either no network MAC or a "MAC" that is the
    Bluetooth address itself. An ESPHome or Shelly Bluetooth proxy has a Wi-Fi MAC of its own and
    stays a Wi-Fi device (the same rule as wifi.bluetooth_only)."""
    bt = has_connection(device, CONNECTION)
    if bt is None:
        return False
    mac = has_connection(device, "mac")
    return mac is None or mac.lower() == bt.lower()


def _skipped(device: dict) -> bool:
    return device.get("entry_type") == "service" or not is_bluetooth(device)


def bt_key(device: dict) -> str | None:
    return device_key(KEY_PREFIX, device, CONNECTION)


def merge_same_address(devices: list[dict]) -> list[dict]:
    """One device per Bluetooth address. Home Assistant can hold one sensor twice (a gateway
    integration and a direct BLE one), with different names and models but the same address. Both
    would feed the same tracker key and rename it back and forth every poll. One copy wins, the same
    every poll: a loaded one first, then the lowest Home Assistant device id. The others ride along
    under "_also". A name the user gave only another copy still counts, and the device counts as
    loaded if any copy is."""
    groups: dict[str, list[dict]] = {}
    order: list[list[dict]] = []
    for device in devices:
        key = bt_key(device)
        if not key:
            order.append([device])
            continue
        if key not in groups:
            groups[key] = []
            order.append(groups[key])
        groups[key].append(device)
    out = []
    for group in order:
        if len(group) == 1:
            out.append(group[0])
            continue
        group = sorted(group, key=lambda d: (d.get("_loaded") is not True, str(d.get("id") or "")))
        main = dict(group[0])
        main["_also"] = group[1:]
        if not main.get("name_by_user"):
            renamed = next((d["name_by_user"] for d in group[1:] if d.get("name_by_user")), None)
            if renamed:
                main["name_by_user"] = renamed
        if any(d.get("_loaded") is True for d in group):
            main["_loaded"] = True
        out.append(main)
    return out


def combined_reading(device: dict, readings: dict[str, dict]) -> dict:
    """The main copy's reading with what its other copies ("_also") add: the latest report, online if
    any copy says so, and battery, signal and update from the main copy else the first other one."""
    main = readings.get(device.get("id")) or {}
    also = device.get("_also") or []
    if not also:
        return main
    copies = [main] + [readings.get(d.get("id")) or {} for d in also]
    reading = dict(main)
    reported = [r.get("last_reported") for r in copies if r.get("last_reported")]
    reading["last_reported"] = max(reported) if reported else None
    said = [r["available"] for r in copies if isinstance(r.get("available"), bool)]
    reading["available"] = any(said) if said else None
    for field in ("battery", "rssi", "update"):
        reading[field] = next((r[field] for r in copies if r.get(field) is not None), None)
    return reading


def _day(ts: float) -> str:
    return datetime.fromtimestamp(ts, tz=timezone.utc).date().isoformat()


# ------------------------------------------------------------------ Home Assistant's messages
def parse_adverts(event: Any) -> tuple[list[dict], list[str]]:
    """An advertisement event as (adverts added, addresses removed). An advert: address (upper case),
    rssi (dBm), source (the receiver) and time (epoch seconds, when given)."""
    added: list[dict] = []
    removed: list[str] = []
    if not isinstance(event, dict):
        return added, removed
    for item in event.get("add") or []:
        if not isinstance(item, dict) or not isinstance(item.get("address"), str):
            continue
        rssi = _float(item.get("rssi"))
        added.append(
            {
                "address": item["address"].upper(),
                "rssi": rssi,
                "source": str(item.get("source") or "") or None,
                "time": _float(item.get("time")),
            }
        )
    for item in event.get("remove") or []:
        address = item.get("address") if isinstance(item, dict) else item
        if isinstance(address, str):
            removed.append(address.upper())
    return added, removed


def parse_scanners(event: Any) -> tuple[list[dict], list[str]]:
    """A scanner details event as (receivers added, sources removed)."""
    added: list[dict] = []
    removed: list[str] = []
    if not isinstance(event, dict):
        return added, removed
    for item in event.get("add") or []:
        if isinstance(item, dict) and isinstance(item.get("source"), str):
            added.append(
                {
                    "source": item["source"],
                    "name": str(item.get("name") or item["source"]),
                    "adapter": str(item.get("adapter") or ""),
                    "connectable": bool(item.get("connectable")),
                }
            )
    for item in event.get("remove") or []:
        source = item.get("source") if isinstance(item, dict) else item
        if isinstance(source, str):
            removed.append(source)
    return added, removed


def parse_allocations(event: Any) -> dict[str, dict]:
    """A connection allocations event as {source: {"slots", "free"}}."""
    items = event if isinstance(event, list) else [event] if isinstance(event, dict) else []
    out: dict[str, dict] = {}
    for item in items:
        if not isinstance(item, dict) or not isinstance(item.get("source"), str):
            continue
        slots, free = _float(item.get("slots")), _float(item.get("free"))
        if slots is None or free is None:
            continue
        out[item["source"]] = {"slots": int(slots), "free": int(free)}
    return out


def receiver_type(receiver: dict) -> str:
    """ "adapter" for a built-in adapter (hci0), "proxy" for an ESPHome or Shelly proxy."""
    adapter = str(receiver.get("adapter") or "")
    return "adapter" if _ADAPTER_RE.match(adapter) else "proxy"


# ------------------------------------------------------------------ heard by
def add_heard(heard: Any, at: float, source: str, rssi: float | None) -> dict:
    """One sample in a device's heard-by history: {day: {source: [count, dBm sum, dBm count]}},
    kept for HEARD_DAYS days."""
    out = dict(heard) if isinstance(heard, dict) else {}
    day = _day(at)
    today = dict(out[day]) if isinstance(out.get(day), dict) else {}
    out[day] = today
    row = today.get(source)
    row = list(row) if isinstance(row, list) and len(row) == 3 else [0, 0.0, 0]
    row[0] += 1
    if rssi is not None:
        row[1] = round(row[1] + rssi, 1)
        row[2] += 1
    today[source] = row
    cut = _day(at - (HEARD_DAYS - 1) * 86400)
    return {d: v for d, v in out.items() if d >= cut and isinstance(v, dict)}


def heard_summary(heard: Any) -> list[dict]:
    """The receivers that heard a device best over the kept days: source, share (0-1), samples and
    average dBm, most heard first."""
    totals: dict[str, list] = {}
    for rows in (heard or {}).values() if isinstance(heard, dict) else []:
        if not isinstance(rows, dict):
            continue
        for source, row in rows.items():
            if not (isinstance(row, list) and len(row) == 3):
                continue
            total = totals.setdefault(source, [0, 0.0, 0])
            for i in range(3):
                total[i] += row[i] if isinstance(row[i], (int, float)) else 0
    count = sum(t[0] for t in totals.values())
    if not count:
        return []
    out = [
        {
            "source": source,
            "share": round(t[0] / count, 3),
            "samples": int(t[0]),
            "avg": round(t[1] / t[2]) if t[2] else None,
        }
        for source, t in totals.items()
    ]
    return sorted(out, key=lambda x: (-x["samples"], x["source"]))


# ------------------------------------------------------------------ receivers
def update_receivers(
    stored: Any,
    scanners: dict[str, dict] | None,
    allocations: dict[str, dict] | None,
    heard: set[str],
    owners: dict[str, dict],
    now: float,
) -> dict[str, dict]:
    """The receiver store after one read. `scanners` is None when Home Assistant gives no receiver
    list: then the receivers are the ones adverts named (`heard`) and their online state is unknown.
    `owners` maps a receiver's source (its Bluetooth address) to the proxy's own HA device, for its
    Wi-Fi key. Each receiver: name, type, online (True, False or None), since (ISO), slots, free,
    full_since and wifi_key."""
    out: dict[str, dict] = {}
    for source, row in (stored or {}).items() if isinstance(stored, dict) else []:
        if isinstance(source, str) and isinstance(row, dict):
            out[source] = dict(row)
    current = set(scanners) if scanners is not None else set(heard)
    for source in current | set(out):
        row = out.setdefault(
            source, {"name": source, "type": "proxy", "online": None, "since": _iso(now), "added": _iso(now)}
        )
        scanner = (scanners or {}).get(source)
        if scanner:
            row["name"] = scanner.get("name") or row.get("name") or source
            row["type"] = receiver_type(scanner)
        online = (source in scanners) if scanners is not None else (True if source in heard else row.get("online"))
        if online is not row.get("online"):
            if online and row.get("online") is False and now - (_ts(row.get("since")) or now) > AWAY_LONG:
                row["back"] = _iso(now)
            row["online"] = online
            row["since"] = _iso(now)
        alloc = (allocations or {}).get(source) if allocations is not None else None
        if alloc:
            row["slots"], row["free"] = alloc["slots"], alloc["free"]
            if alloc["slots"] > 0 and alloc["free"] <= 0:
                row.setdefault("full_since", _iso(now))
            else:
                row.pop("full_since", None)
        elif allocations is None:
            row.pop("slots", None)
            row.pop("free", None)
            row.pop("full_since", None)
        owner = owners.get(source.upper())
        if owner:
            row["ha_device_id"] = owner.get("id")
            key = device_key("0xff57", owner)
            if key:
                row["wifi_key"] = key
            # The proxy's own name in Home Assistant ("Kitchen proxy") reads better than the scanner's.
            row["name"] = owner.get("name_by_user") or owner.get("name") or row.get("name") or source

    # A proxy that now reports a new address (after an update) is the same proxy: drop its old row.
    # Rows match on the HA device or the Wi-Fi key, as 3.2.0 rows carry only the Wi-Fi key.
    def identity(row: dict) -> set[tuple[str, str]]:
        return {(k, row[k]) for k in ("ha_device_id", "wifi_key") if row.get(k)}

    live = {i: s for s, r in out.items() if s in current for i in identity(r)}
    # Home Assistant does not always link a proxy to its own device: an ESPHome proxy can switch its
    # source between its Wi-Fi MAC and its Bluetooth address (two apart on one ESP32) and HA keeps only
    # the newest. A gone row with the same name as a live proxy and an address on the same chip is that
    # proxy too.
    chips = {
        (name, _chip(s)): s
        for s, r in out.items()
        if s in current and r.get("type") == "proxy"
        for name in (_name_key(r.get("name")), _name_key((scanners or {}).get(s, {}).get("name")))
        if name and _chip(s)
    }

    def now_at(source: str, row: dict) -> str | None:
        """The address this proxy reports now, when a gone row is a live proxy."""
        for i in identity(row):
            if i in live:
                return live[i]
        chip = _chip(source)
        return chips.get((_name_key(row.get("name")), chip)) if chip and row.get("type") == "proxy" else None

    for source in [s for s in out if s not in current]:
        address = now_at(source, out[source])
        if address:
            _same_proxy(out[address], address, source, out.pop(source))
    # Forget a receiver gone for FORGET_AFTER.
    for source in [s for s, r in out.items() if r.get("online") is False]:
        since = _ts(out[source].get("since"))
        if since and now - since > FORGET_AFTER:
            del out[source]
    return out


def _same_proxy(row: dict, address: str, old: str, gone: dict) -> None:
    """The proxy's row at its new address takes over what its old one knew: the addresses it had, so
    readings through them stay its own (bt_coverage.py), and when it was added."""
    row["was"] = sorted({*(row.get("was") or []), *(gone.get("was") or []), old} - {address})
    for key in ("added", "back"):
        if gone.get(key):
            row[key] = gone[key]
        else:
            row.pop(key, None)


def _name_key(name: Any) -> str:
    """A receiver name to compare, without the address Home Assistant adds at the end."""
    return _NAME_ADDRESS_RE.sub("", str(name)).strip().casefold() if name else ""


def _chip(source: str) -> str | None:
    """The ESP32 a proxy address belongs to: its first five bytes and the last byte's block of four
    (Wi-Fi MAC = base, Bluetooth = base + 2), or None for something that is not an address."""
    address = _address(source)
    if not address:
        return None
    return f"{address[:14]}{int(address[15:], 16) // 4}"


def proxy_owners(registry: list[dict]) -> dict[str, dict]:
    """Proxies' own HA devices by address: devices with both a Wi-Fi MAC and a different Bluetooth
    address (an ESPHome or Shelly Bluetooth proxy). Each is indexed under every Bluetooth address
    Home Assistant keeps for it and under its Wi-Fi MAC, since a proxy's scanner source can change
    between them after an update."""
    out: dict[str, dict] = {}
    for device in registry if isinstance(registry, list) else []:
        if not isinstance(device, dict) or is_bluetooth(device):
            continue
        if not (address_of(device) and has_connection(device, "mac")):
            continue
        for conn in device.get("connections") or []:
            if isinstance(conn, (list, tuple)) and len(conn) == 2 and conn[0] in (CONNECTION, "mac"):
                address = _address(conn[1])
                if address:
                    out[address] = device
    return out


def areas_by_address(registry: list[dict], names: dict) -> dict[str, str]:
    """The area name of every address in Home Assistant's device registry, to find a receiver's room.
    Home Assistant has its own entry for a proxy's scanner beside the proxy's device: the proxy's goes first."""
    out: dict[str, str] = {}
    devices = [d for d in registry if isinstance(d, dict)] if isinstance(registry, list) else []
    for device in sorted(devices, key=is_bluetooth):
        area = names.get(device.get("area_id"))
        for conn in device.get("connections") or []:
            if area and isinstance(conn, (list, tuple)) and len(conn) == 2 and conn[0] in (CONNECTION, "mac"):
                address = _address(conn[1])
                if address:
                    out.setdefault(address, area)
    return out


def served(records: list[dict]) -> dict[str, int]:
    """How many tracked Bluetooth devices each receiver hears best now."""
    out: dict[str, int] = {}
    for record in records:
        source = (record.get("bluetooth") or {}).get("receiver") if isinstance(record.get("bluetooth"), dict) else None
        if source:
            out[source] = out.get(source, 0) + 1
    return out


def snapshot(receivers: Any, records: list[dict], scanner_list: bool | None, slots: bool | None) -> dict:
    """What the page gets: the receivers with the devices each serves, and which data Home Assistant gives."""
    counts = served(records)
    rows = []
    for source, row in (receivers or {}).items() if isinstance(receivers, dict) else []:
        rows.append({"source": source, **row, "devices": counts.get(source, 0)})
    rows.sort(key=lambda r: (r.get("type") != "adapter", str(r.get("name") or "").lower()))
    return {"receivers": rows, "scanner_list": scanner_list, "slots": slots}


# ------------------------------------------------------------------ health
def context(records: list[dict], receivers: Any) -> dict[str, dict]:
    """Per tracked Bluetooth device: the number of receivers in the home and how many other devices
    its receiver carries best, for single_receiver."""
    count = len(receivers) if isinstance(receivers, dict) else 0
    load = served(records)
    out = {}
    for record in records:
        source = (record.get("bluetooth") or {}).get("receiver") if isinstance(record.get("bluetooth"), dict) else None
        out[record["ieee"]] = {"bt_receivers": count, "bt_load": max(0, load.get(source, 0) - 1) if source else 0}
    return out


def issues(record: dict, summary: dict, add: Callable[..., None], warning: str, info: str) -> None:
    """Bluetooth's own device issues for health.device_issues: a weak or dropping signal (dBm) and a
    device only one busy receiver hears."""
    rssi = summary.get("rssi") if isinstance(summary.get("rssi"), dict) else {}
    avg, week, today = _float(rssi.get("avg_24h")), _float(rssi.get("avg_week")), _float(rssi.get("today"))
    detail = record.get("bluetooth") if isinstance(record.get("bluetooth"), dict) else {}
    heard = heard_summary(detail.get("heard"))
    if avg is not None and avg < WEAK_DBM:
        add(
            "weak_signal",
            warning,
            "Weak signal",
            f"Average Bluetooth signal {avg:.0f} dBm over the last 24 hours.",
            "weak_signal_bt",
            dbm=round(avg),
        )
    elif today is not None and week is not None and week - today >= DROP_DB:
        add(
            "signal_drop",
            info,
            "Signal dropping",
            f"Bluetooth signal today {today:.0f} dBm, {week - today:.0f} dB below the previous week.",
            "signal_drop_bt",
            today=round(today),
            drop=round(week - today),
        )
    if (
        len(heard) == 1
        and heard[0]["samples"] >= SINGLE_MIN_SAMPLES
        and (summary.get("bt_receivers") or 0) >= 2
        and (summary.get("bt_load") or 0) >= SINGLE_MIN_LOAD
    ):
        name = detail.get("receiver_name") or heard[0]["source"]
        add(
            "single_receiver",
            info,
            "Heard by one receiver only",
            f"Only {name} heard this device this week, and it also carries {summary['bt_load']} others. "
            "If it stops, this device goes quiet.",
            "single_receiver",
            receiver=name,
            n=summary["bt_load"],
        )


def receiver_issues(receivers: Any, records: list[dict], now: float, disabled: set[str]) -> list[dict]:
    """Network-level issues of the Bluetooth network: a receiver offline (naming the devices only it
    heard) and a receiver out of connection slots for FULL_AFTER."""
    out: list[dict] = []
    rows = receivers if isinstance(receivers, dict) else {}
    for source, row in rows.items():
        name = str(row.get("name") or source)
        since = _ts(row.get("since"))
        if row.get("online") is False and since and now - since >= OFFLINE_AFTER and "receiver_offline" not in disabled:
            only = sorted(
                str(r.get("friendly_name") or r["ieee"])
                for r in records
                if (heard := heard_summary((r.get("bluetooth") or {}).get("heard")))
                and len(heard) == 1
                and heard[0]["source"] == source
            )
            text = f"Not heard from since {_iso(since)}."
            if only:
                text += f" {len(only)} device{'s' if len(only) != 1 else ''} only it heard: {', '.join(only)}."
            out.append(
                {
                    "key": f"receiver_offline:{source}",
                    "kind": "receiver_offline",
                    "label": "Bluetooth receiver offline",
                    "severity": "warning",
                    "ieee": f"network:{BLUETOOTH_INSTANCE}",
                    "title": f"{name} offline",
                    "detail": text,
                    "msg": "receiver_offline",
                    "params": {"receiver": name, "seconds": int(now - since), "n": len(only), "names": only},
                    "name": name,
                    "instance": BLUETOOTH_INSTANCE,
                }
            )
        full = _ts(row.get("full_since"))
        if row.get("online") is not False and full and now - full >= FULL_AFTER and "receiver_full" not in disabled:
            slots = row.get("slots") or 0
            out.append(
                {
                    "key": f"receiver_full:{source}",
                    "kind": "receiver_full",
                    "label": "Receiver out of connections",
                    "severity": "info",
                    "ieee": f"network:{BLUETOOTH_INSTANCE}",
                    "title": f"{name} is out of connections",
                    "detail": f"0 of {slots} connections free for {int((now - full) // 3600)} h or more. "
                    "Devices that need a connection (locks, some sensors) may fail.",
                    "msg": "receiver_full",
                    "params": {"receiver": name, "slots": slots, "seconds": int(now - full)},
                    "name": name,
                    "instance": BLUETOOTH_INSTANCE,
                }
            )
    return out


# ------------------------------------------------------------------ the source
SUBSCRIPTIONS = (
    ("adverts", "bluetooth/subscribe_advertisements"),
    ("scanners", "bluetooth/subscribe_scanner_details"),
    ("allocations", "bluetooth/subscribe_connection_allocations"),
)


class BluetoothSource(HaDeviceSource):
    """Feeds the tracker the Bluetooth devices under the "bluetooth" network, and its receivers."""

    label = "Bluetooth devices"

    def __init__(
        self, tracker: Any, connect: Callable[[], Any], stop_event: threading.Event, poll_seconds: int = POLL_SECONDS
    ) -> None:
        super().__init__(tracker, connect, stop_event, BLUETOOTH_INSTANCE, poll_seconds)
        self._last: dict[str, float] = {}
        self._sampled: dict[str, float] = {}
        # Subscription id to its name, for this websocket session.
        self._subs: dict[int, str] = {}
        # None until tried; False when Home Assistant refused the command (older core, not an admin).
        self.supported: dict[str, bool | None] = {name: None for name, _ in SUBSCRIPTIONS}
        self.adverts: dict[str, dict] = {}
        self.scanners: dict[str, dict] = {}
        self.allocations: dict[str, dict] = {}
        self._wanted: set[str] = set()
        self._fresh_scanners = False
        self._owners: dict[str, dict] = {}

    # ------------------------------------------------------------ subscriptions
    def subscribe(self, ws: Any) -> None:
        """Start the three subscriptions on this websocket. A refused one is left off for good."""
        self._subs = {}
        # The receiver list is replaced by the first event of the new subscription, not emptied now:
        # until it comes, a receiver would look offline.
        self._fresh_scanners = True
        for name, command in SUBSCRIPTIONS:
            if self.supported[name] is False:
                continue
            try:
                self._call(ws, {"type": command})
            except RuntimeError as err:
                self.supported[name] = False
                _LOGGER.info("Home Assistant refused %s (%s): going without it", command, err)
                continue
            self.supported[name] = True
            self._subs[self._next_id] = name

    def other(self, message: dict) -> None:
        name = self._subs.get(message.get("id")) if message.get("type") == "event" else None
        if name is None:
            return
        event = message.get("event")
        if name == "adverts":
            added, removed = parse_adverts(event)
            for advert in added:
                if self._wanted and advert["address"] not in self._wanted:
                    continue
                if not self._wanted and len(self.adverts) >= MAX_ADVERTS and advert["address"] not in self.adverts:
                    continue
                advert["time"] = advert["time"] or time.time()
                self.adverts[advert["address"]] = advert
            for address in removed:
                self.adverts.pop(address, None)
        elif name == "scanners":
            added, removed = parse_scanners(event)
            if self._fresh_scanners:
                self._fresh_scanners = False
                self.scanners = {}
            for scanner in added:
                self.scanners[scanner["source"]] = scanner
            for source in removed:
                self.scanners.pop(source, None)
        elif name == "allocations":
            self.allocations.update(parse_allocations(event))

    def _session(self, ws: Any) -> None:
        ws.settimeout(5)
        self.subscribe(ws)
        super()._session(ws)

    # ------------------------------------------------------------ choosing and feeding
    def read(self, ws: Any) -> tuple[list[dict], list[dict], list[dict]]:
        entries, registry, entities = super().read(ws)
        self._owners = proxy_owners(registry)
        return entries, registry, entities

    def select(
        self, entries: list[dict], registry: list[dict], entities: list[dict] | None = None
    ) -> tuple[list[dict], set[str]]:
        loaded = domains_by_entry(entries)
        every = {
            e["entry_id"]: e["domain"]
            for e in (entries if isinstance(entries, list) else [])
            if isinstance(e, dict) and e.get("entry_id") and e.get("domain")
        }
        domains = set(every.values()) - NEVER_DOMAINS
        picked = pick_devices(registry, every, domains, _skipped, entities)
        for device in picked:
            device["_loaded"] = any(e in loaded for e in owner_entries(device) if every.get(e) in domains)
        return merge_same_address(picked), set()

    def apply(self, devices: list[dict] | None, readings: dict[str, dict], paused: set[str]) -> None:
        if devices is None:
            self._mark(False)
            return
        self._mark(True)
        now = time.time()
        keyed = [d for d in devices if bt_key(d)]
        self.tracker.set_source_ids(BLUETOOTH_INSTANCE, source_ids(devices, bt_key))
        self._wanted = {a for a in (address_of(d) for d in keyed) if a}
        self.adverts = {a: v for a, v in self.adverts.items() if a in self._wanted}
        entries = device_entries(keyed, KEY_PREFIX, CONNECTION)
        combined = [combined_reading(d, readings) for d in keyed]
        for entry, reading in zip(entries, combined, strict=True):
            entry["power_source"] = "Battery" if reading.get("battery") is not None else None
        self.tracker.apply_device_list(BLUETOOTH_INSTANCE, entries)
        heard_sources: set[str] = set()
        for entry, device, reading in zip(entries, keyed, combined, strict=True):
            key, name = entry["ieee_address"], entry["friendly_name"]
            address = address_of(device)
            advert = self.adverts.get(address or "")
            if advert and advert.get("source"):
                heard_sources.add(advert["source"])
            if device.get("_loaded") is False:
                self.tracker.apply_availability(BLUETOOTH_INSTANCE, name, "offline")
                continue
            if isinstance(reading.get("available"), bool):
                self.tracker.apply_availability(
                    BLUETOOTH_INSTANCE, name, "online" if reading["available"] else "offline"
                )
            advert_at = advert.get("time") if advert else None
            at = max([t for t in (reading.get("last_reported"), advert_at) if t] or [0]) or None
            rssi = advert.get("rssi") if advert and advert.get("rssi") is not None else reading.get("rssi")
            if at and at != self._last.get(key):
                first = key not in self._last
                self._last[key] = at
                payload: dict[str, Any] = {"last_seen": _iso(at), "integration": device.get("_domain")}
                if address:
                    payload["mac"] = address
                if reading.get("battery") is not None:
                    payload["battery"] = reading["battery"]
                if isinstance(reading.get("update"), bool):
                    payload["update_available"] = reading["update"]
                if rssi is not None:
                    payload["rssi"] = rssi
                self.tracker.apply_state(BLUETOOTH_INSTANCE, name, payload, rhythm=not first)
            # One heard-by sample per new advert, at most one a poll (a minute).
            if advert_at and advert.get("source") and advert_at != self._sampled.get(key):
                self._sampled[key] = advert_at
                source = advert["source"]
                receiver = self.scanners.get(source) or {}
                owner = self._owners.get(source.upper()) or {}
                rname = owner.get("name_by_user") or owner.get("name") or receiver.get("name") or source
                self.tracker.set_bluetooth(key, address, source, rname, advert.get("rssi"), advert_at)
        scanners = self.scanners if self.supported["scanners"] else None
        allocations = self.allocations if self.supported["allocations"] else None
        self.tracker.set_bluetooth_receivers(
            scanners,
            allocations,
            heard_sources,
            self._owners,
            now,
            self.supported["scanners"],
            self.supported["allocations"],
        )
