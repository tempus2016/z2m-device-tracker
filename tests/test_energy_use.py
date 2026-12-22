"""Measured electricity use: daily energy totals, kWh a year, counter resets and the price."""

from __future__ import annotations

import json
from pathlib import Path

import energy_use
import pytest
import yaml
from conftest import PLUG, SENSOR, send, z2m_device
from energy_use import DAY, add, clean, clean_price, measured, table

ROOT = Path(__file__).parent.parent
T0 = 1_780_000_000 // DAY * DAY  # midnight UTC


def rows_of(totals: list[float], start: float = T0, step: float = DAY) -> list:
    rows: list = []
    for index, total in enumerate(totals):
        add(rows, total, start + index * step)
    return rows


def test_add_keeps_the_last_total_of_each_day():
    rows: list = []
    assert add(rows, 10, T0 + 60)
    assert add(rows, 10.5, T0 + 3600)
    assert add(rows, 11, T0 + DAY + 5)
    assert rows == [[T0, 10.5, T0 + 3600], [T0 + DAY, 11.0, T0 + DAY + 5]]


@pytest.mark.parametrize("bad", [None, "12", True, -1, float("nan"), float("inf"), 1e9])
def test_add_ignores_values_that_are_not_a_total(bad):
    rows: list = []
    assert add(rows, bad, T0) is False
    assert rows == []


def test_add_drops_days_past_the_keep_limit():
    rows = rows_of([float(i) for i in range(60)])
    assert len(rows) == energy_use.KEEP_DAYS + 1
    assert rows[0][0] == T0 + (59 - energy_use.KEEP_DAYS) * DAY


def test_clean_drops_damaged_rows():
    assert clean("x") == []
    assert clean([[T0, 1, T0], "x", [T0, -5, T0], [T0, 2], [T0 + DAY, True, T0], [T0 + DAY, 3, T0 + DAY]]) == [
        [T0, 1.0, T0],
        [T0 + DAY, 3.0, T0 + DAY],
    ]


def test_no_figure_before_three_days():
    rows = rows_of([100, 101, 102])  # two days of use
    assert measured(rows, T0 + 2 * DAY) == {"kwh_year": None, "days": 2, "kwh": 2.0}


def test_yearly_use_from_measured_days():
    rows = rows_of([100, 101, 102, 103, 104])  # 1 kWh a day
    assert measured(rows, T0 + 4 * DAY) == {"kwh_year": 365.0, "days": 4, "kwh": 4.0}


def test_only_the_last_thirty_days_count():
    # 35 days at 10 kWh a day, then 30 days at 1 kWh a day.
    totals = [i * 10.0 for i in range(36)] + [350.0 + i for i in range(1, 31)]
    rows = rows_of(totals)
    out = measured(rows, T0 + 65 * DAY)
    assert out == {"kwh_year": 365.0, "days": 30, "kwh": 30.0}


def test_a_reset_starts_a_new_span():
    # 2 kWh a day for 3 days, a reset, then 2 kWh a day for 2 days: 5 measured days, 10 kWh.
    rows = rows_of([500, 502, 504, 506, 1, 3, 5])
    out = measured(rows, T0 + 6 * DAY)
    assert out == {"kwh_year": 730.0, "days": 5, "kwh": 10.0}


def test_a_gap_in_reports_still_counts_its_use():
    rows: list = []
    add(rows, 10, T0)
    add(rows, 20, T0 + 10 * DAY)  # nothing heard for ten days; the total kept counting
    assert measured(rows, T0 + 10 * DAY) == {"kwh_year": 365.0, "days": 10, "kwh": 10.0}


def test_real_times_not_day_counts():
    rows: list = []
    add(rows, 0, T0 + DAY - 60)  # late on day one
    add(rows, 3.5, T0 + 4 * DAY + DAY // 2 - 60)  # midday on day five: 3.5 days later
    assert measured(rows, T0 + 5 * DAY)["kwh_year"] == 365.0


@pytest.mark.parametrize(("value", "clean_value"), [(0, 0.0), (0.2875, 0.2875), (100, 100.0), (1, 1.0)])
def test_clean_price(value, clean_value):
    assert clean_price(value) == clean_value


@pytest.mark.parametrize("bad", [-0.1, 100.5, "0.3", None, True, float("nan")])
def test_clean_price_refuses(bad):
    with pytest.raises(ValueError):
        clean_price(bad)


def items():
    return [
        {"ieee": "0xf00dcafe00000001", "name": "Sim Plug TV", "rows": rows_of([0, 0.25, 0.5, 0.75]), "mains": True},
        {"ieee": "0xf00dcafe00000002", "name": "Sim Plug Freezer", "rows": rows_of([9, 10, 11, 12]), "mains": True},
        {"ieee": "0xf00dcafe00000003", "name": "Sim Plug New", "rows": rows_of([1, 2]), "mains": True},
        {"ieee": "0xf00dcafe00000004", "name": "Sim Bulb Lounge", "rows": [], "mains": True},
        {"ieee": "0xf00dcafe00000005", "name": "Sim Motion Hall", "rows": [], "mains": False},
    ]


def test_table_measured_first_with_a_total():
    out = table(items(), 0.3, T0 + 3 * DAY)
    assert [(r["name"], r["kwh_year"], r["cost_year"]) for r in out["rows"]] == [
        ("Sim Plug Freezer", 365.0, 109.5),
        ("Sim Plug TV", 91.2, 27.36),
    ]
    assert out["waiting"] == [{"ieee": "0xf00dcafe00000003", "name": "Sim Plug New", "days": 1}]
    assert out["no_meter"] == 1  # the bulb; the battery sensor isn't counted
    assert out["kwh_year"] == 456.2 and out["cost_year"] == 136.86
    assert out["price"] == 0.3 and out["min_days"] == 3


@pytest.mark.parametrize("price", [0, None, "x", -3])
def test_table_without_a_price_has_no_cost(price):
    out = table(items(), price, T0 + 3 * DAY)
    assert out["price"] == 0.0 and out["cost_year"] is None
    assert all(r["cost_year"] is None for r in out["rows"])
    assert out["kwh_year"] == 456.2


def test_table_empty():
    assert table([], 0.3, T0) == {
        "price": 0.3,
        "min_days": 3,
        "rows": [],
        "waiting": [],
        "no_meter": 0,
        "kwh_year": 0.0,
        "cost_year": None,
    }


# ------------------------------------------------------------------ tracker


def test_tracker_records_energy_and_reports_it(tracker, clock):
    exposes = [{"property": "state"}, {"property": "power"}, {"property": "energy"}]
    plug = z2m_device(
        PLUG, "Sim Plug TV", "Router", definition={"model": "FK-P", "vendor": "FakeCo", "exposes": exposes}
    )
    send(tracker, "bridge/devices", [z2m_device(SENSOR, "Sim Motion Hall"), plug])
    for day in range(5):
        send(tracker, "Sim Plug TV", {"state": "ON", "power": 40, "energy": 20 + day})
        send(tracker, "Sim Motion Hall", {"occupancy": False, "battery": 90})
        clock.advance(DAY)
    assert len(tracker.metrics.energy_rows(PLUG)) == 5
    assert tracker.metrics.energy_rows(SENSOR) == []
    tracker.options["energy_price"] = 0.25
    energy = json.loads(tracker.snapshot_json())["running_costs"]["energy"]
    assert energy["rows"] == [{"ieee": PLUG, "name": "Sim Plug TV", "days": 4, "kwh_year": 365.0, "cost_year": 91.25}]
    assert energy["waiting"] == [] and energy["no_meter"] == 0


def test_old_metrics_without_energy_still_load(tracker):
    tracker.metrics.adopt({PLUG: {"lqi": [], "kwh": "damaged"}})
    assert tracker.metrics.energy_rows(PLUG) == []
    tracker.metrics.add_energy(PLUG, 5.0, T0)
    assert tracker.metrics.energy_rows(PLUG) == [[T0, 5.0, T0]]


def test_option_in_config_and_settings():
    config = yaml.safe_load((ROOT / "z2m_tracker/config.yaml").read_text(encoding="utf-8"))
    assert config["options"]["energy_price"] == 0
    assert config["schema"]["energy_price"] == "float(0,100)?"
    labels = yaml.safe_load((ROOT / "z2m_tracker/translations/en.yaml").read_text(encoding="utf-8"))
    assert "energy_price" in labels["configuration"]
    main = (ROOT / "z2m_tracker/app/app_options.py").read_text(encoding="utf-8")
    assert '"energy_price": energy_use.clean_price' in main and '"energy_price": 0,' in main
    assert "`energy_price`" in (ROOT / "z2m_tracker/DOCS.md").read_text(encoding="utf-8")
