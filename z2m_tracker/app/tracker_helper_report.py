"""Report for a helper: hands one device or one network to helper_report.py, which picks what to show.

Part of Tracker (tracker.py): these methods use its lock, data and metrics.
"""

from __future__ import annotations

import time

import helper_report
import sources
from health import DEFAULT_WEAK_LQI, HOP_DAYS, limit_of
from tracker_base import hop_summary

DBM_PROTOCOLS = ("wifi", "zwave", "bluetooth")


class HelperReportMixin:
    def _report_names(self) -> list[str]:
        """Every name used in this home, now or before: none of them may show up in a device's own text."""
        names: set[str] = set()
        for record in self.data["devices"].values():
            names.update(str(record.get(key) or "") for key in ("friendly_name", "ha_name", "area"))
            names.update(str(old.get("name") or "") for old in record.get("names") or [] if isinstance(old, dict))
        names.update(topic for topic in self.base_topics if sources.stack_of(topic) == "z2m")
        return sorted(names - {""})

    def _report_network(self, instance: str) -> dict:
        bridge = (self.data.get("bridges") or {}).get(instance) or {}
        channel = next((n["channel"] for n in self._zigbee_channels() if n["topic"] == instance), None)
        scan = (self.data.get("networkmap") or {}).get(instance) or {}
        return {
            "label": sources.REGISTRY[sources.stack_of(instance)].label,
            "info": bridge.get("info") or {},
            "channel": channel,
            **{key: bridge.get(key) for key in ("state", "since", "outages", "restarts")},
            "scanned_at": scan.get("scanned_at"),
        }

    def helper_report(self, env: dict, hosts: list[str], *, ieee: str = "", instance: str = "") -> str | None:
        """The report as Markdown, about `ieee` or else the whole network `instance`. None when unknown."""
        now = time.time()
        with self.lock:
            record = self.data["devices"].get(ieee) if ieee else None
            if ieee:
                instance = (record or {}).get("instance") or ""
            if (ieee and record is None) or (not ieee and instance not in self.base_topics):
                return None
            devices = {i: r for i, r in self.data["devices"].items() if r.get("instance") == instance}
            clean = helper_report.Cleaner(self._report_names(), hosts)
            issues = [i for i in self.issues if i.get("ieee") in devices or i.get("instance") == instance]
            net = self._report_network(instance)
            by_dbm = sources.protocol_of(instance) in DBM_PROTOCOLS
            if record is not None:
                rows = self._hop_rows(record, now)
                return helper_report.device_report(
                    ieee,
                    devices,
                    issues,
                    self.metrics.summary(ieee, now),
                    net,
                    env,
                    clean,
                    now,
                    dbm=self.metrics.rssi_summary(ieee, now) if by_dbm else None,
                    limit=limit_of(record, self.options, "weak_lqi") or DEFAULT_WEAK_LQI,
                    hops={"changes": hop_summary(rows)["changes"], "scans": len(rows), "days": HOP_DAYS},
                )
            return helper_report.network_report(
                devices,
                issues,
                {i: self.page_summary(i, now) for i in devices},
                net,
                env,
                clean,
                now,
                dbm={i: self.metrics.rssi_summary(i, now) for i in devices} if by_dbm else None,
                limits={i: limit_of(r, self.options, "weak_lqi") or DEFAULT_WEAK_LQI for i, r in devices.items()},
                incidents=[x for x in self.incidents() if x.get("instance") == instance],
            )
