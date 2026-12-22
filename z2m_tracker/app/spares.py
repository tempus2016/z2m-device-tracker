"""Spare devices: the models kept on the shelf, how many of each, and how many devices use each model.

Stored in history.json as data["device_spares"]: {"<vendor> <model>": count}. A row at 0 stays
until it is removed. Pure functions; the Tracker methods that change the list are in tracker_replace.py.
"""

from __future__ import annotations

import math
from typing import Any

from storage import is_resting

MAX_SPARE_MODEL = 80
MAX_SPARE_COUNT = 99
MAX_SPARE_ROWS = 100
# A model used by this many devices, with nothing on the shelf and one of them offline, gets a hint.
HINT_MIN_DEVICES = 5


def model_name(record: dict | None) -> str:
    """ "<vendor> <model>" as the models card shows it; "" for a device with no model."""
    record = record or {}
    model = record.get("model") or record.get("model_id")
    if not model:
        return ""
    vendor = record.get("vendor") or record.get("manufacturer") or ""
    return " ".join(f"{vendor} {model}".split())[:MAX_SPARE_MODEL]


def clean_model(value: Any) -> str | None:
    """A model name as typed: trimmed, 1 to MAX_SPARE_MODEL characters. None for anything else."""
    if not isinstance(value, str):
        return None
    name = " ".join(value.split())
    return name if 0 < len(name) <= MAX_SPARE_MODEL else None


def whole(value: Any) -> int | None:
    """A whole number given as a number or as text; None for anything else."""
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return int(number) if math.isfinite(number) and number == int(number) else None


def spare_key(spares: dict, model: str) -> str | None:
    """The stored spelling of a model, matched without regard to case. None when it isn't listed."""
    wanted = str(model or "").casefold()
    if not wanted:
        return None
    return next((key for key in spares if key.casefold() == wanted), None)


def clean_spares(raw: Any) -> dict[str, int]:
    """The stored list with anything invalid left out (a hand-edited file, an old backup)."""
    clean: dict[str, int] = {}
    if not isinstance(raw, dict):
        return clean
    for name, count in raw.items():
        model, value = clean_model(name), whole(count)
        if model is None or value is None or spare_key(clean, model) is not None:
            continue
        clean[model] = max(0, min(MAX_SPARE_COUNT, value))
        if len(clean) >= MAX_SPARE_ROWS:
            break
    return clean


def spare_rows(spares: dict, records: list[dict]) -> dict:
    """What the Spares card shows.

    `rows`: one per listed model (`model`, `count`, `used` = devices of that model, `offline` = how
    many of those are offline now, `listed` True), in the order they were added, then one per model
    that isn't listed but earns the hint (`listed` False, `count` 0). `hint` is True for a model
    used by HINT_MIN_DEVICES or more devices with nothing on the shelf and at least one offline.
    `models`: the other models in use, for the "Add a spare" list.
    """
    used: dict[str, dict] = {}
    for record in records:
        if record.get("status") != "active" or record.get("type") == "Coordinator":
            continue
        name = model_name(record)
        if not name:
            continue
        entry = used.setdefault(name.casefold(), {"model": name, "used": 0, "offline": 0})
        entry["used"] += 1
        if record.get("availability") == "offline" and not is_resting(record):
            entry["offline"] += 1

    def hint(count: int, entry: dict) -> bool:
        return count == 0 and entry["used"] >= HINT_MIN_DEVICES and entry["offline"] > 0

    rows = []
    listed = set()
    for model, count in spares.items():
        entry = used.get(model.casefold()) or {"used": 0, "offline": 0}
        listed.add(model.casefold())
        rows.append(
            {
                "model": model,
                "count": count,
                "used": entry["used"],
                "offline": entry["offline"],
                "listed": True,
                "hint": hint(count, entry),
            }
        )
    others = sorted((e for key, e in used.items() if key not in listed), key=lambda e: e["model"].casefold())
    rows += [{**e, "count": 0, "listed": False, "hint": True} for e in others if hint(0, e)]
    return {"rows": rows, "models": [e["model"] for e in others]}
