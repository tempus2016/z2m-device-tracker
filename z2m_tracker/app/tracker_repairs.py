"""The repair log of each device: filling it in from events, following results, the user's own entries.

Part of Tracker (tracker.py): these methods use its lock and data. See repair_log.py for the rules.
Notes are the user's own words: nothing here logs them, and only the page's data carries them.
"""

from __future__ import annotations

import time
from typing import Any

import repair_log
from health import active_mutes
from storage import is_resting
from tracker_base import STATUS_ACTIVE, _iso_ts


class RepairsMixin:
    def _note_repair(self, record: dict | None, action: str, at: float) -> None:
        """Something that can fix a device was done, says one of Shepherd's own events. Caller holds the lock."""
        if record is None or record.get("type") == "Coordinator":
            return
        entries = repair_log.add_auto(
            record.get("repairs") or [], action, at, self.data.get("issue_log"), record["ieee"]
        )
        if entries is not None:
            record["repairs"] = entries

    def _note_repair_event(self, ieee: str, kind: str, when: str) -> None:
        action = repair_log.EVENT_ACTIONS.get(kind)
        if action:
            self._note_repair(self.data["devices"].get(ieee), action, _iso_ts(when) or time.time())

    def _note_battery_repair(self, record: dict, day: str) -> None:
        self._note_repair(record, "battery", repair_log.day_ts(day, time.time(), self.local_tz))

    def _drop_battery_repair(self, record: dict, day: str | None) -> None:
        """A battery change recorded by mistake was removed: so goes the entry it made, unless the user added to it."""
        entries = record.get("repairs")
        if entries:
            record["repairs"] = [
                e
                for e in entries
                if not (
                    e.get("auto")
                    and e["action"] == "battery"
                    and not e["note"]
                    and "outcome" not in e
                    and repair_log.day_of(e, self.local_tz) == day
                )
            ]

    def _follow_repairs(self, issues: list[dict], now: float) -> bool:
        """Note what became of the problem after each repair. Runs with every health check; caller holds the lock."""
        followed = [r for r in self.data["devices"].values() if r.get("repairs")]
        if not followed:
            return False
        kinds: dict[str, set[str]] = {}
        for issue in issues:
            if issue.get("ieee"):
                kinds.setdefault(issue["ieee"], set()).add(issue["kind"])
        bridges = self.data.get("bridges") or {}
        off = set(self.options.get("disabled_checks") or [])
        changed = False
        for record in followed:
            # No checks, or none that mean anything: a problem that isn't listed may well be there.
            if record.get("status") != STATUS_ACTIVE or is_resting(record) or self.is_frozen(record):
                continue
            if (bridges.get(record.get("instance")) or {}).get("state") == "offline":
                continue
            open_kinds = kinds.get(record["ieee"], set())
            if repair_log.follow(record["repairs"], open_kinds, off.union(active_mutes(record, now)), now):
                changed = True
        return changed

    def _repairs_view(self, record: dict, issues: list[dict], now: float) -> dict[str, Any]:
        """What the page gets: the log with its results, and the repair to mention beside a problem."""
        entries = record.get("repairs")
        if not entries:
            return {}
        rows = repair_log.view(entries, now)
        last = repair_log.last_time(rows, {i["kind"] for i in issues})
        return {"repairs": rows, **({"last_repair": last["id"]} if last else {})}

    def save_repair(self, ieee: str, raw: Any) -> dict:
        with self.lock:
            record = self.data["devices"].get(ieee)
            if record is None:
                return {"ok": False, "error": "Unknown device"}
            entries, entry, error = repair_log.save(
                record.get("repairs") or [], raw, time.time(), self.local_tz, self.data.get("issue_log"), ieee
            )
            if entry is None:
                return {"ok": False, "error": error}
            record["repairs"] = entries
            self._changed(structural=True)
            return {"ok": True, "id": entry["id"]}

    def remove_repair(self, ieee: str, ident: str) -> bool:
        with self.lock:
            entries = (self.data["devices"].get(ieee) or {}).get("repairs") or []
            kept = [e for e in entries if e["id"] != ident]
            if len(kept) == len(entries):
                return False
            self.data["devices"][ieee]["repairs"] = kept
            self._changed(structural=True)
            return True

    def _carry_repairs(self, old: dict, new: dict) -> bool:
        """Copy the log to a replacement, with its notes. Caller holds the lock."""
        if not old.get("repairs"):
            return False
        new["repairs"] = repair_log.carry(old["repairs"], new.get("repairs") or [], time.time())
        return True
