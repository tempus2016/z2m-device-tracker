"""Page data: the snapshot the sidebar and cards read, its parts, the Prometheus view and the CSV export.

Part of Tracker (tracker.py): these methods use its lock, data and metrics.
"""

from __future__ import annotations

import csv
import gzip
import io
import json
import logging
import marshal
import time
from datetime import date, datetime
from time import sleep as _sleep
from typing import Any

import binding as binding_engine
import bluetooth as bt_source
import device_strip
import do_first
import firmware_notes
import sources
import ui_mode
import wifi_detail
import zwave as zwave_source
from costs import clean_battery_prices
from health import (
    DEFAULT_WEAK_LQI,
    WIFI_WEAK_DBM,
    limit_of,
    offline_timing,
    uptime,
)
from history_import import IEEE_RE
from naming import kind_of
from reliability import device_ages, model_reliability
from reporting_profiles import defaults as profile_defaults
from spares import clean_spares, spare_rows
from tracker_base import (
    ASSET_FIELDS,
    SECRET_OPTIONS,
    STATUS_ACTIVE,
    STATUS_REMOVED,
    _csv_safe,
    _display_name,
    _dumps,
    _stack_of,
)
from tracker_delta import age_share, join_parts

_LOGGER = logging.getLogger("z2m_tracker")


# Devices built between two pauses of a build. The pause itself takes longer than a device does once
# its figures are kept, so one after every device was a quarter of a big build's time.
GIVE_WAY_EVERY = 8


def _give_way() -> None:
    """Between two turns with the lock: lets a thread that waits for it (the MQTT one) go first."""
    _sleep(0)


def _recent_count(times: Any, now: float) -> tuple[int, int]:
    """How many ISO times fall in the last 24 hours and the last 7 days."""
    day = week = 0
    for at in times if isinstance(times, list) else []:
        try:
            age = now - datetime.fromisoformat(at).timestamp()
        except (TypeError, ValueError):
            continue
        if 0 <= age <= 7 * 86400:
            week += 1
            if age <= 86400:
                day += 1
    return day, week


class SnapshotMixin:
    """Page data: the snapshot the sidebar and cards read, its parts, the Prometheus view and the CSV export."""

    def snapshot_json(self, gzipped: bool = False) -> bytes:
        """The page's data. gzipped=True gives it compressed (about a tenth of the size)."""
        return self.snapshot_with_token(gzipped)[0]

    def snapshot_with_token(self, gzipped: bool = False) -> tuple[bytes, str]:
        """snapshot_json() and the token that names this build of it (see delta_json)."""
        entry = self._current_snapshot()
        body = entry[2]
        if body is None:
            body = entry[2] = join_parts(*entry[5])
        if not gzipped:
            return body, entry[4]
        if entry[3] is None:
            entry[3] = gzip.compress(body, compresslevel=5)
        return entry[3], entry[4]

    def _snapshot_fresh(self, entry: list | None, now: float) -> bool:
        return bool(entry and entry[1] == self.revision and 0 <= now - entry[0] < self.snapshot_seconds)

    def _current_snapshot(self) -> list:
        """The page data as [time, revision, body or None, gzipped body or None, token, parts]: the
        stored one while it is good (snapshot_seconds), else a new build."""
        entry = self._snapshot
        if self._snapshot_fresh(entry, time.time()):
            return entry
        with self._build_lock:
            now = time.time()
            entry = self._snapshot
            if self._snapshot_fresh(entry, now):
                # Built by another request while this one waited.
                return entry
            revision = self.revision
            devices, sections = self._build_parts(now)
            # The whole body is only put together when it is asked for: /api/delta needs the parts.
            entry = [now, revision, None, None, self._delta_commit(devices, sections), (devices, sections)]
            # Only kept when nothing changed while it was built.
            if self.snapshot_seconds and revision == self.revision:
                self._snapshot = entry
        return entry

    def figure_age(self, ieee: str) -> float:
        """How old a kept figure of this device may be in the page data (see figure_seconds)."""
        return self.figure_seconds * age_share(ieee) if self.figure_seconds > 0 else 0.0

    def page_summary(self, ieee: str, now: float) -> dict:
        """The device's metrics summary for the page data."""
        age = self.figure_age(ieee)
        return self.metrics.summary(ieee, now, age) if age else self.metrics.summary(ieee, now)

    def _strip(self, record: dict, protocol: str | None, learned: bool, now: float) -> dict:
        """The device page's headline strip (device_strip.py): a week of signal and of reports, each
        with its verdict. The limit is the one the weak signal check uses for this kind of device."""
        dbm_limit = {"wifi": WIFI_WEAK_DBM, "zwave": zwave_source.WEAK_DBM, "bluetooth": bt_source.WEAK_DBM}.get(
            protocol or ""
        )
        dbm = dbm_limit is not None
        limit = dbm_limit if dbm else max(1, limit_of(record, self.options, "weak_lqi") or DEFAULT_WEAK_LQI)
        ieee = record["ieee"]
        # Kept like the summary (figure_seconds): until the device's series, its limit or what was
        # learned changes, or the kept one is too old.
        key = (dbm, limit, learned)
        rev = self.metrics.rev_of(ieee)
        kept = self._strips.get(ieee)
        if (
            kept
            and kept[1] == rev
            and kept[2] == key
            and (kept[0] == now or 0 <= now - kept[0] <= self.figure_age(ieee))
        ):
            return kept[3]
        signal, messages = self.metrics.strip_rows(ieee, dbm)
        strip = self._strip_build(signal, messages, now, dbm, limit, learned)
        if len(self._strips) > 4 * len(self.data["devices"]) + 64:
            self._strips.clear()
        self._strips[ieee] = (now, rev, key, strip)
        return strip

    def _strip_build(self, signal: list, messages: list, now: float, dbm: bool, limit: Any, learned: bool) -> dict:
        return device_strip.build(
            signal,
            messages,
            now,
            self.metrics.local_tz,
            unit="dbm" if dbm else "lqi",
            limit=limit,
            learned=learned,
            with_spark=dbm,
        )

    def _build_snapshot(self, now: float) -> bytes:
        """The page's data at `now`, built outright: no stored build is used and none is noted."""
        return join_parts(*self._build_parts(now))

    def _build_parts(self, now: float) -> tuple[dict[str, str], dict[str, str]]:
        """The page's data as JSON text per device and per top-level key, built in turns with the
        lock rather than in one long hold: a message that arrives meanwhile waits for one device or
        one section, not for the whole build. Each part is encoded while its turn lasts, so nothing
        changes under it afterwards."""
        self.flush_health()
        with self.lock:
            self.expire_commands(now)
            suggestions = self._suggestions()
            issues_by_device: dict[str, list[dict]] = {}
            for issue in self.issues:
                issues_by_device.setdefault(issue["ieee"], []).append(issue)
            ieees = list(self.data["devices"])
            version = self.version
            battery_models = self.battery_models()
            battery_trust = self.battery_trust()
            binding_views = self.binding_views()
            roles = self.automation_roles()
        today = self._today()
        devices: dict[str, str] = {}
        for turn, ieee in enumerate(ieees, 1):
            with self.lock:
                record = self.data["devices"].get(ieee)
                if record is not None:
                    item = self._snapshot_device(
                        record, now, issues_by_device, suggestions, battery_models, today, binding_views, battery_trust
                    )
                    if roles.get(ieee) and item.get("used_by"):
                        item["used_by"] = {
                            key: [{**x, "role": roles[ieee].get(x.get("entity_id"))} for x in used]
                            for key, used in item["used_by"].items()
                        }
                    devices[ieee] = self._device_text(ieee, item)
            if not turn % GIVE_WAY_EVERY:
                _give_way()
        _give_way()
        if len(self._texts) > len(devices) + 64:
            for ieee in [ieee for ieee in self._texts if ieee not in devices]:
                self._texts.pop(ieee, None)
        sections: dict[str, str] = {}
        for build in (self._snapshot_state, self._snapshot_lists, self._snapshot_rest):
            with self.lock:
                for name, value in build(now).items():
                    sections[name] = _dumps(value, ensure_ascii=False)
            _give_way()
        sections["version"] = json.dumps(version)
        return devices, sections

    def _device_text(self, ieee: str, item: dict) -> str:
        """The device's entry as JSON text. Encoding is the dearest step of a build and nearly every
        device is the same as last time, so the last text is kept with a mark of what it was made
        from: marshal's bytes of the entry, which are cheap, tell 1 from 1.0 and True, and keep the
        order of the keys. The same bytes mean the same text; anything else is encoded again."""
        try:
            # Version 2: no back references, so the bytes depend on the values alone.
            mark = marshal.dumps(item, 2)
        except ValueError:
            # Something only the JSON encoder knows what to do with.
            self._texts.pop(ieee, None)
            return _dumps(item, ensure_ascii=False)
        kept = self._texts.get(ieee)
        if kept is not None and kept[0] == mark:
            return kept[1]
        text = _dumps(item, ensure_ascii=False)
        self._texts[ieee] = (mark, text)
        return text

    def _snapshot_device(
        self,
        record: dict,
        now: float,
        issues_by_device: dict,
        suggestions: dict,
        battery_models: dict | None = None,
        today: date | None = None,
        binding_views: dict | None = None,
        battery_trust: dict | None = None,
    ) -> dict:
        ieee = record["ieee"]
        item = dict(record)
        if binding_views and ieee in binding_views:
            item["binding"] = binding_engine.summary(binding_views[ieee])
        # Only the health check reads it; the issue carries what the page shows.
        item.pop("odd_readings", None)
        # The learning counts only matter to the tracker.
        item.pop("payload_keys", None)
        # On the page as "safety" instead (tracker_safety.py).
        item.pop("safety_on", None)
        item.pop("safety_log", None)
        item.pop("reporting_sent", None)
        item.pop("stuck_watch", None)
        # On the page as the list of rows below (tracker_settings.py).
        for key in ("settings_drift", "settings_moves", "settings_watch"):
            item.pop(key, None)
        # A record can keep values of settings its model no longer has, or never had (an old replace).
        if isinstance(item.get("device_settings"), dict) and record.get("status") == STATUS_ACTIVE:
            specs = self.setting_specs.get(ieee) or {}
            item["device_settings"] = {k: v for k, v in item["device_settings"].items() if k in specs}
        item.pop("setup", None)
        offer = self.put_back_offer(record)
        if offer:
            item["put_back"] = offer
        drift = self.settings_drift(record)
        if drift:
            item["settings_drift"] = drift
        pairs = self.stand_in_rows(ieee)
        if pairs:
            item["stand_ins"] = pairs
        if self._can_pair(record):
            item["can_stand_in"] = True
        item["metrics"] = self.battery_estimate(
            record, self.page_summary(ieee, now), battery_models or {}, today or self._today(), battery_trust
        )
        item["uptime_30d"] = uptime(record, now)
        item["oui_vendor"] = self._oui_vendor(ieee)
        item["ha_device_id"] = self.ha_device_ids.get(ieee) or self.ha_source_keys.get(ieee)
        item["battery_notes"] = self.ha_battery.get(ieee)
        used_by = self.used_by(ieee)
        if used_by:
            item["used_by"] = used_by
        item["issues"] = issues_by_device.get(ieee, [])
        # With the results worked out (repair_log.py).
        item.pop("repairs", None)
        item.update(self._repairs_view(record, item["issues"], now))
        item["battery_record"] = self.battery_summary(record) if self.is_battery_device(record) else None
        item["suggestions"] = suggestions.get(ieee, [])
        bridge_info = (self.data.get("bridges") or {}).get(record.get("instance")) or {}
        item["rhythm"] = self._rhythm(record, now)
        open_info = self.metrics.open_info(ieee)
        if open_info:
            item["open_time"] = open_info
        motion = self.motion_state(record, now)
        if motion:
            item["motion_check"] = motion
        item.pop("cold_watch", None)
        cold = self.cold_state(record, now)
        if cold:
            item["cold"] = cold
        # With what was learned worked out (appliance_power.py).
        item.pop("appliance", None)
        appliance = self.appliance_state(record, now)
        if appliance:
            item["appliance"] = appliance
        item["reporting_profile"] = self.report_profile(record, item["metrics"], now, item["rhythm"])
        item["offline_timing"] = offline_timing(
            record,
            (bridge_info.get("info") or {}).get("availability"),
            self.options,
            now,
            item["reporting_profile"]["every"] or 0,
        )
        item["can_ping"] = self.can_ping(record) is None
        item["can_walk"] = self._walk_why_not(record) is None
        if self.zha_tools(record):
            item["zha_tools"] = True
            if ieee in self.zha_guarded:
                item["guarded"] = self.zha_guarded[ieee]
        item["can_identify"] = self.identify_route(record) is not None
        item["reporting_audit"] = self.reporting_audit(record, item["metrics"].get("msg_rate_6h"))
        item["kind"] = kind_of(record)
        item["frozen"] = self.is_frozen(record)
        item["protocol"] = sources.protocol_of(record.get("instance"))
        quiet = not sources.can_fire("late", record.get("instance"))  # no signal and no reports to draw
        if record.get("status") != STATUS_REMOVED and record.get("type") != "Coordinator" and not quiet:
            strip = self._strip(record, item["protocol"], bool(item["rhythm"].get("learned")), now)
            if strip:
                item["strip"] = strip
        if item["protocol"] == "zwave":
            item["can_rebuild"] = self.can_rebuild(record) is None
            guard = (self.zwave_links.get(ieee) or {}).get("guard")
            if guard:
                item["guard"] = guard
        if item["protocol"] in ("zwave", "bluetooth"):
            item["rssi_summary"] = self.metrics.rssi_summary(ieee, now)
        if item["protocol"] == "bluetooth" and isinstance(record.get("bluetooth"), dict):
            names = {k: v.get("name") for k, v in (self.data.get("bt_receivers") or {}).items()}
            item["heard_by"] = [
                {**row, "name": names.get(row["source"]) or row["source"]}
                for row in bt_source.heard_summary(record["bluetooth"].get("heard"))
            ]
            # Read by the coverage card only (bt_coverage.py), which asks for its own data.
            item["bluetooth"] = {k: v for k, v in record["bluetooth"].items() if k != "levels"}
        if item["protocol"] == "wifi":
            item["rssi_summary"] = self.metrics.rssi_summary(ieee, now)
            item["reboots_24h"], item["reboots_week"] = _recent_count(record.get("reboots"), now)
            item["reconnects_24h"], item["reconnects_week"] = _recent_count(record.get("reconnects"), now)
            # The page shows the verdicts, not the series behind them.
            days = item.pop("memory_days", None)
            reasons = item.pop("reboot_reasons", None)
            if wifi_detail.MEMORY in record and wifi_detail.memory_falling(days, today or self._today()):
                item["memory_falling"] = True
            if wifi_detail.REASON in record:
                item["reset_reason_kind"] = wifi_detail.reason_bucket(record[wifi_detail.REASON])
            counts = wifi_detail.reason_counts(reasons, now)
            if counts:
                item["restart_reasons"] = counts
            hint = wifi_detail.restart_hint(reasons, now)
            if hint:
                item["restart_hint"] = hint
        if self.community is not None:
            item["community_key"] = self.community.key_for(record)
        return item

    def do_first(self) -> dict | None:
        """Health's "Do these first" actions (see do_first.py), or None when the list is short."""
        with self.lock:
            batteries: dict[str, dict] = {}
            stock = self.data.get("battery_stock") or {}
            for issue in self.issues:
                record = self.data["devices"].get(issue.get("ieee"))
                if issue["kind"] not in ("battery_low", "battery_soon") or not record:
                    continue
                info = self.battery_summary(record)
                key = self._stock_key(info["type"])
                batteries[record["ieee"]] = {
                    "type": info["type"],
                    "quantity": info["quantity"] or 1,
                    "rechargeable": info["rechargeable"],
                    "stock": int(stock[key]) if key else None,
                }
            return do_first.build(self.issues, batteries)

    def _snapshot_state(self, now: float) -> dict:
        return {
            "events": self.data["events"],
            "incidents": self.incidents(),
            "firmware_notes": firmware_notes.clean_notes(self.data.get("firmware_notes")),
            "firmware_note_devices": firmware_notes.matches(
                firmware_notes.clean_notes(self.data.get("firmware_notes")), self.data["devices"]
            ),
            "instances": self.base_topics,
            # "zha" only when no Zigbee2MQTT network is read: the UI then hides what needs it.
            "stack": "z2m" if any(_stack_of(bt) == "z2m" for bt in self.base_topics) else "zha",
            "imported": self.data.get("imported"),
            "issues": self.issues,
            # The few actions that clear the most problems, and each kind's cause group (do_first.py).
            "do_first": self.do_first(),
            "issue_groups": {i["kind"]: do_first.group_of(i["kind"]) for i in self.issues},
            "networkmap": self.data.get("networkmap") or {},
            "permit": self.permit,
            "protocols": sorted({sources.protocol_of(bt) for bt in self.base_topics}),
            "ha_instances": list(sources.HA_INSTANCES),
            # Simple or Advanced (ui_mode.py): the page draws less in Simple.
            "ui_mode": ui_mode.current(self.data.get("ui_mode")),
            # Only a new install that has not finished or skipped the setup guide (setup_guide.py).
            **({"setup_guide": True} if self.data.get("setup_done") is False else {}),
            **({"wifi": {"choices": self.wifi_choices or []}} if "wifi" in self.base_topics else {}),
            **({"picks": self.pick_rows()} if "picked" in self.base_topics else {}),
            **({"zwave": self.zwave_info or {}} if "zwave" in self.base_topics else {}),
            **(
                {
                    "bluetooth": bt_source.snapshot(
                        self.data.get("bt_receivers"),
                        self._bt_records(),
                        self.bluetooth_info.get("scanner_list"),
                        self.bluetooth_info.get("slots"),
                    )
                }
                if "bluetooth" in self.base_topics
                else {}
            ),
        }

    def _bt_records(self) -> list[dict]:
        """The active Bluetooth devices."""
        return [
            r
            for r in self.data["devices"].values()
            if r.get("instance") == "bluetooth" and r["status"] == STATUS_ACTIVE and not self.is_frozen(r)
        ]

    def _snapshot_lists(self, now: float) -> dict:
        # The Upkeep lists are about the networks in use, not frozen devices.
        live = [r for r in self.data["devices"].values() if not self.is_frozen(r)]
        shopping, charging = self.battery_lists(60, now)
        return {
            "battery_shopping": shopping,
            "battery_charging": charging,
            "model_reliability": model_reliability(live, self.data["events"], now),
            "device_ages": device_ages(live, self.data["events"], self._today()),
            "community": self._community_page(live),
            "ha_leftovers": self.ha_leftovers,
            "broken_automations": self.broken_automations(),
            "automations_at_risk": self.automations_at_risk(),
            "retained": self.retained_payload(),
            "broker": self.broker_stats.snapshot(bool(self.options.get("broker_stats", True)))
            if self.broker_stats is not None
            else None,
            "battery_stock": dict(self.data.get("battery_stock") or {}),
            "device_spares": spare_rows(clean_spares(self.data.get("device_spares")), live),
            "battery_prices": clean_battery_prices(self.data.get("battery_prices")),
            "running_costs": self.running_costs(now),
            "battery_brands": self.battery_brands(),
            "battery_brand_list": list(self.brand_list()),
            "battery_cells": self.battery_cells(),
            "maintenance": self.maintenance_list(),
            "storage_groups": self.storage_groups(),
            "warranties": self.warranty_list(),
            "power_on": self.power_on_rows(),
            "safety": self.safety_view(),
            "removal": self.removal_brief(),
            "walk": self.walk_brief(),
            "migration": self.migration_brief(),
            "network_change": self.net_change_brief(),
            "bridges": self.data.get("bridges") or {},
            "radio": self.radio(),
            "network_hours": self.network_hours(now),
            "upgrade_impact": self.upgrade_impact(now),
            "single_points": {bt: self.single_points(bt) for bt in self.base_topics},
            "router_load": {bt: self.router_load(bt, now) for bt in self.base_topics},
            "thread": self.thread_view if "matter" in self.base_topics else None,
            "router_placement": {bt: self.router_placement(bt, now) for bt in self.base_topics},
            # Zigbee2MQTT networks only: the counts come from its log.
            "router_failures": {bt: self.router_failures(bt) for bt in self.mqtt_topics},
            "floorplan": self.floorplan_payload(now),
            "assignments": self.assignment_view(now),
        }

    def _snapshot_rest(self, now: float) -> dict:
        return {
            "backups": self._backups,
            "backup_copies": self.backup_copies(),
            "mesh_scores": self.mesh,
            "report_defaults": profile_defaults(self.data.get("report_profile_defaults")),
            "groups": self.groups,
            "blocked": self._blocked,
            "z2m_extras": self._extras,
            "z2m_updates": self.z2m_updates(),
            "debug_log": self.data.get("debug_log") or {},
            "group_health": self.group_health(now),
            "group_audit": self.group_audit(),
            "group_memory": self.group_memory(),
            "scan_times": {bt: [x["at"] for x in self.scans.get(bt) or []] for bt in self.base_topics},
            "pairing": {
                bt: {**s, "joined": list(s["joined"]), "progress": dict(s.get("progress") or {})}
                for bt, s in self.pairing_sessions.items()
            },
            "panels": self.options.get("_panels", {}),
            "options": {k: v for k, v in self.options.items() if not k.startswith("_") and k not in SECRET_OPTIONS},
            "alerts_paused": self.alert_pause_state(),
        }

    def prometheus_snapshot(self) -> dict[str, Any]:
        """The few values the /metrics endpoint needs, read under the lock in one pass."""
        self.flush_health()
        now = time.time()
        with self.lock:
            devices = []
            for record in self.data["devices"].values():
                if record.get("type") == "Coordinator" or self.is_frozen(record):
                    continue
                summary = self.metrics.summary(record["ieee"], now) if record["status"] == STATUS_ACTIVE else {}
                devices.append(
                    {
                        "ieee": record["ieee"],
                        "name": _display_name(record),
                        "instance": record.get("instance"),
                        "status": record["status"],
                        "type": record.get("type"),
                        "power_source": record.get("power_source"),
                        "vendor": record.get("vendor"),
                        "model": record.get("model"),
                        "area": record.get("area"),
                        "availability": record.get("availability"),
                        "lqi": record.get("lqi"),
                        "battery": record.get("battery"),
                        "last_seen": record.get("last_seen"),
                        "lqi_24h": summary.get("lqi_24h"),
                        "msg_24h": summary.get("msg_24h"),
                        "battery_days": summary.get("battery_estimate_days"),
                        "uptime_30d": uptime(record, now) if record["status"] == STATUS_ACTIVE else None,
                    }
                )
            return {
                "devices": devices,
                "issues": [{"ieee": i["ieee"], "kind": i["kind"], "severity": i["severity"]} for i in self.issues],
                "bridges": {
                    bt: ((self.data.get("bridges") or {}).get(bt) or {}).get("state") for bt in self.base_topics
                },
                "alerts_paused": self.alerts_paused(),
                "mesh_scores": {bt: s["score"] for bt, s in self.mesh.items()},
            }

    def export_csv(self) -> bytes:
        now = time.time()
        buffer = io.StringIO()
        writer = csv.writer(buffer)
        columns = [
            "ieee",
            "name",
            "former_names",
            "status",
            "network",
            "vendor",
            "model",
            "model_id",
            "manufacturer",
            "radio_vendor",
            "description",
            "type",
            "power_source",
            "firmware",
            "first_seen",
            "last_seen",
            "removed_at",
            "lqi_24h",
            "battery",
            "battery_type",
            "battery_quantity",
            "battery_installed",
            "battery_last_replaced",
            "battery_replacements",
            "battery_brand",
            "uptime_30d",
            "commands_24h",
            "command_typical_ms_24h",
            "commands_missed_24h",
            "area",
            "ha_name",
            *ASSET_FIELDS,
            "critical",
            "note",
        ]
        writer.writerow(columns)
        with self.lock:
            for record in sorted(self.data["devices"].values(), key=lambda r: (_display_name(r) or "~").lower()):
                if record.get("type") == "Coordinator":
                    continue
                name = _display_name(record) or ""
                former = sorted(
                    {
                        n["name"]
                        for n in record.get("names") or []
                        if n.get("name") and n["name"] != name and not IEEE_RE.match(n["name"].lower())
                    }
                )
                summary = self.metrics.summary(record["ieee"], now)
                cmd = summary.get("cmd") or {}
                battery = self.battery_summary(record)
                asset = record.get("asset") or {}
                writer.writerow(
                    _csv_safe(
                        [
                            record["ieee"],
                            name,
                            "; ".join(former),
                            record["status"],
                            record.get("instance") or "",
                            record.get("vendor") or "",
                            record.get("model") or "",
                            record.get("model_id") or "",
                            record.get("manufacturer") or "",
                            self._oui_vendor(record["ieee"]) or "",
                            record.get("description") or "",
                            record.get("type") or "",
                            record.get("power_source") or "",
                            " ".join(str(x) for x in (record.get("software_build_id"), record.get("date_code")) if x),
                            record.get("first_seen") or "",
                            record.get("last_seen") or "",
                            record.get("removed_at") or "",
                            summary.get("lqi_24h") if summary.get("lqi_24h") is not None else "",
                            record.get("battery") if record.get("battery") is not None else "",
                            battery["type"],
                            battery["quantity"] or "",
                            battery["installed"],
                            battery["last_replaced"] or "",
                            len(battery["replacements"]),
                            next((r.get("brand") for r in reversed(battery["replacements"]) if r.get("brand")), ""),
                            uptime(record, now) or "",
                            cmd.get("commands_24h", ""),
                            cmd.get("median_ms") if cmd.get("median_ms") is not None else "",
                            cmd.get("missed_24h", ""),
                            record.get("area") or "",
                            record.get("ha_name") or "",
                            *[asset.get(field, "") for field in ASSET_FIELDS],
                            "yes" if record.get("critical") else "",
                            record.get("note") or "",
                        ]
                    )
                )
        return buffer.getvalue().encode("utf-8-sig")
