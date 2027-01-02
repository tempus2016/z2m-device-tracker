"""Asking the members of Zigbee2MQTT groups what they remember and do, and groups from rooms (tracker_group_check.py)."""

from __future__ import annotations

import pytest
from conftest import send, z2m_device
from tracker_group_check import clean_watch, parse_groups, parse_scenes, wanted_state, zcl_body

LAMP = "0xf00dcafe00000001"
BULB = "0xf00dcafe00000002"
SPOT = "0xf00dcafe00000003"
REMOTE = "0xf00dcafe00000004"
GANG = "0xf00dcafe00000005"
NET = "zigbee2mqtt"
LIGHT = ["genBasic", "genGroups", "genScenes", "genOnOff", "genLevelCtrl"]


def endpoint(*clusters: str, name: str | None = None) -> dict:
    return {"clusters": {"input": list(clusters), "output": []}, "bindings": [], **({"name": name} if name else {})}


def frame(command: int, *body: int) -> dict:
    """What Zigbee2MQTT gives for a raw command: the Zigbee frame as a Node buffer."""
    return {"clusterID": 4, "endpoint": 1, "data": {"type": "Buffer", "data": [0x09, 7, command, *body]}}


class Home:
    """Zigbee2MQTT and the devices, each with a memory of its own."""

    def __init__(self, tracker, version: str = "2.15.0") -> None:
        self.tracker = tracker
        self.memory = {(LAMP, 1): {1: [3]}, (BULB, 1): {1: [3]}, (SPOT, 1): {}, (GANG, 1): {}, (GANG, 2): {}}
        self.state = {LAMP: {"state": "ON"}, BULB: {"state": "ON"}, GANG: {"state_left": "ON", "state_right": "OFF"}}
        self.groups = [
            {
                "id": 1,
                "friendly_name": "Sim Lounge",
                "scenes": [{"id": 3, "name": "Evening"}],
                "members": [{"ieee_address": LAMP, "endpoint": 1}, {"ieee_address": BULB, "endpoint": 1}],
            },
            {"id": 2, "friendly_name": "Sim Wall", "scenes": [], "members": [{"ieee_address": GANG, "endpoint": 1}]},
        ]
        self.silent: set[str] = set()
        self.sent: list[tuple[str, dict]] = []
        tracker.publish = self.publish
        light = {"model": "L1", "vendor": "Sim", "exposes": [{"type": "light", "features": [{"property": "state"}]}]}
        gang = {
            "model": "G2",
            "vendor": "Sim",
            "exposes": [{"type": "switch", "features": [{"property": "state_left"}, {"property": "state_right"}]}],
        }
        self.devices = [
            z2m_device(i, n, "Router", network_address=k, endpoints={"1": endpoint(*LIGHT)}, definition=light)
            for k, (i, n) in enumerate([(LAMP, "Sim Lamp"), (BULB, "Sim Bulb"), (SPOT, "Sim Spot")], 1)
        ] + [
            z2m_device(REMOTE, "Sim Remote", network_address=8, endpoints={"1": endpoint("genGroups")}),
            z2m_device(
                GANG,
                "Sim Gang",
                "Router",
                network_address=9,
                definition=gang,
                endpoints={
                    "1": endpoint("genGroups", "genOnOff", name="left"),
                    "2": endpoint("genGroups", "genOnOff", name="right"),
                },
            ),
        ]
        send(tracker, "bridge/devices", self.devices)
        send(tracker, "bridge/info", {"version": version})
        self.list()

    def list(self) -> None:
        send(self.tracker, "bridge/groups", self.groups)

    def publish(self, topic: str, payload: dict, *_) -> None:
        rest = topic.removeprefix(f"{NET}/")
        self.sent.append((rest, payload))
        if rest == "bridge/request/action":
            params = payload["params"]
            who, command = (params["ieee_address"], params["dst_endpoint"]), params["zcl"]["command_key"]
            answer = {"status": "error", "data": {}, "error": "Timeout after 10000ms"}
            if who[0] not in self.silent:
                answer = {"status": "ok", "data": self.device(who, command, params["zcl"]["payload"])}
            send(self.tracker, "bridge/response/action", answer | {"transaction": payload["transaction"]})
        elif rest == "bridge/request/group/members/add":
            group = next(g for g in self.groups if str(g["id"]) == payload["group"])
            entry = {"ieee_address": payload["device"], "endpoint": payload["endpoint"]}
            group["members"] = [m for m in group["members"] if m != entry] + [entry]
            self.memory[payload["device"], payload["endpoint"]].setdefault(group["id"], [])
            send(
                self.tracker,
                "bridge/response/group/members/add",
                {"status": "ok", "transaction": payload["transaction"]},
            )
            self.list()
        elif rest.endswith("/get"):
            name = rest.removesuffix("/get").removesuffix("/request")
            ieee = next(d["ieee_address"] for d in self.devices if d["friendly_name"] == name)
            ok = ieee not in self.silent
            if ok:
                send(self.tracker, name, self.state[ieee])
            if "transaction" in payload:
                body = {"status": "ok" if ok else "error", "transaction": payload["transaction"]}
                send(self.tracker, f"{name}/response/get", body)
        elif rest.endswith("/request/set"):
            name = rest.removesuffix("/request/set")
            send(self.tracker, f"{name}/response/set", {"status": "ok", "transaction": payload["transaction"]})

    def device(self, who: tuple[str, int], command: str, payload: dict) -> dict:
        memory = self.memory[who]
        if command == "getMembership":
            ids = [b for gid in memory for b in (gid & 255, gid >> 8)]
            return frame(0x02, 16, len(memory), *ids)
        if command == "getSceneMembership":
            scenes = memory[payload["groupid"]]
            return frame(0x06, 0, 16, payload["groupid"] & 255, 0, len(scenes), *scenes)
        memory.pop(payload["groupid"], None)
        return frame(0x03, 0, payload["groupid"] & 255, payload["groupid"] >> 8)


@pytest.fixture
def home(tracker, clock, monkeypatch):
    monkeypatch.setattr("tracker_group_check.READ_SECONDS", 0.01)
    monkeypatch.setattr(tracker, "_pause", lambda seconds: None)
    return Home(tracker)


def ask(tracker) -> dict:
    with tracker.lock:
        pairs, asleep, offline = tracker._group_check_list(NET)
        tracker.group_checks[NET] = {"running": True, "done": 0, "total": len(pairs)}
    tracker.run_group_check(NET, pairs, asleep, offline)
    with tracker.lock:
        return tracker.group_memory()[NET]


def brief(check: dict) -> list[tuple]:
    return sorted((f["kind"], f["name"], f["label"], f["group"]) for f in check["found"])


# ------------------------------------------------------------------ reading what a device says


def test_answers_are_read_from_the_zigbee_frame():
    assert parse_groups(zcl_body(frame(0x02, 9, 2, 1, 0, 0x85, 3), 0x02)) == {1, 0x385}
    assert parse_scenes(zcl_body(frame(0x06, 0, 16, 1, 0, 2, 3, 9), 0x06)) == {3, 9}
    # A typed array instead of a Node buffer, and a frame with a manufacturer code.
    assert zcl_body({"data": {"0": 0x0D, "1": 1, "2": 2, "3": 7, "4": 2, "5": 9, "6": 0}}, 0x02) == [9, 0]


@pytest.mark.parametrize(
    "data",
    [
        None,
        {},
        {"data": "junk"},
        {"data": [1, 2]},
        {"data": [9, 7, 2, "x"]},
        {"data": [9, 7, 2, 999]},
        {"data": [9, 7, 0x0B, 2, 0x81]},
        {"data": [8, 7, 2, 9, 0]},
    ],
)
def test_anything_else_is_no_answer(data):
    assert zcl_body(data, 0x02) is None


def test_a_short_answer_says_nothing():
    assert parse_groups([16, 3, 1, 0]) is None and parse_groups(None) is None
    assert parse_scenes([0x81, 0, 1, 0]) is None and parse_scenes([0, 16, 1, 0, 2, 3]) is None


# ------------------------------------------------------------------ what each device remembers


def test_nothing_to_report_when_all_agree(tracker, home):
    home.memory[GANG, 1] = {2: []}
    check = ask(tracker)
    assert check["found"] == [] and check["total"] == 5 and not check["running"] and not check["silent"]
    asked = [p["params"]["ieee_address"] for t, p in home.sent if t.endswith("action")]
    assert REMOTE not in asked


def test_finds_what_was_forgotten_kept_and_never_stored(tracker, home):
    home.memory[LAMP, 1] = {}
    home.memory[BULB, 1] = {1: [], 0x4001: [], 0: []}
    home.memory[GANG, 1] = {2: []}
    home.memory[GANG, 2] = {2: []}
    check = ask(tracker)
    assert brief(check) == [
        ("extra", "Sim Bulb", None, "16385"),
        ("extra", "Sim Gang", "right", "2"),
        ("forgot", "Sim Lamp", None, "1"),
        ("scene", "Sim Bulb", None, "1"),
    ]
    scene = next(f for f in check["found"] if f["kind"] == "scene")
    assert scene["scene"] == 3 and scene["scene_name"] == "Evening" and scene["group_name"] == "Sim Lounge"


def test_a_device_that_says_nothing_is_named_not_blamed(tracker, home):
    home.memory[GANG, 1] = {2: []}
    home.silent = {LAMP}
    send(tracker, "Sim Bulb/availability", {"state": "offline"})
    check = ask(tracker)
    assert check["found"] == [] and check["silent"] == ["Sim Lamp"] and check["offline"] == ["Sim Bulb"]


def test_a_sleeping_member_is_only_mentioned(tracker, home):
    home.groups[1]["members"].append({"ieee_address": REMOTE, "endpoint": 1})
    home.list()
    assert ask(tracker)["asleep"] == ["Sim Remote"]


def finding(tracker, kind: str) -> dict:
    with tracker.lock:
        return next(f for f in tracker.group_memory()[NET]["found"] if f["kind"] == kind)


def test_fixing_each_finding(tracker, home):
    home.memory[LAMP, 1] = {}
    home.memory[BULB, 1] = {1: [], 9: []}
    home.memory[GANG, 1] = {2: []}
    ask(tracker)
    assert tracker.fix_group_memory(NET, finding(tracker, "forgot"), "add")["ok"]
    assert 1 in home.memory[LAMP, 1]
    extra = finding(tracker, "extra")
    assert tracker.fix_group_memory(NET, extra, "add")["refused"], "there is no group 9 to add it to"
    assert tracker.fix_group_memory(NET, extra, "remove")["ok"] and 9 not in home.memory[BULB, 1]
    assert tracker.fix_group_memory(NET, finding(tracker, "scene"), "store")["ok"]
    assert home.sent[-1][0] == "Sim Bulb/request/set"
    assert home.sent[-1][1]["scene_store"] == {"ID": 3, "name": "Evening", "group_id": 1}
    with tracker.lock:
        assert tracker.group_memory()[NET]["found"] == []
    assert tracker.fix_group_memory(NET, extra, "remove")["refused"]


def test_a_changed_group_settles_a_finding(tracker, home):
    home.memory[LAMP, 1] = {}
    ask(tracker)
    home.groups[0]["members"] = home.groups[0]["members"][1:]
    home.list()
    with tracker.lock:
        assert all(f["kind"] != "forgot" or f["name"] != "Sim Lamp" for f in tracker.group_memory()[NET]["found"])


def test_a_device_that_refuses_to_forget(tracker, home):
    home.memory[LAMP, 1] = {1: [3], 9: []}
    ask(tracker)
    extra = finding(tracker, "extra")
    home.silent = {LAMP}
    result = tracker.fix_group_memory(NET, extra, "remove")
    assert not result["ok"] and result["error"] and finding(tracker, "extra") == extra


def test_asking_needs_a_network_and_a_new_enough_zigbee2mqtt(tracker, home):
    assert tracker.ask_groups("nope")["refused"]
    send(tracker, "bridge/info", {"version": "2.6.1"})
    assert tracker.ask_groups(NET)["refused"]
    with tracker.lock:
        assert NET not in tracker.group_memory()


# ------------------------------------------------------------------ did everyone follow?


@pytest.mark.parametrize(
    ("rest", "text", "want"),
    [
        ("G/set", '{"state": "on", "transition": 3}', ("ON", 3)),
        ("G/set", "OFF", ("OFF", 0)),
        ("G/set/state", "ON", ("ON", 0)),
        ("G/set", '{"brightness": 0}', ("OFF", 0)),
        ("G/set", '{"brightness": 12}', ("ON", 0)),
        ("G/set", '{"state": "TOGGLE"}', (None, 0)),
        ("G/set", '{"scene_recall": 3}', (None, 0)),
        ("G/set", '{"brightness": "x"}', (None, 0)),
        ("G/set", "[1]", (None, 0)),
    ],
)
def test_what_a_command_asks_for(rest, text, want):
    assert wanted_state(rest, text) == want


@pytest.fixture
def watched(tracker, home, monkeypatch):
    """The group is checked and timers run when the test says so."""
    later: list = []
    monkeypatch.setattr(tracker, "_later", lambda seconds, work: later.append((seconds, work)))
    assert tracker.watch_group(NET, "1", True)["ok"]
    return later


def last(tracker) -> dict | None:
    with tracker.lock:
        return tracker.group_watch_view(NET, "1")["last"]


def test_who_followed_is_read_from_the_members(tracker, home, watched):
    home.state[BULB] = {"state": "OFF"}
    send(tracker, "Sim Lounge/set", {"state": "ON", "transition": 2})
    [(seconds, work)] = watched
    assert seconds == 6 and last(tracker) is None
    work()
    result = last(tracker)
    assert result["missed"] == ["Sim Bulb"] and result["asked"] == 2 and result["want"] == "ON"
    assert not tracker._follow and not tracker._follow_reads


def test_a_silent_member_and_an_older_zigbee2mqtt(tracker, home, watched):
    send(tracker, "bridge/info", {"version": "2.9.0"})
    home.silent = {BULB}
    send(tracker, "Sim Lounge/set", {"state": "ON"})
    watched[0][1]()
    assert last(tracker)["silent"] == ["Sim Bulb"] and last(tracker)["missed"] == []


def test_newer_commands_are_not_held_against_a_member(tracker, clock, home, watched):
    home.state[BULB] = {"state": "OFF"}
    send(tracker, "Sim Lounge/set", {"state": "ON"})
    send(tracker, "Sim Bulb/set", {"state": "OFF"})
    watched[0][1]()
    assert last(tracker)["asked"] == 1 and last(tracker)["missed"] == []
    # Within a minute of the last check nothing is asked, and a toggle never is.
    send(tracker, "Sim Lounge/set", {"state": "ON"})
    clock.advance(61)
    send(tracker, "Sim Lounge/set", {"state": "TOGGLE"})
    assert len(watched) == 1
    send(tracker, "Sim Lounge/set", {"state": "ON"})
    send(tracker, "Sim Lounge/set", {"state": "OFF"})
    watched[1][1]()
    assert last(tracker)["want"] == "ON", "the first of two commands is not checked"
    watched[2][1]()
    assert last(tracker)["want"] == "OFF" and last(tracker)["missed"] == ["Sim Lamp"]


def test_only_the_part_in_the_group_counts(tracker, home, monkeypatch):
    later: list = []
    monkeypatch.setattr(tracker, "_later", lambda seconds, work: later.append(work))
    tracker.watch_group(NET, "2", True)
    send(tracker, "Sim Wall/set", {"state": "ON"})
    later[0]()
    with tracker.lock:
        result = tracker.group_watch_view(NET, "2")["last"]
    assert result["asked"] == 1 and result["missed"] == [], "the right half is off, but not in the group"


def test_a_member_that_keeps_missing_is_a_problem(tracker, clock, home, watched):
    home.state[BULB] = {"state": "OFF"}
    for _ in range(3):
        assert not [i for i in tracker.evaluate_health()[0] if i["kind"] == "group_missed"]
        send(tracker, "Sim Lounge/set", {"state": "ON"})
        watched[-1][1]()
        clock.advance(61)
    [issue] = [i for i in tracker.evaluate_health()[0] if i["kind"] == "group_missed"]
    assert issue["name"] == "Sim Lounge" and issue["params"] == {"names": ["Sim Bulb"], "n": 3, "checks": 3}
    assert tracker.dismiss_advice(issue["key"])
    assert not [i for i in tracker.evaluate_health()[0] if i["kind"] == "group_missed"]
    # Off, or a deleted group: nothing is kept.
    home.groups.pop(0)
    home.list()
    assert tracker.data["group_watch"] == {NET: {}}


def test_watching_a_group_that_is_not_there(tracker, home):
    assert tracker.watch_group(NET, "44", True)["refused"]


def test_a_broken_backup_is_cleaned():
    good = {"at": "2026-06-01T00:00:00+00:00", "want": "ON", "asked": 2, "missed": ["a"], "silent": []}
    raw = {NET: {"1": {"results": [good, {"at": 5}, "x"]}, "2": "junk"}, "other": None}
    assert clean_watch(raw) == {NET: {"1": {"results": [good]}, "2": {"results": []}}}
    assert clean_watch([]) == {}


# ------------------------------------------------------------------ groups from rooms


def rooms(tracker, **areas: str) -> list[dict]:
    for ieee, area in areas.items():
        tracker.data["devices"][ieee]["area"] = area
    return tracker.group_rooms(NET)["rooms"]


def test_rooms_with_two_lights_and_no_group(tracker, home):
    found = rooms(tracker, **{LAMP: "Lounge", BULB: "Lounge", SPOT: "Lounge", GANG: "Lounge", REMOTE: "Hall"})
    [lounge] = found
    assert sorted(m["name"] for m in lounge["members"]) == ["Sim Bulb", "Sim Lamp", "Sim Spot"]
    assert lounge["group"] is None
    assert lounge["part"]["id"] == "1" and [m["name"] for m in lounge["part"]["missing"]] == ["Sim Spot"]
    assert rooms(tracker, **{SPOT: "Hall"})[0]["group"] == {"id": "1", "name": "Sim Lounge"}
    assert tracker.group_rooms("zha")["refused"]
