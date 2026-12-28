"""What Shepherd asks ZHA to do: a routing scan, and reading and making coordinator backups.

Everything else about ZHA only reads (zha.py). The scan and a new backup need the setting "Allow changes
to ZHA" (`zha_actions`, off by default); without it `allowed` is False and nothing is sent. Listing the
backups ZHA already has only reads, so it always works. Pairing is in zha_pairing.py, behind the same setting.

A backup holds the Zigbee network key. It goes from Home Assistant straight into the kept copies
(backup_history.py, mode 600) and never into a log line, an error text or the page's data: errors here are
fixed texts, never what Home Assistant answered.
"""

from __future__ import annotations

import json
import logging
import threading
import time
from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any

_LOGGER = logging.getLogger("z2m_tracker")

ZHA = "zha"
SETTING = "zha_actions"
NOT_ALLOWED = "Turn on Allow changes to ZHA in Settings first"
# How often ZHA's backups are read, and how soon again after a failure.
READ_EVERY = 3600
RETRY_AFTER = 300
# ZHA says a backup takes 5 to 30 seconds.
CREATE_TIMEOUT = 90
# Home Assistant sends no answer to a scan request it took; a refusal comes at once.
REFUSAL_WAIT = 5

# ZHA doesn't say when a scan is done, so the wait is worked out from what it has to ask: zigpy asks each
# router for its neighbours and its routes a few entries at a time and pauses 1 to 1.5 seconds after each.
REQUEST_SECONDS = 1.6
NEIGHBOURS_PER_ANSWER = 3
ROUTES_PER_ANSWER = 9
# A router that doesn't answer is asked three times for each table.
SILENT_ROUTER_SECONDS = 40


def scan_seconds(devices: list[dict]) -> int:
    """The least time a scan of these devices (ZHA's own list) takes."""
    total = 10.0
    for device in devices or []:
        if not isinstance(device, dict) or device.get("device_type") not in ("Router", "Coordinator"):
            continue
        if device.get("available") is False:
            total += SILENT_ROUTER_SECONDS
            continue
        for key, size in (("neighbors", NEIGHBOURS_PER_ANSWER), ("routes", ROUTES_PER_ANSWER)):
            count = len(device.get(key) or [])
            total += max(1, -(-count // size)) * REQUEST_SECONDS
    return round(total)


def backup_time(backup: Any) -> float | None:
    """When ZHA made this backup, as epoch seconds. A time without a zone is UTC."""
    try:
        moment = datetime.fromisoformat(str(backup["backup_time"]))
    except (KeyError, TypeError, ValueError):
        return None
    return (moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)).timestamp()


def as_coordinator_backup(backup: dict) -> dict:
    """The parts of a ZHA (zigpy) backup that tell copies apart, named as in coordinator_backup.json."""
    net = backup.get("network_info") or {}
    ieees = set(net.get("nwk_addresses") or {}) | set(net.get("children") or [])
    ieees |= {k.get("partner_ieee") for k in net.get("key_table") or [] if isinstance(k, dict)}
    own = str((backup.get("node_info") or {}).get("ieee") or "").lower()
    found = {str(i).lower() for i in ieees if i} - {own, "ff:ff:ff:ff:ff:ff:ff:ff"}
    return {
        "network_key": {"key": (net.get("network_key") or {}).get("key")},
        "devices": [{"ieee_address": i.replace(":", "")} for i in sorted(found)],
        "pan_id": net.get("pan_id"),
        "extended_pan_id": str(net.get("extended_pan_id") or "").replace(":", "") or None,
        "channel": net.get("channel"),
    }


def newest(backups: Any) -> dict | None:
    """The newest usable backup in ZHA's list: one with a time and a network key."""
    usable = [
        b
        for b in (backups if isinstance(backups, list) else [])
        if isinstance(b, dict)
        and backup_time(b) is not None
        and isinstance(b.get("network_info"), dict)
        and (b["network_info"].get("network_key") or {}).get("key")
    ]
    return max(usable, key=backup_time, default=None)


class ZhaControl:
    """`call` and `connect` are HomeAssistant's _ws_call and _ws_connect; `source` is the running
    ZhaSource, set once it is started."""

    def __init__(self, tracker: Any, options: dict, call: Callable[..., list], connect: Callable[..., Any]) -> None:
        self.tracker = tracker
        self.options = options
        self.call = call
        self.connect = connect
        self.source: Any = None
        self.lock = threading.Lock()
        self.read_at = 0.0

    @property
    def allowed(self) -> bool:
        return self.options.get(SETTING) is True and ZHA in self.tracker.base_topics

    # ------------------------------------------------------------ routing scan

    def scan(self, timeout: float, cause: dict | None = None) -> dict:
        """Start ZHA's neighbour scan and wait until its tables have settled. The map itself reaches the
        tracker through ZhaSource, like every other ZHA map."""
        if not self.allowed:
            return {ZHA: "not allowed"}
        source = self.source
        if source is None or not source.online:
            self._finish("error")
            return {ZHA: "error"}
        with self.tracker.lock:
            if cause:
                self.tracker._scan_cause[ZHA] = cause
            info = self.tracker.data["networkmap"].setdefault(ZHA, {})
            info["running_since"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
            self.tracker._changed(structural=True)
        status = "error"
        try:
            source.begin_scan()
            self._request_scan()
            status = source.wait_scan(timeout)
        except Exception as err:  # noqa: BLE001 - a scan is best effort
            _LOGGER.warning("ZHA routing scan failed: %s", type(err).__name__)
        finally:
            source.end_scan()
            self._finish(status)
        return {ZHA: status}

    def _request_scan(self) -> None:
        """Send zha/topology/update. Home Assistant starts the scan and leaves the request unanswered, so
        silence means it was taken; an error answer (ZHA not loaded, no such command) is raised."""
        ws = self.connect()
        try:
            ws.settimeout(REFUSAL_WAIT)
            ws.send(json.dumps({"id": 1, "type": "zha/topology/update"}))
            try:
                reply = json.loads(ws.recv())
            except Exception as err:
                if isinstance(err, TimeoutError) or type(err).__name__.endswith("TimeoutException"):
                    return
                raise
            if reply.get("success") is False:
                raise RuntimeError("Home Assistant refused the scan")
        finally:
            ws.close()

    def _finish(self, status: str) -> None:
        with self.tracker.lock:
            info = self.tracker.data["networkmap"].setdefault(ZHA, {})
            info.pop("running_since", None)
            self.tracker._scan_cause.pop(ZHA, None)
            if status != "ok":
                # The last map stays, with its own time: ZHA keeps scanning by itself.
                info["status"] = status
            self.tracker._changed(structural=True)

    # ------------------------------------------------------------ network settings

    def read_network(self) -> bool:
        """Read the channel and adapter ZHA runs on now. False when ZHA didn't answer."""
        if self.source is None:
            return False
        try:
            self.source.apply_network(self.call([{"type": "zha/network/settings"}], timeout=30)[0])
        except Exception as err:  # noqa: BLE001 - the text is left out, see the top of this file
            _LOGGER.debug("Reading ZHA's network settings failed: %s", type(err).__name__)
            return False
        return True

    # ------------------------------------------------------------ backups

    def read_due(self, now: float) -> bool:
        return ZHA in self.tracker.base_topics and now >= self.read_at

    def read_backups(self) -> bool:
        """Read ZHA's backups and keep a copy of the newest when it changed. False when ZHA didn't answer."""
        now = time.time()
        self.read_at = now + RETRY_AFTER
        try:
            backups = self.call([{"type": "zha/network/backups/list"}], timeout=30)[0]
        except Exception as err:  # noqa: BLE001 - tried again; the text is left out, see the top of this file
            _LOGGER.debug("Reading ZHA's coordinator backups failed: %s", type(err).__name__)
            return False
        self.read_at = now + READ_EVERY
        self._take(newest(backups))
        return True

    def back_up(self) -> dict:
        """Have ZHA make a coordinator backup now. {"ok", "error", "kept"}; kept: a new copy was stored."""
        if not self.allowed:
            return {"ok": False, "error": NOT_ALLOWED}
        if not self.lock.acquire(blocking=False):
            return {"ok": False, "error": "A backup is already running"}
        try:
            result = self.call([{"type": "zha/network/backups/create"}], timeout=CREATE_TIMEOUT)[0]
            made = newest([(result or {}).get("backup")])
        except Exception as err:  # noqa: BLE001 - the text is left out, see the top of this file
            _LOGGER.warning("ZHA couldn't make a coordinator backup: %s", type(err).__name__)
            return {"ok": False, "error": "ZHA couldn't make a backup. Check that ZHA is running and try again"}
        finally:
            self.lock.release()
        if made is None or result.get("is_complete") is False:
            return {"ok": False, "error": "ZHA's backup was incomplete, so it wasn't kept"}
        return {"ok": True, "error": None, "kept": self._take(made, asked=True)}

    def _take(self, backup: dict | None, asked: bool = False) -> bool:
        """Give the newest backup to the tracker: its facts for the page and the check, its content for the copies."""
        if backup is None:
            self.tracker.set_zha_backup({"exists": False})
            return False
        view = as_coordinator_backup(backup)
        date = datetime.fromtimestamp(backup_time(backup), tz=timezone.utc).isoformat(timespec="seconds")
        self.tracker.set_zha_backup(
            {
                "exists": True,
                "date": date,
                "channel": view["channel"],
                "pan_id": view["pan_id"],
                "devices": len(view["devices"]),
                "has_key": True,
            }
        )
        raw = json.dumps(backup, indent=1).encode("utf-8")
        names = self.tracker._names_by_ieee()
        return self.tracker.backup_history.consider(ZHA, raw, view, date, time.time(), names, asked)
