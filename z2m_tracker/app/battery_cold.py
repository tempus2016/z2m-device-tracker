"""Cold-weather allowance for the battery estimate.

A battery gives less of its capacity in the cold, a lithium coin cell most of all, so a device in a
shed or outdoors runs low sooner in winter than a straight line through its readings says. When the
device's own temperature has averaged under APPLY_BELOW_C over the last MEAN_DAYS days, the days left
are multiplied by cold_factor().

The numbers here are conservative rules of thumb, not measurements: no cell was tested, and real
loss depends on the brand, the load and the age of the cell. They are meant to move a due date the
right way by a believable amount, nothing more.

History: per battery device, one row a day for the last KEEP_DAYS days, [day_ts, sum, count], kept in
the metrics file under "btemp" (see Metrics.add_battery_temp). Files from before it have no "btemp"
and simply start empty.
"""

from __future__ import annotations

import math
import re
from typing import Any

KEEP_DAYS = 30
# The mean is taken over this many days, and needs readings on at least MIN_DAYS of them.
MEAN_DAYS = 7
MIN_DAYS = 3
# The allowance is applied only when that mean is under this.
APPLY_BELOW_C = 10.0
# No loss at or above WARM_C, the full loss (the floor) at or below COLD_C, a straight line between.
WARM_C = 15.0
COLD_C = -10.0
# Share of the days left that remains at or below COLD_C.
FLOORS = {"coin": 0.6, "alkaline": 0.75}
# Payload keys read for the device's temperature, first one present wins. device_temperature is the
# chip's own sensor: coarse and a little warm, but it sits next to the battery.
PAYLOAD_KEYS = ("temperature", "local_temperature", "device_temperature")
# Readings outside this aren't a place a battery device lives.
BELIEVABLE_C = (-50.0, 70.0)

_COIN = re.compile(r"\b[CB]R\s?\d{4}\b", re.IGNORECASE)
_NO_LOSS = re.compile(
    r"lithium|li-?fes2|\bfr0?[36]\b|\bl9[12]\b|rechargeable|ni-?mh|ni-?cd|li-?ion|li-?po|lifepo|\b(18650|14500|16340)\b",
    re.IGNORECASE,
)


def _finite(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def kind_of(battery_type: Any) -> str | None:
    """Which curve a battery type follows: "coin", "alkaline", or None for no allowance.

    Lithium coin cells (CR2032, CR2450, CR2477, CR1632...) lose the most. Lithium AA/AAA (Li-FeS2) and
    rechargeables get none. Anything else, an unknown type included, follows the gentle alkaline curve.
    """
    text = str(battery_type or "")
    if _COIN.search(text):
        return "coin"
    if _NO_LOSS.search(text):
        return None
    return "alkaline"


def cold_factor(mean_temp_c: Any, battery_type: Any) -> float:
    """The multiplier on the days left: 1.0 at or above WARM_C, falling in a straight line to the
    battery type's floor at or below COLD_C."""
    kind = kind_of(battery_type)
    if kind is None or not _finite(mean_temp_c) or mean_temp_c >= WARM_C:
        return 1.0
    floor = FLOORS[kind]
    if mean_temp_c <= COLD_C:
        return floor
    return round(1.0 - (1.0 - floor) * (WARM_C - mean_temp_c) / (WARM_C - COLD_C), 4)


def reading_of(payload: dict) -> float | None:
    """The device's temperature in one payload, or None."""
    for key in PAYLOAD_KEYS:
        value = payload.get(key)
        if _finite(value) and BELIEVABLE_C[0] <= value <= BELIEVABLE_C[1]:
            return float(value)
    return None


def add(rows: list, value: float, now: float) -> None:
    """Add one reading to a device's daily rows, dropping rows older than KEEP_DAYS."""
    day = int(now // 86400 * 86400)
    last = rows[-1] if rows else None
    if isinstance(last, list) and len(last) == 3 and last[0] == day and _finite(last[1]) and _finite(last[2]):
        last[1] = round(last[1] + value, 3)
        last[2] += 1
        return
    rows.append([day, round(float(value), 3), 1])
    cutoff = day - KEEP_DAYS * 86400
    while rows and not (isinstance(rows[0], list) and rows[0] and _finite(rows[0][0]) and rows[0][0] >= cutoff):
        rows.pop(0)


def mean_temp(rows: Any, now: float) -> float | None:
    """The mean of the daily means over the last MEAN_DAYS days, or None with readings on fewer than
    MIN_DAYS of them. Tolerates anything a hand-edited file holds."""
    if not isinstance(rows, list):
        return None
    cutoff = now - MEAN_DAYS * 86400
    days: dict[int, float] = {}
    for row in rows:
        if not isinstance(row, list) or len(row) != 3 or not all(_finite(v) for v in row):
            continue
        day, total, count = row
        if count <= 0 or day <= cutoff or day > now:
            continue
        days[int(day)] = total / count
    if len(days) < MIN_DAYS:
        return None
    return sum(days.values()) / len(days)


def allowance(days_left: Any, mean_temp_c: float | None, battery_type: Any) -> dict[str, Any] | None:
    """The estimate with the cold allowed for, or None when nothing changes (warm, no temperature,
    a battery type with no allowance, or nothing left to shorten).

    {"days": adjusted days left, "days_without": the estimate before, "temp": the mean used,
     "factor", "kind": "coin" or "alkaline"}
    """
    if not _finite(days_left) or days_left <= 0 or mean_temp_c is None or mean_temp_c >= APPLY_BELOW_C:
        return None
    factor = cold_factor(mean_temp_c, battery_type)
    if factor >= 1.0:
        return None
    return {
        "days": round(days_left * factor, 1),
        "days_without": days_left,
        "temp": round(mean_temp_c, 1),
        "factor": factor,
        "kind": kind_of(battery_type),
    }
