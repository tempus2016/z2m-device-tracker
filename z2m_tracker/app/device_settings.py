"""A device's own settings: which changed by themselves, and which can be copied to another device.

Pure functions, no tracker state. The settings are the config exposes of a Zigbee2MQTT definition
(tracker_base._setting_specs): plain values that are both reported and settable, at most 40 a device.

What counts as drift
--------------------
The remembered value of a setting is its baseline. A new value replaces it without a word when someone asked
for it: a set command for that setting, from Shepherd, Home Assistant or an automation. Zigbee2MQTT's own page
sends no command on the broker, so a value that changes without one is listed as drift only when there is a
reason to think the device lost it:

- it changed within a few hours of the device being paired again or getting new firmware, or minutes after it
  came back on the network or Shepherd was asked to check it ("window"), or
- two or more settings changed in one message ("reset").

Any other single change is taken as the new normal, as someone changing one thing by hand looks just like it.
A setting that keeps changing by itself (a countdown) is live and is left out, and so is a device's first day.
Only the old values of listed settings are stored, so a device that keeps its settings costs nothing.
"""

from __future__ import annotations

import re
from typing import Any

from tracker_base import setting_fits

# Why a setting was watched, and for how many seconds after it happened.
WINDOWS = {"rejoined": 6 * 3600, "firmware": 6 * 3600, "restarted": 600, "check": 600}
RESET_KEYS = 2
# A command explains any value for this long, and the very value it asked for much longer (a sleeping device).
COMMAND_ANY = 60
COMMAND_SAME = 86400
# The first day of a device is setting it up.
NEW_DEVICE = 86400
# This many changes by itself, each within a week of the last: a live value, not a setting.
LIVE_MOVES = 3
LIVE_GAP = 7 * 86400

# Values that change in normal use, whatever the definition calls them.
LIVE_RE = re.compile(r"^(state|brightness|color|position|tilt)(_|$)|countdown|timer|remaining|setpoint|_left$|elapsed")
# Never sent: these make the device do something.
ACTION_RE = re.compile(
    r"^(alarm|siren|warning|squawk|strobe|open|close|stop|start|run|move|test|refresh)$"
    r"|(^|_)(trigger|boost|feed|unlock)(_|$)"
)
# Never sent to a cover: they move it, or change where it stops.
COVER_RE = re.compile(r"motor|calibrat|limit|direction|revers|invert|position|travel|tilt|speed|stroke")
# Set for one unit, wrong on another.
UNIT_RE = re.compile(r"calibration|offset|compensation|correction")


def kind(exposes: Any) -> str | None:
    """ "lock" or "cover" for a device that moves something. A child lock is a lock in Zigbee2MQTT too."""
    for item in exposes if isinstance(exposes, list) else []:
        if not isinstance(item, dict):
            continue
        if item.get("type") == "cover":
            return "cover"
        if item.get("type") == "lock":
            names = [f.get("property") for f in item.get("features") or [] if isinstance(f, dict)]
            if not names or any("child" not in str(name) for name in names):
                return "lock"
    return None


def same(a: Any, b: Any) -> bool:
    return a == b or str(a).strip().lower() == str(b).strip().lower()


def live(key: str, moves: Any, now: float) -> bool:
    """Whether this setting changes in normal use, by its name or by what it did."""
    if LIVE_RE.search(key):
        return True
    seen = moves.get(key) if isinstance(moves, dict) else None
    return bool(seen) and seen[0] >= LIVE_MOVES and now - seen[1] < LIVE_GAP


def moved(moves: dict, key: str, now: float) -> None:
    """Count a change nobody asked for."""
    seen = moves.get(key)
    count = seen[0] if seen and now - seen[1] < LIVE_GAP else 0
    moves[key] = [min(count + 1, LIVE_MOVES), now]


def explained(command: tuple | None, value: Any, now: float) -> bool:
    """Whether a set command (value, when) asked for this value."""
    if command is None:
        return False
    age = now - command[1]
    return age < COMMAND_ANY or (age < COMMAND_SAME and same(command[0], value))


def window(watch: Any, now: float) -> str | None:
    """Why the device's settings are watched right now, or None."""
    if not isinstance(watch, dict) or watch.get("why") not in WINDOWS:
        return None
    return watch["why"] if 0 <= now - (watch.get("at") or 0) < WINDOWS[watch["why"]] else None


def blocked(key: str, device_kind: str | None, copying: bool = False) -> str | None:
    """Why Shepherd doesn't send this setting: "lock", "moves", "action" or, for a copy, "unit"."""
    if device_kind == "lock":
        return "lock"
    if device_kind == "cover" and COVER_RE.search(key):
        return "moves"
    if ACTION_RE.search(key) or LIVE_RE.search(key):
        return "action"
    return "unit" if copying and UNIT_RE.search(key) else None


def fitting(values: dict, specs: dict) -> tuple[dict, list[str]]:
    """The values a device with these settings accepts, and the names of the rest."""
    fits = {k: v for k, v in values.items() if k in specs and setting_fits(specs[k], v)}
    return fits, [k for k in values if k not in fits]
