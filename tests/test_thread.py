"""The Thread view for Matter: networks, border routers and the two checks.

The payloads are shaped like Home Assistant's: `matter/network_topology` (matter-python-client's
NetworkTopology, plus `ha_device_id`), `thread/list_datasets` and `thread/discover_routers` events.
Every name is invented."""

from __future__ import annotations

import json
import threading

import health
import sources
import thread
from matter import MATTER_INSTANCE, MatterSource, device_key

HOME = "e60fc7c186212ce5"
SPEAKER = "1122334455667788"


def device(node: int, name: str) -> dict:
    return {
        "id": f"dev-{node}",
        "name": name,
        "name_by_user": None,
        "manufacturer": "Sim",
        "model": "Sim model",
        "config_entries": ["entry-matter"],
        "identifiers": [["matter", f"deviceid_174044377A109B9A-{node:016X}-MatterNodeDevice"]],
        "disabled_by": None,
    }


PLUG, BULB, SENSOR, BUTTON, CAMERA = (
    device(1, "Sim Lounge Plug"),
    device(2, "Sim Hall Bulb"),
    device(3, "Sim Window Sensor"),
    device(4, "Sim Desk Button"),
    device(5, "Sim Wi-Fi Camera"),
)
DEVICES = [PLUG, BULB, SENSOR, BUTTON, CAMERA]
KEYS = {n: device_key(d) for n, d in enumerate(DEVICES, start=1)}


def node(node_id: int, xpan: str | None = HOME, name: str | None = "Sim-Home", **extra) -> dict:
    """A Matter node of the topology, with every field the Matter server sends."""
    return {
        "id": f"matter_{node_id}",
        "kind": "matter",
        "network_type": "thread",
        "node_id": node_id,
        "role": "router",
        "available": True,
        "is_bridge": False,
        "ext_address": f"00000000000000{node_id:02x}",
        "rloc16": 1024 * node_id,
        "ext_pan_id": xpan,
        "network_name": name,
        "ssid": None,
        "bssid": None,
        "host_name": None,
        "vendor_name": None,
        "model_name": None,
        "last_seen": 1780000000,
        "ha_device_id": f"dev-{node_id}",
        **extra,
    }


def border_node(ext: str, xpan: str = HOME, name: str = "Sim-Home", host: str = "Sim Hub") -> dict:
    return {
        **node(0, xpan, name),
        "id": f"br_{ext}",
        "kind": "border_router",
        "node_id": None,
        "role": "leader",
        "available": None,
        "ext_address": ext,
        "host_name": host,
        "vendor_name": "Sim Vendor",
        "model_name": "Sim Hub 2",
        "ha_device_id": None,
    }


WIFI_NODE = node(5, None, None, network_type="wifi", role=None, ext_address=None, rloc16=None, ssid="Sim-WiFi")


def topology(*nodes: dict) -> dict:
    return {"collected_at": 1780000000, "nodes": list(nodes), "connections": []}


def discovered(ext: str, xpan: str = HOME, name: str = "Sim-Home", instance: str = "Sim Hub #0BBF", **extra) -> dict:
    """A thread/discover_routers event, as in core's tests/components/thread/test_websocket_api.py."""
    return {
        "type": "router_discovered",
        "key": ext,
        "data": {
            "instance_name": instance,
            "addresses": ["192.0.2.15"],
            "border_agent_id": "230c6a1ac57f6f4be262acf32e5ef52c",
            "brand": None,
            "extended_address": ext,
            "extended_pan_id": xpan,
            "model_name": "Sim Hub 2",
            "network_name": name,
            "server": "sim-hub.local.",
            "thread_version": "1.3.0",
            "unconfigured": None,
            "vendor_name": "Sim Vendor",
            **extra,
        },
    }


def routers(*events: dict) -> dict:
    out: dict = {}
    for event in events:
        thread.apply_router_event(out, event)
    return out


DATASETS = {
    "datasets": [
        {
            "channel": 15,
            "created": "2026-06-01T12:00:00+00:00",
            "dataset_id": "01HSIM",
            "extended_pan_id": HOME.upper(),
            "network_name": "Sim-Home",
            "pan_id": "1234",
            "preferred": True,
            "preferred_border_agent_id": None,
            "preferred_extended_address": None,
            "source": "Sim",
        }
    ]
}
HUB, HUB2, SPK = "aeeb2f594b570bbf", "aeeb2f594b570bc0", "aeeb2f594b570bc1"
ONE_NET = topology(node(1), node(2), node(3), border_node(HUB), WIFI_NODE)
TWO_NETS = topology(node(1), node(2), node(3), node(4, SPEAKER, "SimSpeaker-4f2a"), WIFI_NODE)


def kinds(view: dict) -> list[str]:
    return [i["kind"] for i in thread.issues(view)]


def test_ids_read_the_same_however_they_are_spelled():
    assert thread.norm_hex("E60FC7C186212CE5") == thread.norm_hex("0xe60fc7c186212ce5") == HOME
    assert thread.norm_hex("e6:0f:c7:c1:86:21:2c:e5") == HOME
    assert thread.norm_hex(0xE60FC7C186212CE5) == HOME
    assert thread.norm_hex("Sim-Home") is None and thread.norm_hex(None) is None


def test_one_network_with_two_border_routers_is_fine():
    view = thread.build_view(ONE_NET, KEYS, DATASETS, routers(discovered(HUB), discovered(HUB2)), thread.OK)
    assert [(n["name"], n["channel"], len(n["devices"]), n["border_routers"]) for n in view["networks"]] == [
        ("Sim-Home", 15, 3, 2)
    ]
    assert view["networks"][0]["devices"] == sorted(KEYS[n] for n in (1, 2, 3))
    assert view["networks"][0]["preferred"] is True
    assert kinds(view) == []


def test_border_routers_merge_discovery_and_topology():
    view = thread.build_view(ONE_NET, KEYS, DATASETS, routers(discovered(HUB), discovered(HUB2)), thread.OK)
    rows = {r["id"]: r for r in view["border_routers"]}
    assert set(rows) == {HUB, HUB2}
    # The topology's host name is the display label; vendor, model and network come from either.
    assert rows[HUB]["name"] == "Sim Hub" and rows[HUB2]["name"] == "Sim Hub #0BBF"
    assert (rows[HUB]["vendor"], rows[HUB]["model"], rows[HUB]["network"]) == ("Sim Vendor", "Sim Hub 2", HOME)
    assert rows[HUB]["online"] is True and rows[HUB]["ieee"] is None
    # No addresses reach the view.
    assert "addresses" not in rows[HUB] and "192.0.2.15" not in json.dumps(view)


def test_one_network_with_one_border_router():
    view = thread.build_view(ONE_NET, KEYS, DATASETS, routers(discovered(HUB)), thread.OK)
    found = thread.issues(view)
    assert [(i["kind"], i["severity"], i["key"]) for i in found] == [
        ("thread_single_border_router", "info", "thread_single_border_router:matter")
    ]
    issue = found[0]
    assert issue["ieee"] == "network:matter" and issue["instance"] == MATTER_INSTANCE
    assert issue["params"] == {"n": 1, "names": "Sim-Home", "router": "Sim Hub", "devices": 3}
    assert "Sim-Home has one border router, Sim Hub." in issue["detail"] and "3 devices" in issue["detail"]
    assert thread.issues(view, {"thread_single_border_router"}) == []


def test_a_border_router_no_longer_seen_does_not_count():
    known = routers(discovered(HUB), discovered(HUB2))
    thread.apply_router_event(known, {"type": "router_removed", "key": HUB2})
    view = thread.build_view(ONE_NET, KEYS, DATASETS, known, thread.OK)
    assert {r["id"]: r["online"] for r in view["border_routers"]} == {HUB: True, HUB2: False}
    assert view["networks"][0]["border_routers"] == 1
    assert kinds(view) == ["thread_single_border_router"]


def test_two_networks_are_a_split_named_once():
    both = routers(
        discovered(HUB), discovered(HUB2), discovered(SPK, SPEAKER, "SimSpeaker-4f2a", "Sim Speaker"), discovered(HUB)
    )
    view = thread.build_view(TWO_NETS, KEYS, DATASETS, both, thread.OK)
    assert [(n["name"], len(n["devices"]), n["channel"]) for n in view["networks"]] == [
        ("Sim-Home", 3, 15),
        ("SimSpeaker-4f2a", 1, None),  # no dataset for it in Home Assistant: channel not known
    ]
    found = thread.issues(view)
    assert [(i["kind"], i["severity"]) for i in found] == [
        ("thread_split", "warning"),
        ("thread_single_border_router", "info"),
    ]
    split = found[0]
    assert split["key"] == "thread_split:matter" and split["ieee"] == "network:matter"
    assert split["params"] == {"n": 2, "names": "Sim-Home (3), SimSpeaker-4f2a (1)"}
    assert found[1]["params"]["names"] == "SimSpeaker-4f2a" and found[1]["params"]["router"] == "Sim Speaker"
    assert kinds(view) == ["thread_split", "thread_single_border_router"]
    assert [i["kind"] for i in thread.issues(view, {"thread_split"})] == ["thread_single_border_router"]


def test_a_speaker_border_router_is_listed_but_is_not_a_device():
    view = thread.build_view(ONE_NET, KEYS, None, routers(discovered(SPK, instance="Sim Speaker")), thread.OK)
    assert [r["name"] for r in view["border_routers"]] == ["Sim Hub", "Sim Speaker"]
    assert all(r["ieee"] is None for r in view["border_routers"])
    listed = {key for n in view["networks"] for key in n["devices"]} | {r["ieee"] for r in view["no_link_data"]}
    assert listed == set(KEYS.values())


def test_a_matter_device_that_is_a_border_router_links_to_its_device():
    ext = "0000000000000001"  # node 1's extended address
    view = thread.build_view(topology(node(1)), KEYS, None, routers(discovered(ext)), thread.OK)
    assert [r["ieee"] for r in view["border_routers"]] == [KEYS[1]]


def test_a_network_without_devices_is_listed_but_no_split():
    view = thread.build_view(
        ONE_NET, KEYS, None, routers(discovered(HUB), discovered(SPK, SPEAKER, "Other")), thread.OK
    )
    assert [(n["name"], len(n["devices"])) for n in view["networks"]] == [("Sim-Home", 3), ("Other", 0)]
    assert "thread_split" not in kinds(view)


def test_an_unconfigured_border_router_does_not_count():
    two = routers(discovered(HUB), discovered(HUB2, unconfigured=True))
    view = thread.build_view(ONE_NET, KEYS, None, two, thread.OK)
    assert view["networks"][0]["border_routers"] == 1


def test_wifi_and_silent_nodes_are_no_link_data_never_guessed():
    quiet = node(3, None, None)  # on Thread, but reports no Thread diagnostics
    view = thread.build_view(topology(node(1), node(2), quiet, WIFI_NODE), KEYS, DATASETS, routers(), thread.OK)
    assert view["no_link_data"] == sorted(
        [
            {"ieee": KEYS[3], "reason": "none"},
            {"ieee": KEYS[4], "reason": "none"},  # not in the topology at all
            {"ieee": KEYS[5], "reason": "wifi"},
        ],
        key=lambda r: r["ieee"],
    )
    assert view["networks"][0]["devices"] == sorted([KEYS[1], KEYS[2]])
    assert kinds(view) == []  # no border router known: nothing claimed


def test_wifi_only_matter_has_no_networks_and_no_issues():
    view = thread.build_view(topology(WIFI_NODE), {5: KEYS[5]}, None, None, thread.MISSING)
    assert view["networks"] == [] and view["border_routers"] == []
    assert view["no_link_data"] == [{"ieee": KEYS[5], "reason": "wifi"}]
    assert kinds(view) == []


def test_without_the_thread_integration_networks_still_show_and_one_router_is_not_claimed():
    view = thread.build_view(ONE_NET, KEYS, None, None, thread.MISSING)
    assert view["integration"] == thread.MISSING and view["routers_listed"] is False
    assert [(n["name"], n["channel"], n["border_routers"]) for n in view["networks"]] == [("Sim-Home", None, 1)]
    # The topology's border router is listed, its state unknown.
    assert [(r["name"], r["online"]) for r in view["border_routers"]] == [("Sim Hub", None)]
    assert kinds(view) == []
    # A split needs only the topology.
    assert kinds(thread.build_view(TWO_NETS, KEYS, None, None, thread.MISSING)) == ["thread_split"]


def test_no_topology_gives_an_empty_view():
    view = thread.build_view(None, KEYS, None, None, None)
    assert view["topology"] is False and view["networks"] == []
    assert len(view["no_link_data"]) == len(KEYS)
    assert thread.issues(view) == [] and thread.issues(None) == []


# ------------------------------------------------------------------ reading Home Assistant


class _Ws:
    """Answers by request type the way Home Assistant's websocket would; a quiet socket times out."""

    def __init__(self, answers, clock):
        self.answers = answers
        self.clock = clock
        self.sent = []
        self.queue = []

    def send(self, text):
        message = json.loads(text)
        self.sent.append(message)
        for reply in self.answers[message["type"]](message):
            self.queue.append(json.dumps({"id": message["id"], **reply}))

    def recv(self):
        if not self.queue:
            self.clock[0] += 5
            raise TimeoutError("timed out")
        return self.queue.pop(0)


def ok(result):
    return [{"type": "result", "success": True, "result": result}]


def _source(make_tracker, monkeypatch, thread_answers):
    import matter as matter_module

    clock = [1000.0]
    monkeypatch.setattr(matter_module.time, "monotonic", lambda: clock[0])
    ws = _Ws(
        {
            "config_entries/get": lambda m: ok([{"entry_id": "entry-matter", "state": "loaded"}]),
            "config/device_registry/list": lambda m: ok(DEVICES),
            "config/entity_registry/list": lambda m: ok([]),
            "get_states": lambda m: ok([]),
            "matter/network_topology": lambda m: ok(ONE_NET),
            "unsubscribe_events": lambda m: ok(None),
            **thread_answers,
        },
        clock,
    )
    source = MatterSource(make_tracker(["matter"]), connect=lambda: None, stop_event=threading.Event())
    return source, ws, clock


def test_source_reads_datasets_and_border_routers(make_tracker, monkeypatch):
    # The first event comes before the subscription's own result.
    discover = lambda m: [{"type": "event", "event": discovered(HUB)}, *ok(None)]  # noqa: E731
    source, ws, clock = _source(
        make_tracker, monkeypatch, {"thread/list_datasets": lambda m: ok(DATASETS), "thread/discover_routers": discover}
    )
    source.read(ws)
    view = source.thread_view
    assert view["integration"] == thread.OK and view["networks"][0]["channel"] == 15
    assert [(r["name"], r["online"]) for r in view["border_routers"]] == [("Sim Hub", True)]
    sent = [m["type"] for m in ws.sent]
    assert sent.count("thread/discover_routers") == 1 and sent[-1] == "unsubscribe_events"
    assert ws.sent[-1]["subscription"] == next(m["id"] for m in ws.sent if m["type"] == "thread/discover_routers")
    # Not asked again on the next read, only after the refresh time.
    source.read(ws)
    assert [m["type"] for m in ws.sent].count("thread/discover_routers") == 1
    clock[0] += thread.REFRESH_SECONDS + 1
    ws.answers["thread/discover_routers"] = lambda m: ok(None)
    source.read(ws)
    # The border router found before and not now stays listed, as not seen.
    assert [(r["name"], r["online"]) for r in source.thread_view["border_routers"]] == [("Sim Hub", False)]


def test_source_carries_on_without_the_thread_integration(make_tracker, monkeypatch):
    unknown = lambda m: [{"type": "result", "success": False, "error": {"message": "Unknown command."}}]  # noqa: E731
    source, ws, clock = _source(make_tracker, monkeypatch, {"thread/list_datasets": unknown})
    devices, readings, nodes, topo = source.read(ws)
    assert len(devices) == 5 and topo == ONE_NET
    assert source.thread_view["integration"] == thread.MISSING
    assert source.thread_view["networks"][0]["name"] == "Sim-Home"
    source.apply(devices, readings, nodes, topo)
    assert len(source.tracker.data["devices"]) == 5
    # Another error reads as an error, not as missing.
    clock[0] += thread.REFRESH_SECONDS + 1
    ws.answers["thread/list_datasets"] = lambda m: [{"type": "result", "success": False, "error": {"message": "Boom"}}]
    source.read(ws)
    assert source.thread_view["integration"] == thread.ERROR


# ------------------------------------------------------------------ the tracker and the catalogue


def test_tracker_raises_and_drops_the_thread_issues(make_tracker):
    tracker = make_tracker(["zigbee2mqtt", "matter"])
    tracker.set_bridge_state(MATTER_INSTANCE, "online")
    snapshot = lambda t: (t.drop_snapshot(), json.loads(t.snapshot_json()))[1]  # noqa: E731
    assert snapshot(tracker)["thread"] is None
    tracker.thread_view = thread.build_view(TWO_NETS, KEYS, DATASETS, routers(discovered(HUB)), thread.OK)
    found = [i for i in tracker.evaluate_health()[0] if i["kind"].startswith("thread_")]
    assert [(i["kind"], i["name"]) for i in found] == [
        ("thread_split", "Matter network"),
        ("thread_single_border_router", "Matter network"),
    ]
    assert snapshot(tracker)["thread"]["networks"][0]["name"] == "Sim-Home"
    off = make_tracker(["zigbee2mqtt", "matter"], options={"disabled_checks": ["thread_split"]})
    off.set_bridge_state(MATTER_INSTANCE, "online")
    off.thread_view = tracker.thread_view
    assert [i["kind"] for i in off.evaluate_health()[0] if i["kind"].startswith("thread_")] == [
        "thread_single_border_router"
    ]
    assert snapshot(make_tracker(["zigbee2mqtt"]))["thread"] is None


def test_checks_are_listed_for_matter_only_and_do_not_notify():
    keys = [c[0] for c in health.CHECKS]
    for kind in ("thread_split", "thread_mesh_pieces", "thread_single_border_router"):
        assert kind in keys and kind in health.KIND_LABELS
        assert kind not in health.ALERT_KINDS and kind not in health.DEFAULT_NOTIFY
        for source in sources.REGISTRY.values():
            assert (kind in source.unused_checks) == (source.key != "matter")
    listed = lambda enabled: {c[0] for c in sources.usable_checks(health.CHECKS, enabled)}  # noqa: E731
    assert "thread_split" in listed({"z2m", "matter"})
    assert "thread_split" not in listed({"z2m", "zha", "wifi"})


# ------------------------------------------------------------ links to a border router (the Matter map's hubs)
def thread_link(a: str, b: str, ab: int | None = None, ba: int | None = None, network: str = "thread") -> dict:
    return {
        "source": a,
        "target": b,
        "network": network,
        "source_to_target": {"lqi": ab} if ab is not None else None,
        "target_to_source": {"lqi": ba} if ba is not None else None,
    }


def test_links_from_devices_to_their_border_router():
    # Every device talks straight to the border router: the network map has no links, these do.
    topo = topology(node(1), node(2), node(3), border_node(HUB), WIFI_NODE)
    topo["connections"] = [
        thread_link("matter_1", f"br_{HUB}", 120, 200),
        thread_link(f"br_{HUB}", "matter_2", 90),
        thread_link("matter_3", f"br_{HUB}"),
        thread_link("matter_1", "matter_2", 150),  # device to device: the network map's job
        thread_link("matter_5", f"br_{HUB}", 80, network="wifi"),
        thread_link("matter_9", f"br_{HUB}", 80),  # not a tracked device
    ]
    view = thread.build_view(topo, KEYS, None, routers(discovered(HUB)), thread.OK)
    assert view["links"] == sorted(
        [
            {"ieee": KEYS[1], "router": HUB, "lqi": 200},
            {"ieee": KEYS[2], "router": HUB, "lqi": 90},
            {"ieee": KEYS[3], "router": HUB, "lqi": None},
        ],
        key=lambda x: x["ieee"],
    )
    assert {r["id"] for r in view["border_routers"]} >= {x["router"] for x in view["links"]}


def test_a_link_reported_twice_keeps_the_better_lqi():
    topo = topology(node(1), border_node(HUB))
    topo["connections"] = [thread_link("matter_1", f"br_{HUB}", 60), thread_link(f"br_{HUB}", "matter_1", 140)]
    assert thread.build_view(topo, KEYS)["links"] == [{"ieee": KEYS[1], "router": HUB, "lqi": 140}]


def test_a_border_router_without_extended_address_still_links():
    hub = {**border_node(HUB), "ext_address": None, "id": "br_x"}
    topo = topology(node(1), hub)
    topo["connections"] = [thread_link("matter_1", "br_x", 100)]
    view = thread.build_view(topo, KEYS)
    assert view["links"] == [{"ieee": KEYS[1], "router": "node:br_x", "lqi": 100}]
    assert [r["id"] for r in view["border_routers"]] == ["node:br_x"]


def test_no_topology_or_no_connections_gives_no_links():
    assert thread.build_view(None, KEYS)["links"] == []
    assert thread.build_view(ONE_NET, KEYS)["links"] == []
    assert thread.build_view({"nodes": [], "connections": "bad"}, KEYS)["links"] == []


# ------------------------------------------------------------ Thread link quality (0-3) on the Zigbee LQI scale
def test_thread_link_quality_maps_onto_the_lqi_scale():
    assert [thread.thread_lqi(q) for q in (0, 1, 2, 3)] == [0, 40, 120, 255]
    assert thread.thread_lqi(200) == 200
    assert thread.thread_lqi(None) is None
    assert thread.thread_lqi(True) is None


def test_thread_links_of_quality_3_are_stored_as_255():
    topo = topology(node(1), node(2), border_node(HUB))
    topo["connections"] = [thread_link("matter_1", f"br_{HUB}", 3, 3), thread_link(f"br_{HUB}", "matter_2", 1)]
    links = thread.build_view(topo, KEYS)["links"]
    assert {x["ieee"]: x["lqi"] for x in links} == {KEYS[1]: 255, KEYS[2]: 40}


# ------------------------------------------------------------ mesh in pieces
def linked(*nodes: dict, links: list[tuple[str, str]]) -> dict:
    topo = topology(*nodes)
    topo["connections"] = [thread_link(a, b, 2, 2) for a, b in links]
    return topo


def test_a_connected_mesh_is_one_piece():
    topo = linked(
        node(1),
        node(2),
        node(3),
        border_node(HUB),
        links=[("matter_1", "br_" + HUB), ("matter_2", "matter_1"), ("matter_3", "matter_2")],
    )
    view = thread.build_view(topo, KEYS, DATASETS)
    assert view["networks"][0]["parts"] == []
    assert "thread_mesh_pieces" not in kinds(view)


def test_routers_cut_off_from_the_border_router_are_a_warning():
    # Lounge plug reaches the hub; hall bulb and the sleepy window sensor under it have no link to either.
    topo = linked(
        node(1),
        node(2),
        node(3, role="sleepy_end_device"),
        border_node(HUB),
        links=[("matter_1", "br_" + HUB), ("matter_3", "matter_2")],
    )
    view = thread.build_view(topo, KEYS, DATASETS)
    parts = view["networks"][0]["parts"]
    assert [(p["devices"], p["border_routers"], p["routers"]) for p in parts] == [
        ([KEYS[1]], ["Sim Hub"], 2),
        (sorted([KEYS[2], KEYS[3]]), [], 1),
    ]
    [issue] = [i for i in thread.issues(view) if i["kind"] == "thread_mesh_pieces"]
    assert issue["severity"] == "warning"
    assert issue["msg"] == "thread_mesh_pieces_cut"
    assert issue["params"] == {"name": "Sim-Home", "n": 2, "devices": 2}
    assert issue["devices"] == sorted([KEYS[2], KEYS[3]])
    assert "2 devices in a group without a border router can't reach Home Assistant" in issue["detail"]


def test_pieces_that_each_have_a_border_router_are_info():
    topo = linked(
        node(1),
        node(2),
        border_node(HUB),
        border_node(HUB2, host="Sim Hub B"),
        links=[("matter_1", "br_" + HUB), ("matter_2", "br_" + HUB2)],
    )
    [issue] = [i for i in thread.issues(thread.build_view(topo, KEYS, DATASETS)) if i["kind"] == "thread_mesh_pieces"]
    assert (issue["severity"], issue["msg"], issue["devices"]) == ("info", "thread_mesh_pieces", [])


def test_silent_nodes_and_end_device_pairs_are_not_pieces():
    # Node 2 reports no links at all, and nodes 3-4 are two end devices with only each other: neither counts.
    topo = linked(
        node(1),
        node(2),
        node(3, role="end_device"),
        node(4, role="sleepy_end_device"),
        border_node(HUB),
        links=[("matter_1", "br_" + HUB), ("matter_3", "matter_4")],
    )
    assert thread.build_view(topo, KEYS, DATASETS)["networks"][0]["parts"] == []


def test_a_router_from_another_fabric_joins_the_pieces():
    other = {**node(9), "id": "unknown_9", "kind": "thread_unknown", "node_id": None, "ext_pan_id": None}
    topo = linked(
        node(1),
        node(2),
        border_node(HUB),
        other,
        links=[("matter_1", "br_" + HUB), ("matter_1", "unknown_9"), ("unknown_9", "matter_2")],
    )
    assert thread.build_view(topo, KEYS, DATASETS)["networks"][0]["parts"] == []


def test_the_pieces_check_can_be_turned_off():
    topo = linked(node(1), node(2), border_node(HUB), links=[("matter_1", "br_" + HUB)])
    topo["connections"].append(thread_link("matter_2", "matter_2"))
    topo["nodes"].append(node(3))
    topo["connections"].append(thread_link("matter_3", "matter_2", 1, 1))
    view = thread.build_view(topo, KEYS, DATASETS)
    assert "thread_mesh_pieces" in kinds(view)
    assert all(i["kind"] != "thread_mesh_pieces" for i in thread.issues(view, {"thread_mesh_pieces"}))
