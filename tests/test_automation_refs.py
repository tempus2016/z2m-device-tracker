"""Broken automations: what a config names, when it counts as gone, the second read, the page and the route.

Home Assistant is never contacted: its WebSocket is a fake.
"""

from __future__ import annotations

import json
from pathlib import Path

import automation_refs as refs
import pytest
from conftest import PLUG, START
from ha import HomeAssistant

GONE = "0" * 31 + "1"
HERE = "0" * 31 + "2"
OFF = "0" * 31 + "3"
RID = "a" * 32

DEVICES = [{"id": HERE, "name": "Sim Plug"}, {"id": OFF, "name": "Sim Old Plug", "disabled_by": "user"}]
ENTITIES = [
    {"entity_id": "light.sim_hall", "id": RID, "original_name": "Hall"},
    {"entity_id": "light.sim_off", "id": "b" * 32, "disabled_by": "user"},
]
STATES = [
    {"entity_id": "light.sim_hall", "state": "on", "attributes": {"friendly_name": "Sim Hall"}},
    {"entity_id": "sensor.sim_yaml", "state": "3", "attributes": {}},
]


def named(config, services=frozenset()):
    found = refs.collect(config, services)
    return found.devices, found.entities


def source(config, entity_id="automation.sim", **extra):
    base = {"entity_id": entity_id, "kind": "automation", "name": "Sim", "id": "1", "off": False}
    return {**base, "config": config, **extra}


def judge(*sources, seen=None, ieees=None, entities=ENTITIES):
    inventory = refs.Inventory(DEVICES, entities, STATES)
    return refs.find(list(sources), inventory, frozenset(), seen or {}, ieees)


def test_collects_nested_references():
    devices, entities = named(
        {
            "triggers": [{"trigger": "state", "entity_id": ["binary_sensor.a", "binary_sensor.b"]}],
            "conditions": [
                {"condition": "or", "conditions": [{"condition": "state", "entity_id": "Light.C, light.d"}]}
            ],
            "actions": [
                {"choose": [{"sequence": [{"action": "light.turn_on", "target": {"device_id": [GONE]}}]}]},
                {"service": "light.turn_off", "data": {"entity_id": "light.e"}},
                {"if": [], "then": {"action": "light.toggle", "entity_id": "light.f"}},
            ],
        }
    )
    assert devices == {GONE}
    assert entities == {"binary_sensor.a", "binary_sensor.b", "light.c", "light.d", "light.e", "light.f"}


def test_leaves_out_what_cannot_be_judged():
    assert named(
        {
            "triggers": [{"trigger": "event", "event_data": {"device_id": GONE, "entity_id": "light.x"}}],
            "variables": {"entity_id": "light.x"},
            "actions": [
                {"action": "light.turn_on", "target": {"entity_id": "all"}},
                {"action": "light.turn_on", "target": {"entity_id": "{{ target }}"}},
                {"action": "light.turn_on", "target": {"entity_id": "light.x"}, "enabled": False},
                {"action": "esphome.send", "data": {"device_id": "not-a-registry-id"}},
                {"action": "python_script.set_state", "data": {"entity_id": "sensor.made"}},
                {"action": "recorder.purge_entities", "target": {"entity_id": "sensor.old"}},
                {"event": "sim_event", "event_data": {"entity_id": "light.x"}},
            ],
        }
    ) == (set(), set())


def test_depth_is_limited():
    node: dict = {"entity_id": "light.deep"}
    for _ in range(refs.MAX_DEPTH + 5):
        node = {"then": [node]}
    assert named(node) == (set(), set())


def test_blueprint_inputs():
    config = {
        "use_blueprint": {
            "path": "sim.yaml",
            "input": {
                "motion": "binary_sensor.sim",
                "lights": {"entity_id": "light.sim", "device_id": GONE},
                "many": ["switch.a", "switch.b"],
                "action_name": "light.turn_on",
                "phone": "notify.mobile_app_sim",
                "tag": GONE,
                "text": "hello.world",
                "steps": [{"action": "light.turn_on", "target": {"entity_id": "light.step"}}],
            },
        }
    }
    devices, entities = named(config, {"light.turn_on"})
    assert devices == {GONE}
    assert entities == {"binary_sensor.sim", "light.sim", "switch.a", "switch.b", "light.step"}


def test_missing_disabled_and_present():
    items, _ = judge(
        source(
            {
                "actions": [
                    {
                        "target": {
                            "entity_id": ["light.sim_hall", "sensor.sim_yaml", RID, "light.gone", "light.sim_off"]
                        }
                    },
                    {"target": {"device_id": [HERE, GONE, OFF]}},
                ]
            }
        )
    )
    assert [(r["type"], r["ref"], r["why"]) for r in items[0]["refs"]] == [
        ("device", GONE, "missing"),
        ("device", OFF, "disabled"),
        ("entity", "light.gone", "missing"),
        ("entity", "light.sim_off", "disabled"),
    ]


def test_entity_of_a_gone_device_trigger_is_not_listed_twice():
    step = {"trigger": "device", "domain": "light", "device_id": GONE, "entity_id": "c" * 32}
    items, _ = judge(source({"triggers": [step]}))
    assert [r["type"] for r in items[0]["refs"]] == ["device"]
    items, _ = judge(source({"triggers": [{**step, "device_id": HERE}]}))
    assert [(r["type"], r["ref"]) for r in items[0]["refs"]] == [("entity", "c" * 32)]


def test_scenes_made_while_running_are_not_missing():
    makes = source({"actions": [{"action": "scene.create", "data": {"scene_id": "before", "snapshot_entities": []}}]})
    uses = source({"actions": [{"target": {"entity_id": ["scene.before", "scene.gone"]}}]}, "automation.b")
    items, _ = judge(makes, uses)
    assert [r["ref"] for r in items[0]["refs"]] == ["scene.gone"]
    any_name = source({"actions": [{"action": "scene.create", "data": {"scene_id": "{{ x }}"}}]})
    assert judge(any_name, uses)[0] == []


def test_scene_members_and_turned_off_last():
    scene = {
        "entity_id": "scene.sim",
        "kind": "scene",
        "name": "A",
        "id": "2",
        "off": False,
        "entities": ["light.gone"],
    }
    off = source({"target": {"entity_id": "light.gone"}}, name="0 first by name", off=True)
    items, _ = judge(off, scene)
    assert [i["kind"] for i in items] == ["scene", "automation"]


def test_names_and_renames_are_remembered():
    config = {"actions": [{"target": {"entity_id": "light.sim_hall", "device_id": HERE}}]}
    _, seen = judge(source(config), ieees={HERE: PLUG})
    assert seen[HERE] == {"name": "Sim Plug", "ieee": PLUG}
    assert seen["light.sim_hall"] == {"name": "Sim Hall", "rid": RID}

    renamed = [{"entity_id": "light.sim_corridor", "id": RID}]
    inventory = refs.Inventory([{"id": OFF}], renamed, [])
    items, again = refs.find([source(config)], inventory, frozenset(), seen)
    device, entity = items[0]["refs"]
    assert (device["name"], device["ieee"], device["why"]) == ("Sim Plug", PLUG, "missing")
    assert (entity["ref"], entity["now"]) == ("light.sim_hall", "light.sim_corridor")
    assert again == seen


def test_needs_a_second_read_some_minutes_later():
    found, _ = judge(source({"target": {"entity_id": "light.gone"}}))
    items, waiting = refs.confirm({}, found, 1000)
    assert items == [] and len(waiting) == 1
    # Two reads straight after each other are not a confirmation.
    items, waiting = refs.confirm({"pending": waiting}, found, 1010)
    assert items == [] and list(waiting.values()) == [1000]
    assert refs.confirm({"pending": waiting}, [], 1300) == ([], {})  # came back in between
    items, left = refs.confirm({"pending": waiting}, found, 1000 + refs.CONFIRM_SECONDS)
    assert len(items) == 1 and left == {}
    assert refs.confirm({"items": items}, found, 1301)[0] == items


@pytest.mark.parametrize("raw", [None, [], {"items": "x"}, {"items": [{"entity_id": 1}], "pending": [], "seen": 4}])
def test_clean_survives_anything(raw):
    assert refs.clean(raw) == {"at": None, "items": [], "pending": {}, "seen": {}}


# ------------------------------------------------------------------ the read


class Socket:
    """Home Assistant's end of the connection. Answers come in reverse order, after an unrelated event."""

    def __init__(self, state="RUNNING", configs=None, entities=ENTITIES):
        automations = [
            {"entity_id": "automation.sim", "state": "off", "attributes": {"friendly_name": "Sim", "id": "17"}},
            {"entity_id": "automation.left", "state": "unavailable", "attributes": {"restored": True}},
            {"entity_id": "script.sim", "state": "off", "attributes": {}},
            {"entity_id": "scene.sim", "state": "x", "attributes": {"entity_id": ["light.gone"], "id": "9"}},
        ]
        self.answers = {
            "get_config": {"state": state},
            "config/device_registry/list": DEVICES,
            "config/entity_registry/list": entities,
            "get_states": STATES + automations,
            "get_services": {"light": {"turn_on": {}}},
        }
        self.configs = configs if configs is not None else {"automation.sim": {"actions": []}, "script.sim": None}
        self.queue: list[dict] = []
        self.sent: list[dict] = []
        self.closed = False
        self.told = False

    def send(self, text):
        message = json.loads(text)
        self.sent.append(message)
        if message["type"].endswith("/config"):
            config = self.configs.get(message["entity_id"])
            reply = {"success": config is not None, "result": {"config": config}}
        else:
            reply = {"success": True, "result": self.answers[message["type"]]}
        self.queue.append({"id": message["id"], "type": "result", **reply})

    def recv(self):
        if not self.told:
            self.told = True
            return json.dumps({"id": 1, "type": "event"})
        return json.dumps(self.queue.pop())

    def close(self):
        self.closed = True


@pytest.fixture
def home(tmp_path):
    h = HomeAssistant(str(tmp_path))
    h.token = "token"
    return h


def test_reads_everything_over_one_connection(home):
    socket = Socket()
    home._ws_connect = lambda timeout=15: socket
    read = home.automation_sources()
    by_id = {s["entity_id"]: s for s in read["sources"]}
    assert set(by_id) == {"automation.sim", "script.sim", "scene.sim"}
    assert (by_id["automation.sim"]["id"], by_id["automation.sim"]["off"]) == ("17", True)
    assert (by_id["script.sim"]["id"], by_id["script.sim"]["off"]) == ("sim", False)
    assert by_id["scene.sim"]["entities"] == ["light.gone"]
    assert read["unread"] == ["script.sim"]
    assert read["services"] == {"light.turn_on"}
    assert socket.closed
    assert [m["id"] for m in socket.sent] == list(range(1, len(socket.sent) + 1))


def test_not_judged_while_home_assistant_starts(home):
    socket = Socket(state="STARTING")
    home._ws_connect = lambda timeout=15: socket
    assert home.automation_sources() is None
    assert len(socket.sent) == 1 and socket.closed


def test_an_empty_registry_is_a_failed_read(home):
    home._ws_connect = lambda timeout=15: Socket(entities=[])
    with pytest.raises(RuntimeError):
        home.automation_sources()


# ------------------------------------------------------------------ tracker


def read(*configs, unread=()):
    return {
        "devices": DEVICES,
        "entities": ENTITIES,
        "states": STATES,
        "services": set(),
        "sources": [source(c, f"automation.sim_{n}", name=f"Sim {n}") for n, c in enumerate(configs) if c is not None],
        "unread": list(unread),
    }


BROKEN = {"actions": [{"target": {"entity_id": "light.gone"}}]}
FINE = {"actions": [{"target": {"entity_id": "light.sim_hall"}}]}


def confirmed(tracker, *configs):
    tracker.reads_automations = True
    assert tracker.set_automation_read(read(*configs), START) > 0
    assert tracker.set_automation_read(read(*configs), START + 300) == 0


def problems(tracker):
    return [i for i in tracker.issues if i["kind"] == refs.KIND]


def test_one_problem_for_all(tracker):
    tracker.reads_automations = True
    tracker.set_automation_read(read(BROKEN, FINE, BROKEN), START)
    assert problems(tracker) == [] and tracker.broken_automations()["waiting"] == 2
    tracker.set_automation_read(read(BROKEN, FINE, BROKEN), START + 300)
    (problem,) = problems(tracker)
    assert problem["params"]["n"] == 2 and problem["severity"] == "info"
    assert [i["name"] for i in tracker.broken_automations()["items"]] == ["Sim 0", "Sim 2"]
    tracker.set_automation_read(read(FINE, FINE, FINE), START + 600)
    assert problems(tracker) == []


def test_turned_off_and_disabled_check_raise_nothing(tracker):
    confirmed(tracker, BROKEN)
    tracker.options["disabled_checks"] = [refs.KIND]
    tracker.evaluate_health()
    assert problems(tracker) == []
    tracker.options["disabled_checks"] = []
    off = read(BROKEN)
    off["sources"][0]["off"] = True
    tracker.set_automation_read(off, START + 600)
    assert problems(tracker) == [] and len(tracker.broken_automations()["items"]) == 1


def test_ignore_and_undo(tracker):
    confirmed(tracker, BROKEN, BROKEN)
    key = f"{refs.KIND}:automation.sim_0"
    assert not tracker.dismiss_advice(f"{refs.KIND}:automation.unknown")
    assert tracker.dismiss_advice(key)
    assert problems(tracker)[0]["params"]["n"] == 1
    assert tracker.broken_automations()["ignored"] == 1
    assert [(m["name"], m["until"], m["key"]) for m in tracker.hidden_automations()] == [("Sim 0", None, key)]
    assert tracker.dismiss_advice(f"{refs.KIND}:automation.sim_1", 7)
    assert problems(tracker) == []
    assert tracker.restore_advice(key)
    assert problems(tracker)[0]["params"]["n"] == 1


def test_unread_automation_keeps_its_last_result(tracker):
    confirmed(tracker, BROKEN)
    tracker.set_automation_read(read(unread=["automation.sim_0"]), START + 600)
    assert len(tracker.broken_automations()["items"]) == 1
    tracker.set_automation_read(read(), START + 900)
    assert tracker.broken_automations()["items"] == []


def test_survives_a_restart(tracker, make_tracker):
    confirmed(tracker, BROKEN)
    tracker.save()
    again = make_tracker()
    again.load()
    again.reads_automations = True
    assert len(again.broken_automations()["items"]) == 1


def test_long_lists_are_cut_for_the_page_only(tracker):
    many = {"target": {"entity_id": [f"light.gone_{n}" for n in range(25)]}}
    confirmed(tracker, many)
    (item,) = tracker.broken_automations()["items"]
    assert (len(item["refs"]), item["more"]) == (10, 15)
    assert tracker.set_automation_read(read(many), START + 600) == 0


def test_nothing_without_home_assistant(tracker):
    assert tracker.broken_automations() is None
    assert json.loads(tracker.snapshot_json())["broken_automations"] is None


# ------------------------------------------------------------------ when it runs


class Home:
    available = True

    def __init__(self):
        self.answer = read(FINE)

    def automation_sources(self):
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


def test_schedule(tracker):
    now = [START]
    home_assistant = Home()
    check = refs.AutomationCheck(tracker, home_assistant, lambda: now[0])
    assert check.due_at == START + refs.FIRST_READ
    assert check.run() == "ok" and check.due_at == START + refs.DAY
    check.request()
    assert check.due_at == START + refs.CHANGE_GAP
    home_assistant.answer = read(BROKEN)
    assert check.run() == "ok" and check.due_at == START + refs.CONFIRM_AGAIN
    before = tracker.data["automation_check"]
    home_assistant.answer = None
    assert check.run() == "starting" and check.due_at == START + refs.CONFIRM_AGAIN
    home_assistant.answer = OSError("closed")
    assert check.run() == "failed" and check.due_at == START + refs.RETRY
    assert tracker.data["automation_check"] == before
    with check.lock:
        assert check.run() == "busy"
    home_assistant.available = False
    assert check.run() == "failed"


def test_route_scheduler_and_page_are_wired():
    app = Path(__file__).resolve().parents[1] / "z2m_tracker" / "app"
    assert '@post("/api/automations/check")' in (app / "routes_upkeep.py").read_text(encoding="utf-8")
    main = (app / "main.py").read_text(encoding="utf-8")
    assert "automation_check.start_due()" in main and "automation_check.request()" in main
    assert "tracker.reads_automations = home_assistant.available" in main
    assert "tracker.hidden_automations()" in main
    assert 'api("api/automations/check", {})' in (app / "www/js/actions.js").read_text(encoding="utf-8")
