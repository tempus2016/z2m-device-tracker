"""Removing a device from Zigbee2MQTT, interviewing it again and restarting Zigbee2MQTT."""

from __future__ import annotations

import json

import pytest
from conftest import coordinator, send, z2m_device

PLUG = "0x0000000000000001"
REMOTE = "0x0000000000000002"


@pytest.fixture
def home(make_tracker):
    tracker = make_tracker()
    send(
        tracker,
        "bridge/devices",
        [coordinator(), z2m_device(PLUG, "Sim Plug", "Router"), z2m_device(REMOTE, "Sim Remote")],
    )
    asked: list[tuple[str, dict]] = []
    answers: dict[str, object] = {}
    told: list[str] = []
    tracker.on_event = lambda event: told.append(event["kind"])

    def request(_topic, path, payload, timeout=30.0, keep_waiting=None):
        asked.append((path, payload))
        answer = answers.get(path, {"status": "ok", "data": {}})
        return answer() if callable(answer) else answer

    tracker.request = request
    return tracker, asked, answers, told


def gone(tracker):
    send(tracker, "bridge/event", {"type": "device_leave", "data": {"ieee_address": PLUG, "friendly_name": "Sim Plug"}})
    send(tracker, "bridge/devices", [coordinator(), z2m_device(REMOTE, "Sim Remote")])


def kinds(tracker, ieee=PLUG):
    return [e["kind"] for e in tracker.data["events"] if e["ieee"] == ieee]


def test_remove_sends_the_choices_and_tells_nobody(home):
    tracker, asked, _, told = home
    assert tracker.remove_device(PLUG, {"block": True, "keep_config": True, "force": "yes"}) == {"ok": True}
    path, payload = asked[0]
    assert path == "device/remove"
    assert payload == {"id": PLUG, "force": False, "block": True, "keep_config": True, "clear_cache": False}
    gone(tracker)
    record = tracker.data["devices"][PLUG]
    assert record["status"] == "removed" and "left" in kinds(tracker) and told == []


def test_a_device_that_leaves_by_itself_is_still_news(home):
    tracker, *_, told = home
    gone(tracker)
    assert "left" in told


def test_no_answer_offers_force_and_keeps_leaving_news(home):
    tracker, asked, answers, told = home
    answers["device/remove"] = {"status": "error", "error": "Failed to remove (AREQ timeout)"}
    result = tracker.remove_device(PLUG, {})
    assert not result["ok"] and result["can_force"] and "didn't respond" in result["error"]
    assert tracker.data["devices"][PLUG]["status"] == "active"
    gone(tracker)
    assert "left" in told
    assert tracker.remove_device(PLUG, {"force": True})["refused"]


def test_force_that_fails_offers_nothing_more(home):
    tracker, asked, answers, _ = home
    answers["device/remove"] = {"status": "error", "error": "boom"}
    assert tracker.remove_device(PLUG, {"force": True}) == {"ok": False, "can_force": False, "error": "boom"}
    answers["device/remove"] = None
    assert "can_force" not in tracker.remove_device(PLUG, {})


def test_what_cannot_be_removed(home):
    tracker, asked, *_ = home
    hub = next(i for i, r in tracker.data["devices"].items() if r["type"] == "Coordinator")
    assert tracker.remove_device(hub, {})["refused"]
    assert tracker.remove_device("0x00000000000000ff", {})["refused"]
    tracker.data["devices"][PLUG]["instance"] = "zha"
    assert tracker.remove_device(PLUG, {})["refused"] and tracker.interview(PLUG)["refused"]
    tracker.data["devices"][PLUG]["instance"] = "gone-topic"
    assert tracker.interview(PLUG)["refused"]
    assert asked == []


def test_block_list_is_read_and_one_is_taken_off(home):
    tracker, asked, answers, _ = home
    send(tracker, "bridge/info", {"version": "2.15.0", "config": {"blocklist": [PLUG.upper(), REMOTE, "junk", 4]}})
    assert json.loads(tracker.snapshot_json())["blocked"] == {"zigbee2mqtt": [PLUG, REMOTE]}
    answers["options"] = {"status": "ok", "data": {"restart_required": True}}
    assert tracker.unblock_device(PLUG) == {"ok": True, "restart_required": True}
    assert asked == [("options", {"options": {"blocklist": [REMOTE]}})]
    send(tracker, "bridge/info", {"version": "2.15.0", "config": {"blocklist": [REMOTE]}})
    assert tracker.unblock_device(PLUG)["refused"]


def test_interview_again(home):
    tracker, asked, answers, told = home
    assert tracker.interview(REMOTE) == {"ok": True, "error": None}
    assert asked == [("device/interview", {"id": REMOTE})]
    answers["device/interview"] = {"status": "error", "error": "interview failed: Timeout"}
    result = tracker.interview(REMOTE)
    assert not result["ok"] and "didn't respond" in result["error"]
    assert kinds(tracker, REMOTE)[-2:] == ["interviewed again", "interview again failed"] and told == []


def test_restart(home):
    tracker, asked, answers, _ = home
    assert tracker.restart_z2m("zha")["refused"] and asked == []
    assert tracker.restart_z2m("zigbee2mqtt")["ok"] and asked == [("restart", {})]
    answers["restart"] = None
    assert not tracker.restart_z2m("zigbee2mqtt")["ok"]


def test_mqtt_down_is_an_error_not_a_crash(home):
    tracker, *_ = home

    def request(*_args, **_kwargs):
        raise RuntimeError("MQTT is not connected")

    tracker.request = request
    for result in (tracker.remove_device(PLUG, {}), tracker.interview(PLUG), tracker.restart_z2m("zigbee2mqtt")):
        assert result == {"ok": False, "error": "MQTT is not connected"}
    assert not tracker.asked_to_leave(PLUG)
