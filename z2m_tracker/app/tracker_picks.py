"""The devices and entities picked from Home Assistant: the list, and what the source read about each.

Part of Tracker (tracker.py): these methods use its lock and data. See picked.py for the rules.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import picked
import sources
from tracker_base import STATUS_ACTIVE, STATUS_REMOVED, _iso_ts, _now, _stack_of

KEY = "picks"
STATE = "pick_state"


class PicksMixin:
    # Set by main.py: asks the source to read again now.
    picks_changed: Callable[[], None] = staticmethod(lambda: None)

    # ------------------------------------------------------------ the list

    def _load_picks(self) -> None:
        if KEY in self.data:
            self.data[KEY] = picked.clean(self.data[KEY])
        state = self.data.get(STATE)
        if state is not None and not (isinstance(state, dict) and isinstance(state.get("values", {}), dict)):
            del self.data[STATE]

    def pick_list(self) -> list[dict]:
        with self.lock:
            return [dict(p) for p in self.data.get(KEY) or []]

    def _pick(self, key: Any) -> dict | None:
        return next((p for p in self.data.get(KEY) or [] if p["key"] == key), None)

    def tracked_elsewhere(self) -> dict[str, str]:
        """Home Assistant device id to the source that tracks it now, the picked devices left out."""
        out: dict[str, str] = {}
        with self.lock:
            pairs = [(ieee, ha_id) for ieee, ha_id in self.ha_device_ids.items()]
            for net, ids in self.ha_source_ids.items():
                if net != picked.PICKED_INSTANCE:
                    pairs += [(key, ha_id) for ha_id, key in ids.items()]
            for key, ha_id in pairs:
                record = self.data["devices"].get(key)
                if record is None or record.get("status") != STATUS_ACTIVE or self.is_frozen(record):
                    continue
                net = record.get("instance")
                if net in self.base_topics and net != picked.PICKED_INSTANCE:
                    out[ha_id] = sources.REGISTRY[_stack_of(net)].label
        return out

    def add_pick(self, kind: str, id_: str, name: str, entity_id: str, every: int) -> tuple[dict | None, str | None]:
        """(the pick, None), or (None, why not)."""
        with self.lock:
            picks = self.data.get(KEY) or []
            if self._pick(picked.key_of(kind, id_)):
                return None, "That is picked already"
            if len(picks) >= picked.MAX_PICKS:
                return None, f"At most {picked.MAX_PICKS} can be picked. Remove one first."
            pick = picked.make(kind, id_, name, every, entity_id)
            self.data[KEY] = [*picks, pick]
            self._changed(structural=True)
        self.picks_changed()
        return dict(pick), None

    def set_pick_every(self, key: Any, every: int) -> bool:
        with self.lock:
            pick = self._pick(key)
            if pick is None:
                return False
            pick["every"] = every
            self._changed(structural=True)
        self.picks_changed()
        return True

    def remove_pick(self, key: Any) -> bool:
        """Stop following a pick. Its history stays with the removed devices until the user forgets it."""
        with self.lock:
            pick = self._pick(key)
            if pick is None:
                return False
            self.data[KEY] = [p for p in self.data[KEY] if p is not pick]
            ((self.data.get(STATE) or {}).get("values") or {}).pop(key, None)
            self.pick_info.pop(key, None)
            record = self.data["devices"].get(key)
            if record is not None and record.get("status") == STATUS_ACTIVE:
                now = _now()
                record.pop("paused", None)
                record["status"], record["removed_at"] = STATUS_REMOVED, now
                self._add_event(
                    now, record["instance"], key, record.get("friendly_name"), "removed", "No longer picked in Settings"
                )
            self._changed(structural=True)
        self._health_changed()
        self.picks_changed()
        return True

    def merge_picks(self, picks: list[dict]) -> int:
        """Picks from a settings file: new ones are added, one already here gets the file's limit."""
        with self.lock:
            mine = list(self.data.get(KEY) or [])
            for pick in picks:
                known = next((p for p in mine if p["key"] == pick["key"]), None)
                if known:
                    known["every"] = pick["every"]
                elif len(mine) < picked.MAX_PICKS:
                    mine.append(dict(pick))
            self.data[KEY] = mine
            self._changed(structural=True)
        self.picks_changed()
        return len(picks)

    # ------------------------------------------------------------ what the source read

    def note_picks_read(self, now: float) -> float | None:
        """The picks are being read. Returns when reading went on after the last long gap, if there was one."""
        with self.lock:
            state = self.data.setdefault(STATE, {})
            last = state.get("read_at")
            if isinstance(last, (int, float)) and now - last > picked.GAP_SECONDS:
                state["resumed"] = now
            state["read_at"] = now
            self._dirty = True
            resumed = state.get("resumed")
            return resumed if isinstance(resumed, (int, float)) else None

    def pick_values(self, key: str) -> dict[str, str]:
        with self.lock:
            values = ((self.data.get(STATE) or {}).get("values") or {}).get(key)
            return dict(values) if isinstance(values, dict) else {}

    def set_pick_values(self, key: str, values: dict[str, str]) -> None:
        with self.lock:
            self.data.setdefault(STATE, {}).setdefault("values", {})[key] = values

    def last_seen_ts(self, key: str) -> float | None:
        with self.lock:
            return _iso_ts((self.data["devices"].get(key) or {}).get("last_seen")) or None

    def pick_overdue(self, key: str, last: float | None, resumed: float | None, now: float) -> bool:
        """No change for longer than the user's limit. Time in which nothing was read doesn't count, except for
        one that was overdue already: only a change ends that."""
        with self.lock:
            every = (self._pick(key) or {}).get("every") or 0
            detail = (self.data["devices"].get(key) or {}).get("picked")
            overdue = isinstance(detail, dict) and detail.get("why") == "no_change"
        since = last if overdue else max(last or 0, resumed or 0)
        return bool(every and since) and now - since > every * 3600

    def set_pick_detail(self, key: str, area: str | None, why: str | None, info: dict) -> None:
        """The area of a picked device and what its page says (record["picked"]). Not a report."""
        with self.lock:
            record, pick = self.data["devices"].get(key), self._pick(key)
            if record is None or pick is None:
                return
            detail = {
                "kind": pick["kind"],
                "entity_id": info["entity_id"],
                "entities": info["entities"],
                "every": pick["every"],
                "why": why,
                "covered": info["covered"],
            }
            if (record.get("area"), record.get("picked")) != (area, detail):
                record.update(area=area, picked=detail)
                self._changed(structural=True)

    def set_pick_info(self, info: dict[str, dict]) -> None:
        """What the last read found for every pick. The newest name and entity id are kept with the pick, to
        have something to show once it is gone from Home Assistant."""
        with self.lock:
            changed = self.pick_info != info
            self.pick_info = info
            for pick in self.data.get(KEY) or []:
                now = info.get(pick["key"]) or {}
                for field in ("name", "entity_id"):
                    if now.get(field) and pick[field] != now[field]:
                        pick[field] = now[field]
                        changed = True
            if changed:
                self._changed(structural=True)

    def pick_rows(self) -> dict:
        """The picks for Settings > Sources. Caller holds the lock."""
        rows = []
        for pick in self.data.get(KEY) or []:
            info = self.pick_info.get(pick["key"])
            rows.append(
                {
                    **{k: pick[k] for k in ("key", "kind", "name", "entity_id", "every")},
                    "read": info is not None,
                    **{k: (info or {}).get(k) for k in ("problem", "covered", "entities")},
                }
            )
        return {"rows": rows, "max": picked.MAX_PICKS, "max_every": picked.MAX_EVERY_HOURS}
