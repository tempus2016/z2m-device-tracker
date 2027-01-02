"""Groups: the group list, its history, health and audit.

Part of Tracker (tracker.py): these methods use its lock, data and metrics.
"""

from __future__ import annotations

import logging
import time
from datetime import datetime, timezone
from typing import Any

import group_audit
from group_history import apply as apply_group_history
from group_history import prune as prune_group_history
from health import active_mutes
from storage import is_resting
from tracker_base import (
    GROUP_LEFT_DAYS,
    GROUPS_KEEP_DAYS,
    MAX_GROUP_LEFT,
    MAX_GROUPS,
    STATUS_ACTIVE,
    _display_name,
    _ieee,
    _iso_ts,
    _now,
    _text,
    friendly_z2m_error,
)
from tracker_group_edit import LEAVING_SECONDS

_LOGGER = logging.getLogger("z2m_tracker")


class GroupsMixin:
    """Groups: the group list, its history, health and audit."""

    # ----------------------------------------------------------------- groups

    def _handle_groups(self, base_topic: str, groups: list) -> None:
        """bridge/groups: [{id, friendly_name, members: [{ieee_address, endpoint}], scenes}]."""
        names: dict[str, str] = {}
        members: dict[str, list[str]] = {}
        endpoints: dict[str, dict[str, list[int]]] = {}
        pairs: dict[str, list[tuple[str, int | None]]] = {}
        scenes: dict[str, list[str]] = {}
        scene_ids: dict[str, list[dict]] = {}
        for group in groups:
            if not isinstance(group, dict) or not isinstance(group.get("id"), (int, str)) or len(names) >= MAX_GROUPS:
                continue
            gid = _text(str(group["id"]), 64)
            if not gid:
                continue
            names[gid] = _text(group.get("friendly_name")) or f"Group {gid}"
            ieees: list[str] = []
            for member in group.get("members") or []:
                ieee = _ieee(member.get("ieee_address")) if isinstance(member, dict) else None
                if ieee and ieee not in ieees:
                    ieees.append(ieee)
                ep = member.get("endpoint") if isinstance(member, dict) else None
                if ieee and isinstance(ep, int) and not isinstance(ep, bool):
                    eps = endpoints.setdefault(ieee, {}).setdefault(gid, [])
                    if ep not in eps:
                        eps.append(ep)
                if ieee:
                    pair = (ieee, ep if isinstance(ep, int) and not isinstance(ep, bool) else None)
                    if pair not in pairs.setdefault(gid, []):
                        pairs[gid].append(pair)
            members[gid] = ieees
            pairs.setdefault(gid, [])
            listed = group.get("scenes") if isinstance(group.get("scenes"), list) else []
            scenes[gid] = [
                _text(str(s.get("name") or f"Scene {s.get('id')}"), 64) or "Scene"
                for s in listed[:50]
                if isinstance(s, dict)
            ]
            scene_ids[gid] = [
                {"id": s["id"], "name": name}
                for s, name in zip([s for s in listed[:50] if isinstance(s, dict)], scenes[gid], strict=True)
                if isinstance(s.get("id"), int) and not isinstance(s["id"], bool)
            ]
        previous = self.group_members.get(base_topic)
        facts = list(self.data.get("group_left") or [])
        # Forget facts for groups that are gone, and for members that are back in their group.
        kept = [
            f
            for f in facts
            if f.get("instance") != base_topic
            or (f.get("group") in members and f.get("ieee") not in members[f.get("group")])
        ]
        if previous is not None:
            now = _now()
            for gid, current in members.items():
                for ieee in previous.get(gid) or []:
                    if ieee in current:
                        continue
                    asked = self._group_leaving.pop((base_topic, gid, ieee), None)
                    if asked is not None and time.time() - asked < LEAVING_SECONDS:
                        # Taken out from here (tracker_group_edit.py): nothing to check.
                        continue
                    kept = [
                        f
                        for f in kept
                        if not (f.get("instance") == base_topic and f.get("group") == gid and f.get("ieee") == ieee)
                    ]
                    kept.append({"instance": base_topic, "group": gid, "ieee": ieee, "at": now})
            self._forget_ignored_groups(base_topic, set(previous) - set(members))
        kept = kept[-MAX_GROUP_LEFT:]
        if kept != facts:
            self.data["group_left"] = kept
            self._changed(structural=True)
        if (
            names != self.groups.get(base_topic)
            or members != previous
            or pairs != self.group_endpoints.get(base_topic)
            or scenes != self.group_scenes.get(base_topic)
            or scene_ids != self.group_scene_ids.get(base_topic)
        ):
            self.revision += 1
        self.group_endpoints[base_topic] = pairs
        self.group_scenes[base_topic] = scenes
        self.group_scene_ids[base_topic] = scene_ids
        states = self.group_states.get(base_topic) or {}
        for gid in set(states) - set(names):
            del states[gid]
        self.groups[base_topic] = names
        self.group_members[base_topic] = members
        self._remember_groups(base_topic, members, endpoints)
        self._forget_watched_groups(base_topic, set(names))
        self._record_group_history(base_topic, names, members)
        self._watch_set_scenes(base_topic)

    def _forget_ignored_groups(self, base_topic: str, gone: set[str]) -> None:
        """Drop the ignore of each deleted group, so a new group that gets the same ID isn't hidden."""
        snoozed = self.data.get("snoozed_advice") or {}
        dismissed = self.data.get("dismissed_advice") or []
        for key in (f"group_member_offline:{base_topic}:{gid}" for gid in gone):
            if key not in snoozed and key not in dismissed:
                continue
            snoozed.pop(key, None)
            if key in dismissed:
                dismissed.remove(key)
            self._changed(structural=True)

    def _remember_groups(
        self, base_topic: str, members: dict[str, list[str]], endpoints: dict[str, dict[str, list[int]]]
    ) -> None:
        """Each device's groups (with endpoints) in its record, so a replacement can join the same ones.

        A group the device drops out of is kept with the time it left: removing a device from
        Zigbee2MQTT takes it out of its groups too, and the replacement still wants to know them."""
        now = _now()
        cutoff = datetime.fromtimestamp(time.time() - GROUPS_KEEP_DAYS * 86400, tz=timezone.utc).isoformat(
            timespec="seconds"
        )
        current: dict[str, set[str]] = {}
        for gid, ieees in members.items():
            for ieee in ieees:
                current.setdefault(ieee, set()).add(gid)
        for ieee, record in self.data["devices"].items():
            if record.get("instance") != base_topic:
                continue
            known = record.get("groups") if isinstance(record.get("groups"), dict) else {}
            mine = current.get(ieee, set())
            if not known and not mine:
                continue
            updated: dict[str, dict] = {}
            for gid in mine:
                eps = (endpoints.get(ieee) or {}).get(gid) or (known.get(gid) or {}).get("eps") or []
                updated[gid] = {"eps": eps, "left": None}
            for gid, entry in known.items():
                if gid in updated or not isinstance(entry, dict):
                    continue
                left = entry.get("left") or now
                if left >= cutoff:
                    updated[gid] = {"eps": entry.get("eps") or [], "left": left}
            if updated != known:
                if updated:
                    record["groups"] = updated
                else:
                    record.pop("groups", None)
                self._changed(structural=True)

    def _record_group_history(self, base_topic: str, names: dict[str, str], members: dict[str, list[str]]) -> None:
        """Membership, name and created/removed changes per group, kept in history.json (see group_history)."""
        states = self.data.setdefault("group_state", {})
        history = self.data.setdefault("group_history", {}).setdefault(base_topic, {})
        devices = self.data["devices"]
        new_state, changed = apply_group_history(
            states.get(base_topic),
            history,
            names,
            members,
            _now(),
            lambda ieee: _display_name(devices.get(ieee) or {}) or ieee,
        )
        if prune_group_history(history, set(members), datetime.fromtimestamp(time.time(), tz=timezone.utc)):
            changed = True
        if changed:
            states[base_topic] = new_state
            self._changed(structural=True)

    def group_health(self, now: float) -> list[dict]:
        """Each group with its members' state and members that left it recently (still on the network)."""
        devices = self.data["devices"]
        cutoff = datetime.fromtimestamp(now - GROUP_LEFT_DAYS * 86400, tz=timezone.utc).isoformat(timespec="seconds")
        left_by: dict[tuple[str, str], list[dict]] = {}
        for fact in self.data.get("group_left") or []:
            record = devices.get(fact.get("ieee"))
            # A device that left the network drops out of its groups first; only flag it once it's back.
            if (fact.get("at") or "") < cutoff or record is None or record["status"] != STATUS_ACTIVE:
                continue
            left_by.setdefault((fact.get("instance"), fact.get("group")), []).append(
                {"ieee": fact["ieee"], "name": _display_name(record) or fact["ieee"], "at": fact["at"]}
            )
        out = []
        for bt in self.base_topics:
            names = self.groups.get(bt) or {}
            for gid, ieees in (self.group_members.get(bt) or {}).items():
                left = left_by.get((bt, gid), [])
                # An empty group shows too: it is filled or deleted from there.
                members = []
                for ieee in ieees:
                    record = devices.get(ieee) or {}
                    offline = (
                        record.get("status") == STATUS_ACTIVE
                        and record.get("availability") == "offline"
                        and not is_resting(record)
                    )
                    seconds = None
                    if offline and record.get("availability_since"):
                        try:
                            seconds = max(
                                0, int(now - datetime.fromisoformat(record["availability_since"]).timestamp())
                            )
                        except ValueError:
                            seconds = None
                    members.append(
                        {
                            "ieee": ieee,
                            "name": _display_name(record) or ieee,
                            "offline": offline,
                            "offline_seconds": seconds,
                        }
                    )
                state = ((self.data.get("group_state") or {}).get(bt) or {}).get(gid) or {}
                history = ((self.data.get("group_history") or {}).get(bt) or {}).get(gid) or []
                out.append(
                    {
                        "instance": bt,
                        "id": gid,
                        "name": names.get(gid) or f"Group {gid}",
                        "members": members,
                        "total": len(members),
                        "offline": sum(1 for m in members if m["offline"]),
                        "left": left,
                        "since": state.get("since"),
                        "history": list(reversed(history)),
                        **self.group_extras(bt, gid),
                    }
                )
        out.sort(key=lambda g: (-g["offline"], not g["left"], g["name"].lower()))
        return out

    def _group_audit_net(self, base_topic: str) -> dict | None:
        """One network's groups check; None until its bridge/groups arrived."""
        names = self.groups.get(base_topic)
        if names is None:
            return None
        devices = {
            ieee: {
                "status": record.get("status"),
                "name": _display_name(record) or ieee,
                "bindings": record.get("bindings"),
                "lost_bindings": record.get("lost_bindings"),
            }
            for ieee, record in self.data["devices"].items()
            if record.get("instance") == base_topic
        }
        result = group_audit.audit(
            names,
            self.group_endpoints.get(base_topic) or {},
            self.group_scenes.get(base_topic) or {},
            devices,
            self.endpoint_io,
        )
        if base_topic == "zha":
            # ZHA can't take out a member it no longer has as a device.
            result["findings"] = [{**f, "action": None} for f in result["findings"]]
        return result

    def group_audit(self) -> dict:
        """Groups out of step with the device list on every Zigbee2MQTT network (see group_audit.py).
        A view for Network > Groups: no health check and no alert comes from it."""
        findings: list[dict] = []
        nets: dict[str, dict] = {}
        for bt in self.base_topics:
            result = self._group_audit_net(bt)
            if result is None:
                continue
            findings += [{**f, "instance": bt} for f in result["findings"]]
            nets[bt] = {"members": result["members"], "total": result["total"]}
        return {"findings": findings, "nets": nets}

    def remove_group_member(self, base_topic: str, gid: str, ieee: str) -> dict:
        """Take a member that is no longer a device out of a group: bridge/request/group/members/remove.

        Only for a member the groups check flags right now; nothing else can be removed through this."""
        with self.lock:
            result = self._group_audit_net(base_topic) if base_topic in self.base_topics else None
            match = [
                f
                for f in (result or {}).get("findings", [])
                if f["action"] == "remove_member" and f["group"] == gid and f["ieee"] == ieee
            ]
            if not match:
                return {"ok": False, "refused": True, "error": "That member is not out of step with its group"}
            name = self.groups[base_topic].get(gid) or gid
            eps = [ep for i, ep in (self.group_endpoints.get(base_topic) or {}).get(gid) or [] if i == ieee]
            version = str(((self.data.get("bridges") or {}).get(base_topic) or {}).get("info", {}).get("version") or "")
        legacy = version[:1].isdigit() and int(version.split(".", 1)[0]) < 2
        for ep in eps or [None]:
            if legacy:
                payload: dict[str, Any] = {"group": name, "device": f"{ieee}/{ep}" if ep else ieee}
            else:
                payload = {"group": name, "device": ieee, "skip_disable_reporting": True}
                if ep:
                    payload["endpoint"] = ep
            answer = self.request(base_topic, "group/members/remove", payload, timeout=20)
            if not (answer and answer.get("status") == "ok"):
                error = friendly_z2m_error((answer or {}).get("error") or "No response from Zigbee2MQTT")
                return {"ok": False, "error": error}
        return {"ok": True, "group": name}

    def _group_issues(self, now: float) -> list[dict]:
        """One group_member_offline issue per group with members offline too long, without the groups the
        user snoozed or ignored (dismiss_advice) and the members whose offline check is ignored."""
        if "group_member_offline" in set(self.options.get("disabled_checks") or []):
            return []
        limit = max(0, int(self.options.get("offline_alert_minutes", 60))) * 60
        devices = self.data["devices"]
        snoozed = self.data.get("snoozed_advice") or {}
        dismissed = self.data.get("dismissed_advice") or []
        out = []
        for group in self.group_health(now):
            key = f"group_member_offline:{group['instance']}:{group['id']}"
            if key in dismissed or _iso_ts(snoozed.get(key)) > now:
                continue
            late = [
                m
                for m in group["members"]
                if m["offline"]
                and (m["offline_seconds"] or 0) >= limit
                and "offline" not in active_mutes(devices.get(m["ieee"]) or {}, now)
            ]
            if not late:
                continue
            names = ", ".join(m["name"] for m in late)
            n, total = len(late), group["total"]
            out.append(
                {
                    "key": key,
                    "kind": "group_member_offline",
                    "label": "Group members offline",
                    "severity": "info",
                    "ieee": f"group:{group['instance']}:{group['id']}",
                    "title": "Group members offline",
                    "detail": f"{n} of {total} member{'' if total == 1 else 's'} offline: {names}.",
                    "msg": "group_member_offline",
                    "params": {"n": n, "total": total, "names": names},
                    "name": group["name"],
                    "instance": group["instance"],
                }
            )
        return out
