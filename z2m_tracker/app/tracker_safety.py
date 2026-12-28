"""Safety tests of smoke, gas, CO and leak sensors: the running test, the log and the reminders.

Part of Tracker (tracker.py): these methods use its lock and data. See safety_tests.py for the rules.
Nothing here publishes a message or touches an alert: a test only listens.
"""

from __future__ import annotations

import time
from datetime import datetime, timezone
from typing import Any

import safety_tests
from storage import is_resting
from tracker_base import MAX_TASKS, STATUS_ACTIVE, _display_name, _now, clean_task, task_due

WINDOW = "safety_test"


def _iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, tz=timezone.utc).isoformat(timespec="seconds")


def _ts(iso: str) -> float:
    return datetime.fromisoformat(iso).timestamp()


class SafetyMixin:
    def _safety_signals(self, record: dict | None) -> dict[str, dict]:
        """The device's alarm readings when it can be tested: an active Zigbee2MQTT device in use."""
        if (
            record is None
            or record.get("status") != STATUS_ACTIVE
            or record.get("instance") not in self.mqtt_topics
            or self.is_frozen(record)
            or is_resting(record)
        ):
            return {}
        return self.safety_signals.get(record["ieee"]) or {}

    def _safety_task(self, record: dict) -> dict | None:
        return next((x for x in record.get("maintenance") or [] if x.get("safety")), None)

    def _note_safety(self, record: dict, parsed: dict, live: bool) -> bool:
        """Follow the alarm readings of a state message; `live` when the device sent it just now. Ticks the
        device off when a test is running and one of them turned on. True when something stored changed."""
        found = self.safety_signals.get(record["ieee"])
        if not found:
            return False
        kept = record.get("safety_on")
        known = dict(kept) if isinstance(kept, dict) else {}
        turned = safety_tests.observe(known, found, parsed)
        changed = known != kept
        if changed:
            record["safety_on"] = known
        window = self.data.get(WINDOW)
        now = time.time()
        if not turned or not live or not window or record["ieee"] not in window["devices"]:
            return changed
        if window["devices"][record["ieee"]] or not _ts(window["started"]) <= now <= _ts(window["ends"]):
            return changed
        window["devices"][record["ieee"]] = _now()
        self._safety_log(record, safety_tests.OK, found[turned[0]]["kind"])
        task = self._safety_task(record)
        if task:
            task["last_done"] = self._today().isoformat()
            self._add_event(
                _now(),
                record.get("instance") or "unknown",
                record["ieee"],
                _display_name(record),
                "maintenance done",
                task["title"],
            )
            # The overdue check: run with the next pass, not while this message is handled.
            self._health_pending = True
        if all(window["devices"].values()):
            self.data.pop(WINDOW, None)
        return True

    def _safety_log(self, record: dict, result: str, kind: str | None = None) -> None:
        log = record.setdefault("safety_log", [])
        log.append({"at": _now(), "result": result, "kind": kind})
        del log[: -safety_tests.MAX_LOG]

    def start_safety_test(self, ieees: Any, minutes: Any = None) -> dict:
        """Listen for the chosen devices' signals for some minutes. One test at a time."""
        minutes = safety_tests.MINUTES if minutes is None else minutes
        if (
            isinstance(minutes, bool)
            or not isinstance(minutes, int)
            or not safety_tests.MIN_MINUTES <= minutes <= safety_tests.MAX_MINUTES
        ):
            return {
                "ok": False,
                "error": f"A test lasts {safety_tests.MIN_MINUTES} to {safety_tests.MAX_MINUTES} minutes",
            }
        if (
            not isinstance(ieees, list)
            or not 0 < len(ieees) <= safety_tests.MAX_DEVICES
            or not all(isinstance(i, str) for i in ieees)
        ):
            return {"ok": False, "error": f"Choose 1 to {safety_tests.MAX_DEVICES} devices"}
        now = time.time()
        self.end_safety_test(now)
        with self.lock:
            if self.data.get(WINDOW):
                return {"ok": False, "busy": True, "error": "A test is running already"}
            chosen: dict[str, None] = {}
            for ieee in ieees:
                record = self.data["devices"].get(ieee)
                if not self._safety_signals(record):
                    return {"ok": False, "error": "This device can't be tested here"}
                if any((record.get("safety_on") or {}).values()):
                    # Never mistaken for a test: it may be a real one, and it can't turn on while it is on.
                    return {
                        "ok": False,
                        "alarm": True,
                        "error": f"{_display_name(record) or ieee} reports an alarm right now. Check it first.",
                    }
                chosen[ieee] = None
            self.data[WINDOW] = {
                "started": _iso(now),
                "ends": _iso(now + minutes * 60),
                "cut": False,
                "devices": chosen,
            }
            self._changed(structural=True)
            ends = self.data[WINDOW]["ends"]
        # On disk at once, so a restart in the middle carries on with it.
        self.save()
        return {"ok": True, "ends": ends}

    def stop_safety_test(self) -> dict:
        """Stop early. Devices not heard yet get no result: nobody waited for them."""
        with self.lock:
            if not self.data.pop(WINDOW, None):
                return {"ok": False, "error": "No test is running"}
            self._changed(structural=True)
        return {"ok": True}

    def end_safety_test(self, now: float) -> bool:
        """Log "no signal" for the devices not heard when the time is up. Their task stays due."""
        with self.lock:
            window = self.data.get(WINDOW)
            if not window or now <= _ts(window["ends"]):
                return False
            self.data.pop(WINDOW)
            result = safety_tests.CUT if window["cut"] else safety_tests.NONE
            for ieee, heard in window["devices"].items():
                record = self.data["devices"].get(ieee)
                if record is not None and not heard:
                    self._safety_log(record, result)
            self._changed(structural=True)
        return True

    def _load_safety_test(self) -> None:
        """After a start: carry on with a stored test. What was sent while the app was down is lost, so a
        device not heard by the end isn't called silent."""
        window = safety_tests.clean_window(self.data.pop(WINDOW, None))
        if window:
            self.data[WINDOW] = {**window, "cut": True}
            self.dirty = True

    def set_safety_reminder(self, ieees: Any, title: Any, days: Any) -> dict:
        """A recurring test task (a normal maintenance task) for each chosen device, or a new interval for
        the one it has. A task with the same title becomes the test task."""
        if not isinstance(ieees, list) or not 0 < len(ieees) <= safety_tests.MAX_DEVICES:
            return {"ok": False, "error": f"Choose 1 to {safety_tests.MAX_DEVICES} devices"}
        today = self._today()
        fresh, error = clean_task({"title": title, "every": days, "unit": "days", "safety": True}, today)
        if fresh is None:
            return {"ok": False, "error": error}
        done, full = 0, []
        with self.lock:
            for ieee in dict.fromkeys(i for i in ieees if isinstance(i, str)):
                record = self.data["devices"].get(ieee)
                if record is None or not self._safety_signals(record):
                    continue
                tasks = record.setdefault("maintenance", [])
                mine = self._safety_task(record) or next((x for x in tasks if x["title"] == fresh["title"]), None)
                if mine:
                    mine.update(every=fresh["every"], unit="days", safety=True)
                elif len(tasks) >= MAX_TASKS:
                    full.append(_display_name(record) or ieee)
                    continue
                else:
                    task, _ = clean_task({**fresh, "id": None}, today)
                    tasks.append(task)
                done += 1
            if done:
                self._changed(structural=True)
        if done:
            self._health_changed()
        if not done:
            error = f"A device can have at most {MAX_TASKS} tasks" if full else "None of these can be tested here"
            return {"ok": False, "error": error}
        return {"ok": True, "set": done, "full": full}

    def safety_view(self) -> dict | None:
        """The card on Upkeep > Maintenance. None without a smoke, gas, CO or leak sensor."""
        today = self._today()
        rows = []
        with self.lock:
            for record in self.data["devices"].values():
                found = self._safety_signals(record)
                if not found:
                    continue
                task, log = self._safety_task(record), record.get("safety_log") or []
                due = task_due(task) if task else None
                rows.append(
                    {
                        "ieee": record["ieee"],
                        "kinds": sorted({s["kind"] for s in found.values()} - {safety_tests.TEST}),
                        "alarm": any((record.get("safety_on") or {}).values()),
                        "every": {"n": task["every"], "unit": task["unit"]} if task else None,
                        "due": due.isoformat() if due else None,
                        "days": (due - today).days if due else None,
                        "log": log[::-1],
                    }
                )
            window = self.data.get(WINDOW)
            running = {**window, "devices": dict(window["devices"])} if window else None
        return {"devices": rows, "running": running} if rows else None
