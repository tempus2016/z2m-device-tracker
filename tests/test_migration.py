"""Moving devices between ZHA and Zigbee2MQTT: the order and the plan (migration.py), one record on two
networks (tracker_migration.py), the Home Assistant steps (app_migration.py), the routes and the page."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import migration as mg
import pytest
from conftest import send, z2m_device
from health import active_mutes

WWW = Path(__file__).resolve().parents[1] / "z2m_tracker" / "app" / "www"
SCRIPT = (WWW / "js/migration.js").read_text(encoding="utf-8")
ENGLISH = json.loads((WWW / "i18n/en.json").read_text(encoding="utf-8"))
COORD, NEAR, FAR, LAMP, DOOR, LEAK, STICK = (f"0xf00dcafe0000200{n}" for n in range(1, 8))
Z2M = "zigbee2mqtt"


def zha_entry(ieee: str, name: str, kind: str = "EndDevice", power: str = "Battery") -> dict:
    """An entry of ZHA's list as the ZHA source hands it over (zha.device_entries)."""
    return {"ieee_address": ieee, "friendly_name": name, "type": kind, "power_source": power,
            "interview_state": "SUCCESSFUL", "definition": {"model": "FK-1", "vendor": "FakeCo"}}  # fmt: skip


HOME = [
    zha_entry(COORD, "Coordinator", "Coordinator", "Mains"),
    zha_entry(DOOR, "Hall door"),
    zha_entry(FAR, "Attic plug", "Router", "Mains"),
    zha_entry(NEAR, "Office plug", "Router", "Mains"),
    zha_entry(LEAK, "Kitchen leak sensor"),
    zha_entry(LAMP, "Desk lamp", "EndDevice", "Mains (single phase)"),
]


def link(source: str, target: str) -> dict:
    return {"sourceIeeeAddr": source, "targetIeeeAddr": target, "lqi": 120, "relationship": 2}


def zha_list(tracker, *gone: str) -> None:
    tracker.apply_device_list("zha", [d for d in HOME if d["ieee_address"] not in gone])


def z2m_list(tracker, *ieees: str, names: dict | None = None) -> None:
    devices = [z2m_device(STICK, "Coordinator", "Coordinator")]
    devices += [z2m_device(i, (names or {}).get(i, i)) for i in ieees]
    send(tracker, "bridge/devices", devices)


@pytest.fixture
def home(make_tracker, clock):
    tracker = make_tracker([Z2M, "zha"])
    zha_list(tracker)
    links = [link(COORD, NEAR), link(NEAR, FAR), link(FAR, DOOR)]
    nodes = [{"ieeeAddr": d["ieee_address"]} for d in HOME]
    tracker.apply_networkmap("zha", {"nodes": nodes, "links": links})
    for entry in HOME:
        tracker.apply_availability("zha", entry["friendly_name"], "online")
    z2m_list(tracker)
    clock.advance(hours=1)
    return tracker


ALL = [NEAR, FAR, LAMP, DOOR, LEAK]


def start(tracker, *ieees: str) -> None:
    assert tracker.start_migration("zha", Z2M, list(ieees or ALL)) == {"ok": True}


def device(tracker, ieee: str) -> dict:
    return tracker.data["devices"][ieee]


def state_of(tracker, ieee: str) -> str:
    return tracker.data["migration"]["devices"][ieee]["state"]


def moves(tracker, ieee: str) -> int:
    return sum(1 for e in tracker.data["events"] if e["ieee"] == ieee and e["kind"] == "moved")


# ------------------------------------------------------------------ the order


def test_routers_first_nearest_the_coordinator_then_mains_then_battery(home):
    start(home)
    rows = home.data["migration"]["devices"]
    assert list(rows) == [NEAR, FAR, LAMP, DOOR, LEAK]
    assert [rows[i]["hops"] for i in (NEAR, FAR, DOOR)] == [1, 2, 3] and rows[LEAK]["hops"] is None


def test_a_router_the_map_does_not_know_comes_after_the_known_ones():
    row = {"kind": "router", "area": None}
    rows = {"a": {**row, "name": "A", "hops": None}, "b": {**row, "name": "B", "hops": 4}}
    assert mg.order(rows) == ["b", "a"]


def test_a_battery_device_passes_nothing_on():
    records = {
        COORD: {"type": "Coordinator", "routing": {"neighbours": [{"ieee": DOOR}]}},
        DOOR: {"type": "EndDevice", "routing": {"neighbours": [{"ieee": FAR}]}},
        FAR: {"type": "Router", "routing": None},
    }
    assert mg.hops(records) == {COORD: 0, DOOR: 1}


# ------------------------------------------------------------------ the same address on two networks


def test_a_device_in_the_plan_waits_for_the_user(home):
    start(home)
    z2m_list(home, NEAR, names={NEAR: "0xnew"})
    for _ in range(3):
        zha_list(home)
        z2m_list(home, NEAR, names={NEAR: "0xnew"})
    assert state_of(home, NEAR) == "seen" and state_of(home, FAR) == "waiting"
    record = device(home, NEAR)
    assert (record["instance"], record["friendly_name"]) == ("zha", "Office plug") and moves(home, NEAR) == 0
    # What it says on the new side isn't put on the old record either.
    seen = record["last_seen"]
    send(home, "0xnew", {"temperature": 99, "linkquality": 7})
    send(home, "bridge/event", {"type": "device_joined", "data": {"ieee_address": NEAR, "friendly_name": "0xnew"}})
    assert record["last_seen"] == seen and "temperature" not in record["readings"]


def test_carried_over_it_keeps_everything_and_the_old_list_no_longer_counts(home, clock):
    home.set_note(NEAR, "Behind the desk")
    device(home, NEAR)["critical"] = True
    device(home, NEAR)["area"] = "Office"
    start(home)
    z2m_list(home, NEAR, names={NEAR: "0xnew"})
    send(home, "0xnew/availability", {"state": "online"})
    z2m_list(home, NEAR, names={NEAR: "0xnew"})
    home.apply_availability("zha", "Office plug", "offline")
    taken = home.migration_take(NEAR)
    assert taken["ok"] and (taken["name"], taken["area"], taken["to"]) == ("Office plug", "Office", Z2M)
    record = device(home, NEAR)
    assert record["instance"] == Z2M and record["note"] == "Behind the desk" and record["critical"]
    # Online comes from what Zigbee2MQTT said while the device waited, and the outage on the old side ended.
    assert record["availability"] == "online" and record["outages"][-1]["end"]
    assert (
        record["first_seen"]
        and record["last_seen"]
        and {"Office plug", "0xnew"} <= {n["name"] for n in record["names"]}
    )
    for _ in range(3):
        zha_list(home)
        home.apply_availability("zha", "Office plug", "offline")
        home.apply_state("zha", "Office plug", {"linkquality": 3})
        z2m_list(home, NEAR, names={NEAR: "0xnew"})
    assert record["instance"] == Z2M and record["availability"] == "online" and moves(home, NEAR) == 1
    assert record["lqi"] != 3 and state_of(home, NEAR) == "carried"
    # A map of the old network says nothing about it any more.
    home.apply_networkmap("zha", {"nodes": [{"ieeeAddr": NEAR}], "links": [link(NEAR, COORD)]})
    assert not (record.get("routing") or {}).get("neighbours")
    zha_list(home, NEAR)
    assert state_of(home, NEAR) == "done" and "twin_on" not in record and record["status"] == "active"


def test_removed_from_the_old_side_first_is_done_at_once(home):
    start(home)
    z2m_list(home, NEAR)
    zha_list(home, NEAR)
    assert device(home, NEAR)["status"] == "removed" and state_of(home, NEAR) == "seen"
    z2m_list(home, NEAR)
    assert device(home, NEAR)["instance"] == "zha"
    assert home.migration_take(NEAR)["ok"]
    assert device(home, NEAR)["status"] == "active" and device(home, NEAR)["instance"] == Z2M
    assert state_of(home, NEAR) == "done"


def test_from_zigbee2mqtt_to_zha(home):
    z2m_list(home, "0xf00dcafe00002010", names={"0xf00dcafe00002010": "Shed plug"})
    plug = "0xf00dcafe00002010"
    device(home, plug)["device_settings"] = {"power_on_behavior": "previous"}
    assert home.start_migration(Z2M, "zha", [plug])["ok"]
    row = home.data["migration"]["devices"][plug]
    assert row["settings"] == ["power on behavior: previous"]
    home.apply_device_list("zha", [*HOME, zha_entry(plug, "FakeCo FK-1", "Router", "Mains")])
    assert state_of(home, plug) == "seen" and device(home, plug)["instance"] == Z2M
    assert home.migration_take(plug)["ok"] and device(home, plug)["instance"] == "zha"
    z2m_list(home, plug)
    send(home, "bridge/event", {"type": "device_leave", "data": {"ieee_address": plug}})
    assert device(home, plug)["instance"] == "zha"
    assert not [e for e in home.data["events"] if e["ieee"] == plug and e["kind"] == "left"]
    z2m_list(home)
    assert state_of(home, plug) == "done"


def test_only_a_seen_device_can_be_carried(home):
    start(home, NEAR)
    assert not home.migration_take(NEAR)["ok"] and not home.migration_take(DOOR)["ok"]
    z2m_list(home, NEAR)
    z2m_list(home)
    assert state_of(home, NEAR) == "waiting" and not home.migration_take(NEAR)["ok"]


def test_without_a_plan_a_device_still_follows_the_list_by_itself(home):
    z2m_list(home, NEAR)
    assert device(home, NEAR)["instance"] == Z2M


def test_a_cancelled_move_leaves_a_seen_device_until_it_is_removed(home):
    start(home)
    z2m_list(home, NEAR)
    assert home.end_migration()["ok"] and "migration" not in home.data and not home.end_migration()["ok"]
    for _ in range(2):
        z2m_list(home, NEAR)
        zha_list(home)
    assert device(home, NEAR)["instance"] == "zha" and moves(home, NEAR) == 0
    zha_list(home, NEAR)
    z2m_list(home, NEAR)
    assert device(home, NEAR)["instance"] == Z2M and "twin_on" not in device(home, NEAR)


def test_a_network_that_is_gone_for_good_lets_go(home, clock):
    start(home)
    z2m_list(home, NEAR)
    home.end_migration()
    home.set_bridge_state("zha", "offline")
    z2m_list(home, NEAR)
    assert device(home, NEAR)["instance"] == "zha"
    clock.advance(days=2)
    z2m_list(home, NEAR)
    assert device(home, NEAR)["instance"] == Z2M


def test_a_forgotten_device_leaves_the_plan(home):
    start(home, NEAR, FAR)
    home.forget(NEAR)
    assert home.migration_brief()["devices"] == {FAR: "waiting"}
    assert not home.migration_now(NEAR)["ok"]
    z2m_list(home, NEAR)
    assert list(home.data["migration"]["devices"]) == [FAR] and device(home, NEAR)["instance"] == Z2M


# ------------------------------------------------------------------ the plan


def test_what_can_not_be_planned(home):
    assert not home.start_migration("zha", "zha", [NEAR])["ok"]
    assert not home.start_migration("zha", "nope", [NEAR])["ok"]
    assert not home.start_migration(["zha"], Z2M, [NEAR])["ok"]
    for devices in (None, [], [COORD], ["0xf00dcafe00009999"], [{}], [NEAR, STICK]):
        assert not home.start_migration("zha", Z2M, devices)["ok"], devices
    start(home)
    assert not home.start_migration("zha", Z2M, [NEAR])["ok"]


def test_quiet_for_a_while_and_never_a_critical_or_safety_device(home, clock):
    device(home, LAMP)["critical"] = True
    start(home)
    muted = lambda ieee: "offline" in active_mutes(device(home, ieee), clock.now)  # noqa: E731
    assert not muted(NEAR)
    assert home.migration_now(NEAR)["quiet_until"] == int(clock.now) + mg.QUIET
    assert muted(NEAR) and home.is_moving(NEAR) and device(home, NEAR)["muted"] == {}
    for ieee in (LAMP, LEAK):
        assert home.migration_now(ieee) == {"ok": True, "quiet_until": None} and not muted(ieee)
    device(home, NEAR)["critical"] = True
    assert not muted(NEAR) and not home.is_moving(NEAR)
    device(home, NEAR)["critical"] = False
    clock.advance(mg.QUIET + 1)
    assert not muted(NEAR)


def test_expected_joins_and_leaves_are_not_announced(home):
    said = []
    home.on_event = said.append
    start(home)
    home.migration_now(NEAR)
    zha_list(home, NEAR, FAR)
    assert [(e["ieee"], e["kind"]) for e in said] == [(FAR, "left")]


def test_pause_skip_and_the_users_own_mutes(home, clock):
    home.set_muted(NEAR, "offline", True)
    before = json.dumps(device(home, NEAR)["muted"])
    start(home)
    home.migration_now(FAR)
    assert home.pause_migration(True)["ok"] and "migrating" not in device(home, FAR)
    assert not home.migration_now(FAR)["ok"]
    z2m_list(home, FAR)
    assert state_of(home, FAR) == "seen" and home.migration_take(FAR)["error"] == "The move is paused"
    home.pause_migration(False)
    assert home.migration_skip(FAR, True)["ok"] and state_of(home, FAR) == "skipped"
    assert not home.migration_skip(FAR, True)["ok"]
    assert home.migration_skip(FAR, False)["ok"] and state_of(home, FAR) == "waiting"
    home.end_migration()
    assert json.dumps(device(home, NEAR)["muted"]) == before


def test_it_survives_a_restart(home, make_tracker, clock):
    start(home)
    home.migration_now(DOOR)
    z2m_list(home, NEAR, FAR)
    assert home.migration_take(NEAR)["ok"]
    home.save(force=True)
    again = make_tracker([Z2M, "zha"])
    again.load()
    assert again.migration_brief() == home.migration_brief()
    assert again.is_moving(DOOR) and again.migration_take(FAR)["error"].startswith(
        "The new network's device list hasn't"
    )
    zha_list(again)
    z2m_list(again, NEAR, FAR)
    assert device(again, NEAR)["instance"] == Z2M and device(again, FAR)["instance"] == "zha"
    assert again.migration_take(FAR)["ok"]


def test_it_is_in_the_backup(home, clock):
    start(home)
    before = json.loads(home.backup())
    z2m_list(home, NEAR)
    home.migration_take(NEAR)
    assert home.restore(before)["ok"]
    assert state_of(home, NEAR) == "waiting" and device(home, NEAR)["instance"] == "zha"
    z2m_list(home, NEAR)
    assert state_of(home, NEAR) == "seen" and device(home, NEAR)["instance"] == "zha"
    home.end_migration()
    before["history"]["migration"] = {"from": "zha", "to": "matter", "devices": {NEAR: {}}}
    assert home.restore(before)["ok"] and "migration" not in home.data


def test_a_damaged_plan_is_cleaned():
    row = {"state": "waiting", "kind": "router"}
    good = {"from": "zha", "to": Z2M, "devices": {NEAR: row}}
    assert mg.clean(good)["devices"][NEAR]["uses"] is None
    for bad in (None, [], {}, {**good, "to": "zha"}, {**good, "from": 3}, {**good, "devices": {"x": row}}):
        assert mg.clean(bad) is None
    odd = {**row, "hops": "2", "groups": [1, "A"], "entities": [["light.a", 1], ["x"], 3], "uses": [2, {"name": "N"}],
           "quiet_until": float("nan"), "steps": [{"key": "rm"}, {"key": "name", "ok": 1, "detail": 4}]}  # fmt: skip
    out = mg.clean({**good, "devices": {NEAR: odd, FAR: {"state": "?"}}})["devices"]
    assert list(out) == [NEAR]
    assert out[NEAR]["hops"] is None and out[NEAR]["groups"] == ["A"] and out[NEAR]["entities"] == [["light.a", None]]
    assert out[NEAR]["uses"] == [{"kind": "automation", "name": "N", "id": None}]
    assert out[NEAR]["steps"] == [{"key": "name", "ok": False, "detail": ""}] and out[NEAR]["quiet_until"] is None
    json.dumps(out, allow_nan=False)


# ------------------------------------------------------------------ Home Assistant


def test_only_sure_entity_matches():
    old = [["switch.plug", None], ["sensor.p", "power"], ["binary_sensor.door", "opening"], ["sensor.t1", "temperature"],
           ["sensor.t2", "temperature"], ["sensor.odd", None]]  # fmt: skip
    new = [
        ["switch.new", "outlet"],
        ["sensor.new_p", "power"],
        ["binary_sensor.new", "door"],
        ["sensor.new_t", "temperature"],
    ]
    pairs, by_hand = mg.match_entities(old, new)
    assert pairs == [
        ("binary_sensor.new", "binary_sensor.door"),
        ("sensor.new_p", "sensor.p"),
        ("switch.new", "switch.plug"),
    ]
    assert by_hand == ["sensor.t1", "sensor.t2", "sensor.odd"]
    assert mg.match_entities([["light.a", None]], [["light.a", None]]) == ([], [])


class FakeHome:
    """Home Assistant's registries with the plug on both sides."""

    available = True

    def __init__(self) -> None:
        address = ":".join(re.findall("..", NEAR[2:]))
        self.devices = [
            {"id": "old", "identifiers": [["zha", address]]},
            {"id": "new", "identifiers": [["mqtt", f"zigbee2mqtt_{NEAR}"]]},
        ]
        self.entities = [
            {"entity_id": "switch.office_plug", "device_id": "old", "platform": "zha"},
            {"entity_id": "sensor.office_plug_power", "device_id": "old", "platform": "zha"},
            {
                "entity_id": "sensor.office_plug_lqi",
                "device_id": "old",
                "platform": "zha",
                "entity_category": "diagnostic",
            },
            {"entity_id": "switch.0xnew", "device_id": "new", "platform": "mqtt"},
            {"entity_id": "sensor.0xnew_power", "device_id": "new", "platform": "mqtt"},
        ]
        self.calls: list[tuple] = []

    def device_lists(self):
        power = {"device_class": "power"}
        states = [
            {"entity_id": e["entity_id"], "attributes": power if "power" in e["entity_id"] else {}}
            for e in self.entities
        ]
        return self.devices, self.entities, states

    def set_entity_id(self, now: str, wanted: str) -> None:
        if any(e["entity_id"] == wanted for e in self.entities):
            raise RuntimeError("Entity with this ID is already registered")
        next(e for e in self.entities if e["entity_id"] == now)["entity_id"] = wanted

    def list_areas(self):
        return [{"id": "office", "name": "Office"}]

    def set_device_area(self, *args) -> None:
        self.calls.append(("area", *args))

    def set_device_name(self, *args) -> None:
        self.calls.append(("name", *args))

    def device_references(self, device_id: str) -> list[dict]:
        return [{"kind": "automation", "name": "Desk", "id": "1", "places": ["trigger"]}] if device_id == "old" else []


@pytest.fixture
def app(home, monkeypatch):
    import main  # noqa: F401, I001 - the routes read the state main builds, so main loads first
    import app_migration
    import app_replace
    import routes_network

    ha = FakeHome()
    for module in (app_migration, app_replace):
        monkeypatch.setattr(module, "home_assistant", ha)
        monkeypatch.setattr(module, "tracker", home)
    monkeypatch.setattr(app_replace.time, "sleep", lambda _: None)
    monkeypatch.setattr(app_migration, "refresh_home_assistant", lambda: None)
    monkeypatch.setattr(routes_network, "tracker", home)
    home.rename_calls = []

    def rename(ieee: str, name: str) -> dict:
        home.rename_calls.append((ieee, name))
        for entity in ha.entities:
            entity["entity_id"] = entity["entity_id"].replace("0xnew", "renamed")
        return {"ok": True, "error": None}

    monkeypatch.setattr(home, "rename", rename)
    return ha, routes_network


EVERY = {"name": True, "area": True, "entity_ids": True}


def test_confirming_carries_name_area_and_entity_ids(home, app):
    ha, routes = app
    device(home, NEAR)["area"] = "Office"
    body = {"from": "zha", "to": Z2M, "devices": [NEAR, FAR]}
    assert routes._post_migration_start(body, "") == (200, {"ok": True})
    assert home.data["migration"]["devices"][NEAR]["entities"] == [
        ["sensor.office_plug_power", "power"],
        ["switch.office_plug", None],
    ]
    assert routes._post_migration_carry({"carry": EVERY}, NEAR)[0] == 409 and not home.rename_calls and not ha.calls
    z2m_list(home, NEAR, names={NEAR: "0xnew"})
    status, result = routes._post_migration_carry({"carry": EVERY}, NEAR)
    assert status == 200 and result["complete"], result
    assert home.rename_calls == [(NEAR, "Office plug")] and ha.calls == [("area", "new", "office")]
    ids = {e["entity_id"]: e["device_id"] for e in ha.entities}
    assert ids["switch.office_plug"] == ids["sensor.office_plug_power"] == "new"
    assert ids["switch.office_plug_old"] == "old" and result["refs"][0]["name"] == "Desk"
    # Asked again, the IDs that moved stay where they are.
    assert routes._post_migration_carry({"carry": {"entity_ids": True}}, NEAR)[1]["steps"][0]["ok"]
    assert {e["entity_id"]: e["device_id"] for e in ha.entities} == ids


def test_nothing_ticked_changes_nothing_in_home_assistant(home, app):
    ha, routes = app
    start(home, NEAR)
    z2m_list(home, NEAR)
    before = json.dumps(ha.entities)
    status, result = routes._post_migration_carry({"carry": {"name": "yes"}}, NEAR)
    assert status == 200 and result["steps"] == [] and device(home, NEAR)["instance"] == Z2M
    assert json.dumps(ha.entities) == before and not ha.calls and not home.rename_calls


def test_a_step_that_fails_is_told_and_can_be_done_again(home, app):
    ha, routes = app
    device(home, NEAR)["area"] = "Office"
    start(home, NEAR)
    z2m_list(home, NEAR)
    new = ha.devices.pop()
    result = routes._post_migration_carry({"carry": {"area": True}}, NEAR)[1]
    assert result["ok"] and not result["complete"] and "isn't in Home Assistant" in result["steps"][0]["detail"]
    ha.devices.append(new)
    assert routes._post_migration_carry({"carry": {"area": True}}, NEAR)[1]["complete"]
    assert home.data["migration"]["devices"][NEAR]["steps"] == [{"key": "area", "ok": True, "detail": "Set to Office"}]


def test_to_zha_the_name_is_set_in_home_assistant(home, app):
    import app_migration

    ha, _ = app
    steps = []
    step = lambda key, ok, detail="": steps.append((key, ok))  # noqa: E731
    assert app_migration._name(NEAR, "Office plug", "zha", ha.devices[0], "", step) is False
    app_migration._name(NEAR, "Office plug", "zha", None, "gone", step)
    assert ha.calls == [("name", "old", "Office plug")] and steps == [("name", True), ("name", False)]


def test_routes(home, app, monkeypatch):
    import web_server

    _, routes = app
    monkeypatch.setitem(web_server.Handler._get.__globals__, "tracker", home)

    def view() -> dict:
        handler, answers = object.__new__(web_server.Handler), []
        handler.path, handler._allowed, handler._demo_view = "/api/migration", lambda: True, lambda: None
        handler._json = lambda status, payload: answers.append(
            (status, json.loads(json.dumps(payload, allow_nan=False)))
        )
        handler._get()
        assert answers[0][0] == 200
        return answers[0][1]

    assert [r["ieee"] for r in view()["choices"]["zha"]] == ALL and view()["move"] is None
    assert routes._post_migration_start({"from": "zha"}, "")[0] == 400
    assert routes._post_migration_pause({"paused": True}, "")[0] == routes._post_migration_end({}, "")[0] == 409
    start(home, NEAR)
    for do, status in (
        ("now", 200),
        ("unskip", 409),
        ("skip", 200),
        ("unskip", 200),
        ("done", 409),
        ("x", 400),
        ([], 400),
    ):
        assert routes._post_migration_device({"do": do}, NEAR)[0] == status, do
    assert routes._post_migration_device({"do": "now"}, DOOR)[0] == 409
    assert view()["rows"][0]["on_old"] and "entities" in view()["rows"][0]
    assert routes._post_migration_pause({"paused": True}, "")[0] == 200 and view()["move"]["paused"]
    assert routes._post_migration_end({}, "")[0] == 200


# ------------------------------------------------------------------ the page

STUB = r"""
const [EN, VIEWS] = JSON.parse(require('fs').readFileSync(process.argv[2], 'utf-8'));
const missing = new Set();
const t = (key, vars = {}) => { let s = EN[key]; if (s === undefined) { missing.add(key); return key; }
  if (typeof s === "object") s = vars.n === 1 ? s.one : s.other;
  return s.replace(/\{(\w+)\}/g, (m, k) => { if (vars[k] === undefined || vars[k] === null) missing.add(`${key} {${k}}`); return String(vars[k]); }); };
const esc = (s) => String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/"/g, "&quot;");
const th = (key, vars) => t(key, vars), ic = () => "<i></i>", fmtDate = (x) => `date ${x}`, listOf = (x) => x.join(", ");
const nameOf = () => "<b>Sim", devLink = (i) => esc("<b>Sim " + i), netLabel = (x) => `<b>Sim ${x}`, stackOfNet = (x) => (x === "zha" ? "zha" : "z2m");
const state = { byIeee: new Map() }, actions = {}, document = { activeElement: null };
const part = { scrollTop: 0, focus() {} };
const el = { innerHTML: "", addEventListener() {}, contains: () => false, querySelector: () => part }, $ = () => el;
"""
RUN = r"""
const out = VIEWS.map((data) => { let html = "";
  for (const said of ["", "x"]) { state.migration = { data, pair: 0, off: new Set(), open: new Set(), refs: { [data.rows[0]?.ieee]: [{ kind: "automation", name: "<b>Sim", id: "1" }] }, said }; renderMigration(); html += el.innerHTML; }
  if (html.includes("<b>Sim") || /undefined|\[object|NaN|>null/.test(html)) { const at = html.search(/<b>Sim|undefined|\[object|NaN|>null/); throw new Error(html.slice(Math.max(0, at - 200), at + 100)); }
  return html; });
console.log(JSON.stringify({ out, missing: [...missing] }));
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_every_state_draws_with_all_its_texts(home, make_tracker, clock, tmp_path):
    views = [home.migration_view(), make_tracker(["zha"]).migration_view(), make_tracker([Z2M, "zha"]).migration_view()]
    start(home)
    home.migration_now(LAMP)
    z2m_list(home, NEAR, FAR, DOOR)
    home.migration_take(NEAR)
    home.migration_steps(
        NEAR, [{"key": "name", "ok": True, "detail": "<b>Sim"}, {"key": "area", "ok": False, "detail": "No"}]
    )
    home.migration_take(DOOR)
    home.migration_tick(DOOR)
    home.migration_skip(LEAK, True)
    full = home.migration_view()
    lost = {
        "groups": ["<b>Sim"],
        "bindings": ["<b>Sim"],
        "settings": ["<b>Sim"],
        "uses": [{"kind": "automation", "name": "<b>Sim", "id": '"'}],
    }
    views += [full, {**full, "rows": [{**r, **lost, "on_old": False} for r in full["rows"]]}, {**full, "nets": []}]
    home.pause_migration(True)
    views.append({**home.migration_view(), "nets": [{"key": Z2M, "stack": "z2m", "offline": True}]})
    views.append(
        {**full, "move": {**full["move"], "from": Z2M, "to": "zha"}, "rows": [{**full["rows"][0], "state": "carried"}]}
    )
    page, data = tmp_path / "page.js", tmp_path / "data.json"
    page.write_text(STUB + SCRIPT.replace('"use strict";', "") + RUN, encoding="utf-8")
    data.write_text(json.dumps([ENGLISH, views]), encoding="utf-8")
    run = subprocess.run(["node", str(page), str(data)], capture_output=True, text=True, timeout=60, check=False)
    assert run.returncode == 0, run.stderr[-2000:]
    got = json.loads(run.stdout)
    assert got["missing"] == []
    out = got["out"]
    assert "migration-start" in out[0] and "migration-start" not in out[1]
    assert 'data-do="one"' in out[3] and 'data-do="retry"' in out[3] and "migration-pair" in out[3]
    assert 'data-do="' not in out[6] and "/config/zha/add" in out[7]


def test_no_text_is_left_over_and_the_page_is_wired():
    used = "".join((WWW / f"js/{f}.js").read_text(encoding="utf-8") for f in ("migration", "core", "upkeep"))
    for key in (k for k in ENGLISH if k.startswith("migration.")):
        stem = re.escape(key.rsplit(".", 1)[0]) + r"\.\$\{"
        base = re.escape(re.sub(r"\.\w+_hint$", "", key)) + "|" + re.escape("migration.carry.${k}_hint")
        assert f'"{key}"' in used or re.search(stem, used) or re.search(base, used), key
    core = (WWW / "js/core.js").read_text(encoding="utf-8")
    icons = set(re.findall(r'ic\("([a-z-]+)"', SCRIPT)) | set(
        re.findall(r': "([a-z-]+)"[,}\s]', SCRIPT.split("MG_ICON = ")[1].split(";")[0])
    )
    assert icons and all(f'"{icon}":' in core for icon in icons), icons
    source = (WWW / "js/device.js").read_text(encoding="utf-8")
    assert "${migrationNote(d)}</div>" in source[source.index("const pageHtml =") :]
    assert '<dialog class="more wide" id="migrationDlg"' in (WWW / "index.html").read_text(encoding="utf-8")
