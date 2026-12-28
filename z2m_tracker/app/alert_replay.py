"""Alert replay: how many alerts the last 30 days would have given with other alert settings.

Pure functions over data the tracker already keeps, no I/O and no clock. It is a replay, not a guess:
the stored history is put back on a timeline and each check's own rule runs on it, minute by minute
where something changed, through the same planner that decides what is really sent (AlertsMixin), so
quiet hours, the digest, router and power cut grouping and the repeat hold behave as they do live.
Both sides of a comparison are replayed the same way.

What each check is replayed from
--------------------------------
- offline: the outages kept with each device (record["outages"]) and the delay settings.
- weak_signal on Zigbee and Matter: the hourly link quality, kept for 14 days. The check looks at the
  last 24 hours, so the last 13 days can be replayed. To the hour.
- battery_low: the last battery level of each day. To the day, so quiet hours never hold it here. A low
  battery the level doesn't explain (the device's own flag, a level that can't be trusted) comes from
  the problem log.
- every other check: the problem log (since.py), which has when each problem started and cleared. Their
  own thresholds can't be replayed, only whether they notify. A check that was off left no trace.
- joined, left and interview failed: the event list.

What can't be known is left out and said by name (`not_tested`): alert pauses, ignores that have ended,
and devices that are gone, stored, off duty or not listened to now.
"""

from __future__ import annotations

import math
from bisect import bisect_left
from collections import Counter
from datetime import datetime, timedelta, timezone, tzinfo
from statistics import median
from typing import Any

import expected_outage
import sources
from health import (
    KIND_LABELS,
    ROUTER_BACK_GRACE,
    answers_quickly,
    group_power_loss,
    group_router_outages,
    is_battery,
    limit_of,
    mutes_of,
    notify_kinds,
    offline_delay,
    weak_limit,
)
from metrics import LQI_KEEP_HOURS
from since import MAX_CLOSED, _ts, clean_log
from storage import is_resting
from tracker_alerts import AlertsMixin
from tracker_base import MAX_EVENTS, MAX_OUTAGES, _clock_minutes

DAYS = 30
DAY = 86400
# The checks run once a minute: what comes and goes between two of them never alerts.
STEP = 60
WEAK_DAYS = LQI_KEEP_HOURS // 24 - 1
# Most moments one replay looks at. Past it the replay starts later, and says so in its days.
MAX_MOMENTS = 5000
MAX_DIFFERENCES = 40

# The settings a replay can answer for.
SETTINGS = (
    "alerts_enabled",
    "notify_checks",
    "disabled_checks",
    "offline_alert_minutes",
    "critical_offline_minutes",
    "alert_repeat_hours",
    "weak_signal_lqi",
    "battery_alert_percent",
    "quiet_hours",
    "quiet_start",
    "quiet_end",
)
# Worked out from readings rather than the problem log, so a check that was off can still be replayed.
MEASURED = frozenset({"offline", "weak_signal", "battery_low"})
ORDER = {"up": 0, "settled": 0, "close": 0, "down": 1, "open": 1, "event": 2}
EVENTS = {"joined": "joined", "left": "left", "interview failed": "interview_failed"}


def _iso(seconds: float) -> str:
    return datetime.fromtimestamp(seconds, tz=timezone.utc).isoformat(timespec="seconds")


def _hour(row: list) -> float:
    return row[0]


def _tick(ts: float) -> int:
    return int(math.ceil(ts / STEP) * STEP)


def _name(record: dict) -> str:
    return str(record.get("ha_name") or record.get("friendly_name") or record.get("ieee") or "")


class _Planner(AlertsMixin):
    """The live alert planner with a memory of its own: nothing it does reaches the tracker."""

    def __init__(self, options: dict, tz: tzinfo) -> None:
        self.options = options
        self.local_tz = tz
        self.data: dict[str, Any] = {}


class History:
    """What can be replayed, read once and used for both sides of a comparison.

    `data`: "devices" (records by IEEE, only those checked now), "log" (data["issue_log"]), "events",
    "bridges" ({base topic: outages}), "imported", and per IEEE the stored series "lqi", "cmd", "bat".
    """

    def __init__(self, data: dict, now: float, tz: tzinfo, options: dict) -> None:
        self.now, self.tz = now, tz
        self.devices: dict[str, dict] = {}
        for ieee, record in (data.get("devices") or {}).items():
            if record.get("status") != "active" or record.get("type") == "Coordinator" or is_resting(record):
                continue
            # An ignore with an end date says nothing about the days before it was set.
            muted = {kind: None for kind, until in mutes_of(record).items() if until is None}
            self.devices[ieee] = {**record, "muted": muted}
        self.known = set(data.get("known") or self.devices)
        self.log = clean_log(data.get("log"))
        self.events = data.get("events") or []
        self.bridges = data.get("bridges") or {}
        self.capped = sum(1 for r in self.devices.values() if len(r.get("outages") or []) >= MAX_OUTAGES)
        self.begin = max(now - DAYS * DAY, self._first(data))
        self.log_begin = self._log_first()
        self.weak_begin = max(self.begin, now - WEAK_DAYS * DAY)
        self.batteries: dict[str, list[str]] = {}
        for ieee, record in self.devices.items():
            if record.get("area") and is_battery(record) and record.get("availability") is not None:
                self.batteries.setdefault(record["area"], []).append(ieee)
        self.weak = {ieee: self._averages(rows) for ieee, rows in (data.get("lqi") or {}).items() if rows}
        self.commands = data.get("cmd") or {}
        self._quick: dict[tuple[str, int], bool] = {}
        self.levels = {
            ieee: [(float(day), float(value)) for day, value in rows] for ieee, rows in (data.get("bat") or {}).items()
        }
        # The limit in force now tells a low level from a low battery flag in the problem log.
        self.battery_limit = {ieee: limit_of(r, options, "battery_percent") for ieee, r in self.devices.items()}

    def _first(self, data: dict) -> float:
        """When this install started watching: the oldest thing it saw itself, not an imported history."""
        imported = _ts(data.get("imported"))
        seen = [_ts(o.get("start")) for r in self.devices.values() for o in r.get("outages") or []]
        seen += [_ts(self.log.get("since")), imported]
        if imported is None:
            seen += [_ts(r.get("first_seen")) for r in self.devices.values()]
        return min((s for s in seen if s is not None), default=self.now)

    def _log_first(self) -> float | None:
        """The start of the problem log, None when there is none. A full log only reaches back to its oldest entry."""
        closed = self.log["closed"]
        times = [_ts(e.get(key)) for e in (*closed, *self.log["open"].values()) for key in ("first", "cleared")]
        first = min((s for s in times if s is not None), default=None)
        if len(closed) >= MAX_CLOSED:
            first = min(_ts(e["cleared"]) or self.now for e in closed)
        elif _ts(self.log.get("since")) is not None:
            first = _ts(self.log["since"])
        return None if first is None else max(first, self.begin)

    def _averages(self, rows: list) -> list[tuple[int, float]]:
        """(end of the hour, average link quality of the 24 hours before it) for each hour with a reading."""
        out = []
        total = count = 0.0
        start = 0
        for hour, value_sum, n in rows:
            total += value_sum
            count += n
            end = hour + 3600
            while rows[start][0] < end - DAY:
                total -= rows[start][1]
                count -= rows[start][2]
                start += 1
            if count and end <= self.now:
                out.append((int(end), round(total / count, 1)))
        return out

    def answers(self, ieee: str, end: int) -> bool:
        """The weak signal check's exception: the device answered every command quickly in those 24 hours."""
        rows = self.commands.get(ieee)
        if not rows:
            return False
        key = (ieee, end)
        if key not in self._quick:
            part = rows[bisect_left(rows, end - DAY, key=_hour) : bisect_left(rows, end, key=_hour)]
            samples = [ms for row in part for ms in row[3]]
            # The three figures of Metrics.command_stats the exception looks at.
            stats = {
                "commands_24h": sum(row[1] for row in part),
                "missed_24h": sum(row[2] for row in part),
                "median_ms": round(median(samples)) if samples else None,
            }
            self._quick[key] = answers_quickly(stats)
        return self._quick[key]


def _quiet_free(planner: _Planner, ts: float) -> float:
    """`ts`, or the first quarter of an hour after it that is outside quiet hours."""
    for step in range(97):
        if not planner.in_quiet_hours(ts + step * 900):
            return ts + step * 900
    return ts


class _Timeline:
    """What starts and ends at each moment. Anything from before `begin` is the state replay starts in."""

    def __init__(self, begin: float, now: float) -> None:
        self.begin, self.now = _tick(begin), now
        self.at: dict[int, list[tuple]] = {}

    def add(self, ts: float, *op: Any) -> None:
        tick = max(self.begin, _tick(ts))
        if tick <= self.now:
            self.at.setdefault(tick, []).append((ts, *op))

    def ops(self, tick: int) -> list[tuple]:
        """What happens at a moment, in order. Ends come before starts: a problem that cleared as another
        began was gone for a moment. What was before the replay began keeps the order of its times."""
        ops = self.at[tick]
        if tick == self.begin:
            ops = sorted(ops, key=lambda op: (op[0], ORDER[op[1]]))
        else:
            ops = sorted(ops, key=lambda op: ORDER[op[1]])
        return [op[1:] for op in ops]

    def span(self, start: float, end: float | None, opened: tuple, closed: tuple) -> bool:
        """Add both ends, unless no check fell between them or it was over before the replay begins."""
        if end is not None and (_tick(end) <= _tick(start) or _tick(end) <= self.begin):
            return False
        self.add(start, *opened)
        if end is not None:
            self.add(end, *closed)
        return True


def _issue(kind: str, ieee: str, name: str, instance: Any, critical: bool, key: str = "") -> dict:
    issue = {"key": key or f"{kind}:{ieee}", "kind": kind, "ieee": ieee, "name": name, "instance": instance}
    issue.update(label=KIND_LABELS.get(kind, kind), detail="", severity="warning")
    if critical:
        issue["critical"] = True
    return issue


def _offline(history: History, options: dict, line: _Timeline) -> None:
    for ieee, record in history.devices.items():
        if record.get("presence"):
            continue
        critical = bool(record.get("critical"))
        delay = offline_delay(critical, options) * 60
        issue = _issue("offline", ieee, _name(record), record.get("instance"), critical)
        for outage in record.get("outages") or []:
            start, end = _ts(outage.get("start")), _ts(outage.get("end"))
            if start is None or (end is not None and end < start):
                continue
            view = {**record, "availability": "offline", "availability_since": _iso(start)}
            if not line.span(start, end, ("down", ieee, view), ("up", ieee, end)):
                continue
            if end is not None and record.get("type") == "Router":
                line.add(end + ROUTER_BACK_GRACE, "settled", ieee, end)
            if "offline" not in record["muted"] and (end is None or start + delay < end):
                line.span(start + delay, end, ("open", issue), ("close", issue["key"]))


def _measured(history: History, options: dict, line: _Timeline, planner: _Planner) -> None:
    for ieee, record in history.devices.items():
        critical, instance = bool(record.get("critical")), record.get("instance")
        if _has_lqi(record) and "weak_signal" not in record["muted"]:
            limit = weak_limit(record, options)
            issue = _issue("weak_signal", ieee, _name(record), instance, critical)
            low = False
            last = None
            for end, average in history.weak.get(ieee) or []:
                if end < history.weak_begin:
                    continue
                if last is not None and low and end - last > DAY:
                    # Nothing heard for a day: there was no average, so no weak signal either.
                    line.add(last + DAY, "close", issue["key"])
                    low = False
                last = end
                weak = average < limit and not history.answers(ieee, end)
                if weak != low:
                    # Weak from the first hour looked at: it was already open, not a new alert.
                    at = line.begin if end - 3600 <= history.weak_begin else end
                    line.add(at, *(("open", issue) if weak else ("close", issue["key"])))
                    low = weak
        if "battery_low" not in record["muted"]:
            limit = limit_of(record, options, "battery_percent")
            issue = _issue("battery_low", ieee, _name(record), instance, critical)
            low = False
            for day, level in history.levels.get(ieee) or []:
                if (level <= limit) == low:
                    continue
                low = not low
                moment = day + DAY / 2
                if moment > line.begin:
                    moment = _quiet_free(planner, moment)
                line.add(min(moment, history.now - STEP), *(("open", issue) if low else ("close", issue["key"])))


def _has_lqi(record: dict) -> bool:
    """Weak signal is a link quality limit here; on the other networks it is a fixed dBm limit."""
    return sources.protocol_of(record.get("instance")) in ("zigbee", "matter")


def _explained(history: History, ieee: str, first: float) -> bool:
    """True when the battery level around `first` was low by itself, so the levels already give this alert."""
    limit = history.battery_limit.get(ieee, 0)
    near = [level for day, level in history.levels.get(ieee) or [] if day - DAY <= first <= day + 2 * DAY]
    return any(level <= limit for level in near)


def _logged(history: History, options: dict, line: _Timeline) -> None:
    """The problems Shepherd recorded, for the checks that aren't worked out again."""
    for entry in (*history.log["closed"], *history.log["open"].values()):
        kind, ieee = entry.get("kind"), entry.get("ieee") or ""
        first, cleared = _ts(entry.get("first")), _ts(entry.get("cleared"))
        record = history.devices.get(ieee)
        if not kind or kind == "offline" or first is None:
            # Open since before the log began: not a new alert in any replay.
            continue
        if record is None and ieee in history.known:
            continue
        if record is not None:
            if kind in record["muted"] or (kind == "weak_signal" and _has_lqi(record)):
                continue
            if kind == "battery_low" and _explained(history, ieee, first):
                continue
        instance = entry.get("instance")
        name = _name(record) if record else entry.get("name") or ieee
        key = f"{kind}:log:{ieee}:{instance}:{entry.get('name')}"
        issue = _issue(kind, ieee, name, instance, bool(record and record.get("critical")), key)
        if kind == "network_offline" and options.get("expected_outages", True):
            pattern = expected_outage.pattern(history.bridges.get(instance), first, history.tz)
            late = first
            # The check speaks up 2 minutes into an outage.
            while expected_outage.expected(pattern, first - 120, late, history.tz):
                late += STEP
            if late > first:
                if cleared is not None and late >= cleared:
                    continue
                first = late
        line.span(first, cleared, ("open", issue), ("close", key))


def _joins(history: History, line: _Timeline) -> None:
    for event in history.events:
        at = _ts(event.get("time"))
        if event.get("kind") in EVENTS and at is not None and line.begin < at <= history.now:
            line.add(at, "event", event)


def _timeline(history: History, options: dict, planner: _Planner, begin: float) -> _Timeline:
    line = _Timeline(begin, history.now)
    _offline(history, options, line)
    _measured(history, options, line, planner)
    _logged(history, options, line)
    _joins(history, line)
    return line


def start_of(history: History, options: dict) -> float:
    """Where a replay of these settings starts: with too many moments to look at, later than the history does."""
    line = _timeline(history, options, _Planner(options, history.tz), history.begin)
    return line.begin if len(line.at) <= MAX_MOMENTS else sorted(line.at)[-MAX_MOMENTS]


def replay(history: History, options: dict, begin: float | None = None) -> dict:
    """The alerts these settings would have sent from `begin` (default: all the history there is) to now.

    {"begin", "alerts": messages sent, "digests", "checks": {kind: alerts}, "devices": {ieee: alerts},
    "daily": {local date: messages}, "told": {(kind, ieee, name): [alerts sent at once, times in a digest]}}.
    """
    planner = _Planner(options, history.tz)
    line = _timeline(history, options, planner, start_of(history, options) if begin is None else begin)
    enabled = notify_kinds(options)
    out: dict[str, Any] = {"begin": line.begin, "alerts": 0, "digests": 0}
    checks: Counter = Counter()
    devices: Counter = Counter()
    daily: Counter = Counter()
    told: dict[tuple, list[int]] = {}
    if not enabled:
        return {**out, "checks": {}, "devices": {}, "daily": {}, "told": {}}
    for ts in _quiet_ends(options, line.begin, history):
        line.at.setdefault(ts, [])
    line.at.setdefault(line.begin, [])

    down: dict[str, dict] = {}
    back: dict[str, dict] = {}
    opened: dict[str, dict] = {}
    held_kinds: dict[str, dict] = {}
    last: dict[str, bool] | None = None

    def note(kind: str, ieee: str, name: str, digest: bool) -> None:
        told.setdefault((kind, ieee, name), [0, 0])[1 if digest else 0] += 1
        checks[kind] += 1
        if ieee in history.devices:
            devices[ieee] += 1

    for tick in sorted(line.at):
        joins = []
        for op, *args in line.ops(tick):
            if op == "open":
                opened[args[0]["key"]] = args[0]
            elif op == "close":
                opened.pop(args[0], None)
            elif op == "down":
                down[args[0]] = args[1]
                back.pop(args[0], None)
            elif op == "up":
                view = down.pop(args[0], None)
                if view and view.get("type") == "Router":
                    back[args[0]] = {**view, "availability": "online", "availability_since": _iso(args[1])}
            elif op == "settled":
                if (back.get(args[0]) or {}).get("availability_since") == _iso(args[1]):
                    del back[args[0]]
            else:
                joins.append(args[0])
        current = {
            issue["key"]: issue
            for issue in _grouped(history, options, opened, down, back, tick)
            if issue["kind"] in enabled
        }
        shape = {key: bool(issue.get("behind")) for key, issue in current.items()}
        same, last = shape == last, shape
        if same and not joins and not planner.data.get("quiet") and not planner.in_quiet_hours(tick):
            continue  # nothing the planner would see
        if tick == line.begin:
            planner._plan_alerts(current, enabled, tick, _iso(tick))
            continue
        day = datetime.fromtimestamp(tick, tz=history.tz).date().isoformat()
        for event in joins:
            kind = EVENTS[event["kind"]]
            if kind not in enabled:
                continue
            ieee = str(event.get("ieee") or "")
            record = history.devices.get(ieee) or {}
            name = _name(record) or str(event.get("name") or ieee)
            if planner.in_quiet_hours(tick) and not record.get("critical"):
                held = {"time": _iso(tick), "title": kind, "message": "", "entry": (kind, ieee, name)}
                planner._quiet_state(tick)["events"].append(held)
                continue
            note(kind, ieee, name, False)
            out["alerts"] += 1
            daily[day] += 1
        quiet = planner.data.get("quiet") or {}
        held_issues, held_events = dict(quiet.get("issues") or {}), list(quiet.get("events") or [])
        before = set(planner.data["alerted"])
        plan = planner._plan_alerts(current, enabled, tick, _iso(tick))
        for issue in plan["send"]:
            note(issue["kind"], issue["ieee"], issue["name"], False)
        sent = len(plan["send"])
        if plan["digest"]:
            sent += 1
            out["digests"] += 1
            urgent = {issue["key"] for issue in plan["send"]}
            in_digest = {key: held_kinds.get(key) for key in held_issues}
            in_digest.update({k: current[k] for k in set(planner.data["alerted"]) - before - urgent if k in current})
            for issue in in_digest.values():
                if issue:
                    note(issue["kind"], issue["ieee"], issue["name"], True)
            for event in held_events:
                note(*event["entry"], True)
        if planner.data.get("quiet"):
            for key in planner.data["quiet"]["issues"]:
                if key in current:
                    held_kinds[key] = current[key]
        else:
            held_kinds = {}
        if sent:
            out["alerts"] += sent
            daily[day] += sent
    return {**out, "checks": dict(checks), "devices": dict(devices), "daily": dict(daily), "told": told}


def _grouped(history: History, options: dict, opened: dict, down: dict, back: dict, tick: int) -> list[dict]:
    """The open problems with the offline ones folded behind a router or a power cut, by the live rules."""
    issues = [dict(issue) if issue["kind"] == "offline" else issue for issue in opened.values()]
    if not down and not back:
        return issues
    if any(issue["kind"] == "offline" for issue in issues):
        # Only what those rules look at: devices that are down, routers just back, a battery device still up.
        view = {**down, **back}
        for area in {r.get("area") for r in down.values()} - {None, ""}:
            up = next((ieee for ieee in history.batteries.get(area) or [] if ieee not in down), None)
            if up:
                view.setdefault(up, {**history.devices[up], "availability": "online"})
        group_router_outages(issues, view, options, tick)
        group_power_loss(issues, view, options, tick)
    return issues


def _quiet_ends(options: dict, begin: float, history: History) -> list[int]:
    """The end of quiet hours on each day, when the digest goes out."""
    end = _clock_minutes(options.get("quiet_end", "07:00"))
    if not options.get("quiet_hours") or end is None:
        return []
    day = datetime.fromtimestamp(begin, tz=history.tz).date()
    out = []
    while True:
        moment = datetime(day.year, day.month, day.day, end // 60, end % 60, tzinfo=history.tz).timestamp()
        if moment > history.now:
            return out
        if moment > begin:
            out.append(_tick(moment))
        day += timedelta(days=1)


def _days(history: History, begin: float | None) -> float:
    return 0.0 if begin is None else round(max(0.0, history.now - begin) / DAY, 1)


def compare(history: History, old: dict, new: dict) -> dict:
    """Both settings over the same days: totals, alerts by check and by day, and what would differ.

    `differences` lists a device and check once: "change" is "gone" (no longer told), "added" (newly told),
    "digest" (told in the digest instead of at once), "at_once" (the other way round), "fewer" or "more".
    """
    begin = max(start_of(history, old), start_of(history, new))
    before, after = replay(history, old, begin), replay(history, new, begin)
    rows = []
    for key in {*before["told"], *after["told"]}:
        was, now = before["told"].get(key, [0, 0]), after["told"].get(key, [0, 0])
        if was == now:
            continue
        change = (
            "gone"
            if not sum(now)
            else "added"
            if not sum(was)
            else "fewer"
            if sum(now) < sum(was)
            else "more"
            if sum(now) > sum(was)
            else "digest"
            if now[1] > was[1]
            else "at_once"
        )
        kind, ieee, name = key
        rows.append({"kind": kind, "ieee": ieee, "name": name, "change": change, "before": sum(was), "after": sum(now)})
    rank = {"gone": 0, "added": 1, "fewer": 2, "more": 3, "digest": 4, "at_once": 5}
    rows.sort(key=lambda r: (rank[r["change"]], -abs(r["after"] - r["before"]), r["name"].lower(), r["kind"]))
    first = datetime.fromtimestamp(begin, tz=history.tz).date()
    last = datetime.fromtimestamp(history.now, tz=history.tz).date()
    dates = [(first + timedelta(days=i)).isoformat() for i in range((last - first).days + 1)]

    def side(result: dict) -> dict:
        return {
            "alerts": result["alerts"],
            "digests": result["digests"],
            "devices": len(result["devices"]),
            "checks": result["checks"],
            "daily": [result["daily"].get(day, 0) for day in dates],
        }

    return {
        "days": _days(history, begin),
        "dates": dates,
        "before": side(before),
        "after": side(after),
        "changes": dict(Counter(row["change"] for row in rows)),
        "differences": rows[:MAX_DIFFERENCES],
        "more": max(0, len(rows) - MAX_DIFFERENCES),
        "not_tested": not_tested(history, old, new, begin),
    }


def not_tested(history: History, old: dict, new: dict, begin: float) -> list[dict]:
    """What the counts leave out, as {"what", ...} for the page to put into words."""
    out: list[dict] = []
    enabled = notify_kinds(old) | notify_kinds(new)
    log_kinds = enabled - MEASURED - set(EVENTS.values())
    never = sorted(set(old.get("disabled_checks") or []) & (log_kinds & notify_kinds(new)))
    if never:
        out.append({"what": "was_off", "kinds": never})
    if log_kinds and history.log_begin is None:
        out.append({"what": "no_log", "kinds": sorted(log_kinds)})
    elif log_kinds and history.log_begin > begin + DAY:
        out.append({"what": "log_days", "days": _days(history, history.log_begin), "kinds": sorted(log_kinds)})
    if "weak_signal" in enabled and history.weak_begin > begin + DAY:
        out.append({"what": "weak_days", "days": _days(history, history.weak_begin)})
    if "battery_low" in enabled:
        out.append({"what": "battery_day"})
    if history.capped and "offline" in enabled:
        out.append({"what": "capped", "n": history.capped, "keep": MAX_OUTAGES})
    times = [_ts(e.get("time")) for e in history.events[:1]]
    if set(EVENTS.values()) & enabled and len(history.events) > MAX_EVENTS * 0.8 and (times[0] or 0) > begin + DAY:
        out.append({"what": "event_days", "days": _days(history, times[0])})
    out.append({"what": "pauses"})
    out.append({"what": "gone"})
    return out
