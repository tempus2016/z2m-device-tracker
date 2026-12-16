"""Bindings to a device removed from Zigbee2MQTT: kept apart from lost bindings, raised as their own
check, and cleared with a raw ZDO Unbind_req because Zigbee2MQTT's device/unbind needs a known target."""

from __future__ import annotations

from datetime import datetime, timezone

import binding as binding_engine
import health
from conftest import COORD, PLUG, ROUTER_A, SENSOR, START, coordinator, events_of, send, z2m_device

COORD_NEW = "0x00124b0000c00002"
START_ISO = datetime.fromtimestamp(START - 60, tz=timezone.utc).isoformat()
BIND_KINDS = {"bound to removed device", "binding removed", "binding restored", "binding added"}


def remote(*targets: tuple[str, str]) -> dict:
    bindings = [
        {"cluster": cluster, "target": {"type": "endpoint", "ieee_address": target, "endpoint": 1}}
        for cluster, target in targets
    ]
    return z2m_device(SENSOR, "Switch", network_address=0x1234, endpoints={"1": {"bindings": bindings}})


def listing(*targets, lamp=True, coord=COORD):
    devices = [coordinator(coord), remote(*targets), z2m_device(ROUTER_A, "Plug", "Router")]
    if lamp:
        devices.append(z2m_device(PLUG, "Lamp", "Router"))
    return devices


def test_removed_target_is_not_a_lost_binding(tracker, clock):
    send(tracker, "bridge/devices", listing(("genOnOff", PLUG), ("genLevelCtrl", PLUG)))
    clock.advance(minutes=1)
    # Lamp removed: Zigbee2MQTT drops it from the list and leaves the bindings to it out too.
    send(tracker, "bridge/devices", listing(lamp=False))
    rec = tracker.data["devices"][SENSOR]
    assert rec["lost_bindings"] == []
    assert [(b["label"], b["removed_at"]) for b in rec["removed_target_bindings"]] == [
        ("genLevelCtrl → Lamp", clock.iso()),
        ("genOnOff → Lamp", clock.iso()),
    ]
    assert [e["kind"] for e in events_of(tracker) if e["kind"] in BIND_KINDS] == ["bound to removed device"]


def test_binding_removed_while_target_stays_is_still_lost(tracker):
    send(tracker, "bridge/devices", listing(("genOnOff", PLUG)))
    send(tracker, "bridge/devices", listing())
    rec = tracker.data["devices"][SENSOR]
    assert [b["label"] for b in rec["lost_bindings"]] == ["genOnOff → Lamp"]
    assert rec["removed_target_bindings"] == []


def test_new_coordinator_address_stays_lost(tracker):
    send(tracker, "bridge/devices", listing(("genPowerCfg", COORD)))
    send(tracker, "bridge/devices", listing(coord=COORD_NEW))
    rec = tracker.data["devices"][SENSOR]
    assert [b["coordinator"] for b in rec["lost_bindings"]] == [True]
    assert rec["removed_target_bindings"] == []


def test_target_paired_again_brings_them_back(tracker):
    send(tracker, "bridge/devices", listing(("genOnOff", PLUG)))
    send(tracker, "bridge/devices", listing(lamp=False))
    send(tracker, "bridge/devices", listing(("genOnOff", PLUG)))
    rec = tracker.data["devices"][SENSOR]
    assert rec["removed_target_bindings"] == []
    assert rec["lost_bindings"] == []
    assert [e["kind"] for e in events_of(tracker) if e["kind"] in BIND_KINDS] == [
        "bound to removed device",
        "binding restored",
    ]


def test_health_check():
    rec = {
        "ieee": SENSOR,
        "type": "EndDevice",
        "status": "active",
        "availability": "online",
        "last_seen": START_ISO,
        "interview_state": "SUCCESSFUL",
        "readings": {},
        "battery": 90,
        "muted": {},
        "removed_target_bindings": [{"key": "1:genOnOff>0x1/1", "label": "genOnOff → Lamp"}],
    }
    issues = [i for i in health.device_issues(rec, {}, {}, START, []) if i["kind"] == "binding_removed_target"]
    assert len(issues) == 1
    assert issues[0]["msg"] == "binding_removed_target"
    assert "1 binding still points at a device that was removed: genOnOff → Lamp" in issues[0]["detail"]


def test_cluster_ids():
    assert binding_engine.cluster_id("genOnOff") == 6
    assert binding_engine.cluster_id("lightingColorCtrl") == 0x300
    assert binding_engine.cluster_id("64529") == 64529
    assert binding_engine.cluster_id("0xfc11") == 0xFC11
    assert binding_engine.cluster_id("mystery") is None


def orphaned(tracker):
    send(tracker, "bridge/devices", listing(("genOnOff", PLUG), ("genLevelCtrl", PLUG)))
    send(tracker, "bridge/devices", listing(lamp=False))
    return tracker.data["devices"][SENSOR]


def fake(tracker, answers):
    calls = []

    def request(base_topic, path, payload, timeout=30.0):
        calls.append((path, payload))
        return answers.pop(0)

    tracker.request = request
    return calls


def test_clear_sends_zdo_unbind(tracker):
    rec = orphaned(tracker)
    key = rec["removed_target_bindings"][1]["key"]
    calls = fake(tracker, [{"status": "ok", "data": [0, None]}])
    result = tracker.clear_removed_target_bindings(SENSOR, [key])
    assert result == {"ok": True, "cleared": 1, "error": None}
    path, payload = calls[0]
    assert path == "action"
    params = payload["params"]
    assert payload["action"] == "raw"
    assert (params["profile_id"], params["cluster_key"], params["network_address"]) == (0, 0x22, 0x1234)
    assert params["zdo_params"] == [SENSOR, 1, 6, 3, PLUG, 0, 1]
    assert [b["cluster"] for b in rec["removed_target_bindings"]] == ["genLevelCtrl"]
    assert events_of(tracker, "bindings cleared")[0]["detail"] == "1 of 1 removed"


def test_no_entry_counts_as_cleared(tracker):
    rec = orphaned(tracker)
    fake(tracker, [{"status": "ok", "data": [0x88, None]}, {"status": "error", "error": "Status 'NO_ENTRY'"}])
    assert tracker.clear_removed_target_bindings(SENSOR)["cleared"] == 2
    assert rec["removed_target_bindings"] == []


def test_refusal_and_silence_keep_them(tracker):
    rec = orphaned(tracker)
    fake(tracker, [{"status": "ok", "data": [0x84, None]}, None])
    result = tracker.clear_removed_target_bindings(SENSOR)
    assert result["ok"] is False
    assert result["cleared"] == 0
    assert "0x84" in result["error"]
    assert len(rec["removed_target_bindings"]) == 2
    assert events_of(tracker, "clearing bindings failed")


def test_nothing_to_clear_is_refused(tracker):
    send(tracker, "bridge/devices", listing())
    result = tracker.clear_removed_target_bindings(SENSOR)
    assert result["refused"] is True
