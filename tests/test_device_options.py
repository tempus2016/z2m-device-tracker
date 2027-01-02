"""A device's Zigbee2MQTT options, reading its real reporting settings and clearing its bindings."""

from __future__ import annotations

import pytest
from conftest import coordinator, send, z2m_device
from tracker_device_options import COMMON, clean_option, option_specs

PLUG = "0x0000000000000001"
HUB = "0x00000000000000c0"
OPTIONS = [
    {"type": "numeric", "name": "power_calibration", "property": "power_calibration", "description": "Offset"},
    {"type": "numeric", "name": "power_precision", "property": "power_precision", "value_min": 0, "value_max": 3},
    {"type": "binary", "name": "invert", "property": "invert", "value_on": True, "value_off": False},
    {"type": "enum", "name": "mode", "property": "mode", "values": ["a", "b"]},
    {"type": "composite", "name": "simulated", "property": "simulated", "features": []},
    {"type": "binary", "name": "debounce", "property": "debounce"},
]


def plug(**extra):
    device = z2m_device(PLUG, "Sim Plug", "Router", **extra)
    device["definition"] = {**(device.get("definition") or {}), "model": "P1", "vendor": "Sim", "options": OPTIONS}
    return device


@pytest.fixture
def home(make_tracker):
    tracker = make_tracker()
    send(tracker, "bridge/devices", [coordinator(), plug()])
    send(tracker, "bridge/info", {"version": "2.15.0", "config": {"devices": {PLUG: {"friendly_name": "Sim Plug"}}}})
    asked: list[tuple[str, dict]] = []
    answers: dict[str, object] = {}

    def request(_topic, path, payload, timeout=30.0, keep_waiting=None):
        asked.append((path, payload))
        answer = answers.get(path, {"status": "ok", "data": {}})
        return answer(payload) if callable(answer) else answer

    tracker.request = request
    return tracker, asked, answers


def test_only_plain_options_of_the_model_are_offered():
    specs = {s["key"]: s for s in option_specs(OPTIONS)}
    assert list(specs) == ["power_calibration", "power_precision", "invert", "mode"]
    assert specs["power_precision"]["max"] == 3 and specs["power_calibration"]["help"] == "Offset"
    assert option_specs(None) == option_specs([None, {"type": "enum", "name": "x"}, {"name": 4}]) == []


@pytest.mark.parametrize(
    ("key", "value", "fits", "sent"),
    [
        ("availability", False, True, False),
        ("availability", 30, True, {"timeout": 30}),
        ("availability", 0, False, None),
        ("availability", True, False, None),
        ("qos", 2, True, 2),
        ("qos", True, False, True),
        ("qos", "1", False, "1"),
        ("retain", 1, False, 1),
        ("debounce", 0.5, True, 0.5),
        ("debounce", -1, False, -1),
        ("debounce", float("nan"), False, None),
        ("filtered_cache", [" a ", "a", "b"], True, ["a", "b"]),
        ("filtered_cache", ["a", 4], False, None),
        ("description", "x" * 201, False, None),
        ("description", "  ", True, None),
        ("debounce", None, True, None),
    ],
)
def test_what_an_option_can_be(key, value, fits, sent):
    spec = next(s for s in COMMON if s["key"] == key)
    ok, clean = clean_option(spec, value)
    assert ok is fits
    if fits:
        assert clean == sent and type(clean) is type(sent)


def values(tracker):
    return {row["key"]: row["value"] for row in tracker.device_options(PLUG)["options"]}


def test_options_are_read_with_their_value(home):
    tracker, *_ = home
    entry = {"friendly_name": "Sim Plug", "availability": {"timeout": 15}, "power_precision": 2, "retain": True}
    send(tracker, "bridge/info", {"version": "2.15.0", "config": {"devices": {PLUG: {**entry, "filtered_cache": []}}}})
    now = values(tracker)
    assert (now["availability"], now["power_precision"], now["retain"]) == (15, 2, True)
    assert now["filtered_cache"] is None and now["invert"] is None


def test_only_what_changed_is_sent(home):
    tracker, asked, answers = home
    answers["device/options"] = {"status": "ok", "data": {"restart_required": True}}
    result = tracker.set_device_options(PLUG, {"power_precision": 1, "retain": None, "mode": "b"})
    assert result == {"ok": True, "changed": ["mode", "power_precision"], "restart_required": False}
    assert asked == [("device/options", {"id": PLUG, "options": {"power_precision": 1, "mode": "b"}})]
    assert tracker.set_device_options(PLUG, {"debounce": 1})["restart_required"] is True
    asked.clear()
    assert tracker.set_device_options(PLUG, {"retain": None})["changed"] == [] and asked == []


def test_bad_options_are_refused_whole(home):
    tracker, asked, _ = home
    for raw in ({"power_precision": 9}, {"retain": True, "mode": "z"}, {"friendly_name": "x"}, {}, None, ["retain"]):
        assert tracker.set_device_options(PLUG, raw)["refused"]
    assert asked == []


def test_an_option_error_is_passed_on(home):
    tracker, _, answers = home
    answers["device/options"] = {"status": "error", "error": "nope"}
    assert tracker.set_device_options(PLUG, {"retain": True}) == {"ok": False, "error": "nope"}
    answers["device/options"] = None
    assert "No answer" in tracker.set_device_options(PLUG, {"retain": True})["error"]


def rep(cluster, attribute, top):
    return {
        "cluster": cluster,
        "attribute": attribute,
        "minimum_report_interval": 5,
        "maximum_report_interval": top,
        "reportable_change": 1,
    }


def endpoints(*reports, bindings=()):
    clusters = {"input": ["genBasic"], "output": []}
    return {"1": {"bindings": list(bindings), "clusters": clusters, "configured_reportings": list(reports)}}


def test_reading_reporting_shows_what_the_device_really_has(home):
    tracker, asked, answers = home
    power, volt, state = (
        rep("haElectricalMeasurement", "activePower", 60),
        rep("haElectricalMeasurement", "rmsVoltage", 60),
        rep("genOnOff", "onOff", 300),
    )
    send(tracker, "bridge/devices", [coordinator(), plug(endpoints=endpoints(power, volt, state))])

    def read(payload):
        if payload["cluster"] == "genOnOff":
            return {"status": "error", "error": "UNSUPPORTED_ATTRIBUTE"}
        # Zigbee2MQTT publishes the corrected list before it answers.
        new = rep("haElectricalMeasurement", "activePower", 3600)
        send(tracker, "bridge/devices", [coordinator(), plug(endpoints=endpoints(new, state))])
        return {"status": "ok", "data": {}}

    answers["device/reporting/read"] = read
    result = tracker.read_reporting(PLUG)
    assert result["ok"] and result["checked"] == 2 and result["failed"] == ["genOnOff"]
    changed = {c["attribute"]: c["now"] and c["now"]["max"] for c in result["changed"]}
    assert changed == {"activePower": 3600, "rmsVoltage": None}
    assert {p["endpoint"] for _, p in asked} == {1}
    assert sorted(len(p["configs"]) for _, p in asked) == [1, 2]


def test_reading_reporting_stops_when_the_device_is_silent(home):
    tracker, asked, answers = home
    assert tracker.read_reporting(PLUG)["refused"] and asked == []
    reports = [rep(c, "x", 60) for c in ("genOnOff", "genLevelCtrl", "seMetering", "genPowerCfg")]
    send(tracker, "bridge/devices", [coordinator(), plug(endpoints=endpoints(*reports))])
    answers["device/reporting/read"] = None
    result = tracker.read_reporting(PLUG)
    assert not result["ok"] and "didn't respond" in result["error"] and len(asked) == 2


def bound(tracker):
    hub = next(i for i, r in tracker.data["devices"].items() if r["type"] == "Coordinator")
    target = {"type": "endpoint", "ieee_address": hub, "endpoint": 1}
    return plug(endpoints=endpoints(bindings=[{"cluster": "genOnOff", "target": target}]))


def test_clearing_bindings_is_no_lost_binding(home):
    tracker, asked, answers = home
    send(tracker, "bridge/devices", [coordinator(), bound(tracker)])
    assert tracker.clear_bindings(PLUG, True) == {"ok": True, "reconfigured": True, "error": None}
    assert asked == [("device/binds/clear", {"target": PLUG}), ("device/configure", {"id": PLUG})]
    send(tracker, "bridge/devices", [coordinator(), plug(endpoints=endpoints())])
    record = tracker.data["devices"][PLUG]
    assert record["bindings"] == [] and record["lost_bindings"] == []
    assert "unbound" in [e["kind"] for e in tracker.data["events"]]


def test_clearing_that_fails_keeps_watching_the_bindings(home):
    tracker, asked, answers = home
    send(tracker, "bridge/devices", [coordinator(), bound(tracker)])
    answers["device/binds/clear"] = {"status": "error", "error": "Failed to clear bindings (timeout)"}
    assert not tracker.clear_bindings(PLUG, True)["ok"] and len(asked) == 1
    send(tracker, "bridge/devices", [coordinator(), plug(endpoints=endpoints())])
    assert len(tracker.data["devices"][PLUG]["lost_bindings"]) == 1


def test_cleared_but_not_set_up_again_is_said(home):
    tracker, _, answers = home
    answers["device/configure"] = None
    result = tracker.clear_bindings(PLUG, True)
    assert result["ok"] and result["reconfigured"] is False and result["error"]
    assert tracker.clear_bindings(PLUG, False) == {"ok": True}
