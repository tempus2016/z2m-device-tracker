"""The tracker side of the binding helper: endpoint clusters kept, views cached, sent to the page."""

from __future__ import annotations

import json

from conftest import PLUG, ROUTER_A, SENSOR, coordinator, send, z2m_device

ON, LEVEL = "genOnOff", "genLevelCtrl"


def endpoints(**eps):
    """eps: ep -> (inputs, outputs)."""
    return {
        ep.lstrip("e"): {"bindings": [], "clusters": {"input": list(i), "output": list(o)}}
        for ep, (i, o) in eps.items()
    }


def remote():
    return z2m_device(SENSOR, "Remote", endpoints=endpoints(e1=((), (ON, LEVEL))))


def lamp(ieee=PLUG, name="Lamp", ep="e1", inputs=(ON, LEVEL)):
    return z2m_device(ieee, name, "Router", endpoints=endpoints(**{ep: (inputs, ())}))


def devices_of(tracker):
    return {d["ieee"]: d for d in json.loads(tracker.snapshot_json())["devices"]}


def test_snapshot_carries_binding_summary_only(tracker):
    send(tracker, "bridge/devices", [coordinator(), remote(), lamp()])
    summary = devices_of(tracker)[SENSOR]["binding"]
    assert summary == {"sends": True, "group_only": False, "sources": [{"ep": "1", "name": None}], "can": 1}


def test_binding_view_gives_full_targets(tracker):
    send(tracker, "bridge/devices", [coordinator(), remote(), lamp()])
    view = tracker.binding_view(SENSOR)
    assert [t["target"] for t in view["targets"]] == [PLUG]
    assert view["targets"][0]["pairs"][0]["offer"] == [ON, LEVEL]
    assert tracker.binding_view("0xnot-a-device") is None


def test_snapshot_stays_small_on_a_big_network(tracker):
    remotes = [
        z2m_device(f"0x00000000000a{n:04x}", f"Remote {n}", endpoints=endpoints(e1=((), (ON, LEVEL)), e2=((), (ON,))))
        for n in range(40)
    ]
    lights = [lamp(f"0x00000000000b{n:04x}", f"Light {n}") for n in range(160)]
    send(tracker, "bridge/devices", [coordinator(), *remotes, *lights])
    sizes = [len(json.dumps(d["binding"])) for d in devices_of(tracker).values() if "binding" in d]
    assert max(sizes) < 300


def test_binding_view_cache_follows_revision(tracker):
    send(tracker, "bridge/devices", [coordinator(), remote(), lamp()])
    first = tracker.binding_views()
    assert tracker.binding_views() is first
    send(tracker, "bridge/devices", [coordinator(), remote(), lamp(), lamp(ROUTER_A, "Second lamp")])
    assert [t["target"] for t in tracker.binding_views()[SENSOR]["targets"]] == [PLUG, ROUTER_A]


def test_group_members_use_member_endpoints(tracker):
    double = z2m_device(PLUG, "Double", "Router", endpoints=endpoints(e1=((ON,), ()), e2=((ON, LEVEL), ())))
    send(tracker, "bridge/devices", [coordinator(), remote(), double])
    send(
        tracker,
        "bridge/groups",
        [{"id": 5, "friendly_name": "Lights", "members": [{"ieee_address": PLUG, "endpoint": 2}]}],
    )
    group = tracker.binding_views()[SENSOR]["targets"][0]
    assert group["target"] == "group:5"
    assert group["pairs"][0]["offer"] == [ON, LEVEL]
