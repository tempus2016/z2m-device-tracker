"""Zigbee2MQTT itself: the problems in its log, debug logging for a while, a check of what its adapter
remembers, and the converters and extensions someone added to it.

Part of Tracker (tracker.py): these methods use its lock and data.
"""

from __future__ import annotations

import logging
import re
import threading
import time
import zlib
from collections import deque
from datetime import datetime
from typing import Any

from tracker_base import STATUS_ACTIVE, _display_name, _ieee, _now, _stack_of, _text, friendly_z2m_error
from tracker_z2m_admin import NO_ANSWER
from upgrade_impact import ts as upgrade_ts

_LOGGER = logging.getLogger("z2m_tracker")

# Different lines kept per network, in memory only, and how far back a repeat is looked for.
LOG_LINES = 500
LOG_TEXT = 600
LOG_LEVELS = {"error": "error", "warning": "warning", "warn": "warning"}
_LOG_IEEE = re.compile(r"\b0x[0-9a-f]{16}\b", re.IGNORECASE)
_LOG_NAME = re.compile(r"'([^']{1,120})'")

DEBUG_MINUTES = (10, 30, 60)
DEBUG_RETRY = 60
LEVELS = ("error", "warning", "info", "debug")

# The adapters that keep a list of their routers. Others answer with every router missing.
ROUTER_CHECK_TYPE = "zstack"
ROUTER_CHECK_EVERY = 7 * 86400
ROUTER_CHECK_RETRY = 86400
# Not straight after the app starts: everything else asks Zigbee2MQTT something then.
ROUTER_CHECK_WAIT = 900
ROUTER_CHECK_TIMEOUT = 60

MAX_EXTRAS = 100
# How long after an update of Zigbee2MQTT the added code is worth a look.
EXTRAS_DAYS = 14


class Z2mSelfMixin:
    """The log, debug logging, the adapter's routers and the added code of each Zigbee2MQTT."""

    def _z2m_network(self, base_topic: str) -> bool:
        return base_topic in self.base_topics and _stack_of(base_topic) == "z2m"

    def _bridge_info(self, base_topic: str) -> dict:
        return ((self.data.get("bridges") or {}).get(base_topic) or {}).get("info") or {}

    # ------------------------------------------------------------ the log

    def _keep_log(self, base_topic: str, entry: dict) -> None:
        """Keep a warning or an error; a line that comes again counts up instead. Caller holds the lock."""
        level = LOG_LEVELS.get(str(entry.get("level") or "").lower())
        text = _text(entry.get("message"), LOG_TEXT) if level else None
        if not text:
            return
        lines = self._z2m_log.setdefault(base_topic, deque(maxlen=LOG_LINES))
        now = time.time()
        old = next((line for line in lines if line["text"] == text and line["level"] == level), None)
        if old is not None:
            lines.remove(old)
            old["n"] += 1
            old["at"] = now
            lines.append(old)
            return
        ieee = self._log_device(base_topic, text)
        lines.append({"at": now, "first": now, "level": level, "text": text, "ieee": ieee, "n": 1})

    def _log_device(self, base_topic: str, text: str) -> str | None:
        """The device a log line is about: an address in it, or a name in quotes."""
        devices = self.data["devices"]
        for address in _LOG_IEEE.findall(text):
            if (devices.get(address.lower()) or {}).get("instance") == base_topic:
                return address.lower()
        names = self.names.get(base_topic) or {}
        for name in _LOG_NAME.findall(text):
            # A device with several endpoints is written as name/endpoint.
            ieee = names.get(name) or names.get(name.rpartition("/")[0])
            if ieee in devices:
                return ieee
        return None

    def z2m_log(self, base_topic: str | None = None, ieee: str | None = None) -> list[dict] | None:
        """The kept lines of a network, or of one device, newest first. None when there is no such thing."""
        with self.lock:
            if ieee is not None:
                record = self.data["devices"].get(ieee)
                if record is None:
                    return None
                base_topic = record["instance"]
            if not self._z2m_network(base_topic or ""):
                return None
            lines = [dict(line) for line in self._z2m_log.get(base_topic) or () if ieee in (None, line["ieee"])]
        return lines[::-1]

    def clear_z2m_log(self, base_topic: str) -> dict:
        with self.lock:
            if not self._z2m_network(base_topic):
                return {"ok": False, "refused": True, "error": "Unknown network"}
            self._z2m_log.pop(base_topic, None)
        return {"ok": True}

    # ------------------------------------------------------------ debug logging for a while

    def start_debug(self, base_topic: str, minutes: Any) -> dict:
        """Let Zigbee2MQTT log everything for some minutes. end_debug puts its own level back."""
        if minutes not in DEBUG_MINUTES or isinstance(minutes, bool):
            return {"ok": False, "refused": True, "error": "Choose 10, 30 or 60 minutes"}
        with self.lock:
            if not self._z2m_network(base_topic):
                return {"ok": False, "refused": True, "error": "Unknown network"}
            level = self._bridge_info(base_topic).get("log_level")
            sessions = self.data.setdefault("debug_log", {})
            session = sessions.get(base_topic)
            if session is None and level == "debug":
                return {"ok": False, "refused": True, "error": "Debug logging is already on"}
            was = (session or {}).get("was") or (level if level in LEVELS else "info")
            # Written down before it is sent: Zigbee2MQTT keeps the level in its own settings, so a
            # restart of this app in between must not leave it on.
            sessions[base_topic] = {"until": time.time() + minutes * 60, "was": was}
            self._changed(structural=True)
        result = self._change_options(base_topic, {"advanced": {"log_level": "debug"}})
        if result["ok"]:
            return {"ok": True}
        with self.lock:
            if session is not None:
                sessions[base_topic] = session
            elif result["error"] == NO_ANSWER:
                # It may still have taken it: look at once what its level is, and put it back if so.
                sessions[base_topic]["until"] = time.time()
            else:
                sessions.pop(base_topic, None)
            self._changed(structural=True)
        return result

    def end_debug(self, base_topic: str) -> dict:
        """Put the log level back to what it was, or to info when debug was set somewhere else."""
        with self.lock:
            if not self._z2m_network(base_topic):
                return {"ok": False, "refused": True, "error": "Unknown network"}
            session = (self.data.get("debug_log") or {}).get(base_topic)
            level = (session or {}).get("was")
        result = self._change_options(base_topic, {"advanced": {"log_level": level if level in LEVELS[:3] else "info"}})
        if result["ok"]:
            with self.lock:
                (self.data.get("debug_log") or {}).pop(base_topic, None)
                self._changed(structural=True)
        return {"ok": True} if result["ok"] else result

    def check_debug(self, now: float) -> None:
        """Debug logging whose time is up: put the level back, again and again until it is."""
        due = []
        with self.lock:
            sessions = self.data.get("debug_log") or {}
            for base_topic, session in list(sessions.items()):
                until = session.get("until") if isinstance(session, dict) else None
                if not isinstance(until, (int, float)):
                    del sessions[base_topic]
                    continue
                bridge = (self.data.get("bridges") or {}).get(base_topic) or {}
                if now < until or bridge.get("state") == "offline" or not self._z2m_network(base_topic):
                    continue
                if now < self._debug_retry.get(base_topic, 0):
                    continue
                if self._bridge_info(base_topic).get("log_level") not in ("debug", None):
                    # Someone changed it in the meantime: theirs counts.
                    del sessions[base_topic]
                    self._changed(structural=True)
                    continue
                self._debug_retry[base_topic] = now + DEBUG_RETRY
                due.append(base_topic)
        for base_topic in due:
            threading.Thread(target=self._debug_over, args=(base_topic,), daemon=True).start()

    def _debug_over(self, base_topic: str) -> None:
        result = self.end_debug(base_topic)
        if result["ok"]:
            _LOGGER.info("Debug logging of Zigbee2MQTT (%s) is over", base_topic)
        else:
            _LOGGER.warning("Zigbee2MQTT (%s) still logs everything: %s", base_topic, result["error"])

    # ------------------------------------------------------------ the routers the adapter remembers

    def _router_check_works(self, base_topic: str) -> bool:
        kind = str(self._bridge_info(base_topic).get("coordinator_type") or "").lower()
        return self._z2m_network(base_topic) and kind.startswith(ROUTER_CHECK_TYPE)

    def check_routers(self, base_topic: str) -> dict:
        """Ask which routers the adapter no longer has in its memory: {"ok", "missing": [{"ieee", "name"}]}."""
        with self.lock:
            if not self._router_check_works(base_topic):
                return {
                    "ok": False,
                    "refused": True,
                    "error": "Only an adapter with a Texas Instruments chip keeps such a list",
                }
        try:
            reply = self.request(base_topic, "coordinator_check", {}, timeout=ROUTER_CHECK_TIMEOUT)
        except RuntimeError as err:
            return {"ok": False, "error": str(err)}
        if reply is None:
            return {"ok": False, "error": NO_ANSWER}
        if reply.get("status") != "ok":
            return {"ok": False, "error": friendly_z2m_error(reply.get("error"))}
        raw = reply["data"].get("missing_routers") if isinstance(reply.get("data"), dict) else None
        found = [
            _ieee(item.get("ieee_address")) for item in (raw if isinstance(raw, list) else []) if isinstance(item, dict)
        ]
        with self.lock:
            devices = self.data["devices"]
            missing = [
                {"ieee": ieee, "name": _display_name(devices[ieee])}
                for ieee in dict.fromkeys(found)
                if ieee and (devices.get(ieee) or {}).get("instance") == base_topic
            ]
            self._bridge(base_topic)["router_check"] = {"at": _now(), "missing": missing}
            self._changed(structural=True)
        return {"ok": True, "missing": missing}

    def check_routers_due(self, now: float) -> None:
        """Once a week, for each network whose adapter keeps such a list."""
        due = []
        with self.lock:
            for base_topic in self.base_topics:
                bridge = (self.data.get("bridges") or {}).get(base_topic) or {}
                if bridge.get("state") != "online" or not self._router_check_works(base_topic):
                    continue
                at = upgrade_ts((bridge.get("router_check") or {}).get("at"))
                if at is not None and now - at < ROUTER_CHECK_EVERY:
                    continue
                if now < self._router_retry.setdefault(base_topic, now + ROUTER_CHECK_WAIT):
                    continue
                self._router_retry[base_topic] = now + ROUTER_CHECK_RETRY
                due.append(base_topic)
        for base_topic in due:
            threading.Thread(target=self._routers_checked, args=(base_topic,), daemon=True).start()

    def _routers_checked(self, base_topic: str) -> None:
        result = self.check_routers(base_topic)
        if not result["ok"]:
            _LOGGER.info("The adapter's routers of %s could not be checked: %s", base_topic, result["error"])

    def router_missing_issue(self, base_topic: str, label: str) -> dict | None:
        if not self._router_check_works(base_topic):
            return None
        check = ((self.data.get("bridges") or {}).get(base_topic) or {}).get("router_check") or {}
        devices = self.data["devices"]
        missing = [
            item
            for item in check.get("missing") or []
            if (devices.get(item["ieee"]) or {}).get("status") == STATUS_ACTIVE
            and devices[item["ieee"]].get("instance") == base_topic
        ]
        if not missing:
            return None
        # The routers are part of the key: dismissing these says nothing about the next one.
        mark = zlib.crc32(",".join(sorted(item["ieee"] for item in missing)).encode())
        key = f"router_missing:{base_topic}:{mark:08x}"
        if self._advice_hidden(key):
            return None
        names = [_display_name(devices[item["ieee"]]) for item in missing]
        return {
            "key": key,
            "kind": "router_missing",
            "label": "Router the adapter forgot",
            "severity": "info",
            "ieee": f"network:{base_topic}",
            "title": "Router the adapter forgot",
            "detail": (
                f"The adapter has no record of {', '.join(names)}. Devices can lose their way through a router "
                "like that. Pair it again, without removing it first."
            ),
            "msg": "router_missing",
            "params": {"names": names, "n": len(names)},
            "name": f"{label} network",
            "instance": base_topic,
        }

    # ------------------------------------------------------------ added converters and extensions

    def _handle_extras(self, base_topic: str, kind: str, items: list) -> None:
        """bridge/converters or bridge/extensions: keep the file names. The code is not looked at."""
        names = [_text(item.get("name"), 120) for item in items[:MAX_EXTRAS] if isinstance(item, dict)]
        found = sorted({name for name in names if name})
        store = self._extras.setdefault(base_topic, {})
        if store.get(kind, []) != found:
            store[kind] = found
            self._changed(structural=True)

    def _note_external(self, base_topic: str, devices: list) -> None:
        """The devices whose support comes from an added converter, from bridge/devices."""
        found = []
        for item in devices:
            definition = item.get("definition") if isinstance(item, dict) else None
            if isinstance(definition, dict) and definition.get("source") == "external":
                found.append(_ieee(item.get("ieee_address")))
        found = [ieee for ieee in found if ieee]
        store = self._extras.setdefault(base_topic, {})
        if store.get("devices", []) != found:
            store["devices"] = found
            self._changed(structural=True)

    def custom_code_issue(self, base_topic: str, label: str, now: float) -> dict | None:
        """Zigbee2MQTT was updated and still runs code someone added: it may not fit the new version."""
        extras = self._extras.get(base_topic) or {}
        names = [*extras.get("converters", []), *extras.get("extensions", [])]
        if not names:
            return None
        for upgrade in reversed((self.data.get("upgrades") or {}).get(base_topic) or []):
            change = next((c for c in upgrade["changes"] if c["what"] == "zigbee2mqtt"), None)
            if change is not None:
                break
        else:
            return None
        at = upgrade_ts(upgrade["at"])
        if at is None or now - at > EXTRAS_DAYS * 86400:
            return None
        key = f"custom_code:{base_topic}:{change['to']}"
        if self._advice_hidden(key):
            return None
        moment = datetime.fromtimestamp(at, tz=self.local_tz)
        return {
            "key": key,
            "kind": "custom_code",
            "label": "Added code after an update",
            "severity": "info",
            "ieee": f"network:{base_topic}",
            "title": "Check your own converters",
            "detail": (
                f"Zigbee2MQTT was updated to {change['to']} ({moment.day} {moment.strftime('%b')}) and still loads "
                f"{', '.join(names)}. Look whether the devices it is for still work. Zigbee2MQTT may support them "
                "by itself by now."
            ),
            "msg": "custom_code",
            "params": {"version": change["to"], "at": upgrade["at"], "names": names},
            "name": f"{label} network",
            "instance": base_topic,
        }

    def _advice_hidden(self, key: str) -> bool:
        """The user dismissed this for good."""
        return key in (self.data.get("dismissed_advice") or [])
