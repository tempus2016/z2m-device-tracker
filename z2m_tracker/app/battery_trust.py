"""Battery levels that can't be trusted, found from the history Shepherd already keeps.

Some models report 100 % for months and then fall straight to 0 %, or only ever report a few fixed
steps. A percentage slope says nothing useful for them. A device is flagged when:

- "cliff": over a battery life of at least 30 days the level sat at 95 % or more for at least 80 % of
  the readings, and the battery then died (the level fell straight to 10 % or less) or was replaced
  while the last reading was still 50 % or more; or
- "steps": the level has only ever taken 2 or 3 different values, at least 30 % apart, across at least
  60 days. One value alone (a fresh battery still at 100 %) is not flagged.

A model inherits the flag when at least 2 devices of that model show it. A flagged device's estimate
is how long its last battery lasted (else the average for its model), counted from the last change.
"""

from __future__ import annotations

import calendar
import math
from datetime import date
from typing import Any

from battery_model import lives, model_estimate

DAY = 86400
# "cliff": the top band, the share of readings in it, the shortest life looked at, the lowest level
# a battery may read just before it died or was replaced, and the level that counts as dead.
TOP_LEVEL = 95
TOP_SHARE = 0.8
MIN_LIFE_DAYS = 30
END_LEVEL = 50
DEAD_LEVEL = 10
# "steps": at most this many different values across at least this many days (and readings).
FEW_VALUES = 3
FEW_DAYS = 60
FEW_MIN_READINGS = 10
# ...and those values must be at least this far apart: a fresh battery that has sat at 100 % for two
# months is healthy, not coarse.
FEW_SPREAD = 30
# Devices of a model that must show the flag before the whole model takes it.
MODEL_MIN_DEVICES = 2
# Under this many days left on the time-based estimate, the low battery check speaks up.
LOW_DAYS = 14


def clean(points: Any) -> list[list[float]]:
    """The stored [day, level] battery points with a real level (0-100 %), oldest first."""
    out = []
    for point in points or []:
        if not isinstance(point, (list, tuple)) or len(point) != 2:
            continue
        day, value = point
        if not all(isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x) for x in point):
            continue
        if 0 <= value <= 100:
            out.append([float(day), float(value)])
    out.sort(key=lambda p: p[0])
    return out


def _epoch(day: date) -> int:
    return calendar.timegm(day.timetuple())


def segments(points: list[list[float]], changes: list[date]) -> list[tuple[list[list[float]], bool]]:
    """The readings split at each battery change: (readings, ended by a change) per battery, oldest first."""
    bounds = sorted(_epoch(day) for day in changes)
    out: list[tuple[list[list[float]], bool]] = []
    rest = points
    for bound in bounds:
        out.append(([p for p in rest if p[0] < bound], True))
        rest = [p for p in rest if p[0] >= bound]
    out.append((rest, False))
    return [(pts, closed) for pts, closed in out if pts]


def is_cliff(points: list[list[float]], closed: bool) -> bool:
    """True when one battery's readings stayed near the top and it then died or was replaced.

    `closed` says a recorded battery change ended these readings. Without one, only a level that
    fell straight to DEAD_LEVEL or less counts as the end: a battery still running proves nothing.
    """
    live = list(points)
    while live and live[-1][1] <= DEAD_LEVEL:
        live.pop()
    died = len(live) < len(points)
    if not live or not (closed or died):
        return False
    if live[-1][0] - live[0][0] < MIN_LIFE_DAYS * DAY or live[-1][1] < END_LEVEL:
        return False
    top = sum(1 for _, value in live if value >= TOP_LEVEL)
    return top / len(live) >= TOP_SHARE


def is_steps(points: list[list[float]]) -> bool:
    """True when the level only ever took 2 to FEW_VALUES values, FEW_SPREAD apart, across FEW_DAYS or more."""
    if len(points) < FEW_MIN_READINGS or points[-1][0] - points[0][0] < FEW_DAYS * DAY:
        return False
    values = {value for _, value in points}
    return 2 <= len(values) <= FEW_VALUES and max(values) - min(values) >= FEW_SPREAD


def reason(points: Any, changes: list[date]) -> str | None:
    """Why a device's level isn't trusted: "cliff", "steps" or None (trusted)."""
    points = clean(points)
    if any(is_cliff(pts, closed) for pts, closed in segments(points, changes)):
        return "cliff"
    if is_steps(points):
        return "steps"
    return None


def model_key(vendor: str, model: str) -> tuple[str, str] | None:
    """The key devices are grouped by for the model flag. None without a model."""
    if not model:
        return None
    return (vendor or "").casefold(), model.casefold()


def assess(devices: list[dict]) -> dict[str, dict[str, Any]]:
    """The devices whose level isn't trusted, by id.

    Each entry of `devices` has `ieee`, `key` (model_key or None), `points` (stored battery points)
    and `changes` (battery change days, oldest first); `reason` in place of `points` when the caller
    already knows what reason() says for it, and optionally `runs` (see BatteryMixin._life_runs). Each result has `reason` ("cliff", "steps",
    or "model" when only the model is flagged), `life_days` (how long the last battery lasted, else
    the model's average, else None) and `life_from` ("device", "model" or None).
    """
    own: dict[str, str] = {}
    flagged_per_model: dict[tuple, int] = {}
    model_lives: dict[tuple, list[int]] = {}
    last_life: dict[str, int] = {}
    for device in devices:
        ieee, key, changes = device["ieee"], device.get("key"), device.get("changes") or []
        # A caller that kept the answer from an earlier pass hands it over as `reason`.
        found = device["reason"] if "reason" in device else reason(device.get("points"), changes)
        if found:
            own[ieee] = found
            if key is not None:
                flagged_per_model[key] = flagged_per_model.get(key, 0) + 1
        # `runs`: the changes cut where a battery was changed early, so that life counts for nothing.
        completed = [days for run in device.get("runs") or [changes] for days in lives(run)]
        if completed:
            last_life[ieee] = completed[-1]
            if key is not None:
                model_lives.setdefault(key, []).extend(completed)
    models = {key for key, count in flagged_per_model.items() if count >= MODEL_MIN_DEVICES}
    out: dict[str, dict[str, Any]] = {}
    for device in devices:
        ieee, key = device["ieee"], device.get("key")
        why = own.get(ieee) or ("model" if key in models else None)
        if why is None:
            continue
        life, source = last_life.get(ieee), "device"
        if life is None:
            found_lives = model_lives.get(key) if key is not None else None
            life = round(sum(found_lives) / len(found_lives)) if found_lives else None
            source = "model" if life is not None else None
        out[ieee] = {"reason": why, "life_days": life, "life_from": source}
    return out


def time_estimate(flag: dict[str, Any], start: date | None, today: date, start_known: bool) -> dict[str, Any] | None:
    """The due date and days left from how long the last battery lasted, counted from `start`.

    None without a completed battery life to go on, without a start, or when the start is only a
    guess (`start_known` False) and the life has already passed.
    """
    life = flag.get("life_days")
    if not life:
        return None
    estimate = model_estimate({"days": life}, start, today, start_known)
    if estimate is None:
        return None
    return {**estimate, "life_days": life, "from": flag.get("life_from")}


def with_time_estimate(summary: dict, flag: dict[str, Any], estimate: dict[str, Any] | None) -> dict:
    """The metrics summary for a device whose level isn't trusted: the percentage estimate and drain
    are dropped, `battery_trust` says why, and the time-based estimate (if any) takes their place
    with `battery_est_source` "time"."""
    out = {k: v for k, v in summary.items() if k not in ("battery_estimate_days", "battery_drain")}
    out["battery_trust"] = {"reason": flag["reason"]}
    if estimate is not None:
        out["battery_estimate_days"] = float(estimate["days_left"])
        out["battery_est_source"] = "time"
        out["battery_time"] = estimate
    return out
