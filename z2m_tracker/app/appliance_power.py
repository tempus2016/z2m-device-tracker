"""What is plugged in: learns an appliance's own normal power from its metering plug and spots a lasting change.

Pure functions, no I/O and no clock. The user says what is plugged in; each marked outlet of a plug has one entry
in record["appliance"], keyed by the end of its reading's name ("" for power, "_left" for power_left):

  kind, label, since           what the user picked, their own name for it, and when learning started
  at, w                        the last message and the power it carried
  side, from, flip             running or not (None: unknown), since when, and when the power crossed to the
                               other side of the line. A crossing counts once it has held for the kind's hold
  seen_from                    the start of this spell was seen, so its length is known
  ws                           energy (Ws) used in this run
  blocks                       one row per 6 hours, KEEP_DAYS days: [start, seconds heard, Ws, seconds running,
                               Ws while running, runs begun, longest run ended, longest pause ended]
  runs                         a machine that is used in runs: the last MAX_RUNS as [start, seconds, Ws]

The work for one message is the same small sum however often a plug sends, and an entry stays under about 7 kB.
There is no power history behind it: a power reading counts until the next message, for at most GAP seconds.
A longer silence is unknown time, and so is time the outlet is switched off: neither is counted, and the spell
going on starts over. The entry is saved with the device, so a restart keeps it, except for what the plug sent
while the app was stopped (and up to 10 minutes more after a power cut).

What is judged depends on the kind (KINDS). A state is only given on the appliance's own normal, never on a
fixed wattage, and only when it lasts:

  nonstop  running for at least 24 hours (a pump and a machine 6), and 3 times its usual longest run
  stopped  no power for at least 6 hours (always on: 2), and 3 times its usual longest pause
  high     both of the last two days well above the normal of the days before; for a machine, each of its last
           3 runs well above the runs before

Normal is the middle value of up to KEEP_DAYS days, so a change that stays becomes the new normal by itself once
it makes up about half of what is known.
"""

from __future__ import annotations

import math
from statistics import median
from typing import Any, NamedTuple

from stuck import KEY_RE

HOUR = 3600
DAY = 86400
BLOCK = 6 * HOUR
KEEP_DAYS = 28
GAP = 2 * HOUR
MAX_WATTS = 100_000
MAX_LABEL = 40
MAX_OUTLETS = 8
MAX_RUNS = 40
MIN_RUN = 300  # shorter than this isn't a wash
# A day counts when it was heard for this long, and for the power while running, when it ran this long.
DAY_SEEN = 12 * HOUR
DAY_RUN = 1800
NEED_DAYS = 7
SPELL_DAYS = 5
NEED_RUNS = 8
LAST_RUNS = 3
TIMES_LONGER = 3
HIGH_SHARE = 1.5
HIGH_WATTS = 5
HIGH_SPREAD = 4
RUN_TOP = 1.25
# A reading that holds one value to the last digit this long while it "runs" isn't a running motor.
FLAT = 6 * HOUR


class Kind(NamedTuple):
    way: str  # cycle: switches itself on and off; runs: used in runs; steady: always draws; level: only how much
    line: float  # watts from which it counts as running
    hold: int  # seconds a crossing must last
    nonstop: int | None  # the shortest run that can be "never stops"
    stopped: int | None  # the shortest pause that can be "stopped"


KINDS = {
    "fridge": Kind("cycle", 10, 60, 24 * HOUR, 6 * HOUR),
    "freezer": Kind("cycle", 10, 60, 24 * HOUR, 6 * HOUR),
    "pump": Kind("cycle", 10, 60, 6 * HOUR, 6 * HOUR),
    # Machines pause in the middle of a programme: soaking, draining, drying without heat.
    "washing_machine": Kind("runs", 10, 900, 6 * HOUR, None),
    "dishwasher": Kind("runs", 10, 900, 6 * HOUR, None),
    "dryer": Kind("runs", 10, 900, 6 * HOUR, None),
    # How long a heater runs follows the weather, so only its power while on is judged.
    "heater": Kind("level", 10, 60, None, None),
    "always_on": Kind("steady", 0.5, 60, None, 2 * HOUR),
    "other": Kind("level", 5, 60, None, None),
}
# States that are a problem, and the kinds for which they are more than a note.
PROBLEMS = ("nonstop", "stopped", "high")
SERIOUS = {"nonstop": ("fridge", "freezer", "pump"), "stopped": ("fridge", "freezer", "always_on")}


def _num(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def check(kind: Any, label: Any = None) -> tuple[dict | None, str | None]:
    """({"kind", "label"}, error) from user input; no kind clears the mark."""
    if kind in (None, ""):
        return None, None
    if not isinstance(kind, str) or kind not in KINDS:
        return None, "Unknown kind of appliance"
    if label is not None and not isinstance(label, str):
        return None, "The name must be text"
    text = " ".join("".join(c if c.isprintable() else " " for c in label or "").split())
    if len(text) > MAX_LABEL:
        return None, f"The name can be at most {MAX_LABEL} characters"
    return {"kind": kind, "label": text}, None


def start(mark: dict, now: float) -> dict:
    """A new entry that has learned nothing yet."""
    return {"kind": mark["kind"], "label": mark["label"], "since": int(now), "side": None, "blocks": [], "runs": []}


def _rows(raw: Any, width: int, keep: int) -> list[list]:
    if not isinstance(raw, list):
        return []
    good = [list(r) for r in raw if isinstance(r, list) and len(r) == width and all(_num(v) and v >= 0 for v in r)]
    return sorted(good, key=lambda r: r[0])[-keep:]


def clean(raw: Any, now: float | None = None) -> dict[str, dict]:
    """The marks from saved data or a settings file; anything malformed is left out."""
    out: dict[str, dict] = {}
    for outlet, value in (raw if isinstance(raw, dict) else {}).items():
        if not isinstance(value, dict) or not KEY_RE.match(f"power{outlet}") or len(out) >= MAX_OUTLETS:
            continue
        mark, error = check(value.get("kind"), value.get("label"))
        if error or not mark:
            continue
        since = value.get("since")
        entry = start(mark, since if _num(since) else now or 0)
        entry["blocks"] = _rows(value.get("blocks"), 8, KEEP_DAYS * 4)
        entry["runs"] = _rows(value.get("runs"), 3, MAX_RUNS)
        for key in ("at", "w"):
            if _num(value.get(key)):
                entry[key] = value[key]
        if isinstance(value.get("side"), bool) and all(_num(value.get(k)) for k in ("at", "w", "from")):
            entry.update(side=value["side"], seen_from=bool(value.get("seen_from")))
            entry["from"] = value["from"]
            entry["flip"] = value["flip"] if _num(value.get("flip")) else None
            entry["ws"] = value["ws"] if _num(value.get("ws")) else 0
        if value.get("off") is True:
            entry["off"] = True
        out[outlet] = entry
    return out


def _block(entry: dict, now: float) -> list:
    begin = int(now // BLOCK * BLOCK)
    blocks = entry["blocks"]
    if not blocks or blocks[-1][0] < begin:
        if blocks:
            blocks[-1] = [round(v) for v in blocks[-1]]
        blocks.append([begin, 0, 0, 0, 0, 0, 0, 0])
        while blocks[0][0] <= begin - KEEP_DAYS * DAY:
            del blocks[0]
    return blocks[-1]


def _turn(entry: dict, now: float) -> None:
    """The crossing held: end the spell where the power crossed and begin the next one there."""
    row, length = _block(entry, now), entry["flip"] - entry["from"]
    ended_run = entry["side"]
    if entry.get("seen_from"):
        slot = 6 if ended_run else 7
        row[slot] = max(row[slot], round(length))
        if ended_run and KINDS[entry["kind"]].way == "runs" and length >= MIN_RUN:
            entry["runs"] = [*entry["runs"], [int(entry["from"]), round(length), round(entry["ws"])]][-MAX_RUNS:]
    if not ended_run:
        row[5] += 1
    entry.update(side=not ended_run, flip=None, seen_from=True)
    entry["from"] = now if length < 0 else entry["from"] + length
    if ended_run:
        entry["ws"] = 0


def pause(entry: dict) -> None:
    """Nothing is known from here on: the spell going on is forgotten, what was learned stays."""
    entry.update(side=None, flip=None, ws=0)
    entry.pop("at", None)


def observe(entry: dict, watts: Any, on: bool | None, now: float) -> None:
    """Note one message: the power it carries and whether the outlet is on (None: it has no switch)."""
    if not _num(watts) or abs(watts) > MAX_WATTS:
        return
    watts = round(max(0.0, float(watts)), 2)
    kind = KINDS[entry["kind"]]
    at = entry.get("at")
    gap = now - at if _num(at) else None
    if gap is not None and not 0 <= gap <= GAP:
        pause(entry)
        gap = None
    if gap and entry["side"] is not None:
        used, row = entry["w"] * gap, _block(entry, now)
        row[1] += round(gap, 1)
        row[2] += round(used, 1)
        if entry["w"] >= kind.line:
            row[3] += round(gap, 1)
            row[4] += round(used, 1)
        if entry["side"] or entry["flip"] is not None:
            entry["ws"] = round(entry["ws"] + used, 1)
        if entry["flip"] is not None and now - entry["flip"] >= kind.hold:
            _turn(entry, now)
    if on is False:
        # Switched off after the programme ended but before the pause was long enough: that run is known.
        if entry["side"] and entry["flip"] is not None and kind.way == "runs":
            _turn(entry, now)
        pause(entry)
        entry.update(off=True, w=watts)
        return
    entry.pop("off", None)
    running = watts >= kind.line
    if entry["side"] is None:
        entry.update(side=running, flip=None, ws=0, seen_from=False)
        entry["from"] = now
    elif running == entry["side"]:
        entry["flip"] = None
        if not running:
            entry["ws"] = 0
    elif entry["flip"] is None:
        entry["flip"] = now
    entry.update(at=now, w=watts)


def _days(blocks: list[list], now: float) -> list[list]:
    """The blocks added up in days counted back from now, newest first; the longest spells are the longest."""
    days: dict[int, list] = {}
    newest = now // BLOCK
    for row in blocks:
        back = int(newest - row[0] // BLOCK) // 4
        if back < 0:
            continue
        day = days.setdefault(back, [back, 0, 0, 0, 0, 0, 0, 0])
        for n in range(1, 6):
            day[n] += row[n]
        for n in (6, 7):
            day[n] = max(day[n], row[n])
    return [days[k] for k in sorted(days)]


def _high(values: list[float]) -> float:
    """Clearly above these values: half as much again, 5 W more, and outside how much they usually differ."""
    middle = median(values)
    spread = median(abs(v - middle) for v in values)
    return max(middle * HIGH_SHARE, middle + HIGH_WATTS, middle + HIGH_SPREAD * spread)


def _top(values: list[float]) -> float:
    """The usual longest: 8 of 10 are at most this, so one long run after the shopping doesn't set it."""
    ordered = sorted(values)
    return ordered[max(0, math.ceil(len(ordered) * 0.8) - 1)]


def _spell(entry: dict, kind: Kind, now: float) -> dict | None:
    """{"state", "seconds", "usual"} when the spell going on is far longer than its usual ones."""
    side = entry["side"]
    least = kind.nonstop if side else kind.stopped
    # A crossing that has not held yet: about to end, so nothing to report.
    if side is None or least is None or entry["flip"] is not None:
        return None
    seconds = now - entry["from"]
    if seconds < least:
        return None
    if kind.way == "runs":
        if len(entry["runs"]) < NEED_RUNS:
            return None
        usual = _top([r[1] for r in entry["runs"]])
    else:
        # Only the days before this spell say what is usual.
        before = [r for r in entry["blocks"] if r[0] + BLOCK <= entry["from"]]
        days = [d for d in _days(before, entry["from"]) if d[1] >= DAY_SEEN]
        # It must have done the other thing: stopped now and then, or run at all.
        good = [d for d in days if (d[5] and d[6] if side else d[3])]
        if len(good) < SPELL_DAYS or len(good) * 2 < len(days):
            return None
        usual = _top([d[6 if side else 7] for d in good])
    if seconds < TIMES_LONGER * usual:
        return None
    return {"state": "nonstop" if side else "stopped", "seconds": int(seconds), "usual": int(usual)}


def assess(entry: dict, now: float, flat_since: float | None = None) -> dict[str, Any]:
    """How the appliance is doing: its state and what was learned (see above).

    flat_since: since when the plug has sent the very same power, if known.
    Besides PROBLEMS the state is off (outlet switched off), silent (no message for GAP), waiting (no reading yet), frozen (it seems
    to run on and on, but the power reading doesn't move at all), learning or ok.
    """
    kind = KINDS[entry["kind"]]
    out: dict[str, Any] = {"kind": entry["kind"], "label": entry["label"], "way": kind.way, "since": entry["since"]}
    days = [d for d in _days(entry["blocks"], now) if d[1] >= DAY_SEEN]
    by_level = kind.way == "level"
    judged = [d for d in days if d[3] >= DAY_RUN] if by_level else days
    if kind.way == "runs":
        have, need = len(entry["runs"]), NEED_RUNS
    else:
        have, need = len(judged), NEED_DAYS
    out.update(have=min(have, need), need=need)
    old = [d for d in days if d[0] > 1] or days
    seen, used, ran, ran_used, begun = (sum(d[n] for d in old) for n in range(1, 6))
    if kind.way != "steady" and ran:
        out["running_w"] = round(ran_used / ran, 1)
    if kind.way != "steady" and seen - ran >= HOUR:
        out["idle_w"] = round(max(0.0, used - ran_used) / (seen - ran), 1)
    if seen and kind.way in ("cycle", "steady"):
        out["mean_w"] = round(used / seen, 1)
    if seen and kind.way == "cycle":
        out["share"] = round(ran / seen * 100)
        # More than one a day, or "every 40 hours" would be read off two pumps of water.
        if begun >= len(old):
            out["cycle"] = round(seen / begun)
    if kind.way == "runs" and entry["runs"]:
        known = entry["runs"][:-LAST_RUNS] if have >= need else entry["runs"]
        out["run_s"] = round(median(r[1] for r in known))
        out["run_kwh"] = round(median(r[2] for r in known) / 3.6e6, 2)
    if entry.get("off"):
        return {**out, "state": "off"}
    at = entry.get("at")
    if now - (at if _num(at) else entry["since"]) > GAP:
        return {**out, "state": "silent"}
    if not _num(at) or entry["side"] is None:
        # Just set up, or back after a break: nothing is wrong, the first reading hasn't come yet.
        return {**out, "state": "learning" if have < need else "waiting"}
    out["now_w"] = round(entry["w"], 1)
    if have < need:
        return {**out, "state": "learning"}
    spell = _spell(entry, kind, now)
    if spell and spell["state"] == "nonstop" and _num(flat_since) and now - flat_since >= FLAT:
        return {**out, "state": "frozen"}
    if spell:
        return {**out, **spell}
    if kind.way == "runs":
        last = [r[2] / 3.6e6 for r in entry["runs"][-LAST_RUNS:]]
        before = [r[2] / 3.6e6 for r in entry["runs"][:-LAST_RUNS]]
        # Programmes differ: each of the last runs must beat what 8 of 10 earlier ones used.
        if min(last) >= max(_top(before) * RUN_TOP, median(before) * HIGH_SHARE, 0.05):
            return {**out, "state": "high", "value": round(median(last), 2), "normal": round(median(before), 2)}
        return {**out, "state": "ok"}
    pick = (lambda d: d[4] / d[3]) if by_level else (lambda d: d[2] / d[1])
    recent, before = judged[:2], [pick(d) for d in judged[2:]]
    if recent[1][0] <= 2 and min(pick(d) for d in recent) >= _high(before):
        value = sum(pick(d) for d in recent) / 2
        return {**out, "state": "high", "value": round(value, 1), "normal": round(median(before), 1)}
    return {**out, "state": "ok"}
