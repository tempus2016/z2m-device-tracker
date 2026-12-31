"""Odd behaviour: a device that stopped acting like itself.

Each device is compared with its own normal, learned from series the Metrics store already keeps
(nothing extra is stored):

  messages  hourly message counts ("msg", 14 days). Usual is the median day before the change.
            Odd when every one of the last RATE_HOURS full hours is RATE_FACTOR times the usual
            or more, and the rate also beats the busiest stretch the device had before.
  battery   daily battery readings ("bat"). Usual is the fall over up to BATTERY_BASE_DAYS before
            the last BATTERY_RECENT_DAYS. Odd when the recent fall is BATTERY_FACTOR times faster.
            Whole days only: today's level still moves up and down, and would open and close it all day.
  signal    hourly link quality averages ("lqi", 14 days). Odd when it stepped down by LQI_DROP
            of its usual and every reading has stayed down for LQI_HOLD_HOURS or longer.

Nothing is said before a device has BASELINE_DAYS of history from before the change. A change that
lasts becomes the new normal: once less than BASELINE_DAYS of the old behaviour is left in the
14 days kept, the message and signal findings stop on their own.

All functions are pure: they take the stored points and a clock and return a dict or None.
"""

from __future__ import annotations

import math
from operator import itemgetter
from statistics import median
from typing import Any

from series_check import plain

HOUR = 3600
DAY = 86400

# History looked at, and how much of it must come from before the change.
WINDOW_DAYS = 14
BASELINE_DAYS = 7

# Messages.
RATE_HOURS = 6  # full hours that must all be high: sustained, not a burst
RATE_FACTOR = 4  # times the usual hourly rate
RATE_MIN_PER_HOUR = 30  # slower than this is never odd, whatever the factor
RATE_USUAL_FLOOR = 1.0  # a usual rate under 1 an hour counts as 1, so the factor stays readable
RATE_PEAK_MARGIN = 1.5  # ...and this many times the busiest RATE_HOURS stretch it had before

# Battery.
BATTERY_RECENT_DAYS = 7
BATTERY_BASE_DAYS = 60
BATTERY_FACTOR = 4  # times the usual fall per day
BATTERY_MIN_DROP = 3  # % fallen in the recent days; less is rounding
BATTERY_MIN_RECENT = 3  # readings in the recent days
BATTERY_MIN_BASE = 5  # readings in the baseline
BATTERY_USUAL_FLOOR = 0.05  # % a day: a battery that showed no fall at all counts as this
BATTERY_CHANGED = 25  # a rise this big is a new battery: the baseline starts after it

# Link quality.
LQI_HOLD_HOURS = 24  # the drop must have held this long
LQI_DROP = 0.3  # share of the usual value lost
LQI_MIN_DROP = 20  # ...and at least this many points
LQI_MIN_RUN = 6  # hourly readings since the drop
LQI_MIN_BASE = 24  # hourly readings before it
LQI_LOW_SHARE = 0.1  # the readings since the drop must all sit below this share of the old ones

_FIRST = itemgetter(0)


def _finite(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _rows(points: Any, width: int) -> list[list[float]]:
    """The well-formed rows of a stored series, oldest first (a restored backup can hold anything)."""
    if plain(points, width):
        # What the app wrote itself: nothing to leave out.
        rows = [p[:width] for p in points]
    else:
        rows = [
            list(p[:width])
            for p in (points if isinstance(points, list) else [])
            if isinstance(p, (list, tuple)) and len(p) >= width and all(_finite(x) for x in p[:width])
        ]
    return sorted(rows, key=_FIRST)


def message_rate(points: Any, now: float) -> dict | None:
    """A message rate far above the device's own usual. points: [[hour_ts, count], ...]."""
    counts = {int(hour): n for hour, n in _rows(points, 2)}
    if not counts:
        return None
    hour_now = int(now // HOUR * HOUR)
    oldest = max(min(counts), hour_now - WINDOW_DAYS * DAY)
    recent_start = hour_now - RATE_HOURS * HOUR

    def usual_before(end: int) -> float | None:
        """Messages an hour on the median day of the full days before `end`."""
        days = []
        start = end - DAY
        while start >= oldest:
            days.append(sum(counts.get(hour, 0) for hour in range(start, start + DAY, HOUR)))
            start -= DAY
        return median(days) / 24 if len(days) >= BASELINE_DAYS else None

    def high(usual: float) -> float:
        return max(RATE_FACTOR * max(usual, RATE_USUAL_FLOOR), RATE_MIN_PER_HOUR)

    recent = [counts.get(hour, 0) for hour in range(recent_start, hour_now, HOUR)]
    if min(recent) < RATE_MIN_PER_HOUR:
        return None
    first = usual_before(recent_start)
    if first is None:
        return None
    limit = high(first)
    if min(recent) < limit:
        return None
    # The change may be days old: walk back to where it began, so the usual comes from before it.
    since = recent_start
    while since - HOUR >= oldest and counts.get(since - HOUR, 0) >= limit:
        since -= HOUR
    usual = usual_before(since)
    if usual is None:
        return None
    rate = sum(recent) / RATE_HOURS
    if min(recent) < high(usual):
        return None
    before = [counts.get(hour, 0) for hour in range(oldest, since, HOUR)]
    window = sum(before[:RATE_HOURS])
    peak = window
    for index in range(RATE_HOURS, len(before)):
        window += before[index] - before[index - RATE_HOURS]
        peak = max(peak, window)
    if rate < RATE_PEAK_MARGIN * peak / RATE_HOURS:
        return None
    usual = max(usual, RATE_USUAL_FLOOR)
    return {
        "usual": round(usual, 1),
        "rate": round(rate, 1),
        "factor": round(rate / usual, 1),
        "seconds": int(now - since),
    }


def battery_fall(points: Any, now: float) -> dict | None:
    """A battery falling far faster than its own usual. points: [[day_ts, percent], ...]."""
    today = now // DAY * DAY
    rows = [row for row in _rows(points, 2) if row[0] < today]
    start = 0
    for index in range(1, len(rows)):
        if rows[index][1] - rows[index - 1][1] >= BATTERY_CHANGED:
            start = index
    rows = rows[start:]
    cutoff = now - BATTERY_RECENT_DAYS * DAY
    recent = [row for row in rows if row[0] >= cutoff]
    base = [row for row in rows if cutoff - BATTERY_BASE_DAYS * DAY <= row[0] < cutoff]
    if len(recent) < BATTERY_MIN_RECENT or len(base) < BATTERY_MIN_BASE:
        return None
    base_days = (base[-1][0] - base[0][0]) / DAY
    if base_days < BASELINE_DAYS:
        return None
    usual = max((base[0][1] - base[-1][1]) / base_days, BATTERY_USUAL_FLOOR)
    top = base[-1][1]
    days = (recent[-1][0] - base[-1][0]) / DAY
    dropped = top - recent[-1][1]
    # One low reading is a blip (a cold night): the last two must both be down.
    if days <= 0 or dropped < BATTERY_MIN_DROP or top - recent[-2][1] < BATTERY_MIN_DROP:
        return None
    rate = dropped / days
    if rate < BATTERY_FACTOR * usual:
        return None
    return {
        "usual_month": round(usual * 30, 1),
        "dropped": round(dropped, 1),
        "days": round(days),
        "factor": round(rate / usual, 1),
    }


def signal_step(points: Any, now: float) -> dict | None:
    """Link quality that dropped and stayed down. points: [[hour_ts, sum, count], ...]."""
    oldest = now - WINDOW_DAYS * DAY
    hours = [(hour, total / n) for hour, total, n in _rows(points, 3) if n > 0 and hour >= oldest]
    held = [value for hour, value in hours if hour < now - LQI_HOLD_HOURS * HOUR]
    if len(held) < LQI_MIN_BASE:
        return None
    # A first guess at the usual value; the median holds while the drop is under half the history.
    limit = median(held) * (1 - LQI_DROP)
    split = len(hours)
    while split > 0 and hours[split - 1][1] <= limit:
        split -= 1
    run = [value for _, value in hours[split:]]
    base = [value for _, value in hours[:split]]
    if len(run) < LQI_MIN_RUN or len(base) < LQI_MIN_BASE:
        return None
    since = hours[split][0]
    if now - since < LQI_HOLD_HOURS * HOUR or since - hours[0][0] < BASELINE_DAYS * DAY:
        return None
    usual = median(base)
    current = median(run)
    if usual - current < max(LQI_MIN_DROP, usual * LQI_DROP):
        return None
    # A step, not a device that was often this low before.
    low = sorted(base)[int(len(base) * LQI_LOW_SHARE)]
    if max(run) >= low:
        return None
    return {"usual": round(usual), "lqi": round(current), "seconds": int(now - since)}


def find(msg: Any, bat: Any, lqi: Any, now: float) -> dict[str, dict]:
    """Every odd measure of one device: {"messages": ..., "battery": ..., "signal": ...}, absent when normal.

    Pass bat=None for a device whose battery level can't be trusted.
    """
    out = {}
    for key, found in (
        ("messages", message_rate(msg, now)),
        ("battery", battery_fall(bat, now) if bat else None),
        ("signal", signal_step(lqi, now)),
    ):
        if found:
            out[key] = found
    return out
