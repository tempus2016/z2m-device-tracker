"""Network-level health: coordinator backups and temperature, bridge problems, channels, the radio view.

Part of Tracker (tracker.py): these methods use its lock, data and metrics.
"""

from __future__ import annotations

import json
import logging
import os
import re
import time
from datetime import datetime, timezone
from typing import Any

import bluetooth as bt_source
import channels
import coordinator_temp
import dip_cause
import expected_outage
import sources
from thread import issues as thread_issues
from tracker_base import (
    BACKUP_MAX_AGE,
    BACKUP_REFRESH,
    CHANNEL_CHANGE_TEXT,
    LAST_SEEN_TEXT,
    STATUS_ACTIVE,
    WARRANTY_SOON_DAYS,
    _display_name,
    _iso_ts,
    _now,
    _stack_of,
    hop_summary,
    memory_growth,
    task_due,
    warranty_end,
)

_LOGGER = logging.getLogger("z2m_tracker")

# ZHA's backups are read every hour; this long after the last answer the facts are too old to judge by.
ZHA_BACKUP_TRUST = 86400


class NetworkMixin:
    """Network-level health: coordinator backups and temperature, bridge problems, channels, the radio view."""

    # ------------------------------------------------------ coordinator backup

    def _z2m_dirs(self) -> dict[str, str]:
        """Map base topic -> Zigbee2MQTT data folder, for folders inside the HA config directory."""
        found: dict[str, str] = {}
        try:
            entries = sorted(os.listdir(self.config_dir))
        except OSError:
            return found
        for entry in entries:
            folder = os.path.join(self.config_dir, entry)
            config = os.path.join(folder, "configuration.yaml")
            if not entry.lower().startswith("zigbee2mqtt") or not os.path.isfile(config):
                continue
            topic = "zigbee2mqtt"
            try:
                with open(config, encoding="utf-8") as handle:
                    in_mqtt = False
                    for line in handle:
                        if re.match(r"^\S", line):
                            in_mqtt = line.startswith("mqtt:")
                            continue
                        match = re.match(r"^\s+base_topic:\s*['\"]?([^'\"#\s]+)", line)
                        if in_mqtt and match:
                            topic = match.group(1)
                            break
            except OSError:
                continue
            found.setdefault(topic, folder)
        return found

    def coordinator_backups(self, force: bool = False) -> dict[str, dict]:
        if not force and time.time() - self._backups_at < BACKUP_REFRESH:
            return self._backups
        dirs = self._z2m_dirs()
        out: dict[str, dict] = {}
        for bt in self.base_topics:
            if bt == "zha":
                # Read from Home Assistant, not from a file. After a day without an answer nothing is claimed.
                fresh = self.zha_backup and time.time() - self.zha_backup["read_at"] < ZHA_BACKUP_TRUST
                out[bt] = {k: v for k, v in self.zha_backup.items() if k != "read_at"} if fresh else {"found": False}
                continue
            folder = dirs.get(bt)
            if not folder:
                out[bt] = {"found": False}
                continue
            path = os.path.join(folder, "coordinator_backup.json")
            info: dict[str, Any] = {
                "found": True,
                "folder": os.path.relpath(folder, self.config_dir),
                "exists": os.path.isfile(path),
            }
            if info["exists"]:
                try:
                    info["modified"] = datetime.fromtimestamp(os.path.getmtime(path), tz=timezone.utc).isoformat(
                        timespec="seconds"
                    )
                    with open(path, "rb") as handle:
                        raw = handle.read()
                    backup = json.loads(raw)
                    meta = backup.get("metadata") or {}
                    info.update(
                        {
                            "date": self._to_utc_iso((meta.get("internal") or {}).get("date")) or info["modified"],
                            "source": meta.get("source"),
                            "channel": backup.get("channel"),
                            "pan_id": backup.get("pan_id"),
                            "devices": len(backup.get("devices") or []),
                            "has_key": bool((backup.get("network_key") or {}).get("key")),
                        }
                    )
                    self.backup_history.consider(bt, raw, backup, info["date"], time.time(), self._names_by_ieee())
                except (OSError, ValueError, AttributeError) as err:
                    info["error"] = f"Couldn't read it: {err}"
            out[bt] = info
        self._backups = out
        self._backups_at = time.time()
        return out

    def _names_by_ieee(self) -> dict[str, str]:
        with self.lock:
            return {ieee: name for ieee, record in self.data["devices"].items() if (name := _display_name(record))}

    def backup_copies(self) -> dict[str, list[dict]]:
        """Kept copies of each network's coordinator backup, newest first (see backup_history)."""
        names = self._names_by_ieee()
        return {bt: self.backup_history.rows(bt, names) for bt in self.base_topics}

    # English text of each backup problem; the sidebar translates the same keys (issue.<msg>.detail).
    BACKUP_TEXT = {
        "backup_missing": "There's no coordinator_backup.json in its data folder. Without it, a replacement coordinator can't take over the network and every device must be re-paired.",
        "backup_unreadable": "coordinator_backup.json exists but is unreadable. {error}",
        "backup_no_key": "coordinator_backup.json has no network key, so it can't restore the network.",
        "backup_channel": "The backup is for channel {backup} but the network runs on channel {network}. It's from an older network and wouldn't restore this one.",
        "backup_pan": "The backup's PAN ID ({backup}) doesn't match the running network ({network}). It's from an older network and wouldn't restore this one.",
        "backup_missing_zha": "ZHA has no coordinator backup. Without one, a replacement coordinator can't take over the network and every device must be re-paired.",
        "backup_old_zha": "ZHA's last coordinator backup is {n} days old. ZHA normally makes one every day, so making it may be failing.",
        "backup_old": "The last coordinator backup is {n} days old. Zigbee2MQTT normally refreshes it at least daily, so writing it may be failing.",
    }

    def _backup_issue(self, bt: str, now: float) -> str | None:
        problem = self._backup_problem(bt, now)
        return self.BACKUP_TEXT[problem[0]].format(**problem[1]) if problem else None

    @staticmethod
    def _zha_backup_problem(info: dict, now: float) -> tuple[str, dict] | None:
        """Only its age: the channel ZHA runs on is read once per connection, so comparing it could be wrong."""
        if not info.get("exists"):
            return "backup_missing_zha", {}
        age = now - datetime.fromisoformat(info["date"]).timestamp()
        return ("backup_old_zha", {"n": int(age // 86400)}) if age > BACKUP_MAX_AGE else None

    def _backup_problem(self, bt: str, now: float) -> tuple[str, dict] | None:
        """(msg, params) for the coordinator backup problem, if any."""
        info = self._backups.get(bt) or {}
        if not info.get("found"):
            return None
        if info.get("via") == "zha":
            return self._zha_backup_problem(info, now)
        bridge = (self.data.get("bridges") or {}).get(bt) or {}
        if not info.get("exists"):
            return "backup_missing", {}
        if info.get("error"):
            return "backup_unreadable", {"error": info["error"]}
        if not info.get("has_key"):
            return "backup_no_key", {}
        net = bridge.get("info") or {}
        try:
            pan = int(str(info.get("pan_id")), 16) if info.get("pan_id") is not None else None
        except ValueError:
            pan = None
        if net.get("channel") and info.get("channel") and int(net["channel"]) != int(info["channel"]):
            return "backup_channel", {"backup": info["channel"], "network": net["channel"]}
        if net.get("pan_id") is not None and pan is not None and int(net["pan_id"]) != pan:
            return "backup_pan", {"backup": pan, "network": net["pan_id"]}
        try:
            age = now - datetime.fromisoformat(info.get("date") or "").timestamp()
        except ValueError:
            age = 0
        uptime = (bridge.get("health") or {}).get("uptime_sec") or 0
        if age > BACKUP_MAX_AGE and bridge.get("state") == "online" and uptime > 86400:
            return "backup_old", {"n": int(age // 86400)}
        return None

    # ------------------------------------------------- coordinator temperature

    def coordinator_temp_wanted(self) -> dict[str, dict]:
        """Zigbee network -> {main, radio, source}: the HA temperature sensors of its coordinator.

        The sensor picked by hand wins; otherwise the SMLIGHT device coordinator_temp.pick finds.
        Networks with neither are left out, and nothing about temperature is shown for them."""
        with self.lock:
            zigbee = [bt for bt in self.base_topics if sources.protocol_of(bt) == "zigbee"]
            out = {}
            for bt in zigbee:
                bridge = (self.data.get("bridges") or {}).get(bt) or {}
                manual = bridge.get("temp_sensor")
                if manual:
                    out[bt] = {"main": manual, "radio": None, "source": "manual"}
                    continue
                connection = (bridge.get("info") or {}).get("connection") or {}
                address = connection.get("target") if connection.get("mode") in ("tcp", "mdns") else None
                found = coordinator_temp.pick(self.coordinator_candidates, address, len(zigbee))
                if found:
                    out[bt] = {"main": found["main"], "radio": found.get("radio"), "source": "auto"}
            return out

    def set_coordinator_sensor(self, base_topic: str, entity_id: Any) -> str:
        """Pick a network's coordinator temperature sensor by hand ("" goes back to automatic)."""
        entity_id = coordinator_temp.clean_entity(entity_id)
        if base_topic not in self.base_topics or sources.protocol_of(base_topic) != "zigbee":
            raise ValueError("not a Zigbee network")
        with self.lock:
            bridge = self._bridge(base_topic)
            if entity_id:
                bridge["temp_sensor"] = entity_id
            else:
                bridge.pop("temp_sensor", None)
            self._changed(structural=True)
        return entity_id

    def record_coordinator_temps(self, wanted: dict[str, dict], states: dict[str, Any]) -> None:
        """Store each network's coordinator temperature (`states`: entity id -> HA state or None).

        A network that no longer has a sensor loses its stored temperature; a different sensor starts a
        new hourly history. An unavailable sensor keeps the history and shows no value."""
        now = time.time()
        with self.lock:
            for bt in self.base_topics:
                bridge = (self.data.get("bridges") or {}).get(bt)
                want = wanted.get(bt)
                if not want:
                    if bridge and bridge.pop("temp", None) is not None:
                        self._changed(structural=True)
                    continue
                bridge = self._bridge(bt)
                old = bridge.get("temp") if isinstance(bridge.get("temp"), dict) else {}
                main = coordinator_temp.reading(states.get(want["main"]))
                radio = coordinator_temp.reading(states.get(want["radio"])) if want.get("radio") else None
                hours = old.get("hours") or [] if old.get("entity") == want["main"] else []
                if main:
                    hours = coordinator_temp.record_hour(hours, now, main["celsius"])
                bridge["temp"] = {
                    "entity": want["main"],
                    "source": want["source"],
                    "value": main["value"] if main else None,
                    "unit": main["unit"] if main else old.get("unit"),
                    "celsius": main["celsius"] if main else None,
                    "radio": radio,
                    "updated": _now() if main else old.get("updated"),
                    "hours": hours,
                    # Whole hours at or above the limit, for the card's "Above 70 °C for 3 hours".
                    "hot_hours": coordinator_temp.held_seconds(hours, coordinator_temp.limit_of(self.options), now)
                    // coordinator_temp.HOUR
                    if main
                    else 0,
                }
            if wanted:
                self._soft_change()

    def _memory_problem(self, bridge: dict) -> dict | None:
        if bridge.get("state") == "offline":
            return None
        return memory_growth(
            bridge.get("memory_days") or [], self._today(), (bridge.get("health") or {}).get("memory_mb")
        )

    def network_hours(self, now: float) -> dict[str, dict]:
        """Link quality by hour of day per network (Metrics.network_hours), recomputed once an hour."""
        hour = int(now // 3600)
        if self._hours_at == hour:
            return self._hours
        with self.lock:
            members: dict[str, list[str]] = {}
            for ieee, record in self.data["devices"].items():
                if record.get("status") == STATUS_ACTIVE and record.get("type") != "Coordinator":
                    members.setdefault(record.get("instance") or "", []).append(ieee)
        out = {}
        for bt in self.base_topics:
            result = self.metrics.network_hours(members.get(bt, []), self.local_tz, now)
            if result:
                out[bt] = result
        self._hours, self._hours_at = out, hour
        return out

    @staticmethod
    def _dip_text(dip: dict) -> tuple[str, dict]:
        """English detail and params for a signal_dip issue."""
        start, end = dip["start"], (dip["start"] + dip["hours"]) % 24
        middle = (start + dip["hours"] / 2) % 24
        period = (
            "mornings"
            if 5 <= middle < 12
            else "afternoons"
            if 12 <= middle < 17
            else "evenings"
            if 17 <= middle < 22
            else "nights"
        )
        params = {"n": dip["devices"], "period": period, "start": f"{start:02d}:00", "end": f"{end:02d}:00"}
        text = (
            f"Signal drops across {params['n']} device{'' if params['n'] == 1 else 's'} most {period}, {params['start']}–{params['end']}. "
            "Something switches on then: Wi-Fi traffic on an overlapping channel, a microwave, "
            "or a USB 3 device near the coordinator."
        )
        return text, params

    def _dip_causes(self, bt: str, dip: dict) -> dict:
        """The devices that share a dip and what they have in common (dip_cause.causes)."""
        records = self.data["devices"]
        rows = []
        for ieee in dip.get("ieees") or []:
            record = records.get(ieee)
            if not record:
                continue
            parent = ((record.get("routing") or {}).get("parent") or {}).get("ieee")
            router = records.get(parent) if parent else None
            # Straight to the coordinator is no shared router: most of a small network does that.
            if not router or router.get("type") == "Coordinator":
                parent = None
            rows.append(
                {
                    "ieee": ieee,
                    "name": record.get("friendly_name") or ieee,
                    "parent": parent,
                    "parent_name": (router.get("friendly_name") or parent) if parent else None,
                    "area": record.get("area") or None,
                }
            )
        rows.sort(key=lambda r: r["name"].lower())
        channel = next((n["channel"] for n in self._zigbee_channels() if n["topic"] == bt), None)
        wifi = channels.parse_wifi(self.options.get("wifi_channels"))
        return {"causes": dip_cause.causes(dip, rows, channel, wifi), "dip_devices": rows}

    def _network_issues(self, now: float) -> list[dict]:
        out = []
        disabled = set(self.options.get("disabled_checks") or [])
        hours = self.network_hours(now) if "signal_dip" not in disabled else {}
        for bt in self.base_topics:
            bridge = (self.data.get("bridges") or {}).get(bt) or {}
            zha = _stack_of(bt) == "zha"
            matter = _stack_of(bt) == "matter"
            wifi = _stack_of(bt) == "wifi"
            zwave = _stack_of(bt) == "zwave"
            ble = _stack_of(bt) == "bluetooth"
            hub = sources.is_hub(bt)
            picks = _stack_of(bt) == "picked"
            label = sources.label(bt)
            if bridge.get("state") == "offline" and "network_offline" not in disabled:
                try:
                    age = now - datetime.fromisoformat(bridge["since"]).timestamp()
                except (TypeError, ValueError):
                    age = 0
                if age >= 120:
                    mins = int(age // 60)
                    issue = {
                        "key": f"network_offline:{bt}",
                        "kind": "network_offline",
                        "label": "Network offline",
                        "severity": "warning",
                        "ieee": f"network:{bt}",
                        "title": "Wi-Fi devices unreadable"
                        if wifi
                        else "Bluetooth devices unreadable"
                        if ble
                        else "Z-Wave offline"
                        if zwave
                        else "Matter offline"
                        if matter
                        else "ZHA offline"
                        if zha
                        else f"{label} offline"
                        if hub
                        else "Picked devices unreadable"
                        if picks
                        else "Zigbee2MQTT offline",
                        "detail": f"Not read for {mins} min. Shepherd can't reach Home Assistant to read the Wi-Fi devices."
                        if wifi
                        else f"Not read for {mins} min. Shepherd can't reach Home Assistant to read the Bluetooth devices."
                        if ble
                        else f"Not read for {mins} min. The hub, or Home Assistant's {label} integration, isn't answering."
                        if hub
                        else f"Not read for {mins} min. Shepherd can't reach Home Assistant to read the picked devices."
                        if picks
                        else f"Not responding for {mins} min. Every device on this network is unreachable. Check the coordinator's power and network connection.",
                        "msg": "network_offline_wifi"
                        if wifi
                        else "network_offline_bluetooth"
                        if ble
                        else "network_offline_zwave"
                        if zwave
                        else "network_offline_matter"
                        if matter
                        else "network_offline_zha"
                        if zha
                        else "network_offline_hub"
                        if hub
                        else "network_offline_picked"
                        if picks
                        else "network_offline",
                        "params": {"seconds": int(age), **({"hub": label} if hub else {})},
                        "name": f"{label} network",
                        "instance": bt,
                    }
                    usual = (
                        expected_outage.pattern(bridge.get("outages"), now, self.local_tz)
                        if self.options.get("expected_outages", True)
                        else None
                    )
                    if expected_outage.expected(usual, now - age, now, self.local_tz):
                        # Listed, not alerted (see plan_alerts): it does this most days and comes back.
                        around = expected_outage.clock(usual["at"])
                        issue.update(
                            severity="info",
                            expected=True,
                            title="Expected outage",
                            detail=f"Goes offline most days around {around} for about {usual['minutes']} min. "
                            f"Not responding for {mins} min now.",
                            msg="network_expected",
                            params={"seconds": int(age), "time": around, "minutes": usual["minutes"]},
                        )
                    out.append(issue)
            if (bridge.get("info") or {}).get("restart_required") and "restart_required" not in disabled:
                out.append(
                    {
                        "key": f"restart_required:{bt}",
                        "kind": "restart_required",
                        "label": "Restart needed",
                        "severity": "info",
                        "ieee": f"network:{bt}",
                        "title": "Restart needed",
                        "detail": "Zigbee2MQTT says it needs a restart to apply a settings change.",
                        "msg": "restart_required",
                        "params": {},
                        "name": f"{label} network",
                        "instance": bt,
                    }
                )
            if "router_missing" not in disabled:
                issue = self.router_missing_issue(bt, label)
                if issue:
                    out.append(issue)
            if "custom_code" not in disabled:
                issue = self.custom_code_issue(bt, label, now)
                if issue:
                    out.append(issue)
            if "pairing_open" not in disabled:
                issue = self.pairing_open_issue(bt, now)
                if issue:
                    out.append(issue)
            if "ghost_router" not in disabled:
                out.extend(self.ghost_router_issues(bt, now))
            if "router_filling" not in disabled:
                out.extend(self._router_load_issues(bt, now))
            growth = None if "z2m_memory" in disabled else self._memory_problem(bridge)
            if growth:
                out.append(
                    {
                        "key": f"z2m_memory:{bt}",
                        "kind": "z2m_memory",
                        "label": "Zigbee2MQTT memory climbing",
                        "severity": "info",
                        "ieee": f"network:{bt}",
                        "title": "Zigbee2MQTT memory climbing",
                        "detail": f"Memory up {growth['percent']} % in {growth['days']} days. Restarting Zigbee2MQTT frees it; if it keeps climbing, check its log for an extension or converter that leaks.",
                        "msg": "z2m_memory",
                        "params": growth,
                        "name": f"{label} network",
                        "instance": bt,
                    }
                )
            if "coordinator_backup" not in disabled:
                problem = self._backup_problem(bt, now)
                if problem:
                    out.append(
                        {
                            "key": f"coordinator_backup:{bt}",
                            "kind": "coordinator_backup",
                            "label": "Coordinator backup",
                            "severity": "warning",
                            "ieee": f"network:{bt}",
                            "title": "Coordinator backup",
                            "detail": self.BACKUP_TEXT[problem[0]].format(**problem[1]),
                            "msg": problem[0],
                            "params": problem[1],
                            "name": f"{label} network",
                            "instance": bt,
                        }
                    )
            hot = (
                None
                if "coordinator_hot" in disabled
                else coordinator_temp.hot_issue(bridge.get("temp"), coordinator_temp.limit_of(self.options), now)
            )
            if hot:
                out.append(
                    {
                        "key": f"coordinator_hot:{bt}",
                        "kind": "coordinator_hot",
                        "label": "Coordinator running hot",
                        "severity": "warning",
                        "ieee": f"network:{bt}",
                        "title": "Coordinator running hot",
                        "detail": f"{hot['value']:g} {hot['unit']} now, at or above {hot['limit']} °C for "
                        f"{hot['hours']} hours. Heat shortens a coordinator's life; give it some air.",
                        "msg": "coordinator_hot",
                        "params": hot,
                        "name": f"{label} network",
                        "instance": bt,
                    }
                )
            out.extend(self.adapter_issues(bt, label, now, disabled))
            if matter and bridge.get("state") != "offline":
                out.extend(thread_issues(self.thread_view, disabled, label))
            if _stack_of(bt) == "bluetooth":
                out.extend(bt_source.receiver_issues(self.data.get("bt_receivers"), self._bt_records(), now, disabled))
            if "upgrade_worse" not in disabled:
                issue = self._upgrade_issue(bt, label, now)
                if issue:
                    out.append(issue)
            if self.last_seen_off(bt) and f"last_seen_off:{bt}" not in (self.data.get("dismissed_advice") or []):
                out.append(
                    {
                        "key": f"last_seen_off:{bt}",
                        "kind": "last_seen_off",
                        "label": "last_seen is off",
                        "severity": "info",
                        "ieee": f"network:{bt}",
                        "title": "last_seen is off in Zigbee2MQTT",
                        "detail": LAST_SEEN_TEXT,
                        "msg": "last_seen_off",
                        "params": {},
                        "name": f"{label} network",
                        "instance": bt,
                    }
                )
            dips = (hours.get(bt) or {}).get("dips") or []
            if dips:
                text, params = self._dip_text(dips[0])
                out.append(
                    {
                        "key": f"signal_dip:{bt}",
                        "kind": "signal_dip",
                        "label": "Daily signal dip",
                        "severity": "info",
                        "ieee": f"network:{bt}",
                        "title": "Daily signal dip",
                        "detail": text,
                        "msg": "signal_dip",
                        "params": params,
                        "name": f"{label} network",
                        "instance": bt,
                        **self._dip_causes(bt, dips[0]),
                    }
                )
        if "channel_overlap" not in disabled:
            out.extend(self._channel_issues(now))
        return out

    def _channel_issues(self, now: float) -> list[dict]:
        """channel_overlap: a Zigbee network whose channel sits inside one of the Wi-Fi channels in use."""
        wifi = channels.parse_wifi(self.options.get("wifi_channels"))
        if not wifi:
            return []
        snoozed = self.data.get("snoozed_advice") or {}
        clear = channels.clear_channels(wifi)
        out = []
        for net in self._zigbee_channels():
            key = f"channel_overlap:{net['topic']}"
            hit = channels.overlapping(net["channel"], wifi)
            if not hit or _iso_ts(snoozed.get(key)) > now or key in (self.data.get("dismissed_advice") or []):
                continue
            low, high = channels.wifi_span(hit[0])
            label = sources.label(net["topic"])
            params = {
                "net": label,
                "channel": net["channel"],
                "mhz": channels.zigbee_mhz(net["channel"]),
                "wifi": hit[0],
                "low": low,
                "high": high,
                "clear": channels.join(clear),
                "wifi_all": channels.join(wifi),
                "n": len(clear),
            }
            cause = (
                f"{label} network is on Zigbee {params['channel']} ({params['mhz']} MHz), "
                f"inside Wi-Fi channel {hit[0]} ({low} to {high} MHz)."
            )
            if clear:
                advice = f"Zigbee {params['clear']} {'is' if len(clear) == 1 else 'are'} clear of Wi-Fi {params['wifi_all']}."
            else:
                advice = f"No Zigbee channel is clear of Wi-Fi {params['wifi_all']}."
            out.append(
                {
                    "key": key,
                    "kind": "channel_overlap",
                    "label": "Zigbee channel overlaps Wi-Fi",
                    "severity": "info",
                    "ieee": f"network:{net['topic']}",
                    "title": "Zigbee channel overlaps Wi-Fi",
                    "detail": f"{cause} {advice} {CHANNEL_CHANGE_TEXT}",
                    "msg": "channel_overlap" if clear else "channel_overlap_none",
                    "params": params,
                    "name": f"{label} network",
                    "instance": net["topic"],
                }
            )
        return out

    def _zigbee_channels(self) -> list[dict]:
        """Each Zigbee network's channel, from Zigbee2MQTT's bridge/info or ZHA's network settings."""
        nets = []
        for bt in self.base_topics:
            if sources.protocol_of(bt) != "zigbee":
                continue
            info = ((self.data.get("bridges") or {}).get(bt) or {}).get("info") or {}
            try:
                channel = int(info.get("channel"))
            except (TypeError, ValueError):
                continue
            if channel in channels.ZIGBEE_CHANNELS:
                nets.append({"topic": bt, "channel": channel, "pan_id": info.get("pan_id")})
        return nets

    def radio(self) -> dict:
        """Zigbee/Wi-Fi channel overlap analysis."""
        zfreq = channels.zigbee_mhz
        wifi = channels.parse_wifi(self.options.get("wifi_channels"))
        nets = []
        for net in self._zigbee_channels():
            nets.append({**net, "mhz": zfreq(net["channel"]), "overlaps": channels.overlapping(net["channel"], wifi)})
        clear = channels.clear_channels(wifi) if wifi else []
        edge = {c: channels.edge_of(c, wifi) for c in clear if channels.edge_of(c, wifi)}
        findings = []
        label = lambda bt: (
            "Main" if bt == "zigbee2mqtt" else bt.replace("zigbee2mqtt_", "").replace("_", " ").capitalize()
        )

        def score(channel: int, avoid: list[int]) -> float:
            f = zfreq(channel)
            wifi_gap = min([abs(f - channels.wifi_mhz(w)) for w in wifi] or [50])
            zig_gap = min([abs(channel - a) for a in avoid] or [16])
            return min(wifi_gap, 40) + min(zig_gap, 4) * 6 - (10 if channel == 26 else 0)

        for net in nets:
            for w in wifi:
                if w in net["overlaps"]:
                    best_w = max((1, 6, 11), key=lambda c: channels.gap(net["channel"], c))
                    findings.append(
                        {
                            "sev": 2,
                            "text": f"{label(net['topic'])} network (Zigbee channel {net['channel']}, {net['mhz']} MHz) overlaps Wi-Fi channel {w}. The easiest fix is moving your Wi-Fi to channel {best_w} in the router settings. Changing the Zigbee channel can mean that some devices have to be paired again.",
                            "msg": "overlap",
                            "params": {
                                "net": net["topic"],
                                "channel": net["channel"],
                                "mhz": net["mhz"],
                                "wifi": w,
                                "best": best_w,
                            },
                        }
                    )
                elif w in channels.edge_of(net["channel"], wifi):
                    findings.append(
                        {
                            "sev": 1,
                            "text": f"{label(net['topic'])} network (Zigbee channel {net['channel']}) sits just beside Wi-Fi channel {w}. Usually fine, but busy Wi-Fi can still cause occasional drops.",
                            "msg": "beside",
                            "params": {"net": net["topic"], "channel": net["channel"], "wifi": w},
                        }
                    )
        by_channel: dict[int, list] = {}
        for net in nets:
            by_channel.setdefault(net["channel"], []).append(net)
        for channel, group in by_channel.items():
            if len(group) > 1:
                others = [n["channel"] for n in nets]
                candidates = [c for c in range(11, 27) if c != channel]
                best = max(candidates, key=lambda c: score(c, others))
                names = " and ".join(label(n["topic"]) for n in group)
                findings.append(
                    {
                        "sev": 1,
                        "text": f"{names} both use Zigbee channel {channel}. Separate networks on one channel share its airtime, which matters if their coordinators or devices are within range of each other. If one of them has dropouts, moving the smaller network to channel {best} would separate them. Some devices may have to be paired again after that, so only do it if there's a real problem.",
                        "msg": "shared",
                        "params": {"nets": [n["topic"] for n in group], "channel": channel, "best": best},
                    }
                )
        if nets and not findings:
            findings.append(
                {
                    "sev": 0,
                    "text": "No overlap: your Zigbee channels are clear of the Wi-Fi channels you've entered"
                    + ("" if wifi else " (add your Wi-Fi channels in Settings to check them too)")
                    + ".",
                    "msg": "clear" if wifi else "clear_no_wifi",
                    "params": {},
                }
            )
        return {"networks": nets, "wifi": wifi, "clear": clear, "edge": edge, "findings": findings}

    def _leaves_since(self, since: str) -> dict[str, int]:
        """How many times each device left the network since `since` (an ISO time)."""
        leaves: dict[str, int] = {}
        for event in reversed(self.data["events"]):
            if (event.get("time") or "") < since:
                break
            if event.get("kind") == "left":
                leaves[event["ieee"]] = leaves.get(event["ieee"], 0) + 1
        return leaves

    def _context(self, now: float) -> dict[str, dict]:
        """Per-device extras for the health checks: recent outages/leaves, parent, single points of failure."""
        day_ago = datetime.fromtimestamp(now - 86400, tz=timezone.utc).isoformat(timespec="seconds")
        leaves = self._leaves_since(day_ago)
        spof = {item["ieee"]: item for bt in self.base_topics for item in self.single_points(bt)}
        bridges = self.data.get("bridges") or {}
        down = {bt for bt, bridge in bridges.items() if (bridge or {}).get("state") == "offline"}
        today = self._today()
        out: dict[str, dict] = {}
        for ieee, record in self.data["devices"].items():
            extra: dict[str, Any] = {
                "outages_24h": sum(1 for o in record.get("outages") or [] if (o.get("start") or "") >= day_ago),
                "leaves_24h": leaves.get(ieee, 0),
                "started": self._listening_since(record),
                "network_down": record.get("instance") in down,
                "battery_device": self.is_battery_device(record),
            }
            parent = (record.get("routing") or {}).get("parent") or {}
            if parent.get("ieee"):
                extra["parent"] = {
                    "name": _display_name(self.data["devices"].get(parent["ieee"]) or {}) or parent["ieee"],
                    "lqi": parent.get("lqi"),
                }
            if ieee in spof:
                extra["single_point"] = spof[ieee]
            # Only end devices pick a parent to route through; a router's tree parent is just
            # whoever let it join and says little about how its traffic flows.
            if record.get("type") == "EndDevice":
                extra["router_hops"] = hop_summary(self._hop_rows(record, now))
            overdue = [
                {"title": task["title"], "days": (today - due).days}
                for task in record.get("maintenance") or []
                if (due := task_due(task)) < today
            ]
            if overdue:
                extra["maintenance_overdue"] = sorted(overdue, key=lambda x: -x["days"])
            left_open = self.metrics.open_too_long(ieee, now)
            if left_open:
                extra["left_open"] = left_open
            motion = self.motion_state(record, now)
            if motion and motion["state"] in ("blind", "stuck"):
                extra["motion"] = motion
            if record.get("cold_watch"):
                extra["cold"] = self.cold_state(record, now)
            if record.get("appliance"):
                extra["appliance"] = self.appliance_state(record, now)
            standing_in = self.stand_in_problem(ieee, now)
            if standing_in:
                extra["stand_in"] = standing_in
            if record.get("settings_drift"):
                drift = self.settings_drift(record)
                if drift:
                    extra["settings_drift"] = {"keys": [r["key"] for r in drift], "why": drift[-1]["why"]}
            recent = self._recent.get(ieee)
            if recent:
                extra["recent_messages"] = list(recent)
            extra["z2m_availability"] = ((bridges.get(record.get("instance")) or {}).get("info") or {}).get(
                "availability"
            )
            if record.get("payload_change"):
                extra["payload_usage"] = self._payload_usage(record)
            ends = warranty_end(record)
            if ends is not None and 0 <= (ends - today).days <= WARRANTY_SOON_DAYS:
                extra["warranty"] = {"until": ends.isoformat(), "days": (ends - today).days}
            out[ieee] = extra
        for topic, entry in sorted(self.retained_commands.items()):
            owner = self._retained_command_device(entry)
            if owner in out:
                out[owner].setdefault("retained_commands", []).append(
                    {"topic": topic, "payload": entry["payload"], "seen": entry["seen"]}
                )
        if "bluetooth" in self.base_topics:
            for ieee, extra in bt_source.context(self._bt_records(), self.data.get("bt_receivers")).items():
                if ieee in out:
                    out[ieee].update(extra)
        return out
