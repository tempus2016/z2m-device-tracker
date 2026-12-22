"""Sensors that disagree: two devices in the same area whose temperature (or humidity) readings sit a
steady distance apart.

A draught, sunlight or a radiator moves the gap between two sensors around through the day. A gap
that holds the same size for a week or more is an offset in one of the sensors, and a calibration
value corrects it.

History: per device and reading, one row an hour for the last 14 days, [hour_ts, sum, count], kept in
the metrics file under "clim" (see Metrics.add_climate). Files from before this check have no "clim"
and simply start empty.
"""

from __future__ import annotations

import math
from statistics import fmean, pstdev
from typing import Any

from series_check import plain

KEEP_HOURS = 14 * 24
WINDOW_DAYS = 14
# The gap has to be seen across at least this many days, in at least this many hours both reported in,
# the last of them no older than FRESH_HOURS.
MIN_DAYS = 7
MIN_PAIRS = 72
FRESH_HOURS = 48
# reading -> (smallest mean gap worth a row, largest standard deviation that still counts as steady,
#             unit, the Zigbee2MQTT device option that corrects it)
READINGS: dict[str, tuple[float, float, str, str]] = {
    "temperature": (1.0, 0.4, "°C", "temperature_calibration"),
    "humidity": (5.0, 2.0, "%", "humidity_calibration"),
}
# Payload keys read for each reading, first one present wins (a thermostat sends local_temperature).
PAYLOAD_KEYS: dict[str, tuple[str, ...]] = {
    "temperature": ("temperature", "local_temperature"),
    "humidity": ("humidity",),
}
# Calibration values a device accepts are small; a sum beyond this is refused instead of sent.
MAX_CALIBRATION = {"temperature": 10.0, "humidity": 30.0}


def _finite(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def reading_of(payload: dict, reading: str) -> float | None:
    """The value of a reading in one payload, or None."""
    for key in PAYLOAD_KEYS.get(reading, ()):
        if _finite(payload.get(key)):
            return float(payload[key])
    return None


def add(rows: list, value: float, now: float) -> None:
    """Add one reading to a device's hourly rows, dropping rows older than KEEP_HOURS."""
    hour = int(now // 3600 * 3600)
    last = rows[-1] if rows else None
    if isinstance(last, list) and len(last) == 3 and last[0] == hour and _finite(last[1]) and _finite(last[2]):
        last[1] = round(last[1] + value, 3)
        last[2] += 1
        return
    rows.append([hour, round(float(value), 3), 1])
    cutoff = hour - KEEP_HOURS * 3600
    while rows and not (isinstance(rows[0], list) and rows[0] and _finite(rows[0][0]) and rows[0][0] >= cutoff):
        rows.pop(0)


def hourly(rows: Any, now: float) -> dict[int, float]:
    """{hour_ts: mean} for the rows inside the window. Tolerates anything a hand-edited file holds."""
    out: dict[int, float] = {}
    if not isinstance(rows, list):
        return out
    cutoff = now - WINDOW_DAYS * 86400
    # Rows the app wrote itself need no check one by one.
    checked = plain(rows, 3, exact=True)
    for row in rows:
        if not checked and (not isinstance(row, list) or len(row) != 3 or not all(_finite(v) for v in row)):
            continue
        hour, total, count = row
        if count <= 0 or hour < cutoff or hour > now:
            continue
        out[int(hour)] = total / count
    return out


def _shared(a: dict[int, float], b: dict[int, float], now: float) -> tuple[list[int], float] | None:
    """The hours both series hold, oldest first, and the days they span; None without enough of them."""
    shared = sorted(a.keys() & b.keys())
    if len(shared) < MIN_PAIRS or now - shared[-1] > FRESH_HOURS * 3600:
        return None
    days = (shared[-1] - shared[0]) / 86400
    if days < MIN_DAYS:
        return None
    return shared, days


def gap(a_rows: Any, b_rows: Any, now: float) -> dict | None:
    """How far a reads above b over the hours both reported in:
    {"mean", "spread", "pairs", "days"}, or None without enough shared history."""
    a, b = hourly(a_rows, now), hourly(b_rows, now)
    both = _shared(a, b, now)
    if both is None:
        return None
    shared, days = both
    gaps = [a[hour] - b[hour] for hour in shared]
    return {"mean": fmean(gaps), "spread": pstdev(gaps), "pairs": len(shared), "days": min(WINDOW_DAYS, round(days))}


def pair_key(reading: str, a: str, b: str) -> str:
    """The issue key of a pair: the same whichever of the two reads higher."""
    first, second = sorted((a, b))
    return f"sensor_disagree:{reading}:{first}|{second}"


def find(sensors: list[dict], now: float, skip: set[str] | frozenset[str] = frozenset()) -> list[dict]:
    """Pairs with a steady gap. sensors: [{"ieee", "area", "clim": {reading: rows}}].

    One row per pair, largest gap first, and no device in two rows for the same reading: with three
    sensors where one is off, that one is reported once, not against each of the others.
    Each result: {"key", "reading", "high", "low", "gap", "spread", "days", "pairs", "unit"}."""
    by_area: dict[str, list[dict]] = {}
    for sensor in sensors:
        area = sensor.get("area")
        if isinstance(area, str) and area.strip() and isinstance(sensor.get("clim"), dict):
            by_area.setdefault(area.strip().lower(), []).append(sensor)
    found = []
    for members in by_area.values():
        members.sort(key=lambda s: s["ieee"])
        for reading, (min_gap, max_spread, unit, _option) in READINGS.items():
            having = [s for s in members if s["clim"].get(reading)]
            # Each sensor's hours are worked out once, not once for every other sensor in the area.
            if len(having) < 2:
                continue
            series = [hourly(s["clim"][reading], now) for s in having]
            candidates = []
            for index, a in enumerate(having):
                a_hours = series[index]
                for other, b in enumerate(having[index + 1 :], index + 1):
                    key = pair_key(reading, a["ieee"], b["ieee"])
                    if key in skip:
                        continue
                    b_hours = series[other]
                    both = _shared(a_hours, b_hours, now)
                    if both is None:
                        continue
                    shared, days = both
                    gaps = [a_hours[hour] - b_hours[hour] for hour in shared]
                    mean = fmean(gaps)
                    # The size is the cheap half of the test: the spread is only worked out for a gap
                    # big enough to report.
                    size = round(abs(mean), 1)
                    if size < min_gap:
                        continue
                    spread = pstdev(gaps)
                    if spread >= max_spread:
                        continue
                    result = {
                        "mean": mean,
                        "spread": spread,
                        "pairs": len(shared),
                        "days": min(WINDOW_DAYS, round(days)),
                    }
                    high, low = (a, b) if result["mean"] > 0 else (b, a)
                    candidates.append(
                        {
                            "key": key,
                            "reading": reading,
                            "high": high["ieee"],
                            "low": low["ieee"],
                            "gap": size,
                            "spread": round(result["spread"], 2),
                            "days": result["days"],
                            "pairs": result["pairs"],
                            "unit": unit,
                        }
                    )
            candidates.sort(key=lambda c: (-c["gap"], c["key"]))
            used: set[str] = set()
            for candidate in candidates:
                if candidate["high"] in used or candidate["low"] in used:
                    continue
                used.update((candidate["high"], candidate["low"]))
                found.append(candidate)
    found.sort(key=lambda c: (-c["gap"], c["key"]))
    return found


def option_of(reading: str) -> str | None:
    """The Zigbee2MQTT device option that corrects a reading."""
    spec = READINGS.get(reading)
    return spec[3] if spec else None


def new_calibration(current: Any, change: float, reading: str) -> float | None:
    """The calibration to send: the change added to what is already set. None when the sum is beyond
    what a device takes."""
    base = float(current) if _finite(current) else 0.0
    total = round(base + change, 1)
    if abs(total) > MAX_CALIBRATION.get(reading, 10.0):
        return None
    return total


def signed(value: float) -> str:
    """-1.4 as "−1.4" and 1.4 as "+1.4", for button and event text."""
    return f"{'−' if value < 0 else '+'}{abs(value):.1f}"
