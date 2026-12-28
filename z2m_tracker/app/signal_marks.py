"""Interference log: moments and periods the user marks, and what link quality did around them.

Pure functions over copies of the stored link quality: no I/O, no clock, no lock (tracker_marks.py has
those). A mark is a period ("microwave on", with a start and an end, or still going) or a change that
stays ("new access point", a start only).

What it is compared with
------------------------
Link quality is kept per hour for 14 days and per day for 90 days. Minute readings are only held in
memory, for FINE_HOURS, so a short period can be judged only while they are there. The first of these
that has enough readings is used:

minutes  a period of up to FINE_MAX: against the time just before it. Ordinary variation comes from the
         same comparison made at earlier moments that day.
hours    a period of up to HOURS_MAX, whole hours only: against the same hours on earlier days. Ordinary
         variation comes from judging each of those days in the same way.
days     a longer period, or a change that stays: whole UTC days after against the days before. Ordinary
         variation comes from pretending the change happened on earlier days.

Each device is compared with itself, and the network's shift is the median over the devices. It is
called clear only when it is at least CLEAR_LQI and more than CLEAR_FACTOR times the largest ordinary
shift found; otherwise the answer is "no clear effect". With fewer than MIN_DEVICES devices or
MIN_CONTROLS comparisons there is no answer at all. A clear shift says that signal changed at that
time, never what caused it.
"""

from __future__ import annotations

import math
import re
from bisect import bisect_left
from collections.abc import Callable, Iterable
from statistics import median
from typing import Any

HOUR = 3600
DAY = 86400
MAX_MARKS = 60
MAX_LABEL = 60
# How far back a mark can start (the days method needs days before it), and how long a period can be.
MAX_AGE = 60 * DAY
MAX_LENGTH = 30 * DAY
FINE_HOURS = 12
FINE_MAX = 3 * HOUR
FINE_BEFORE = 30 * 60  # at least this long before the start is what a short period is compared with
FINE_STEP = 15 * 60
HOURS_MAX = 48 * HOUR
AFTER_DAYS = 7
BEFORE_DAYS = 7
MIN_BEFORE_DAYS = 3
MAX_CONTROLS = 12
MIN_DEVICES = 3
MIN_CONTROLS = 4
CLEAR_LQI = 5
CLEAR_FACTOR = 1.5
DEVICE_LQI = 10  # a device counts as lower or higher from this many points
WORST = 8
WAYS = ("minutes", "hours", "days")
VERDICTS = ("lower", "higher", "unclear", "few")
# Why there is no answer ("few").
REASONS = ("short", "devices", "history", "wait")

# ieee -> [[time, sum, count], ...], oldest first.
Rows = dict[str, list[list[float]]]
Window = tuple[float, float]
_ID = re.compile(r"[0-9a-f]{12}")


def _num(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def label_of(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    return " ".join("".join(c if c.isprintable() else " " for c in value).split())[:MAX_LABEL].strip() or None


def check(label: Any, start: Any, end: Any, lasting: Any, now: float) -> tuple[dict | None, str | None]:
    """A new mark without its id, or what is wrong with it. No start means now."""
    text = label_of(label)
    if text is None:
        return None, "Give it a name"
    begin = now if start is None else start
    if not _num(begin) or (end is not None and not _num(end)):
        return None, "The time isn't valid"
    if begin > now + 60 or (end is not None and end > now + 60):
        return None, "The time can't be in the future"
    if begin < now - MAX_AGE:
        return None, f"It can start at most {MAX_AGE // DAY} days ago"
    if lasting:
        end = None
    elif end is not None and end - begin < 60:
        return None, "The end must be at least a minute after the start"
    elif (now if end is None else end) - begin > MAX_LENGTH:
        return None, f"A period can be at most {MAX_LENGTH // DAY} days. Mark it as a change that stays instead"
    return {
        "label": text,
        "start": int(min(begin, now)),
        "end": None if end is None else int(min(end, now)),
        "lasting": bool(lasting),
    }, None


def _clean_result(raw: Any) -> dict | None:
    if not isinstance(raw, dict) or raw.get("verdict") not in VERDICTS:
        return None
    if raw["verdict"] == "few":
        return {"verdict": "few", "why": raw["why"]} if raw.get("why") in REASONS else None
    if raw.get("way") not in WAYS or not all(_num(raw.get(k)) for k in ("shift", "ordinary", "devices", "compared")):
        return None
    out = {k: raw[k] for k in ("verdict", "way", "shift", "ordinary", "devices", "compared")}
    out.update({k: raw[k] if _num(raw.get(k)) else 0 for k in ("lower", "higher", "drops", "days")})
    out.update({k: raw[k] if _num(raw.get(k)) else None for k in ("lower_usual", "higher_usual", "drops_usual")})
    rows = raw.get("worst") if isinstance(raw.get("worst"), list) else []
    out["worst"] = [
        {"ieee": r["ieee"], "before": r["before"], "after": r["after"]}
        for r in rows
        if isinstance(r, dict) and isinstance(r.get("ieee"), str) and _num(r.get("before")) and _num(r.get("after"))
    ][:WORST]
    return out


def clean(raw: Any) -> list[dict]:
    """The stored marks, for a file that may be hand-edited."""
    out: list[dict] = []
    seen: set[str] = set()
    for item in raw if isinstance(raw, list) else []:
        if not isinstance(item, dict):
            continue
        label, start, end = label_of(item.get("label")), item.get("start"), item.get("end")
        key = item.get("id")
        if not label or not _num(start) or not isinstance(key, str) or not _ID.fullmatch(key) or key in seen:
            continue
        if end is not None and (not _num(end) or end < start):
            continue
        seen.add(key)
        lasting = item.get("lasting") is True
        mark = {"id": key, "label": label, "start": int(start), "lasting": lasting}
        mark["end"] = None if end is None or lasting else int(end)
        if isinstance(item.get("results"), dict):
            kept = {str(net): _clean_result(res) for net, res in item["results"].items()}
            mark["results"] = {net: res for net, res in kept.items() if res}
        out.append(mark)
    return out[-MAX_MARKS:]


# ------------------------------------------------------------------ comparing


def _level(rows: list[list[float]], windows: Iterable[Window], need: int = 1) -> float | None:
    """The mean of the row averages inside the windows: an hour with many reports counts no more than others."""
    found = []
    for a, b in windows:
        first, last = (bisect_left(rows, at, key=lambda r: r[0]) for at in (a, b))
        found += [r[1] / r[2] for r in rows[first:last] if r[2] > 0]
    return sum(found) / len(found) if len(found) >= need else None


# One comparison: ieee -> (level it is compared with, level in the window).
Pairs = dict[str, tuple[float, float]]


def _pairs(rows: Rows, before: list[Window], during: list[Window], need_before: int, need: int) -> Pairs:
    out: Pairs = {}
    for ieee, series in rows.items():
        old, new = _level(series, before, need_before), _level(series, during, need)
        if old is not None and new is not None:
            out[ieee] = (old, new)
    return out


def _changes(pairs: Pairs) -> list[float]:
    return [new - old for old, new in pairs.values()]


def _heard(rows: Rows, window: Window) -> int:
    return sum(1 for series in rows.values() if _level(series, [window]) is not None)


def _verdict(way: str, main: Pairs, controls: list[Pairs], heard: int, extra: dict) -> dict:
    """heard: devices with a reading in the window, whether or not there is anything to compare it with."""
    if len(main) < MIN_DEVICES:
        return {"verdict": "few", "why": "devices" if heard < MIN_DEVICES else "history"}
    # Only the devices judged now: an ordinary shift of other devices says nothing about these.
    usual = [_changes({i: p for i, p in c.items() if i in main}) for c in controls]
    usual = [c for c in usual if len(c) >= max(MIN_DEVICES, len(main) / 2)]
    if len(usual) < MIN_CONTROLS:
        return {"verdict": "few", "why": "history"}
    now = _changes(main)
    shift = median(now)
    ordinary = max(abs(median(c)) for c in usual)
    clear = abs(shift) >= CLEAR_LQI and abs(shift) > CLEAR_FACTOR * ordinary

    def share(changes: list[float], lower: bool) -> float:
        return sum(1 for c in changes if (c <= -DEVICE_LQI if lower else c >= DEVICE_LQI)) / len(changes)

    worst = sorted(main.items(), key=lambda kv: kv[1][1] - kv[1][0])
    return {
        "verdict": ("lower" if shift < 0 else "higher") if clear else "unclear",
        "way": way,
        "shift": round(shift, 1),
        "ordinary": round(ordinary, 1),
        "devices": len(now),
        "compared": len(usual),
        "lower": round(share(now, True) * len(now)),
        "higher": round(share(now, False) * len(now)),
        "lower_usual": round(median(share(c, True) for c in usual) * len(now)),
        "higher_usual": round(median(share(c, False) for c in usual) * len(now)),
        "worst": [
            {"ieee": ieee, "before": round(old), "after": round(new)}
            for ieee, (old, new) in worst[:WORST]
            if new - old <= -DEVICE_LQI
        ],
        **extra,
    }


def _hits(window: Window, busy: list[Window]) -> bool:
    return any(a < window[1] and window[0] < b for a, b in busy)


def _count(drops: list[float], window: Window) -> int:
    return sum(1 for at in drops if window[0] <= at < window[1])


def _mean(values: list[float]) -> float | None:
    return round(sum(values) / len(values), 1) if values else None


def _by_minutes(rows: Rows, start: float, end: float, busy: list[Window], drops: list[float]) -> dict:
    length = end - start
    back = max(FINE_BEFORE, length)
    main = _pairs(rows, [(start - back, start)], [(start, end)], 1, 1)
    step = max(length, FINE_STEP)
    controls, quiet = [], []
    for k in range(1, int(FINE_HOURS * HOUR // step) + 1):
        a = start - k * step
        if len(controls) == MAX_CONTROLS or a - back < start - FINE_HOURS * HOUR:
            break
        if _hits((a - back, a + length), busy):
            continue
        controls.append(_pairs(rows, [(a - back, a)], [(a, a + length)], 1, 1))
        quiet.append((a, a + length))
    extra = {"drops": _count(drops, (start, end)), "drops_usual": _mean([_count(drops, w) for w in quiet]), "days": 0}
    return _verdict("minutes", main, controls, _heard(rows, (start, end)), extra)


def _by_hours(rows: Rows, start: float, end: float, busy: list[Window], drops: list[float]) -> dict:
    a, b = math.ceil(start / HOUR) * HOUR, math.floor(end / HOUR) * HOUR
    if b - a < HOUR:
        return {"verdict": "few", "why": "short"}
    step = math.ceil((b - a) / DAY) * DAY
    days = [(a - k * step, b - k * step) for k in range(1, AFTER_DAYS + 1)]
    days = [w for w in days if not _hits(w, busy)]
    levels = {ieee: [_level(series, [w]) for w in days] for ieee, series in rows.items()}

    def against(ieee: str, value: float | None, skip: int | None) -> tuple[float, float] | None:
        others = [v for i, v in enumerate(levels[ieee]) if v is not None and i != skip]
        return None if value is None or len(others) < MIN_CONTROLS - 1 else (median(others), value)

    def pairs(value_of: Callable[[str], float | None], skip: int | None) -> Pairs:
        found = {ieee: against(ieee, value_of(ieee), skip) for ieee in rows}
        return {ieee: pair for ieee, pair in found.items() if pair}

    main = pairs(lambda ieee: _level(rows[ieee], [(a, b)]), None)
    controls = [pairs(lambda ieee, i=i: levels[ieee][i], i) for i in range(len(days))]
    extra = {
        "drops": _count(drops, (a, b)),
        "drops_usual": _mean([_count(drops, w) for w in days]),
        "days": len(days),
    }
    return _verdict("hours", main, controls, _heard(rows, (a, b)), extra)


def _by_days(rows: Rows, start: float, end: float | None, now: float, drops: list[float]) -> dict:
    day = math.floor(start / DAY) * DAY
    last = math.floor((now if end is None else end) / DAY) * DAY  # the day in progress isn't whole yet
    after = min(AFTER_DAYS, round((last - day) / DAY) - 1)
    if after < 1:
        return {"verdict": "few", "why": "wait" if end is None else "short"}

    def windows(at: float) -> tuple[Window, Window]:
        return (at - BEFORE_DAYS * DAY, at), (at + DAY, at + DAY + after * DAY)

    def pairs(at: float) -> Pairs:
        old, new = windows(at)
        return _pairs(rows, [old], [new], MIN_BEFORE_DAYS, math.ceil(after / 2))

    old, new = windows(day)
    step = max(1, (after + 1) // 2)
    controls = [pairs(day - (after + 1 + i * step) * DAY) for i in range(MAX_CONTROLS)]
    # Drop-outs a day, as the two sides are not equally long.
    extra = {
        "drops": round(_count(drops, new) / after, 1),
        "drops_usual": round(_count(drops, old) / BEFORE_DAYS, 1),
        "days": after,
    }
    return _verdict("days", pairs(day), controls, _heard(rows, new), extra)


def judge(mark: dict, series: dict[str, Rows], drops: list[float], others: list[dict], now: float) -> dict:
    """What link quality did at a mark. series: {"minutes" | "hours" | "days": rows of one network's devices};
    drops: the start of every drop-out; others: the other marks, whose periods are no ordinary time."""
    start, end = mark["start"], mark["end"]
    if mark["lasting"]:
        return _by_days(series["days"], start, None, now, drops)
    until = now if end is None else end
    length = until - start
    if length > HOURS_MAX:
        return _by_days(series["days"], start, until, now, drops)
    busy = [(m["start"], m["end"] or now) for m in others if not m["lasting"]]
    if length <= FINE_MAX:
        fine = _by_minutes(series["minutes"], start, until, busy, drops)
        if fine["verdict"] != "few":
            return fine
        # Too few minute readings. The hours may still do; the reason given is about them.
    return _by_hours(series["hours"], start, until, busy, drops)


def is_final(mark: dict, now: float) -> bool:
    """Whether more waiting changes nothing: the result can be stored."""
    if mark["lasting"]:
        return now >= (mark["start"] // DAY + AFTER_DAYS + 1) * DAY
    return mark["end"] is not None


def together(mark: dict, others: list[dict], now: float, way: str | None = None) -> list[str]:
    """Labels of the other marks at the same time: their effect can't be told apart. way: how the mark was
    judged. By minutes, a lasting change from before the readings it is compared with is on both sides."""

    def span(m: dict) -> Window:
        if m["lasting"] and way == "minutes" and m is not mark:
            return m["start"], m["start"] + max(FINE_BEFORE, (mark["end"] or now) - mark["start"])
        if m["lasting"]:
            return m["start"], min(now, m["start"] + (AFTER_DAYS + 1) * DAY)
        return m["start"], m["end"] or now

    a, b = span(mark)
    if mark["lasting"]:
        # A period of an hour hardly moves a week's average: only another lasting change does.
        others = [m for m in others if m["lasting"]]
    found = [m["label"] for m in others if span(m)[0] <= b and a <= span(m)[1] and m["label"] != mark["label"]]
    return list(dict.fromkeys(found))[:5]


def repeats(marks: list[dict], results: dict[str, dict]) -> list[dict]:
    """Marks with the same name, taken together: how many of the judged ones were clearly lower or higher."""
    groups: dict[str, dict] = {}
    for mark in marks:
        group = groups.setdefault(
            mark["label"].casefold(), {"label": mark["label"], "marks": 0, "judged": 0, "lower": 0, "higher": 0}
        )
        verdict = (results.get(mark["id"]) or {}).get("verdict")
        group["label"] = mark["label"]
        group["marks"] += 1
        group["judged"] += verdict in ("lower", "higher", "unclear")
        if verdict in ("lower", "higher"):
            group[verdict] += 1
    return [g for g in groups.values() if g["marks"] > 1]
