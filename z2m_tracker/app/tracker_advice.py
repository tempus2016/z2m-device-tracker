"""Should I buy it? and the community firmware reports: what they read from the devices.

Part of Tracker (tracker.py): these methods use its lock and data. See model_advice.py and firmware_reports.py.
"""

from __future__ import annotations

import time
from typing import Any

import firmware_reports
import model_advice
from community import model_key, record_model
from reliability import model_reliability
from tracker_base import STATUS_ACTIVE


class AdviceMixin:
    def model_advice(self, query: Any, ratings: Any, library: Any) -> dict:
        """What is known about the models that match a search. The ratings and the battery list are passed
        in, so demo mode can show the same public data next to its invented devices."""
        with self.lock:
            live = [
                r
                for r in self.data["devices"].values()
                if r.get("status") == STATUS_ACTIVE and r.get("type") != "Coordinator" and not self.is_frozen(r)
            ]
            own = model_reliability(live, self.data["events"], time.time())
            by_ieee = {r["ieee"]: r for r in live}
            for row in own:
                records = [by_ieee[ieee] for ieee in row["ieees"]]
                row["key"] = ratings.key_for(records[0]) or model_key(*(record_model(records[0]) or ("", "")))
                about = {str(r.get(k) or "") for r in records for k in ("model_id", "manufacturer", "description")}
                row["about"] = " ".join(sorted(about))
        return model_advice.search(query, ratings.data, library, own)

    def _community_page(self, live: list[dict]) -> dict | None:
        """The page data's `community`: the ratings of your models, and what others said of their firmware.

        `offered` is about the update waiting for a device, `installed` the last one Shepherd saw installed
        on it, which is also the one it can be reported on."""
        if self.community is None:
            return None
        data = self.community.data
        offered, installed = {}, {}
        updates = firmware_reports.last_updates(self.data.get("ota_history"))
        for record in live:
            if record.get("status") != STATUS_ACTIVE:
                continue
            ieee, update = record["ieee"], record.get("update") or {}
            if update.get("state") == "available":
                said = firmware_reports.result(data, record, update.get("latest_version"))
                if said:
                    offered[ieee] = said
            if ieee in updates and firmware_reports.report_key(record):
                said = firmware_reports.result(data, record, updates[ieee]["version"])
                installed[ieee] = {**updates[ieee], "said": said}
        fetch = bool(self.options.get("community_ratings_fetch", True))
        return {
            **self.community.snapshot(live, fetch),
            "firmware": {"offered": offered, "installed": installed},
        }

    def firmware_report(self, ieee: str, choice: dict) -> dict | None:
        """The report on a device's last firmware update, to be shown and then posted by the user.

        The versions come from the update history, never from the request. None without such an update."""
        with self.lock:
            record = self.data["devices"].get(ieee)
            update = firmware_reports.last_updates(self.data.get("ota_history")).get(ieee)
            if record is None or update is None or firmware_reports.report_key(record) is None:
                return None
            return firmware_reports.build(record, update, choice)
