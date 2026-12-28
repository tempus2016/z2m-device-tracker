"""What is plugged into a metering plug, and how that appliance is doing (see appliance_power.py for the rules).

Part of Tracker (tracker.py): these methods use its lock and data.
"""

from __future__ import annotations

import copy
import time
from typing import Any

import appliance_power
from storage import is_resting
from stuck import DEFAULT_DAYS, KEY_RE, stuck, switch_key
from tracker_base import STATUS_REMOVED, _stack_of


class ApplianceMixin:
    def set_appliance(self, ieee: str, outlet: Any, kind: Any, label: Any = None, relearn: Any = False) -> dict:
        """Say what is plugged into an outlet, or clear it (no kind). Another kind, or relearn, starts the
        learning over; another name for the same kind doesn't."""
        mark, error = appliance_power.check(kind, label)
        if error:
            return {"ok": False, "error": error}
        with self.lock:
            record = self.data["devices"].get(ieee)
            if record is None:
                return {"ok": False, "error": "Unknown device"}
            marks = record.get("appliance") or {}
            if not isinstance(outlet, str) or outlet not in {*self._outlets(record), *marks}:
                return {"ok": False, "error": "This device doesn't measure power there"}
            old = marks.get(outlet)
            if not mark:
                marks.pop(outlet, None)
            elif old and old["kind"] == mark["kind"] and relearn is not True:
                old["label"] = mark["label"]
            else:
                marks[outlet] = appliance_power.start(mark, time.time())
            if marks:
                record["appliance"] = marks
            else:
                record.pop("appliance", None)
            self._changed(structural=True)
        self._health_changed()
        return {"ok": True}

    @staticmethod
    def _outlets(record: dict) -> list[str]:
        """The outlets whose power a Zigbee2MQTT device measures, by the end of the reading's name. A phase of
        a three-phase meter isn't an outlet."""
        if _stack_of(record.get("instance")) != "z2m" or record.get("status") == STATUS_REMOVED:
            return []
        keys = [k for k in record.get("stuck_watch") or {} if k.startswith("power") and KEY_RE.match(k)]
        outlets = sorted(k.removeprefix("power") for k in keys)
        outlets = [o for o in outlets if o not in ("_a", "_b", "_c") and not o.startswith("_phase")]
        return outlets[: appliance_power.MAX_OUTLETS]

    def _note_appliances(self, record: dict, payload: dict) -> None:
        """Feed one live Zigbee2MQTT message to the marked outlets (called with the lock held)."""
        for outlet, entry in record["appliance"].items():
            key = f"power{outlet}"
            if is_resting(record):
                appliance_power.pause(entry)
            elif key in payload:
                switch = switch_key(key, payload)
                on = None if switch is None else payload[switch].upper() == "ON"
                appliance_power.observe(entry, payload[key], on, time.time())

    def appliance_state(self, record: dict, now: float) -> list[dict[str, Any]]:
        """One row per outlet: appliance_power.assess for a marked one ("resting" while the device is stored or
        off duty, "stuck" while its meter is what's wrong), only {"outlet"} for another."""
        marks = record.get("appliance") or {}
        out = []
        for outlet in sorted({*self._outlets(record), *marks}):
            entry = marks.get(outlet)
            if not entry:
                out.append({"outlet": outlet})
                continue
            watch = record.get("stuck_watch") or {}
            power = watch.get(f"power{outlet}") or {}
            found = appliance_power.assess(entry, now, power.get("since"))
            if is_resting(record):
                found["state"] = "resting"
            elif found["state"] in appliance_power.PROBLEMS and self._meter_stuck(watch, outlet, now):
                found["state"] = "stuck"
            out.append({"outlet": outlet, **found})
        return out

    def _meter_stuck(self, watch: dict, outlet: str, now: float) -> bool:
        """The Measurement stuck check has this outlet's meter: one cause, one problem."""
        if not self.options.get("stuck_measurement_enabled", True):
            return False
        days = int(self.options.get("stuck_measurement_days", DEFAULT_DAYS))
        load = {f"{name}{outlet}" for name in ("power", "current", "energy")}
        return any(item["key"] in load for item in stuck(watch, now, days))

    @staticmethod
    def appliance_marks(record: dict) -> dict[str, dict]:
        """What the user set, without what was learned (the settings file)."""
        return {o: {"kind": e["kind"], "label": e["label"]} for o, e in (record.get("appliance") or {}).items()}

    @staticmethod
    def _put_appliance_marks(record: dict, marks: dict[str, dict]) -> None:
        """Take over marks from a settings file; the same kind keeps what was learned here."""
        old, new = record.get("appliance") or {}, {}
        for outlet, mark in marks.items():
            known = old.get(outlet)
            same = known and known["kind"] == mark["kind"]
            new[outlet] = {**known, "label": mark["label"]} if same else appliance_power.start(mark, time.time())
        if new:
            record["appliance"] = new
        else:
            record.pop("appliance", None)

    @staticmethod
    def _carry_appliances(old: dict, new: dict, keep_old: bool) -> bool:
        """The appliance stays where it is and its normal with it: the new plug takes over what was learned."""
        if not old.get("appliance"):
            return False
        new["appliance"] = copy.deepcopy(old["appliance"])
        for entry in new["appliance"].values():
            appliance_power.pause(entry)
            entry.pop("off", None)
        if not keep_old:
            old.pop("appliance")
        return True
