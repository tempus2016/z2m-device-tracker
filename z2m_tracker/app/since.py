"""Since you last looked: a short count of what changed after a given moment.

Pure functions over data the tracker already keeps: the event list, the device records and the issue
log below. Nothing here reads the clock; callers pass `now`.

The issue log
-------------
The health checks say which problems are open right now, not when each one started or ended. So
track_issues() runs after every check and keeps data["issue_log"]:
- "open": {issue key: {"first", "ieee", "name", "kind", "label", "instance"}}
- "closed": the same entries with a "cleared" time, oldest first, at most MAX_CLOSED and KEEP_DAYS old.
The problems that are open on the very first run (an update from a version without the log) get no
"first" time: nobody knows when they started, so they never count as new.
"since" is when the log was started; a log from a version that didn't keep it has none.

The summary
-----------
summary_since() counts, from `ts` to `now`:
- new_problems: problems that opened and are still open;
- fixed: problems that cleared (whenever they opened);
- firmware: devices whose firmware was updated (their names are listed, at most NAMES_SHOWN);
- batteries: batteries changed;
- added / removed: devices that joined or left and are still here or still gone;
- renamed: devices renamed.
`items` lists what was counted, newest first, at most MAX_ITEMS.
"""

from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Any

MAX_DAYS = 30
MAX_ITEMS = 50
MAX_CLOSED = 400
KEEP_DAYS = 31
# The tracker starts the log this long after it starts: see Tracker.evaluate_health.
SETTLE_SECONDS = 300
NAMES_SHOWN = 3
STATUS_REMOVED = "removed"

ADDED_KINDS = frozenset({"joined", "added"})
REMOVED_KINDS = frozenset({"left", "removed"})
FIRMWARE_KIND = "firmware updated"
BATTERY_KIND = "battery replaced"
RENAMED_KIND = "renamed"
PROBLEM_KIND = "problem"
FIXED_KIND = "problem cleared"
COUNTS = ("new_problems", "fixed", "firmware", "batteries", "added", "removed", "renamed")
ENTRY_KEYS = ("ieee", "name", "kind", "label", "instance")


def _ts(value: Any) -> float | None:
    """An ISO time as epoch seconds, None when it isn't one."""
    if not isinstance(value, str) or not value:
        return None
    try:
        moment = datetime.fromisoformat(value)
    except ValueError:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.timestamp()


def _iso(seconds: float) -> str:
    return datetime.fromtimestamp(seconds, tz=timezone.utc).isoformat(timespec="seconds")


def parse_ts(raw: Any, now: float) -> float | None:
    """The `ts` of /api/since: epoch seconds, not in the future, at most MAX_DAYS back (older is clamped).

    None when it isn't a plain number or lies in the future."""
    if not isinstance(raw, str) or not raw or len(raw) > 20 or not raw.replace(".", "", 1).isdigit():
        return None
    try:
        value = float(raw)
    except ValueError:
        return None
    if not math.isfinite(value) or value > now:
        return None
    return max(value, now - MAX_DAYS * 86400)


def _entry(value: Any) -> dict | None:
    if not isinstance(value, dict):
        return None
    out = {key: value[key] for key in ENTRY_KEYS if isinstance(value.get(key), str)}
    for key in ("first", "cleared"):
        if _ts(value.get(key)) is not None:
            out[key] = value[key]
    return out


def clean_log(value: Any) -> dict:
    """A stored issue log made safe to use: anything that isn't the expected shape is dropped."""
    log = value if isinstance(value, dict) else {}
    opened = log.get("open") if isinstance(log.get("open"), dict) else {}
    closed = log.get("closed") if isinstance(log.get("closed"), list) else []
    since = {"since": log["since"]} if _ts(log.get("since")) is not None else {}
    return {
        **since,
        "open": {str(key): entry for key, raw in opened.items() if (entry := _entry(raw)) is not None},
        "closed": [entry for raw in closed if (entry := _entry(raw)) is not None and "cleared" in entry][-MAX_CLOSED:],
    }


def track_issues(log: dict | None, issues: list[dict], now: float) -> tuple[dict, bool]:
    """Bring the issue log up to date with the problems open now. Returns (log, changed).

    `log` is None on the very first run: what is open then started at an unknown time."""
    first_run = not isinstance(log, dict)
    log = clean_log(log)
    stamp = _iso(now)
    changed = first_run
    if first_run:
        log["since"] = stamp
    current = {str(issue["key"]): issue for issue in issues if isinstance(issue, dict) and issue.get("key")}
    opened = log["open"]
    for key, issue in current.items():
        if key in opened:
            continue
        entry = {name: issue[name] for name in ENTRY_KEYS if isinstance(issue.get(name), str)}
        if not first_run:
            entry["first"] = stamp
        opened[key] = entry
        changed = True
    for key in [key for key in opened if key not in current]:
        log["closed"].append({**opened.pop(key), "cleared": stamp})
        changed = True
    oldest = now - KEEP_DAYS * 86400
    kept = [entry for entry in log["closed"] if (_ts(entry.get("cleared")) or 0) >= oldest][-MAX_CLOSED:]
    if len(kept) != len(log["closed"]):
        log["closed"] = kept
        changed = True
    return log, changed


def _device_name(devices: dict, ieee: str, fallback: Any = None) -> str:
    record = devices.get(ieee) or {}
    return str(record.get("friendly_name") or fallback or ieee)


def summary_since(ts: float, now: float, events: list[dict], devices: dict, issue_log: dict | None) -> dict:
    """What changed between `ts` and `now` (epoch seconds). See the module docstring.

    {"since", "until", "counts": {...}, "total", "firmware_names": [...], "items": [...]}"""
    ts = max(min(ts, now), now - MAX_DAYS * 86400)
    counts = dict.fromkeys(COUNTS, 0)
    items: list[tuple[float, dict]] = []

    def inside(value: Any) -> float | None:
        at = _ts(value)
        return at if at is not None and ts <= at <= now else None

    log = clean_log(issue_log)
    for entry in log["open"].values():
        at = inside(entry.get("first"))
        if at is not None:
            counts["new_problems"] += 1
            items.append((at, _issue_item(entry, PROBLEM_KIND, entry["first"])))
    for entry in log["closed"]:
        at = inside(entry.get("cleared"))
        if at is not None:
            counts["fixed"] += 1
            items.append((at, _issue_item(entry, FIXED_KIND, entry["cleared"])))

    firmware: dict[str, str] = {}
    added: set[str] = set()
    removed: set[str] = set()
    renamed: set[str] = set()
    for event in events or []:
        if not isinstance(event, dict):
            continue
        at = inside(event.get("time"))
        if at is None:
            continue
        kind, ieee = event.get("kind"), str(event.get("ieee") or "")
        record = devices.get(ieee) or {}
        gone = record.get("status") == STATUS_REMOVED
        if kind == FIRMWARE_KIND:
            firmware[ieee] = _device_name(devices, ieee, event.get("name"))
        elif kind == BATTERY_KIND:
            counts["batteries"] += 1
        elif kind in ADDED_KINDS:
            # A device that only rejoined was here before: it isn't new.
            first = _ts(record.get("first_seen"))
            if gone or (first is not None and first < ts):
                continue
            added.add(ieee)
        elif kind in REMOVED_KINDS:
            if record and not gone:
                continue
            removed.add(ieee)
        elif kind == RENAMED_KIND:
            renamed.add(ieee)
        else:
            continue
        items.append(
            (
                at,
                {
                    "time": event.get("time"),
                    "kind": kind,
                    "ieee": ieee,
                    "name": event.get("name"),
                    "detail": event.get("detail") or "",
                    "instance": event.get("instance"),
                },
            )
        )
    counts["firmware"] = len(firmware)
    counts["added"] = len(added)
    counts["removed"] = len(removed)
    counts["renamed"] = len(renamed)
    items.sort(key=lambda pair: pair[0], reverse=True)
    return {
        "since": _iso(ts),
        "until": _iso(now),
        "counts": counts,
        "total": sum(counts.values()),
        "firmware_names": sorted(firmware.values(), key=str.lower)[:NAMES_SHOWN],
        "items": [item for _at, item in items[:MAX_ITEMS]],
    }


def _issue_item(entry: dict, kind: str, when: str) -> dict:
    return {
        "time": when,
        "kind": kind,
        "ieee": entry.get("ieee") or "",
        "name": entry.get("name"),
        "detail": entry.get("label") or entry.get("kind") or "",
        "instance": entry.get("instance"),
    }
