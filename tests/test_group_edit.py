"""Making and changing Zigbee2MQTT groups: members, name, settings, scenes and switching (tracker_group_edit.py)."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from conftest import send, z2m_device
from tracker_group_edit import clean_group_options, clean_values, group_options

LAMP = "0xf00dcafe00000001"
BULB = "0xf00dcafe00000002"
LOCK = "0xf00dcafe00000003"
SENSOR = "0xf00dcafe00000004"
GANG = "0xf00dcafe00000005"
NET = "zigbee2mqtt"
ROOT = Path(__file__).parent.parent
LIGHT = ["genBasic", "genGroups", "genScenes", "genOnOff", "genLevelCtrl", "lightingColorCtrl"]


def endpoint(*clusters: str, name: str | None = None) -> dict:
    return {"clusters": {"input": list(clusters), "output": []}, "bindings": [], **({"name": name} if name else {})}


def member(ieee: str, ep: int = 1) -> dict:
    return {"ieee": ieee, "endpoint": ep}


class Z2M:
    """Zigbee2MQTT's side: answers each request at once, in the order Zigbee2MQTT sends its messages."""

    def __init__(self, tracker, version: str = "2.15.0") -> None:
        self.tracker, self.version = tracker, version
        self.groups = [
            {
                "id": 1,
                "friendly_name": "Sim Lounge",
                "scenes": [{"id": 3, "name": "Evening"}],
                "members": [{"ieee_address": LAMP, "endpoint": 1}, {"ieee_address": BULB, "endpoint": 1}],
            },
            {"id": 7, "friendly_name": "Sim Door", "scenes": [], "members": [{"ieee_address": LOCK, "endpoint": 1}]},
        ]
        self.config: dict = {"1": {"friendly_name": "Sim Lounge"}}
        self.silent: set[str] = set()
        self.sent: list[tuple[str, dict]] = []
        self.set_error: str | None = None
        self.mute = False
        tracker.publish = self.publish
        color = {"property": "color", "features": [{"property": "x"}, {"property": "y"}]}
        light = {"model": "L1", "vendor": "Sim", "exposes": [{"features": [{"property": "color_temp"}, color]}]}
        send(
            tracker,
            "bridge/devices",
            [
                z2m_device(LAMP, "Sim Lamp", "Router", endpoints={"1": endpoint(*LIGHT)}, definition=light),
                z2m_device(BULB, "Sim Bulb", "Router", endpoints={"1": endpoint("genGroups", "genOnOff")}),
                z2m_device(LOCK, "Sim Lock", endpoints={"1": endpoint("genGroups", "closuresDoorLock")}),
                z2m_device(SENSOR, "Sim Sensor", endpoints={"1": endpoint("genBasic")}),
                z2m_device(
                    GANG,
                    "Sim Gang",
                    "Router",
                    endpoints={
                        "1": endpoint("genGroups", "genOnOff", name="left"),
                        "2": endpoint("genGroups", "genOnOff", name="right"),
                    },
                ),
            ],
        )
        self.info()
        self.list()

    def info(self) -> None:
        send(self.tracker, "bridge/info", {"version": self.version, "config": {"groups": self.config}})

    def list(self) -> None:
        send(self.tracker, "bridge/groups", self.groups)

    def group(self, key) -> dict:
        return next(g for g in self.groups if str(g["id"]) == str(key))

    def publish(self, topic: str, payload: dict, *_) -> None:
        rest = topic.removeprefix(f"{NET}/")
        body = {k: v for k, v in payload.items() if k != "transaction"}
        self.sent.append((rest, body))
        if self.mute:
            return
        if not rest.startswith("bridge/request/"):
            self.command(rest, body, payload.get("transaction"))
            return
        path = rest.removeprefix("bridge/request/")
        data, error, after = {}, None, None
        if path == "group/add":
            gid = int(payload.get("id") or 2)
            self.groups.append({"id": gid, "friendly_name": payload["friendly_name"], "scenes": [], "members": []})
            self.list()
            data = {"id": gid}
        elif path.startswith("group/members/"):
            ep = {"ieee_address": payload["device"], "endpoint": payload.get("endpoint", 1)}
            if payload["device"] in self.silent:
                error = "Failed to add to group (Delivery failed)"
            else:
                for g in self.groups if path.endswith("all") else [self.group(payload["group"])]:
                    g["members"] = [m for m in g["members"] if m != ep] + ([ep] if path.endswith("/add") else [])
                after = self.list
        elif path == "group/remove":
            g = self.group(payload["id"])
            if {m["ieee_address"] for m in g["members"]} & self.silent and not payload["force"]:
                error = "Failed to remove group (Error: Delivery failed)"
            else:
                self.groups.remove(g)
                self.list()
        elif path == "group/rename":
            self.group(payload["from"])["friendly_name"] = payload["to"]
            self.list()
        elif path == "group/options":
            self.config.setdefault(payload["id"], {}).update(payload["options"])
            self.info()
            data = {"restart_required": True}
        answer = {"status": "error" if error else "ok", "data": data, "transaction": payload["transaction"]}
        send(self.tracker, f"bridge/response/{path}", answer | ({"error": error} if error else {}))
        if after:
            after()

    def command(self, rest: str, body: dict, transaction) -> None:
        name = re.sub(r"(/request)?/set$", "", rest)
        if self.set_error:
            line = f"z2m: Publish 'set' 'state' to '{name}' failed: 'Error: {self.set_error}'"
            send(self.tracker, "bridge/logging", {"level": "error", "message": line})
        if any(k.startswith("scene_") and k != "scene_recall" for k in body):
            self.list()
        if transaction:
            answer = {"status": "error" if self.set_error else "ok", "transaction": transaction}
            send(self.tracker, f"{name}/response/set", answer | ({"error": self.set_error} if self.set_error else {}))


@pytest.fixture
def z2m(tracker, clock, monkeypatch):
    monkeypatch.setattr("tracker_group_edit.SET_WATCH", 0.01)
    monkeypatch.setattr("tracker_group_edit.SCENE_WATCH", 0.01)
    return Z2M(tracker)


def shown(tracker, clock, gid: str) -> dict:
    return next(g for g in tracker.group_health(clock.time()) if g["id"] == gid)


def test_the_page_gets_scenes_settings_and_what_members_can_do(tracker, clock, z2m):
    group = shown(tracker, clock, "1")
    assert group["edit"] and group["scenes"] == [{"id": 3, "name": "Evening"}]
    assert group["controls"] == ["state", "brightness", "color_temp", "color", "scenes"]
    assert group["options"]["optimistic"] and group["options"]["off_state"] == "all_members_off"
    assert shown(tracker, clock, "7")["controls"] == []
    send(tracker, "Sim Lounge", {"state": "ON", "brightness": 90, "junk": 1})
    assert shown(tracker, clock, "1")["state"] == {"state": "ON", "brightness": 90}


def test_who_can_be_in_a_group(tracker, z2m):
    send(tracker, "Sim Bulb/availability", {"state": "offline"})
    items = tracker.groupable(NET, "1")["items"]
    assert [(i["name"], i["endpoint"], i["label"], i["member"], i["available"]) for i in items] == [
        ("Sim Bulb", 1, None, True, False),
        ("Sim Lamp", 1, None, True, True),
        ("Sim Gang", 1, "left", False, True),
        ("Sim Gang", 2, "right", False, True),
        ("Sim Lock", 1, None, False, True),
    ]
    assert tracker.groupable("zha")["refused"] and tracker.groupable(NET, "99")["refused"]


def test_create_adds_members_by_id_and_names_those_that_did_not_answer(tracker, clock, z2m):
    z2m.silent = {BULB}
    result = tracker.create_group(NET, " Sim  Hall ", "", [member(BULB), member(GANG, 2)])
    assert result == {"ok": True, "group": "Sim Hall", "id": "2", "failed": ["Sim Bulb"]}
    assert z2m.sent[0] == ("bridge/request/group/add", {"friendly_name": "Sim Hall"})
    assert ("bridge/request/group/members/add", {"group": "2", "device": GANG, "endpoint": 2}) in z2m.sent
    assert [m["name"] for m in shown(tracker, clock, "2")["members"]] == ["Sim Gang"]
    assert tracker.create_group(NET, "Sim Attic", "44", [])["id"] == "44"


@pytest.mark.parametrize(
    ("name", "gid"),
    [("", ""), ("a+b", ""), ("/a", ""), ("a/3", ""), ("Sim Lamp", ""), ("Sim Lounge", "")]
    + [("New", g) for g in ("x", "0", "1", "901", "70000")],
)
def test_create_refuses_before_anything_is_sent(tracker, z2m, name, gid):
    assert tracker.create_group(NET, name, gid, [])["refused"] and z2m.sent == []


def test_create_refuses_a_device_that_can_not_join(tracker, z2m):
    assert tracker.create_group(NET, "New", None, [member(SENSOR)])["refused"]
    assert tracker.create_group("zha", "New", None, [])["refused"] and z2m.sent == []


def test_a_member_taken_out_from_here_did_not_drop_out(tracker, clock, z2m):
    result = tracker.change_group_members(NET, "1", [member(GANG)], [member(BULB)])
    assert result == {"ok": True, "group": "Sim Lounge", "failed": []}
    group = shown(tracker, clock, "1")
    assert {m["name"] for m in group["members"]} == {"Sim Lamp", "Sim Gang"} and group["left"] == []
    # One that goes by itself still shows.
    z2m.groups[0]["members"] = []
    z2m.list()
    assert {m["ieee"] for m in shown(tracker, clock, "1")["left"]} == {LAMP, GANG}


def test_a_member_that_refused_to_leave_and_goes_later_is_flagged(tracker, clock, z2m):
    z2m.silent = {BULB}
    assert tracker.change_group_members(NET, "1", [], [member(BULB)])["failed"] == ["Sim Bulb"]
    z2m.groups[0]["members"] = z2m.groups[0]["members"][:1]
    z2m.list()
    assert [m["ieee"] for m in shown(tracker, clock, "1")["left"]] == [BULB]


def test_older_zigbee2mqtt_gets_the_endpoint_in_the_device(tracker, z2m):
    z2m.version = "1.42.0"
    z2m.info()
    tracker.change_group_members(NET, "1", [member(GANG, 2)], [])
    assert z2m.sent == [("bridge/request/group/members/add", {"group": "1", "device": f"{GANG}/2"})]


def test_leave_all_groups_asks_each_endpoint_once(tracker, clock, z2m):
    for gid, eps in ((0, (1, 2)), (1, (2,))):
        z2m.groups[gid]["members"] += [{"ieee_address": GANG, "endpoint": ep} for ep in eps]
    z2m.list()
    assert tracker.leave_all_groups(GANG) == {"ok": True, "groups": 2}
    assert [b["endpoint"] for p, b in z2m.sent if p.endswith("remove_all")] == [1, 2]
    assert all(not g["left"] for g in tracker.group_health(clock.time()))
    assert tracker.leave_all_groups(GANG)["refused"]


def test_delete_offers_force_only_after_zigbee2mqtt_could_not(tracker, z2m):
    z2m.silent = {BULB}
    first = tracker.delete_group(NET, "1")
    assert not first["ok"] and first["can_force"] and "1" in tracker.groups[NET]
    assert tracker.delete_group(NET, "1", force=True) == {"ok": True, "group": "Sim Lounge"}
    assert [b["force"] for _, b in z2m.sent] == [False, True] and "1" not in tracker.groups[NET]
    assert tracker.delete_group(NET, "1")["refused"]


def test_rename_and_settings(tracker, clock, z2m):
    result = tracker.change_group(NET, "1", "Sim Den", {"transition": 2, "off_state": "last_member_state"})
    assert result == {"ok": True, "group": "Sim Den", "restart": True}
    assert z2m.sent == [
        ("bridge/request/group/options", {"id": "1", "options": {"transition": 2, "off_state": "last_member_state"}}),
        ("bridge/request/group/rename", {"from": "1", "to": "Sim Den", "homeassistant_rename": True}),
    ]
    group = shown(tracker, clock, "1")
    assert group["name"] == "Sim Den" and group["options"]["transition"] == 2
    # Another setting that waits for a restart isn't this change's.
    assert tracker.change_group(NET, "1", None, {"retain": True})["restart"] is False
    assert tracker.change_group(NET, "1", "Sim Lamp")["refused"]
    assert tracker.change_group(NET, "1", None, {"devices": []})["refused"]


def test_settings_from_a_request_and_from_zigbee2mqtt():
    assert clean_group_options({"qos": None, "description": "", "filtered_attributes": ["a", "a"]}) == {
        "qos": None,
        "description": None,
        "filtered_attributes": ["a"],
    }
    assert clean_group_options({"ha_shown": False}) == {"homeassistant": None}
    assert clean_group_options({"ha_shown": True}) == {"homeassistant": {}}
    assert clean_group_options({"ha_shown": True, "ha_name": "Den"}) == {"homeassistant": {"name": "Den"}}
    for bad in ({"qos": 3}, {"qos": True}, {"transition": -1}, {"retain": 1}, {"off_state": "x"}, {"x": 1}, []):
        assert clean_group_options(bad) is None
    read = group_options({"1": {"homeassistant": None}, "2": {"homeassistant": {"name": "Den"}}, "3": {}, "4": "junk"})
    assert [(read[g]["ha_shown"], read[g]["ha_name"]) for g in read] == [(False, None), (True, "Den"), (True, None)]
    assert group_options("junk") == {}


def test_values_are_checked():
    assert clean_values({"state": "ON", "color": "#ffaa00", "transition": 1.5}) == {
        "state": "ON",
        "color": {"hex": "#FFAA00"},
        "transition": 1.5,
    }
    for bad in ({"state": "LOCK"}, {"brightness": 300}, {"brightness": True}, {"x": 1}, {"color": "red"}, None):
        assert clean_values(bad) is None
    assert clean_values({"color": "#ffaa00", "color_temp": 300}) is None


def test_switching_waits_for_the_answer_of_2_15(tracker, z2m):
    assert tracker.set_group(NET, "1", {"state": "ON"}) == {"ok": True}
    assert z2m.sent == [("Sim Lounge/request/set", {"state": "ON"})]
    z2m.set_error = "Failed to set 'state': boom"
    assert tracker.set_group(NET, "1", {"state": "ON"}) == {"ok": False, "error": "Failed to set 'state': boom"}
    assert tracker.set_group(NET, "1", {"transition": 2})["refused"]


def test_switching_before_2_15_reads_the_log_and_says_when_it_does_not_know(tracker, z2m):
    z2m.version = "2.14.4"
    z2m.info()
    assert tracker.set_group(NET, "1", {"state": "OFF"}) == {"ok": True, "unsure": True}
    assert z2m.sent == [("Sim Lounge/set", {"state": "OFF"})]
    z2m.set_error = "boom"
    assert tracker.set_group(NET, "1", {"state": "OFF"}) == {"ok": False, "error": "Error: boom"}
    z2m.set_error = None
    # A changed scene brings a new group list, which is the answer.
    assert "unsure" not in tracker.group_scene(NET, "1", "remove", {"id": 3})


def test_a_group_named_like_a_number_is_sent_by_its_id(tracker, z2m):
    z2m.groups[0]["friendly_name"] = "7"
    z2m.list()
    tracker.set_group(NET, "1", {"state": "ON"})
    assert z2m.sent[0][0] == "1/request/set"


def test_scenes(tracker, z2m):
    ask = lambda action, **body: tracker.group_scene(NET, "1", action, body)  # noqa: E731
    assert ask("store", name="Film") == {"ok": True, "scene": "Film", "id": 1}
    assert ask("add", name="Dim", id=5, values={"brightness": 20, "color": "#112233", "transition": 2})["ok"]
    assert ask("recall", id=3)["scene"] == "Evening"
    assert ask("rename", id=3, name="Night")["ok"] and ask("remove", id=3)["ok"] and ask("remove_all")["ok"]
    assert ask("store", name="Film", id=3, ieee=LAMP, endpoint=1)["ok"]
    assert z2m.sent == [
        ("Sim Lounge/request/set", {"scene_store": {"ID": 1, "name": "Film"}}),
        (
            "Sim Lounge/request/set",
            {"scene_add": {"ID": 5, "name": "Dim", "brightness": 20, "color": "#112233", "transition": 2}},
        ),
        ("Sim Lounge/request/set", {"scene_recall": 3}),
        ("Sim Lounge/request/set", {"scene_rename": {"ID": 3, "name": "Night"}}),
        ("Sim Lounge/request/set", {"scene_remove": 3}),
        ("Sim Lounge/request/set", {"scene_remove_all": ""}),
        ("Sim Lamp/request/set", {"scene_store": {"ID": 3, "name": "Film", "group_id": 1}}),
    ]
    z2m.sent.clear()
    bad = [
        ("store", {}),
        ("recall", {"id": 9}),
        ("store", {"name": "x", "id": 256}),
        ("remove", {"id": True}),
        ("x", {}),
    ]
    bad += [("add", {"name": "x", "values": {"state": "TOGGLE"}}), ("store", {"name": "x", "ieee": GANG})]
    assert all(ask(action, **body)["refused"] for action, body in bad) and z2m.sent == []


def test_critical_locks_and_alarms_need_a_confirmation(tracker, z2m):
    tracker.data["devices"][BULB]["critical"] = True
    asks = [
        lambda c: tracker.create_group(NET, "New", None, [member(LOCK)], c),
        lambda c: tracker.change_group_members(NET, "1", [member(LOCK)], [], c),
        lambda c: tracker.set_group(NET, "1", {"state": "OFF"}, c),
        lambda c: tracker.group_scene(NET, "1", "recall", {"id": 3}, c),
        lambda c: tracker.leave_all_groups(BULB, c),
        lambda c: tracker.delete_group(NET, "7", False, c),
    ]
    assert all(ask(False)["confirm"] for ask in asks) and z2m.sent == []
    assert all(ask(True)["ok"] for ask in asks)


def test_one_change_at_a_time_and_no_answer(tracker, z2m, monkeypatch):
    tracker.change_group(NET, "1", "Sim Den")
    tracker._group_busy[NET].acquire()
    assert tracker.change_group(NET, "1", "Sim Study")["refused"]
    tracker._group_busy[NET].release()
    monkeypatch.setattr("tracker_group_edit.SET_TIMEOUT", 0.01)
    z2m.mute = True
    assert "No answer" in tracker.set_group(NET, "1", {"state": "ON"})["error"]
    assert not tracker._pending and not tracker._set_watch


def test_the_default_bind_group_is_left_alone(tracker, clock, z2m):
    z2m.groups.append({"id": 901, "friendly_name": "default_bind_group", "scenes": [], "members": []})
    z2m.list()
    assert shown(tracker, clock, "901")["edit"] is False and tracker.delete_group(NET, "901")["refused"]


def test_an_answered_command_to_a_device_counts_once(tracker, z2m):
    """<name>/request/set is a command; <name>/response/set is its answer, not another command."""
    send(tracker, "Sim Lamp/request/set", {"state": "ON"})
    send(tracker, "Sim Lamp/response/set", {"status": "ok"})
    kinds = [m["kind"] for m in tracker.recent_messages(LAMP)]
    assert kinds == ["command"]


def test_routes(tracker, z2m, monkeypatch):
    import main  # noqa: F401 - the routes read the state main builds, so main loads first
    import routes_groups
    from routes import POST_ROUTES

    monkeypatch.setattr(routes_groups, "tracker", tracker)
    at = {"instance": NET, "group": "1"}
    assert POST_ROUTES["/api/group/set"]({**at, "values": {"state": "ON"}}, "")[0] == 200
    assert POST_ROUTES["/api/group/scene"]({**at, "action": "recall", "id": 3}, "")[0] == 200
    assert POST_ROUTES["/api/group/members"]({**at, "add": [member(LOCK)]}, "")[1]["confirm"] == ["Sim Lock"]
    assert POST_ROUTES["/api/group/settings"]({**at, "options": {"x": 1}}, "")[0] == 400
    assert POST_ROUTES["/api/group/leave_all"]({}, SENSOR)[0] == 400
    assert POST_ROUTES["/api/group"]({"instance": NET, "name": "New", "members": []}, "")[0] == 200
    z2m.silent = {BULB}
    code, body = POST_ROUTES["/api/group/delete"](at, "")
    assert code == 200 and body["can_force"]
    z2m.set_error = "boom"
    assert POST_ROUTES["/api/group/set"]({**at, "values": {"state": "ON"}}, "")[0] == 502


def test_page_texts_exist():
    texts = json.loads((ROOT / "z2m_tracker/app/www/i18n/en.json").read_text(encoding="utf-8"))
    js = ROOT / "z2m_tracker/app/www/js"
    source = "".join((js / f).read_text(encoding="utf-8") for f in ("groups.js", "upkeep.js", "device.js"))
    used = set(re.findall(r'"(gedit\.[a-z_0-9]+)"', source))
    assert used == {k for k in texts if k.startswith("gedit.")}
