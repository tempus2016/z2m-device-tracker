"""The device page's Reports tab: a week of hours, how many messages came in each, and what changed.

Pure functions, no clock and no I/O. compare() says which readings a message changed; Metrics counts
them per hour in the "chg" series, next to the hourly message counts in "msg". build() lays both out
as the last 7 local days of 24 local hours.

The levels compare an hour with the device's own usual hour, the median of its hours with messages:
  0  no messages       1  under half        2  from half up to 1.5 times
  3  from 1.5 up to 4 times                 4  4 times or more
"""

from __future__ import annotations

from datetime import datetime, tzinfo
from statistics import median
from typing import Any

from device_strip import DAYS, day_starts

HOUR = 3600
# Values that differ in nearly every message, so they say nothing about what the device sent. The page's
# Messages tab leaves out the same ones when it highlights changes: keep MSG_NOISE in www/js/device.js in
# step. "update" is Zigbee2MQTT's firmware state, not a reading.
NOISE = frozenset({"linkquality", "last_seen", "elapsed", "update"})
MAX_KNOWN = 200  # readings remembered per device; further new ones are ignored
LESS, MORE, FAR_MORE = 0.5, 1.5, 4.0

# The logbook kinds that can explain a flood or a silence.
EVENT_KINDS = frozenset(
    {
        "offline",
        "online",
        "joined",
        "left",
        "rejoined",
        "re-paired",
        "moved",
        "firmware updated",
        "reporting changed",
        "payload changed",
    }
)


def compare(known: dict | None, payload: dict) -> tuple[dict, list[str] | None]:
    """The last known values with this payload merged in, and the readings it changed.

    None instead of a list when there was nothing to compare with. A reading the payload leaves out is
    not a change, and one the device never sent before is. A non-empty action always is: two equal
    button presses are two real events."""
    values = {} if known is None else known
    first = not values
    changed = []
    for key, value in payload.items():
        if key in NOISE:
            continue
        if key not in values:
            if len(values) >= MAX_KNOWN:
                continue
            changed.append(key)
        elif values[key] != value or (key == "action" and value):
            changed.append(key)
        values[key] = value
    if known is None or (first and changed):
        return values, None
    return values, changed


def _count(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and 0 <= value < float("inf")


def change_row(row: Any) -> bool:
    """A usable [hour, compared, same, {reading: times}] row. The counts inside are checked by change_counts."""
    return isinstance(row, list) and len(row) == 4 and all(map(_count, row[:3])) and isinstance(row[3], dict)


def change_counts(counts: dict) -> dict[str, int]:
    return {key: int(n) for key, n in counts.items() if _count(n) and n}


def slot(ts: float, tz: tzinfo) -> tuple[str, int]:
    """The local date and hour of the stored hour `ts` falls in.

    Stored hours are whole UTC hours. Where local time is 30 or 45 minutes off, such an hour runs from
    half past to half past, and it belongs to the local hour it starts in."""
    local = datetime.fromtimestamp(ts // HOUR * HOUR, tz)
    return local.date().isoformat(), local.hour


def _level(n: int, usual: float | None) -> int:
    if not n or not usual:
        return 0
    ratio = n / usual
    return 1 if ratio < LESS else 2 if ratio < MORE else 3 if ratio < FAR_MORE else 4


def build(msg_rows: Any, chg_rows: Any, now: float, tz: tzinfo) -> dict[str, Any]:
    """{"usual", "minute", "days": [{"date", "hours": [24 entries]}, ...]}, oldest day first.

    msg_rows: [[hour, messages], ...]. chg_rows: [[hour, compared, same, {reading: times}], ...].
    An entry is None where there is nothing to say: an hour still to come, one before the device's first
    stored message, or one a clock change skipped. Else {"n", "level"}, with "now" on the hour that is
    still running and "compared", "same" and "keys" [[reading, times], ...] where changes were recorded.
    minute: how far past the local hour a stored hour starts (0 in most places)."""
    counts: dict[int, int] = {}
    for row in msg_rows if isinstance(msg_rows, list) else []:
        if isinstance(row, (list, tuple)) and len(row) >= 2 and _count(row[0]) and _count(row[1]):
            hour = int(row[0] // HOUR * HOUR)
            counts[hour] = counts.get(hour, 0) + int(row[1])
    # A clock set back can leave two rows for one hour: like the counts, they are added together.
    changes: dict[int, list] = {}
    for row in chg_rows if isinstance(chg_rows, list) else []:
        if change_row(row):
            changes.setdefault(int(row[0] // HOUR * HOUR), []).append(row)

    dates, edges = day_starts(now, tz, DAYS)
    days: dict[str, list] = {d.isoformat(): [None] * 24 for d in dates}
    current = int(now // HOUR * HOUR)
    # Every stored hour in the window, so a skipped local hour is never visited and a repeated one is twice.
    start = max(int(-(-edges[0] // HOUR) * HOUR), min(counts, default=current + HOUR))
    for hour in range(start, current + HOUR, HOUR):
        date, at = slot(hour, tz)
        entry = days[date][at]
        if entry is None:
            entry = days[date][at] = {"n": 0, "level": 0}
        entry["n"] += counts.get(hour, 0)
        if hour == current:
            entry["now"] = True
        for row in changes.get(hour, ()):
            entry["compared"] = entry.get("compared", 0) + row[1]
            entry["same"] = entry.get("same", 0) + row[2]
            keys = entry.setdefault("keys", {})
            for key, n in change_counts(row[3]).items():
                keys[key] = keys.get(key, 0) + n

    entries = [entry for hours in days.values() for entry in hours if entry]
    usual = median([e["n"] for e in entries if e["n"]] or [0]) or None
    for entry in entries:
        entry["level"] = _level(entry["n"], usual)
        if "keys" in entry:
            entry["keys"] = [[key, n] for key, n in sorted(entry["keys"].items(), key=lambda kv: (-kv[1], kv[0]))]
    return {
        "usual": usual,
        "minute": datetime.fromtimestamp(current, tz).minute,
        "days": [{"date": date, "hours": hours} for date, hours in days.items()],
    }
