"""Can I do without this router? What the rest of the network did while one router was unplugged.

Pure functions, no I/O, no clock, no lock (tracker_removal.py has those). The user unplugs the router;
nothing here sends anything or changes anything in Zigbee2MQTT or ZHA.

What a device is called
-----------------------
lost     offline at the end, or silent for longer than it ever normally is (its own report limit).
worse    it dropped out and came back at least MIN_DROPS times, more often than on any day of the week
         before; or its signal is at least DEVICE_LQI lower than in the same hours of earlier days, and
         that is more than CLEAR_FACTOR times the largest difference seen between those days.
unknown  nothing heard from it since the router went off. A battery device can sleep for hours, so this
         is never counted as fine.
fine     heard since, and none of the above.

A few devices have a poor signal on any day. The same signal test is run on each earlier day, and lower
signals only count when there are more of them than on the worst of those days. A device that was
offline or silent before the router went off says nothing about the router and is left out.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from statistics import median
from typing import Any

import signal_marks as sm

HOUR, DAY = sm.HOUR, sm.DAY
WATCH = DAY
# Unplugged at the latest this long after the start, or the test is dropped.
WAIT = DAY
# Listened for at least this long: long enough for an answer. Shorter only says what went wrong so far.
FULL = 22 * HOUR
# A router heard this long after "I've unplugged it" is still on, or back.
STILL_ON = 180
# Heard from: a message that left before the router went off can arrive a moment later.
HEARD_AFTER = 60
# The Offline alert stays quiet this much longer than the watch, so the end comes first.
QUIET_EXTRA = 600
MIN_DROPS = 2
EARLIER_DAYS = 7
MAX_LIST = 100
MAX_RESULTS = 20
MAX_BASE = 5000

WAITING, WATCHING = "waiting", "watching"
DONE, STOPPED, BACK = "done", "stopped", "back"
VERDICTS = ("lost", "worse", "fine", "partly", "nothing", "early", "failed")


def _fell(value: float | None, others: list[float], need: int) -> bool:
    """Clearly lower than on the other days, for a device that is compared with itself."""
    if value is None or len(others) < need:
        return False
    usual = median(others)
    swing = max(abs(o - usual) for o in others)
    return usual - value >= sm.DEVICE_LQI and usual - value > sm.CLEAR_FACTOR * swing


def _signal(rows: sm.Rows, start: float, end: float, busy: list[sm.Window]) -> dict[str, Any]:
    """Devices with a clearly lower signal: {"lower": {ieee: (before, after)}, "usual": the most on an
    earlier day, "few": how many had too little history}."""
    a, b = math.ceil(start / HOUR) * HOUR, math.floor(end / HOUR) * HOUR
    out: dict[str, Any] = {"lower": {}, "usual": 0, "few": len(rows)}
    if b - a < HOUR:
        return out
    # A few readings at least: one bad one is no lower signal.
    need = max(1, round((b - a) / HOUR) // 8)
    days = [(a - k * DAY, b - k * DAY) for k in range(1, EARLIER_DAYS + 1)]
    days = [w for w in days if not sm._hits(w, busy)]
    counts = [0] * len(days)
    few = 0
    for ieee, series in rows.items():
        now = sm._level(series, [(a, b)], need)
        levels = [sm._level(series, [w], need) for w in days]
        known = [v for v in levels if v is not None]
        if now is None or len(known) < sm.MIN_CONTROLS:
            few += 1
            continue
        if _fell(now, known, sm.MIN_CONTROLS):
            out["lower"][ieee] = (round(median(known)), round(now))
        for i, value in enumerate(levels):
            others = [v for j, v in enumerate(levels) if v is not None and j != i]
            counts[i] += _fell(value, others, sm.MIN_CONTROLS - 1)
    out.update(few=few, usual=max(counts, default=0))
    return out


def judge(test: dict, facts: dict[str, dict], end: float, away: float, busy: list[sm.Window]) -> dict:
    """What happened to the other devices from the moment the router went off until `end`.

    facts: {ieee: {"offline", "quiet", "seen", "drops", "rows", "parent"}} of the devices there now.
    away: seconds of that time Shepherd or the network wasn't there to listen.
    busy: times of earlier tests, which are no ordinary days.
    """
    off = test["off_at"]
    base = test["base"]
    there = {i: f for i, f in facts.items() if i in base and not base[i]["off"]}
    lost, worse, unknown, moved, blips = [], [], [], [], 0
    signal = _signal({i: f["rows"] for i, f in there.items()}, off, min(end, off + WATCH), busy)
    many = len(signal["lower"]) > signal["usual"]
    heard = child = child_heard = 0
    for ieee, fact in there.items():
        seen = fact["seen"] or 0
        said = seen > off + HEARD_AFTER
        usual = [sm._count(fact["drops"], (off - k * DAY, off - (k - 1) * DAY)) for k in range(1, EARLIER_DAYS + 1)]
        drops = sm._count(fact["drops"], (off, end + 1))
        heard += said
        if base[ieee]["child"]:
            child += 1
            child_heard += said and not fact["offline"]
            if fact["parent"] and fact["parent"] != test["ieee"]:
                moved.append({"ieee": ieee, "to": fact["parent"]})
        if fact["offline"]:
            # Often: it also does this without the test, on most days.
            lost.append({"ieee": ieee, "why": "offline", "often": sum(1 for n in usual if n) >= EARLIER_DAYS // 2})
            continue
        if fact["quiet"]:
            lost.append({"ieee": ieee, "why": "quiet", "often": False})
            continue
        if not said:
            unknown.append(ieee)
            continue
        if drops >= MIN_DROPS and drops > max(usual):
            worse.append({"ieee": ieee, "why": "drops", "n": drops, "usual": max(usual)})
        elif many and ieee in signal["lower"]:
            before, after = signal["lower"][ieee]
            worse.append({"ieee": ieee, "why": "signal", "before": before, "after": after})
        elif drops:
            blips += 1
    watched = max(0, end - off)
    full = watched - away >= FULL
    if lost:
        verdict = "lost"
    elif worse:
        verdict = "worse"
    elif not full:
        verdict = "early"
    elif not heard:
        verdict = "nothing"
    else:
        verdict = "partly" if unknown else "fine"
    return {
        "verdict": verdict,
        "full": full,
        "from": int(off),
        "to": int(end),
        "away": int(min(away, watched)),
        "devices": len(there),
        "heard": heard,
        "children": child,
        "children_heard": child_heard,
        "lost": lost[:MAX_LIST],
        "worse": sorted(worse, key=lambda w: (w["why"] != "drops", w.get("after", 0) - w.get("before", 0)))[:MAX_LIST],
        "unknown": unknown[:MAX_LIST],
        "moved": moved[:MAX_LIST],
        "blips": blips,
        # Lower signals, when there are no more of them than on an ordinary day.
        "ordinary": 0 if many else len(signal["lower"]),
        "few": signal["few"],
        "skipped": sum(1 for b in base.values() if b["off"]),
    }


def is_back(test: dict, state: str | None, seen: float | None) -> bool:
    """The router is on again. Until its going offline was noticed, only a message from it can tell."""
    if test["noticed"]:
        return state == "online"
    return state != "offline" and seen is not None and seen > test["off_at"] + STILL_ON


# ------------------------------------------------------------------ stored files

_num = sm._num


def _rows(raw: Any, shape: Callable[[dict], dict | None]) -> list[dict]:
    found = (shape(r) for r in (raw if isinstance(raw, list) else []) if isinstance(r, dict))
    return [r for r in found if r][:MAX_LIST]


def _lost(r: dict) -> dict | None:
    if not isinstance(r.get("ieee"), str) or r.get("why") not in ("offline", "quiet"):
        return None
    return {"ieee": r["ieee"], "why": r["why"], "often": r.get("often") is True}


def _worse(r: dict) -> dict | None:
    keys = {"drops": ("n", "usual"), "signal": ("before", "after")}.get(str(r.get("why")))
    if not isinstance(r.get("ieee"), str) or not keys or not all(_num(r.get(k)) for k in keys):
        return None
    return {"ieee": r["ieee"], "why": r["why"], **{k: r[k] for k in keys}}


def _moved(r: dict) -> dict | None:
    return {k: r[k] for k in ("ieee", "to")} if all(isinstance(r.get(k), str) for k in ("ieee", "to")) else None


def clean_result(raw: Any) -> dict | None:
    """A stored result, for a file that may be hand-edited."""
    if (
        not isinstance(raw, dict)
        or raw.get("verdict") not in VERDICTS
        or raw.get("ended") not in (DONE, STOPPED, BACK)
        or not isinstance(raw.get("ieee"), str)
        or not all(_num(raw.get(k)) for k in ("from", "to"))
    ):
        return None
    counts = ("away", "devices", "heard", "children", "children_heard", "blips", "ordinary", "few", "skipped")
    return {
        **{k: raw[k] for k in ("ieee", "verdict", "ended", "from", "to")},
        "full": raw.get("full") is True,
        **{k: int(raw[k]) if _num(raw.get(k)) else 0 for k in counts},
        "lost": _rows(raw.get("lost"), _lost),
        "worse": _rows(raw.get("worse"), _worse),
        "moved": _rows(raw.get("moved"), _moved),
        "unknown": [i for i in raw.get("unknown") or [] if isinstance(i, str)][:MAX_LIST]
        if isinstance(raw.get("unknown"), list)
        else [],
    }


def clean_results(raw: Any) -> dict[str, list[dict]]:
    out = {}
    for net, rows in raw.items() if isinstance(raw, dict) else ():
        kept = [r for r in map(clean_result, rows if isinstance(rows, list) else []) if r]
        if isinstance(net, str) and kept:
            out[net] = kept[-MAX_RESULTS:]
    return out


def clean_test(raw: Any) -> dict | None:
    """A running test from the file, or None when it can't be carried on."""
    if not isinstance(raw, dict) or not isinstance(raw.get("ieee"), str) or not _num(raw.get("started")):
        return None
    base = raw.get("base")
    if raw.get("state") not in (WAITING, WATCHING) or not isinstance(base, dict):
        return None
    if raw["state"] == WATCHING and not _num(raw.get("off_at")):
        return None
    forecast = raw.get("forecast")
    return {
        "ieee": raw["ieee"],
        "state": raw["state"],
        "started": raw["started"],
        "off_at": raw["off_at"] if raw["state"] == WATCHING else None,
        "noticed": raw.get("noticed") is True,
        "beat": raw["beat"] if _num(raw.get("beat")) else raw["started"],
        "away": max(0, raw["away"]) if _num(raw.get("away")) else 0,
        "base": {
            ieee: {"off": b.get("off") is True, "child": b.get("child") is True}
            for ieee, b in list(base.items())[:MAX_BASE]
            if isinstance(ieee, str) and isinstance(b, dict)
        },
        "forecast": {k: int(forecast[k]) if _num(forecast.get(k)) else 0 for k in ("moves", "orphans", "rejoin")}
        if isinstance(forecast, dict)
        else None,
    }
