"""Per-device upkeep: notes, assets, maintenance tasks, warranty, rhythm and report settings, mutes and limits.

Part of Tracker (tracker.py): these methods use its lock, data and metrics.
"""

from __future__ import annotations

import json
import logging
import re
import time
from datetime import datetime, timezone
from typing import Any

import holiday
import sources
from alert_tuning import note_mute
from community import model_key, record_model
from health import (
    REPORT_EVERY_MAX,
    REPORT_EVERY_MIN,
    clean_limits,
    late_deadline,
    mutes_of,
)
from naming import kind_of
from reporting_profiles import CHOICES as PROFILE_CHOICES
from reporting_profiles import chosen_profile
from reporting_profiles import clean_defaults as clean_profile_defaults
from reporting_profiles import defaults as profile_defaults
from reporting_profiles import effective as effective_profile
from rhythm import limit_after
from tracker_base import (
    ASSET_FIELDS,
    MAX_TASKS,
    STATUS_ACTIVE,
    WARRANTY_AHEAD_DAYS,
    WARRANTY_ENDED_DAYS,
    _display_name,
    _iso_date,
    _now,
    clean_task,
    task_due,
    warranty_end,
)

_LOGGER = logging.getLogger("z2m_tracker")

# Learned, steady devices of one model that together can set a limit for a new one.
MODEL_PEERS = 2


class UpkeepMixin:
    """Per-device upkeep: notes, assets, maintenance tasks, warranty, rhythm and report settings, mutes and limits."""

    def set_note(self, ieee: str, note: str) -> bool:
        with self.lock:
            record = self.data["devices"].get(ieee)
            if record is None:
                return False
            record["note"] = note
            self._changed(structural=True)
            return True

    def set_asset(self, ieee: str, asset: dict) -> bool:
        with self.lock:
            record = self.data["devices"].get(ieee)
            if record is None:
                return False
            clean = {field: str(asset.get(field) or "").strip()[:200] for field in ASSET_FIELDS}
            record["asset"] = {k: v for k, v in clean.items() if v}
            self._changed(structural=True)
        # The warranty date drives the warranty_ending check.
        self._health_changed()
        return True

    # ------------------------------------------------------------ maintenance

    def set_maintenance_task(self, ieee: str, raw: Any) -> dict:
        """Add a task, or change the one with the same id. Keeps its added date and, unless given, its last done date."""
        with self.lock:
            record = self.data["devices"].get(ieee)
            if record is None:
                return {"ok": False, "error": "Unknown device"}
            tasks = record.setdefault("maintenance", [])
            raw = dict(raw) if isinstance(raw, dict) else raw
            current = next((x for x in tasks if isinstance(raw, dict) and x["id"] == raw.get("id")), None)
            if current is not None:
                raw = {
                    "last_done": current["last_done"],
                    "safety": current.get("safety"),
                    **raw,
                    "created": current["created"],
                }
            elif isinstance(raw, dict):
                raw.pop("created", None)
                raw.pop("id", None)
            task, error = clean_task(raw, self._today())
            if task is None:
                return {"ok": False, "error": error}
            if current is not None:
                tasks[tasks.index(current)] = task
            elif len(tasks) >= MAX_TASKS:
                return {"ok": False, "error": f"A device can have at most {MAX_TASKS} tasks"}
            else:
                tasks.append(task)
            self._changed(structural=True)
        self._health_changed()
        return {"ok": True, "task": task}

    def remove_maintenance_task(self, ieee: str, task_id: str) -> bool:
        with self.lock:
            tasks = (self.data["devices"].get(ieee) or {}).get("maintenance") or []
            found = next((x for x in tasks if x["id"] == task_id), None)
            if found is None:
                return False
            tasks.remove(found)
            self._changed(structural=True)
        self._health_changed()
        return True

    def maintenance_done(self, ieee: str, task_id: str, day: Any = None) -> dict:
        """Mark a task done (today unless `day` is given) and log it on the device's history."""
        today = self._today()
        when = today if day in (None, "") else _iso_date(day)
        if when is None:
            return {"ok": False, "error": "Date must look like 2026-01-31"}
        if when > today:
            return {"ok": False, "error": "The date can't be in the future"}
        with self.lock:
            record = self.data["devices"].get(ieee)
            task = next((x for x in (record or {}).get("maintenance") or [] if x["id"] == task_id), None)
            if record is None or task is None:
                return {"ok": False, "error": "Unknown device or task"}
            task["last_done"] = when.isoformat()
            self._add_event(
                _now(),
                record.get("instance") or "unknown",
                ieee,
                _display_name(record),
                "maintenance done",
                task["title"] if when == today else f"{task['title']} ({when.isoformat()})",
            )
            self._changed(structural=True)
            task = dict(task)
        self._health_changed()
        return {"ok": True, "task": task, "due": task_due(task).isoformat()}

    def maintenance_list(self) -> list[dict]:
        """Every task on an active device with its next due date and days until then (negative when overdue)."""
        today = self._today()
        out = []
        with self.lock:
            for record in self.data["devices"].values():
                if record["status"] != STATUS_ACTIVE or self.is_frozen(record):
                    continue
                for task in record.get("maintenance") or []:
                    due = task_due(task)
                    out.append(
                        {
                            **task,
                            "ieee": record["ieee"],
                            "name": _display_name(record) or record["ieee"],
                            "due": due.isoformat(),
                            "days": (due - today).days,
                        }
                    )
        return sorted(out, key=lambda x: (x["due"], x["name"].lower(), x["title"].lower()))

    def holiday_check(self, leave: Any, back: Any) -> dict:
        """What is likely to fail between two dates (holiday.py). The dates are used and forgotten: never
        stored, logged or sent anywhere."""
        when, error = holiday.trip(leave, back, self._today())
        if when is None:
            return {"ok": False, "error": error}
        page = json.loads(self.snapshot_json())
        with self.lock:
            fresh = [r["ieee"] for r in self.data["devices"].values() if self._replaced_since_reading(r)]
            options = dict(self.options)
        return {"ok": True, **holiday.build(page, *when, time.time(), options, fresh, sources.protocol_of)}

    def warranty_list(self) -> list[dict]:
        """Active devices whose warranty ends in the next WARRANTY_AHEAD_DAYS or ended in the last
        WARRANTY_ENDED_DAYS: soonest first, then the ended ones, most recent first."""
        today = self._today()
        out = []
        with self.lock:
            for record in self.data["devices"].values():
                if record["status"] != STATUS_ACTIVE or record.get("type") == "Coordinator" or self.is_frozen(record):
                    continue
                ends = warranty_end(record)
                if ends is None:
                    continue
                days = (ends - today).days
                if not -WARRANTY_ENDED_DAYS <= days <= WARRANTY_AHEAD_DAYS:
                    continue
                asset = record.get("asset") or {}
                out.append(
                    {
                        "ieee": record["ieee"],
                        "name": _display_name(record) or record["ieee"],
                        "until": ends.isoformat(),
                        "days": days,
                        "purchase_date": asset.get("purchase_date") or "",
                    }
                )
        return sorted(out, key=lambda x: (x["days"] < 0, abs(x["days"]), x["name"].lower()))

    def _rhythm(self, record: dict, now: float | None = None) -> dict:
        """Metrics.rhythm for a device record, with its last_seen (ISO) as the time of week."""
        try:
            seen = datetime.fromisoformat(record["last_seen"]).timestamp()
        except (KeyError, TypeError, ValueError):
            seen = None
        return self.metrics.rhythm(record["ieee"], now, seen)

    def _uses_rhythm(self, record: dict) -> bool:
        """Whether the learned limit can matter: learning on, and the device on Auto or its type's default."""
        return bool(self.options.get("learn_rhythm", True)) and chosen_profile(record) in (None, "auto")

    def report_profile(self, record: dict, summary: dict, now: float | None = None, info: dict | None = None) -> dict:
        """The device's reporting profile and silent limit (see reporting_profiles). info: the device's
        _rhythm() when already worked out; without it, it is worked out only where it can matter."""
        if info is None and self._uses_rhythm(record):
            info = self._rhythm(record, now)
        floor, peers = None, (None, None)
        if info and not info.get("excused") and self._uses_rhythm(record):
            if info["learned"]:
                if info.get("steady") is False and self.options.get("late_from_history", True):
                    floor = limit_after(info["longest"])
            elif self.options.get("learn_from_model", True):
                peers = self._model_silence(record, now)
        return effective_profile(
            record,
            kind_of(record),
            summary,
            self.data.get("report_profile_defaults"),
            learned=info["limit"] if info else None,
            learn=bool(self.options.get("learn_rhythm", True)),
            excused=bool(info and info.get("excused")),
            floor=floor,
            peer=peers[0],
            peer_sure=peers[1],
        )

    def _same_model(self, record: dict, now: float) -> list[dict]:
        """The other devices in use of this device's model. The index is rebuilt at most once a minute."""
        stamp = (int(now // 60), len(self.data["devices"]))
        if self._model_index is None or self._model_index[0] != stamp:
            index: dict[str, list[str]] = {}
            for ieee, other in self.data["devices"].items():
                model = record_model(other)
                if model and other.get("status") == STATUS_ACTIVE and other.get("type") != "Coordinator":
                    index.setdefault(model_key(*model), []).append(ieee)
            self._model_index = (stamp, index)
        model = record_model(record)
        found = self._model_index[1].get(model_key(*model), []) if model else []
        devices = self.data["devices"]
        return [devices[ieee] for ieee in found if ieee != record["ieee"] and ieee in devices]

    def _model_silence(self, record: dict, now: float | None = None) -> tuple[int | None, int | None]:
        """How long the learned devices of the same model may be silent: (the longest of all of them, the
        longest of the steady ones when there are at least MODEL_PEERS of those)."""
        now = now or time.time()
        with self.lock:
            every, steady = [], []
            for other in self._same_model(record, now):
                info = self._rhythm(other, now)
                if not info["learned"]:
                    continue
                limit = info["limit"] if info["steady"] else limit_after(info["longest"])
                if limit:
                    every.append(limit)
                    if info["steady"]:
                        steady.append(limit)
        return max(every, default=None), max(steady) if len(steady) >= MODEL_PEERS else None

    def _listening_since(self, record: dict) -> float:
        """When the app could last start hearing this device: its own start, the last MQTT reconnect or the
        last time the device's network came back online, whichever is latest."""
        return max(self.started, self._mqtt_back, self._bridge_back.get(record.get("instance"), 0.0))

    def mqtt_connected(self) -> None:
        """MQTT is (re)connected: silences are counted from now, not from before the drop."""
        self._mqtt_back = time.time()
        if self._mqtt_gone:
            with self.lock:
                self._note_listening(self._mqtt_back)
            self.stand_in_gap(self._mqtt_back - self._mqtt_gone)
            self._mqtt_gone = 0.0

    def mqtt_lost(self) -> None:
        """MQTT dropped: whatever devices send now is not heard, so no rhythm gap spans it."""
        self.metrics.deaf()
        with self.lock:
            self._motion_unheard()
        self._mqtt_gone = time.time()

    def set_report_profile(self, ieee: str, profile: Any, seconds: Any = None) -> dict:
        """Pick a device's reporting profile. "default" goes back to its type's default; "custom" keeps
        its own interval (seconds, or the one it has)."""
        with self.lock:
            record = self.data["devices"].get(ieee)
            if record is None:
                return {"ok": False, "error": "unknown device"}
            if profile not in (*PROFILE_CHOICES, "default"):
                return {"ok": False, "error": "unknown profile"}
            if profile == "custom":
                seconds = seconds if seconds is not None else record.get("report_every")
                if isinstance(seconds, bool) or not isinstance(seconds, (int, float)):
                    return {"ok": False, "error": "seconds must be a number"}
                if not REPORT_EVERY_MIN <= seconds <= REPORT_EVERY_MAX:
                    return {"ok": False, "error": f"seconds must be {REPORT_EVERY_MIN} to {REPORT_EVERY_MAX}"}
                record["report_every"] = int(seconds)
            if profile == "default":
                record.pop("report_profile", None)
                record.pop("report_every", None)
            else:
                record["report_profile"] = profile
            self._changed(structural=True)
        self._health_changed()
        return {"ok": True}

    def rhythm_normal(self, ieee: str) -> dict:
        """ "Normal for this device": the silence the device is in now raises no Stopped reporting from the
        learned limit until it reports again, and is then learned (Metrics.teach)."""
        with self.lock:
            record = self.data["devices"].get(ieee)
            if record is None:
                return {"ok": False, "error": "unknown device"}
            try:
                seen = datetime.fromisoformat(record["last_seen"]).timestamp()
            except (KeyError, TypeError, ValueError):
                return {"ok": False, "error": "no last message to learn from"}
            if time.time() - seen <= 0 or not self.metrics.teach(ieee, seen):
                return {"ok": False, "error": "no silence to learn from"}
            self._changed(structural=True)
        self._health_changed()
        return {"ok": True}

    def rhythm_forget(self, ieee: str) -> dict:
        """Clear everything learned about a device's rhythm."""
        with self.lock:
            if ieee not in self.data["devices"]:
                return {"ok": False, "error": "unknown device"}
            self.metrics.forget_rhythm(ieee)
            self._changed(structural=True)
        self._health_changed()
        return {"ok": True}

    def set_report_defaults(self, changes: Any) -> dict:
        """Change the default profile of one or more device types: {group: profile}."""
        try:
            clean = clean_profile_defaults(changes)
        except ValueError as err:
            return {"ok": False, "error": str(err)}
        with self.lock:
            stored = dict(self.data.get("report_profile_defaults") or {})
            stored.update(clean)
            self.data["report_profile_defaults"] = stored
            self._changed(structural=True)
        self._health_changed()
        return {"ok": True, "defaults": profile_defaults(stored)}

    def set_report_every(self, ieee: str, seconds: int | None) -> bool:
        """Per-device "should report at least every" interval in seconds; None or 0 turns it off."""
        return not self.set_report_every_many([{"ieee": ieee, "seconds": seconds}])["errors"]

    def set_report_every_many(self, items: list) -> dict:
        """Set or clear the report interval for several devices, with one health run at the end.

        Each item is {"ieee", "seconds"}; seconds None or 0 turns it off. Valid items are applied,
        invalid ones are listed in "errors" as {"ieee", "error"}.
        """
        applied = 0
        errors: list[dict] = []
        with self.lock:
            for item in items:
                item = item if isinstance(item, dict) else {}
                ieee, seconds = str(item.get("ieee") or ""), item.get("seconds")
                record = self.data["devices"].get(ieee)
                if record is None:
                    errors.append({"ieee": ieee, "error": "unknown device"})
                elif seconds is not None and (isinstance(seconds, bool) or not isinstance(seconds, (int, float))):
                    errors.append({"ieee": ieee, "error": "seconds must be a number"})
                elif seconds and not REPORT_EVERY_MIN <= seconds <= REPORT_EVERY_MAX:
                    errors.append({"ieee": ieee, "error": f"seconds must be {REPORT_EVERY_MIN} to {REPORT_EVERY_MAX}"})
                else:
                    # Setting an interval makes it the device's Custom profile; turning it off turns the check off,
                    # rather than falling back to the type default.
                    if seconds:
                        record["report_every"] = int(seconds)
                        record["report_profile"] = "custom"
                    else:
                        record.pop("report_every", None)
                        record["report_profile"] = "off"
                    applied += 1
            if applied:
                self._changed(structural=True)
        if applied:
            self._health_changed()
        return {"ok": not errors, "applied": applied, "errors": errors}

    def late_due(self, now: float) -> bool:
        """True once for each device that passes its report interval, so health runs then, not up to 60 s later."""
        due = False
        with self.lock:
            for ieee, record in self.data["devices"].items():
                deadline = late_deadline(record, self._listening_since(record), self._report_limits.get(ieee))
                if deadline is not None and now >= deadline and self._late_checked.get(ieee) != deadline:
                    self._late_checked[ieee] = deadline
                    due = True
        return due

    def set_muted(self, ieee: str, kind: str, muted: bool, days: float | None = None) -> bool:
        with self.lock:
            record = self.data["devices"].get(ieee)
            if record is None or not re.fullmatch(r"[a-z_]{2,30}", kind):
                return False
            current = mutes_of(record)
            if muted:
                until = None
                if days:
                    until = datetime.fromtimestamp(time.time() + float(days) * 86400, tz=timezone.utc).isoformat(
                        timespec="seconds"
                    )
                current[kind] = until
            else:
                current.pop(kind, None)
            record["muted"] = current
            self.data["mute_log"] = note_mute(self.data.get("mute_log"), ieee, kind, muted, time.time())
            self._changed(structural=True)
        self._health_changed()
        return True

    def set_limits(self, ieee: str, changes: dict) -> dict:
        """Set or clear the device's own battery, frozen, weak signal and end device limits. Only keys in `changes` are touched."""
        with self.lock:
            record = self.data["devices"].get(ieee)
            if record is None:
                return {"ok": False, "error": "Unknown device"}
            limits, error = clean_limits(record.get("limits") or {}, changes)
            if error:
                return {"ok": False, "error": error}
            if limits:
                record["limits"] = limits
            else:
                record.pop("limits", None)
            self._changed(structural=True)
        self._health_changed()
        return {"ok": True, "limits": limits}
