"""The Z-Wave source: Home Assistant's Z-Wave JS nodes fed to the tracker (invented data).

The shapes are the ones Home Assistant's zwave_js integration gives: device identifiers
("zwave_js", "<home id>-<node id>"), entity unique ids "<home id>.<node id>.<what>", the
`zwave_js/network_status` answer and the first event of `zwave_js/subscribe_node_statistics`."""

from __future__ import annotations

import json
import threading
from datetime import datetime, timezone

import health
import pytest
import sources
import zwave
from conftest import START

HOME = 3735928559  # invented home id (0xdeadbeef)
ENTRY = "simzwaveentry"


def iso(seconds_ago: float) -> str:
    return datetime.fromtimestamp(START - seconds_ago, tz=timezone.utc).isoformat(timespec="seconds")


def dev(node: int, name: str, **extra) -> dict:
    return {
        "id": f"dev{node}",
        "name": name,
        "manufacturer": "Sim",
        "model": "SIM-ZW",
        "sw_version": "1.2",
        "config_entries": [ENTRY],
        "identifiers": [["zwave_js", f"{HOME}-{node}"], ["zwave_js", f"{HOME}-{node}-134:3:100"]],
        **extra,
    }


def ent(node: int, entity_id: str, what: str, **extra) -> dict:
    return {
        "entity_id": entity_id,
        "device_id": f"dev{node}",
        "platform": "zwave_js",
        "unique_id": f"{HOME}.{node}.{what}",
        "disabled_by": None,
        **extra,
    }


def st(entity_id: str, value: str, ago: float = 60, **attrs) -> dict:
    return {"entity_id": entity_id, "state": value, "last_reported": iso(ago), "attributes": attrs}


@pytest.fixture
def ha():
    registry = [
        dev(1, "Sim Z-Stick"),
        dev(4, "Sim Hall Dimmer"),
        dev(12, "Sim Front Door Lock"),
        dev(18, "Sim Loft Thermostat"),
        dev(21, "Sim Porch Sensor"),
        # An endpoint's child device and another integration's device are not nodes.
        {
            "id": "child",
            "name": "Sim Dimmer Endpoint 2",
            "config_entries": [ENTRY],
            "identifiers": [["zwave_js", f"{HOME}-4-2"]],
        },
        {"id": "other", "name": "Sim Plug", "config_entries": ["esp"], "identifiers": [["esphome", "aa"]]},
        dev(30, "Sim Disabled", disabled_by="user"),
    ]
    entities = [
        ent(1, "sensor.sim_z_stick_status", "controller_status"),
        ent(4, "sensor.sim_hall_dimmer_node_status", "node_status"),
        ent(4, "light.sim_hall_dimmer", "4-38-0-currentValue"),
        ent(4, "update.sim_hall_dimmer_firmware", "firmware_update"),
        ent(12, "sensor.sim_front_door_lock_node_status", "node_status"),
        ent(12, "lock.sim_front_door_lock", "12-98-0-currentMode"),
        ent(12, "sensor.sim_front_door_lock_battery", "12-128-0-level"),
        ent(12, "sensor.sim_front_door_lock_last_seen", "statistics_last_seen"),
        ent(12, "sensor.sim_front_door_lock_rssi", "statistics_rssi"),
        ent(12, "sensor.sim_front_door_lock_rtt", "statistics_rtt"),
        ent(12, "sensor.sim_front_door_lock_tx", "statistics_commands_tx"),
        ent(12, "sensor.sim_front_door_lock_dropped_tx", "statistics_commands_dropped_tx"),
        ent(12, "sensor.sim_front_door_lock_dropped_rx", "statistics_commands_dropped_rx"),
        ent(18, "sensor.sim_loft_thermostat_node_status", "node_status"),
        ent(18, "climate.sim_loft_thermostat", "18-67-0-setpoint"),
        ent(18, "sensor.sim_loft_thermostat_battery", "18-128-0-level"),
        ent(21, "sensor.sim_porch_sensor_node_status", "node_status"),
        ent(21, "binary_sensor.sim_porch_sensor_motion", "21-48-0-motion"),
        ent(21, "sensor.sim_porch_sensor_battery", "21-128-0-level"),
    ]
    states = [
        st("sensor.sim_hall_dimmer_node_status", "alive", 5000),
        st("light.sim_hall_dimmer", "on", 120),
        st("update.sim_hall_dimmer_firmware", "on", 9000),
        st("sensor.sim_front_door_lock_node_status", "awake", 30),
        st("lock.sim_front_door_lock", "locked", 30),
        st("sensor.sim_front_door_lock_battery", "71", 4000, device_class="battery", unit_of_measurement="%"),
        st("sensor.sim_front_door_lock_last_seen", iso(600), 600, device_class="timestamp"),
        st("sensor.sim_front_door_lock_rssi", "-77", 600, device_class="signal_strength", unit_of_measurement="dBm"),
        st("sensor.sim_front_door_lock_rtt", "312", 600),
        st("sensor.sim_front_door_lock_tx", "166", 600),
        st("sensor.sim_front_door_lock_dropped_tx", "1", 600),
        st("sensor.sim_front_door_lock_dropped_rx", "9", 600),
        st("sensor.sim_loft_thermostat_node_status", "dead", 7200),
        # Z-Wave JS keeps a dead node's entities available with their last value.
        st("climate.sim_loft_thermostat", "heat", 90000),
        st("sensor.sim_loft_thermostat_battery", "12", 90000, device_class="battery", unit_of_measurement="%"),
        st("sensor.sim_porch_sensor_node_status", "asleep", 14000),
        st("binary_sensor.sim_porch_sensor_motion", "off", 14000),
        st("sensor.sim_porch_sensor_battery", "88", 14000, device_class="battery", unit_of_measurement="%"),
    ]
    network = {
        "client": {"state": "connected"},
        "controller": {
            "home_id": HOME,
            "own_node_id": 1,
            "nodes": [
                {"node_id": 1, "status": 4, "is_controller_node": True, "ready": True},
                {"node_id": 4, "status": 4, "is_controller_node": False, "ready": True},
                {"node_id": 12, "status": 2, "is_controller_node": False, "ready": True},
                {"node_id": 18, "status": 3, "is_controller_node": False, "ready": True},
                {"node_id": 21, "status": 1, "is_controller_node": False, "ready": True},
            ],
        },
    }
    entries = [{"entry_id": ENTRY, "domain": "zwave_js", "state": "loaded"}]
    return {"entries": entries, "registry": registry, "entities": entities, "states": states, "network": network}


def stats_event(**over) -> dict:
    return {
        "event": "statistics updated",
        "source": "node",
        "node_id": 12,
        "commands_tx": 180,
        "commands_rx": 400,
        "commands_dropped_tx": 20,
        "commands_dropped_rx": 0,
        "timeout_response": 0,
        "rtt": 312,
        "rssi": -77,
        "lwr": {
            "protocol_data_rate": 3,
            "repeaters": ["dev4"],
            "rssi": -77,
            "repeater_rssi": [-70],
            "route_failed_between": None,
        },
        "nlwr": None,
        **over,
    }


KEY = {n: f"0xff5adeadbeef{n:04x}" for n in (4, 12, 18, 21)}


@pytest.fixture
def make_source(make_tracker):
    def factory():
        tracker = make_tracker(["zwave"])
        return zwave.ZwaveSource(tracker, lambda: None, threading.Event()), tracker

    return factory


def poll(source, ha, networks=True, stats=None):
    """One read without a socket: the pure steps of ZwaveSource.poll."""
    devices = zwave.zwave_devices(ha["registry"], zwave.loaded_entries(ha["entries"]))
    nets = [ha["network"]] if networks else []
    nodes, controller = zwave.split_controller(devices, ha["entities"], nets)
    readings = zwave.node_readings(nodes, ha["entities"], ha["states"])
    zwave.merge(nodes, readings, zwave.node_statuses(nets), stats or {})
    source.apply(nodes, readings, set(), controller)
    return nodes


# ---------------------------------------------------------------- devices and keys
def test_only_nodes_of_the_zwave_entries_are_picked(ha):
    devices = zwave.zwave_devices(ha["registry"], zwave.loaded_entries(ha["entries"]))
    assert [d["name"] for d in devices] == [
        "Sim Z-Stick",
        "Sim Hall Dimmer",
        "Sim Front Door Lock",
        "Sim Loft Thermostat",
        "Sim Porch Sensor",
    ]


def test_entry_not_loaded_is_not_read(ha):
    ha["entries"][0]["state"] = "setup_retry"
    assert zwave.loaded_entries(ha["entries"]) == set()


def test_key_is_prefix_home_id_and_node_id():
    assert zwave.device_key(dev(12, "x")) == "0xff5adeadbeef000c"
    assert len(zwave.device_key(dev(12, "x"))) == 18
    assert zwave.device_key({"identifiers": [["zwave_js", f"{HOME}-4-2"]]}) is None
    assert zwave.device_key({"identifiers": [["zwave_js", f"{HOME}-4-134:3:100"]]}) is None
    assert zwave.device_key({"identifiers": [["mqtt", "1-2"]]}) is None


def test_controller_is_not_a_tracked_device(make_source, ha):
    source, tracker = make_source()
    poll(source, ha)
    assert set(tracker.data["devices"]) == set(KEY.values())
    assert tracker.zwave_info["controller"] == "Sim Z-Stick"


def test_controller_found_by_its_status_sensor_without_network_status(make_source, ha):
    source, tracker = make_source()
    poll(source, ha, networks=False)
    assert set(tracker.data["devices"]) == set(KEY.values())


# ---------------------------------------------------------------- status
def test_asleep_is_online_and_dead_is_offline(make_source, ha):
    source, tracker = make_source()
    poll(source, ha)
    devices = tracker.data["devices"]
    assert devices[KEY[21]]["zwave"]["status"] == "asleep" and devices[KEY[21]]["availability"] == "online"
    assert devices[KEY[12]]["zwave"]["status"] == "awake" and devices[KEY[12]]["availability"] == "online"
    assert devices[KEY[4]]["zwave"]["status"] == "alive" and devices[KEY[4]]["availability"] == "online"
    assert devices[KEY[18]]["zwave"]["status"] == "dead" and devices[KEY[18]]["availability"] == "offline"


def test_asleep_node_never_raises_offline_however_long(make_source, ha, clock):
    source, tracker = make_source()
    poll(source, ha)
    clock.advance(3 * 86400)
    poll(source, ha)
    issues, _ = tracker.evaluate_health()
    kinds = {(i["kind"], i["ieee"]) for i in issues}
    assert ("offline", KEY[21]) not in kinds and ("silent", KEY[21]) not in kinds
    assert ("offline", KEY[18]) in kinds


def test_status_from_the_sensor_when_network_status_is_refused(make_source, ha):
    source, tracker = make_source()
    poll(source, ha, networks=False)
    assert tracker.data["devices"][KEY[18]]["availability"] == "offline"
    assert tracker.data["devices"][KEY[21]]["availability"] == "online"


def test_unknown_status_says_nothing(make_source, ha):
    ha["network"]["controller"]["nodes"][1]["status"] = 0
    source, tracker = make_source()
    poll(source, ha)
    assert tracker.data["devices"][KEY[4]]["availability"] is None


def test_status_numbers_are_zwave_js_node_status():
    assert zwave.STATUS_NAMES == {0: "unknown", 1: "asleep", 2: "awake", 3: "dead", 4: "alive"}


# ---------------------------------------------------------------- readings
def test_last_seen_sensor_wins_over_entity_reports(ha):
    nodes = [d for d in ha["registry"] if d["id"] in ("dev12", "dev4")]
    readings = zwave.node_readings(nodes, ha["entities"], ha["states"])
    assert readings["dev12"]["last_seen"] == START - 600
    assert readings["dev12"]["last_reported"] == START - 30
    assert readings["dev4"]["last_seen"] is None
    # The status sensor and the update entity are not reports of the node.
    assert readings["dev4"]["last_reported"] == START - 120


def test_battery_update_and_statistics_sensors(ha):
    nodes = [d for d in ha["registry"] if d["id"] in ("dev12", "dev4")]
    readings = zwave.node_readings(nodes, ha["entities"], ha["states"])
    assert readings["dev12"]["battery"] == 71
    assert readings["dev4"]["update"] is True and readings["dev12"]["update"] is None
    lock = readings["dev12"]
    assert (lock["rssi"], lock["rtt"], lock["commands_tx"], lock["commands_dropped_tx"]) == (-77, 312, 166, 1)


def test_disabled_statistics_sensors_give_nothing(ha):
    for entity in ha["entities"]:
        if ".statistics_" in entity["unique_id"]:
            entity["disabled_by"] = "integration"
    readings = zwave.node_readings([ha["registry"][2]], ha["entities"], ha["states"])
    assert readings["dev12"]["rssi"] is None and readings["dev12"]["last_seen"] is None


def test_tracker_gets_battery_update_and_last_seen(make_source, ha):
    source, tracker = make_source()
    poll(source, ha)
    devices = tracker.data["devices"]
    assert devices[KEY[12]]["last_seen"] == iso(600)
    assert devices[KEY[12]]["battery"] == 71
    assert devices[KEY[4]]["update_available"] is True
    assert devices[KEY[12]]["power_source"] == "Battery" and devices[KEY[4]]["power_source"] is None


# ---------------------------------------------------------------- statistics
def test_statistics_event_is_parsed_with_route_names():
    parsed = zwave.parse_statistics(stats_event(), {"dev4": "Sim Hall Dimmer"})
    assert parsed == {
        "rssi": -77,
        "rtt": 312,
        "commands_tx": 180,
        "commands_dropped_tx": 20,
        "route": ["Sim Hall Dimmer"],
    }


def test_statistics_direct_route_no_route_and_rssi_errors():
    direct = zwave.parse_statistics(stats_event(lwr={"repeaters": [], "rssi": -62}, rssi=None), {})
    assert direct["route"] == [] and direct["rssi"] == -62
    none = zwave.parse_statistics(stats_event(lwr=None, rssi=127, rtt=None), {})
    assert none["route"] is None and none["rssi"] is None and none["rtt"] is None
    assert zwave.parse_statistics(None, {}) == {}


def test_statistics_reach_the_record(make_source, ha):
    source, tracker = make_source()
    stats = {"dev12": zwave.parse_statistics(stats_event(), {"dev4": "Sim Hall Dimmer"})}
    poll(source, ha, stats=stats)
    record = tracker.data["devices"][KEY[12]]
    assert record["rssi"] == -77
    assert record["zwave"] == {
        "node_id": 12,
        "home_id": HOME,
        "status": "awake",
        "rtt": 312,
        "commands_tx": 180,
        "commands_dropped_tx": 20,
        "dropped_pct": 10.0,
        "route": ["Sim Hall Dimmer"],
    }
    state = json.loads(tracker.snapshot_json())
    device = next(d for d in state["devices"] if d["ieee"] == KEY[12])
    assert device["protocol"] == "zwave" and device["zwave"]["route"] == ["Sim Hall Dimmer"]
    assert device["rssi_summary"]["today"] == -77.0
    assert state["zwave"] == {"controller": "Sim Z-Stick", "statistics": True}
    assert "zwave" in state["protocols"]


class FakeSocket:
    """Answers the way Home Assistant does: a result per command, and for a statistics subscription
    the result then one event."""

    def __init__(self, ha, refuse=()) -> None:
        self.ha, self.refuse, self.queue, self.sent = ha, set(refuse), [], []

    def send(self, text: str) -> None:
        msg = json.loads(text)
        self.sent.append(msg)
        kind, mid = msg["type"], msg["id"]
        if kind in self.refuse:
            self.queue.append(
                {
                    "id": mid,
                    "type": "result",
                    "success": False,
                    "error": {"code": "unauthorized", "message": "Unauthorized"},
                }
            )
            return
        result = None
        if kind == "config_entries/get":
            result = self.ha["entries"]
        elif kind == "config/device_registry/list":
            result = self.ha["registry"]
        elif kind == "config/entity_registry/list":
            result = self.ha["entities"]
        elif kind == "get_states":
            result = self.ha["states"]
        elif kind == "zwave_js/network_status":
            assert msg["entry_id"] == ENTRY
            result = self.ha["network"]
        elif kind == "render_template":
            self.queue.append({"id": mid, "type": "result", "success": False, "error": {"message": "no"}})
            return
        self.queue.append({"id": mid, "type": "result", "success": True, "result": result})
        if kind == "zwave_js/subscribe_node_statistics":
            node = int(msg["device_id"][3:])
            self.queue.append({"id": mid, "type": "event", "event": stats_event(node_id=node)})

    def recv(self) -> str:
        return json.dumps(self.queue.pop(0))


def test_poll_reads_status_and_one_statistics_snapshot_per_node(make_source, ha):
    source, tracker = make_source()
    ws = FakeSocket(ha)
    assert source.poll(ws) == 4
    subs = [m for m in ws.sent if m["type"] == "zwave_js/subscribe_node_statistics"]
    unsubs = [m for m in ws.sent if m["type"] == "unsubscribe_events"]
    assert sorted(m["device_id"] for m in subs) == ["dev12", "dev18", "dev21", "dev4"]
    assert sorted(m["subscription"] for m in unsubs) == sorted(m["id"] for m in subs)
    assert tracker.data["devices"][KEY[21]]["zwave"]["dropped_pct"] == 10.0
    assert tracker.data["devices"][KEY[18]]["availability"] == "offline"
    # The next poll is inside STATS_SECONDS: no new subscriptions.
    source.poll(ws)
    assert len([m for m in ws.sent if m["type"] == "zwave_js/subscribe_node_statistics"]) == 4


def test_poll_falls_back_to_sensors_when_commands_are_refused(make_source, ha):
    source, tracker = make_source()
    ws = FakeSocket(ha, refuse={"zwave_js/network_status", "zwave_js/subscribe_node_statistics"})
    assert source.poll(ws) == 4
    assert source.network_supported is False and source.stats_supported is False
    record = tracker.data["devices"][KEY[12]]
    assert record["zwave"]["status"] == "awake" and record["zwave"]["commands_tx"] == 166
    assert record["zwave"]["route"] is None and record["rssi"] == -77
    assert tracker.zwave_info["statistics"] is False
    source.poll(ws)
    assert len([m for m in ws.sent if m["type"].startswith("zwave_js/")]) == 2


def test_poll_without_a_loaded_entry_is_unavailable(make_source, ha):
    source, _ = make_source()
    ha["entries"][0]["state"] = "setup_retry"
    with pytest.raises(zwave.ZwaveUnavailable):
        source.poll(FakeSocket(ha))


def test_failed_read_marks_the_network_offline(make_source, ha):
    source, tracker = make_source()
    poll(source, ha)
    source.apply(None, {}, set())
    assert tracker.data["bridges"]["zwave"]["state"] == "offline"
    assert tracker.data["devices"][KEY[4]]["status"] == "active"


# ---------------------------------------------------------------- dropped commands
def test_dropped_percent_needs_a_minimum_sample():
    assert zwave.dropped_percent(0, 1) is None  # one miss is not 100 %
    assert zwave.dropped_percent(18, 1) is None
    assert zwave.dropped_percent(19, 1) == 5.0
    assert zwave.dropped_percent(180, 20) == 10.0
    assert zwave.dropped_percent(500, 0) == 0.0
    assert zwave.dropped_percent(None, 3) is None and zwave.dropped_percent("x", 3) is None


def record(**detail) -> dict:
    return {
        "ieee": KEY[12],
        "instance": "zwave",
        "type": "EndDevice",
        "status": "active",
        "availability": "online",
        "availability_since": iso(86400),
        "last_seen": iso(60),
        "interview_state": "SUCCESSFUL",
        "readings": {},
        "battery": None,
        "update": None,
        "lost_bindings": [],
        "muted": {},
        "zwave": {"status": "alive", "commands_tx": 180, "commands_dropped_tx": 20, **detail},
    }


def kinds(rec, summary=None, options=None):
    return {i["kind"]: i for i in health.device_issues(rec, summary or {}, options or {}, START, [])}


def test_dropped_commands_issue_at_five_percent():
    issue = kinds(record())["zwave_dropped"]
    assert issue["severity"] == "warning" and issue["msg"] == "zwave_dropped"
    assert issue["params"] == {"pct": 10, "dropped": 20, "total": 200}
    assert "zwave_dropped" not in kinds(record(commands_tx=196, commands_dropped_tx=4))
    assert "zwave_dropped" not in kinds(record(commands_tx=2, commands_dropped_tx=2))


def test_dropped_threshold_option_and_dead_node():
    assert "zwave_dropped" not in kinds(record(), options={"zwave_dropped_percent": 15})
    assert "zwave_dropped" in kinds(
        record(commands_tx=196, commands_dropped_tx=4), options={"zwave_dropped_percent": 2}
    )
    assert "zwave_dropped" not in kinds(record(status="dead"))


def test_weak_signal_below_minus_85():
    summary = {"rssi": {"avg_24h": -91, "avg_week": None, "today": -91, "hourly": []}}
    issue = kinds(record(commands_dropped_tx=0), summary)["weak_signal"]
    assert issue["msg"] == "weak_signal_zwave" and issue["params"] == {"dbm": -91}
    ok = {"rssi": {"avg_24h": -80, "avg_week": None, "today": -80, "hourly": []}}
    assert "weak_signal" not in kinds(record(commands_dropped_tx=0), ok)


def test_firmware_update_is_raised_from_the_update_entity(make_source, ha):
    source, tracker = make_source()
    poll(source, ha)
    issues, _ = tracker.evaluate_health()
    found = [i for i in issues if i["kind"] == "update"]
    assert [(i["ieee"], i["msg"], i["severity"]) for i in found] == [(KEY[4], "update_zwave", "info")]


def test_zigbee_device_never_gets_the_zwave_check():
    rec = record()
    rec["instance"] = "zigbee2mqtt"
    assert "zwave_dropped" not in kinds(rec)


# ---------------------------------------------------------------- registry
def test_zwave_in_the_registry():
    source = sources.REGISTRY["zwave"]
    assert (source.label, source.protocol, source.via_ha) == ("Z-Wave", "zwave", True)
    assert "zwave" in sources.HA_INSTANCES
    assert {"update", "zwave_dropped", "joined", "left"}.isdisjoint(source.unused_checks)
    assert {"reboots", "silent", "binding_lost", "interview_failed"} <= source.unused_checks


def test_dropped_check_unused_for_every_other_source():
    for key, source in sources.REGISTRY.items():
        assert ("zwave_dropped" in source.unused_checks) == (key != "zwave")
    checks = [c[0] for c in sources.usable_checks(health.CHECKS, {"z2m", "zha", "matter", "wifi"})]
    assert "zwave_dropped" not in checks
    assert "zwave_dropped" in [c[0] for c in sources.usable_checks(health.CHECKS, {"zwave"})]
    assert health.KIND_LABELS["zwave_dropped"] == "Dropping commands"


def test_ha_device_lookup_knows_zwave_identifiers():
    import ha

    assert ha.identifier_ieee(["zwave_js", f"{HOME}-12"]) == KEY[12]
    assert ha.identifier_ieee(["zwave_js", f"{HOME}-12-134:3:100"]) is None
