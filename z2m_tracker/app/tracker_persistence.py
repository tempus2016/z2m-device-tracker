"""Loading, saving, backup and restore of the history store.

Part of Tracker (tracker.py): these methods use its lock, data and metrics.
"""

from __future__ import annotations

import json
import logging
import os
import time
from typing import Any

import assignments as owners
import battery_cells
import firmware_notes
import floorplan
import month_totals
import picked
import rollout
import signal_marks
import stand_in
from battery_verdict import clean_brand_prices
from costs import MAX_BATTERY_TYPES
from group_history import clean as clean_group_history
from group_history import clean_state as clean_group_state
from mesh_score import clean as clean_mesh_scores
from router_failures import clean as clean_router_failures
from spares import clean_spares
from storage import clean_groups
from tracker_base import (
    ASSET_FIELDS,
    MAX_EVENTS,
    RESTORE_KEEPS,
    RESTORE_KEYS,
    SOFT_SAVE_SECONDS,
    STATUS_ACTIVE,
    _brand_list,
    _clean_bridges,
    _clean_event,
    _clean_record,
    _dumps,
    _ieee,
    _new_record,
    _now,
    _stamp_offline_since,
    _text,
    _write_atomic,
)
from tracker_group_check import clean_watch as clean_group_watch
from tracker_setup_log import clean_log as clean_setup_log
from upgrade_impact import (
    clean_upgrades,
)

_LOGGER = logging.getLogger("z2m_tracker")


def _read_history(path: str) -> tuple[dict | None, str | None]:
    """A stored history file: (its content, None), or (None, what is wrong with it). A file that
    isn't there is (None, None). The content must be an object whose device list is one too: valid
    JSON of another shape (a list, null) is as unusable as half a file."""
    if not os.path.exists(path):
        return None, None
    try:
        with open(path, encoding="utf-8") as handle:
            stored = json.load(handle)
    except (OSError, ValueError) as err:
        return None, str(err)
    if not isinstance(stored, dict) or not isinstance(stored.get("devices", {}), dict):
        return None, "not a history file"
    return stored, None


class PersistenceMixin:
    # ------------------------------------------------------------ persistence

    def load(self, migrate_from: str | None = None) -> str:
        source = "new"
        stored = None
        backup_path = f"{self.data_path}.bak"
        if os.path.exists(self.data_path) or os.path.exists(backup_path):
            stored, problem = _read_history(self.data_path)
            source = "saved"
            if stored is None:
                if problem is not None:
                    # Keep the broken file for recovery, rather than crash-looping on it.
                    broken = f"{self.data_path}.corrupt-{int(time.time())}"
                    _LOGGER.error("%s can't be read (%s); moved it to %s", self.data_path, problem, broken)
                    try:
                        os.replace(self.data_path, broken)
                    except OSError:
                        pass
                # The copy the save before last left behind: a few minutes older, but whole.
                stored, backup_problem = _read_history(backup_path)
                if stored is not None:
                    _LOGGER.warning("Loaded the history from the previous save, %s", backup_path)
                    source = "backup"
                else:
                    if backup_problem is not None:
                        _LOGGER.error("%s can't be read either (%s)", backup_path, backup_problem)
                    _LOGGER.error("Starting with an empty history")
                    source = "corrupt"
        elif migrate_from and os.path.exists(migrate_from):
            with open(migrate_from, encoding="utf-8") as handle:
                wrapper = json.load(handle)
            stored = wrapper.get("data") if isinstance(wrapper, dict) and "data" in wrapper else wrapper
            source = "migrated"
        with self.lock:
            if isinstance(stored, dict):
                events = stored.get("events")
                self.data["events"] = (
                    [_clean_event(e) for e in events if isinstance(e, dict)] if isinstance(events, list) else []
                )
                self.data["imported"] = stored.get("imported")
                networkmap = stored.get("networkmap")
                self.data["networkmap"] = networkmap if isinstance(networkmap, dict) else {}
                # A scan that was running when the app stopped will never answer this run.
                for info in self.data["networkmap"].values():
                    if isinstance(info, dict):
                        info.pop("running_since", None)
                self.data["alerted"] = list(stored.get("alerted") or [])
                for ieee, record in (stored.get("devices") or {}).items():
                    if isinstance(record, dict):
                        self.data["devices"][ieee] = _clean_record(
                            {**_new_record(ieee, record.get("instance")), **record}
                        )
                for key, value in stored.items():
                    if key not in ("devices", "events", "imported", "networkmap", "alerted"):
                        self.data[key] = value
                if isinstance(self.data.get("battery_brand_list"), list):
                    self.data["battery_brand_list"] = _brand_list(self.data["battery_brand_list"])
                if "battery_brand_prices" in self.data:
                    self.data["battery_brand_prices"] = clean_brand_prices(self.data["battery_brand_prices"])
                if "battery_cells" in self.data:
                    self.data["battery_cells"] = battery_cells.clean(self.data["battery_cells"])
                if "upgrades" in self.data:
                    self.data["upgrades"] = clean_upgrades(self.data["upgrades"])
                if "ota_rollouts" in self.data:
                    self.data["ota_rollouts"] = rollout.clean(self.data["ota_rollouts"])
                if "mesh_scores" in self.data:
                    self.data["mesh_scores"] = clean_mesh_scores(self.data["mesh_scores"])
                if "month_totals" in self.data:
                    self.data["month_totals"] = month_totals.clean(self.data["month_totals"])
                if "router_failures" in self.data:
                    self.data["router_failures"] = clean_router_failures(self.data["router_failures"])
                if "group_history" in self.data:
                    self.data["group_history"] = clean_group_history(self.data["group_history"])
                if "group_watch" in self.data:
                    self.data["group_watch"] = clean_group_watch(self.data["group_watch"])
                if "setup_log" in self.data:
                    self.data["setup_log"] = clean_setup_log(self.data["setup_log"])
                if "group_state" in self.data:
                    self.data["group_state"] = clean_group_state(self.data["group_state"])
                self._load_safety_test()
                self._load_signal_marks()
                self._load_removal()
                self._load_walk()
                self._load_migration()
                self._load_net_change()
                self._load_stand_ins()
                self._load_goals()
                self._load_picks()
                if "storage_groups" in self.data:
                    self.data["storage_groups"] = clean_groups(self.data["storage_groups"])
                if "floorplan" in self.data:
                    self.data["floorplan"] = floorplan.clean(self.data["floorplan"])
                if "assignments" in self.data:
                    self.data["assignments"] = owners.load(self.data["assignments"])
                if "assignment_people" in self.data:
                    self.data["assignment_people"] = owners.load_people(self.data["assignment_people"])
                if "device_spares" in self.data:
                    self.data["device_spares"] = clean_spares(self.data["device_spares"])
            for record in self.data["devices"].values():
                if _stamp_offline_since(record):
                    self.dirty = True
                if record["status"] == STATUS_ACTIVE and record["friendly_name"] and record["instance"]:
                    self.names.setdefault(record["instance"], {})[record["friendly_name"]] = record["ieee"]
            if source in ("migrated", "backup"):
                self.dirty = True
        return source

    def save(self, force: bool = False) -> bool:
        # One writer at a time: the scheduler, a restore and shutdown can all save at once.
        with self._save_lock:
            with self.lock:
                if not self._dirty and not force:
                    return False
                if not force and not self._hard and 0 <= time.time() - self._saved_at < SOFT_SAVE_SECONDS:
                    return False
                payload = _dumps(self.data, ensure_ascii=False, separators=(",", ":"))
                self.dirty = False
            try:
                _write_atomic(self.data_path, payload, keep_previous=True)
            except BaseException:
                # Not on disk (full or read-only): still to be saved, so the next save tries again.
                self.dirty = True
                raise
            self._saved_at = time.time()
        return True

    @property
    def dirty(self) -> bool:
        return self._dirty

    @dirty.setter
    def dirty(self, value: bool) -> None:
        """Set from outside it means "save at the next chance"; only _soft_change() can wait."""
        self._dirty = self._hard = value
        if value:
            self._snapshot = None

    def _soft_change(self) -> None:
        self._dirty = True
        self.soft_revision += 1

    def _changed(self, structural: bool) -> None:
        if structural:
            self.dirty = True
            self.revision += 1
        else:
            self._soft_change()

    def backup(self) -> bytes:
        with self.lock, self.metrics.lock:
            return _dumps(
                {
                    "format": "z2m-tracker-backup",
                    "version": 1,
                    "created": _now(),
                    "history": self._backup_history(),
                    "metrics": self.metrics.series,
                    "floorplan_images": self._floorplan_backup_images(),
                },
                ensure_ascii=False,
            ).encode("utf-8")

    def restore(self, payload: dict) -> dict:
        if not isinstance(payload, dict) or payload.get("format") != "z2m-tracker-backup":
            return {"ok": False, "error": "This isn't a Shepherd backup file"}
        history = payload.get("history") or {}
        if not isinstance(history.get("devices"), dict):
            return {"ok": False, "error": "The backup has no device list"}
        # Build and check the new state first: a broken file must not wipe what is loaded now.
        devices: dict[str, dict] = {}
        for ieee, record in history["devices"].items():
            clean = _ieee(ieee)
            if not clean or not isinstance(record, dict):
                return {"ok": False, "error": f"The backup has an invalid device entry ({_text(str(ieee), 40)})"}
            # A network this app doesn't listen to keeps its name: its devices are frozen (history
            # kept, no checks, no requests) and pick up again if the app listens to it later.
            instance = record.get("instance")
            if not (instance is None or isinstance(instance, str)):
                instance = None
            devices[clean] = _clean_record(
                {**_new_record(clean, instance), **record, "ieee": clean, "instance": instance}
            )
        restored: dict[str, Any] = {
            "devices": devices,
            "events": [_clean_event(e) for e in history.get("events") or [] if isinstance(e, dict)][-MAX_EVENTS:],
            "imported": history.get("imported") if isinstance(history.get("imported"), (str, dict)) else None,
            "networkmap": history.get("networkmap") if isinstance(history.get("networkmap"), dict) else {},
            "alerted": [str(k) for k in history.get("alerted") or [] if isinstance(k, str)],
        }
        for key, kind in RESTORE_KEYS.items():
            if isinstance(history.get(key), kind):
                restored[key] = history[key]
        if "bridges" in restored:
            restored["bridges"] = _clean_bridges(restored["bridges"])
        if "battery_brand_list" in restored:
            restored["battery_brand_list"] = _brand_list(restored["battery_brand_list"])
        if "battery_brand_prices" in restored:
            restored["battery_brand_prices"] = clean_brand_prices(restored["battery_brand_prices"])
        if "battery_cells" in restored:
            restored["battery_cells"] = battery_cells.clean(restored["battery_cells"])
        if "upgrades" in restored:
            restored["upgrades"] = clean_upgrades(restored["upgrades"])
        if "ota_rollouts" in restored:
            restored["ota_rollouts"] = rollout.clean(restored["ota_rollouts"])
        if "mesh_scores" in restored:
            restored["mesh_scores"] = clean_mesh_scores(restored["mesh_scores"])
        if "month_totals" in restored:
            restored["month_totals"] = month_totals.clean(restored["month_totals"])
        if "router_failures" in restored:
            restored["router_failures"] = clean_router_failures(restored["router_failures"])
        if "group_history" in restored:
            restored["group_history"] = clean_group_history(restored["group_history"])
        if "group_watch" in restored:
            restored["group_watch"] = clean_group_watch(restored["group_watch"])
        if "setup_log" in restored:
            restored["setup_log"] = clean_setup_log(restored["setup_log"])
        if "group_state" in restored:
            restored["group_state"] = clean_group_state(restored["group_state"])
        if "firmware_notes" in restored:
            restored["firmware_notes"] = firmware_notes.clean_notes(restored["firmware_notes"])
        if "floorplan" in restored:
            restored["floorplan"] = floorplan.clean(restored["floorplan"])
        if "assignments" in restored:
            restored["assignments"] = owners.load(restored["assignments"])
        if "assignment_people" in restored:
            restored["assignment_people"] = owners.load_people(restored["assignment_people"])
        if "signal_marks" in restored:
            restored["signal_marks"] = signal_marks.clean(restored["signal_marks"])
        if "stand_ins" in restored:
            restored["stand_ins"] = stand_in.clean(restored["stand_ins"], devices, live=False)
        if "device_spares" in restored:
            restored["device_spares"] = clean_spares(restored["device_spares"])
        with self.lock:
            # A pause, held quiet-hours alerts and running escalations are about now, not about when
            # the backup was made. The published entities are kept so the next sync removes the ones
            # the backup doesn't need.
            kept = {key: self.data.get(key) for key in RESTORE_KEEPS}
            self._photos_through_restore(devices)
            self.data = restored
            for key, value in kept.items():
                if value or key == "quiet":
                    self.data[key] = value
            self._load_removal()
            self._load_walk()
            self._load_goals()
            self._load_migration()
            self._load_net_change()
            self._load_picks()
            self.names = {}
            for record in self.data["devices"].values():
                if record["status"] == STATUS_ACTIVE and record["friendly_name"] and record["instance"]:
                    self.names.setdefault(record["instance"], {})[record["friendly_name"]] = record["ieee"]
            self._upgrade_rev += 1
            self._changed(structural=True)
        if isinstance(payload.get("metrics"), dict):
            with self.metrics.lock:
                self.metrics.adopt(payload["metrics"])
                self.metrics.dirty = True
            # The hourly signal sums behind the daily dip check were worked out from the old series.
            self._hours_at = None
        self._floorplan_restore_images(payload.get("floorplan_images"))
        self._push_stand_ins()
        self.picks_changed()
        self.save(force=True)
        self.metrics.save(force=True)
        return {"ok": True, "devices": len(self.data["devices"]), "events": len(self.data["events"])}

    # ------------------------------------------------------------ settings only (settings_file.py)

    def settings_export(self) -> dict:
        """Each device's limits, battery details, note, asset fields, critical mark, freezer or fridge mark and what
        is plugged in (only what is set), the spare stock, brand list, prices and numbered cells, the
        reliability goals, and what was picked from Home Assistant. No history."""
        devices: dict[str, dict] = {}
        with self.lock:
            for ieee, record in self.data["devices"].items():
                entry: dict[str, Any] = {}
                if record.get("limits"):
                    entry["limits"] = dict(record["limits"])
                info = record.get("battery_info") or {}
                if info.get("type") or info.get("quantity") or info.get("installed"):
                    entry["battery"] = {
                        "type": info.get("type") or "",
                        "quantity": info.get("quantity"),
                        "installed": info.get("installed") or "",
                    }
                if record.get("note"):
                    entry["note"] = record["note"]
                asset = {k: v for k, v in (record.get("asset") or {}).items() if k in ASSET_FIELDS and v}
                if asset:
                    entry["asset"] = asset
                if record.get("critical"):
                    entry["critical"] = True
                if record.get("cold_watch"):
                    entry["cold_watch"] = dict(record["cold_watch"])
                if record.get("appliance"):
                    entry["appliance"] = self.appliance_marks(record)
                if entry:
                    devices[ieee] = {"name": record.get("friendly_name") or "", **entry}
            battery = {
                "stock": dict(self.data.get("battery_stock") or {}),
                "brands": list(self.data.get("battery_brand_list") or []),
                "prices": dict(self.data.get("battery_prices") or {}),
            }
            if self.data.get("battery_brand_prices"):
                battery["brand_prices"] = {k: dict(v) for k, v in self.data["battery_brand_prices"].items()}
            goals = self.goals_export()
            cells = self.cells_export()
            if cells:
                battery["cells"] = cells
            picks = picked.export(self.data.get("picks") or [])
        return {"devices": devices, "battery": battery, "goals": goals, "picks": picks}

    def apply_settings_file(self, planned: dict, groups: set[str]) -> dict:
        """Write the device groups of a checked settings file (settings_file.plan) for the ticked
        groups only. A device in the file gets the file's values for those groups (a value it
        doesn't list is cleared); devices that aren't in the file are left alone."""
        counts = {"limits": 0, "battery": 0, "details": 0, "goals": 0}
        with self.lock:
            for ieee, entry in planned["devices"].items():
                record = self.data["devices"].get(ieee)
                if record is None:
                    continue
                if "limits" in groups:
                    if entry.get("limits"):
                        record["limits"] = dict(entry["limits"])
                    else:
                        record.pop("limits", None)
                    counts["limits"] += 1
                if "battery" in groups:
                    info = record.setdefault("battery_info", {})
                    given = entry.get("battery") or {"type": "", "quantity": None, "installed": ""}
                    info.update(given)
                    counts["battery"] += 1
                if "details" in groups:
                    details = entry.get("details") or {}
                    record["note"] = details.get("note") or ""
                    record["asset"] = dict(details.get("asset") or {})
                    if details.get("critical"):
                        record["critical"] = True
                    else:
                        record.pop("critical", None)
                    if details.get("cold_watch"):
                        record["cold_watch"] = dict(details["cold_watch"])
                    else:
                        record.pop("cold_watch", None)
                    self._put_appliance_marks(record, details.get("appliance") or {})
                    counts["details"] += 1
            if "battery" in groups:
                battery = planned.get("battery") or {}
                if "stock" in battery:
                    stock = self.data.setdefault("battery_stock", {})
                    for name, count in battery["stock"].items():
                        stock[self._stock_key(name) or name] = count
                if "brands" in battery:
                    self.data["battery_brand_list"] = _brand_list(
                        [*(self.data.get("battery_brand_list") or []), *battery["brands"]]
                    )
                if "prices" in battery:
                    prices = dict(self.data.get("battery_prices") or {})
                    for name, price in battery["prices"].items():
                        old = next((k for k in prices if k.casefold() == name.casefold()), None)
                        prices.pop(old, None)
                        prices[name] = price
                    self.data["battery_prices"] = dict(list(prices.items())[-MAX_BATTERY_TYPES:])
                for btype, brands in (battery.get("brand_prices") or {}).items():
                    for brand, price in brands.items():
                        self._put_brand_price(btype, brand, price)
                self._import_cells(battery.get("cells") or [])
            if "goals" in groups:
                counts["goals"] = self.import_goals(planned.get("goals") or [])
            self._changed(structural=True)
        if "picks" in groups:
            counts["picks"] = self.merge_picks(planned.get("picks") or [])
        self._health_changed()
        return counts
