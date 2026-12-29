"""End devices per router: counts from the routing scans, the guide limits and the forecast."""

from __future__ import annotations

import json
from datetime import datetime, timezone

import health
import pytest
import router_load
import settings_file
import sources
from conftest import coordinator, send, z2m_device

COORD = "0xf00dcafe00000001"
HALL = "0xf00dcafe00000002"
LANDING = "0xf00dcafe00000003"
KIDS = [f"0xf00dcafe000001{n:02x}" for n in range(60)]
TYPES = {COORD: "Coordinator", HALL: "Router", LANDING: "Router", **dict.fromkeys(KIDS, "EndDevice")}
NOW = datetime(2026, 12, 20, 12, 0, tzinfo=timezone.utc).timestamp()


def scan(days_ago: float, hall: int, landing: int = 10) -> dict:
    """A stored scan with this many end devices on each plug."""
    parents = {k: [HALL, 90] for k in KIDS[:hall]} | {k: [LANDING, 80] for k in KIDS[59 : 59 - landing : -1]}
    parents[LANDING] = [HALL, 120]  # a router on a router takes no child slot
    at = datetime.fromtimestamp(NOW - days_ago * 86400, tz=timezone.utc).isoformat(timespec="seconds")
    return {"at": at, "parents": parents, "links": []}


def daily(counts: list[int], **kw) -> list[dict]:
    return [scan(len(counts) - 1 - n, count, **kw) for n, count in enumerate(counts)]


def hall(scans: list[dict], own: int | None = None, protocol: str = "zigbee") -> dict | None:
    return router_load.loads(scans, TYPES, {HALL: own} if own else {}, protocol, NOW).get(HALL)


def test_only_end_devices_count_and_the_middle_of_three_scans_wins():
    row = hall(daily([6, 6, 9]))
    assert row == {"children": 6, "limit": 20, "own": False, "scans": 3, "state": "room"}


@pytest.mark.parametrize(
    ("count", "own", "state"),
    [
        (17, None, "room"),
        (18, None, "near"),
        (20, None, "full"),
        (21, None, "above_guide"),
        (21, 20, "full"),
        (8, 8, "full"),
        (18, 40, "room"),
    ],
)
def test_states_against_guide_and_own_limit(count, own, state):
    assert hall(daily([count] * 4), own)["state"] == state


def test_guides_depend_on_the_network_and_the_kind_of_device():
    assert router_load.default_limit("zigbee", "Router") == 20
    assert router_load.default_limit("zigbee", "Coordinator") == 32
    assert hall(daily([9] * 3), protocol="matter")["state"] == "near"


def test_two_scans_are_too_few_to_judge():
    row = hall(daily([19, 19]))
    assert row["state"] == "few_scans"
    assert router_load.problem(row) is None


def test_steady_growth_is_forecast():
    row = hall(daily([8, 8, 9, 9, 10, 10, 11, 12, 12, 13]))
    assert row["state"] == "filling"
    assert 10 <= row["days"] <= 20
    assert router_load.problem(row)["msg"] == "router_filling_soon"


@pytest.mark.parametrize(
    "counts",
    [
        [12] * 10,  # flat
        [14, 14, 13, 13, 12, 12, 11, 11, 11, 11],  # falling
        [6, 6, 12, 12, 12, 12, 12, 12, 12, 12],  # one batch, then steady
        [11, 12, 11, 12, 11, 12, 11, 12, 11, 12],  # noise
        [1, 1, 2, 2, 3, 3, 4, 4, 5, 5],  # growing, but far from the limit
        [9, 11, 13],  # too short
    ],
)
def test_no_forecast_without_a_clear_trend(counts):
    assert hall(daily(counts))["state"] == "room"


def test_many_scans_in_one_afternoon_are_no_trend():
    scans = [scan(0.5 - n / 40, 8 + n // 2) for n in range(18)]
    assert hall(scans)["state"] == "room"


def test_partial_scans_are_left_out():
    whole = daily([12] * 9)
    # Hall's answer was cut short, and both plugs were nearly missed once: neither moves anything.
    broken = [*whole[:4], scan(4.5, 1, landing=1), *whole[4:]]
    assert hall(broken)["scans"] == 9
    assert hall(broken)["state"] == "room"
    # A scan with no parents at all (nothing answered) right at the end.
    assert hall([*whole, scan(0, 0, landing=0)])["children"] == 12


def test_a_router_that_missed_scans_does_not_look_like_growth():
    counts = [0, 0, 12, 12, 12, 0, 12, 12, 12, 12]
    assert hall(daily(counts, landing=30))["state"] == "room"


def test_old_scans_say_nothing():
    old = [scan(31 + n, 19) for n in range(5, -1, -1)]
    assert router_load.loads(old, TYPES, {}, "zigbee", NOW) == {}
    assert router_load.loads([], TYPES, {}, "zigbee", NOW) == {}
    assert router_load.loads([{"at": "not a date", "parents": {}}], TYPES, {}, "zigbee", NOW) == {}


def test_the_text_calls_the_guide_a_guide():
    near = {"children": 18, "limit": 20, "own": False, "scans": 4, "state": "near"}
    assert "guide limit is 20" in router_load.problem(near)["detail"]
    assert "depends on the model" in router_load.problem(near)["detail"]
    own = router_load.problem({**near, "own": True})
    assert own["msg"] == "router_filling_own"
    assert "limit you set is 20" in own["detail"] and "guide" not in own["detail"]


def test_every_message_has_its_text():
    from pathlib import Path

    import main

    text = json.loads((Path(main.__file__).parent / "www" / "i18n" / "en.json").read_text(encoding="utf-8"))
    for own in (False, True):
        for state in ("near", "filling"):
            row = {"children": 18, "limit": 20, "own": own, "scans": 9, "state": state, "days": 5}
            found = router_load.problem(row)
            shown = text[f"issue.{found['msg']}.detail"]["other"]
            assert shown.format(**found["params"]) == found["detail"]


def test_the_check_is_info_silent_and_only_for_networks_with_scans():
    assert "router_filling" not in health.DEFAULT_NOTIFY
    assert next(c for c in health.CHECKS if c[0] == "router_filling")[3] is False
    for key, source in sources.REGISTRY.items():
        assert ("router_filling" in source.unused_checks) == (
            key in ("wifi", "zwave", "bluetooth", "hue", "deconz", "picked")
        )


# ------------------------------------------------------------------ tracker


def network(tracker, clock, on_hall: int) -> None:
    kids = [z2m_device(k, f"Sim Sensor {n}") for n, k in enumerate(KIDS[:on_hall])]
    send(tracker, "bridge/devices", [coordinator(COORD), z2m_device(HALL, "Sim Plug Hall", "Router"), *kids])
    nodes = [{"ieeeAddr": i} for i in (COORD, HALL, *KIDS[:on_hall])]
    links = [{"sourceIeeeAddr": k, "targetIeeeAddr": HALL, "relationship": 1, "lqi": 90} for k in KIDS[:on_hall]]
    for _ in range(3):
        clock.advance(hours=1)
        value = {"nodes": nodes, "links": links}
        send(tracker, "bridge/response/networkmap", {"status": "ok", "data": {"type": "raw", "value": value}})


def filling(tracker) -> list[dict]:
    tracker._snapshot = None
    tracker.evaluate_health()
    return [i for i in tracker.issues if i["kind"] == "router_filling"]


def test_page_data_issue_own_limit_and_mute(tracker, clock):
    network(tracker, clock, 18)
    rows = json.loads(tracker.snapshot_json())["router_load"]["zigbee2mqtt"]
    assert rows[HALL]["state"] == "near" and rows[HALL]["own"] is False
    issue = filling(tracker)[0]
    assert (issue["ieee"], issue["severity"], issue["name"]) == (HALL, "info", "Sim Plug Hall")

    assert tracker.set_limits(HALL, {"max_children": 40})["ok"]
    assert filling(tracker) == []
    assert tracker.set_limits(HALL, {"max_children": 18})["ok"]
    assert filling(tracker)[0]["msg"] == "router_filling_own"
    tracker.set_muted(HALL, "router_filling", True)
    assert filling(tracker) == []
    tracker.set_muted(HALL, "router_filling", False)
    tracker.options["disabled_checks"] = ["router_filling"]
    assert filling(tracker) == []


def test_the_coordinator_is_checked_too(tracker, clock):
    network(tracker, clock, 0)
    kids = [z2m_device(k, f"Sim Sensor {n}") for n, k in enumerate(KIDS[:5])]
    send(tracker, "bridge/devices", [coordinator(COORD), *kids])
    links = [{"sourceIeeeAddr": k, "targetIeeeAddr": COORD, "relationship": 1, "lqi": 90} for k in KIDS[:5]]
    value = {"nodes": [{"ieeeAddr": i} for i in (COORD, *KIDS[:5])], "links": links}
    for _ in range(3):
        clock.advance(hours=1)
        send(tracker, "bridge/response/networkmap", {"status": "ok", "data": {"type": "raw", "value": value}})
    assert filling(tracker) == []
    tracker.set_limits(COORD, {"max_children": 5})
    assert [i["ieee"] for i in filling(tracker)] == [COORD]


@pytest.mark.parametrize("bad", [0, 251, 1.5, True, "many"])
def test_a_bad_limit_is_refused(bad):
    limits, error = health.clean_limits({"max_children": 12}, {"max_children": bad})
    assert limits == {"max_children": 12}
    assert error == "Most end devices must be a whole number from 1 to 250"


def test_the_limit_travels_in_a_settings_file():
    assert "max_children" in settings_file.LIMITS
