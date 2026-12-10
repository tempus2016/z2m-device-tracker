"""Typical battery life per device model and battery type, from the battery lives already recorded.

A device with a new battery, or with too little history, has no estimate of its own. Devices of the
same model running on the same battery type give one straight away: the median of their completed
battery lives, counted from this device's last battery change. The device's own estimate always wins
once it has one (enough readings since the change, showing a clear drop: see Metrics._battery_estimate).
"""

from __future__ import annotations

import statistics
from datetime import date, timedelta
from typing import Any

# Completed battery lives a model needs before its typical life is used.
MODEL_MIN_LIVES = 3
# A shorter "life" is a battery swapped back out (a bad cell, a test), not one that ran down.
MIN_LIFE_DAYS = 14


def model_key(vendor: str, model: str, btype: str) -> tuple[str, str, str] | None:
    """The key a device is grouped by. None without a model or a battery type."""
    if not model or not btype:
        return None
    return (vendor or "").casefold(), model.casefold(), btype.casefold()


def lives(changes: list[date]) -> list[int]:
    """Days between one battery change and the next. The battery in now hasn't run out, so it isn't one."""
    out = []
    for start, end in zip(changes, changes[1:], strict=False):
        days = (end - start).days
        if days >= MIN_LIFE_DAYS:
            out.append(days)
    return out


def typical_life(days: list[int], devices: int) -> dict[str, Any] | None:
    """Median life and its spread (lower to upper quartile). None with fewer than MODEL_MIN_LIVES lives."""
    if len(days) < MODEL_MIN_LIVES:
        return None
    ordered = sorted(days)
    low, _, high = statistics.quantiles(ordered, n=4, method="inclusive")
    return {
        "days": round(statistics.median(ordered)),
        "low_days": round(low),
        "high_days": round(high),
        "lives": len(ordered),
        "devices": devices,
    }


def model_table(entries: list[tuple[tuple[str, str, str] | None, str, list[date]]]) -> dict[tuple, dict]:
    """Typical life per model key, from (key, device id, battery change days) per device."""
    groups: dict[tuple, dict] = {}
    for key, ident, changes in entries:
        if key is None:
            continue
        found = lives(changes)
        if not found:
            continue
        group = groups.setdefault(key, {"days": [], "devices": set()})
        group["days"].extend(found)
        group["devices"].add(ident)
    table = {}
    for key, group in groups.items():
        typical = typical_life(group["days"], len(group["devices"]))
        if typical:
            table[key] = typical
    return table


def model_estimate(
    typical: dict[str, Any] | None, start: date | None, today: date, start_known: bool
) -> dict[str, Any] | None:
    """The due date and the days left (`days_left`) from a model's typical life, counted from `start`.

    `start_known` is False when the start is only when Shepherd first saw the device: the battery may
    be older than that, so once the typical life has passed there is nothing to say.
    """
    if typical is None or start is None:
        return None
    due = start + timedelta(days=typical["days"])
    days = (due - today).days
    if days < 0 and not start_known:
        return None
    return {"due": due.isoformat(), "days_left": max(0, days)}


def with_model_estimate(summary: dict, model: dict[str, Any] | None) -> dict:
    """The metrics summary with its estimate's source: "device" when it has its own estimate,
    "model" when only the model gives one (filled in), unchanged otherwise."""
    if summary.get("battery_estimate_days") is not None:
        return {**summary, "battery_est_source": "device"}
    if model is None:
        return summary
    return {
        **summary,
        "battery_estimate_days": float(model["days_left"]),
        "battery_est_source": "model",
        "battery_model": model,
    }
