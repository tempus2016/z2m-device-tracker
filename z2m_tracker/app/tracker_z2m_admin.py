"""What only Zigbee2MQTT can do to a device or to itself: remove a device, interview it again, restart.

Every one is asked for by a person, one at a time. Nothing here runs by itself.

Part of Tracker (tracker.py): these methods use its lock and data.
"""

from __future__ import annotations

import logging
import time
from typing import Any

from tracker_base import STATUS_ACTIVE, _ieee, _now, _stack_of, friendly_z2m_error

_LOGGER = logging.getLogger("z2m_tracker")

# A device that leaves within this time after being removed here didn't drop off by itself.
REMOVING_SECONDS = 180
REMOVE_TIMEOUT = 40
# An interview reads every endpoint, and a device that misses a message is asked again.
INTERVIEW_TIMEOUT = 120
RESTART_TIMEOUT = 20
REMOVE_CHOICES = ("force", "block", "keep_config", "clear_cache")
NO_ANSWER = "No answer from Zigbee2MQTT. Check that it is running"


def block_list(config: Any) -> list[str]:
    """The devices Zigbee2MQTT keeps from joining, from the config in bridge/info."""
    raw = config.get("blocklist") if isinstance(config, dict) else None
    return [ieee for ieee in map(_ieee, (raw if isinstance(raw, list) else [])[:500]) if ieee]


class Z2mAdminMixin:
    """Removing a device, interviewing it again and restarting Zigbee2MQTT."""

    def _admin_target(self, ieee: str) -> tuple[dict | None, str | None]:
        """The record of a device these work on, or why not. Caller holds the lock."""
        record = self.data["devices"].get(ieee)
        if record is None or record.get("status") != STATUS_ACTIVE or record.get("type") == "Coordinator":
            return None, "Not a device in Zigbee2MQTT"
        if _stack_of(record["instance"]) != "z2m":
            return None, "Only a Zigbee2MQTT device can be changed here"
        if record["instance"] not in self.base_topics:
            return None, "This device's network isn't one the app listens to"
        return record, None

    def asked_to_leave(self, ieee: str) -> bool:
        """It was just removed from here, so it leaving is no news. Caller holds the lock."""
        return time.time() - self._removing.get(ieee, 0) < REMOVING_SECONDS

    def remove_device(self, ieee: str, raw: Any) -> dict:
        """Remove a device from Zigbee2MQTT; its history stays here.

        "can_force": it didn't answer, so it is still there, and only "force" takes it off the list."""
        choices = {key: isinstance(raw, dict) and raw.get(key) is True for key in REMOVE_CHOICES}
        with self.lock:
            record, error = self._admin_target(ieee)
            if record is None:
                return {"ok": False, "refused": True, "error": error}
            base_topic, name = record["instance"], record.get("friendly_name")
            self._removing = {k: at for k, at in self._removing.items() if time.time() - at < REMOVING_SECONDS}
            self._removing[ieee] = time.time()
        reply = None
        try:
            reply = self.request(base_topic, "device/remove", {"id": ieee, **choices}, timeout=REMOVE_TIMEOUT)
        except RuntimeError as err:
            return {"ok": False, "error": str(err)}
        finally:
            if (reply or {}).get("status") != "ok":
                with self.lock:
                    self._removing.pop(ieee, None)
        if reply is None:
            return {"ok": False, "error": NO_ANSWER}
        if reply.get("status") != "ok":
            error = friendly_z2m_error(reply.get("error"))
            return {"ok": False, "can_force": not choices["force"], "error": error}
        _LOGGER.info("Removed %s (%s) from Zigbee2MQTT (%s)", name, ieee, base_topic)
        return {"ok": True}

    def unblock_device(self, ieee: str) -> dict:
        """Let a device join again that was blocked when it was removed."""
        with self.lock:
            record = self.data["devices"].get(ieee) or {}
            base_topic = record.get("instance")
            blocked = list(self._blocked.get(base_topic) or [])
        if base_topic not in self.base_topics or ieee not in blocked:
            return {"ok": False, "refused": True, "error": "Zigbee2MQTT doesn't block this device"}
        left = [other for other in blocked if other != ieee]
        return self._change_options(base_topic, {"blocklist": left})

    def _change_options(self, base_topic: str, options: dict) -> dict:
        """Change Zigbee2MQTT's own settings: {"ok", "restart_required"} or {"ok": False, "error"}."""
        try:
            reply = self.request(base_topic, "options", {"options": options}, timeout=15)
        except RuntimeError as err:
            return {"ok": False, "error": str(err)}
        if reply is None:
            return {"ok": False, "error": NO_ANSWER}
        if reply.get("status") != "ok":
            return {"ok": False, "error": friendly_z2m_error(reply.get("error"))}
        data = reply.get("data") if isinstance(reply.get("data"), dict) else {}
        return {"ok": True, "restart_required": data.get("restart_required") is True}

    def interview(self, ieee: str) -> dict:
        """Ask a device again what it is and what it can do. Its settings and history stay."""
        with self.lock:
            record, error = self._admin_target(ieee)
            if record is None:
                return {"ok": False, "refused": True, "error": error}
            base_topic, name = record["instance"], record.get("friendly_name")
        try:
            reply = self.request(base_topic, "device/interview", {"id": ieee}, timeout=INTERVIEW_TIMEOUT)
        except RuntimeError as err:
            return {"ok": False, "error": str(err)}
        ok = (reply or {}).get("status") == "ok"
        error = None if ok else friendly_z2m_error((reply or {}).get("error") or "No response")
        with self.lock:
            self._add_event(
                _now(), base_topic, ieee, name, "interviewed again" if ok else "interview again failed", error or ""
            )
            self._changed(structural=True)
        return {"ok": ok, "error": error}

    def clear_bindings(self, ieee: str, reconfigure: bool) -> dict:
        """Delete every binding a device holds, also those Zigbee2MQTT doesn't list any more.

        That includes the ones to the coordinator, which carry the device's own reports. "reconfigure" sets
        those up again at once; "reconfigured" is False when the device missed that part."""
        with self.lock:
            record, error = self._admin_target(ieee)
            if record is None:
                return {"ok": False, "refused": True, "error": error}
            base_topic = record["instance"]
            # Marked first: Zigbee2MQTT publishes its device list before or just after it answers.
            self._unbinds[ieee] = time.time()
        reply = None
        try:
            reply = self.request(base_topic, "device/binds/clear", {"target": ieee}, timeout=40)
        except RuntimeError as err:
            return {"ok": False, "error": str(err)}
        finally:
            if (reply or {}).get("status") != "ok":
                with self.lock:
                    self._unbinds.pop(ieee, None)
        if reply is None or reply.get("status") != "ok":
            return {"ok": False, "error": friendly_z2m_error((reply or {}).get("error") or "No response")}
        with self.lock:
            record = self.data["devices"].get(ieee) or {}
            # Cleared on purpose, so nothing of it is missing.
            record["lost_bindings"], record["removed_target_bindings"] = [], []
            self._changed(structural=True)
        if not reconfigure:
            return {"ok": True}
        try:
            result = self.reconfigure(ieee)
        except RuntimeError as err:
            result = {"ok": False, "error": str(err)}
        return {"ok": True, "reconfigured": result["ok"], "error": result.get("error")}

    def read_reporting(self, ieee: str) -> dict:
        """Ask the device itself how it reports. What Zigbee2MQTT lists is what it once sent, and a device
        can have lost that. Zigbee2MQTT corrects its list with the answer, before it answers here.

        {"ok", "checked", "changed": [{"ep", "cluster", "attribute", "was", "now"}], "failed": [clusters]}"""
        with self.lock:
            record, error = self._admin_target(ieee)
            if record is None:
                return {"ok": False, "refused": True, "error": error}
            before = {(r["ep"], r["cluster"], r["attribute"]): dict(r) for r in record.get("reportings") or []}
            base_topic = record["instance"]
        if not before:
            return {"ok": False, "refused": True, "error": "Zigbee2MQTT lists no reporting for this device"}
        groups: dict[tuple[str, str], list[dict]] = {}
        for ep, cluster, attribute in before:
            groups.setdefault((ep, cluster), []).append({"attribute": attribute})
        failed, last, checked = [], "No response", 0
        for (ep, cluster), configs in groups.items():
            payload = {"id": ieee, "endpoint": int(ep) if ep.isdigit() else ep, "cluster": cluster, "configs": configs}
            try:
                reply = self.request(base_topic, "device/reporting/read", payload, timeout=20)
            except RuntimeError as err:
                return {"ok": False, "error": str(err)}
            if (reply or {}).get("status") == "ok":
                checked += len(configs)
                continue
            last = (reply or {}).get("error") or "No response"
            failed.append(cluster)
            if not checked and len(failed) == 2:
                break  # asleep or out of reach: asking on only keeps the user waiting
        if not checked:
            return {"ok": False, "error": friendly_z2m_error(last)}
        with self.lock:
            rows = (self.data["devices"].get(ieee) or {}).get("reportings") or []
            after = {(r["ep"], r["cluster"], r["attribute"]): dict(r) for r in rows}
        changed = [
            {"ep": key[0], "cluster": key[1], "attribute": key[2], "was": was, "now": after.get(key)}
            for key, was in before.items()
            if after.get(key) != was
        ]
        return {"ok": True, "checked": checked, "changed": changed, "failed": failed}

    def restart_z2m(self, base_topic: str) -> dict:
        """Restart Zigbee2MQTT. It answers first and then stops, so "ok" means it has begun."""
        if base_topic not in self.base_topics or _stack_of(base_topic) != "z2m":
            return {"ok": False, "refused": True, "error": "Unknown network"}
        try:
            reply = self.request(base_topic, "restart", {}, timeout=RESTART_TIMEOUT)
        except RuntimeError as err:
            return {"ok": False, "error": str(err)}
        if reply is None:
            return {"ok": False, "error": NO_ANSWER}
        if reply.get("status") != "ok":
            return {"ok": False, "error": friendly_z2m_error(reply.get("error"))}
        with self.lock:
            self._add_event(_now(), base_topic, "network", "Network", "restart asked for", "")
            self._changed(structural=True)
        return {"ok": True}
