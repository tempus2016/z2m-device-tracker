"""Replacing a device: carrying bindings, names and history over to its successor.

Part of Tracker (tracker.py): these methods use its lock, data and metrics.
"""

from __future__ import annotations

import json
import logging
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from device_settings import fitting
from spares import (
    MAX_SPARE_COUNT,
    MAX_SPARE_MODEL,
    MAX_SPARE_ROWS,
    clean_model,
    clean_spares,
    model_name,
    spare_key,
    whole,
)
from tracker_base import (
    MAX_TASKS,
    STATUS_ACTIVE,
    _display_name,
    _model_key,
    _now,
    friendly_z2m_error,
)
from tracker_commands import ANSWER_SECONDS, failures

_LOGGER = logging.getLogger("z2m_tracker")


def _iso_minus(text: str, seconds: int) -> str:
    try:
        when = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return text
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    return (when.astimezone(timezone.utc) - timedelta(seconds=seconds)).isoformat(timespec="seconds")


# Keys left out of the "Is it working?" list after a replacement, and the most it shows.
PROOF_IGNORED = frozenset({"linkquality", "update", "update_available", "last_seen", "elapsed", "identify", "action"})
PROOF_MAX = 12
# Payload keys that say nothing about what a device does, left out of the replacement check.
CHECK_IGNORED = frozenset({"update", "update_available", "last_seen", "elapsed", "identify", "action_group"})
# Seconds before a device's removal that a group it left still counts as one of its groups.
REMOVAL_SLACK = 300
# Zigbee2MQTT options every device has (not in its definition's options), worth keeping on a replacement.
GENERIC_OPTIONS = frozenset({"retain", "qos", "optimistic", "debounce", "throttle"})


class ReplaceMixin:
    # ------------------------------------------------------------ spare devices (spares.py)

    def set_device_spare(self, model: Any, count: Any = None, delta: Any = None, remove: bool = False) -> dict:
        """Set how many of a model are on the shelf (`count`), change it by `delta`, or take the row off the list."""
        name = clean_model(model)
        if name is None:
            return {"ok": False, "error": f"Give a model of up to {MAX_SPARE_MODEL} characters"}
        with self.lock:
            spares = clean_spares(self.data.get("device_spares"))
            key = spare_key(spares, name)
            if remove:
                if key is not None:
                    del spares[key]
                    self.data["device_spares"] = spares
                    self._changed(structural=True)
                return {"ok": True, "model": key or name, "removed": True}
            current = spares.get(key, 0) if key is not None else 0
            if count is not None:
                new = whole(count)
                if new is None or not 0 <= new <= MAX_SPARE_COUNT:
                    return {"ok": False, "error": f"Count must be a whole number from 0 to {MAX_SPARE_COUNT}"}
            elif delta is not None:
                step = whole(delta)
                if step is None:
                    return {"ok": False, "error": "Change must be a whole number"}
                new = max(0, min(MAX_SPARE_COUNT, current + step))
            else:
                return {"ok": False, "error": "Give a count or a change"}
            if key is None:
                if len(spares) >= MAX_SPARE_ROWS:
                    return {"ok": False, "error": f"The list holds at most {MAX_SPARE_ROWS} models. Remove one first"}
                # A model you own keeps the spelling its devices use.
                owned = {model_name(r).casefold(): model_name(r) for r in self.data["devices"].values()}
                key = owned.get(name.casefold()) or name
            spares[key] = new
            self.data["device_spares"] = spares
            self._changed(structural=True)
            return {"ok": True, "model": key, "count": new}

    def take_spare(self, ieee: str) -> dict | None:
        """A replacement used a new device: take one of its model off the shelf.

        Returns the model and how many are left, or None when that model has no spare listed above zero.
        """
        with self.lock:
            name = model_name(self.data["devices"].get(ieee))
            spares = clean_spares(self.data.get("device_spares"))
            key = spare_key(spares, name)
            if key is None or spares[key] <= 0:
                return None
            spares[key] -= 1
            self.data["device_spares"] = spares
            self._changed(structural=True)
            return {"model": key, "left": spares[key]}

    # ------------------------------------------------------------ replacement

    def replacement_bindings(self, ieee: str) -> list[dict]:
        """The old device's last known bindings worth re-creating (not the ones Z2M sets up to the coordinator)."""
        with self.lock:
            record = self.data["devices"].get(ieee) or {}
            known = list(record.get("bindings") or [])
            keys = {b["key"] for b in known}
            known += [b for b in record.get("lost_bindings") or [] if b.get("key") not in keys]
            return [b for b in known if not self._is_coordinator_target(b)]

    def replace_problem(self, old_ieee: str, new_ieee: str) -> str | None:
        with self.lock:
            old = self.data["devices"].get(old_ieee)
            new = self.data["devices"].get(new_ieee)
            if old is None or new is None:
                return "Both devices must be known to the tracker"
            if old_ieee == new_ieee:
                return "Choose a different device as the replacement"
            if "Coordinator" in (old.get("type"), new.get("type")):
                return "The coordinator can't be replaced here"
            if new["status"] != STATUS_ACTIVE:
                return "The new device must be in Zigbee2MQTT"
        return None

    def remove_from_z2m(self, ieee: str, leave: bool = False) -> dict:
        """Remove a device from Zigbee2MQTT. The tracker keeps its history.

        leave asks a working device to leave the network first, so it doesn't stay paired; a device that
        doesn't answer is then force-removed, which only drops it from Zigbee2MQTT's database.
        """
        with self.lock:
            record = self.data["devices"].get(ieee)
            if record is None or record["status"] != STATUS_ACTIVE:
                return {"ok": True, "skipped": True, "forced": False}
            base_topic = record["instance"]
        if leave:
            result = self.request(base_topic, "device/remove", {"id": ieee, "force": False}, timeout=30)
            if result and result.get("status") == "ok":
                return {"ok": True, "error": None, "forced": False}
        result = self.request(base_topic, "device/remove", {"id": ieee, "force": True}, timeout=30)
        ok = bool(result and result.get("status") == "ok")
        error = None if ok else friendly_z2m_error((result or {}).get("error") or "No response")
        return {"ok": ok, "error": error, "forced": ok}

    def old_name_for(self, ieee: str) -> str | None:
        """A free name for a replaced device that stays in Zigbee2MQTT: "<name> (old)", numbered if taken."""
        with self.lock:
            record = self.data["devices"].get(ieee) or {}
            name = record.get("friendly_name")
            if not name:
                return None
            taken = {
                str(r.get("friendly_name") or "").lower()
                for k, r in self.data["devices"].items()
                if k != ieee and r.get("status") == STATUS_ACTIVE and r.get("instance") == record.get("instance")
            }
        for n in range(1, 100):
            candidate = f"{name} (old)" if n == 1 else f"{name} (old {n})"
            if candidate.lower() not in taken:
                return candidate
        return None

    def rebind(self, old_ieee: str, new_ieee: str) -> dict:
        """Re-create the old device's bindings on the new one through bridge/request/device/bind."""
        wanted = self.replacement_bindings(old_ieee)
        with self.lock:
            new = self.data["devices"].get(new_ieee)
            if new is None or new["status"] != STATUS_ACTIVE:
                return {"ok": False, "error": "The new device isn't in Zigbee2MQTT", "done": 0, "failed": []}
            base_topic = new["instance"]
            old_model = (self.data["devices"].get(old_ieee) or {}).get("model")
            # Another model may number its endpoints differently: bind from the endpoint that has the cluster.
            fit = self.endpoint_clusters.get(new_ieee) if old_model != new.get("model") else None
            unfit = 0
            version = str(((self.data.get("bridges") or {}).get(base_topic) or {}).get("info", {}).get("version") or "")
            groups = dict(self.groups.get(base_topic) or {})
            requests: dict[tuple[str, str], dict] = {}
            for binding in wanted:
                target = binding.get("target") or ""
                if target.startswith("group:"):
                    gid = target.split(":", 1)[1]
                    to, to_ep = groups.get(gid) or (int(gid) if gid.isdigit() else gid), None
                else:
                    ieee, _, ep = target.partition("/")
                    rec = self.data["devices"].get(ieee)
                    if rec is None or rec["status"] != STATUS_ACTIVE or rec.get("instance") != base_topic:
                        continue
                    to, to_ep = ieee, ep if ep.isdigit() else None
                from_ep = binding.get("ep") or ""
                if fit:
                    cluster = binding.get("cluster")
                    if cluster not in fit.get(from_ep, set()):
                        having = [e for e, clusters in fit.items() if cluster in clusters]
                        if len(having) != 1:
                            # None, or several (a multi-gang switch): a guess could bind the wrong gang.
                            unfit += 1
                            continue
                        from_ep = having[0]
                entry = requests.setdefault(
                    (from_ep, target),
                    {"ep": from_ep, "to": to, "to_ep": to_ep, "clusters": [], "labels": []},
                )
                entry["clusters"].append(binding.get("cluster"))
                entry["labels"].append(binding.get("label") or self.binding_label(base_topic, binding))
        skipped = len(wanted) - sum(len(r["clusters"]) for r in requests.values()) - unfit
        legacy = version[:1].isdigit() and int(version.split(".", 1)[0]) < 2
        done, failed = 0, []
        for entry in list(requests.values())[:12]:
            ep = entry["ep"]
            if legacy:
                payload: dict[str, Any] = {
                    "from": f"{new_ieee}/{ep}" if ep.isdigit() else new_ieee,
                    "to": f"{entry['to']}/{entry['to_ep']}" if entry["to_ep"] else entry["to"],
                }
            else:
                payload = {"from": new_ieee, "to": entry["to"]}
                if ep.isdigit():
                    payload["from_endpoint"] = int(ep)
                if entry["to_ep"]:
                    payload["to_endpoint"] = int(entry["to_ep"])
            payload["clusters"] = entry["clusters"]
            result = self.request(base_topic, "device/bind", payload, timeout=20)
            if result and result.get("status") == "ok":
                done += len(entry["clusters"])
            else:
                failed.append(
                    {
                        "labels": entry["labels"],
                        "error": friendly_z2m_error((result or {}).get("error") or "No response"),
                    }
                )
        return {"ok": not failed, "done": done, "failed": failed, "skipped": skipped, "unfit": unfit}

    def replacement_settings(self, ieee: str) -> dict:
        """What the old device's settings tab would hand over: remembered setting values and options."""
        with self.lock:
            record = self.data["devices"].get(ieee) or {}
            return {
                "settings": dict(record.get("device_settings") or {}),
                "options": dict(record.get("z2m_options") or {}),
            }

    def copy_settings(self, old_ieee: str, new_ieee: str) -> dict:
        """Give the new device the old one's settings (sent to <ieee>/set) and Zigbee2MQTT options
        (bridge/request/device/options). Only what the new device has, with a value it accepts."""
        old = self.replacement_settings(old_ieee)
        with self.lock:
            new = self.data["devices"].get(new_ieee)
            if new is None or new["status"] != STATUS_ACTIVE:
                return {
                    "ok": False,
                    "error": "The new device isn't in Zigbee2MQTT",
                    "sent": [],
                    "options": [],
                    "left_out": [],
                }
            base_topic = new["instance"]
            specs = dict(self.setting_specs.get(new_ieee) or {})
            names = set(self.option_names.get(new_ieee) or set()) | GENERIC_OPTIONS
        payload, left_out = fitting(old["settings"], specs)
        options = {k: v for k, v in old["options"].items() if k in names}
        left_out += [k for k in old["options"] if k not in names]
        error, failed = None, {}
        if payload:
            if not self.publish:
                return {"ok": False, "error": "MQTT is not connected", "sent": [], "options": [], "left_out": left_out}
            # By IEEE address: the new name may not have reached Zigbee2MQTT's device list yet.
            with self.lock:
                now = time.time()
                self._settings_sent.setdefault(new_ieee, {}).update({k: (v, now) for k, v in payload.items()})
            ticket = self._command(base_topic, new_ieee, "set", payload)
            if ticket is not None:
                ticket["event"].wait(ANSWER_SECONDS)
                self._command_over(ticket)
                failed = failures(ticket["result"], list(payload))
        sent_options: list[str] = []
        if options:
            result = self.request(base_topic, "device/options", {"id": new_ieee, "options": options}, timeout=20)
            if result and result.get("status") == "ok":
                sent_options = list(options)
            else:
                error = friendly_z2m_error((result or {}).get("error") or "No response")
        return {
            "ok": error is None and not failed,
            "error": error,
            "sent": [key for key in payload if key not in failed],
            "failed": failed,
            "options": sent_options,
            "left_out": left_out,
        }

    def replacement_groups(self, ieee: str) -> list[dict]:
        """The groups the old device was in: {"id", "name", "eps"}. A device still in Zigbee2MQTT counts
        the groups it is in now; a removed one the groups it left when it was removed (or later)."""
        with self.lock:
            record = self.data["devices"].get(ieee) or {}
            names = self.groups.get(record.get("instance")) or {}
            removed = record.get("status") != STATUS_ACTIVE
            since = record.get("removed_at") or ""
            if since:
                # Zigbee2MQTT may send the group list a moment before the device list.
                since = _iso_minus(since, REMOVAL_SLACK)
            out = []
            for gid, entry in (record.get("groups") or {}).items():
                if gid not in names or not isinstance(entry, dict):
                    continue
                left = entry.get("left")
                if left and not (removed and since and left >= since):
                    continue
                out.append({"id": gid, "name": names[gid], "eps": list(entry.get("eps") or [])})
            return sorted(out, key=lambda g: g["name"].lower())

    def rejoin_groups(self, old_ieee: str, new_ieee: str, wanted: list[dict] | None = None) -> dict:
        """Add the new device to the old one's groups through bridge/request/group/members/add.

        wanted: the groups, read before the old device was removed (see replacement_groups)."""
        if wanted is None:
            wanted = self.replacement_groups(old_ieee)
        with self.lock:
            new = self.data["devices"].get(new_ieee)
            if new is None or new["status"] != STATUS_ACTIVE:
                return {
                    "ok": False,
                    "error": "The new device isn't in Zigbee2MQTT",
                    "joined": [],
                    "failed": [],
                    "unfit": [],
                }
            base_topic = new["instance"]
            have = sorted(int(e) for e in (self.endpoint_clusters.get(new_ieee) or {}) if str(e).isdigit())
            already = {gid for gid, ieees in (self.group_members.get(base_topic) or {}).items() if new_ieee in ieees}
            version = str(((self.data.get("bridges") or {}).get(base_topic) or {}).get("info", {}).get("version") or "")
        legacy = version[:1].isdigit() and int(version.split(".", 1)[0]) < 2
        joined, failed, unfit = [], [], []
        for group in wanted:
            if group["id"] in already:
                joined.append(group["name"])
                continue
            eps = []
            for ep in group["eps"] or [None]:
                if ep is None or not have or ep in have:
                    fit = ep
                elif len(have) == 1:
                    fit = have[0]
                else:
                    # Several endpoints (a multi-gang switch) and none with the old number: don't guess.
                    fit = -1
                if fit != -1 and fit not in eps:
                    eps.append(fit)
            if not eps:
                unfit.append(group["name"])
                continue
            ok, error = True, None
            for ep in eps:
                if legacy:
                    payload: dict[str, Any] = {"group": group["name"], "device": f"{new_ieee}/{ep}" if ep else new_ieee}
                else:
                    payload = {"group": group["name"], "device": new_ieee}
                    if ep:
                        payload["endpoint"] = ep
                result = self.request(base_topic, "group/members/add", payload, timeout=20)
                if not (result and result.get("status") == "ok"):
                    ok, error = False, friendly_z2m_error((result or {}).get("error") or "No response")
                    break
            if ok:
                joined.append(group["name"])
            else:
                failed.append({"name": group["name"], "error": error})
        return {"ok": not failed, "joined": joined, "failed": failed, "unfit": unfit}

    def replace_check(self, old_ieee: str, new_ieee: str) -> dict:
        """What the new device does differently from the old one, by their models' payload keys:
        keys it doesn't send (missing), keys with another unit (units), and enum or on/off values
        the old one had and the new one doesn't (values). known is False when a model was never seen."""
        with self.lock:
            old = self.data["devices"].get(old_ieee) or {}
            new = self.data["devices"].get(new_ieee) or {}
            specs = self.data.get("model_specs") or {}
            old_spec = specs.get(_model_key(old.get("vendor"), old.get("model")) or "")
            new_spec = specs.get(_model_key(new.get("vendor"), new.get("model")) or "")
        out: dict[str, Any] = {"known": bool(old_spec and new_spec), "missing": [], "units": [], "values": []}
        if not out["known"] or old_spec == new_spec:
            return out
        for key, spec in old_spec.items():
            if key in CHECK_IGNORED:
                continue
            other = new_spec.get(key)
            if other is None:
                out["missing"].append({"key": key})
                continue
            if spec.get("u") != other.get("u"):
                out["units"].append({"key": key, "old": spec.get("u") or "", "new": other.get("u") or ""})
            if "v" in spec and "v" in other and any(v not in other["v"] for v in spec["v"]):
                out["values"].append({"key": key, "old": spec["v"], "new": other["v"]})
        return out

    def mark_replaced(self, ieee: str) -> None:
        """The device just took over from another (Replace wizard): watch that it reports (replacement_silent)."""
        with self.lock:
            record = self.data["devices"].get(ieee)
            if record is not None:
                record["replaced_at"] = _now()
                self._changed(structural=True)
        self._health_changed()

    def replacement_proof(self, ieee: str, since: float) -> dict | None:
        """Which of the device's readings came in since `since` (epoch seconds), newest value each.

        Readings are the keys its definition exposes, without its settings and housekeeping keys.
        Zigbee2MQTT resends every cached key with each message, so a key counts from the first
        message after `since` that holds it."""
        with self.lock:
            record = self.data["devices"].get(ieee)
            if record is None:
                return None
            settings = set(self.setting_specs.get(ieee) or {})
            keys = sorted(k for k in self.exposed.get(ieee) or set() if k not in settings and k not in PROOF_IGNORED)
            messages = [m for m in self.messages.recent(ieee) if m.get("kind") == "state" and m.get("at", 0) >= since]
        heard: dict[str, dict] = {}
        for message in sorted(messages, key=lambda m: m["at"]):
            try:
                payload = json.loads(message.get("payload") or "")
            except ValueError:
                continue
            if not isinstance(payload, dict):
                continue
            for key in keys:
                value = payload.get(key)
                if value is not None and not isinstance(value, (dict, list)):
                    heard[key] = {"value": str(value)[:40], "at": message["at"]}
        listed = keys[:PROOF_MAX]
        return {
            "keys": [{"key": k, **heard[k]} if k in heard else {"key": k} for k in listed],
            "heard": sum(1 for k in listed if k in heard),
            "messages": len(messages),
            "now": time.time(),
        }

    def carry_over(self, old_ieee: str, new_ieee: str, notes: bool, battery: bool, keep_old: bool = False) -> list[str]:
        """Copy notes, asset details, the repair log, the photo, the battery record, the critical and the freezer or fridge mark,
        and its place in stand-in pairs.

        What is plugged in goes along with the normal learned for it. Returns what was copied.

        keep_old: the old device stays in use, so its maintenance tasks are copied rather than moved.
        """
        copied = []
        with self.lock:
            old = self.data["devices"].get(old_ieee)
            new = self.data["devices"].get(new_ieee)
            if old is None or new is None:
                return copied
            if notes:
                if old.get("note"):
                    mine = (new.get("note") or "").strip()
                    new["note"] = old["note"] if not mine or mine == old["note"] else f"{mine}\n\n{old['note']}"
                    copied.append("note")
                asset = {k: v for k, v in (old.get("asset") or {}).items() if k != "serial"}
                if asset:
                    new["asset"] = {**asset, **(new.get("asset") or {})}
                    copied.append("asset")
                if self._carry_repairs(old, new):
                    copied.append("repair log")
                if self._carry_photo(old, new):
                    copied.append("photo")
                # Maintenance belongs to the spot, not the hardware: the new device takes over the jobs.
                tasks = [t for t in old.get("maintenance") or [] if isinstance(t, dict)]
                if tasks:
                    mine = list(new.get("maintenance") or [])
                    titles = {str(t.get("title") or "").lower() for t in mine}
                    for task in tasks:
                        if len(mine) >= MAX_TASKS or str(task.get("title") or "").lower() in titles:
                            continue
                        mine.append({**task, "id": uuid.uuid4().hex[:8]})
                    new["maintenance"] = mine
                    if not keep_old:
                        old["maintenance"] = []
                    copied.append("maintenance")
            # How often the spot reports was learned on the old device: the new one adds it to what it has.
            self.metrics.merge_rhythm(old_ieee, new_ieee)
            # So does how long its door usually stays open.
            self.metrics.merge_open(old_ieee, new_ieee)
            if battery and old.get("battery_info"):
                info = json.loads(json.dumps(old["battery_info"]))
                for entry in info.get("replacements") or []:
                    # The old device's changes already took from stock; removing the copy mustn't refund it.
                    entry.pop("stock_used", None)
                    entry.pop("stock_type", None)
                self._carry_cells(old, new, info, keep_old)
                new["battery_info"] = {**(new.get("battery_info") or {}), **info}
                copied.append("battery")
            if old.get("critical"):
                # The replacement does the same job, so it stays critical.
                new["critical"] = True
                copied.append("critical")
            if old.get("cold_watch"):
                # The freezer stays where it is. A sensor that no longer sits in it isn't watched.
                new["cold_watch"] = dict(old["cold_watch"])
                copied.append("cold_watch")
                if not keep_old:
                    old.pop("cold_watch")
            if self._carry_appliances(old, new, keep_old):
                copied.append("appliance")
            if not keep_old:
                # The spot on the floor plan belongs to the place, not the hardware.
                self._floorplan_move(old_ieee, new_ieee)
                # So does its part in a stand-in pair, and with it the entity in Home Assistant.
                if self._stand_in_move(old_ieee, new_ieee):
                    copied.append("stand_in")
            self._changed(structural=True)
        return copied

    def link_replacement(self, old_ieee: str, new_ieee: str, carried: list[str], new_name: str | None = None) -> bool:
        """Join both histories: "replaced" on the new device, "replaced by" on the old one."""
        with self.lock:
            old = self.data["devices"].get(old_ieee)
            new = self.data["devices"].get(new_ieee)
            if old is None or new is None or old_ieee == new_ieee:
                return False
            if old_ieee not in new.setdefault("predecessors", []):
                new["predecessors"].append(old_ieee)
            old["successor"] = new_ieee
            now = _now()
            old_name = _display_name(old) or old_ieee
            new_name = new_name or _display_name(new) or new_ieee
            extra = f". Carried over: {', '.join(carried)}" if carried else ""
            self._add_event(now, new["instance"], new_ieee, new_name, "replaced", f"{old_name} ({old_ieee}){extra}")
            self.data["events"][-1]["ref"] = old_ieee
            self._add_event(
                now, old["instance"] or "unknown", old_ieee, old_name, "replaced by", f"{new_name} ({new_ieee})"
            )
            self.data["events"][-1]["ref"] = new_ieee
            self._changed(structural=True)
        self._health_changed()
        return True
