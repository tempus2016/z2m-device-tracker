"""Time-series for link quality (hourly and daily), battery (daily), router reply time (daily) and command
reply time (hourly), kept in a separate file."""

from __future__ import annotations

import json
import math
import os
import random
import threading
import time
from array import array
from bisect import bisect_left
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone, tzinfo
from datetime import time as clock_time
from statistics import median
from typing import Any

import battery_cold
import energy_use
import motion_blind
import odd_behaviour
import open_time
import report_pattern
import rhythm
import sensor_disagree


def _finite_only(value: Any) -> Any:
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, dict):
        return {k: _finite_only(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_finite_only(v) for v in value]
    return value


LQI_KEEP_HOURS = 24 * 14
LQI_DAILY_KEEP_DAYS = 90
# Link quality per minute, for judging a short mark in the interference log (signal_marks.py).
LQI_FINE_KEEP = 12 * 3600
# Stuck link quality (see Metrics.lqi_stuck): the same value on this many reports in a row, across
# at least this long, on a device that showed this many different values in the days before.
STUCK_REPORTS = 50
STUCK_SECONDS = 48 * 3600
STUCK_VARIED = 3
STUCK_VARIED_DAYS = 14
STUCK_PREVIOUS_KEEP = 6
# The top of the scale: a device next to its coordinator or router reads this all the time.
LQI_MAX = 255
MSG_KEEP_HOURS = 24 * 14
# What changed in each hour's messages, for the device page's Reports tab (see report_pattern.py).
CHG_KEEP_HOURS = 24 * 8
CHG_MAX_KEYS = 12  # different readings counted per hour; further new ones are left out
CHG_MAX_KEY = 40  # characters in a reading's name; longer ones are left out
# Wi-Fi signal (dBm): at most one sample a minute per device, kept like link quality.
RSSI_MIN_SECONDS = 60
RSSI_CHART_HOURS = 48
BATTERY_KEEP_DAYS = 400
DRAIN_RECENT_DAYS = 14
HISTORY_RANGES = {"24h": 1, "7d": 7, "30d": 30, "90d": 90}
PING_KEEP_DAYS = 30
PING_CHART_DAYS = 14
# slow_router: the median reply time over the last few days against the median of the two weeks before.
SLOW_RECENT_DAYS = 3
SLOW_BASE_DAYS = 14
SLOW_FACTOR = 3
SLOW_MIN_MS = 150
SLOW_MIN_RECENT = 2
SLOW_MIN_BASE = 5
# Commands: time from a <name>/set message to the device's next state message (see Tracker._handle_command).
CMD_KEEP_HOURS = 24 * 14
CMD_SAMPLES_PER_HOUR = 60  # reply times kept per hour; past that a random sample stands in for the rest
CMD_CHART_DAYS = 7
CMD_MIN = 10  # commands in the last 24 h before either check looks at a device
CMD_SLOW_MS = 1000  # slow_commands: typical (median) reply above this...
CMD_SLOW_FACTOR = 3  # ...or this many times its own usual over the 7 days before
CMD_SLOW_FLOOR_MS = 300  # ...and above this, so 40 ms to 130 ms isn't flagged
CMD_BASE_MIN = 20  # answered commands needed in those 7 days for a usual value
CMD_MISSED_SHARE = 0.2  # missed_commands: at least this share of commands got no reply


def _finite(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


# A summary is kept while the clock moves on (see Metrics._steady_until). What it compares the clock
# with, per series: every "newer than now - span" test in _summary, odd_behaviour and the battery fit.
STEADY_LQI_SPANS = (86400, 7 * 86400, 8 * 86400, odd_behaviour.WINDOW_DAYS * 86400)
STEADY_BAT_SPANS = (
    odd_behaviour.BATTERY_RECENT_DAYS * 86400,
    DRAIN_RECENT_DAYS * 86400,
    (odd_behaviour.BATTERY_RECENT_DAYS + odd_behaviour.BATTERY_BASE_DAYS) * 86400,
    120 * 86400,
)
_STAMPS = {int, float}
# Seconds kept clear of every moment a test could turn: far more than any rounding in the sums.
STEADY_MARGIN = 0.01


def _median(values: list[float]) -> float:
    ordered = sorted(values)
    mid = len(ordered) // 2
    return ordered[mid] if len(ordered) % 2 else (ordered[mid - 1] + ordered[mid]) / 2


# Network-wide daily signal dips (see Metrics.network_hours).
DIP_DAYS = 7  # complete local days looked at
DIP_MIN_COVERAGE = 0.6  # a device counts if it has readings in this share of those hours
DIP_MIN_DEVICES = 3  # fewer counted devices than this and there's no chart or check
DIP_DROP = 0.25  # an hour dips when the network is this far below that day's median
DIP_MIN_DAYS = 4  # ...on at least this many of the days
DIP_MAX_HOURS = 4  # longer low stretches aren't a dip (something else is going on)
DIP_MIN_SHARE = 0.3  # share of counted devices that must dip too
DIP_DEVICE_DROP = 0.15  # a device dips when its usual level in those hours is this far below its own median


def _real_battery(point: Any) -> bool:
    """A stored [day, value] battery point with a real level. Older versions kept values like 255 %."""
    value = point[1] if isinstance(point, (list, tuple)) and len(point) == 2 else None
    return isinstance(value, (int, float)) and not isinstance(value, bool) and 0 <= value <= 100


class Metrics:
    """Per-device LQI hourly averages, hourly message counts and daily battery readings."""

    def __init__(self, path: str) -> None:
        self.path = path
        self.lock = threading.RLock()
        # {ieee: [minute, sum, count, minute, sum, count, ...]} for the last LQI_FINE_KEEP seconds. Memory only.
        self._fine: dict[str, array] = {}
        # {ieee: {"lqi": [[hour_ts, sum, count], ...], "msg": [[hour_ts, count], ...], "bat": [[day_ts, value], ...],
        #         "lqid": [[day_ts, min, sum, count, max], ...], "ping": [[day_ts, ms or None], ...],
        #         "cmd": [[hour_ts, commands, missed, [reply ms, ...]], ...]}}
        # "ping" holds one nightly reply time per router per day; None means it didn't reply.
        # "cmd" counts commands per hour; the list holds reply times of the answered ones (at most
        # CMD_SAMPLES_PER_HOUR, a random sample beyond that).
        # "chg" [[hour_ts, compared, same, {reading: times changed}], ...] says what the messages of an hour
        # changed: how many were compared with the values before, and how many of those repeated them all
        # (see add_changes). Zigbee2MQTT devices only, kept 8 days. Older files lack it.
        # "lqi_run" is a dict, not a list: the current run of identical link quality reports (see _add_lqi_run).
        # "lqid" (daily LQI rollups) was added later. Older files lack it; it's rebuilt from the hourly series.
        # "gaps" is the device's rhythm table (see rhythm.py), "rhythm_since" when it started and "rhythm_last" the
        # time of its last real message. "rhythm_last" is only a clock: load() drops it, since a restart is a deaf period.
        # "rhythm_count" is the number of gaps filed (never decayed), "rhythm_day" the local day (ordinal) the table
        # last decayed, and "rhythm_excused" the start of a silence the user called normal (see teach()).
        # "open" is how long the door of a contact sensor stays open, see open_time.py.
        # "motion" is how often a motion sensor sees somebody when its area does, see motion_blind.py.
        self.series: dict[str, dict[str, Any]] = {}
        # Every change to the series sets `dirty`, and that moves `_rev` on: a summary worked out at one
        # revision is good until the next (see summary()). Both are read and written under the lock.
        self._rev = 0
        # A change known to touch one device's series only (_touch) is noted for that device; every
        # other change moves `_wide_rev`, which ends what is kept for all of them.
        self._wide_rev = 0
        self._dev_rev: dict[str, int] = {}
        self._dirty = False
        # {ieee: (now, revision, no battery estimate, the device's series, summary)}: the last summary
        # worked out per device.
        self._summaries: dict[str, tuple[float, tuple[int, int], bool, dict, dict[str, Any]]] = {}
        # {ieee: (revision, the device's series, no battery estimate, worked out at, good until,
        #         summary, what the message rate needs)}: a summary that stays right while the clock
        # runs, see _steady_until().
        self._steady: dict[str, tuple[tuple[int, int], dict, bool, float, float, dict[str, Any], tuple | None]] = {}
        # {ieee: (revision, the stored rows, the copy)}, see climate().
        self._climates: dict[str, tuple[tuple[int, int], dict, dict[str, list]]] = {}
        # {ieee: (what it was worked out from, rhythm.describe's answer)}, see _describe().
        self._described: dict[str, tuple[tuple, dict[str, Any]]] = {}
        self.local_tz: tzinfo = timezone.utc  # the Tracker sets its own; rhythm slots are local time
        # Devices that filed a gap since their last decay. Memory only: after a restart a device can miss one
        # decay, never get an extra one.
        self._rhythm_filed: set[str] = set()
        # True for a device whose battery level can't be trusted: no estimate or drain for it. The Tracker sets it.
        self.no_battery_estimate: Callable[[str], bool] = lambda ieee: False

    @property
    def dirty(self) -> bool:
        return self._dirty

    @dirty.setter
    def dirty(self, value: bool) -> None:
        self._dirty = value
        if value:
            self._rev += 1
            self._wide_rev = self._rev

    def _touch(self, ieee: str) -> None:
        """`dirty` for a change to this one device's series. Call with the lock held."""
        self._dirty = True
        self._rev += 1
        self._dev_rev[ieee] = self._rev

    def rev_of(self, ieee: str) -> tuple[int, int]:
        """Moves on whenever the device's series may have changed."""
        with self.lock:
            return self._wide_rev, self._dev_rev.get(ieee, 0)

    def load(self) -> None:
        if not os.path.exists(self.path):
            return
        try:
            with open(self.path, encoding="utf-8") as handle:
                data = json.load(handle)
        except (OSError, ValueError):
            return
        with self.lock:
            self.adopt(data)

    def adopt(self, series: Any) -> None:
        """Take series from a file or a backup. A restart or restore is a deaf period, and the data may be hand-edited."""
        with self.lock:
            self.series = series if isinstance(series, dict) else {}
            self._rev += 1
            self._wide_rev = self._rev
            self._summaries.clear()
            self._fine.clear()
            self._steady.clear()
            self._climates.clear()
            self._described.clear()
            for device in self.series.values():
                if not isinstance(device, dict):
                    continue
                device.pop("rhythm_last", None)
                if "open" in device:
                    kept = open_time.clean(device.pop("open"))
                    if kept:
                        device["open"] = kept
                if "motion" in device:
                    kept = motion_blind.clean(device.pop("motion"))
                    if kept:
                        device["motion"] = kept
                if "gaps" in device:
                    device["gaps"] = rhythm.clean(device["gaps"])
                for key in ("rhythm_since", "rhythm_excused"):
                    if key in device and not _finite(device[key]):
                        del device[key]
                for key in ("rhythm_day", "rhythm_count"):
                    value = device.get(key)
                    if key in device and (isinstance(value, bool) or not isinstance(value, int) or value < 0):
                        del device[key]
                if device.get("gaps") and "rhythm_count" not in device:
                    # Files from before the count was kept: the table's weight is the nearest thing to it.
                    device["rhythm_count"] = round(rhythm.total(device["gaps"]))

    def save(self, force: bool = False) -> None:
        with self.lock:
            if not self.dirty and not force:
                return
            try:
                payload = json.dumps(self.series, separators=(",", ":"), allow_nan=False)
            except ValueError:
                # Data saved before readings were checked: store NaN and infinity as no reading.
                payload = json.dumps(_finite_only(self.series), separators=(",", ":"))
            self.dirty = False
        # A unique name and fsync: two saves at once, or a power cut, can't leave a half-written file.
        tmp = f"{self.path}.{os.getpid()}.{threading.get_ident()}.tmp"
        with open(tmp, "w", encoding="utf-8") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, self.path)

    def forget(self, ieee: str) -> dict | None:
        """Drop the device's series and hand it back, so a forget can be undone."""
        with self.lock:
            series = self.series.pop(ieee, None)
            self._fine.pop(ieee, None)
            self._summaries.pop(ieee, None)
            self._steady.pop(ieee, None)
            self._climates.pop(ieee, None)
            self._described.pop(ieee, None)
            if series is not None:
                self.dirty = True
            return series

    def restore(self, ieee: str, series: dict | None) -> None:
        """Put back what forget() returned, in place of anything recorded since."""
        with self.lock:
            if series is None:
                self.series.pop(ieee, None)
            else:
                self.series[ieee] = series
            self.dirty = True

    # ----------------------------------------------------------------- record

    def add_lqi(self, ieee: str, value: Any, now: float | None = None) -> None:
        if not isinstance(value, (int, float)) or isinstance(value, bool) or not math.isfinite(value):
            return
        now = now or time.time()
        hour = int(now // 3600 * 3600)
        with self.lock:
            device = self.series.setdefault(ieee, {})
            if "lqid" not in device:
                device["lqid"] = self._daily_from_hourly(device.get("lqi", []))
            points = device.setdefault("lqi", [])
            if points and points[-1][0] == hour:
                points[-1][1] += float(value)
                points[-1][2] += 1
            else:
                points.append([hour, float(value), 1])
                cutoff = hour - LQI_KEEP_HOURS * 3600
                while points and points[0][0] < cutoff:
                    points.pop(0)
            self._add_daily_lqi(device["lqid"], now, float(value))
            self._add_lqi_run(device, now, float(value))
            self._touch(ieee)

    def add_lqi_fine(self, ieee: str, value: Any, now: float | None = None) -> None:
        """The same reading by the minute, for a message the device sent just now (not a repeated one)."""
        if not _finite(value):
            return
        minute = (now or time.time()) // 60 * 60
        with self.lock:
            points = self._fine.setdefault(ieee, array("d"))
            if points and points[-3] == minute:
                points[-2] += value
                points[-1] += 1
                return
            points.extend((minute, value, 1))
            # Trimmed an hour at a time: cutting the front moves the rest.
            if points[0] < minute - LQI_FINE_KEEP - 3600:
                first = bisect_left(range(0, len(points), 3), minute - LQI_FINE_KEEP, key=lambda i: points[i])
                del points[: first * 3]

    def signal_rows(self, ieees: Iterable[str]) -> dict[str, dict[str, list]]:
        """Copies of the stored link quality as [[time, sum, count], ...] at each resolution, for
        signal_marks.py: {"minutes": {ieee: rows}, "hours": ..., "days": ...}."""
        out: dict[str, dict[str, list]] = {"minutes": {}, "hours": {}, "days": {}}
        with self.lock:
            for ieee in ieees:
                data = self.series.get(ieee) or {}
                fine = self._fine.get(ieee, ())
                out["minutes"][ieee] = [list(fine[i : i + 3]) for i in range(0, len(fine), 3)]
                hourly = [list(p) for p in data.get("lqi") or [] if isinstance(p, list) and len(p) == 3]
                daily = data["lqid"] if "lqid" in data else self._daily_from_hourly(hourly)
                out["hours"][ieee] = hourly
                out["days"][ieee] = [[p[0], p[2], p[3]] for p in daily if isinstance(p, list) and len(p) == 5]
        return out

    def add_rssi(self, ieee: str, value: Any, now: float | None = None) -> None:
        """A Wi-Fi signal reading in dBm: "rssi_h" [[hour, sum, count]] for 14 days, "rssi_d"
        [[day, min, sum, count, max]] for 90 days, "rssi_at" the last sample (one a minute at most)."""
        if not _finite(value):
            return
        value = float(value)
        now = now or time.time()
        with self.lock:
            device = self.series.setdefault(ieee, {})
            last = device.get("rssi_at")
            if _finite(last) and 0 <= now - last < RSSI_MIN_SECONDS:
                return
            device["rssi_at"] = now
            hour = int(now // 3600 * 3600)
            points = device.setdefault("rssi_h", [])
            if points and points[-1][0] == hour:
                points[-1][1] += value
                points[-1][2] += 1
            else:
                points.append([hour, value, 1])
                cutoff = hour - LQI_KEEP_HOURS * 3600
                while points and points[0][0] < cutoff:
                    points.pop(0)
            self._add_daily_lqi(device.setdefault("rssi_d", []), now, value)
            self._touch(ieee)

    def add_climate(self, ieee: str, reading: str, value: Any, now: float | None = None) -> None:
        """A temperature or humidity reading: "clim" {reading: [[hour, sum, count]]} for 14 days, read by
        the sensors-that-disagree check (sensor_disagree.py). Files from before it have no "clim"."""
        if not _finite(value):
            return
        with self.lock:
            device = self.series.setdefault(ieee, {})
            store = device.get("clim")
            if not isinstance(store, dict):
                store = device["clim"] = {}
            rows = store.get(reading)
            if not isinstance(rows, list):
                rows = store[reading] = []
            sensor_disagree.add(rows, float(value), now or time.time())
            self._touch(ieee)

    def climate(self, ieee: str) -> dict[str, list]:
        """A copy of the device's hourly temperature and humidity rows: {reading: [[hour, sum, count]]}.

        The copy is kept until the device's series changes, and every caller gets the same one: it is
        for reading only."""
        with self.lock:
            store = (self.series.get(ieee) or {}).get("clim")
            if not isinstance(store, dict):
                return {}
            rev = (self._wide_rev, self._dev_rev.get(ieee, 0))
            kept = self._climates.get(ieee)
            if kept is not None and kept[0] == rev and kept[1] is store:
                return kept[2]
            out = {
                key: [list(r) for r in rows if isinstance(r, list)]
                for key, rows in store.items()
                if isinstance(rows, list)
            }
            self._climates[ieee] = (rev, store, out)
            return out

    def clear_climate(self, ieee: str, reading: str) -> None:
        """Forget a reading's hourly rows: after its calibration changes the old ones no longer compare."""
        with self.lock:
            store = (self.series.get(ieee) or {}).get("clim")
            if isinstance(store, dict) and store.pop(reading, None) is not None:
                self.dirty = True

    def add_energy(self, ieee: str, total: Any, now: float | None = None) -> None:
        """A metering device's energy total in kWh: "kwh" [[day, total, at]], the last total of each day
        (see energy_use.py). Files from before it have no "kwh"."""
        with self.lock:
            device = self.series.setdefault(ieee, {})
            rows = device.get("kwh")
            if not isinstance(rows, list):
                rows = []
            if energy_use.add(rows, total, now or time.time()):
                device["kwh"] = rows
                self._touch(ieee)

    def energy_rows(self, ieee: str) -> list[list[float]]:
        """A clean copy of the device's daily energy totals."""
        with self.lock:
            return energy_use.clean((self.series.get(ieee) or {}).get("kwh"))

    def add_battery_temp(self, ieee: str, value: Any, now: float | None = None) -> None:
        """A battery device's own temperature: "btemp" [[day, sum, count]] for 30 days, read by the
        cold-weather allowance on its battery estimate (battery_cold.py). Older files have no "btemp"."""
        if not _finite(value):
            return
        with self.lock:
            device = self.series.setdefault(ieee, {})
            rows = device.get("btemp")
            if not isinstance(rows, list):
                rows = device["btemp"] = []
            battery_cold.add(rows, float(value), now or time.time())
            self._touch(ieee)

    def battery_temp(self, ieee: str, now: float | None = None) -> float | None:
        """The device's mean temperature over the last 7 days, or None without enough readings."""
        with self.lock:
            return battery_cold.mean_temp((self.series.get(ieee) or {}).get("btemp"), now or time.time())

    def rssi_summary(self, ieee: str, now: float) -> dict[str, Any]:
        """{"avg_24h", "avg_week" (the 7 days before today), "today", "hourly": [[hour, avg], ...]} in dBm."""
        with self.lock:
            data = self.series.get(ieee) or {}
            hourly = [
                list(p) for p in data.get("rssi_h", []) if isinstance(p, list) and len(p) == 3 and all(map(_finite, p))
            ]
            daily = [
                list(p) for p in data.get("rssi_d", []) if isinstance(p, list) and len(p) == 5 and all(map(_finite, p))
            ]
        today = int(now // 86400 * 86400)

        def mean(rows: list, sum_at: int, count_at: int) -> float | None:
            total = sum(r[sum_at] for r in rows)
            count = sum(r[count_at] for r in rows)
            return round(total / count, 1) if count else None

        return {
            "avg_24h": mean([p for p in hourly if p[0] > now - 86400], 1, 2),
            "avg_week": mean([d for d in daily if today - 7 * 86400 <= d[0] < today], 2, 3),
            "today": mean([d for d in daily if d[0] == today], 2, 3),
            "hourly": [[p[0], round(p[1] / p[2], 1)] for p in hourly if p[0] > now - RSSI_CHART_HOURS * 3600 and p[2]],
        }

    @staticmethod
    def _lqi_run(device: dict) -> dict | None:
        """The stored run of identical link quality reports, or None when it's missing or damaged."""
        run = device.get("lqi_run")
        if not isinstance(run, dict):
            return None
        if not all(_finite(run.get(key)) for key in ("value", "count", "since")):
            return None
        previous = [
            [p[0], p[1]]
            for p in (run.get("previous") if isinstance(run.get("previous"), list) else [])
            if isinstance(p, list) and len(p) == 2 and _finite(p[0]) and _finite(p[1])
        ]
        return {"value": run["value"], "count": int(run["count"]), "since": run["since"], "previous": previous}

    @classmethod
    def _add_lqi_run(cls, device: dict, now: float, value: float) -> None:
        """Count identical link quality reports in a row: device["lqi_run"] = {"value", "count",
        "since", "previous": [[earlier value, when it last showed], ...]} (newest earlier values, each once)."""
        run = cls._lqi_run(device)
        if run is None:
            device["lqi_run"] = {"value": value, "count": 1, "since": now, "previous": []}
            return
        if run["value"] == value:
            run["count"] += 1
        else:
            previous = [p for p in run["previous"] if p[0] != run["value"] and p[0] != value]
            previous.append([run["value"], now])
            run = {"value": value, "count": 1, "since": now, "previous": previous[-STUCK_PREVIOUS_KEEP:]}
        device["lqi_run"] = run

    @classmethod
    def lqi_stuck(cls, device: dict, now: float) -> dict | None:
        """{"value", "count", "seconds"} when the device's link quality reading looks stuck, else None.

        Stuck means the same value on STUCK_REPORTS reports in a row over at least STUCK_SECONDS, on a
        device whose reading showed STUCK_VARIED different values in the STUCK_VARIED_DAYS before the
        run began. The last part leaves out devices that always report one fixed value. Neither the top
        of the scale nor a device whose readings still change is stuck: a steady link looks the same."""
        run = cls._lqi_run(device)
        if run is None or run["count"] < STUCK_REPORTS or now - run["since"] < STUCK_SECONDS:
            return None
        earliest = run["since"] - STUCK_VARIED_DAYS * 86400
        varied = {p[0] for p in run["previous"] if p[1] >= earliest}
        if len(varied) < STUCK_VARIED or run["value"] >= LQI_MAX or cls._readings_moved(device, now):
            return None
        return {"value": run["value"], "count": run["count"], "seconds": int(now - run["since"])}

    @staticmethod
    def _readings_moved(device: dict, now: float) -> bool:
        """Whether a message changed a reading in the last STUCK_SECONDS (see add_changes). Counted in whole
        hours, so the answer only turns on the hour, when a kept summary ends anyway (_steady_until)."""
        first = int(now // 3600 * 3600) - STUCK_SECONDS
        rows = device.get("chg")
        return any(
            report_pattern.change_row(row) and row[0] >= first and row[1] > row[2]
            for row in (rows if isinstance(rows, list) else [])
        )

    @staticmethod
    def _add_daily_lqi(daily: list, now: float, value: float) -> None:
        day = int(now // 86400 * 86400)
        if daily and daily[-1][0] == day:
            entry = daily[-1]
            entry[1] = min(entry[1], value)
            entry[2] += value
            entry[3] += 1
            entry[4] = max(entry[4], value)
            return
        daily.append([day, value, value, 1, value])
        cutoff = day - LQI_DAILY_KEEP_DAYS * 86400
        while daily and daily[0][0] < cutoff:
            daily.pop(0)

    @staticmethod
    def _daily_from_hourly(hourly: list) -> list:
        """Daily rollups rebuilt from hourly averages (used for data recorded before daily rollups existed).

        Min and max here are the lowest and highest hourly average, not single readings.
        """
        days: dict[int, list[float]] = {}
        for hour, value_sum, n in hourly:
            if not n:
                continue
            avg = round(value_sum / n, 1)
            day = int(hour // 86400 * 86400)
            entry = days.get(day)
            if entry is None:
                days[day] = [avg, value_sum, n, avg]
            else:
                entry[0] = min(entry[0], avg)
                entry[1] += value_sum
                entry[2] += n
                entry[3] = max(entry[3], avg)
        return [[day, *days[day]] for day in sorted(days)][-LQI_DAILY_KEEP_DAYS:]

    def add_message(self, ieee: str, now: float | None = None, *, real: bool = True, limit: int | None = None) -> None:
        """Count a message in the hour. real=False (a ZHA battery event) files no rhythm gap and keeps its clock.
        The tracker leaves replayed states out before calling this.

        limit: the silent limit in force for this device. Once learned, a gap longer than it ended an outage
        and counts half.
        """
        now = now or time.time()
        hour = int(now // 3600 * 3600)
        with self.lock:
            device = self.series.setdefault(ieee, {})
            points = device.setdefault("msg", [])
            if points and points[-1][0] == hour:
                points[-1][1] += 1
            else:
                points.append([hour, 1])
                cutoff = hour - MSG_KEEP_HOURS * 3600
                while points and points[0][0] < cutoff:
                    points.pop(0)
            if real:
                self._file_gap(ieee, device, now, limit)
            self._touch(ieee)

    def add_changes(self, ieee: str, changed: list[str], now: float | None = None) -> None:
        """Count a message that was compared with the device's values before it. changed: the readings it
        changed, empty when it repeated them all. A damaged row is treated as missing."""
        now = now or time.time()
        hour = int(now // 3600 * 3600)
        with self.lock:
            device = self.series.setdefault(ieee, {})
            rows = device.get("chg")
            if not isinstance(rows, list):
                rows = device["chg"] = []
            if not (rows and report_pattern.change_row(rows[-1]) and rows[-1][0] == hour):
                cutoff = hour - CHG_KEEP_HOURS * 3600
                rows[:] = [r for r in rows if report_pattern.change_row(r) and r[0] >= cutoff]
                rows.append([hour, 0, 0, {}])
            row = rows[-1]
            row[1] += 1
            if not changed:
                row[2] += 1
            counts = row[3]
            for key in changed:
                if len(key) > CHG_MAX_KEY or (key not in counts and len(counts) >= CHG_MAX_KEYS):
                    continue
                kept = counts.get(key)
                counts[key] = (kept if _finite(kept) else 0) + 1
            self._touch(ieee)

    def message_hours(self, first: int, before: int, skip: set[str]) -> dict[int, int]:
        """Messages per hour over every device but those in `skip`, for hours from `first` up to `before`."""
        out: dict[int, int] = {}
        with self.lock:
            for ieee, data in self.series.items():
                rows = data.get("msg")
                if ieee in skip or not isinstance(rows, list):
                    continue
                for row in reversed(rows):
                    if not isinstance(row, list) or len(row) != 2 or not _finite(row[0]) or not _finite(row[1]):
                        continue
                    if row[0] < first:
                        break
                    if row[0] < before:
                        out[int(row[0])] = out.get(int(row[0]), 0) + int(row[1])
        return out

    def pattern_rows(self, ieee: str) -> tuple[list, list]:
        """Copies of the hourly message counts and of what changed, for report_pattern.build."""
        with self.lock:
            data = self.series.get(ieee) or {}
            messages, changes = data.get("msg"), data.get("chg")
            return (
                [list(p) for p in messages if isinstance(p, list)] if isinstance(messages, list) else [],
                [[*r[:3], dict(r[3])] for r in changes if report_pattern.change_row(r)]
                if isinstance(changes, list)
                else [],
            )

    def _file_gap(self, ieee: str, device: dict, now: float, limit: int | None) -> None:
        last = device.get("rhythm_last")
        weight = None
        excused = device.pop("rhythm_excused", None)
        if _finite(excused) and 0 < now - excused < rhythm.MAX_LIMIT:
            # The silence the user called normal ends here: all of it counts as taught.
            last, weight = excused, rhythm.WEIGHT_TAUGHT
        if _finite(last) and now > last:
            gap = now - last
            band = rhythm.band_of(gap)
            if band is not None:
                if weight is None:
                    learned = rhythm.learned(device.get("rhythm_count", 0), device.get("rhythm_since"), now)
                    over = learned and bool(limit) and gap > limit
                    weight = rhythm.WEIGHT_OVER if over else rhythm.WEIGHT_NORMAL
                rhythm.add(device.setdefault("gaps", {}), rhythm.slot_of(last, self.local_tz), band, weight)
                device["rhythm_count"] = device.get("rhythm_count", 0) + 1
                self._rhythm_filed.add(ieee)
        device["rhythm_last"] = now
        device.setdefault("rhythm_since", now)

    # ----------------------------------------------------------------- rhythm

    def deaf(self, ieees: Iterable[str] | None = None) -> None:
        """The app could not hear these devices (None = all): the gap their next message ends is not filed."""
        with self.lock:
            for ieee in list(self.series) if ieees is None else ieees:
                device = self.series.get(ieee)
                if device is not None:
                    device.pop("rhythm_last", None)
                    self._open_unknown(device)

    # --------------------------------------------------------------- open time

    def note_open(self, ieee: str, is_open: bool, now: float | None = None) -> bool:
        """A contact sensor sent its state. True when the door was opened or closed."""
        with self.lock:
            device = self.series.setdefault(ieee, {})
            store = device.get("open")
            if not isinstance(store, dict):
                store = device["open"] = {}
            changed = open_time.note(store, is_open, now or time.time(), self.local_tz)
            if changed:
                self._touch(ieee)
            return changed

    @staticmethod
    def _open_unknown(device: dict) -> None:
        store = device.get("open")
        if isinstance(store, dict):
            store.pop("now", None)

    def open_unknown(self, ieee: str) -> None:
        """The sensor can't be heard: how long the door has been open is no longer known."""
        with self.lock:
            self._open_unknown(self.series.get(ieee) or {})

    def open_too_long(self, ieee: str, now: float) -> dict[str, Any] | None:
        with self.lock:
            store = (self.series.get(ieee) or {}).get("open")
            return open_time.too_long(store, now, self.local_tz) if isinstance(store, dict) else None

    def open_info(self, ieee: str) -> dict[str, Any] | None:
        """What was learned (open_time.describe), with "since" while the door is open. None for a device that
        never sent a contact state."""
        with self.lock:
            store = (self.series.get(ieee) or {}).get("open")
            if not isinstance(store, dict):
                return None
            out = open_time.describe(store)
            last = store.get("now")
            if last and last[0]:
                out["since"] = int(last[1])
                out["part"] = open_time.slot(last[1], self.local_tz)[1]
            return out

    def merge_open(self, old: str, new: str) -> None:
        """A replacement: what the old sensor learned about the door moves to the new one."""
        with self.lock:
            store = (self.series.get(old) or {}).get("open")
            if not isinstance(store, dict) or not store.get("rows"):
                return
            mine = self.series.setdefault(new, {}).setdefault("open", {})
            open_time.merge(mine, store)
            # A move, not a copy: running Replace again for the same pair adds nothing twice.
            store.pop("rows")
            self.dirty = True

    # ----------------------------------------------------------------- motion

    @contextmanager
    def motion_store(self, ieee: str, area: str, keep: bool = True) -> Iterator[dict]:
        """A motion sensor's store (motion_blind.py), with the lock held. What was learned in another area says
        nothing about this one, so it starts afresh there. keep=False: only to look at it."""
        with self.lock:
            store = (self.series.get(ieee) or {}).get("motion")
            if not isinstance(store, dict) or store.get("area") != area:
                store = {"area": area}
                if keep:
                    self.series.setdefault(ieee, {})["motion"] = store
            yield store
            if keep:
                self._touch(ieee)

    def motion_unheard(self, ieees: Iterable[str]) -> None:
        with self.lock:
            for ieee in ieees:
                store = (self.series.get(ieee) or {}).get("motion")
                if isinstance(store, dict):
                    motion_blind.unheard(store)

    # ------------------------------------------------------------------ rhythm

    def teach(self, ieee: str, last_seen: float | None = None) -> bool:
        """ "This is normal for this device": the silence it is in now raises no Stopped reporting until it next
        reports, and is then filed at weight 4. It starts at the device's last real message, or at last_seen
        when that clock was cleared (a restart). After MAX_LIMIT (7 days) the mark is ignored."""
        with self.lock:
            device = self.series.get(ieee) or {}
            start = device.get("rhythm_last")
            start = start if _finite(start) else last_seen
            if not _finite(start):
                return False
            device = self.series.setdefault(ieee, device)
            device["rhythm_excused"] = start
            device.setdefault("rhythm_since", start)
            self.dirty = True
        return True

    def forget_rhythm(self, ieee: str) -> None:
        with self.lock:
            device = self.series.get(ieee)
            if device is not None:
                for key in ("gaps", "rhythm_since", "rhythm_last", "rhythm_excused", "rhythm_day", "rhythm_count"):
                    device.pop(key, None)
                self.dirty = True
            self._rhythm_filed.discard(ieee)

    def merge_rhythm(self, old: str, new: str) -> None:
        """A replacement: the old device's table moves into the new one's, added key by key. The clocks
        (rhythm_last, rhythm_excused, rhythm_day) stay with each device."""
        with self.lock:
            source = self.series.get(old) or {}
            if not source.get("gaps"):
                return
            mine = self.series.setdefault(new, {})
            gaps = mine.setdefault("gaps", {})
            for key, weight in source["gaps"].items():
                gaps[key] = gaps.get(key, 0.0) + weight
            starts = [t for t in (source.get("rhythm_since"), mine.get("rhythm_since")) if _finite(t)]
            if starts:
                mine["rhythm_since"] = min(starts)
            mine["rhythm_count"] = mine.get("rhythm_count", 0) + source.get("rhythm_count", 0)
            # A move, not a copy: running Replace again for the same pair adds nothing twice.
            for key in ("gaps", "rhythm_count", "rhythm_since"):
                source.pop(key, None)
            self.dirty = True

    def rhythm(self, ieee: str, now: float | None = None, last_seen: float | None = None) -> dict[str, Any]:
        """rhythm.describe() plus "limit": the silent limit for the slot of last_seen, None until learned,
        for a device that isn't steady, and while a silence is excused ("excused": True); "slot_longest":
        the upper edge of the band that limit was built from (before the margin and the clamp), None
        without a limit."""
        now = now or time.time()
        with self.lock:
            device = self.series.get(ieee) or {}
            slot = rhythm.slot_of(last_seen, self.local_tz) if last_seen is not None else None
            out = self._describe(
                ieee, device.get("gaps") or {}, device.get("rhythm_since"), now, device.get("rhythm_count", 0), slot
            )
            excused = device.get("rhythm_excused")
            out["excused"] = _finite(excused) and now - excused < rhythm.MAX_LIMIT
        found = out.pop("slot_limit")
        out["limit"] = found if out["learned"] and not out["excused"] else None
        if not out["limit"]:
            out["slot_longest"] = None
        return out

    def _describe(self, ieee: str, gaps: dict, since: Any, now: float, count: Any, slot: int | None) -> dict[str, Any]:
        """rhythm.describe(), kept per device for as long as everything it reads stays the same: the
        table itself, the slot, and the two things it takes from the clock (whole days since the first
        message, and whether the rhythm is learned). Called with the lock held."""
        try:
            key = (
                tuple(gaps.items()),
                since,
                count,
                type(count),
                slot,
                max(0, int((now - since) // 86400)) if since is not None else 0,
                rhythm.learned(count, since, now),
            )
            kept = self._described.get(ieee)
            hit = kept is not None and kept[0] == key
        except TypeError:
            # A damaged table or count: nothing is kept for it.
            return rhythm.describe(gaps, since, now, count, slot)
        if not hit:
            kept = self._described[ieee] = (key, rhythm.describe(gaps, since, now, count, slot))
        out = dict(kept[1])
        for name in ("usual", "sleep_slots"):
            if isinstance(out[name], list):
                out[name] = list(out[name])
        return out

    def decay_rhythm(self, now: float | None = None) -> None:
        """One day's decay for each device that filed a gap since its last one, at most once per local day.
        A device that stays silent keeps its table as it is. Safe to call often."""
        now = now or time.time()
        day = datetime.fromtimestamp(now, self.local_tz).toordinal()
        with self.lock:
            for ieee in list(self._rhythm_filed):
                device = self.series.get(ieee)
                if not isinstance(device, dict):
                    self._rhythm_filed.discard(ieee)
                    continue
                if device.get("rhythm_day") == day:
                    continue
                if device.get("gaps"):
                    rhythm.decay(device["gaps"])
                device["rhythm_day"] = day
                self._rhythm_filed.discard(ieee)
                self.dirty = True

    def add_battery(self, ieee: str, value: Any, now: float | None = None) -> float | None:
        """Record a battery reading. Returns the previous day's value if this looks like a replacement."""
        # Outside 0-100 % isn't a real battery level (see odd_readings): never part of an estimate.
        if not isinstance(value, (int, float)) or isinstance(value, bool) or not math.isfinite(value):
            return None
        if not 0 <= value <= 100:
            return None
        now = now or time.time()
        day = int(now // 86400 * 86400)
        replaced_from = None
        with self.lock:
            points = self.series.setdefault(ieee, {}).setdefault("bat", [])
            if points and points[-1][0] == day:
                if value - points[-1][1] >= 25:
                    replaced_from = points[-1][1]
                points[-1][1] = float(value)
            else:
                if points and value - points[-1][1] >= 25:
                    replaced_from = points[-1][1]
                points.append([day, float(value)])
                cutoff = day - BATTERY_KEEP_DAYS * 86400
                while points and points[0][0] < cutoff:
                    points.pop(0)
            self._touch(ieee)
        return replaced_from

    def add_ping(self, ieee: str, ms: float | None, now: float | None = None) -> None:
        """Record tonight's reply time for a router (None for no reply). One value per day; a rerun replaces it."""
        if ms is not None and (
            not isinstance(ms, (int, float)) or isinstance(ms, bool) or not math.isfinite(ms) or ms < 0
        ):
            return
        now = now or time.time()
        day = int(now // 86400 * 86400)
        value = None if ms is None else round(float(ms))
        with self.lock:
            points = self.series.setdefault(ieee, {}).setdefault("ping", [])
            if points and points[-1][0] == day:
                points[-1][1] = value
            else:
                points.append([day, value])
                cutoff = day - PING_KEEP_DAYS * 86400
                while points and points[0][0] <= cutoff:
                    points.pop(0)
            self._touch(ieee)

    def add_command(self, ieee: str, ms: float | None, now: float | None = None) -> None:
        """Record one command: its reply time in ms, or None when no state message came back in time."""
        if ms is not None and (
            not isinstance(ms, (int, float)) or isinstance(ms, bool) or not math.isfinite(ms) or ms < 0
        ):
            return
        now = now or time.time()
        hour = int(now // 3600 * 3600)
        with self.lock:
            points = self.series.setdefault(ieee, {}).setdefault("cmd", [])
            if points and points[-1][0] == hour:
                entry = points[-1]
            else:
                entry = [hour, 0, 0, []]
                points.append(entry)
                cutoff = hour - CMD_KEEP_HOURS * 3600
                while points and points[0][0] < cutoff:
                    points.pop(0)
            entry[1] += 1
            if ms is None:
                entry[2] += 1
            else:
                value = round(float(ms))
                samples = entry[3]
                if len(samples) < CMD_SAMPLES_PER_HOUR:
                    samples.append(value)
                else:
                    # Reservoir sampling: every answered command this hour has the same chance to be kept.
                    slot = random.randrange(entry[1] - entry[2])
                    if slot < CMD_SAMPLES_PER_HOUR:
                        samples[slot] = value
            self._touch(ieee)

    @staticmethod
    def command_stats(points: list[list], now: float) -> dict[str, Any]:
        """Command counts and reply times: last 24 h, the 7 days before as the usual, and a daily chart.

        Also the two checks: "slow" (typical reply over CMD_SLOW_MS, or CMD_SLOW_FACTOR times its usual
        and over CMD_SLOW_FLOOR_MS) and "missed_share" (CMD_MISSED_SHARE or more without a reply), each
        only with at least CMD_MIN commands in the last 24 h.
        """
        hour_now = int(now // 3600 * 3600)
        recent = [p for p in points if p[0] > hour_now - 24 * 3600]
        base = [p for p in points if hour_now - 8 * 86400 < p[0] <= hour_now - 24 * 3600]

        def pick(rows: list[list]) -> tuple[int, int, list[float]]:
            samples = sorted(ms for row in rows for ms in row[3] if _finite(ms))
            return sum(row[1] for row in rows), sum(row[2] for row in rows), samples

        commands, missed, samples = pick(recent)
        _, _, base_samples = pick(base)
        out: dict[str, Any] = {
            "commands_24h": commands,
            "missed_24h": missed,
            "median_ms": round(_median(samples)) if samples else None,
            "p90_ms": round(samples[math.ceil(0.9 * len(samples)) - 1]) if samples else None,
            "usual_ms": round(_median(base_samples)) if len(base_samples) >= CMD_BASE_MIN else None,
        }
        today = int(now // 86400 * 86400)
        days: dict[int, list] = {}
        for row in points:
            day = int(row[0] // 86400 * 86400)
            if day > today - CMD_CHART_DAYS * 86400:
                entry = days.setdefault(day, [0, 0, []])
                entry[0] += row[1]
                entry[1] += row[2]
                entry[2].extend(ms for ms in row[3] if _finite(ms))
        # [day_ts, typical ms (None when every command was missed), commands, missed]
        out["daily"] = [[day, round(_median(v[2])) if v[2] else None, v[0], v[1]] for day, v in sorted(days.items())]

        median_ms, usual_ms = out["median_ms"], out["usual_ms"]
        answered = len(samples)
        if commands >= CMD_MIN and answered >= CMD_MIN and median_ms is not None:
            if median_ms > CMD_SLOW_MS:
                out["slow"] = {"median_ms": median_ms, "usual_ms": usual_ms, "n": commands}
            elif usual_ms and median_ms > CMD_SLOW_FLOOR_MS and median_ms >= CMD_SLOW_FACTOR * usual_ms:
                out["slow"] = {"median_ms": median_ms, "usual_ms": usual_ms, "n": commands, "rise": True}
        if commands >= CMD_MIN and missed / commands >= CMD_MISSED_SHARE:
            out["missed_share"] = {"missed": missed, "n": commands, "percent": round(missed / commands * 100)}
        return out

    @staticmethod
    def ping_slowdown(points: list[list], now: float) -> dict | None:
        """Median reply time over the last SLOW_RECENT_DAYS days against the SLOW_BASE_DAYS days before.

        Returns {"from": ms, "to": ms} when the router got more than SLOW_FACTOR times slower and is
        above SLOW_MIN_MS, else None. Nights without a reply are left out (the offline check covers those).
        """
        today = int(now // 86400 * 86400)
        recent_start = today - (SLOW_RECENT_DAYS - 1) * 86400
        base_start = recent_start - SLOW_BASE_DAYS * 86400
        recent = [ms for day, ms in points if ms is not None and day >= recent_start and day <= today]
        base = [ms for day, ms in points if ms is not None and base_start <= day < recent_start]
        if len(recent) < SLOW_MIN_RECENT or len(base) < SLOW_MIN_BASE:
            return None
        now_ms, usual_ms = _median(recent), _median(base)
        if now_ms <= SLOW_MIN_MS or now_ms <= SLOW_FACTOR * usual_ms:
            return None
        return {"from": round(usual_ms), "to": round(now_ms)}

    # ---------------------------------------------------------------- summary

    def summary(self, ieee: str, now: float | None = None, max_age: float = 0.0) -> dict[str, Any]:
        """The device's figures at `now`. One build of the page data asks for the same device at the
        same moment several times: the answer is kept until the clock or the device's series moves on.

        max_age: the page data takes figures worked out up to this many seconds before `now`, as long
        as the device's series has not changed since (Tracker.figure_seconds)."""
        now = now or time.time()
        no_estimate = bool(self.no_battery_estimate(ieee))
        with self.lock:
            data = self.series.get(ieee)
            kept = self._summaries.get(ieee)
            rev = (self._wide_rev, self._dev_rev.get(ieee, 0))
            if (
                kept is not None
                and (kept[0] == now or 0 <= now - kept[0] <= max_age)
                and kept[1] == rev
                and kept[2] == no_estimate
                and kept[3] is data
            ):
                return dict(kept[4])
            steady = self._steady.get(ieee)
        hit = (
            steady is not None
            and steady[0] == rev
            and steady[1] is data
            and steady[2] == no_estimate
            and steady[3] <= now < steady[4]
        )
        if hit:
            # Worked out earlier, and nothing in it can have turned since: only the message rate
            # counts the minutes of the running hour.
            out = dict(steady[5])
            if steady[6] is not None:
                out["msg_rate_6h"] = self._msg_rate(*steady[6], now)
        else:
            out = self._summary(ieee, now, no_estimate)
        with self.lock:
            if data is not None and self.series.get(ieee) is data:
                self._summaries[ieee] = (now, rev, no_estimate, data, out)
                if not hit:
                    self._keep_steady(ieee, data, rev, no_estimate, now, out)
            else:
                self._summaries.pop(ieee, None)
                self._steady.pop(ieee, None)
        return dict(out)

    @staticmethod
    def _msg_rate(hour_now: int, first: float, total: float, now: float) -> float:
        """Messages an hour over the last 6 hours, as _summary works it out."""
        covered = (hour_now - max(first, hour_now - 5 * 3600)) / 3600 + max(0.25, (now - hour_now) / 3600)
        return round(total / covered, 1)

    def _keep_steady(
        self, ieee: str, data: dict, rev: tuple[int, int], no_estimate: bool, now: float, out: dict[str, Any]
    ) -> None:
        """Keep a summary just worked out for as long as it stays right. Called with the lock held."""
        self._steady.pop(ieee, None)
        # Only when the series is still the one the summary was worked out from.
        if (self._wide_rev, self._dev_rev.get(ieee, 0)) != rev:
            return
        try:
            until = self._steady_until(data, out, now)
            rate = None
            if "msg_rate_6h" in out:
                hour_now = int(now // 3600 * 3600)
                recent = [(hour, n) for hour, n in data["msg"] if hour > hour_now - 6 * 3600]
                rate = (hour_now, recent[0][0], sum(n for _, n in recent))
                if self._msg_rate(*rate, now) != out["msg_rate_6h"]:
                    return
        except (TypeError, ValueError, KeyError, IndexError, OverflowError):
            return
        if until > now:
            self._steady[ieee] = (rev, data, no_estimate, now, until, out, rate)

    @staticmethod
    def _steady_until(data: dict, out: dict[str, Any], now: float) -> float:
        """The moment up to which a summary worked out at `now` stays the same, bar its message rate;
        `now` itself when it can't be kept.

        A summary reads the clock in three ways. As the hour and the day it is in: those hold until
        the next full hour. As "is this row newer than now - span": that turns when the clock passes
        row + span, so the first such moment still ahead ends it. And as a count of seconds in what
        it says (a stuck link quality, an odd message rate or signal): those are never kept."""
        if "lqi_stuck" in out:
            return now
        odd = out.get("odd")
        if odd and ("messages" in odd or "signal" in odd):
            return now
        until = float(int(now // 3600 * 3600) + 3600)
        turns = []
        # The message counts are only ever compared with the hour the clock is in.
        for rows, spans in ((data.get("lqi", []), STEADY_LQI_SPANS), (data.get("bat", []), STEADY_BAT_SPANS)):
            if not rows:
                continue
            stamps = [p[0] for p in rows]
            # Times the app wrote itself only: with anything else the summary is worked out every time.
            if not set(map(type, stamps)) <= _STAMPS or not all(map(math.isfinite, stamps)):
                return now
            turns.append((sorted(stamps), spans))
        run = data.get("lqi_run")
        since = run.get("since") if isinstance(run, dict) else None
        if _finite(since):
            turns.append(([since], (STUCK_SECONDS,)))
        for stamps, spans in turns:
            for span in spans:
                # The first row whose moment (row + span) is not clearly past.
                at = bisect_left(stamps, now - STEADY_MARGIN - span)
                if at == len(stamps):
                    continue
                turn = stamps[at] + span
                if turn < now + STEADY_MARGIN:
                    return now
                until = min(until, turn - STEADY_MARGIN)
        return until

    def _summary(self, ieee: str, now: float, no_estimate: bool) -> dict[str, Any]:
        with self.lock:
            data = self.series.get(ieee) or {}
            lqi = [list(p) for p in data.get("lqi", [])]
            stuck = self.lqi_stuck(data, now)
            msg = [list(p) for p in data.get("msg", [])]
            bat = [list(p) for p in data.get("bat", []) if _real_battery(p)]
            ping = [list(p) for p in data.get("ping", [])]
            # Restored backups can hold anything: skip rows that aren't [hour, commands, missed, [ms, ...]].
            cmd = [
                [p[0], p[1], p[2], list(p[3])]
                for p in data.get("cmd", [])
                if isinstance(p, list) and len(p) == 4 and all(_finite(x) for x in p[:3]) and isinstance(p[3], list)
            ]
        out: dict[str, Any] = {}
        if stuck:
            out["lqi_stuck"] = stuck

        if cmd:
            out["cmd"] = self.command_stats(cmd, now)

        if ping:
            today = int(now // 86400 * 86400)
            out["ping_daily"] = [p for p in ping if p[0] > today - PING_CHART_DAYS * 86400]
            slow = self.ping_slowdown(ping, now)
            if slow:
                out["ping_slow"] = slow

        if lqi:

            def avg_since(seconds: float, until: float | None = None) -> float | None:
                total = count = 0.0
                for hour, value_sum, n in lqi:
                    if hour >= now - seconds and (until is None or hour < now - until):
                        total += value_sum
                        count += n
                return round(total / count, 1) if count else None

            out["lqi_24h"] = avg_since(86400)
            out["lqi_prev_7d"] = avg_since(8 * 86400, 86400)
            out["lqi_7d"] = avg_since(7 * 86400)
            # 7-day sparkline in 4-hour buckets
            buckets: dict[int, list[float]] = {}
            for hour, value_sum, n in lqi:
                if hour >= now - 7 * 86400:
                    key = int(hour // 14400 * 14400)
                    bucket = buckets.setdefault(key, [0.0, 0])
                    bucket[0] += value_sum
                    bucket[1] += n
            out["lqi_spark"] = [[key, round(v[0] / v[1], 1)] for key, v in sorted(buckets.items()) if v[1]]

        if msg:
            hour_now = int(now // 3600 * 3600)
            out["msg_24h"] = sum(n for hour, n in msg if hour > hour_now - 24 * 3600)
            # Rate over the last 6 hours, counting the current (partial) hour as a fraction.
            recent = [(hour, n) for hour, n in msg if hour > hour_now - 6 * 3600]
            if recent:
                covered = (hour_now - max(recent[0][0], hour_now - 5 * 3600)) / 3600 + max(
                    0.25, (now - hour_now) / 3600
                )
                out["msg_rate_6h"] = round(sum(n for _, n in recent) / covered, 1)
            older = [(hour, n) for hour, n in msg if hour_now - 8 * 86400 <= hour <= hour_now - 86400]
            if len(older) >= 48:
                span_hours = (older[-1][0] - older[0][0]) / 3600 + 1
                out["msg_rate_prev"] = round(sum(n for _, n in older) / span_hours, 1)

        if bat:
            out["battery_spark"] = [[day, value] for day, value in bat if day >= now - 120 * 86400]
        if bat and not no_estimate:
            out["battery_estimate_days"] = self._battery_estimate(bat, now)
            drain = self._battery_drain(bat, now)
            if drain:
                out["battery_drain"] = drain
        # Sharp, lasting departures from the device's own normal (see odd_behaviour.py).
        odd = odd_behaviour.find(msg, None if no_estimate else bat, lqi, now)
        if odd:
            out["odd"] = odd
        return out

    @staticmethod
    def _slope(points: list[list[float]]) -> float | None:
        """Least-squares slope in % per day."""
        if len(points) < 2:
            return None
        xs = [p[0] / 86400 for p in points]
        ys = [p[1] for p in points]
        mean_x = sum(xs) / len(xs)
        mean_y = sum(ys) / len(ys)
        denom = sum((x - mean_x) ** 2 for x in xs)
        if not denom:
            return None
        return sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys, strict=True)) / denom

    @classmethod
    def _battery_drain(cls, points: list[list[float]], now: float) -> dict | None:
        """Compare the last 14 days' drain with the device's own rate since the last battery change."""
        start = 0
        for index in range(1, len(points)):
            if points[index][1] - points[index - 1][1] >= 25:
                start = index
        since = points[start:]
        cutoff = now - DRAIN_RECENT_DAYS * 86400
        recent = [p for p in since if p[0] >= cutoff]
        usual = [p for p in since if p[0] < cutoff]
        if len(recent) < 5 or len(usual) < 10 or usual[-1][0] - usual[0][0] < 21 * 86400:
            return None
        recent_slope = cls._slope(recent)
        usual_slope = cls._slope(usual)
        if recent_slope is None or usual_slope is None:
            return None
        recent_rate = -recent_slope
        usual_rate = max(-usual_slope, 0.05)
        dropped = recent[0][1] - recent[-1][1]
        if recent_rate * DRAIN_RECENT_DAYS < 8 or dropped < 6 or recent_rate < 3 * usual_rate:
            return None
        return {
            "days": DRAIN_RECENT_DAYS,
            "dropped": round(dropped, 1),
            "rate": round(recent_rate, 2),
            # A flat line has slope 0, and -0.0 would be shown as "-0.00%".
            "usual_rate": round(max(0.0, -usual_slope), 2),
            "factor": round(recent_rate / usual_rate, 1),
        }

    @classmethod
    def _battery_fit(cls, points: list[list[float]], now: float) -> tuple[float, float, float] | None:
        """Linear fit since the last replacement: (slope in % per day, first value, current value)."""
        start = 0
        for index in range(1, len(points)):
            if points[index][1] - points[index - 1][1] >= 25:
                start = index
        window = [p for p in points[start:] if p[0] >= now - 120 * 86400]
        if len(window) < 5 or window[-1][0] - window[0][0] < 14 * 86400:
            return None
        slope = cls._slope(window)
        if slope is None:
            return None
        return slope, window[0][1], window[-1][1]

    @classmethod
    def _battery_estimate(cls, points: list[list[float]], now: float) -> float | None:
        """Days until the battery reaches 10%, from a linear fit since the last replacement."""
        fit = cls._battery_fit(points, now)
        if fit is None:
            return None
        slope, first, current = fit
        if slope >= -0.02 or first - current < 3:
            return None
        if current <= 10:
            return 0.0
        return round((current - 10) / -slope, 0)

    # --------------------------------------------------------- network hours

    def network_hours(self, ieees: list[str], local_tz: tzinfo, now: float | None = None) -> dict[str, Any] | None:
        """Average link quality by local hour of day over the last 7 complete days, plus daily dips.

        Each device is divided by its own 7-day mean first, so a network average isn't pulled around by
        which devices happen to report in a given hour. The per-hour value shown is that relative level
        times the devices' average mean, so it reads as LQI. None when there isn't enough data.
        """
        now = now or time.time()
        today = datetime.fromtimestamp(now, local_tz).date()
        first = today - timedelta(days=DIP_DAYS)
        start = datetime.combine(first, clock_time(), tzinfo=local_tz).timestamp()
        end = datetime.combine(today, clock_time(), tzinfo=local_tz).timestamp()
        slot_of: dict[int, tuple[int, int]] = {}
        for hour in range(int(start // 3600 * 3600), int(end), 3600):
            if hour >= start:
                local = datetime.fromtimestamp(hour, local_tz)
                slot_of[hour] = ((local.date() - first).days, local.hour)
        slots = len(set(slot_of.values()))
        with self.lock:
            raw = {ieee: [p for p in (self.series.get(ieee) or {}).get("lqi", []) if p[0] in slot_of] for ieee in ieees}

        devices: list[dict[tuple[int, int], float]] = []
        counted: list[str] = []
        means: list[float] = []
        for ieee, points in raw.items():
            cells: dict[tuple[int, int], list[float]] = {}
            for hour, value_sum, n in points:
                if n:
                    cell = cells.setdefault(slot_of[hour], [0.0, 0])
                    cell[0] += value_sum
                    cell[1] += n
            if not slots or len(cells) < DIP_MIN_COVERAGE * slots:
                continue
            avgs = {slot: total / n for slot, (total, n) in cells.items()}
            mean = sum(avgs.values()) / len(avgs)
            if mean < 5:
                continue
            means.append(mean)
            counted.append(ieee)
            devices.append({slot: value / mean for slot, value in avgs.items()})
        if len(devices) < DIP_MIN_DEVICES:
            return None

        # Network level per (day, hour): mean of the relative levels of devices heard in that hour.
        enough = max(2, len(devices) * 0.3)
        net: dict[tuple[int, int], float] = {}
        for slot in set(slot_of.values()):
            values = [d[slot] for d in devices if slot in d]
            if len(values) >= enough:
                net[slot] = sum(values) / len(values)

        dipped = [0] * 24
        days = 0
        for day in range(DIP_DAYS):
            row = {h: net[(day, h)] for h in range(24) if (day, h) in net}
            if len(row) < 12:
                continue
            days += 1
            mid = median(row.values())
            for h, value in row.items():
                if value <= (1 - DIP_DROP) * mid:
                    dipped[h] += 1

        profile: list[float | None] = []
        for h in range(24):
            values = [net[(day, h)] for day in range(DIP_DAYS) if (day, h) in net]
            profile.append(sum(values) / len(values) if values else None)
        known = [v for v in profile if v is not None]
        if days < DIP_MIN_DAYS or len(known) < 12:
            return None
        usual = median(known)
        baseline = sum(means) / len(means)

        # Each device's own level by hour of day, for counting how many devices share a dip.
        device_hours = []
        for cells in devices:
            by_hour: dict[int, list[float]] = {}
            for (_, h), value in cells.items():
                by_hour.setdefault(h, []).append(value)
            levels = {h: sum(v) / len(v) for h, v in by_hour.items()}
            device_hours.append((levels, median(levels.values())))

        dips = []
        for run in _runs([count >= DIP_MIN_DAYS for count in dipped]):
            if len(run) > DIP_MAX_HOURS:
                continue
            dipping = []
            for ieee, (levels, own) in zip(counted, device_hours, strict=True):
                inside = [levels[h] for h in run if h in levels]
                if inside and sum(inside) / len(inside) <= (1 - DIP_DEVICE_DROP) * own:
                    dipping.append(ieee)
            affected = len(dipping)
            if affected < DIP_MIN_SHARE * len(devices):
                continue
            inside = [profile[h] for h in run if profile[h] is not None]
            drop = 1 - (sum(inside) / len(inside)) / usual if inside else 0
            dips.append(
                {
                    "start": run[0],
                    "hours": len(run),
                    "devices": affected,
                    "days": min(dipped[h] for h in run),
                    "drop": round(drop * 100),
                    "ieees": dipping,
                }
            )
        dips.sort(key=lambda d: (-d["drop"], d["start"]))
        return {
            "devices": len(devices),
            "days": days,
            "hours": [
                None if v is None else {"lqi": round(v * baseline, 1), "drop": round((1 - v / usual) * 100)}
                for v in profile
            ],
            "dips": dips,
        }

    # ---------------------------------------------------------------- history

    def replay_rows(self, ieees: Iterable[str]) -> dict[str, dict[str, list]]:
        """Copies of the stored hourly link quality and commands and daily battery levels, for
        alert_replay.py: {"lqi": {ieee: rows}, "cmd": ..., "bat": ...}. Rows of another shape are left out."""
        out: dict[str, dict[str, list]] = {"lqi": {}, "cmd": {}, "bat": {}}
        with self.lock:
            for ieee in ieees:
                data = self.series.get(ieee) or {}
                out["lqi"][ieee] = [
                    list(p)
                    for p in data.get("lqi") or []
                    if isinstance(p, list) and len(p) == 3 and all(_finite(x) for x in p) and p[2] > 0
                ]
                out["cmd"][ieee] = [
                    [*p[:3], list(p[3])]
                    for p in data.get("cmd") or []
                    if isinstance(p, list) and len(p) == 4 and all(_finite(x) for x in p[:3]) and isinstance(p[3], list)
                ]
                out["bat"][ieee] = [list(p) for p in data.get("bat") or [] if _real_battery(p) and _finite(p[0])]
        return out

    def daily_rows(self, ieee: str) -> dict[str, list]:
        """Copies of the device's daily series: "lqid" and "rssi_d" [[day, min, sum, count, max], ...]
        and "bat" [[day, %], ...] (for the floor plan's day slider)."""
        with self.lock:
            data = self.series.get(ieee) or {}
            lqid = data.get("lqid") if "lqid" in data else self._daily_from_hourly(data.get("lqi", []))
            return {
                "lqid": [list(p) for p in lqid or []],
                "rssi_d": [list(p) for p in data.get("rssi_d", [])],
                "bat": [list(p) for p in data.get("bat", [])],
            }

    def rollout_rows(self, ieee: str) -> dict[str, list]:
        """Copies of the series a firmware rollout compares (rollout.py): "lqi" [[hour, sum, count], ...],
        "msg" [[hour, n], ...], "bat" [[day, %], ...] and "cmd" [[hour, sent, missed], ...]."""
        with self.lock:
            data = self.series.get(ieee) or {}
            return {
                key: [list(p[:3]) for p in data.get(key, []) if isinstance(p, list)]
                for key in ("lqi", "msg", "bat", "cmd")
            }

    def strip_rows(self, ieee: str, dbm: bool = False) -> tuple[list, list]:
        """Copies of the hourly series behind the device page's headline strip (device_strip.py):
        signal [[hour, sum, count], ...] (dBm readings when dbm, else LQI) and messages [[hour, n], ...]."""
        with self.lock:
            data = self.series.get(ieee) or {}
            signal = [list(p) for p in data.get("rssi_h" if dbm else "lqi", []) if isinstance(p, list)]
            return signal, [list(p) for p in data.get("msg", []) if isinstance(p, list)]

    def history(self, ieee: str, range_key: str, now: float | None = None) -> dict[str, Any] | None:
        """LQI and battery series for the device pane's long-range charts. None for an unknown range."""
        days = HISTORY_RANGES.get(range_key)
        if days is None:
            return None
        now = now or time.time()
        start = now - days * 86400
        with self.lock:
            data = self.series.get(ieee) or {}
            hourly = [list(p) for p in data.get("lqi", [])]
            daily = [list(p) for p in data.get("lqid", [])] if "lqid" in data else self._daily_from_hourly(hourly)
            bat = [list(p) for p in data.get("bat", []) if _real_battery(p)]

        in_range = [d for d in daily if d[0] + 86400 > start and d[3]]
        if days <= 7:
            # Short ranges draw hourly averages, plotted at the middle of each hour.
            rows = [h for h in hourly if h[0] + 3600 > start and h[2]]
            line = [[h[0] + 1800, round(h[1] / h[2], 1)] for h in rows]
            total, count = sum(h[1] for h in rows), sum(h[2] for h in rows)
        else:
            line = [[d[0] + 43200, round(d[2] / d[3], 1)] for d in in_range]
            total, count = sum(d[2] for d in in_range), sum(d[3] for d in in_range)
        lqi: dict[str, Any] = {
            "line": line,
            "band": [[d[0], round(d[1], 1), round(d[4], 1)] for d in in_range],
            "avg": round(total / count, 1) if count else None,
            "trend_month": None,
        }
        # Trend needs a few days of daily averages to mean anything.
        trend_points = [[d[0] + 43200, d[2] / d[3]] for d in in_range]
        if len(trend_points) >= 5 and trend_points[-1][0] - trend_points[0][0] >= 4 * 86400:
            slope = self._slope(trend_points)
            if slope is not None:
                lqi["trend_month"] = round(slope * 30, 1)

        # Battery reports are daily, so short ranges still show at least a week.
        bat_days = max(days, 7)
        battery: dict[str, Any] = {
            "start": int(now - bat_days * 86400),
            "points": [[day, value] for day, value in bat if day + 86400 > now - bat_days * 86400],
            "drain_month": None,
            "estimate_days": None,
            "empty_at": None,
        }
        if self.no_battery_estimate(ieee):
            bat_fit: list[list[float]] = []
        else:
            bat_fit = bat
        fit = self._battery_fit(bat_fit, now) if bat_fit else None
        if fit is not None:
            battery["drain_month"] = round(max(-fit[0], 0.0) * 30, 1)
        estimate = self._battery_estimate(bat_fit, now) if bat_fit else None
        if estimate is not None:
            battery["estimate_days"] = estimate
            # The estimate counts from the latest reading, which is where the projection starts.
            battery["empty_at"] = int(bat[-1][0] + estimate * 86400)
        return {"range": range_key, "start": int(start), "end": int(now), "lqi": lqi, "battery": battery}


def _runs(flags: list[bool]) -> list[list[int]]:
    """Contiguous runs of True hours on a 24-hour clock, so a run can wrap past midnight."""
    if all(flags) or not any(flags):
        return []
    begin = flags.index(False)
    runs: list[list[int]] = []
    current: list[int] = []
    for step in range(1, len(flags) + 1):
        h = (begin + step) % len(flags)
        if flags[h]:
            current.append(h)
        elif current:
            runs.append(current)
            current = []
    if current:
        runs.append(current)
    return runs
