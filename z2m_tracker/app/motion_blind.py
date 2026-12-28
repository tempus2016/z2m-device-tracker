"""Motion sensors that still report but see nothing, or always see motion: learned from their own area.

Pure functions, no I/O and no clock. tracker_motion.py feeds them and holds what is only in memory.

How it is worked out
--------------------
- A "sign of somebody" is another device noticing a person just now: a motion sensor that turned on, a door
  contact that changed, a button that was pressed. Lights and switches are left out: an automation switching
  one looks the same as a hand.
- A chance is a sign in the sensor's own area, at most one an hour, and only while a third device anywhere in
  the home noticed somebody within LIVED_SECONDS. One contact that rattles in an empty house is no chance.
- The sensor took the chance when it saw motion within NEAR_SECONDS of it, before or after. How often it does
  is learned per part of the day over KEEP_DAYS. A sensor that often misses them (it looks at another corner
  of the room) is "loose" and never flagged.
- A missed chance only counts once the sensor was heard from again, so a sensor out of reach isn't blind.
- Blind: MIN_MISSES or more missed in a row, over SPAN_SECONDS or more, more than twice its
  longest run before, and with odds under MAX_ODDS going by its own habits. A holiday or an unused room gives no
  chances, so nothing can be missed.
- Stuck: it has reported motion for STUCK_SECONDS without a break, no other device in the area noticed anybody
  in that time, and it used to clear within STUCK_USUAL.

One device's store, kept by metrics.py: "area" (what was learned holds for that area only), "rows"
[[day, part, chances, taken, longest run missed, clears, longest motion in seconds]...], "missed" [time...],
"moved" and "heard" (times). "now" is what is only true while Shepherd hears the sensor and never survives a
file: "on" (since when it reports motion), "last" (time of the last chance), "open" (True while that chance is
undecided) and "wait" (missed, but the sensor wasn't heard since).
"""

from __future__ import annotations

import math
from datetime import datetime, tzinfo
from typing import Any

MOTION, CONTACT, BUTTON = "motion", "contact", "button"
# Zigbee2MQTT's names for "somebody is here".
MOTION_KEYS = ("occupancy", "presence")
# Their "action" isn't a hand on the device itself, or can't be told from one: a lock's says who unlocked it
# from afar, a presence sensor's names a zone, a vibration sensor's follows any knock.
NO_BUTTON = ("lock", "climate")
NO_BUTTON_KEYS = (*MOTION_KEYS, "vibration")
STATE = 1
MAX_KEYS = 8

PARTS = 4
KEEP_DAYS = 45
HOUR, DAY = 3600, 86400
NEAR_SECONDS = 15 * 60
LIVED_SECONDS = 3 * HOUR
MIN_DAYS = 7
MIN_CHANCES = 20
PART_DAYS = 5
PART_CHANCES = 8
MIN_RATE = 0.6
MAX_RATE = 0.95
MIN_MISSES = 6
MAX_MISSED = 60
MAX_RUN = 8
SPAN_SECONDS = DAY
MAX_ODDS = 0.001
# Battery sensors with nothing new to say still report once a day.
HEARD_SECONDS = 26 * HOUR
MIN_CLEARS = 20
STUCK_SECONDS = DAY
STUCK_USUAL = 4 * HOUR


def _finite(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def signals(exposes: Any) -> dict[str, dict]:
    """The readings of a Zigbee2MQTT definition that show a person: {property: {"kind", "on"}}."""
    found: dict[str, dict] = {}
    names, types = set(), set()
    for item in exposes if isinstance(exposes, list) else []:
        if not isinstance(item, dict):
            continue
        prop, access = item.get("property"), item.get("access", STATE)
        name = item.get("name") or prop
        types.add(str(item.get("type")))
        names.add(str(name))
        if not isinstance(prop, str) or not prop or len(prop) > 60 or len(found) >= MAX_KEYS:
            continue
        if not isinstance(access, int) or not access & STATE:
            continue
        if name == "action":
            found[prop] = {"kind": BUTTON, "on": None}
        elif item.get("type") == "binary" and name in (*MOTION_KEYS, "contact"):
            on = item.get("value_on", True)
            if isinstance(on, (bool, str, int)):
                found[prop] = {"kind": CONTACT if name == "contact" else MOTION, "on": on}
    if types & set(NO_BUTTON) or names & set(NO_BUTTON_KEYS):
        found = {prop: s for prop, s in found.items() if s["kind"] != BUTTON}
    return found


def observe(known: dict[str, bool], found: dict[str, dict], payload: dict) -> tuple[bool, bool | None]:
    """Update `known` ({property: on}) from a message. Returns (a person was noticed, motion now): the first
    only for something that changed with this message, the second None when it holds no motion reading."""
    sign, motion = False, None
    for prop, signal in found.items():
        value = payload.get(prop)
        if value is None:
            continue
        if signal["kind"] == BUTTON:
            # Sent once per press and not kept by Zigbee2MQTT; older versions send an empty one after it.
            sign = sign or (isinstance(value, str) and value not in ("", "None"))
            continue
        # Same type too: 1 equals True in Python.
        on = type(value) is type(signal["on"]) and value == signal["on"]
        before = known.get(prop)
        known[prop] = on
        if signal["kind"] == MOTION:
            motion = bool(motion) or on
            sign = sign or (on and before is False)
        else:
            sign = sign or (before is not None and before != on)
    return sign, motion


def slot(ts: float, tz: tzinfo) -> tuple[int, int]:
    """The local day (ordinal) and part of the day of a moment."""
    local = datetime.fromtimestamp(ts, tz)
    return local.toordinal(), local.hour * PARTS // 24


def _good(row: Any) -> bool:
    return (
        isinstance(row, list)
        and len(row) == 7
        and all(isinstance(v, int) and not isinstance(v, bool) and v >= 0 for v in row)
        and 0 < row[0] <= 3_650_000
        and row[1] < PARTS
        and row[3] <= row[2]
    )


def clean(raw: Any) -> dict[str, Any] | None:
    """The store from a file or a backup, which may be hand-edited. "now" never survives."""
    if not isinstance(raw, dict) or not isinstance(raw.get("area"), str):
        return None
    rows, missed = raw.get("rows"), raw.get("missed")
    out: dict[str, Any] = {"area": raw["area"]}
    good = sorted((row for row in rows if _good(row)), key=lambda r: r[:2]) if isinstance(rows, list) else []
    if good:
        out["rows"] = good[-PARTS * (KEEP_DAYS + 1) :]
    times = [ts for ts in missed if _finite(ts) and 0 < ts < 1e11] if isinstance(missed, list) else []
    if times:
        out["missed"] = sorted(times)[-MAX_MISSED:]
    for key in ("moved", "heard"):
        if _finite(raw.get(key)) and 0 < raw[key] < 1e11:
            out[key] = raw[key]
    return out


def _row(store: dict, ts: float, tz: tzinfo) -> list[int]:
    day, part = slot(ts, tz)
    rows = store.setdefault("rows", [])
    for row in reversed(rows):
        if row[0] == day and row[1] == part:
            return row
    new = [day, part, 0, 0, 0, 0, 0]
    rows.append(new)
    rows.sort(key=lambda r: (r[0], r[1]))
    oldest = rows[-1][0] - KEEP_DAYS
    while rows[0][0] < oldest:
        rows.pop(0)
    return new


def _took(store: dict, ts: float, tz: tzinfo) -> None:
    row = _row(store, ts, tz)
    row[2] += 1
    row[3] += 1


def settle(store: dict, now: float) -> None:
    """The open chance is missed once its time is up."""
    state = store.get("now") or {}
    if state.get("open") and now > state["last"] + NEAR_SECONDS:
        state["open"] = False
        state["wait"] = [*state.get("wait", []), state["last"]][-MAX_MISSED:]


def chance(store: dict, now: float, tz: tzinfo) -> None:
    """Another device in the area noticed somebody just now."""
    settle(store, now)
    state = store.setdefault("now", {})
    if state.get("last") is not None and now < state["last"] + HOUR:
        return
    state["last"] = now
    if state.get("on") is not None or now - store.get("moved", 0) <= NEAR_SECONDS:
        _took(store, now, tz)
    else:
        state["open"] = True


def heard(store: dict, now: float) -> None:
    """The sensor sent something itself: what it missed since the last time it really missed."""
    settle(store, now)
    state = store.setdefault("now", {})
    wait = state.pop("wait", None)
    if wait and now - store.get("heard", 0) <= HEARD_SECONDS:
        store["missed"] = [*store.get("missed", []), *wait][-MAX_MISSED:]
    store["heard"] = now


def _moved(store: dict, now: float, tz: tzinfo) -> None:
    """Motion was seen: the run of missed chances ends here and becomes part of what is usual."""
    state = store["now"]
    if state.pop("open", False):
        _took(store, state["last"], tz)
    missed = store.pop("missed", [])
    for ts in missed:
        _row(store, ts, tz)[2] += 1
    if missed:
        # Capped: a blind spell must make it more careful, not switch the check off for weeks.
        row = _row(store, now, tz)
        row[4] = max(row[4], min(len(missed), MAX_RUN))
    store["moved"] = now


def motion(store: dict, on: bool, now: float, tz: tzinfo) -> bool:
    """The sensor said whether it sees motion. True when that ended a run of missed chances."""
    settle(store, now)
    state = store.setdefault("now", {})
    since = state.get("on")
    ended = False
    if on and since is None:
        ended = bool(store.get("missed"))
        _moved(store, now, tz)
        state["on"] = now
    elif not on:
        if since is not None:
            row = _row(store, since, tz)
            row[5] += 1
            row[6] = max(row[6], round(now - since))
            store["moved"] = now
        state["on"] = None
    return ended


def unheard(store: dict) -> None:
    """The sensor, or everything, can't be heard: what isn't settled yet will never be known."""
    store.pop("now", None)


def _rate(rows: list[list[int]]) -> float:
    total = sum(row[2] for row in rows)
    return sum(row[3] for row in rows) / total if total else 0.0


def assess(store: dict, now: float, tz: tzinfo, quiet_since: float | None = None) -> dict[str, Any]:
    """How the sensor is doing: {"state", "days", "chances", "need_days", "need_chances", "missed", "moved"} and,
    once learned, "rate" (percent of the chances it usually takes). States: "learning", "loose" (it often sees
    nothing when others do), "ok", "blind", and "stuck" with "on_since". `quiet_since`: since when no other
    device in the area noticed anybody."""
    rows = store.get("rows") or []
    missed = store.get("missed") or []
    used = [row for row in rows if row[2]]
    out: dict[str, Any] = {
        "state": "learning",
        "days": len({row[0] for row in used}),
        "chances": sum(row[2] for row in used),
        "need_days": MIN_DAYS,
        "need_chances": MIN_CHANCES,
        "missed": len(missed),
        "moved": store.get("moved"),
    }
    on = (store.get("now") or {}).get("on")
    clears = [row for row in rows if row[5]]
    if (
        on is not None
        and now - on >= STUCK_SECONDS
        and quiet_since is not None
        and now - quiet_since >= STUCK_SECONDS
        # A sensor that isn't heard from repeats nothing.
        and now - store.get("heard", 0) <= HEARD_SECONDS
        and len({row[0] for row in clears}) >= MIN_DAYS
        and sum(row[5] for row in clears) >= MIN_CLEARS
        and max(row[6] for row in clears) <= STUCK_USUAL
    ):
        return {**out, "state": "stuck", "on_since": on}
    if out["days"] < MIN_DAYS or out["chances"] < MIN_CHANCES:
        return out
    rate = _rate(used)
    out["rate"] = round(rate * 100)
    if rate < MIN_RATE:
        return {**out, "state": "loose"}
    out["state"] = "ok"
    run = max(row[4] for row in rows)
    if (
        len(missed) < max(MIN_MISSES, 2 * run + 1)
        or missed[-1] - missed[0] < SPAN_SECONDS
        or slot(missed[0], tz)[0] == slot(missed[-1], tz)[0]
    ):
        return out
    by_part: dict[int, float] = {}
    for part in range(PARTS):
        mine = [row for row in used if row[1] == part]
        enough = len(mine) >= PART_DAYS and sum(row[2] for row in mine) >= PART_CHANCES
        by_part[part] = min(MAX_RATE, _rate(mine) if enough else rate)
    odds = math.prod(1 - by_part[slot(ts, tz)[1]] for ts in missed)
    if odds <= MAX_ODDS:
        out["state"] = "blind"
    return out
