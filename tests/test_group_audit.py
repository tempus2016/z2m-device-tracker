"""Groups and scenes check: Zigbee2MQTT groups out of step with the device list (Network > Groups)."""

from __future__ import annotations

import group_audit
from conftest import send, z2m_device

BULB_LOUNGE = "0xf00dcafe00000001"
BULB_HALL = "0xf00dcafe00000002"
PLUG_HALL = "0xf00dcafe00000003"
REMOTE = "0xf00dcafe00000004"
GONE = "0xf00dcafe000000ff"
OK = {"status": "ok", "data": {}}


def rec(name: str, status: str = "active", **extra) -> dict:
    return {"status": status, "name": name, **extra}


def io(*clusters: str) -> dict:
    return {"1": {"in": set(clusters), "out": set(), "name": None}}


# ------------------------------------------------------------------ pure comparisons


def test_member_missing_from_the_device_list_is_flagged_once():
    names = {"1": "Sim Lounge"}
    members = {"1": [(BULB_LOUNGE, 1), (GONE, 1), (GONE, 2)]}
    found = group_audit.gone_members(names, members, {BULB_LOUNGE: rec("Sim Bulb Lounge")})
    assert [(f["kind"], f["ieee"], f["name"], f["group_name"], f["action"]) for f in found] == [
        ("member_gone", GONE, GONE, "Sim Lounge", "remove_member")
    ]


def test_member_marked_removed_is_flagged_by_name():
    devices = {BULB_HALL: rec("Sim Bulb Hall", status="removed")}
    found = group_audit.gone_members({"2": "Sim Hall"}, {"2": [(BULB_HALL, 1)]}, devices)
    assert [(f["ieee"], f["name"]) for f in found] == [(BULB_HALL, "Sim Bulb Hall")]


def test_active_members_are_not_flagged():
    devices = {BULB_HALL: rec("Sim Bulb Hall")}
    assert group_audit.gone_members({"2": "Sim Hall"}, {"2": [(BULB_HALL, 1)]}, devices) == []


def test_member_without_scenes_cluster_in_a_group_with_scenes():
    names = {"2": "Sim Hall"}
    members = {"2": [(BULB_HALL, 1), (PLUG_HALL, 1)]}
    devices = {BULB_HALL: rec("Sim Bulb Hall"), PLUG_HALL: rec("Sim Plug Hall")}
    clusters = {BULB_HALL: io("genOnOff", "genScenes"), PLUG_HALL: io("genOnOff", "genGroups")}
    found = group_audit.members_without_scenes(names, members, {"2": ["Evening"]}, devices, clusters)
    assert [(f["kind"], f["ieee"], f["scenes"], f["action"]) for f in found] == [
        ("member_no_scenes", PLUG_HALL, ["Evening"], None)
    ]


def test_no_scene_finding_without_scenes_or_without_published_clusters():
    names = {"2": "Sim Hall"}
    members = {"2": [(PLUG_HALL, 1), (BULB_HALL, None)]}
    devices = {PLUG_HALL: rec("Sim Plug Hall"), BULB_HALL: rec("Sim Bulb Hall")}
    # The group has no scenes.
    assert group_audit.members_without_scenes(names, members, {"2": []}, devices, {PLUG_HALL: io("genOnOff")}) == []
    # Zigbee2MQTT published no clusters for the endpoint, or no endpoint for the member: say nothing.
    for clusters in ({}, {PLUG_HALL: {"1": {"in": set(), "out": set(), "name": None}}}, {PLUG_HALL: io()}):
        assert group_audit.members_without_scenes(names, members, {"2": ["Evening"]}, devices, clusters) == []


def test_binding_to_a_group_that_is_gone_current_or_lost_once_per_group():
    devices = {
        REMOTE: rec(
            "Sim Remote Hall",
            bindings=[
                {"key": "1:genOnOff>group:7", "target": "group:7"},
                {"key": "1:genLevelCtrl>group:7", "target": "group:7"},
                {"key": "1:genOnOff>group:2", "target": "group:2"},
                {"key": f"1:genOnOff>{GONE}/1", "target": f"{GONE}/1"},
            ],
            lost_bindings=[{"key": "1:genOnOff>group:9", "target": "group:9"}, "junk"],
        ),
        BULB_HALL: rec("Sim Bulb Hall", status="removed", bindings=[{"key": "x", "target": "group:7"}]),
    }
    found = group_audit.bindings_to_missing_groups({"2": "Sim Hall"}, devices)
    assert [(f["kind"], f["ieee"], f["group"], f["action"]) for f in found] == [
        ("binding_group_gone", REMOTE, "7", None),
        ("binding_group_gone", REMOTE, "9", None),
    ]


def test_empty_group():
    found = group_audit.empty_groups({"1": "Sim Lounge", "3": "Sim Spare"}, {"1": [(BULB_LOUNGE, 1)], "3": []})
    assert [(f["kind"], f["group_name"], f["ieee"]) for f in found] == [("group_empty", "Sim Spare", None)]


def test_audit_counts_members_and_is_empty_when_in_step():
    names = {"1": "Sim Lounge", "2": "Sim Hall"}
    members = {"1": [(BULB_LOUNGE, 1), (GONE, 1)], "2": [(BULB_HALL, 1), (PLUG_HALL, 1)]}
    devices = {
        BULB_LOUNGE: rec("Sim Bulb Lounge"),
        BULB_HALL: rec("Sim Bulb Hall"),
        PLUG_HALL: rec("Sim Plug Hall"),
    }
    clusters = {PLUG_HALL: io("genOnOff"), BULB_HALL: io("genScenes")}
    result = group_audit.audit(names, members, {"2": ["Evening"]}, devices, clusters)
    assert [f["kind"] for f in result["findings"]] == ["member_gone", "member_no_scenes"]
    assert (result["members"], result["total"]) == (2, 4)

    members["1"] = [(BULB_LOUNGE, 1)]
    clusters[PLUG_HALL] = io("genOnOff", "genScenes")
    assert group_audit.audit(names, members, {"2": ["Evening"]}, devices, clusters) == {
        "findings": [],
        "members": 0,
        "total": 3,
    }


# ------------------------------------------------------------------ through the tracker


def eps(*clusters: str) -> dict:
    return {"1": {"clusters": {"input": list(clusters), "output": []}, "bindings": []}}


def group(gid: int, name: str, members: list[str], scenes: list[str] | None = None) -> dict:
    return {
        "id": gid,
        "friendly_name": name,
        "scenes": [{"id": n, "name": s} for n, s in enumerate(scenes or [], 1)],
        "members": [{"ieee_address": i, "endpoint": 1} for i in members],
    }


def _network(tracker):
    send(
        tracker,
        "bridge/devices",
        [
            z2m_device(BULB_LOUNGE, "Sim Bulb Lounge", "Router", endpoints=eps("genOnOff", "genScenes")),
            z2m_device(PLUG_HALL, "Sim Plug Hall", "Router", endpoints=eps("genOnOff")),
        ],
    )
    send(
        tracker,
        "bridge/groups",
        [
            group(1, "Sim Lounge", [BULB_LOUNGE, GONE]),
            group(2, "Sim Hall", [PLUG_HALL], ["Evening"]),
            group(3, "Sim Spare", []),
        ],
    )


def test_tracker_audit_and_snapshot(tracker):
    assert tracker.group_audit() == {"findings": [], "nets": {}}
    _network(tracker)
    result = tracker.group_audit()
    assert [(f["kind"], f["instance"], f["group_name"], f["name"]) for f in result["findings"]] == [
        ("member_gone", "zigbee2mqtt", "Sim Lounge", GONE),
        ("member_no_scenes", "zigbee2mqtt", "Sim Hall", "Sim Plug Hall"),
        ("group_empty", "zigbee2mqtt", "Sim Spare", None),
    ]
    assert result["nets"] == {"zigbee2mqtt": {"members": 2, "total": 3}}
    # A view only: no health check comes from it.
    assert not [i for i in tracker._group_issues(0) if i["kind"] != "group_member_offline"]


def test_tracker_in_step_shows_nothing(tracker):
    send(tracker, "bridge/devices", [z2m_device(BULB_LOUNGE, "Sim Bulb Lounge", "Router", endpoints=eps("genScenes"))])
    send(tracker, "bridge/groups", [group(1, "Sim Lounge", [BULB_LOUNGE], ["Evening"])])
    assert tracker.group_audit()["findings"] == []


def test_remove_member_sends_one_request_only_for_a_flagged_member(tracker, monkeypatch):
    _network(tracker)
    seen = []
    monkeypatch.setattr(
        tracker, "request", lambda base, path, payload, timeout=30.0: seen.append((path, payload)) or OK
    )

    refused = tracker.remove_group_member("zigbee2mqtt", "1", BULB_LOUNGE)
    assert refused["ok"] is False and refused["refused"] is True
    assert tracker.remove_group_member("nope", "1", GONE)["refused"] is True
    assert tracker.remove_group_member("zigbee2mqtt", "2", GONE)["refused"] is True
    assert seen == []

    assert tracker.remove_group_member("zigbee2mqtt", "1", GONE) == {"ok": True, "group": "Sim Lounge"}
    assert seen == [
        (
            "group/members/remove",
            {"group": "Sim Lounge", "device": GONE, "endpoint": 1, "skip_disable_reporting": True},
        )
    ]


def test_remove_member_reports_what_zigbee2mqtt_answered(tracker, monkeypatch):
    _network(tracker)
    monkeypatch.setattr(tracker, "request", lambda *a, **k: {"status": "error", "error": "Device does not exist"})
    result = tracker.remove_group_member("zigbee2mqtt", "1", GONE)
    assert result["ok"] is False and "refused" not in result and result["error"]
