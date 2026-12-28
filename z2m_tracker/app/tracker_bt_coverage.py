"""Bluetooth coverage per room: the page's data and the user's choice which devices count.

Part of Tracker (tracker.py): these methods use its lock and data. See bt_coverage.py for the rules.
"""

from __future__ import annotations

import time

import bt_coverage
import sources
from storage import is_resting


class BtCoverageMixin:
    def bt_coverage_view(self) -> dict | None:
        """The coverage card, or None when Bluetooth isn't read."""
        with self.lock:
            if "bluetooth" not in self.base_topics:
                return None
            devices = [
                {
                    "ieee": r["ieee"],
                    "area": r.get("area"),
                    # Replaced as a whole for each reading, never changed in place: safe to read outside the lock.
                    "levels": (r.get("bluetooth") or {}).get("levels"),
                    "choice": r.get("bt_place"),
                }
                for r in self._bt_records()
                if not is_resting(r)
            ]
            receivers = {s: dict(r) for s, r in (self.data.get("bt_receivers") or {}).items() if isinstance(r, dict)}
            areas = dict(self.bt_areas)
        return bt_coverage.coverage(devices, receivers, areas, time.time())

    def set_bt_place(self, ieee: str, choice: str) -> bool:
        """Whether a device counts for its room: "auto" (Shepherd decides), "in" or "out"."""
        with self.lock:
            record = self.data["devices"].get(ieee)
            if (
                record is None
                or sources.protocol_of(record.get("instance")) != "bluetooth"
                or choice not in bt_coverage.CHOICES
            ):
                return False
            if choice == "auto":
                record.pop("bt_place", None)
            else:
                record["bt_place"] = choice
            self._changed(structural=True)
        self.save()
        return True
