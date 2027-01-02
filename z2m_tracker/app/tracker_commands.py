"""Commands to a device that Zigbee2MQTT answers: <name>/request/set and <name>/request/get (2.15 and newer).

An older one takes the plain <name>/set and says nothing, so the device's next message is all there is.
An answer isn't certain either: Zigbee2MQTT gives none to a name it doesn't know.

Part of Tracker (tracker.py): these methods use its lock, data and publish.
"""

from __future__ import annotations

import threading
import uuid
from typing import Any

from tracker_base import _text, _z2m_version, friendly_z2m_error

# <name>/request/set, which is answered, came with this version.
SET_ANSWER_MIN_Z2M = (2, 15)
# An answer comes after Zigbee2MQTT's own tries: a device that doesn't respond takes the longest.
ANSWER_SECONDS = 20.0


def failures(result: Any, keys: list[str]) -> dict[str, str]:
    """What of these settings failed and why, from an answer. {} when all went well.

    Zigbee2MQTT names each one that failed in error_details; without that, all of them count as failed."""
    if not isinstance(result, dict) or result.get("status") == "ok":
        return {}
    details = result.get("error_details")
    named = {k: v for k, v in details.items() if k in keys} if isinstance(details, dict) else {}
    found = named or dict.fromkeys(keys, result.get("error"))
    return {key: friendly_z2m_error(_text(why, 300) or "No response") for key, why in found.items()}


class CommandsMixin:
    """Sending a command and keeping what Zigbee2MQTT answers."""

    def _answers_commands(self, base_topic: str) -> bool:
        """Caller holds the lock."""
        info = ((self.data.get("bridges") or {}).get(base_topic) or {}).get("info") or {}
        return (_z2m_version(info.get("version")) or (0, 0)) >= SET_ANSWER_MIN_Z2M

    def _command(self, base_topic: str, name: str, verb: str, payload: dict) -> dict | None:
        """Send {"key": value} to a device ("set") or ask for it ("get"). Returns a ticket whose "event" is set
        once "result" holds the answer, or None when this Zigbee2MQTT gives none. End it with _command_over."""
        ticket = None
        with self.lock:
            if self._answers_commands(base_topic):
                ticket = {"event": threading.Event(), "result": None, "key": f"z2mt-{uuid.uuid4().hex[:10]}"}
                self._pending[ticket["key"]] = ticket
        if ticket is None:
            self.publish(f"{base_topic}/{name}/{verb}", payload)
            return None
        try:
            self.publish(f"{base_topic}/{name}/request/{verb}", {**payload, "transaction": ticket["key"]})
        except Exception:
            self._command_over(ticket)
            raise
        return ticket

    def _command_over(self, ticket: dict | None) -> None:
        if ticket is not None:
            with self.lock:
                self._pending.pop(ticket["key"], None)
