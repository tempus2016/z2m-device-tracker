"""Bluetooth coverage per room, and whether another proxy would help.

Pure functions, no I/O, no clock, no lock (tracker_bt_coverage.py has those).

What the readings are
---------------------
Home Assistant gives one receiver per device: the one it uses now. It only moves a device to another
receiver when that one is much stronger (16 dB in habluetooth's ADV_RSSI_SWITCH_THRESHOLD, plus a margin
against going back and forth). So a receiver that isn't named here can still hear the device. Nothing in
this module says a receiver can't hear something, only that Home Assistant didn't use it.

record["bluetooth"]["levels"] is {day: {receiver: {dBm: readings}}}, at most one reading a minute, kept
for KEEP_DAYS days. Every value is counted, so the middle one (median) is exact: one bad minute, or a
door left open for an hour, changes nothing.

What counts
-----------
- A device is judged from MIN_DAYS days and MIN_READINGS readings.
- Readings through a receiver that is offline or gone are left out: they say nothing about now. Those
  through a proxy's earlier address are its own ("was", see bluetooth.update_receivers).
- Days before the newest receiver was added are left out: they show the home without it.
- A device whose signal swings SWING_DB or more (between its 10 % and 90 % readings) is carried around
  and counts in no room. The user's own choice ("in" or "out") goes first.
- A device without an area is judged but never counts towards a room, and gets no placement advice.
"""

from __future__ import annotations

from collections import Counter
from datetime import date, datetime, timedelta, timezone
from math import ceil
from statistics import median
from typing import Any

import bluetooth as bt

KEEP_DAYS = 7
MIN_DAYS = 3
MIN_READINGS = 100
# At or under this middle value a device is weak: the limit of the weak signal check.
WEAK_DBM = bt.WEAK_DBM
SWING_DB = 25
# A receiver is worth naming as the only one from this many devices.
DEPENDS_MIN = 3
# A proxy Home Assistant used for less than this share of the readings adds little.
IDLE_SHARE = 0.02
IDLE_DAYS = 7
IDLE_MIN_DEVICES = 3
DAY = 86400
CHOICES = ("auto", "in", "out")


# ------------------------------------------------------------------ the stored readings
def add_level(levels: Any, at: float, source: str, rssi: float) -> dict:
    """One reading added, days older than KEEP_DAYS dropped."""
    day = bt._day(at)
    cut = bt._day(at - (KEEP_DAYS - 1) * DAY)
    out = {d: v for d, v in levels.items() if d >= cut and isinstance(v, dict)} if isinstance(levels, dict) else {}
    today = dict(out.get(day) or {})
    row = dict(today[source]) if isinstance(today.get(source), dict) else {}
    value = str(round(rssi))
    row[value] = row.get(value, 0) + 1
    today[source] = row
    out[day] = today
    return out


def _counts(levels: Any, alias: dict[str, str], first: str, last: str) -> dict[str, dict[str, Counter]]:
    """{receiver: {day: Counter(dBm)}} for the receivers in use (`alias` maps every address one has had)."""
    out: dict[str, dict[str, Counter]] = {}
    for day, rows in levels.items() if isinstance(levels, dict) else []:
        if not isinstance(rows, dict) or not first <= day <= last:
            continue
        for source, row in rows.items():
            receiver = alias.get(source)
            if receiver is None or not isinstance(row, dict):
                continue
            for value, n in row.items():
                try:
                    dbm, times = int(value), int(n)
                except (TypeError, ValueError):
                    continue
                if times > 0:
                    out.setdefault(receiver, {}).setdefault(day, Counter())[dbm] += times
    return out


def _at_share(counts: Counter, share: float) -> int:
    """The value that `share` of the readings are at or under."""
    need, seen = share * counts.total(), 0
    for value in sorted(counts):
        seen += counts[value]
        if seen >= need:
            return value
    return max(counts)


def _ready_on(days: int, readings: int, today: date) -> str | None:
    """The day a device will have enough readings, or None when it never will at this pace."""
    if not days or not readings:
        return None
    pace = readings / days
    if pace * KEEP_DAYS < MIN_READINGS:
        return None
    wait = max(MIN_DAYS - days, ceil((MIN_READINGS - readings) / pace), 1)
    return (today + timedelta(days=wait)).isoformat()


def judge_device(device: dict, alias: dict[str, str], first: str, today: date) -> dict:
    """One device: {"ieee", "area", "state", "level", "swing", "readings", "days", "ready_on", "heard"}.

    state: "good", "weak", "few" (not enough yet), "moves" or "out" (left out by the user). heard: the
    receivers Home Assistant used, most used first, each with its share and middle value.
    """
    found = _counts(device.get("levels"), alias, first, today.isoformat())
    every: Counter = Counter()
    heard, days = [], set()
    for receiver, by_day in found.items():
        counts = sum(by_day.values(), Counter())
        every += counts
        days |= set(by_day)
        heard.append({"source": receiver, "readings": counts.total(), "level": _at_share(counts, 0.5)})
    readings = every.total()
    for row in heard:
        row["share"] = round(row["readings"] / readings, 3)
    heard.sort(key=lambda r: (-r["readings"], r["source"]))
    out = {
        "ieee": device["ieee"],
        "area": device.get("area") or None,
        "choice": device.get("choice") if device.get("choice") in CHOICES else "auto",
        "readings": readings,
        "days": len(days),
        "level": _at_share(every, 0.5) if readings else None,
        "swing": _at_share(every, 0.9) - _at_share(every, 0.1) if readings else None,
        "ready_on": None,
        "heard": heard,
    }
    enough = len(days) >= MIN_DAYS and readings >= MIN_READINGS
    if out["choice"] == "out":
        out["state"] = "out"
    elif not enough:
        out["state"] = "few"
        out["ready_on"] = _ready_on(len(days), readings, today)
    elif out["choice"] == "auto" and out["swing"] >= SWING_DB:
        out["state"] = "moves"
    else:
        out["state"] = "weak" if out["level"] <= WEAK_DBM else "good"
    return out


# ------------------------------------------------------------------ rooms
def _judged(rows: list[dict]) -> list[dict]:
    return [r for r in rows if r["state"] in ("good", "weak")]


def _main(rows: list[dict]) -> str | None:
    """The receiver most of these devices are heard through."""
    mains = Counter(r["heard"][0]["source"] for r in rows if r["heard"])
    return min(mains, key=lambda s: (-mains[s], s)) if mains else None


def _room(area: str | None, rows: list[dict], receivers: list[dict]) -> dict:
    """One area. state: "weak" (at least half of what was judged), "some_weak", "one" (every device only
    ever through the same receiver, with others to choose from), "good", "few" or "none" (nothing counts here)."""
    judged = _judged(rows)
    weak = [r for r in judged if r["state"] == "weak"]
    only = {h["source"] for r in judged for h in r["heard"]}
    counted = [r for r in rows if r["state"] in ("good", "weak", "few")]
    if not counted:
        state = "none"
    elif not judged or len(judged) * 2 < len(counted):
        state = "few"
    elif len(weak) * 2 >= len(judged):
        state = "weak"
    elif weak:
        state = "some_weak"
    elif len(only) == 1 and len(receivers) > 1:
        state = "one"
    else:
        state = "good"
    order = {"weak": 0, "good": 1, "few": 2, "moves": 3, "out": 4}
    rows = sorted(rows, key=lambda r: (order[r["state"]], r["level"] if r["level"] is not None else 0, r["ieee"]))
    return {
        "area": area,
        "state": state,
        "level": round(median(r["level"] for r in judged)) if judged else None,
        "judged": len(judged),
        "counted": len(counted),
        "weak": len(weak),
        "main": _main(judged),
        "receivers": [r["source"] for r in receivers if area and r.get("area") == area],
        "devices": rows,
    }


# ------------------------------------------------------------------ advice
def _room_advice(room: dict) -> dict | None:
    if room["state"] != "weak" or not room["area"]:
        return None
    weak = [r for r in room["devices"] if r["state"] == "weak"]
    # One device says as much about itself (its battery, a metal box) as about the room.
    kind = "one_device" if len(weak) == 1 else "has_receiver" if room["receivers"] else "add"
    return {
        "kind": kind,
        "area": room["area"],
        "n": len(weak),
        "of": room["judged"],
        # The best of them: all are at this value or lower.
        "level": max(r["level"] for r in weak),
        "source": _main(weak),
        "here": room["receivers"][0] if room["receivers"] else None,
        "devices": [r["ieee"] for r in weak],
    }


def _depends(rows: list[dict], receivers: list[dict]) -> list[dict]:
    """The receivers that are the only one Home Assistant used for DEPENDS_MIN devices or more."""
    if len(receivers) < 2:
        return []
    only: dict[str, list[str]] = {}
    for row in _judged(rows):
        if len(row["heard"]) == 1:
            only.setdefault(row["heard"][0]["source"], []).append(row["ieee"])
    return [
        {"kind": "depends", "source": source, "n": len(ieees), "devices": sorted(ieees)}
        for source, ieees in sorted(only.items(), key=lambda x: (-len(x[1]), x[0]))
        if len(ieees) >= DEPENDS_MIN
    ]


def _idle(rows: list[dict], receivers: list[dict], today: date, now: float) -> list[dict]:
    """Proxies Home Assistant hardly used in a full week. Never one that was new or away in that week or
    has a connection open now, and none at all while another receiver is out of connections."""
    enough = [r for r in rows if r["days"] >= MIN_DAYS and r["readings"] >= MIN_READINGS]
    if len(receivers) < 2 or len(enough) < IDLE_MIN_DEVICES or max(r["days"] for r in enough) < IDLE_DAYS:
        return []
    if any(r.get("slots") and r.get("free") == 0 for r in receivers):
        return []
    total = sum(r["readings"] for r in enough)
    out = []
    for receiver in receivers:
        busy = receiver.get("slots") and (receiver.get("free") or 0) < receiver["slots"]
        lately = max(bt._ts(receiver.get(key)) or 0 for key in ("added", "back"))
        if receiver.get("type") != "proxy" or receiver.get("online") is not True or busy:
            continue
        if now - lately < IDLE_DAYS * DAY:
            continue
        mine = [h for r in rows for h in r["heard"] if h["source"] == receiver["source"]]
        # The devices not judged yet, moving or left out count too: it may be there for them.
        if any(r["heard"] and r["heard"][0]["source"] == receiver["source"] for r in rows):
            continue
        share = sum(h["readings"] for h in mine) / total
        if share < IDLE_SHARE:
            out.append(
                {"kind": "idle", "source": receiver["source"], "share": share, "slots": receiver.get("slots") or None}
            )
    return out


def _verdict(rows: list[dict], receivers: list[dict], advice: list[dict]) -> str:
    """The answer in one word. "waiting" comes with no advice at all."""
    counted = [r for r in rows if r["state"] in ("good", "weak", "few")]
    judged = _judged(rows)
    if not receivers:
        return "no_receivers"
    if not counted:
        return "no_devices"
    if len(judged) * 2 < len(counted):
        return "waiting"
    if any(a["kind"] in ("add", "has_receiver") for a in advice):
        return "help"
    if any(r["state"] == "weak" for r in judged):
        return "single_weak"
    return "good" if len(judged) == len(counted) else "good_so_far"


# ------------------------------------------------------------------ all of it
def coverage(devices: list[dict], receivers: Any, areas: dict[str, str], now: float) -> dict:
    """The coverage card. devices: {"ieee", "area", "levels", "choice"}; receivers: the tracker's
    bt_receivers; areas: {receiver address: area name}."""
    today = datetime.fromtimestamp(now, tz=timezone.utc).date()
    stored = {s: r for s, r in receivers.items() if isinstance(r, dict)} if isinstance(receivers, dict) else {}
    away = []
    live = []
    for source, row in sorted(stored.items()):
        since = bt._ts(row.get("since"))
        # A restart of Home Assistant or the proxy is over in less than this.
        if row.get("online") is False and (since is None or now - since >= bt.OFFLINE_AFTER):
            away.append(source)
        else:
            live.append({**row, "source": source, "area": areas.get(source.upper())})
    alias: dict[str, str] = {}
    for row in live:
        alias.update({old: row["source"] for old in row.get("was") or [] if isinstance(old, str)})
    alias.update({row["source"]: row["source"] for row in live})
    added = max((bt._ts(r.get("added")) or 0 for r in live), default=0)
    first = max(bt._day(now - (KEEP_DAYS - 1) * DAY), bt._day(added))
    rows = [judge_device(d, alias, first, today) for d in devices]
    by_area: dict[str | None, list[dict]] = {}
    for row in rows:
        by_area.setdefault(row["area"], []).append(row)
    rooms = [_room(area, members, live) for area, members in by_area.items()]
    order = {"weak": 0, "some_weak": 1, "one": 2, "good": 3, "few": 4, "none": 5}
    # The line for devices without an area comes last.
    rooms.sort(key=lambda r: (r["area"] is None, order[r["state"]], str(r["area"] or "").casefold()))
    advice = [a for a in map(_room_advice, rooms) if a]
    verdict = _verdict(rows, live, advice)
    if verdict in ("waiting", "no_receivers", "no_devices"):
        advice = []
    else:
        advice.sort(key=lambda a: (a["kind"] == "one_device", -a["n"]))
        advice += _depends(rows, live) + _idle(rows, live, today, now)
    waiting = [r for r in rows if r["state"] == "few"]
    dates = sorted(r["ready_on"] for r in waiting if r["ready_on"])
    # The day enough devices can be judged for an answer: half of those that count.
    counted = len(_judged(rows)) + len(waiting)
    short = ceil(counted / 2) - len(_judged(rows))
    return {
        "verdict": verdict,
        "ready_on": dates[short - 1] if verdict == "waiting" and 0 < short <= len(dates) else None,
        "readings": sum(r["readings"] for r in rows),
        "days": max((r["days"] for r in rows), default=0),
        "since": first if added and first == bt._day(added) else None,
        "receivers": [
            {"source": r["source"], "type": r.get("type"), "area": r["area"], "slots": r.get("slots")} for r in live
        ],
        "away": away,
        "advice": advice,
        "rooms": rooms,
        "limits": {"days": MIN_DAYS, "readings": MIN_READINGS, "weak": WEAK_DBM, "swing": SWING_DB},
    }
