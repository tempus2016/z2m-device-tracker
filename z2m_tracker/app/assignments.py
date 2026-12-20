"""Who is dealing with a problem: a name on a Health row, with an optional reminder day.

Pure functions, no I/O and no clock. The tracker keeps the result in history.json:

    "assignments": {issue key: {"who": "Sam", "since": "2026-06-01T09:14:00+00:00", "remind": "2026-06-04"}}
    "assignment_people": ["Sam", "Alex"]

`who` is free text the user typed. Shepherd can't tell who is looking at the sidebar, so it never
reads Home Assistant's users and never guesses a name. `remind` is a local calendar day or None.
Two more keys appear while the app runs: `gone` (when the problem was first seen missing) and
`reminded` (the daily summary has listed it once).

An assignment outlives its problem by GONE_HOURS, so a problem that comes and goes keeps its owner.
Giving a problem to someone never mutes or dismisses it.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any

MAX_ASSIGNMENTS = 200
MAX_PEOPLE = 12
MAX_NAME = 30
MAX_KEY = 300
GONE_HOURS = 24
# Reminder choices on the dialog: tomorrow, in 3 days, in a week.
REMIND_DAYS = (1, 3, 7)
KEEP = "keep"


def clean_name(value: Any) -> str:
    """A person's name as typed, tidied. Raises ValueError when it isn't usable."""
    if not isinstance(value, str):
        raise ValueError("who must be text")
    # Line breaks and other control characters have no place in a name.
    name = " ".join("".join(ch if ch.isprintable() else " " for ch in value).split())
    if not name:
        raise ValueError("who needs a name")
    if len(name) > MAX_NAME:
        raise ValueError(f"a name must be at most {MAX_NAME} characters")
    return name


def _day(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError:
        return None


def _ts(value: Any) -> float | None:
    if not isinstance(value, str):
        return None
    try:
        moment = datetime.fromisoformat(value)
    except ValueError:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.timestamp()


def _iso(now: float) -> str:
    return datetime.fromtimestamp(now, tz=timezone.utc).isoformat(timespec="seconds")


def load_people(value: Any) -> list[str]:
    """The stored list of names: anything unreadable is dropped, never fatal."""
    people: list[str] = []
    for item in value if isinstance(value, list) else []:
        try:
            name = clean_name(item)
        except ValueError:
            continue
        if name.casefold() not in {p.casefold() for p in people}:
            people.append(name)
        if len(people) >= MAX_PEOPLE:
            break
    return people


def load(value: Any) -> dict[str, dict]:
    """Stored assignments as they are read at start or from a backup: a bad entry is dropped."""
    out: dict[str, dict] = {}
    for key, raw in value.items() if isinstance(value, dict) else []:
        if not isinstance(key, str) or not key or len(key) > MAX_KEY or not isinstance(raw, dict):
            continue
        try:
            who = clean_name(raw.get("who"))
        except ValueError:
            continue
        if _ts(raw.get("since")) is None:
            continue
        entry: dict[str, Any] = {"who": who, "since": raw["since"], "remind": _day(raw.get("remind"))}
        if _ts(raw.get("gone")) is not None:
            entry["gone"] = raw["gone"]
        if raw.get("reminded") is True:
            entry["reminded"] = True
        out[key] = entry
        if len(out) >= MAX_ASSIGNMENTS:
            break
    return out


def remind_day(value: Any, today: date, current: str | None = None) -> str | None:
    """The reminder day for a request's `remind`: None (no reminder), 1, 3 or 7 (days from today),
    or "keep" (the day already set). Raises ValueError for anything else."""
    if value is None:
        return None
    if value == KEEP and isinstance(value, str):
        return current
    if isinstance(value, bool) or not isinstance(value, int) or value not in REMIND_DAYS:
        raise ValueError('remind must be null, 1, 3, 7 or "keep"')
    return (today + timedelta(days=value)).isoformat()


def assign(
    assignments: dict[str, dict],
    people: list[str],
    open_keys: set[str],
    key: Any,
    who: Any,
    remind: Any,
    now: float,
    today: date,
) -> tuple[dict[str, dict], list[str]]:
    """Give the problem `key` to `who` (None clears it). Returns the new (assignments, people);
    raises ValueError with a reason when the request is not valid. Nothing is changed in place."""
    if not isinstance(key, str) or not key or len(key) > MAX_KEY:
        raise ValueError("key must be the key of a problem")
    result = dict(assignments)
    if who is None:
        if remind is not None:
            raise ValueError("remind must be null when who is null")
        if key not in result:
            raise ValueError("nobody has this problem")
        del result[key]
        return result, list(people)
    name = clean_name(who)
    if key not in open_keys:
        raise ValueError("no open problem has this key")
    # The same person spelled with other capitals is the name already in the list.
    known = next((p for p in people if p.casefold() == name.casefold()), None)
    names = list(people)
    if known:
        name = known
    elif len(names) >= MAX_PEOPLE:
        raise ValueError(f"at most {MAX_PEOPLE} names can be kept")
    else:
        names.append(name)
    old = result.get(key)
    day = remind_day(remind, today, old.get("remind") if old else None)
    if old is None and len(result) >= MAX_ASSIGNMENTS:
        raise ValueError(f"at most {MAX_ASSIGNMENTS} problems can be given out")
    entry: dict[str, Any] = {"who": name, "since": old["since"] if old and old["who"] == name else _iso(now)}
    entry["remind"] = day
    # The same reminder day stays told; a new day or a new person is told again.
    if old and old.get("reminded") and old["who"] == name and old.get("remind") == day:
        entry["reminded"] = True
    result[key] = entry
    return result, names


def forget_person(people: list[str], name: Any) -> list[str]:
    """The list without `name`. Problems that person already has keep the name."""
    if not isinstance(name, str):
        raise ValueError("forget must be a name")
    return [p for p in people if p.casefold() != " ".join(name.split()).casefold()]


def expire(assignments: dict[str, dict], open_keys: set[str], now: float) -> tuple[dict[str, dict], bool]:
    """Assignments after a health pass: a problem that is gone is noted, one that came back is no
    longer gone, and one that has been gone for GONE_HOURS loses its assignment.
    Returns (assignments, changed)."""
    out: dict[str, dict] = {}
    changed = False
    for key, entry in assignments.items():
        if key in open_keys:
            if "gone" in entry:
                entry = {k: v for k, v in entry.items() if k != "gone"}
                changed = True
        else:
            gone = _ts(entry.get("gone"))
            if gone is None:
                entry = {**entry, "gone": _iso(now)}
                changed = True
            elif now - gone >= GONE_HOURS * 3600:
                changed = True
                continue
        out[key] = entry
    return out, changed


def reminder_due(entry: dict, today: date) -> bool:
    """True from the reminder day on."""
    day = _day(entry.get("remind"))
    return day is not None and date.fromisoformat(day) <= today


def view(assignments: dict[str, dict], open_keys: set[str], today: date) -> dict[str, dict]:
    """What the page shows: the assignments of problems that are open now."""
    return {
        key: {"who": e["who"], "since": e["since"], "remind": e.get("remind"), "due": reminder_due(e, today)}
        for key, e in assignments.items()
        if key in open_keys
    }


def _weekday(entry: dict, tz: Any) -> str:
    return datetime.fromtimestamp(_ts(entry["since"]) or 0, tz=tz).strftime("%A")


def waiting(assignments: dict[str, dict], issues: list[dict], today: date, tz: Any = timezone.utc) -> dict[str, str]:
    """Problems for the daily summary's "Waiting on someone" line: still open, reminder day reached,
    not listed before. {issue key: "Device name (problem): Sam, since Tuesday"}."""
    out: dict[str, str] = {}
    for issue in issues:
        entry = assignments.get(issue.get("key"))
        if not entry or entry.get("reminded") or not reminder_due(entry, today):
            continue
        what = f"{issue.get('name') or '?'} ({str(issue.get('label') or '').lower()})"
        out[issue["key"]] = f"{what}: {entry['who']}, since {_weekday(entry, tz)}"
    return out


def mark_reminded(assignments: dict[str, dict], keys: Any) -> dict[str, dict]:
    """The assignments with `keys` marked as listed in a summary, so each is listed once."""
    told = set(keys)
    return {key: ({**e, "reminded": True} if key in told else e) for key, e in assignments.items()}
