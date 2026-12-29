"""Reliability goals: which devices count, closing a month, the health check and the page's data.

Part of Tracker (tracker.py): these methods use its lock, data and metrics. See reliability_goals.py for the rules.
"""

from __future__ import annotations

import time
from typing import Any

import reliability_goals as rg
import sources
from since import SETTLE_SECONDS
from storage import clean_groups, is_resting
from tracker_base import STATUS_ACTIVE, STATUS_REMOVED, _display_name, _iso_ts

GOALS, LISTENING = "reliability_goals", "listening"
KIND = "reliability_goal"
# The health check runs every minute. A longer pause than this means Shepherd was not running (or the host slept).
GAP = 300
# How often the check works the figures out again; the page always gets fresh ones.
CHECK_EVERY = 600


class GoalsMixin:
    """Reliability goals per group of devices, month by month."""

    _goal_checked = 0.0
    _goal_found: list[dict] | None = None

    # ------------------------------------------------------------ stored data

    def _load_goals(self) -> None:
        for data_key, clean in ((GOALS, rg.clean), (LISTENING, self._clean_listening)):
            if data_key in self.data:
                self.data[data_key] = clean(self.data[data_key])
        self._goal_found = None

    @staticmethod
    def _clean_listening(raw: Any) -> dict:
        raw = raw if isinstance(raw, dict) else {}
        return {"alive": rg._number(raw.get("alive")), "gaps": rg.clean_gaps(raw.get("gaps"))}

    def _note_listening(self, now: float) -> None:
        """Remember that Shepherd is running, and any time it was not. Not worth a save of its own: the time is
        written with the next save and when the app stops. Caller holds the lock."""
        kept = self.data.setdefault(LISTENING, {"alive": None, "gaps": []})
        if kept["alive"] is not None and now - kept["alive"] > GAP:
            kept["gaps"] = rg.add_gap(kept["gaps"], kept["alive"], now)
            self.dirty = True
        if self._mqtt_gone and now > self._mqtt_gone:
            kept["gaps"] = rg.add_gap(kept["gaps"], self._mqtt_gone, now, "mqtt")
        kept["alive"] = now

    # ------------------------------------------------------------ which devices count

    def _goal_devices(self, goal: dict, now: float) -> dict[str, float | None] | None:
        """ieee -> None while the device counts, or when it stopped: removed, in storage, off duty, no longer
        read, or unplugged for a test. None when the group isn't known yet. Caller holds the lock."""
        kind, target = goal["kind"], goal["target"]
        members: set[str] | None = None
        if kind == "z2m":
            groups = self.group_members.get(goal["net"])
            if groups is None:
                return None  # the group list has not arrived since the start
            members = set(groups.get(target) or [])
        elif kind == "storage":
            found = [g for g in clean_groups(self.data.get("storage_groups")) if g["id"] == target]
            members = set(found[0]["devices"]) if found else set()
        out: dict[str, float | None] = {}
        for ieee, record in self.data["devices"].items():
            if (
                record.get("type") == "Coordinator"
                or (members is not None and ieee not in members)
                or (kind == "critical" and not record.get("critical"))
                or (kind == "area" and record.get("area") != target)
            ):
                continue
            out[ieee] = self._goal_stopped(record, now)
        return out

    def _goal_stopped(self, record: dict, now: float) -> float | None:
        if record["status"] == STATUS_REMOVED:
            return _iso_ts(record.get("removed_at"))
        if is_resting(record):
            marks = [m for k in ("stored", "off_duty") if isinstance(m := record.get(k), dict)]
            return min(_iso_ts(m.get("since")) for m in marks)
        testing = _iso_ts(record.get("unplug_test")) > now
        return now if record["status"] != STATUS_ACTIVE or self.is_frozen(record) or testing else None

    def _goal_name(self, goal: dict) -> str:
        """The group's name now, or the last one known. Caller holds the lock."""
        if goal["kind"] == "z2m":
            return (self.groups.get(goal["net"]) or {}).get(goal["target"]) or goal["name"]
        if goal["kind"] == "storage":
            groups = clean_groups(self.data.get("storage_groups"))
            return next((g["name"] for g in groups if g["id"] == goal["target"]), goal["name"])
        return {"all": "All devices", "critical": "Critical devices"}.get(goal["kind"], goal["target"])

    # ------------------------------------------------------------ the figure

    def _goal_figure(self, goal: dict, now: float, cache: dict | None = None) -> dict:
        """The goal's month up to `now`, or the whole of it when it is over. `cache` is shared by goals looked
        at together. Caller holds the lock."""
        start, end = rg.bounds(goal["month"], self.local_tz)
        stop = min(now, end)
        unknown = cache if cache is not None else {}
        gaps = (self.data.get(LISTENING) or {}).get("gaps") or []
        times = {}
        for ieee, spans in goal["spans"].items():
            record = self.data["devices"].get(ieee)
            if record is None:
                continue
            net = record.get("instance")
            if net not in unknown:
                bridge = (self.data.get("bridges") or {}).get(net) or {}
                unknown[net] = rg.unknown_spans(gaps, sources.stack_of(net) == "z2m", bridge.get("outages"), now)
            times[ieee] = rg.device_time(record, spans, unknown[net], start, stop)
        return rg.measure(goal, times, start, stop, end)

    def _track_goals(self, now: float) -> None:
        """Follow the devices of every goal, and close a month that has ended. Caller holds the lock."""
        month = rg.month_of(now, self.local_tz)
        for goal in self.data.get(GOALS) or []:
            devices = self._goal_devices(goal, now)
            # A clock that was set back leaves the month as it is until the clock is past it again.
            if goal["month"] and goal["month"] < month:
                self._close_goal(goal, now, month)
            if devices is None and goal["month"] is not None:
                continue
            if goal["month"] is None:
                if devices is None:
                    continue
                goal.update(month=month, spans=rg.begin(devices, rg.bounds(month, self.local_tz)[0]), warned=None)
                self.dirty = True
            elif rg.follow(goal["spans"], devices, now):
                self.dirty = True
            name = self._goal_name(goal)
            if name != goal["name"]:
                goal["name"] = name
                self.dirty = True

    def _close_goal(self, goal: dict, now: float, month: str) -> None:
        figure = self._goal_figure(goal, now)
        names = {w["ieee"]: _display_name(self.data["devices"].get(w["ieee"]) or {}) for w in figure["worst"]}
        goal["months"] = rg.clean_months([*goal["months"], rg.close(goal, figure, names)])
        # The next month opens with the devices that count now. A month in which Shepherd never ran has no row.
        start = rg.bounds(month, self.local_tz)[0]
        going = {ieee: None for ieee, spans in goal["spans"].items() if spans and spans[-1][1] is None}
        goal.update(month=month, spans=rg.begin(going, start), warned=None)
        self._goal_found = None
        for hidden in (self.data.get("snoozed_advice") or {}, self.data.get("dismissed_advice") or []):
            for key in [k for k in hidden if k.startswith(f"{KIND}:{goal['id']}:") and not k.endswith(month)]:
                hidden.pop(key) if isinstance(hidden, dict) else hidden.remove(key)
        self.dirty = True

    # ------------------------------------------------------------ the health check

    def _goal_issues(self, now: float) -> list[dict]:
        """One problem per goal that is about to be missed or was missed this month. Caller holds the lock."""
        self._note_listening(now)
        goals = self.data.get(GOALS) or []
        if not goals:
            return []
        # Until the networks have reported after a start, who is where is not certain: only the figures move on.
        if now - self.started >= SETTLE_SECONDS:
            self._track_goals(now)
        if self._goal_found is None or not 0 <= now - self._goal_checked < CHECK_EVERY:
            self._goal_checked, cache = now, {}
            self._goal_found = [i for g in goals if g["month"] and (i := self._goal_issue(g, now, cache))]
        if KIND in set(self.options.get("disabled_checks") or []):
            return []
        dismissed, snoozed = self.data.get("dismissed_advice") or [], self.data.get("snoozed_advice") or {}
        return [
            dict(i) for i in self._goal_found if i["key"] not in dismissed and _iso_ts(snoozed.get(i["key"])) <= now
        ]

    def _goal_issue(self, goal: dict, now: float, cache: dict) -> dict | None:
        figure = self._goal_figure(goal, now, cache)
        missed = figure["status"] == "missed"
        # Once it was close it stays listed to the end of the month, so a goal on the edge is told once.
        if not missed and figure["status"] != "close" and goal["warned"] != goal["month"]:
            return None
        if goal["warned"] != goal["month"]:
            goal["warned"] = goal["month"]
            self.dirty = True
        name = self._goal_name(goal)
        hours = f"{figure['left'] / 3600:.1f} h"
        text = (
            f"This month's goal of {goal['percent']:g} % online is missed."
            if missed
            else f"{hours} of offline time left this month before the goal of {goal['percent']:g} % is missed."
        )
        return {
            "key": f"{KIND}:{goal['id']}:{goal['month']}",
            "kind": KIND,
            "label": "Reliability goal at risk",
            "severity": "info",
            "ieee": f"group:goal:{goal['id']}",
            "title": "Reliability goal missed" if missed else "Reliability goal about to be missed",
            "detail": text,
            "msg": "reliability_goal_missed" if missed else KIND,
            "params": {"left": figure["left"], "goal": goal["percent"], "group": goal["kind"]},
            "name": name,
            "instance": None,
        }

    def hidden_goals(self) -> list[dict]:
        """The goals hidden with dismiss_advice, for Settings > Ignored alerts, like hidden_groups."""
        with self.lock:
            goals = {g["id"]: g for g in self.data.get(GOALS) or []}
            return [
                {
                    "ieee": f"group:goal:{gid}",
                    "name": self._goal_name(goals[gid]),
                    "kind": KIND,
                    "until": until,
                    "key": key,
                }
                for key, until, gid, _ in self._hidden_by_key(KIND)
                if gid in goals
            ]

    # ------------------------------------------------------------ the page

    def goals_view(self) -> dict:
        """The Reliability goals card: every goal with its month so far, and the groups a goal can be for."""
        now = time.time()
        with self.lock:
            out, cache = [], {}
            for goal in self.data.get(GOALS) or []:
                row = {k: goal[k] for k in ("id", "kind", "net", "target", "percent", "month")}
                row.update(name=self._goal_name(goal), months=list(reversed(goal["months"])), now=None)
                if goal["month"]:
                    figure = self._goal_figure(goal, now, cache)
                    for worst in figure["worst"]:
                        worst["name"] = _display_name(self.data["devices"].get(worst["ieee"]) or {}) or worst["ieee"]
                    row["now"] = figure
                out.append(row)
            taken = {g["id"] for g in out}
            groups = [g for g in self._goal_groups() if rg.goal_id(g["kind"], g["net"], g["target"]) not in taken]
        return {
            "goals": sorted(out, key=lambda g: (rg.KINDS.index(g["kind"]), g["name"].casefold())),
            "groups": groups,
            "max": rg.MAX_GOALS,
            "range": [rg.MIN_PERCENT, rg.MAX_PERCENT],
        }

    def _goal_groups(self) -> list[dict]:
        """Every group a goal can be for, with how many devices are in it. Caller holds the lock."""
        live = {
            ieee: r
            for ieee, r in self.data["devices"].items()
            if r["status"] == STATUS_ACTIVE and r.get("type") != "Coordinator" and not self.is_frozen(r)
        }
        areas: dict[str, int] = {}
        for record in live.values():
            if record.get("area"):
                areas[record["area"]] = areas.get(record["area"], 0) + 1

        def group(kind: str, name: str, n: int, target: str = "", net: str = "") -> dict:
            return {"kind": kind, "net": net, "target": target, "name": name, "n": n}

        out = [
            group("all", "All devices", len(live)),
            group("critical", "Critical devices", sum(1 for r in live.values() if r.get("critical"))),
            *(group("area", name, areas[name], name) for name in sorted(areas, key=str.casefold)),
        ]
        for net in self.base_topics:
            names = self.groups.get(net) or {}
            for gid, ieees in sorted((self.group_members.get(net) or {}).items(), key=lambda g: names.get(g[0], g[0])):
                out.append(group("z2m", names.get(gid) or f"Group {gid}", sum(i in live for i in ieees), gid, net))
        for found in clean_groups(self.data.get("storage_groups")):
            out.append(group("storage", found["name"], sum(i in live for i in found["devices"]), found["id"]))
        return [g for g in out if g["n"]]

    def save_goal(self, raw: Any) -> dict:
        """Set a goal for a group, or change the percentage of the one it has: {"ok", "id"} or an error."""
        target = rg.check_target(raw)
        percent = rg.check_percent(raw.get("percent")) if target else None
        if target is None:
            return {"ok": False, "error": "Unknown group of devices"}
        if percent is None:
            return {
                "ok": False,
                "error": f"The goal must be from {rg.MIN_PERCENT:g} to {rg.MAX_PERCENT:g} %",
            }
        now, gid = time.time(), rg.goal_id(**target)
        with self.lock:
            goals = self.data.setdefault(GOALS, [])
            goal = next((g for g in goals if g["id"] == gid), None)
            if goal is None:
                if not any({k: g[k] for k in target} == target for g in self._goal_groups()):
                    return {"ok": False, "error": "Unknown group of devices"}
                if len(goals) >= rg.MAX_GOALS:
                    return {"ok": False, "error": f"At most {rg.MAX_GOALS} goals"}
                self._add_goal(target, "", percent, now)
            elif goal["percent"] != percent:
                # A new percentage is judged afresh. Closed months keep the goal they had.
                goal.update(percent=percent, warned=None)
            self._goal_found = None
            self._changed(structural=True)
        self._health_changed()
        return {"ok": True, "id": gid}

    def _add_goal(self, target: dict, name: str, percent: float, now: float) -> None:
        goal = {"id": rg.goal_id(**target), **target, "name": name, "percent": percent}
        goal.update(month=None, spans={}, warned=None, months=[])
        goal["name"] = self._goal_name(goal)
        devices = self._goal_devices(goal, now)
        if devices is not None:
            # The whole month counts from the start: the outages in it are on record already.
            goal["month"] = rg.month_of(now, self.local_tz)
            goal["spans"] = rg.begin(devices, rg.bounds(goal["month"], self.local_tz)[0])
        self.data.setdefault(GOALS, []).append(goal)

    def remove_goal(self, gid: Any) -> bool:
        with self.lock:
            goals = self.data.get(GOALS) or []
            kept = [g for g in goals if g["id"] != gid]
            if len(kept) == len(goals):
                return False
            self.data[GOALS] = kept
            self._goal_found = None
            self._changed(structural=True)
        self._health_changed()
        return True

    # ------------------------------------------------------------ settings file

    def goals_export(self) -> list[dict]:
        """The goals without their results. Caller holds the lock."""
        return [
            {**{k: g[k] for k in ("kind", "net", "target", "percent")}, "name": self._goal_name(g)}
            for g in self.data.get(GOALS) or []
        ]

    def import_goals(self, planned: list[dict]) -> int:
        """Add the goals of a checked settings file, or change the percentage of those that exist. Other goals
        stay. A storage group has another id on another Shepherd, so it is found by name. Caller holds the lock."""
        done, now = 0, time.time()
        stored = clean_groups(self.data.get("storage_groups"))
        for item in planned:
            target = {k: item[k] for k in ("kind", "net", "target")}
            if target["kind"] == "storage" and not any(g["id"] == target["target"] for g in stored):
                named = [g["id"] for g in stored if g["name"].casefold() == item["name"].casefold()]
                if not named:
                    continue
                target["target"] = named[0]
            goals = self.data.setdefault(GOALS, [])
            goal = next((g for g in goals if g["id"] == rg.goal_id(**target)), None)
            if goal is not None:
                if goal["percent"] != item["percent"]:
                    goal.update(percent=item["percent"], warned=None)
            elif len(goals) < rg.MAX_GOALS:
                self._add_goal(target, item["name"], item["percent"], now)
            else:
                continue
            done += 1
        self._goal_found = None
        return done

    # ------------------------------------------------------------ weekly summary

    def goals_line(self) -> str:
        """The goals that are not on course, for the weekly summary. Empty when there are none."""
        now = time.time()
        with self.lock:
            cache: dict = {}
            parts = []
            for goal in self.data.get(GOALS) or []:
                figure = self._goal_figure(goal, now, cache) if goal["month"] else None
                if figure and figure["status"] in ("behind", "close", "missed"):
                    state = "missed" if figure["status"] == "missed" else "behind"
                    share = "" if figure["percent"] is None else f"{figure['percent']:g} % online, "
                    parts.append(f"{self._goal_name(goal)} ({share}goal {goal['percent']:g} %, {state})")
        return f"Reliability goals this month: {'; '.join(parts)}." if parts else ""
