"""Settings that changed by themselves, putting them back, and copying them between devices (device_settings.py).

Part of Tracker (tracker.py): these methods use its lock, data and publish.
"""

from __future__ import annotations

import time
from time import monotonic, sleep
from typing import Any

import device_settings as engine
from storage import is_resting
from tracker_base import STATUS_ACTIVE, _age_seconds, _display_name, _loads, _now, setting_value
from tracker_commands import ANSWER_SECONDS, failures

MAX_TARGETS = 50
# Seconds between two devices, so a long list doesn't flood the mesh.
SEND_GAP = 0.15
# How long to wait for the devices to report the values just sent.
CONFIRM_SECONDS = 8.0


class SettingsMixin:
    # ------------------------------------------------------------ noticing

    def _watch_settings(self, record: dict, why: str) -> None:
        """Something happened that makes devices lose settings: list what changes for a while."""
        now = time.time()
        current = engine.window(record.get("settings_watch"), now)
        # Coming back on the network is part of pairing and of an update: the longer window stays.
        if why == "restarted" and current in ("rejoined", "firmware"):
            return
        if record.get("device_settings"):
            record["settings_watch"] = {"at": round(now), "why": why}

    def _note_setting_command(self, record: dict, rest: str, text: str) -> None:
        """A set command, from anyone: the values it asks for are wanted ones."""
        specs = self.setting_specs.get(record["ieee"])
        if not specs:
            return
        if "/set/" in rest:
            asked = {rest.rsplit("/set/", 1)[1]: text.strip()}
        else:
            asked = _loads(text) if text.strip()[:1] == "{" else None
        if not isinstance(asked, dict):
            return
        # <name>/l1/set with {"key": ...} sets key_l1.
        endpoint = rest.split("/set", 1)[0].rsplit("/", 1)[-1]
        for name, value in asked.items():
            for key in (name, f"{name}_{endpoint}"):
                if key in specs and setting_value(value):
                    self._settings_sent.setdefault(record["ieee"], {})[key] = (value, time.time())

    def _note_settings(self, record: dict, parsed: dict) -> bool:
        """Remember the settings in a state message, and list those that changed by themselves. True when the
        list changed."""
        ieee = record["ieee"]
        specs = self.setting_specs.get(ieee)
        if not specs:
            return False
        kept = record.get("device_settings")
        if not isinstance(kept, dict):
            kept = record["device_settings"] = {}
        # What changed while Shepherd was away can't be told from what someone changed then.
        first = ieee not in self._settings_heard
        self._settings_heard.add(ieee)
        now = time.time()
        sent = self._settings_sent.get(ieee) or {}
        drift = record.get("settings_drift") if isinstance(record.get("settings_drift"), dict) else {}
        before = dict(drift)
        alone: list[tuple[str, Any]] = []
        for key in specs:
            value = parsed.get(key)
            if key not in parsed or not setting_value(value) or kept.get(key) == value:
                continue
            known, old = key in kept, kept.get(key)
            kept[key] = value
            wanted = engine.explained(sent.get(key), value, now)
            if key in drift:
                # Back to what it was, or changed on purpose since.
                if wanted or drift[key]["was"] == value:
                    del drift[key]
            elif known and not wanted:
                alone.append((key, old))
        moves = record.get("settings_moves")
        alone = [(key, old) for key, old in alone if not engine.live(key, moves, now)]
        age = _age_seconds(record.get("first_seen"), now)
        if alone and not first and (age is None or age >= engine.NEW_DEVICE):
            why = engine.window(record.get("settings_watch"), now)
            if why is None and len(alone) >= engine.RESET_KEYS:
                why = "reset"
            for key, old in alone:
                if why:
                    drift[key] = {"was": old, "at": _now(), "why": why}
                else:
                    if not isinstance(moves, dict):
                        moves = record["settings_moves"] = {}
                    engine.moved(moves, key, now)
        if drift == before:
            return False
        self._set_drift(record, drift)
        return True

    @staticmethod
    def _set_drift(record: dict, drift: dict) -> None:
        if drift:
            record["settings_drift"] = drift
        else:
            record.pop("settings_drift", None)

    def settings_drift(self, record: dict) -> list[dict]:
        """The listed settings: {"key", "was", "now", "at", "why", "blocked"}. blocked says why it can't be put
        back from here (None: it can)."""
        drift = record.get("settings_drift")
        if not isinstance(drift, dict) or record.get("status") != STATUS_ACTIVE:
            return []
        ieee = record["ieee"]
        specs, kept = self.setting_specs.get(ieee) or {}, record.get("device_settings") or {}
        rows = []
        for key, entry in drift.items():
            if key not in specs or key not in kept:
                # The new firmware's definition has no such setting.
                continue
            reason = engine.blocked(key, self.setting_kinds.get(ieee))
            if reason is None and not engine.fitting({key: entry["was"]}, specs)[0]:
                reason = "gone"
            rows.append({"key": key, "now": kept[key], "blocked": reason, **entry})
        return rows

    # ------------------------------------------------------------ keeping, putting back, checking

    def _settings_target(self, ieee: Any) -> tuple[dict | None, str | None]:
        """The device's record, and why nothing can be sent to it. Caller holds the lock."""
        record = self.data["devices"].get(str(ieee or ""))
        if (
            record is None
            or record.get("status") != STATUS_ACTIVE
            or record.get("instance") not in self.mqtt_topics
            or is_resting(record)
        ):
            return record, "The device isn't in use in Zigbee2MQTT"
        if record.get("availability") == "offline":
            return record, "The device is offline"
        return record, None

    def keep_settings(self, ieee: str, keys: Any) -> dict:
        """The new values are fine: they become the ones to compare with."""
        with self.lock:
            record = self.data["devices"].get(ieee)
            drift = dict((record or {}).get("settings_drift") or {})
            wanted = [k for k in keys if isinstance(k, str) and k in drift] if isinstance(keys, list) else []
            if record is None or not wanted:
                return {"ok": False, "error": "Nothing to keep"}
            for key in wanted:
                del drift[key]
            self._set_drift(record, drift)
            self._changed(structural=True)
        self._health_changed()
        return {"ok": True, "kept": wanted}

    def restore_settings(self, ieee: str, keys: Any) -> dict:
        """Send the old values of the chosen listed settings."""
        with self.lock:
            record = self.data["devices"].get(ieee)
            rows = self.settings_drift(record) if record else []
            wanted = keys if isinstance(keys, list) else []
            values = {r["key"]: r["was"] for r in rows if r["key"] in wanted and r["blocked"] is None}
        if not values:
            return {"ok": False, "error": "Nothing to put back"}
        return self._send_settings([(ieee, values)])

    def check_settings(self, ieee: str) -> dict:
        """Ask the device for its settings (<name>/get). What differs from the remembered values is listed."""
        if not self.publish:
            return {"ok": False, "error": "MQTT is not connected"}
        with self.lock:
            record, reason = self._settings_target(ieee)
            keys = [k for k, spec in (self.setting_specs.get(ieee) or {}).items() if spec.get("get")]
            if reason or not keys:
                return {"ok": False, "error": reason or "This device can't be asked for its settings"}
            self._watch_settings(record, "check")
            base_topic, name = record["instance"], record["friendly_name"]
            sleepy = self.is_battery_device(record)
        ticket = self._command(base_topic, name, "get", dict.fromkeys(keys, ""))
        if ticket is None:
            return {"ok": True, "asked": len(keys), "sleepy": sleepy}
        ticket["event"].wait(ANSWER_SECONDS)
        self._command_over(ticket)
        # Zigbee2MQTT 2.15: "answered" says whether the device did, "failed" what it didn't give.
        failed = failures(ticket["result"], keys)
        answered = ticket["result"] is not None and len(failed) < len(keys)
        return {"ok": True, "asked": len(keys), "sleepy": sleepy, "answered": answered, "failed": failed}

    # ------------------------------------------------------------ copying

    def _copy_values(self, record: dict) -> tuple[dict, list[dict]]:
        """What this device can hand to others, and what it can't with the reason. Caller holds the lock."""
        ieee = record["ieee"]
        specs, kind = self.setting_specs.get(ieee) or {}, self.setting_kinds.get(ieee)
        values, left = {}, []
        for key, value in (record.get("device_settings") or {}).items():
            if key not in specs:
                continue
            reason = engine.blocked(key, kind, copying=True)
            if reason:
                left.append({"key": key, "why": reason})
            else:
                values[key] = value
        return values, left

    def _copy_refusal(self, source: dict, record: dict) -> str | None:
        """Why a device of the same model can't be given settings."""
        if record["ieee"] == source["ieee"] or not source.get("model"):
            return "Not another device of the same model"
        if (record.get("vendor"), record.get("model")) != (source.get("vendor"), source.get("model")):
            return "Not another device of the same model"
        if record.get("critical"):
            return "It is marked critical"
        if self.setting_kinds.get(record["ieee"]) == "lock":
            return "It is a lock"
        return self._settings_target(record["ieee"])[1]

    def copy_preview(self, ieee: str) -> dict | None:
        """The settings of a device, and the others of its model with their values of the same settings."""
        with self.lock:
            source = self.data["devices"].get(ieee)
            if source is None or source.get("instance") not in self.mqtt_topics:
                return None
            values, left = self._copy_values(source)
            targets = []
            for record in self.data["devices"].values():
                same = (record.get("vendor"), record.get("model")) == (source.get("vendor"), source.get("model"))
                if record["ieee"] == ieee or not same or record.get("status") != STATUS_ACTIVE:
                    continue
                if not source.get("model") or record.get("instance") not in self.mqtt_topics:
                    continue
                kept = record.get("device_settings") or {}
                fits = engine.fitting(values, self.setting_specs.get(record["ieee"]) or {})[0]
                targets.append(
                    {
                        "ieee": record["ieee"],
                        "name": _display_name(record) or record["ieee"],
                        "area": record.get("area"),
                        "sleepy": self.is_battery_device(record),
                        "refused": self._copy_refusal(source, record),
                        "values": {key: kept.get(key) for key in fits},
                    }
                )
            targets.sort(key=lambda r: r["name"].lower())
            return {"ieee": ieee, "settings": values, "left_out": left, "targets": targets}

    def copy_settings_to(self, ieee: str, keys: Any, targets: Any) -> dict:
        """Give the chosen settings of one device to others of the same model."""
        if not isinstance(targets, list) or not 1 <= len(targets) <= MAX_TARGETS:
            return {"ok": False, "error": f"Choose 1 to {MAX_TARGETS} devices"}
        with self.lock:
            source = self.data["devices"].get(ieee)
            values = self._copy_values(source)[0] if source else {}
            wanted = keys if isinstance(keys, list) else []
            chosen = {k: v for k, v in values.items() if k in wanted}
            if not chosen:
                return {"ok": False, "error": "Choose at least one setting"}
            jobs, refused = [], []
            for target in dict.fromkeys(str(x) for x in targets):
                record = self.data["devices"].get(target)
                reason = self._copy_refusal(source, record) if record else "Unknown device"
                if reason:
                    refused.append(_result(target, error=reason))
                    continue
                fits, left = engine.fitting(chosen, self.setting_specs.get(target) or {})
                jobs.append((target, fits, left))
        if not jobs:
            return {"ok": True, "results": refused}
        result = self._send_settings([(t, fits) for t, fits, _ in jobs])
        if result["ok"]:
            for row, (_, _, left) in zip(result["results"], jobs, strict=True):
                row["left_out"] = left
            result["results"] += refused
        return result

    # ------------------------------------------------------------ sending

    def _send_settings(self, jobs: list[tuple[str, dict]]) -> dict:
        """Send each device its values in one set command, then wait a few seconds for it to report them.

        One result per device: "same" (it had them already), "done" (it reported them) and "waiting" (sent, not
        reported yet: normal for a sleeping battery device), each a list of settings, "failed" ({setting: why},
        from Zigbee2MQTT 2.15) or "error"."""
        if not self.publish:
            return {"ok": False, "error": "MQTT is not connected"}
        if not self._settings_busy.acquire(blocking=False):
            return {"ok": False, "busy": True, "error": "A change is still running. Try again in a moment."}
        try:
            results: list[dict] = []
            tickets: dict[str, dict] = {}
            before: dict[str, dict] = {}
            for ieee, values in jobs:
                with self.lock:
                    record, reason = self._settings_target(ieee)
                    if reason:
                        results.append(_result(ieee, error=reason))
                        continue
                    kept = record.get("device_settings") or {}
                    todo = {k: v for k, v in values.items() if kept.get(k) != v}
                    before[ieee] = self._power_on_values(record)
                    row = _result(ieee, same=[k for k in values if k not in todo], waiting=list(todo))
                    row["sleepy"] = self.is_battery_device(record)
                    results.append(row)
                    base_topic, name = record["instance"], record["friendly_name"]
                    sent = self._settings_sent.setdefault(ieee, {})
                    sent.update({k: (v, time.time()) for k, v in todo.items()})
                if todo:
                    ticket = self._command(base_topic, name, "set", todo)
                    if ticket is not None:
                        tickets[ieee] = ticket
                    sleep(SEND_GAP)
            self._settings_wait(results, dict(jobs), tickets)
            for row in results:
                sent = {k: dict(jobs)[row["ieee"]][k] for k in row["done"] + row["waiting"]}
                self._note_settings_sent(row["ieee"], before.get(row["ieee"]) or {}, sent)
            return {"ok": True, "results": results}
        finally:
            for ticket in tickets.values():
                self._command_over(ticket)
            self._settings_busy.release()

    def _settings_wait(self, results: list[dict], wanted: dict[str, dict], tickets: dict[str, dict]) -> None:
        """Move each setting from "waiting" to "done" once the device reports its value, or to "failed" when
        Zigbee2MQTT says so. Its answer can take longer than a report: it tries a few times first."""
        start = monotonic()
        while True:
            with self.lock:
                for row in results:
                    kept = (self.data["devices"].get(row["ieee"]) or {}).get("device_settings") or {}
                    for key in [k for k in row["waiting"] if kept.get(k) == wanted[row["ieee"]][k]]:
                        row["waiting"].remove(key)
                        row["done"].append(key)
                    ticket = tickets.get(row["ieee"])
                    if ticket is not None and ticket["event"].is_set():
                        del tickets[row["ieee"]]
                        self._pending.pop(ticket["key"], None)
                        why = failures(ticket["result"], row["waiting"] + row["done"])
                        row["failed"] = {key: why[key] for key in row["waiting"] if key in why}
                        row["waiting"] = [key for key in row["waiting"] if key not in why]
                open_answers = any(row["waiting"] and row["ieee"] in tickets for row in results)
            limit = ANSWER_SECONDS if open_answers else CONFIRM_SECONDS
            if monotonic() - start >= limit or not any(row["waiting"] for row in results):
                return
            sleep(0.2)


def _result(ieee: str, **extra: Any) -> dict:
    return {"ieee": ieee, "done": [], "same": [], "waiting": [], "left_out": [], "failed": {}, "error": None, **extra}
