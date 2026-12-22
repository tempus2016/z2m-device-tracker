"""Sensors that disagree: the hourly temperature and humidity history, the Health row for a pair with
a steady gap, and the calibration that corrects it (see sensor_disagree.py for the rules).

Part of Tracker (tracker.py): these methods use its lock, data and metrics.
"""

from __future__ import annotations

import time
from typing import Any

import sensor_disagree
from health import INFO, KIND_LABELS, active_mutes
from storage import is_resting
from tracker_base import STATUS_ACTIVE, _display_name, _now, _stack_of, friendly_z2m_error

KIND = "sensor_disagree"


class DisagreeMixin:
    def _note_climate(self, ieee: str, measured: dict) -> None:
        """Add a payload's temperature and humidity to the device's hourly history."""
        for reading in sensor_disagree.READINGS:
            value = sensor_disagree.reading_of(measured, reading)
            if value is not None:
                self.metrics.add_climate(ieee, reading, value)

    def _calibration_changed(self, ieee: str, old: dict, new: dict) -> None:
        """A calibration option changed in Zigbee2MQTT: readings from before it no longer compare."""
        for reading in sensor_disagree.READINGS:
            option = sensor_disagree.option_of(reading)
            if old.get(option) != new.get(option):
                self.metrics.clear_climate(ieee, reading)

    def _can_calibrate(self, record: dict, reading: str) -> bool:
        """True for a Zigbee2MQTT device whose definition offers the calibration option, and which
        reports the reading under its own name (a thermostat's local_temperature has other settings)."""
        if _stack_of(record.get("instance")) != "z2m":
            return False
        if sensor_disagree.option_of(reading) not in (self.option_names.get(record["ieee"]) or set()):
            return False
        exposed = self.exposed.get(record["ieee"])
        return exposed is None or reading in exposed

    def _disagree_issues(self, records: list[dict], now: float) -> list[dict[str, Any]]:
        """One issue per pair of devices in the same area with a steady gap, on the one that reads higher."""
        if KIND in set(self.options.get("disabled_checks") or []):
            return []
        by_ieee = {
            r["ieee"]: r
            for r in records
            if r.get("status") == STATUS_ACTIVE
            and r.get("area")
            and not is_resting(r)
            and r.get("type") != "Coordinator"
        }
        sensors = []
        for ieee, record in by_ieee.items():
            clim = self.metrics.climate(ieee)
            if clim:
                sensors.append({"ieee": ieee, "area": record["area"], "clim": clim})
        if len(sensors) < 2:
            return []
        skip = set(self.data.get("dismissed_advice") or [])
        issues = []
        for found in sensor_disagree.find(sensors, now, skip):
            high, low = by_ieee[found["high"]], by_ieee[found["low"]]
            if KIND in active_mutes(high, now):
                continue
            reading, gap, unit = found["reading"], found["gap"], found["unit"]
            # Correct the one that reads high when it can be; else raise the other one.
            if self._can_calibrate(high, reading):
                target, offset = high, -gap
            elif self._can_calibrate(low, reading):
                target, offset = low, gap
            else:
                target, offset = None, None
            # What the option ends up as: the offset added to the calibration the device already has.
            total = None
            if target:
                current = (target.get("z2m_options") or {}).get(sensor_disagree.option_of(reading))
                total = sensor_disagree.new_calibration(current, offset, reading)
                if total is None:
                    target, offset = None, None
            other = _display_name(low) or low["ieee"]
            params = {
                "gap": gap,
                "unit": unit,
                "other": other,
                "days": found["days"],
                "reading": reading,
                "calibrate": target["ieee"] if target else None,
                "calibrate_name": (_display_name(target) or target["ieee"]) if target else None,
                "offset": offset,
                "total": total,
                "option": sensor_disagree.option_of(reading) if target else None,
            }
            issue = {
                "key": found["key"],
                "kind": KIND,
                "label": KIND_LABELS[KIND],
                "severity": INFO,
                "ieee": high["ieee"],
                "title": f"Reads {gap:.1f} {unit} above {other}",
                "detail": f"Steady for {found['days']} days, so it is an offset, not a draught. "
                "Correct one of them so both agree.",
                "msg": KIND if reading == "temperature" else f"{KIND}_{reading}",
                "params": params,
                "name": _display_name(high) or high["ieee"],
                "instance": high["instance"],
            }
            if high.get("critical"):
                issue["critical"] = True
            issues.append(issue)
        return issues

    def calibrate_disagree(self, key: str) -> dict:
        """Correct the pair's gap: add the offset to the calibration the device already has and send
        it as a Zigbee2MQTT device option (bridge/request/device/options)."""
        with self.lock:
            issue = next((i for i in self.issues if i["key"] == key and i["kind"] == KIND), None)
            params = (issue or {}).get("params") or {}
            ieee, offset, reading = params.get("calibrate"), params.get("offset"), params.get("reading")
            record = self.data["devices"].get(ieee) if ieee else None
            if issue is None:
                return {"ok": False, "error": "That gap is no longer listed"}
            if record is None or offset is None or not self._can_calibrate(record, reading):
                return {"ok": False, "error": "Neither device has a calibration option in Zigbee2MQTT"}
            option = sensor_disagree.option_of(reading)
            current = (record.get("z2m_options") or {}).get(option)
            base_topic = record["instance"]
            name = _display_name(record) or ieee
        total = sensor_disagree.new_calibration(current, offset, reading)
        if total is None:
            return {"ok": False, "error": "The calibration would be larger than a device accepts. Check the sensor."}
        try:
            result = self.request(base_topic, "device/options", {"id": ieee, "options": {option: total}}, timeout=20)
        except RuntimeError as err:
            return {"ok": False, "error": str(err)}
        if not result or result.get("status") != "ok":
            return {"ok": False, "error": friendly_z2m_error((result or {}).get("error") or "No response")}
        with self.lock:
            record = self.data["devices"].get(ieee)
            if record is not None:
                options = dict(record.get("z2m_options") or {})
                options[option] = total
                record["z2m_options"] = options
                self._add_event(
                    _now(),
                    base_topic,
                    ieee,
                    name,
                    "settings changed",
                    f"{reading.capitalize()} calibration set to {sensor_disagree.signed(total)} "
                    f"({sensor_disagree.signed(offset)}) to agree with {params.get('other') if ieee == issue['ieee'] else issue['name']}",
                )
            # Readings from before the change no longer compare: both start a fresh history.
            for one in key.rsplit(":", 1)[-1].split("|"):
                self.metrics.clear_climate(one, reading)
            self.issues = [i for i in self.issues if i["key"] != key]
            self._changed(structural=True)
        return {"ok": True, "ieee": ieee, "name": name, "option": option, "value": total, "at": time.time()}
