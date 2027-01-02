"""Snapshots of the whole Zigbee2MQTT setup: names, options, bindings, groups and the devices' own settings.

One is made on request, and one a week when something changed since the last. They are compared with each other
or with now (setup_compare.py), and a device can get back what a snapshot says it had (tracker_putback.py).

They live in setups.json beside the history, read only when they are asked for. Values that look like a secret
are never in them: Zigbee2MQTT's settings are kept as z2m_config.py flattens them, a secret as a short hash.

Part of Tracker (tracker.py): these methods use its lock and data.
"""

from __future__ import annotations

import json
import logging
import os
import uuid
from typing import Any

from setup_compare import compare, same
from tracker_base import STATUS_ACTIVE, _dumps, _iso_ts, _now, _text, _write_atomic

_LOGGER = logging.getLogger("z2m_tracker")

MAX_OWN = 10
MAX_AUTO = 4
MAX_NAME = 60
WEEK = 7 * 86400
# How often to look whether the weekly one is due, and how long after the start: the devices report first.
LOOK_EVERY = 6 * 3600
FULL = f"There are {MAX_OWN} snapshots already. Delete one first"
GONE = "That snapshot is no longer there"


def _refused(error: str) -> dict:
    return {"ok": False, "refused": True, "error": error}


def _whole(snap: Any) -> bool:
    """Whether a snapshot from the file has everything the comparing reads."""
    try:
        return (
            all(isinstance(snap[k], str) for k in ("id", "at", "name"))
            and bool(_iso_ts(snap["at"]))
            and all(
                isinstance(n["options"], dict)
                and all(
                    isinstance(g["options"], dict) and isinstance(g["scenes"], dict) and isinstance(g["members"], list)
                    for g in n["groups"].values()
                )
                for n in snap["nets"].values()
            )
            and all(
                isinstance(d["net"], str) and all(isinstance(d[k], dict) for k in ("options", "bindings", "settings"))
                for d in snap["devices"].values()
            )
        )
    except (KeyError, TypeError, AttributeError):
        return False


class SetupsMixin:
    """Making, listing and comparing snapshots."""

    def _setups_path(self) -> str:
        return os.path.join(os.path.dirname(self.data_path) or ".", "setups.json")

    def _read_setups(self) -> list[dict]:
        """Every kept snapshot, oldest first. Caller holds _setups_lock."""
        try:
            with open(self._setups_path(), encoding="utf-8") as handle:
                raw = json.load(handle)
        except FileNotFoundError:
            return []
        except (OSError, ValueError) as err:
            _LOGGER.warning("The setup snapshots can't be read: %s", err)
            raise RuntimeError("The snapshots can't be read. See the app's log") from err
        return [s for s in raw if _whole(s)] if isinstance(raw, list) else []

    def _write_setups(self, snaps: list[dict]) -> None:
        _write_atomic(self._setups_path(), _dumps(snaps, ensure_ascii=False))

    def _setup_now(self) -> dict:
        """The setup as it is: {"nets", "devices"}. Only networks whose lists and settings arrived."""
        with self.lock:
            nets: dict[str, dict] = {}
            for bt in self.mqtt_topics:
                flat = (self.data.get("z2m_config") or {}).get(bt)
                if bt not in self._config_devices or not isinstance(flat, dict):
                    continue
                scenes = self.group_scene_ids.get(bt) or {}
                nets[bt] = {
                    "options": {k: v for k, v in flat.items() if not k.startswith("devices.")},
                    "groups": {
                        gid: {
                            "name": name,
                            "members": sorted(
                                [i, e] for i, e in (self.group_endpoints.get(bt) or {}).get(gid) or [] if e
                            ),
                            "options": dict(self._group_settings(bt, gid)),
                            "scenes": {str(s["id"]): s["name"] for s in scenes.get(gid) or []},
                        }
                        for gid, name in (self.groups.get(bt) or {}).items()
                    },
                }
            devices = {
                ieee: {
                    "net": record["instance"],
                    "name": record.get("friendly_name"),
                    "model": record.get("model"),
                    "options": {r["key"]: r["value"] for r in self._option_rows(ieee) if r["value"] is not None},
                    "bindings": {
                        b["key"]: self.binding_label(record["instance"], b)
                        for b in record.get("bindings") or []
                        if not self._is_coordinator_target(b)
                    },
                    "settings": dict(record.get("device_settings") or {}),
                }
                for ieee, record in self.data["devices"].items()
                if record.get("instance") in nets
                and record.get("status") == STATUS_ACTIVE
                and record.get("type") != "Coordinator"
            }
            return {"nets": nets, "devices": devices}

    # ------------------------------------------------------------ making and deleting

    def take_setup(self, name: Any = "", auto: bool = False) -> dict:
        now = self._setup_now()
        if not now["devices"]:
            return _refused("Zigbee2MQTT hasn't sent its devices and settings yet. Try again in a minute")
        try:
            with self._setups_lock:
                snaps = self._read_setups()
                if auto and snaps and same(snaps[-1], now):
                    return {"ok": True, "id": None}
                if not auto and sum(not s.get("auto") for s in snaps) >= MAX_OWN:
                    return _refused(FULL)
                snap = {"id": uuid.uuid4().hex[:12], "at": _now(), "name": _text(name, MAX_NAME) or "", "auto": auto}
                snaps.append({**snap, **now})
                old = [s["id"] for s in snaps if s.get("auto")][:-MAX_AUTO]
                self._write_setups([s for s in snaps if s["id"] not in old])
        except (OSError, RuntimeError) as err:
            return {"ok": False, "error": str(err)}
        return {"ok": True, "id": snap["id"]}

    def take_weekly_setup(self, now: float) -> None:
        """Called by the scheduler: one a week, when something is different from the last one."""
        if not self._setups_looked:
            # The first look comes some time after the start.
            self._setups_looked = now - LOOK_EVERY + 1800
        if now - self._setups_looked < LOOK_EVERY:
            return
        self._setups_looked = now
        try:
            with self._setups_lock:
                snaps = self._read_setups()
        except RuntimeError:
            return
        if snaps and now - _iso_ts(snaps[-1]["at"]) < WEEK:
            return
        result = self.take_setup(auto=True)
        if result.get("error") and not result.get("refused"):
            _LOGGER.warning("The weekly setup snapshot failed: %s", result["error"])

    def delete_setup(self, snap_id: str) -> dict:
        try:
            with self._setups_lock:
                snaps = self._read_setups()
                left = [s for s in snaps if s["id"] != snap_id]
                if len(left) == len(snaps):
                    return _refused(GONE)
                self._write_setups(left)
        except (OSError, RuntimeError) as err:
            return {"ok": False, "error": str(err)}
        return {"ok": True}

    # ------------------------------------------------------------ reading

    def setup_list(self) -> list[dict]:
        """The snapshots without their content, newest first."""
        with self._setups_lock:
            snaps = self._read_setups()
        return [
            {**{k: s.get(k) for k in ("id", "at", "name", "auto")}, "devices": len(s["devices"])}
            for s in reversed(snaps)
        ]

    def setup_page(self, bt: str) -> dict:
        """The two cards of Network > Coordinator: this network's changes, and the snapshots."""
        try:
            return {"ok": True, "changes": self.setup_log(bt), "snaps": self.setup_list(), "max": MAX_OWN}
        except RuntimeError as err:
            return {"ok": True, "changes": self.setup_log(bt), "snaps": [], "max": MAX_OWN, "error": str(err)}

    def setup_device(self, snap_id: str, ieee: str) -> dict | None:
        """One device in a snapshot, in the form tracker_putback.py gives back."""
        try:
            with self._setups_lock:
                snap = next((s for s in self._read_setups() if s["id"] == snap_id), None)
        except RuntimeError:
            return None
        device = ((snap or {}).get("devices") or {}).get(ieee)
        if device is None:
            return None
        groups = (snap["nets"].get(device["net"]) or {}).get("groups") or {}
        eps = {gid: [e for i, e in g["members"] if i == ieee] for gid, g in groups.items()}
        bindings = [(key, *key.partition(":")[::2]) for key in device["bindings"]]
        return {
            "name": device["name"],
            "options": device["options"],
            "groups": [{"id": gid, "eps": found} for gid, found in eps.items() if found],
            "bindings": [
                {"key": key, "ep": ep, "cluster": rest.partition(">")[0], "target": rest.partition(">")[2]}
                for key, ep, rest in bindings
            ],
            "settings": device["settings"],
        }

    def compare_setups(self, snap_id: str, to: str = "") -> dict:
        """What changed from one snapshot to another, or to now. Both can be given in either order."""
        try:
            with self._setups_lock:
                by_id = {s["id"]: s for s in self._read_setups()}
        except RuntimeError as err:
            return {"ok": False, "error": str(err)}
        old, new = by_id.get(snap_id), by_id.get(to) if to else {**self._setup_now(), "at": None}
        if old is None or new is None:
            return _refused(GONE)
        if new["at"] and new["at"] < old["at"]:
            old, new = new, old
        found = compare(old, new)
        with self.lock:
            for row in found["groups"]:
                for change in row["changes"]:
                    if change["kind"] == "member":
                        change["name"] = self.zha_name(change["key"])
            for row in found["devices"]:
                row["can"] = not to and row["only"] is None and self._put_back_target(row["ieee"])[0] is not None
        missing = [n for n in old["nets"] if n not in new["nets"]]
        return {"ok": True, "id": old["id"], "from": old["at"], "to": new["at"], "missing": missing, **found}
