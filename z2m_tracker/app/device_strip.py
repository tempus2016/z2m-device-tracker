"""The device page's headline strip: the last 7 local days of signal and of reports, each with one
plain verdict the page turns into a sentence ("Fell on Friday, below the limit since", "Quiet since
Tuesday").

Pure functions over the hourly series Metrics keeps: no clock, no I/O. A verdict is a dict
{"say": key, ...}; the sidebar owns the wording (i18n keys "strip.signal.<key>" and
"strip.reports.<key>") and names a weekday from "day" (an ISO date).

Signal verdicts, from each day's average:
  learning   fewer than 2 days with readings
  weak       below the limit on every day that has readings ("days": how many)
  fell       above the limit, then below it from "day" to the latest reading ("days": how many)
  lower      latest day at least `tolerance` below the average of the days before it
  higher     ... at least `tolerance` above
  steady     anything else

Reports verdicts, against "usual" (the median complete day of the last two weeks), given only once the
device's rhythm is learned:
  learning     no learned rhythm or no usual figure yet
  quiet        the latest days each had under a quarter of the usual count ("day": the first of them)
  far_fewer    last 3 complete days average under half of usual
  fewer        ... under 80 %
  far_more     ... over twice usual
  more         ... over 125 %
  as_usual     anything else
"""

from __future__ import annotations

from bisect import bisect_right
from datetime import date, datetime, timedelta, tzinfo
from datetime import time as clock_time
from typing import Any

from series_check import plain

DAYS = 7  # days on the strip, today last
USUAL_DAYS = 13  # complete days before today that set the usual count
USUAL_MIN_DAYS = 3  # fewer complete days than this and there is no usual count
SPARK_BUCKET = 4 * 3600  # the signal line's step, the same as the summary's 7-day LQI line

LQI_TOLERANCE = 15.0  # a day-to-day change smaller than this is "steady"
DBM_TOLERANCE = 5.0

QUIET_SHARE = 0.25  # a day under this share of the usual count is quiet
QUIET_MIN_EXPECTED = 4.0  # today only counts as quiet once this many reports were due by now
RECENT_DAYS = 3  # complete days compared with the usual count
FAR_FEWER, FEWER, MORE, FAR_MORE = 0.5, 0.8, 1.25, 2.0


def _finite(value: Any) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and value == value
        and abs(value) != float("inf")
    )


def day_starts(now: float, tz: tzinfo, days: int) -> tuple[list[date], list[float]]:
    """The last `days` local dates (today last) and the timestamp each starts at, plus tomorrow's."""
    today = datetime.fromtimestamp(now, tz).date()
    dates = [today - timedelta(days=n) for n in range(days - 1, -1, -1)]
    edges = [datetime.combine(d, clock_time(), tzinfo=tz).timestamp() for d in [*dates, today + timedelta(days=1)]]
    return dates, edges


def daily_means(rows: list, edges: list[float]) -> list[float | None]:
    """Average per day from [[hour, sum, count], ...]; None for a day with no readings."""
    totals = [[0.0, 0.0] for _ in range(len(edges) - 1)]
    # Rows the app wrote itself need no check one by one (see series_check.py).
    checked = plain(rows, 3)
    first, end = edges[0], edges[-1]
    for row in rows:
        if not checked and not (isinstance(row, (list, tuple)) and len(row) >= 3 and all(_finite(x) for x in row[:3])):
            continue
        # Outside the days on the strip.
        if row[0] < first or row[0] >= end or row[2] <= 0:
            continue
        total = totals[bisect_right(edges, row[0]) - 1]
        total[0] += row[1]
        total[1] += row[2]
    return [round(total / count, 1) if count else None for total, count in totals]


def daily_counts(rows: list, edges: list[float]) -> list[int]:
    """Messages per day from [[hour, n], ...]."""
    counts = [0] * (len(edges) - 1)
    checked = plain(rows, 2)
    first, end = edges[0], edges[-1]
    for row in rows:
        if not checked and not (
            isinstance(row, (list, tuple)) and len(row) >= 2 and _finite(row[0]) and _finite(row[1])
        ):
            continue
        if row[0] < first or row[0] >= end:
            continue
        counts[bisect_right(edges, row[0]) - 1] += int(row[1])
    return counts


def spark(rows: list, now: float) -> list[list[float]]:
    """[[bucket, average], ...] over the last 7 days in 4-hour steps, from [[hour, sum, count], ...]."""
    buckets: dict[int, list[float]] = {}
    checked = plain(rows, 3)
    for row in rows:
        if not checked and not (isinstance(row, (list, tuple)) and len(row) >= 3 and all(_finite(x) for x in row[:3])):
            continue
        if row[0] >= now - DAYS * 86400 and row[2] > 0:
            bucket = buckets.setdefault(int(row[0] // SPARK_BUCKET * SPARK_BUCKET), [0.0, 0.0])
            bucket[0] += row[1]
            bucket[1] += row[2]
    return [[key, round(v[0] / v[1], 1)] for key, v in sorted(buckets.items())]


def signal_say(means: list[float | None], dates: list[date], limit: float | None, tolerance: float) -> dict:
    """The verdict on a week of daily signal averages (oldest first). Higher is better for LQI and dBm alike."""
    have = [(d, v) for d, v in zip(dates, means, strict=True) if v is not None]
    if len(have) < 2:
        return {"say": "learning"}
    if limit is not None and have[-1][1] < limit:
        below = 0
        for _, value in reversed(have):
            if value >= limit:
                break
            below += 1
        if below == len(have):
            return {"say": "weak", "days": below}
        return {"say": "fell", "day": have[-below][0].isoformat(), "days": below}
    earlier = [v for _, v in have[:-1]]
    change = have[-1][1] - sum(earlier) / len(earlier)
    if change <= -tolerance:
        return {"say": "lower"}
    if change >= tolerance:
        return {"say": "higher"}
    return {"say": "steady"}


def usual_count(counts: list[int]) -> float | None:
    """The median of the complete days a device has been around for (oldest first, today left out by the
    caller). Days before its first report don't count."""
    first = next((i for i, n in enumerate(counts) if n), None)
    if first is None:
        return None
    days = sorted(counts[first:])
    if len(days) < USUAL_MIN_DAYS:
        return None
    mid = len(days) // 2
    return float(days[mid]) if len(days) % 2 else (days[mid - 1] + days[mid]) / 2


def reports_say(counts: list[int], dates: list[date], usual: float | None, day_share: float) -> dict:
    """The verdict on a week of daily counts (oldest first, today last and `day_share` of the way through)."""
    if usual is None or usual < 1 or len(counts) < 2:
        return {"say": "learning"}
    floor = usual * QUIET_SHARE
    done = counts[:-1]
    # Today only has a say once enough reports were due for their absence to mean something.
    today_due = usual * day_share
    today_quiet = None if today_due < QUIET_MIN_EXPECTED else counts[-1] < today_due * QUIET_SHARE
    if today_quiet is not False:
        run = 0
        for n in reversed(done):
            if n >= floor:
                break
            run += 1
        if run:
            return {"say": "quiet", "day": dates[len(done) - run].isoformat()}
        if today_quiet:
            return {"say": "quiet", "day": dates[-1].isoformat()}
    recent = done[-RECENT_DAYS:]
    ratio = sum(recent) / len(recent) / usual
    if ratio < FAR_FEWER:
        return {"say": "far_fewer"}
    if ratio < FEWER:
        return {"say": "fewer"}
    if ratio > FAR_MORE:
        return {"say": "far_more"}
    if ratio > MORE:
        return {"say": "more"}
    return {"say": "as_usual"}


def build(
    signal_rows: list,
    msg_rows: list,
    now: float,
    tz: tzinfo,
    *,
    unit: str | None = None,
    limit: float | None = None,
    learned: bool = False,
    with_spark: bool = False,
) -> dict[str, Any]:
    """The strip's "signal" and "reports" tiles; a tile with no data is left out.

    signal_rows: [[hour, sum, count], ...] (LQI or dBm; unit "lqi" or "dbm", None for no signal tile).
    msg_rows: [[hour, messages], ...]. limit: the weak-signal limit in that unit. learned: the device's
    rhythm is learned. with_spark: include the 7-day line (the page already has the LQI one).
    """
    out: dict[str, Any] = {}
    long_dates, long_edges = day_starts(now, tz, USUAL_DAYS + 1)
    dates, edges = long_dates[-DAYS:], long_edges[-DAYS - 1 :]

    if unit and signal_rows:
        means = daily_means(signal_rows, edges)
        if any(v is not None for v in means):
            tolerance = LQI_TOLERANCE if unit == "lqi" else DBM_TOLERANCE
            tile: dict[str, Any] = {"unit": unit, "limit": limit, **signal_say(means, dates, limit, tolerance)}
            if with_spark:
                tile["spark"] = spark(signal_rows, now)
            out["signal"] = tile

    if msg_rows:
        counts = daily_counts(msg_rows, long_edges)
        week = counts[-DAYS:]
        if any(week):
            usual = usual_count(counts[:-1]) if learned else None
            share = min(1.0, max(0.0, (now - edges[-2]) / max(1.0, edges[-1] - edges[-2])))
            out["reports"] = {
                "days": [[d.isoformat(), n] for d, n in zip(dates, week, strict=True)],
                "usual": round(usual) if usual is not None else None,
                **reports_say(week, dates, usual, share),
            }
    return out
