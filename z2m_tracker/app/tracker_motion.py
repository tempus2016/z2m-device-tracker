"""Motion sensors that see nothing or always see motion: which devices in an area noticed somebody (see
motion_blind.py for the rules).

Part of Tracker (tracker.py): these methods use its lock, data and metrics. Only listens.
"""

from __future__ import annotations

import time
from collections.abc import Iterable
from typing import Any

import motion_blind
from storage import is_resting
from tracker_base import STATUS_ACTIVE, _display_name

SHOWN_NAMES = 5


class MotionMixin:
    def _motion_live(self, record: dict | None) -> bool:
        return (
            record is not None
            and record.get("status") == STATUS_ACTIVE
            and not self.is_frozen(record)
            and not is_resting(record)
        )

    def _motion_sensor(self, ieee: str) -> bool:
        found = self.presence_signals.get(ieee) or {}
        return any(s["kind"] == motion_blind.MOTION for s in found.values())

    def _motion_others(self, record: dict) -> tuple[list[dict], bool]:
        """The other devices in the area that notice a person, and whether the home has a third such device."""
        others, total, area = [], 0, record.get("area")
        for ieee in self.presence_signals:
            other = self.data["devices"].get(ieee)
            if ieee == record["ieee"] or not self._motion_live(other):
                continue
            total += 1
            if area and other.get("area") == area:
                others.append(other)
        return others, total >= 2

    def _note_motion(self, record: dict, payload: dict, live: bool) -> bool:
        """Follow the motion, contact and button readings of a message that isn't a replay; `live` when the
        device sent it just now. True when a run of missed chances ended."""
        ieee = record["ieee"]
        found = self.presence_signals.get(ieee)
        if not found:
            return False
        if not self._motion_live(record):
            self._motion_unheard([ieee])
            return False
        known = self._presence_known.setdefault(ieee, {})
        now = time.time()
        sign, motion = motion_blind.observe(known, found, payload)
        ended = False
        if record.get("area") and self._motion_sensor(ieee):
            with self.metrics.motion_store(ieee, record["area"]) as store:
                if live:
                    motion_blind.heard(store, now)
                # A timer clearing the motion sends the old last_seen; only a fresh message can start it.
                if motion is not None and (live or not motion):
                    ended = motion_blind.motion(store, motion, now, self.local_tz)
        if sign and live:
            self._motion_sign(record, now)
        return ended

    def _motion_sign(self, record: dict, now: float) -> None:
        """A device noticed somebody: a chance for each motion sensor in its area."""
        source, area = record["ieee"], record.get("area")
        self._presence_at[source] = now
        if not area:
            return
        fresh = {i for i, at in self._presence_at.items() if now - at <= motion_blind.LIVED_SECONDS}
        for ieee in self.presence_signals:
            other = self.data["devices"].get(ieee)
            if ieee == source or not self._motion_sensor(ieee) or not self._motion_live(other):
                continue
            # Somebody is home: a third device noticed it too.
            if other.get("area") == area and other.get("availability") != "offline" and fresh - {ieee, source}:
                with self.metrics.motion_store(ieee, area) as store:
                    motion_blind.chance(store, now, self.local_tz)

    def _motion_unheard(self, ieees: Iterable[str] | None = None) -> None:
        """These devices (None: all) can't be heard: what they report next isn't a change seen now."""
        ieees = list(self.presence_signals) if ieees is None else list(ieees)
        for ieee in ieees:
            self._presence_known.pop(ieee, None)
        self.metrics.motion_unheard(ieees)

    def motion_state(self, record: dict, now: float) -> dict[str, Any] | None:
        """motion_blind.assess with what it is compared with. None for a device that isn't a motion sensor in
        use, and {"state"} "no_area", "alone" or "few" for one that can't be checked."""
        ieee = record["ieee"]
        if not self._motion_sensor(ieee) or not self._motion_live(record):
            return None
        if not record.get("area"):
            return {"state": "no_area"}
        others, enough = self._motion_others(record)
        if not others:
            return {"state": "alone", "area": record["area"]}
        if not enough:
            return {"state": "few", "area": record["area"]}
        last = max((self._presence_at.get(o["ieee"], 0.0) for o in others), default=0.0)
        with self.metrics.motion_store(ieee, record["area"], keep=False) as store:
            motion_blind.settle(store, now)
            out = motion_blind.assess(store, now, self.local_tz, max(last, self._listening_since(record)))
        names = sorted((_display_name(o) or o["ieee"] for o in others), key=str.lower)
        return {**out, "area": record["area"], "others": names[:SHOWN_NAMES], "more": max(0, len(names) - SHOWN_NAMES)}
