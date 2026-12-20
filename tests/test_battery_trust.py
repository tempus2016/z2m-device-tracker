"""Battery levels that can't be trusted: detection, the model flag, the time-based estimate and the low battery check."""

from __future__ import annotations

import json
from datetime import date, timedelta

import battery_trust as bt
import health
from conftest import START, send, z2m_device

DEVICES = {f"0xf00dcafe000000{i:02x}": f"Sim Remote {i}" for i in range(1, 5)}
A, B, C, D = DEVICES
TODAY = date(2026, 6, 1)  # the fake clock's day (conftest.START)
DAY = 86400
TODAY_EPOCH = int(START // DAY * DAY)


def ago(days: int) -> str:
    return (TODAY - timedelta(days=days)).isoformat()


def day(days_ago: int) -> date:
    return TODAY - timedelta(days=days_ago)


def flat(first_ago: int, last_ago: int, level: float = 100) -> list[list[float]]:
    """One reading a day at `level`, from `first_ago` to `last_ago` days ago."""
    return [[TODAY_EPOCH - n * DAY, level] for n in range(first_ago, last_ago - 1, -1)]


def slope(first_ago: int, last_ago: int, start: float = 100, per_day: float = 0.5) -> list[list[float]]:
    return [[TODAY_EPOCH - n * DAY, start - (first_ago - n) * per_day] for n in range(first_ago, last_ago - 1, -1)]


# ------------------------------------------------------------------ pure logic


def test_clean_drops_unreal_levels_and_sorts():
    points = [[2 * DAY, 90], [DAY, 255], [DAY, 100], [0, True], "x", [3 * DAY, float("nan")], [0, 80, 1]]
    assert bt.clean(points) == [[DAY, 100.0], [2 * DAY, 90.0]]
    assert bt.clean(None) == []


def test_segments_split_at_each_change():
    points = flat(10, 0)
    found = bt.segments(points, [day(6), day(2)])
    assert [(len(pts), closed) for pts, closed in found] == [(4, True), (4, True), (3, False)]
    assert bt.segments(points, []) == [(points, False)]


def test_cliff_replaced_while_still_reporting_high():
    assert bt.is_cliff(flat(60, 1), closed=True)
    # Still running: a flat level proves nothing yet.
    assert not bt.is_cliff(flat(60, 1), closed=False)


def test_cliff_level_fell_straight_to_empty():
    points = flat(60, 2) + [[TODAY_EPOCH - DAY, 0.0], [TODAY_EPOCH, 0.0]]
    assert bt.is_cliff(points, closed=False)
    assert bt.is_cliff(points, closed=True)


def test_no_cliff_for_a_short_life_or_an_honest_decline():
    assert not bt.is_cliff(flat(29, 1), closed=True)  # under 30 days
    assert not bt.is_cliff(slope(200, 1), closed=True)  # ran down to about 0 %
    # At the top for under 80 % of the life.
    assert not bt.is_cliff(flat(100, 60) + flat(59, 1, 70), closed=True)
    # Ended under 50 %.
    assert not bt.is_cliff(flat(100, 5) + flat(4, 1, 40), closed=True)
    assert not bt.is_cliff([], closed=True)
    assert not bt.is_cliff(flat(5, 1, 0), closed=True)


def test_steps_needs_sixty_days_and_few_values():
    three = [[TODAY_EPOCH - n * DAY, (100, 66, 33)[n % 3]] for n in range(60, -1, -1)]
    assert bt.is_steps(three)
    assert not bt.is_steps(three[2:])  # 58 days
    four = [[p[0], 10.0] if i == 5 else p for i, p in enumerate(three)]
    assert not bt.is_steps(four)
    # Too few readings to say anything.
    assert not bt.is_steps([[TODAY_EPOCH - 70 * DAY, 100.0], [TODAY_EPOCH, 100.0]])


def test_reason_prefers_cliff_and_is_none_for_a_normal_device():
    assert bt.reason(flat(100, 0), [day(40)]) == "cliff"
    # A fresh battery that has sat at 100 % for months is healthy, not coarse.
    assert bt.reason(flat(100, 0), []) is None
    assert bt.reason(flat(100, 40) + flat(39, 0, 50), []) == "steps"
    assert bt.reason(slope(100, 0), [day(120)]) is None
    assert bt.reason([], []) is None


def test_assess_own_flag_uses_the_devices_last_life():
    out = bt.assess([{"ieee": A, "key": ("simco", "sr-1"), "points": flat(200, 0), "changes": [day(200), day(40)]}])
    assert out == {A: {"reason": "cliff", "life_days": 160, "life_from": "device"}}


def test_model_inherits_from_two_devices_and_gives_its_average_life():
    key = bt.model_key("SimCo", "SR-1")
    devices = [
        {"ieee": A, "key": key, "points": flat(200, 0), "changes": [day(200), day(40)]},
        {"ieee": B, "key": key, "points": flat(200, 0), "changes": [day(200), day(100)]},
        {"ieee": C, "key": key, "points": slope(20, 0), "changes": []},
        {"ieee": D, "key": bt.model_key("SimCo", "Other"), "points": slope(20, 0), "changes": []},
    ]
    out = bt.assess(devices)
    assert set(out) == {A, B, C}
    assert out[C] == {"reason": "model", "life_days": 130, "life_from": "model"}
    # One flagged device is not enough for the model.
    assert set(bt.assess([devices[0], devices[2]])) == {A}
    assert bt.model_key("SimCo", "") is None


def test_flagged_without_a_completed_life_has_no_life():
    out = bt.assess([{"ieee": A, "key": None, "points": flat(100, 0), "changes": [day(40)]}])
    assert out[A] == {"reason": "cliff", "life_days": None, "life_from": None}


def test_time_estimate_counts_from_the_last_change():
    flag = {"reason": "cliff", "life_days": 160, "life_from": "device"}
    assert bt.time_estimate(flag, day(40), TODAY, True) == {
        "due": (TODAY + timedelta(days=120)).isoformat(),
        "days_left": 120,
        "life_days": 160,
        "from": "device",
    }
    # Overdue with a known start: due now. With a guessed start: nothing to say.
    assert bt.time_estimate(flag, day(200), TODAY, True)["days_left"] == 0
    assert bt.time_estimate(flag, day(200), TODAY, False) is None
    assert bt.time_estimate({"reason": "steps", "life_days": None}, day(40), TODAY, True) is None
    assert bt.time_estimate(flag, None, TODAY, False) is None


def test_with_time_estimate_replaces_the_percentage_estimate():
    summary = {"battery_estimate_days": 300.0, "battery_drain": {"factor": 4}, "lqi_24h": 80}
    flag = {"reason": "cliff", "life_days": 50, "life_from": "device"}
    estimate = bt.time_estimate(flag, day(40), TODAY, True)
    out = bt.with_time_estimate(summary, flag, estimate)
    assert out["battery_estimate_days"] == 10.0
    assert out["battery_est_source"] == "time"
    assert out["battery_trust"] == {"reason": "cliff"}
    assert "battery_drain" not in out and out["lqi_24h"] == 80
    none = bt.with_time_estimate(summary, flag, None)
    assert "battery_estimate_days" not in none and "battery_est_source" not in none
    assert summary["battery_estimate_days"] == 300.0  # the caller's summary is untouched


# ------------------------------------------------------------------ health check


def record(**overrides) -> dict:
    base = {
        "ieee": A,
        "type": "EndDevice",
        "status": "active",
        "availability": "online",
        "last_seen": None,
        "interview_state": "SUCCESSFUL",
        "readings": {},
        "battery": 100,
        "battery_low": False,
        "update": None,
        "lost_bindings": [],
        "muted": {},
    }
    base.update(overrides)
    return base


def issues_of(summary: dict, **overrides) -> list[dict]:
    return [i for i in health.device_issues(record(**overrides), summary, {}, START, []) if "battery" in i["kind"]]


def trusted_time(days: float) -> dict:
    return {"battery_trust": {"reason": "cliff"}, "battery_est_source": "time", "battery_estimate_days": days}


def test_low_battery_from_time_under_fourteen_days():
    (issue,) = issues_of(trusted_time(10.0))
    assert issue["kind"] == "battery_low" and issue["severity"] == health.WARNING
    assert issue["msg"] == "battery_low_time" and issue["params"] == {"n": 10}
    assert "based on time, not on the level" in issue["detail"]
    assert issue["detail"].startswith("About 10 days left")
    assert issues_of(trusted_time(14.0)) == []
    # No "reach 10 %" wording for a level that isn't trusted.
    assert issues_of(trusted_time(30.0)) == []


def test_low_battery_from_time_when_overdue():
    (issue,) = issues_of(trusted_time(0.0))
    assert issue["msg"] == "battery_low_time_now"
    assert issue["detail"].startswith("Due for a new battery now")


def test_untrusted_without_estimate_stays_quiet_but_a_low_level_still_warns():
    assert issues_of({"battery_trust": {"reason": "steps"}}) == []
    (issue,) = issues_of(trusted_time(100.0), battery=5)
    assert issue["msg"] == "battery_low"


# ------------------------------------------------------------------ in the tracker


def seed(tracker, ieee: str, points: list[list[float]], changes: list[int]) -> None:
    """Battery history and battery change days (days ago) for one device, then a fresh reading."""
    tracker.metrics.series.setdefault(ieee, {})["bat"] = [list(p) for p in points]
    for days in changes:
        tracker.add_battery_replacement(ieee, ago(days), "Manual")
    send(tracker, DEVICES[ieee], {"battery": points[-1][1] if points else 100})


def setup(tracker) -> None:
    send(tracker, "bridge/devices", [z2m_device(ieee, name) for ieee, name in DEVICES.items()])


def snap(tracker, ieee: str) -> dict:
    data = json.loads(tracker._build_snapshot(START))
    return next(d for d in data["devices"] if d["ieee"] == ieee)


def test_flagged_device_gets_the_time_estimate_in_the_snapshot(tracker):
    setup(tracker)
    seed(tracker, A, flat(200, 1), [200, 40])
    seed(tracker, D, slope(120, 1), [])
    item = snap(tracker, A)
    assert item["metrics"]["battery_trust"] == {"reason": "cliff"}
    assert item["metrics"]["battery_est_source"] == "time"
    assert item["metrics"]["battery_estimate_days"] == 120.0
    assert item["metrics"]["battery_time"]["from"] == "device"
    assert item["metrics"]["battery_time"]["due"] == (TODAY + timedelta(days=120)).isoformat()
    other = snap(tracker, D)
    assert "battery_trust" not in other["metrics"]
    assert other["metrics"]["battery_est_source"] == "device"


def test_flagged_device_without_a_completed_life_has_no_estimate(tracker):
    setup(tracker)
    seed(tracker, A, flat(100, 40) + flat(39, 1, 50), [])
    metrics = snap(tracker, A)["metrics"]
    assert metrics["battery_trust"] == {"reason": "steps"}
    assert metrics.get("battery_estimate_days") is None
    assert "battery_time" not in metrics


def test_model_flag_reaches_a_device_with_no_history(tracker):
    setup(tracker)
    seed(tracker, A, flat(200, 1), [200, 40])
    seed(tracker, B, flat(200, 1), [200, 100])
    seed(tracker, C, flat(5, 1), [20])
    metrics = snap(tracker, C)["metrics"]
    assert metrics["battery_trust"] == {"reason": "model"}
    assert metrics["battery_time"]["from"] == "model"
    assert metrics["battery_time"]["life_days"] == 130
    assert metrics["battery_estimate_days"] == 110.0


def test_low_battery_issue_is_raised_from_time(tracker):
    setup(tracker)
    seed(tracker, A, flat(90, 1), [90, 40])  # the last battery lasted 50 days; this one is 40 days in
    issues, _ = tracker.evaluate_health()
    found = [i for i in issues if i["ieee"] == A and i["kind"] == "battery_low"]
    assert len(found) == 1
    assert found[0]["msg"] == "battery_low_time" and found[0]["params"] == {"n": 10}
    assert A in {d["ieee"] for g in tracker.battery_shopping(60) for d in g["devices"]}


def test_marked_unreliable_and_rechargeable_devices_are_left_alone(tracker):
    setup(tracker)
    seed(tracker, A, flat(200, 1), [200, 40])
    seed(tracker, B, flat(200, 1), [200, 40])
    tracker.set_battery_unreliable(A, True)
    tracker.set_battery_rechargeable(B, True)
    with tracker.lock:
        assert tracker.battery_trust() == {}
    assert "battery_trust" not in snap(tracker, A)["metrics"]


def test_old_data_without_battery_history_loads(tracker):
    setup(tracker)
    send(tracker, DEVICES[A], {"battery": 80})
    tracker.metrics.series[A].pop("bat", None)
    tracker.data["devices"][A].pop("battery_info", None)
    with tracker.lock:
        assert tracker.battery_trust() == {}
    assert "battery_trust" not in snap(tracker, A)["metrics"]
