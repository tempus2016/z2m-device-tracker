"""Bind and unbind from Shepherd: server-side checks, the Zigbee2MQTT requests, and no false binding_lost."""

from __future__ import annotations

import ast
from pathlib import Path

from conftest import COORD, PLUG, SENSOR, coordinator, events_of, send, z2m_device

ROOT = Path(__file__).resolve().parents[1]
ON, LEVEL, COLOUR = "genOnOff", "genLevelCtrl", "lightingColorCtrl"
OK = {"status": "ok", "data": {"failed": []}}


def remote(*bindings):
    return z2m_device(
        SENSOR,
        "Remote",
        endpoints={
            "1": {
                "bindings": [
                    {"cluster": c, "target": {"type": "endpoint", "ieee_address": t, "endpoint": e}}
                    for c, t, e in bindings
                ],
                "clusters": {"input": ["genBasic"], "output": [ON, LEVEL, COLOUR]},
            }
        },
    )


def lamp():
    return z2m_device(
        PLUG,
        "Lamp",
        "Router",
        endpoints={"11": {"bindings": [], "clusters": {"input": [ON, LEVEL, COLOUR], "output": []}}},
    )


def setup(tracker, *bindings, groups=True):
    send(tracker, "bridge/devices", [coordinator(), remote(*bindings), lamp()])
    if groups:
        send(
            tracker,
            "bridge/groups",
            [{"id": 5, "friendly_name": "Downstairs", "members": [{"ieee_address": PLUG, "endpoint": 11}]}],
        )


def recorder(tracker, answer=OK, before=None):
    calls = []

    def fake_request(base_topic, path, payload, timeout=30.0):
        calls.append((path, payload, timeout))
        if before:
            before()
        if isinstance(answer, Exception):
            raise answer
        return answer

    tracker.request = fake_request
    return calls


def test_bind_sends_group_by_friendly_name(tracker):
    setup(tracker)
    calls = recorder(tracker)
    assert tracker.bind(SENSOR, "group:5", "1", None, [ON, LEVEL]) == {"ok": True, "error": None}
    assert calls == [
        ("device/bind", {"from": SENSOR, "from_endpoint": 1, "to": "Downstairs", "clusters": [ON, LEVEL]}, 30)
    ]


def test_bind_sends_device_with_endpoints(tracker):
    setup(tracker)
    calls = recorder(tracker)
    assert tracker.bind(SENSOR, PLUG, "1", "11", [ON])["ok"] is True
    assert calls[0][1] == {"from": SENSOR, "from_endpoint": 1, "to": PLUG, "to_endpoint": 11, "clusters": [ON]}


def test_bind_refuses_unoffered_cluster_without_sending(tracker):
    setup(tracker)
    calls = recorder(tracker)
    result = tracker.bind(SENSOR, PLUG, "1", "11", ["genPowerCfg"])
    assert result["ok"] is False and result["refused"] is True
    assert calls == []


def test_bind_refuses_target_that_went_away(tracker):
    setup(tracker)
    send(tracker, "bridge/groups", [])
    calls = recorder(tracker)
    result = tracker.bind(SENSOR, "group:5", "1", None, [ON])
    assert result["ok"] is False
    assert result["error"] == "That device or group can no longer be controlled by Remote"
    assert calls == []


def test_bind_partial_failure_is_failure(tracker):
    setup(tracker)
    recorder(tracker, {"status": "ok", "data": {"failed": [LEVEL]}})
    result = tracker.bind(SENSOR, PLUG, "1", "11", [ON, LEVEL])
    assert result["ok"] is False
    assert "Brightness" in result["error"]


def test_bind_when_mqtt_down(tracker):
    setup(tracker)
    recorder(tracker, RuntimeError("MQTT is not connected"))
    assert tracker.bind(SENSOR, PLUG, "1", "11", [ON]) == {"ok": False, "error": "MQTT is not connected"}


def test_unbind_refuses_coordinator(tracker):
    setup(tracker, ("genPowerCfg", COORD, 1))
    calls = recorder(tracker)
    result = tracker.unbind(SENSOR, f"{COORD}/1", "1")
    assert result["ok"] is False and result["refused"] is True
    assert calls == []


def test_unbind_sends_all_clusters_of_the_pairing(tracker):
    setup(tracker, (ON, PLUG, 11), (LEVEL, PLUG, 11))
    calls = recorder(tracker)
    assert tracker.unbind(SENSOR, f"{PLUG}/11", "1")["ok"] is True
    assert calls[0][:2] == (
        "device/unbind",
        {"from": SENSOR, "from_endpoint": 1, "to": PLUG, "to_endpoint": 11, "clusters": [ON, LEVEL]},
    )


def test_unbind_refuses_missing_binding(tracker):
    setup(tracker)
    calls = recorder(tracker)
    assert tracker.unbind(SENSOR, f"{PLUG}/11", "1")["ok"] is False
    assert calls == []


def test_unbind_marked_before_devices_republish(tracker, clock):
    setup(tracker, (ON, PLUG, 11))
    clock.advance(60)
    recorder(tracker, before=lambda: send(tracker, "bridge/devices", [coordinator(), remote(), lamp()]))
    assert tracker.unbind(SENSOR, f"{PLUG}/11", "1")["ok"] is True
    assert tracker.data["devices"][SENSOR]["lost_bindings"] == []
    assert [e["kind"] for e in events_of(tracker)][-1] == "unbound"


def test_unbind_failure_clears_mark(tracker):
    setup(tracker, (ON, PLUG, 11))
    recorder(tracker, {"status": "error", "error": "timeout"})
    assert tracker.unbind(SENSOR, f"{PLUG}/11", "1")["ok"] is False
    assert SENSOR not in tracker._unbinds


def test_unbind_mqtt_down_clears_mark(tracker):
    setup(tracker, (ON, PLUG, 11))
    recorder(tracker, RuntimeError("MQTT is not connected"))
    assert tracker.unbind(SENSOR, f"{PLUG}/11", "1") == {"ok": False, "error": "MQTT is not connected"}
    assert SENSOR not in tracker._unbinds


def test_routes_registered():
    tree = ast.parse((ROOT / "z2m_tracker/app/routes_devices.py").read_text(encoding="utf-8"))
    funcs = {n.name: n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)}
    for name, path in (("_post_bind", "/api/bind"), ("_post_unbind", "/api/unbind")):
        assert [ast.unparse(d) for d in funcs[name].decorator_list] == [f"post('{path}')"]


def test_binding_get_route_wired():
    source = (ROOT / "z2m_tracker/app/web_server.py").read_text(encoding="utf-8")
    assert 'path == "/api/binding"' in source
    assert "tracker.binding_view(" in source


def test_bind_refuses_group_without_a_name(tracker):
    setup(tracker)
    tracker.groups["zigbee2mqtt"]["5"] = ""
    calls = recorder(tracker)
    result = tracker.bind(SENSOR, "group:5", "1", None, [ON])
    assert result["ok"] is False and result["refused"] is True
    assert calls == []


def test_bind_without_an_answer_says_to_check_again(tracker):
    setup(tracker)
    recorder(tracker, None)
    result = tracker.bind(SENSOR, PLUG, "1", "11", [ON])
    assert result["ok"] is False
    assert "check again in a minute" in result["error"]
