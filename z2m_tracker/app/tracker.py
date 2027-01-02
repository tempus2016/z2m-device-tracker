"""Device tracking core for the Shepherd app (thread-safe, no HA deps)."""

from __future__ import annotations

import logging
import os
import threading
import time
import uuid
from collections import deque
from collections.abc import Callable
from datetime import datetime, timezone, tzinfo
from typing import Any

import firmware_notes
import problem_history
import report_pattern
import since as since_last
from backup_history import BackupHistory
from changes import changes as find_changes
from changes import drop_windows, recent_window
from floorplan import FloorplanMixin
from history_import import collect_history
from incidents import build_incidents
from live_messages import MessageLog
from metrics import Metrics
from tracker_actions import ActionsMixin
from tracker_adapter import AdapterMixin
from tracker_advice import AdviceMixin
from tracker_alerts import AlertsMixin
from tracker_appliance import ApplianceMixin
from tracker_automations import AutomationsMixin
from tracker_base import (
    FORGET_UNDO_SECONDS,
    MAX_EVENTS,
    MAX_FORGOTTEN,
    STATUS_REMOVED,
    _add_historic_name,
    _clean_event,
    _clean_record,
    _display_name,
    _iso_ts,
    _max_time,
    _min_time,
    _new_record,
    _now,
    _stack_of,
)
from tracker_battery import BatteryMixin
from tracker_bindings import BindingsMixin
from tracker_bridge import BridgeMixin
from tracker_bt_coverage import BtCoverageMixin
from tracker_cells import CellsMixin
from tracker_cold import ColdMixin
from tracker_commands import CommandsMixin
from tracker_delta import DELTA_LOG, DeltaMixin
from tracker_device_options import DeviceOptionsMixin
from tracker_disagree import DisagreeMixin
from tracker_goals import GoalsMixin
from tracker_group_check import GroupCheckMixin
from tracker_group_edit import GroupEditMixin
from tracker_groups import GroupsMixin
from tracker_guided_fix import GuidedFixMixin
from tracker_health import HealthMixin
from tracker_helper_report import HelperReportMixin
from tracker_intake import IntakeMixin
from tracker_marks import MarksMixin
from tracker_migration import MigrationMixin
from tracker_motion import MotionMixin
from tracker_net_change import NetChangeMixin
from tracker_network import NetworkMixin
from tracker_persistence import PersistenceMixin
from tracker_photos import PhotosMixin
from tracker_picks import PicksMixin
from tracker_power_on import PowerOnMixin
from tracker_putback import PutBackMixin
from tracker_removal import RemovalMixin
from tracker_repairs import RepairsMixin
from tracker_replace import ReplaceMixin
from tracker_safety import SafetyMixin
from tracker_settings import SettingsMixin
from tracker_setup_log import SetupLogMixin
from tracker_setups import SetupsMixin
from tracker_snapshot import SnapshotMixin
from tracker_sources import SourcesMixin
from tracker_stand_in import StandInMixin
from tracker_topology import TopologyMixin
from tracker_upkeep import UpkeepMixin
from tracker_walk import WalkMixin
from tracker_z2m_admin import Z2mAdminMixin
from tracker_z2m_self import Z2mSelfMixin
from tracker_zha_network import ZhaNetworkMixin
from z2m_releases import UpgradePreviewMixin
from z2m_update import UpdateCardMixin

_LOGGER = logging.getLogger("z2m_tracker")

# Every routing scan kept (40 at most), so the one before a shown router change is always among them.
SCAN_LOOKBACK_DAYS = 3650

# The modules the class is spread over (each holds one mixin), for the tests' fake clock.
PARTS = (
    "tracker_persistence",
    "tracker_battery",
    "tracker_topology",
    "tracker_alerts",
    "tracker_actions",
    "tracker_replace",
    "tracker_disagree",
    "tracker_cold",
    "tracker_appliance",
    "tracker_snapshot",
    "tracker_intake",
    "tracker_sources",
    "tracker_groups",
    "tracker_group_edit",
    "tracker_group_check",
    "tracker_automations",
    "tracker_bindings",
    "tracker_network",
    "tracker_health",
    "tracker_upkeep",
    "tracker_bridge",
    "tracker_adapter",
    "tracker_power_on",
    "tracker_safety",
    "tracker_helper_report",
    "tracker_guided_fix",
    "tracker_repairs",
    "tracker_settings",
    "tracker_setup_log",
    "tracker_setups",
    "tracker_marks",
    "tracker_removal",
    "tracker_bt_coverage",
    "tracker_net_change",
    "tracker_motion",
    "tracker_stand_in",
    "tracker_walk",
    "tracker_goals",
    "tracker_photos",
    "tracker_advice",
    "tracker_cells",
    "tracker_migration",
    "tracker_picks",
    "tracker_zha_network",
    "tracker_z2m_admin",
    "tracker_z2m_self",
    "tracker_commands",
    "tracker_putback",
    "z2m_releases",
    "z2m_update",
    "tracker_device_options",
)


class Tracker(
    PersistenceMixin,
    BatteryMixin,
    TopologyMixin,
    AlertsMixin,
    ActionsMixin,
    ReplaceMixin,
    FloorplanMixin,
    PhotosMixin,
    DisagreeMixin,
    ColdMixin,
    ApplianceMixin,
    DeltaMixin,
    SnapshotMixin,
    IntakeMixin,
    SourcesMixin,
    GroupsMixin,
    GroupEditMixin,
    GroupCheckMixin,
    Z2mAdminMixin,
    Z2mSelfMixin,
    CommandsMixin,
    PutBackMixin,
    UpgradePreviewMixin,
    UpdateCardMixin,
    DeviceOptionsMixin,
    AutomationsMixin,
    BindingsMixin,
    NetworkMixin,
    HealthMixin,
    UpkeepMixin,
    BridgeMixin,
    PowerOnMixin,
    SafetyMixin,
    HelperReportMixin,
    GuidedFixMixin,
    RepairsMixin,
    SettingsMixin,
    SetupLogMixin,
    SetupsMixin,
    MarksMixin,
    RemovalMixin,
    BtCoverageMixin,
    NetChangeMixin,
    MotionMixin,
    StandInMixin,
    WalkMixin,
    GoalsMixin,
    AdviceMixin,
    CellsMixin,
    MigrationMixin,
    PicksMixin,
    ZhaNetworkMixin,
    AdapterMixin,
):
    """Keeps a persistent history of every device seen on Zigbee2MQTT."""

    """Keeps a persistent history of every device seen on Zigbee2MQTT."""

    def __init__(
        self,
        data_path: str,
        base_topics: list[str],
        config_dir: str,
        local_tz: tzinfo,
        metrics: Metrics,
        options: dict,
        oui: dict[str, str],
    ) -> None:
        self.data_path = data_path
        self.base_topics = base_topics
        self.config_dir = config_dir
        self.local_tz = local_tz
        self.metrics = metrics
        metrics.local_tz = local_tz  # rhythm slots are local time
        metrics.no_battery_estimate = self.no_battery_estimate
        self.options = options
        self.oui = oui
        self.lock = threading.RLock()
        self.data: dict[str, Any] = {"devices": {}, "events": [], "imported": None, "networkmap": {}, "alerted": []}
        self.names: dict[str, dict[str, str]] = {}
        self.lists_received: set[str] = set()
        self.lists_ready = threading.Event()
        # _dirty: something to save. _hard: something that must not wait for SOFT_SAVE_SECONDS.
        self._dirty = False
        self._hard = False
        self._saved_at = 0.0
        # /api/devices as built last: (time, revision, body, gzipped body or None). Off (0) unless the
        # app turns it on: several clients asking within seconds of a change then share one build.
        self.snapshot_seconds = 0.0
        # Off unless the app turns it on (see _health_changed).
        self.defer_health = False
        self._health_pending = False
        self._snapshot: list | None = None
        # One build of the page data at a time: a second request waits for it and takes its result.
        # Never taken with `lock` held (the build takes `lock` in turns).
        self._build_lock = threading.Lock()
        # The page data's clock-bound figures (a device's metrics summary and its headline strip) are
        # worked out again when the device's series changes, and otherwise at most this many seconds
        # after they were last worked out (half of it for some devices, see tracker_delta.age_share).
        # Everything else in the page data is built anew every time. 0 (the default): no figure is
        # kept past the clock reading it was worked out at. The app sets 60.
        self.figure_seconds = 0.0
        # ieee -> (when, metrics revision, (dBm, limit, learned), strip) for _strip().
        self._strips: dict[str, tuple[float, tuple[int, int], tuple, dict]] = {}
        # {ieee: (mark, JSON text)}: each device's entry in the page data as last encoded
        # (see SnapshotMixin._device_text). An entry is replaced whole, never changed.
        self._texts: dict[str, tuple[bytes, str]] = {}
        # The last build in parts and the differences between the builds before it (tracker_delta.py).
        self._delta_lock = threading.Lock()
        self._delta_parts: tuple[dict[str, str], dict[str, str]] | None = None
        self._delta_log: deque = deque(maxlen=DELTA_LOG)
        self._delta_seq = 0
        self._delta_floor = 0
        # Each device's metrics summary from the last health check, for the entities published after it.
        self._summaries: tuple[float, dict[str, dict]] = (0.0, {})
        self.boot_id = uuid.uuid4().hex[:8]
        self.revision = 0
        # Counts the small changes (a reading, a last-seen time) that leave `revision` alone.
        self.soft_revision = 0
        # Devices by model, for the ones still being learned (tracker_upkeep._same_model).
        self._model_index: tuple[tuple, dict[str, list[str]]] | None = None
        self._incidents_cache: tuple[tuple, list[dict]] | None = None
        self.publish: Callable[[str, dict], None] | None = None
        self.on_event: Callable[[dict], None] | None = None
        self.issues: list[dict] = []
        self.ha_device_ids: dict[str, str] = {}
        # Devices read through HA's registries (Wi-Fi, Bluetooth): network -> {HA device id: key}.
        self.ha_source_ids: dict[str, dict[str, str]] = {}
        # The same the other way round, all networks together: key -> HA device id.
        self.ha_source_keys: dict[str, str] = {}
        # What the last read found for each picked device or entity (tracker_picks.py).
        self.pick_info: dict[str, dict] = {}
        # IEEE -> the device's Identify button in Home Assistant (ZHA, Matter and others).
        self.ha_identify: dict[str, str] = {}
        # IEEE -> a ZHA device's firmware entity, and which ZHA devices are a lock or an alarm (zha_firmware.py).
        self.zha_updates: dict[str, str] = {}
        self.zha_guarded: dict[str, str] = {}
        # SMLIGHT devices with a temperature sensor, from HA's registries (coordinator_temp.smlight_candidates).
        self.coordinator_candidates: list[dict] = []
        # Every SMLIGHT adapter (adapter_info.candidates). None until the registries have been read.
        self.adapter_candidates: list[dict] | None = None
        self.ha_battery: dict[str, dict] = {}
        self.ha_leftovers: list[dict] = []
        # Set by main.py when there is a Home Assistant whose automations can be read (automation_refs.py).
        self.reads_automations = False
        # IEEE -> {"automations", "scripts", "scenes", "at"} for devices with a problem (see usage_wanted).
        self.ha_usage: dict[str, dict] = {}
        # IEEE -> {Zigbee2MQTT unique id after "<ieee>_" -> HA entity id}, merged at each registry read and
        # never trimmed while running, so an entity HA has just removed can still be named.
        self.ha_entities: dict[str, dict[str, str]] = {}
        # Entity id -> {"automations", "scripts"} that use it, for keys a device stopped sending.
        self.entity_usage: dict[str, dict] = {}
        self._entity_usage_at: dict[str, float] = {}
        self._usage_keys: set[str] = set()
        self._pending: dict[str, dict] = {}
        self.battery_lib = None
        # community.CommunityRatings, set by main.py.
        self.community = None
        self.permit: dict[str, dict] = {}
        # The Z-Wave controller's name and whether statistics are read (set by zwave.ZwaveSource).
        self.zwave_info: dict | None = None
        # Z-Wave node -> what an action needs of it in Home Assistant (zwave.node_links).
        self.zwave_links: dict[str, dict] = {}
        # zwave_control.ZwaveControl.ping, set by main.py.
        self.zwave_ping: Callable[[str], dict] | None = None
        # The Wi-Fi source's integration tick list for Settings (set by wifi.WifiSource).
        self.wifi_choices: list[dict] | None = None
        # Which Bluetooth subscriptions Home Assistant gives (set by bluetooth.BluetoothSource).
        self.bluetooth_info: dict = {}
        # Address -> Home Assistant area name, for the room a receiver is in (bt_coverage.py).
        self.bt_areas: dict[str, str] = {}
        self.scans: dict[str, list] = {}
        self.scans_path: str | None = None
        # Scan after a change (scan_after_change.py): waiting triggers, start times of the automatic
        # scans, and why the scan that is running was started. All per network, none saved.
        self.scan_triggers: dict[str, list[dict]] = {}
        self.auto_scans: dict[str, list[float]] = {}
        self._scan_cause: dict[str, dict] = {}
        self.pairing_sessions: dict[str, dict] = {}
        # Touchlink, per base topic: what the latest search found ({"at", "found"}) and searches running.
        # In memory only: a blink or a reset is only sent to a device a recent search found.
        self.touchlink_scans: dict[str, dict] = {}
        self._touchlink_busy: set[str] = set()
        # When bridge/event last added new devices, per network, and when the limit was last logged.
        self._event_devices: dict[str, list[float]] = {}
        self._device_limit_warned = 0.0
        # Per base topic while pairing is open: {"since", "origin" (app/mqtt/frontend/None), "device"}.
        self.permit_meta: dict[str, dict] = {}
        # Matter's Thread networks and border routers (thread.py), set by the Matter source. Not stored.
        self.thread_view: dict | None = None
        self._permit_hint: dict[str, dict] = {}
        self.groups: dict[str, dict[str, str]] = {}
        # Current member IEEEs per group per base topic (memory only; bridge/groups is retained).
        self.group_members: dict[str, dict[str, list[str]]] = {}
        # Per base topic and group: member (ieee, endpoint) pairs and scene names, for the groups check (memory only).
        self.group_endpoints: dict[str, dict[str, list[tuple[str, int | None]]]] = {}
        self.group_scenes: dict[str, dict[str, list[str]]] = {}
        # For making and changing groups (tracker_group_edit.py): scenes with their numbers, settings from
        # bridge/info and the last state, per group per base topic. Memory only.
        self.group_scene_ids: dict[str, dict[str, list[dict]]] = {}
        self.group_options: dict[str, dict[str, dict]] = {}
        self.group_states: dict[str, dict[str, dict]] = {}
        self._group_leaving: dict[tuple[str, str, str], float] = {}
        self._group_busy: dict[str, threading.Lock] = {}
        # The setup snapshots (tracker_setups.py): one reader or writer of their file at a time.
        self._setups_lock = threading.Lock()
        self._setups_looked = 0.0
        # tracker_group_check.py: the last time the devices were asked per network, and for watched groups the
        # command that waits for its check, when one last ran, and the devices asked for their state now.
        self.group_checks: dict[str, dict] = {}
        self._follow: dict[tuple[str, str], dict] = {}
        self._follow_last: dict[tuple[str, str], float] = {}
        self._follow_reads: dict[str, dict] = {}
        # Devices removed from here a moment ago, and the ones Zigbee2MQTT keeps from joining, per network.
        self._removing: dict[str, float] = {}
        self._blocked: dict[str, list[str]] = {}
        # tracker_z2m_self.py, per network: log lines, added code, and when to try again.
        self._z2m_log: dict[str, deque] = {}
        self._extras: dict[str, dict[str, list[str]]] = {}
        # The Zigbee2MQTT update card (z2m_update.py), and what it was worked out from.
        self._z2m_updates: list[dict] = []
        self._z2m_updates_mark = ""
        self._debug_retry: dict[str, float] = {}
        self._router_retry: dict[str, float] = {}
        self._set_watch: dict[str, dict] = {}
        self._unbinds: dict[str, float] = {}
        self._spof_cache: dict[str, tuple] = {}
        self._placement_cache: dict[str, tuple] = {}
        self._load_cache: dict[str, tuple] = {}
        self._backups: dict[str, dict] = {}
        self._backups_at = 0.0
        # ZHA's newest coordinator backup, without its content (set_zha_backup). Empty until read.
        self.zha_backup: dict = {}
        # Last copies of each network's coordinator_backup.json, next to history.json.
        self.backup_history = BackupHistory(os.path.join(os.path.dirname(data_path) or ".", "coordinator_backups"))
        # Current mesh score per network (mesh_score.summary), set by evaluate_health.
        self.mesh: dict[str, dict] = {}
        self.started = time.time()
        # When the app could hear again after a gap: the last MQTT reconnect, and per network the last time
        # its bridge came back online. The Stopped reporting clock starts no earlier (see _listening_since).
        self._mqtt_back = 0.0
        self._mqtt_gone = 0.0
        self._bridge_back: dict[str, float] = {}
        self._late_checked: dict[str, float] = {}
        # IEEE -> silent limit in seconds from its reporting profile (0 = none), set by evaluate_health.
        self._report_limits: dict[str, int] = {}
        self._hours: dict[str, dict] = {}
        self._hours_at: int | None = None
        self.addresses: dict[str, dict] = {}
        self.endpoint_clusters: dict[str, dict[str, set[str]]] = {}
        # Each Zigbee2MQTT device's endpoint input/output clusters, for the binding helper (binding.py).
        self.endpoint_io: dict[str, dict[str, dict]] = {}
        self._binding_cache: tuple[int, dict[str, dict]] | None = None
        # IEEE -> every payload key its Zigbee2MQTT definition exposes. Not saved: bridge/devices is retained.
        self.exposed: dict[str, set[str]] = {}
        # IEEE -> the settings its definition lets us copy to a replacement (see _setting_specs), and the
        # names of its Zigbee2MQTT options. Not saved: bridge/devices is retained.
        self.setting_specs: dict[str, dict[str, dict]] = {}
        self.option_names: dict[str, set[str]] = {}
        # IEEE -> what each of those options can be (tracker_device_options.py).
        self.option_specs: dict[str, list[dict]] = {}
        # IEEE -> "lock" or "cover" for a device that moves something (device_settings.kind). Not saved either.
        self.setting_kinds: dict[str, str] = {}
        # IEEE -> setting -> (value, time) of the last set command for it, and who was heard since the start.
        self._settings_sent: dict[str, dict[str, tuple]] = {}
        self._settings_heard: set[str] = set()
        self._settings_busy = threading.Lock()
        # IEEE -> its relay or light and power-on settings (power_on.specs). Not saved, like the two above.
        self.power_on_specs: dict[str, dict] = {}
        # One change or read of them at a time, and when each unknown one was last asked for (monotonic).
        self._power_on_busy = threading.Lock()
        self._power_on_asked: dict[tuple[str, str], float] = {}
        # IEEE -> the alarm readings of a smoke, gas, CO or leak sensor (safety_tests.signals). Not saved either.
        self.safety_signals: dict[str, dict] = {}
        # After a start with an unplug test running: when it may be moved on (tracker_removal.py). None: not set yet.
        self._removal_hold: float | None = 0.0
        # The devices nobody should carry about (walk_test.fixed), and the running walk's own state. Not saved.
        self.walk_fixed: set[str] = set()
        self._load_walk()
        # During a move between ZHA and Zigbee2MQTT: the new network's last device list. Memory only.
        self._migration_list: list[dict] | None = None
        # The device being taken over right now, whose place on the new network counts (tracker_migration.py).
        self._migration_taking: str | None = None
        # The same for a followed change of channel or coordinator (tracker_net_change.py).
        self._change_hold: float | None = 0.0
        # IEEE -> the readings that show somebody is there (motion_blind.signals), their last known state and
        # when each device last noticed somebody. Memory only.
        self.presence_signals: dict[str, dict] = {}
        self._presence_known: dict[str, dict[str, bool]] = {}
        self._presence_at: dict[str, float] = {}
        # IEEE -> the readings that can have a stand-in (stand_in.readings). Not saved either.
        self.stand_in_specs: dict[str, dict[str, dict]] = {}
        # Stand-in pair id -> its devices whose last reading was impossible. Memory only.
        self._stand_in_odd: dict[str, set[str]] = {}
        # Publishes the entities of the stand-in pairs (discovery.Discovery.push_stand_ins), set by main.py.
        self.on_stand_in: Callable[[], None] | None = None
        # The "devices" part of each network's last bridge/info config (memory only).
        self._config_devices: dict[str, dict] = {}
        self._save_lock = threading.Lock()
        # Per base topic: (IEEEs, first seen) of a device list that would remove most devices, held until it repeats.
        self._held_list: dict[str, tuple[frozenset, float]] = {}
        self._bad_message_logged = 0.0
        # upgrade_impact() result, recomputed once an hour or when an upgrade is recorded or restored.
        self._impact: dict[str, dict] = {}
        self._impact_key: tuple | None = None
        self._upgrade_rev = 0
        # IEEE -> when its oldest unanswered command (<name>/set) arrived. Memory only.
        # ieee -> (when the first unanswered command was sent, the values a reply must show)
        self._commands: dict[str, tuple[float, dict]] = {}
        # ieee -> the last live value of each reading a write-only input is answered by (local_temperature).
        # A command for a value the device already shows can't be told from any other report. Memory only.
        self._last_reported: dict[str, dict] = {}
        # The last scan of retained messages on the broker (retained.RetainedStore), set by main.py.
        self.retained = None
        # Full topic -> {"ieee", "payload", "seen"} for each retained <name>/set the broker replayed when
        # the tracker subscribed. Memory only: the broker sends them again on every connect.
        self.retained_commands: dict[str, dict] = {}
        # IEEE -> (expiry, what forget() took out), so a forget can be undone for a few minutes. Memory only.
        self._forget_undo: dict[str, tuple[float, dict]] = {}
        # IEEE -> arrival times of its last few live messages (memory only), for the availability mismatch check.
        self._recent: dict[str, deque] = {}
        # base topic -> friendly name -> last availability payload for a name not in the device list yet.
        # Zigbee2MQTT says a re-paired or renamed device is online before its new device list arrives;
        # the list replays it. Memory only.
        self._unlisted_availability: dict[str, dict[str, str]] = {}
        # Mosquitto's $SYS statistics (broker_stats.BrokerStats), set by main.py.
        self.broker_stats = None
        # The last messages to and from each device, for its Messages tab. Memory only.
        self.messages = MessageLog(clock=lambda: time.time())
        # IEEE -> the last value of each reading, to tell what the next message changes. Memory only: the
        # first message after a start has nothing to compare with.
        self._reported_values: dict[str, dict] = {}

    def drop_snapshot(self) -> None:
        """Something changed that the page will ask about straight away (a request from it)."""
        self._snapshot = None

    def summary(self, ieee: str, now: float) -> dict[str, Any]:
        """The device's metrics summary: the one the health check just worked out when there is one."""
        at, summaries = self._summaries
        if 0 <= now - at < 90 and ieee in summaries:
            return summaries[ieee]
        return self.cold_adjusted(self.data["devices"].get(ieee), self.metrics.summary(ieee, now))

    @property
    def version(self) -> str:
        return f"{self.boot_id}-{self.revision}"

    # ----------------------------------------------------------------- public

    def recent_messages(self, ieee: str) -> list[dict] | None:
        """The device's last messages, newest first, or None for an unknown device."""
        with self.lock:
            if ieee not in self.data["devices"]:
                return None
            return self.messages.recent(ieee)

    def report_pattern(self, ieee: str) -> dict | None:
        """The device's Reports tab (report_pattern.py): a week of hours, and what happened in them.
        None for an unknown device.

        marks, oldest first: {"date", "hour", "event": a logbook entry} or {"date", "hour", "router":
        {"at", "name", "previous"}}. A router change is dated by the routing scan that saw it."""
        with self.lock:
            record = self.data["devices"].get(ieee)
            if record is None:
                return None
            now = time.time()
            out = report_pattern.build(*self.metrics.pattern_rows(ieee), now, self.local_tz)
            shown = {day["date"] for day in out["days"]}
            found = [
                (_iso_ts(event.get("time")), {"event": dict(event)})
                for event in self.data["events"]
                if event.get("ieee") == ieee and event.get("kind") in report_pattern.EVENT_KINDS
            ]
            # Newest first. All of them: the scan before the first one shown names the router it left.
            scans = (self.parent_history(ieee, days=SCAN_LOOKBACK_DAYS) or {}).get("scans") or []
            for scan, before in zip(scans, scans[1:], strict=False):
                if scan["changed"]:
                    router = {"at": scan["at"], "name": scan["name"], "previous": before["name"]}
                    found.append((_iso_ts(scan["at"]), {"router": router}))
            marks = []
            for at, mark in sorted(found, key=lambda item: item[0]):
                if abs(now - at) > 8 * 86400:  # outside the week, or a damaged time no calendar can hold
                    continue
                date, hour = report_pattern.slot(at, self.local_tz)
                if date in shown:
                    marks.append({"date": date, "hour": hour, **mark})
            return {
                "ieee": ieee,
                **out,
                "breakdown": _stack_of(record.get("instance")) == "z2m",
                "marks": marks,
            }

    def _oui_vendor(self, ieee: str) -> str | None:
        return self.oui.get(ieee[2:8].upper()) if ieee.startswith("0x") else None

    def save_firmware_note(self, raw: Any) -> dict:
        """Add or change a firmware note (see firmware_notes.py)."""
        with self.lock:
            notes = firmware_notes.clean_notes(self.data.get("firmware_notes"))
            note, error = firmware_notes.save_note(notes, raw, _now())
            if error:
                return {"ok": False, "error": error}
            self.data["firmware_notes"] = notes
            self._changed(structural=True)
        self._health_changed()
        return {"ok": True, "note": note}

    def delete_firmware_note(self, note_id: str) -> bool:
        with self.lock:
            notes = firmware_notes.clean_notes(self.data.get("firmware_notes"))
            if not firmware_notes.delete_note(notes, str(note_id or "")):
                return False
            self.data["firmware_notes"] = notes
            self._changed(structural=True)
        self._health_changed()
        return True

    def firmware_note_block(self, record: dict | None) -> str | None:
        """Why an update shouldn't be in "Update all" or the overnight run: you noted its version, or went
        back from it (ota.py)."""
        with self.lock:
            update = (record or {}).get("update") or {}
            left = (record or {}).get("ota_left")
            if left is not None and update.get("state") == "available" and update.get("latest_version") == left:
                return f"You went back from {left}"
            notes = firmware_notes.clean_notes(self.data.get("firmware_notes"))
            return firmware_notes.ota_block(notes, record, self.data["devices"])

    def incidents(self) -> list[dict]:
        """Grouped problem events (see incidents.py), newest first. Call with the lock held.

        Cached until the events list or a device/bridge state changes (every such change bumps
        `revision`), so the snapshot doesn't regroup thousands of events on every request.
        """
        events = self.data["events"]
        hide_empty = self.options.get("hide_empty_incidents", True) is not False
        key = (len(events), id(events[-1]) if events else None, self.revision, hide_empty)
        if self._incidents_cache and self._incidents_cache[0] == key:
            return self._incidents_cache[1]
        result = build_incidents(events, self.data["devices"], self.data.get("bridges") or {}, hide_empty=hide_empty)
        self._incidents_cache = (key, result)
        return result

    def summary_since(self, ts: float) -> dict:
        """What changed since `ts` (epoch seconds), for the banner at the top of Health (see since.py)."""
        with self.lock:
            return since_last.summary_since(
                ts, time.time(), self.data["events"], self.data["devices"], self.data.get("issue_log")
            )

    def problem_history(self) -> dict | None:
        """Past and present problems with their times (problem_history.py), None when it's switched off."""
        if self.options.get("problem_history", True) is False:
            return None
        with self.lock:
            return problem_history.build(self.data.get("issue_log"), time.time())

    def changes(self, base_topic: str, since: float | None = None, until: float | None = None) -> dict:
        """What changed on one network before its score fell (see changes.py).

        Without since/until the window is picked from the daily score history."""
        now = time.time()
        with self.lock:
            if since is None or until is None:
                falls = drop_windows((self.data.get("mesh_scores") or {}).get(base_topic) or [], now, self.local_tz)
                # The newest fall with something recorded behind it; else the newest fall, else the last day.
                for window in falls:
                    rows = self._changes_in(base_topic, window)
                    if rows["likely"] or rows["also"]:
                        return {"net": base_topic, **window, **rows}
                window = falls[0] if falls else recent_window(now)
            else:
                stamp = [
                    datetime.fromtimestamp(t, tz=timezone.utc).isoformat(timespec="seconds") for t in (since, until)
                ]
                window = {"since": stamp[0], "until": stamp[1], "day": None, "from": None, "to": None}
            rows = self._changes_in(base_topic, window)
        return {"net": base_topic, **window, **rows}

    def _changes_in(self, base_topic: str, window: dict) -> dict:
        """find_changes for one window. Call with the lock held."""
        start = datetime.fromisoformat(window["since"]).timestamp()
        end = datetime.fromisoformat(window["until"]).timestamp()
        return find_changes(
            self.data["events"], self.data["devices"], self.scans.get(base_topic) or [], base_topic, start, end
        )

    def link(self, old_ieee: str, new_ieee: str) -> dict:
        with self.lock:
            old = self.data["devices"].get(old_ieee)
            new = self.data["devices"].get(new_ieee)
            if old is None or new is None or old_ieee == new_ieee:
                return {"ok": False, "error": "Both devices must exist and differ"}
            if old_ieee not in new.setdefault("predecessors", []):
                new["predecessors"].append(old_ieee)
            old["successor"] = new_ieee
            if not new.get("note") and old.get("note"):
                new["note"] = old["note"]
            if not new.get("asset") and old.get("asset"):
                new["asset"] = dict(old["asset"])
            if not new.get("repairs"):
                self._carry_repairs(old, new)
            self._carry_photo(old, new)
            now = _now()
            self._add_event(
                now,
                new["instance"],
                new_ieee,
                new.get("friendly_name"),
                "linked",
                f"Replaces {_display_name(old) or old_ieee} ({old_ieee})",
            )
            self._add_event(
                now,
                old["instance"] or "unknown",
                old_ieee,
                _display_name(old),
                "linked",
                f"Replaced by {_display_name(new) or new_ieee} ({new_ieee})",
            )
            self._changed(structural=True)
        self._health_changed()
        return {"ok": True}

    def unlink(self, old_ieee: str, new_ieee: str) -> dict:
        with self.lock:
            old = self.data["devices"].get(old_ieee)
            new = self.data["devices"].get(new_ieee)
            if new and old_ieee in (new.get("predecessors") or []):
                new["predecessors"].remove(old_ieee)
                # Not a replacement after all: stop watching that it reports (replacement_silent).
                new.pop("replaced_at", None)
            if old and old.get("successor") == new_ieee:
                old["successor"] = None
            self._changed(structural=True)
        self._health_changed()
        return {"ok": True}

    def _take_out(self, ieee: str) -> dict | None:
        """Remove a device and everything that points at it. Returns what was removed, or None if unknown."""
        cells = self._cells_archive(ieee)
        record = self.data["devices"].pop(ieee, None)
        if record is None:
            return None
        self._photo_given_up(record.get("photo"))
        events = [event for event in self.data["events"] if event.get("ieee") == ieee]
        self.data["events"] = [event for event in self.data["events"] if event.get("ieee") != ieee]
        predecessor_of: dict[str, int] = {}
        successor_of: list[str] = []
        for other_ieee, other in self.data["devices"].items():
            if ieee in (other.get("predecessors") or []):
                predecessor_of[other_ieee] = other["predecessors"].index(ieee)
                other["predecessors"].remove(ieee)
            if other.get("successor") == ieee:
                successor_of.append(other_ieee)
                other["successor"] = None
        self._commands.pop(ieee, None)
        self._last_reported.pop(ieee, None)
        self._recent.pop(ieee, None)
        self._presence_known.pop(ieee, None)
        self._presence_at.pop(ieee, None)
        self.messages.forget(ieee)
        self._reported_values.pop(ieee, None)
        return {
            "record": record,
            "events": events,
            "predecessor_of": predecessor_of,
            "successor_of": successor_of,
            "series": self.metrics.forget(ieee),
            "floorplan": self._floorplan_drop(ieee),
            "stand_ins": self._stand_in_drop(ieee),
            "cells": cells,
        }

    def forget(self, ieee: str) -> bool:
        with self.lock:
            taken = self._take_out(ieee)
            if taken is None:
                return False
            now = time.time()
            self._forget_undo = {i: held for i, held in self._forget_undo.items() if held[0] > now}
            self._forget_undo[ieee] = (now + FORGET_UNDO_SECONDS, taken)
            # Remembered so a later history import doesn't bring it back.
            forgotten = [i for i in self.data.get("forgotten") or [] if i != ieee] + [ieee]
            self.data["forgotten"] = forgotten[-MAX_FORGOTTEN:]
            self._changed(structural=True)
            return True

    def restore_forgotten(self, ieees: list[str]) -> dict:
        """Undo forget() for each listed device forgotten in the last few minutes. Others are skipped.

        The device comes back as it was: record, events, series and its replacement links. A device that
        is still in its network reappears with an empty history as soon as it is forgotten; that fresh
        record gives way to the old one. The copies are held in memory, so a restart ends the undo."""
        restored, skipped = [], []
        now = time.time()
        with self.lock:
            for ieee in ieees:
                expires, taken = self._forget_undo.pop(ieee, (0.0, None))
                if taken is None or expires <= now:
                    skipped.append(ieee)
                    continue
                self._take_out(ieee)
                devices = self.data["devices"]
                devices[ieee] = taken["record"]
                self.data["events"].extend(taken["events"])
                for other_ieee, index in taken["predecessor_of"].items():
                    other = devices.get(other_ieee)
                    if other is not None and ieee not in (other.get("predecessors") or []):
                        other.setdefault("predecessors", []).insert(index, ieee)
                for other_ieee in taken["successor_of"]:
                    other = devices.get(other_ieee)
                    if other is not None and not other.get("successor"):
                        other["successor"] = ieee
                self.metrics.restore(ieee, taken["series"])
                self._floorplan_put_back(ieee, taken.get("floorplan"))
                self._stand_in_put_back(taken.get("stand_ins"))
                self._cells_put_back(taken.get("cells"))
                self._unforget(ieee)
                restored.append(ieee)
            if restored:
                self.data["events"].sort(key=lambda event: event.get("time") or "")
                if len(self.data["events"]) > MAX_EVENTS:
                    del self.data["events"][: len(self.data["events"]) - MAX_EVENTS]
                self._changed(structural=True)
        if restored:
            self._health_changed()
        return {"ok": True, "restored": restored, "skipped": skipped}

    def forget_removed(self, ieees: list[str]) -> dict:
        """Forget each listed device that is no longer in its network. Others are skipped."""
        forgotten, skipped = [], []
        with self.lock:
            for ieee in ieees:
                record = self.data["devices"].get(ieee)
                if record and record.get("status") == STATUS_REMOVED and self.forget(ieee):
                    forgotten.append(ieee)
                else:
                    skipped.append(ieee)
        return {"ok": True, "forgotten": forgotten, "skipped": skipped}

    def _unforget(self, ieee: str) -> None:
        """A forgotten device is back in a network: imports may find it again."""
        if ieee in (self.data.get("forgotten") or []):
            self.data["forgotten"] = [i for i in self.data["forgotten"] if i != ieee]

    def import_history(self) -> dict[str, int]:
        result = collect_history(self.config_dir, list(self.mqtt_topics), self.local_tz)
        added = 0
        new_events = 0
        with self.lock:
            records = self.data["devices"]
            skip = set(self.data.get("forgotten") or [])
            for ieee, info in result["devices"].items():
                if ieee in skip and ieee not in records:
                    continue
                record = records.get(ieee)
                if record is None:
                    record = _new_record(ieee, info["instance"] or "unknown")
                    record["status"] = STATUS_REMOVED
                    records[ieee] = record
                    added += 1
                if record["instance"] in (None, "unknown") and info["instance"]:
                    record["instance"] = info["instance"]
                for key, value in info["fields"].items():
                    if value not in (None, "", []) and not record.get(key):
                        record[key] = value
                # The files this reads hold what devices said about themselves: same checks as live data.
                _clean_record(record)
                record["first_seen"] = _min_time(record["first_seen"], *info["times"])
                record["last_seen"] = _max_time(record["last_seen"], *info["last"])
                for name, when, source in info["names"]:
                    _add_historic_name(record, name, when, source)
                if info["ha_name"]:
                    record["ha_name"] = info["ha_name"]
                if info["area"]:
                    record["area"] = info["area"]
                for source in info["sources"]:
                    if source not in record["sources"]:
                        record["sources"].append(source)
                if record["status"] == STATUS_REMOVED and not record["removed_at"] and info["removed_hint"]:
                    record["removed_at"] = info["removed_hint"]

            existing = {(event["time"], event["ieee"], event["kind"]) for event in self.data["events"]}
            for event in result["events"]:
                key = (event["time"], event["ieee"], event["kind"])
                if event["ieee"] in skip and event["ieee"] not in records:
                    continue
                if key not in existing:
                    existing.add(key)
                    self.data["events"].append(_clean_event(event))
                    new_events += 1
            self.data["events"].sort(key=lambda event: event.get("time") or "")
            if len(self.data["events"]) > MAX_EVENTS:
                del self.data["events"][: len(self.data["events"]) - MAX_EVENTS]
            self.data["imported"] = _now()
            self._changed(structural=True)
        return {"devices_found": len(result["devices"]), "new_devices": added, "new_events": new_events}
