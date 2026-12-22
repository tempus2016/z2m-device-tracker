"""Do these first: the few actions that clear the most problems (do_first.py)."""

from __future__ import annotations

import do_first
from health import KIND_LABELS


def issue(kind: str, ieee: str, name: str = "", severity: str = "warning", **extra) -> dict:
    return {
        "key": f"{kind}:{ieee}",
        "kind": kind,
        "ieee": ieee,
        "name": name or ieee,
        "severity": severity,
        "instance": "zigbee2mqtt",
        **extra,
    }


def router_outage(n: int = 3) -> list[dict]:
    kids = [issue("offline", f"0xk{i}", f"Sim sensor {i}", behind="0xr1") for i in range(n)]
    return [issue("offline", "0xr1", "Sim landing bulb", devices=[k["ieee"] for k in kids]), *kids]


def weak(n: int) -> list[dict]:
    return [issue("weak_signal", f"0xw{i}", f"Sim far sensor {i}") for i in range(n)]


def low(*ieees: str) -> list[dict]:
    return [issue("battery_low", ieee, f"Sim battery {ieee}") for ieee in ieees]


def test_short_list_shows_nothing():
    # A router with five devices behind it is one row on Health, so one problem.
    assert do_first.build(router_outage(5)) is None
    assert do_first.build([*low("0xa", "0xb"), *weak(1)]) is None
    assert do_first.build([]) is None
    assert do_first.build(None) is None


def test_totals_count_health_rows():
    issues = [
        *router_outage(4),
        *low("0xa", "0xb", "0xc"),
        # A second warning on a device already listed folds under its row.
        issue("weak_signal", "0xa", "Sim battery 0xa"),
        *weak(1),
        issue("naming", "0xn", severity="info"),
        issue("update", "0xu", severity="info"),
    ]
    cell = {"type": "CR2032", "stock": 3}
    batteries = {"0xa": cell, "0xb": {**cell, "quantity": 2}, "0xc": cell}
    out = do_first.build(issues, batteries)
    # Rows with a warning: the router, 0xa, 0xb, 0xc, 0xw0.
    assert out["total"] == 5
    cells, router = out["actions"]
    assert router["kind"] == "router" and router["fixes"] == 1 and len(router["keys"]) == 5
    assert router["title"] == "Get Sim landing bulb back on"
    # The names are the four devices behind it, not the router itself: three shown, one more.
    assert router["params"]["n"] == 4 and router["params"]["more"] == 1
    assert router["params"]["names"] == ["Sim sensor 0", "Sim sensor 1", "Sim sensor 2"]
    assert router["target"] == {"view": "network/map", "net": "zigbee2mqtt", "ieee": "0xr1"}
    assert "_rank" not in router
    # 0xa still has a weak signal after the battery change, so its row is not cleared.
    assert cells["kind"] == "batteries" and cells["fixes"] == 2
    assert cells["title"] == "Change 4 batteries (CR2032)"
    assert cells["why"] == "Sim battery 0xa, Sim battery 0xb and Sim battery 0xc. You have 3 in stock."
    assert cells["params"]["stock"] == 3 and cells["target"] == {"view": "upkeep/batteries"}
    assert out["cleared"] == 3


def test_one_action_that_clears_one_problem_is_hidden():
    # The router is the worst problem, but a single "fixes 1" step adds nothing.
    assert do_first.build([*router_outage(3), *weak(3)]) is None
    # A single action that clears two is worth showing.
    out = do_first.build([*low("0xa", "0xb"), *weak(2)], {"0xa": {"type": "AA"}, "0xb": {"type": "AA"}})
    assert [(a["id"], a["fixes"]) for a in out["actions"]] == [("batteries:AA", 2)]
    assert out["total"] == 4 and out["cleared"] == 2


def test_one_problem_action_only_with_the_most_severe():
    batteries = {"0xa": {"type": "AA"}, "0xb": {"type": "AA"}, "0xc": {"type": "AAA"}}
    issues = [*low("0xa", "0xb", "0xc"), *weak(2)]
    # The lone AAA battery is not the worst problem once a device is offline: only the AA action stays.
    out = do_first.build([issue("offline", "0xo", "Sim lamp"), *issues], batteries)
    assert [a["id"] for a in out["actions"]] == ["batteries:AA"]
    # The router is the worst problem, so it is listed although it clears one row.
    out = do_first.build([*router_outage(2), *issues], batteries)
    assert [(a["id"], a["fixes"]) for a in out["actions"]] == [("batteries:AA", 2), ("router:0xr1", 1)]


def test_router_outage_is_listed_beside_an_equally_severe_lone_device():
    # Seen on a running app: a bulb offline on its own came first in the issue list, and the router
    # with three devices behind it was left out of the card because the bulb "was" the worst issue.
    batteries = {"0xa": {"type": "AA"}, "0xb": {"type": "AA"}}
    lone = issue("offline", "0xo", "Sim bedroom bulb")
    want = [("batteries:AA", 2), ("router:0xr1", 1)]
    for issues in ([lone, *router_outage(3), *low("0xa", "0xb")], [*router_outage(3), lone, *low("0xa", "0xb")]):
        out = do_first.build(issues, batteries)
        assert [(a["id"], a["fixes"]) for a in out["actions"]] == want
        assert out["total"] == 4 and out["cleared"] == 3
    # Without the batteries the router is one action that clears one row: still left out.
    assert do_first.build([lone, *router_outage(3), *weak(2)]) is None


def test_network_down_takes_its_offline_devices():
    net = {**issue("network_offline", "network:second", "Second"), "instance": "second"}
    on_net = [{**issue("offline", f"0xs{i}", f"Sim second {i}"), "instance": "second"} for i in range(2)]
    out = do_first.build([net, *on_net, *weak(2)])
    (action,) = out["actions"]
    assert action["kind"] == "network" and action["fixes"] == 3
    assert action["target"] == {"view": "network/coordinator", "net": "second"}
    assert out["cleared"] == 3 and out["total"] == 5


def test_rank_by_problems_cleared_then_severity_and_cap_at_three():
    issues = [
        *low("0xa", "0xb", "0xe", "0xf", "0xg"),
        *router_outage(1),
        issue("battery_soon", "0xc"),
        issue("battery_soon", "0xd"),
    ]
    batteries = {
        "0xa": {"type": "AA"},
        "0xb": {"type": "AA"},
        "0xc": {"type": "AAA"},
        "0xd": {"type": "AAA"},
        "0xe": {"type": "CR123A"},
        "0xf": {"type": "CR123A"},
        "0xg": {"type": "CR123A"},
    }
    out = do_first.build(issues, batteries)
    assert [(a["id"], a["fixes"]) for a in out["actions"]] == [
        ("batteries:CR123A", 3),
        ("batteries:AA", 2),
        ("batteries:AAA", 2),
    ]
    keys = [k for a in out["actions"] for k in a["keys"]]
    assert len(keys) == len(set(keys))
    assert out["cleared"] == 7 and out["total"] == 8


def test_power_loss_is_one_problem():
    lead = issue("offline", "0xp0", "Sim lamp", power_area="Kitchen", power_devices=["0xp1", "0xp2"])
    others = [issue("offline", f"0xp{i}", f"Sim plug {i}", behind="0xp0") for i in (1, 2)]
    out = do_first.build([lead, *others, *low("0xa", "0xb"), *weak(1)], {"0xa": {"type": "AA"}, "0xb": {"type": "AA"}})
    cells, power = out["actions"]
    assert cells["fixes"] == 2
    assert power["kind"] == "power" and power["fixes"] == 1 and len(power["keys"]) == 3
    assert power["title"] == "Check the power in Kitchen" and power["target"] == {"ieee": "0xp0"}
    assert power["params"]["n"] == 3
    assert out["total"] == 4 and out["cleared"] == 3


def test_update_action_needs_a_warning_row_to_clear():
    noted = [
        issue("firmware_note", "0xa", "Sim kitchen plug", severity="info"),
        issue("update", "0xa", "Sim kitchen plug", severity="info"),
    ]
    # A firmware note is only worth a look, so on its own it clears no problem and is not listed.
    assert do_first.build([*noted, *weak(4)]) is None


def test_every_issue_kind_has_a_group():
    assert set(do_first.KIND_GROUP.values()) <= set(do_first.GROUP_ORDER)
    missing = sorted(k for k in KIND_LABELS if do_first.group_of(k) == "other")
    assert missing == []
    assert do_first.group_of("a_kind_added_later") == "other"
    assert do_first.group_of("last_seen_off") == "settings" and do_first.group_of("pairing_open") == "settings"
