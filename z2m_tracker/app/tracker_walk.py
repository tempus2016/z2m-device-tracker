"""The walk test: the running walk, its questions to the device and the stored walks.

Part of Tracker (tracker.py): these methods use its lock and data. See walk_test.py for the rules.

One walk at a time. Nothing here runs by itself: the open page calls walk_look() every few seconds, and only
such a call can send the next question. So the questions stop when the page closes, the phone locks, the room
is done or the walk ends. A battery device is never asked anything.

While it is carried, the device's record holds "walk_until": its readings stay out of its own signal history,
and unless it is marked critical its offline and silent alerts wait. The time passes by itself, and the mutes
the user set are never touched.
"""

from __future__ import annotations

import logging
import threading
import time
import uuid
from datetime import timezone
from typing import Any

import walk_test as wt
from health import weak_limit
from storage import is_resting
from tracker_base import STATUS_ACTIVE, _finite, _iso_ts

_LOGGER = logging.getLogger("z2m_tracker")

RUNNING, WALKS = "walk_test", "walk_tests"
ENDED = {"ok": False, "error": "That walk has ended"}


class WalkMixin:
    def _load_walk(self) -> None:
        """After a start or a restore: carry on with the walk, and hold only its device's alerts."""
        walk = wt.clean_running(self.data.pop(RUNNING, None))
        if WALKS in self.data:
            self.data[WALKS] = wt.clean_walks(self.data[WALKS])
        for record in self.data["devices"].values():
            record.pop("walk_until", None)
        # When the page last looked, when the last question ended, whether one is out, until when a message
        # may still belong to the room before, and the newest reading. Memory only.
        self._walk_seen = self._walk_asked = self._walk_deaf = 0.0
        self._walk_busy = False
        self._walk_live: dict | None = None
        if walk:
            self.data[RUNNING] = walk
            self._walk_hold(walk, walk["touched"], wt.HOLD)

    # ------------------------------------------------------------------ the carried device

    def walk_carried(self, record: dict, now: float | None = None) -> bool:
        """The device is being carried about, or was until a moment ago."""
        until = record.get("walk_until")
        return bool(until) and _iso_ts(until) > (time.time() if now is None else now)

    def walk_quiet(self, record: dict) -> bool:
        """Dropping off is part of the walk. Never so for a critical device."""
        return not record.get("critical") and self.walk_carried(record)

    def _walk_hold(self, walk: dict, now: float, seconds: float) -> None:
        record = self.data["devices"].get(walk["ieee"])
        if record is not None:
            until = min(now + seconds, walk["started"] + wt.LIMIT + wt.HOLD_AFTER)
            record["walk_until"] = wt.iso(until, timezone.utc)

    def _walk_why_not(self, record: dict | None) -> str | None:
        """Why this device can't be carried, as a text key. Caller holds the lock."""
        if (
            record is None
            or record["status"] != STATUS_ACTIVE
            or record.get("type") == "Coordinator"
            or self.is_frozen(record)
            or is_resting(record)
        ):
            return "device"
        if record.get("instance") not in self.mqtt_topics:
            return "source"
        # Its definition isn't known: it could be a lock or an alarm, so it isn't offered.
        if (
            record["ieee"] not in self.exposed
            or record["ieee"] in self.walk_fixed
            or self.safety_signals.get(record["ieee"])
        ):
            return "fixed"
        return None

    def _walk_mode(self, record: dict) -> str:
        return wt.WAIT if self.can_ping(record) else wt.ASK

    def _walk_parent(self, ieee: str) -> str | None:
        """The parent the last routing scan showed. Caller holds the lock."""
        routing = (self.data["devices"].get(ieee) or {}).get("routing") or {}
        return (routing.get("parent") or {}).get("ieee")

    # ------------------------------------------------------------------ readings

    def note_walk(self, record: dict, lqi: float, live: bool) -> bool:
        """A state message with a link quality. `live`: the device sent it just now.
        True while the device is carried: the reading says nothing about the place it belongs to."""
        now = time.time()
        if not self.walk_carried(record, now):
            return False
        walk = self.data.get(RUNNING)
        if not walk or walk["ieee"] != record["ieee"] or not live:
            return True
        self._walk_live = {"lqi": lqi, "at": now}
        room = walk["room"]
        if room and not room["paused"] and now - self._walk_seen <= wt.PAGE_GONE and now >= self._walk_deaf:
            wt.add_reading(room, lqi, now)
            self._walk_settle(walk, now)
        return True

    def _walk_settle(self, walk: dict, now: float, force: bool = False) -> None:
        """Close the open room once it has enough, or with what it has (`force`). Caller holds the lock."""
        room = walk["room"]
        if room is None or not (force or wt.is_done(room, walk["mode"], now)):
            return
        record = self.data["devices"].get(walk["ieee"]) or {}
        result = wt.judge(room, walk["mode"], weak_limit(record, self.options), self._walk_parent(walk["ieee"]))
        if result:
            walk["rooms"] = wt.put(walk["rooms"], result)
        walk["room"] = None
        self._changed(structural=True)

    def _walk_ask(self, walk_id: str, ieee: str, room: dict) -> None:
        """Ask the device once (tracker_actions.ping) and note the answer in the room it was asked in."""
        try:
            result = self.ping(ieee)
        except Exception as err:  # noqa: BLE001 - shown on the page
            result = {"ok": False, "error": str(err)}
        with self.lock:
            now = time.time()
            self._walk_busy, self._walk_asked = False, now
            walk = self.data.get(RUNNING)
            if not walk or walk["id"] != walk_id or walk["room"] is not room:
                # Asked in the room before: its state message can come a moment after the answer.
                self._walk_deaf = now + 1
                return
            if room["paused"]:
                return
            if result.get("ok"):
                wt.add_answer(room, result["ms"])
                room.pop("error", None)
            elif result.get("timeout"):
                wt.add_answer(room, None)
                room.pop("error", None)
            else:
                room["error"] = str(result.get("error") or "")[:300]
            self._walk_settle(walk, now)

    # ------------------------------------------------------------------ actions

    def _walk_of(self, walk_id: Any) -> dict | None:
        walk = self.data.get(RUNNING)
        return walk if walk and walk["id"] == walk_id else None

    def start_walk(self, ieee: str) -> dict:
        now = time.time()
        with self.lock:
            record = self.data["devices"].get(ieee)
            why = self._walk_why_not(record)
            if why:
                errors = {
                    "device": "This device isn't active",
                    "source": "The walk test works with Zigbee2MQTT devices only",
                    "fixed": "Locks, covers, alarms and safety devices can't be carried about",
                }
                return {"ok": False, "error": errors[why]}
            if self.data.get(RUNNING):
                return {"ok": False, "error": "A walk is running already"}
            walk = {
                "id": uuid.uuid4().hex[:12],
                "ieee": ieee,
                "name": wt.room_label(record.get("friendly_name")) or ieee,
                "net": record["instance"],
                "mode": self._walk_mode(record),
                "started": int(now),
                "touched": int(now),
                "room": None,
                "rooms": [],
            }
            self.data[RUNNING] = walk
            self._walk_seen, self._walk_live = now, None
            self._walk_hold(walk, now, wt.HOLD)
            self._changed(structural=True)
        self._health_changed()
        self.save()
        return {"ok": True, "id": walk["id"]}

    def walk_room(self, walk_id: Any, label: Any) -> dict:
        """The user stands in this room now: only what arrives from here on counts for it."""
        now, name = time.time(), wt.room_label(label)
        if not name:
            return {"ok": False, "error": "Give the room a name"}
        with self.lock:
            walk = self._walk_of(walk_id)
            if not walk:
                return dict(ENDED)
            self._walk_settle(walk, now, force=True)
            known = {r["room"].casefold() for r in walk["rooms"]}
            if name.casefold() not in known and len(known) >= wt.MAX_ROOMS:
                return {"ok": False, "error": f"A walk holds {wt.MAX_ROOMS} rooms"}
            walk["room"], walk["touched"] = wt.new_room(name, now), int(now)
            self._walk_seen, self._walk_live = now, None
            if self._walk_busy:
                # A question from the room before is still out: nothing counts until it is over.
                self._walk_deaf = float("inf")
            self._walk_hold(walk, now, wt.HOLD)
            self._changed(structural=True)
        return {"ok": True}

    def walk_unheard(self, walk_id: Any) -> dict:
        """The button was pressed in this room and nothing arrived: for a device that can't be asked."""
        with self.lock:
            walk = self._walk_of(walk_id)
            if not walk:
                return dict(ENDED)
            room = walk["room"]
            if not room or walk["mode"] != wt.WAIT or room["lqi"]:
                return {"ok": False, "error": "No room is waiting for a reading"}
            walk["rooms"] = wt.put(walk["rooms"], wt.unheard(room, self._walk_parent(walk["ieee"])))
            walk["room"] = None
            self._changed(structural=True)
        return {"ok": True}

    def walk_look(self, walk_id: Any) -> dict:
        """The page is open and looking: ask the device again if it is time, and say how things are."""
        with self.lock:
            walk = self._walk_of(walk_id)
            if not walk:
                return dict(ENDED)
            now = time.time()
            away, self._walk_seen = now - self._walk_seen, now
            if now >= walk["started"] + wt.LIMIT:
                self._end_walk(walk, now)
                return dict(ENDED)
            if now - walk["touched"] >= 60:
                walk["touched"] = int(now)
                self._walk_hold(walk, now, wt.HOLD)
                self._soft_change()
            room = walk["room"]
            if room and (away > wt.PAGE_GONE or now - room["at"] > wt.ROOM_MAX):
                room["paused"] = True
            ask = (
                room is not None
                and not room["paused"]
                and walk["mode"] == wt.ASK
                and not self._walk_busy
                and now - self._walk_asked >= wt.ASK_EVERY
            )
            if ask:
                self._walk_busy = True
        if ask:
            args = (walk["id"], walk["ieee"], room)
            threading.Thread(target=self._walk_ask, args=args, name="walk-ask", daemon=True).start()
        return {"ok": True, **self.walk_view()}

    def _end_walk(self, walk: dict, now: float, keep: bool = True) -> None:
        """Caller holds the lock."""
        self._walk_settle(walk, now, force=True)
        self.data.pop(RUNNING, None)
        if keep and walk["rooms"]:
            head = {k: walk[k] for k in ("id", "ieee", "name", "net", "mode", "rooms")}
            kept = self.data.setdefault(WALKS, [])
            kept.append({**head, "from": walk["started"], "to": int(now)})
            del kept[: -wt.MAX_WALKS]
        # Time to put the device back in its place.
        self._walk_hold(walk, now, wt.HOLD_AFTER)
        self._walk_live = None
        self._changed(structural=True)

    def stop_walk(self, walk_id: Any, keep: bool = True) -> dict:
        with self.lock:
            walk = self._walk_of(walk_id)
            if not walk:
                return dict(ENDED)
            self._end_walk(walk, time.time(), keep)
            kept = keep and bool(walk["rooms"])
        self._health_changed()
        self.save()
        return {"ok": True, "kept": kept}

    def delete_walk(self, walk_id: Any) -> dict:
        with self.lock:
            walks = self.data.get(WALKS) or []
            found = next((w for w in walks if w["id"] == walk_id), None)
            if not found:
                return {"ok": False, "error": "That walk isn't kept any more"}
            walks.remove(found)
            self._changed(structural=True)
        return {"ok": True}

    def check_walk(self, now: float) -> None:
        """End a walk that was left: its time is up, nobody looked for a while, or the device is gone."""
        with self.lock:
            walk = self.data.get(RUNNING)
            if not walk:
                return
            gone = (self.data["devices"].get(walk["ieee"]) or {}).get("status") != STATUS_ACTIVE
            if not gone and now < walk["started"] + wt.LIMIT and now < walk["touched"] + wt.IDLE:
                return
            # It counts as over when it was last used, not when this was noticed (after a restart, say).
            self._end_walk(walk, min(now, walk["touched"] + 60))
        self._health_changed()

    # ------------------------------------------------------------------ the page

    def walk_brief(self) -> dict | None:
        """For the page data: which device is being carried. Caller holds the lock."""
        walk = self.data.get(RUNNING)
        return {"ieee": walk["ieee"]} if walk else None

    def walk_view(self) -> dict:
        now = time.time()
        with self.lock:
            walk = self.data.get(RUNNING)
            out: dict[str, Any] = {
                "now": now,
                "running": None,
                "walks": [{**w, "rooms": wt.ranked(w["rooms"])} for w in reversed(self.data.get(WALKS) or [])],
                "max": wt.MAX_WALKS,
                "devices": [],
            }
            if not walk:
                out["devices"] = [
                    {"ieee": r["ieee"], "mode": self._walk_mode(r)}
                    for r in self.data["devices"].values()
                    if self._walk_why_not(r) is None
                ]
                return out
            record = self.data["devices"].get(walk["ieee"]) or {}
            room = walk["room"]
            live = self._walk_live
            out["running"] = {
                **{k: walk[k] for k in ("id", "ieee", "name", "mode", "started")},
                "ends": walk["started"] + wt.LIMIT,
                "critical": bool(record.get("critical")),
                "battery": bool(record) and self.is_battery_device(record),
                "limit": weak_limit(record, self.options),
                # An answer brings no signal reading then.
                "no_signal": walk["mode"] == wt.ASK and self.last_seen_off(walk["net"]),
                "parent": self._walk_parent(walk["ieee"]),
                "live": {"lqi": live["lqi"], "age": round(now - live["at"])} if live and _finite(live["lqi"]) else None,
                "room": {
                    "room": room["room"],
                    "paused": room["paused"],
                    "n": len(room["lqi"]) if walk["mode"] == wt.WAIT else len(room["ms"]) + room["missed"],
                    "need": wt.ENOUGH[walk["mode"]],
                    "answered": len(room["ms"]),
                    "tries": room["tries"],
                    "error": room.get("error"),
                }
                if room
                else None,
                # In the order they were visited: the newest is the one just measured.
                "rooms": [dict(r) for r in walk["rooms"]],
            }
        return out
