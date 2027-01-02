"""Health checks and what feeds them: suggestions, retained messages, assignments, storage, leftovers and usage in Home Assistant.

Part of Tracker (tracker.py): these methods use its lock, data and metrics.
"""

from __future__ import annotations

import json
import logging
import time
import uuid
from datetime import date, datetime, timezone
from typing import Any

import assignments as owners
import firmware_notes
import month_totals
import since as since_last
import sources
from community import build_report, community_issues, issue_url, model_key, record_model, report_text
from health import (
    device_issues,
    group_power_loss,
    group_router_outages,
    group_silences,
)
from history_import import IEEE_RE
from mesh_score import record as record_mesh_score
from mesh_score import score as mesh_score
from mesh_score import summary as mesh_summary
from naming import naming_issues
from reliability import model_reliability
from retained import counts as retained_counts
from retained import stale_entries
from storage import check_group, clean_groups, is_resting, is_stored
from tracker_base import (
    ADVICE_KINDS,
    STATUS_ACTIVE,
    STATUS_REMOVED,
    SUGGEST_NEW_DAYS,
    SUGGEST_OFFLINE_SECONDS,
    SUGGEST_REMOVED_DAYS,
    USAGE_KEYS,
    USAGE_LIMIT,
    USAGE_LINE_NAMES,
    USAGE_MAX_AGE,
    USAGE_NAME_MAX,
    _age_seconds,
    _display_name,
    _finite,
    _iso_ts,
    _model_key,
    _now,
    _slug,
    _stack_of,
    friendly_z2m_error,
)

_LOGGER = logging.getLogger("z2m_tracker")

# The problems that mean nothing is heard from a device.
LONG_OFFLINE_KINDS = frozenset({"offline", "silent", "late"})


class HealthMixin:
    """Health checks and what feeds them: suggestions, retained messages, assignments, storage, leftovers and usage in Home Assistant."""

    # ----------------------------------------------------------------- health

    def _suggestions(self) -> dict[str, list[dict]]:
        removed_by_name: dict[str, list[dict]] = {}
        for record in self.data["devices"].values():
            if record["status"] != STATUS_REMOVED or record.get("successor"):
                continue
            for entry in record.get("names") or []:
                if entry.get("name") and not IEEE_RE.match(entry["name"].lower()):
                    removed_by_name.setdefault(_slug(entry["name"]), []).append(record)
        out: dict[str, list[dict]] = {}
        for record in self.data["devices"].values():
            if record["status"] != STATUS_ACTIVE or not record.get("friendly_name"):
                continue
            seen = set(record.get("predecessors") or [])
            for old in removed_by_name.get(_slug(record["friendly_name"]), []):
                if old["ieee"] != record["ieee"] and old["ieee"] not in seen:
                    seen.add(old["ieee"])
                    out.setdefault(record["ieee"], []).append(
                        {"ieee": old["ieee"], "name": _display_name(old), "removed_at": old.get("removed_at")}
                    )
        self._model_suggestions(out)
        return out

    def _model_suggestions(self, out: dict[str, list[dict]]) -> None:
        """A new, still unnamed device of the same model as one that went offline or was removed is
        probably its replacement: suggest it on both devices (reason "model_new" on the old device,
        "model_old" on the new one), so either page offers Replace.... Zigbee2MQTT devices only."""
        now = time.time()
        devices = self.data["devices"]
        olds: dict[str, list[dict]] = {}
        for record in devices.values():
            if (
                record.get("successor")
                # Put away on purpose: offline isn't a fault, so nothing is replacing it.
                or is_resting(record)
                or record.get("type") == "Coordinator"
                or _stack_of(record.get("instance")) != "z2m"
                or not record.get("model")
            ):
                continue
            if record["status"] == STATUS_REMOVED:
                gone = _age_seconds(record.get("removed_at"), now)
                if gone is None or gone > SUGGEST_REMOVED_DAYS * 86400:
                    continue
            elif record["status"] == STATUS_ACTIVE and record.get("availability") == "offline":
                gone = _age_seconds(record.get("availability_since"), now)
                if gone is None or gone < SUGGEST_OFFLINE_SECONDS:
                    continue
            else:
                continue
            olds.setdefault(_model_key(record.get("vendor"), record["model"]), []).append(record)
        if not olds:
            return
        for new in devices.values():
            if (
                new["status"] != STATUS_ACTIVE
                or new.get("predecessors")
                or _stack_of(new.get("instance")) != "z2m"
                or not IEEE_RE.match(str(new.get("friendly_name") or "").lower())
            ):
                continue
            joined = _age_seconds(new.get("first_seen"), now)
            if joined is None or joined > SUGGEST_NEW_DAYS * 86400:
                continue
            for old in olds.get(_model_key(new.get("vendor"), new.get("model")) or "", []):
                if old["ieee"] == new["ieee"] or new["ieee"] in (old.get("not_replacements") or []):
                    continue
                if any(s["ieee"] == old["ieee"] for s in out.get(new["ieee"], [])):
                    continue
                out.setdefault(old["ieee"], []).append(
                    {
                        "ieee": new["ieee"],
                        "name": _display_name(new) or new["ieee"],
                        "reason": "model_new",
                        "model": new.get("model"),
                        "joined": new.get("first_seen"),
                    }
                )
                out.setdefault(new["ieee"], []).append(
                    {
                        "ieee": old["ieee"],
                        "name": _display_name(old) or old["ieee"],
                        "reason": "model_old",
                        "model": old.get("model"),
                        "removed_at": old.get("removed_at"),
                        "offline_since": old.get("availability_since") if old["status"] == STATUS_ACTIVE else None,
                    }
                )

    def dismiss_replacement(self, old_ieee: str, new_ieee: str) -> bool:
        """ "Not this one": stop suggesting new_ieee as the replacement of old_ieee."""
        with self.lock:
            old = self.data["devices"].get(old_ieee)
            if old is None or new_ieee not in self.data["devices"]:
                return False
            mine = [x for x in old.get("not_replacements") or [] if x != new_ieee]
            old["not_replacements"] = (mine + [new_ieee])[-20:]
            self._changed(structural=True)
        self._health_changed()
        return True

    # ------------------------------------------------- single points of failure

    def community_report(self, ieee: str, choice: dict) -> dict | None:
        """The rating report for the model of `ieee`, as it will be posted, and the GitHub link that posts it.

        Covers every active device of that model on all networks. None for an unknown device or one
        without a model. `problems` lists choices that still need fixing (only the verdict can be missing).
        """
        if self.community is None:
            return None
        now = time.time()
        with self.lock:
            record = self.data["devices"].get(ieee)
            found = record_model(record) if record else None
            if found is None or record.get("type") == "Coordinator":
                return None
            same = [
                r
                for r in self.data["devices"].values()
                if r.get("status") == STATUS_ACTIVE and r.get("type") != "Coordinator" and record_model(r) == found
            ] or [record]
            bridge = ((self.data.get("bridges") or {}).get(record.get("instance")) or {}).get("info") or {}
            rows = model_reliability(same, self.data["events"], now)
            lqis = []
            for r in same:
                summary = self.metrics.summary(r["ieee"], now)
                value = summary.get("lqi_prev_7d")
                if value is None:
                    value = summary.get("lqi_24h")
                if isinstance(value, (int, float)):
                    lqis.append(float(value))
        # Keyed by the model as this install names it, so it stays the same once the model is in the file.
        reporter = self.community.reporter(model_key(*found))
        fields, comment, problems = build_report(same, bridge, rows[0] if rows else None, lqis, reporter, choice, now)
        return {
            "fields": [[k, v] for k, v in fields],
            "text": report_text(fields),
            "comment": comment,
            "url": issue_url(fields, comment),
            "problems": problems,
        }

    def stale_retained(self) -> list[dict] | None:
        """Retained topics from the last broker scan that belong to no current device.

        None until there is a scan and every network has sent its device list: before that, the
        current names aren't known and every topic would look stale."""
        store = self.retained
        if store is None or store.scanned_at is None or not self.lists_ready.is_set():
            return None
        topics = store.items()
        with self.lock:
            return stale_entries(topics, self.data["devices"], self.names, self.groups, self.mqtt_topics)

    def _retained_issues(self) -> list[dict]:
        if "stale_retained" in set(self.options.get("disabled_checks") or []):
            return []
        stale = self.stale_retained()
        if not stale:
            return []
        n = len(stale)
        example = stale[0]["topic"]
        return [
            {
                "key": "stale_retained:broker",
                "kind": "stale_retained",
                "label": "Stale retained messages",
                "severity": "info",
                "ieee": "network:broker",
                "title": "Stale retained messages",
                "detail": f"{n} retained message{'s belong' if n != 1 else ' belongs'} to no current device, "
                f"e.g. {example}. Review on Network → Broker.",
                "msg": "stale_retained",
                "params": {"n": n, "topic": example},
                "name": "MQTT broker",
                "instance": None,
            }
        ]

    def retained_payload(self) -> dict:
        """The Broker page's list of stale retained messages (first 500) and the scan state."""
        store = self.retained
        status = store.status() if store is not None else {"scanned_at": None, "error": None, "truncated": False}
        stale = self.stale_retained()
        return {
            **status,
            "ready": stale is not None,
            "total": len(stale or []),
            "counts": retained_counts(stale or []),
            "stale": (stale or [])[:500],
        }

    def last_seen_off(self, base_topic: str) -> bool:
        """True when the network's Zigbee2MQTT settings say advanced.last_seen is "disable".
        False while its settings haven't been seen, or don't mention it."""
        value = ((self.data.get("z2m_config") or {}).get(base_topic) or {}).get("advanced.last_seen")
        try:
            return value is not None and json.loads(value) in ("disable", False)
        except ValueError:
            return False

    def _local_day(self, now: float | None = None) -> date:
        return datetime.fromtimestamp(time.time() if now is None else now, tz=self.local_tz).date()

    def assignment_view(self, now: float | None = None) -> dict:
        """Who has which open problem, and the names offered in the dialog (assignments.py)."""
        with self.lock:
            return {
                "by_key": owners.view(
                    self.data.get("assignments") or {}, {i["key"] for i in self.issues}, self._local_day(now)
                ),
                "people": list(self.data.get("assignment_people") or []),
            }

    def assign_issue(self, key: Any, who: Any, remind: Any, now: float | None = None) -> dict:
        """Give an open problem to someone, change it, or clear it (who None). The problem itself is
        not muted or dismissed."""
        now = time.time() if now is None else now
        with self.lock:
            try:
                kept, people = owners.assign(
                    self.data.get("assignments") or {},
                    self.data.get("assignment_people") or [],
                    {i["key"] for i in self.issues},
                    key,
                    who,
                    remind,
                    now,
                    self._local_day(now),
                )
            except ValueError as err:
                return {"ok": False, "error": str(err)}
            self.data["assignments"] = kept
            self.data["assignment_people"] = people
            self._changed(structural=True)
            return {"ok": True}

    def forget_assignee(self, name: Any) -> dict:
        """Take a name off the list offered in the dialog. Problems that person has keep the name."""
        with self.lock:
            try:
                people = owners.forget_person(self.data.get("assignment_people") or [], name)
            except ValueError as err:
                return {"ok": False, "error": str(err)}
            self.data["assignment_people"] = people
            self._changed(structural=True)
            return {"ok": True}

    def waiting_on(self, mark: bool = False, now: float | None = None) -> dict[str, str]:
        """Open problems whose reminder day has come, for the daily summary. With `mark` they are
        remembered as listed, so each is listed once."""
        with self.lock:
            kept = self.data.get("assignments") or {}
            due = owners.waiting(kept, self.issues, self._local_day(now), self.local_tz)
            if mark and due:
                self.data["assignments"] = owners.mark_reminded(kept, due)
                self.dirty = True
            return due

    def dismiss_advice(self, key: str, days: float | None = None) -> bool:
        """Hide one problem of an ADVICE_KINDS kind (such as last_seen_off:<base topic>) for good, or for
        `days`. The last choice counts: it replaces an earlier one for the same key."""
        with self.lock:
            automation = self._is_broken_automation(key)
            if not automation and not any(i["key"] == key and i["kind"] in ADVICE_KINDS for i in self.issues):
                return False
            snoozed = self.data.setdefault("snoozed_advice", {})
            dismissed = self.data.setdefault("dismissed_advice", [])
            if days:
                now = time.time()
                for old in [k for k, until in snoozed.items() if _iso_ts(until) <= now]:
                    del snoozed[old]
                snoozed[key] = datetime.fromtimestamp(now + float(days) * 86400, tz=timezone.utc).isoformat(
                    timespec="seconds"
                )
                if key in dismissed:
                    dismissed.remove(key)
            else:
                snoozed.pop(key, None)
                if key not in dismissed:
                    dismissed.append(key)
            self.issues = [i for i in self.issues if i["key"] != key]
            self._changed(structural=True)
        if automation:
            # All of them share one problem on Health: count it again without this one.
            self._health_changed()
        return True

    def restore_advice(self, key: str) -> bool:
        """Bring back what dismiss_advice hid. False when the key isn't hidden."""
        with self.lock:
            snoozed = self.data.get("snoozed_advice") or {}
            dismissed = self.data.get("dismissed_advice") or []
            if key not in snoozed and key not in dismissed:
                return False
            snoozed.pop(key, None)
            if key in dismissed:
                dismissed.remove(key)
            self._changed(structural=True)
        self._health_changed()
        return True

    def _hidden_by_key(self, kind: str) -> list[tuple[str, str | None, str, str]]:
        """What dismiss_advice hides of one kind whose keys are <kind>:<base topic>:<id>, sorted by key:
        (key, until, base topic, id). `until` is None for one hidden for good. Caller holds the lock."""
        now = time.time()
        snoozed = self.data.get("snoozed_advice") or {}
        hidden = {key: until for key, until in snoozed.items() if _iso_ts(until) > now}
        hidden.update(dict.fromkeys(self.data.get("dismissed_advice") or []))
        out = []
        for key, until in sorted(hidden.items(), key=lambda h: h[0]):
            found, _, rest = key.partition(":")
            if found == kind:
                base_topic, _, ident = rest.rpartition(":")
                out.append((key, until, base_topic, ident))
        return out

    def hidden_ghost_routers(self) -> list[dict]:
        """The ghost routers hidden with dismiss_advice, for Settings > Ignored alerts. `until` is None
        for one hidden for good."""
        kind = "ghost_router"
        with self.lock:
            return [
                {
                    "ieee": f"network:{base_topic}",
                    "name": _display_name(self.data["devices"].get(ieee) or {}) or ieee,
                    "kind": kind,
                    "until": until,
                    "key": key,
                }
                for key, until, base_topic, ieee in self._hidden_by_key(kind)
            ]

    def hidden_groups(self) -> list[dict]:
        """The groups whose members-offline problem is hidden with dismiss_advice, listed the same way.
        A group is named by its ID until Zigbee2MQTT's group list has arrived."""
        kind = "group_member_offline"
        with self.lock:
            return [
                {
                    "ieee": f"group:{base_topic}:{gid}",
                    "name": (self.groups.get(base_topic) or {}).get(gid) or f"Group {gid}",
                    "kind": kind,
                    "until": until,
                    "key": key,
                }
                for key, until, base_topic, gid in self._hidden_by_key(kind)
            ]

    def turn_on_last_seen(self, base_topic: str) -> dict:
        """Ask Zigbee2MQTT to add a last_seen time to every message (advanced.last_seen: ISO_8601)."""
        if base_topic not in self.base_topics:
            return {"ok": False, "error": "Unknown network"}
        try:
            reply = self.request(base_topic, "options", {"options": {"advanced": {"last_seen": "ISO_8601"}}}, 15)
        except RuntimeError as err:
            return {"ok": False, "error": str(err)}
        if reply is None:
            return {"ok": False, "error": "Zigbee2MQTT didn't answer within 15 s."}
        if reply.get("status") != "ok":
            return {"ok": False, "error": friendly_z2m_error(reply.get("error"))}
        _LOGGER.info("Turned on last_seen in Zigbee2MQTT (%s)", base_topic)
        return {"ok": True, "restart_required": bool((reply.get("data") or {}).get("restart_required"))}

    # ---------------------------------------------------------------- storage

    def set_stored(self, ieees: Any, stored: bool, group: str | None = None) -> int:
        """Put devices in storage (no health checks) or bring them back. Returns how many changed.

        Only devices still on a network can be stored; any device can be brought back."""
        changed = 0
        if not isinstance(ieees, list):
            return 0
        with self.lock:
            now = _now()
            for ieee in dict.fromkeys(i for i in ieees if isinstance(i, str)):
                record = self.data["devices"].get(ieee)
                if record is None or is_stored(record) == stored:
                    continue
                if stored:
                    if record["status"] != STATUS_ACTIVE or record.get("type") == "Coordinator":
                        continue
                    away = now if record.get("availability") == "offline" else None
                    record["stored"] = {"since": now, "group": group, "away": away}
                    self._add_event(now, record.get("instance"), ieee, _display_name(record), "stored", "")
                else:
                    del record["stored"]
                    self._add_event(now, record.get("instance"), ieee, _display_name(record), "unstored", "")
                changed += 1
            if changed:
                self._changed(structural=True)
        if changed:
            self._health_changed()
        return changed

    def storage_groups(self) -> list[dict]:
        """Each storage group with its members, how many are stored, and members that are gone."""
        with self.lock:
            devices = self.data["devices"]
            out = []
            for group in clean_groups(self.data.get("storage_groups")):
                members = [devices[i] for i in group["devices"] if i in devices]
                out.append(
                    {
                        "id": group["id"],
                        "name": group["name"],
                        "devices": [r["ieee"] for r in members],
                        "stored": sum(1 for r in members if is_stored(r)),
                        "active": sum(1 for r in members if r["status"] == STATUS_ACTIVE),
                    }
                )
            return sorted(out, key=lambda g: g["name"].casefold())

    def save_storage_group(self, raw: Any) -> dict:
        """Add a storage group or change one: {"ok", "id"} or {"ok": False, "error"}."""
        with self.lock:
            groups = clean_groups(self.data.get("storage_groups"))
            known = {i for i, r in self.data["devices"].items() if r.get("type") != "Coordinator"}
            group, error = check_group(raw, known, groups)
            if error:
                return {"ok": False, "error": error}
            if group["id"] is None:
                group["id"] = uuid.uuid4().hex[:12]
                groups.append(group)
            else:
                groups = [group if g["id"] == group["id"] else g for g in groups]
            self.data["storage_groups"] = groups
            self._changed(structural=True)
            return {"ok": True, "id": group["id"]}

    def remove_storage_group(self, gid: str) -> bool:
        """Delete a group. Its devices stay as they are (stored ones stay stored)."""
        with self.lock:
            groups = clean_groups(self.data.get("storage_groups"))
            kept = [g for g in groups if g["id"] != gid]
            if len(kept) == len(groups):
                return False
            self.data["storage_groups"] = kept
            for record in self.data["devices"].values():
                if is_stored(record) and record["stored"].get("group") == gid:
                    record["stored"]["group"] = None
            self._changed(structural=True)
            return True

    def store_group(self, gid: str, stored: bool) -> int | None:
        """Store or bring back every device of a group. None for an unknown group, else how many changed."""
        with self.lock:
            group = next((g for g in clean_groups(self.data.get("storage_groups")) if g["id"] == gid), None)
        if group is None:
            return None
        return self.set_stored(group["devices"], stored, gid if stored else None)

    def _health_changed(self) -> None:
        """Something a check looks at was set. The checks run at once, or (defer_health) just before
        the issues are next read: thirty settings in a row then cost one pass over the devices, not thirty."""
        if self.defer_health:
            self._health_pending = True
        else:
            self.evaluate_health()

    def flush_health(self) -> None:
        if self._health_pending:
            self.evaluate_health()

    def long_offline_days(self, record: dict | None, now: float) -> int | None:
        """How many days a device has been quiet, once that is long enough to ask what became of it
        (long_offline_days, 0 = never ask). None before that."""
        limit = self.options.get("long_offline_days", 14)
        heard = _iso_ts((record or {}).get("last_seen")) or _iso_ts((record or {}).get("availability_since"))
        if not limit or not heard:
            return None
        days = int((now - heard) // 86400)
        return days if days >= limit else None

    def remove_long_offline(self, ieee: str) -> dict:
        """Remove a device that has been gone for long from Zigbee2MQTT. Its history stays here.

        Only one Health asks about: anything heard since is refused, so a stale page can't take a
        working device off the network."""
        with self.lock:
            record = self.data["devices"].get(ieee)
            if record is None or record["status"] != STATUS_ACTIVE or record.get("type") == "Coordinator":
                return {"ok": False, "error": "Not a device in Zigbee2MQTT"}
            if _stack_of(record["instance"]) != "z2m":
                return {"ok": False, "error": "Only a Zigbee2MQTT device can be removed here"}
            asked = any(i["ieee"] == ieee and i.get("long_days") for i in self.issues)
            if not asked or self.long_offline_days(record, time.time()) is None:
                return {"ok": False, "error": "This device hasn't been offline long enough, or it's back"}
        try:
            result = self.remove_from_z2m(ieee)
        except RuntimeError as err:
            return {"ok": False, "error": str(err)}
        return {"ok": result["ok"], "error": result.get("error")}

    def evaluate_health(self) -> tuple[list[dict], bool]:
        self._health_pending = False
        now = time.time()
        self.coordinator_backups()
        with self.lock:
            self.expire_commands(now)
            suggestions = self._suggestions()
            context = self._context(now)
            issues = []
            lqi_by_net: dict[str, list[float]] = {}
            signal_by_net: dict[str, list[float]] = {}
            # Devices of a network not listened to keep their history but get no checks.
            live = {ieee: r for ieee, r in self.data["devices"].items() if not self.is_frozen(r)}
            summaries: dict[str, dict] = {}
            self._summaries = (now, summaries)
            # Devices whose battery level can't be trusted get their time-based estimate here, so
            # the low battery check still speaks up for them.
            battery_trust = self.battery_trust()
            today = self._today()
            for record in live.values():
                summaries[record["ieee"]] = self.metrics.summary(record["ieee"], now)
                if record["ieee"] in battery_trust:
                    summaries[record["ieee"]] = self.battery_estimate(
                        record, summaries[record["ieee"]], {}, today, battery_trust
                    )
                # The low battery check reads the estimate with the cold allowed for (battery_cold.py).
                summaries[record["ieee"]] = self.cold_adjusted(record, summaries[record["ieee"]])
                if "battery_drain" in summaries[record["ieee"]]:
                    temp = self.battery_in_cold(record)
                    if temp is not None:
                        summaries[record["ieee"]] = {**summaries[record["ieee"]], "battery_temp": temp}
                protocol = sources.protocol_of(record.get("instance"))
                if protocol in ("wifi", "zwave", "bluetooth"):
                    rssi = self.metrics.rssi_summary(record["ieee"], now)
                    summaries[record["ieee"]]["rssi"] = rssi
                    if (
                        protocol in ("wifi", "bluetooth")
                        and record["status"] == STATUS_ACTIVE
                        and _finite(rssi.get("avg_24h"))
                    ):
                        signal_by_net.setdefault(record.get("instance") or "", []).append(rssi["avg_24h"])
                summary = {**summaries[record["ieee"]], **context.get(record["ieee"], {})}
                if (
                    record["status"] == STATUS_ACTIVE
                    and record.get("type") != "Coordinator"
                    and isinstance(summary.get("lqi_24h"), (int, float))
                ):
                    lqi_by_net.setdefault(record.get("instance") or "", []).append(summary["lqi_24h"])
                info = self._rhythm(record, now) if self._uses_rhythm(record) else None
                profile = self.report_profile(record, summary, now, info)
                limit = (profile["every"] or 0) if sources.can_fire("late", record.get("instance")) else 0
                self._report_limits[record["ieee"]] = limit
                summary["report_every"] = limit
                if profile["source"] == "learned" and info:
                    summary["report_source"] = "learned"
                    # The silence the limit that fired was built from: the one for this time of week.
                    # An irregular device has no such limit: its longest normal silence set this one.
                    summary["rhythm_longest"] = info["slot_longest"] or info["longest"]
                elif profile["source"] == "model":
                    summary["report_source"] = "model"
                for issue in device_issues(record, summary, self.options, now, suggestions.get(record["ieee"], [])):
                    issue["name"] = _display_name(record) or record["ieee"]
                    issue["instance"] = record["instance"]
                    issues.append(issue)
            group_router_outages(issues, live, self.options, now)
            group_silences(issues, live, self.options)
            group_power_loss(issues, live, self.options, now)
            issues.extend(self._network_issues(now))
            issues.extend(self._retained_issues())
            issues.extend(self._automation_issues())
            issues.extend(self._group_issues(now))
            issues.extend(self.group_missed_issues())
            issues.extend(self._goal_issues(now))
            # Stored devices (put away for the season) and those off duty get no checks.
            checked = [r for r in live.values() if not is_resting(r)]
            for issue in naming_issues(checked, self.options, now):
                record = self.data["devices"][issue["ieee"]]
                issue["name"] = _display_name(record) or record["ieee"]
                issue["instance"] = record["instance"]
                issues.append(issue)
            issues.extend(self._disagree_issues(checked, now))
            notes = firmware_notes.clean_notes(self.data.get("firmware_notes"))
            for issue in firmware_notes.note_issues(notes, {r["ieee"]: r for r in checked}, self.options, now):
                record = self.data["devices"][issue["ieee"]]
                issue["name"] = _display_name(record) or record["ieee"]
                issue["instance"] = record["instance"]
                issues.append(issue)
            if self.community is not None:
                for issue in community_issues(checked, self.community, self.options, now):
                    record = self.data["devices"][issue["ieee"]]
                    issue["name"] = _display_name(record) or record["ieee"]
                    issue["instance"] = record["instance"]
                    issues.append(issue)
            for issue in issues:
                if issue["kind"] in LONG_OFFLINE_KINDS:
                    days = self.long_offline_days(self.data["devices"].get(issue["ieee"]), now)
                    if days is not None:
                        issue["long_days"] = days
            order = {"warning": 0, "info": 1}
            issues.sort(key=lambda i: (order.get(i["severity"], 2), i["name"].lower()))

            def shape(items: list[dict]) -> list:
                return [
                    (i["key"], i.get("behind"), i.get("devices"), i.get("power_devices"), i.get("silent_devices"))
                    for i in items
                ]

            changed = shape(issues) != shape(self.issues)
            self.issues = issues
            # A problem that has been gone for a day loses its owner (assignments.py).
            kept, dropped = owners.expire(self.data.get("assignments") or {}, {i["key"] for i in issues}, now)
            if dropped:
                self.data["assignments"] = kept
                self.dirty = True
                changed = True

            # When each problem started and ended, for "Since you last looked" (since.py). Not in the
            # first minutes of a run: until the networks have reported, problems come and go.
            if now - self.started >= since_last.SETTLE_SECONDS:
                self.data["issue_log"], logged = since_last.track_issues(self.data.get("issue_log"), issues, now)
                if logged:
                    self._soft_change()
                self._count_months(now)
                if self._follow_repairs(issues, now):
                    self.dirty = True
                    changed = True
            if self._update_mesh_scores(issues, lqi_by_net, signal_by_net):
                changed = True
            if changed:
                self.revision += 1
            self.refresh_stand_ins()
        return issues, changed

    def _count_months(self, now: float) -> None:
        """Add new messages and solved problems to the monthly totals for the review (month_totals.py)."""
        skip = {ieee for ieee, r in self.data["devices"].items() if r.get("type") == "Coordinator"}
        totals = month_totals.update(
            self.data.get("month_totals"),
            lambda first, before: self.metrics.message_hours(first, before, skip),
            self.data.get("issue_log"),
            now,
            self.local_tz,
        )
        if totals is not None:
            self.data["month_totals"] = totals
            self._soft_change()

    def _mesh_inputs(
        self, bt: str, issues: list[dict], lqis: list[float], signals: list[float] | None = None
    ) -> dict | None:
        """The four parts of a network's mesh score (see mesh_score), or None without devices."""
        devs = [
            r
            for r in self.data["devices"].values()
            if r.get("instance") == bt
            and r["status"] == STATUS_ACTIVE
            and r.get("type") != "Coordinator"
            and not is_resting(r)
        ]
        scanned_at = (self.data.get("networkmap") or {}).get(bt, {}).get("scanned_at")
        backup = backup_of = None
        if scanned_at:
            scanned = {r["ieee"] for r in devs if (r.get("routing") or {}).get("scanned_at") == scanned_at}
            if scanned:
                cut: set[str] = set()
                for spof in self.single_points(bt):
                    cut.update(x["ieee"] for x in spof["routers"])
                    cut.update(spof["device_list"])
                backup_of = len(scanned)
                backup = len(scanned - cut)
        problems = sum(
            1 for i in issues if i["severity"] == "warning" and i.get("instance") == bt and not i.get("behind")
        )
        return mesh_score(
            online=sum(1 for r in devs if r.get("availability") != "offline"),
            total=len(devs),
            lqi=sum(lqis) / len(lqis) if lqis else None,
            backup=backup,
            backup_of=backup_of,
            problems=problems,
            signal=sum(signals) / len(signals) if signals else None,
        )

    def _update_mesh_scores(
        self,
        issues: list[dict],
        lqi_by_net: dict[str, list[float]],
        signal_by_net: dict[str, list[float]] | None = None,
    ) -> bool:
        """Work out each network's mesh score and keep today's in the history. True if a score changed."""
        today = self._today()
        history = self.data.setdefault("mesh_scores", {})
        out: dict[str, dict] = {}
        for bt in self.base_topics:
            current = self._mesh_inputs(bt, issues, lqi_by_net.get(bt, []), (signal_by_net or {}).get(bt))
            if current is None:
                continue
            rows = history.setdefault(bt, [])
            if record_mesh_score(rows, today, current):
                self.dirty = True
            out[bt] = mesh_summary(rows, today, current)
        changed = {bt: s["score"] for bt, s in out.items()} != {bt: s["score"] for bt, s in self.mesh.items()}
        self.mesh = out
        return changed

    # ------------------------------------------------------ leftovers in HA

    def leftover_context(self) -> tuple[bool, dict[str, dict]]:
        """What the tracker knows about each IEEE, for ha.find_leftovers.

        Not ready until every tracked network has sent its device list since the
        app started: before that, every device would look unknown."""
        with self.lock:
            ready = self.lists_received >= set(self.base_topics)
            devices = self.data["devices"]
            known = {}
            for ieee, record in devices.items():
                successor = record.get("successor")
                known[ieee] = {
                    "active": record["status"] == STATUS_ACTIVE,
                    "name": _display_name(record),
                    "removed_at": record.get("removed_at"),
                    "successor": {
                        "ieee": successor,
                        "name": _display_name(devices.get(successor) or {}) or successor,
                    }
                    if successor
                    else None,
                }
            return ready, known

    def set_ha_leftovers(self, leftovers: list[dict]) -> None:
        with self.lock:
            if leftovers != self.ha_leftovers:
                self.ha_leftovers = leftovers
                self.revision += 1

    # ------------------------------------------- what uses a device in HA

    def usage_wanted(self) -> list[str]:
        """Devices worth knowing the automations, scripts and scenes of: those with an
        issue first, then critical ones. Only devices linked to an HA device."""
        with self.lock:
            devices = self.data["devices"]
            wanted = dict.fromkeys(i["ieee"] for i in self.issues if i.get("ieee") in devices)
            wanted.update(dict.fromkeys(ieee for ieee, record in devices.items() if record.get("critical")))
            return [ieee for ieee in wanted if ieee in self.ha_device_ids][:USAGE_LIMIT]

    def usage_stale(self, ieees, max_age: float = USAGE_MAX_AGE) -> list[str]:
        """The given devices (linked to HA) never looked up or looked up longer than max_age ago."""
        now = time.time()
        with self.lock:
            return [
                ieee
                for ieee in dict.fromkeys(ieees)
                if ieee in self.ha_device_ids and now - (self.ha_usage.get(ieee) or {}).get("at", 0) >= max_age
            ][:USAGE_LIMIT]

    def usage_due(self) -> list[str]:
        """Devices with an issue that opened since the last call and whose lookup is stale."""
        with self.lock:
            keys = {i["key"]: i["ieee"] for i in self.issues if i.get("ieee") in self.data["devices"]}
            opened = [ieee for key, ieee in keys.items() if key not in self._usage_keys]
            self._usage_keys = set(keys)
        return self.usage_stale(opened)

    def set_ha_usage(self, found: dict[str, dict], keep: set[str] | None = None) -> None:
        """Store lookups by IEEE. With keep, forget devices outside it that weren't just looked up."""
        now = time.time()

        def shown(usage: dict) -> dict:
            return {key: usage.get(key) or [] for key in USAGE_KEYS}

        with self.lock:
            before = {ieee: shown(u) for ieee, u in self.ha_usage.items()}
            for ieee, usage in found.items():
                self.ha_usage[ieee] = {**shown(usage), "at": now}
            if keep is not None:
                for ieee in [i for i in self.ha_usage if i not in keep and i not in found]:
                    del self.ha_usage[ieee]
            if before != {ieee: shown(u) for ieee, u in self.ha_usage.items()}:
                self.revision += 1

    def used_by(self, ieee: str) -> dict | None:
        """What uses the device, for the snapshot; None when nothing does or it isn't known."""
        with self.lock:
            usage = self.ha_usage.get(ieee)
            if not usage or not any(usage.get(key) for key in USAGE_KEYS):
                return None
            return {key: list(usage.get(key) or []) for key in USAGE_KEYS}

    def usage_line(self, ieee: str) -> str | None:
        """One line for a notification, e.g. "Used by: Hall lights at night, Leak shut-off (+2 more)"."""
        usage = self.used_by(ieee)
        if not usage:
            return None
        names = []
        for key in USAGE_KEYS:
            for item in usage[key]:
                name = " ".join(str(item.get("name") or item.get("entity_id") or "").split())
                names.append(name if len(name) <= USAGE_NAME_MAX else name[: USAGE_NAME_MAX - 1].rstrip() + "\u2026")
        line = "Used by: " + ", ".join(names[:USAGE_LINE_NAMES])
        if len(names) > USAGE_LINE_NAMES:
            line += f" (+{len(names) - USAGE_LINE_NAMES} more)"
        return line
