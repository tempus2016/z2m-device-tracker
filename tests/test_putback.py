"""Giving a device back what it had before it was paired again (tracker_putback.py)."""

from __future__ import annotations

import pytest
from conftest import COORD, send, z2m_device
from tracker_base import _clean_record, _new_record, clean_setup

LAMP = "0xf00dcafe00000001"
REMOTE = "0xf00dcafe00000002"
NET = "zigbee2mqtt"


def bind(cluster: str, target: dict) -> dict:
    return {"cluster": cluster, "target": target}


TO_LAMP = bind("genOnOff", {"type": "endpoint", "ieee_address": LAMP, "endpoint": 1})
TO_GROUP = bind("genLevelCtrl", {"type": "group", "id": 5})
TO_COORD = bind("genPowerCfg", {"type": "endpoint", "ieee_address": COORD, "endpoint": 1})


class Home:
    """Zigbee2MQTT with a remote that leaves and comes back."""

    def __init__(self, tracker) -> None:
        self.tracker = tracker
        self.sent: list[tuple[str, dict]] = []
        self.fail: set[str] = set()
        self.config = {
            LAMP: {"friendly_name": "Sim Lamp"},
            REMOTE: {"friendly_name": "Sim Remote", "debounce": 1, "retain": True},
        }
        self.name = "Sim Remote"
        self.binds = [TO_LAMP, TO_GROUP, TO_COORD]
        self.here = True
        self.groups = [
            {"id": 5, "friendly_name": "Sim Hall", "scenes": [], "members": [{"ieee_address": REMOTE, "endpoint": 1}]},
            {"id": 6, "friendly_name": "Sim Attic", "scenes": [], "members": []},
        ]
        tracker.publish = self.publish
        # Twice: a device's groups are kept from the first group list after the device is known.
        self.all()
        self.all()

    def all(self) -> None:
        io = {"input": ["genBasic", "genGroups"], "output": ["genOnOff", "genLevelCtrl"]}
        lamp = z2m_device(LAMP, "Sim Lamp", "Router", endpoints={"1": {"clusters": io, "bindings": []}})
        coordinator = {"ieee_address": COORD, "type": "Coordinator", "friendly_name": "Coordinator"}
        remote = z2m_device(REMOTE, self.name, endpoints={"1": {"clusters": io, "bindings": self.binds}})
        send(self.tracker, "bridge/info", {"version": "2.15.0", "config": {"devices": self.config}})
        send(self.tracker, "bridge/groups", self.groups)
        send(self.tracker, "bridge/devices", [coordinator, lamp, *([remote] if self.here else [])])

    def leave(self, forget: bool = True) -> None:
        """Removed in Zigbee2MQTT, or (not forget) it left by itself: then the configuration stays."""
        self.here, self.binds = False, []
        self.groups[0]["members"] = []
        if forget:
            del self.config[REMOTE]
        self.all()

    def back(self, forgot: bool = True) -> None:
        self.here = True
        if forgot:
            self.name = REMOTE
            self.config[REMOTE] = {"friendly_name": REMOTE}
        self.all()

    def publish(self, topic: str, payload: dict, *_) -> None:
        path = topic.removeprefix(f"{NET}/bridge/request/")
        self.sent.append((path, {k: v for k, v in payload.items() if k != "transaction"}))
        ok = path not in self.fail
        if ok and path == "device/rename":
            self.name = payload["to"]
        elif ok and path == "device/options":
            self.config[REMOTE].update(payload["options"])
        elif ok and path == "group/members/add":
            self.groups[0]["members"] = [{"ieee_address": REMOTE, "endpoint": payload["endpoint"]}]
        elif ok and path == "device/bind":
            self.binds = [*self.binds, TO_GROUP if payload["to"] == "Sim Hall" else TO_LAMP]
        answer = {"status": "ok" if ok else "error", "data": {}, "transaction": payload["transaction"]}
        send(self.tracker, f"bridge/response/{path}", answer | ({} if ok else {"error": "Delivery failed"}))
        self.all()


@pytest.fixture
def home(tracker, clock):
    return Home(tracker)


def offer(tracker) -> dict | None:
    with tracker.lock:
        return tracker.put_back_offer(tracker.data["devices"][REMOTE])


def ids(tracker, **more) -> list[str]:
    return [i["id"] for i in tracker.put_back_plan(REMOTE, **more)["items"] if not i["blocked"]]


ALL = [
    "name",
    "option:debounce",
    "option:retain",
    "group:5",
    "bind:1:genLevelCtrl>group:5",
    f"bind:1:genOnOff>{LAMP}/1",
]


def test_what_it_had_is_offered_and_put_back(tracker, clock, home):
    assert offer(tracker) is None
    home.leave()
    assert offer(tracker) is None and "refused" in tracker.put_back_plan(REMOTE)
    clock.advance(hours=1)
    home.back()
    assert offer(tracker)["n"] == 6 and sorted(ids(tracker)) == sorted(ALL)
    result = tracker.put_back(REMOTE, ALL)
    assert all(r["ok"] for r in result["results"]) and len(result["results"]) == 6
    sent = dict(home.sent)
    assert sent["device/rename"]["to"] == "Sim Remote"
    assert sent["group/members/add"] == {"group": "5", "device": REMOTE, "endpoint": 1}
    assert (
        "device/bind",
        {"from": REMOTE, "clusters": ["genOnOff"], "from_endpoint": 1, "to": LAMP, "to_endpoint": 1},
    ) in (home.sent)
    assert offer(tracker) is None and ids(tracker) == []
    [event] = [e for e in tracker.data["events"] if e["kind"] == "set up again"]
    assert event["detail"] == "6 of 6"


def test_a_device_that_left_by_itself_keeps_its_name_and_options(tracker, home):
    home.leave(forget=False)
    home.back(forgot=False)
    assert sorted(ids(tracker)) == sorted(ALL[3:])


def test_what_was_changed_since_is_left_alone(tracker, home):
    home.leave()
    home.back()
    home.config[REMOTE]["debounce"] = 3
    home.groups.pop(0)
    home.groups.append({"id": 8, "friendly_name": "Sim Remote", "scenes": [], "members": []})
    home.all()
    plan = {i["id"]: i["blocked"] for i in tracker.put_back_plan(REMOTE)["items"]}
    assert plan["name"] == "taken" and plan["bind:1:genLevelCtrl>group:5"] == "gone"
    assert "option:debounce" not in plan and "group:5" not in plan


def test_only_what_was_chosen_is_sent_and_a_silent_device_is_given_up_on(tracker, home):
    home.leave()
    home.back()
    assert tracker.put_back(REMOTE, [])["refused"] and tracker.put_back(REMOTE, "name")["refused"]
    home.fail = {"device/bind", "group/members/add"}
    result = {r["id"]: r for r in tracker.put_back(REMOTE, ALL[1:])["results"]}
    assert result["option:debounce"]["ok"] and not result["group:5"]["ok"]
    assert sum(1 for path, _ in home.sent if path == "device/bind") == 1
    assert "Not tried" in result[ALL[5]]["error"]
    assert offer(tracker)["n"] == 4, "what failed is still offered"


def test_the_offer_ends(tracker, clock, home):
    home.leave()
    home.back()
    clock.advance(days=31)
    assert offer(tracker) is None
    assert ids(tracker), "but the list can still be opened"
    tracker.put_back_dismiss(REMOTE)
    assert ids(tracker) == []


def test_leaving_twice_keeps_the_first_setup(tracker, home):
    home.leave()
    home.back()
    home.leave()
    home.back()
    assert sorted(ids(tracker)) == sorted(ALL)


def test_a_replaced_device_is_not_set_up_again(tracker, home):
    home.leave()
    tracker.data["devices"][REMOTE]["successor"] = LAMP
    home.back()
    assert offer(tracker) is None and ids(tracker) == []


def test_everything_once_more_for_a_device_that_lost_its_memory(tracker, home):
    assert sorted(ids(tracker, again=True)) == sorted(ALL[3:])
    result = tracker.put_back(REMOTE, ["group:5", ALL[5]], again=True)
    assert [r["ok"] for r in result["results"]] == [True, True]
    assert tracker.put_back_plan(COORD)["refused"]


def test_a_broken_backup_is_cleaned():
    assert clean_setup({"at": 5}) is None and clean_setup("x") is None
    raw = {
        "at": "2026-06-01",
        "back": 3,
        "name": 4,
        "options": {"a": 1, "b": {"c": []}},
        "groups": [{"id": 5, "eps": [1, "x"]}, 7],
    }
    setup = clean_setup({**raw, "bindings": [{"key": "k"}, {"key": "k", "ep": 1, "cluster": "c", "target": "t"}]})
    assert setup["groups"] == [{"id": "5", "eps": [1]}] and setup["options"]["a"] == 1 and setup["name"] is None
    assert setup["bindings"] == [{"key": "k", "ep": "1", "cluster": "c", "target": "t"}]
    assert "setup" not in _clean_record({**_new_record(LAMP, NET), "setup": []})
