"""More detail for Wi-Fi devices: free memory, loop time and why the device last restarted.

Read from whatever entities the device has in Home Assistant (ESPHome's `debug` component, WLED's
"Free memory", Tasmota's "Restart reason" and alike). Everything here is pure: which entity is
which (one table), the daily low of free memory and whether it is falling, and the many raw
reset-reason strings sorted into a few plain kinds.
"""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from typing import Any

MEMORY, LOOP, REASON = "free_memory", "loop_ms", "reset_reason"

# Bytes per unit of a data-size sensor (Home Assistant's spellings).
BYTE_UNITS = {"B": 1, "kB": 1000, "KB": 1000, "MB": 1000**2, "GB": 1000**3, "KiB": 1024, "MiB": 1024**2, "GiB": 1024**3}

# Which entity is which. An entity is a kind when its unit fits (units; None means a text state)
# and either the integration's translation key is listed (keys) or, as a fallback, its entity id or
# name matches the pattern (names). The device class alone never decides: "data_size" is also a
# NAS's free disk space and a router's download total.
ENTITY_KINDS: tuple[dict[str, Any], ...] = (
    {
        "kind": MEMORY,
        "units": frozenset(BYTE_UNITS),
        "classes": frozenset({"data_size", ""}),
        "keys": frozenset({"free_heap", "free_memory", "heap_free", "ram_free", "memory_free"}),
        # ESPHome debug "Heap Free", WLED "Free memory", Shelly "RAM free", Tasmota "Free heap".
        "names": re.compile(r"(free[ _]?(heap|memory|mem|ram)|(heap|memory|mem|ram)[ _]?free)(?![ _]?(block|frag))"),
    },
    {
        "kind": LOOP,
        "units": frozenset({"ms"}),
        "classes": frozenset({"duration", ""}),
        "keys": frozenset({"loop_time"}),
        "names": re.compile(r"loop[ _]?time"),
    },
    {
        "kind": REASON,
        "units": None,
        "classes": frozenset({"", "enum"}),
        "keys": frozenset({"reset_reason", "restart_reason", "last_restart_reason", "boot_reason"}),
        "names": re.compile(r"(reset|restart|reboot|boot)[ _](reason|cause)"),
    },
)

MAX_REASON_LENGTH = 120
NO_REASON = frozenset({"", "unknown", "unavailable", "none"})


def kind_of(entity: dict, attrs: dict) -> str | None:
    """The detail an entity carries (MEMORY, LOOP or REASON), or None."""
    entity_id = str(entity.get("entity_id") or "")
    if not entity_id.startswith("sensor."):
        return None
    unit = attrs.get("unit_of_measurement") or None
    device_class = str(attrs.get("device_class") or "")
    key = str(entity.get("translation_key") or "")
    text = " ".join(str(entity.get(k) or "") for k in ("entity_id", "original_name", "name")).lower()
    for row in ENTITY_KINDS:
        if (unit not in row["units"]) if row["units"] else (unit is not None):
            continue
        if device_class not in row["classes"]:
            continue
        if key in row["keys"] or row["names"].search(text):
            return row["kind"]
    return None


def value_of(kind: str, state: Any, attrs: dict) -> float | str | None:
    """The reading of a detail entity: bytes, milliseconds or the reason text. None when the state
    says nothing (unavailable, unknown, not a number)."""
    if kind == REASON:
        text = " ".join(str(state).split()) if isinstance(state, str) else ""
        return text[:MAX_REASON_LENGTH] if text.lower() not in NO_REASON else None
    try:
        number = float(state)
    except (TypeError, ValueError):
        return None
    if number != number or number < 0:
        return None
    if kind == MEMORY:
        return round(number * BYTE_UNITS.get(attrs.get("unit_of_measurement"), 1))
    return round(number, 1)


# ---------------------------------------------------------------- free memory
MEMORY_DAYS = 30
# Falling: the lowest free memory of the last 7 days is this far below the 7 days before.
FALLING_RATIO = 0.25
# Days with a reading needed in each of the two weeks before they are compared.
FALLING_MIN_DAYS = 3


def _day(value: Any) -> date | None:
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError):
        return None


def _clean_days(series: Any) -> dict[date, float]:
    out: dict[date, float] = {}
    for row in series if isinstance(series, list) else []:
        if not isinstance(row, (list, tuple)) or len(row) != 2:
            continue
        day, low = _day(row[0]), row[1]
        if day and isinstance(low, (int, float)) and not isinstance(low, bool) and low == low and low >= 0:
            out[day] = min(low, out.get(day, low))
    return out


def add_daily_min(series: Any, today: date, value: float) -> list[list]:
    """The series of [day, lowest free bytes] with one more reading: today's low, the last
    MEMORY_DAYS days only, oldest first. Anything unreadable in the stored series is dropped."""
    days = _clean_days(series)
    days[today] = min(value, days.get(today, value))
    first = today - timedelta(days=MEMORY_DAYS - 1)
    return [[day.isoformat(), days[day]] for day in sorted(days) if first <= day <= today]


def memory_falling(series: Any, today: date) -> dict | None:
    """Whether free memory is falling: the lowest of the last 7 days at least FALLING_RATIO below the
    lowest of the 7 days before, each week with FALLING_MIN_DAYS days of readings. A sign of a
    possible leak, no proof. {"now", "before", "percent"} or None."""
    days = _clean_days(series)
    recent = [low for day, low in days.items() if 0 <= (today - day).days < 7]
    before = [low for day, low in days.items() if 7 <= (today - day).days < 14]
    if len(recent) < FALLING_MIN_DAYS or len(before) < FALLING_MIN_DAYS:
        return None
    now, was = min(recent), min(before)
    if was <= 0 or now > was * (1 - FALLING_RATIO):
        return None
    return {"now": now, "before": was, "percent": round((was - now) / was * 100)}


# ---------------------------------------------------------------- restart reasons
POWER_ON, SOFTWARE, WATCHDOG, BROWNOUT, CRASH, DEEP_SLEEP, OTHER = (
    "power_on",
    "software",
    "watchdog",
    "brownout",
    "crash",
    "deep_sleep",
    "other",
)
# First match wins, so "Software reset due to exception/panic" is a crash and "Software Watchdog"
# a watchdog. Covers ESP8266 (ESP.getResetReason), ESP32 (esp_reset_reason and the older ROM
# rtc_get_reset_reason wording) and Tasmota.
_BUCKETS: tuple[tuple[str, re.Pattern], ...] = (
    (BROWNOUT, re.compile(r"brown[ -]?out|voltage is not stable|\bbod\b")),
    (WATCHDOG, re.compile(r"watch[ -]?dog|\bwdt\b|blocked loop|timer group")),
    (CRASH, re.compile(r"exception|panic|crash|abort|intrusion|stack overflow")),
    (DEEP_SLEEP, re.compile(r"deep[ -]?sleep|wake")),
    (SOFTWARE, re.compile(r"software|\bsw\b|\bota\b|esp_restart|system restart|restart command|update")),
    (POWER_ON, re.compile(r"power[ -]?on|power up|external|\bpin\b|cold boot")),
)
BUCKETS = (POWER_ON, SOFTWARE, WATCHDOG, BROWNOUT, CRASH, DEEP_SLEEP, OTHER)
# The kinds that point at a fault, worst first, for the hint.
FAULTS = (BROWNOUT, CRASH, WATCHDOG)
HINT_COUNT = 3
HINT_DAYS = 7
REASON_DAYS = 30
HINT_TEXT = {
    BROWNOUT: ("brownout", "usually a weak or overloaded power supply"),
    WATCHDOG: ("watchdog", "usually blocking code or Wi-Fi trouble"),
    CRASH: ("crash", "usually a fault in the firmware or its configuration"),
}


def reason_bucket(raw: Any) -> str | None:
    """The plain kind of a raw reset-reason string, None when it says nothing."""
    text = " ".join(str(raw).lower().replace("_", " ").split()) if isinstance(raw, str) else ""
    if text in NO_REASON:
        return None
    for bucket, pattern in _BUCKETS:
        if pattern.search(text):
            return bucket
    return OTHER


def reason_counts(reasons: Any, now: float, days: int = REASON_DAYS) -> dict[str, int]:
    """Restarts by kind over the last `days` days, from [[iso time, raw reason], ...]. Kinds in
    BUCKETS order, only those that happened."""
    counts: dict[str, int] = {}
    for row in reasons if isinstance(reasons, list) else []:
        if not isinstance(row, (list, tuple)) or len(row) != 2:
            continue
        try:
            age = now - datetime.fromisoformat(row[0]).timestamp()
        except (TypeError, ValueError):
            continue
        bucket = reason_bucket(row[1])
        if bucket and 0 <= age <= days * 86400:
            counts[bucket] = counts.get(bucket, 0) + 1
    return {bucket: counts[bucket] for bucket in BUCKETS if bucket in counts}


def restart_hint(reasons: Any, now: float) -> dict | None:
    """The fault kind with HINT_COUNT or more restarts in HINT_DAYS days (the most frequent; a tie
    goes brownout, crash, watchdog): {"kind", "n"}. None without one."""
    counts = reason_counts(reasons, now, HINT_DAYS)
    found = [(counts[kind], kind) for kind in FAULTS if counts.get(kind, 0) >= HINT_COUNT]
    if not found:
        return None
    n = max(count for count, _ in found)
    return {"kind": next(kind for count, kind in found if count == n), "n": n}


def hint_sentence(hint: dict) -> str:
    """The hint in English, for notifications and the issue's fallback text."""
    name, meaning = HINT_TEXT[hint["kind"]]
    return f"{hint['n']} {name} restarts in the last {HINT_DAYS} days: {meaning}."
