"""Stuck measurements: a reading that used to change holds one value for days while the device keeps reporting.

The replay reproduces a reported incident with a double socket: weeks of varying power on both outlets,
then power_left and power_right at 0 on every payload while the left outlet is switched on and toggled,
LQI and last_seen normal. The old checks stayed quiet; this one fires after
stuck_measurement_days.
"""

from __future__ import annotations

import health
import pytest
import stuck
from conftest import START, send, z2m_device

SOCKET = "0x00158d0000800001"
NAME = "Double socket"
STEP = 1800  # one payload every 30 minutes


SOCKET_EXPOSES = [
    {"type": "switch", "endpoint": "left", "features": [{"property": "state_left"}]},
    {"type": "switch", "endpoint": "right", "features": [{"property": "state_right"}]},
    {"property": "power_left"},
    {"property": "power_right"},
    {"property": "linkquality"},
]
# A TRV's temperature sits inside its climate expose, not at the top level.
TRV_EXPOSES = [
    {"type": "climate", "features": [{"property": "local_temperature"}, {"property": "occupied_heating_setpoint"}]},
    {"property": "linkquality"},
]


def _definition(exposes: list) -> dict:
    return {"model": "FK-1", "vendor": "FakeCo", "description": "Fake device", "exposes": exposes}


def _socket(make_tracker, options=None):
    tracker = make_tracker(options=options if options is not None else {})
    send(tracker, "bridge/devices", [z2m_device(SOCKET, NAME, "Router", definition=_definition(SOCKET_EXPOSES))])
    send(tracker, f"{NAME}/availability", "online")
    return tracker


def _payload(tick: int, broken: bool, left_on: bool) -> dict:
    """Left: a heater, ~1900 W while on. Right: a fridge-like ~320 W load, always on."""
    if broken:
        left, right = 0, 0
    else:
        left = (1900 + (tick % 7) * 10) if left_on else 0
        right = 300 + (tick % 5) * 7
    return {
        "state_left": "ON" if left_on else "OFF",
        "state_right": "ON",
        "power_left": left,
        "power_right": right,
        "linkquality": 40 + tick % 43,
    }


def _run(tracker, clock, days: float, *, broken: bool, left_on=lambda tick: tick % 8 < 3, tick0: int = 0) -> int:
    ticks = int(days * 86400 / STEP)
    for tick in range(tick0, tick0 + ticks):
        send(tracker, NAME, _payload(tick, broken, left_on(tick)))
        clock.advance(STEP)
    return tick0 + ticks


def _issue(tracker):
    issues, _ = tracker.evaluate_health()
    return next((i for i in issues if i["ieee"] == SOCKET and i["kind"] == "stuck_measurement"), None)


def test_incident_replay_fires_after_the_set_days(make_tracker, clock):
    tracker = _socket(make_tracker)
    tick = _run(tracker, clock, 21, broken=False)
    assert _issue(tracker) is None

    # Power stops: 0 W on both outlets, the left one still switched on and off by hand.
    tick = _run(tracker, clock, 4.5, broken=True, tick0=tick)
    assert _issue(tracker) is None, "not before stuck_measurement_days (5)"

    _run(tracker, clock, 1, broken=True, tick0=tick)
    issue = _issue(tracker)
    assert issue is not None
    assert issue["severity"] == "warning"  # feeds needs_attention
    assert issue["msg"] == "stuck_measurement_on"
    assert issue["params"]["readings"] == ["power_left", "power_right"]
    assert issue["params"]["value"] == "0"
    assert issue["params"]["seconds"] >= 5 * 86400
    assert "power left, power right stuck at 0 for 5 days" in issue["detail"]
    assert "Reconfigure the device in Zigbee2MQTT" in issue["detail"]


def test_incident_alerts_once(make_tracker, clock):
    tracker = _socket(make_tracker)
    enabled = health.DEFAULT_NOTIFY
    tracker.plan_alerts([], set(enabled))  # the first check only records what's already there
    tick = _run(tracker, clock, 21, broken=False)
    _run(tracker, clock, 6, broken=True, tick0=tick)
    issues, _ = tracker.evaluate_health()
    sent = tracker.plan_alerts(issues, set(enabled))["send"]
    assert [i["kind"] for i in sent if i["ieee"] == SOCKET] == ["stuck_measurement"]
    _run(tracker, clock, 0.25, broken=True, tick0=tick + 6 * 48)
    issues, _ = tracker.evaluate_health()
    assert [i for i in tracker.plan_alerts(issues, set(enabled))["send"] if i["ieee"] == SOCKET] == []


def test_survives_a_restart(make_tracker, clock):
    tracker = _socket(make_tracker)
    tick = _run(tracker, clock, 21, broken=False)
    tick = _run(tracker, clock, 3, broken=True, tick0=tick)
    tracker.save(force=True)

    restarted = make_tracker(options={})
    restarted.load()
    assert restarted.data["devices"][SOCKET]["stuck_watch"]["power_left"]["value"] == 0
    _run(restarted, clock, 2.5, broken=True, tick0=tick)
    assert _issue(restarted) is not None


def test_recovers_when_the_reading_moves_again(make_tracker, clock):
    tracker = _socket(make_tracker)
    tick = _run(tracker, clock, 21, broken=False)
    tick = _run(tracker, clock, 6, broken=True, tick0=tick)
    assert _issue(tracker) is not None
    # Reconfigure worked: power reports again.
    _run(tracker, clock, 0.5, broken=False, tick0=tick)
    assert _issue(tracker) is None


def test_switched_off_socket_at_zero_is_fine(make_tracker, clock):
    """A socket that used to draw power but has been switched off for weeks isn't faulty."""
    tracker = _socket(make_tracker)
    tick = _run(tracker, clock, 21, broken=False)

    for _ in range(tick, tick + 20 * 48):
        send(tracker, NAME, {"state_left": "OFF", "state_right": "OFF", "power_left": 0, "power_right": 0})
        clock.advance(STEP)
    assert _issue(tracker) is None


def test_socket_that_never_drew_power_is_fine(make_tracker, clock):
    """0 W while on from day one: nothing plugged in. No history of load, no alert."""
    tracker = _socket(make_tracker)
    for tick in range(30 * 48):
        send(tracker, NAME, {"state_left": "ON" if tick % 8 < 4 else "OFF", "power_left": 0, "linkquality": 80})
        clock.advance(STEP)
    assert _issue(tracker) is None


def test_night_light_on_one_outlet_is_fine(make_tracker, clock):
    """The right outlet drew power for weeks, then a night light too small to measure went in: 0 W while
    on for days. The left outlet still reports changing power, so the meter works: no alert."""
    tracker = _socket(make_tracker)
    tick = _run(tracker, clock, 21, broken=False)
    for t in range(tick, tick + 10 * 48):
        left_on = t % 8 < 3
        send(
            tracker,
            NAME,
            {
                "state_left": "ON" if left_on else "OFF",
                "state_right": "ON",
                "power_left": (1900 + (t % 7) * 10) if left_on else 0,
                "power_right": 0,
                "linkquality": 40 + t % 43,
            },
        )
        clock.advance(STEP)
    assert _issue(tracker) is None


def test_single_zero_reading_is_fine(make_tracker, clock):
    tracker = _socket(make_tracker)
    tick = _run(tracker, clock, 21, broken=False)
    send(tracker, NAME, _payload(tick, True, True))
    clock.advance(STEP)
    assert _issue(tracker) is None


def test_too_little_history_is_not_judged(make_tracker, clock):
    """Right after install (or upgrade): a few hours of changes don't count as a reading that varies."""
    tracker = _socket(make_tracker)
    tick = _run(tracker, clock, 0.4, broken=False)
    _run(tracker, clock, 10, broken=True, tick0=tick)
    assert _issue(tracker) is None


def test_options_switch_it_off_and_set_the_days(make_tracker, clock):
    tracker = _socket(make_tracker, options={"stuck_measurement_enabled": False})
    tick = _run(tracker, clock, 21, broken=False)
    tick = _run(tracker, clock, 3.5, broken=True, tick0=tick)
    assert _issue(tracker) is None
    tracker.options["stuck_measurement_enabled"] = True
    assert _issue(tracker) is None
    tracker.options["stuck_measurement_days"] = 3
    assert _issue(tracker) is not None


def test_disabled_check_and_muted_device(make_tracker, clock):
    tracker = _socket(make_tracker, options={"disabled_checks": ["stuck_measurement"]})
    tick = _run(tracker, clock, 21, broken=False)
    _run(tracker, clock, 6, broken=True, tick0=tick)
    assert _issue(tracker) is None


def test_retained_replay_is_not_a_report(make_tracker, clock):
    tracker = _socket(make_tracker)
    send(tracker, NAME, {"power_left": 5.5, "state_left": "ON"})
    before = dict(tracker.data["devices"][SOCKET]["stuck_watch"]["power_left"])
    clock.advance(60)
    payload = b'{"power_left": 5.5, "state_left": "ON"}'
    tracker.handle_message("zigbee2mqtt", f"zigbee2mqtt/{NAME}", payload, retained=True)
    assert tracker.data["devices"][SOCKET]["stuck_watch"]["power_left"] == before


def test_snapshot_leaves_the_learning_out(make_tracker, clock):
    tracker = _socket(make_tracker)
    send(tracker, NAME, {"power": 5.5})
    tracker.evaluate_health()
    assert "stuck_watch" not in tracker._snapshot_device(tracker.data["devices"][SOCKET], clock.now, {}, {})


# --------------------------------------------------------------------- the pure functions


def _learned_entry(key_value=0, since_days=6, now=START + 30 * 86400, **extra) -> dict:
    entry = {
        "value": key_value,
        "since": now - since_days * 86400,
        "last": now - 600,
        "reports": 200,
        "first": now - 30 * 86400,
        "changes": 500,
        "nonzero": True,
    }
    entry.update(extra)
    return entry


@pytest.mark.parametrize(
    ("key", "ok"),
    [
        ("power", True),
        ("power_left", True),
        ("power_l2", True),
        ("energy", True),
        ("current_phase_b", True),
        ("voltage", True),
        ("temperature", True),
        ("local_temperature", True),
        ("battery", False),
        ("linkquality", False),
        ("power_factor", False),
        ("power_outage_count", False),
        ("current_position", False),
        ("current_heating_setpoint", False),
        ("device_temperature", False),
        ("humidity", False),
    ],
)
def test_watched_keys(key, ok):
    assert stuck.watched(key) is ok


def test_voltage_needs_no_switch():
    now = START + 30 * 86400
    found = stuck.stuck({"voltage": _learned_entry(231.4, now=now)}, now, 5)
    assert found == [{"key": "voltage", "value": 231.4, "seconds": 6 * 86400, "switched_on": False}]


def test_load_reading_with_switch_needs_on_time():
    now = START + 30 * 86400
    off = _learned_entry(now=now, on=False, on_s=0, turns=0, loaded=50)
    assert stuck.stuck({"power": off}, now, 5) == []
    on_hour = _learned_entry(now=now, on=True, on_s=3600, turns=0, loaded=50)
    assert stuck.stuck({"power": on_hour}, now, 5)[0]["switched_on"] is True
    toggled = _learned_entry(now=now, on=False, on_s=600, turns=2, loaded=50)
    assert stuck.stuck({"power": toggled}, now, 5)
    never_loaded = _learned_entry(now=now, on=True, on_s=86400, turns=5, loaded=0)
    assert stuck.stuck({"power": never_loaded}, now, 5) == []


def test_zero_load_while_the_meter_still_reports_is_idle():
    now = START + 30 * 86400
    power = _learned_entry(now=now, on=True, on_s=86400, turns=0, loaded=50)
    alive = _learned_entry(230.1, since_days=0.1, now=now)
    assert stuck.stuck({"power": power, "voltage": alive}, now, 5) == []
    # Voltage flat as well: the meter stopped reporting, both are named.
    frozen = _learned_entry(230.1, since_days=6, now=now)
    assert [i["key"] for i in stuck.stuck({"power": power, "voltage": frozen}, now, 5)] == ["power", "voltage"]
    # A reading only just seen hasn't changed: no proof the meter works.
    new = _learned_entry(230.1, since_days=0.1, now=now, changes=0)
    assert [i["key"] for i in stuck.stuck({"power": power, "voltage": new}, now, 5)] == ["power"]
    # A flat reading that isn't 0 while switched on stays suspect.
    held = _learned_entry(412, now=now, on=True, on_s=86400, turns=0, loaded=50)
    assert stuck.stuck({"power": held, "voltage": alive}, now, 5)


def test_energy_total_held_while_power_reads_zero_is_idle():
    now = START + 30 * 86400
    energy = _learned_entry(12.34, now=now, on=True, on_s=86400, turns=0, loaded=50)
    power = _learned_entry(now=now, on=True, on_s=86400, turns=0, loaded=50)
    alive = _learned_entry(230.1, since_days=0.1, now=now)
    assert stuck.stuck({"energy": energy, "power": power, "voltage": alive}, now, 5) == []


def test_device_gone_quiet_is_another_check():
    now = START + 30 * 86400
    entry = _learned_entry(231.0, now=now, last=now - 2 * 86400)
    assert stuck.stuck({"voltage": entry}, now, 5) == []


def test_switch_follows_the_outlet():
    payload = {"state_left": "ON", "state": "OFF", "power_left": 0, "power": 1}
    assert stuck.switch_key("power_left", payload) == "state_left"
    assert stuck.switch_key("power", payload) == "state"
    assert stuck.switch_key("power_right", payload) == "state"
    assert stuck.switch_key("voltage", payload) is None
    assert stuck.switch_key("power", {"power": 1}) is None


def test_on_time_skips_long_gaps():
    store: dict = {}
    stuck.observe(store, {"power": 0, "state": "ON"}, 1000.0)
    stuck.observe(store, {"power": 0, "state": "ON"}, 1000.0 + 1800)
    stuck.observe(store, {"power": 0, "state": "ON"}, 1000.0 + 1800 + 2 * 86400)  # a gap: not counted
    assert store["power"]["on_s"] == 1800


# ------------------------------------------------------------- Home Assistant statistics


DAY = 86400


def _rows(varied_days: int, flat_days: int, start: float, flat_value=0.0) -> list[dict]:
    rows = []
    for day in range(varied_days):
        rows.append({"start": (start + day * DAY) * 1000, "min": 0.0, "max": 1900.0 + day, "mean": 300.0})
    for day in range(flat_days):
        when = start + (varied_days + day) * DAY
        rows.append({"start": (when) * 1000, "min": flat_value, "max": flat_value, "mean": flat_value})
    return rows


def test_seed_learns_and_backdates_the_flat_run():
    now = START + 30 * DAY
    entry = {"value": 0, "since": now - 3600, "last": now, "reports": 2, "first": now - 3600, "changes": 0}
    entry.update(on=True, on_s=3600, turns=0)
    stuck.seed(entry, _rows(15, 15, now - 30 * DAY))
    assert entry["seeded"] and entry["ha_varied"] and entry["nonzero"]
    assert entry["since"] == now - 15 * DAY
    assert entry["first"] == now - 30 * DAY
    found = stuck.stuck({"power_left": entry}, now, 5)
    assert found and found[0]["seconds"] == 15 * DAY and found[0]["switched_on"]


def test_seed_without_history_of_change_learns_nothing():
    now = START + 30 * DAY
    entry = {"value": 0, "since": now - 3600, "last": now, "reports": 2, "first": now - 3600, "changes": 0}
    stuck.seed(entry, _rows(2, 28, now - 30 * DAY))
    assert entry["seeded"] and not entry.get("ha_varied")
    assert entry["since"] == now - 3600
    stuck.seed(entry, [])
    assert stuck.unseeded({"power": entry}) == []


def test_seed_reads_energy_totals_and_iso_starts():
    entry = {"value": 120.5, "since": 10 * DAY, "last": 10 * DAY, "reports": 0, "first": 10 * DAY, "changes": 0}
    rows = [{"start": f"1970-01-0{d + 1}T00:00:00+00:00", "state": 100.0 + d * 5} for d in range(5)]
    rows += [{"start": f"1970-01-0{d + 6}T00:00:00+00:00", "state": 120.5} for d in range(3)]
    stuck.seed(entry, rows)
    assert entry["ha_varied"]
    # The day it reached 120.5 is a day of change; the flat run starts the day after.
    assert entry["since"] == 6 * DAY


def test_seed_flat_on_another_value_keeps_the_run():
    now = START + 30 * DAY
    entry = {"value": 0, "since": now - 3600, "last": now, "reports": 2, "first": now - 3600, "changes": 0}
    stuck.seed(entry, _rows(10, 5, now - 15 * DAY, flat_value=12.0))
    assert entry["since"] == now - 3600


def test_tracker_seeds_from_home_assistant(make_tracker, clock):
    tracker = _socket(make_tracker)
    for _ in range(3):
        send(tracker, NAME, {"state_left": "ON", "state_right": "OFF", "power_left": 0, "power_right": 0})
        clock.advance(STEP)
    tracker.ha_entities[SOCKET] = {
        "power_left_zigbee2mqtt": "sensor.double_socket_power_left",
        "power_right_zigbee2mqtt": "sensor.double_socket_power_right",
    }
    wanted = tracker.stuck_seed_wanted()
    assert wanted == {
        "sensor.double_socket_power_left": (SOCKET, "power_left"),
        "sensor.double_socket_power_right": (SOCKET, "power_right"),
    }
    stats = {"sensor.double_socket_power_left": _rows(20, 15, clock.now - 35 * DAY)}
    tracker.apply_stuck_seed(wanted, stats)
    assert tracker.stuck_seed_wanted() == {}
    issue = _issue(tracker)
    # Left: flat since before the upgrade and on for 1.5 h. Right: switched off, no statistics.
    assert issue is not None
    assert issue["params"]["readings"] == ["power_left"]


def test_frozen_temperature_is_not_named_twice(make_tracker, clock):
    """A TRV's local_temperature stuck (a receiver whose sensor froze): frozen names it at 24 h; this check adds nothing."""
    trv = "0x00158d0000700001"
    tracker = make_tracker(options={"frozen_alert_hours": 24})
    send(tracker, "bridge/devices", [z2m_device(trv, "Hall receiver", "Router", definition=_definition(TRV_EXPOSES))])
    for tick in range(10 * 48):
        send(tracker, "Hall receiver", {"local_temperature": 18 + (tick % 9) / 2})
        clock.advance(STEP)
    for _ in range(6 * 48):
        send(tracker, "Hall receiver", {"local_temperature": 19.5})
        clock.advance(STEP)
    issues, _ = tracker.evaluate_health()
    kinds = sorted(i["kind"] for i in issues if i["ieee"] == trv)
    assert kinds == ["frozen"]

    # With the frozen check switched off, this one still catches it.
    tracker.options["frozen_alert_hours"] = 0
    issues, _ = tracker.evaluate_health()
    found = [i for i in issues if i["ieee"] == trv and i["kind"] == "stuck_measurement"]
    assert found and found[0]["params"]["readings"] == ["local_temperature"]


def test_issue_text_with_different_values():
    now = START + 30 * DAY
    record = {"stuck_watch": {"voltage": _learned_entry(231.4, now=now), "temperature": _learned_entry(21.5, now=now)}}
    issue = health.stuck_measurement_issue(record, {}, now)
    assert issue["params"]["keys"] == "temperature (21.5), voltage (231.4)"
    assert issue["detail"].startswith("temperature (21.5), voltage (231.4) stuck at 21.5 for 6 days")
    assert health.stuck_measurement_issue(record, {}, now, skip="temperature")["params"]["keys"] == "voltage"


def _flat_voltage(**record):
    entry = {"value": 3025, "since": START - 17 * 86400, "last": START - 60, "reports": 90, "ha_varied": True}
    return {"ieee": "0xf00dcafe00000009", "stuck_watch": {"voltage": entry}, **record}


def test_battery_voltage_is_not_stuck():
    battery = _flat_voltage(type="EndDevice", power_source="Battery", battery=100)
    assert health.stuck_measurement_issue(battery, {}, START) is None
    assert health.stuck_measurement_issue(battery, {"stuck_battery_voltage": True}, START) is not None
    # A mains device's voltage always moves, so a flat one still counts.
    plug = _flat_voltage(type="Router", power_source="Mains (single phase)")
    assert health.stuck_measurement_issue(plug, {}, START) is not None
    # Anything else a battery device measures is judged as before.
    battery["stuck_watch"]["temperature"] = dict(battery["stuck_watch"]["voltage"], value=20.5)
    assert health.stuck_measurement_issue(battery, {}, START)["params"]["readings"] == ["temperature"]
