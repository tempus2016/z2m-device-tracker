"""Automations at risk: what an automation needs, how reliable a device is, and the ranking on the page."""

from __future__ import annotations

import json
from datetime import datetime, timezone

import automation_risk as risk
from conftest import PLUG, ROUTER_A, SENSOR, START

DEV_S, DEV_P = "0" * 31 + "1", "0" * 31 + "2"
IEEES = {DEV_S: SENSOR, DEV_P: PLUG}
ENTITIES = [
    {"entity_id": "binary_sensor.sim_door", "id": "a" * 32, "device_id": DEV_S},
    {"entity_id": "switch.sim_plug", "id": "b" * 32, "device_id": DEV_P},
    {"entity_id": "light.sim_other", "id": "c" * 32, "device_id": "d" * 32},
]
DOOR = {"trigger": "state", "entity_id": "binary_sensor.sim_door"}
PLUG_ON = {"action": "switch.turn_on", "target": {"entity_id": "switch.sim_plug"}}
BOTH = {"triggers": [DOOR], "actions": [PLUG_ON]}


def iso(ago_days: float) -> str:
    return datetime.fromtimestamp(START - ago_days * 86400, tz=timezone.utc).isoformat()


def source(n, config, **extra):
    base = {"entity_id": f"automation.sim_{n}", "kind": "automation", "name": f"Sim {n}", "id": str(n), "off": False}
    return {**base, "config": config, **extra}


def read(*sources, unread=()):
    return {
        "devices": [{"id": DEV_S, "name": "Door"}, {"id": DEV_P, "name": "Plug"}],
        "entities": ENTITIES,
        "states": [{"entity_id": e["entity_id"], "attributes": {}} for e in ENTITIES],
        "services": frozenset(),
        "sources": list(sources),
        "unread": list(unread),
    }


def used(config):
    rows = risk.needs(read(source(1, config)), IEEES)
    return rows[0]["needs"] if rows else {}


# ------------------------------------------------------------------ what an automation needs


def test_trigger_and_action_are_told_apart():
    assert used(BOTH) == {SENSOR: "reads", PLUG: "acts"}
    assert used({"trigger": {"platform": "device", "device_id": DEV_S, "domain": "zha"}}) == {SENSOR: "reads"}
    assert used({"condition": {"condition": "state", "entity_id": "a" * 32}}) == {SENSOR: "reads"}


def test_conditions_between_actions_count_as_read():
    check = {"condition": "state", "entity_id": "switch.sim_plug"}
    for step in (
        check,
        {"or": [check]},
        {"if": [check], "then": [PLUG_ON]},
        {"choose": [{"conditions": [check], "sequence": [PLUG_ON]}]},
        {"repeat": {"while": [check], "sequence": []}},
        {"wait_for_trigger": [{"trigger": "state", "entity_id": "switch.sim_plug"}]},
        {"parallel": [{"sequence": [check]}]},
    ):
        assert used({"actions": [step]}) == {PLUG: "reads"}, step
    assert used({"sequence": [{"if": "{{ true }}", "then": [PLUG_ON]}]}) == {PLUG: "acts"}


def test_disabled_steps_and_action_data_are_not_conditions():
    check = {"condition": "state", "entity_id": "switch.sim_plug"}
    assert used({"actions": [{**check, "enabled": False}]}) == {}
    assert used({"actions": [{"action": "x.y", "data": {"until": {"entity_id": "switch.sim_plug"}}}]}) == {PLUG: "acts"}


def test_blueprint_input_is_used_without_saying_what_for():
    assert used({"use_blueprint": {"path": "x.yaml", "input": {"door": "binary_sensor.sim_door"}}}) == {SENSOR: "uses"}


def test_scene_untracked_and_unread():
    scene = source(1, None, kind="scene", entities=["switch.sim_plug", "light.sim_other"])
    assert risk.needs(read(scene), IEEES)[0]["needs"] == {PLUG: "acts"}
    assert used({"triggers": [{"entity_id": "light.sim_other"}]}) == {}
    before = risk.needs(read(source(1, BOTH), source(2, BOTH)), IEEES)
    after = risk.needs(read(source(1, None), unread=["automation.sim_1"]), IEEES, before)
    assert [r["entity_id"] for r in after] == ["automation.sim_1"]
    assert "config" not in after[0] and "entities" not in after[0]


def test_clean_drops_what_does_not_fit():
    good = risk.needs(read(source(1, BOTH)), IEEES)
    assert risk.clean([*good, None, {"entity_id": "x"}, {**good[0], "needs": {SENSOR: "odd"}}]) == good
    assert risk.clean(None) is None


# ------------------------------------------------------------------ how reliable a device is


def record(ieee=SENSOR, **extra):
    return {"ieee": ieee, "status": "active", "availability": "online", "first_seen": iso(90), "outages": [], **extra}


def outages(count, hours):
    return [{"start": iso(n + 1), "end": iso(n + 1 - hours / 24)} for n in range(count)]


def reasons(rec, *kinds):
    return [r["k"] for r in risk.device_risk(rec, [{"kind": k, "params": {"n": 9}} for k in kinds], START)["reasons"]]


def test_problems_worst_first_and_unrelated_ones_left_out():
    assert reasons(record(), "battery_soon", "update", "naming", "flapping", "late") == [
        "silent",
        "flapping",
        "battery_soon",
    ]
    assert reasons(record(availability="offline"), "offline") == ["offline"]
    assert risk.device_risk(record(), [{"kind": "battery_soon", "params": {"n": 9}}], START)["reasons"][0]["n"] == 9


def test_outages():
    assert reasons(record(outages=outages(1, 23))) == []
    assert reasons(record(outages=outages(3, 0.1))) == []
    (often,) = risk.device_risk(record(outages=outages(4, 0.1)), [], START)["reasons"]
    assert (often["level"], often["n"], often["pct"]) == ("maybe", 4, 0)
    (long,) = risk.device_risk(record(outages=outages(3, 20)), [], START)["reasons"]
    assert (long["level"], long["pct"]) == ("likely", 8)


def test_not_watched_long_enough_is_not_known():
    assert risk.device_risk(record(), [], START)["known"]
    young = risk.device_risk(record(first_seen=iso(3), outages=outages(5, 5)), [], START)
    assert young == {"reasons": [], "known": False}
    assert not risk.device_risk(record(availability=None), [], START)["known"]
    assert not risk.device_risk(record(first_seen=None), [], START)["known"]


def test_only_a_troubled_router_is_passed_on():
    point = {"ieee": ROUTER_A, "routers": [{"ieee": PLUG}], "device_list": [SENSOR]}
    rows = risk.needs(read(source(1, BOTH)), IEEES)
    records = {SENSOR: record(), PLUG: record(PLUG), ROUTER_A: record(ROUTER_A)}
    fine = risk.risks_for(rows, records, [], [point], START)
    assert fine[SENSOR]["reasons"] == fine[PLUG]["reasons"] == []
    bad = risk.risks_for(rows, records, [{"kind": "flapping", "ieee": ROUTER_A}], [point], START)
    assert [r["router"] for r in bad[SENSOR]["reasons"] + bad[PLUG]["reasons"]] == [ROUTER_A, ROUTER_A]


# ------------------------------------------------------------------ the ranking


def ranked(rows, *issues, **records):
    known = {SENSOR: record(**records.get("sensor", {})), PLUG: record(PLUG, **records.get("plug", {}))}
    listed = [{"ieee": ieee, "kind": kind} for ieee, kind in issues]
    return risk.rank(rows, risk.risks_for(rows, known, listed, [], START))


def test_ranking_counts_and_role():
    rows = risk.needs(
        read(
            source(1, {"actions": [PLUG_ON]}),
            source(2, {"triggers": [DOOR]}),
            source(3, {"triggers": [{**DOOR, "entity_id": "switch.sim_plug"}]}),
            source(4, BOTH, off=True),
        ),
        IEEES,
    )
    out = ranked(rows, (PLUG, "offline"))
    assert [(i["name"], i["level"], i["role"]) for i in out["items"]] == [
        ("Sim 3", "now", "reads"),
        ("Sim 1", "now", "acts"),
    ]
    assert {k: out[k] for k in ("checked", "fine", "unknown", "off")} == {
        "checked": 3,
        "fine": 1,
        "unknown": 0,
        "off": 1,
    }
    assert ranked(rows, sensor={"first_seen": iso(1)})["unknown"] == 1


def test_a_reason_counts_only_for_the_role_it_matters_to():
    rows = risk.needs(read(source(1, BOTH)), IEEES)
    assert ranked(rows, (PLUG, "frozen"), (SENSOR, "missed_commands"))["items"] == []
    (item,) = ranked(rows, (SENSOR, "frozen"), (PLUG, "missed_commands"))["items"]
    assert (item["ieee"], item["reasons"], item["more"]) == (SENSOR, [{"k": "bad_reading"}], 1)
    blueprint = [{**rows[0], "needs": {PLUG: "uses"}}]
    assert ranked(blueprint, (PLUG, "frozen"))["items"] and ranked(blueprint, (PLUG, "missed_commands"))["items"]


def test_devices_put_away_or_removed_do_not_count():
    rows = risk.needs(read(source(1, BOTH)), IEEES)
    out = ranked(rows, (PLUG, "offline"), plug={"status": "removed"}, sensor={"off_duty": {"since": iso(1)}})
    assert out["items"] == [] and out["checked"] == 0


# ------------------------------------------------------------------ tracker


def home(tracker):
    tracker.reads_automations = True
    tracker.data["devices"].update({SENSOR: record(), PLUG: record(PLUG, availability="offline")})
    tracker.ha_device_ids = {SENSOR: DEV_S, PLUG: DEV_P}


def test_tracker_view(tracker, clock):
    assert tracker.automations_at_risk() is None
    home(tracker)
    assert tracker.automations_at_risk()["at"] is None
    # The result of a version that didn't keep this yet is not "no risk".
    tracker.data["automation_check"] = {"at": iso(1), "items": [], "pending": {}, "seen": {}}
    assert tracker.automations_at_risk()["at"] is None
    tracker.set_automation_read(read(source(1, BOTH)), START)
    view = tracker.automations_at_risk()
    assert view["at"] and [i["ieee"] for i in view["items"]] == [PLUG]
    assert tracker.automation_roles() == {SENSOR: {"automation.sim_1": "reads"}, PLUG: {"automation.sim_1": "acts"}}


def test_page_data_and_restart(tracker, make_tracker, clock):
    home(tracker)
    tracker.set_automation_read(read(source(1, BOTH)), START)
    tracker.set_ha_usage({SENSOR: {"automations": [{"entity_id": "automation.sim_1", "name": "Sim 1", "id": "1"}]}})
    page = json.loads(tracker.snapshot_json())
    assert page["automations_at_risk"]["items"][0]["name"] == "Sim 1"
    sensor = next(d for d in page["devices"] if d["ieee"] == SENSOR)
    assert sensor["used_by"]["automations"][0]["role"] == "reads"
    assert "role" not in tracker.used_by(SENSOR)["automations"][0]
    tracker.save()
    again = make_tracker()
    again.load()
    again.reads_automations = True
    assert again.automations_at_risk()["checked"] == 1
