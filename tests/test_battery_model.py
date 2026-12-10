"""Battery due date from the model: typical life of the same model and battery type, until the device has its own."""

from __future__ import annotations

import json
from datetime import date, timedelta

import pytest
from battery_model import MODEL_MIN_LIVES, lives, model_estimate, model_table, typical_life, with_model_estimate
from conftest import send, z2m_device

DEVICES = {f"0xf00dcafe000000{i:02x}": f"Sim Door {i}" for i in range(1, 7)}
A, B, C, D, E, F = DEVICES
TODAY = date(2026, 6, 1)  # the fake clock's day (conftest.START)


def ago(days: int) -> str:
    return (TODAY - timedelta(days=days)).isoformat()


# ------------------------------------------------------------------ pure logic


def test_lives_are_the_gaps_between_changes_and_skip_swaps():
    changes = [date(2025, 1, 1), date(2025, 1, 5), date(2025, 11, 1), date(2026, 9, 1)]
    assert lives(changes) == [300, 304]
    assert lives([date(2025, 1, 1)]) == []


def test_fewer_than_three_lives_give_no_typical_life():
    assert MODEL_MIN_LIVES == 3
    assert typical_life([300, 320], 2) is None
    typical = typical_life([300, 330, 360], 3)
    assert typical == {"days": 330, "low_days": 315, "high_days": 345, "lives": 3, "devices": 3}


def test_model_table_counts_devices_and_needs_three_lives():
    key = ("sim", "snzb-04p", "cr2032")
    d = date(2025, 1, 1)
    entries = [
        (key, "a", [d, d + timedelta(days=300)]),
        (key, "b", [d, d + timedelta(days=320)]),
        (None, "x", [d, d + timedelta(days=100)]),
    ]
    assert model_table(entries) == {}
    entries.append((key, "c", [d, d + timedelta(days=340), d + timedelta(days=700)]))
    table = model_table(entries)
    assert table[key]["lives"] == 4
    assert table[key]["devices"] == 3
    assert table[key]["days"] == 330


def test_estimate_counts_from_the_start():
    typical = {"days": 300}
    assert model_estimate(typical, TODAY - timedelta(days=4), TODAY, True) == {
        "due": (TODAY + timedelta(days=296)).isoformat(),
        "days_left": 296,
    }
    # Past due after a recorded change: due now.
    assert model_estimate(typical, TODAY - timedelta(days=400), TODAY, True)["days_left"] == 0
    # Only "first seen" known: the battery may be older, so nothing once the typical life has passed.
    assert model_estimate(typical, TODAY - timedelta(days=400), TODAY, False) is None
    assert model_estimate(None, TODAY, TODAY, True) is None


def test_own_estimate_takes_over():
    model = {"days": 330, "days_left": 200, "due": "2027-10-01"}
    assert with_model_estimate({"battery_estimate_days": 50.0}, model) == {
        "battery_estimate_days": 50.0,
        "battery_est_source": "device",
    }
    filled = with_model_estimate({}, model)
    assert filled["battery_estimate_days"] == 200
    assert filled["battery_est_source"] == "model"
    assert filled["battery_model"] is model
    assert with_model_estimate({}, None) == {}


# ------------------------------------------------------------------ in the tracker


@pytest.fixture
def net(tracker):
    send(tracker, "bridge/devices", [z2m_device(ieee, name) for ieee, name in DEVICES.items()])
    for ieee in (A, B, C, D, E):
        tracker.set_battery_info(ieee, {"type": "CR2032", "quantity": 1})
    tracker.set_battery_info(F, {"type": "AAA", "quantity": 2})
    # Three completed lives of FK-1 with CR2032 (300, 330, 360 days), batteries in now still young.
    for ieee, life in ((A, 300), (B, 330), (C, 360)):
        tracker.add_battery_replacement(ieee, ago(life + 20), "Shepherd")
        tracker.add_battery_replacement(ieee, ago(20), "Shepherd")
    tracker.add_battery_replacement(D, ago(4), "Shepherd")
    return tracker


def snap(tracker) -> dict[str, dict]:
    return {d["ieee"]: d for d in json.loads(tracker.snapshot_json())["devices"]}


def test_new_battery_uses_the_model(net):
    m = snap(net)[D]["metrics"]
    assert m["battery_est_source"] == "model"
    assert m["battery_estimate_days"] == 326
    bm = m["battery_model"]
    assert bm["due"] == (TODAY + timedelta(days=326)).isoformat()
    assert (bm["model"], bm["type"], bm["devices"], bm["lives"]) == ("FK-1", "CR2032", 3, 3)
    assert (bm["days"], bm["low_days"], bm["high_days"], bm["days_left"]) == (330, 315, 345, 326)


def test_other_battery_type_has_no_match(net):
    # F is the same model but runs on AAA: CR2032 lives say nothing about it.
    m = snap(net)[F]["metrics"]
    assert "battery_est_source" not in m
    assert m.get("battery_estimate_days") is None


def test_mixed_types_do_not_count_toward_three(net):
    net.set_battery_info(C, {"type": "AAA", "quantity": 1})
    m = snap(net)[D]["metrics"]
    assert m.get("battery_estimate_days") is None
    assert "battery_est_source" not in m


def test_unreliable_level_gets_no_model_estimate(net):
    net.set_battery_unreliable(D, True)
    assert snap(net)[D]["metrics"].get("battery_estimate_days") is None


def test_own_estimate_wins_over_the_model(net, monkeypatch):
    real = net.metrics.summary

    def summary(ieee, now=None):
        out = real(ieee, now)
        if ieee == D:
            out["battery_estimate_days"] = 40.0
        return out

    monkeypatch.setattr(net.metrics, "summary", summary)
    m = snap(net)[D]["metrics"]
    assert m["battery_estimate_days"] == 40.0
    assert m["battery_est_source"] == "device"
    assert "battery_model" not in m


def test_shopping_list_uses_the_model_estimate(net):
    assert not any(d["ieee"] == D for g in net.battery_shopping(60) for d in g["devices"])
    # A battery put in 300 days ago is due within 60 days by the model's typical 330.
    net.data["devices"][E]["battery_info"]["replacements"] = []
    net.add_battery_replacement(E, ago(300), "Shepherd")
    send(net, DEVICES[E], {"battery": 80})
    listed = {d["ieee"]: d for g in net.battery_shopping(60) for d in g["devices"]}
    assert listed[E]["days"] == 30


def test_a_battery_under_half_gets_no_model_estimate(net):
    """A due date a year away next to a 9 % battery would contradict the low battery warning."""
    send(net, DEVICES[D], {"battery": 9})
    assert snap(net)[D]["metrics"].get("battery_estimate_days") is None
