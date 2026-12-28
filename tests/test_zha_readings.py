"""Readings of ZHA devices from their Home Assistant entities (zha_readings.py), and the checks they feed."""

from __future__ import annotations

import json
import threading
from datetime import datetime, timezone

import pytest
import sources
import tracker_intake
from conftest import SENSOR, send, z2m_device
from zha import ZhaSource, reading_entities, zha_checks
from zha_readings import Reading, find_entities, payload, value_of

PLUG, PLUG_ADDRESS = "0xf00dcafe00000001", "f0:0d:ca:fe:00:00:00:01"
CLIMATE, CLIMATE_ADDRESS = "0xf00dcafe00000002", "f0:0d:ca:fe:00:00:00:02"
UNITS = {"temperature": "°C", "power": "W", "energy": "kWh", "current": "A", "voltage": "V", "humidity": "%"}


def device(address: str, name: str, last_seen: str = "2026-06-01T12:00:00", **extra) -> dict:
    return {
        "ieee": address,
        "name": name,
        "manufacturer": "FakeCo",
        "model": name,
        "device_type": "Router",
        "power_source": "Mains",
        "lqi": 200,
        "rssi": None,
        "last_seen": last_seen,
        "available": True,
        "neighbors": [],
        "device_reg_id": f"reg-{address[-2:]}",
        **extra,
    }


def entity(entity_id: str, unique_id: str, state, cls: str | None = None, unit: str | None = None, **extra):
    """A registry entry and its state."""
    attributes = {"device_class": cls} if cls else {}
    if cls and (unit or cls in UNITS):
        attributes["unit_of_measurement"] = unit or UNITS[cls]
    return (
        {"entity_id": entity_id, "unique_id": unique_id, "platform": "zha", "device_id": "reg-x", **extra},
        {"entity_id": entity_id, "state": state, "attributes": attributes},
    )


def found(*entities):
    known = {PLUG_ADDRESS: PLUG, CLIMATE_ADDRESS: CLIMATE}
    readings, switches = find_entities(
        lambda _entry, address: known.get(address), [e for e, _ in entities], [s for _, s in entities]
    )
    return {k: (r.ieee, r.key) for k, r in readings.items()}, {k: (s.ieee, s.endpoint) for k, s in switches.items()}


# ------------------------------------------------------------------ which entity is which reading


def test_a_plugs_entities():
    a = PLUG_ADDRESS
    readings, switches = found(
        entity("switch.plug", f"{a}-1-6", "on"),
        entity("sensor.plug_power", f"{a}-1-2820", "12.5", "power"),
        entity("sensor.plug_demand", f"{a}-1-1794", "13", "power"),
        entity("sensor.plug_power_b", f"{a}-1-2820-active_power_ph_b", "3", "power"),
        entity("sensor.plug_voltage", f"{a}-1-2820-rms_voltage", "231", "voltage"),
        entity("sensor.plug_current", f"{a}-1-2820-rms_current", "0.05", "current"),
        entity("sensor.plug_sent_back", f"{a}-1-1794-summation_received", "1", "energy"),
        entity("sensor.plug_tariff", f"{a}-1-1794-tier1_summation_delivered", "2", "energy"),
        entity("sensor.plug_energy", f"{a}-1-1794-summation_delivered", "45.6", "energy"),
        entity("sensor.plug_chip", f"{a}-1-2", "41", "temperature", entity_category="diagnostic"),
        entity("switch.plug_led", f"{a}-1-64704-led", "on", entity_category="config"),
        entity("sensor.plug_lqi", f"{a}-1-0-lqi", "200"),
    )
    assert readings == {
        "sensor.plug_power": (PLUG, "power"),
        "sensor.plug_voltage": (PLUG, "voltage"),
        "sensor.plug_current": (PLUG, "current"),
        "sensor.plug_energy": (PLUG, "energy"),
    }
    assert switches == {"switch.plug": (PLUG, 1)}


def test_the_choice_does_not_depend_on_the_order():
    a = CLIMATE_ADDRESS
    pair = [
        entity("sensor.b", f"{a}-2-1026", "20", "temperature"),
        entity("sensor.a", f"{a}-1-1026", "21", "temperature"),
    ]
    assert found(*pair)[0] == found(*reversed(pair))[0] == {"sensor.a": (CLIMATE, "temperature")}


def test_outlets_keep_their_own_keys():
    a = PLUG_ADDRESS
    readings, _ = found(
        entity("sensor.p1", f"{a}-1-2820", "1", "power"),
        entity("sensor.p2", f"{a}-2-2820", "2", "power"),
        entity("sensor.p21", f"{a}-21-12", "3", "power"),
        # One energy counter: it goes with outlet 1, and is named like its power.
        entity("sensor.e1", f"{a}-1-1794-summation_delivered", "4", "energy"),
    )
    assert readings == {
        "sensor.p1": (PLUG, "power_1"),
        "sensor.p2": (PLUG, "power_2"),
        "sensor.e1": (PLUG, "energy_1"),
    }


def test_a_single_meter_on_high_endpoints_has_plain_keys():
    a = PLUG_ADDRESS
    readings, _ = found(
        entity("sensor.v", f"{a}-1-2820-rms_voltage", "230", "voltage"),
        entity("sensor.p", f"{a}-21-12", "3", "power"),
        entity("sensor.e", f"{a}-31-12", "4", "energy"),
    )
    assert {key for _, key in readings.values()} == {"voltage", "power", "energy"}


def test_other_integrations_and_strangers_are_left_out():
    readings, _ = found(
        entity("sensor.mqtt", f"{PLUG_ADDRESS}-1-1026", "20", "temperature", platform="mqtt"),
        entity("sensor.stranger", "f0:0d:ca:fe:00:00:00:99-1-1026", "20", "temperature"),
    )
    assert readings == {}


def test_a_device_is_found_by_address_or_by_its_registry_id():
    devices = [device(PLUG_ADDRESS, "Sim Plug")]
    by_address = entity("sensor.a", f"{PLUG_ADDRESS}-1-2820", "1", "power", device_id="reg-part")
    by_id = entity("sensor.b", "something-else", "1", "voltage", device_id="reg-01")
    readings, _ = reading_entities(devices, [by_address[0], by_id[0]], [by_address[1], by_id[1]])
    assert {r.ieee for r in readings.values()} == {PLUG} and len(readings) == 2


# ------------------------------------------------------------------ values


@pytest.mark.parametrize(
    ("family", "state", "unit", "expected"),
    [
        ("temperature", "68", "°F", 20.0),
        ("temperature", "21.35", "°C", 21.35),
        ("power", "1.5", "kW", 1500.0),
        ("energy", "2500", "Wh", 2.5),
        ("current", "250", "mA", 0.25),
        ("voltage", "3000", "mV", 3.0),
        ("pressure", "101.3", "kPa", 1013.0),
        ("humidity", "55", "%", 55.0),
        ("power", "5", "BTU/h", None),
        ("temperature", "unavailable", "°C", None),
        ("temperature", "nan", "°C", None),
        ("temperature", "warm", "°C", None),
    ],
)
def test_value_units(family, state, unit, expected):
    reading = Reading(PLUG, family, family, 1)
    assert value_of(reading, {"state": state, "attributes": {"unit_of_measurement": unit}}) == expected


def test_payload_puts_each_load_next_to_its_switch():
    p1, p2 = Reading(PLUG, "power_1", "power", 1), Reading(PLUG, "power_2", "power", 2)
    assert payload({p1: 5.0, p2: 0.0}, {1: True, 2: False}) == {
        "power_1": 5.0,
        "state_1": "ON",
        "power_2": 0.0,
        "state_2": "OFF",
    }
    # An outlet whose switch isn't known says nothing; its neighbour still does.
    assert payload({p1: 0.0, p2: 3.0}, {1: None, 2: True}) == {"power_2": 3.0, "state_2": "ON"}


def test_payload_without_a_switch_of_its_own():
    total, volts = Reading(PLUG, "power", "power", 3), Reading(PLUG, "voltage", "voltage", 3)
    assert payload({total: 0.0, volts: 230.0}, {1: False, 2: True}) == {"power": 0.0, "state": "ON", "voltage": 230.0}
    assert payload({total: 0.0}, {1: False, 2: False}) == {"power": 0.0, "state": "OFF"}
    assert payload({total: 0.0}, {1: False, 2: None}) == {}
    assert payload({total: 0.0, volts: None}, {}) == {"power": 0.0}


# ------------------------------------------------------------------ the source and the checks


class Home:
    """A ZHA network fed poll by poll, with the entities Home Assistant would show."""

    def __init__(self, tracker, clock, devices, entities):
        self.tracker, self.clock, self.devices = tracker, clock, devices
        self.source = ZhaSource(tracker, lambda: None, threading.Event())
        self.registry, self.states = [e for e, _ in entities], [s for _, s in entities]
        self.source.set_reading_entities(devices, self.registry, self.states)
        self.source.apply_devices(devices)

    def heard(self, *addresses, minutes: float = 30):
        """Time passes, ZHA hears these devices (all by default), and the app polls."""
        self.clock.advance(minutes=minutes)
        now = self.source_time()
        for one in self.devices:
            if not addresses or one["ieee"] in addresses:
                one["last_seen"] = now
        self.source.apply_devices(self.devices)

    def source_time(self) -> str:
        return datetime.fromtimestamp(tracker_intake.time.time(), timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")

    def change(self, entity_id, old, new):
        state = next(s for s in self.states if s["entity_id"] == entity_id)
        when = self.source_time() + "+00:00"
        before, after = {**state, "state": old}, {**state, "state": new, "last_reported": when}
        self.source._event(
            {
                "variables": {
                    "trigger": {"platform": "state", "entity_id": entity_id, "from_state": before, "to_state": after}
                }
            }
        )

    def record(self, ieee):
        return self.tracker.data["devices"][ieee]

    def kinds(self, ieee):
        issues, _ = self.tracker.evaluate_health()
        return {i["kind"]: i for i in issues if i.get("ieee") == ieee}


@pytest.fixture
def climate(make_tracker, clock):
    return Home(
        make_tracker(["zha"]),
        clock,
        [device(CLIMATE_ADDRESS, "Sim Climate")],
        [
            entity("sensor.t", f"{CLIMATE_ADDRESS}-1-1026", "20.5", "temperature"),
            entity("sensor.h", f"{CLIMATE_ADDRESS}-1-1029", "50", "humidity"),
        ],
    )


def test_what_home_assistant_shows_at_the_start_is_no_report(climate):
    assert climate.record(CLIMATE).get("readings") == {}
    climate.heard()
    assert climate.record(CLIMATE)["readings"]["temperature"]["value"] == 20.5


def test_a_flat_reading_is_flagged_while_the_device_is_heard(climate):
    for _ in range(60):
        climate.heard()
        now = climate.record(CLIMATE)["readings"]["humidity"]["value"]
        climate.change("sensor.h", str(now), str(50 + (now + 1) % 5))
    issue = climate.kinds(CLIMATE)["frozen"]
    assert issue["params"]["reading"] == "temperature" and issue["msg"] == "frozen_ha"
    assert "Home Assistant page" in issue["detail"]


def test_a_silent_device_is_not_flagged_as_frozen(climate):
    climate.heard()
    for _ in range(100):
        climate.clock.advance(minutes=30)
        climate.source.apply_devices(climate.devices)  # polled, but ZHA heard nothing new
    assert climate.record(CLIMATE)["readings"]["temperature"]["reports"] == 0
    assert "frozen" not in climate.kinds(CLIMATE)


def test_readings_are_no_messages(climate):
    climate.heard()
    metrics = climate.tracker.metrics.series[CLIMATE]
    before, seen = [list(m) for m in metrics["msg"]], climate.record(CLIMATE)["last_seen"]
    for step in range(20):
        climate.change("sensor.t", str(20 + step), str(21 + step))
    assert climate.record(CLIMATE)["readings"]["temperature"]["value"] == 40.0
    assert metrics["msg"] == before
    assert climate.record(CLIMATE)["last_seen"] == seen


def test_back_from_unavailable_is_not_a_report(climate):
    climate.heard()
    changed = climate.record(CLIMATE)["readings"]["temperature"]["changed_at"]
    climate.clock.advance(minutes=5)
    climate.change("sensor.t", "20.5", "unavailable")
    climate.change("sensor.t", "unavailable", "20.5")
    reading = climate.record(CLIMATE)["readings"]["temperature"]
    assert (reading["changed_at"], reading["reports"]) == (changed, 0)
    # Unavailable again: nothing is known, so hearing the device repeats no old value.
    climate.change("sensor.t", "20.5", "unavailable")
    climate.heard()
    assert climate.record(CLIMATE)["readings"]["temperature"]["reports"] == 0


def test_a_short_spike_is_an_impossible_reading(climate):
    climate.heard()
    climate.change("sensor.t", "20.5", "327.67")
    climate.change("sensor.t", "327.67", "20.5")
    issue = climate.kinds(CLIMATE)["impossible_reading"]
    assert issue["params"]["value"] == 327.67 and issue["params"]["n"] == 1


def test_a_disabled_sensors_reading_goes_away(climate):
    climate.heard()
    climate.source.set_reading_entities(climate.devices, climate.registry[1:], climate.states[1:])
    climate.heard()
    assert set(climate.record(CLIMATE)["readings"]) == {"humidity"}


def _plug_home(make_tracker, clock):
    a = PLUG_ADDRESS
    return Home(
        make_tracker(["zha"]),
        clock,
        [device(a, "Sim Plug")],
        [
            entity("switch.plug", f"{a}-1-6", "on"),
            entity("sensor.p", f"{a}-1-2820", "10", "power"),
        ],
    )


def test_a_stuck_meter(make_tracker, clock):
    home = _plug_home(make_tracker, clock)
    power = 10
    for step in range(60):
        home.heard()
        home.change("sensor.p", str(power), str(10 + (step + 1) % 7))
        power = 10 + (step + 1) % 7
    home.change("sensor.p", str(power), "0")
    assert "stuck_measurement" not in home.kinds(PLUG)
    for _ in range(6 * 48):
        home.heard()
    issue = home.kinds(PLUG)["stuck_measurement"]
    assert issue["msg"] == "stuck_measurement_on_ha" and issue["params"]["readings"] == ["power"]
    assert "Zigbee2MQTT" not in issue["detail"]


def test_an_outlet_that_is_off_is_not_stuck(make_tracker, clock):
    home = _plug_home(make_tracker, clock)
    power = 10
    for step in range(60):
        home.heard()
        home.change("sensor.p", str(power), str(10 + (step + 1) % 7))
        power = 10 + (step + 1) % 7
    home.change("switch.plug", "on", "off")
    home.change("sensor.p", str(power), "0")
    for _ in range(6 * 48):
        home.heard()
    assert "stuck_measurement" not in home.kinds(PLUG)


def test_two_sensors_that_disagree_offer_no_calibration(make_tracker, clock):
    a, b = PLUG_ADDRESS, CLIMATE_ADDRESS
    home = Home(
        make_tracker(["zha"]),
        clock,
        [device(a, "Sim One"), device(b, "Sim Two")],
        [
            entity("sensor.one", f"{a}-1-1026", "71.6", "temperature", "°F"),
            entity("sensor.two", f"{b}-1-1026", "20", "temperature"),
        ],
    )
    for ieee in (PLUG, CLIMATE):
        home.record(ieee)["area"] = "Sim Lounge"
    for _ in range(8 * 24):
        home.heard(minutes=60)
    issue = home.kinds(PLUG)["sensor_disagree"]
    assert issue["params"]["gap"] == 2.0
    assert issue["params"]["calibrate"] is None and issue["params"]["option"] is None
    assert home.tracker.calibrate_disagree(issue["key"])["ok"] is False


def test_readings_start_afresh_on_another_stack(make_tracker):
    tracker = make_tracker(["zigbee2mqtt", "zha"])
    send(tracker, "bridge/devices", [z2m_device(SENSOR, "Kitchen sensor")])
    send(tracker, "Kitchen sensor", {"temperature": 21.0})
    assert tracker.data["devices"][SENSOR]["readings"]
    tracker.apply_device_list("zha", [{"ieee_address": SENSOR, "friendly_name": "Kitchen", "type": "EndDevice"}])
    assert tracker.data["devices"][SENSOR]["instance"] == "zha"
    assert not tracker.data["devices"][SENSOR]["readings"]
    assert "odd_readings" not in tracker.data["devices"][SENSOR]


def test_the_source_watches_readings_and_switches_only(make_tracker):
    stop, sent, queue = threading.Event(), [], []
    a = PLUG_ADDRESS
    pairs = [
        entity("switch.plug", f"{a}-1-6", "on"),
        entity("sensor.p", f"{a}-1-2820", "10", "power"),
        entity("sensor.elsewhere", "x", "1", "power", platform="mqtt"),
    ]
    answers = {
        "zha/devices": [device(a, "Sim Plug")],
        "config/entity_registry/list": [e for e, _ in pairs],
        "get_states": [s for _, s in pairs],
        "get_config": {"time_zone": "UTC"},
    }

    class Socket:
        def settimeout(self, _):
            pass

        def close(self):
            pass

        def send(self, text):
            message = json.loads(text)
            sent.append(message)
            queue.append({"id": message["id"], "success": True, "result": answers.get(message["type"])})

        def recv(self):
            if not queue:
                stop.set()
                raise TimeoutError
            return json.dumps(queue.pop(0))

    ZhaSource(make_tracker(["zha"]), Socket, stop).run()
    triggers = [m["trigger"]["entity_id"] for m in sent if m["type"] == "subscribe_trigger"]
    assert triggers == [["sensor.p", "switch.plug"]]


# ------------------------------------------------------------------ the checks each source can fire


def test_only_zha_gained_the_reading_checks():
    kinds = {"frozen", "stuck_measurement", "impossible_reading", "sensor_disagree"}
    assert {c[0] for c in zha_checks([(k, "", "", False) for k in (*kinds, "chatty")])} == kinds
    for name in ("matter", "wifi", "zwave", "bluetooth"):
        assert kinds <= sources.REGISTRY[name].unused_checks
    assert "chatty" in sources.ZHA_UNUSED_CHECKS and "update" not in sources.ZHA_UNUSED_CHECKS
