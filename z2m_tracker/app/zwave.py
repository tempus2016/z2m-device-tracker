"""Z-Wave support (beta): read Home Assistant's Z-Wave JS integration and feed the tracker as one
network, named "zwave".

Read-only, through Home Assistant's websocket (see ha_devices.py for the shared loop). Nothing here
sends a command to a Z-Wave node: what Shepherd may ask for, with the user's leave, is in zwave_control.py.

What is read:
- the device registry: devices of the `zwave_js` config entries with a node identifier
  ("<home id>-<node id>"). The controller's own node is not tracked as a device;
- `zwave_js/network_status` once per config entry and poll: each node's status and which node is the
  controller. Without it (an account that isn't an administrator) the node status sensor is read;
- the entity registry and states: battery, firmware update, last seen, and the statistics sensors when
  the user has enabled them;
- `zwave_js/subscribe_node_statistics`, every STATS_SECONDS: Home Assistant answers a subscription
  with the node's statistics as its first event, so one is read and the subscription dropped at once.
  It gives signal (dBm), reply time (ms), commands sent and dropped, and the last working route.

A node's status is Z-Wave's own: alive, asleep, awake, dead or unknown. Only dead is offline. A
sleeping battery node is normal and stays online.

Device keys start 0xff5a ("Z"), then the home id (8 hex) and the node id (4 hex), so they never clash
with a Zigbee address or another source's keys.
"""

from __future__ import annotations

import json
import logging
import threading
import time
from collections.abc import Callable
from typing import Any

from ha_devices import (
    CALL_TIMEOUT,
    DEAD_STATES,
    POLL_SECONDS,
    HaDeviceSource,
    _float,
    _is_timeout,
    _iso,
    _ts,
    owner_entries,
)
from ha_parts import whole_devices

_LOGGER = logging.getLogger(__name__)

ZWAVE_INSTANCE = "zwave"
DOMAIN = "zwave_js"
KEY_PREFIX = "0xff5a"
# The setting without which nothing is sent (zwave_control.py).
SETTING = "zwave_actions"
NOT_ALLOWED = "Turn on Allow changes to Z-Wave in Settings first"
# Statistics are one subscribe and one unsubscribe per node: not on every poll.
STATS_SECONDS = 300
# zwave-js NodeStatus, as Home Assistant's websocket sends it (a number) and its sensor says it (a word).
STATUS_NAMES = {0: "unknown", 1: "asleep", 2: "awake", 3: "dead", 4: "alive"}
STATUSES = frozenset(STATUS_NAMES.values())
# The unique id endings of the Z-Wave JS entities read here ("<home id>.<node id>.<ending>").
UID_STATUS = ".node_status"
UID_CONTROLLER = ".controller_status"
UID_UPDATE = ".firmware_update"
UID_PING = ".ping"
# Entity domains of a device that guards the home: its firmware is only updated on its own.
GUARDS = {"lock": "lock", "alarm_control_panel": "alarm", "siren": "alarm"}
UID_STATS = ".statistics_"
STAT_KEYS = ("rssi", "rtt", "commands_tx", "commands_dropped_tx")
# A node is judged on dropped commands only after this many were sent: one miss in three is not 33 %.
DROPPED_MIN_COMMANDS = 20
DROPPED_DEFAULT_PERCENT = 5
# A 24-hour average signal below this is weak. Z-Wave works at lower levels than Wi-Fi.
WEAK_DBM = -85
MAX_ROUTE = 4  # Z-Wave allows four repeaters


class ZwaveUnavailable(RuntimeError):
    """Home Assistant's Z-Wave JS integration isn't loaded."""


def node_of(device: dict) -> tuple[int, int] | None:
    """A device's (home id, node id) from its ("zwave_js", "<home id>-<node id>") identifier. Longer
    identifiers (the "-<maker>:<type>:<product>" one, an endpoint's child device) are not a node."""
    for identifier in device.get("identifiers") or []:
        if not isinstance(identifier, (list, tuple)) or len(identifier) != 2 or identifier[0] != DOMAIN:
            continue
        parts = str(identifier[1]).split("-")
        if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
            return int(parts[0]), int(parts[1])
    return None


def device_key(device: dict) -> str | None:
    """The tracker's key: 0xff5a, the home id as 8 hex characters and the node id as 4."""
    node = node_of(device)
    if node is None or node[1] > 0xFFFF:
        return None
    return f"{KEY_PREFIX}{node[0] & 0xFFFFFFFF:08x}{node[1]:04x}"


def loaded_entries(entries: list[dict]) -> set[str]:
    return {
        e["entry_id"]
        for e in (entries if isinstance(entries, list) else [])
        if isinstance(e, dict) and e.get("domain") == DOMAIN and e.get("state") == "loaded" and e.get("entry_id")
    }


def zwave_devices(registry: list[dict], entry_ids: set[str]) -> list[dict]:
    """The Z-Wave nodes of the device registry: of the Z-Wave JS config entries, with a node
    identifier, not disabled. The controller is still in the list (see controllers)."""
    out = []
    for device in registry if isinstance(registry, list) else []:
        if not isinstance(device, dict) or device.get("disabled_by"):
            continue
        if not owner_entries(device) & entry_ids:
            continue
        if device_key(device):
            out.append(device)
    return out


def _uid(entity: dict) -> str:
    return str(entity.get("unique_id") or "") if entity.get("platform") == DOMAIN else ""


def controllers(devices: list[dict], entities: list[dict], networks: list[dict]) -> set[str]:
    """The Home Assistant device ids of the controllers: the node `zwave_js/network_status` names as
    the controller's own, and any device that has a controller status sensor."""
    own: set[tuple[int, int]] = set()
    for network in networks:
        controller = network.get("controller") if isinstance(network, dict) else None
        if not isinstance(controller, dict):
            continue
        home = controller.get("home_id")
        if isinstance(home, int) and isinstance(controller.get("own_node_id"), int):
            own.add((home, controller["own_node_id"]))
        for node in controller.get("nodes") or []:
            if isinstance(node, dict) and node.get("is_controller_node") and isinstance(home, int):
                if isinstance(node.get("node_id"), int):
                    own.add((home, node["node_id"]))
    out = {d.get("id") for d in devices if node_of(d) in own}
    for entity in entities if isinstance(entities, list) else []:
        if isinstance(entity, dict) and _uid(entity).endswith(UID_CONTROLLER) and entity.get("device_id"):
            out.add(entity["device_id"])
    return out


def node_statuses(networks: list[dict]) -> dict[tuple[int, int], str]:
    """Each node's status word by (home id, node id), from `zwave_js/network_status` answers."""
    out: dict[tuple[int, int], str] = {}
    for network in networks:
        controller = network.get("controller") if isinstance(network, dict) else None
        if not isinstance(controller, dict) or not isinstance(controller.get("home_id"), int):
            continue
        for node in controller.get("nodes") or []:
            if not isinstance(node, dict) or not isinstance(node.get("node_id"), int):
                continue
            status = node.get("status")
            word = STATUS_NAMES.get(status) if isinstance(status, int) else str(status or "").lower()
            if word in STATUSES:
                out[(controller["home_id"], node["node_id"])] = word
    return out


def _count(value: Any) -> int | None:
    number = _float(value)
    return int(number) if number is not None and number >= 0 else None


def _dbm(value: Any) -> float | None:
    """A signal level in dBm. Z-Wave JS uses 125 to 127 for "no reading", never a real level."""
    number = _float(value)
    return number if number is not None and -128 <= number < 0 else None


def node_readings(devices: list[dict], entities: list[dict], states: list[dict]) -> dict[str, dict]:
    """Per HA device id, from the node's entities: its status word, last seen (the statistics sensor),
    the newest report of its own entities, battery, whether a firmware update waits, and the
    statistics sensors the user enabled (rssi, rtt, commands_tx, commands_dropped_tx)."""
    by_device: dict[str, list[dict]] = {}
    for entity in entities if isinstance(entities, list) else []:
        if isinstance(entity, dict) and entity.get("device_id") and not entity.get("disabled_by"):
            by_device.setdefault(entity["device_id"], []).append(entity)
    state_of = {s.get("entity_id"): s for s in states if isinstance(s, dict)} if isinstance(states, list) else {}
    out: dict[str, dict] = {}
    for device in devices:
        reading: dict[str, Any] = {
            "status": None,
            "last_seen": None,
            "last_reported": None,
            "battery": None,
            "update": None,
            **dict.fromkeys(STAT_KEYS),
        }
        seen = []
        for entity in by_device.get(device.get("id"), []):
            state = state_of.get(entity.get("entity_id"))
            if not state:
                continue
            value = state.get("state")
            attrs = state.get("attributes") or {}
            uid = _uid(entity)
            if uid.endswith(UID_STATUS):
                if value in STATUSES:
                    reading["status"] = value
            elif UID_STATS in uid:
                key = uid.rsplit(UID_STATS, 1)[1]
                if key == "last_seen":
                    reading["last_seen"] = _ts(value)
                elif key == "rssi":
                    reading["rssi"] = _dbm(value)
                elif key == "rtt":
                    reading["rtt"] = _float(value)
                elif key in ("commands_tx", "commands_dropped_tx"):
                    reading[key] = _count(value)
            elif uid.endswith(UID_UPDATE) or str(entity.get("entity_id") or "").startswith("update."):
                if value in ("on", "off"):
                    reading["update"] = bool(reading["update"]) or value == "on"
            else:
                # The node's own values: the newest one reported is a sign of life.
                if value not in DEAD_STATES:
                    at = _ts(state.get("last_reported")) or _ts(state.get("last_updated"))
                    if at:
                        seen.append(at)
                if attrs.get("device_class") == "battery" and attrs.get("unit_of_measurement") == "%":
                    reading["battery"] = _float(value)
        reading["last_reported"] = max(seen) if seen else None
        out[device.get("id")] = reading
    return out


def firmware_of_state(state: Any) -> dict[str, Any] | None:
    """An update entity's state as the tracker's update record: state ("available", "updating", "idle"),
    the versions and the progress in percent. None while Home Assistant can't tell."""
    if not isinstance(state, dict) or state.get("state") not in ("on", "off"):
        return None
    attrs = state.get("attributes") or {}
    installed, latest = attrs.get("installed_version"), attrs.get("latest_version")
    if not installed:
        return None
    busy = attrs.get("in_progress") not in (None, False, "")
    return {
        "state": "updating" if busy else "available" if state["state"] == "on" and latest else "idle",
        "installed_version": str(installed)[:80],
        "latest_version": str(latest)[:80] if latest else None,
        "progress": _float(attrs.get("update_percentage")) if busy else None,
    }


def node_links(devices: list[dict], entities: list[dict]) -> dict[str, dict]:
    """What an action needs of each node, by the tracker's key: its Home Assistant device, its Ping button
    and its firmware update entity, and "guard" for a lock or an alarm."""
    keys = {d.get("id"): device_key(d) for d in devices}
    out: dict[str, dict] = {key: {"device_id": device_id} for device_id, key in keys.items() if key and device_id}
    for entity in entities if isinstance(entities, list) else []:
        key = keys.get(entity.get("device_id")) if isinstance(entity, dict) else None
        entity_id = str(entity.get("entity_id") or "") if key else ""
        if not entity_id or entity.get("disabled_by"):
            continue
        domain = entity_id.split(".", 1)[0]
        if domain == "button" and _uid(entity).endswith(UID_PING):
            out[key]["ping"] = entity_id
        elif domain == "update" and _uid(entity).endswith(UID_UPDATE):
            out[key]["update"] = entity_id
        elif domain in GUARDS:
            out[key]["guard"] = GUARDS[domain]
    return out


def parse_statistics(event: Any, names: dict[str, str]) -> dict[str, Any]:
    """A `zwave_js/subscribe_node_statistics` event as {rssi, rtt, commands_tx, commands_dropped_tx,
    route}. route is the repeaters' names of the last working route, nearest the controller's end
    last: [] is a direct link, None is no route known. `names` maps HA device ids to names."""
    if not isinstance(event, dict):
        return {}
    out: dict[str, Any] = {
        "rssi": _dbm(event.get("rssi")),
        "rtt": _float(event.get("rtt")),
        "commands_tx": _count(event.get("commands_tx")),
        "commands_dropped_tx": _count(event.get("commands_dropped_tx")),
        "route": None,
    }
    lwr = event.get("lwr")
    if isinstance(lwr, dict):
        repeaters = lwr.get("repeaters")
        hops = repeaters if isinstance(repeaters, list) else []
        out["route"] = [str(names.get(hop) or "?") for hop in hops[:MAX_ROUTE]]
        if out["rssi"] is None:
            out["rssi"] = _dbm(lwr.get("rssi"))
    return out


def dropped_percent(sent: Any, dropped: Any, minimum: int = DROPPED_MIN_COMMANDS) -> float | None:
    """The share of commands to a node that were dropped, in percent. `sent` counts the commands that
    got through, so the total is both. None until `minimum` commands were tried."""
    sent, dropped = _count(sent), _count(dropped)
    if sent is None or dropped is None:
        return None
    total = sent + dropped
    if total < max(1, minimum):
        return None
    return dropped * 100 / total


def detail_of(node: tuple[int, int], status: str | None, reading: dict) -> dict[str, Any]:
    """What the tracker keeps in record["zwave"] and the sidebar shows."""
    sent, dropped = reading.get("commands_tx"), reading.get("commands_dropped_tx")
    pct = dropped_percent(sent, dropped)
    route = reading.get("route")
    return {
        "node_id": node[1],
        "home_id": node[0],
        "status": status,
        "rtt": round(reading["rtt"]) if reading.get("rtt") is not None else None,
        "commands_tx": sent,
        "commands_dropped_tx": dropped,
        "dropped_pct": round(pct, 1) if pct is not None else None,
        "route": list(route) if isinstance(route, list) else None,
    }


def _limit(options: dict) -> float:
    value = _float((options or {}).get("zwave_dropped_percent"))
    return value if value is not None and 0 < value <= 100 else DROPPED_DEFAULT_PERCENT


def issues(record: dict, summary: dict, options: dict, add: Callable[..., None], severity: str, info: str) -> None:
    """Z-Wave's own health issues for health.device_issues: dropped commands, a weak signal and a
    waiting firmware update. A dead node is already offline, so its dropped commands are not raised
    on top."""
    # With "Allow changes to Z-Wave" on the versions are known, and health.py says it as for Zigbee2MQTT.
    if record.get("update_available") is True and not record.get("update"):
        add(
            "update",
            info,
            "Firmware update available",
            "Home Assistant has a firmware update for this Z-Wave node.",
            "update_zwave",
        )
    detail = record.get("zwave") if isinstance(record.get("zwave"), dict) else {}
    pct = dropped_percent(detail.get("commands_tx"), detail.get("commands_dropped_tx"))
    if pct is not None and pct >= _limit(options) and detail.get("status") != "dead":
        dropped = detail["commands_dropped_tx"]
        total = detail["commands_tx"] + dropped
        add(
            "zwave_dropped",
            severity,
            "Dropping commands",
            f"Drops {pct:.0f}% of commands: {dropped} of {total} since Z-Wave JS started. "
            "Usually a weak or long route to the controller.",
            "zwave_dropped",
            pct=round(pct),
            dropped=dropped,
            total=total,
        )
    rssi = summary.get("rssi") if isinstance(summary.get("rssi"), dict) else {}
    avg = _float(rssi.get("avg_24h"))
    if avg is not None and avg < WEAK_DBM:
        add(
            "weak_signal",
            severity,
            "Weak signal",
            f"Average Z-Wave signal {avg:.0f} dBm over the last 24 hours.",
            "weak_signal_zwave",
            dbm=round(avg),
        )


def _name(device: dict) -> str:
    return str(device.get("name_by_user") or device.get("name") or device.get("model") or "Z-Wave node")


def device_entries(devices: list[dict], readings: dict[str, dict]) -> list[dict]:
    """The nodes as Zigbee2MQTT's bridge/devices entries. A name two nodes share gets its node id."""
    names: dict[str, int] = {}
    for device in devices:
        names[_name(device)] = names.get(_name(device), 0) + 1
    out = []
    for device in devices:
        name = _name(device)
        if names[name] > 1:
            name = f"{name} (node {node_of(device)[1]})"
        battery = (readings.get(device.get("id")) or {}).get("battery") is not None
        out.append(
            {
                "ieee_address": device_key(device),
                "friendly_name": name,
                "type": "EndDevice",
                "interview_state": "SUCCESSFUL",
                "power_source": "Battery" if battery else None,
                "manufacturer": device.get("manufacturer"),
                "model_id": device.get("model"),
                "software_build_id": device.get("sw_version"),
                "definition": {"model": device.get("model"), "vendor": device.get("manufacturer")},
            }
        )
    return out


class ZwaveSource(HaDeviceSource):
    """Feeds the tracker the Z-Wave JS nodes under the "zwave" network."""

    label = "Z-Wave"

    def __init__(
        self, tracker: Any, connect: Callable[[], Any], stop_event: threading.Event, poll_seconds: int = POLL_SECONDS
    ) -> None:
        super().__init__(tracker, connect, stop_event, ZWAVE_INSTANCE, poll_seconds)
        self._last: dict[str, float] = {}
        # None until tried; False once Home Assistant refused the command for good.
        self.network_supported: bool | None = None
        self.stats_supported: bool | None = None
        self._stats: dict[str, dict] = {}
        self._stats_at = 0.0

    # ------------------------------------------------------------ feeding the tracker
    def apply(
        self,
        devices: list[dict] | None,
        readings: dict[str, dict],
        paused: set[str] | None = None,
        controller: str | None = None,
    ) -> None:
        """One read. None (a failed read) only marks the network offline. `readings` is node_readings
        with each node's "status" and statistics already merged in (see merge)."""
        if devices is None:
            self._mark(False)
            return
        self._mark(True)
        entries = device_entries(devices, readings)
        self.tracker.apply_device_list(ZWAVE_INSTANCE, entries)
        self.tracker.zwave_info = {"controller": controller, "statistics": self.stats_supported is not False}
        for entry, device in zip(entries, devices, strict=True):
            key, name = entry["ieee_address"], entry["friendly_name"]
            reading = readings.get(device.get("id")) or {}
            status = reading.get("status")
            # Asleep and awake are a battery node's normal life: only dead is offline.
            if status == "dead":
                self.tracker.apply_availability(ZWAVE_INSTANCE, name, "offline")
            elif status in ("alive", "asleep", "awake"):
                self.tracker.apply_availability(ZWAVE_INSTANCE, name, "online")
            at = reading.get("last_seen") or reading.get("last_reported")
            if at and at != self._last.get(key):
                # The first read after a start replays a time from before we were listening: not a report.
                first = key not in self._last
                self._last[key] = at
                payload: dict[str, Any] = {"last_seen": _iso(at), "integration": DOMAIN}
                if reading.get("battery") is not None:
                    payload["battery"] = reading["battery"]
                self.tracker.apply_state(ZWAVE_INSTANCE, name, payload, rhythm=not first)
            self.tracker.set_zwave(
                key, detail_of(node_of(device), status, reading), reading.get("rssi"), reading.get("update")
            )

    # ------------------------------------------------------------ Home Assistant's websocket
    def _permanent(self, err: Exception) -> bool:
        text = str(err).lower()
        return "unknown command" in text or "unauthorized" in text

    def networks(self, ws: Any, entry_ids: set[str]) -> list[dict]:
        """`zwave_js/network_status` of each config entry. [] when Home Assistant doesn't give it."""
        if self.network_supported is False:
            return []
        out = []
        for entry_id in sorted(entry_ids):
            try:
                answer = self._call(ws, {"type": "zwave_js/network_status", "entry_id": entry_id})
                self.network_supported = True
            except RuntimeError as err:
                if self._permanent(err):
                    self.network_supported = False
                    _LOGGER.info("Home Assistant gives no Z-Wave network status (%s): reading the status sensors", err)
                    return []
                continue  # the Z-Wave JS server restarting: the sensors cover this read
            if isinstance(answer, dict):
                out.append(answer)
        return out

    def _first_event(self, ws: Any, message: dict) -> Any:
        """Subscribe, take the first event and unsubscribe: a snapshot without a held subscription."""
        self._call(ws, message)
        sub = self._next_id
        try:
            deadline = time.monotonic() + CALL_TIMEOUT
            while not self.stop_event.is_set():
                if time.monotonic() >= deadline:
                    raise TimeoutError(f"no answer to {message['type']}")
                try:
                    reply = json.loads(ws.recv())
                except Exception as err:
                    if _is_timeout(err):
                        continue
                    raise
                if reply.get("id") == sub and reply.get("type") == "event":
                    return reply.get("event")
        finally:
            try:
                self._call(ws, {"type": "unsubscribe_events", "subscription": sub})
            except RuntimeError:
                pass
        return None

    def statistics(self, ws: Any, devices: list[dict], names: dict[str, str]) -> dict[str, dict]:
        """Each node's statistics by HA device id, refreshed every STATS_SECONDS."""
        if self.stats_supported is False:
            return {}
        if self._stats_at and time.monotonic() - self._stats_at < STATS_SECONDS:
            return self._stats
        out: dict[str, dict] = {}
        for device in devices:
            try:
                event = self._first_event(
                    ws, {"type": "zwave_js/subscribe_node_statistics", "device_id": device.get("id")}
                )
                self.stats_supported = True
            except RuntimeError as err:
                if self._permanent(err):
                    self.stats_supported = False
                    _LOGGER.info("Home Assistant gives no Z-Wave statistics (%s): reading the sensors", err)
                    return {}
                continue  # this node only (not found, not loaded)
            parsed = parse_statistics(event, names)
            if parsed:
                out[device.get("id")] = parsed
        self._stats, self._stats_at = out, time.monotonic()
        return out

    def poll(self, ws: Any) -> int:
        entries, registry, entities = self.read(ws)
        registry, entities = whole_devices(registry, entities)
        loaded = loaded_entries(entries)
        if not loaded:
            raise ZwaveUnavailable("the Z-Wave JS integration isn't loaded")
        devices = zwave_devices(registry, loaded)
        networks = self.networks(ws, loaded)
        nodes, controller = split_controller(devices, entities, networks)
        states = self.states(ws, nodes, entities)
        readings = node_readings(nodes, entities, states)
        names = {d.get("id"): _name(d) for d in devices}
        merge(nodes, readings, node_statuses(networks), self.statistics(ws, nodes, names))
        self.apply(nodes, readings, set(), controller)
        self.firmware(nodes, entities, states)
        return len(nodes)

    def firmware(self, nodes: list[dict], entities: list[dict], states: list[dict]) -> None:
        """The versions behind each node's firmware update, only kept while Shepherd may install it."""
        links = node_links(nodes, entities)
        state_of = {s.get("entity_id"): s for s in states if isinstance(s, dict)}
        self.tracker.zwave_links = links
        for key, link in links.items():
            if self.tracker.options.get(SETTING) is not True:
                self.tracker.set_zwave_update(key, None)
                continue
            found = firmware_of_state(state_of.get(link.get("update")))
            if found:  # else the node is out of reach just now: what was known stays
                self.tracker.set_zwave_update(key, found)


def split_controller(devices: list[dict], entities: list[dict], networks: list[dict]) -> tuple[list[dict], str | None]:
    """The nodes to track, and the controller's name (the first one's when there are several)."""
    ids = controllers(devices, entities, networks)
    names = [_name(d) for d in devices if d.get("id") in ids]
    return [d for d in devices if d.get("id") not in ids], (names[0] if names else None)


def merge(
    devices: list[dict], readings: dict[str, dict], statuses: dict[tuple[int, int], str], stats: dict[str, dict]
) -> None:
    """Put the websocket's answers over the sensors': the network status and the node statistics."""
    for device in devices:
        reading = readings.setdefault(device.get("id"), {})
        status = statuses.get(node_of(device))
        if status:
            reading["status"] = status
        for key, value in (stats.get(device.get("id")) or {}).items():
            if value is not None or key not in reading:
                reading[key] = value
