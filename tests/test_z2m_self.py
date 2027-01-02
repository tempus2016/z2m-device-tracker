"""Zigbee2MQTT itself: its log, debug logging for a while, the adapter's routers and added code."""

from __future__ import annotations

import threading

import pytest
import tracker_z2m_self
from conftest import coordinator, send, z2m_device

PLUG = "0x0000000000000001"
REMOTE = "0x0000000000000002"
NET = "zigbee2mqtt"


def clock():
    """The time the tracker sees (conftest gives it a clock of its own)."""
    return tracker_z2m_self.time.time()


@pytest.fixture
def home(make_tracker):
    tracker = make_tracker()
    external = {**z2m_device(REMOTE, "Sim Remote")}
    external["definition"] = {**(external.get("definition") or {}), "source": "external"}
    send(tracker, "bridge/devices", [coordinator(), z2m_device(PLUG, "Sim Plug", "Router"), external])
    send(tracker, "bridge/state", {"state": "online"})
    asked: list[tuple[str, dict]] = []
    answers: dict[str, object] = {}

    def request(_topic, path, payload, timeout=30.0, keep_waiting=None):
        asked.append((path, payload))
        return answers.get(path, {"status": "ok", "data": {}})

    tracker.request = request
    return tracker, asked, answers


def info(tracker, **extra):
    send(
        tracker,
        "bridge/info",
        {"version": "2.14.0", "log_level": "info", "coordinator": {"type": "zStack3x0", "meta": {}}, **extra},
    )


def line(tracker, text, level="error"):
    send(tracker, "bridge/logging", {"level": level, "message": text, "namespace": "z2m"})


def found(tracker, kind):
    return [i for i in tracker.evaluate_health()[0] if i["kind"] == kind]


# ---------------------------------------------------------------- the log


def test_log_keeps_problems_and_counts_repeats(home):
    tracker, *_ = home
    line(tracker, "z2m: Publish 'set' 'state' to 'Sim Plug' failed: 'timeout'")
    line(tracker, "z2m: Something else", "warning")
    line(tracker, "z2m: MQTT publish", "info")
    line(tracker, "z2m: Publish 'set' 'state' to 'Sim Plug' failed: 'timeout'")
    lines = tracker.z2m_log(NET)
    assert [(entry["level"], entry["n"], entry["ieee"]) for entry in lines] == [
        ("error", 2, PLUG),
        ("warning", 1, None),
    ]


@pytest.mark.parametrize(
    ("text", "ieee"),
    [
        ("Failed to ping 'Sim Plug' (attempt 1/1)", PLUG),
        ("Failed to configure 'Sim Plug/left'", PLUG),
        ("ZCL command 0X0000000000000002/1 genOnOff.read failed", REMOTE),
        ("Unknown 'Attic lamp'", None),
        ("0x00000000000000ff is unknown", None),
    ],
)
def test_log_finds_the_device(home, text, ieee):
    tracker, *_ = home
    line(tracker, text)
    assert tracker.z2m_log(NET)[0]["ieee"] == ieee
    assert len(tracker.z2m_log(ieee=PLUG)) == (ieee == PLUG)


def test_log_of_nothing_known_and_clearing(home):
    tracker, *_ = home
    line(tracker, "boom")
    assert tracker.z2m_log("other") is None and tracker.z2m_log(ieee="0x00000000000000ff") is None
    assert tracker.clear_z2m_log("other")["refused"]
    assert tracker.clear_z2m_log(NET) == {"ok": True} and tracker.z2m_log(NET) == []


def test_log_is_bounded(home):
    tracker, *_ = home
    for n in range(520):
        line(tracker, f"line {n} " + "x" * 2000)
    lines = tracker.z2m_log(NET)
    assert len(lines) == 500 and lines[0]["text"].startswith("line 519") and len(lines[0]["text"]) == 600


# ---------------------------------------------------------------- debug logging


def test_debug_goes_on_and_back_by_itself(home):
    tracker, asked, _ = home
    info(tracker, log_level="warning")
    assert tracker.start_debug(NET, 10) == {"ok": True}
    assert asked == [("options", {"options": {"advanced": {"log_level": "debug"}}})]
    info(tracker, log_level="debug")
    assert tracker.data["debug_log"][NET]["was"] == "warning"
    tracker.check_debug(clock())
    assert len(asked) == 1
    over(tracker, clock() + 601)
    assert asked[-1] == ("options", {"options": {"advanced": {"log_level": "warning"}}})
    assert tracker.data["debug_log"] == {}


def over(tracker, now):
    """check_debug, with its thread finished."""
    before = set(threading.enumerate())
    tracker.check_debug(now)
    for thread in set(threading.enumerate()) - before:
        thread.join(5)


def test_debug_is_tried_again_until_it_is_off(home):
    tracker, asked, answers = home
    info(tracker)
    tracker.start_debug(NET, 10)
    info(tracker, log_level="debug")
    answers["options"] = None
    later = clock() + 700
    over(tracker, later)
    assert len(asked) == 2 and NET in tracker.data["debug_log"]
    over(tracker, later + 5)
    assert len(asked) == 2
    answers.clear()
    over(tracker, later + 61)
    assert len(asked) == 3 and tracker.data["debug_log"] == {}


def test_debug_waits_for_zigbee2mqtt_and_leaves_a_level_set_by_hand(home):
    tracker, asked, _ = home
    info(tracker)
    tracker.start_debug(NET, 30)
    info(tracker, log_level="debug")
    send(tracker, "bridge/state", {"state": "offline"})
    over(tracker, clock() + 1900)
    assert len(asked) == 1 and NET in tracker.data["debug_log"]
    send(tracker, "bridge/state", {"state": "online"})
    info(tracker, log_level="error")
    over(tracker, clock() + 1900)
    assert len(asked) == 1 and tracker.data["debug_log"] == {}


def test_debug_refusals(home):
    tracker, asked, answers = home
    info(tracker)
    for minutes in (None, 5, True, "10"):
        assert tracker.start_debug(NET, minutes)["refused"]
    assert tracker.start_debug("other", 10)["refused"] and tracker.end_debug("other")["refused"]
    answers["options"] = {"status": "error", "error": "nope"}
    assert tracker.start_debug(NET, 10) == {"ok": False, "error": "nope"} and tracker.data["debug_log"] == {}
    answers["options"] = None
    assert not tracker.start_debug(NET, 10)["ok"]
    assert tracker.data["debug_log"][NET]["until"] <= clock()
    tracker.data["debug_log"].clear()
    info(tracker, log_level="debug")
    assert tracker.start_debug(NET, 10)["refused"]
    answers.clear()
    assert tracker.end_debug(NET) == {"ok": True}
    assert asked[-1][1] == {"options": {"advanced": {"log_level": "info"}}}


def test_debug_longer_keeps_the_first_level(home):
    tracker, *_ = home
    info(tracker, log_level="error")
    tracker.start_debug(NET, 10)
    info(tracker, log_level="debug")
    first = tracker.data["debug_log"][NET]["until"]
    assert tracker.start_debug(NET, 60)["ok"]
    assert tracker.data["debug_log"][NET]["was"] == "error" and tracker.data["debug_log"][NET]["until"] > first


# ---------------------------------------------------------------- the adapter's routers


def test_missing_router_is_listed_until_it_is_back(home):
    tracker, asked, answers = home
    info(tracker)
    answers["coordinator_check"] = {
        "status": "ok",
        "data": {"missing_routers": [{"ieee_address": PLUG, "friendly_name": "Sim Plug"}, {"ieee_address": "x"}, 3]},
    }
    assert tracker.check_routers(NET) == {"ok": True, "missing": [{"ieee": PLUG, "name": "Sim Plug"}]}
    [issue] = found(tracker, "router_missing")
    assert issue["severity"] == "info" and "Sim Plug" in issue["detail"] and issue["params"]["n"] == 1
    assert tracker.dismiss_advice(issue["key"]) and found(tracker, "router_missing") == []
    tracker.data["dismissed_advice"].clear()
    answers.clear()
    tracker.check_routers(NET)
    assert found(tracker, "router_missing") == []


def test_only_an_adapter_with_such_a_list_is_asked(home):
    tracker, asked, _ = home
    info(tracker, coordinator={"type": "EmberZNet", "meta": {}})
    assert tracker.check_routers(NET)["refused"]
    tracker.check_routers_due(clock() + 1e7)
    assert asked == [] and tracker.check_routers("other")["refused"]


def test_routers_are_checked_once_a_week(home):
    tracker, *_ = home
    info(tracker)
    ran = []
    tracker._routers_checked = ran.append
    now = clock()

    def due(at):
        before = set(threading.enumerate())
        tracker.check_routers_due(at)
        for thread in set(threading.enumerate()) - before:
            thread.join(5)
        return len(ran)

    assert due(now) == 0
    assert due(now + 901) == 1
    assert due(now + 1000) == 1  # it failed: tried again a day later
    assert due(now + 901 + 86400) == 2
    tracker.check_routers(NET)
    assert due(now + 3 * 86400) == 2
    assert due(now + 8 * 86400) == 3


# ---------------------------------------------------------------- added code


def extras(tracker):
    send(tracker, "bridge/converters", [{"name": "lamp.js", "code": "secret()"}, {"name": 3}, "x"])
    send(tracker, "bridge/extensions", [{"name": "hello.mjs", "code": "x"}])


def test_added_code_is_listed_by_name_only(home):
    tracker, *_ = home
    extras(tracker)
    assert tracker._extras[NET] == {"devices": [REMOTE], "converters": ["lamp.js"], "extensions": ["hello.mjs"]}
    assert b"secret" not in tracker.snapshot_json()
    send(tracker, "bridge/converters", [])
    assert tracker._extras[NET]["converters"] == []


def test_added_code_is_a_problem_only_after_an_update(home):
    tracker, *_ = home
    extras(tracker)
    info(tracker)
    assert found(tracker, "custom_code") == []
    info(tracker, version="2.15.0")
    [issue] = found(tracker, "custom_code")
    assert issue["params"]["names"] == ["lamp.js", "hello.mjs"] and "2.15.0" in issue["detail"]
    assert tracker.dismiss_advice(issue["key"]) and found(tracker, "custom_code") == []
    tracker.data["upgrades"][NET][-1]["changes"][0]["to"] = "2.16.0"
    assert len(found(tracker, "custom_code")) == 1
    send(tracker, "bridge/converters", [])
    send(tracker, "bridge/extensions", [])
    assert found(tracker, "custom_code") == []


def test_added_code_is_quiet_two_weeks_later_and_when_turned_off(home):
    tracker, *_ = home
    extras(tracker)
    info(tracker)
    info(tracker, version="2.15.0")
    assert tracker.custom_code_issue(NET, "Home", clock() + 15 * 86400) is None
    tracker.options["disabled_checks"] = ["custom_code"]
    assert found(tracker, "custom_code") == []
