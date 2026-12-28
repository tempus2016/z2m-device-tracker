"""Staged firmware rollouts for the update queue: gathers the facts for rollout.py and acts on the answer.

RolloutMixin is part of OtaManager (ota.py). The rollouts live in the history file (`ota_rollouts`). The rest
of a model is only ever queued by rollout_rest(), which the page calls when the user presses the button.
"""

from __future__ import annotations

import logging
import threading
from typing import Any

import rollout
from storage import is_resting
from tracker_base import STATUS_ACTIVE, _display_name

_LOGGER = logging.getLogger("z2m_tracker")

# How often a rollout is looked at. The worker loop runs every few seconds.
TICK_SECONDS = 60


class RolloutMixin:
    """What OtaManager needs for staged rollouts. Uses its tracker, lock, queue, current and clock."""

    tracker: Any
    lock: threading.RLock
    queue: list[dict]
    current: dict | None
    clock: rollout.Clock

    def _rollouts(self) -> dict[str, dict]:
        found = self.tracker.data.get("ota_rollouts")
        if not isinstance(found, dict):
            found = {}
            self.tracker.data["ota_rollouts"] = found
        return found

    def _model_offers(self) -> dict[str, list[dict]]:
        """Active devices with an update waiting that can be installed from here, by rollout key."""
        return rollout.offers(
            [
                r
                for r in self.tracker.data["devices"].values()
                if r["status"] == STATUS_ACTIVE
                and (r.get("instance") in self.tracker.mqtt_topics or self.tracker.zha_tools(r))
            ]
        )

    def _held(self, record: dict | None) -> bool:
        """True while the update a device has waiting is being tried on another device first."""
        if record is None:
            return False
        entry = self._rollouts().get(rollout.offer_key(record) or "")
        return bool(entry) and entry["state"] in rollout.HOLDS

    def _held_ieees(self) -> list[str]:
        return [
            r["ieee"] for r in self.tracker.data["devices"].values() if r["status"] == STATUS_ACTIVE and self._held(r)
        ]

    def _choices(self, records: list[dict]) -> list[dict]:
        """The devices of one model that can go first, the suggested one first."""
        relays: dict[str, int] = {}
        for other in self.tracker.data["devices"].values():
            parent = ((other.get("routing") or {}).get("parent") or {}).get("ieee")
            if parent and other["status"] == STATUS_ACTIVE:
                relays[parent] = relays.get(parent, 0) + 1
        choices = []
        for record in records:
            if is_resting(record) or self._blocked(record, False):
                continue
            summary = self.tracker.metrics.summary(record["ieee"], self.clock(), max_age=600)
            lqi = summary.get("lqi_24h")
            choices.append(
                {
                    "ieee": record["ieee"],
                    "name": _display_name(record) or record["ieee"],
                    "critical": bool(record.get("critical")),
                    "relays": relays.get(record["ieee"], 0),
                    "mains": not self.tracker.is_battery_device(record),
                    "battery": record.get("battery"),
                    "lqi": round(lqi if isinstance(lqi, (int, float)) else record.get("lqi") or 0) or None,
                }
            )
        return rollout.rank(choices)

    # ---------------------------------------------------------------- actions

    def rollout_start(self, key: str, ieee: str) -> dict:
        """Update one device of a model first. The others wait until the user says so."""
        with self.lock, self.tracker.lock:
            records = self._model_offers().get(key) or []
            record = next((r for r in records if r["ieee"] == ieee), None)
            if record is None:
                return {"ok": False, "error": "This device no longer has that update waiting"}
            if len(records) < 2:
                return {"ok": False, "error": "No other device of this model has the update waiting"}
            stored = self._rollouts()
            if key in stored and stored[key]["state"] in rollout.HOLDS:
                return {"ok": False, "error": "This update is already being tried on one device"}
            busy = {item["ieee"] for item in self.queue} | ({self.current["ieee"]} if self.current else set())
            if busy & {r["ieee"] for r in records}:
                return {"ok": False, "error": "A device of this model is already queued or updating"}
            reason = self._blocked(record, False)
            if reason:
                return {"ok": False, "error": reason}
            known = [i["kind"] for i in self.tracker.issues if i.get("ieee") == ieee]
            previous = stored.get(key)
            stored[key] = rollout.new_entry(
                record,
                _display_name(record) or ieee,
                rollout.version(record["update"]["latest_version"]),
                [r["ieee"] for r in records],
                known,
                self.clock(),
            )
            if not self.enqueue([ieee])["queued"]:
                stored.pop(key)
                if previous:
                    stored[key] = previous
                return {"ok": False, "error": "The update could not be queued"}
            self.tracker._changed(structural=True)
        _LOGGER.info("Firmware rollout started: %s first", ieee)
        return {"ok": True}

    def rollout_rest(self, key: str) -> dict:
        """The user's click: queue every other device of the model."""
        with self.lock, self.tracker.lock:
            entry = self._rollouts().get(key)
            if entry is None or entry["state"] not in (rollout.READY, rollout.LOOK, rollout.DONE):
                return {"ok": False, "error": "This rollout isn't waiting for the rest"}
            rest = [r["ieee"] for r in self._model_offers().get(key) or [] if r["ieee"] != entry["first"]]
            if not rest:
                return {"ok": False, "error": "No device is left to update"}
            if entry["state"] != rollout.DONE:
                rollout.move(entry, rollout.DONE, self.clock())
                entry["total"] = len(rest)
            result = self.enqueue(rest)
            self.tracker._changed(structural=True)
        return result

    def rollout_stop(self, key: str) -> dict:
        """End a rollout. An update that is still queued is taken out; a running one can't be stopped."""
        with self.lock, self.tracker.lock:
            entry = self._rollouts().get(key)
            if entry is None or entry["state"] == rollout.STOPPED:
                return {"ok": False, "error": "This rollout has already ended"}
            if entry["state"] == rollout.DONE:
                self._rollouts().pop(key)  # finished: only take it off the page
            else:
                first, was = entry["first"], entry["state"]
                rollout.stop(entry, "user", self.clock())
                if was == rollout.UPDATING:
                    self.cancel(first)
            self.tracker._changed(structural=True)
        self._changed()
        return {"ok": True}

    # ---------------------------------------------------------------- following along

    def _rollout_finished(self, ieee: str, ok: bool, error: str | None) -> None:
        """An update ended (or was skipped): move the rollout that waited for it."""
        with self.lock, self.tracker.lock:
            for entry in self._rollouts().values():
                if entry["state"] == rollout.UPDATING and entry["first"] == ieee:
                    if ok:
                        rollout.updated(entry, (self._record(ieee) or {}).get("battery"), self.clock())
                    else:
                        reason = {"code": "failed", "text": str(error or "")[:200]}
                        rollout.move(entry, rollout.LOOK, self.clock(), [reason])
                    self.tracker._changed(structural=True)

    def _rollout_cancelled(self, ieee: str) -> None:
        """The first device was taken out of the queue by hand: nothing was tried."""
        with self.tracker.lock:
            stored = self._rollouts()
            for key in [k for k, e in stored.items() if e["state"] == rollout.UPDATING and e["first"] == ieee]:
                del stored[key]
                self.tracker._changed(structural=True)

    def rollout_tick(self) -> None:
        """Look at every rollout, at most once a minute."""
        now = self.clock()
        if 0 <= now - self.rollout_checked < TICK_SECONDS:
            return
        self.rollout_checked = now
        with self.lock, self.tracker.lock:
            stored = self._rollouts()
            if not stored:
                return
            waiting = self._model_offers()
            changed = False
            for key, entry in list(stored.items()):
                if rollout.expired(entry, now):
                    del stored[key]
                    changed = True
                    continue
                if entry["state"] not in rollout.HOLDS:
                    continue
                if self._other_version(key, entry):
                    rollout.stop(entry, "version", now)
                    changed = True
                    continue
                was = entry.get("watched")
                if rollout.step(entry, self._facts(entry, now), now):
                    changed = True
                    _LOGGER.info("Firmware rollout of %s to %s: %s", entry["model"], entry["to"], entry["state"])
                elif entry.get("watched") != was:
                    self.tracker.dirty = True
                if entry["state"] in (rollout.WATCHING, rollout.READY) and not any(
                    r["ieee"] != entry["first"] for r in waiting.get(key) or []
                ):
                    # The others were updated by hand or removed: nothing left to decide.
                    rollout.move(entry, rollout.DONE, now)
                    changed = True
            if changed:
                self.tracker._changed(structural=True)

    def _other_version(self, key: str, entry: dict) -> bool:
        """True when a device that was offered this version is now offered another one."""
        for ieee in entry["members"]:
            record = self._record(ieee)
            if record and record["status"] == STATUS_ACTIVE:
                offered = rollout.offer_key(record)
                if offered and offered != key:
                    return True
        return False

    def _facts(self, entry: dict, now: float) -> dict | None:
        """What rollout.step and rollout.judge need about the first device, or None when it is gone."""
        ieee = entry["first"]
        record = self._record(ieee)
        if record is None or record["status"] != STATUS_ACTIVE:
            return None
        update = record.get("update") or {}
        bridge = (self.tracker.data.get("bridges") or {}).get(record.get("instance")) or {}
        facts: dict[str, Any] = {
            "app_started": self.started,
            "update_state": update.get("state"),
            "installed": rollout.version(update.get("installed_version")),
            "busy": any(i["ieee"] == ieee for i in self.queue) or bool(self.current and self.current["ieee"] == ieee),
            "battery": record.get("battery"),
        }
        if entry["state"] != rollout.WATCHING:
            return facts
        series = self.tracker.metrics.rollout_rows(ieee)
        settled = rollout.iso((rollout.ts(entry["from"]) or now) + rollout.SETTLE)
        resting = is_resting(record)
        facts.update(
            {
                "availability": record.get("availability"),
                "offline_since": rollout.ts(record.get("availability_since")),
                "outages": _spans(record.get("outages")),
                "network_outages": _spans(bridge.get("outages")),
                # Off on purpose (stored, off duty) is no fault, and no proof that it works either.
                "network_down": bridge.get("state") == "offline" or resting,
                "lefts": self.tracker._leaves_since(settled).get(ieee, 0),
                "last_seen": rollout.ts(record.get("last_seen")),
                "issues": [i["kind"] for i in self.tracker.issues if i.get("ieee") == ieee],
                **series,
            }
        )
        return facts

    # ---------------------------------------------------------------- the page

    def rollout_snapshot(self) -> dict:
        """The rollouts and suggestions for the Updates page. Call with both locks held."""
        stored = self._rollouts()
        waiting = self._model_offers()
        rows, suggestions = [], []
        busy = {item["ieee"] for item in self.queue} | ({self.current["ieee"]} if self.current else set())
        for key, entry in stored.items():
            if entry["state"] == rollout.STOPPED:
                continue
            rest = [r["ieee"] for r in waiting.get(key) or [] if r["ieee"] != entry["first"]]
            if entry["state"] == rollout.DONE and not entry.get("total"):
                continue
            rows.append(
                {
                    "key": key,
                    **{k: entry.get(k) for k in ("model", "vendor", "to", "first", "name", "state", "reasons")},
                    **{k: entry.get(k) for k in ("started", "from", "until", "total")},
                    "rest": len(rest),
                    "queued": sum(1 for ieee in rest if ieee in busy),
                }
            )
        for key, records in waiting.items():
            entry = stored.get(key)
            if len(records) < 2 or (entry and entry["state"] != rollout.STOPPED):
                continue
            if busy & {r["ieee"] for r in records}:
                continue
            choices = self._choices(records)
            if not choices:
                continue
            model = (records[0].get("vendor"), records[0].get("model"))
            replaced = any(
                e["state"] == rollout.STOPPED and e.get("why") == "version" and (e["vendor"], e["model"]) == model
                for e in stored.values()
            )
            suggestions.append(
                {
                    "key": key,
                    "model": records[0].get("model"),
                    "vendor": records[0].get("vendor"),
                    "to": rollout.version(records[0]["update"]["latest_version"]),
                    "count": len(records),
                    "choices": choices[:50],
                    "replaced": replaced,
                }
            )
        order = {rollout.LOOK: 0, rollout.READY: 1}
        rows.sort(key=lambda r: (order.get(r["state"], 2), str(r["model"]).lower()))
        suggestions.sort(key=lambda s: (-s["count"], str(s["model"]).lower()))
        return {"rollouts": rows, "rollout_offers": suggestions, "held": self._held_ieees()}


def _spans(outages: Any) -> list[tuple[float, float | None]]:
    out = []
    for outage in outages if isinstance(outages, list) else []:
        start = rollout.ts(outage.get("start")) if isinstance(outage, dict) else None
        if start is not None:
            out.append((start, rollout.ts(outage.get("end"))))
    return out
