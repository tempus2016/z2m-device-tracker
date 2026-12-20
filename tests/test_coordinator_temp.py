"""Coordinator temperature: finding the sensors (coordinator_temp.py), the hourly history, the card
data on the bridge and the coordinator_hot check. Invented registries only."""

from __future__ import annotations

import json

import coordinator_temp as ct
import pytest
from conftest import send
from health import CHECKS
from sources import REGISTRY

HOUR = 3600


def device(device_id: str, host: str | None, name: str = "Sim SLZB") -> dict:
    return {"id": device_id, "name": name, "configuration_url": f"http://{host}" if host else None}


def entity(device_id: str, key: str, entity_id: str, platform: str = "smlight", **extra) -> dict:
    return {
        "entity_id": entity_id,
        "device_id": device_id,
        "platform": platform,
        "translation_key": key,
        "unique_id": f"aa:bb:cc:00:00:01_{key}",
        **extra,
    }


def registry(device_id: str = "dev1", host: str | None = "192.0.2.10", prefix: str = "sim_slzb") -> tuple[list, list]:
    return [device(device_id, host)], [
        entity(device_id, "core_temperature", f"sensor.{prefix}_core_chip_temp"),
        entity(device_id, "zigbee_temperature", f"sensor.{prefix}_zigbee_chip_temp"),
        entity(device_id, "ram_usage", f"sensor.{prefix}_ram_usage"),
    ]


def state(value, unit: str = "°C", **attrs) -> dict:
    return {"state": str(value), "attributes": {"unit_of_measurement": unit, "device_class": "temperature", **attrs}}


# ------------------------------------------------------------------ pure


def test_to_celsius():
    assert ct.to_celsius(70, "°C") == 70
    assert ct.to_celsius(158, "°F") == pytest.approx(70)
    assert ct.to_celsius(343.15, "K") == pytest.approx(70)
    assert ct.to_celsius(55, None) == 55


def test_reading_keeps_its_unit_and_adds_celsius():
    assert ct.reading(state(71.26)) == {"value": 71.3, "unit": "°C", "celsius": 71.3}
    assert ct.reading(state(160, "°F")) == {"value": 160.0, "unit": "°F", "celsius": 71.1}
    for bad in ("unavailable", "unknown", "", None, "nan", "inf"):
        assert ct.reading(state(bad)) is None
    assert ct.reading(None) is None


def test_host_of():
    assert ct.host_of("192.0.2.10:6638") == "192.0.2.10"
    assert ct.host_of("tcp://192.0.2.10:6638") == "192.0.2.10"
    assert ct.host_of("http://SLZB-06.local/") == "slzb-06"
    assert ct.host_of("slzb-06.local:6638") == "slzb-06"
    assert ct.host_of("http://user:pw@slzb-06:80/x") == "slzb-06"
    assert ct.host_of("[2001:db8::1]:6638") == "2001:db8::1"
    assert ct.host_of("") is None
    assert ct.host_of(None) is None


def test_smlight_candidates():
    devices, entities = registry()
    assert ct.smlight_candidates(devices, entities) == [
        {
            "device_id": "dev1",
            "name": "Sim SLZB",
            "host": "192.0.2.10",
            "main": "sensor.sim_slzb_core_chip_temp",
            "radio": "sensor.sim_slzb_zigbee_chip_temp",
        }
    ]


def test_candidates_skip_other_integrations_disabled_and_devices_without_core_sensor():
    devices = [device("dev1", "192.0.2.10"), device("dev2", "192.0.2.11"), device("dev3", "192.0.2.12")]
    entities = [
        entity("dev1", "core_temperature", "sensor.sim_esp_temp", platform="esphome"),
        entity("dev2", "core_temperature", "sensor.sim_b_core", disabled_by="user"),
        entity("dev3", "zigbee_temperature", "sensor.sim_c_zigbee"),
    ]
    assert ct.smlight_candidates(devices, entities) == []


def test_candidate_found_by_unique_id_when_translation_key_is_missing():
    devices = [device("dev1", None)]
    entities = [entity("dev1", "core_temperature", "sensor.sim_core", translation_key=None)]
    found = ct.smlight_candidates(devices, entities)
    assert found[0]["main"] == "sensor.sim_core" and found[0]["radio"] is None and found[0]["host"] is None


def two_candidates() -> list[dict]:
    d1, e1 = registry("dev1", "192.0.2.10", "sim_a")
    d2, e2 = registry("dev2", "192.0.2.11", "sim_b")
    return ct.smlight_candidates(d1 + d2, e1 + e2)


def test_pick_matches_the_adapter_address():
    found = two_candidates()
    assert ct.pick(found, "192.0.2.11:6638", 2)["device_id"] == "dev2"
    assert ct.pick(found, "192.0.2.10:6638", 1)["device_id"] == "dev1"


def test_pick_without_a_match_needs_one_device_and_one_network():
    found = two_candidates()
    assert ct.pick(found, "192.0.2.99:6638", 1) is None
    assert ct.pick(found, None, 1) is None
    one = found[:1]
    assert ct.pick(one, None, 1)["device_id"] == "dev1"
    assert ct.pick(one, "192.0.2.99:6638", 1)["device_id"] == "dev1"
    assert ct.pick(one, None, 2) is None
    assert ct.pick([], "192.0.2.10:6638", 1) is None


def test_pick_two_devices_on_one_host_match_nothing():
    d1, e1 = registry("dev1", "192.0.2.10", "sim_a")
    d2, e2 = registry("dev2", "192.0.2.10", "sim_b")
    assert ct.pick(ct.smlight_candidates(d1 + d2, e1 + e2), "192.0.2.10:6638", 1) is None


def test_temperature_sensors_list():
    states = [
        {"entity_id": "sensor.sim_b", **state(20, friendly_name="Sim B")},
        {"entity_id": "sensor.sim_a", **state(68, "°F", friendly_name="Sim A")},
        {"entity_id": "sensor.sim_humidity", "state": "40", "attributes": {"device_class": "humidity"}},
        {"entity_id": "climate.sim", **state(20)},
    ]
    assert ct.temperature_sensors(states) == [
        {"entity_id": "sensor.sim_a", "name": "Sim A", "unit": "°F"},
        {"entity_id": "sensor.sim_b", "name": "Sim B", "unit": "°C"},
    ]


def test_clean_entity():
    assert ct.clean_entity(" sensor.Sim_Temp ") == "sensor.sim_temp"
    assert ct.clean_entity("") == "" and ct.clean_entity(None) == ""
    for bad in ("switch.sim", "sensor.sim temp", "sensor.sim/../x", "sensor." + "a" * 300):
        with pytest.raises(ValueError):
            ct.clean_entity(bad)


def test_record_hour_keeps_low_and_high_and_seven_days():
    start = 1_000_000 * HOUR
    hours = ct.record_hour([], start + 60, 65.0)
    hours = ct.record_hour(hours, start + 900, 72.0)
    hours = ct.record_hour(hours, start + 1800, 60.5)
    assert hours == [[start, 60.5, 72.0]]
    for n in range(1, 200):
        hours = ct.record_hour(hours, start + n * HOUR, 50.0)
    assert len(hours) == ct.HISTORY_HOURS
    assert hours[-1][0] == start + 199 * HOUR and hours[0][0] == start + 32 * HOUR


def hot_hours(start: float, temps: list[float]) -> list[list]:
    return [[start + n * HOUR, t, t + 1] for n, t in enumerate(temps)]


def test_held_seconds_counts_back_over_unbroken_hot_hours():
    start = 1_000_000 * HOUR
    hours = hot_hours(start, [60, 69, 71, 72, 73, 71])
    now = start + 5 * HOUR + 1800
    assert ct.held_seconds(hours, 70, now) == 3 * HOUR + 1800
    assert ct.held_seconds(hours, 60, now) == 5 * HOUR + 1800
    assert ct.held_seconds(hours, 72, now) == 0  # the newest hour dipped to 71
    assert ct.held_seconds([], 70, now) == 0


def test_held_seconds_stops_at_a_gap_and_ignores_stale_history():
    start = 1_000_000 * HOUR
    hours = hot_hours(start, [75, 75, 75])
    hours.append([start + 5 * HOUR, 75, 76])  # two hours missing
    assert ct.held_seconds(hours, 70, start + 5 * HOUR + 600) == 600
    assert ct.held_seconds(hours, 70, start + 5 * HOUR + ct.STALE_SECONDS + 1) == 0


def test_limit_of():
    assert ct.limit_of({}) == 70
    assert ct.limit_of({"coordinator_hot_celsius": 55}) == 55
    assert ct.limit_of({"coordinator_hot_celsius": 5}) == 40
    assert ct.limit_of({"coordinator_hot_celsius": 500}) == 100
    assert ct.limit_of({"coordinator_hot_celsius": "x"}) == 70
    assert ct.limit_of({"coordinator_hot_celsius": True}) == 70


def test_hot_issue_needs_three_hours_and_a_hot_reading_now():
    start = 1_000_000 * HOUR
    temp = {"value": 71.0, "unit": "°C", "celsius": 71.0, "hours": hot_hours(start, [71, 71, 71])}
    assert ct.hot_issue(temp, 70, start + 2 * HOUR + 3000) is None
    temp["hours"] = hot_hours(start, [71, 71, 71, 71])
    assert ct.hot_issue(temp, 70, start + 3 * HOUR + 60) == {"value": 71.0, "unit": "°C", "limit": 70, "hours": 3}
    assert ct.hot_issue({**temp, "celsius": 69.0}, 70, start + 3 * HOUR + 60) is None
    assert ct.hot_issue({**temp, "celsius": None}, 70, start + 3 * HOUR + 60) is None
    assert ct.hot_issue(None, 70, start) is None


# --------------------------------------------------------------- tracker

MAIN = "sensor.sim_slzb_core_chip_temp"
RADIO = "sensor.sim_slzb_zigbee_chip_temp"


def bridge_info(port: str) -> dict:
    return {
        "version": "2.14.3",
        "coordinator": {"ieee_address": "0x00124b0000c00001", "type": "zStack3x0", "meta": {"revision": 20240710}},
        "network": {"channel": 15, "pan_id": 6754},
        "config": {"serial": {"port": port, "adapter": "zstack"}},
    }


def hot_issues(tracker) -> list[dict]:
    return [i for i in tracker.evaluate_health()[0] if i["kind"] == "coordinator_hot"]


def candidates(host: str = "192.0.2.10") -> list[dict]:
    return ct.smlight_candidates(*registry(host=host))


def poll(tracker, main, radio=None) -> None:
    wanted = tracker.coordinator_temp_wanted()
    tracker.record_coordinator_temps(wanted, {MAIN: main, RADIO: radio, "sensor.sim_usb_temp": main})


def test_nothing_is_stored_without_a_sensor(make_tracker):
    tracker = make_tracker()
    send(tracker, "bridge/info", bridge_info("/dev/ttyUSB0"))
    assert tracker.coordinator_temp_wanted() == {}
    poll(tracker, state(75))
    assert "temp" not in tracker.data["bridges"]["zigbee2mqtt"]
    assert hot_issues(tracker) == []


def test_single_smlight_device_is_used_for_the_only_network(make_tracker, clock):
    tracker = make_tracker()
    send(tracker, "bridge/info", bridge_info("/dev/ttyUSB0"))
    tracker.coordinator_candidates = candidates()
    assert tracker.coordinator_temp_wanted() == {"zigbee2mqtt": {"main": MAIN, "radio": RADIO, "source": "auto"}}
    poll(tracker, state(71), state(58))
    temp = tracker.data["bridges"]["zigbee2mqtt"]["temp"]
    assert (temp["value"], temp["unit"], temp["celsius"], temp["source"]) == (71.0, "°C", 71.0, "auto")
    assert temp["radio"] == {"value": 58.0, "unit": "°C", "celsius": 58.0}
    assert temp["hot_hours"] == 0
    json.dumps(tracker.data["bridges"])


def test_two_networks_match_by_adapter_address(make_tracker):
    tracker = make_tracker(["zigbee2mqtt", "zigbee2mqtt_garage"])
    send(tracker, "bridge/info", bridge_info("tcp://192.0.2.10:6638"))
    send(tracker, "bridge/info", bridge_info("/dev/ttyUSB0"), base="zigbee2mqtt_garage")
    tracker.coordinator_candidates = candidates()
    assert set(tracker.coordinator_temp_wanted()) == {"zigbee2mqtt"}
    tracker.coordinator_candidates = candidates("192.0.2.77")
    assert tracker.coordinator_temp_wanted() == {}


def test_manual_sensor_wins_and_clears(make_tracker):
    tracker = make_tracker()
    send(tracker, "bridge/info", bridge_info("/dev/ttyUSB0"))
    tracker.coordinator_candidates = candidates()
    assert tracker.set_coordinator_sensor("zigbee2mqtt", "sensor.sim_usb_temp") == "sensor.sim_usb_temp"
    want = tracker.coordinator_temp_wanted()["zigbee2mqtt"]
    assert want == {"main": "sensor.sim_usb_temp", "radio": None, "source": "manual"}
    poll(tracker, state(120, "°F"))
    temp = tracker.data["bridges"]["zigbee2mqtt"]["temp"]
    assert (temp["value"], temp["unit"], temp["celsius"], temp["radio"]) == (120.0, "°F", 48.9, None)
    tracker.set_coordinator_sensor("zigbee2mqtt", "")
    assert tracker.coordinator_temp_wanted()["zigbee2mqtt"]["source"] == "auto"
    with pytest.raises(ValueError):
        tracker.set_coordinator_sensor("zigbee2mqtt", "switch.sim")
    with pytest.raises(ValueError):
        tracker.set_coordinator_sensor("nope", "sensor.sim_usb_temp")


def test_hot_for_three_hours_raises_the_check(make_tracker, clock):
    tracker = make_tracker()
    send(tracker, "bridge/info", bridge_info("tcp://192.0.2.10:6638"))
    tracker.coordinator_candidates = candidates()
    clock.now = (clock.now // HOUR) * HOUR  # start on the hour
    poll(tracker, state(65))
    for _ in range(12 * 4 - 1):  # crosses the limit in the first hour, which doesn't count
        clock.advance(minutes=5)
        poll(tracker, state(72))
    assert hot_issues(tracker) == []  # 2 h 55 min of unbroken hot hours
    clock.advance(minutes=5)
    poll(tracker, state(72))
    (issue,) = hot_issues(tracker)
    assert issue["key"] == "coordinator_hot:zigbee2mqtt" and issue["severity"] == "warning"
    assert issue["params"] == {"value": 72.0, "unit": "°C", "limit": 70, "hours": 3}
    assert "72 °C now, at or above 70 °C for 3 hours" in issue["detail"]
    assert tracker.data["bridges"]["zigbee2mqtt"]["temp"]["hot_hours"] == 3
    # A cooler reading ends it at once.
    clock.advance(minutes=5)
    poll(tracker, state(64))
    assert hot_issues(tracker) == []
    assert tracker.data["bridges"]["zigbee2mqtt"]["temp"]["hot_hours"] == 0


def run_hot(tracker, clock, value, unit="°C", hours=5) -> None:
    clock.now = (clock.now // HOUR) * HOUR
    for _ in range(12 * hours + 1):
        poll(tracker, state(value, unit))
        clock.advance(minutes=5)


def test_limit_setting_fahrenheit_and_disabled(make_tracker, clock):
    tracker = make_tracker(options={"coordinator_hot_celsius": 50})
    send(tracker, "bridge/info", bridge_info("tcp://192.0.2.10:6638"))
    tracker.coordinator_candidates = candidates()
    run_hot(tracker, clock, 131, "°F")  # 55 °C
    (issue,) = hot_issues(tracker)
    assert issue["params"]["unit"] == "°F" and issue["params"]["value"] == 131.0 and issue["params"]["limit"] == 50
    tracker.options["coordinator_hot_celsius"] = 70
    assert hot_issues(tracker) == []
    tracker.options.update({"coordinator_hot_celsius": 50, "disabled_checks": ["coordinator_hot"]})
    assert hot_issues(tracker) == []


def test_unavailable_sensor_shows_no_value_and_no_issue(make_tracker, clock):
    tracker = make_tracker()
    send(tracker, "bridge/info", bridge_info("tcp://192.0.2.10:6638"))
    tracker.coordinator_candidates = candidates()
    run_hot(tracker, clock, 80)
    assert hot_issues(tracker)
    poll(tracker, state("unavailable"))
    temp = tracker.data["bridges"]["zigbee2mqtt"]["temp"]
    assert temp["value"] is None and temp["celsius"] is None and temp["hours"]
    assert hot_issues(tracker) == []


def test_losing_the_sensor_removes_the_stored_temperature(make_tracker, clock):
    tracker = make_tracker()
    send(tracker, "bridge/info", bridge_info("tcp://192.0.2.10:6638"))
    tracker.coordinator_candidates = candidates()
    poll(tracker, state(50))
    tracker.coordinator_candidates = []
    poll(tracker, state(50))
    assert "temp" not in tracker.data["bridges"]["zigbee2mqtt"]


def test_check_is_listed_for_zigbee_sources_only_and_not_notified_by_default():
    from health import DEFAULT_NOTIFY

    assert "coordinator_hot" in {c[0] for c in CHECKS}
    assert "coordinator_hot" not in DEFAULT_NOTIFY
    for key, source in REGISTRY.items():
        assert ("coordinator_hot" in source.unused_checks) == (source.protocol != "zigbee"), key
