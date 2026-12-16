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


def test_snapshot_carries_binding_view(tracker):
    send(tracker, "bridge/devices", [coordinator(), remote(), lamp()])
    view = devices_of(tracker)[SENSOR]["binding"]
    assert view["sends"] is True
    assert [t["target"] for t in view["targets"]] == [PLUG]
    assert view["targets"][0]["pairs"][0]["offer"] == [ON, LEVEL]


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
