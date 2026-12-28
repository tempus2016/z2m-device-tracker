"""Help me fix this: gathers what is known about a device for guided_fix.py, which picks the steps.

Part of Tracker (tracker.py): these methods use its lock, data and metrics. Both only read: the page
keeps the place in the steps, and nothing here is stored.
"""

from __future__ import annotations

import time

import bluetooth as bt_source
import guided_fix
import sources
import zwave as zwave_source
from health import WIFI_WEAK_DBM, limit_of, weak_limit
from storage import is_resting
from tracker_base import STATUS_ACTIVE, _display_name, _finite, _iso_ts

WEAK_DBM = {"wifi": WIFI_WEAK_DBM, "zwave": zwave_source.WEAK_DBM, "bluetooth": bt_source.WEAK_DBM}


def _num(value) -> float | None:
    return round(value, 1) if _finite(value) else None


class GuidedFixMixin:
    def _guide_now(self, record: dict, now: float) -> dict:
        """The facts that can change while someone works on the device. Caller holds the lock."""
        ieee, protocol = record["ieee"], sources.protocol_of(record.get("instance"))
        dbm = protocol in WEAK_DBM
        summary = self.metrics.rssi_summary(ieee, now) if dbm else self.metrics.summary(ieee, now)
        avg = _num(summary.get("avg_24h" if dbm else "lqi_24h"))
        reading = _num(record.get("rssi" if dbm else "lqi"))
        bridge = (self.data.get("bridges") or {}).get(record.get("instance")) or {}
        return {
            "seen": _iso_ts(record.get("last_seen")) or None,
            "offline": record.get("availability") == "offline",
            "signal": avg if avg is not None else reading,
            "reading": reading,
            "before": _num(summary.get("avg_week" if dbm else "lqi_prev_7d")),
            "limit": WEAK_DBM[protocol] if dbm else weak_limit(record, self.options),
            "dbm": dbm,
            "level": _num(record.get("battery")),
            "network_down": bridge.get("state") == "offline",
        }

    def _guide_problem(self, record: dict) -> str | None:
        """ "offline", "weak" or None. Nothing for a device that is gone or off on purpose."""
        if (
            record["status"] != STATUS_ACTIVE
            or record.get("type") == "Coordinator"
            or self.is_frozen(record)
            or is_resting(record)
        ):
            return None
        kinds = {i["kind"] for i in self.issues if i.get("ieee") == record["ieee"]}
        return guided_fix.problem_of(record.get("availability") == "offline", kinds)

    def _guide_facts(self, record: dict, now: float) -> dict:
        """Everything plan() looks at. Caller holds the lock."""
        ieee, instance, area = record["ieee"], record.get("instance"), record.get("area")
        protocol, facts = sources.protocol_of(instance), self._guide_now(record, now)
        kinds = {i["kind"] for i in self.issues if i.get("ieee") == ieee}
        last = facts["reading"]
        battery = self.is_battery_device(record)
        via_ha = sources.via_ha(instance)

        def row(r: dict) -> dict:
            return {"ieee": r["ieee"], "name": _display_name(r) or r["ieee"]}

        others = [
            r
            for r in self.data["devices"].values()
            if r["ieee"] != ieee
            and r["status"] == STATUS_ACTIVE
            and r.get("type") != "Coordinator"
            and not self.is_frozen(r)
            and not is_resting(r)
        ]
        in_area = [r for r in others if area and r.get("area") == area]
        down = [r for r in in_area if r.get("availability") == "offline"]
        went = _iso_ts(record.get("availability_since")) if facts["offline"] else 0
        together = [
            r for r in down if went and abs(_iso_ts(r.get("availability_since")) - went) <= guided_fix.TOGETHER_SECONDS
        ]
        # Only an end device talks through one router; a router's place in a scan says little about its route.
        parent = shared = None
        link = ((record.get("routing") or {}).get("parent") or {}) if record.get("type") == "EndDevice" else {}
        router = self.data["devices"].get(link.get("ieee") or "")
        if router and router.get("status") == STATUS_ACTIVE:
            parent = {
                **row(router),
                "offline": router.get("availability") == "offline",
                "coordinator": router.get("type") == "Coordinator",
            }
            weak = {i["ieee"] for i in self.issues if i["kind"] == "weak_signal"}
            if not parent["coordinator"]:
                shared = [
                    row(r)
                    for r in others
                    if r["ieee"] in weak
                    and r.get("type") == "EndDevice"
                    and ((r.get("routing") or {}).get("parent") or {}).get("ieee") == router["ieee"]
                ]
        receiver = None
        if protocol == "bluetooth":
            source = (record.get("bluetooth") or {}).get("receiver")
            entry = (self.data.get("bt_receivers") or {}).get(source) or {}
            if entry.get("online") is False:
                receiver = {"ieee": source, "name": entry.get("name") or source}
        level_low = facts["level"] is not None and facts["level"] <= limit_of(record, self.options, "battery_percent")
        return {
            **facts,
            "problem": self._guide_problem(record),
            "protocol": protocol,
            "via_ha": via_ha,
            "battery": battery,
            "router": record.get("type") == "Router",
            "level_low": level_low,
            "low": battery and (record.get("battery_low") is True or "battery_low" in kinds or level_low),
            "weak": last is not None and last < facts["limit"],
            "dropped": "signal_drop" in kinds or guided_fix.dropped(facts["signal"], facts["before"], facts["dbm"]),
            "can_ping": self.can_ping(record) is None,
            "can_rebuild": protocol == "zwave" and self.can_rebuild(record) is None,
            "can_identify": self.identify_route(record) is not None,
            "can_reconfigure": (not via_ha or self.zha_tools(record)) and not facts["offline"],
            "area": area,
            "together": [row(r) for r in together],
            "area_down": [row(r) for r in down],
            "parent": parent,
            "shared": shared,
            "receiver_down": receiver,
            "routers_near": [
                row(r)
                for r in in_area
                if r.get("instance") == instance and r.get("type") == "Router" and r.get("availability") != "offline"
            ],
        }

    def guided_fix(self, ieee: str) -> dict | None:
        """The steps to try for this device and its state now. None for an unknown device."""
        self.flush_health()
        now = time.time()
        with self.lock:
            record = self.data["devices"].get(ieee)
            if record is None:
                return None
            facts = self._guide_facts(record, now)
            return {
                "ieee": ieee,
                "problem": facts["problem"],
                "steps": guided_fix.plan(facts),
                "now": self._guide_now(record, now),
            }

    def guided_fix_check(self, ieee: str, check: str | None, base: dict, watch: list[str]) -> dict | None:
        """What changed on the device since `base`, the "now" of an earlier answer. None for an unknown device."""
        self.flush_health()
        now = time.time()
        with self.lock:
            record = self.data["devices"].get(ieee)
            if record is None:
                return None
            facts = self._guide_now(record, now)
            devices, receivers = self.data["devices"], self.data.get("bt_receivers") or {}
            back = any(
                devices[key]["status"] == STATUS_ACTIVE and devices[key].get("availability") != "offline"
                if key in devices
                else (receivers.get(key) or {}).get("online") is True
                for key in watch
            )
            return {
                **guided_fix.progress(check, base, facts, back),
                "problem": self._guide_problem(record),
                "now": facts,
            }
