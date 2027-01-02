"""The list of changes made from the app, undoing one (tracker_setup_log.py) and the setup snapshots (tracker_setups.py)."""

from __future__ import annotations

import json

import pytest
from conftest import COORD, send, z2m_device
from setup_compare import compare, same
from tracker_setup_log import clean_log

LAMP = "0xf00dcafe00000001"
REMOTE = "0xf00dcafe00000002"
PLUG = "0xf00dcafe00000003"
NET = "zigbee2mqtt"
IO = {"input": ["genBasic", "genGroups", "genOnOff"], "output": ["genOnOff", "genLevelCtrl"]}


class Home:
    """A Zigbee2MQTT that does what it is asked."""

    def __init__(self, tracker) -> None:
        self.tracker = tracker
        self.sent: list[tuple[str, dict]] = []
        self.fail: set[str] = set()
        self.quiet = False
        self.config = {i: {"friendly_name": n} for i, n in ((LAMP, "Lamp"), (REMOTE, "Remote"), (PLUG, "Plug"))}
        self.config[LAMP]["retain"] = True
        self.binds: list[tuple[str, str]] = [("genOnOff", LAMP), ("genPowerCfg", COORD)]
        self.groups = {5: {"name": "Hall", "members": [(LAMP, 1)], "scenes": [{"id": 1, "name": "Dim"}]}}
        self.group_config: dict = {"5": {"friendly_name": "Hall", "transition": 2}}
        tracker.publish = self.publish
        self.all()
        self.all()

    def all(self) -> None:
        if self.quiet:
            return
        config = {"devices": self.config, "groups": self.group_config, "mqtt": {"server": "a", "password": "s3cret"}}
        send(self.tracker, "bridge/info", {"version": "2.15.0", "config": config})
        groups = [
            {
                "id": gid,
                "friendly_name": g["name"],
                "scenes": g["scenes"],
                "members": [{"ieee_address": i, "endpoint": e} for i, e in g["members"]],
            }
            for gid, g in self.groups.items()
        ]
        send(self.tracker, "bridge/groups", groups)
        binds = [
            {"cluster": c, "target": {"type": "group", "id": int(t)}}
            if t.isdigit()
            else {"cluster": c, "target": {"type": "endpoint", "ieee_address": t, "endpoint": 1}}
            for c, t in self.binds
        ]
        devices = [{"ieee_address": COORD, "type": "Coordinator", "friendly_name": "Coordinator"}]
        for ieee, conf in self.config.items():
            ends = {"1": {"clusters": IO, "bindings": binds if ieee == REMOTE else []}}
            kind = "EndDevice" if ieee == REMOTE else "Router"
            devices.append(z2m_device(ieee, conf["friendly_name"], kind, endpoints=ends))
        send(self.tracker, "bridge/devices", devices)

    def _gid(self, p: dict) -> int:
        wanted = str(p.get("group") or p.get("from") or p.get("id"))
        return next(g for g, v in self.groups.items() if wanted in (str(g), v["name"]))

    def publish(self, topic: str, p: dict, *_) -> None:
        path = topic.removeprefix(f"{NET}/bridge/request/")
        self.sent.append((path, {k: v for k, v in p.items() if k != "transaction"}))
        data: dict = {}
        if path not in self.fail:
            data = self.do(path, p) or {}
        ok = {"status": "error", "error": "No"} if path in self.fail else {"status": "ok"}
        send(self.tracker, f"bridge/response/{path}", {**ok, "data": data, "transaction": p["transaction"]})
        self.all()

    def do(self, path: str, p: dict) -> dict | None:
        if path == "device/rename":
            self.config[p["from"]]["friendly_name"] = p["to"]
        elif path == "device/options":
            conf = self.config[p["id"]]
            conf.update(p["options"])
            self.config[p["id"]] = {k: v for k, v in conf.items() if v is not None}
        elif path in ("device/bind", "device/unbind"):
            names = {v["name"]: str(g) for g, v in self.groups.items()}
            pairs = [(c, names.get(p["to"], p["to"])) for c in p["clusters"]]
            rest = [b for b in self.binds if b not in pairs]
            self.binds = rest + pairs if path.endswith("/bind") else rest
        elif path == "group/add":
            gid = int(p.get("id") or 9)
            self.groups[gid] = {"name": p["friendly_name"], "members": [], "scenes": []}
            self.group_config[str(gid)] = {"friendly_name": p["friendly_name"]}
            return {"id": gid, "friendly_name": p["friendly_name"]}
        elif path == "group/remove":
            gid = self._gid(p)
            del self.groups[gid], self.group_config[str(gid)]
        elif path == "group/rename":
            self.groups[self._gid(p)]["name"] = p["to"]
        elif path == "group/options":
            self.group_config[str(self._gid(p))].update(p["options"])
        elif path == "group/members/add":
            self.groups[self._gid(p)]["members"].append((p["device"], p["endpoint"]))
        elif path == "group/members/remove":
            self.groups[self._gid(p)]["members"].remove((p["device"], p["endpoint"]))
        elif path == "group/members/remove_all":
            for g in self.groups.values():
                g["members"] = [m for m in g["members"] if m[0] != p["device"]]
        return None


@pytest.fixture
def home(tracker, clock):
    return Home(tracker)


def log(tracker) -> list[dict]:
    return tracker.setup_log(NET)


def undo_last(tracker, **more) -> dict:
    return tracker.undo_change(log(tracker)[0]["id"], **more)


def member(ieee: str) -> dict:
    return {"ieee": ieee, "endpoint": 1}


def bindings(tracker) -> set[str]:
    return {b["key"] for b in tracker.data["devices"][REMOTE]["bindings"]}


def test_a_name_goes_back_and_the_undo_can_be_undone(tracker, home):
    assert log(tracker) == []
    assert tracker.rename(LAMP, "Desk")["ok"]
    [row] = log(tracker)
    assert (row["kind"], row["old"], row["new"], row["undo"]) == ("name", "Lamp", "Desk", "yes")
    assert undo_last(tracker)["ok"] and home.config[LAMP]["friendly_name"] == "Lamp"
    newest, first = log(tracker)
    assert first["undone"] and first["undo"] == "no" and newest["undo"] == "yes"
    assert undo_last(tracker)["ok"] and home.config[LAMP]["friendly_name"] == "Desk"
    assert tracker.undo_change(first["id"])["refused"] and tracker.undo_change("nope")["refused"]


def test_what_was_changed_again_is_left_alone(tracker, clock, home):
    tracker.rename(LAMP, "Desk")
    home.config[LAMP]["friendly_name"] = "Shelf"
    home.all()
    assert log(tracker)[0]["undo"] == "wait", "the lists may still be on their way"
    clock.advance(minutes=1)
    assert log(tracker)[0]["undo"] == "moved"
    sent = len(home.sent)
    assert undo_last(tracker)["refused"] and len(home.sent) == sent


def test_a_refused_change_is_not_noted(tracker, home):
    home.fail = {"device/rename", "group/add"}
    assert not tracker.rename(LAMP, "Desk")["ok"]
    assert not tracker.create_group(NET, "New", None, [])["ok"]
    assert log(tracker) == []


def test_options_go_back_one_by_one(tracker, home):
    assert tracker.set_device_options(LAMP, {"retain": False, "debounce": 2})["ok"]
    [row] = log(tracker)
    assert row["old"] == {"retain": True, "debounce": None} and row["new"] == {"retain": False, "debounce": 2}
    home.config[LAMP]["debounce"] = 5
    home.all()
    assert undo_last(tracker)["ok"]
    assert home.config[LAMP]["retain"] is True and home.config[LAMP]["debounce"] == 5


def test_bindings_go_back(tracker, home):
    had = bindings(tracker)
    assert tracker.unbind(REMOTE, f"{LAMP}/1", "1")["ok"]
    [row] = log(tracker)
    assert row["kind"] == "unbound" and row["labels"] == ["genOnOff → Lamp"]
    assert bindings(tracker) != had and not tracker.data["devices"][REMOTE].get("lost_bindings")
    assert undo_last(tracker)["ok"] and bindings(tracker) == had
    assert log(tracker)[0]["kind"] == "bound"
    assert undo_last(tracker)["ok"] and bindings(tracker) != had
    assert not tracker.data["devices"][REMOTE].get("lost_bindings"), "asked for, so not lost"


def test_only_the_clusters_that_were_bound_are_noted(tracker, home):
    payload = {"from": REMOTE, "from_endpoint": 1, "to": "Hall", "clusters": ["genOnOff", "genLevelCtrl"]}
    home.do = lambda path, p: {"failed": ["genOnOff"]}
    tracker.request(NET, "device/bind", payload)
    assert log(tracker)[0]["new"] == ["1:genLevelCtrl>group:5"]


def test_a_groups_members_name_and_settings_go_back(tracker, home):
    assert tracker.change_group_members(NET, "5", [member(PLUG), member(REMOTE)], [])["ok"]
    [row] = log(tracker)
    assert row["kind"] == "joined" and sorted(row["labels"]) == ["Plug", "Remote"]
    assert undo_last(tracker)["ok"] and home.groups[5]["members"] == [(LAMP, 1)]
    assert tracker.change_group(NET, "5", "Landing", {"transition": None, "retain": True})["ok"]
    name, options = log(tracker)[:2]
    assert name["kind"] == "group_name" and options["old"] == {"transition": 2, "retain": False}
    assert tracker.undo_change(options["id"])["ok"] and tracker.undo_change(name["id"])["ok"]
    assert home.groups[5]["name"] == "Hall" and home.group_config["5"]["transition"] == 2
    assert home.group_config["5"]["retain"] is False


def test_a_group_zigbee2mqtt_lists_no_settings_for(tracker, home):
    home.group_config.clear()
    home.all()
    made = tracker.take_setup()["id"]
    home.group_config["5"] = {}
    assert tracker.change_group(NET, "5", None, {"transition": 2})["ok"]
    assert log(tracker)[0]["old"] == {"transition": None} and log(tracker)[0]["new"] == {"transition": 2}
    [row] = tracker.compare_setups(made)["groups"]
    assert [(c["key"], c["old"], c["new"]) for c in row["changes"]] == [("transition", None, 2)]
    assert undo_last(tracker)["ok"] and home.group_config["5"]["transition"] is None


def test_a_deleted_group_is_made_again(tracker, home):
    home.group_config["5"]["homeassistant"] = None
    home.all()
    assert tracker.delete_group(NET, "5")["ok"] and not home.groups
    row = log(tracker)[0]
    assert row["kind"] == "group_deleted" and row["undo"] == "yes"
    assert undo_last(tracker)["ok"]
    assert home.groups[5]["name"] == "Hall" and home.groups[5]["members"] == [(LAMP, 1)]
    assert home.group_config["5"]["transition"] == 2 and home.group_config["5"]["homeassistant"] is None
    made = next(r for r in log(tracker) if r["kind"] == "group_made")
    assert made["gid"] == "5" and tracker.undo_change(made["id"])["ok"] and not home.groups


def test_leaving_every_group_comes_back(tracker, home):
    assert tracker.leave_all_groups(LAMP)["ok"] and home.groups[5]["members"] == []
    assert log(tracker)[0]["old"] == [[LAMP, 1]]
    assert undo_last(tracker)["ok"] and home.groups[5]["members"] == [(LAMP, 1)]


def test_a_critical_member_asks_first(tracker, home):
    tracker.change_group_members(NET, "5", [member(PLUG)], [])
    tracker.data["devices"][PLUG]["critical"] = True
    assert undo_last(tracker)["confirm"] == ["Plug"] and len(home.groups[5]["members"]) == 2
    assert undo_last(tracker, confirm=True)["ok"] and len(home.groups[5]["members"]) == 1


def test_settings_are_noted_with_what_they_were(tracker, home, monkeypatch):
    record = tracker.data["devices"][LAMP]
    record["device_settings"] = {"led": "on", "siren": "high"}
    tracker._note_settings_sent(LAMP, {"led": "on", "siren": "low"}, {"led": "off", "siren": "high", "new": 1})
    record["device_settings"] = {"led": "off", "siren": "high", "new": 1}
    [row] = log(tracker)
    assert row["old"] == {"led": "on", "siren": "low", "new": None} and row["undo"] == "yes"
    jobs: list = []
    monkeypatch.setattr(
        tracker, "_send_settings", lambda j: jobs.extend(j) or {"ok": True, "results": [{"failed": {}}]}
    )
    assert undo_last(tracker)["ok"] and jobs == [(LAMP, {"led": "on"})], "no siren, and nothing that wasn't known"


def test_a_broken_list_is_cleaned(tracker, home):
    tracker.rename(LAMP, "Desk")
    tracker.change_group_members(NET, "5", [member(PLUG)], [])
    tracker.unbind(REMOTE, f"{LAMP}/1", "1")
    tracker.delete_group(NET, "5")
    good = json.loads(json.dumps(tracker.data["setup_log"]))
    assert clean_log(good) == good and len(good) == 4
    bad = [{**e, "old": 3, "new": None} for e in good if e["kind"] != "name"]
    assert clean_log([*bad, None, {"kind": "name"}, {**good[0], "at": "x"}, {**good[0], "ieee": None}]) == []
    assert clean_log("x") == []


# ------------------------------------------------------------------ snapshots


def test_a_snapshot_finds_what_changed(tracker, clock, home):
    made = tracker.take_setup("  Before  ")
    [snap] = tracker.setup_page(NET)["snaps"]
    assert snap["id"] == made["id"] and snap["name"] == "Before" and snap["devices"] == 3
    assert "s3cret" not in open(tracker._setups_path()).read()
    nothing = tracker.compare_setups(made["id"])
    assert not (nothing["nets"] or nothing["groups"] or nothing["devices"])

    clock.advance(hours=1)
    home.config[LAMP] = {"friendly_name": "Desk", "debounce": 2}
    del home.config[PLUG]
    home.binds = [("genLevelCtrl", "5"), ("genPowerCfg", COORD)]
    home.groups[5] |= {"name": "Landing", "members": [(REMOTE, 1)], "scenes": []}
    home.groups[6] = {"name": "Attic", "members": [], "scenes": []}
    home.all()
    found = tracker.compare_setups(made["id"])
    rows = {r["ieee"]: r for r in found["devices"]}
    assert rows[PLUG]["only"] == "old" and not rows[PLUG]["can"]
    assert {(c["kind"], c["key"], c["old"], c["new"]) for c in rows[LAMP]["changes"]} == {
        ("name", "", "Lamp", "Desk"),
        ("option", "retain", True, None),
        ("option", "debounce", None, 2),
    }
    assert {(c["key"], c["old"], c["new"]) for c in rows[REMOTE]["changes"]} == {
        (f"1:genOnOff>{LAMP}/1", "genOnOff → Lamp", None),
        ("1:genLevelCtrl>group:5", None, "genLevelCtrl → group Landing"),
    }
    groups = {r["id"]: r for r in found["groups"]}
    assert groups["6"]["only"] == "new"
    assert [(c["kind"], c["old"], c["new"]) for c in groups["5"]["changes"]] == [
        ("name", "Hall", "Landing"),
        ("member", 1, None),
        ("member", None, 1),
        ("scene", "Dim", None),
    ]
    # Two snapshots, in either order.
    later = tracker.take_setup()["id"]
    assert tracker.compare_setups(later, made["id"])["devices"][0] == {**found["devices"][0], "can": False}


def test_a_device_gets_back_what_the_snapshot_says(tracker, home):
    made = tracker.take_setup()["id"]
    home.config[LAMP] = {"friendly_name": "Desk", "debounce": 2}
    home.groups[5]["members"] = []
    home.all()
    plan = {i["id"]: i for i in tracker.put_back_plan(LAMP, snap_id=made)["items"]}
    assert set(plan) == {"name", "option:retain", "option:debounce", "group:5"}
    assert plan["option:debounce"]["value"] is None
    results = tracker.put_back(LAMP, list(plan), snap_id=made)["results"]
    assert all(r["ok"] for r in results)
    assert home.config[LAMP] == {"friendly_name": "Lamp", "retain": True} and home.groups[5]["members"] == [(LAMP, 1)]
    assert tracker.put_back_plan(LAMP, snap_id=made)["items"] == []
    assert tracker.put_back_plan(LAMP, snap_id="nope")["refused"]


def test_a_settings_old_value_is_offered_from_the_snapshot(tracker, home):
    tracker.setting_specs[LAMP] = {"led": {"type": "enum", "values": ["on", "off"]}}
    tracker.data["devices"][LAMP]["device_settings"] = {"led": "on"}
    made = tracker.take_setup()["id"]
    assert tracker.put_back_plan(LAMP, snap_id=made)["items"] == []
    tracker.data["devices"][LAMP]["device_settings"] = {"led": "off"}
    [item] = tracker.put_back_plan(LAMP, snap_id=made)["items"]
    assert item["id"] == "set:led" and item["value"] == "on"


def test_one_a_week_when_something_changed(tracker, clock, home):
    def look(**later) -> int:
        clock.advance(**later)
        tracker.take_weekly_setup(clock.now)
        return len(tracker.setup_list())

    assert look() == 0 and look(hours=1) == 1, "the first comes a while after the start"
    assert look(days=8) == 1, "nothing changed"
    for n in range(6):
        home.config[LAMP]["debounce"] = n + 1
        home.all()
        assert look(days=1) == min(n + 2, 4)
        home.config[LAMP]["debounce"] = 90 + n
        home.all()
        assert look(days=5) == min(n + 2, 4), "not within a week"
        look(days=2)
        home.config[LAMP]["debounce"] = n + 1
        home.all()
    assert len(tracker.setup_list()) == 4 and all(s["auto"] for s in tracker.setup_list())


def test_there_is_a_limit_and_they_can_be_deleted(tracker, home):
    for _ in range(10):
        assert tracker.take_setup()["ok"]
    assert tracker.take_setup()["refused"]
    first = tracker.setup_list()[-1]["id"]
    assert tracker.delete_setup(first)["ok"] and tracker.delete_setup(first)["refused"]
    assert tracker.take_setup()["ok"] and tracker.compare_setups(first)["refused"]


def test_a_broken_file_is_never_written_over(tracker, home):
    path = tracker._setups_path()
    with open(path, "w") as handle:
        handle.write("{broken")
    assert not tracker.take_setup()["ok"] and tracker.setup_page(NET)["error"]
    assert open(path).read() == "{broken"
    with open(path, "w") as handle:
        json.dump(
            [{"id": "a"}, 3, {"id": "a", "at": "2026-01-01T00:00:00+00:00", "name": "", "nets": [], "devices": {}}],
            handle,
        )
    assert tracker.setup_list() == []


def test_before_the_lists_arrive_nothing_is_made(tracker):
    assert tracker.take_setup()["refused"]


def test_networks_not_read_then_are_left_out():
    empty = {"options": {}, "groups": {}}
    device = {"name": "A", "options": {}, "bindings": {}, "settings": {}}
    old = {"nets": {"one": empty}, "devices": {"x": {**device, "net": "one"}}}
    new = {"nets": {"one": empty, "two": empty}, "devices": {**old["devices"], "y": {**device, "net": "two"}}}
    assert not any(compare(old, new).values()) and same(old, old) and not same(old, new)
