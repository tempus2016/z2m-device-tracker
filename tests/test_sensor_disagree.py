"""Sensors that disagree: two devices in one area with a steady gap between their readings."""

from __future__ import annotations

import json

import sensor_disagree as sd
from conftest import START, send, z2m_device

LOUNGE_A = "0xf00dcafe00000a01"
LOUNGE_B = "0xf00dcafe00000a02"
LOUNGE_C = "0xf00dcafe00000a03"
HOUR = 3600
CAL = [{"type": "numeric", "property": "temperature_calibration", "name": "temperature_calibration"}]
OK = {"status": "ok", "data": {}}


def rows(hours: int, value, end: float = START) -> list:
    """Hourly rows ending at `end`; value is a number or a function of the hour index."""
    out: list = []
    for index in range(hours):
        now = end - (hours - 1 - index) * HOUR
        sd.add(out, value(index) if callable(value) else value, now)
    return out


def daily(base: float, swing: float = 2.0):
    """A room temperature that moves through the day."""
    return lambda index: base + swing * ((index % 24) / 24)


# ------------------------------------------------------------------ pure logic


def test_add_means_within_the_hour_and_drops_old_rows():
    out: list = []
    hour = int(START // HOUR * HOUR)
    sd.add(out, 20.0, hour + 10)
    sd.add(out, 21.0, hour + 600)
    assert out == [[hour, 41.0, 2]]
    assert sd.hourly(out, hour + 700) == {hour: 20.5}
    sd.add(out, 19.0, hour + (sd.KEEP_HOURS + 5) * HOUR)
    assert len(out) == 1 and out[0][1] == 19.0


def test_hourly_ignores_damaged_rows():
    hour = int(START // HOUR * HOUR)
    damaged = [None, "x", [hour], [hour, "a", 1], [hour, 20.0, 0], [hour, float("nan"), 1], [hour - HOUR, 40.0, 2]]
    assert sd.hourly(damaged, START) == {hour - HOUR: 20.0}
    assert sd.hourly("nonsense", START) == {}


def test_steady_gap_is_found():
    a, b = rows(14 * 24, daily(21.4)), rows(14 * 24, daily(20.0))
    result = sd.gap(a, b, START)
    assert round(result["mean"], 1) == 1.4
    assert result["spread"] < 0.01
    assert result["days"] == 14
    found = sd.find(
        [
            {"ieee": LOUNGE_A, "area": "Lounge", "clim": {"temperature": a}},
            {"ieee": LOUNGE_B, "area": "Lounge", "clim": {"temperature": b}},
        ],
        START,
    )
    assert [(f["high"], f["low"], f["gap"], f["reading"]) for f in found] == [(LOUNGE_A, LOUNGE_B, 1.4, "temperature")]
    assert found[0]["key"] == sd.pair_key("temperature", LOUNGE_B, LOUNGE_A)


def test_lower_sensor_listed_first_still_names_the_higher_one():
    a, b = rows(14 * 24, 19.0), rows(14 * 24, 20.5)
    found = sd.find(
        [
            {"ieee": LOUNGE_A, "area": "Lounge", "clim": {"temperature": a}},
            {"ieee": LOUNGE_B, "area": "Lounge", "clim": {"temperature": b}},
        ],
        START,
    )
    assert (found[0]["high"], found[0]["low"], found[0]["gap"]) == (LOUNGE_B, LOUNGE_A, 1.5)


def test_small_gap_agrees():
    a, b = rows(14 * 24, daily(20.6)), rows(14 * 24, daily(20.0))
    sensors = [
        {"ieee": LOUNGE_A, "area": "Lounge", "clim": {"temperature": a}},
        {"ieee": LOUNGE_B, "area": "Lounge", "clim": {"temperature": b}},
    ]
    assert sd.find(sensors, START) == []


def test_gap_that_moves_is_a_draught_not_an_offset():
    # One sensor by a window: 3 degrees colder at night, the same by day. Mean gap 1.5, far from steady.
    a = rows(14 * 24, 20.0)
    b = rows(14 * 24, lambda index: 17.0 if index % 24 < 12 else 20.0)
    result = sd.gap(a, b, START)
    assert round(result["mean"], 1) == 1.5 and result["spread"] > sd.READINGS["temperature"][1]
    sensors = [
        {"ieee": LOUNGE_A, "area": "Lounge", "clim": {"temperature": a}},
        {"ieee": LOUNGE_B, "area": "Lounge", "clim": {"temperature": b}},
    ]
    assert sd.find(sensors, START) == []


def test_needs_seven_days_and_enough_shared_hours():
    assert sd.gap(rows(6 * 24, 21.5), rows(6 * 24, 20.0), START) is None
    # Eight days apart, but only a few hours in common.
    sparse_a = rows(8 * 24, 21.5)[::12]
    assert sd.gap(sparse_a, rows(8 * 24, 20.0), START) is None
    assert sd.gap(rows(8 * 24, 21.5), rows(8 * 24, 20.0), START) is not None


def test_old_history_is_not_current():
    a, b = rows(10 * 24, 21.5, START - 3 * 86400), rows(10 * 24, 20.0, START - 3 * 86400)
    assert sd.gap(a, b, START) is None


def test_other_areas_and_no_area_are_not_compared():
    a, b = rows(14 * 24, 21.5), rows(14 * 24, 20.0)
    sensors = [
        {"ieee": LOUNGE_A, "area": "Lounge", "clim": {"temperature": a}},
        {"ieee": LOUNGE_B, "area": "Bedroom", "clim": {"temperature": b}},
        {"ieee": LOUNGE_C, "area": None, "clim": {"temperature": b}},
    ]
    assert sd.find(sensors, START) == []


def test_one_row_per_device_and_dismissed_pairs_are_skipped():
    sensors = [
        {"ieee": LOUNGE_A, "area": "Lounge", "clim": {"temperature": rows(14 * 24, 21.5)}},
        {"ieee": LOUNGE_B, "area": "Lounge", "clim": {"temperature": rows(14 * 24, 20.0)}},
        {"ieee": LOUNGE_C, "area": "lounge ", "clim": {"temperature": rows(14 * 24, 20.1)}},
    ]
    found = sd.find(sensors, START)
    assert [(f["high"], f["low"]) for f in found] == [(LOUNGE_A, LOUNGE_B)]
    skipped = sd.find(sensors, START, {found[0]["key"]})
    assert [(f["high"], f["low"], f["gap"]) for f in skipped] == [(LOUNGE_A, LOUNGE_C, 1.4)]


def test_humidity_has_its_own_limits():
    sensors = [
        {"ieee": LOUNGE_A, "area": "Lounge", "clim": {"humidity": rows(14 * 24, 58.0)}},
        {"ieee": LOUNGE_B, "area": "Lounge", "clim": {"humidity": rows(14 * 24, 51.0)}},
    ]
    found = sd.find(sensors, START)
    assert [(f["reading"], f["gap"], f["unit"]) for f in found] == [("humidity", 7.0, "%")]
    sensors[0]["clim"]["humidity"] = rows(14 * 24, 54.0)
    assert sd.find(sensors, START) == []


def test_new_calibration_adds_to_the_one_already_set():
    assert sd.new_calibration(None, -1.4, "temperature") == -1.4
    assert sd.new_calibration(0.5, -1.4, "temperature") == -0.9
    assert sd.new_calibration(-1.0, -1.4, "temperature") == -2.4
    assert sd.new_calibration("bad", 1.2, "temperature") == 1.2
    assert sd.new_calibration(-9.5, -1.4, "temperature") is None
    assert sd.signed(-1.4) == "−1.4" and sd.signed(0.9) == "+0.9"


def test_reading_of_takes_a_thermostats_local_temperature():
    assert sd.reading_of({"local_temperature": 20.5}, "temperature") == 20.5
    assert sd.reading_of({"temperature": 21, "local_temperature": 20.5}, "temperature") == 21.0
    assert sd.reading_of({"temperature": True}, "temperature") is None
    assert sd.reading_of({"temperature": 21}, "humidity") is None


# ------------------------------------------------------------------ in the tracker


def _device(ieee: str, name: str, options: list | None = None) -> dict:
    entry = z2m_device(ieee, name)
    entry["definition"] = {**entry["definition"], "options": options or []}
    return entry


def _lounge(make_tracker, clock, days: float = 14, gap: float = 1.4, options_b: list | None = None):
    tracker = make_tracker()
    send(
        tracker,
        "bridge/devices",
        [_device(LOUNGE_A, "Sim Temp Lounge", CAL), _device(LOUNGE_B, "Sim TRV Lounge", options_b)],
    )
    for ieee in (LOUNGE_A, LOUNGE_B):
        tracker.data["devices"][ieee]["area"] = "Lounge"
    for index in range(int(days * 24)):
        base = 20.0 + 2.0 * ((index % 24) / 24)
        send(tracker, "Sim Temp Lounge", {"temperature": round(base + gap, 2), "linkquality": 90})
        send(tracker, "Sim TRV Lounge", {"temperature": round(base, 2), "linkquality": 80})
        clock.advance(HOUR)
    return tracker


def _issues(tracker):
    issues, _ = tracker.evaluate_health()
    return [i for i in issues if i["kind"] == "sensor_disagree"]


def test_issue_on_the_sensor_that_reads_high(make_tracker, clock):
    tracker = _lounge(make_tracker, clock)
    (issue,) = _issues(tracker)
    assert issue["ieee"] == LOUNGE_A and issue["name"] == "Sim Temp Lounge"
    assert issue["title"] == "Reads 1.4 °C above Sim TRV Lounge"
    assert issue["detail"].startswith("Steady for 14 days, so it is an offset, not a draught.")
    assert issue["severity"] == "info"
    params = issue["params"]
    assert (params["calibrate"], params["offset"], params["total"]) == (LOUNGE_A, -1.4, -1.4)
    assert params["option"] == "temperature_calibration"


def test_not_before_seven_days(make_tracker, clock):
    assert _issues(_lounge(make_tracker, clock, days=6)) == []


def test_check_can_be_switched_off_and_does_not_notify_by_default(make_tracker, clock):
    import health

    tracker = _lounge(make_tracker, clock)
    tracker.options["disabled_checks"] = ["sensor_disagree"]
    assert _issues(tracker) == []
    assert "sensor_disagree" not in health.ALERT_KINDS
    assert "sensor_disagree" in [check[0] for check in health.CHECKS]


def test_no_calibration_button_without_the_option(make_tracker, clock):
    tracker = _lounge(make_tracker, clock)
    tracker.option_names.pop(LOUNGE_A)
    (issue,) = _issues(tracker)
    assert issue["params"]["calibrate"] is None and issue["params"]["total"] is None
    assert tracker.calibrate_disagree(issue["key"])["ok"] is False


def test_lower_sensor_is_raised_when_only_it_can_be_calibrated(make_tracker, clock):
    tracker = _lounge(make_tracker, clock, options_b=CAL)
    tracker.option_names.pop(LOUNGE_A)
    (issue,) = _issues(tracker)
    assert (issue["params"]["calibrate"], issue["params"]["offset"]) == (LOUNGE_B, 1.4)


def test_calibration_is_added_to_the_one_already_set(make_tracker, clock, monkeypatch):
    tracker = _lounge(make_tracker, clock)
    send(
        tracker,
        "bridge/info",
        {"config": {"devices": {LOUNGE_A: {"friendly_name": "Sim Temp Lounge", "temperature_calibration": 0.5}}}},
    )
    # A calibration changed outside Shepherd starts that sensor's history again.
    assert _issues(tracker) == []
    for _ in range(8 * 24):
        send(tracker, "Sim Temp Lounge", {"temperature": 21.4})
        send(tracker, "Sim TRV Lounge", {"temperature": 20.0})
        clock.advance(HOUR)
    (issue,) = _issues(tracker)
    assert issue["params"]["total"] == -0.9
    seen = []

    def fake(base, path, payload, timeout=30.0):
        seen.append((base, path, payload))
        return OK

    monkeypatch.setattr(tracker, "request", fake)
    result = tracker.calibrate_disagree(issue["key"])
    assert result["ok"] and result["value"] == -0.9
    assert seen == [("zigbee2mqtt", "device/options", {"id": LOUNGE_A, "options": {"temperature_calibration": -0.9}})]
    assert tracker.data["devices"][LOUNGE_A]["z2m_options"]["temperature_calibration"] == -0.9
    # Old readings no longer compare: nothing is listed, and a second click finds nothing to do.
    assert _issues(tracker) == []
    assert tracker.calibrate_disagree(issue["key"])["ok"] is False
    assert len(seen) == 1
    assert any(
        e["kind"] == "settings changed" and "calibration set to −0.9 (−1.4)" in e["detail"]
        for e in tracker.data["events"]
    )


def test_failed_request_changes_nothing(make_tracker, clock, monkeypatch):
    tracker = _lounge(make_tracker, clock)
    (issue,) = _issues(tracker)
    monkeypatch.setattr(tracker, "request", lambda *a, **k: None)
    result = tracker.calibrate_disagree(issue["key"])
    assert result["ok"] is False and result["error"]
    assert len(_issues(tracker)) == 1


def test_not_a_problem_dismisses_the_pair_for_good(make_tracker, clock, data_dir):
    tracker = _lounge(make_tracker, clock)
    (issue,) = _issues(tracker)
    assert tracker.dismiss_advice(issue["key"]) is True
    assert _issues(tracker) == []
    tracker.save(force=True)
    tracker.metrics.save(force=True)
    again = make_tracker()
    again.load()
    again.metrics.load()
    send(again, "bridge/devices", [_device(LOUNGE_A, "Sim Temp Lounge", CAL), _device(LOUNGE_B, "Sim TRV Lounge")])
    assert again.metrics.climate(LOUNGE_A)["temperature"], "the history came back from the file"
    assert _issues(again) == []
    again.data["dismissed_advice"].remove(issue["key"])
    assert len(_issues(again)) == 1


def test_old_metrics_file_without_history_loads(make_tracker, clock, data_dir):
    hour = int(START // HOUR * HOUR)
    (data_dir / "metrics.json").write_text(
        json.dumps({LOUNGE_A: {"lqi": [[hour, 90.0, 1]]}, LOUNGE_B: {"lqi": [[hour, 80.0, 1]], "clim": "damaged"}})
    )
    tracker = make_tracker()
    tracker.metrics.load()
    assert tracker.metrics.climate(LOUNGE_A) == {} and tracker.metrics.climate(LOUNGE_B) == {}
    tracker.metrics.add_climate(LOUNGE_B, "temperature", 20.0)
    assert tracker.metrics.climate(LOUNGE_B) == {"temperature": [[hour, 20.0, 1]]}
    assert tracker.metrics.series[LOUNGE_A]["lqi"] == [[hour, 90.0, 1]]
