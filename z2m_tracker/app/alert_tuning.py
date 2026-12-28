"""Alert tuning: quieter alert settings suggested from what the user already does.

Pure functions over data the tracker keeps, no I/O and no clock. Nothing here changes a setting: the page
shows each suggestion with its evidence, and the user applies it or not.

Evidence
--------
- Ignores: `mute_log`, one row [time, IEEE address, check] for each time a problem was ignored, kept for
  MUTE_LOG_DAYS. The devices themselves only say what is ignored now. An ignore undone within UNDO_SECONDS
  is taken out again. The log starts with the version that added it.
- Short problems: problems in the log since.py keeps (31 days) that cleared within SHORT_SECONDS. Whether a
  person did something about them isn't known, and neither is whether a notification was read, so the page
  only says that they cleared. Offline problems come from each device's outages instead, held against the
  delay set now: once it is longer, the outages it covers stop counting.

Suggestions
-----------
- "raise": a longer offline delay, when most offline problems that cleared did so within minutes.
- "stop": no more notifications for one check (it stays on the Health tab).
- "mute": ignore one check on one device for MUTE_FOR_DAYS.
A check that already has a "stop" or "raise" gets no "mute".

What is never suggested
-----------------------
Only the checks in QUIETABLE are looked at, so a network or coordinator problem never is, nor a check added
later until someone puts it there. A smoke, gas, CO or leak detector, and a device the user marked critical,
is protected: nothing is suggested for it, and nothing that would make its own alerts quieter. So a home with
a protected device gets a "stop" only for the checks in HARMLESS, which don't say whether a device works, and
one with a detector that isn't marked critical (critical devices have their own delay) gets no "raise".
"""

from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from collections.abc import Collection
from datetime import datetime, tzinfo
from typing import Any

from health import active_mutes, notify_kinds
from naming import kind_of
from since import _ts, clean_log
from storage import is_resting

DAY = 86400
MUTE_LOG_MAX = 300
MUTE_LOG_DAYS = 90
UNDO_SECONDS = 600
SHORT_SECONDS = 15 * 60
SHORT_DAYS = 30
MUTE_FOR_DAYS = 30
HIDE_DAYS = 90
MAX_HIDDEN = 200
MAX_SUGGESTIONS = 5

# "stop" from ignores: this many, on this many devices, on this many different days.
STOP_IGNORES, STOP_DEVICES, STOP_DAYS = 5, 3, 2
# "stop" and "raise" from short problems: this many on STOP_DEVICES devices, and this share of all that cleared.
STOP_SHORT, SHORT_SHARE = 10, 0.7
# "mute" for one device: short problems, or ignores on different days.
MUTE_SHORT, MUTE_IGNORE_DAYS = 5, 3
# "raise" would have avoided this share of the short problems. Rounded up to whole steps of minutes.
RAISE_COVERS, RAISE_STEP = 0.8, 5
OFFLINE_MAX = 10080
DELAY = "offline_alert_minutes"

HARMLESS = frozenset(
    {
        "chatty",
        "community_avoid",
        "firmware_note",
        "lqi_stuck",
        "naming",
        "reporting_config",
        "router_hopping",
        "update",
        "warranty_ending",
    }
)
QUIETABLE = HARMLESS | {
    "availability_mismatch",
    "battery_drain",
    "battery_low",
    "battery_soon",
    "flapping",
    "frozen",
    "late",
    "missed_commands",
    "odd_behaviour",
    "offline",
    "payload_changed",
    "reboots",
    "reconnects",
    "signal_drop",
    "silent",
    "slow_commands",
    "slow_router",
    "stuck_measurement",
    "weak_signal",
}
SAFETY_KINDS = frozenset({"Leak", "Smoke", "Gas", "CO"})
SAFETY_FEATURES = frozenset({"water_leak", "smoke", "gas", "carbon_monoxide", "co"})
# For a detector whose data says little: its description, model or name. English, like the descriptions.
_SAFETY_WORDS = re.compile(
    r"\b(smoke|gas|leak(age)?|water sensor|flood|carbon monoxide|co (alarm|detector|sensor)|fire)", re.I
)


def is_safety(record: dict) -> bool:
    """True for a smoke, gas, CO or leak detector."""
    if kind_of(record) in SAFETY_KINDS:
        return True
    if SAFETY_FEATURES & {str(f).lower() for f in record.get("features") or []}:
        return True
    text = " ".join(str(record.get(key) or "") for key in ("description", "model", "friendly_name", "ha_name"))
    return bool(_SAFETY_WORDS.search(text.replace("_", " ")))


# ------------------------------------------------------------------ the log of ignores


def clean_mute_log(value: Any, now: float) -> list[list]:
    """A stored log made safe to use: rows that aren't [time, text, text], or are too old, are dropped."""
    out = []
    for row in value if isinstance(value, list) else []:
        if not isinstance(row, (list, tuple)) or len(row) != 3:
            continue
        at, ieee, kind = row
        if isinstance(at, bool) or not isinstance(at, (int, float)) or not math.isfinite(at):
            continue
        if isinstance(ieee, str) and isinstance(kind, str) and now - MUTE_LOG_DAYS * DAY <= at <= now + DAY:
            out.append([at, ieee, kind])
    return out[-MUTE_LOG_MAX:]


def note_mute(log: Any, ieee: str, kind: str, muted: bool, now: float) -> list[list]:
    """The log after a problem was ignored, or an ignore was taken back."""
    log = clean_mute_log(log, now)
    if muted:
        return [*log, [int(now), ieee, kind]][-MUTE_LOG_MAX:]
    for index in range(len(log) - 1, -1, -1):
        at, *what = log[index]
        if now - at > UNDO_SECONDS:
            break
        if what == [ieee, kind]:
            del log[index]
            break
    return log


# ------------------------------------------------------------------ suggestions


def _hidden(hidden: Any, now: float) -> set[str]:
    rows = hidden.items() if isinstance(hidden, dict) else ()
    return {key for key, until in rows if (_ts(until) or 0) > now}


def hide(hidden: Any, ident: str, until: str | None, now: float) -> dict[str, str]:
    """What is hidden after `ident` is put away until then, or brought back (until None)."""
    kept = {key: hidden[key] for key in _hidden(hidden, now) if key != ident}
    if until is not None:
        kept[ident] = until
    return dict(list(kept.items())[-MAX_HIDDEN:])


def _offline_minutes(devices: dict[str, dict], now: float) -> list[tuple[str, float]]:
    """(IEEE, minutes) of each outage that ended in the last SHORT_DAYS, for the devices the Offline check covers."""
    out = []
    for ieee, record in devices.items():
        if record.get("presence") or "offline" in active_mutes(record, now):
            continue
        for outage in record.get("outages") or []:
            start, end = _ts(outage.get("start")), _ts(outage.get("end"))
            if start is not None and end is not None and max(start, now - SHORT_DAYS * DAY) <= end <= now:
                out.append((ieee, (end - start) / 60))
    return out


def _short_problems(log: Any, devices: dict[str, dict], now: float) -> tuple[dict, Counter]:
    """({check: [(IEEE, seconds)]} of the problems that cleared within minutes, {check: all that cleared})."""
    short: dict[str, list[tuple[str, float]]] = defaultdict(list)
    cleared_of: Counter = Counter()
    for entry in clean_log(log)["closed"]:
        kind, ieee = entry.get("kind"), entry.get("ieee")
        first, cleared = _ts(entry.get("first")), _ts(entry.get("cleared"))
        if kind == "offline" or kind not in QUIETABLE or ieee not in devices or first is None or cleared is None:
            continue
        if cleared < max(first, now - SHORT_DAYS * DAY) or cleared > now:
            continue
        cleared_of[kind] += 1
        if cleared - first <= SHORT_SECONDS:
            short[kind].append((ieee, cleared - first))
    return short, cleared_of


def _longer_delay(outages: list[tuple[str, float]]) -> int:
    """The offline delay that RAISE_COVERS of these outages would have stayed under."""
    lengths = sorted(minutes for _, minutes in outages)
    enough = lengths[math.ceil(len(lengths) * RAISE_COVERS) - 1]
    # An outage of exactly the delay still shows, so go past it.
    return min(OFFLINE_MAX, (math.floor(enough / RAISE_STEP) + 1) * RAISE_STEP)


def suggestions(
    devices: dict[str, dict],
    log: Any,
    mute_log: Any,
    options: dict,
    now: float,
    tz: tzinfo,
    hidden: Any = None,
    locked: Collection[str] = (),
    limit: int | None = MAX_SUGGESTIONS,
) -> list[dict]:
    """The suggestions to show, those with the most evidence first.

    {"id", "action": "stop" | "raise" | "mute", "kind", "why": "ignored" | "short" | "outages", "n", "devices", "days", ...}
    with "current", the offline delay ("outages"), and "ieee", "name" and "for_days" (mute) or "setting" and "value" (raise). `locked` has the
    settings a settings file decides, which the page couldn't change."""
    live = {i: r for i, r in devices.items() if r.get("status") != "removed" and r.get("type") != "Coordinator"}
    safety = {ieee for ieee, record in live.items() if is_safety(record)}
    protected = safety | {ieee for ieee, record in live.items() if record.get("critical")}
    unmarked = {ieee for ieee in safety if not live[ieee].get("critical")}
    notifies = notify_kinds(options) & QUIETABLE
    put_away = _hidden(hidden, now)
    active = {i: r for i, r in live.items() if r.get("status") == "active" and not is_resting(r)}
    short, cleared_of = _short_problems(log, active, now)
    # Critical devices have a delay of their own, so their outages say nothing about this one.
    delay = max(0, int(options.get(DELAY, 60)))
    outages = _offline_minutes({i: r for i, r in active.items() if i not in protected}, now)
    short["offline"] = [(ieee, m) for ieee, m in outages if delay < m <= delay + SHORT_SECONDS / 60]
    cleared_of["offline"] = sum(1 for _, m in outages if m > delay)
    ignored: dict[str, list[tuple[str, Any]]] = defaultdict(list)
    for at, ieee, kind in clean_mute_log(mute_log, now):
        if ieee in active:
            ignored[kind].append((ieee, datetime.fromtimestamp(at, tz=tz).date()))

    out: list[dict] = []
    settled: set[str] = set()  # checks with a suggestion for all devices, shown or put away

    def add(ident: str, **what: Any) -> None:
        if ident not in put_away:
            out.append({"id": ident, **what})

    for kind in sorted(notifies):
        brief = short.get(kind, [])
        often = (
            len(brief) >= STOP_SHORT
            and len({i for i, _ in brief}) >= STOP_DEVICES
            and len(brief) >= SHORT_SHARE * cleared_of[kind]
        )
        evidence = {"why": "short", "n": len(brief), "devices": len({i for i, _ in brief}), "days": SHORT_DAYS}
        if kind == "offline" and often and not unmarked and DELAY not in locked:
            value = _longer_delay(brief)
            if value > delay:
                evidence.update(why="outages", current=delay)
                add(f"raise:{DELAY}", action="raise", kind=kind, **evidence, setting=DELAY, value=value)
                settled.add(kind)
                continue
        if "notify_checks" in locked or (protected and kind not in HARMLESS):
            continue
        rows = ignored.get(kind, [])
        on = {ieee for ieee, _ in rows}
        if len(rows) >= STOP_IGNORES and len(on) >= STOP_DEVICES and len({day for _, day in rows}) >= STOP_DAYS:
            evidence = {"why": "ignored", "n": len(rows), "devices": len(on), "days": MUTE_LOG_DAYS}
        elif not often or kind == "offline":
            continue
        add(f"stop:{kind}", action="stop", kind=kind, **evidence)
        settled.add(kind)

    for kind in sorted(notifies - settled):
        brief_on = Counter(ieee for ieee, _ in short.get(kind, []))
        days_on: dict[str, set] = defaultdict(set)
        for ieee, day in ignored.get(kind, []):
            days_on[ieee].add(day)
        for ieee in sorted({*brief_on, *days_on} - protected):
            record = active[ieee]
            if kind in active_mutes(record, now):
                continue
            if len(days_on[ieee]) >= MUTE_IGNORE_DAYS:
                n = sum(1 for i, _ in ignored[kind] if i == ieee)
                evidence = {"why": "ignored", "n": n, "devices": 1, "days": MUTE_LOG_DAYS}
            elif brief_on[ieee] >= MUTE_SHORT:
                evidence = {"why": "short", "n": brief_on[ieee], "devices": 1, "days": SHORT_DAYS}
                if kind == "offline":
                    evidence.update(why="outages", current=delay)
            else:
                continue
            name = record.get("ha_name") or record.get("friendly_name") or ieee
            add(
                f"mute:{kind}:{ieee}",
                action="mute",
                kind=kind,
                ieee=ieee,
                name=name,
                for_days=MUTE_FOR_DAYS,
                **evidence,
            )
    out.sort(key=lambda s: (s["action"] == "mute", -s["n"], s["id"]))
    return out[:limit]
