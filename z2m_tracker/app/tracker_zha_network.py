"""ZHA groups and bindings in the tracker: what zha_network.py reads and what it was asked to change.

The groups go through the same code as Zigbee2MQTT's (tracker_groups.py) and the binding helper through the
same engine (binding.py). ZHA has no list of a device's bindings, so `bindings` of a ZHA record holds only
those Shepherd asked for, each with the time in "asked".

Part of Tracker (tracker.py): these methods use its lock and data.
"""

from __future__ import annotations

import binding as binding_engine
from tracker_base import STATUS_ACTIVE, _display_name, _now

ZHA = "zha"
# Clusters that make a device a lock or an alarm (a siren, or a panel that arms one).
GUARDED_CLUSTERS = frozenset({"closuresDoorLock", "ssIasWd", "0x0501"})
MAX_BINDINGS = 200


class ZhaNetworkMixin:
    """ZHA groups and bindings."""

    def apply_groups(self, instance: str, groups: list[dict]) -> None:
        """A group list that isn't from Zigbee2MQTT, in the shape of its bridge/groups."""
        self._apply(f"{instance} groups", self._handle_groups, instance, groups)
        with self.lock:
            for record in self.data["devices"].values():
                # Off the network its bindings are gone with it: pairing it again starts from none.
                if record.get("instance") == ZHA and record.get("status") != STATUS_ACTIVE and record.get("bindings"):
                    record["bindings"] = None
                    self._changed(structural=True)

    def forget_group_left(self, instance: str, gid: str, ieees: set[str]) -> None:
        """Members taken out from here left on purpose: the groups list has nothing to check. The group's
        history keeps the change."""
        with self.lock:
            facts = self.data.get("group_left") or []
            kept = [
                f for f in facts if f.get("instance") != instance or f.get("group") != gid or f.get("ieee") not in ieees
            ]
            if len(kept) != len(facts):
                self.data["group_left"] = kept
                self.revision += 1
                self._changed(structural=True)

    def set_zha_endpoints(self, found: dict[str, dict]) -> None:
        """What ZHA's devices send and accept, for the binding helper. Kept in memory, read again at a start."""
        with self.lock:
            changed = {ieee: io for ieee, io in found.items() if io and io != self.endpoint_io.get(ieee)}
            if changed:
                self.endpoint_io.update(changed)
                self.revision += 1

    def _zha_record(self, ieee: str) -> dict | None:
        record = self.data["devices"].get(ieee)
        return record if record and record.get("instance") == ZHA and record.get("status") == STATUS_ACTIVE else None

    def zha_active(self) -> list[str]:
        with self.lock:
            return [ieee for ieee in self.data["devices"] if self._zha_record(ieee)]

    def zha_name(self, ieee: str) -> str:
        with self.lock:
            return _display_name(self.data["devices"].get(ieee) or {}) or ieee

    def zha_group_ieees(self, gid: str) -> list[str]:
        with self.lock:
            return list((self.group_members.get(ZHA) or {}).get(gid) or [])

    def zha_needs_leave(self, ieees: list[str]) -> list[str]:
        """Names of those that are marked critical, or are a lock or an alarm."""
        with self.lock:
            return [
                self.zha_name(ieee)
                for ieee in dict.fromkeys(ieees)
                if (self.data["devices"].get(ieee) or {}).get("critical")
                or any(GUARDED_CLUSTERS & ep["in"] for ep in (self.endpoint_io.get(ieee) or {}).values())
            ]

    # ------------------------------------------------------------ bindings

    def zha_bind_plan(self, ieee: str, target: str, from_ep: str, clusters: list[str]) -> dict:
        """What a bind would set up: {"group": number or None, "bindings", "ieees"}, or {"error"}. One that
        was asked for before may be asked for again: the device may have been asleep."""
        with self.lock:
            view = self.binding_views().get(ieee) if self._zha_record(ieee) else None
            entry = next((t for t in (view or {}).get("targets") or [] if t["target"] == target), None)
            if entry is None:
                return {"error": "That can no longer be bound"}
            if entry["kind"] == "group":
                gid = target.split(":", 1)[1]
                pair = next((p for p in entry["pairs"] if p["from_ep"] == str(from_ep)), None)
                wanted = list(dict.fromkeys(clusters))
                if pair is None or not wanted or not set(wanted) <= {*pair["offer"], *pair["bound"]}:
                    return {"error": "Those controls can't be bound to this group"}
                found = [(pair["from_ep"], c, target) for c in wanted]
                return {
                    "group": int(gid),
                    "bindings": self._zha_bindings(found),
                    "ieees": [ieee, *self.zha_group_ieees(gid)],
                }
            found = [
                (p["from_ep"], c, f"{target}/{p['to_ep']}") for p in entry["pairs"] for c in [*p["bound"], *p["offer"]]
            ]
            return {"group": None, "bindings": self._zha_bindings(found), "ieees": [ieee, target]}

    @staticmethod
    def _zha_bindings(found: list[tuple[str, str, str]]) -> list[dict]:
        now = _now()
        return [{"key": f"{ep}:{c}>{to}", "ep": ep, "cluster": c, "target": to, "asked": now} for ep, c, to in found]

    def zha_unbind_plan(self, ieee: str, target: str, from_ep: str) -> dict:
        """The stored bindings an unbind removes. ZHA unbinds two devices as a whole, a group by button."""
        with self.lock:
            record = self._zha_record(ieee)
            stored = (record or {}).get("bindings") or []
            other = target.partition("/")[0]
            if target.startswith("group:"):
                mine = [b for b in stored if b.get("target") == target and b.get("ep") == str(from_ep)]
                gid = target.split(":", 1)[1]
                group, gone, ieees = int(gid) if gid.isdigit() else None, False, [ieee, *self.zha_group_ieees(gid)]
            else:
                mine = [b for b in stored if str(b.get("target")).partition("/")[0] == other]
                group, gone, ieees = None, self._zha_record(other) is None, [ieee, other]
            known = [b for b in mine if b.get("cluster") in binding_engine.CONTROL_CLUSTERS]
            if not known:
                return {"error": "That binding is already gone"}
            return {"group": group, "bindings": [dict(b) for b in known], "ieees": ieees, "gone": gone}

    def zha_bound(self, ieee: str, bindings: list[dict]) -> None:
        with self.lock:
            record = self.data["devices"].get(ieee)
            if record is None:
                return
            keys = {b["key"] for b in bindings}
            kept = [b for b in record.get("bindings") or [] if b.get("key") not in keys]
            record["bindings"] = sorted([*kept, *bindings], key=lambda b: b["key"])[:MAX_BINDINGS]
            self._zha_binding_event(ieee, record, "binding asked", bindings)

    def zha_unbound(self, ieee: str, bindings: list[dict], gone: bool) -> None:
        with self.lock:
            record = self.data["devices"].get(ieee)
            if record is None:
                return
            keys = {b["key"] for b in bindings}
            record["bindings"] = [b for b in record.get("bindings") or [] if b.get("key") not in keys]
            self._zha_binding_event(ieee, record, "binding forgotten" if gone else "unbind asked", bindings)

    def _zha_binding_event(self, ieee: str, record: dict, kind: str, bindings: list[dict]) -> None:
        text = "; ".join(self.binding_label(ZHA, b) for b in bindings[:6]) + ("…" if len(bindings) > 6 else "")
        self._add_event(_now(), ZHA, ieee, record.get("friendly_name"), kind, text)
        self._changed(structural=True)
