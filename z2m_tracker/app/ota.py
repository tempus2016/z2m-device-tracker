"""Firmware (OTA) updates: one-at-a-time queue, optional overnight window and update history.

Zigbee2MQTT installs its devices' updates. Z-Wave nodes go through Home Assistant (zwave_control.py), only
with "Allow changes to Z-Wave" on, and never in the overnight window.
"""

from __future__ import annotations

import logging
import re
import threading
import time
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from typing import Any

from ota_rollout import RolloutMixin
from tracker import Tracker
from tracker_base import STATUS_ACTIVE, _display_name, _now, friendly_z2m_error
from zha_control import NOT_ALLOWED, ZHA
from zwave import NOT_ALLOWED as ZWAVE_NOT_ALLOWED
from zwave import ZWAVE_INSTANCE

_LOGGER = logging.getLogger("z2m_tracker")

MAX_HISTORY = 200
CHECK_TIMEOUT = 45
UPDATE_TIMEOUT = 3600
# A slow update (a battery device on a weak link) can run for hours. Past UPDATE_TIMEOUT the wait goes
# on in steps of this long while the progress Zigbee2MQTT reports keeps moving, up to UPDATE_LIMIT.
UPDATE_EXTEND = 600
UPDATE_LIMIT = 8 * 3600
GAP_SECONDS = 20
# How often a running update looks whether the user stopped it.
STOP_POLL = 5
STOPPED = "You stopped it"
AUTO_RETRIES = 1
WINDOW_RE = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)-([01]\d|2[0-3]):([0-5]\d)$")


def parse_window(text: str | None) -> tuple[int, int] | None:
    """'02:00-05:00' -> (120, 300) minutes after midnight, or None when off or invalid."""
    match = WINDOW_RE.match(str(text or "").replace(" ", ""))
    if not match:
        return None
    start = int(match.group(1)) * 60 + int(match.group(2))
    end = int(match.group(3)) * 60 + int(match.group(4))
    return None if start == end else (start, end)


def window_state(window: tuple[int, int] | None, now: datetime) -> tuple[bool, str | None, datetime | None]:
    """(open now, key of the current or last window, start of the next window)."""
    if window is None:
        return False, None, None
    start, end = window
    minute = now.hour * 60 + now.minute
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    if start < end:
        is_open = start <= minute < end
        key_day = midnight
    else:
        is_open = minute >= start or minute < end
        key_day = midnight - timedelta(days=1) if minute < end else midnight
    next_start = midnight + timedelta(minutes=start)
    if next_start <= now:
        next_start += timedelta(days=1)
    return is_open, key_day.date().isoformat() if is_open else None, next_start


def _version(value: Any) -> Any:
    return None if value in (None, -1, "") else value


# Where an update came from, in the firmware history of a device outside Zigbee2MQTT.
SOURCES = {ZHA: "ZHA", ZWAVE_INSTANCE: "Home Assistant"}


def _is_zha(record: dict) -> bool:
    return record.get("instance") == ZHA


class OtaManager(RolloutMixin):
    """Runs firmware updates one device at a time, through Zigbee2MQTT or, for ZHA and Z-Wave, Home Assistant."""

    def __init__(
        self,
        tracker: Tracker,
        options: dict,
        logbook: Callable[[str, str, str], None] | None = None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.tracker = tracker
        self.options = options
        self.logbook = logbook
        # zwave_control.ZwaveControl, set by main.py.
        self.zwave: Any = None
        # The clock of the staged rollouts (rollout.py), so a test can let two days pass.
        self.clock = clock
        # The ZhaDevices (zha_devices.py) that installs updates of ZHA devices, set by main.py.
        self.zha: Any = None
        self.started = clock()
        self.rollout_checked = 0.0
        self.lock = threading.RLock()
        self.queue: list[dict] = []
        self.current: dict | None = None
        self.status: dict[str, dict] = {}
        self.check: dict[str, Any] = {"running": False, "done": 0, "total": 0}
        self.window_done: dict[str, set[str]] = {}
        self.external: dict[str, dict] = {}
        self.last_finished = 0.0
        # Devices whose running update the user stopped, until its end is written down.
        self.stopped: set[str] = set()
        self.wake = threading.Event()

    # ----------------------------------------------------------------- helpers

    def _changed(self) -> None:
        with self.tracker.lock:
            self.tracker.revision += 1

    def min_battery(self) -> int:
        try:
            return max(0, min(100, int(self.options.get("ota_min_battery", 30))))
        except (TypeError, ValueError):
            return 30

    def window(self) -> tuple[int, int] | None:
        return parse_window(self.options.get("ota_window"))

    def _record(self, ieee: str) -> dict | None:
        return self.tracker.data["devices"].get(ieee)

    def _battery_block(self, record: dict) -> str | None:
        """Reason a battery device shouldn't update now, or None."""
        if not self.tracker.is_battery_device(record):
            return None
        level = record.get("battery")
        limit = self.min_battery()
        if isinstance(level, (int, float)) and level < limit:
            return f"Battery below {limit}%"
        if record.get("battery_low") is True:
            return "Battery is low"
        return None

    def _installs(self, record: dict) -> bool:
        """Is there a way to install this device's update from here?"""
        if record.get("instance") == ZWAVE_INSTANCE:
            return self.zwave is not None and self.zwave.allowed
        return record.get("instance") in self.tracker.mqtt_topics or self.tracker.zha_tools(record)

    def _alone(self, record: dict) -> str | None:
        """Why a Z-Wave node is only updated when the user picks it by itself, or None."""
        if record.get("instance") != ZWAVE_INSTANCE:
            return None
        if (self.tracker.zwave_links.get(record["ieee"]) or {}).get("guard"):
            return "It is a lock or an alarm"
        if record.get("critical"):
            return "It is marked critical"
        if (record.get("zwave") or {}).get("status") in ("asleep", "awake"):
            return "It sleeps, so you have to wake it up"
        return None

    def _zha_block(self, record: dict, confirmed: bool = False) -> str | None:
        """Why a ZHA device's update can't be installed from here, or None."""
        if not _is_zha(record):
            return None
        return self.zha.firmware_refusal(record, confirmed) if self.zha else NOT_ALLOWED

    def _blocked(self, record: dict | None, force: bool, confirmed: bool = False, older: bool = False) -> str | None:
        if record is None or record["status"] != STATUS_ACTIVE:
            return "Device is not active in Zigbee2MQTT"
        if record.get("instance") == ZWAVE_INSTANCE and not self._installs(record):
            return ZWAVE_NOT_ALLOWED
        if record.get("availability") == "offline":
            return "Device is offline"
        if older:
            if (record.get("update") or {}).get("older") is None:
                return "There is no older version to go back to"
            return None if force else self._battery_block(record)
        if (record.get("update") or {}).get("state") not in ("available", "scheduled"):
            return "No update available"
        reason = self._zha_block(record, confirmed)
        if reason or force:
            return reason
        return self.tracker.firmware_note_block(record) or self._alone(record) or self._battery_block(record)

    def _history(self) -> list[dict]:
        history = self.tracker.data.get("ota_history")
        if not isinstance(history, list):
            history = []
            self.tracker.data["ota_history"] = history
        return history

    def _failures(self) -> dict[str, dict]:
        """Failed updates in a row per device, kept in history.json: {ieee: {"count": n, "to": version}}."""
        failures = self.tracker.data.get("ota_failures")
        if not isinstance(failures, dict):
            failures = {}
            self.tracker.data["ota_failures"] = failures
        return failures

    def _fail_count(self, record: dict) -> int:
        """Failures in a row for the version on offer now. A newer version starts again at 0."""
        entry = self._failures().get(record["ieee"])
        if not isinstance(entry, dict):
            return 0
        if entry.get("to") != _version((record.get("update") or {}).get("latest_version")):
            return 0
        count = entry.get("count")
        return count if isinstance(count, int) else 0

    def _add_history(self, entry: dict) -> None:
        with self.tracker.lock:
            history = self._history()
            history.append(entry)
            del history[: max(0, len(history) - MAX_HISTORY)]
            self.tracker._changed(structural=True)
        if self.logbook:
            device_id = self.tracker.ha_device_ids.get(entry["ieee"])
            if device_id:
                minutes = max(1, round((entry.get("duration") or 0) / 60))
                if entry["result"] == "ok":
                    old = entry.get("from_build") or entry.get("from")
                    new = entry.get("to_build") or entry.get("to")
                    message = f"firmware updated from {old} to {new} in {minutes} min"
                elif entry["result"] == "stopped":
                    message = "firmware update stopped"
                else:
                    message = f"firmware update failed: {entry.get('error') or 'unknown error'}"
                try:
                    self.logbook(device_id, entry.get("name") or entry["ieee"], message)
                except Exception:  # noqa: BLE001 - the logbook is optional
                    _LOGGER.exception("Writing OTA result to the logbook failed")

    # ------------------------------------------------------------------ public

    def enqueue(self, ieees: list[str], force: bool = False, confirmed: bool = False, older: bool = False) -> dict:
        added, skipped = [], []
        with self.lock, self.tracker.lock:
            busy = {item["ieee"] for item in self.queue} | ({self.current["ieee"]} if self.current else set())
            for ieee in ieees:
                if ieee in busy:
                    if force:
                        for item in self.queue:
                            if item["ieee"] == ieee:
                                item["force"] = True
                                item["confirmed"] = item.get("confirmed") or confirmed
                    continue
                record = self._record(ieee)
                reason = self._blocked(record, force, confirmed, older)
                if reason:
                    self.status[ieee] = {"state": "skipped", "reason": reason, "at": _now()}
                    skipped.append({"ieee": ieee, "reason": reason})
                    continue
                item = {"ieee": ieee, "force": force, "confirmed": confirmed, "queued": _now()}
                self.queue.append({**item, "older": True} if older else item)
                self.status[ieee] = {"state": "queued", "at": _now()}
                added.append(ieee)
        self._changed()
        self.wake.set()
        return {"ok": True, "queued": added, "skipped": skipped}

    def enqueue_all(self, force: bool = False) -> dict:
        with self.tracker.lock:
            ieees = [
                r["ieee"]
                for r in self.tracker.data["devices"].values()
                if r["status"] == STATUS_ACTIVE
                and (r.get("update") or {}).get("state") == "available"
                and not self._zha_block(r)
            ]
            held = set(self._held_ieees())
        return {**self.enqueue([i for i in ieees if i not in held], force), "held": sorted(held)}

    def cancel(self, ieee: str) -> dict:
        with self.lock:
            before = len(self.queue)
            self.queue = [item for item in self.queue if item["ieee"] != ieee]
            removed = len(self.queue) != before
            if removed:
                self.status.pop(ieee, None)
                self._rollout_cancelled(ieee)
        self._changed()
        return {"ok": removed, "error": None if removed else "Not in the queue"}

    # ------------------------------------------ one device, through Zigbee2MQTT

    def _ask(self, ieee: str, path: str, states: tuple[str, ...] = (), timeout: float = 30) -> tuple[dict, dict]:
        """One firmware request for one Zigbee2MQTT device: ({"ok", "error"}, the answer's data).
        `states` are the update states it makes sense in."""
        with self.tracker.lock:
            record = self._record(ieee)
            if record is None or record["status"] != STATUS_ACTIVE:
                return {"ok": False, "error": "Device is not active in Zigbee2MQTT"}, {}
            topic = record["instance"]
            if topic not in self.tracker.mqtt_topics:
                return {"ok": False, "error": "This only works for Zigbee2MQTT devices"}, {}
            if states and (record.get("update") or {}).get("state") not in states:
                return {"ok": False, "error": "The update changed meanwhile. Look at it again."}, {}
        result = self.tracker.request(topic, f"device/ota_update/{path}", {"id": ieee}, timeout=timeout)
        if result and result.get("status") == "ok":
            return {"ok": True, "error": None}, result.get("data") or {}
        return {"ok": False, "error": friendly_z2m_error((result or {}).get("error") or "No response")}, {}

    def _event(self, ieee: str, kind: str, detail: str = "") -> None:
        with self.tracker.lock:
            record = self._record(ieee) or {}
            self.tracker._add_event(_now(), record.get("instance"), ieee, record.get("friendly_name"), kind, detail)
            self.tracker._changed(structural=True)

    def stop(self, ieee: str) -> dict:
        """Stop an update that is running, whoever started it."""
        with self.lock:
            self.stopped.add(ieee)
        answer = None
        try:
            answer, _ = self._ask(ieee, "update/abort", ("updating",))
        finally:
            if not (answer and answer["ok"]):
                with self.lock:
                    self.stopped.discard(ieee)
        if answer["ok"]:
            self._event(ieee, "firmware update stopped")
        return answer

    def schedule(self, ieee: str, force: bool = False) -> dict:
        """Leave the update ready: Zigbee2MQTT installs it when the device next asks for one."""
        with self.lock, self.tracker.lock:
            record = self._record(ieee)
            reason = self._battery_block(record) if record and not force else None
            if reason:
                return {"ok": False, "error": reason}
            if any(item["ieee"] == ieee for item in self.queue):
                return {"ok": False, "error": "Already queued"}
        answer, _ = self._ask(ieee, "schedule", ("available",))
        if answer["ok"]:
            with self.lock:
                self.status.pop(ieee, None)
            self._event(ieee, "firmware update waits for the device")
        return answer

    def unschedule(self, ieee: str) -> dict:
        answer, _ = self._ask(ieee, "unschedule", ("scheduled",))
        return answer

    def find_older(self, ieee: str) -> dict:
        """Ask whether there is an older version to go back to. The device has to answer."""
        answer, data = self._ask(ieee, "check/downgrade", ("idle", "available"), timeout=60)
        if not answer["ok"]:
            return answer
        with self.tracker.lock:
            update = (self._record(ieee) or {}).get("update") or {}
            older = update.get("older") if data.get("update_available") else None
            return {**answer, "older": older, "installed": update.get("installed_version")}

    def forget_older(self, ieee: str) -> None:
        """The user stays on this version. Zigbee2MQTT now offers the older one as its update, to everyone
        who listens, until it looks for a newer one again."""

        def run() -> None:
            try:
                self._ask(ieee, "check", timeout=CHECK_TIMEOUT)
            except Exception:  # noqa: BLE001 - MQTT went away: the next daily check puts it right
                _LOGGER.warning("Could not ask Zigbee2MQTT for the newest firmware of %s", ieee)

        threading.Thread(target=run, name="ota-newest", daemon=True).start()

    def check_all(self) -> dict:
        with self.lock:
            if self.check["running"]:
                return {"ok": False, "error": "A check is already running"}
            with self.tracker.lock:
                targets = [
                    (r["ieee"], r["instance"])
                    for r in self.tracker.data["devices"].values()
                    if r["status"] == STATUS_ACTIVE
                    and r.get("type") != "Coordinator"
                    and not _is_zha(r)
                    and isinstance(r.get("update"), dict)
                    and r.get("instance") != ZWAVE_INSTANCE  # Home Assistant checks those once a day
                    and r.get("availability") != "offline"
                ]
                # One request asks all of ZHA's devices.
                zha = len(self.tracker.zha_updates) if self.zha and self.zha.control.allowed else 0
            if not targets and not zha and self.tracker.zha_updates:
                return {"ok": False, "error": NOT_ALLOWED}
            total = len(targets) + zha
            self.check = {"running": True, "done": 0, "total": total, "started": _now(), "errors": 0}
        self._changed()

        def run() -> None:
            errors = 0
            for index, (ieee, base_topic) in enumerate(targets, 1):
                try:
                    result = self.tracker.request(
                        base_topic, "device/ota_update/check", {"id": ieee}, timeout=CHECK_TIMEOUT
                    )
                    if not result or result.get("status") != "ok":
                        errors += 1
                except Exception:  # noqa: BLE001 - keep checking the rest
                    errors += 1
                    _LOGGER.exception("OTA check failed for %s", ieee)
                with self.lock:
                    self.check["done"] = index
                    self.check["errors"] = errors
                self._changed()
            if zha:
                result = self.zha.check()
                if not result["ok"]:
                    errors += zha
                    _LOGGER.warning("Firmware check in ZHA: %s", result["error"])
            with self.lock:
                self.check["done"] = total
                self.check["errors"] = errors
                self.check["running"] = False
                self.check["finished"] = _now()
            with self.tracker.lock:
                self.tracker.data["ota_last_check"] = _now()
                self.tracker._changed(structural=True)
            _LOGGER.info("Firmware check finished: %d devices, %d without an answer", total, errors)

        threading.Thread(target=run, name="ota-check", daemon=True).start()
        return {"ok": True, "total": total}

    def snapshot(self) -> dict:
        now_local = datetime.now(self.tracker.local_tz)
        window = self.window()
        is_open, _, next_start = window_state(window, now_local)
        with self.lock, self.tracker.lock:
            status = {k: dict(v) for k, v in self.status.items()}
            for item in self.queue:
                status.setdefault(item["ieee"], {"state": "queued"})
            if self.current and self.current["ieee"] not in self.stopped:
                status[self.current["ieee"]] = {"state": "updating", "at": self.current["start"]}
            return {
                "queue": [item["ieee"] for item in self.queue],
                "current": self.current["ieee"] if self.current else None,
                "status": status,
                "check": dict(self.check),
                "last_check": self.tracker.data.get("ota_last_check"),
                "history": list(reversed(self._history()))[:50],
                "window": self.options.get("ota_window") or "",
                "window_valid": window is not None or not self.options.get("ota_window"),
                "window_open": is_open,
                "next_window": next_start.isoformat(timespec="minutes") if next_start else None,
                "min_battery": self.min_battery(),
                "auto_retries": AUTO_RETRIES,
                **self.rollout_snapshot(),
                "failures": {
                    r["ieee"]: count
                    for r in self.tracker.data["devices"].values()
                    if (r.get("update") or {}).get("state") == "available" and (count := self._fail_count(r))
                },
                "zha_blocked": {
                    r["ieee"]: reason
                    for r in self.tracker.data["devices"].values()
                    if r["status"] == STATUS_ACTIVE
                    and (r.get("update") or {}).get("state") == "available"
                    and (reason := self._zha_block(r))
                },
                "note_blocked": {
                    r["ieee"]: reason
                    for r in self.tracker.data["devices"].values()
                    if r["status"] == STATUS_ACTIVE
                    and (r.get("update") or {}).get("state") == "available"
                    and (reason := self.tracker.firmware_note_block(r))
                },
                "alone": {
                    r["ieee"]: reason
                    for r in self.tracker.data["devices"].values()
                    if r["status"] == STATUS_ACTIVE
                    and (r.get("update") or {}).get("state") == "available"
                    and (reason := self._alone(r))
                },
                "battery_blocked": {
                    r["ieee"]: reason
                    for r in self.tracker.data["devices"].values()
                    if r["status"] == STATUS_ACTIVE
                    and (r.get("update") or {}).get("state") == "available"
                    and (reason := self._battery_block(r))
                },
            }

    # ------------------------------------------------------------------ worker

    def _watch_external(self) -> None:
        """Record updates started outside the tracker (e.g. from the Zigbee2MQTT frontend)."""
        now = time.time()
        finished = []
        with self.lock, self.tracker.lock:
            ours = self.current["ieee"] if self.current else None
            for record in self.tracker.data["devices"].values():
                ieee = record["ieee"]
                update = record.get("update") or {}
                if update.get("state") == "updating" and ieee != ours:
                    self.external.setdefault(
                        ieee,
                        {
                            "start": now,
                            "from": _version(update.get("installed_version")),
                            "to": _version(update.get("latest_version")),
                        },
                    )
                elif ieee in self.external:
                    seen = self.external.pop(ieee)
                    if not update:  # changes to Z-Wave were turned off meanwhile: the end can't be seen
                        continue
                    installed = _version(update.get("installed_version"))
                    moved = installed is not None and installed != seen["from"]
                    ok = moved or (update.get("state") == "idle" and "older" not in update)
                    halted = not ok and ieee in self.stopped
                    self.stopped.discard(ieee)
                    if ok:
                        self._failures().pop(ieee, None)
                    finished.append(
                        {
                            "ieee": ieee,
                            "name": _display_name(record) or ieee,
                            "from": seen["from"],
                            "to": installed if ok and installed is not None else seen["to"],
                            "start": datetime.fromtimestamp(seen["start"], tz=timezone.utc).isoformat(
                                timespec="seconds"
                            ),
                            "duration": round(now - seen["start"]),
                            "result": "ok" if ok else "stopped" if halted else "failed",
                            "error": None if ok or halted else friendly_z2m_error("Update did not finish"),
                            "source": SOURCES.get(record.get("instance"), "Zigbee2MQTT"),
                        }
                    )
        for entry in finished:
            self._add_history(entry)

    def _next(self) -> dict | None:
        """Pick the next device to update, or None."""
        now_local = datetime.now(self.tracker.local_tz)
        is_open, key, _ = window_state(self.window(), now_local)
        with self.lock, self.tracker.lock:
            # A Z-Wave node that waits to wake up is on another radio: it holds up nothing.
            if any(
                (r.get("update") or {}).get("state") == "updating" and r.get("instance") != ZWAVE_INSTANCE
                for r in self.tracker.data["devices"].values()
            ):
                return None
            while self.queue:
                item = self.queue.pop(0)
                reason = self._blocked(
                    self._record(item["ieee"]), item["force"], item.get("confirmed", False), item.get("older", False)
                )
                if reason:
                    self.status[item["ieee"]] = {"state": "skipped", "reason": reason, "at": _now()}
                    self._rollout_finished(item["ieee"], False, reason)
                    continue
                return item
            if not is_open or key is None:
                return None
            done = self.window_done.setdefault(key, set())
            for stale in [k for k in self.window_done if k != key]:
                del self.window_done[stale]
            for record in sorted(self.tracker.data["devices"].values(), key=lambda r: r["ieee"]):
                ieee = record["ieee"]
                if record.get("instance") == ZWAVE_INSTANCE:
                    continue
                if ieee in done or (record.get("update") or {}).get("state") != "available":
                    continue
                # ZHA devices are only updated when the user asks for it, never by the overnight run.
                if _is_zha(record) or self._fail_count(record) > AUTO_RETRIES:
                    continue
                if self._held(record):
                    continue
                done.add(ieee)
                reason = self._blocked(record, False)
                if reason:
                    self.status[ieee] = {"state": "skipped", "reason": reason, "at": _now()}
                    continue
                return {"ieee": ieee, "force": False, "queued": _now(), "scheduled": True}
        return None

    def _run(self, item: dict) -> None:
        ieee, older = item["ieee"], item.get("older", False)
        with self.tracker.lock:
            record = self._record(ieee)
            if record is None:
                return
            base_topic, zha = record["instance"], _is_zha(record)
            name = _display_name(record) or ieee
            update = record.get("update") or {}
            from_v, to_v = _version(update.get("installed_version")), _version(update.get("latest_version"))
            if older:
                to_v = _version(update.get("older"))
            from_build = record.get("software_build_id")
            self.tracker._add_event(
                _now(), base_topic, ieee, record.get("friendly_name"), "firmware update started", ""
            )
            record["update"] = {**update, "state": "updating", "progress": 0}
            self.tracker._changed(structural=True)
        start = time.time()
        start_iso = _now()
        with self.lock:
            self.current = {"ieee": ieee, "start": start_iso}
            self.status[ieee] = {"state": "updating", "at": start_iso}
        _LOGGER.info("Firmware update started: %s (%s -> %s)", name, from_v, to_v)
        seen = {"progress": 0}

        def still_moving() -> float | None:
            if time.time() - start >= UPDATE_LIMIT:
                return None
            with self.tracker.lock:
                update = (self._record(ieee) or {}).get("update") or {}
            progress = update.get("progress")
            if update.get("state") != "updating" or progress == seen["progress"]:
                return None
            seen["progress"] = progress
            return UPDATE_EXTEND

        waited = {"until": start + UPDATE_TIMEOUT}

        def not_stopped() -> float | None:
            """still_moving, asked every few seconds, so a stopped update ends at once even when Zigbee2MQTT
            doesn't answer the request that started it."""
            if ieee in self.stopped:
                return None
            if time.time() >= waited["until"]:
                more = still_moving()
                if more is None:
                    return None
                waited["until"] = time.time() + more
            return STOP_POLL

        zwave = base_topic == ZWAVE_INSTANCE
        try:
            if zha:
                result = self.zha.install(ieee, UPDATE_TIMEOUT, still_moving, item.get("confirmed", False))
            elif zwave:
                result = self.zwave.install(ieee, still_moving)
            else:
                result = self.tracker.request(
                    base_topic,
                    "device/ota_update/update/downgrade" if older else "device/ota_update/update",
                    {"id": ieee},
                    timeout=STOP_POLL,
                    keep_waiting=not_stopped,
                )
        except Exception as err:  # noqa: BLE001 - report as a failed update
            result = {"status": "error", "error": str(err)}
        if result and result.get("status") == "waiting":
            # Home Assistant goes on with it by itself: _watch_external writes down how it ends.
            with self.lock:
                self.current = None
                self.status.pop(ieee, None)
                self.last_finished = time.time()
            self._changed()
            return
        ok = bool(result and result.get("status") == "ok")
        with self.lock:
            halted = ieee in self.stopped and not ok
            self.stopped.discard(ieee)
        error = None if ok else STOPPED if halted else (result or {}).get("error") or "No response"
        if error and zwave:  # Home Assistant's own words
            error = str(error)[:300]
        elif error and not zha and not halted:  # ZHA's own texts already say what to do
            error = friendly_z2m_error(error)
        builds: dict[str, Any] = {}
        with self.tracker.lock:
            record = self._record(ieee)
            if record is not None:
                data = (result or {}).get("data") or {}
                builds = {
                    side: (data.get(side) or {}).get("software_build_id") if isinstance(data.get(side), dict) else None
                    for side in ("from", "to")
                }
                failures = self._failures()
                if ok:
                    failures.pop(ieee, None)
                    # Gone back on purpose: this version isn't offered again by Update all or overnight.
                    record.pop("ota_left", None)
                    if older and from_v is not None:
                        record["ota_left"] = from_v
                elif not halted and not older:
                    # A manual update or Retry starts the count again; the overnight run adds to it.
                    count = self._fail_count(record) + 1 if item.get("scheduled") else 1
                    failures[ieee] = {"count": count, "to": to_v}
                if not ok:
                    if not halted:
                        self.tracker._add_event(
                            _now(), base_topic, ieee, record.get("friendly_name"), "firmware update failed", error
                        )
                    if (record.get("update") or {}).get("state") == "updating":
                        record["update"]["state"] = "idle" if older else "available"
                self.tracker._changed(structural=True)
        with self.lock:
            self.current = None
            self.external.pop(ieee, None)
            if ok or halted:
                self.status.pop(ieee, None)
            else:
                self.status[ieee] = {"state": "failed", "reason": error, "at": _now()}
            self.last_finished = time.time()
        self._rollout_finished(ieee, ok, error)
        _LOGGER.info("Firmware update %s: %s%s", "finished" if ok else "failed", name, "" if ok else f" ({error})")
        self._add_history(
            {
                "ieee": ieee,
                "name": name,
                "from": from_v,
                "to": to_v,
                "from_build": builds.get("from") or from_build,
                "to_build": builds.get("to"),
                "start": start_iso,
                "duration": round(time.time() - start),
                "result": "ok" if ok else "stopped" if halted else "failed",
                "error": None if halted else error,
                "source": "scheduled" if item.get("scheduled") else "manual",
            }
        )

    def loop(self, stop: threading.Event) -> None:
        while not stop.is_set():
            self.wake.wait(5)
            self.wake.clear()
            try:
                self._watch_external()
                self.rollout_tick()
                if time.time() - self.last_finished < GAP_SECONDS:
                    continue
                item = self._next()
                if item:
                    self._changed()
                    self._run(item)
            except Exception:  # noqa: BLE001 - keep the worker alive
                _LOGGER.exception("OTA worker step failed")

    def start(self, stop: threading.Event) -> None:
        threading.Thread(target=self.loop, args=(stop,), name="ota-worker", daemon=True).start()
