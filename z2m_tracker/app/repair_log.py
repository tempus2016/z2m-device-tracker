"""Repair log: what was tried on a device that had a problem, and whether it helped.

Pure functions over one device's own list (record["repairs"]) and the problem log of since.py: no I/O,
no clock. tracker_repairs.py feeds them.

An entry
--------
{"id", "at", "action", "note", "auto", "kinds", "cleared", "back", "still", "outcome", "final"}
- action: one of ACTIONS. "auto" marks one Shepherd added from its own events (EVENT_ACTIONS and a
  recorded battery change); it only does so when the device had a problem, so a routine change is no repair.
- kinds: the problems the device had when it was tried, only those a repair can fix (FIXABLE).
- cleared: when those problems were first seen gone. back: when one of them returned after that.
  still: they had not gone JUDGE_SECONDS after the repair. These are kept in the entry because the
  problem log only reaches 31 days back, and the event list drops its oldest.
- outcome: the user's own word, "worked" or "failed". It always wins.
- final: the result an entry had when it was copied to a replacement device, which is not followed there.

The result Shepherd suggests
----------------------------
- failed: the problem was still there after JUDGE_SECONDS, came back within JUDGE_SECONDS, or was still
  there when the next repair for it was tried (at least TOGETHER_SECONDS later: two things done in one go
  can't be told apart, so they share a result).
- worked: the problem has been gone for JUDGE_SECONDS, or came back only after that.
- pending: too early to tell. None: no problem was known at the time, so there is nothing to go by.
"""

from __future__ import annotations

import re
import uuid
from collections.abc import Collection, Iterable
from datetime import date, datetime, timezone, tzinfo
from typing import Any

ACTIONS = ("battery", "repaired", "moved", "power_cycled", "reconfigured", "firmware", "other")
# Events of the device's history that are a repair. A battery change comes with its own date instead.
EVENT_ACTIONS = {
    "re-paired": "repaired",
    "interview successful": "repaired",
    "reconfigured": "reconfigured",
    "firmware updated": "firmware",
}
OUTCOMES = ("worked", "failed")
# Problems of the device itself that something done to it can end.
FIXABLE = frozenset(
    {
        "offline",
        "silent",
        "late",
        "frozen",
        "stuck_measurement",
        "impossible_reading",
        "battery_low",
        "battery_soon",
        "battery_drain",
        "weak_signal",
        "signal_drop",
        "signal_dip",
        "lqi_stuck",
        "unidentified",
        "flapping",
        "chatty",
        "router_hopping",
        "slow_router",
        "slow_commands",
        "missed_commands",
        "binding_lost",
        "left_open",
        "upgrade_worse",
        "reporting_config",
        "odd_behaviour",
        "sensor_disagree",
        "availability_mismatch",
        "reboots",
        "reconnects",
        "zwave_dropped",
        "receiver_offline",
    }
)
MAX_ENTRIES = 30
MAX_NOTE = 200
DAY = 86400
JUDGE_SECONDS = 3 * DAY
TOGETHER_SECONDS = 1800
# The same thing recorded twice within this long is one repair: an event after the user's own entry, or
# the messages of one pairing.
SAME_SECONDS = DAY
# A problem that ended this long before the repair was noted still counts as the reason for it.
RECENT_SECONDS = DAY


def _ts(value: Any) -> float | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        moment = datetime.fromisoformat(value)
    except ValueError:
        return None
    return (moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)).timestamp()


def iso(seconds: float) -> str:
    return datetime.fromtimestamp(seconds, tz=timezone.utc).isoformat(timespec="seconds")


def _note(value: Any) -> str:
    return " ".join(value.split())[:MAX_NOTE] if isinstance(value, str) else ""


def _capped(entries: Iterable[dict]) -> list[dict]:
    return sorted(entries, key=lambda e: _ts(e["at"]) or 0)[-MAX_ENTRIES:]


def clean(value: Any) -> list[dict]:
    """A stored or restored list made safe to use, oldest first."""
    out, seen = [], set()
    for raw in value if isinstance(value, list) else []:
        if not isinstance(raw, dict) or raw.get("action") not in ACTIONS or _ts(raw.get("at")) is None:
            continue
        ident = raw.get("id")
        if not isinstance(ident, str) or not re.fullmatch(r"[0-9a-f]{8}", ident) or ident in seen:
            ident = uuid.uuid4().hex[:8]
        seen.add(ident)
        kinds = raw.get("kinds") if isinstance(raw.get("kinds"), list) else []
        entry = {
            "id": ident,
            "at": raw["at"],
            "action": raw["action"],
            "note": _note(raw.get("note")),
            "kinds": sorted({k for k in kinds if isinstance(k, str) and k in FIXABLE}),
        }
        if raw.get("auto") is True:
            entry["auto"] = True
        for key in ("cleared", "back", "still"):
            if _ts(raw.get(key)) is not None:
                entry[key] = raw[key]
        if raw.get("outcome") in OUTCOMES:
            entry["outcome"] = raw["outcome"]
        if "final" in raw:
            entry["final"] = raw["final"] if raw["final"] in OUTCOMES else None
        out.append(entry)
    return _capped(out)


def _problems(log: Any, ieee: str) -> list[tuple[str, float | None, float | None]]:
    """The device's fixable problems in the problem log: (kind, first, cleared), None when not known."""
    log = log if isinstance(log, dict) else {}
    rows = [*(log.get("open") or {}).values(), *(log.get("closed") or [])]
    return [
        (row["kind"], _ts(row.get("first")), _ts(row.get("cleared")))
        for row in rows
        if row.get("ieee") == ieee and row.get("kind") in FIXABLE
    ]


def seed(entry: dict, log: Any, ieee: str) -> None:
    """Fill in an entry's problem and what happened to it since, from the problem log."""
    for key in ("cleared", "back", "still"):
        entry.pop(key, None)
    at = _ts(entry["at"]) or 0
    problems = _problems(log, ieee)
    then = [
        (kind, end)
        for kind, first, end in problems
        if (first is None or first <= at) and (end is None or end >= at - RECENT_SECONDS)
    ]
    entry["kinds"] = sorted({kind for kind, _ in then})
    if not then or any(end is None for _, end in then):
        return
    cleared = max(at, *(end for _, end in then))
    entry["cleared"] = iso(cleared)
    later = [first for kind, first, _ in problems if kind in entry["kinds"] and first is not None and first > cleared]
    if later:
        entry["back"] = iso(min(later))


def add_auto(entries: list[dict], action: str, at: float, log: Any, ieee: str) -> list[dict] | None:
    """The list with a repair Shepherd saw itself, or None when it isn't one: the device had no problem
    then, or the same thing is already there."""
    if any(e["action"] == action and abs((_ts(e["at"]) or 0) - at) < SAME_SECONDS for e in entries):
        return None
    # The id comes from what happened, so building the same history twice (demo.py) gives the same list.
    ident = uuid.uuid5(uuid.NAMESPACE_OID, f"{ieee} {action} {iso(at)}").hex[:8]
    entry = {"id": ident, "at": iso(at), "action": action, "note": "", "auto": True}
    seed(entry, log, ieee)
    return _capped([*entries, entry]) if entry["kinds"] else None


def day_of(entry: dict, tz: tzinfo) -> str:
    return datetime.fromtimestamp(_ts(entry["at"]) or 0, tz=tz).date().isoformat()


def day_ts(day: str, now: float, tz: tzinfo) -> float:
    """When a repair given as a day was done: now for today, the middle of the day otherwise."""
    if day == datetime.fromtimestamp(now, tz=tz).date().isoformat():
        return now
    return datetime.fromisoformat(f"{day}T12:00:00").replace(tzinfo=tz).timestamp()


def save(
    entries: list[dict], raw: Any, now: float, tz: tzinfo, log: Any, ieee: str
) -> tuple[list[dict], dict | None, str | None]:
    """Add what the user tried, or change the entry with raw["id"]. Returns (list, entry, error).

    Adding something Shepherd already filled in that day fills in that entry instead of a second one."""
    raw = raw if isinstance(raw, dict) else {}
    action, note, outcome, day = raw.get("action"), _note(raw.get("note")), raw.get("outcome") or None, raw.get("date")
    if action not in ACTIONS:
        return entries, None, "Choose what you tried"
    if action == "other" and not note:
        return entries, None, "Say what you tried"
    if outcome is not None and outcome not in OUTCOMES:
        return entries, None, "The result must be worked, failed or empty"
    try:
        given = date.fromisoformat(day) if isinstance(day, str) and re.fullmatch(r"\d{4}-\d\d-\d\d", day) else None
    except ValueError:
        given = None
    if given is None or not date(2000, 1, 1) <= given <= datetime.fromtimestamp(now, tz=tz).date():
        return entries, None, "The date must be a day up to today"
    if raw.get("id"):
        current = next((e for e in entries if e["id"] == raw["id"]), None)
        if current is None:
            return entries, None, "Unknown entry"
    else:
        current = next(
            (
                e
                for e in entries
                if e.get("auto")
                and e["action"] == action
                and day_of(e, tz) == day
                and not e["note"]
                and "outcome" not in e
            ),
            None,
        )
    entry = dict(current) if current else {"id": uuid.uuid4().hex[:8]}
    entry.update(action=action, note=note)
    entry.pop("outcome", None)
    if outcome:
        entry["outcome"] = outcome
    if current is None or day_of(current, tz) != day:
        entry["at"] = iso(day_ts(day, now, tz))
        entry.pop("final", None)
        seed(entry, log, ieee)
    kept = _capped([*(e for e in entries if e is not current), entry])
    if entry not in kept:
        return entries, None, f"Only the {MAX_ENTRIES} newest entries are kept, and this one is older"
    return kept, entry, None


def follow(entries: list[dict], open_kinds: Collection[str], blind: Collection[str], now: float) -> bool:
    """Note what became of the problems after each repair. `open_kinds` are the device's problems now,
    `blind` the checks that can't tell (ignored or switched off). True when an entry changed."""
    changed = False
    for entry in entries:
        kinds = set(entry["kinds"]) - set(blind)
        if not kinds or "back" in entry or "still" in entry or "final" in entry:
            continue
        if kinds & set(open_kinds):
            if "cleared" in entry:
                entry["back"] = iso(now)
            elif now - (_ts(entry["at"]) or now) >= JUDGE_SECONDS:
                entry["still"] = iso(now)
            else:
                continue
        elif "cleared" in entry:
            continue
        else:
            entry["cleared"] = iso(now)
        changed = True
    return changed


def _judge(entry: dict, entries: list[dict], now: float) -> str | None:
    if entry.get("outcome"):
        return entry["outcome"]
    if "final" in entry:
        return entry["final"]
    if not entry["kinds"]:
        return None
    if "still" in entry:
        return "failed"
    at, cleared, back = (_ts(entry.get(key)) for key in ("at", "cleared", "back"))
    kinds = set(entry["kinds"])
    for other in entries:
        gap = (_ts(other["at"]) or 0) - at
        if gap >= TOGETHER_SECONDS and kinds & set(other["kinds"]) and (cleared is None or at + gap < cleared):
            return "failed"
    if cleared is None:
        return "pending"
    if cleared - at >= JUDGE_SECONDS:
        return "failed"
    if back is not None:
        return "worked" if back - at >= JUDGE_SECONDS else "failed"
    return "worked" if now - cleared >= JUDGE_SECONDS else "pending"


def view(entries: list[dict], now: float) -> list[dict]:
    """The entries for the page, newest first. `lasted` is how many seconds a repair that worked held,
    None while it still does."""
    out = []
    for entry in reversed(entries):
        result = _judge(entry, entries, now)
        back = _ts(entry.get("back"))
        out.append(
            {
                "id": entry["id"],
                "at": entry["at"],
                "action": entry["action"],
                "note": entry["note"],
                "auto": bool(entry.get("auto")),
                "kinds": entry["kinds"],
                "outcome": entry.get("outcome"),
                "result": result,
                "lasted": round(back - _ts(entry["at"])) if result == "worked" and back is not None else None,
            }
        )
    return out


def last_time(rows: list[dict], open_kinds: Collection[str]) -> dict | None:
    """The repair worth trying again for a problem the device has now: the newest that worked for the same
    problem, else the newest that didn't. `rows` is view()."""
    same = [row for row in rows if row["result"] in OUTCOMES and set(row["kinds"]) & set(open_kinds)]
    return next((row for row in same if row["result"] == "worked"), same[0] if same else None)


def carry(entries: list[dict], mine: list[dict], now: float) -> list[dict]:
    """A replacement's list with the old device's entries added. Their results are fixed: what the new
    device does says nothing about a repair of the old one."""
    have = {(e["at"], e["action"]) for e in mine}
    out = list(mine)
    for entry, row in zip(reversed(entries), view(entries, now), strict=True):
        if (entry["at"], entry["action"]) in have:
            continue
        copy = {**entry, "id": uuid.uuid4().hex[:8], "final": row["result"] if row["result"] in OUTCOMES else None}
        out.append(copy)
    return _capped(out)
