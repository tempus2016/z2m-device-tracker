"""Parts of a device (Home Assistant 2026.9's child devices) in every source that reads the device registry
(invented data). A part has no connections, maker, model or via_device_id, only its parent's id."""

from __future__ import annotations

import json
import threading

import automation_risk
import ha_devices
import ha_parts
import hub_devices
import matter
import picked
import pytest
import wifi
import zwave
from ha import HomeAssistant, find_leftovers

SWITCH = "0xf00dcafe00000001"
ENTRY = "e1"


def part(id_, whole, ident, name="Right", area=None, **extra):
    """A child device as `config/device_registry/list` gives it."""
    return {
        "area_id": area,
        "config_entry_id": ENTRY,
        "disabled_by": None,
        "id": id_,
        "identifiers": [ident],
        "name": name,
        "name_by_user": None,
        "parent_device_id": whole,
        **extra,
    }


def device(id_, ident, name="Sim switch", **extra):
    row = {"id": id_, "identifiers": [ident], "name": name, "name_by_user": None, "area_id": "hall"}
    return {**row, "config_entry_id": ENTRY, "connections": [], "via_device_id": None, "disabled_by": None, **extra}


def ent(entity_id, on, platform="mqtt", **extra):
    return {"entity_id": entity_id, "device_id": on, "platform": platform, "disabled_by": None, **extra}


def st(entity_id, value, at="2027-01-15T08:00:00+00:00", **attrs):
    return {"entity_id": entity_id, "state": value, "last_updated": at, "last_reported": at, "attributes": attrs}


Z2M = device("whole", ["mqtt", f"zigbee2mqtt_{SWITCH}"])
Z2M_PART = part("right", "whole", ["mqtt", f"zigbee2mqtt_{SWITCH}_right"])
AREAS = [{"area_id": "hall", "name": "Sim hall"}, {"area_id": "attic", "name": "Sim attic"}]


# ------------------------------------------------------------------ the module


def test_a_part_is_counted_in_with_its_device():
    rows, entities = ha_parts.whole_devices(
        [Z2M_PART, Z2M, part("off", "whole", ["mqtt", "x"], disabled_by="user")],
        [ent("switch.left", "whole"), ent("switch.right", "right"), ent("switch.off", "off"), ent("sun.sun", None)],
    )
    assert [d["id"] for d in rows] == ["whole"]
    assert {e["entity_id"]: e["device_id"] for e in entities} == {
        "switch.left": "whole",
        "switch.right": "whole",
        "sun.sun": None,
    }
    assert ha_parts.whole_devices(None, None) == ([], [])


def test_a_part_takes_its_devices_area_unless_it_has_its_own():
    own = part("own", "whole", ["mqtt", "y"], area="attic")
    lost = part("lost", "gone", ["mqtt", "z"])
    areas = {d["id"]: d["area_id"] for d in ha_parts.with_parents([Z2M_PART, own, lost, Z2M])}
    assert areas == {"right": "hall", "own": "attic", "lost": None, "whole": "hall"}


# ------------------------------------------------------------------ Zigbee


@pytest.fixture
def home(tmp_path):
    home = HomeAssistant(str(tmp_path))
    home.token = "token"
    return home


def test_the_device_is_linked_not_its_part(home):
    identify = ent("button.right_identify", "right", original_device_class="identify")
    own = ent("switch.right", "right", unique_id=f"{SWITCH}_switch_right_zigbee2mqtt")
    # The part comes first here, and its identifier holds the same address.
    home._ws_call = lambda messages: [[Z2M_PART, Z2M], AREAS, [identify, own]]
    home.refresh()
    assert home.device_ids == {SWITCH: "whole"}
    assert home.areas == {SWITCH: "Sim hall"} and home.names == {SWITCH: "Sim switch"}
    assert home.identify == {SWITCH: "button.right_identify"}
    assert home.entities == {SWITCH: {"switch_right_zigbee2mqtt": "switch.right"}}
    home._ws_call = lambda messages: [[Z2M_PART, Z2M]]
    assert home.find_device(SWITCH) == "whole"
    home._ws_call = lambda messages: [[Z2M_PART, Z2M], [own]]
    assert home.device_entity_ids(SWITCH, "zigbee2mqtt") == {"switch_right": "switch.right"}


def test_the_registry_file_keeps_parts_in_a_list_of_their_own(home, tmp_path):
    def broken(messages):
        raise RuntimeError("no websocket")

    home._ws_call = broken
    (tmp_path / ".storage").mkdir()
    for name, data in {
        "device": {"devices": [Z2M], "child_devices": [Z2M_PART]},
        "area": {"areas": AREAS},
        "entity": {"entities": [ent("button.x_identify", "right")]},
    }.items():
        (tmp_path / ".storage" / f"core.{name}_registry").write_text(json.dumps({"data": data}))
    home.refresh()
    assert home.device_ids == {SWITCH: "whole"} and home.identify == {SWITCH: "button.x_identify"}


def test_a_live_part_keeps_its_device_off_the_leftovers_list(home):
    rows = [[Z2M, Z2M_PART], [ent("switch.right", "right")], [{"entry_id": ENTRY, "domain": "mqtt"}]]
    home._ws_call = lambda messages: rows
    home._request = lambda *a: [st("switch.right", "on")]
    assert home.leftovers({}) == []
    # And a dead one is listed once, not once per part.
    home._request = lambda *a: [st("switch.right", "unavailable")]
    found = home.leftovers({})
    assert [(d["device_id"], d["entities"]) for d in found] == [("whole", 1)]
    # Without the parts counted in, the live device would be offered for removal.
    assert find_leftovers(rows[0][:1], rows[1], {"switch.right": "on"}, {ENTRY}, {})


def test_an_automation_on_a_part_needs_the_device():
    config = {"triggers": [{"trigger": "device", "device_id": "2" * 32}]}
    read = {
        "devices": [{"id": "1" * 32}, {"id": "2" * 32, "parent_device_id": "1" * 32}],
        "entities": [{"entity_id": "switch.right", "id": "a" * 32, "device_id": "2" * 32}],
        "services": frozenset(),
        "sources": [
            {"entity_id": "automation.a", "kind": "automation", "config": config},
            {"entity_id": "scene.b", "kind": "scene", "entities": ["switch.right"]},
        ],
    }
    rows = automation_risk.needs(read, {"1" * 32: SWITCH})
    assert [row["needs"] for row in rows] == [{SWITCH: "reads"}, {SWITCH: "acts"}]


# ------------------------------------------------------------------ Matter, Z-Wave and hubs


def answers(source, monkeypatch, domain, registry, entities, states):
    table = {
        "config_entries/get": [{"entry_id": ENTRY, "domain": domain, "state": "loaded"}],
        "config/device_registry/list": registry,
        "config/entity_registry/list": entities,
        "config/area_registry/list": AREAS,
    }
    monkeypatch.setattr(source, "_call", lambda ws, message: table.get(message["type"]))
    monkeypatch.setattr(source, "states", lambda ws, devices, entities: states)


def test_matter_lists_one_device(make_tracker, monkeypatch):
    node = "deviceid_174044377A109B9A-0000000000000004-MatterNodeDevice"
    source = matter.MatterSource(make_tracker(["matter"]), connect=lambda: None, stop_event=threading.Event())
    registry = [device("whole", ["matter", node]), part("right", "whole", ["matter", f"{node}-2"])]
    entities = [ent("switch.left", "whole", "matter"), ent("switch.right", "right", "matter")]
    later = "2027-01-15T09:00:00+00:00"
    rows = [st("switch.left", "on"), st("switch.right", "on", at=later)]
    answers(source, monkeypatch, "matter", registry, entities, rows)
    devices, readings, _, _ = source.read(None)
    assert [d["id"] for d in devices] == ["whole"]
    [reading] = readings.values()
    assert reading["last_reported"] == ha_devices._ts(later)


def test_zwave_hears_a_node_through_its_parts(make_tracker, monkeypatch):
    source = zwave.ZwaveSource(make_tracker(["zwave"]), lambda: None, threading.Event())
    registry = [
        device("whole", ["zwave_js", "4000000001-12"]),
        part("right", "whole", ["zwave_js", "4000000001-12-2"]),
    ]
    entities = [ent("switch.right", "right", "zwave_js", unique_id="4000000001.12-37-2-currentValue")]
    answers(source, monkeypatch, "zwave_js", registry, entities, [st("switch.right", "on")])
    monkeypatch.setattr(source, "networks", lambda ws, loaded: [])
    monkeypatch.setattr(source, "statistics", lambda ws, nodes, names: {})
    seen = {}
    monkeypatch.setattr(source, "apply", lambda nodes, readings, *rest: seen.update(readings))
    assert source.poll(None) == 1
    assert seen["whole"]["last_reported"] == ha_devices._ts("2027-01-15T08:00:00+00:00")


def test_a_hub_lists_one_device(make_tracker, monkeypatch):
    source = hub_devices.HubSource(hub_devices.HUBS["hue"], make_tracker(["hue"]), lambda: None, threading.Event())
    registry = [
        device("bridge", ["hue", "b"], connections=[["mac", "02:00:00:00:00:01"]]),
        device("whole", ["hue", "w"], via_device_id="bridge"),
        part("right", "whole", ["hue", "w-2"]),
    ]
    # Everything it does is on its part.
    answers(source, monkeypatch, "hue", registry, [ent("switch.right", "right", "hue")], [st("switch.right", "on")])
    assert source.poll(None) == 1
    [record] = source.tracker.data["devices"].values()
    assert record["friendly_name"] == "Sim switch" and record["availability"] == "online"
    assert hub_devices.found(registry) == {"hue": 1}


# ------------------------------------------------------------------ Wi-Fi and picked devices


def test_a_wifi_part_is_named_after_its_device():
    # ESPHome's identifier for a part ("<MAC>_<number>") doesn't tell which device it is a part of.
    registry = [
        device("whole", ["esphome", "x"], "Sim relay board", manufacturer="Sim Works", model="SIM-2CH"),
        part("right", "whole", ["esphome", "02:00:00:00:00:09_2"], "Relay 2"),
    ]
    rows = ha_devices.pick_devices(registry, {ENTRY: "esphome"}, {"esphome"}, lambda d: False)
    entry = ha_devices.device_entries(rows, "0xff57")[1]
    assert entry["friendly_name"] == "Sim relay board Relay 2"
    assert entry["definition"] == {"model": "SIM-2CH", "vendor": "Sim Works"}


def test_a_part_of_a_bluetooth_device_is_not_a_wifi_device(make_tracker):
    source = wifi.WifiSource(
        make_tracker(["wifi"], {"wifi_integrations": ["togrill"]}), lambda: None, threading.Event()
    )
    entries = [{"entry_id": ENTRY, "domain": "togrill", "state": "loaded"}]
    registry = [
        device("whole", ["togrill", "x"], connections=[["bluetooth", "02:00:00:00:00:09"]]),
        part("probe", "whole", ["togrill", "x-1"], "Probe 1"),
    ]
    devices, paused = source.select(entries, registry, [])
    assert devices == [] and paused == set() and source.choices == []


def test_a_part_can_be_picked_with_its_devices_name_maker_and_area():
    registry = [
        device("whole", ["rfx", "x"], "Sim board", manufacturer="Sim Works", model="SIM-2CH"),
        part("right", "whole", ["rfx", "x-2"], "Relay 2"),
    ]
    entity = ent("switch.right", "right", "rfx", id="reg-right")
    things = picked.build_catalog(registry, [entity], [], AREAS)["things"]
    row = next(t for t in things if t["kind"] == "device")
    assert (row["name"], row["maker"], row["area"]) == ("Sim board Relay 2", "Sim Works SIM-2CH", "Sim hall")
    assert next(t for t in things if t["kind"] == "entity")["area"] == "Sim hall"


def test_a_picked_part_is_shown_in_its_devices_area(make_tracker, monkeypatch):
    tracker = make_tracker(["picked"])
    source = picked.PickedSource(tracker, lambda: None, threading.Event())
    registry = [device("whole", ["rfx", "x"], "Sim board", model="SIM-2CH"), part("right", "whole", ["rfx", "x-2"])]
    row, error = tracker.add_pick("device", "right", "Sim part", "", 0)
    assert error is None
    entities = [ent("switch.right", "right", "rfx", id="reg-right")]
    answers(source, monkeypatch, "rfx", registry, entities, [st("switch.right", "on")])
    call = source._call
    monkeypatch.setattr(
        source, "_call", lambda ws, m: {"state": "RUNNING"} if m["type"] == "get_config" else call(ws, m)
    )
    source.poll(None)
    assert tracker.data["devices"][row["key"]]["friendly_name"] == "Sim board Right"
    assert source.areas["hall"] == "Sim hall"
    state = json.loads(tracker.snapshot_json())
    assert next(d for d in state["devices"] if d["ieee"] == row["key"])["area"] == "Sim hall"
