"""Stopping an update, leaving one for the device to ask for, and going back a version."""

from __future__ import annotations

import pytest
from conftest import coordinator, send, z2m_device
from ota import STOPPED, OtaManager

PLUG = "0x0000000000000001"
REMOTE = "0x0000000000000002"
NAMES = {PLUG: "Sim Plug", REMOTE: "Sim Remote"}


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

    def request(_topic, path, payload, timeout=30.0, keep_waiting=None):
        asked.append((path, payload))
        answer = answers.get(path, {"status": "ok", "data": {}})
        return answer() if callable(answer) else answer

    tracker.request = request
    return tracker, OtaManager(tracker, {}), asked, answers


def state(tracker, ieee, have, latest, name="available", **extra):
    update = {"state": name, "installed_version": have, "latest_version": latest, **extra}
    send(tracker, NAMES[ieee], {"update": update})
    return tracker.data["devices"][ieee]["update"]


def kinds(tracker):
    return [e["kind"] for e in tracker.data["events"] if "update" in e["kind"] or "firmware" in e["kind"]]


def test_an_older_version_on_offer_is_no_update(home):
    tracker, ota, *_ = home
    assert state(tracker, PLUG, 33, 32) == {"state": "idle", "installed_version": 33, "latest_version": 32, "older": 32}
    assert "update available" not in kinds(tracker)
    assert ota.enqueue_all()["queued"] == [] and ota._next() is None
    assert "older" not in state(tracker, PLUG, 33, 33, "idle")


def test_idle_with_a_newer_version_is_still_an_update(home):
    tracker, *_ = home
    state(tracker, PLUG, 32, 33)
    assert state(tracker, PLUG, 32, 33, "scheduled")["state"] == "scheduled"
    assert state(tracker, PLUG, 32, 33, "idle")["state"] == "available"
    assert kinds(tracker).count("update available") == 1


def test_versions_that_are_no_numbers_are_left_alone(home):
    tracker, *_ = home
    assert state(tracker, PLUG, None, None, "idle")["state"] == "idle"
    assert state(tracker, PLUG, -1, 33, "idle")["state"] == "idle"
    assert state(tracker, PLUG, "b", "a")["state"] == "available"


def test_schedule_and_cancel(home):
    tracker, ota, asked, _ = home
    assert not ota.schedule(REMOTE)["ok"] and asked == []
    state(tracker, REMOTE, 32, 33)
    assert ota.schedule(REMOTE) == {"ok": True, "error": None}
    assert asked[-1] == ("device/ota_update/schedule", {"id": REMOTE})
    state(tracker, REMOTE, 32, 33, "scheduled")
    assert ota.enqueue_all()["queued"] == [] and not ota.schedule(REMOTE)["ok"]
    assert ota.unschedule(REMOTE)["ok"] and asked[-1][0] == "device/ota_update/unschedule"
    assert "firmware update waits for the device" in kinds(tracker)
    # It can still be started by hand while it waits.
    assert ota.enqueue([REMOTE])["queued"] == [REMOTE]


def test_schedule_asks_before_a_low_battery(home):
    tracker, ota, asked, _ = home
    state(tracker, REMOTE, 32, 33)
    tracker.data["devices"][REMOTE].update(power_source="Battery", battery=5)
    assert ota.schedule(REMOTE)["error"] == "Battery below 30%" and asked == []
    assert ota.schedule(REMOTE, force=True)["ok"]


def test_stop_ends_the_update_without_counting_a_failure(home):
    tracker, ota, asked, answers = home
    state(tracker, PLUG, 32, 33)
    answers["device/ota_update/update/abort"] = {"status": "ok", "data": {"id": PLUG}}

    def update():
        # Zigbee2MQTT never answers the first request: the wait ends because it was stopped.
        assert ota.stop(PLUG)["ok"]
        return None

    answers["device/ota_update/update"] = update
    ota._run({"ieee": PLUG, "force": False, "queued": "", "scheduled": True})
    [entry] = tracker.data["ota_history"]
    assert entry["result"] == "stopped" and entry["error"] is None
    assert ota._failures() == {} and PLUG not in ota.status and not ota.stopped
    assert kinds(tracker)[-1] == "firmware update stopped" and "firmware update failed" not in kinds(tracker)
    assert tracker.data["devices"][PLUG]["update"]["state"] == "available" and STOPPED


def test_stop_that_fails_leaves_the_update_running(home):
    tracker, ota, asked, answers = home
    assert not ota.stop(PLUG)["ok"] and asked == []
    state(tracker, PLUG, 32, 33, "updating", progress=4)
    answers["device/ota_update/update/abort"] = {"status": "error", "error": "No OTA in progress to abort"}
    assert ota.stop(PLUG) == {"ok": False, "error": "This device isn't updating any more."} and not ota.stopped


def test_an_update_from_elsewhere_that_was_stopped(home):
    tracker, ota, *_ = home
    state(tracker, PLUG, 32, 33, "updating", progress=4)
    ota._watch_external()
    assert ota.stop(PLUG)["ok"]
    state(tracker, PLUG, 32, 33)
    ota._watch_external()
    assert [h["result"] for h in tracker.data["ota_history"]] == ["stopped"] and not ota.stopped


def test_go_back_and_stay_there(home):
    tracker, ota, asked, answers = home
    state(tracker, PLUG, 33, 33, "idle")
    assert (
        ota.enqueue([PLUG], force=True, older=True)["skipped"][0]["reason"] == "There is no older version to go back to"
    )

    def older():
        state(tracker, PLUG, 33, 32)
        return {"status": "ok", "data": {"update_available": True}}

    answers["device/ota_update/check/downgrade"] = older
    assert ota.find_older(PLUG) == {"ok": True, "error": None, "older": 32, "installed": 33}
    assert ota.enqueue([PLUG], force=True, older=True)["queued"] == [PLUG]

    def install():
        state(tracker, PLUG, 32, 32, "idle")
        return {"status": "ok", "data": {}}

    answers["device/ota_update/update/downgrade"] = install
    ota._run(ota._next())
    assert asked[-1] == ("device/ota_update/update/downgrade", {"id": PLUG})
    assert tracker.data["ota_history"][-1]["from"] == 33 and tracker.data["ota_history"][-1]["to"] == 32
    # The next check offers 33 again: only a click installs it. Anything newer is offered as usual.
    state(tracker, PLUG, 32, 33)
    assert ota.enqueue_all()["skipped"] == [{"ieee": PLUG, "reason": "You went back from 33"}]
    state(tracker, PLUG, 32, 34)
    assert ota.enqueue_all()["queued"] == [PLUG]


def test_no_older_version_and_a_device_that_does_not_answer(home):
    tracker, ota, _, answers = home
    state(tracker, PLUG, 33, 33, "idle")
    answers["device/ota_update/check/downgrade"] = {"status": "ok", "data": {"update_available": False}}
    assert ota.find_older(PLUG)["older"] is None
    answers["device/ota_update/check/downgrade"] = None
    assert not ota.find_older(PLUG)["ok"]


def test_a_failed_downgrade_is_not_offered_overnight_as_a_failed_update(home):
    tracker, ota, _, answers = home
    state(tracker, PLUG, 33, 32)
    answers["device/ota_update/update/downgrade"] = {"status": "error", "error": "timeout"}
    ota._run({"ieee": PLUG, "force": True, "queued": "", "older": True})
    record = tracker.data["devices"][PLUG]
    assert record["update"]["state"] == "idle" and ota._failures() == {} and "ota_left" not in record
    assert tracker.data["ota_history"][-1]["result"] == "failed"


def test_only_zigbee2mqtt_devices(home):
    tracker, ota, asked, _ = home
    state(tracker, PLUG, 32, 33)
    tracker.data["devices"][PLUG]["instance"] = "zha"
    for action in (ota.stop, ota.schedule, ota.unschedule, ota.find_older):
        assert not action(PLUG)["ok"]
    assert asked == []
