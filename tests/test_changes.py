"""What changed before a bad day: the drop window and the likely-cause ranking (changes.py)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from changes import changes, drop_window, drop_windows

UTC = timezone.utc
NET = "zigbee2mqtt"
T0 = datetime(2026, 12, 8, 9, 0, 0, tzinfo=UTC)
COORD = "0xf00dcafe00000001"
ROUTER = "0xf00dcafe00000002"
ROUTER2 = "0xf00dcafe00000003"
SENSORS = [f"0xf00dcafe0000001{i}" for i in range(6)]

DEVICES = {
    COORD: {"ieee": COORD, "friendly_name": "Coordinator", "type": "Coordinator", "status": "active"},
    ROUTER: {"ieee": ROUTER, "friendly_name": "Sim Plug Kitchen", "type": "Router", "status": "active"},
    ROUTER2: {"ieee": ROUTER2, "friendly_name": "Sim Bulb Lounge", "type": "Router", "status": "active"},
    **{
        s: {"ieee": s, "friendly_name": f"Sim Sensor {i}", "type": "EndDevice", "status": "active"}
        for i, s in enumerate(SENSORS)
    },
}


def at(hours: float) -> str:
    return (T0 + timedelta(hours=hours)).isoformat(timespec="seconds")


def ev(hours: float, ieee: str, kind: str, detail: str = "", net: str = NET) -> dict:
    name = "Network" if ieee == "network" else DEVICES.get(ieee, {}).get("friendly_name")
    return {"time": at(hours), "instance": net, "ieee": ieee, "name": name, "kind": kind, "detail": detail}


def ts(hours: float) -> float:
    return (T0 + timedelta(hours=hours)).timestamp()


# Four sensors route through the router, two through the coordinator.
SCAN_BEFORE = {
    "at": at(-2),
    "parents": {
        **{s: [ROUTER, 120] for s in SENSORS[:4]},
        **{s: [COORD, 150] for s in SENSORS[4:]},
        ROUTER: [COORD, 200],
        ROUTER2: [COORD, 200],
    },
    "links": [],
}


def run(events: list[dict], scans: list[dict] | None = None) -> dict:
    return changes(events, DEVICES, scans if scans is not None else [SCAN_BEFORE], NET, ts(0), ts(24))


# ------------------------------------------------------------------ window


def test_windows_are_every_fall_newest_first():
    history = [
        ["2026-12-05", 90],
        ["2026-12-06", 88],
        ["2026-12-07", 70],  # fell 18
        ["2026-12-08", 65],  # fell 5
        ["2026-12-09", 66],
    ]
    now = datetime(2026, 12, 9, 15, 0, tzinfo=UTC).timestamp()
    falls = drop_windows(history, now, UTC)
    assert [w["day"] for w in falls] == ["2026-12-08", "2026-12-07", "2026-12-06"]
    window = falls[1]
    assert (window["from"], window["to"]) == (88, 70)
    assert window["until"] == "2026-12-08T00:00:00+00:00"
    assert window["since"] == "2026-12-07T00:00:00+00:00"
    assert drop_window(history, now, UTC)["day"] == "2026-12-08"


def test_window_today_ends_now():
    history = [["2026-12-08", 80], ["2026-12-09", 60]]
    now = datetime(2026, 12, 9, 10, 30, tzinfo=UTC).timestamp()
    window = drop_window(history, now, UTC)
    assert window["day"] == "2026-12-09"
    assert window["until"] == "2026-12-09T10:30:00+00:00"
    assert window["since"] == "2026-12-08T10:30:00+00:00"


def test_window_without_a_fall_is_the_last_day():
    history = [["2026-12-08", 60], ["2026-12-09", 80], ["2026-11-20", 100]]
    now = datetime(2026, 12, 9, 10, 0, tzinfo=UTC).timestamp()
    window = drop_window(sorted(history), now, UTC)
    assert window["day"] is None
    assert window["until"] == "2026-12-09T10:00:00+00:00"
    assert window["since"] == "2026-12-08T10:00:00+00:00"


def test_window_ignores_falls_older_than_a_week():
    history = [["2026-11-30", 100], ["2026-12-01", 40], ["2026-12-09", 40]]
    now = datetime(2026, 12, 9, 10, 0, tzinfo=UTC).timestamp()
    assert drop_window(history, now, UTC)["day"] is None


# ------------------------------------------------------------------ ranking


def test_router_firmware_is_a_likely_cause_with_children_that_dropped():
    events = [
        ev(-30, ROUTER, "update available", "1.0.3 → 1.0.7"),
        ev(13, ROUTER, "firmware updated", "Now on 1.0.7"),
        *[ev(13.5, s, "offline") for s in SENSORS[:3]],
        ev(13.6, SENSORS[4], "offline"),  # on the coordinator: not the router's child
    ]
    result = run(events)
    assert [r["kind"] for r in result["likely"]] == ["firmware updated"]
    row = result["likely"][0]
    assert row["from"] == "1.0.3"
    assert row["children"] == 4
    assert row["dropped"] == 3
    group = [r for r in result["also"] if r["kind"] == "offline_group"]
    assert group and group[0]["n"] == 4


def test_network_setting_change_is_likely_and_end_device_join_is_not():
    events = [
        ev(9, SENSORS[5], "joined"),
        ev(12, "network", "settings changed", "transmit_power: 20 → 8"),
        ev(14, SENSORS[0], "offline"),
    ]
    result = run(events)
    assert [r["kind"] for r in result["likely"]] == ["settings changed"]
    assert result["likely"][0]["dropped"] == 1
    assert [r["kind"] for r in result["also"]] == ["offline_group", "joined"]


def test_likely_causes_order_by_devices_dropped_then_newest():
    events = [
        ev(10, ROUTER, "firmware updated", "Now on 2"),
        *[ev(10.5, s, "left") for s in SENSORS[:2]],
        ev(20, ROUTER2, "offline"),
        ev(22, "network", "zigbee2mqtt restarted", "Was up 100 h"),
    ]
    likely = run(events)["likely"]
    # The router lost two children; the restart and the other router lost none, so they follow newest first.
    assert [r["kind"] for r in likely] == ["firmware updated", "zigbee2mqtt restarted", "offline"]


def test_end_device_firmware_and_other_networks_and_skipped_kinds():
    events = [
        ev(5, SENSORS[0], "firmware updated", "Now on 3"),
        ev(6, ROUTER, "firmware updated", "Now on 3", net="other"),
        ev(7, SENSORS[1], "online"),
        ev(8, "network", "routing scanned", "10 nodes, 12 links"),
        ev(-5, ROUTER, "offline"),  # before the window
    ]
    result = run(events)
    assert result["likely"] == []
    assert [r["kind"] for r in result["also"]] == ["firmware updated"]


def test_route_changes_are_one_row_per_scan():
    after = {
        "at": at(15),
        "parents": {
            **{s: [ROUTER2, 100] for s in SENSORS[:3]},
            SENSORS[3]: [ROUTER, 120],
            **{s: [COORD, 150] for s in SENSORS[4:]},
        },
        "links": [],
    }
    rows = [r for r in run([], [SCAN_BEFORE, after])["also"] if r["kind"] == "routes"]
    assert rows == [
        {"time": at(15), "kind": "routes", "n": 3, "names": ["Sim Sensor 0", "Sim Sensor 1"], "via": "Sim Bulb Lounge"}
    ]


def test_route_row_without_one_common_parent_names_none():
    after = {"at": at(15), "parents": {SENSORS[0]: [ROUTER2, 1], SENSORS[4]: [ROUTER, 1]}, "links": []}
    rows = [r for r in run([], [SCAN_BEFORE, after])["also"] if r["kind"] == "routes"]
    assert rows[0]["n"] == 2 and rows[0]["via"] is None


def test_first_scan_in_window_without_an_earlier_one_shows_no_route_change():
    only = {**SCAN_BEFORE, "at": at(3)}
    assert [r for r in run([], [only])["also"] if r["kind"] == "routes"] == []


def test_power_cut_row():
    devices = dict(DEVICES)
    plugs = [f"0xf00dcafe0000002{i}" for i in range(3)]
    for i, p in enumerate(plugs):
        devices[p] = {
            "ieee": p,
            "friendly_name": f"Sim Plug Garage {i}",
            "type": "Router",
            "status": "active",
            "power_source": "Mains (single phase)",
            "area": "Garage",
        }
    battery = "0xf00dcafe00000030"
    devices[battery] = {
        "ieee": battery,
        "friendly_name": "Sim Door Garage",
        "type": "EndDevice",
        "status": "active",
        "power_source": "Battery",
        "area": "Garage",
    }

    def pev(h: float, ieee: str, kind: str) -> dict:
        return {
            "time": at(h),
            "instance": NET,
            "ieee": ieee,
            "name": devices[ieee]["friendly_name"],
            "kind": kind,
            "detail": "",
        }

    events = [pev(18 + i / 3600, p, "offline") for i, p in enumerate(plugs)]
    events += [pev(18 + 4 / 60, p, "online") for p in plugs]
    result = changes(events, devices, [], NET, ts(0), ts(24))
    power = [r for r in result["also"] if r["kind"] == "power_cut"]
    assert power and power[0]["area"] == "Garage" and power[0]["n"] == 3 and power[0]["minutes"] == 4
    # Routers going offline with no scan: likely causes, children unknown.
    assert {r["children"] for r in result["likely"]} == {None}


def test_tracker_changes_endpoint_data(tracker, clock):
    now = clock.time()
    day = datetime.fromtimestamp(now, tz=tracker.local_tz).date()
    tracker.data["mesh_scores"] = {NET: [[(day - timedelta(days=1)).isoformat(), 90], [day.isoformat(), 70]]}
    when = datetime.fromtimestamp(now - 3600, tz=UTC).isoformat(timespec="seconds")
    tracker.data["events"].append(
        {
            "time": when,
            "instance": NET,
            "ieee": "network",
            "name": "Network",
            "kind": "zigbee2mqtt updated",
            "detail": "2.6.0 → 2.7.0",
        }
    )
    result = tracker.changes(NET)
    assert result["day"] == day.isoformat() and (result["from"], result["to"]) == (90, 70)
    assert [r["kind"] for r in result["likely"]] == ["zigbee2mqtt updated"]
    fixed = tracker.changes(NET, now - 600, now)
    assert fixed["day"] is None and fixed["likely"] == []


def test_tracker_skips_a_fall_with_nothing_recorded(tracker, clock):
    """A bigger fall two days ago with no events must not hide today's fall that has some."""
    now = clock.time()
    day = datetime.fromtimestamp(now, tz=tracker.local_tz).date()
    d = [(day - timedelta(days=n)).isoformat() for n in (3, 2, 1, 0)]
    tracker.data["mesh_scores"] = {NET: [[d[0], 95], [d[1], 70], [d[2], 70], [day.isoformat(), 60]]}
    when = datetime.fromtimestamp(now - 3600, tz=UTC).isoformat(timespec="seconds")
    tracker.data["events"].append(
        {
            "time": when,
            "instance": NET,
            "ieee": "network",
            "name": "Network",
            "kind": "zigbee2mqtt restarted",
            "detail": "",
        }
    )
    result = tracker.changes(NET)
    assert result["day"] == day.isoformat() and (result["from"], result["to"]) == (70, 60)
    tracker.data["events"].clear()
    assert tracker.changes(NET)["day"] == day.isoformat()
