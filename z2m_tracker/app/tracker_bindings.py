"""Bindings and reporting: what is bound to what, lost bindings, the binding helper, reporting setup.

Part of Tracker (tracker.py): these methods use its lock, data and metrics.
"""

from __future__ import annotations

import logging
import time
from typing import Any

import binding as binding_engine
from reporting import audit as reporting_audit
from reporting import describe as describe_reporting
from reporting import sending as reporting_sending
from reporting import slim as slim_reportings
from tracker_base import (
    STATUS_ACTIVE,
    _bindings_of,
    _display_name,
    _now,
    _stack_of,
    friendly_z2m_error,
)

_LOGGER = logging.getLogger("z2m_tracker")


class BindingsMixin:
    """Bindings and reporting: what is bound to what, lost bindings, the binding helper, reporting setup."""

    # --------------------------------------------------------------- bindings

    def binding_label(self, base_topic: str, binding: dict) -> str:
        target = binding.get("target") or ""
        if target.startswith("group:"):
            gid = target.split(":", 1)[1]
            dest = f"group {self.groups.get(base_topic, {}).get(gid) or gid}"
        else:
            ieee, _, ep = target.partition("/")
            rec = self.data["devices"].get(ieee)
            if rec and rec.get("type") == "Coordinator":
                dest = "Coordinator"
            else:
                dest = (_display_name(rec) if rec else None) or ieee
                if ep and ep not in ("None", "1"):
                    dest += f" (endpoint {ep})"
        return f"{binding.get('cluster')} → {dest}"

    def _target_removed(self, binding: dict, present: set[str]) -> bool:
        """A device binding whose target is no longer in the device list. Groups aren't judged here, and a
        coordinator that changed address stays a lost binding: Reconfigure re-creates it."""
        target = binding.get("target") or ""
        if target.startswith("group:") or self._is_coordinator_target(binding):
            return False
        ieee = target.partition("/")[0]
        return bool(ieee) and ieee not in present

    def _is_coordinator_target(self, binding: dict) -> bool:
        ieee = (binding.get("target") or "").partition("/")[0]
        return (self.data["devices"].get(ieee) or {}).get("type") == "Coordinator"

    def _drop_replaced_coordinator_bindings(self, record: dict, current: list[dict]) -> list[dict]:
        """Clear lost coordinator bindings that a current coordinator binding replaces.

        After the coordinator's address changes, Reconfigure binds the same endpoint and cluster
        to the new coordinator, so the key differs from the lost one. Returns the dropped entries.
        """
        lost = record.get("lost_bindings") or []
        if not lost:
            return []
        to_coordinator = {(b["ep"], b["cluster"]) for b in current if self._is_coordinator_target(b)}
        dropped = [b for b in lost if b.get("coordinator") and (b.get("ep"), b.get("cluster")) in to_coordinator]
        if dropped:
            record["lost_bindings"] = [b for b in lost if b not in dropped]
        return dropped

    def _update_bindings(
        self,
        base_topic: str,
        record: dict,
        device: dict,
        name: str | None,
        now: str,
        tracking_already: bool,
        present: set[str] | None = None,
    ) -> bool:
        """Store a device's bindings and tell what changed.

        present is every IEEE in the same device list. Zigbee2MQTT leaves a binding out of the list once its
        target device is removed, though the binding stays on the device: those are kept apart as
        removed_target_bindings (cleared with clear_removed_target_bindings), not counted as lost."""
        current = _bindings_of(device)
        if current is None or record.get("type") == "Coordinator":
            return False
        interview = record.get("interview_state")
        if interview and interview != "SUCCESSFUL":
            return False
        previous = record.get("bindings")
        record["bindings"] = current
        if previous is None:
            return True
        replaced = self._drop_replaced_coordinator_bindings(record, current)
        old = {b["key"]: b for b in previous}
        new = {b["key"]: b for b in current}
        removed = [old[k] for k in sorted(old.keys() - new.keys())]
        added = [new[k] for k in sorted(new.keys() - old.keys())]
        lost = record.setdefault("lost_bindings", [])
        gone = record.setdefault("removed_target_bindings", [])
        gone_before = list(gone)
        if added and gone:
            # The target was paired again with the same address: those bindings work again.
            back = {b["key"] for b in added}
            record["removed_target_bindings"] = gone = [b for b in gone if b["key"] not in back]
        if removed and present is not None:
            orphaned = [b for b in removed if self._target_removed(b, present)]
            if orphaned:
                removed = [b for b in removed if b not in orphaned]
                known = {b["key"] for b in gone}
                for b in orphaned:
                    if b["key"] not in known:
                        gone.append({**b, "label": self.binding_label(base_topic, b), "removed_at": now})
                del gone[: max(0, len(gone) - 50)]
                text = "; ".join(self.binding_label(base_topic, b) for b in orphaned[:6]) + (
                    "…" if len(orphaned) > 6 else ""
                )
                self._add_event(now, base_topic, record["ieee"], name, "bound to removed device", text)
        if added:
            back = {b["key"] for b in added}
            restored = {b["key"] for b in lost + gone_before if b["key"] in back}
            record["lost_bindings"] = lost = [b for b in lost if b["key"] not in back]
            swapped = {(b["ep"], b["cluster"]) for b in replaced}
            all_back = all(
                b["key"] in restored or ((b["ep"], b["cluster"]) in swapped and self._is_coordinator_target(b))
                for b in added
            )
            text = "; ".join(self.binding_label(base_topic, b) for b in added[:6]) + ("…" if len(added) > 6 else "")
            kind = "binding restored" if all_back and (restored or replaced) else "binding added"
            self._add_event(now, base_topic, record["ieee"], name, kind, text)
            if kind == "binding restored":
                replaced = []
        if replaced:
            text = "; ".join(b.get("label") or b["key"] for b in replaced[:6]) + ("…" if len(replaced) > 6 else "")
            self._add_event(now, base_topic, record["ieee"], name, "binding restored", text)
        if not added and not removed:
            return bool(replaced) or record["removed_target_bindings"] != gone_before
        if removed:
            unbound_at = self._unbinds.pop(record["ieee"], 0)
            intended = time.time() - unbound_at < 180
            text = "; ".join(self.binding_label(base_topic, b) for b in removed[:6]) + ("…" if len(removed) > 6 else "")
            self._add_event(now, base_topic, record["ieee"], name, "unbound" if intended else "binding removed", text)
            if not intended and tracking_already:
                known = {b["key"] for b in lost}
                for b in removed:
                    if b["key"] not in known:
                        lost.append(
                            {
                                **b,
                                "label": self.binding_label(base_topic, b),
                                "coordinator": self._is_coordinator_target(b),
                                "lost_at": now,
                            }
                        )
                del lost[: max(0, len(lost) - 50)]
        return True

    # ------------------------------------------------------------- binding helper

    def binding_views(self) -> dict[str, dict]:
        """ieee -> what that Zigbee device can control (binding.network_view), kept until the next change."""
        cached = self._binding_cache
        if cached is not None and cached[0] == self.revision:
            return cached[1]
        revision = self.revision
        records = [r for r in self.data["devices"].values() if _stack_of(r.get("instance")) in ("z2m", "zha")]
        groups: dict[str, str] = {}
        members: dict[str, list[tuple[str, str]]] = {}
        for base_topic, names in self.groups.items():
            if _stack_of(base_topic) not in ("z2m", "zha"):
                continue
            for gid, name in names.items():
                key = f"{base_topic}|{gid}"
                groups[key] = name
                pairs = []
                for ieee in (self.group_members.get(base_topic) or {}).get(gid) or []:
                    record = self.data["devices"].get(ieee) or {}
                    if base_topic == "zha" and record.get("type") == "Coordinator":
                        continue  # a member that only listens in: it says nothing about what the group accepts
                    entry = (record.get("groups") or {}).get(gid) or {}
                    pairs += [(ieee, str(ep)) for ep in entry.get("eps") or [1]]
                members[key] = pairs
        views: dict[str, dict] = {}
        for base_topic in {r.get("instance") for r in records}:
            prefix = f"{base_topic}|"
            net_groups = {k[len(prefix) :]: v for k, v in groups.items() if k.startswith(prefix)}
            net_members = {k[len(prefix) :]: v for k, v in members.items() if k.startswith(prefix)}
            net = [r for r in records if r.get("instance") == base_topic]
            views.update(binding_engine.network_view(net, self.endpoint_io, net_groups, net_members))
        self._binding_cache = (revision, views)
        return views

    def binding_view(self, ieee: str) -> dict | None:
        """One device's full binding view (what it can control and what it is bound to), or None."""
        with self.lock:
            return self.binding_views().get(ieee)

    # ------------------------------------------------------------- reporting

    def _update_reportings(self, record: dict, device: dict) -> bool:
        """Keep a slim copy of the device's configured reportings. True when it changed."""
        if record.get("type") == "Coordinator":
            return False
        interview = record.get("interview_state")
        if interview and interview != "SUCCESSFUL":
            return False
        found = slim_reportings(device)
        if found is None:
            return False
        items, inputs = found
        if record.get("reportings") == items and record.get("reporting_inputs") == inputs:
            return False
        record["reportings"] = items
        record["reporting_inputs"] = inputs
        return True

    def reporting_audit(self, record: dict, rate: float | None) -> dict | None:
        """The reporting rules applied to one device, rate = its messages an hour over 6 h (caller holds the lock)."""
        return reporting_audit(
            record.get("reportings"),
            record.get("reporting_inputs"),
            record.get("features"),
            self.is_battery_device(record),
            rate,
            reporting_sending(record.get("reporting_sent"), time.time()),
        )

    def configure_reporting(self, ieee: str, fix: dict) -> dict:
        """Send bridge/request/device/configure_reporting for one reporting Zigbee2MQTT listed for the device.

        fix comes from reporting.clean_fix: {ep, cluster, attribute, min, max, change}.
        """
        with self.lock:
            record = self.data["devices"].get(ieee)
            if record is None:
                return {"ok": False, "error": "Unknown device", "reason": "unknown"}
            if record["status"] != STATUS_ACTIVE or not record.get("instance"):
                return {"ok": False, "error": "Device is not active in Zigbee2MQTT", "reason": "invalid"}
            match = next(
                (
                    item
                    for item in record.get("reportings") or []
                    if (item["ep"], item["cluster"], item["attribute"]) == (fix["ep"], fix["cluster"], fix["attribute"])
                ),
                None,
            )
            if match is None:
                return {
                    "ok": False,
                    "error": "Zigbee2MQTT doesn't list that reporting setting for this device",
                    "reason": "invalid",
                }
            base_topic = record["instance"]
            name = record.get("friendly_name")
        payload = {
            "id": ieee,
            "endpoint": int(fix["ep"]) if fix["ep"].isdigit() else fix["ep"],
            "cluster": fix["cluster"],
            "attribute": fix["attribute"],
            "minimum_report_interval": fix["min"],
            "maximum_report_interval": fix["max"],
            "reportable_change": fix["change"],
        }
        result = self.request(base_topic, "device/configure_reporting", payload, timeout=30)
        ok = bool(result and result.get("status") == "ok")
        raw = None if ok else ((result or {}).get("error") or "No response from Zigbee2MQTT")
        error = None if ok else friendly_z2m_error(raw)
        new = {**match, "min": fix["min"], "max": fix["max"], "change": fix["change"]}
        where = f" (endpoint {fix['ep']})" if fix["ep"] != "1" else ""
        with self.lock:
            rec = self.data["devices"].get(ieee)
            if ok and rec is not None:
                for item in rec.get("reportings") or []:
                    if (item["ep"], item["cluster"], item["attribute"]) == (
                        fix["ep"],
                        fix["cluster"],
                        fix["attribute"],
                    ):
                        item.update(min=fix["min"], max=fix["max"], change=fix["change"])
            self._add_event(
                _now(),
                base_topic,
                ieee,
                name,
                "reporting changed" if ok else "reporting change failed",
                f"{describe_reporting(new)}{where}" if ok else f"{describe_reporting(match)}{where}: {error}",
            )
            self._changed(structural=True)
        if ok:
            self._health_changed()
        return {"ok": ok, "error": error, "detail": raw, "reason": None if ok else "z2m"}

    def acknowledge_bindings(self, ieee: str) -> bool:
        with self.lock:
            record = self.data["devices"].get(ieee)
            if record is None:
                return False
            if record.get("lost_bindings"):
                self._add_event(
                    _now(),
                    record.get("instance") or "unknown",
                    ieee,
                    record.get("friendly_name"),
                    "binding change accepted",
                    f"{len(record['lost_bindings'])} lost binding(s) dismissed",
                )
            record["lost_bindings"] = []
            self._changed(structural=True)
        self._health_changed()
        return True

    def restore_bindings(self, ieee: str, keys: list[str] | None = None) -> dict:
        """Re-create lost bindings: a bind request for device/group targets, reconfigure for the coordinator.

        keys limits it to those lost bindings; None restores all of them.
        """
        with self.lock:
            record = self.data["devices"].get(ieee)
            if record is None or record["status"] != STATUS_ACTIVE:
                return {"ok": False, "error": "Device is not active in Zigbee2MQTT"}
            base_topic = record["instance"]
            lost = [dict(b) for b in record.get("lost_bindings") or []]
            if keys is not None:
                lost = [b for b in lost if b.get("key") in keys]
        if not lost:
            return {"ok": True, "restored": 0, "failed": []}
        failed: list[str] = []
        errors: list[str] = []
        restored = 0
        if any(b.get("coordinator") for b in lost):
            result = self.reconfigure(ieee)
            if result["ok"]:
                restored += sum(1 for b in lost if b.get("coordinator"))
            else:
                failed += [b.get("label") or b["key"] for b in lost if b.get("coordinator")]
                errors.append(str(result.get("error")))
        for binding in lost:
            if binding.get("coordinator"):
                continue
            target = binding.get("target") or ""
            payload: dict[str, Any] = {"from": ieee, "clusters": [binding.get("cluster")]}
            ep = str(binding.get("ep") or "")
            if ep.isdigit():
                payload["from_endpoint"] = int(ep)
            if target.startswith("group:"):
                # Zigbee2MQTT only accepts a group's friendly name as a bind target, not its ID.
                gid = target.split(":", 1)[1]
                group_name = self.groups.get(base_topic, {}).get(gid)
                if not group_name:
                    failed.append(binding.get("label") or binding["key"])
                    errors.append(f"Group {gid} no longer exists in Zigbee2MQTT")
                    continue
                payload["to"] = group_name
            else:
                to_ieee, _, to_ep = target.partition("/")
                payload["to"] = to_ieee
                if to_ep.isdigit():
                    payload["to_endpoint"] = int(to_ep)
            result = self.request(base_topic, "device/bind", payload, timeout=30)
            if result and result.get("status") == "ok" and not (result.get("data") or {}).get("failed"):
                restored += 1
            else:
                failed.append(binding.get("label") or binding["key"])
                errors.append(friendly_z2m_error((result or {}).get("error") or "No response from Zigbee2MQTT"))
        with self.lock:
            rec = self.data["devices"].get(ieee)
            if rec is not None:
                self._add_event(
                    _now(),
                    base_topic,
                    ieee,
                    rec.get("friendly_name"),
                    "binding restore requested" if not failed else "binding restore failed",
                    f"{restored} of {len(lost)} re-created" + (f": {errors[0]}" if errors else ""),
                )
                self._changed(structural=True)
        ok = not failed
        return {"ok": ok, "restored": restored, "failed": failed, "error": None if ok else errors[0]}
