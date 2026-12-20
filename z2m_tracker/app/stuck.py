"""Stuck measurements: a reading that used to change holds one value for days while the device keeps talking.

Typical cause: the device lost its reporting settings (or the meter inside failed), so Zigbee2MQTT keeps
republishing the last cached value, often 0, with every other message. Reconfigure usually fixes it.

Per device, record["stuck_watch"] holds one entry per watched key (saved with the history in /data):
  value, since, last, reports  the current run: its value, when it started, the last report, reports since
  first, changes, nonzero      learning: first seen, value changes seen, any non-zero value seen
  on, on_at, on_s, turns       load keys with a switch: last switch state and time, seconds switched on
                               and times switched on during the current run
  loaded                       reports with load (non-zero) while switched on
  seeded                       history from Home Assistant's long-term statistics has been read
  ha_varied                    those statistics show the reading used to change

Load readings (power, current, energy) sit at 0 whenever nothing draws power, so on a device with an
on/off switch they only count as stuck when the switch was on during the flat run, and the reading
showed load while on before. Voltage and temperature change by themselves and need no switch.
A load reading at 0 (or an energy total that stopped while its power reads 0) is left alone while another
meter reading of the device (voltage, or another outlet's load) keeps changing: the meter still reports,
so the outlet just has nothing, or too little to measure, plugged in, like a night light.
"""

from __future__ import annotations

import math
import re
from datetime import datetime
from typing import Any

DEFAULT_DAYS = 5
MAX_DAYS = 60
# Before a reading is judged it must have changed this often, over at least LEARN_SECONDS.
LEARN_CHANGES = 20
LEARN_SECONDS = 86400
# The flat run needs this many reports, the last one within ALIVE_SECONDS.
MIN_REPORTS = 20
ALIVE_SECONDS = 86400
# Load readings: switched on for this long in total, or switched on this often, during the flat run.
ON_SECONDS = 3600
ON_TURNS = 2
# Load seen while on, this many reports, before a switched-on zero means anything.
LOADED_REPORTS = 3
# A gap between two messages longer than this doesn't count as time switched on.
ON_GAP = 6 * 3600
MAX_COUNT = 1_000_000
# Home Assistant long-term statistics: days read, and days that must show change.
SEED_DAYS = 30
SEED_VARIED_DAYS = 3

LOAD_FAMILIES = ("power", "current", "energy")
TEMPERATURE_KEYS = ("temperature", "local_temperature")
# Channel suffixes Zigbee2MQTT uses on multi-gang devices; anything else ("power_factor",
# "current_position", "voltage_rms_b") is either not a measurement or too device-specific.
KEY_RE = re.compile(r"^(power|current|voltage|energy)(_(left|right|center|l[1-4]|[1-8]|[abc]|phase_[abc]))?$")


def watched(key: str) -> bool:
    return key in TEMPERATURE_KEYS or bool(KEY_RE.match(key))


def is_load(key: str) -> bool:
    match = KEY_RE.match(key)
    return bool(match) and match.group(1) in LOAD_FAMILIES


def _finite(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def switch_key(key: str, payload: dict) -> str | None:
    """The on/off state that goes with a load reading: state_left for power_left, else state."""
    match = KEY_RE.match(key)
    if not match or match.group(1) not in LOAD_FAMILIES:
        return None
    suffix = match.group(2) or ""
    for name in (f"state{suffix}", "state"):
        if isinstance(payload.get(name), str) and payload[name].upper() in ("ON", "OFF"):
            return name
    return None


def observe(store: dict, payload: dict, now: float) -> None:
    """Note one Zigbee2MQTT payload in the device's stuck_watch store."""
    for key, value in payload.items():
        if not watched(key) or not _finite(value):
            continue
        entry = store.get(key)
        if not isinstance(entry, dict):
            entry = store[key] = {
                "value": value,
                "since": now,
                "last": now,
                "reports": 0,
                "first": now,
                "changes": 0,
                "nonzero": value != 0,
            }
        switch = switch_key(key, payload)
        if switch is not None:
            # Time switched on since the last message belongs to the run that was going on.
            if entry.get("on") and _finite(entry.get("on_at")):
                gap = now - entry["on_at"]
                if 0 < gap <= ON_GAP:
                    entry["on_s"] = min(MAX_COUNT, float(entry.get("on_s", 0)) + gap)
        if entry.get("value") != value:
            entry.update(value=value, since=now, reports=0, on_s=0, turns=0)
            entry["changes"] = min(MAX_COUNT, int(entry.get("changes", 0)) + 1)
            if value != 0:
                entry["nonzero"] = True
        elif entry.get("last") != now:
            entry["reports"] = min(MAX_COUNT, int(entry.get("reports", 0)) + 1)
        entry["last"] = now
        if switch is not None:
            on = payload[switch].upper() == "ON"
            if on and entry.get("on") is False:
                entry["turns"] = min(MAX_COUNT, int(entry.get("turns", 0)) + 1)
            if on and value != 0:
                entry["loaded"] = min(MAX_COUNT, int(entry.get("loaded", 0)) + 1)
            entry["on"] = on
            entry["on_at"] = now


def _learned(entry: dict) -> bool:
    if entry.get("ha_varied"):
        return True
    since, first = entry.get("since"), entry.get("first")
    return (
        bool(entry.get("nonzero"))
        and int(entry.get("changes", 0)) >= LEARN_CHANGES
        and _finite(since)
        and _finite(first)
        and since - first >= LEARN_SECONDS
    )


def _idle(store: dict, key: str, entry: dict, now: float, days: int) -> bool:
    """A load reading that sits at 0 while the same meter keeps reporting changing values: nothing drawing."""
    match = KEY_RE.match(key)
    if not match or match.group(1) not in LOAD_FAMILIES:
        return False
    value = entry.get("value")
    if value != 0:
        power = store.get(f"power{match.group(2) or ''}")
        if match.group(1) != "energy" or not isinstance(power, dict) or power.get("value") != 0:
            return False
    since = entry.get("since")
    for other_key, other in store.items():
        if other_key == key or not KEY_RE.match(other_key) or not isinstance(other, dict):
            continue
        other_since, other_last = other.get("since"), other.get("last")
        if not (_finite(other_since) and _finite(other_last)) or int(other.get("changes", 0)) <= 0:
            continue
        # Changed after this run began (not just first seen), and recently enough that it isn't stuck itself.
        if other_since > since and now - other_since < days * 86400 and now - other_last <= ALIVE_SECONDS:
            return True
    return False


def stuck(store: dict, now: float, days: int) -> list[dict]:
    """The watched readings that are stuck, longest first: {"key", "value", "seconds", "switched_on"}."""
    if not isinstance(store, dict) or days <= 0:
        return []
    out = []
    for key, entry in store.items():
        if not watched(key) or not isinstance(entry, dict) or not _learned(entry):
            continue
        since, last = entry.get("since"), entry.get("last")
        if not _finite(since) or not _finite(last):
            continue
        flat = now - since
        if flat < days * 86400 or now - last > ALIVE_SECONDS or int(entry.get("reports", 0)) < MIN_REPORTS:
            continue
        switched_on = False
        if is_load(key) and "on" in entry:
            # A switch goes with this reading: it must have shown load while on before, and been on now.
            if int(entry.get("loaded", 0)) < LOADED_REPORTS and not entry.get("ha_varied"):
                continue
            if float(entry.get("on_s", 0)) < ON_SECONDS and int(entry.get("turns", 0)) < ON_TURNS:
                continue
            switched_on = True
        if _idle(store, key, entry, now, days):
            continue
        out.append({"key": key, "value": entry.get("value"), "seconds": int(flat), "switched_on": switched_on})
    out.sort(key=lambda item: (-item["seconds"], item["key"]))
    return out


def unseeded(store: dict) -> list[str]:
    """Watched keys not yet checked against Home Assistant's statistics."""
    if not isinstance(store, dict):
        return []
    return sorted(k for k, e in store.items() if watched(k) and isinstance(e, dict) and not e.get("seeded"))


def _row_time(value: Any) -> float | None:
    """A statistics row's start: epoch milliseconds (HA 2023.3+) or an ISO string (older)."""
    if _finite(value):
        return value / 1000 if value > 1e11 else float(value)
    if isinstance(value, str):
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
        except ValueError:
            return None
    return None


def seed(entry: dict, rows: list[dict]) -> None:
    """Learn from Home Assistant's daily statistics for this reading (oldest row first).

    Rows with min/max (measurements) change when min != max; rows with only a state (energy totals)
    change when the state differs from the day before. With SEED_VARIED_DAYS such days the reading
    counts as one that varies, and a run of trailing days that held the current value moves the start
    of the flat run back to the first of them, so a reading stuck since before the upgrade is judged
    on day one.
    """
    entry["seeded"] = True
    days: list[tuple[float, bool, float | None]] = []
    previous = None
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict):
            continue
        start = _row_time(row.get("start"))
        if start is None:
            continue
        low, high, state = row.get("min"), row.get("max"), row.get("state")
        if _finite(low) and _finite(high):
            varied, held = low != high, (low if low == high else None)
            nonzero = high != 0 or low != 0
        elif _finite(state):
            varied, held = previous is not None and state != previous, state
            nonzero = state != 0
            previous = state
        else:
            continue
        if nonzero:
            entry["nonzero"] = True
        days.append((start, varied, held))
    if sum(1 for _, varied, _ in days if varied) < SEED_VARIED_DAYS:
        return
    entry["ha_varied"] = True
    if _finite(days[0][0]) and (not _finite(entry.get("first")) or days[0][0] < entry["first"]):
        entry["first"] = days[0][0]
    start = None
    for day_start, varied, held in reversed(days):
        if varied or held != entry.get("value"):
            break
        start = day_start
    if start is not None and _finite(entry.get("since")) and start < entry["since"]:
        entry["since"] = start
        # Reports per day aren't known; Home Assistant had the value every day, so the run counts as reported.
        entry["reports"] = max(int(entry.get("reports", 0)), MIN_REPORTS)
