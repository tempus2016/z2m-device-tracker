"""odd_behaviour: a device compared with its own normal, plus the Health check built on it."""

from __future__ import annotations

import health
import odd_behaviour as odd
from conftest import START
from metrics import Metrics

IEEE = "0xf00dcafe00000001"
HOUR = 3600
DAY = 86400
NOW = START  # 12:00:00 UTC, on the hour
MIDNIGHT = NOW + 12 * HOUR  # the day is over: its battery level counts


def hourly(counts: list[float], end: float = NOW) -> list[list[float]]:
    """[[hour, count]] for the full hours before `end`, oldest first."""
    first = end - len(counts) * HOUR
    return [[first + i * HOUR, n] for i, n in enumerate(counts)]


def lqi_hours(values: list[float], end: float = NOW) -> list[list[float]]:
    first = end - len(values) * HOUR
    return [[first + i * HOUR, value * 2, 2] for i, value in enumerate(values)]


def daily(values: list[float], end: float = NOW) -> list[list[float]]:
    first = end - (len(values) - 1) * DAY
    return [[first + i * DAY, value] for i, value in enumerate(values)]


# ---------------------------------------------------------------- messages


def test_message_rate_flags_a_sustained_rise():
    found = odd.message_rate(hourly([40] * (10 * 24) + [365] * 9), NOW)
    assert found == {"usual": 40.0, "rate": 365.0, "factor": 9.1, "seconds": 9 * HOUR}


def test_message_rate_needs_seven_days_of_baseline():
    assert odd.message_rate(hourly([40] * (6 * 24) + [365] * 9), NOW) is None
    assert odd.message_rate(hourly([40] * (7 * 24) + [365] * 9), NOW) is not None


def test_message_rate_ignores_a_short_burst():
    # Three busy hours, not six.
    assert odd.message_rate(hourly([40] * (10 * 24) + [365] * 3), NOW) is None
    # One quiet hour inside the last six breaks the run.
    assert odd.message_rate(hourly([40] * (10 * 24) + [365, 365, 40, 365, 365, 365]), NOW) is None


def test_message_rate_ignores_a_small_rise_and_a_slow_device():
    assert odd.message_rate(hourly([40] * (10 * 24) + [120] * 9), NOW) is None
    # 20 times its usual, but still only 20 an hour.
    assert odd.message_rate(hourly([1] * (10 * 24) + [20] * 9), NOW) is None


def test_message_rate_allows_a_daily_busy_spell():
    # Busy every evening: six hours at 200, the rest of the day at 5. Tonight is like every night.
    day = [5] * 18 + [200] * 6
    assert odd.message_rate(hourly(day * 10), NOW) is None


def test_message_rate_still_flags_days_later_then_becomes_normal():
    three_days = odd.message_rate(hourly([40] * (10 * 24) + [365] * (3 * 24)), NOW)
    assert three_days["usual"] == 40.0
    assert three_days["seconds"] == 3 * DAY
    # 14 days kept, 8 of them at the new rate: under 7 days of the old normal is left.
    assert odd.message_rate(hourly([40] * (6 * 24) + [365] * (8 * 24)), NOW) is None


def test_message_rate_of_a_nearly_silent_device():
    found = odd.message_rate(hourly([0] * (10 * 24) + [60] * 6), NOW)
    assert found["usual"] == 1.0
    assert found["factor"] == 60.0


def test_message_rate_bad_data():
    assert odd.message_rate(None, NOW) is None
    assert odd.message_rate([], NOW) is None
    assert odd.message_rate([["x", 1], [1], None, [NOW - HOUR, float("nan")]], NOW) is None


# ----------------------------------------------------------------- battery


def test_battery_fall_flags_a_faster_fall():
    # 1% a month for 30 days, then 4% in 7 days.
    usual = [80 - d / 30 for d in range(30)]
    recent = [usual[-1] - 4 * (d + 1) / 7 for d in range(7)]
    found = odd.battery_fall(daily(usual + recent), MIDNIGHT)
    assert found["dropped"] == 4.0
    # Measured from the last reading before the recent week.
    assert found["days"] == 7
    assert found["usual_month"] == 1.5  # the floor: under 0.05% a day counts as 0.05
    assert found["factor"] == 11.4


def test_battery_fall_steady_rate_is_normal():
    assert odd.battery_fall(daily([90 - 0.5 * d for d in range(40)]), MIDNIGHT) is None


def test_battery_fall_needs_seven_days_of_baseline():
    recent = [70, 68, 66, 64, 62, 60, 58]
    assert odd.battery_fall(daily([80] * 6 + recent), MIDNIGHT) is None
    assert odd.battery_fall(daily([80] * 9 + recent), MIDNIGHT) is not None


def test_battery_fall_ignores_one_low_reading():
    assert odd.battery_fall(daily([80] * 20 + [80, 80, 80, 80, 80, 80, 70]), MIDNIGHT) is None
    assert odd.battery_fall(daily([80] * 20 + [80, 80, 80, 80, 80, 71, 70]), MIDNIGHT) is not None


def test_battery_fall_ignores_a_small_fall():
    assert odd.battery_fall(daily([80] * 20 + [80, 80, 79, 79, 78, 78, 78]), MIDNIGHT) is None


def test_battery_fall_starts_after_a_new_battery():
    # Fell to 20%, new battery 3 days ago: no baseline yet.
    assert odd.battery_fall(daily([60 - d for d in range(40)] + [100, 97, 94]), MIDNIGHT) is None


def test_battery_fall_leaves_out_today():
    # The level still moves today: only full days are compared, so it can't open and close all day.
    rows = daily([80] * 20 + [80, 80, 80, 80, 80, 71, 70])
    assert odd.battery_fall(rows, NOW) is None
    assert odd.battery_fall(rows, MIDNIGHT) is not None


def test_battery_fall_bad_data():
    assert odd.battery_fall(None, NOW) is None
    assert odd.battery_fall([[1, "x"], None], NOW) is None


# ------------------------------------------------------------------ signal


def test_signal_step_flags_a_drop_that_held():
    found = odd.signal_step(lqi_hours([142] * (9 * 24) + [61] * 48), NOW)
    assert found == {"usual": 142, "lqi": 61, "seconds": 48 * HOUR}


def test_signal_step_needs_24_hours_down():
    assert odd.signal_step(lqi_hours([142] * (9 * 24) + [61] * 20), NOW) is None
    assert odd.signal_step(lqi_hours([142] * (9 * 24) + [61] * 24), NOW) is not None


def test_signal_step_ignores_a_blip_that_recovered():
    assert odd.signal_step(lqi_hours([142] * (9 * 24) + [61] * 30 + [140] * 3), NOW) is None
    # Back up for one hour in the middle: the run only counts from there.
    assert odd.signal_step(lqi_hours([142] * (9 * 24) + [61] * 30 + [140] + [61] * 10), NOW) is None


def test_signal_step_needs_seven_days_of_baseline():
    assert odd.signal_step(lqi_hours([142] * (6 * 24) + [61] * 48), NOW) is None
    # A drop that is the new normal: 8 of the 14 days kept.
    assert odd.signal_step(lqi_hours([142] * (6 * 24) + [61] * (8 * 24)), NOW) is None


def test_signal_step_ignores_a_small_drop_and_a_noisy_link():
    assert odd.signal_step(lqi_hours([142] * (9 * 24) + [120] * 48), NOW) is None
    # Often this low before: not a step.
    noisy = [142, 142, 142, 60] * (9 * 6)
    assert odd.signal_step(lqi_hours(noisy + [61] * 48), NOW) is None


def test_signal_step_bad_data():
    assert odd.signal_step(None, NOW) is None
    assert odd.signal_step([[NOW - HOUR, 100, 0], ["x"], None], NOW) is None


def test_find_only_lists_what_is_odd():
    assert odd.find([], [], [], NOW) == {}
    found = odd.find(hourly([40] * (10 * 24) + [365] * 9), None, lqi_hours([142] * (9 * 24) + [61] * 48), NOW)
    assert set(found) == {"messages", "signal"}


# ------------------------------------------------------- Metrics + health


def test_summary_reuses_the_stored_series(tmp_path):
    m = Metrics(str(tmp_path / "metrics.json"))
    m.series[IEEE] = {"msg": hourly([40] * (10 * 24) + [365] * 9)}
    assert m.summary(IEEE, now=NOW)["odd"]["messages"]["factor"] == 9.1
    # Nothing new is stored for it.
    assert set(m.series[IEEE]) == {"msg"}
    m.series[IEEE] = {"msg": hourly([40] * (10 * 24))}
    assert "odd" not in m.summary(IEEE, now=NOW)


def test_summary_skips_an_untrusted_battery(tmp_path):
    m = Metrics(str(tmp_path / "metrics.json"))
    m.series[IEEE] = {"bat": daily([80] * 20 + [78, 76, 74, 72, 70, 68, 66])}
    assert "battery" in m.summary(IEEE, now=NOW)["odd"]
    m.no_battery_estimate = lambda ieee: True
    assert "odd" not in m.summary(IEEE, now=NOW)


def record(**overrides) -> dict:
    base = {
        "ieee": IEEE,
        "friendly_name": "Sim Plug Kitchen",
        "type": "Router",
        "status": "active",
        "availability": "online",
        "last_seen": None,
        "interview_state": "SUCCESSFUL",
        "readings": {},
        "muted": {},
    }
    base.update(overrides)
    return base


MESSAGES = {"usual": 40.0, "rate": 365.0, "factor": 9.1, "seconds": 9 * HOUR}
BATTERY = {"usual_month": 1.5, "dropped": 9.0, "days": 8, "factor": 10.0}
SIGNAL = {"usual": 142, "lqi": 61, "seconds": 3 * DAY}


def issues(summary: dict, options: dict | None = None, **rec) -> list[dict]:
    return health.device_issues(record(**rec), summary, options or {}, NOW, [])


def test_issue_for_messages():
    (issue,) = issues({"odd": {"messages": MESSAGES}})
    assert issue["kind"] == "odd_behaviour"
    assert issue["severity"] == health.WARNING
    assert issue["label"] == "Not like itself"
    assert issue["title"] == "Sending 9.1 times its usual messages"
    assert issue["detail"] == "Usually 40 an hour, 365 an hour for the last 9 h."
    assert issue["msg"] == "odd_messages"
    assert issue["params"] == {"factor": 9.1, "usual": 40, "rate": 365, "seconds": 9 * HOUR}


def test_battery_needs_the_smallest_drop():
    small = {"odd": {"battery": {**BATTERY, "dropped": 7.0}}}
    assert issues(small) == []
    assert issues(small, {"odd_battery_drop": 8}) == []
    assert len(issues(small, {"odd_battery_drop": 7})) == 1
    # 0 turns the battery part off; the other two measures are still compared.
    assert issues({"odd": {"battery": {**BATTERY, "dropped": 40.0}}}, {"odd_battery_drop": 0}) == []
    (issue,) = issues({"odd": {"battery": BATTERY, "signal": SIGNAL}}, {"odd_battery_drop": 0})
    assert issue["msg"] == "odd_signal"


DRAIN = {"days": 14, "dropped": 27.0, "rate": 1.9, "usual_rate": 0.5, "factor": 4.0}


def test_battery_drain_names_the_cold():
    (warm,) = issues({"battery_drain": DRAIN})
    assert warm["msg"] == "battery_drain"
    assert "temp" not in warm["params"]
    (cold,) = issues({"battery_drain": DRAIN, "battery_temp": 2.4})
    assert cold["msg"] == "battery_drain_cold"
    assert cold["params"]["temp"] == 2.4
    assert "It averaged 2.4 °C" in cold["detail"]
    via = {"battery_drain": DRAIN, "battery_temp": 2.4, "parent": {"name": "Sim Plug Hall", "lqi": 56}}
    assert issues(via)[0]["msg"] == "battery_drain_cold_via"
    assert issues(via, {"battery_cold_cause": False})[0]["msg"] == "battery_drain_via"


def test_issue_for_battery():
    (issue,) = issues({"odd": {"battery": BATTERY}})
    assert issue["title"] == "Battery falling 10 times faster than usual"
    assert issue["detail"] == "Usually about 1.5% a month, 9% in the last 8 days."
    assert issue["msg"] == "odd_battery"


def test_issue_for_signal():
    (issue,) = issues({"odd": {"signal": SIGNAL}})
    assert issue["title"] == "Signal dropped and stayed down"
    assert issue["detail"] == (
        "Link quality usually 142, 61 for the last 3 days. Something moved or was unplugged nearby."
    )
    assert issue["msg"] == "odd_signal"


def test_one_row_a_device_messages_first():
    found = issues({"odd": {"signal": SIGNAL, "battery": BATTERY, "messages": MESSAGES}})
    assert [i["msg"] for i in found] == ["odd_messages"]


def test_silent_when_chatty_already_reports_it():
    found = issues({"odd": {"messages": MESSAGES}, "msg_rate_6h": 365, "msg_rate_prev": 40})
    assert [i["kind"] for i in found] == ["chatty"]
    # ...even with chatty muted: the user already said no to that report.
    found = issues({"odd": {"messages": MESSAGES}, "msg_rate_6h": 365, "msg_rate_prev": 40}, muted={"chatty": None})
    assert found == []


def test_silent_when_battery_drain_already_reports_it():
    drain = {"days": 14, "dropped": 26.0, "rate": 2.0, "usual_rate": 0.1, "factor": 20.0}
    found = issues({"odd": {"battery": BATTERY}, "battery_drain": drain})
    assert [i["kind"] for i in found] == ["battery_drain"]


def test_silent_when_a_signal_check_already_reports_it():
    weak = issues({"odd": {"signal": SIGNAL}, "lqi_24h": 20, "lqi_prev_7d": 142})
    assert [i["kind"] for i in weak] == ["weak_signal"]
    dropping = issues({"odd": {"signal": SIGNAL}, "lqi_24h": 61, "lqi_prev_7d": 142})
    assert [i["kind"] for i in dropping] == ["signal_drop"]


def test_another_measure_still_shows_when_one_is_covered():
    found = issues({"odd": {"messages": MESSAGES, "signal": SIGNAL}, "msg_rate_6h": 365, "msg_rate_prev": 40})
    assert [(i["kind"], i.get("msg")) for i in found] == [("chatty", "chatty_rise"), ("odd_behaviour", "odd_signal")]


def test_mute_and_disable():
    assert issues({"odd": {"signal": SIGNAL}}, muted={"odd_behaviour": None}) == []
    assert issues({"odd": {"signal": SIGNAL}}, {"disabled_checks": ["odd_behaviour"]}) == []


def test_ui_only_by_default():
    assert "odd_behaviour" in [check[0] for check in health.CHECKS]
    assert "odd_behaviour" not in health.ALERT_KINDS
    assert "odd_behaviour" not in health.NEW_NOTIFY_KINDS
    assert "odd_behaviour" not in health.notify_kinds({"notify_checks": sorted(health.ALERT_KINDS)})
    assert "odd_behaviour" in health.notify_kinds({"notify_checks": ["odd_behaviour"]})
