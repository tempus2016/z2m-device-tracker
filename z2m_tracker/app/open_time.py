"""How long a door or window usually stays open, learned from its contact sensor, and when it has been open
for much longer than that. Pure functions over one device's store; metrics.py keeps the store.

The store (metrics.json, "open" of a device)
--------------------------------------------
rows  [[day, part, openings, longest], ...]: one row per local day (ordinal) and part of the day in which the
      door was opened, with the longest of those openings in seconds. KEEP_DAYS days, so at most
      PARTS * (KEEP_DAYS + 1) rows however often the door is used.
now   [open, since, whole]: the state last heard. whole says that its start was heard too. It is dropped when
      Shepherd can't hear the sensor (a restart, MQTT or the network down, the sensor offline): the state in
      between is not known, so the clock starts again at the next message and that opening is not learned from.

An opening belongs to the part of the day it started in. The usual open time of a part is what the longest
opening of the day stays under on most days (SHARE), so a door opened fifty times for ten seconds and once a day
for twenty minutes has a usual time of twenty minutes. Too little seen in one part: all hours count together.
"""

from __future__ import annotations

import math
from datetime import datetime, tzinfo
from typing import Any

# Night 0-6, morning 6-12, afternoon 12-18, evening 18-24, local time.
PARTS = 4
KEEP_DAYS = 45
# Nothing is said before this many openings on this many different days.
MIN_OPENINGS = 20
MIN_DAYS = 7
# ...and a part of the day has its own usual time from this many on.
PART_OPENINGS = 8
PART_DAYS = 5
SHARE = 0.85
# "Much longer": this many times the usual time, and never less than half an hour.
FACTOR = 3
MIN_LIMIT = 1800
# A door usually left open this long is one that is meant to stand open.
LEFT_OPEN = 4 * 3600


def _finite(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def slot(ts: float, tz: tzinfo) -> tuple[int, int]:
    """The local day (ordinal) and part of the day of a moment."""
    local = datetime.fromtimestamp(ts, tz)
    return local.toordinal(), local.hour * PARTS // 24


def _good(row: Any) -> bool:
    return (
        isinstance(row, list)
        and len(row) == 4
        and all(isinstance(v, int) and not isinstance(v, bool) for v in row[:3])
        and 0 <= row[1] < PARTS
        and row[2] > 0
        and _finite(row[3])
        and row[3] >= 0
    )


def clean(raw: Any) -> dict[str, Any] | None:
    """The store from a file or a backup, which may be hand-edited. "now" never survives: the time since the
    file was written was not heard."""
    rows = raw.get("rows") if isinstance(raw, dict) else None
    good = [row for row in rows if _good(row)] if isinstance(rows, list) else []
    return {"rows": good[-PARTS * (KEEP_DAYS + 1) :]} if good else None


def _add(rows: list[list], day: int, part: int, openings: int, longest: float) -> None:
    for row in reversed(rows):
        if row[0] == day and row[1] == part:
            row[2] += openings
            row[3] = max(row[3], longest)
            return
    rows.append([day, part, openings, longest])
    rows.sort(key=lambda r: (r[0], r[1]))
    oldest = rows[-1][0] - KEEP_DAYS
    while rows[0][0] < oldest:
        rows.pop(0)


def note(store: dict, is_open: bool, now: float, tz: tzinfo) -> bool:
    """The sensor sent its state just now. True when that changed the store."""
    last = store.get("now")
    if last is not None:
        was_open, since, whole = last
        if was_open == is_open:
            return False
        if was_open and whole and now >= since:
            _add(store.setdefault("rows", []), *slot(since, tz), 1, round(now - since))
    store["now"] = [is_open, now, last is not None]
    return True


def merge(mine: dict, other: dict) -> None:
    """Add what another sensor on the same door learned."""
    rows = mine.setdefault("rows", [])
    for day, part, openings, longest in other.get("rows") or []:
        _add(rows, day, part, openings, longest)


def _usual(longest: list[float]) -> float:
    ordered = sorted(longest)
    return ordered[math.ceil(SHARE * len(ordered)) - 1]


def limit_of(usual: float) -> int | None:
    """How long open is much longer than usual. None for a door that is normally left open."""
    return None if usual >= LEFT_OPEN else int(max(MIN_LIMIT, FACTOR * usual))


def describe(store: dict) -> dict[str, Any]:
    """What was learned: {"learned", "days", "openings", "need_days", "need_openings"} and, once learned,
    "usual" (seconds, all hours together), "limit" (None: normally left open) and "parts"
    {part: {"usual", "limit"}} for the parts of the day with enough openings of their own."""
    rows = store.get("rows") or []
    by_day: dict[int, float] = {}
    for day, _part, _openings, longest in rows:
        by_day[day] = max(by_day.get(day, 0), longest)
    openings = sum(row[2] for row in rows)
    out: dict[str, Any] = {
        "learned": len(by_day) >= MIN_DAYS and openings >= MIN_OPENINGS,
        "days": len(by_day),
        "openings": openings,
        "need_days": MIN_DAYS,
        "need_openings": MIN_OPENINGS,
    }
    if not out["learned"]:
        return out
    usual = _usual(list(by_day.values()))
    out.update(usual=round(usual), limit=limit_of(usual), parts={})
    for part in range(PARTS):
        mine = [row for row in rows if row[1] == part]
        if len(mine) >= PART_DAYS and sum(row[2] for row in mine) >= PART_OPENINGS:
            usual = _usual([row[3] for row in mine])
            out["parts"][str(part)] = {"usual": round(usual), "limit": limit_of(usual)}
    return out


def too_long(store: dict, now: float, tz: tzinfo) -> dict[str, Any] | None:
    """{"seconds", "usual", "part"} when the door has been open for much longer than usual for the part of the
    day it was opened in; "part" is None when all hours were taken together."""
    last = store.get("now")
    # Nothing is ever flagged below MIN_LIMIT, so most calls end here.
    if not last or not last[0] or now - last[1] < MIN_LIMIT:
        return None
    found = describe(store)
    if not found["learned"]:
        return None
    part = slot(last[1], tz)[1]
    own = found["parts"].get(str(part))
    rule = own or found
    if rule["limit"] is None or now - last[1] < rule["limit"]:
        return None
    return {"seconds": int(now - last[1]), "usual": rule["usual"], "part": part if own else None}
