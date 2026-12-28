"""Monthly totals for the review: messages and solved problems, kept longer than the histories behind them."""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone

import month_totals as mt
from conftest import START, coordinator, send, z2m_device

UTC = timezone.utc
DAY = 86400
HOUR = 3600
NOW = datetime(2026, 12, 3, 12, 30, tzinfo=UTC).timestamp()
IEEE = "0xf00dcafe00000d01"


def iso(seconds: float) -> str:
    return datetime.fromtimestamp(seconds, tz=UTC).isoformat()


def hours(rows: dict):
    return lambda first, before: {h: n for h, n in rows.items() if first <= h < before}


def test_first_run_takes_what_the_short_histories_hold():
    this_hour = int(NOW // HOUR * HOUR)
    rows = {this_hour - 10 * DAY: 100, this_hour - HOUR: 5, this_hour: 9}
    log = {"since": iso(NOW - 200 * DAY), "closed": [{"cleared": iso(NOW - 5 * DAY)}, {"cleared": iso(NOW - DAY)}]}
    totals = mt.update(None, hours(rows), log, NOW, UTC)
    assert totals["months"] == {"2026-11": {"messages": 100, "solved": 1}, "2026-12": {"messages": 5, "solved": 1}}
    assert totals["since"]["messages"].startswith("2026-11-23")
    assert totals["since"]["solved"].startswith("2026-11-02")  # 31 days, however old the log is
    # Nothing new: nothing to save. The running hour is counted once, when it is over.
    assert mt.update(totals, hours(rows), log, NOW + 60, UTC) is None
    later = mt.update(totals, hours(rows), log, NOW + HOUR, UTC)
    assert later["months"]["2026-12"] == {"messages": 14, "solved": 1}
    log["closed"].append({"cleared": iso(NOW + HOUR)})
    assert mt.update(later, hours(rows), log, NOW + HOUR, UTC)["months"]["2026-12"]["solved"] == 2


def test_a_month_is_a_local_month():
    tz = timezone(timedelta(hours=2))
    hour = int(datetime(2026, 11, 30, 23, tzinfo=UTC).timestamp())
    assert set(mt.update(None, hours({hour: 1}), None, NOW, tz)["months"]) == {"2026-12"}


def test_old_months_go_and_since_moves_with_them():
    raw = {
        "months": {f"{2023 + n // 12}-{n % 12 + 1:02d}": {"messages": 1, "solved": 1} for n in range(47)},
        "since": {"messages": iso(0), "solved": iso(0)},
        "upto": {"messages": int(NOW - 2 * HOUR), "solved": int(NOW)},
    }
    raw["months"] = dict(sorted(raw["months"].items())[-mt.MAX_MONTHS :])
    totals = mt.update(raw, hours({int(NOW // HOUR * HOUR) - HOUR: 3}), None, NOW, UTC)
    assert len(totals["months"]) == mt.MAX_MONTHS
    assert min(totals["months"]) == "2024-01"
    assert totals["since"]["messages"].startswith("2024-01-01")


def test_a_clock_set_back_carries_on():
    raw = {"months": {}, "since": {"messages": iso(NOW)}, "upto": {"messages": int(NOW + 90 * DAY)}}
    totals = mt.update(raw, hours({}), None, NOW, UTC)
    assert totals["upto"]["messages"] == int(NOW // HOUR * HOUR)


def test_clean_drops_what_is_not_a_total():
    assert mt.clean([1]) == {"months": {}, "since": {}, "upto": {}}
    raw = {
        "months": {"2026-13": {}, "2026-12": {"messages": "7", "solved": float("nan")}, "x": 1, "2026-11": None},
        "since": {"messages": "soon", "solved": iso(NOW)},
        "upto": {"messages": 5, "solved": True},
    }
    assert mt.clean(raw) == {"months": {"2026-12": {"messages": 0, "solved": 0}}, "since": {}, "upto": {}}
    assert mt.total(raw, "messages", date(2026, 1, 1), date(2026, 12, 31), UTC) is None


def test_counted_by_the_tracker_and_kept_through_a_restore(tracker, clock):
    send(tracker, "bridge/devices", [coordinator(), z2m_device(IEEE, "Sim Plug")])
    for n in range(130):
        clock.advance(60)
        send(tracker, "Sim Plug", {"state": "ON", "counter": n})
    tracker.evaluate_health()
    totals = tracker.data["month_totals"]
    counted = sum(row["messages"] for row in totals["months"].values())
    whole = sum(n for h, n in tracker.metrics.series[IEEE]["msg"] if h < clock.now // HOUR * HOUR)
    assert counted == whole > 60
    assert START <= datetime.fromisoformat(totals["since"]["messages"]).timestamp() + HOUR
    backup = json.loads(tracker.backup())
    tracker.data.pop("month_totals")
    assert tracker.restore(backup)["ok"]
    assert tracker.data["month_totals"] == totals
    tracker.load()
    assert tracker.data["month_totals"] == totals
