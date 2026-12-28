"""Monthly totals of what is otherwise only kept for weeks: messages received and problems solved.

Hourly message counts are kept for 14 days and closed problems for 31, so the review (review.py) could never
add up a year from them. This keeps two numbers per calendar month (local time) in data["month_totals"]:
- "months": {"2026-12": {"messages": n, "solved": n}}, the newest MAX_MONTHS;
- "since": {"messages": ISO time, "solved": ISO time}, from when each number has been counted;
- "upto": {"messages": the first hour not counted yet, "solved": when the last counted problem cleared}.

The first run counts what the short histories still hold, so "since" can be some weeks before the update.
Totals are for the whole home: no device, name or address is in them. Pure functions, no clock and no lock.
"""

from __future__ import annotations

import math
import re
from collections.abc import Callable
from datetime import date, datetime, timedelta, timezone, tzinfo
from typing import Any

from since import KEEP_DAYS, MAX_CLOSED

KINDS = ("messages", "solved")
MAX_MONTHS = 36
MESSAGE_DAYS = 14
HOUR = 3600
DAY = 86400
MONTH_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")


def _ts(value: Any) -> float | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        moment = datetime.fromisoformat(value)
        return (moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)).timestamp()
    except (ValueError, OverflowError, OSError):
        return None


def _iso(seconds: float) -> str:
    return datetime.fromtimestamp(seconds, tz=timezone.utc).isoformat(timespec="seconds")


def _count(value: Any) -> int:
    """A stored count, 0 for anything that isn't one."""
    good = isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and value > 0
    return int(value) if good else 0


def clean(raw: Any) -> dict:
    """Stored totals made safe to use: anything that isn't the expected shape is dropped."""
    raw = raw if isinstance(raw, dict) else {}
    part = {key: raw[key] if isinstance(raw.get(key), dict) else {} for key in ("months", "since", "upto")}
    months = {
        str(month): {kind: _count(row.get(kind)) for kind in KINDS}
        for month, row in part["months"].items()
        if MONTH_RE.match(str(month)) and isinstance(row, dict)
    }
    # A number counts only with both its marks: without them nobody can say from when it counts.
    known = [k for k in KINDS if _ts(part["since"].get(k)) is not None and _count(part["upto"].get(k))]
    return {
        "months": {month: months[month] for month in sorted(months)[-MAX_MONTHS:]},
        "since": {k: part["since"][k] for k in known},
        "upto": {k: _count(part["upto"][k]) for k in known},
    }


def update(
    raw: Any, message_hours: Callable[[int, int], dict[int, int]], log: dict | None, now: float, tz: tzinfo
) -> dict | None:
    """The totals brought up to `now`, or None when there is nothing new to count.

    message_hours(first, before) gives {hour: messages} for whole hours; it is asked at most once an hour.
    `log` is data["issue_log"] (since.py)."""
    totals = clean(raw)
    months, since, upto = totals["months"], totals["since"], totals["upto"]
    changed = False

    def add(kind: str, when: float, count: int) -> None:
        month = datetime.fromtimestamp(when, tz=tz).strftime("%Y-%m")
        months.setdefault(month, dict.fromkeys(KINDS, 0))[kind] += count

    this_hour = int(now // HOUR * HOUR)
    first = upto.get("messages")
    # A clock that was set back starts from there again, or nothing would count until it had caught up.
    if first != this_hour:
        begin = this_hour - MESSAGE_DAYS * DAY if first is None else min(first, this_hour)
        hours = message_hours(begin, this_hour) if begin < this_hour else {}
        for hour, count in hours.items():
            add("messages", hour, count)
        if first is None:
            since["messages"] = _iso(min(hours, default=this_hour))
        upto["messages"] = this_hour
        changed = True

    if isinstance(log, dict):
        cleared = sorted(at for e in log.get("closed") or [] if (at := _ts(e.get("cleared"))) is not None and at <= now)
        last = upto.get("solved")
        if last is None:
            begin = max(_ts(log.get("since")) or 0, now - KEEP_DAYS * DAY)
            if len(cleared) >= MAX_CLOSED:
                begin = max(begin, cleared[0])
            since["solved"] = _iso(begin)
            upto["solved"] = int(max([begin, *cleared]))
            changed = True
            last = begin - 1
        elif last > now:
            last = upto["solved"] = int(now)
            changed = True
        for at in cleared:
            if at > last:
                add("solved", at, 1)
                upto["solved"] = max(upto["solved"], int(at))
                changed = True

    if not changed:
        return None
    if len(months) > MAX_MONTHS:
        kept = sorted(months)[-MAX_MONTHS:]
        totals["months"] = {month: months[month] for month in kept}
        year, month = map(int, kept[0].split("-"))
        oldest = datetime(year, month, 1, tzinfo=tz).timestamp()
        for kind, stamp in since.items():
            if (_ts(stamp) or 0) < oldest:
                since[kind] = _iso(oldest)
    return totals


def total(raw: Any, kind: str, first: date, last: date, tz: tzinfo) -> dict | None:
    """{"count", "since"} of the whole months from `first` to `last`, None when none of it was counted.

    "since" is the day the counting started when that is after the first day, else None."""
    totals = clean(raw)
    start = _ts(totals["since"].get(kind))
    if start is None:
        return None
    since = datetime.fromtimestamp(start, tz=tz).date()
    if since > last:
        return None
    low, high = f"{first:%Y-%m}", f"{last:%Y-%m}"
    return {
        "count": sum(row[kind] for month, row in totals["months"].items() if low <= month <= high),
        "since": since.isoformat() if since > first + timedelta(days=1) else None,
    }
