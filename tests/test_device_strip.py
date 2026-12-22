"""device_strip: the device page's headline strip (a week of signal and of reports, with a verdict)."""

from __future__ import annotations

import json
from datetime import date, timedelta, timezone

import device_strip as strip
from conftest import START

IEEE = "0xf00dcafe00000001"
HOUR = 3600
DAY = 86400
NOW = START  # 12:00:00 UTC, on the hour
UTC = timezone.utc


def week(end: date | None = None) -> list[date]:
    end = end or strip.day_starts(NOW, UTC, 1)[0][0]
    return [end - timedelta(days=n) for n in range(6, -1, -1)]


def midnight(days_ago: int = 0) -> float:
    return strip.day_starts(NOW, UTC, days_ago + 1)[1][0]


def signal_days(values: list[float | None]) -> list[list[float]]:
    """Two readings at noon of each of the last len(values) days, today last; None leaves the day out."""
    rows = []
    for i, value in enumerate(values):
        if value is not None:
            rows.append([midnight(len(values) - 1 - i) + 11 * HOUR, value * 2, 2])
    return rows


def msg_days(counts: list[int]) -> list[list[float]]:
    """One row at 01:00 of each of the last len(counts) days, today last."""
    return [[midnight(len(counts) - 1 - i) + HOUR, n] for i, n in enumerate(counts) if n]


# ---------------------------------------------------------------- days


def test_day_starts_are_local_midnights():
    tz = timezone(timedelta(hours=5, minutes=30))
    dates, edges = strip.day_starts(NOW, tz, 7)
    assert len(dates) == 7 and len(edges) == 8
    assert dates == sorted(dates) and dates[-1] - dates[0] == timedelta(days=6)
    assert all(b - a == DAY for a, b in zip(edges, edges[1:], strict=False))
    assert edges[-2] <= NOW < edges[-1]
    assert (edges[0] + 5.5 * HOUR) % DAY == 0


def test_daily_means_and_counts_skip_rows_outside_the_week_and_bad_rows():
    _, edges = strip.day_starts(NOW, UTC, 7)
    rows = [[edges[0] - HOUR, 500, 1], [edges[0], 100, 2], [edges[0] + HOUR, 50, 1], [edges[6], 30, 1], "x", [1, 2]]
    assert strip.daily_means(rows, edges) == [50.0, None, None, None, None, None, 30.0]
    counts = strip.daily_counts([[edges[0] - 1, 9], [edges[1], 3], [edges[1] + HOUR, 4], [edges[7], 5], None], edges)
    assert counts == [0, 7, 0, 0, 0, 0, 0]


def test_spark_buckets_four_hours_over_seven_days():
    rows = [[NOW - 8 * DAY, 10, 1], [NOW - 4 * HOUR, 100, 2], [NOW - 3 * HOUR, 80, 1], [NOW, 40, 1]]
    assert strip.spark(rows, NOW) == [[NOW - 4 * HOUR, 60.0], [NOW, 40.0]]


# ---------------------------------------------------------------- signal


def test_signal_needs_two_days():
    assert strip.signal_say([None] * 6 + [80.0], week(), 30, 15) == {"say": "learning"}


def test_signal_steady():
    assert strip.signal_say([80, 82, 78, 81, 79, 80, 77], week(), 30, 15) == {"say": "steady"}


def test_signal_lower_and_higher_than_earlier_this_week():
    assert strip.signal_say([120, 118, 121, 119, 120, 122, 95], week(), 30, 15) == {"say": "lower"}
    assert strip.signal_say([60, 62, 61, 60, 59, 61, 90], week(), 30, 15) == {"say": "higher"}


def test_signal_fell_names_the_first_day_below_the_limit():
    dates = week()
    said = strip.signal_say([90, 88, 91, 89, 28, 25, 27], dates, 30, 15)
    assert said == {"say": "fell", "day": dates[4].isoformat(), "days": 3}


def test_signal_fell_counts_only_the_latest_run_and_skips_days_without_readings():
    dates = week()
    said = strip.signal_say([20, 90, 88, None, 91, 26, 27], dates, 30, 15)
    assert said == {"say": "fell", "day": dates[5].isoformat(), "days": 2}


def test_signal_weak_when_never_above_the_limit():
    assert strip.signal_say([None, None, None, None, 22, 25, 27], week(), 30, 15) == {"say": "weak", "days": 3}
    assert strip.signal_say([20, 21, 22, 23, 22, 25, 27], week(), 30, 15) == {"say": "weak", "days": 7}


def test_signal_dbm_uses_the_same_rules():
    dates = week()
    said = strip.signal_say([-60, -61, -62, -60, -61, -80, -82], dates, -75, 5)
    assert said == {"say": "fell", "day": dates[5].isoformat(), "days": 2}
    assert strip.signal_say([-60, -61, -62, -60, -61, -60, -62], dates, -75, 5) == {"say": "steady"}


def test_signal_without_a_limit_never_says_weak():
    assert strip.signal_say([20, 21, 22, 23, 22, 25, 27], week(), None, 15) == {"say": "steady"}


# ---------------------------------------------------------------- reports


def test_usual_count_is_the_median_from_the_first_report_on():
    assert strip.usual_count([0, 0, 0, 40, 50, 60]) == 50.0
    assert strip.usual_count([0, 0, 40, 50, 60, 70]) == 55.0
    assert strip.usual_count([0] * 11 + [40, 50]) is None
    assert strip.usual_count([0] * 13) is None


def test_reports_learning_without_a_usual_count():
    assert strip.reports_say([5, 5, 5, 5, 5, 5, 2], week(), None, 0.5) == {"say": "learning"}
    assert strip.reports_say([1, 0, 0, 1, 0, 0, 0], week(), 0.5, 0.5) == {"say": "learning"}


def test_reports_as_usual():
    assert strip.reports_say([50, 52, 48, 51, 49, 50, 24], week(), 50, 0.5) == {"say": "as_usual"}


def test_reports_fewer_and_more_than_usual():
    dates = week()
    assert strip.reports_say([50, 52, 48, 36, 36, 35, 17], dates, 50, 0.5) == {"say": "fewer"}
    assert strip.reports_say([50, 52, 48, 20, 20, 22, 10], dates, 50, 0.5) == {"say": "far_fewer"}
    assert strip.reports_say([50, 52, 48, 51, 70, 72, 35], dates, 50, 0.5) == {"say": "more"}
    assert strip.reports_say([50, 52, 48, 150, 160, 155, 80], dates, 50, 0.5) == {"say": "far_more"}


def test_reports_quiet_since_the_first_quiet_day():
    dates = week()
    assert strip.reports_say([50, 52, 48, 51, 3, 0, 0], dates, 50, 0.5) == {"say": "quiet", "day": dates[4].isoformat()}


def test_reports_quiet_today_only_once_enough_was_due():
    dates = week()
    assert strip.reports_say([50, 52, 48, 51, 49, 50, 0], dates, 50, 0.5) == {
        "say": "quiet",
        "day": dates[6].isoformat(),
    }
    # 01:00: 2 reports were due by now, so none yet means nothing.
    assert strip.reports_say([50, 52, 48, 51, 49, 50, 0], dates, 50, 0.04) == {"say": "as_usual"}


def test_reports_back_today_is_not_quiet():
    said = strip.reports_say([50, 52, 48, 51, 0, 0, 30], week(), 50, 0.5)
    assert said == {"say": "far_fewer"}


# ---------------------------------------------------------------- build


def test_build_leaves_out_tiles_without_data():
    assert strip.build([], [], NOW, UTC, unit="lqi", limit=30) == {}
    assert strip.build(signal_days([80, 80]), [], NOW, UTC, unit=None) == {}
    old = [[NOW - 10 * DAY, 5]]
    assert strip.build([], old, NOW, UTC, unit="lqi", limit=30) == {}


def test_build_signal_tile():
    out = strip.build(signal_days([90, 88, 91, 89, 28, 25, 27]), [], NOW, UTC, unit="lqi", limit=30)
    assert out == {"signal": {"unit": "lqi", "limit": 30, "say": "fell", "day": week()[4].isoformat(), "days": 3}}


def test_build_dbm_tile_carries_its_own_line():
    out = strip.build(signal_days([-60, -62]), [], NOW, UTC, unit="dbm", limit=-75, with_spark=True)
    assert out["signal"]["say"] == "steady"
    assert [round(v) for _, v in out["signal"]["spark"]] == [-60, -62]


def test_build_reports_tile_needs_a_learned_rhythm_for_a_verdict():
    rows = msg_days([50] * 9 + [52, 48, 51, 3, 0])
    out = strip.build([], rows, NOW, UTC, learned=False)["reports"]
    assert out["say"] == "learning" and out["usual"] is None
    assert [n for _, n in out["days"]] == [50, 50, 52, 48, 51, 3, 0]
    assert out["days"][-1][0] == week()[-1].isoformat()
    out = strip.build([], rows, NOW, UTC, learned=True)["reports"]
    assert out["usual"] == 50
    assert (out["say"], out["day"]) == ("quiet", week()[5].isoformat())


def test_build_is_json_safe():
    out = strip.build(signal_days([80, 82]), msg_days([5] * 14), NOW, UTC, unit="lqi", limit=30, learned=True)
    assert json.loads(json.dumps(out)) == out


# ---------------------------------------------------------------- snapshot


def _device(tracker, ieee: str = IEEE) -> dict:
    return next(d for d in json.loads(tracker.snapshot_json())["devices"] if d["ieee"] == ieee)


def test_snapshot_carries_the_strip_with_the_devices_own_limit(tracker, clock):
    tracker.data["devices"][IEEE] = {
        "ieee": IEEE,
        "friendly_name": "Sim hall sensor",
        "status": "active",
        "type": "EndDevice",
        "instance": "zigbee2mqtt",
        "limits": {"weak_lqi": 60},
        "events": [],
    }
    now = clock.time()
    for hours in range(72, 0, -1):
        tracker.metrics.add_lqi(IEEE, 50, now - hours * HOUR)
        tracker.metrics.add_message(IEEE, now - hours * HOUR)
    found = _device(tracker)["strip"]
    assert found["signal"]["unit"] == "lqi" and found["signal"]["limit"] == 60
    assert found["signal"]["say"] == "weak"
    assert "spark" not in found["signal"]
    assert sum(n for _, n in found["reports"]["days"]) == 72
    assert found["reports"]["say"] == "learning"


def test_snapshot_has_no_strip_for_a_device_without_history(tracker):
    tracker.data["devices"][IEEE] = {
        "ieee": IEEE,
        "friendly_name": "Sim new plug",
        "status": "active",
        "type": "Router",
        "instance": "zigbee2mqtt",
        "events": [],
    }
    assert "strip" not in _device(tracker)
