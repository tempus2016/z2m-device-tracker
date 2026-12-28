"""Reliability goals: a share of time online for a group of devices, followed month by month (Upkeep > Review).

Pure functions, no clock and no lock. tracker_goals.py keeps the goals and calls these.

What is counted
---------------
The figure is the review's "Time online" (review.py): the time the goal's devices were watched, less the time
they were offline, over the time watched. All device time is added together, so ten devices with one offline
all month give 90 %. A worst-device figure would let one dead battery hide how the other nine do.
Two kinds of time are left out here that the review does count, because nobody was at fault:

- unknown time: Shepherd, its MQTT connection or the device's network was not running (see `unknown_spans`);
- time the device was off on purpose, or not in the goal: see "spans".

Goal (data["reliability_goals"], a list)
----------------------------------------
{"id", "kind", "net", "target", "name", "percent", "month": "2026-12", "spans": {ieee: [[from, to or None]]},
 "warned": the month the goal came close to being missed, or None, "months": [closed months, oldest first]}
kind, net, target   all / critical ("", ""), area ("", area name), z2m (base topic, group id) or
                    storage ("", storage group id)
spans               when each device counted this month, in seconds since 1970. An open span has no end.
A closed month is worked out once, when it ends, and kept: {"month", "goal", "percent", "met", "devices",
"down", "allowed", "worst": [{"name", "seconds"}]}. "percent" and "met" are None with too little data.
"""

from __future__ import annotations

import hashlib
import math
import re
from datetime import date, datetime, tzinfo
from typing import Any

from review import MIN_DAYS, _midnight, _months_back, _percent, _watched
from upgrade_impact import ts

KINDS = ("all", "critical", "area", "z2m", "storage")
MAX_GOALS = 10
MIN_PERCENT, MAX_PERCENT = 90.0, 99.99
MAX_MONTHS = 36
MAX_TEXT = 256
MAX_SPANS = 50
MAX_DEVICES = 5000
DAY = 86400
# No percentage this month until one device has been watched for this long.
MIN_SHOWN = DAY
# "Close" from this share of the allowance on, when the goal is also behind.
CLOSE_LEFT = 0.2
WORST = 5
KEEP_WORST = 3
GAP_DAYS = 70  # this month and the one before, which may still have to be closed
MAX_GAPS = 500
MONTH_RE = re.compile(r"20\d\d-(0[1-9]|1[0-2])")
IEEE_RE = re.compile(r"[0-9A-Za-z_:.-]{1,64}")
Spans = list[tuple[float, float]]


def _number(value: Any) -> float | None:
    good = isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
    return float(value) if good and value >= 0 else None


def _text(value: Any) -> str:
    return " ".join(value.split())[:MAX_TEXT] if isinstance(value, str) else ""


# ------------------------------------------------------------------ months


def month_of(when: float, tz: tzinfo) -> str:
    return f"{datetime.fromtimestamp(when, tz=tz):%Y-%m}"


def next_month(month: str) -> str:
    return f"{_months_back(date.fromisoformat(f'{month}-01'), -1):%Y-%m}"


def bounds(month: str, tz: tzinfo) -> tuple[float, float]:
    """Local midnight on the 1st, to local midnight on the next 1st: an hour more or less when the clocks change."""
    first = date.fromisoformat(f"{month}-01")
    return _midnight(first, tz), _midnight(_months_back(first, -1), tz)


# ------------------------------------------------------------------ stored data


def goal_id(kind: str, net: str, target: str) -> str:
    """One goal per group of devices, so the group makes the id."""
    return hashlib.sha256("\n".join((kind, net, target)).encode()).hexdigest()[:12]


def check_percent(value: Any) -> float | None:
    number = _number(value)
    return round(number, 2) if number is not None and MIN_PERCENT <= round(number, 2) <= MAX_PERCENT else None


def check_target(raw: Any) -> dict | None:
    """{"kind", "net", "target"} from untrusted input, or None. That the group exists is the caller's check."""
    if not isinstance(raw, dict) or raw.get("kind") not in KINDS:
        return None
    kind = raw["kind"]
    # A base topic can end in a space, so it is kept as it came.
    net = raw.get("net") if kind == "z2m" else ""
    target = raw.get("target") if kind in ("area", "z2m", "storage") else ""
    if not all(isinstance(v, str) and len(v) <= MAX_TEXT for v in (net, target)):
        return None
    if (kind == "z2m" and not net) or (kind in ("area", "z2m", "storage") and not target):
        return None
    return {"kind": kind, "net": net, "target": target}


def clean_months(raw: Any) -> list[dict]:
    out = {}
    for row in raw if isinstance(raw, list) else []:
        if not isinstance(row, dict) or not MONTH_RE.fullmatch(str(row.get("month"))):
            continue
        percent, goal = _number(row.get("percent")), check_percent(row.get("goal"))
        if goal is None or (percent or 0) > 100:
            continue
        out[row["month"]] = {
            "month": row["month"],
            "goal": goal,
            "percent": percent,
            "met": None if percent is None else percent >= goal,
            "devices": int(_number(row.get("devices")) or 0),
            "down": _number(row.get("down")) or 0,
            "allowed": _number(row.get("allowed")) or 0,
            "worst": [
                {"name": _text(w.get("name")), "seconds": _number(w.get("seconds")) or 0}
                for w in (row.get("worst") if isinstance(row.get("worst"), list) else [])[:KEEP_WORST]
                if isinstance(w, dict)
            ],
        }
    return [out[month] for month in sorted(out)][-MAX_MONTHS:]


def _clean_spans(raw: Any) -> dict[str, list]:
    out: dict[str, list] = {}
    for ieee, spans in list((raw if isinstance(raw, dict) else {}).items())[:MAX_DEVICES]:
        if not IEEE_RE.fullmatch(str(ieee)) or not isinstance(spans, list):
            continue
        good = []
        for span in spans[-MAX_SPANS:]:
            if not isinstance(span, list) or len(span) != 2 or _number(span[0]) is None:
                continue
            end = _number(span[1])
            if (span[1] is None and span is spans[-1]) or (end is not None and end >= span[0]):
                good.append([span[0], end])
        out[ieee] = good
    return out


def clean(raw: Any) -> list[dict]:
    """The stored goals with everything that isn't the expected shape dropped, one per group of devices."""
    out: dict[str, dict] = {}
    for goal in raw if isinstance(raw, list) else []:
        target = check_target(goal)
        percent = check_percent(goal.get("percent")) if target else None
        if percent is None or len(out) >= MAX_GOALS:
            continue
        month = goal.get("month") if MONTH_RE.fullmatch(str(goal.get("month"))) else None
        gid = goal_id(**target)
        if gid in out:
            continue
        out[gid] = {
            "id": gid,
            **target,
            "name": _text(goal.get("name")),
            "percent": percent,
            "month": month,
            "spans": _clean_spans(goal.get("spans")) if month else {},
            "warned": goal["warned"] if month and goal.get("warned") == month else None,
            "months": clean_months(goal.get("months")),
        }
    return list(out.values())


# ------------------------------------------------------------------ time Shepherd did not hear anything


def clean_gaps(raw: Any) -> list[list]:
    out = []
    for gap in raw if isinstance(raw, list) else []:
        if not isinstance(gap, list) or len(gap) != 3 or gap[2] not in ("", "mqtt"):
            continue
        start, end = _number(gap[0]), _number(gap[1])
        if start is not None and end is not None and end > start:
            out.append([start, end, gap[2]])
    return sorted(out, key=lambda g: g[0])[-MAX_GAPS:]


def add_gap(gaps: list[list], start: float, end: float, scope: str = "") -> list[list]:
    """The gaps with one more, joined to an earlier one of the same scope that it touches. Old ones are dropped."""
    out = []
    for gap in gaps:
        if gap[2] == scope and gap[0] <= end and gap[1] >= start:
            start, end = min(start, gap[0]), max(end, gap[1])
        elif gap[1] >= end - GAP_DAYS * DAY:
            out.append(gap)
    return sorted([*out, [start, end, scope]], key=lambda g: g[0])[-MAX_GAPS:]


def unknown_spans(gaps: list[list], over_mqtt: bool, network_outages: Any, now: float) -> Spans:
    """When nothing was known about the devices of one network: Shepherd was not running, its MQTT connection
    was down (for a network read over MQTT), or the network itself was."""
    found = [(g[0], g[1]) for g in gaps if g[2] == "" or over_mqtt]
    for outage in network_outages if isinstance(network_outages, list) else []:
        start = ts(outage.get("start")) if isinstance(outage, dict) else None
        if start is not None:
            end = ts(outage.get("end")) if outage.get("end") else now
            found.append((start, end if end is not None else start))
    return _join(found)


def _join(spans: Any) -> Spans:
    out: Spans = []
    for start, end in sorted(spans):
        if out and start <= out[-1][1]:
            out[-1] = (out[-1][0], max(out[-1][1], end))
        elif end > start:
            out.append((start, end))
    return out


def _without(spans: Spans, holes: Spans) -> Spans:
    out: Spans = []
    for start, end in spans:
        for low, high in holes:
            if high <= start or low >= end:
                continue
            if low > start:
                out.append((start, low))
            start = high
            if start >= end:
                break
        if start < end:
            out.append((start, end))
    return out


# ------------------------------------------------------------------ which devices count, and when


def begin(devices: dict[str, float | None], start: float) -> dict[str, list]:
    """The spans of a month from its first second. `devices`: ieee -> None while it counts, or when it stopped."""
    return {ieee: [[start, stopped]] for ieee, stopped in devices.items() if stopped is None or start < stopped}


def follow(spans: dict[str, list], devices: dict[str, float | None], now: float) -> bool:
    """Open and close spans so they match the devices that count now. A device that is in no list any more has
    left the group: it stops now. True when something changed."""
    changed = False
    for ieee, own in spans.items():
        if own and own[-1][1] is None and (ieee not in devices or devices[ieee] is not None):
            stopped = devices.get(ieee)
            own[-1][1] = min(max(stopped if stopped is not None else now, own[-1][0]), max(now, own[-1][0]))
            changed = True
    for ieee, stopped in devices.items():
        if stopped is None and (not spans.get(ieee) or spans[ieee][-1][1] is not None):
            spans[ieee] = [*spans.get(ieee, []), [now, None]][-MAX_SPANS:]
            changed = True
    return changed


# ------------------------------------------------------------------ the figure


def device_time(record: dict, spans: list, unknown: Spans, start: float, stop: float) -> tuple[float, float, float]:
    """(seconds counted, seconds of those offline, seconds left out as unknown) between start and stop."""
    window = _watched(record, start, stop)
    if window is None:
        return 0.0, 0.0, 0.0
    mine = _join((max(low, window[0]), min(window[1] if high is None else high, window[1])) for low, high in spans)
    known = _without(mine, unknown)
    counted = sum(high - low for low, high in known)
    if not counted:
        return 0.0, 0.0, sum(high - low for low, high in mine)
    down = 0.0
    # Newest first: everything before the first outage that ended before the month is older still.
    for outage in reversed(record.get("outages") or []):
        at = ts(outage.get("start")) if isinstance(outage, dict) else None
        if at is None:
            continue
        until = ts(outage.get("end")) if outage.get("end") else stop
        if until is None:
            continue
        if until <= start:
            break
        down += sum(max(0.0, min(until, high) - max(at, low)) for low, high in known)
    return counted, min(down, counted), sum(high - low for low, high in mine) - counted


def measure(goal: dict, times: dict[str, tuple[float, float, float]], start: float, stop: float, end: float) -> dict:
    """One goal's month so far, from each device's `device_time`. `stop` is now, or `end` for a finished month.

    The allowance is worked out for the whole month: the time counted up to now plus the rest of the month for
    every device that counts now. So it is known on the 1st, and a device added later adds its own share."""
    counted = sum(t[0] for t in times.values())
    down = sum(t[1] for t in times.values())
    open_now = sum(1 for ieee in times if goal["spans"][ieee] and goal["spans"][ieee][-1][1] is None)
    whole = counted + open_now * max(0.0, end - stop)
    allowed = whole * (100 - goal["percent"]) / 100
    longest = max((t[0] for t in times.values()), default=0.0)
    percent = _percent(down, counted) if counted else None
    left = max(0.0, allowed - down)
    # Compared as the percentages are shown, so "99.5 %" never reads as missed for a goal of 99.5 %.
    if whole and _percent(down, whole) < goal["percent"]:
        status = "missed"
    elif longest < MIN_SHOWN or percent is None:
        status = "early"
    elif percent >= goal["percent"]:
        status = "on_course"
    else:
        status = "close" if left <= allowed * CLOSE_LEFT else "behind"
    worst = sorted(((t[1], ieee) for ieee, t in times.items() if t[1] >= 1), key=lambda w: (-w[0], w[1]))
    return {
        "percent": percent if longest >= MIN_SHOWN else None,
        "status": status,
        "enough": longest >= MIN_DAYS * DAY,
        "devices": sum(1 for t in times.values() if t[0]),
        "counting": open_now,
        "down": round(down),
        "allowed": round(allowed),
        "left": round(left),
        "unknown": round(max((t[2] for t in times.values()), default=0.0)),
        "worst": [{"ieee": ieee, "seconds": round(seconds)} for seconds, ieee in worst[:WORST]],
        "more": max(0, len(worst) - WORST),
    }


def close(goal: dict, figure: dict, names: dict[str, str]) -> dict:
    """The result of a finished month, kept as it is from then on."""
    percent = figure["percent"] if figure["enough"] else None
    return {
        "month": goal["month"],
        "goal": goal["percent"],
        "percent": percent,
        "met": None if percent is None else percent >= goal["percent"],
        "devices": figure["devices"],
        "down": figure["down"],
        "allowed": figure["allowed"],
        "worst": [
            {"name": names.get(w["ieee"]) or w["ieee"], "seconds": w["seconds"]} for w in figure["worst"][:KEEP_WORST]
        ],
    }
