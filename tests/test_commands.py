"""Commands Zigbee2MQTT answers from 2.15: settings, copying them and power-on behaviour say what failed and why."""

from __future__ import annotations

import pytest
import test_device_settings as ds
import test_power_on as po
import test_replace_settings as rs
import tracker_commands
import tracker_settings
from conftest import send
from test_device_settings import home  # noqa: F401
from tracker_commands import failures

ERROR = {
    "status": "error",
    "data": {},
    "error": "Failed to set 'led': timeout; Failed to set 'x': y",
    "error_details": {"led": "ZCL command failed (Delivery failed)"},
}


def answering(tracker, result, reported=None, version="2.15.0"):
    """Zigbee2MQTT of a version: it answers every /request/ command with result (None: says nothing)."""
    send(tracker, "bridge/info", {"version": version, "coordinator": {"meta": {}}})
    sent = []

    def publish(topic, payload):
        sent.append((topic, dict(payload)))
        name = topic.split("/")[1]
        if reported:
            send(tracker, name, reported)
        if "/request/" in topic and result is not None:
            reply = topic.replace("/request/", "/response/").split("/", 1)[1]
            send(tracker, reply, {**result, "transaction": payload["transaction"]})

    tracker.publish = publish
    return sent


@pytest.fixture(autouse=True)
def quick(monkeypatch):
    clock = {"now": 0.0}
    monkeypatch.setattr(tracker_settings, "monotonic", lambda: clock["now"])
    monkeypatch.setattr(tracker_settings, "sleep", lambda s: clock.update(now=clock["now"] + s))
    for module in (tracker_settings, tracker_commands):
        monkeypatch.setattr(module, "ANSWER_SECONDS", 0.05 if module is tracker_commands else 20.0)
    return clock


def test_failures_reads_an_answer():
    assert failures({"status": "ok"}, ["a"]) == {} and failures(None, ["a"]) == {}
    assert set(failures(ERROR, ["led", "other"])) == {"led"}
    assert failures({"status": "error", "error": "boom"}, ["a", "b"]) == {"a": "boom", "b": "boom"}
    assert "didn't respond" in failures({"status": "error", "error": 5, "error_details": ["a"]}, ["a"])["a"]


def test_an_older_zigbee2mqtt_gets_the_plain_command(home):  # noqa: F811
    send(home, "Plug", ds.FACTORY)
    sent = answering(home, None, version="2.14.0")
    row = home.restore_settings(ds.PLUG, ["led"])["results"][0]
    assert [topic for topic, _ in sent] == ["zigbee2mqtt/Plug/set"] and "transaction" not in sent[0][1]
    assert (row["waiting"], row["failed"]) == (["led"], {})
    assert "answered" not in home.check_settings(ds.PLUG)
    assert sent[-1][0] == "zigbee2mqtt/Plug/get"


def test_a_setting_that_failed_says_why(home):  # noqa: F811
    send(home, "Plug", ds.FACTORY)
    sent = answering(home, ERROR, {**ds.FACTORY, "sensitivity": "high"})
    row = home.restore_settings(ds.PLUG, ["led", "sensitivity"])["results"][0]
    assert sent[0][0] == "zigbee2mqtt/Plug/request/set" and sent[0][1]["led"] == "ON"
    assert (row["done"], row["waiting"]) == (["sensitivity"], []) and list(row["failed"]) == ["led"]
    assert home._pending == {} and set(ds.drift(home)) == {"led"}


def test_a_failed_setting_named_by_the_answer_leaves_the_rest_waiting(home):  # noqa: F811
    send(home, "Plug", ds.FACTORY)
    answering(home, ERROR)
    row = home.restore_settings(ds.PLUG, ["led", "sensitivity"])["results"][0]
    assert list(row["failed"]) == ["led"] and row["waiting"] == ["sensitivity"]


def test_no_answer_at_all_ends_after_the_time_limit(home, quick):  # noqa: F811
    send(home, "Plug", ds.FACTORY)
    answering(home, None)
    row = home.restore_settings(ds.PLUG, ["led"])["results"][0]
    assert row["waiting"] == ["led"] and 20 <= quick["now"] < 21 and home._pending == {}


def test_checking_says_whether_the_device_answered(home, monkeypatch):  # noqa: F811
    monkeypatch.setattr(tracker_settings, "ANSWER_SECONDS", 0.05)
    send(home, "Plug", ds.FACTORY)
    sent = answering(home, {"status": "ok", "data": {}}, ds.FACTORY)
    result = home.check_settings(ds.PLUG)
    assert sent[0][0] == "zigbee2mqtt/Plug/request/get" and result["answered"] and result["failed"] == {}
    answering(home, ERROR)
    result = home.check_settings(ds.PLUG)
    assert result["answered"] and list(result["failed"]) == ["led"]
    answering(home, {"status": "error", "error": "timeout"})
    assert home.check_settings(ds.PLUG)["answered"] is False
    answering(home, None)
    assert home.check_settings(ds.PLUG)["answered"] is False and home._pending == {}


power_home = po.home


def test_power_on_says_what_failed(power_home):
    answering(power_home, {"status": "error", "error": "x", "error_details": {"power_on_behavior": "Unsupported"}})
    [row] = power_home.set_power_on([{"ieee": po.BULB, "key": "power_on_behavior", "value": "off"}])["results"]
    assert (row["result"], row["error"], row["before"]) == ("failed", "Unsupported", "on")
    assert power_home._pending == {}
    sent = answering(power_home, {"status": "ok", "data": {}}, {"power_on_behavior": "off"})
    [row] = power_home.set_power_on([{"ieee": po.BULB, "key": "power_on_behavior", "value": "off"}])["results"]
    assert row["result"] == "done" and sent[0][0] == "zigbee2mqtt/Bulb/request/set"


def test_a_replacement_lists_what_it_did_not_take(tracker, monkeypatch):
    send(tracker, "bridge/devices", [rs.device(rs.SENSOR, "Hall", rs.SETTINGS), rs.device(rs.NEW, "New", rs.SETTINGS)])
    send(tracker, "Hall", {"occupancy_timeout": 90, "led_indicator": False})
    sent = answering(
        tracker, {"status": "error", "error": "x", "error_details": {"led_indicator": "Unsupported attribute"}}
    )
    result = tracker.copy_settings(rs.SENSOR, rs.NEW)
    assert sent[0][0] == f"zigbee2mqtt/{rs.NEW}/request/set"
    assert not result["ok"] and result["sent"] == ["occupancy_timeout"] and list(result["failed"]) == ["led_indicator"]
