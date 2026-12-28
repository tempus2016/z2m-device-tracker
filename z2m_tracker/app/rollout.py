"""Staged firmware rollout: try an update on one device, watch it for two days, then offer the rest.

A rollout belongs to one model and one firmware version on offer. It is kept in the history file under
`ota_rollouts` ({key: entry}) so it survives a restart. Pure functions: no I/O, and the caller passes
`now` (seconds). ota_rollout.py gathers the facts and talks to the update queue.

States
------
updating  the first device is queued or updating
watching  it is updated; its behaviour is compared with the week before until `until`
ready     nothing got worse in that time: the user may update the rest
look      the update failed, something got worse, or there was not enough data to tell (`reasons`)
done      the user updated the rest (or no device is left to update)
stopped   the user stopped it, or another version came on offer (`why`)

In updating, watching, ready and look the other devices of the model are held back from "Update all"
and the overnight run (HOLDS). Nothing here ever starts the rest by itself.

What "worse" means
------------------
Only data the app keeps anyway. The first SETTLE seconds after the update are left out, because the
device restarts and rejoins. Each part ends as "ok", "bad" or "unknown"; a part without enough data
before or after the update is "unknown", never "ok". At the end of the watch at least MIN_KNOWN parts
must be "ok", otherwise the answer is that there is not enough to tell.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any

UPDATING, WATCHING, READY, LOOK, DONE, STOPPED = "updating", "watching", "ready", "look", "done", "stopped"
STATES = frozenset({UPDATING, WATCHING, READY, LOOK, DONE, STOPPED})
# The states in which the other devices of the model wait.
HOLDS = frozenset({UPDATING, WATCHING, READY, LOOK})

HOUR = 3600
DAY = 86400
# Tells the time in seconds; tests pass their own.
Clock = Callable[[], float]
WATCH_SECONDS = 48 * HOUR
SETTLE = HOUR
BEFORE = 7 * DAY
# A finished or stopped rollout is forgotten after this long.
KEEP = 7 * DAY
MAX_ENTRIES = 100
MAX_MEMBERS = 500
# Two checks further apart than this were not a watch: the app was off in between.
MAX_STEP = 15 * 60
MIN_WATCHED = 0.75
MIN_KNOWN = 2
# An update that is neither queued nor running this long after it began was lost (the app restarted).
LOST_AFTER = 10 * 60

OFFLINE_FOR = 30 * 60
LQI_STEP = 20
LQI_SHARE = 0.25
LQI_MIN_HOURS = 6
QUIET_MIN = 6 * HOUR
QUIET_GAPS = 10
MSG_MIN_PER_DAY = 4
MSG_LOW_SHARE = 0.3
BATTERY_DROP = 5
BATTERY_FACTOR = 3
CMD_MIN = 10
CMD_MISSED = 0.2

# Health checks that turn into a reason when they start during the watch.
ISSUE_REASONS = {
    "offline": "offline",
    "flapping": "dropped",
    "silent": "quiet",
    "late": "quiet",
    "missed_commands": "commands",
    "battery_drain": "battery",
    "odd_behaviour": "odd",
}
_REASON_KEYS = ("from", "to", "n", "percent", "text")


def version(value: Any) -> Any:
    return None if value in (None, -1, "") else value


def _finite(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def ts(value: Any) -> float | None:
    """Seconds since the epoch for a stored ISO time, or None."""
    if not isinstance(value, str) or not value:
        return None
    try:
        moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return (moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)).timestamp()


def iso(seconds: float) -> str:
    return datetime.fromtimestamp(seconds, tz=timezone.utc).isoformat(timespec="seconds")


# ---------------------------------------------------------------- models, offers and the first device


def key_for(record: dict, target: Any) -> str | None:
    """The rollout a device belongs to for one version: "<vendor>|<model>|<version>", or None."""
    model = record.get("model")
    if not model or version(target) is None:
        return None
    return f"{record.get('vendor') or ''}|{model}|{target}".casefold()


def offer_key(record: dict) -> str | None:
    """The rollout key of the update a device has waiting, or None."""
    update = record.get("update") or {}
    if update.get("state") != "available":
        return None
    return key_for(record, update.get("latest_version"))


def offers(records: list[dict]) -> dict[str, list[dict]]:
    """Devices with an update waiting, by rollout key."""
    out: dict[str, list[dict]] = {}
    for record in records:
        key = offer_key(record)
        if key:
            out.setdefault(key, []).append(record)
    return out


def rank(choices: list[dict]) -> list[dict]:
    """The devices that can go first, best first.

    A choice is {"ieee", "name", "critical", "relays" (devices that go through it), "mains", "battery", "lqi"}.
    Offline and low-battery devices are left out by the caller."""

    def order(choice: dict) -> tuple:
        battery = choice.get("battery") if _finite(choice.get("battery")) else 0
        # A battery at 60 % or more is as good as mains for one update; below that, the fuller the better.
        power = 0 if choice.get("mains") or battery >= 60 else 100 - battery
        lqi = choice.get("lqi") if _finite(choice.get("lqi")) else -1
        return (bool(choice.get("critical")), choice.get("relays") or 0, power, -lqi, str(choice.get("name")).lower())

    return sorted(choices, key=order)


# ---------------------------------------------------------------- stored entries


def new_entry(record: dict, name: str, target: Any, members: list[str], known: list[str], now: float) -> dict:
    """A rollout that has just been started. known: the health checks the first device already fails."""
    return {
        "model": record.get("model"),
        "vendor": record.get("vendor"),
        "to": target,
        "first": record["ieee"],
        "name": name,
        "members": sorted(members)[:MAX_MEMBERS],
        "known": sorted(known),
        "state": UPDATING,
        "started": iso(now),
        "at": iso(now),
        "reasons": [],
    }


def clean(value: Any) -> dict[str, dict]:
    """Stored or restored rollouts with the types this module expects; anything else is dropped."""
    out: dict[str, dict] = {}
    if not isinstance(value, dict):
        return out
    for key, raw in value.items():
        if not isinstance(key, str) or not isinstance(raw, dict) or raw.get("state") not in STATES:
            continue
        target = raw.get("to")
        if not isinstance(raw.get("first"), str) or not raw.get("model"):
            continue
        if isinstance(target, bool) or not isinstance(target, (int, str)) or version(target) is None:
            continue
        if ts(raw.get("at")) is None:
            continue
        if raw["state"] in (WATCHING, READY) and (ts(raw.get("from")) is None or ts(raw.get("until")) is None):
            continue
        entry = {
            "model": str(raw["model"])[:80],
            "vendor": str(raw["vendor"])[:80] if raw.get("vendor") else None,
            "to": target,
            "first": raw["first"],
            "name": str(raw.get("name") or raw["first"])[:120],
            "members": [m for m in raw.get("members") or [] if isinstance(m, str)][:MAX_MEMBERS]
            if isinstance(raw.get("members"), list)
            else [],
            "known": [k for k in raw.get("known") or [] if isinstance(k, str)][:50]
            if isinstance(raw.get("known"), list)
            else [],
            "state": raw["state"],
            "started": raw["started"] if ts(raw.get("started")) is not None else raw["at"],
            "at": raw["at"],
            "reasons": _clean_reasons(raw.get("reasons")),
        }
        for field in ("from", "until", "checked"):
            if ts(raw.get(field)) is not None:
                entry[field] = raw[field]
        for field in ("watched", "battery", "total"):
            if _finite(raw.get(field)):
                entry[field] = raw[field]
        if raw.get("why") in ("user", "version"):
            entry["why"] = raw["why"]
        out[key] = entry
        if len(out) >= MAX_ENTRIES:
            break
    return out


def _clean_reasons(value: Any) -> list[dict]:
    out = []
    for raw in value if isinstance(value, list) else []:
        if isinstance(raw, dict) and isinstance(raw.get("code"), str):
            reason: dict[str, Any] = {"code": raw["code"][:20]}
            for key in _REASON_KEYS:
                if _finite(raw.get(key)):
                    reason[key] = raw[key]
                elif isinstance(raw.get(key), str):
                    reason[key] = raw[key][:200]
            out.append(reason)
    return out[:10]


# ---------------------------------------------------------------- changes of state


def move(entry: dict, state: str, now: float, reasons: list[dict] | None = None) -> None:
    entry["state"] = state
    entry["at"] = iso(now)
    entry["reasons"] = reasons or []


def updated(entry: dict, battery: Any, now: float) -> None:
    """The first device runs the new version: the watch starts."""
    move(entry, WATCHING, now)
    entry["from"] = iso(now)
    entry["until"] = iso(now + WATCH_SECONDS)
    entry["checked"] = iso(now)
    entry["watched"] = 0
    if _finite(battery):
        entry["battery"] = battery


def stop(entry: dict, why: str, now: float) -> None:
    move(entry, STOPPED, now)
    entry["why"] = why


def expired(entry: dict, now: float) -> bool:
    return entry["state"] in (DONE, STOPPED) and now - (ts(entry["at"]) or 0) > KEEP


def step(entry: dict, facts: dict | None, now: float) -> bool:
    """Move a rollout on, from what is known about its first device. True when its state changed.

    facts is None when the device is gone. Otherwise: update_state, installed, busy (queued or updating in
    the app), battery, plus what judge() reads."""
    if entry["state"] == UPDATING:
        if facts is None:
            move(entry, LOOK, now, [{"code": "left"}])
            return True
        if facts.get("busy") or facts.get("update_state") == "updating":
            return False
        if facts.get("update_state") != "available" and facts.get("installed") == entry["to"]:
            updated(entry, facts.get("battery"), now)
            return True
        if now - (ts(entry["at"]) or now) >= LOST_AFTER and now - facts.get("app_started", 0) >= LOST_AFTER:
            move(entry, LOOK, now, [{"code": "interrupted"}])
            return True
        return False
    if entry["state"] != WATCHING:
        return False
    last = ts(entry.get("checked")) or now
    if 0 < now - last <= MAX_STEP:
        entry["watched"] = entry.get("watched", 0) + now - last
    entry["checked"] = iso(now)
    begin, until = ts(entry["from"]) or now, ts(entry["until"]) or now
    if now - begin < SETTLE:
        return False
    if facts is None:
        move(entry, LOOK, now, [{"code": "left"}])
        return True
    parts, reasons = judge(entry, facts, now)
    if reasons:
        move(entry, LOOK, now, reasons)
        return True
    if now < until:
        return False
    if entry.get("watched", 0) < MIN_WATCHED * (until - begin):
        move(entry, LOOK, now, [{"code": "not_watched"}])
    elif sum(1 for part in parts.values() if part == "ok") < MIN_KNOWN:
        move(entry, LOOK, now, [{"code": "thin"}])
    else:
        move(entry, READY, now)
    return True


# ---------------------------------------------------------------- before against after


def judge(entry: dict, facts: dict, now: float) -> tuple[dict[str, str], list[dict]]:
    """({part: "ok" | "bad" | "unknown"}, reasons) for the first device since its update.

    facts: availability, offline_since (seconds), outages and network_outages ([(start, end or None)]),
    lefts, lqi ([[hour, sum, count]]), msg ([[hour, count]]), bat ([[day, %]]), cmd ([[hour, sent, missed]]),
    battery, last_seen (seconds), issues (kinds on Health now), network_down."""
    begin = ts(entry["from"]) or now
    start = begin + SETTLE
    parts: dict[str, str] = {}
    reasons: list[dict] = []

    def put(part: str, found: dict | None, known: bool) -> None:
        parts[part] = "bad" if found else "ok" if known else "unknown"
        if found:
            reasons.append(found)

    if facts.get("lefts"):
        put("network", {"code": "left"}, True)
    put("online", _outages(facts, begin, start, now), facts.get("availability") is not None)
    put("signal", *_signal(facts.get("lqi"), begin, start, now))
    put("messages", *_messages(facts, begin, start, now))
    put("battery", *_battery(entry, facts, begin, now))
    put("commands", *_commands(facts.get("cmd"), begin, start))
    said = {reason["code"] for reason in reasons}
    known = set(entry.get("known") or [])
    if not facts.get("network_down"):
        for kind in sorted(set(facts.get("issues") or ()) - known):
            code = ISSUE_REASONS.get(kind)
            if code and code not in said:
                said.add(code)
                reasons.append({"code": code})
    return parts, reasons


def _outages(facts: dict, begin: float, start: float, now: float) -> dict | None:
    if facts.get("network_down"):
        return None
    since = facts.get("offline_since")
    if facts.get("availability") == "offline" and _finite(since) and now - max(since, start) >= OFFLINE_FOR:
        return {"code": "offline"}
    down = facts.get("network_outages") or []

    def own(outage: tuple) -> bool:
        """Not part of an outage of the whole network."""
        return not any(a - 300 <= outage[0] <= (b if b is not None else now) + 300 for a, b in down)

    mine = [o for o in facts.get("outages") or [] if own(o)]
    after = [o for o in mine if start <= o[0] <= now]
    before = [o for o in mine if begin - BEFORE <= o[0] < begin]
    if not after:
        return None
    long = any((b if b is not None else now) - a >= OFFLINE_FOR for a, b in after)
    expected = len(before) / (BEFORE / DAY) * ((now - start) / DAY)
    if (not before and long) or (len(after) >= 2 and len(after) > 2 * expected):
        return {"code": "dropped", "n": len(after)}
    return None


def _between(rows: Any, width: int, start: float, end: float) -> list[list]:
    return [
        r
        for r in (rows if isinstance(rows, list) else [])
        if isinstance(r, (list, tuple)) and len(r) >= width and all(map(_finite, r[:width])) and start <= r[0] < end
    ]


def _signal(rows: Any, begin: float, start: float, now: float) -> tuple[dict | None, bool]:
    def mean(points: list[list]) -> float | None:
        values = [p[1] / p[2] for p in points if p[2] > 0]
        return sum(values) / len(values) if len(values) >= LQI_MIN_HOURS else None

    before = mean(_between(rows, 3, begin - BEFORE, begin - HOUR))
    after = mean(_between(rows, 3, start, now + 1))
    if before is None or after is None:
        return None, False
    if before - after >= max(LQI_STEP, before * LQI_SHARE):
        return {"code": "signal", "from": round(before), "to": round(after)}, True
    return None, True


def _messages(facts: dict, begin: float, start: float, now: float) -> tuple[dict | None, bool]:
    before = _between(facts.get("msg"), 2, begin - BEFORE, begin - HOUR)
    if not before:
        return None, False
    days = (begin - before[0][0]) / DAY
    usual = sum(p[1] for p in before) / days if days >= 2 else 0
    if usual < MSG_MIN_PER_DAY:
        return None, False
    seen = facts.get("last_seen")
    quiet = now - max(seen if _finite(seen) else begin, begin)
    if not facts.get("network_down") and quiet >= max(QUIET_MIN, QUIET_GAPS * DAY / usual):
        return {"code": "quiet"}, True
    after_days = (now - start) / DAY
    count = sum(p[1] for p in _between(facts.get("msg"), 2, start, now + 1))
    # Far fewer messages can be a quiet weekend as well as the update: not a fault, but not "fine" either.
    return None, after_days > 0 and count / after_days >= MSG_LOW_SHARE * usual


def _battery(entry: dict, facts: dict, begin: float, now: float) -> tuple[dict | None, bool]:
    first, level = entry.get("battery"), facts.get("battery")
    if not _finite(first) or not _finite(level):
        return None, False
    drop = first - level
    rows = _between(facts.get("bat"), 2, begin - 30 * DAY, begin)
    span = (rows[-1][0] - rows[0][0]) / DAY if rows else 0
    if span < 7:
        # No usual rate to compare with: only a fall no healthy battery has in two days counts.
        return (
            {"code": "battery", "from": round(first), "to": round(level)} if drop >= 2 * BATTERY_DROP else None
        ), False
    usual = max(0.0, (rows[0][1] - rows[-1][1]) / span)
    if drop >= BATTERY_DROP and drop >= BATTERY_FACTOR * usual * (now - begin) / DAY:
        return {"code": "battery", "from": round(first), "to": round(level)}, True
    return None, True


def _commands(rows: Any, begin: float, start: float) -> tuple[dict | None, bool]:
    after = _between(rows, 3, start, math.inf)
    sent, missed = sum(r[1] for r in after), sum(r[2] for r in after)
    if sent < CMD_MIN:
        return None, False
    before = _between(rows, 3, begin - BEFORE, begin - HOUR)
    old_sent, old_missed = sum(r[1] for r in before), sum(r[2] for r in before)
    share, old = missed / sent, old_missed / old_sent if old_sent >= CMD_MIN else 0
    if share >= CMD_MISSED and share >= 2 * old:
        return {"code": "commands", "percent": round(share * 100)}, True
    return None, True
