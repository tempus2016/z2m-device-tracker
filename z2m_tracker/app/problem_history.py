"""Problem history: when each warning opened, when it cleared and how long it lasted.

Pure functions over the issue log since.py keeps (data["issue_log"], at most 31 days and 400 cleared
problems). Nothing here reads the clock; callers pass `now`.

build() returns
- "since": when the log was started, None in a log from a version that didn't note it;
- "items": every problem, the open ones first and then by when it cleared, newest first. Each has
  "ieee", "name", "kind", "label", "instance", "first" (None: it was open before the log started),
  "cleared" (None: still open) and "seconds" (None without "first");
- "repeats": the same warning on the same device REPEAT_MIN times or more, most often first, at most
  MAX_REPEATS: {"ieee", "name", "kind", "label", "instance", "n", "seconds"}.
Pending firmware (kind "update") is left out: it lives under Upkeep and isn't a problem.
"""

from __future__ import annotations

from typing import Any

from since import _ts, clean_log

REPEAT_MIN = 3
MAX_REPEATS = 10
HIDDEN_KINDS = frozenset({"update"})
_KEYS = ("ieee", "name", "kind", "label", "instance")


def _item(entry: dict, now: float) -> dict:
    first, cleared = _ts(entry.get("first")), _ts(entry.get("cleared"))
    end = now if cleared is None else cleared
    return {
        **{key: entry.get(key) for key in _KEYS},
        "first": entry.get("first"),
        "cleared": entry.get("cleared"),
        "seconds": None if first is None else max(0, round(end - first)),
    }


def build(log: Any, now: float) -> dict:
    log = clean_log(log)
    opened = [_item(e, now) for e in log["open"].values() if e.get("kind") not in HIDDEN_KINDS]
    closed = [_item(e, now) for e in log["closed"] if e.get("kind") not in HIDDEN_KINDS]
    opened.sort(key=lambda i: _ts(i["first"]) or 0, reverse=True)
    closed.sort(key=lambda i: _ts(i["cleared"]) or 0, reverse=True)
    items = opened + closed
    groups: dict[tuple, dict] = {}
    for item in items:  # newest first, so a group carries the device's latest name
        key = (item["ieee"] or item["name"], item["kind"])
        group = groups.setdefault(key, {**{k: item[k] for k in _KEYS}, "n": 0, "seconds": 0})
        group["n"] += 1
        group["seconds"] += item["seconds"] or 0
    repeats = [g for g in groups.values() if g["n"] >= REPEAT_MIN]
    repeats.sort(key=lambda g: (-g["n"], -g["seconds"], str(g["name"]).lower()))
    return {"since": log.get("since"), "items": items, "repeats": repeats[:MAX_REPEATS]}
