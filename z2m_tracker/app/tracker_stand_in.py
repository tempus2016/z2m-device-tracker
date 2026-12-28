"""Stand-in sensors: the pairs, judging both sensors, switching between them and what the entity shows.

Part of Tracker (tracker.py): these methods use its lock and data. See stand_in.py for the rules.
A state message goes straight to the entity (note_stand_in runs while the message is handled); the health check
once a minute catches what no message tells: a sensor gone quiet, a stuck reading, and the way back.
"""

from __future__ import annotations

import os
import time
import uuid
from datetime import datetime
from typing import Any

import stand_in
from health import active_mutes
from odd_readings import CHECKED as ODD_KEYS
from odd_readings import believable
from stand_in import BRIDGE, GONE, MAIN, SIDES, STAND_IN
from storage import is_resting
from tracker_base import STATUS_ACTIVE, _display_name, _now

KEY = "stand_ins"
# Why the first sensor lost its job, for the English history.
WHY = {
    "removed": "left Zigbee2MQTT",
    "resting": "stored or off duty",
    "unfollowed": "its network is not followed",
    "no_reading": "no such reading",
    "offline": "offline",
    "silent": "not reporting",
    "stuck": "reading stuck",
    "impossible": "impossible reading",
    BRIDGE: "its Zigbee2MQTT is offline",
}


def _epoch(iso: Any) -> float:
    try:
        return datetime.fromisoformat(iso).timestamp()
    except (TypeError, ValueError):
        return 0.0


class StandInMixin:
    # ------------------------------------------------------------ stored pairs

    def _load_stand_ins(self) -> None:
        if KEY not in self.data:
            return
        self.data[KEY] = stand_in.clean(self.data[KEY], self.data["devices"], live=True)
        try:
            # The history is saved every few minutes, so its age is how long Shepherd was away.
            away = time.time() - os.path.getmtime(self.data_path)
        except OSError:
            away = stand_in.MAX_GAP_SECONDS + 1
        self.stand_in_gap(away)

    def stand_in_gap(self, seconds: float) -> None:
        """Nothing was heard for this long. After a long gap the last values may be wrong by now."""
        if seconds > stand_in.MAX_GAP_SECONDS:
            with self.lock:
                for pair in self.data.get(KEY) or []:
                    pair["seen"] = {}

    def _pairs_of(self, ieee: str) -> list[dict]:
        return [p for p in self.data.get(KEY) or [] if ieee in (p[MAIN]["ieee"], p[STAND_IN]["ieee"])]

    def _stand_in_drop(self, ieee: str) -> list[dict]:
        """A forgotten device takes its pairs along. Returned for an undo. Caller holds the lock."""
        gone = self._pairs_of(ieee)
        if gone:
            self.data[KEY] = [p for p in self.data[KEY] if p not in gone]
            self._push_stand_ins()
        return gone

    def _stand_in_put_back(self, pairs: list[dict] | None) -> None:
        if pairs:
            both = [*(self.data.get(KEY) or []), *pairs]
            self.data[KEY] = stand_in.clean(both, self.data["devices"], live=True)
            self._push_stand_ins()

    def _stand_in_move(self, old_ieee: str, new_ieee: str) -> bool:
        """The new device takes the old one's place in its pairs. A sensor replaced by its own stand-in has
        none any more: that pair ends. Caller holds the lock."""
        pairs = self._pairs_of(old_ieee)
        for pair in pairs:
            side = MAIN if pair[MAIN]["ieee"] == old_ieee else STAND_IN
            if pair[STAND_IN if side == MAIN else MAIN]["ieee"] == new_ieee:
                self.data[KEY].remove(pair)
                continue
            pair[side]["ieee"] = new_ieee
            pair["seen"].pop(side, None)
            self._stand_in_seed(pair, side)
        if pairs:
            # Drops a pair whose place the new device had already.
            self.data[KEY] = stand_in.clean(self.data[KEY], self.data["devices"], live=True)
            self.refresh_stand_ins()
        return any(self._pairs_of(new_ieee)) and bool(pairs)

    # ------------------------------------------------------------ judging

    def _can_pair(self, record: dict | None) -> dict[str, dict]:
        """The readings of a device that can be paired: an active Zigbee2MQTT device in use."""
        if (
            record is None
            or record.get("status") != STATUS_ACTIVE
            or record.get("instance") not in self.mqtt_topics
            or self.is_frozen(record)
            or is_resting(record)
        ):
            return {}
        return self.stand_in_specs.get(record["ieee"]) or {}

    def _stand_in_key(self, pair: dict, side: str) -> str | None:
        specs = self.stand_in_specs.get(pair[side]["ieee"]) or {}
        return stand_in.match(specs, pair[side]["key"], pair["kind"], pair["unit"])

    def _stand_in_ready(self, pair: dict) -> bool:
        """Both networks have sent their device list. Before that nothing is known about either sensor."""
        for side in SIDES:
            net = (self.data["devices"].get(pair[side]["ieee"]) or {}).get("instance")
            if net in self.mqtt_topics and net not in self.lists_received:
                return False
        return True

    def _checks_off(self, record: dict) -> set[str]:
        """Checks the user ignores on this device or switched off: their verdict doesn't count here either."""
        return set(active_mutes(record, time.time())) | set(self.options.get("disabled_checks") or [])

    def _stand_in_reason(self, pair: dict, side: str) -> str | None:
        """Why this sensor can't be used now (stand_in.REASONS), None when it can."""
        record = self.data["devices"].get(pair[side]["ieee"])
        if record is None or record.get("status") != STATUS_ACTIVE:
            return "removed"
        if is_resting(record):
            return "resting"
        net = record.get("instance")
        if self.is_frozen(record) or net not in self.mqtt_topics:
            return "unfollowed"
        if ((self.data.get("bridges") or {}).get(net) or {}).get("state") == "offline":
            return BRIDGE
        key = self._stand_in_key(pair, side)
        if key is None:
            return "no_reading"
        ieee = record["ieee"]
        heard = (self._recent.get(ieee) or [0.0])[-1]
        # A message since is proof of life, whatever a stale retained availability says. Times are whole seconds.
        if record.get("availability") == "offline" and heard <= _epoch(record.get("availability_since")) + 1:
            return "offline"
        found = {i["kind"]: i for i in self.issues if i.get("ieee") == ieee}
        if (found.keys() & {"silent", "late"}) and heard <= self._summaries[0]:
            return "silent"
        if ieee in self._stand_in_odd.get(pair["id"], ()):
            return "impossible"
        frozen, stuck = found.get("frozen"), found.get("stuck_measurement")
        if frozen and (frozen.get("params") or {}).get("reading") == key:
            return "stuck"
        if stuck and key in ((stuck.get("params") or {}).get("readings") or []):
            return "stuck"
        return None

    def _stand_in_note(self, pair: dict, side: str, payload: dict) -> None:
        """Take this side's reading from a payload."""
        key = self._stand_in_key(pair, side)
        if key is None or key not in payload:
            return
        ieee = pair[side]["ieee"]
        value = stand_in.value_of(self.stand_in_specs[ieee][key], payload[key])
        odd = self._stand_in_odd.setdefault(pair["id"], set())
        odd.discard(ieee)
        if value is not None and key in ODD_KEYS and not believable(key, value, self.options):
            if "impossible_reading" not in self._checks_off(self.data["devices"][ieee]):
                # Never shown, not even while it is the only sensor left.
                odd.add(ieee)
                value = None
        if value is None:
            pair["seen"].pop(side, None)
        else:
            pair["seen"][side] = value

    def _stand_in_seed(self, pair: dict, side: str) -> None:
        """The last reading heard since the start, so a new pair needn't wait for the next message."""
        self._stand_in_note(pair, side, self._reported_values.get(pair[side]["ieee"]) or {})

    def note_stand_in(self, record: dict, payload: dict) -> None:
        """A live state message: straight on to the entity. Caller holds the lock."""
        pairs = self._pairs_of(record["ieee"])
        for pair in pairs:
            self._stand_in_note(pair, MAIN if pair[MAIN]["ieee"] == record["ieee"] else STAND_IN, payload)
        if pairs:
            self.refresh_stand_ins(pairs)

    def refresh_stand_ins(self, pairs: list[dict] | None = None) -> None:
        """Judge both sensors of each pair, switch where needed and publish what changed."""
        with self.lock:
            every = self.data.get(KEY)
            if not every:
                return
            now = time.time()
            for pair in every if pairs is None else pairs:
                if self._stand_in_ready(pair):
                    self._judge_pair(pair, now)
            self._push_stand_ins()

    def _judge_pair(self, pair: dict, now: float) -> None:
        reasons = {side: self._stand_in_reason(pair, side) for side in SIDES}
        if set(reasons.values()) == {BRIDGE}:
            # Zigbee2MQTT restarts: unavailable meanwhile, but nobody failed and nobody takes over.
            return
        for side, reason in reasons.items():
            # A leak sensor that said "wet" and then went quiet may have drowned: that alarm stays.
            wet = pair["kind"] == stand_in.LEAK and pair["seen"].get(side) is True
            if reason in GONE and not (wet and reason in ("offline", "silent")):
                pair["seen"].pop(side, None)
        before, using = pair["using"], stand_in.decide(pair, reasons, now)
        if using == before and pair["since"]:
            return
        first = pair["since"] is None
        pair["using"], pair["since"] = using, _now()
        self._changed(structural=True)
        if first and using == MAIN:
            return
        main = self.data["devices"].get(pair[MAIN]["ieee"]) or {}
        other = _display_name(self.data["devices"].get(pair[STAND_IN]["ieee"]) or {}) or pair[STAND_IN]["ieee"]
        kind, detail = {
            MAIN: ("back from stand-in", pair["name"]),
            STAND_IN: ("stand-in took over", f"{pair['name']}: {other} ({WHY.get(reasons[MAIN], 'waiting for it')})"),
            None: ("no stand-in left", f"{pair['name']}: {other} ({WHY.get(reasons[STAND_IN], 'no reading')})"),
        }[using]
        self._add_event(
            _now(), main.get("instance") or "unknown", pair[MAIN]["ieee"], _display_name(main), kind, detail
        )

    # ------------------------------------------------------------ the entity

    def _push_stand_ins(self) -> None:
        if self.on_stand_in:
            self.on_stand_in()

    def stand_in_entities(self) -> list[tuple[dict, dict]]:
        """Each pair with the state message of its entity (discovery.py). Caller holds the lock."""
        out = []
        for pair in self.data.get(KEY) or []:
            names = {s: self._side_name(pair, s) for s in SIDES}
            reasons = {s: self._stand_in_reason(pair, s) for s in SIDES} if self._stand_in_ready(pair) else {}
            using = pair["using"] if reasons and set(reasons.values()) != {BRIDGE} else None
            value, wet = stand_in.output(pair) if using else (None, [])
            if isinstance(value, bool):
                value = "ON" if value else "OFF"
            attributes = {
                "in_use": names.get(using),
                "stand_in_active": using == STAND_IN,
                "since": pair["since"] if using else None,
                "sensor": names[MAIN],
                "stand_in": names[STAND_IN],
                "sensor_problem": reasons.get(MAIN),
                "stand_in_problem": reasons.get(STAND_IN),
            }
            if pair["kind"] == stand_in.LEAK:
                attributes["leak_reported_by"] = [names[s] for s in wet]
            state = {"available": "online" if using else "offline", "state": value, "attributes": attributes}
            out.append((pair, state))
        return out

    def _side_name(self, pair: dict, side: str) -> str:
        ieee = pair[side]["ieee"]
        return _display_name(self.data["devices"].get(ieee) or {}) or ieee

    # ------------------------------------------------------------ the page and the health check

    def stand_in_rows(self, ieee: str) -> list[dict]:
        """The pairs a device is in, for its page. Caller holds the lock."""
        rows = []
        for pair in self._pairs_of(ieee):
            ready = self._stand_in_ready(pair)
            rows.append(
                {
                    **{k: pair[k] for k in ("id", "name", "kind", "using", "since")},
                    **{side: pair[side]["ieee"] for side in SIDES},
                    "why": {side: self._stand_in_reason(pair, side) if ready else None for side in SIDES},
                    # The first sensor is fine again: when it gets its job back.
                    "back_at": pair["ok_since"] + stand_in.HOLD_SECONDS
                    if pair["using"] == STAND_IN and pair["ok_since"]
                    else None,
                }
            )
        return rows

    def stand_in_problem(self, ieee: str, now: float) -> dict | None:
        """What the health check says on the first sensor, or on its stand-in once that one left the network."""
        found = None
        for pair in self._pairs_of(ieee):
            main = self.data["devices"].get(pair[MAIN]["ieee"]) or {}
            listed = pair[MAIN if main.get("status") == STATUS_ACTIVE else STAND_IN]["ieee"]
            if listed != ieee or not pair["since"] or pair["using"] == MAIN or not self._stand_in_ready(pair):
                continue
            row = {
                "none": pair["using"] is None,
                "entity": pair["name"],
                "sensor": self._side_name(pair, MAIN),
                "other": self._side_name(pair, STAND_IN),
                "seconds": max(0, int(now - _epoch(pair["since"]))),
            }
            if found is None or row["none"] > found["none"]:
                found = row
        return found

    def stand_in_choices(self, ieee: str) -> dict | None:
        """For the dialog: each reading of the device with the devices that could stand in for it."""
        with self.lock:
            record = self.data["devices"].get(ieee)
            if record is None:
                return None
            taken = {(p[MAIN]["ieee"], self._stand_in_key(p, MAIN)) for p in self.data.get(KEY) or []}
            others = [(r, self._can_pair(r)) for r in self.data["devices"].values() if r["ieee"] != ieee]
            rows = []
            for key, spec in self._can_pair(record).items():
                if (ieee, key) in taken:
                    continue
                found = [
                    {
                        "ieee": other["ieee"],
                        "key": k,
                        "name": _display_name(other) or other["ieee"],
                        "area": other.get("area") or "",
                        "near": bool(record.get("area")) and other.get("area") == record["area"],
                    }
                    for other, specs in others
                    for k, s in specs.items()
                    if s["kind"] == spec["kind"] and s["unit"] == spec["unit"]
                ]
                found.sort(key=lambda x: (not x["near"], x["name"].lower(), x["key"]))
                rows.append({"key": key, "kind": spec["kind"], "devices": found})
            return {"readings": rows, "entities": bool(self.options.get("ha_entities", True))}

    # ------------------------------------------------------------ changes from the page

    def add_stand_in(self, ieee: str, key: Any, other: Any, other_key: Any, name: Any) -> dict:
        with self.lock:
            devices = self.data["devices"]
            record = devices.get(ieee)
            if record is None:
                return {"ok": False, "error": "Unknown device"}
            spare = devices.get(other) if isinstance(other, str) else None
            mine = self._can_pair(record).get(key) if isinstance(key, str) else None
            theirs = self._can_pair(spare).get(other_key) if isinstance(other_key, str) else None
            if not mine or not theirs or spare is record:
                return {"ok": False, "error": "These two can't be paired"}
            if (mine["kind"], mine["unit"]) != (theirs["kind"], theirs["unit"]):
                return {"ok": False, "error": "Both sensors must measure the same thing in the same unit"}
            pairs = self.data.setdefault(KEY, [])
            if len(pairs) >= stand_in.MAX_PAIRS:
                return {"ok": False, "error": f"There can be at most {stand_in.MAX_PAIRS} stand-ins"}
            if any(p[MAIN]["ieee"] == ieee and self._stand_in_key(p, MAIN) == key for p in pairs):
                return {"ok": False, "error": "This reading has a stand-in already"}
            pair = {
                "id": uuid.uuid4().hex[:12],
                "name": stand_in.clean_name(name)
                or stand_in.clean_name(f"{_display_name(record) or ieee} {key.replace('_', ' ')}"),
                "kind": mine["kind"],
                "unit": mine["unit"],
                MAIN: {"ieee": ieee, "key": key},
                STAND_IN: {"ieee": other, "key": other_key},
                "using": None,
                "since": None,
                "ok_since": None,
                "seen": {},
            }
            pairs.append(pair)
            for side in SIDES:
                self._stand_in_seed(pair, side)
            self.refresh_stand_ins([pair])
            self._changed(structural=True)
        self._health_changed()
        return {"ok": True, "id": pair["id"]}

    def remove_stand_in(self, pair_id: Any) -> dict:
        with self.lock:
            pair = next((p for p in self.data.get(KEY) or [] if p["id"] == pair_id), None)
            if pair is None:
                return {"ok": False, "error": "That stand-in isn't there any more"}
            self.data[KEY].remove(pair)
            self._stand_in_odd.pop(pair["id"], None)
            self._changed(structural=True)
            self._push_stand_ins()
        self._health_changed()
        return {"ok": True}
