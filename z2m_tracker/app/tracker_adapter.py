"""The adapter part of Tracker: reads what Home Assistant knows about each network's adapter
(adapter_info.py), records its restarts and updates, and raises its three checks."""

from __future__ import annotations

import time
from typing import Any

import adapter_info
import coordinator_temp
import sources
from tracker_base import _iso_ts

ADAPTER_KINDS = ("adapter_restarts", "adapter_dropping", "adapter_wifi")


class AdapterMixin:
    def adapters_wanted(self) -> dict[str, dict] | None:
        """Zigbee network -> its adapter (adapter_info.candidates). None until Home Assistant's registries
        have been read, so nothing stored is dropped before that."""
        with self.lock:
            if self.adapter_candidates is None:
                return None
            zigbee = [bt for bt in self.base_topics if sources.protocol_of(bt) == "zigbee"]
            out = {}
            for bt in zigbee:
                info = ((self.data.get("bridges") or {}).get(bt) or {}).get("info") or {}
                connection = info.get("connection") or {}
                address = connection.get("target") if connection.get("mode") in ("tcp", "mdns") else None
                found = coordinator_temp.pick(self.adapter_candidates, address, len(zigbee))
                if found:
                    out[bt] = found
            return out

    def record_adapters(self, wanted: dict[str, dict] | None, states: dict[str, Any]) -> None:
        """Store each adapter's reading (`states`: entity id -> HA state or None), note restarts and
        updates in the history, and work out why the network dropped."""
        if wanted is None:
            return
        now = time.time()
        with self.lock:
            for bt in self.base_topics:
                bridge = (self.data.get("bridges") or {}).get(bt)
                found = wanted.get(bt)
                if not found:
                    if bridge and bridge.pop("adapter", None) is not None:
                        self._changed(structural=True)
                    continue
                bridge = self._bridge(bt)
                read = adapter_info.reading(found, states, now)
                record, happened = adapter_info.fold(bridge.get("adapter"), found, read, now)
                bridge["adapter"] = record
                for item in happened:
                    self._adapter_event(bt, item)
                events = [e for e in self.data["events"][-500:] if e.get("instance") == bt]
                if adapter_info.explain(bridge.get("outages") or [], record, events, now) or happened:
                    self._changed(structural=True)
            if wanted:
                self._soft_change()

    def _adapter_event(self, bt: str, item: dict) -> None:
        """Add a restart or an update to the history, at the time it happened. Caller holds the lock."""
        when = adapter_info.iso(item["at"])
        if item["kind"] == "restart":
            ran = max(60, item["ran"])
            up = f"{int(ran // 3600)} h" if ran >= 3600 else f"{int(ran // 60)} min"
            kind, detail = "adapter restarted", f"Was up {up}"
        else:
            kind, detail = "adapter firmware updated", f"{item['from']} → {item['to']}"
        self._add_event(when, bt, "network", "Network", kind, detail)
        # A restart is read some minutes later: put it where it belongs, the list is oldest first.
        events = self.data["events"]
        event = events.pop()
        place = len(events)
        while place and (events[place - 1].get("time") or "") > when:
            place -= 1
        events.insert(place, event)

    def adapter_issues(self, bt: str, label: str, now: float, disabled: Any) -> list[dict]:
        """adapter_restarts, adapter_dropping and adapter_wifi for one network, without the hidden ones."""
        bridge = (self.data.get("bridges") or {}).get(bt) or {}
        record = bridge.get("adapter")
        if not record:
            return []
        out = []

        def add(kind: str, title: str, detail: str, params: dict, ident: str = "adapter") -> None:
            key = f"{kind}:{bt}:{ident}"
            hidden = key in (self.data.get("dismissed_advice") or [])
            if kind in disabled or hidden or _iso_ts((self.data.get("snoozed_advice") or {}).get(key)) > now:
                return
            out.append(
                {
                    "key": key,
                    "kind": kind,
                    "label": title,
                    "severity": "warning",
                    "ieee": f"network:{bt}",
                    "title": title,
                    "detail": detail,
                    "msg": kind,
                    "params": params,
                    "name": f"{label} network",
                    "instance": bt,
                }
            )

        n = adapter_info.restarts_in_day(record, now)
        if n >= adapter_info.RESTARTS_LIMIT:
            add(
                "adapter_restarts",
                "Adapter keeps restarting",
                f"It restarted {n} times in the last 24 hours, and not for a firmware update. "
                "Check its power supply and cable first.",
                {"n": n},
            )
        # ZHA runs inside Home Assistant: every restart of that would count as a lost connection.
        n = 0 if bt == "zha" else adapter_info.drops_in_day(bridge.get("outages"), now)
        if n >= adapter_info.DROPS_LIMIT:
            add(
                "adapter_dropping",
                "Adapter connection keeps dropping",
                f"The connection was lost {n} times in the last 24 hours while the adapter kept running. "
                "Check the network cable, the switch port and Zigbee2MQTT's log.",
                {"n": n},
            )
        since = adapter_info.moved_to_wifi(record, now)
        if since is not None:
            when = adapter_info.iso(since)
            add(
                "adapter_wifi",
                "Adapter moved to Wi-Fi",
                f"It was connected by Ethernet until {when[:10]}. Check the network cable and the switch port.",
                {"since": when},
                str(int(since)),
            )
        return out

    def hidden_adapters(self) -> list[dict]:
        """The adapter problems hidden with dismiss_advice, for Settings > Ignored alerts, like hidden_groups."""
        with self.lock:
            return [
                {
                    "ieee": f"network:{base_topic}",
                    "name": f"{sources.label(base_topic)} network",
                    "kind": kind,
                    "until": until,
                    "key": key,
                }
                for kind in ADAPTER_KINDS
                for key, until, base_topic, _ in self._hidden_by_key(kind)
            ]
