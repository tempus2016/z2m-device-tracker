"""Network maps: scans, routing history, single points of failure, router placement.

Part of Tracker (tracker.py): these methods use its lock, data and metrics.
"""

from __future__ import annotations

import json
import logging
import time
from datetime import datetime, timezone
from typing import Any

import ghost_routers
import router_load
import scan_playback
import sources
from health import (
    FLAP_LEAVES,
    FLAP_OUTAGES,
    HOP_CHANGES,
    HOP_DAYS,
    KIND_LABELS,
    active_mutes,
)
from route_whatif import what_if
from router_failures import attribute as attribute_failure
from router_failures import parse as parse_failure
from router_failures import record as record_failure
from router_failures import saw_log
from router_failures import summary as failure_summary
from router_placement import rank_areas
from scan_after_change import DAY_SECONDS, MAX_NAMED, changes, clean_trigger, decide, describe
from storage import is_resting
from tracker_base import (
    MAX_DETAIL,
    STATUS_ACTIVE,
    _clean_scans,
    _display_name,
    _dumps,
    _finite,
    _ieee,
    _iso_ts,
    _now,
    _text,
    _write_atomic,
    hop_summary,
    parent_rows,
)

_LOGGER = logging.getLogger("z2m_tracker")


class TopologyMixin:
    def _ingest_networkmap(self, base_topic: str, payload: dict) -> None:
        now = _now()
        status = payload.get("status")
        info = {"scanned_at": now, "status": _text(status, 40), "error": _text(payload.get("error"), MAX_DETAIL)}
        data = payload.get("data")
        value = data.get("value") if status == "ok" and isinstance(data, dict) else None
        # Ghost routers (ghost_routers.py) are counted over scans in a row; a failed scan shows nothing new.
        before = (self.data["networkmap"].get(base_topic) or {}).get("strangers")
        if not isinstance(value, dict):
            if before:
                info["strangers"] = before
            self.data["networkmap"][base_topic] = info
            self._changed(structural=True)
            return
        links = [link for link in value.get("links") or [] if isinstance(link, dict)]
        neighbours: dict[str, list[dict]] = {}
        parents: dict[str, dict] = {}
        children: dict[str, int] = {}
        depth: dict[str, Any] = {}

        def addr(side: Any, fallback: Any) -> str:
            if isinstance(side, dict):
                return _ieee(side.get("ieeeAddr")) or ""
            return _ieee(fallback) or ""

        for link in links:
            source = addr(link.get("source"), link.get("sourceIeeeAddr"))
            target = addr(link.get("target"), link.get("targetIeeeAddr"))
            if not source or not target:
                continue
            lqi = link.get("lqi", link.get("linkquality"))
            # LQI is a number from 0 to 255; anything else (text, NaN) is dropped before it's stored.
            lqi = lqi if _finite(lqi) else None
            relationship = link.get("relationship")
            # Zigbee2MQTT sends a small number here (1 is "parent of"); nothing else is kept.
            relationship = relationship if _finite(relationship) else None
            neighbours.setdefault(source, []).append({"ieee": target, "lqi": lqi, "rel": relationship})
            neighbours.setdefault(target, []).append({"ieee": source, "lqi": lqi, "rel": relationship})
            if relationship == 1:
                current = parents.get(source)
                if current is None or (lqi or 0) > (current.get("lqi") or 0):
                    parents[source] = {"ieee": target, "lqi": lqi}
                children[target] = children.get(target, 0) + 1
            if _finite(link.get("depth")):
                depth[source] = link.get("depth")

        for node in value.get("nodes") or []:
            if not isinstance(node, dict):
                continue
            ieee = _ieee(node.get("ieeeAddr")) or ""
            record = self.data["devices"].get(ieee)
            if record is None or self._on_other_side(base_topic, ieee):
                continue
            nbrs = {}
            for entry in neighbours.get(ieee, []):
                existing = nbrs.get(entry["ieee"])
                if existing is None or (entry["lqi"] or 0) > (existing["lqi"] or 0):
                    nbrs[entry["ieee"]] = entry
            record["routing"] = {
                "scanned_at": now,
                "parent": parents.get(ieee),
                "children": children.get(ieee, 0),
                "depth": depth.get(ieee),
                "neighbours": sorted(nbrs.values(), key=lambda e: -(e["lqi"] or 0))[:12],
            }
        info["nodes"] = len(value.get("nodes") or [])
        info["links"] = len(links)
        if sources.protocol_of(base_topic) == "zigbee":
            listed = any(
                r.get("instance") == base_topic and r["status"] == STATUS_ACTIVE for r in self.data["devices"].values()
            )
            # A scan that arrives before the device list would make every device a stranger.
            found = ghost_routers.strangers(value, self._known_addresses(base_topic)) if listed else None
            tracked = before if found is None else ghost_routers.track(before, found, now)
            if tracked:
                info["strangers"] = tracked
        cause = clean_trigger(self._scan_cause.pop(base_topic, None))
        self._record_scan(base_topic, now, parents, neighbours, cause)
        detail = f"{info['nodes']} nodes, {info['links']} links"
        # The last scan that followed a change stays on the map's top row through later plain scans.
        after = (
            self._after_change(base_topic)
            if cause
            else (self.data["networkmap"].get(base_topic) or {}).get("after_change")
        )
        if after:
            info["after_change"] = after
        if cause and after:
            detail = describe(after, after["first"], after["moved"], after["no_route"], after["no_route_count"])
        self.data["networkmap"][base_topic] = info
        self._add_event(now, base_topic, "network", "Network", "routing scanned", detail)
        self._changed(structural=True)

    # ------------------------------------------------------------ failed deliveries by router

    def _latest_parents(self, base_topic: str) -> dict:
        """Each device's parent in the latest stored scan ({ieee: [parent, lqi]}), or {} without one."""
        scans = self.scans.get(base_topic) or []
        return scans[-1].get("parents") or {} if scans else {}

    def _handle_log(self, base_topic: str, entry: dict) -> None:
        """One line of Zigbee2MQTT's log (bridge/logging): count it when it is a failed delivery.

        Info-level logging sends a line for every message, so this stays cheap and only marks the
        history changed when something was counted (see router_failures.py for what counts).
        """
        self._watch_set_error(base_topic, entry)
        self._keep_log(base_topic, entry)
        today = self._today()
        store = self.data.setdefault("router_failures", {}).setdefault(base_topic, {})
        if saw_log(store, today):
            self._soft_change()
        if str(entry.get("level") or "").lower() not in ("error", "warning", "warn"):
            return
        found = parse_failure(entry.get("message"))
        if not found:
            return
        devices = self.data["devices"]
        ieee = found["ieee"] if found["ieee"] in devices else self.names.get(base_topic, {}).get(found["name"] or "")
        record = devices.get(ieee) if ieee else None
        if not record or record.get("instance") != base_topic or record.get("type") == "Coordinator":
            return
        # A device that is switched off fails every ping; that says nothing about its router.
        if record.get("availability") == "offline":
            return
        how, key = attribute_failure(ieee, self._latest_parents(base_topic))
        if how == "via" and key not in devices:
            how, key = "self", ieee
        if record_failure(store, today, how, key):
            self._soft_change()

    def router_failures(self, base_topic: str) -> dict:
        """Failed deliveries per router over the last 7 days (router_failures.summary)."""
        devices = self.data["devices"]
        store = (self.data.get("router_failures") or {}).get(base_topic)
        parents = {
            ieee: parent
            for ieee, parent in self._latest_parents(base_topic).items()
            if (devices.get(ieee) or {}).get("status") == STATUS_ACTIVE
        }
        names = {ieee: _display_name(r) for ieee, r in devices.items() if r.get("instance") == base_topic}
        info = (self.data.get("bridges") or {}).get(base_topic, {}).get("info") or {}
        return failure_summary(store, self._today(), parents, names, info.get("log_level"))

    def _known_addresses(self, base_topic: str) -> set[str]:
        """Every address a device list has now, plus the network's coordinator: not strangers in a scan."""
        known = {ieee for ieee, record in self.data["devices"].items() if record["status"] == STATUS_ACTIVE}
        coordinator = (((self.data.get("bridges") or {}).get(base_topic) or {}).get("info") or {}).get("coordinator")
        ieee = _ieee(coordinator.get("ieee_address")) if isinstance(coordinator, dict) else None
        if ieee:
            known.add(ieee)
        return known

    def ghost_router_issues(self, base_topic: str, now: float) -> list[dict]:
        """One ghost_router issue per router the last scans show that no device list has, without the
        ones the user snoozed or ignored (dismiss_advice)."""
        tracked = ((self.data.get("networkmap") or {}).get(base_topic) or {}).get("strangers")
        if not tracked:
            return []
        label = sources.label(base_topic)
        snoozed = self.data.get("snoozed_advice") or {}
        dismissed = self.data.get("dismissed_advice") or []
        issues = [
            ghost_routers.issue(
                ghost, base_topic, label, _display_name(ghost["record"] or {}), now, getattr(self, "local_tz", None)
            )
            for ghost in ghost_routers.ghosts(tracked, self.data["devices"])
        ]
        return [i for i in issues if i["key"] not in dismissed and _iso_ts(snoozed.get(i["key"])) <= now]

    # ------------------------------------------------------ scan after a change

    def _mesh_changed(self, base_topic: str, kind: str, record: dict) -> None:
        """A change that moves routes on a network Shepherd may scan: start (or extend) the wait for one
        routing scan. Caller holds the lock."""
        if base_topic not in self.scan_topics or not self.options.get("scan_after_change", True):
            return
        waiting = self.scan_triggers.setdefault(base_topic, [])
        waiting.append(
            {"at": time.time(), "kind": kind, "ieee": record["ieee"], "name": _display_name(record) or record["ieee"]}
        )
        # The first one names the scan and sets the 60 minute limit; the last one sets the 30 minutes.
        del waiting[1:-50]

    def change_scans_due(self, now: float, *, enabled: bool, scans_off: bool, running: bool) -> list[tuple[str, dict]]:
        """Networks whose scan after a change is due now, each with its cause (the first trigger and
        how many more followed). Their triggers are cleared, and so are those of a network whose scan
        is skipped (see scan_after_change.decide for when)."""
        due = []
        with self.lock:
            for topic in list(self.scan_triggers):
                waiting = self.scan_triggers[topic]
                starts = [at for at in self.auto_scans.get(topic) or [] if now - at < DAY_SECONDS]
                self.auto_scans[topic] = starts
                since = datetime.fromtimestamp(now - DAY_SECONDS, tz=timezone.utc).isoformat(timespec="seconds")
                # Counted from the saved scans too, so a restart doesn't hand out four more.
                saved = sum(1 for s in self.scans.get(topic) or [] if s.get("reason") == "change" and s["at"] >= since)
                info = (self.data.get("networkmap") or {}).get(topic) or {}
                try:
                    last_scan = datetime.fromisoformat(info["scanned_at"]).timestamp()
                except (KeyError, TypeError, ValueError):
                    last_scan = None
                verdict = decide(
                    now,
                    [t["at"] for t in waiting],
                    last_scan,
                    max(len(starts), saved),
                    enabled=enabled and topic in self.scan_topics,
                    scans_off=scans_off,
                    running=running or bool(info.get("running_since")),
                    pairing=bool((self.permit.get(topic) or {}).get("on")),
                )
                if verdict["action"] in ("idle", "wait"):
                    if not waiting:
                        del self.scan_triggers[topic]
                    continue
                del self.scan_triggers[topic]
                if verdict["action"] == "skip":
                    _LOGGER.info("No routing scan after the change on %s (%s)", topic, verdict["reason"])
                    continue
                starts.append(now)
                due.append((topic, {**waiting[0], "more": len(waiting) - 1}))
        return due

    def _after_change(self, base_topic: str) -> dict | None:
        """What the newest scan, one that followed a change, shows against the scan before it."""
        scans = self.scans.get(base_topic) or []
        if not scans or scans[-1].get("reason") != "change":
            return None
        scan = scans[-1]
        before = scans[-2] if len(scans) > 1 else None
        devices = self.data["devices"]
        active = {i for i, r in devices.items() if r["status"] == STATUS_ACTIVE and r.get("instance") == base_topic}
        found = changes(before, scan, active, {scan["trigger"]["ieee"]})
        names = [_display_name(devices[i]) or i for i in found["no_route"]]
        return {
            **scan["trigger"],
            "at": scan["at"],
            "before": before["at"] if before else None,
            "first": found["first"],
            "moved": len(found["moved"]),
            "no_route": sorted(names, key=str.lower)[:MAX_NAMED],
            "no_route_count": len(names),
        }

    # ------------------------------------------------------------ scan history

    def load_scans(self, path: str) -> None:
        self.scans_path = path
        try:
            with open(path, encoding="utf-8") as handle:
                data = json.load(handle)
            if isinstance(data, dict):
                self.scans = {topic: _clean_scans(scans) for topic, scans in data.items() if isinstance(scans, list)}
        except (OSError, ValueError):
            self.scans = {}

    def _save_scans(self) -> None:
        if not self.scans_path:
            return
        _write_atomic(self.scans_path, _dumps(self.scans, separators=(",", ":")))

    def _record_scan(
        self, base_topic: str, when: str, parents: dict, neighbours: dict, cause: dict | None = None
    ) -> None:
        devices = self.data["devices"]
        # Only devices the tracker knows: a made-up response can't fill scans.json with strangers.
        record_parents = {
            ieee: [p["ieee"], p.get("lqi")] for ieee, p in parents.items() if ieee in devices and p["ieee"] in devices
        }
        links: dict[str, list] = {}
        for ieee, nbrs in neighbours.items():
            dev = self.data["devices"].get(ieee)
            if not dev or dev.get("type") not in ("Router", "Coordinator"):
                continue
            routers = [
                n for n in nbrs if (self.data["devices"].get(n["ieee"]) or {}).get("type") in ("Router", "Coordinator")
            ]
            for n in sorted(routers, key=lambda x: -(x.get("lqi") or 0))[:4]:
                key = "|".join(sorted([ieee, n["ieee"]]))
                if key not in links or (n.get("lqi") or 0) > (links[key][2] or 0):
                    links[key] = [ieee, n["ieee"], n.get("lqi")]
        scans = self.scans.setdefault(base_topic, [])
        scan = {"at": when, "parents": record_parents, "links": list(links.values())}
        if cause:
            # Optional keys: a scan without them was run by hand or by the nightly schedule.
            scan["reason"] = "change"
            scan["trigger"] = cause
        scans.append(scan)
        del scans[: max(0, len(scans) - 40)]
        try:
            self._save_scans()
        except OSError as err:
            _LOGGER.warning("Saving scan history failed: %s", err)

    def scan_history(self, base_topic: str) -> list:
        with self.lock:
            return list(self.scans.get(base_topic) or [])

    def scan_frames(self, base_topic: str, start: str) -> dict | None:
        """The map's playback: a few stored scans from the one taken at `start` on (scan_playback.page)."""
        # A stored scan never changes, so the work is done outside the lock.
        return scan_playback.page(self.scan_history(base_topic), start)

    def _hop_rows(self, record: dict, now: float, days: int = HOP_DAYS) -> list[dict]:
        since = datetime.fromtimestamp(now - days * 86400, tz=timezone.utc).isoformat(timespec="seconds")
        return parent_rows(self.scans.get(record.get("instance") or "") or [], record["ieee"], since)

    def parent_history(self, ieee: str, days: int = HOP_DAYS) -> dict | None:
        """Parent per routing scan over the last `days`, newest first, for the device panel's History tab."""
        with self.lock:
            record = self.data["devices"].get(ieee)
            if record is None:
                return None
            rows = self._hop_rows(record, time.time(), days)

            def name(parent: str) -> str:
                return _display_name(self.data["devices"].get(parent) or {}) or parent

            summary = hop_summary(rows)
            if summary["best"]:
                summary["best"]["name"] = name(summary["best"]["ieee"])
            return {
                "days": days,
                "threshold": HOP_CHANGES,
                "scans": [{**r, "name": name(r["ieee"])} for r in reversed(rows)],
                **summary,
            }

    def single_points(self, base_topic: str) -> list[dict]:
        """Routers that are the only path to the coordinator for other routers, from the latest scan."""
        scanned_at = (self.data.get("networkmap") or {}).get(base_topic, {}).get("scanned_at")
        if not scanned_at:
            return []
        cached = self._spof_cache.get(base_topic)
        if cached and cached[0] == scanned_at and cached[1] == self.revision:
            return cached[2]
        records = self.data["devices"]
        nodes = {
            ieee
            for ieee, r in records.items()
            if r.get("instance") == base_topic
            and r["status"] == STATUS_ACTIVE
            and r.get("type") in ("Router", "Coordinator")
            and (r.get("routing") or {}).get("scanned_at") == scanned_at
        }
        coordinator = next((i for i in nodes if records[i].get("type") == "Coordinator"), None)
        result: list[dict] = []
        if coordinator:
            edges: dict[str, set[str]] = {i: set() for i in nodes}
            for ieee in nodes:
                for n in (records[ieee].get("routing") or {}).get("neighbours") or []:
                    other = n.get("ieee")
                    if other in nodes and other != ieee and (n.get("lqi") or 0) > 0:
                        edges[ieee].add(other)
                        edges[other].add(ieee)

            def reach(skip: str | None) -> set[str]:
                seen = {coordinator}
                stack = [coordinator]
                while stack:
                    for other in edges[stack.pop()]:
                        if other != skip and other not in seen:
                            seen.add(other)
                            stack.append(other)
                return seen

            connected = reach(None)
            ends_by_parent: dict[str, list[str]] = {}
            for ieee, r in records.items():
                parent = ((r.get("routing") or {}).get("parent") or {}).get("ieee")
                if (
                    r.get("instance") == base_topic
                    and r["status"] == STATUS_ACTIVE
                    and r.get("type") == "EndDevice"
                    and parent
                    and (r.get("routing") or {}).get("scanned_at") == scanned_at
                ):
                    ends_by_parent.setdefault(parent, []).append(ieee)
            for router in sorted(connected - {coordinator}):
                cut = connected - reach(router) - {router}
                if not cut:
                    continue
                behind = [e for p in cut for e in ends_by_parent.get(p, [])]
                result.append(
                    {
                        "ieee": router,
                        "name": _display_name(records[router]) or router,
                        "routers": sorted(
                            ({"ieee": i, "name": _display_name(records[i]) or i} for i in cut),
                            key=lambda x: x["name"].lower(),
                        ),
                        "devices": len(behind),
                        "device_list": sorted(behind),
                        "children": len(ends_by_parent.get(router, [])),
                    }
                )
            result.sort(key=lambda x: -(len(x["routers"]) + x["devices"]))
        self._spof_cache[base_topic] = (scanned_at, self.revision, result)
        return result

    # ------------------------------------------------- how full the routers are

    def router_load(self, base_topic: str, now: float) -> dict[str, dict]:
        """How many end devices each router carries and whether it is filling up (see router_load.loads)."""
        scans = self.scans.get(base_topic)
        protocol = sources.protocol_of(base_topic)
        if not scans or protocol not in router_load.DEFAULT_LIMITS:
            return {}
        # The day is in the key because a forecast, and a last scan that gets old, depend on it.
        key = (scans[-1].get("at"), len(scans), self.revision, int(now // 86400))
        cached = self._load_cache.get(base_topic)
        if cached and cached[0] == key:
            return cached[1]
        records = {i: r for i, r in self.data["devices"].items() if r.get("instance") == base_topic}
        types = {i: r.get("type") for i, r in records.items() if r["status"] == STATUS_ACTIVE and not is_resting(r)}
        limits = {i: n for i, r in records.items() if (n := (r.get("limits") or {}).get("max_children"))}
        rows = router_load.loads(scans, types, limits, protocol, now)
        self._load_cache[base_topic] = (key, rows)
        return rows

    def _router_load_issues(self, base_topic: str, now: float) -> list[dict]:
        """router_filling, one per router or coordinator. Here rather than in device_issues, which skips
        coordinators."""
        out = []
        for ieee, row in self.router_load(base_topic, now).items():
            found = router_load.problem(row)
            record = self.data["devices"][ieee]
            if not found or "router_filling" in active_mutes(record, now):
                continue
            issue = {
                "key": f"router_filling:{ieee}",
                "kind": "router_filling",
                "label": KIND_LABELS["router_filling"],
                "severity": "info",
                "ieee": ieee,
                **found,
                "name": _display_name(record) or ieee,
                "instance": base_topic,
            }
            if record.get("critical"):
                issue["critical"] = True
            out.append(issue)
        return out

    # ----------------------------------------------------- router what-if

    def _scan_nodes(self, base_topic: str) -> tuple[dict[str, dict], str | None, str | None]:
        """Active devices in the latest routing scan of a network, shaped for route_whatif, plus the coordinator."""
        scanned_at = (self.data.get("networkmap") or {}).get(base_topic, {}).get("scanned_at")
        nodes: dict[str, dict] = {}
        coordinator = None
        if not scanned_at:
            return nodes, None, None
        for ieee, record in self.data["devices"].items():
            routing = record.get("routing") or {}
            if (
                record.get("instance") != base_topic
                or record["status"] != STATUS_ACTIVE
                or routing.get("scanned_at") != scanned_at
                or record.get("type") not in ("Coordinator", "Router", "EndDevice")
            ):
                continue
            nodes[ieee] = {
                "type": record["type"],
                "name": _display_name(record) or ieee,
                "parent": (routing.get("parent") or {}).get("ieee"),
                "neighbours": {n["ieee"]: n.get("lqi") for n in routing.get("neighbours") or [] if n.get("ieee")},
            }
            if record["type"] == "Coordinator":
                coordinator = ieee
        return nodes, coordinator, scanned_at

    def router_what_if(self, base_topic: str, ieee: str) -> dict | None:
        """What the latest scan says happens if router `ieee` goes. None if it isn't a router in that scan."""
        with self.lock:
            nodes, coordinator, scanned_at = self._scan_nodes(base_topic)
            if not coordinator or (nodes.get(ieee) or {}).get("type") != "Router":
                return None
            return {"net": base_topic, "scanned_at": scanned_at, **what_if(nodes, coordinator, ieee)}

    def router_placement(self, base_topic: str, now: float) -> dict:
        """Areas where an extra plug-in router would help most (see router_placement.rank_areas)."""
        scanned_at = (self.data.get("networkmap") or {}).get(base_topic, {}).get("scanned_at")
        cached = self._placement_cache.get(base_topic)
        if cached and cached[0] == scanned_at and cached[1] == self.revision:
            return cached[2]
        nodes, coordinator, _ = self._scan_nodes(base_topic)
        # Devices that would have no other router in range if one particular router went.
        no_backup: set[str] = set()
        if coordinator:
            for ieee, node in nodes.items():
                if node["type"] == "Router":
                    no_backup.update(o["ieee"] for o in what_if(nodes, coordinator, ieee)["orphans"])
        day_ago = datetime.fromtimestamp(now - 86400, tz=timezone.utc).isoformat(timespec="seconds")
        leaves = self._leaves_since(day_ago)
        rows = []
        for ieee, record in self.data["devices"].items():
            if (
                record.get("instance") != base_topic
                or record["status"] != STATUS_ACTIVE
                or record.get("type") not in ("Router", "EndDevice")
            ):
                continue
            node = nodes.get(ieee)
            link_lqi = None
            if node and record["type"] == "EndDevice":
                link_lqi = ((record.get("routing") or {}).get("parent") or {}).get("lqi")
            elif node:
                heard = [
                    lqi
                    for other, lqi in node["neighbours"].items()
                    if isinstance(lqi, (int, float))
                    and (nodes.get(other) or {}).get("type") in ("Router", "Coordinator")
                ]
                link_lqi = max(heard) if heard else None
            outages = sum(1 for o in record.get("outages") or [] if (o.get("start") or "") >= day_ago)
            rows.append(
                {
                    "ieee": ieee,
                    "name": _display_name(record) or ieee,
                    "area": record.get("area"),
                    "type": record["type"],
                    "link_lqi": link_lqi,
                    "hops": hop_summary(self._hop_rows(record, now))["changes"] if record["type"] == "EndDevice" else 0,
                    "offline": record.get("availability") == "offline",
                    "flapping": outages >= FLAP_OUTAGES or leaves.get(ieee, 0) >= FLAP_LEAVES,
                    "no_backup": ieee in no_backup,
                }
            )
        result = rank_areas(rows)
        self._placement_cache[base_topic] = (scanned_at, self.revision, result)
        return result
