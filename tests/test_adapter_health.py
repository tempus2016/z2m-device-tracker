"""The network adapter: finding it, its restarts and updates, why a network dropped (adapter_info.py)
and the three checks (tracker_adapter.py). Invented registries only."""

import json

import adapter_info as ai
import pytest
from conftest import send
from health import ALERT_KINDS, CHECKS, DEFAULT_NOTIFY
from test_coordinator_temp import bridge_info
from tracker_base import _clean_bridges

HOUR, DAY = 3600, 86400
SLOTS = {
    "boot": ("sensor.sim_core_uptime", "aa:bb_core_uptime"),
    "socket": ("sensor.sim_zigbee_uptime", "aa:bb_socket_uptime"),
    "mode": ("sensor.sim_connection_mode", "aa:bb_device_mode"),
    "channel": ("sensor.sim_firmware_channel", "aa:bb_firmware_channel"),
    "ethernet": ("binary_sensor.sim_ethernet", "aa:bb_ethernet"),
    "firmware": ("update.sim_core_firmware", "aa:bb-core_update"),
    "temp": ("sensor.sim_core_chip_temp", "aa:bb_core_temperature"),
    "radio_temp": ("sensor.sim_zigbee_chip_temp", "aa:bb_zigbee_temperature"),
}


def registry(host="192.0.2.10", off=(), device_id="dev1"):
    devices = [{"id": device_id, "name": "Sim adapter", "model": "SLZB-06", "configuration_url": f"http://{host}"}]
    entities = [
        {
            "platform": "smlight",
            "device_id": device_id,
            "entity_id": entity_id,
            "unique_id": unique_id,
            "disabled_by": "integration" if slot in off else None,
        }
        for slot, (entity_id, unique_id) in SLOTS.items()
    ]
    return devices, entities


class Home:
    """A tracker with one network and its adapter, read like the 5-minute job does."""

    def __init__(self, tracker, clock, **kwargs):
        self.tracker, self.clock = tracker, clock
        clock.now = float(int(clock.now))
        self.boot = self.socket = clock.now - 9 * DAY
        self.ethernet, self.mode, self.channel = "on", "eth", "release"
        self.installed = self.latest = "v3.5.0"
        self.up = True
        self.stamp = None
        send(tracker, "bridge/info", bridge_info("tcp://192.0.2.10:6638"))
        send(tracker, "bridge/state", "online")
        tracker.adapter_candidates = ai.candidates(*registry(**kwargs))
        self.read()

    def states(self):
        now = ai.iso(self.clock.now if self.stamp is None else self.stamp)
        values = {
            "temp": "45.6",
            "radio_temp": "43.0",
            "boot": ai.iso(self.boot),
            "socket": ai.iso(self.socket),
            "mode": self.mode,
            "channel": self.channel,
            "ethernet": self.ethernet,
            "firmware": "on" if self.latest != self.installed else "off",
        }
        out = {SLOTS[s][0]: {"state": v if self.up else "unavailable", "last_reported": now} for s, v in values.items()}
        out[SLOTS["firmware"][0]]["attributes"] = {"installed_version": self.installed, "latest_version": self.latest}
        return out

    def read(self):
        self.tracker.record_adapters(self.tracker.adapters_wanted(), self.states())

    def drop(self, seconds=10, restart=False, socket=True):
        send(self.tracker, "bridge/state", "offline")
        if restart:
            self.boot = self.clock.now + 2
        if socket:
            self.socket = self.clock.now + seconds - 2
        self.clock.advance(seconds=seconds)
        send(self.tracker, "bridge/state", "online")

    def later(self, **kwargs):
        self.clock.advance(**kwargs)
        self.read()

    @property
    def bridge(self):
        return self.tracker.data["bridges"]["zigbee2mqtt"]

    @property
    def last(self):
        return self.bridge["outages"][-1]

    def kinds(self):
        return [e["kind"] for e in self.tracker.data["events"]]

    def issues(self):
        return [i for i in self.tracker.evaluate_health()[0] if i["kind"].startswith("adapter_")]


@pytest.fixture
def home(make_tracker, clock):
    return Home(make_tracker(), clock)


# --------------------------------------------------------------- finding and reading it


def test_finds_the_adapter_and_its_entities():
    (found,) = ai.candidates(*registry())
    assert found["entities"] == {slot: entity_id for slot, (entity_id, _) in SLOTS.items()}
    assert (found["host"], found["model"], found["uptime_off"]) == ("192.0.2.10", "SLZB-06", False)


@pytest.mark.parametrize("off", [("boot",), ("socket",), ("boot", "socket")])
def test_disabled_uptime_sensors_are_noted(off):
    (found,) = ai.candidates(*registry(off=off))
    assert found["uptime_off"] and not set(off) & set(found["entities"])


def test_other_integrations_are_left_alone():
    devices, entities = registry()
    for entity in entities:
        entity["platform"] = "esphome"
    assert ai.candidates(devices, entities) == []


@pytest.mark.parametrize(
    "mode, ethernet, link",
    [
        ("eth", "on", "eth"),
        ("eth", "off", "wifi"),
        ("wifi", "off", "wifi"),
        ("usb", "on", "usb"),
        ("eth", "unavailable", None),
    ],
)
def test_how_it_is_connected(home, mode, ethernet, link):
    home.mode, home.ethernet = mode, ethernet
    (found,) = ai.candidates(*registry())
    assert ai.reading(found, home.states(), home.clock.now)["link"] == link


def test_firmware_shown_without_v_and_with_what_is_waiting(home):
    home.latest = "v3.6.0"
    home.later(minutes=5)
    record = home.bridge["adapter"]
    assert (record["firmware"], record["latest"], record["dev"]) == ("3.5.0", "3.6.0", False)
    home.installed = home.latest = "v3.6.0.dev1"
    home.later(minutes=5)
    assert home.bridge["adapter"]["dev"] and home.bridge["adapter"]["latest"] is None
    json.dumps(home.bridge)


# --------------------------------------------------------------- why it dropped


def test_first_reading_is_no_restart(home):
    assert home.bridge["adapter"]["restarts"] == [] and "adapter restarted" not in home.kinds()


def test_wandering_start_time_is_no_restart(home):
    for wander in (5, -9, 17, 0):
        home.boot += wander
        home.later(minutes=5)
    assert home.bridge["adapter"]["restarts"] == []


def test_restart(home):
    home.clock.advance(hours=1)
    home.drop(restart=True)
    assert "cause" not in home.last  # not read yet
    home.later(minutes=4)
    assert home.last["cause"] == "restart"
    assert round(home.last["ran"] / HOUR) == 9 * 24 + 1
    event = next(e for e in home.tracker.data["events"] if e["kind"] == "adapter restarted")
    assert event["detail"] == "Was up 217 h" and event["time"] == ai.iso(home.boot)


def test_a_short_run_is_told_in_minutes(home):
    home.drop(restart=True)
    home.later(minutes=5)
    home.clock.advance(minutes=20)
    home.drop(restart=True)
    home.later(minutes=5)
    event = [e for e in home.tracker.data["events"] if e["kind"] == "adapter restarted"][-1]
    assert event["detail"].endswith(" min") and 20 <= int(event["detail"].split()[2]) <= 27


def test_restart_sits_in_the_history_where_it_happened(home):
    home.clock.advance(hours=1)
    home.drop(restart=True)
    home.later(minutes=4)
    times = [e["time"] for e in home.tracker.data["events"]]
    assert times == sorted(times)
    kinds = home.kinds()
    assert kinds.index("network offline") < kinds.index("adapter restarted") < kinds.index("network online")


def test_firmware_update_seen_with_the_restart(home):
    home.clock.advance(hours=1)
    home.drop(restart=True)
    home.installed = home.latest = "v3.5.1"
    home.later(minutes=4)
    assert (home.last["cause"], home.last["from"], home.last["to"]) == ("firmware", "3.5.0", "3.5.1")
    assert "adapter firmware updated" in home.kinds() and "adapter restarted" not in home.kinds()


def test_firmware_update_seen_hours_later(home):
    home.clock.advance(hours=1)
    home.drop(restart=True)
    home.later(minutes=4)
    assert home.last["cause"] == "restart"
    home.installed = home.latest = "v3.5.1"
    home.later(hours=20)
    assert home.last["cause"] == "firmware" and home.last["to"] == "3.5.1"


def test_lost_connection(home):
    home.clock.advance(hours=1)
    home.drop()
    home.later(minutes=4)
    assert home.last["cause"] == "connection"


def test_adapter_not_involved(home):
    home.clock.advance(hours=1)
    home.drop(socket=False)
    home.later(minutes=4)
    assert home.last["cause"] == "held"


def test_an_old_reading_written_again_is_put_right(home):
    home.clock.advance(hours=1)
    was = home.boot, home.socket
    home.drop(restart=True)
    now = home.boot, home.socket
    home.boot, home.socket = was  # Home Assistant repeats what it read before the drop
    home.later(minutes=1)
    assert home.last["cause"] == "held"
    home.boot, home.socket = now
    home.later(minutes=5)
    assert home.last["cause"] == "restart"


def test_home_assistant_does_not_say_when_it_read_the_adapter(home):
    """An unchanged value keeps its old time: two rounds after the drop the reading is newer for sure."""
    home.clock.advance(hours=1)
    home.stamp = home.clock.now
    home.drop(socket=False)
    home.later(minutes=5)
    home.later(minutes=5)
    assert "cause" not in home.last
    home.later(minutes=5)
    assert home.last["cause"] == "held"


def test_one_changed_reading_is_enough(home):
    home.clock.advance(hours=1)
    old = home.clock.now
    home.drop()
    home.clock.advance(minutes=4)
    states = home.states()
    for entity_id, state in states.items():
        if entity_id != SLOTS["temp"][0]:
            state["last_reported"] = ai.iso(old)
    home.tracker.record_adapters(home.tracker.adapters_wanted(), states)
    assert home.last["cause"] == "connection"


def test_a_settled_cause_stays_when_the_connection_is_made_again_later(home):
    home.clock.advance(hours=1)
    home.drop(socket=False)
    home.later(minutes=4)
    home.socket = home.clock.now + 2000
    home.later(hours=1)
    assert home.last["cause"] == "held"


def test_no_cause_without_a_reading_after_the_drop(home):
    home.clock.advance(hours=1)
    home.drop()
    home.up = False
    home.later(minutes=10)
    assert "cause" not in home.last
    home.up = True
    home.later(minutes=10)
    assert home.last["cause"] == "connection"


def test_a_restart_between_two_drops_explains_only_the_second(home):
    home.clock.advance(hours=1)
    home.drop()
    home.clock.advance(minutes=20)
    home.drop(restart=True)
    home.later(minutes=4)
    first, second = home.bridge["outages"][-2:]
    assert "cause" not in first and second["cause"] == "restart"


def test_each_restart_explains_one_drop_only(home):
    """Drops seconds apart: what caused the first is no reason for the ones after it."""
    home.clock.advance(hours=1)
    home.drop(restart=True)
    home.later(seconds=20)
    home.drop()
    home.later(seconds=20)
    home.drop(socket=False)
    home.later(seconds=20)
    home.drop(restart=True)
    home.later(seconds=20)
    assert [o["cause"] for o in home.bridge["outages"][-4:]] == ["restart", "connection", "held", "restart"]


def test_a_restart_just_before_a_drop_belongs_to_it(home):
    home.clock.advance(hours=1)
    home.drop()
    home.clock.advance(seconds=30)
    home.boot = home.clock.now
    home.clock.advance(seconds=20)
    home.drop()
    home.later(minutes=4)
    first, second = home.bridge["outages"][-2:]
    assert "cause" not in first and second["cause"] == "restart"


def test_an_update_in_the_next_drop_is_not_this_ones_cause(home):
    home.clock.advance(hours=1)
    home.drop()
    home.clock.advance(seconds=60)
    home.drop()
    send(home.tracker, "bridge/info", {**bridge_info("tcp://192.0.2.10:6638"), "version": "2.15.0"})
    home.later(minutes=4)
    assert [o["cause"] for o in home.bridge["outages"][-2:]] == ["connection", "z2m"]


def test_zigbee2mqtt_update(home):
    home.clock.advance(hours=1)
    home.drop()
    send(home.tracker, "bridge/info", {**bridge_info("tcp://192.0.2.10:6638"), "version": "2.15.0"})
    home.later(minutes=4)
    assert (home.last["cause"], home.last["from"], home.last["to"]) == ("z2m", "2.14.3", "2.15.0")


def test_no_cause_with_the_uptime_sensors_off(make_tracker, clock):
    home = Home(make_tracker(), clock, off=("boot", "socket"))
    home.clock.advance(hours=1)
    home.drop(restart=True)
    home.later(minutes=10)
    assert "cause" not in home.last and home.bridge["adapter"]["uptime_off"]


# --------------------------------------------------------------- the checks


def test_keeps_restarting(home):
    for n in range(3):
        home.clock.advance(hours=2)
        home.drop(restart=True)
        home.later(minutes=4)
        assert len(home.issues()) == (n == 2)
    (issue,) = home.issues()
    assert issue["kind"] == "adapter_restarts" and issue["params"] == {"n": 3}
    home.later(hours=22)
    assert home.issues() == []


def test_firmware_updates_are_not_counted(home):
    for n in range(3):
        home.clock.advance(hours=2)
        home.drop(restart=True)
        home.installed = home.latest = f"v3.6.{n}"
        home.later(minutes=4)
    assert home.issues() == []


def test_keeps_dropping(home):
    for n in range(5):
        home.clock.advance(hours=1)
        home.drop()
        home.later(minutes=4)
        assert len(home.issues()) == (n == 4)
    assert home.issues()[0]["kind"] == "adapter_dropping"
    home.tracker.options["disabled_checks"] = ["adapter_dropping"]
    assert home.issues() == []


def test_many_drops_between_two_readings_all_count(home):
    for _ in range(6):
        home.clock.advance(seconds=40)
        home.drop()
    home.later(minutes=4)
    assert [i["params"] for i in home.issues()] == [{"n": 6}]


def test_moved_to_wifi(home):
    home.later(days=2)
    home.ethernet = "off"
    home.later(minutes=5)
    assert home.issues() == []  # one reading could be a loose cable
    home.later(minutes=10)
    (issue,) = home.issues()
    assert issue["kind"] == "adapter_wifi" and issue["params"]["since"] == home.bridge["adapter"]["link"]["since"]
    home.ethernet = "on"
    home.later(minutes=5)
    assert home.issues() == []


def test_wifi_from_the_start_is_fine(make_tracker, clock):
    home = Home(make_tracker(), clock)
    home.bridge.pop("adapter")
    home.ethernet = "off"
    home.read()
    home.later(days=3)
    assert home.issues() == []


def test_ignored_and_listed_in_settings(home):
    home.later(days=2)
    home.ethernet = "off"
    home.later(minutes=5)
    home.later(minutes=10)
    home.tracker._health_changed() if hasattr(home.tracker, "_health_changed") else None
    (issue,) = home.tracker.issues = home.issues()
    assert home.tracker.dismiss_advice(issue["key"])
    assert home.issues() == []
    (hidden,) = home.tracker.hidden_adapters()
    assert hidden["kind"] == "adapter_wifi" and hidden["until"] is None and hidden["ieee"] == "network:zigbee2mqtt"


def test_checks_are_registered_and_quiet_by_default():
    kinds = {"adapter_restarts", "adapter_dropping", "adapter_wifi"}
    assert kinds <= {c[0] for c in CHECKS} and not kinds & set(DEFAULT_NOTIFY) and not kinds & ALERT_KINDS


# --------------------------------------------------------------- keeping it


def test_kept_until_home_assistant_has_been_read(home):
    home.tracker.adapter_candidates = None
    home.read()
    assert "adapter" in home.bridge
    home.tracker.adapter_candidates = []
    home.read()
    assert "adapter" not in home.bridge


def test_another_adapter_starts_over(home):
    home.boot += 5 * DAY
    home.tracker.adapter_candidates = ai.candidates(*registry(device_id="dev2"))
    home.installed = home.latest = "v1.0"
    home.later(minutes=5)
    assert home.bridge["adapter"]["restarts"] == [] and home.bridge["adapter"]["updates"] == []


def test_survives_a_backup(home):
    home.clock.advance(hours=1)
    home.drop(restart=True)
    home.later(minutes=4)
    kept = _clean_bridges(json.loads(json.dumps(home.tracker.data["bridges"])))["zigbee2mqtt"]
    assert kept["adapter"] == home.bridge["adapter"]


@pytest.mark.parametrize("bad", [None, [], "x", {}, {"device_id": 3}])
def test_damaged_record_is_dropped(bad):
    assert ai.clean(bad) is None


def test_damaged_parts_are_cleaned():
    got = ai.clean({"device_id": "a", "boot": "x", "restarts": [3, {"at": "no"}], "updates": {}, "link": 4})
    assert got["boot"] is None and got["restarts"] == [] and got["updates"] == [] and got["link"] == {}
