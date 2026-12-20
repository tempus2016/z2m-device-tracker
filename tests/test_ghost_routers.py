"""Ghost routers: a router the routing scans still show that no device list has."""

from __future__ import annotations

from datetime import datetime, timezone

import ghost_routers
import health
import sources
from conftest import coordinator, send, z2m_device

COORD = "0xf00dcafe00000001"
PLUG_HALL = "0xf00dcafe00000002"
PLUG_STAIRS = "0xf00dcafe00000003"
PLUG_PORCH = "0xf00dcafe00000004"
MOTION = "0xf00dcafe00000005"
OLD = "0xf00dcafe000000aa"
KNOWN = {COORD, PLUG_HALL, PLUG_STAIRS, PLUG_PORCH, MOTION}
NOW = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc).timestamp()


def z2m_link(neighbour: str, owner: str, relationship: int = 2, lqi: int = 120) -> dict:
    """A link as Zigbee2MQTT's raw map writes it: the source is the neighbour, the target owns the table."""
    return {
        "source": {"ieeeAddr": neighbour, "networkAddress": 1},
        "target": {"ieeeAddr": owner, "networkAddress": 2},
        "sourceIeeeAddr": neighbour,
        "targetIeeeAddr": owner,
        "lqi": lqi,
        "relationship": relationship,
        "depth": 1,
    }


def z2m_map(links: list[dict], extra_nodes: list[dict] | None = None) -> dict:
    nodes = [{"ieeeAddr": ieee, "friendlyName": f"Sim {ieee[-2:]}", "type": "Router"} for ieee in sorted(KNOWN)]
    return {"nodes": nodes + (extra_nodes or []), "links": links}


MESH = [z2m_link(PLUG_HALL, COORD), z2m_link(PLUG_STAIRS, PLUG_HALL), z2m_link(MOTION, PLUG_HALL, 1)]

# ------------------------------------------------------------------ strangers


def test_a_link_end_with_no_node_entry_is_a_stranger():
    value = z2m_map([*MESH, z2m_link(OLD, PLUG_HALL), z2m_link(OLD, PLUG_STAIRS), z2m_link(OLD, PLUG_PORCH)])
    assert ghost_routers.strangers(value, KNOWN) == {OLD: [PLUG_HALL, PLUG_STAIRS, PLUG_PORCH]}


def test_a_node_entry_the_device_list_does_not_have_is_a_stranger():
    node = {"ieeeAddr": OLD, "type": "Router"}  # no friendlyName
    value = z2m_map([*MESH, z2m_link(OLD, PLUG_HALL, 1)], [node])
    assert ghost_routers.strangers(value, KNOWN) == {OLD: [PLUG_HALL]}


def test_flat_link_addresses_work_like_zha_sends_them():
    links = [{"sourceIeeeAddr": PLUG_HALL, "targetIeeeAddr": OLD, "lqi": 90, "relationship": 1}]
    # The stranger is the parent of a known device: a router for certain.
    assert ghost_routers.strangers({"nodes": [], "links": links}, KNOWN) == {OLD: [PLUG_HALL]}


def test_known_devices_the_coordinator_and_placeholders_are_not_strangers():
    value = z2m_map(
        [
            *MESH,
            z2m_link("0x0000000000000000", PLUG_HALL),
            z2m_link("0xffffffffffffffff", PLUG_HALL),
            z2m_link("not an address", PLUG_HALL),
            {"source": None, "target": 5},
            "junk",
        ]
    )
    assert ghost_routers.strangers(value, KNOWN) == {}
    assert ghost_routers.strangers(None, KNOWN) == {}
    assert ghost_routers.strangers({"nodes": "x", "links": None}, KNOWN) == {}


def test_a_lone_child_entry_is_left_out():
    # A removed battery device its old parent hasn't forgotten: listed once, as a child. Not relaying.
    assert ghost_routers.strangers(z2m_map([*MESH, z2m_link(OLD, PLUG_HALL, 1)]), KNOWN) == {}
    # Listed as a child by two devices: an end device has one parent, so this is a router.
    two = z2m_map([*MESH, z2m_link(OLD, PLUG_HALL, 1), z2m_link(OLD, PLUG_STAIRS, 1)])
    assert ghost_routers.strangers(two, KNOWN) == {OLD: [PLUG_HALL, PLUG_STAIRS]}


def test_a_node_the_map_calls_an_end_device_or_coordinator_is_left_out():
    links = [*MESH, z2m_link(OLD, PLUG_HALL), z2m_link(OLD, PLUG_STAIRS)]
    for kind in ("EndDevice", "Coordinator"):
        assert ghost_routers.strangers(z2m_map(links, [{"ieeeAddr": OLD, "type": kind}]), KNOWN) == {}


def test_two_strangers_only_linked_to_each_other_are_ignored():
    other = "0xf00dcafe000000bb"
    assert ghost_routers.strangers(z2m_map([*MESH, z2m_link(OLD, other)]), KNOWN) == {}


# ------------------------------------------------------------------ track and ghosts


def test_two_scans_in_a_row_are_needed():
    found = {OLD: [PLUG_HALL, PLUG_STAIRS]}
    first = ghost_routers.track(None, found, "2026-12-01T03:00:00+00:00")
    assert first[OLD]["scans"] == 1
    assert ghost_routers.ghosts(first, {}) == []
    second = ghost_routers.track(first, found, "2026-12-02T03:00:00+00:00")
    assert second[OLD] == {
        "seen_by": [PLUG_HALL, PLUG_STAIRS],
        "count": 2,
        "scans": 2,
        "first": "2026-12-01T03:00:00+00:00",
    }
    assert [g["ieee"] for g in ghost_routers.ghosts(second, {})] == [OLD]


def test_a_scan_without_it_starts_the_count_again():
    found = {OLD: [PLUG_HALL, PLUG_STAIRS]}
    first = ghost_routers.track(None, found, "a")
    assert ghost_routers.track(first, {}, "b") == {}
    assert ghost_routers.track(ghost_routers.track(first, {}, "b"), found, "c")[OLD]["scans"] == 1


def test_track_bounds_what_is_stored_and_survives_bad_stored_data():
    found = {f"0xf00dcafe0000{n:04x}": [f"0xf00dcafe1000{m:04x}" for m in range(30)] for n in range(50)}
    tracked = ghost_routers.track({"junk": 1, OLD: "x"}, found, "a")
    assert len(tracked) == ghost_routers.MAX_TRACKED
    assert all(len(t["seen_by"]) == ghost_routers.MAX_SEEN_BY and t["count"] == 30 for t in tracked.values())
    assert ghost_routers.track({OLD: {"scans": "many"}}, {OLD: [PLUG_HALL]}, "a")[OLD]["scans"] == 1
    assert ghost_routers.ghosts("junk", {}) == []
    assert ghost_routers.ghosts({OLD: "x", PLUG_HALL: {"scans": "2"}}, {}) == []


def test_ghosts_skip_an_address_that_joined_again_and_removed_end_devices():
    tracked = {OLD: {"seen_by": [PLUG_HALL], "count": 1, "scans": 3, "first": "a"}}
    assert ghost_routers.ghosts(tracked, {OLD: {"status": "active", "type": "Router"}}) == []
    assert ghost_routers.ghosts(tracked, {OLD: {"status": "removed", "type": "EndDevice"}}) == []
    removed = {"status": "removed", "type": "Router"}
    assert ghost_routers.ghosts(tracked, {OLD: removed}) == [
        {"ieee": OLD, "seen_by": [PLUG_HALL], "count": 1, "record": removed}
    ]


# ------------------------------------------------------------------ issue text


def ghost(record: dict | None, count: int = 3) -> dict:
    return {"ieee": OLD, "seen_by": [PLUG_HALL, PLUG_STAIRS, PLUG_PORCH][:count], "count": count, "record": record}


def test_issue_names_a_removed_device_and_dates_the_removal():
    record = {"status": "removed", "type": "Router", "removed_at": "2026-11-12T09:30:00+00:00"}
    issue = ghost_routers.issue(ghost(record), "zigbee2mqtt", "Main", "Sim Plug Old", NOW, timezone.utc)
    assert issue["key"] == f"ghost_router:zigbee2mqtt:{OLD}"
    assert issue["kind"] == "ghost_router" and issue["severity"] == "warning"
    assert issue["ieee"] == "network:zigbee2mqtt" and issue["instance"] == "zigbee2mqtt"
    assert issue["title"] == "A removed router is still relaying"
    assert issue["detail"] == (
        f"Seen as a neighbour by 3 devices: {OLD}. It was Sim Plug Old, removed 12 Nov. Unplug it or pair it again."
    )
    assert issue["msg"] == "ghost_router"
    assert issue["params"] == {
        "n": 3,
        "ieee": OLD,
        "seen_by": [PLUG_HALL, PLUG_STAIRS, PLUG_PORCH],
        "name": "Sim Plug Old",
        "removed": "2026-11-12T09:30:00+00:00",
    }


def test_issue_gives_the_year_of_an_older_removal_and_copes_without_a_date():
    record = {"status": "removed", "type": "Router", "removed_at": "2025-03-02T09:30:00+00:00"}
    issue = ghost_routers.issue(ghost(record, 1), "zigbee2mqtt", "Main", "Sim Plug Old", NOW, timezone.utc)
    assert "by 1 device: " in issue["detail"] and "removed 2 Mar 2025." in issue["detail"]
    undated = ghost_routers.issue(ghost({"status": "removed"}), "zigbee2mqtt", "Main", None, NOW, timezone.utc)
    assert undated["msg"] == "ghost_router_undated"
    assert "It was a device you never named, since removed." in undated["detail"] and "removed" not in undated["params"]


def test_issue_for_an_address_never_seen():
    issue = ghost_routers.issue(ghost(None, 2), "zha", "ZHA", None, NOW)
    assert issue["msg"] == "ghost_router_unknown"
    assert issue["title"] == "An unknown router is relaying"
    assert issue["detail"] == (
        f"Seen as a neighbour by 2 devices: {OLD}. Shepherd has never seen this address on your network. "
        "Find it and unplug it, or pair it."
    )
    assert issue["name"] == "ZHA network" and "name" not in issue["params"]


# ------------------------------------------------------------------ catalogue


def test_check_is_listed_ui_only_and_only_for_zigbee():
    assert "ghost_router" in {c[0] for c in health.CHECKS}
    assert health.KIND_LABELS["ghost_router"] == "Ghost router"
    assert "ghost_router" not in health.ALERT_KINDS and "ghost_router" not in health.DEFAULT_NOTIFY
    assert "ghost_router" not in sources.REGISTRY["z2m"].unused_checks
    assert "ghost_router" not in sources.REGISTRY["zha"].unused_checks
    for key in ("matter", "wifi", "zwave", "bluetooth"):
        assert "ghost_router" in sources.REGISTRY[key].unused_checks, key


# ------------------------------------------------------------------ in the tracker


def devices(*, with_old: bool) -> list[dict]:
    listed = [
        coordinator(COORD),
        z2m_device(PLUG_HALL, "Sim Plug Hall", "Router"),
        z2m_device(PLUG_STAIRS, "Sim Plug Stairs", "Router"),
        z2m_device(PLUG_PORCH, "Sim Plug Porch", "Router"),
        z2m_device(MOTION, "Sim Motion Hall"),
    ]
    return [*listed, z2m_device(OLD, "Sim Plug Old", "Router")] if with_old else listed


WITH_OLD = z2m_map([*MESH, z2m_link(OLD, PLUG_HALL), z2m_link(OLD, PLUG_STAIRS), z2m_link(OLD, PLUG_PORCH)])


def scan(tracker, value: dict | None, status: str = "ok") -> None:
    data = {"type": "raw", "routes": False, "value": value} if value is not None else None
    send(tracker, "bridge/response/networkmap", {"status": status, "data": data})


def ghost_issues(tracker, clock) -> list[dict]:
    return [i for i in tracker._network_issues(clock.time()) if i["kind"] == "ghost_router"]


def test_removed_router_is_reported_after_two_scans_then_clears(tracker, clock):
    send(tracker, "bridge/devices", devices(with_old=True))
    scan(tracker, WITH_OLD)
    assert "strangers" not in tracker.data["networkmap"]["zigbee2mqtt"]

    clock.advance(days=1)
    send(tracker, "bridge/devices", devices(with_old=False))
    assert tracker.data["devices"][OLD]["status"] == "removed"
    scan(tracker, WITH_OLD)
    assert ghost_issues(tracker, clock) == []  # one scan: its neighbours may just not have forgotten it

    clock.advance(days=1)
    scan(tracker, None, status="error")  # a failed scan neither counts nor resets
    assert ghost_issues(tracker, clock) == []
    scan(tracker, WITH_OLD)
    [issue] = ghost_issues(tracker, clock)
    assert issue["key"] == f"ghost_router:zigbee2mqtt:{OLD}"
    assert issue["params"]["n"] == 3 and issue["params"]["name"] == "Sim Plug Old"
    assert "It was Sim Plug Old, removed 2 Jun." in issue["detail"]
    assert issue["name"] == "Main network"

    tracker.options["disabled_checks"] = ["ghost_router"]
    assert ghost_issues(tracker, clock) == []
    tracker.options["disabled_checks"] = []

    scan(tracker, z2m_map(MESH))  # unplugged: the next scan no longer shows it
    assert ghost_issues(tracker, clock) == []
    assert "strangers" not in tracker.data["networkmap"]["zigbee2mqtt"]


def test_issue_clears_as_soon_as_the_address_joins_again(tracker, clock):
    send(tracker, "bridge/devices", devices(with_old=False))
    scan(tracker, WITH_OLD)
    scan(tracker, WITH_OLD)
    [issue] = ghost_issues(tracker, clock)
    assert issue["msg"] == "ghost_router_unknown"
    send(tracker, "bridge/devices", devices(with_old=True))
    assert ghost_issues(tracker, clock) == []


def test_a_scan_before_the_device_list_reports_nobody(tracker, clock):
    scan(tracker, WITH_OLD)
    scan(tracker, WITH_OLD)
    assert "strangers" not in tracker.data["networkmap"]["zigbee2mqtt"]
    assert ghost_issues(tracker, clock) == []


def test_what_is_tracked_survives_a_restart(make_tracker, clock):
    first = make_tracker()
    send(first, "bridge/devices", devices(with_old=False))
    scan(first, WITH_OLD)
    assert first.save()
    second = make_tracker()
    assert second.load() == "saved"
    scan(second, WITH_OLD)
    assert [i["ghost"] for i in ghost_issues(second, clock)] == [OLD]
