"""After a power cut: which devices come on, and changing it (see power_on.py for the settings and values).

Part of Tracker (tracker.py): these methods use its lock, data and publish.
"""

from __future__ import annotations

from time import monotonic, sleep
from typing import Any

import power_on
from storage import is_resting
from tracker_base import STATUS_ACTIVE
from tracker_commands import ANSWER_SECONDS, failures

MAX_ITEMS = 100
MAX_READS = 30
# Seconds between two messages, so a long list doesn't flood the mesh.
SEND_GAP = 0.15
# How long to wait for the devices to report the value just sent, or asked for.
CONFIRM_SECONDS = 8.0
# A device that didn't answer a read isn't asked again for this long.
READ_AGAIN = 60.0


class PowerOnMixin:
    def _note_power_on(self, record: dict, parsed: dict) -> bool:
        """Remember the power-on settings in a state message. True when one changed."""
        found = self.power_on_specs.get(record["ieee"])
        if not found:
            return False
        changed = False
        for key, setting in found["settings"].items():
            value = parsed.get(key)
            if value is None or not isinstance(value, (str, bool)) or len(str(value)) > 60:
                continue
            if not setting["access"] & power_on.STATE:
                continue
            kept = record.get("power_on")
            if not isinstance(kept, dict):
                kept = record["power_on"] = {}
            if kept.get(key) != value:
                kept[key] = value
                changed = True
        return changed

    def _power_on_values(self, record: dict) -> dict:
        """The last value of each setting. device_settings holds those received before this was kept."""
        older, kept = record.get("device_settings"), record.get("power_on")
        return {**(older if isinstance(older, dict) else {}), **(kept if isinstance(kept, dict) else {})}

    def _power_on_spec(self, record: dict | None) -> dict | None:
        """The device's settings when it belongs in the list: an active Zigbee2MQTT device on mains power."""
        if (
            record is None
            or record.get("status") != STATUS_ACTIVE
            or record.get("type") == "Coordinator"
            or record.get("instance") not in self.mqtt_topics
            or is_resting(record)
            or self.is_battery_device(record)
        ):
            return None
        return self.power_on_specs.get(record["ieee"])

    def power_on_rows(self) -> list[dict]:
        """Every light, plug and switch with what it does after a power cut. Empty when none has the setting."""
        with self.lock:
            out: list[dict] = []
            for record in self.data["devices"].values():
                spec = self._power_on_spec(record)
                if spec:
                    out += power_on.rows(record["ieee"], spec, self._power_on_values(record))
        return out if any("key" in row for row in out) else []

    def _power_on_target(self, item: Any) -> tuple[dict, dict | None, str | None]:
        """One {"ieee", "key"} from the page: (record, setting, why not). Caller holds the lock."""
        item = item if isinstance(item, dict) else {}
        record = self.data["devices"].get(str(item.get("ieee") or ""))
        spec = self._power_on_spec(record)
        setting = spec["settings"].get(str(item.get("key") or "")) if spec else None
        if record is None or setting is None:
            return record or {}, None, "This device has no such setting"
        if record.get("availability") == "offline":
            return record, setting, "The device is offline"
        return record, setting, None

    def set_power_on(self, items: Any) -> dict:
        """Send each item's value ({"ieee", "key", "value"}) with a normal set command, then wait a few seconds for
        the devices to report it. Results, one per item: "done", "same", "sent" (no answer yet), "failed" (Zigbee2MQTT says it
        couldn't, "error" says why) or "refused"."""
        if not isinstance(items, list) or not items or len(items) > MAX_ITEMS:
            return {"ok": False, "error": f"Choose 1 to {MAX_ITEMS} devices"}
        if not self.publish:
            return {"ok": False, "error": "MQTT is not connected"}
        if not self._power_on_busy.acquire(blocking=False):
            return {"ok": False, "busy": True, "error": "A change is still running. Try again in a moment."}
        tickets: list[dict] = []
        try:
            results, waiting = [], []
            for item in items:
                with self.lock:
                    record, setting, reason = self._power_on_target(item)
                    value = item.get("value") if isinstance(item, dict) else None
                    if reason is None and not power_on.accepts(setting, value):
                        reason = "The device doesn't list this value"
                    result = {"ieee": record.get("ieee"), "key": item.get("key") if isinstance(item, dict) else None}
                    results.append(result)
                    if reason:
                        result.update(result="refused", error=reason)
                        continue
                    before = self._power_on_values(record).get(item["key"])
                    result["before"] = before
                    if before == value:
                        result["result"] = "same"
                        continue
                    base_topic, name = record["instance"], record["friendly_name"]
                ticket = self._command(base_topic, name, "set", {item["key"]: value})
                if ticket is not None:
                    tickets.append(ticket)
                result["result"] = "sent"
                waiting.append((result, value, ticket))
                sleep(SEND_GAP)
            self._power_on_wait(waiting)
            for result, value, _ in waiting:
                if result["result"] in ("done", "sent"):
                    self._note_settings_sent(result["ieee"], {result["key"]: result["before"]}, {result["key"]: value})
            return {"ok": True, "results": results}
        finally:
            for ticket in tickets:
                self._command_over(ticket)
            self._power_on_busy.release()

    def _power_on_wait(self, waiting: list[tuple[dict, Any, dict | None]]) -> None:
        """Mark each result "done" once the device reports the value, or "failed" when Zigbee2MQTT says so."""
        start = monotonic()
        while waiting:
            with self.lock:
                for result, value, ticket in waiting:
                    record = self.data["devices"].get(result["ieee"]) or {}
                    if self._power_on_values(record).get(result["key"]) == value:
                        result["result"] = "done"
                    elif ticket is not None and ticket["event"].is_set():
                        why = failures(ticket["result"], [result["key"]])
                        if why:
                            result.update(result="failed", error=why[result["key"]])
            waiting = [w for w in waiting if w[0]["result"] == "sent"]
            # Its answer can take longer than a report: Zigbee2MQTT tries a few times first.
            unanswered = any(t is not None and not t["event"].is_set() for _, _, t in waiting)
            if not waiting or monotonic() - start >= (ANSWER_SECONDS if unanswered else CONFIRM_SECONDS):
                return
            sleep(0.2)

    def read_power_on(self) -> dict:
        """Ask the devices whose value was never received for it (<name>/get), a limited number at a time.
        The answers arrive as normal state messages."""
        if not self.publish:
            return {"ok": False, "error": "MQTT is not connected"}
        if not self._power_on_busy.acquire(blocking=False):
            return {"ok": False, "busy": True, "error": "A change is still running. Try again in a moment."}
        try:
            now = monotonic()
            asks, later = [], 0
            for row in self.power_on_rows():
                if row["group"] != "unknown" or not row["readable"]:
                    continue
                with self.lock:
                    record, _, reason = self._power_on_target(row)
                    topic = f"{record.get('instance')}/{record.get('friendly_name')}/get"
                if reason:
                    continue
                asked = self._power_on_asked.get((row["ieee"], row["key"]))
                if len(asks) >= MAX_READS or (asked is not None and now - asked < READ_AGAIN):
                    later += 1
                    continue
                asks.append((row["ieee"], row["key"], topic))
            for ieee, key, topic in asks:
                self._power_on_asked[(ieee, key)] = now
                self.publish(topic, {key: ""})
                sleep(SEND_GAP)
            return {"ok": True, "asked": len(asks), "later": later}
        finally:
            self._power_on_busy.release()
