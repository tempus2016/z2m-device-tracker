"""Cold-weather allowance: a battery device that lives in the cold runs low sooner than the straight line says."""

from __future__ import annotations

import json
from datetime import date, timedelta

import battery_cold as bc
import pytest
from conftest import START, send, z2m_device
from metrics import Metrics

SHED = "0xf00dcafe00000c01"
HALL = "0xf00dcafe00000c02"
PLUG = "0xf00dcafe00000c03"
NAMES = {SHED: "Sim Contact Shed", HALL: "Sim Contact Hall"}
DAY = 86400
TODAY = date(2026, 6, 1)  # the fake clock's day (conftest.START)


def daily(days: int, value: float, end: float = START) -> list:
    """One reading a day for `days` days, the last one at `end`."""
    out: list = []
    for index in range(days):
        bc.add(out, value, end - (days - 1 - index) * DAY)
    return out


# ------------------------------------------------------------------ pure logic


@pytest.mark.parametrize("btype", ["CR2032", "CR2450", "CR2477", "CR1632", "cr2032", "2× CR2032"])
def test_coin_cells_fall_to_their_floor(btype):
    assert bc.cold_factor(15, btype) == 1.0
    assert bc.cold_factor(30, btype) == 1.0
    assert bc.cold_factor(2.5, btype) == 0.8
    assert bc.cold_factor(-10, btype) == 0.6
    assert bc.cold_factor(-30, btype) == 0.6


@pytest.mark.parametrize("btype", ["AA", "AAA", "2× AAA", "", None, "Mystery cell", "CR123A"])
def test_alkaline_and_unknown_types_use_the_gentle_curve(btype):
    assert bc.cold_factor(15, btype) == 1.0
    assert bc.cold_factor(2.5, btype) == 0.875
    assert bc.cold_factor(-10, btype) == 0.75
    assert bc.cold_factor(-40, btype) == 0.75


@pytest.mark.parametrize(
    "btype",
    ["Lithium AA", "AAA lithium", "Li-FeS2 AA", "FR6", "FR03", "L91", "Rechargeable", "NiMH AA", "18650", "Li-ion"],
)
def test_lithium_aa_and_rechargeables_get_no_allowance(btype):
    assert bc.cold_factor(-20, btype) == 1.0
    assert bc.kind_of(btype) is None


def test_factor_falls_in_a_straight_line_and_ignores_nonsense():
    values = [bc.cold_factor(t, "CR2032") for t in (15, 10, 5, 0, -5, -10)]
    assert values == [1.0, 0.92, 0.84, 0.76, 0.68, 0.6]
    for bad in (None, "cold", float("nan"), True):
        assert bc.cold_factor(bad, "CR2032") == 1.0


def test_reading_prefers_the_room_temperature_and_skips_unbelievable_values():
    assert bc.reading_of({"temperature": 3.5, "device_temperature": 9}) == 3.5
    assert bc.reading_of({"local_temperature": 4}) == 4.0
    assert bc.reading_of({"device_temperature": 6}) == 6.0
    assert bc.reading_of({"temperature": -120, "device_temperature": 6}) == 6.0
    assert bc.reading_of({"temperature": "cold", "humidity": 50}) is None


def test_add_means_within_the_day_and_keeps_thirty_days():
    out: list = []
    day = int(START // DAY * DAY)
    bc.add(out, 2.0, day + 10)
    bc.add(out, 4.0, day + 3600)
    assert out == [[day, 6.0, 2]]
    rows = daily(45, 1.0)
    assert len(rows) == bc.KEEP_DAYS + 1
    assert rows[0][0] == day - bc.KEEP_DAYS * DAY


def test_mean_is_over_the_last_seven_days_and_needs_three_of_them():
    # Warm a fortnight ago, cold this week: only this week counts.
    rows = daily(7, 20.0, START - 7 * DAY) + daily(7, 2.0)
    assert bc.mean_temp(rows, START) == 2.0
    assert bc.mean_temp(daily(2, 2.0), START) is None
    assert bc.mean_temp(daily(3, 2.0), START) == 2.0
    # Readings that stopped over a week ago say nothing about now.
    assert bc.mean_temp(daily(7, 2.0, START - 8 * DAY), START) is None


def test_mean_ignores_damaged_rows():
    day = int(START // DAY * DAY)
    damaged = [None, "x", [day], [day, "a", 1], [day, 2.0, 0], [day, float("nan"), 1], [day + 9 * DAY, 2.0, 1]]
    assert bc.mean_temp(damaged, START) is None
    assert bc.mean_temp("nonsense", START) is None
    assert bc.mean_temp(damaged + daily(3, 4.0), START) == 4.0


def test_allowance_applies_only_under_ten_degrees():
    assert bc.allowance(100.0, 10.0, "CR2032") is None
    assert bc.allowance(100.0, 12.0, "CR2032") is None
    assert bc.allowance(100.0, None, "CR2032") is None
    assert bc.allowance(100.0, 9.9, "Lithium AA") is None
    assert bc.allowance(0.0, 2.0, "CR2032") is None
    assert bc.allowance(None, 2.0, "CR2032") is None
    assert bc.allowance(100.0, 2.5, "CR2032") == {
        "days": 80.0,
        "days_without": 100.0,
        "temp": 2.5,
        "factor": 0.8,
        "kind": "coin",
    }
    assert bc.allowance(100.0, 2.5, "AAA")["days"] == 87.5


# ------------------------------------------------------------------ in the tracker


@pytest.fixture
def net(tracker, monkeypatch):
    send(tracker, "bridge/devices", [z2m_device(ieee, name) for ieee, name in NAMES.items()])
    for ieee in NAMES:
        tracker.set_battery_info(ieee, {"type": "CR2032", "quantity": 1})
        send(tracker, NAMES[ieee], {"battery": 60})
    real = tracker.metrics.summary

    def summary(ieee, now=None):
        out = real(ieee, now)
        if ieee in NAMES:
            out["battery_estimate_days"] = 100.0
        return out

    monkeypatch.setattr(tracker.metrics, "summary", summary)
    return tracker


def live_in(tracker, clock, ieee: str, temperature: float, days: int = 7) -> None:
    """Report a temperature once a day for `days` days, ending now."""
    clock.advance(days=-(days - 1))
    for index in range(days):
        send(tracker, NAMES[ieee], {"temperature": temperature, "battery": 60})
        if index < days - 1:
            clock.advance(days=1)


def snap(tracker) -> dict[str, dict]:
    return {d["ieee"]: d for d in json.loads(tracker.snapshot_json())["devices"]}


def test_a_cold_device_gets_the_shorter_estimate(net, clock):
    live_in(net, clock, SHED, 2.5)
    m = snap(net)[SHED]["metrics"]
    assert m["battery_estimate_days"] == 80.0
    assert m["battery_cold"] == {"days_without": 100.0, "temp": 2.5, "factor": 0.8, "kind": "coin"}


def test_a_warm_device_is_untouched(net, clock):
    live_in(net, clock, HALL, 19.0)
    m = snap(net)[HALL]["metrics"]
    assert m["battery_estimate_days"] == 100.0
    assert "battery_cold" not in m


def test_just_above_the_threshold_is_untouched(net, clock):
    # 12 °C is under the 15 °C where the curve starts, but the allowance waits for a mean under 10 °C.
    live_in(net, clock, HALL, 12.0)
    m = snap(net)[HALL]["metrics"]
    assert m["battery_estimate_days"] == 100.0
    assert "battery_cold" not in m


def test_a_device_with_no_temperature_is_untouched(net):
    m = snap(net)[SHED]["metrics"]
    assert m["battery_estimate_days"] == 100.0
    assert "battery_cold" not in m


def test_a_retained_reading_is_not_history(net):
    net.handle_message(
        "zigbee2mqtt", f"zigbee2mqtt/{NAMES[SHED]}", json.dumps({"temperature": 1.0}).encode(), retained=True
    )
    assert "btemp" not in (net.metrics.series.get(SHED) or {})


def test_a_rechargeable_or_lithium_device_is_untouched(net, clock):
    live_in(net, clock, SHED, 2.5)
    net.set_battery_rechargeable(SHED, True)
    assert "battery_cold" not in snap(net)[SHED]["metrics"]
    net.set_battery_rechargeable(SHED, None)
    net.set_battery_info(SHED, {"type": "Lithium AA", "quantity": 2})
    m = snap(net)[SHED]["metrics"]
    assert m["battery_estimate_days"] == 100.0
    assert "battery_cold" not in m


def test_a_mains_device_keeps_no_temperature_history(tracker):
    send(tracker, "bridge/devices", [z2m_device(PLUG, "Sim Plug Shed", "Router")])
    send(tracker, "Sim Plug Shed", {"temperature": 1.0})
    assert "btemp" not in (tracker.metrics.series.get(PLUG) or {})


def test_shopping_list_and_low_battery_check_use_the_adjusted_estimate(net, clock):
    # 100 days is outside a 90-day list; 80 days with the cold allowed for is inside it.
    assert not any(d["ieee"] == SHED for g in net.battery_shopping(90) for d in g["devices"])
    live_in(net, clock, SHED, 2.5)
    listed = {d["ieee"]: d for g in net.battery_shopping(90) for d in g["devices"]}
    assert listed[SHED]["days"] == 80.0
    assert HALL not in listed
    net.evaluate_health()
    assert net.summary(SHED, clock.time())["battery_estimate_days"] == 80.0
    assert net.summary(HALL, clock.time())["battery_estimate_days"] == 100.0


def test_battery_running_down_is_raised_sooner_in_the_cold(tracker, clock, monkeypatch):
    send(tracker, "bridge/devices", [z2m_device(ieee, name) for ieee, name in NAMES.items()])
    real = tracker.metrics.summary

    def summary(ieee, now=None):
        out = real(ieee, now)
        if ieee in NAMES:
            out["battery_estimate_days"] = 50.0
        return out

    monkeypatch.setattr(tracker.metrics, "summary", summary)
    for ieee in NAMES:
        tracker.set_battery_info(ieee, {"type": "CR2032", "quantity": 1})
    live_in(tracker, clock, SHED, 2.5)
    send(tracker, NAMES[HALL], {"battery": 60})
    issues, _ = tracker.evaluate_health()
    soon = {i["ieee"] for i in issues if i["kind"] == "battery_soon"}
    assert soon == {SHED}


def test_a_model_estimate_moves_its_due_date(tracker, clock):
    record = {"ieee": SHED, "power_source": "Battery", "battery_info": {"type": "CR2032"}}
    for row in daily(7, 2.5):
        tracker.metrics.series.setdefault(SHED, {}).setdefault("btemp", []).append(row)
    summary = {
        "battery_estimate_days": 100.0,
        "battery_est_source": "model",
        "battery_model": {"due": (TODAY + timedelta(days=100)).isoformat(), "days_left": 100, "devices": 3},
    }
    out = tracker.cold_adjusted(record, summary, TODAY)
    assert out["battery_estimate_days"] == 80.0
    assert out["battery_model"]["due"] == (TODAY + timedelta(days=80)).isoformat()
    assert summary["battery_model"]["due"] == (TODAY + timedelta(days=100)).isoformat()
    # Applying it twice changes nothing more.
    assert tracker.cold_adjusted(record, out, TODAY) is out


def test_old_metrics_files_load_and_damaged_history_is_harmless(tmp_path):
    path = tmp_path / "metrics.json"
    path.write_text(json.dumps({SHED: {"bat": [[0, 90.0]]}, HALL: {"btemp": "nonsense"}}), encoding="utf-8")
    store = Metrics(str(path))
    store.load()
    assert store.battery_temp(SHED, START) is None
    assert store.battery_temp(HALL, START) is None
    store.add_battery_temp(HALL, 3.0, START)
    assert store.series[HALL]["btemp"] == [[int(START // DAY * DAY), 3.0, 1]]
    store.save(force=True)
    again = Metrics(str(path))
    again.load()
    assert again.series[SHED] == {"bat": [[0, 90.0]]}
