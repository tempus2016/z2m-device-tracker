"""Requests to Zigbee2MQTT: reconfigure, scans, pings, pairing, rename, firmware updates.

Part of Tracker (tracker.py): these methods use its lock, data and metrics.
"""

from __future__ import annotations

import logging
import re
import threading
import time
import uuid
from collections.abc import Callable
from datetime import datetime, timezone
from time import monotonic as _monotonic
from typing import Any

import binding as binding_engine
import touchlink
from install_code import check_install_code, redact
from matter import MATTER_INSTANCE
from tracker_base import (
    PAIRING_OPEN_ALERT,
    PERMIT_HINT_SECONDS,
    PERMIT_ORIGIN_TEXT,
    PING_GRACE,
    PING_MIN_Z2M,
    PING_SPACING,
    PING_TIMEOUT,
    STATUS_ACTIVE,
    _loads,
    _now,
    _permit_opening,
    _stack_of,
    _text,
    _z2m_version,
    friendly_z2m_error,
    name_problem,
)
from zha_control import NOT_ALLOWED, ZHA
from zwave import ZWAVE_INSTANCE

_LOGGER = logging.getLogger("z2m_tracker")


def _ep(ep: str) -> int | str:
    """An endpoint as Zigbee2MQTT wants it: a number, or its name when it has no number."""
    return int(ep) if ep.isdigit() else ep


class ActionsMixin:
    # --------------------------------------------------------- binding helper

    def _binding_request(self, base_topic: str, path: str, payload: dict) -> dict:
        """Send a bind/unbind request; ok only when Zigbee2MQTT bound every cluster."""
        try:
            result = self.request(base_topic, path, payload, timeout=30)
        except RuntimeError as err:
            return {"ok": False, "error": str(err)}
        if result is None:
            return {
                "ok": False,
                "error": "No answer from Zigbee2MQTT yet. A sleeping device may still finish: check again in a minute.",
            }
        if result.get("status") != "ok":
            return {
                "ok": False,
                "error": friendly_z2m_error((result or {}).get("error") or "No response from Zigbee2MQTT"),
            }
        failed = [str(c) for c in (result.get("data") or {}).get("failed") or []]
        if failed:
            names = ", ".join(binding_engine.CONTROL_CLUSTERS.get(c, c) for c in failed)
            return {"ok": False, "error": f"Zigbee2MQTT couldn't set up: {names}"}
        return {"ok": True, "error": None}

    def bind(self, ieee: str, target: str, from_ep: str, to_ep: str | None, clusters: list[str]) -> dict:
        """Bind ieee's from_ep to a device (bare ieee + to_ep) or a group ("group:<id>"), after checking the
        binding engine still offers exactly that. Nothing is sent when it doesn't."""
        with self.lock:
            record = self.data["devices"].get(ieee)
            view = self.binding_views().get(ieee)
            if record is None or view is None:
                return {"ok": False, "refused": True, "error": "This device can't control other devices"}
            name = record.get("friendly_name") or ieee
            base_topic = record["instance"]
            clusters = [str(c) for c in clusters]
            if not binding_engine.can_bind(view, target, str(from_ep), to_ep, clusters):
                known = any(t["target"] == target for t in view.get("targets") or [])
                error = (
                    "Those controls can't be bound between these two devices"
                    if known
                    else f"That device or group can no longer be controlled by {name}"
                )
                return {"ok": False, "refused": True, "error": error}
            payload: dict[str, Any] = {"from": ieee, "from_endpoint": _ep(from_ep)}
            if target.startswith("group:"):
                # Zigbee2MQTT only accepts a group's friendly name as a bind target, not its ID.
                group_name = self.groups.get(base_topic, {}).get(target.split(":", 1)[1])
                if not group_name:
                    return {
                        "ok": False,
                        "refused": True,
                        "error": f"That device or group can no longer be controlled by {name}",
                    }
                payload["to"] = group_name
            else:
                payload["to"] = target
                payload["to_endpoint"] = _ep(str(to_ep))
            payload["clusters"] = clusters
        return self._binding_request(base_topic, "device/bind", payload)

    def unbind(self, ieee: str, target: str, from_ep: str) -> dict:
        """Remove every binding from ieee's from_ep to target ("<ieee>/<ep>" or "group:<id>") in one request.
        The coordinator's bindings are refused: they are how Home Assistant hears the device."""
        with self.lock:
            record = self.data["devices"].get(ieee)
            if record is None or record.get("status") != STATUS_ACTIVE:
                return {"ok": False, "refused": True, "error": "Device is not active in Zigbee2MQTT"}
            if self._is_coordinator_target({"target": target}):
                return {
                    "ok": False,
                    "refused": True,
                    "error": "The coordinator binding is how Home Assistant hears this device, so it stays",
                }
            clusters = [
                b["cluster"]
                for b in record.get("bindings") or []
                if b.get("ep") == str(from_ep) and b.get("target") == target
            ]
            if not clusters:
                return {"ok": False, "refused": True, "error": "That binding is already gone"}
            order = list(binding_engine.CONTROL_CLUSTERS)
            clusters.sort(key=lambda c: order.index(c) if c in order else len(order))
            base_topic = record["instance"]
            payload: dict[str, Any] = {"from": ieee, "from_endpoint": _ep(str(from_ep))}
            if target.startswith("group:"):
                gid = target.split(":", 1)[1]
                payload["to"] = self.groups.get(base_topic, {}).get(gid) or int(gid)
            else:
                to_ieee, _, to_ep = target.partition("/")
                payload["to"] = to_ieee
                if to_ep.isdigit():
                    payload["to_endpoint"] = int(to_ep)
            payload["clusters"] = clusters
            # Marked first: Zigbee2MQTT may publish bridge/devices before it answers.
            self._unbinds[ieee] = time.time()
        result = self._binding_request(base_topic, "device/unbind", payload)
        if not result["ok"]:
            with self.lock:
                self._unbinds.pop(ieee, None)
        return result

    def clear_removed_target_bindings(self, ieee: str, keys: list[str] | None = None) -> dict:
        """Remove bindings that still point at a removed device, straight from the device's binding table.

        Zigbee2MQTT's device/unbind needs a target it knows, so each one goes out as a raw ZDO
        Unbind_req (0x0022) through bridge/request/action. A device that answers NO_ENTRY had already
        dropped it, which counts as done. keys limits it to those bindings; None clears all of them."""
        with self.lock:
            record = self.data["devices"].get(ieee)
            if record is None or record.get("status") != STATUS_ACTIVE or not record.get("instance"):
                return {"ok": False, "refused": True, "error": "Device is not active in Zigbee2MQTT"}
            wanted = [
                dict(b) for b in record.get("removed_target_bindings") or [] if keys is None or b.get("key") in keys
            ]
            if not wanted:
                return {"ok": False, "refused": True, "error": "Those bindings are already gone"}
            address = self.addresses.get(ieee)
            if not address:
                return {"ok": False, "error": "Zigbee2MQTT hasn't listed this device's network address yet"}
            version = _z2m_version(
                ((self.data.get("bridges") or {}).get(record["instance"]) or {}).get("info", {}).get("version")
            )
            if version is not None and version < PING_MIN_Z2M:
                return {"ok": False, "refused": True, "error": "Clearing these needs Zigbee2MQTT 2.7 or newer"}
            base_topic = record["instance"]
            name = record.get("friendly_name") or ieee
            nwk = address["nwk"]
        cleared: list[str] = []
        errors: list[str] = []
        for binding in wanted:
            target_ieee, _, target_ep = (binding.get("target") or "").partition("/")
            cluster = binding_engine.cluster_id(str(binding.get("cluster") or ""))
            ep = str(binding.get("ep") or "")
            if cluster is None or not ep.isdigit() or not target_ep.isdigit():
                errors.append(f"{binding.get('label') or binding['key']}: unknown cluster or endpoint")
                continue
            params = {
                "ieee_address": ieee,
                "network_address": nwk,
                "profile_id": 0,
                "cluster_key": 0x0022,
                "zdo_params": [ieee, int(ep), cluster, 0x03, target_ieee, 0, int(target_ep)],
                "timeout": PING_TIMEOUT * 1000,
            }
            try:
                result = self.request(
                    base_topic, "action", {"action": "raw", "params": params}, timeout=PING_TIMEOUT + PING_GRACE
                )
            except RuntimeError as err:
                errors.append(str(err))
                break
            raw = str((result or {}).get("error") or "")
            if result is None:
                errors.append("No answer: a sleeping device has to be woken first (press a button on it)")
            elif result.get("status") != "ok":
                if "NO_ENTRY" in raw.upper():
                    cleared.append(binding["key"])
                else:
                    errors.append(friendly_z2m_error(raw or "No response from Zigbee2MQTT"))
            else:
                # Zigbee2MQTT passes the ZDO answer on as [status, payload]: 0 SUCCESS, 0x88 NO_ENTRY.
                data = result.get("data")
                status = data[0] if isinstance(data, list) and data and isinstance(data[0], int) else 0
                if status in (0x00, 0x88):
                    cleared.append(binding["key"])
                else:
                    errors.append(f"The device refused (ZDO status 0x{status:02x})")
        with self.lock:
            rec = self.data["devices"].get(ieee)
            if rec is not None:
                done = set(cleared)
                rec["removed_target_bindings"] = [
                    b for b in rec.get("removed_target_bindings") or [] if b.get("key") not in done
                ]
                self._add_event(
                    _now(),
                    base_topic,
                    ieee,
                    name,
                    "bindings cleared" if not errors else "clearing bindings failed",
                    f"{len(cleared)} of {len(wanted)} removed" + (f": {errors[0]}" if errors else ""),
                )
                self._changed(structural=True)
        ok = not errors
        return {"ok": ok, "cleared": len(cleared), "error": None if ok else errors[0]}

    # --------------------------------------------------------- MQTT requests

    def request(
        self,
        base_topic: str,
        path: str,
        payload: dict,
        timeout: float = 30.0,
        keep_waiting: Callable[[], float | None] | None = None,
    ) -> dict | None:
        """Send a request to Zigbee2MQTT and wait for its answer (None when none came).

        keep_waiting is asked each time the wait runs out: seconds to wait longer for the same
        answer, or None to give up."""
        if not self.publish:
            raise RuntimeError("MQTT is not connected")
        if base_topic not in self.base_topics:
            # A frozen device's network: nothing there to answer, and nothing is sent to it.
            raise RuntimeError("This device's network isn't one the app listens to")
        transaction = f"z2mt-{uuid.uuid4().hex[:10]}"
        waiter = {"event": threading.Event(), "result": None}
        changes = self._before_change(base_topic, path, payload)
        with self.lock:
            self._pending[transaction] = waiter
        try:
            self.publish(f"{base_topic}/bridge/request/{path}", {**payload, "transaction": transaction})
            while not waiter["event"].wait(timeout):
                timeout = keep_waiting() if keep_waiting else None
                if not timeout:
                    break
            if changes and (waiter["result"] or {}).get("status") == "ok":
                self._note_changes(base_topic, changes, waiter["result"])
            return waiter["result"]
        finally:
            with self.lock:
                self._pending.pop(transaction, None)

    def reconfigure(self, ieee: str) -> dict:
        with self.lock:
            record = self.data["devices"].get(ieee)
            if record is None or record["status"] != STATUS_ACTIVE:
                return {"ok": False, "error": "Device is not active in Zigbee2MQTT"}
            base_topic = record["instance"]
            name = record["friendly_name"]
        result = self.request(base_topic, "device/configure", {"id": ieee}, timeout=40)
        ok = bool(result and result.get("status") == "ok")
        raw = None if ok else ((result or {}).get("error") or "No response from Zigbee2MQTT")
        error = None if ok else friendly_z2m_error(raw)
        self.note_reconfigured(ieee, error, base_topic, name)
        return {"ok": ok, "error": error, "detail": raw}

    def note_reconfigured(
        self, ieee: str, error: str | None, base_topic: str | None = None, name: str | None = None
    ) -> None:
        """A reconfigure ended: for the device's history, and its readings are counted again."""
        with self.lock:
            record = self.data["devices"].get(ieee) or {}
            self._add_event(
                _now(),
                base_topic or record.get("instance"),
                ieee,
                name or record.get("friendly_name"),
                "reconfigure failed" if error else "reconfigured",
                error or "",
            )
            if not error:
                for reading in (record.get("readings") or {}).values():
                    reading["reports"] = 0
            self._changed(structural=True)

    def scan_networkmap(self, base_topic: str | None = None, timeout: float = 3600, cause: dict | None = None) -> dict:
        """Ask Zigbee2MQTT for the network map. `cause` is the change an automatic scan follows
        (scan_after_change.py); the scan record keeps it as `reason` and `trigger`."""
        topics = [base_topic] if base_topic else list(self.mqtt_topics)
        results = {}
        for topic in topics:
            with self.lock:
                if cause:
                    self._scan_cause[topic] = cause
                self.data["networkmap"].setdefault(topic, {})["running_since"] = _now()
                self._changed(structural=True)
            result = self.request(topic, "networkmap", {"type": "raw", "routes": False}, timeout=timeout)
            with self.lock:
                self.data["networkmap"].setdefault(topic, {}).pop("running_since", None)
                # The answer was taken in under this lock; one that comes after the time limit is a plain scan.
                self._scan_cause.pop(topic, None)
                if result is None:
                    self.data["networkmap"][topic].update({"scanned_at": _now(), "status": "timeout"})
                self._changed(structural=True)
            results[topic] = (result or {}).get("status", "timeout")
        return results

    # --------------------------------------------------------------- identify

    def identify_route(self, record: dict) -> str | None:
        """How to make this device blink or beep: "z2m" (it exposes identify), "ha" (Home Assistant has an
        Identify button for it), or None. Caller holds the lock."""
        if record.get("status") != STATUS_ACTIVE or record.get("frozen") or not record.get("instance"):
            return None
        ieee = record["ieee"]
        if record["instance"] in self.mqtt_topics and "identify" in self.exposed.get(ieee, ()):
            return "z2m"
        return "ha" if ieee in self.ha_identify else None

    def identify(self, ieee: str) -> dict:
        """Ask a Zigbee2MQTT device to identify itself: {"identify": "identify"} on its set topic. Zigbee2MQTT
        doesn't answer, so ok means sent. Devices identified through Home Assistant go through main.py."""
        with self.lock:
            record = self.data["devices"].get(ieee)
            if record is None or self.identify_route(record) != "z2m":
                return {"ok": False, "refused": True, "error": "This device can't identify itself"}
            if not self.publish:
                return {"ok": False, "error": "MQTT is not connected"}
            topic = f"{record['instance']}/{record['friendly_name']}/set"
        self.publish(topic, {"identify": "identify"})
        return {"ok": True, "error": None}

    # ------------------------------------------------------------------- ping

    def can_ping(self, record: dict) -> str | None:
        """Why this device can't be pinged, or None if it can. Caller holds the lock."""
        if record["status"] != STATUS_ACTIVE or not record.get("instance"):
            return "Device is not active in Zigbee2MQTT"
        if record.get("type") == "Coordinator":
            return "The coordinator can't be pinged"
        if record["instance"] == MATTER_INSTANCE:
            # Asked through Home Assistant (matter/ping_node, main.py), which pings the node's IP addresses.
            return None if record["ieee"] in self.ha_device_ids else "Home Assistant hasn't linked this device yet"
        if record["instance"] == ZWAVE_INSTANCE:
            return self.can_ping_zwave(record)
        if self.is_battery_device(record):
            return "Battery devices sleep, so they can't be pinged"
        if record["instance"] == ZHA:
            # Asked through Home Assistant (zha_devices.py). ZHA says "Battery or Unknown" when it isn't sure.
            if not self.zha_tools(record):
                return NOT_ALLOWED
            mains = str(record.get("power_source") or "").startswith("Mains")
            return None if mains else "ZHA doesn't say that this device runs on mains power"
        if record["ieee"] not in self.addresses:
            return "Zigbee2MQTT hasn't listed this device's network address yet"
        version = _z2m_version(
            ((self.data.get("bridges") or {}).get(record["instance"]) or {}).get("info", {}).get("version")
        )
        if version is not None and version < PING_MIN_Z2M:
            return "Ping needs Zigbee2MQTT 2.7 or newer"
        return None

    def ping(self, ieee: str) -> dict:
        """Read genBasic zclVersion from a mains device and time the reply.

        Returns {"ok": True, "ms": n}, {"ok": False, "timeout": True, ...} when the device didn't answer
        within PING_TIMEOUT seconds, or {"ok": False, "error": ...} when it couldn't be asked at all.
        Read-only: nothing is written to the device and Z2M's stored state isn't touched.
        """
        if self.instance_of(ieee) == ZWAVE_INSTANCE and self.zwave_ping:
            return self.zwave_ping(ieee)
        with self.lock:
            record = self.data["devices"].get(ieee)
            if record is None:
                return {"ok": False, "error": "Unknown device"}
            if record.get("instance") == MATTER_INSTANCE:
                return {"ok": False, "error": "Matter devices are pinged through Home Assistant"}
            if record.get("instance") == ZHA:
                return {"ok": False, "error": "ZHA devices are pinged through Home Assistant"}
            problem = self.can_ping(record)
            if problem:
                return {"ok": False, "error": problem}
            base_topic = record["instance"]
            address = dict(self.addresses[ieee])
        params = {
            "ieee_address": ieee,
            "network_address": address["nwk"],
            "dst_endpoint": address["ep"],
            "cluster_key": "genBasic",
            "zcl": {"frame_type": 0, "direction": 0, "command_key": "read", "payload": [{"attrId": 0}]},
            "timeout": PING_TIMEOUT * 1000,
        }
        started = _monotonic()
        # Z2M answers with an error once its own 10 s timeout runs out; the extra seconds cover the round trip.
        result = self.request(
            base_topic, "action", {"action": "raw", "params": params}, timeout=PING_TIMEOUT + PING_GRACE
        )
        ms = round((_monotonic() - started) * 1000)
        if result is None:
            return {"ok": False, "timeout": True, "seconds": PING_TIMEOUT, "detail": "No response from Zigbee2MQTT"}
        if result.get("status") == "ok":
            return {"ok": True, "ms": ms}
        raw = str(result.get("error") or "")
        if raw.startswith("Invalid") or "assert" in raw.lower():
            return {"ok": False, "error": f"Zigbee2MQTT refused the ping: {raw[:200]}"}
        return {"ok": False, "timeout": True, "seconds": PING_TIMEOUT, "detail": raw[:300]}

    def ping_routers(self, wait: Callable[[float], Any]) -> dict[str, int]:
        """Nightly: ping every active, online, mains router once, one at a time, and store the reply time.

        `wait(seconds)` sleeps between pings and returns True to stop early (main.py passes stop_event.wait).
        """
        with self.lock:
            targets = [
                r["ieee"]
                for r in self.data["devices"].values()
                if r.get("type") == "Router"
                and r.get("availability") != "offline"
                and r.get("instance") in self.mqtt_topics
                and self.can_ping(r) is None
            ]
        counts = {"replied": 0, "no_reply": 0, "skipped": 0}
        for index, ieee in enumerate(targets):
            if index and wait(PING_SPACING):
                break
            result = self.ping(ieee)
            if result.get("ok"):
                self.metrics.add_ping(ieee, result["ms"])
                counts["replied"] += 1
            elif result.get("timeout"):
                self.metrics.add_ping(ieee, None)
                counts["no_reply"] += 1
            else:
                counts["skipped"] += 1
        return counts

    def _handle_permit_request(self, base_topic: str, text: str) -> None:
        """Someone published bridge/request/permit_join. Remember it if it opens pairing and isn't ours."""
        try:
            payload = _loads(text)
        except ValueError:
            payload = text
        transaction = str(payload.get("transaction") or "") if isinstance(payload, dict) else ""
        if transaction in self._pending or transaction.startswith("z2mt-") or not _permit_opening(payload):
            return
        device = _text(payload.get("device")) if isinstance(payload, dict) else None
        self._permit_hint[base_topic] = {"origin": "mqtt", "at": time.time(), "device": device}

    def _permit_opened(self, base_topic: str, known_closed: bool) -> None:
        """Z2M reports pairing open and we hadn't seen it open: work out what opened it."""
        hint = self._permit_hint.pop(base_topic, None)
        if hint and time.time() - hint["at"] <= PERMIT_HINT_SECONDS:
            origin, device = hint["origin"], hint.get("device")
        else:
            # Closed a moment ago and no MQTT request: the frontend (it talks to Z2M over its websocket).
            # Open when we first hear from Z2M: we can't tell who opened it.
            origin, device = ("frontend" if known_closed else None), None
        self.permit_meta[base_topic] = {"since": time.time(), "origin": origin, "device": device}

    def _z2m_major(self, base_topic: str) -> int | None:
        version = str((self._bridge(base_topic).get("info") or {}).get("version") or "")
        match = re.match(r"(\d+)\.", version)
        return int(match.group(1)) if match else None

    def permit_payload(self, base_topic: str, seconds: int) -> dict[str, Any]:
        """bridge/request/permit_join payload: 1.x wants {"value": bool, "time"}, 2.x only {"time"} (0 closes)."""
        if self._z2m_major(base_topic) == 1:
            return {"value": True, "time": seconds} if seconds else {"value": False}
        return {"time": seconds}

    def pairing_open_issue(self, base_topic: str, now: float) -> dict | None:
        """The pairing_open network issue, or None while pairing is closed or only briefly open by us."""
        permit = self.permit.get(base_topic) or {}
        meta = self.permit_meta.get(base_topic)
        if not permit.get("on") or meta is None:
            return None
        age = max(0.0, now - meta["since"])
        origin = meta.get("origin")
        if age < PAIRING_OPEN_ALERT and origin in ("app", None):
            return None
        mins = max(1, round(age / 60))
        left = None
        if permit.get("end"):
            try:
                left = datetime.fromisoformat(permit["end"]).timestamp() - now
            except ValueError:
                left = None
            if left is not None and left <= 0:
                left = None
        label = (
            "Main"
            if base_topic == "zigbee2mqtt"
            else base_topic.replace("zigbee2mqtt_", "").replace("_", " ").capitalize()
        )
        parts = [f"Open for {mins} min"]
        if origin in PERMIT_ORIGIN_TEXT:
            parts.append(PERMIT_ORIGIN_TEXT[origin])
        if meta.get("device"):
            parts.append(f"only through {meta['device']}")
        if left is not None:
            parts.append(f"closes by itself in {max(1, round(left / 60))} min")
        accepted = (
            f"has accepted new devices for {mins} minute{'' if mins == 1 else 's'}"
            if age >= 60
            else "is accepting new devices"
        )
        return {
            "key": f"pairing_open:{base_topic}",
            "kind": "pairing_open",
            "label": "Pairing open",
            "severity": "warning",
            "ieee": f"network:{base_topic}",
            "title": "Pairing open",
            "detail": " · ".join(parts),
            "msg": "pairing_open",
            "params": {
                "seconds": int(age),
                "origin": origin,
                "device": meta.get("device"),
                "left": int(left) if left is not None else None,
            },
            "notify_title": "Zigbee pairing still open",
            "notify_message": f"{label} network {accepted}. Close it if you're not pairing anything.",
            "name": f"{label} network",
            "instance": base_topic,
        }

    def start_pairing(self, base_topic: str, seconds: int, via: str | None = None, target: str | None = None) -> dict:
        seconds = max(0, min(254, int(seconds)))
        with self.lock:
            payload = self.permit_payload(base_topic, seconds)
        via_name = None
        if via and seconds:
            with self.lock:
                router = self.data["devices"].get(via)
                if (
                    router is None
                    or router.get("instance") != base_topic
                    or router.get("type") not in ("Router", "Coordinator")
                    or router["status"] != STATUS_ACTIVE
                ):
                    return {"ok": False, "error": "Choose a router or the coordinator on this network"}
                via_name = router.get("friendly_name") or (
                    "Coordinator" if router.get("type") == "Coordinator" else via
                )
            payload["device"] = "Coordinator" if router.get("type") == "Coordinator" else via_name
        if seconds:
            with self.lock:
                self._permit_hint[base_topic] = {"origin": "app", "at": time.time(), "device": payload.get("device")}
        result = self.request(base_topic, "permit_join", payload, timeout=15)
        ok = bool(result and result.get("status") == "ok")
        with self.lock:
            if ok and seconds:
                self.pairing_sessions[base_topic] = {
                    "started": _now(),
                    "seconds": seconds,
                    "active": True,
                    "joined": [],
                    "via": via,
                    "via_name": via_name,
                    "target": target,
                    "rejoined": None,
                    "progress": {},
                }
                end = datetime.fromtimestamp(time.time() + seconds, tz=timezone.utc).isoformat(timespec="seconds")
                self.permit[base_topic] = {"on": True, "end": end}
                self.permit_meta[base_topic] = {"since": time.time(), "origin": "app", "device": payload.get("device")}
                self._permit_hint.pop(base_topic, None)
            elif ok:
                if base_topic in self.pairing_sessions:
                    self.pairing_sessions[base_topic]["active"] = False
                self.permit[base_topic] = {"on": False, "end": None}
                self.permit_meta.pop(base_topic, None)
                self._permit_hint.pop(base_topic, None)
            self.revision += 1
        return {"ok": ok, "error": None if ok else friendly_z2m_error((result or {}).get("error") or "No response")}

    def add_install_code(self, base_topic: str, code: object, seconds: int, via: str | None = None) -> dict:
        """Give Zigbee2MQTT a device's install code (bridge/request/install_code/add), then open pairing.

        The code is a secret: the activity log gets only its last 4 characters."""
        if _stack_of(base_topic) != "z2m" or base_topic not in self.base_topics:
            return {"ok": False, "added": False, "error": "Install codes only work on a Zigbee2MQTT network"}
        checked = check_install_code(code)
        if not checked["ok"]:
            return {"ok": False, "added": False, "error": checked["message"]}
        value = checked["value"]
        try:
            result = self.request(base_topic, "install_code/add", {"value": value}, timeout=15)
        except RuntimeError as err:
            return {"ok": False, "added": False, "error": str(err)}
        if not result or result.get("status") != "ok":
            raw = (result or {}).get("error") or "No answer from Zigbee2MQTT. Check that it is running, then try again."
            return {"ok": False, "added": False, "error": _text(redact(raw, value), 300)}
        with self.lock:
            self._add_event(
                _now(), base_topic, "network", "Network", "install code added", f"Ends in {checked['tail']}"
            )
            self._changed(structural=True)
        opened = self.start_pairing(base_topic, seconds or 180, via)
        if not opened["ok"]:
            return {
                "ok": False,
                "added": True,
                "error": f"The code was added, but pairing did not open: {opened['error']}",
            }
        return {"ok": True, "added": True, "error": None}

    def _touchlink_names(self, base_topic: str, found: list[dict]) -> list[dict]:
        """The found devices with the name of each one that is the user's own on this network. Lock held."""
        rows = []
        for item in found:
            record = self.data["devices"].get(item["ieee"])
            own = bool(record and record.get("instance") == base_topic and record["status"] == STATUS_ACTIVE)
            rows.append(
                {
                    "ieee": item["ieee"],
                    "channel": item["channel"],
                    "on_network": own,
                    "name": (record.get("friendly_name") or item["ieee"]) if own else None,
                }
            )
        return rows

    def touchlink_scan(self, base_topic: str) -> dict:
        """Search for Touchlink devices near the coordinator (bridge/request/touchlink/scan).

        What it finds is kept in memory for touchlink.SCAN_MAX_AGE seconds: only those devices can be
        blinked or reset."""
        if _stack_of(base_topic) != "z2m" or base_topic not in self.base_topics:
            return {"ok": False, "found": [], "error": "Touchlink only works on a Zigbee2MQTT network"}
        with self.lock:
            if base_topic in self._touchlink_busy:
                return {"ok": False, "found": [], "error": "A search is already running on this network"}
            self._touchlink_busy.add(base_topic)
        try:
            result = self.request(base_topic, "touchlink/scan", {}, timeout=touchlink.SCAN_TIMEOUT)
        except RuntimeError as err:
            return {"ok": False, "found": [], "error": str(err)}
        finally:
            with self.lock:
                self._touchlink_busy.discard(base_topic)
        if not result or result.get("status") != "ok":
            raw = (result or {}).get("error") or "No answer from Zigbee2MQTT. Check that it is running, then try again."
            with self.lock:
                self.touchlink_scans.pop(base_topic, None)
            return {"ok": False, "found": [], "error": _text(str(raw), 300)}
        found = touchlink.parse_found(result.get("data"))
        with self.lock:
            self.touchlink_scans[base_topic] = {"at": time.time(), "found": found}
            return {"ok": True, "found": self._touchlink_names(base_topic, found), "error": None}

    def _touchlink_send(self, base_topic: str, action: str, ieee: object, channel: object) -> dict:
        """Check the target against the latest search, then send touchlink/<action> for it."""
        if _stack_of(base_topic) != "z2m" or base_topic not in self.base_topics:
            return {"ok": False, "sent": False, "error": "Touchlink only works on a Zigbee2MQTT network"}
        target = touchlink.check_target(ieee, channel)
        if not target["ok"]:
            return {"ok": False, "sent": False, "error": target["error"]}
        with self.lock:
            allowed = touchlink.scan_allows(
                self.touchlink_scans.get(base_topic), target["ieee"], target["channel"], time.time()
            )
        if not allowed:
            return {"ok": False, "sent": False, "error": "Search again first: this device was not in a recent search"}
        payload = {"ieee_address": target["ieee"], "channel": target["channel"]}
        try:
            result = self.request(base_topic, f"touchlink/{action}", payload, timeout=touchlink.ACTION_TIMEOUT)
        except RuntimeError as err:
            return {"ok": False, "sent": False, "error": str(err)}
        if not result or result.get("status") != "ok":
            raw = (result or {}).get("error") or "No answer from Zigbee2MQTT. Check that it is running, then try again."
            return {"ok": False, "sent": True, "error": _text(str(raw), 300)}
        return {"ok": True, "sent": True, "error": None, "ieee": target["ieee"], "channel": target["channel"]}

    def touchlink_identify(self, base_topic: str, ieee: object, channel: object) -> dict:
        """Make a found device blink (bridge/request/touchlink/identify)."""
        return self._touchlink_send(base_topic, "identify", ieee, channel)

    def touchlink_reset(self, base_topic: str, ieee: object, channel: object) -> dict:
        """Factory reset a found device (bridge/request/touchlink/factory_reset): it leaves its network.

        Always sent with the address and channel: the request without them resets whichever device is
        closest, which Shepherd never asks for."""
        result = self._touchlink_send(base_topic, "factory_reset", ieee, channel)
        if not result["ok"]:
            return result
        with self.lock:
            address, number = result["ieee"], result["channel"]
            record = self.data["devices"].get(address)
            own = bool(record and record.get("instance") == base_topic and record["status"] == STATUS_ACTIVE)
            # A reset device is on no network and on no known channel: it takes a new search to act on it again.
            scan = self.touchlink_scans.get(base_topic)
            if scan:
                scan["found"] = [x for x in scan["found"] if x["ieee"] != address]
            self._add_event(
                _now(),
                base_topic,
                address if own else "network",
                record.get("friendly_name") if own else "Network",
                "touchlink reset",
                f"{address} on channel {number}",
            )
            self._changed(structural=True)
        return {**result, "on_network": own}

    def rename(self, ieee: str, new_name: str) -> dict:
        new_name = (new_name or "").strip()
        problem = name_problem(new_name)
        if problem:
            return {"ok": False, "error": problem}
        with self.lock:
            record = self.data["devices"].get(ieee)
            if record is None or record["status"] != STATUS_ACTIVE:
                return {"ok": False, "error": "Device is not active in Zigbee2MQTT"}
            base_topic = record["instance"]
        result = self.request(
            base_topic, "device/rename", {"from": ieee, "to": new_name, "homeassistant_rename": True}, timeout=20
        )
        ok = bool(result and result.get("status") == "ok")
        return {"ok": ok, "error": None if ok else friendly_z2m_error((result or {}).get("error") or "No response")}

    def ota(self, ieee: str, action: str) -> dict:
        with self.lock:
            record = self.data["devices"].get(ieee)
            if record is None or record["status"] != STATUS_ACTIVE:
                return {"ok": False, "error": "Device is not active in Zigbee2MQTT"}
            base_topic = record["instance"]
            if base_topic == ZWAVE_INSTANCE:
                return {"ok": False, "error": "Home Assistant checks Z-Wave nodes for updates once a day"}
            name = record.get("friendly_name")
        if action == "check":
            result = self.request(base_topic, "device/ota_update/check", {"id": ieee}, timeout=60)
            ok = bool(result and result.get("status") == "ok")
            available = ((result or {}).get("data") or {}).get(
                "update_available", ((result or {}).get("data") or {}).get("updateAvailable")
            )
            return {
                "ok": ok,
                "available": available,
                "error": None if ok else friendly_z2m_error((result or {}).get("error") or "No response"),
            }
        if action == "update":
            with self.lock:
                self._add_event(_now(), base_topic, ieee, name, "firmware update started", "")
                rec = self.data["devices"][ieee]
                rec["update"] = {**(rec.get("update") or {}), "state": "updating", "progress": 0}
                self._changed(structural=True)

            def run() -> None:
                result = self.request(base_topic, "device/ota_update/update", {"id": ieee}, timeout=3600)
                with self.lock:
                    if not result or result.get("status") != "ok":
                        self._add_event(
                            _now(),
                            base_topic,
                            ieee,
                            name,
                            "firmware update failed",
                            friendly_z2m_error((result or {}).get("error") or "No response"),
                        )
                        rec = self.data["devices"].get(ieee)
                        if rec and (rec.get("update") or {}).get("state") == "updating":
                            rec["update"]["state"] = "available"
                    self._changed(structural=True)

            threading.Thread(target=run, name="ota", daemon=True).start()
            return {"ok": True}
        return {"ok": False, "error": "Unknown action"}
