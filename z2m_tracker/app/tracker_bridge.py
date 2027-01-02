"""Bridge messages from Zigbee2MQTT: state, health, info, config changes and upgrade impact.

Part of Tracker (tracker.py): these methods use its lock, data and metrics.
"""

from __future__ import annotations

import logging
import time
from datetime import date, datetime, timezone
from typing import Any

import sources
from health import (
    z2m_availability,
    z2m_setup,
)
from tracker_base import (
    MAX_EVENTS,
    MAX_SETTINGS,
    NEVER_COPY,
    NOT_OPTIONS,
    _display_name,
    _finite,
    _ieee,
    _loads,
    _now,
    _stack_of,
    _text,
    record_memory,
    setting_value,
)
from tracker_group_edit import group_options
from tracker_z2m_admin import block_list
from upgrade_impact import (
    ISSUE_MAX_DAYS,
    ISSUE_MIN_DAYS,
    MAX_UPGRADES,
    MERGE_SECONDS,
    after_window,
    before_window,
    merge_changes,
    summary,
    window_stats,
)
from upgrade_impact import ts as upgrade_ts
from z2m_config import KEEP_CHANGES, describe
from z2m_config import diff as config_diff
from z2m_config import flatten as config_flatten

_LOGGER = logging.getLogger("z2m_tracker")


class BridgeMixin:
    """Bridge messages from Zigbee2MQTT: state, health, info, config changes and upgrade impact."""

    # ------------------------------------------------------------ Z2M actions

    def _bridge(self, base_topic: str) -> dict:
        bridges = self.data.setdefault("bridges", {})
        return bridges.setdefault(
            base_topic, {"state": None, "since": None, "outages": [], "restarts": [], "info": {}, "health": {}}
        )

    def _handle_bridge_state(self, base_topic: str, text: str) -> None:
        state = text.strip()
        if state.startswith("{"):
            state = (_loads(state) or {}).get("state", "")
        if state not in ("online", "offline"):
            return
        bridge = self._bridge(base_topic)
        previous = bridge.get("state")
        if previous == state:
            return
        now = _now()
        bridge["state"] = state
        bridge["since"] = now
        if state == "offline":
            # Nothing is heard from this network now: the gap each device's next message ends isn't its rhythm.
            unheard = [
                r["ieee"] for r in self.data["devices"].values() if r.get("instance") == base_topic and r.get("ieee")
            ]
            self.metrics.deaf(unheard)
            self._motion_unheard(unheard)
            bridge["outages"].append({"start": now, "end": None})
            del bridge["outages"][: max(0, len(bridge["outages"]) - 100)]
            self._add_event(
                now,
                base_topic,
                "network",
                "Network",
                "network offline",
                "ZHA stopped (coordinator or Home Assistant's ZHA integration unavailable)"
                if _stack_of(base_topic) == "zha"
                else "Matter stopped (the Matter server or Home Assistant's Matter integration unavailable)"
                if _stack_of(base_topic) == "matter"
                else "Wi-Fi devices not read (Home Assistant unreachable)"
                if _stack_of(base_topic) == "wifi"
                else "Bluetooth devices not read (Home Assistant unreachable)"
                if _stack_of(base_topic) == "bluetooth"
                else "Z-Wave stopped (Z-Wave JS or Home Assistant's Z-Wave integration unavailable)"
                if _stack_of(base_topic) == "zwave"
                else f"{sources.label(base_topic)} not read (the hub or its Home Assistant integration unavailable)"
                if sources.is_hub(base_topic)
                else "Picked devices not read (Home Assistant unreachable or starting)"
                if _stack_of(base_topic) == "picked"
                else "Zigbee2MQTT stopped (coordinator or service offline)",
            )
        else:
            # The network is heard again: its devices' Stopped reporting clock restarts now.
            self._bridge_back[base_topic] = time.time()
        if state == "online" and previous == "offline":
            if bridge["outages"] and not bridge["outages"][-1].get("end"):
                bridge["outages"][-1]["end"] = now
            bridge["restarts"].append(now)
            del bridge["restarts"][: max(0, len(bridge["restarts"]) - 100)]
            running = f"{sources.REGISTRY[_stack_of(base_topic)].label} is running again"
            self._add_event(now, base_topic, "network", "Network", "network online", running)
        self._changed(structural=True)

    def _handle_bridge_health(self, base_topic: str, health: dict) -> None:
        def obj(value: Any) -> dict:
            return value if isinstance(value, dict) else {}

        def num(value: Any) -> Any:
            return value if _finite(value) else None

        bridge = self._bridge(base_topic)
        process = obj(health.get("process"))
        uptime = num(process.get("uptime_sec"))
        if uptime is not None and not 0 <= uptime < 1e10:
            uptime = None
        previous = obj(bridge.get("health")).get("uptime_sec")
        if uptime is not None and _finite(previous) and uptime + 120 < previous:
            now = _now()
            bridge["restarts"].append(now)
            del bridge["restarts"][: max(0, len(bridge["restarts"]) - 100)]
            self._add_event(
                now, base_topic, "network", "Network", "zigbee2mqtt restarted", f"Was up {int(previous // 3600)} h"
            )
            self.revision += 1
        for ieee, stats in obj(health.get("devices")).items():
            record = self.data["devices"].get(str(ieee).lower())
            if record is None or not isinstance(stats, dict):
                continue
            record["z2m_stats"] = {
                "messages": num(stats.get("messages")),
                "per_sec": num(stats.get("messages_per_sec")),
                "leave_count": num(stats.get("leave_count")),
                "nwk_changes": num(stats.get("network_address_changes")),
                "since": _now()
                if uptime is None
                else datetime.fromtimestamp(time.time() - uptime, tz=timezone.utc).isoformat(timespec="minutes"),
            }
        mqtt = obj(health.get("mqtt"))
        memory = num(process.get("memory_used_mb"))
        load = obj(health.get("os")).get("load_average")
        bridge["health"] = {
            "uptime_sec": uptime,
            "memory_mb": memory,
            "mqtt_connected": mqtt.get("connected") if isinstance(mqtt.get("connected"), bool) else None,
            "mqtt_published": num(mqtt.get("published")),
            "mqtt_received": num(mqtt.get("received")),
            "os_load": num(load[0]) if isinstance(load, list) and load else None,
            "updated": _now(),
        }
        if memory is not None and 0 < memory < 1e7:
            bridge["memory_days"] = record_memory(bridge.get("memory_days") or [], self._today(), round(memory, 1))
        self._soft_change()

    def _today(self) -> date:
        return datetime.fromtimestamp(time.time(), tz=self.local_tz).date()

    def _handle_info(self, base_topic: str, info: dict) -> None:
        def obj(value: Any) -> dict:
            return value if isinstance(value, dict) else {}

        coordinator = obj(info.get("coordinator"))
        network = obj(info.get("network"))
        meta = obj(coordinator.get("meta"))
        firmware = meta.get("revision") or meta.get("version") or meta.get("firmware")
        slim = {
            "version": _text(info.get("version"), 40),
            "commit": _text(info.get("commit"), 40),
            "coordinator_type": _text(coordinator.get("type"), 40),
            "coordinator_ieee": _ieee(coordinator.get("ieee_address")),
            "firmware": _text(str(firmware), 80) if firmware is not None else None,
            "channel": network.get("channel") if _finite(network.get("channel")) else None,
            "pan_id": network.get("pan_id") if _finite(network.get("pan_id")) else None,
            "restart_required": bool(info.get("restart_required")),
            # Only Z2M's availability settings, not its whole config, to keep history.json small.
            "availability": z2m_availability(info),
            # Connection, adapter, versions etc. for the Coordinators card: a few display fields, no secrets.
            **z2m_setup(info),
        }
        bridge = self._bridge(base_topic)
        if bridge.get("info") != slim:
            old = bridge.get("info") or {}
            changes = []
            if old.get("version") and slim["version"] and old["version"] != slim["version"]:
                self._add_event(
                    _now(),
                    base_topic,
                    "network",
                    "Network",
                    "zigbee2mqtt updated",
                    f"{old['version']} → {slim['version']}",
                )
                changes.append({"what": "zigbee2mqtt", "from": old["version"], "to": slim["version"]})
            if old.get("firmware") and slim["firmware"] and old["firmware"] != slim["firmware"]:
                self._add_event(
                    _now(),
                    base_topic,
                    "network",
                    "Network",
                    "coordinator firmware updated",
                    f"{old['firmware']} → {slim['firmware']}",
                )
                changes.append({"what": "firmware", "from": old["firmware"], "to": slim["firmware"]})
            if changes:
                self._record_upgrade(base_topic, changes)
            bridge["info"] = slim
            self._changed(structural=True)
        if isinstance(info.get("config"), dict):
            options = group_options(info["config"].get("groups"))
            if options != self.group_options.get(base_topic):
                self.group_options[base_topic] = options
                self.revision += 1
            blocked = block_list(info["config"])
            if blocked != self._blocked.get(base_topic, []):
                self._blocked[base_topic] = blocked
                self.revision += 1
            self._track_config(base_topic, info["config"])
        on = bool(info.get("permit_join"))
        # Z2M 2.x: permit_join_end is an epoch in ms. 1.x: permit_join_timeout is seconds left.
        end = info.get("permit_join_end") or info.get("permit_join_timeout")
        end_iso = None
        if _finite(end) and 0 < end < 1e14:
            end_ts = end / 1000 if end > 1e11 else time.time() + min(end, 86400)
            end_iso = datetime.fromtimestamp(end_ts, tz=timezone.utc).isoformat(timespec="seconds")
        state = {"on": on, "end": end_iso}
        previous = self.permit.get(base_topic)
        if on and base_topic not in self.permit_meta:
            self._permit_opened(base_topic, known_closed=previous is not None and not previous.get("on"))
        elif not on:
            self.permit_meta.pop(base_topic, None)
            self._permit_hint.pop(base_topic, None)
        if previous != state:
            self.permit[base_topic] = state
            if not on and base_topic in self.pairing_sessions:
                self.pairing_sessions[base_topic]["active"] = False
            self.revision += 1

    def _remember_options(self, config: dict) -> None:
        """Keep each device's Zigbee2MQTT options (temperature_calibration, ...) in its record, so a
        replacement can be given them even after the old device is gone from Zigbee2MQTT."""
        devices = config.get("devices")
        if not isinstance(devices, dict):
            return
        for key, entry in devices.items():
            ieee = _ieee(key)
            record = self.data["devices"].get(ieee) if ieee else None
            if record is None or not isinstance(entry, dict):
                continue
            options = {
                k: v for k, v in entry.items() if k not in NOT_OPTIONS and setting_value(v) and not NEVER_COPY.search(k)
            }
            options = dict(list(options.items())[:MAX_SETTINGS])
            if (record.get("z2m_options") or {}) != options:
                self._calibration_changed(ieee, record.get("z2m_options") or {}, options)
                if options:
                    record["z2m_options"] = options
                else:
                    record.pop("z2m_options", None)
                self._changed(structural=False)

    def _track_config(self, base_topic: str, config: dict) -> None:
        """Compare Zigbee2MQTT's settings with the last copy and log what changed.

        The first copy is the baseline, like the first device list. Network-wide changes go on the
        Coordinators card and one network event; a device's own options go on that device's logbook."""
        if isinstance(config.get("devices"), dict):
            self._config_devices[base_topic] = config["devices"]
        self._remember_options(config)
        flat = config_flatten(config)
        store = self.data.setdefault("z2m_config", {})
        previous = store.get(base_topic)
        if previous == flat:
            return
        store[base_topic] = flat
        if previous is None:
            self.dirty = True
            return
        changes = config_diff(previous, flat)
        when = _now()
        bridge = self._bridge(base_topic)
        log = bridge.setdefault("config_changes", [])
        network_lines = []
        by_device: dict[str, list[str]] = {}
        for change in changes:
            log.append({"time": when, **change})
            ieee = change.get("ieee")
            if ieee and ieee in self.data["devices"]:
                by_device.setdefault(ieee, []).append(describe(change))
            elif not ieee:
                network_lines.append(describe(change))
        if len(log) > KEEP_CHANGES:
            del log[: len(log) - KEEP_CHANGES]
        if network_lines:
            more = f" (+{len(network_lines) - 3} more)" if len(network_lines) > 3 else ""
            self._add_event(
                when, base_topic, "network", "Network", "settings changed", "; ".join(network_lines[:3]) + more
            )
        for ieee, lines in by_device.items():
            self._add_event(
                when, base_topic, ieee, _display_name(self.data["devices"][ieee]), "settings changed", "; ".join(lines)
            )
        self._changed(structural=True)

    # ------------------------------------------------------- upgrade impact

    def _upgrade_window(self, base_topic: str, start: float, end: float) -> dict | None:
        events = self.data["events"]
        # A full event list has been trimmed: leaves before its oldest event are no longer known.
        events_from = upgrade_ts(events[0].get("time")) if len(events) >= MAX_EVENTS and events else None
        with self.metrics.lock:
            return window_stats(
                base_topic,
                start,
                end,
                self.data["devices"],
                self.metrics.series,
                events,
                self.scans.get(base_topic) or [],
                events_from,
            )

    def _record_upgrade(self, base_topic: str, changes: list[dict]) -> None:
        """Remember a Zigbee2MQTT or coordinator firmware change, with the network's numbers for the week before."""
        now = time.time()
        upgrades = self.data.setdefault("upgrades", {}).setdefault(base_topic, [])
        last = upgrades[-1] if upgrades else None
        last_at = upgrade_ts(last.get("at")) if last else None
        if last is not None and last_at is not None and now - last_at < MERGE_SECONDS:
            last["changes"] = merge_changes(last["changes"], changes)
            if not last["changes"]:
                upgrades.pop()
        else:
            if last is not None and last.get("after") is None:
                # The next upgrade ends this one's "after" week early; keep what it got.
                start, end = after_window(last, now)
                last["after"] = self._upgrade_window(base_topic, start, end)
            start, end = before_window(now, last)
            upgrades.append(
                {
                    "at": _now(),
                    "changes": changes,
                    "before": self._upgrade_window(base_topic, start, end),
                    "after": None,
                }
            )
            del upgrades[: max(0, len(upgrades) - MAX_UPGRADES)]
        self._upgrade_rev += 1
        self._changed(structural=True)

    def upgrade_impact(self, now: float) -> dict[str, dict]:
        """Per network: the latest upgrade's week before against the week after, and earlier upgrades.

        Recomputed once an hour. When the latest upgrade's week is over, its "after" numbers are stored.
        """
        key = (int(now // 3600), self._upgrade_rev)
        if self._impact_key == key:
            return self._impact
        out: dict[str, dict] = {}
        with self.lock:
            for bt, upgrades in (self.data.get("upgrades") or {}).items():
                if bt not in self.base_topics or not upgrades:
                    continue
                latest = upgrades[-1]
                after = latest.get("after")
                if after is None:
                    start, end = after_window(latest)
                    after = self._upgrade_window(bt, start, min(end, now))
                    if now >= end:
                        latest["after"] = after
                        self.dirty = True
                result = summary(upgrades, after, now)
                if result:
                    out[bt] = result
        self._impact, self._impact_key = out, key
        return out

    def _upgrade_issue(self, bt: str, label: str, now: float) -> dict | None:
        latest = (self.upgrade_impact(now).get(bt) or {}).get("latest")
        if not latest or latest["verdict"] != "worse" or latest["elapsed_days"] < ISSUE_MIN_DAYS:
            return None
        at = upgrade_ts(latest["at"])
        if at is None or now - at > ISSUE_MAX_DAYS * 86400:
            return None
        # The upgrade's time is part of the key, so dismissing this one leaves the next upgrade's warning alone.
        key = f"upgrade_worse:{bt}:{latest['at']}"
        if key in (self.data.get("dismissed_advice") or []):
            return None
        names = {
            "offline_per_day": "devices going offline per day",
            "lqi": "average link quality",
            "msg_per_hour": "messages per hour",
            "leaves_per_day": "devices leaving per day",
            "parent_changes_per_scan": "parent router changes per routing scan",
        }
        worse = [m for m in latest["metrics"] if m["status"] == "worse"]
        what = " and ".join(
            f"{'Zigbee2MQTT' if c['what'] == 'zigbee2mqtt' else 'coordinator firmware'} {c['to']}"
            for c in latest["changes"]
        )
        moment = datetime.fromtimestamp(at, tz=self.local_tz)
        day = f"{moment.day} {moment.strftime('%b')}"
        listing = ", ".join(f"{names[m['key']]} {m['before']:g} → {m['after']:g}" for m in worse)
        return {
            "key": key,
            "kind": "upgrade_worse",
            "label": "Worse since the upgrade",
            "severity": "info",
            "ieee": f"network:{bt}",
            "title": "Worse since the upgrade",
            "detail": f"Since {what} ({day}): {listing}. Network → Coordinator has the full comparison.",
            "msg": "upgrade_worse",
            "params": {"changes": latest["changes"], "at": latest["at"], "metrics": worse},
            "name": f"{label} network",
            "instance": bt,
        }
