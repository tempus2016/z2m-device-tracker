"""Freezer and fridge watch: the mark on a device and how its freezer or fridge is doing (see cold_watch.py for
the rules).

Part of Tracker (tracker.py): these methods use its lock, data and metrics.
"""

from __future__ import annotations

from typing import Any

import cold_watch
from storage import is_resting
from tracker_base import STATUS_REMOVED


class ColdMixin:
    def set_cold(self, ieee: str, kind: Any, limit: Any = None) -> dict:
        """Mark a sensor as being in a freezer or fridge, or clear the mark (no kind)."""
        mark, error = cold_watch.check(kind, limit)
        if error:
            return {"ok": False, "error": error}
        with self.lock:
            record = self.data["devices"].get(ieee)
            if record is None:
                return {"ok": False, "error": "Unknown device"}
            if mark:
                record["cold_watch"] = mark
            else:
                record.pop("cold_watch", None)
            self._changed(structural=True)
        self._health_changed()
        return {"ok": True}

    def cold_state(self, record: dict, now: float) -> dict[str, Any] | None:
        """What the page shows: cold_watch.assess for a marked device ("resting" while it is stored or off
        duty), {"suggest"} for another one that sends a temperature, None for the rest."""
        mark = record.get("cold_watch")
        rows = self.metrics.climate(record["ieee"]).get("temperature")
        if mark:
            out = cold_watch.assess(mark, rows, now)
            return {**out, "state": "resting"} if is_resting(record) else out
        if not rows or record.get("status") == STATUS_REMOVED:
            return None
        return {"suggest": cold_watch.suggest(rows, now)}
