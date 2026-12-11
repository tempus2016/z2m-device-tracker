"""Replacing a device: the new device joins the old device's Zigbee2MQTT groups."""

from __future__ import annotations

from conftest import SENSOR, send, z2m_device

NEW = "0x00158d0000700001"
OK = {"status": "ok", "data": {}}


def eps(*numbers: int) -> dict:
    return {str(n): {"clusters": {"input": ["genBasic", "genOnOff"], "output": []}, "bindings": []} for n in numbers}


def groups(*entries: tuple[int, str, list[tuple[str, int]]]) -> list[dict]:
    return [
        {"id": gid, "friendly_name": name, "members": [{"ieee_address": i, "endpoint": e} for i, e in members]}
        for gid, name, members in entries
    ]


def requests(tracker, monkeypatch, answer=OK):
    seen = []

    def fake(base, path, payload, timeout=30.0):
        seen.append((path, payload))
        return answer

    monkeypatch.setattr(tracker, "request", fake)
    return seen


def test_groups_are_remembered_with_endpoints(tracker):
    send(tracker, "bridge/devices", [z2m_device(SENSOR, "Lamp", endpoints=eps(1, 2))])
    send(tracker, "bridge/groups", groups((1, "Hall", [(SENSOR, 1)]), (2, "Night", [(SENSOR, 2)])))

    assert [(g["name"], g["eps"]) for g in tracker.replacement_groups(SENSOR)] == [("Hall", [1]), ("Night", [2])]


def test_a_removed_device_keeps_the_groups_it_was_taken_out_of(tracker, clock):
    send(
        tracker,
        "bridge/devices",
        [z2m_device(SENSOR, "Lamp", endpoints=eps(1)), z2m_device(NEW, "New", endpoints=eps(1))],
    )
    send(tracker, "bridge/groups", groups((1, "Hall", [(SENSOR, 1)]), (2, "Old", [])))
    clock.now += 3600
    send(tracker, "bridge/groups", groups((1, "Hall", [(SENSOR, 1)]), (2, "Old", [(SENSOR, 1)])))
    clock.now += 3600
    send(tracker, "bridge/groups", groups((1, "Hall", [(SENSOR, 1)]), (2, "Old", [])))
    clock.now += 86400
    # Removed from Zigbee2MQTT: out of every group, then gone from the device list.
    send(tracker, "bridge/groups", groups((1, "Hall", []), (2, "Old", [])))
    send(tracker, "bridge/devices", [z2m_device(NEW, "New", endpoints=eps(1))])

    assert tracker.data["devices"][SENSOR]["status"] != "active"
    # "Old" was left a day before the removal: not one of its groups any more.
    assert [g["name"] for g in tracker.replacement_groups(SENSOR)] == ["Hall"]


def test_a_working_device_counts_only_its_current_groups(tracker, clock):
    send(tracker, "bridge/devices", [z2m_device(SENSOR, "Lamp", endpoints=eps(1))])
    send(tracker, "bridge/groups", groups((1, "Hall", [(SENSOR, 1)])))
    clock.now += 60
    send(tracker, "bridge/groups", groups((1, "Hall", [])))

    assert tracker.replacement_groups(SENSOR) == []


def test_rejoin_adds_the_new_device_by_endpoint(tracker, monkeypatch):
    send(
        tracker,
        "bridge/devices",
        [z2m_device(SENSOR, "Lamp", endpoints=eps(1, 2)), z2m_device(NEW, "New", endpoints=eps(1, 2))],
    )
    send(tracker, "bridge/groups", groups((1, "Hall", [(SENSOR, 2)])))
    seen = requests(tracker, monkeypatch)

    result = tracker.rejoin_groups(SENSOR, NEW)

    assert seen == [("group/members/add", {"group": "Hall", "device": NEW, "endpoint": 2})]
    assert result == {"ok": True, "joined": ["Hall"], "failed": [], "unfit": []}


def test_rejoin_uses_the_only_endpoint_of_another_model(tracker, monkeypatch):
    send(
        tracker,
        "bridge/devices",
        [z2m_device(SENSOR, "Lamp", endpoints=eps(11)), z2m_device(NEW, "New", endpoints=eps(1))],
    )
    send(tracker, "bridge/groups", groups((1, "Hall", [(SENSOR, 11)])))
    seen = requests(tracker, monkeypatch)

    assert tracker.rejoin_groups(SENSOR, NEW)["joined"] == ["Hall"]
    assert seen[0][1]["endpoint"] == 1


def test_rejoin_does_not_guess_between_several_endpoints(tracker, monkeypatch):
    send(
        tracker,
        "bridge/devices",
        [z2m_device(SENSOR, "Lamp", endpoints=eps(3)), z2m_device(NEW, "New", endpoints=eps(1, 2))],
    )
    send(tracker, "bridge/groups", groups((1, "Hall", [(SENSOR, 3)])))
    seen = requests(tracker, monkeypatch)

    result = tracker.rejoin_groups(SENSOR, NEW)

    assert seen == [] and result["unfit"] == ["Hall"]


def test_rejoin_reports_a_failure(tracker, monkeypatch):
    send(
        tracker,
        "bridge/devices",
        [z2m_device(SENSOR, "Lamp", endpoints=eps(1)), z2m_device(NEW, "New", endpoints=eps(1))],
    )
    send(tracker, "bridge/groups", groups((1, "Hall", [(SENSOR, 1)])))
    requests(tracker, monkeypatch, {"status": "error", "error": "Device didn't respond"})

    result = tracker.rejoin_groups(SENSOR, NEW)

    assert not result["ok"] and result["failed"][0]["name"] == "Hall"
