"""What Shepherd stores on disk: the size of each kind of data, how fast it grows, and what a trim would delete.

Everything here is a plain function over a folder or over the data already in memory, plus SizeLog,
the small file the daily sizes are kept in. Nothing is ever trimmed by itself: a trim only happens when
someone asks for it in Settings, for one known group and one age from AGES.

Groups
------
history  history.json and its .bak: devices and the activity log. A trim deletes old activity events.
trends   metrics.json: signal, message, battery, ping and command series. A trim deletes old readings.
scans    scans.json: kept routing scans. A trim deletes old scans.
backups  coordinator_backups/: kept copies of coordinator_backup.json. A trim deletes old copies, never
         the newest copy of a network (see BackupHistory.trim).
other    everything else in the data folder (options, tokens, floor plans, this module's own file). No trim.

Sizes never follow a symlink and never leave the data folder: a link is not counted and not entered.
"""

from __future__ import annotations

import json
import logging
import os
import threading
from datetime import datetime
from typing import Any

_LOGGER = logging.getLogger(__name__)

GROUPS = ("history", "trends", "scans", "backups", "other")
# Groups with a safe trim, and the ages (days) a trim can be asked for. Nothing else is accepted.
TRIMMABLE = ("history", "trends", "scans", "backups")
AGES = (7, 30, 90, 180, 365)

KEEP_DAYS = 90  # daily size points kept
MIN_DAYS = 3  # days between the oldest and newest point before a growth figure is shown
MAX_DEPTH = 6  # folders below the data folder that are measured
SIZES_FILE = "storage_sizes.json"

# Series in metrics.json that are lists of [time, ...] points. Everything else in a device's entry
# (its learned rhythm, the current link quality run) is not a reading over time and is never trimmed.
POINT_KEYS = ("lqi", "lqid", "msg", "chg", "bat", "ping", "cmd", "rssi_h", "rssi_d")

_FILES = {"history.json": "history", "metrics.json": "trends", "scans.json": "scans"}
_FOLDERS = {"coordinator_backups": "backups"}


def classify(relative: str) -> str:
    """The group a file belongs to, from its path below the data folder."""
    parts = relative.replace("\\", "/").split("/")
    if len(parts) > 1:
        return _FOLDERS.get(parts[0], "other")
    for name, group in _FILES.items():
        # history.json.bak, a damaged history.json.broken-…, and a half-written .tmp belong with their file.
        if parts[0] == name or parts[0].startswith(f"{name}."):
            return group
    return "other"


def measure(data_dir: str) -> dict[str, int]:
    """Bytes on disk per group. Symlinks are skipped, so nothing outside the folder is ever read."""
    sizes = dict.fromkeys(GROUPS, 0)
    try:
        root_dev = os.lstat(data_dir).st_dev
    except OSError:
        return sizes
    if os.path.islink(data_dir):
        return sizes

    def walk(folder: str, prefix: str, depth: int) -> None:
        try:
            entries = list(os.scandir(folder))
        except OSError:
            return
        for entry in entries:
            try:
                if entry.is_symlink():
                    continue
                relative = f"{prefix}{entry.name}"
                if entry.is_dir(follow_symlinks=False):
                    # Another disk mounted inside the folder is not Shepherd's data.
                    if depth < MAX_DEPTH and entry.stat(follow_symlinks=False).st_dev == root_dev:
                        walk(entry.path, f"{relative}/", depth + 1)
                elif entry.is_file(follow_symlinks=False):
                    sizes[classify(relative)] += entry.stat(follow_symlinks=False).st_size
            except OSError:
                continue

    walk(data_dir, "", 0)
    return sizes


# ------------------------------------------------------------------ growth


def _day(ts: float) -> int:
    return int(ts // 86400)


def clean_points(raw: Any) -> list[list]:
    """Saved size points, oldest first: [[time, {group: bytes}], ...]. Anything malformed is dropped."""
    out = []
    for point in raw if isinstance(raw, list) else []:
        if not isinstance(point, list) or len(point) != 2:
            continue
        ts, sizes = point
        if isinstance(ts, bool) or not isinstance(ts, (int, float)) or not ts > 0 or not isinstance(sizes, dict):
            continue
        kept = {
            group: size
            for group, size in sizes.items()
            if group in GROUPS and isinstance(size, int) and not isinstance(size, bool) and size >= 0
        }
        out.append([float(ts), kept])
    out.sort(key=lambda p: p[0])
    return out[-KEEP_DAYS:]


def add_point(points: list[list], sizes: dict[str, int], now: float) -> bool:
    """Add today's sizes unless today already has a point (one a day, UTC). True when added."""
    if points and _day(points[-1][0]) >= _day(now):
        return False
    points.append([float(now), {group: int(sizes.get(group, 0)) for group in GROUPS}])
    del points[: max(0, len(points) - KEEP_DAYS)]
    return True


def growth(points: list[list], group: str) -> float | None:
    """Bytes a group grows in 30 days, from its oldest and newest point. None until they are MIN_DAYS apart."""
    have = [p for p in points if group in p[1]]
    if len(have) < 2:
        return None
    (first_ts, first), (last_ts, last) = have[0], have[-1]
    days = (last_ts - first_ts) / 86400
    if days < MIN_DAYS:
        return None
    return (last[group] - first[group]) / days * 30


def total_growth(points: list[list]) -> float | None:
    """Growth of everything together, only from points that hold every group."""
    whole = [[ts, {"all": sum(sizes.values())}] for ts, sizes in points if all(g in sizes for g in GROUPS)]
    return growth(whole, "all")


def restart(points: list[list], group: str) -> None:
    """Forget a group's past sizes after a trim, so the drop isn't shown as shrinking every month."""
    for _ts, sizes in points:
        sizes.pop(group, None)


class SizeLog:
    """The daily size points, kept in the data folder as storage_sizes.json."""

    def __init__(self, path: str) -> None:
        self.path = path
        self.lock = threading.Lock()
        self.points: list[list] | None = None

    def _load(self) -> list[list]:
        if self.points is None:
            self.points = []
            try:
                with open(self.path, encoding="utf-8") as handle:
                    data = json.load(handle)
                self.points = clean_points(data.get("points") if isinstance(data, dict) else None)
            except FileNotFoundError:
                pass
            except (OSError, ValueError) as err:
                _LOGGER.warning("Storage sizes: file unreadable (%s), starting a new one", err)
        return self.points

    def _save(self) -> None:
        tmp = f"{self.path}.tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as handle:
                json.dump({"points": self.points}, handle, separators=(",", ":"))
            os.replace(tmp, self.path)
        except OSError as err:
            _LOGGER.warning("Couldn't save the storage sizes: %s", err)

    def record(self, sizes: dict[str, int], now: float) -> list[list]:
        """Note today's sizes if today has none yet. Returns a copy of every point."""
        with self.lock:
            points = self._load()
            if add_point(points, sizes, now):
                self._save()
            return [[ts, dict(kept)] for ts, kept in points]

    def restart(self, group: str) -> None:
        with self.lock:
            restart(self._load(), group)
            self._save()


def report(sizes: dict[str, int], points: list[list]) -> dict:
    """What the Settings card shows: a row per group, the total and the trim ages on offer."""
    return {
        "total": sum(sizes.values()),
        "growth": total_growth(points),
        "groups": [
            {"key": group, "size": sizes.get(group, 0), "growth": growth(points, group), "trim": group in TRIMMABLE}
            for group in GROUPS
        ],
        "ages": list(AGES),
        "min_days": MIN_DAYS,
    }


# ------------------------------------------------------------------ trims


def valid_trim(group: Any, days: Any) -> bool:
    """Only a known group with a trim, and an age from the fixed list (a whole number, not True or "30")."""
    return (
        isinstance(group, str)
        and group in TRIMMABLE
        and isinstance(days, int)
        and not isinstance(days, bool)
        and days in AGES
    )


def _iso_ts(value: Any) -> float | None:
    """An ISO time as a Unix timestamp. None when it isn't one: such an entry is never counted as old."""
    if not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value).timestamp()
    except ValueError:
        return None


def _bytes(item: Any) -> int:
    """About what an item takes in its file: its compact JSON plus the comma after it."""
    try:
        return len(json.dumps(item, separators=(",", ":"), ensure_ascii=False).encode("utf-8")) + 1
    except (TypeError, ValueError):
        return 0


def split_dated(items: list, key: str, before: float) -> tuple[list, list]:
    """(kept, old) for a list of dicts with an ISO time under `key`. Old means strictly before `before`."""
    kept, old = [], []
    for item in items:
        ts = _iso_ts(item.get(key)) if isinstance(item, dict) else None
        (old if ts is not None and ts < before else kept).append(item)
    return kept, old


def plan_dated(items: list, key: str, now: float) -> dict[int, dict]:
    """For each age on offer: how many items a trim would delete and about how many bytes."""
    out = {days: {"count": 0, "bytes": 0} for days in AGES}
    for item in items:
        ts = _iso_ts(item.get(key)) if isinstance(item, dict) else None
        if ts is None:
            continue
        size = None
        for days in AGES:
            if ts < now - days * 86400:
                size = _bytes(item) if size is None else size
                out[days]["count"] += 1
                out[days]["bytes"] += size
    return out


def _old_point(point: Any, before: float) -> bool:
    return (
        isinstance(point, list)
        and bool(point)
        and isinstance(point[0], (int, float))
        and not isinstance(point[0], bool)
        and point[0] < before
    )


def _series_lists(series: Any):
    for device in series.values() if isinstance(series, dict) else []:
        if not isinstance(device, dict):
            continue
        for key in POINT_KEYS:
            if isinstance(device.get(key), list):
                yield device, key


def plan_series(series: Any, now: float) -> dict[int, dict]:
    """The same as plan_dated, for the readings in metrics.json."""
    out = {days: {"count": 0, "bytes": 0} for days in AGES}
    for device, key in _series_lists(series):
        for point in device[key]:
            size = None
            for days in AGES:
                if _old_point(point, now - days * 86400):
                    size = _bytes(point) if size is None else size
                    out[days]["count"] += 1
                    out[days]["bytes"] += size
    return out


def trim_series(series: Any, before: float) -> dict:
    """Delete readings older than `before` from every device's series, in place."""
    count = size = 0
    for device, key in _series_lists(series):
        old = [p for p in device[key] if _old_point(p, before)]
        if old:
            count += len(old)
            size += sum(_bytes(p) for p in old)
            device[key] = [p for p in device[key] if not _old_point(p, before)]
    return {"count": count, "bytes": size}


def trim_dated(items: list, key: str, before: float) -> dict:
    """Delete the dated items older than `before` from the list, in place."""
    kept, old = split_dated(items, key, before)
    items[:] = kept
    return {"count": len(old), "bytes": sum(_bytes(item) for item in old)}
