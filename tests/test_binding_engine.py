"""Binding engine: which Zigbee2MQTT devices can control which lights, plugs and groups."""

from __future__ import annotations

import binding
from tracker_base import _endpoint_io

REMOTE = "0xf00dcafe00000001"
BULB = "0xf00dcafe00000002"
PLUG = "0xf00dcafe00000003"
MOTION = "0xf00dcafe00000004"
SWITCH = "0xf00dcafe00000005"
COORD = "0xf00dcafe00000000"
BATTERY_LAMP = "0xf00dcafe00000006"
IKEA = "0xf00dcafe00000007"

ON, LEVEL, COLOUR = "genOnOff", "genLevelCtrl", "lightingColorCtrl"


def rec(ieee, name, dtype="Router", power="Mains (single phase)", model="FK-1", bindings=None, **extra):
    record = {
        "ieee": ieee,
        "friendly_name": name,
        "type": dtype,
        "status": "active",
        "interview_state": "SUCCESSFUL",
        "power_source": power,
        "model": model,
        "bindings": bindings if bindings is not None else [],
        "instance": "zigbee2mqtt",
    }
    record.update(extra)
    return record


def ep(inp=(), out=(), name=None):
    return {"in": set(inp), "out": set(out), "name": name}


def remote(**extra):
    return rec(REMOTE, "Remote", "EndDevice", "Battery", **extra)


def bulb():
    return rec(BULB, "Bulb")


def base_io():
    return {
        REMOTE: {"1": ep(out=[ON, LEVEL, COLOUR, "genOta"])},
        BULB: {"11": ep(inp=[ON, LEVEL, COLOUR, "genBasic"])},
    }


def test_remote_to_colour_bulb_offers_all_three():
    view = binding.network_view([remote(), bulb()], base_io(), {}, {})
    assert view[REMOTE]["sends"] is True
    assert view[REMOTE]["sources"] == [{"ep": "1", "name": None}]
    [target] = view[REMOTE]["targets"]
    assert target["target"] == BULB
    assert target["kind"] == "device"
    assert target["pairs"] == [{"from_ep": "1", "to_ep": "11", "offer": [ON, LEVEL, COLOUR], "bound": []}]


def test_motion_sensor_without_outputs_reports_only():
    io = {**base_io(), MOTION: {"1": ep(inp=["genBasic", "msOccupancySensing"], out=["genOta"])}}
    view = binding.network_view([remote(), bulb(), rec(MOTION, "Motion", "EndDevice", "Battery")], io, {}, {})
    assert view[MOTION]["sends"] is False
    assert view[MOTION]["targets"] == []


def test_no_endpoint_data_is_unknown():
    view = binding.network_view([remote(), bulb()], {BULB: base_io()[BULB]}, {}, {})
    assert view[REMOTE]["sends"] is None
    assert view[REMOTE]["targets"] == []


def test_mixed_group_offers_shared_clusters_only():
    io = {**base_io(), PLUG: {"1": ep(inp=[ON])}}
    view = binding.network_view(
        [remote(), bulb(), rec(PLUG, "Plug")], io, {"5": "Downstairs"}, {"5": [(BULB, "11"), (PLUG, "1")]}
    )
    group = next(t for t in view[REMOTE]["targets"] if t["target"] == "group:5")
    assert group["kind"] == "group"
    assert group["pairs"] == [{"from_ep": "1", "to_ep": None, "offer": [ON], "bound": []}]


def test_empty_group_is_not_a_target():
    view = binding.network_view([remote(), bulb()], base_io(), {"5": "Empty"}, {"5": []})
    assert [t["target"] for t in view[REMOTE]["targets"]] == [BULB]


def test_groups_come_before_devices():
    view = binding.network_view([remote(), bulb()], base_io(), {"5": "Lights"}, {"5": [(BULB, "11")]})
    assert [t["target"] for t in view[REMOTE]["targets"]] == ["group:5", BULB]


def test_endpoint_242_ignored():
    io = {**base_io(), SWITCH: {"242": ep(out=[ON])}}
    view = binding.network_view([remote(), bulb(), rec(SWITCH, "Switch")], io, {}, {})
    assert view[SWITCH]["sends"] is False
    io = {REMOTE: base_io()[REMOTE], BULB: {"242": ep(inp=[ON])}}
    view = binding.network_view([remote(), bulb()], io, {}, {})
    assert view[REMOTE]["targets"] == []


def test_battery_device_never_a_target():
    io = {**base_io(), BATTERY_LAMP: {"1": ep(inp=[ON])}}
    view = binding.network_view(
        [remote(), bulb(), rec(BATTERY_LAMP, "Battery lamp", "EndDevice", "Battery")], io, {}, {}
    )
    assert [t["target"] for t in view[REMOTE]["targets"]] == [BULB]


def test_coordinator_never_source_or_target():
    io = {**base_io(), COORD: {"1": ep(inp=[ON], out=[ON])}}
    view = binding.network_view([remote(), bulb(), rec(COORD, "Coordinator", "Coordinator")], io, {}, {})
    assert COORD not in view
    assert [t["target"] for t in view[REMOTE]["targets"]] == [BULB]


def test_already_bound_moves_to_bound():
    bound = [{"key": f"1:{ON}>{BULB}/11", "ep": "1", "cluster": ON, "target": f"{BULB}/11"}]
    view = binding.network_view([remote(bindings=bound), bulb()], base_io(), {}, {})
    [target] = view[REMOTE]["targets"]
    assert target["pairs"] == [{"from_ep": "1", "to_ep": "11", "offer": [LEVEL, COLOUR], "bound": [ON]}]


def test_two_gang_switch_one_bound_one_free():
    bound = [{"key": f"1:{ON}>{BULB}/11", "ep": "1", "cluster": ON, "target": f"{BULB}/11"}]
    io = {**base_io(), SWITCH: {"1": ep(out=[ON], name="left"), "2": ep(out=[ON], name="right")}}
    view = binding.network_view([remote(), bulb(), rec(SWITCH, "Switch", bindings=bound)], io, {}, {})
    assert view[SWITCH]["sources"] == [{"ep": "1", "name": "left"}, {"ep": "2", "name": "right"}]
    [target] = view[SWITCH]["targets"]
    assert target["pairs"] == [
        {"from_ep": "1", "to_ep": "11", "offer": [], "bound": [ON]},
        {"from_ep": "2", "to_ep": "11", "offer": [ON], "bound": []},
    ]


def test_group_only_remote_offers_groups_only():
    io = {**base_io(), IKEA: {"1": ep(out=[ON, LEVEL])}}
    ikea = rec(IKEA, "IKEA remote", "EndDevice", "Battery", model="E1524/E1810")
    view = binding.network_view([ikea, bulb()], io, {"5": "Lights"}, {"5": [(BULB, "11")]})
    assert view[IKEA]["group_only"] is True
    assert [t["target"] for t in view[IKEA]["targets"]] == ["group:5"]
    assert view[BULB]["group_only"] is False


def test_other_network_not_offered():
    other = rec(PLUG, "Other plug", instance="zigbee2mqtt_2")
    io = {**base_io(), PLUG: {"1": ep(inp=[ON])}}
    view = binding.network_view([remote(), bulb(), other], io, {}, {})
    assert [t["target"] for t in view[REMOTE]["targets"]] == [BULB]


def test_can_bind_rejects_unoffered_cluster_and_unknown_target():
    view = binding.network_view([remote(), bulb()], base_io(), {}, {})[REMOTE]
    assert binding.can_bind(view, BULB, "1", "11", [ON, LEVEL])
    assert not binding.can_bind(view, BULB, "1", "11", ["genPowerCfg"])
    assert not binding.can_bind(view, BULB, "1", "11", [])
    assert not binding.can_bind(view, BULB, "2", "11", [ON])
    assert not binding.can_bind(view, "group:9", "1", None, [ON])


def test_endpoint_io_reads_input_output_and_name():
    device = {
        "endpoints": {
            "1": {"name": "left", "clusters": {"input": [ON, "genBasic"], "output": ["genOta"]}},
            "2": {"clusters": {"input": [], "output": [ON]}},
            "3": None,
        }
    }
    assert _endpoint_io(device) == {
        "1": {"in": {ON, "genBasic"}, "out": {"genOta"}, "name": "left"},
        "2": {"in": set(), "out": {ON}, "name": None},
        "3": {"in": set(), "out": set(), "name": None},
    }
    assert _endpoint_io({}) == {}
