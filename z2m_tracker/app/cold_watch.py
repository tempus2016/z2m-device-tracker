"""Freezer and fridge watch: is a sensor the user put in a freezer or fridge warmer than it should be?
Pure functions over the hourly temperature rows Shepherd already keeps (metrics.py, "clim").

What the history can and can't say
----------------------------------
There is one average an hour for 14 days. That is enough for "warmer than normal for hours" and "creeping up
over days". It is not enough to see a compressor switch on and off, which takes minutes, so nothing here claims
to know the length of a cooling cycle.

The mark (record "cold_watch")
------------------------------
{"kind": "freezer" | "fridge", "limit": °C or None}. None is the kind's own limit. Only the user sets it;
suggest() can only point out that a sensor reads like one.

States, worst first
-------------------
silent    no temperature for SILENT_HOURS: nobody is watching, which is not the same as fine
limit     every hour above the limit for LIMIT_HOURS. Works from the first day
warm      every hour well above its own normal for WARM_HOURS
creep     the typical temperature of the last days is above that of the days before, which was above the first
learning  under the limit, and too little history to know its normal
ok        under the limit and close to its normal

A defrost or a door held open warms one or two hourly averages, so both waiting times are longer than that.
The normal is a median, which a fault of a few days can't move. A thermostat turned to a warmer setting for good
becomes the new normal after about a week.
"""

from __future__ import annotations

import math
from statistics import median, median_low
from typing import Any, NamedTuple

from sensor_disagree import hourly

HOUR = 3600
DAY = 86400


class Kind(NamedTuple):
    limit: float  # °C, until the user sets another
    limits: tuple[float, float]  # what the user may set
    coldest: float  # colder hours were not spent in one of these
    warm: float  # °C above normal that counts as warm
    creep: float  # °C of rise over the days that counts as creeping


KINDS = {
    "freezer": Kind(limit=-12.0, limits=(-30.0, 0.0), coldest=-60.0, warm=3.0, creep=2.0),
    "fridge": Kind(limit=8.0, limits=(0.0, 15.0), coldest=-5.0, warm=2.0, creep=1.5),
}
SILENT_HOURS = 6
LIMIT_HOURS = 2
WARM_HOURS = 4
# The normal: hours from before the last day, on this many different days.
NORMAL_DAYS = 5
NORMAL_HOURS = 60
# A restless appliance needs a bigger step: this many times as far above normal as its warmest quarter starts.
RESTLESS = 2
# Creep: (from, to) days ago, oldest first, and the hours and days each part needs.
CREEP_PARTS = ((14, 9), (9, 3), (3, 0))
CREEP_HOURS = 24
CREEP_DAYS = 2
# Each step has to carry this share of the rise, or it is one jump (a thermostat, a moved sensor), not a creep.
CREEP_SHARE = 0.25
# A suggestion looks at the last two days, and needs this many hours of them.
SUGGEST_DAYS = 2
SUGGEST_HOURS = 24


def _finite(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def clean(raw: Any) -> dict[str, Any] | None:
    """The mark from saved data or a settings file; None when there is none or it makes no sense."""
    if not isinstance(raw, dict) or not isinstance(raw.get("kind"), str) or raw["kind"] not in KINDS:
        return None
    limit = raw.get("limit")
    low, high = KINDS[raw["kind"]].limits
    good = _finite(limit) and low <= limit <= high
    return {"kind": raw["kind"], "limit": round(float(limit), 1) if good else None}


def check(kind: Any, limit: Any) -> tuple[dict[str, Any] | None, str | None]:
    """(mark, error) for what the page sends. No kind: no mark."""
    if kind in (None, ""):
        return None, None
    if not isinstance(kind, str) or kind not in KINDS:
        return None, "Pick freezer or fridge"
    if limit is not None:
        low, high = KINDS[kind].limits
        if not _finite(limit) or not low <= limit <= high:
            return None, f"The limit for a {kind} must be from {low:g} to {high:g} °C"
    return clean({"kind": kind, "limit": limit}), None


def _normal(hours: dict[int, float], limit: float, coldest: float, now: float) -> tuple[float | None, float, int]:
    """(normal, how far above it the warmest quarter starts, days seen). The last day is left out: it is what gets judged."""
    fit = {h: v for h, v in hours.items() if coldest <= v <= limit}
    days = len({h // DAY for h in fit})
    values = sorted(v for h, v in fit.items() if h < now - DAY)
    if len(values) < NORMAL_HOURS or len({h // DAY for h in fit if h < now - DAY}) < NORMAL_DAYS:
        return None, 0.0, days
    middle = median(values)
    return middle, values[len(values) * 3 // 4] - middle, days


def _warm_for(hours: dict[int, float], line: float, now: float) -> int:
    """How long every hour has been above the line, in seconds: a lower bound, as the first hour may have
    started below it. 0 when the last one wasn't."""
    first = later = None
    for hour in sorted(hours, reverse=True):
        # Nothing was heard for hours in between: what happened there isn't known.
        if hours[hour] <= line or (later is not None and later - hour > SILENT_HOURS * HOUR):
            break
        first = later = hour
    if first is None:
        return 0
    return max(0, int(min(now, max(hours) + HOUR) - first - HOUR))


def _creep(hours: dict[int, float], kind: Kind, limit: float, now: float) -> float | None:
    """The rise in °C, when the temperature climbed step by step over the last two weeks."""
    typical = []
    for start, end in CREEP_PARTS:
        part = {h: v for h, v in hours.items() if now - start * DAY <= h < now - end * DAY + 1}
        part = {h: v for h, v in part.items() if v >= kind.coldest}
        if len(part) < CREEP_HOURS or len({h // DAY for h in part}) < CREEP_DAYS:
            return None
        typical.append(median_low(part.values()))
    # A sensor that sat somewhere warm before it went in, or is warm now: the limit speaks for that.
    if max(typical) > limit:
        return None
    rise = typical[2] - typical[0]
    steps = (typical[1] - typical[0], typical[2] - typical[1])
    return rise if rise >= kind.creep and min(steps) >= CREEP_SHARE * rise else None


def assess(mark: dict[str, Any], rows: Any, now: float) -> dict[str, Any]:
    """{"kind", "limit", "own_limit", "state", "value" (average of the last hour heard), "last" (the end of that
    hour), "normal", "days", "need_days"}, plus "seconds" for limit and warm and "rise" for creep."""
    kind = KINDS[mark["kind"]]
    own = mark.get("limit")
    limit = kind.limit if own is None else own
    hours = hourly(rows, now)
    normal, spread, days = _normal(hours, limit, kind.coldest, now)
    out: dict[str, Any] = {
        "kind": mark["kind"],
        "limit": limit,
        "own_limit": own is not None,
        "state": "silent",
        "value": None,
        "last": None,
        "normal": None if normal is None else round(normal, 1),
        "days": min(days, NORMAL_DAYS),
        "need_days": NORMAL_DAYS,
    }
    if not hours:
        return out
    newest = max(hours)
    out["value"] = round(hours[newest], 1)
    out["last"] = int(min(now, newest + HOUR))
    if now - newest - HOUR >= SILENT_HOURS * HOUR:
        return out
    seconds = _warm_for(hours, limit, now)
    if seconds >= LIMIT_HOURS * HOUR:
        return {**out, "state": "limit", "seconds": seconds}
    if normal is not None:
        seconds = _warm_for(hours, normal + max(kind.warm, RESTLESS * spread), now)
        if seconds >= WARM_HOURS * HOUR:
            return {**out, "state": "warm", "seconds": seconds}
        rise = _creep(hours, kind, limit, now)
        if rise is not None:
            return {**out, "state": "creep", "rise": round(rise, 1)}
    return {**out, "state": "learning" if normal is None else "ok"}


def suggest(rows: Any, now: float) -> str | None:
    """The kind a sensor reads like: steadily cold for two days. A cold shed can look the same, so this is only
    ever shown as a question."""
    if not isinstance(rows, list) or len(rows) < SUGGEST_HOURS:
        return None
    # Nearly every sensor is in a warm room: its last hour settles it.
    try:
        if rows[-1][1] / rows[-1][2] > KINDS["fridge"].limit:
            return None
    except (TypeError, IndexError, ZeroDivisionError):
        return None
    values = sorted(v for h, v in hourly(rows[-SUGGEST_DAYS * 24 :], now).items() if h >= now - SUGGEST_DAYS * DAY)
    if len(values) < SUGGEST_HOURS:
        return None
    low, middle, high = values[len(values) // 10], median(values), values[-1 - len(values) // 10]
    if middle <= -14 and high <= -10 and high - low <= 8:
        return "freezer"
    if 1 <= middle <= 7 and low >= 0 and high <= 9 and high - low <= 4:
        return "fridge"
    return None


def degrees(value: float) -> str:
    """-12 °C (10 °F). Zigbee sends °C, and Shepherd doesn't know which one the home uses."""
    return f"{value:g} °C ({round(value * 1.8 + 32)} °F)"


def step(value: float) -> str:
    """The same for a difference."""
    return f"{value:g} °C ({round(value * 1.8, 1):g} °F)"
