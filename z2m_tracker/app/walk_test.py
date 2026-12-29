"""Walk test: carry one device round the home and see where the network hears it.

Pure functions: no I/O, no clock, no lock (tracker_walk.py has those). The user taps the room they stand in,
a few readings are taken there, and each room gets a verdict.

Where a reading comes from (checked in the source of Zigbee2MQTT and zigbee-herdsman)
--------------------------------------------------------------------------------------
- Zigbee2MQTT adds "linkquality" to every state message. It is the value the coordinator's radio gave the
  last frame it received from the device, which is the last hop only ("lastHopLqi"). For a device behind a
  router that is the router's link to the coordinator, not the device's own.
- A mains device can be asked: the Ping action reads one attribute. The reply is timed, and Zigbee2MQTT
  publishes a state message with a new link quality for it, unless its last_seen setting is off.
- A sleeping device can't be asked. It is heard when it wakes up, so the user presses its button.

So whether a device answers is the better measure, and the signal comes second. A low signal alone never
makes a room "no answer": the device may still use the route it had in the room before.

Verdicts
--------
good  it answered (or was heard) and the signal isn't under the weak signal limit
weak  MISSED_WEAK or more answers didn't come ("missed"), or the middle signal reading is under the limit ("signal")
none  nothing was heard in this room
"""

from __future__ import annotations

import math
import re
from datetime import datetime
from statistics import median
from typing import Any

import device_settings
from safety_tests import ALARMS

ASK, WAIT = "ask", "wait"
MODES = (ASK, WAIT)
GOOD, WEAK, NONE = "good", "weak", "none"
VERDICTS = (GOOD, WEAK, NONE)
WHYS = ("ok", "answers", "signal", "missed", "none")

MAX_WALKS = 10
MAX_ROOMS = 40
MAX_LABEL = 60
MAX_READINGS = 20

# A walk ends by itself after this long, or when nobody looked at the page for IDLE.
LIMIT = 2 * 3600
IDLE = 1800
# Seconds from the end of one question to the next, and how long a room stays open.
ASK_EVERY = 4
ROOM_MAX = 600
# The page asks for news every few seconds. Without it for this long, nobody is looking: nothing is sent, and
# the open room has to be tapped again, as the phone may be in another one by then.
PAGE_GONE = 45
# Answers, given or missed, that settle a room; and readings of a device that can't be asked.
ENOUGH = {ASK: 5, WAIT: 3}
MISSED_WEAK = 2
# A device just plugged in needs a moment to rejoin: silence before its first answer is only "no answer"
# after this many questions and this long.
NONE_ASKS = 5
NONE_AFTER = 75
# One press of a button can send several messages.
SAME_PRESS = 1.5
# The device's own alerts are quiet for this long after the last sign of the walk, and after its end.
HOLD = 1800
HOLD_AFTER = 900

# Readings of a device that raises an alarm: not one to carry about, whatever else it is.
_ALARM_KEYS = frozenset({*ALARMS, "alarm", "siren", "warning", "squawk", "action_code"})
_ALARM_WORDS = re.compile(
    r"\b(siren|alarm|smoke|carbon monoxide|gas|leak(age)?|flood|keypad|lock|deadbolt|panic|sos)\b", re.IGNORECASE
)
_ID = re.compile(r"[0-9a-f]{12}")
_IEEE = re.compile(r"0x[0-9a-f]{16}")


def fixed(exposes: Any, *texts: Any) -> bool:
    """A lock, a cover, an alarm or a safety device, by its Zigbee2MQTT definition: not offered for carrying."""
    if device_settings.kind(exposes):
        return True
    for item in exposes if isinstance(exposes, list) else []:
        if isinstance(item, dict) and (item.get("name") in _ALARM_KEYS or item.get("property") in _ALARM_KEYS):
            return True
    return any(isinstance(text, str) and _ALARM_WORDS.search(text) for text in texts)


def room_label(value: Any) -> str | None:
    """A room name from a request, or None when there is nothing usable in it."""
    if not isinstance(value, str):
        return None
    text = " ".join("".join(c if c.isprintable() else " " for c in value).split())
    return text[:MAX_LABEL].strip() or None


def new_room(label: str, now: float) -> dict:
    """The open room. asked: questions that got a yes or no; missed: those without an answer after the first
    one came; tries: those without an answer before it."""
    return {"room": label, "at": int(now), "lqi": [], "last": 0.0, "ms": [], "missed": 0, "tries": 0, "paused": False}


def add_reading(room: dict, lqi: float, now: float) -> None:
    if room["lqi"] and now - room["last"] < SAME_PRESS:
        room["lqi"][-1] = lqi
    elif len(room["lqi"]) < MAX_READINGS:
        room["lqi"].append(lqi)
    room["last"] = now


def add_answer(room: dict, ms: float | None) -> None:
    """A reply after `ms` milliseconds, or None: no reply."""
    if ms is not None:
        room["ms"].append(ms)
    elif room["ms"]:
        room["missed"] += 1
    else:
        room["tries"] += 1


def _silent(room: dict) -> bool:
    return not room["ms"] and room["tries"] >= NONE_ASKS


def is_done(room: dict, mode: str, now: float) -> bool:
    if mode == WAIT:
        return len(room["lqi"]) >= ENOUGH[WAIT]
    if len(room["ms"]) + room["missed"] >= ENOUGH[ASK]:
        return True
    return _silent(room) and now - room["at"] >= NONE_AFTER


def judge(room: dict, mode: str, limit: float, parent: str | None) -> dict | None:
    """The result for a room, or None while it has nothing to go on."""
    lqi, ms = room["lqi"], room["ms"]
    level = round(median(lqi)) if lqi else None
    if not lqi and not ms:
        if mode == WAIT or not _silent(room):
            return None
        verdict, why = NONE, "none"
    elif room["missed"] >= MISSED_WEAK or (mode == ASK and _silent(room)):
        verdict, why = WEAK, "missed"
    elif level is not None and level < limit:
        verdict, why = WEAK, "signal"
    else:
        verdict, why = GOOD, "ok" if level is not None else "answers"
    # Silence before the first answer is the device rejoining, unless no answer came at all.
    missed = room["missed"] if ms else room["tries"]
    return {
        "room": room["room"],
        "at": room["at"],
        "verdict": verdict,
        "why": why,
        "lqi": level,
        "readings": len(lqi),
        "ms": round(median(ms)) if ms else None,
        "answered": len(ms),
        "asked": len(ms) + missed,
        "parent": parent,
    }


def unheard(room: dict, parent: str | None) -> dict:
    """The user pressed the button and nothing came."""
    empty = {"verdict": NONE, "why": "none", "lqi": None, "readings": 0, "ms": None, "answered": 0, "asked": 0}
    return {"room": room["room"], "at": room["at"], **empty, "parent": parent}


def put(rooms: list[dict], result: dict) -> list[dict]:
    """The rooms with this result: a room measured again keeps its newest one only."""
    name = result["room"].casefold()
    return [r for r in rooms if r["room"].casefold() != name] + [result]


def ranked(rooms: list[dict]) -> list[dict]:
    """Best to worst: the verdict, then the signal, then the time an answer takes."""

    def key(r: dict) -> tuple:
        lqi, ms = r["lqi"], r["ms"]
        return VERDICTS.index(r["verdict"]), -(lqi if lqi is not None else -1), ms if ms is not None else 1e9, r["room"]

    return sorted(rooms, key=key)


# ------------------------------------------------------------------ stored data


def _num(value: Any, top: float = 1e10) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and 0 <= value < top


def _ieee(value: Any) -> str | None:
    return value if isinstance(value, str) and _IEEE.fullmatch(value) else None


def _clean_rooms(raw: Any) -> list[dict]:
    out: list[dict] = []
    for r in raw if isinstance(raw, list) else []:
        if not isinstance(r, dict) or not (label := room_label(r.get("room"))) or not _num(r.get("at")):
            continue
        if r.get("verdict") not in VERDICTS or r.get("why") not in WHYS:
            continue
        row = {"room": label, "at": int(r["at"]), "verdict": r["verdict"], "why": r["why"]}
        for key in ("lqi", "ms"):
            row[key] = round(r[key]) if _num(r.get(key), 1e6) else None
        for key in ("readings", "answered", "asked"):
            row[key] = int(r[key]) if _num(r.get(key), 1e4) else 0
        out = put(out, {**row, "parent": _ieee(r.get("parent"))})
    return out[-MAX_ROOMS:]


def _clean_head(raw: Any) -> dict | None:
    if not isinstance(raw, dict) or not isinstance(raw.get("id"), str) or not _ID.fullmatch(raw["id"]):
        return None
    if not _ieee(raw.get("ieee")) or not isinstance(raw.get("net"), str) or raw.get("mode") not in MODES:
        return None
    return {
        "id": raw["id"],
        "ieee": raw["ieee"],
        "name": room_label(raw.get("name")) or raw["ieee"],
        "net": raw["net"][:200],
        "mode": raw["mode"],
        "rooms": _clean_rooms(raw.get("rooms")),
    }


def clean_walks(raw: Any) -> list[dict]:
    """The finished walks, oldest first."""
    out = []
    for w in raw if isinstance(raw, list) else []:
        head = _clean_head(w)
        if head and head["rooms"] and _num(w.get("from")) and _num(w.get("to")):
            out.append({**head, "from": int(w["from"]), "to": int(w["to"])})
    return out[-MAX_WALKS:]


def clean_running(raw: Any) -> dict | None:
    """The running walk. The room that was open has to be tapped again."""
    head = _clean_head(raw)
    if not head or not _num(raw.get("started")) or not _num(raw.get("touched")):
        return None
    room, label = raw.get("room"), None
    if isinstance(room, dict):
        label = room_label(room.get("room"))
    opened = {**new_room(label, raw["touched"]), "paused": True} if label else None
    return {**head, "started": int(raw["started"]), "touched": int(raw["touched"]), "room": opened}


def iso(at: float, tz: Any) -> str:
    return datetime.fromtimestamp(at, tz=tz).isoformat(timespec="seconds")
