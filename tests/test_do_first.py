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


def test_short_list_shows_nothing():
    assert do_first.build(router_outage(2)) is None
    assert do_first.build([]) is None
    assert do_first.build(None) is None


def test_router_with_its_children_is_one_action():
    out = do_first.build(router_outage(4))
    assert out["total"] == 5 and out["cleared"] == 5
    (action,) = out["actions"]
    assert action["kind"] == "router" and action["fixes"] == 5
    assert action["title"] == "Get Sim landing bulb back on"
    assert action["params"]["n"] == 4 and action["params"]["more"] == 2
    assert action["target"] == {"view": "network/map", "net": "zigbee2mqtt", "ieee": "0xr1"}
    assert "offline:0xk0" in action["keys"] and "_rank" not in action


def test_batteries_group_by_type_with_stock():
    issues = [
        issue("battery_low", "0xa", "Sim hall motion"),
        issue("battery_low", "0xb", "Sim porch door"),
        issue("battery_soon", "0xc", "Sim loft sensor", severity="info"),
        issue("battery_low", "0xd", "Sim remote"),
        issue("weak_signal", "0xe", "Sim shed sensor"),
    ]
    batteries = {
        "0xa": {"type": "CR2032", "quantity": 1, "rechargeable": False, "stock": 3},
        "0xb": {"type": "CR2032", "quantity": 2, "rechargeable": False, "stock": 3},
        "0xc": {"type": "AAA", "quantity": 2, "rechargeable": False, "stock": None},
        "0xd": {"type": "", "quantity": 1, "rechargeable": True, "stock": None},
    }
    out = do_first.build(issues, batteries)
    (action,) = out["actions"]
    assert action["kind"] == "batteries" and action["fixes"] == 2
    assert action["title"] == "Change 3 batteries (CR2032)"
    assert action["why"] == "Sim hall motion and Sim porch door. You have 3 in stock."
    assert action["params"]["stock"] == 3 and action["target"] == {"view": "upkeep/batteries"}
    assert out["total"] == 5 and out["cleared"] == 2


def test_single_issue_action_only_for_the_most_severe():
    quiet = [issue("naming", f"0xn{i}", f"Sim plug {i}", severity="info") for i in range(4)]
    # One low battery among things worth a look: it is the worst issue, so it leads.
    out = do_first.build([issue("battery_low", "0xa", "Sim hall motion"), *quiet], {"0xa": {"type": "CR2032"}})
    assert [a["id"] for a in out["actions"]] == ["batteries:CR2032"]
    assert out["actions"][0]["title"] == "Change 1 battery (CR2032)"
    # With an offline device in the list, the single battery is no longer the worst: no action at all.
    assert do_first.build([issue("offline", "0xo", "Sim lamp"), issue("battery_low", "0xa"), *quiet]) is None


def test_network_down_takes_its_offline_devices_and_ranks_by_fixes():
    net = {**issue("network_offline", "network:second", "Second"), "instance": "second"}
    on_net = [{**issue("offline", f"0xs{i}", f"Sim second {i}"), "instance": "second"} for i in range(2)]
    out = do_first.build([net, *on_net, *router_outage(4)])
    assert [(a["kind"], a["fixes"]) for a in out["actions"]] == [("router", 5), ("network", 3)]
    assert out["actions"][1]["target"] == {"view": "network/coordinator", "net": "second"}
    assert out["cleared"] == 8 and out["total"] == 8
    keys = [k for a in out["actions"] for k in a["keys"]]
    assert len(keys) == len(set(keys))


def test_equal_fixes_rank_by_severity_and_cap_at_three():
    issues = [
        issue("battery_low", "0xa"),
        issue("battery_low", "0xb"),
        *router_outage(1),
        issue("battery_soon", "0xc", severity="info"),
        issue("battery_soon", "0xd", severity="info"),
        issue("battery_low", "0xe"),
        issue("battery_low", "0xf"),
    ]
    batteries = {
        "0xa": {"type": "AA"},
        "0xb": {"type": "AA"},
        "0xc": {"type": "AAA"},
        "0xd": {"type": "AAA"},
        "0xe": {"type": "CR123A"},
        "0xf": {"type": "CR123A"},
    }
    out = do_first.build(issues, batteries)
    assert [a["id"] for a in out["actions"]] == ["router:0xr1", "batteries:AA", "batteries:CR123A"]
    assert out["cleared"] == 6 and out["total"] == 8


def test_power_loss_is_one_action():
    lead = issue("offline", "0xp0", "Sim lamp", power_area="Kitchen", power_devices=["0xp1", "0xp2"])
    others = [issue("offline", f"0xp{i}", f"Sim plug {i}", behind="0xp0") for i in (1, 2)]
    out = do_first.build([lead, *others, issue("weak_signal", "0xw")])
    (action,) = out["actions"]
    assert action["kind"] == "power" and action["fixes"] == 3
    assert action["title"] == "Check the power in Kitchen" and action["target"] == {"ieee": "0xp0"}


def test_update_action_needs_a_noted_firmware_and_a_waiting_update():
    issues = [
        issue("firmware_note", "0xa", "Sim kitchen plug", severity="info"),
        issue("update", "0xa", "Sim kitchen plug", severity="info"),
        issue("firmware_note", "0xb", "Sim hall plug", severity="info"),
        issue("update", "0xb", "Sim hall plug", severity="info"),
        issue("firmware_note", "0xc", "Sim loft plug", severity="info"),
        issue("naming", "0xd", severity="info"),
    ]
    out = do_first.build(issues)
    (action,) = out["actions"]
    assert action["kind"] == "update" and action["fixes"] == 2 and action["title"] == "Update 2 devices"
    assert action["keys"] == ["firmware_note:0xa", "firmware_note:0xb"]
    # Pending updates are not on Health, so they are not counted.
    assert out["total"] == 4


def test_every_issue_kind_has_a_group():
    assert set(do_first.KIND_GROUP.values()) <= set(do_first.GROUP_ORDER)
    missing = sorted(k for k in KIND_LABELS if do_first.group_of(k) == "other")
    assert missing == []
    assert do_first.group_of("a_kind_added_later") == "other"
    assert do_first.group_of("last_seen_off") == "settings" and do_first.group_of("pairing_open") == "settings"
