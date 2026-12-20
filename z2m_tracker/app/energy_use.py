"""Measured electricity use: what a metering plug says it used, turned into kWh a year.

A metering device reports "energy", a running total in kWh. The app keeps the last total of each day
(metrics.json, per device "kwh": [[day, total, at], ...], at most KEEP_DAYS rows) and works out the yearly
use from the last WINDOW_DAYS days. A total that drops means the counter was reset: the use across that
drop is unknown, so that stretch is left out and counting starts again after it.
"""

from __future__ import annotations

import math
from typing import Any

DAY = 86400
KEEP_DAYS = 40
WINDOW_DAYS = 30
MIN_DAYS = 3  # measured time needed before a yearly figure is shown
YEAR_DAYS = 365
MAX_KWH = 10_000_000.0
MAX_PRICE = 100.0


def _number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def believable(value: Any) -> bool:
    """A real energy total: a finite number from 0 to MAX_KWH."""
    return _number(value) and 0 <= value <= MAX_KWH


def clean(rows: Any) -> list[list[float]]:
    """Stored rows from a file or a backup, oldest first: only well-formed [day, total, at] rows."""
    if not isinstance(rows, list):
        return []
    good = [
        [r[0], float(r[1]), r[2]]
        for r in rows
        if isinstance(r, list) and len(r) == 3 and _number(r[0]) and believable(r[1]) and _number(r[2])
    ]
    return sorted(good, key=lambda r: r[2])


def add(rows: list, total: Any, now: float) -> bool:
    """File a reading: one row per UTC day holding that day's last total. True when the rows changed."""
    if not believable(total) or not _number(now):
        return False
    day = int(now // DAY * DAY)
    row = [day, round(float(total), 3), int(now)]
    if rows and isinstance(rows[-1], list) and rows[-1] and rows[-1][0] == day:
        rows[-1] = row
    else:
        rows.append(row)
        cutoff = day - KEEP_DAYS * DAY
        while rows and isinstance(rows[0], list) and rows[0] and _number(rows[0][0]) and rows[0][0] < cutoff:
            rows.pop(0)
    return True


def measured(rows: Any, now: float) -> dict[str, Any]:
    """{"kwh_year", "days", "kwh"} from the last WINDOW_DAYS days. "kwh_year" is None until MIN_DAYS of
    measured time; "days" is that time in whole days and "kwh" what was used in it."""
    window = [r for r in clean(rows) if now - WINDOW_DAYS * DAY <= r[2] <= now]
    used = 0.0
    seconds = 0.0
    for before, after in zip(window, window[1:], strict=False):
        if after[1] < before[1]:
            continue  # the counter was reset somewhere in here
        used += after[1] - before[1]
        seconds += after[2] - before[2]
    enough = seconds >= MIN_DAYS * DAY
    return {
        "kwh_year": round(used / seconds * YEAR_DAYS * DAY, 1) if enough else None,
        "days": int(seconds // DAY),
        "kwh": round(used, 3),
    }


def clean_price(value: Any) -> float:
    """The price of one kWh from a setting: a number from 0 to MAX_PRICE (0 = not set). Raises ValueError."""
    if not _number(value) or not 0 <= value <= MAX_PRICE:
        raise ValueError(f"must be a number from 0 to {MAX_PRICE:g}")
    return round(float(value), 4)


def table(items: list[dict], price: Any, now: float) -> dict[str, Any]:
    """The electricity part of running costs.

    Each item: {"ieee", "name", "rows" (stored energy rows, empty without a meter), "mains" (bool)}.
    "rows" lists devices with a measured figure, biggest first; "waiting" the metered ones still short of
    MIN_DAYS; "no_meter" counts mains devices that report no energy (they get no figure at all).
    """
    try:
        price = clean_price(price)
    except ValueError:
        price = 0.0
    rows = []
    waiting = []
    no_meter = 0
    for item in items:
        if not clean(item.get("rows")):
            no_meter += 1 if item.get("mains") else 0
            continue
        found = measured(item["rows"], now)
        entry = {"ieee": item.get("ieee"), "name": item.get("name") or "", "days": found["days"]}
        if found["kwh_year"] is None:
            waiting.append(entry)
            continue
        entry["kwh_year"] = found["kwh_year"]
        entry["cost_year"] = round(found["kwh_year"] * price, 2) if price else None
        rows.append(entry)
    rows.sort(key=lambda r: (-r["kwh_year"], r["name"].casefold()))
    waiting.sort(key=lambda r: (-r["days"], r["name"].casefold()))
    total = round(sum(r["kwh_year"] for r in rows), 1)
    return {
        "price": price,
        "min_days": MIN_DAYS,
        "rows": rows,
        "waiting": waiting,
        "no_meter": no_meter,
        "kwh_year": total,
        "cost_year": round(total * price, 2) if price and rows else None,
    }
