"""Battery day: every battery worth changing in one go, so the next months need no ladder.

Pure functions over the page data (Tracker.snapshot_json, decoded): no I/O, no clock. The estimates and
the test for a low battery are the ones the page and the holiday check already use (holiday.battery).

You name the day you do it and how far ahead you want to be done. A battery is on the list when it is
low already or its estimate ends before then. Changing one early throws life away, so each row says how
much, and one with more than WAIT_SHARE of its whole life left on the day is listed apart ("wait") and
is in no total. The whole life is the time since its last change plus the estimate; without a recorded
change the level stands in for it, and without a level anything over WAIT_DAYS waits.

Rechargeable devices are charged, not changed: they are on the walk, never in the totals or "wait".
Batteries that can't be judged are listed with why. Devices in storage or off duty, and batteries changed
since their last reading (or in the last NEW_DAYS with nothing to judge them by yet), are only counted.
Nothing is stored: a battery ticked off drops out of the next plan by itself.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from datetime import date
from typing import Any

import holiday
from reporting_profiles import group_of
from storage import is_resting

# Months ahead to days: the choices on the page.
AHEAD = {1: 30, 3: 91, 6: 183}
MAX_DAYS = 366
WAIT_SHARE = 0.25
WAIT_DAYS = 60
NEW_DAYS = 30
# A battery changed with more than this left on its estimate didn't run out: its life says nothing about its brand.
EARLY_DAYS = 30


def when(day: Any, months: Any, today: date) -> tuple[tuple[int, int] | None, str | None]:
    """((days until the day, days to be done for after it), None), or (None, what is wrong)."""
    if isinstance(months, bool) or not isinstance(months, int) or months not in AHEAD:
        return None, "Choose 1, 3 or 6 months"
    try:
        if not isinstance(day, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day, re.ASCII):
            raise ValueError
        days = (date.fromisoformat(day) - today).days
    except ValueError:
        return None, "Enter a date"
    if days < 0:
        return None, "The date is in the past"
    if days > MAX_DAYS:
        return None, "The date is more than a year away"
    return (days, AHEAD[months]), None


def _age(info: dict, today: date) -> int | None:
    """Days since the battery went in, as far as anyone recorded it."""
    for value in (info.get("last_replaced"), info.get("installed")):
        try:
            return max(0, (today - date.fromisoformat(str(value or "")[:10])).days)
        except ValueError:
            continue
    return None


def _much_left(waste: float, left: float, age: int | None, level: float | None) -> bool:
    if waste <= 0:
        return False
    if age is not None:
        return waste / (age + left) > WAIT_SHARE
    if level is not None:
        return level / 100 * waste / left > WAIT_SHARE
    return waste > WAIT_DAYS


def build(page: dict, until: int, ahead: int, today: date, options: dict, fresh: Iterable[str] = ()) -> dict[str, Any]:
    """The plan for a day `until` days from now that should last `ahead` days (see when()).

    page: the decoded page data. fresh: devices whose battery was changed since their last reading."""
    fresh = set(fresh)
    end = until + ahead
    rows, wait, unknown = [], [], []
    counts = {"fine": 0, "new": 0, "resting": 0}
    for device in page["devices"]:
        info = device.get("battery_record")
        if not info or device.get("status") != "active" or device.get("frozen") or device.get("type") == "Coordinator":
            continue
        if is_resting(device):
            counts["resting"] += 1
            continue
        if device["ieee"] in fresh:
            counts["new"] += 1
            continue
        age = _age(info, today)
        reason, why = holiday.battery(device, options, until, end, False)
        gone = device.get("availability") == "offline" or any(
            issue["kind"] in ("offline", "silent") for issue in device.get("issues") or []
        )
        charge = bool(info.get("rechargeable"))
        row = {
            "ieee": device["ieee"],
            "area": device.get("area") or "",
            "type": info.get("type") or "",
            "quantity": int(info.get("quantity") or 1),
            "charge": charge,
            "safety": group_of(device.get("kind")) in holiday.SAFETY_GROUPS,
            "offline": gone,
        }
        if reason is None or reason["kind"] == "battery_close":
            if why is None and not gone:
                counts["fine"] += 1
            elif why is not None and not gone and age is not None and age <= NEW_DAYS:
                counts["new"] += 1
            else:
                unknown.append({**row, **(why or {"why": "offline"})})
            continue
        row.update(kind=reason["kind"], level=reason["level"], days=reason.get("days"), waste=0, early=False)
        if reason["kind"] == "battery_out":
            left = float(device["metrics"]["battery_estimate_days"])
            row["before"] = left < until
            row["early"] = not charge and left > EARLY_DAYS
            if not charge:
                waste = max(0.0, left - until)
                row["waste"] = round(waste)
                if _much_left(waste, left, age, holiday.number(device.get("battery"))):
                    wait.append(row)
                    continue
        rows.append(row)

    # A stable sort on top of the page's own device order: low ones first, then what ends soonest.
    def soonest(row: dict) -> float:
        return -1 if row["kind"] != "battery_out" else row["days"]

    areas: dict[str, list[dict]] = {}
    for row in sorted(rows, key=soonest):
        areas.setdefault(row["area"], []).append(row)
    wait.sort(key=lambda r: r["days"])
    unknown.sort(key=lambda r: (not r["safety"], not r["offline"], r["area"] == "", r["area"].casefold()))
    return {
        "areas": [
            {"area": area, "rows": areas[area]} for area in sorted(areas, key=lambda a: (a == "", a.casefold(), a))
        ],
        "types": _types(rows, page.get("battery_stock") or {}),
        "wait": wait,
        "unknown": unknown,
        "counts": {
            **counts,
            "change": sum(not r["charge"] for r in rows),
            "charge": sum(r["charge"] for r in rows),
        },
    }


def _types(rows: list[dict], stock: dict) -> list[dict]:
    """What to take on the walk: cells per battery type, the spares there are and what to buy. "" is no type set."""
    have = {str(name).casefold(): int(count) for name, count in stock.items()}
    out: dict[str, dict] = {}
    for row in rows:
        if row["charge"]:
            continue
        key = row["type"].casefold()
        item = out.setdefault(key, {"type": row["type"], "need": 0, "stock": have.get(key, 0) if key else 0})
        item["need"] += row["quantity"]
    for item in out.values():
        item["buy"] = max(0, item["need"] - item["stock"])
    return sorted(out.values(), key=lambda x: (x["type"] == "", x["type"].casefold()))
