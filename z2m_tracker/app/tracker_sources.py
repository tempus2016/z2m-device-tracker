"""Input from sources other than MQTT: ZHA, Matter, Wi-Fi, Bluetooth, Z-Wave and hubs.

Part of Tracker (tracker.py): these methods use its lock, data and metrics.
"""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Callable
from typing import Any

import bluetooth as bt_source
import bt_coverage
import wifi_detail
import zha_firmware
import zwave as zwave_source
from tracker_base import (
    MAX_OUTAGES,
    MAX_REBOOTS,
    STATUS_ACTIVE,
    _finite,
    _iso_ts,
    _now,
    _stack_of,
)

_LOGGER = logging.getLogger("z2m_tracker")

# A device that went offline up to this long before Off Duty noticed did so because it was switched off.
OFF_DUTY_MARGIN = 300


class SourcesMixin:
    """Input from sources other than MQTT: ZHA, Matter, Wi-Fi, Bluetooth, Z-Wave and hubs."""

    # ------------------------------------------------- input from non-MQTT sources (ZHA)
    # Same handlers as Zigbee2MQTT's messages, without topic parsing: a name may hold any text.

    def _apply(self, what: str, handler: Callable[..., None], *args: Any) -> None:
        try:
            with self.lock:
                handler(*args)
        except ValueError:
            return
        except Exception as err:  # noqa: BLE001 - malformed input from the source
            self._log_bad_message(what, f"{type(err).__name__}: {err}")

    def apply_device_list(self, instance: str, devices: list[dict]) -> None:
        self._apply(f"{instance} device list", self._handle_devices, instance, devices)

    def apply_availability(self, instance: str, name: str, state: str) -> None:
        self._apply(f"{instance} availability", self._handle_availability, instance, name, state)

    def apply_state(self, instance: str, name: str, payload: dict, rhythm: bool = True) -> None:
        """rhythm=False: an event that isn't the device reporting (ZHA battery), so it files no report gap."""
        self._apply(f"{instance} state", self._handle_state, instance, name, json.dumps(payload), False, rhythm)

    def apply_readings(self, instance: str, name: str, payload: dict, keys: set[str], when: str | None) -> None:
        """What a device measures, read from its Home Assistant entities. Not a message: it counts for
        no message rate, rhythm or last seen. keys: every reading the device has, payload or not."""
        self._apply(f"{instance} readings", self._handle_readings, instance, name, payload, keys, when)

    def apply_networkmap(self, instance: str, value: dict) -> None:
        payload = {"status": "ok", "data": {"value": value}}
        self._apply(f"{instance} network map", self._ingest_networkmap, instance, payload)

    def set_bridge_state(self, instance: str, state: str) -> None:
        self._apply(f"{instance} network state", self._handle_bridge_state, instance, state)

    def set_network_info(self, instance: str, channel: int, pan_id: int | None, setup: dict | None = None) -> None:
        """The channel and PAN ID of a network that isn't Zigbee2MQTT's (which sends bridge/info), with what
        is known about its coordinator in `setup`."""
        with self.lock:
            bridge = self._bridge(instance)
            info = {"channel": channel, "pan_id": pan_id, **(setup or {})}
            if bridge.get("info") != info:
                bridge["info"] = info
                self._changed(structural=True)

    @property
    def mqtt_topics(self) -> list[str]:
        """The Zigbee2MQTT base topics read: every network except ZHA's, which isn't an MQTT topic."""
        return [bt for bt in self.base_topics if _stack_of(bt) == "z2m"]

    @property
    def scan_topics(self) -> list[str]:
        """The networks Shepherd may start a routing scan on: Zigbee2MQTT's, and ZHA's with "Allow changes
        to ZHA" on (zha_control.py). The others have no scan to start."""
        zha = ["zha"] if "zha" in self.base_topics and self.options.get("zha_actions") is True else []
        return self.mqtt_topics + zha

    def zha_tools(self, record: dict) -> bool:
        """Whether Shepherd may reconfigure, rename and update this ZHA device (zha_devices.py)."""
        return (
            record.get("instance") == "zha"
            and "zha" in self.base_topics
            and self.options.get("zha_actions") is True
            and record.get("status") == STATUS_ACTIVE
            and record.get("type") != "Coordinator"
        )

    def set_zha_firmware(self, updates: dict[str, str], guarded: dict[str, str]) -> None:
        """ZHA's firmware entities ({entity id: IEEE}) and its locks and alarms, from zha_firmware.find."""
        with self.lock:
            entities = {ieee: entity_id for entity_id, ieee in updates.items()}
            if (entities, guarded) == (self.zha_updates, self.zha_guarded):
                return
            self.zha_updates, self.zha_guarded = entities, dict(guarded)
            for record in self.data["devices"].values():
                # The entity is gone: what it offered can't be installed any more.
                if record.get("instance") == "zha" and record["ieee"] not in entities:
                    record["update"] = None
            self._changed(structural=True)

    def apply_firmware(self, ieee: str, state: dict) -> None:
        """The state of a ZHA device's update entity."""
        with self.lock:
            record = self.data["devices"].get(ieee)
            if record is None or record.get("instance") != "zha":
                return
            update = zha_firmware.payload(state, record.get("update"))
            if update and self._note_update(record, update, _now()):
                self._changed(structural=True)

    def set_zha_backup(self, info: dict) -> None:
        """Facts about ZHA's newest coordinator backup, for the page and the check: never its key."""
        with self.lock:
            self.zha_backup = {"found": True, "via": "zha", **info, "read_at": time.time()}
            self._backups_at = 0.0
            self.coordinator_backups()  # now, not at the next health pass: Back up now shows its result
            self._changed(structural=True)

    def instance_of(self, ieee: str) -> str | None:
        """The network a known device belongs to, or None."""
        record = self.data["devices"].get(ieee) if isinstance(ieee, str) else None
        return record.get("instance") if record else None

    def is_frozen(self, record: dict) -> bool:
        """A device from a network this app no longer listens to, or one its source stopped reading (a
        Wi-Fi integration unticked): history kept, no checks or requests."""
        if record.get("paused"):
            return True
        instance = record.get("instance")
        return isinstance(instance, str) and instance not in ("", "unknown") and instance not in self.base_topics

    def set_paused(self, instance: str, keys: set[str]) -> None:
        """The devices of a network its source knows but no longer reads (their integration unticked):
        frozen until read again, never counted as gone from the device list."""
        with self.lock:
            changed = False
            for ieee, record in self.data["devices"].items():
                if record.get("instance") != instance:
                    continue
                paused = ieee in keys
                if bool(record.get("paused")) != paused:
                    if paused:
                        record["paused"] = True
                    else:
                        record.pop("paused", None)
                    changed = True
            if changed:
                self._changed(structural=True)

    def set_source_ids(self, instance: str, ids: dict[str, str]) -> None:
        """Which Home Assistant device each device of a network is, for a network read from HA's registries."""
        with self.lock:
            self.ha_source_ids[instance] = ids
            for ha_id, key in reversed(ids.items()):  # a merged device's owning copy comes first
                self.ha_source_keys[key] = ha_id

    def set_off_duty(self, marks: dict[str, dict], complete: bool = True) -> int:
        """Mark the devices Off Duty has off on purpose (off_duty.parse), by Home Assistant device id.

        A device whose mark is gone is watched again, unless the answer wasn't complete. Returns how
        many devices changed."""
        changed = 0
        with self.lock:
            devices = self.data["devices"]
            wanted = {ieee: marks[ha_id] for ieee, ha_id in self.ha_device_ids.items() if ha_id in marks}
            for ids in self.ha_source_ids.values():
                wanted.update({key: marks[ha_id] for ha_id, key in ids.items() if ha_id in marks})
            for ieee, record in devices.items():
                mark, before = wanted.get(ieee), record.get("off_duty")
                if record.get("type") == "Coordinator" or mark == before or (mark is None and not complete):
                    continue
                changed += 1
                if mark is None:
                    self._back_on_duty(record)
                    continue
                record["off_duty"] = mark
                if before is None:
                    # It often goes offline just before Off Duty's answer is read: that is no outage either.
                    outages = record.get("outages") or []
                    if outages and not outages[-1].get("end"):
                        start = _iso_ts(outages[-1].get("start"))
                        if start >= _iso_ts(mark["since"]) - OFF_DUTY_MARGIN:
                            outages.pop()
                        else:
                            outages[-1]["end"] = max(mark["since"], outages[-1]["start"], key=_iso_ts)
            if changed:
                self._changed(structural=True)
        if changed:
            self._health_changed()
        return changed

    def _back_on_duty(self, record: dict) -> None:
        """Watch a device again. It counts as offline, late or silent from now, not from when it was
        meant to be off."""
        now = _now()
        del record["off_duty"]
        record["on_duty_since"] = now
        if record.get("availability") == "offline":
            record["availability_since"] = now
            outages = record.setdefault("outages", [])
            outages.append({"start": now, "end": None})
            del outages[: max(0, len(outages) - MAX_OUTAGES)]

    def set_zwave(self, ieee: str, detail: dict, rssi: Any = None, update: bool | None = None) -> None:
        """A Z-Wave node's status, route, reply time and dropped commands (record["zwave"]), its signal
        in dBm when one was read, and whether a firmware update waits. None of it is a report."""
        with self.lock:
            record = self.data["devices"].get(ieee)
            if record is None:
                return
            if _finite(rssi):
                record["rssi"] = rssi
                self.metrics.add_rssi(ieee, rssi)
            if isinstance(update, bool) and record.get("update_available") is not update:
                record["update_available"] = update
                self._changed(structural=True)
            if record.get("zwave") != detail:
                record["zwave"] = detail
                self._changed(structural=True)

    def set_zwave_update(self, ieee: str, update: dict | None) -> None:
        """The firmware versions and progress Home Assistant gives for a Z-Wave node (zwave.firmware_of_state)."""
        with self.lock:
            record = self.data["devices"].get(ieee)
            if record is None or record.get("update") == update:
                return
            old = (record.get("update") or {}).get("installed_version")
            new = (update or {}).get("installed_version")
            if old and new and old != new:
                record["firmware_changed"] = _now()
                self._add_event(
                    _now(), record["instance"], ieee, record.get("friendly_name"), "firmware updated", f"Now on {new}"
                )
            record["update"] = update
            self._changed(structural=True)

    def zwave_event(self, ieee: str, kind: str) -> None:
        """How something Shepherd asked a Z-Wave node for ended, in its timeline."""
        with self.lock:
            record = self.data["devices"].get(ieee)
            if record is not None:
                self._add_event(_now(), record["instance"], ieee, record.get("friendly_name"), kind, "")
                self._changed(structural=True)

    def _zwave_block(self, record: dict) -> str | None:
        """Why nothing can be asked of this Z-Wave node, or None. Caller holds the lock."""
        if self.options.get(zwave_source.SETTING) is not True:
            return zwave_source.NOT_ALLOWED
        if record["status"] != STATUS_ACTIVE or self.is_frozen(record):
            return "Device is not active in Z-Wave"
        if not (self.zwave_links.get(record["ieee"]) or {}).get("device_id"):
            return "Home Assistant hasn't listed this node yet"
        return None

    def can_ping_zwave(self, record: dict) -> str | None:
        """Why this node can't be pinged, or None. Only a battery node that is awake answers."""
        block = self._zwave_block(record)
        if block:
            return block
        if not self.zwave_links[record["ieee"]].get("ping"):
            return "Home Assistant has no Ping button for this node"
        status = (record.get("zwave") or {}).get("status")
        if status == "asleep" or (status not in ("alive", "awake", "dead") and self.is_battery_device(record)):
            return "Battery devices sleep, so they can't be pinged"
        return None

    def can_rebuild(self, record: dict) -> str | None:
        """Why this node's routes can't be rebuilt, or None."""
        block = self._zwave_block(record)
        if block:
            return block
        # Node IDs above 255 are Z-Wave Long Range: those nodes talk to the controller directly.
        node = (record.get("zwave") or {}).get("node_id")
        if isinstance(node, int) and node > 255:
            return "Z-Wave Long Range nodes have no routes to rebuild"
        return None

    def set_hub_detail(self, ieee: str, area: str | None, detail: dict) -> None:
        """The area of a device behind a hub, its real Zigbee address and the state of its Zigbee link when
        the hub's integration gives one (record["hub"]). Not a report."""
        with self.lock:
            record = self.data["devices"].get(ieee)
            if record is not None and (record.get("area"), record.get("hub")) != (area, detail):
                record.update(area=area, hub=detail)
                self._changed(structural=True)

    def set_bluetooth(
        self, ieee: str, address: str | None, source: str, receiver_name: str, rssi: Any, at: float
    ) -> None:
        """A Bluetooth device's best receiver now and one heard-by sample (record["bluetooth"]). Not a report."""
        with self.lock:
            record = self.data["devices"].get(ieee)
            if record is None:
                return
            detail = dict(record.get("bluetooth") or {})
            structural = detail.get("receiver") != source or detail.get("receiver_name") != receiver_name
            detail.update(address=address, receiver=source, receiver_name=receiver_name)
            detail["heard"] = bt_source.add_heard(detail.get("heard"), at, source, rssi if _finite(rssi) else None)
            if _finite(rssi):
                detail["levels"] = bt_coverage.add_level(detail.get("levels"), at, source, rssi)
            record["bluetooth"] = detail
            self._changed(structural=structural)

    def set_bluetooth_receivers(
        self,
        scanners: dict | None,
        allocations: dict | None,
        heard: set[str],
        owners: dict[str, dict],
        now: float,
        scanner_list: bool | None = None,
        slots: bool | None = None,
    ) -> None:
        """The Bluetooth receivers after one read (see bluetooth.update_receivers), kept in data["bt_receivers"]."""
        with self.lock:
            before = self.data.get("bt_receivers") or {}
            after = bt_source.update_receivers(before, scanners, allocations, heard, owners, now)
            self.bluetooth_info = {"scanner_list": scanner_list, "slots": slots}
            if after != before:
                self.data["bt_receivers"] = after
                structural = {k: (v.get("online"), v.get("name"), v.get("free")) for k, v in after.items()} != {
                    k: (v.get("online"), v.get("name"), v.get("free")) for k, v in before.items()
                }
                self._changed(structural=structural)

    def forget_bluetooth_receiver(self, source: str) -> bool:
        """Forget an offline Bluetooth receiver by hand. Online and unknown ones stay; a receiver Home
        Assistant still lists comes back on the next read."""
        with self.lock:
            receivers = self.data.get("bt_receivers")
            row = receivers.get(source) if isinstance(receivers, dict) and isinstance(source, str) else None
            if not isinstance(row, dict) or row.get("online") is not False:
                return False
            del receivers[source]
            self._changed(structural=True)
            return True

    def record_reboot(self, ieee: str, at: str) -> None:
        """A device restarted at `at` (ISO): kept in record["reboots"] (the last MAX_REBOOTS) and as an event."""
        with self.lock:
            record = self.data["devices"].get(ieee)
            if record is None:
                return
            reboots = record.get("reboots") if isinstance(record.get("reboots"), list) else []
            if at in reboots:
                return
            reboots.append(at)
            record["reboots"] = sorted(r for r in reboots if isinstance(r, str))[-MAX_REBOOTS:]
            self._add_event(_now(), record["instance"], ieee, record.get("friendly_name"), "rebooted", "")
            self._changed(structural=True)

    def record_reboot_reason(self, ieee: str, at: str, reason: str) -> None:
        """Why the restart recorded at `at` happened, as the device says it: kept in
        record["reboot_reasons"] as [at, raw text] (the last MAX_REBOOTS). Optional: older records
        and devices without a reset-reason entity have none."""
        with self.lock:
            record = self.data["devices"].get(ieee)
            if record is None or not isinstance(reason, str) or not reason:
                return
            kept = record.get("reboot_reasons") if isinstance(record.get("reboot_reasons"), list) else []
            kept = [r for r in kept if isinstance(r, list) and len(r) == 2 and isinstance(r[0], str) and r[0] != at]
            kept.append([at, reason[: wifi_detail.MAX_REASON_LENGTH]])
            record["reboot_reasons"] = sorted(kept, key=lambda r: r[0])[-MAX_REBOOTS:]
            self._changed(structural=True)

    def record_wifi_detail(self, ieee: str, detail: dict) -> None:
        """Free memory (bytes), loop time (ms) and the last reset reason of a Wi-Fi device, one key
        per kind the device has an entity for. A kind it no longer has is forgotten; a None (the
        entity says nothing right now) keeps the last value. Free memory also keeps its daily low
        in record["memory_days"] (wifi_detail.MEMORY_DAYS days)."""
        with self.lock:
            record = self.data["devices"].get(ieee)
            if record is None:
                return
            changed = False
            for kind in (wifi_detail.MEMORY, wifi_detail.LOOP, wifi_detail.REASON):
                if kind not in detail:
                    if kind in record:
                        del record[kind]
                        changed = True
                    continue
                value = detail[kind]
                if value is not None and record.get(kind) != value:
                    record[kind] = value
                    changed = True
            if wifi_detail.MEMORY not in detail:
                if "memory_days" in record:
                    del record["memory_days"]
            elif detail[wifi_detail.MEMORY] is not None:
                days = wifi_detail.add_daily_min(record.get("memory_days"), self._today(), detail[wifi_detail.MEMORY])
                if days != record.get("memory_days"):
                    record["memory_days"] = days
                    changed = True
            if changed:
                self._changed(structural=False)

    def record_reconnect(self, ieee: str, at: str) -> None:
        """A Wi-Fi device rejoined its router at `at` (ISO): kept in record["reconnects"], no event
        (a phone rejoins every time it comes home)."""
        with self.lock:
            record = self.data["devices"].get(ieee)
            if record is None:
                return
            seen = record.get("reconnects") if isinstance(record.get("reconnects"), list) else []
            if at in seen:
                return
            seen.append(at)
            record["reconnects"] = sorted(r for r in seen if isinstance(r, str))[-MAX_REBOOTS:]
            self._changed(structural=False)
