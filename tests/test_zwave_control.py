"""What Shepherd asks Z-Wave JS to do (zwave_control.py): ping, one node's routes, firmware. Invented data."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
import yaml
import zwave
import zwave_control as zc
from conftest import ROUTER_A, coordinator, send, z2m_device
from ota import OtaManager

ROOT = Path(__file__).resolve().parent.parent
HOME = 0xF00DCAFE
ENTRY = "entry-zwave"
UPDATE = "update.sim_{}_firmware"
STATUS = {name: number for number, name in zwave.STATUS_NAMES.items()}


def key(node: int) -> str:
    return f"{zwave.KEY_PREFIX}{HOME:08x}{node:04x}"


PLUG, SENSOR, LOCK, FAR = key(4), key(12), key(21), key(300)
NODES = {4: "alive", 12: "asleep", 21: "alive", 300: "alive"}


class HomeAssistant:
    """Answers the few commands sent here, as Home Assistant's Z-Wave JS integration does."""

    def __init__(self) -> None:
        self.status = dict(NODES)
        self.queue: list = []
        self.sent: list[dict] = []
        self.stats = [10, 2]
        self.pressed = (1, 0)  # what the ping adds to the acknowledged and the dropped commands
        self.rebuilt: object = True
        self.versions = {n: ["1.0", "1.2"] for n in NODES}
        self.install = "ok"
        self.closed = 0

    def __call__(self):
        return self

    def settimeout(self, _):
        pass

    def close(self):
        self.closed += 1

    def reply(self, mid, result=None, error=None):
        body = {"success": False, "error": {"message": error}} if error else {"success": True, "result": result}
        self.queue.append({"id": mid, "type": "result", **body})

    def statistics(self, mid):
        event = {"event": "statistics updated", "commands_tx": self.stats[0], "commands_dropped_tx": self.stats[1]}
        self.queue.append({"id": mid, "type": "event", "event": event})

    def attributes(self, node, **more):
        installed, latest = self.versions[node]
        base = {"installed_version": installed, "latest_version": latest, "in_progress": False}
        return {**base, "update_percentage": None, **more}

    def send(self, text):
        msg = json.loads(text)
        self.sent.append(msg)
        kind, mid = msg["type"], msg["id"]
        node = int(msg["device_id"][3:]) if "device_id" in msg else None
        if kind == "zwave_js/node_status":
            self.reply(mid, {"node_id": node, "status": STATUS[self.status[node]]})
        elif kind == "zwave_js/subscribe_node_statistics":
            self.sub = mid
            self.reply(mid)
            self.statistics(mid)
        elif kind == "zwave_js/rebuild_node_routes":
            if isinstance(self.rebuilt, str):
                self.reply(mid, error=self.rebuilt)
            elif self.rebuilt is not None:
                self.reply(mid, self.rebuilt)
        elif kind == "subscribe_entities":
            entity_id = msg["entity_ids"][0]
            node = int(re.search(r"\d+", entity_id)[0])
            self.sub = mid
            self.reply(mid)
            state = {"s": "on" if self.versions[node][0] != self.versions[node][1] else "off"}
            self.queue.append(
                {"id": mid, "type": "event", "event": {"a": {entity_id: {**state, "a": self.attributes(node)}}}}
            )
        elif kind == "call_service" and msg["domain"] == "button":
            self.stats = [a + b for a, b in zip(self.stats, self.pressed, strict=True)]
            self.reply(mid)
            self.statistics(self.sub)
        elif kind == "call_service":
            self.installing(mid, msg["target"]["entity_id"])
        else:
            raise AssertionError(kind)

    def installing(self, mid, entity_id):
        def change(state=None, **attributes):
            event = {"c": {entity_id: {"+": {**({"s": state} if state else {}), "a": attributes}}}}
            self.queue.append({"id": self.sub, "type": "event", "event": event})

        if self.install == "nothing":  # the entity couldn't be reached: Home Assistant skips it and says done
            self.reply(mid)
            return
        change(in_progress=True)
        if self.install == "silent":
            return
        if self.install == "lost":
            self.queue.append(ConnectionError("gone"))
            return
        change(update_percentage=40)
        if self.install == "ok":
            change("off", installed_version="1.2", in_progress=False, update_percentage=None)
            self.reply(mid)
        else:
            change(in_progress=False, update_percentage=None)
            self.reply(mid, error=self.install)

    def recv(self):
        if not self.queue:
            raise TimeoutError
        item = self.queue.pop(0)
        if isinstance(item, Exception):
            raise item
        return json.dumps(item)

    def types(self):
        return [m["type"] for m in self.sent]


def registry() -> tuple[list[dict], list[dict], list[dict]]:
    devices, entities, states = [], [], []
    for node in NODES:
        devices.append(
            {
                "id": f"dev{node}",
                "name": f"Sim {node}",
                "model": "ZW-SIM",
                "manufacturer": "Sim",
                "config_entries": [ENTRY],
                "identifiers": [["zwave_js", f"{HOME}-{node}"]],
            }
        )
        for entity_id, what in ((f"button.sim_{node}_ping", "ping"), (UPDATE.format(node), "firmware_update")):
            entities.append(
                {
                    "entity_id": entity_id,
                    "device_id": f"dev{node}",
                    "platform": "zwave_js",
                    "unique_id": f"{HOME}.{node}.{what}",
                }
            )
        states.append(
            {
                "entity_id": UPDATE.format(node),
                "state": "on",
                "attributes": {"installed_version": "1.0", "latest_version": "1.2", "in_progress": False},
            }
        )
    entities.append({"entity_id": "lock.sim_21", "device_id": "dev21", "platform": "zwave_js", "unique_id": "x"})
    return devices, entities, states


@pytest.fixture
def home(make_tracker, monkeypatch):
    """A tracker with four nodes read, and a control that talks to the fake Home Assistant."""

    def factory(allowed: bool = True, topics=("zwave",)):
        tracker = make_tracker(list(topics), options={"zwave_actions": allowed})
        source = zwave.ZwaveSource(tracker, lambda: None, None)
        devices, entities, states = registry()

        def read():
            readings = zwave.node_readings(devices, entities, states)
            for node, status in NODES.items():
                readings[f"dev{node}"]["status"] = status
            source.apply(devices, readings)
            source.firmware(devices, entities, states)

        read()
        ha = HomeAssistant()
        control = zc.ZwaveControl(tracker, tracker.options, ha)
        tracker.zwave_ping = control.ping
        tracker.reread, tracker.states = read, states
        return tracker, control, ha

    # The fake never blocks, so the clock that ends a wait has to move by itself.
    ticks = iter(range(10**9))
    monkeypatch.setattr(zc.time, "monotonic", lambda: next(ticks) / 10)
    return factory


# ------------------------------------------------------------ pure


def test_ping_answer():
    assert zc.ping_answer((5, 1), (6, 1)) is True
    assert zc.ping_answer((5, 1), (5, 2)) is False
    assert zc.ping_answer((5, 1), (5, 1)) is None
    assert zc.ping_answer((5, 1), (0, 0)) is None  # the statistics were reset
    assert zc.sent_counts({"commands_tx": None}) == (0, 0) and zc.sent_counts(None) is None


def test_follow_reads_home_assistants_compressed_states():
    state = zc.follow({}, {"a": {"update.x": {"s": "on", "a": {"in_progress": False, "title": "x"}}}}, "update.x")
    changed = {"c": {"update.x": {"+": {"a": {"in_progress": True}}, "-": {"a": ["title"]}}}}
    state = zc.follow(state, changed, "update.x")
    assert state == {"state": "on", "attributes": {"in_progress": True}}
    assert zc.follow(state, {"c": {"update.y": {"+": {"s": "off"}}}}, "update.x") == state
    assert zc.follow(state, None, "update.x") == state


@pytest.mark.parametrize(
    ("state", "attributes", "expected"),
    [
        ("on", {}, ("available", "1.2", None)),
        ("on", {"in_progress": True}, ("updating", "1.2", None)),
        ("on", {"in_progress": True, "update_percentage": 0}, ("updating", "1.2", 0)),
        ("off", {"latest_version": None}, ("idle", None, None)),
    ],
)
def test_firmware_of_state(state, attributes, expected):
    got = zwave.firmware_of_state(
        {"state": state, "attributes": {"installed_version": "1.0", "latest_version": "1.2", **attributes}}
    )
    assert (got["state"], got["latest_version"], got["progress"]) == expected


def test_firmware_of_state_without_an_answer():
    assert zwave.firmware_of_state(None) is None
    assert zwave.firmware_of_state({"state": "unavailable", "attributes": {"installed_version": "1.0"}}) is None
    assert zwave.firmware_of_state({"state": "off", "attributes": {}}) is None


def test_links_take_only_enabled_zwave_entities(home):
    devices, entities, _ = registry()
    assert zwave.node_links(devices, entities)[LOCK] == {
        "device_id": "dev21",
        "ping": "button.sim_21_ping",
        "update": UPDATE.format(21),
        "guard": "lock",
    }
    for entity in entities:
        entity["disabled_by"] = "user"
    assert zwave.node_links(devices, entities)[PLUG] == {"device_id": "dev4"}


# ------------------------------------------------------------ switched off


def test_switched_off_nothing_is_sent_or_offered(home):
    tracker, control, ha = home(allowed=False)
    for result in (tracker.ping(PLUG), control.ping(PLUG), control.rebuild(PLUG)):
        assert result == {"ok": False, "error": zwave.NOT_ALLOWED}
    assert control.install(PLUG, lambda: None) == {"status": "error", "error": zwave.NOT_ALLOWED}
    manager = OtaManager(tracker, tracker.options)
    manager.zwave = control
    assert manager.enqueue([PLUG], force=True)["skipped"][0]["reason"] == zwave.NOT_ALLOWED
    assert ha.sent == []
    record = tracker.data["devices"][PLUG]
    assert record["update"] is None and record["update_available"] is True
    page = {d["ieee"]: d for d in json.loads(tracker.snapshot_json())["devices"]}
    assert not page[PLUG]["can_ping"] and not page[PLUG]["can_rebuild"]


def test_turning_it_off_forgets_the_versions(home):
    tracker, _, _ = home()
    assert tracker.data["devices"][PLUG]["update"]["state"] == "available"
    tracker.options["zwave_actions"] = False
    tracker.reread()
    assert tracker.data["devices"][PLUG]["update"] is None


# ------------------------------------------------------------ ping


def test_ping_is_the_button_and_the_statistics_tell(home):
    tracker, _, ha = home()
    result = tracker.ping(PLUG)
    assert result["ok"] and result["ms"] >= 1
    press = ha.sent[-1]
    assert (press["domain"], press["service"], press["target"]) == (
        "button",
        "press",
        {"entity_id": "button.sim_4_ping"},
    )
    assert ha.closed == 1
    ha.pressed = (0, 1)
    result = tracker.ping(PLUG)
    assert result["timeout"] and not result["ok"] and result["seconds"] >= 1


def test_ping_never_claims_what_was_not_seen(home):
    tracker, _, ha = home()
    ha.pressed = (0, 0)
    result = tracker.ping(PLUG)
    assert not result["ok"] and "timeout" not in result and "didn't say" in result["error"]


def test_a_sleeping_node_is_not_pinged(home):
    tracker, _, ha = home()
    assert "sleep" in tracker.ping(SENSOR)["error"] and ha.sent == []
    ha.status[4] = "asleep"  # fell asleep since the last read
    assert tracker.ping(PLUG)["error"] == zc.ASLEEP
    assert ha.types() == ["zwave_js/node_status"]


# ------------------------------------------------------------ routes


def test_rebuild_one_node(home):
    tracker, control, ha = home()
    assert control.rebuild(PLUG) == {"ok": True, "state": "done"}
    assert ha.sent[-1]["type"] == "zwave_js/rebuild_node_routes" and ha.sent[-1]["device_id"] == "dev4"
    ha.rebuilt = False
    assert control.rebuild(PLUG)["state"] == "failed"
    ha.rebuilt = "Node 4 is gone"
    assert control.rebuild(PLUG) == {"ok": False, "error": "Home Assistant refused: Node 4 is gone"}
    kinds = [e["kind"] for e in tracker.data["events"] if e["ieee"] == PLUG][-3:]
    assert kinds == ["routes rebuilt", "rebuilding routes failed", "rebuilding routes failed"]
    assert control.rebuilding == {} and ha.closed == 3


def test_rebuild_that_gets_no_answer_says_so(home, monkeypatch):
    tracker, control, ha = home()
    ha.rebuilt = None
    monkeypatch.setattr(zc, "REBUILD_LISTEN", 10**7)
    for ieee, state in ((SENSOR, "asleep"), (PLUG, "running")):
        assert control.rebuild(ieee, wait=0.05) == {"ok": True, "state": state}
    assert "already" in control.rebuild(PLUG)["error"]
    assert "Another node" in control.rebuild(LOCK)["error"]  # one that sleeps holds up nobody, one that runs does
    ha.queue += [ConnectionError("gone"), ConnectionError("gone")]
    for _ in range(500):
        if not control.rebuilding:
            break
        zc.threading.Event().wait(0.01)
    assert control.rebuilding == {}


def test_what_has_no_routes_is_refused(home):
    _, control, ha = home()
    assert "Long Range" in control.rebuild(FAR)["error"]
    assert control.rebuild("0xf00dcafe00000099")["error"] == "Unknown device"
    assert ha.sent == []


def test_the_whole_network_can_not_be_asked_for():
    code = "".join(p.read_text(encoding="utf-8") for p in (ROOT / "z2m_tracker/app").rglob("*.py"))
    assert '"zwave_js/begin_rebuilding_routes"' not in code


# ------------------------------------------------------------ firmware


@pytest.fixture
def ota(home, clock):
    def factory(**extra):
        tracker, control, ha = home(**extra)
        manager = OtaManager(tracker, tracker.options, clock=clock.time)
        manager.zwave = control
        return tracker, manager, ha

    return factory


def run_next(manager):
    item = manager._next()
    if item:
        manager._run(item)
    return item


def test_update_through_the_queue(ota):
    tracker, manager, ha = ota()
    assert manager.enqueue([PLUG])["queued"] == [PLUG]
    run_next(manager)
    call = ha.sent[-1]
    assert (call["domain"], call["service"], call["target"]) == ("update", "install", {"entity_id": UPDATE.format(4)})
    assert manager.snapshot()["history"][0]["result"] == "ok"
    update = tracker.data["devices"][PLUG]["update"]
    assert update["state"] == "idle" and update["installed_version"] == "1.2"
    assert tracker.data["events"][-1]["kind"] == "firmware updated"


@pytest.mark.parametrize(("how", "error"), [("Error Timeout", "Error Timeout"), ("nothing", "didn't install it")])
def test_failed_update_is_told_as_failed(ota, how, error):
    tracker, manager, ha = ota()
    ha.install = how
    manager.enqueue([PLUG])
    run_next(manager)
    row = manager.snapshot()["history"][0]
    assert row["result"] == "failed" and error in row["error"]
    assert tracker.data["devices"][PLUG]["update"]["state"] == "available"


def test_a_sleeping_node_holds_up_nothing(ota):
    tracker, manager, ha = ota()
    ha.install = "silent"
    assert manager.enqueue([SENSOR])["skipped"][0]["reason"] == "It sleeps, so you have to wake it up"
    manager.enqueue([SENSOR, PLUG], force=True)
    run_next(manager)
    assert manager.current is None and manager.snapshot()["history"] == []
    assert tracker.data["devices"][SENSOR]["update"]["state"] == "updating"
    manager._watch_external()
    ha.install = "ok"
    assert run_next(manager)["ieee"] == PLUG
    # It woke up and finished: Home Assistant's next state says so.
    state = next(s for s in tracker.states if s["entity_id"] == UPDATE.format(12))
    state.update(state="off", attributes={"installed_version": "1.2", "latest_version": "1.2"})
    tracker.reread()
    manager._watch_external()
    row = manager.snapshot()["history"][0]
    assert (row["ieee"], row["result"], row["source"]) == (SENSOR, "ok", "Home Assistant")


def test_a_lost_connection_is_not_a_failed_update(ota):
    tracker, manager, ha = ota()
    ha.install = "lost"
    manager.enqueue([PLUG])
    run_next(manager)
    assert manager.snapshot()["history"] == []
    manager._watch_external()
    tracker.options["zwave_actions"] = False
    tracker.reread()
    manager._watch_external()
    assert manager.snapshot()["history"] == []  # nobody saw how it ended


def test_locks_critical_and_sleeping_nodes_only_by_themselves(ota):
    tracker, manager, _ = ota()
    tracker.set_critical(PLUG, True)
    result = manager.enqueue_all()
    assert result["queued"] == [FAR]
    assert set(manager.snapshot()["alone"]) == {PLUG, SENSOR, LOCK}
    offer = manager.snapshot()["rollout_offers"]
    assert not offer or {c["ieee"] for c in offer[0]["choices"]} == {FAR}


def test_never_in_the_overnight_window(ota):
    _, manager, ha = ota()
    manager.options["ota_window"] = "00:00-23:59"
    assert manager.window() and manager._next() is None and ha.sent == []


def test_a_zigbee_update_does_not_wait_for_a_sleeping_node(ota):
    tracker, manager, _ = ota(topics=("zigbee2mqtt", "zwave"))
    send(tracker, "bridge/devices", [coordinator(), z2m_device(ROUTER_A, "Sim Plug", type="Router")])
    versions = {"installed_version": 1, "latest_version": 2}
    send(tracker, "Sim Plug", {"update": {"state": "available", **versions}})
    tracker.set_zwave_update(SENSOR, {"state": "updating", **versions, "progress": None})
    manager.enqueue([ROUTER_A])
    assert manager._next()["ieee"] == ROUTER_A


def test_one_problem_for_one_update(home):
    tracker, _, _ = home()
    found = [i for i in tracker.evaluate_health()[0] if i["ieee"] == PLUG and i["kind"] == "update"]
    assert len(found) == 1 and "1.0" in found[0]["detail"]


# ------------------------------------------------------------ setting, routes, texts


def test_setting_is_off_by_default_everywhere():
    import app_options

    config = yaml.safe_load((ROOT / "z2m_tracker/config.yaml").read_text(encoding="utf-8"))
    assert config["options"]["zwave_actions"] is False and config["schema"]["zwave_actions"] == "bool?"
    assert app_options.DEFAULT_OPTIONS["zwave_actions"] is False and "zwave_actions" in app_options.SETTINGS


def test_routes(home, ota, monkeypatch):
    import main  # noqa: F401 - the routes read the state main builds, so main loads first
    import routes_devices
    import routes_network
    from routes import POST_ROUTES

    tracker, manager, _ = ota(allowed=False)
    for module in (routes_devices, routes_network):
        monkeypatch.setattr(module, "tracker", tracker)
    monkeypatch.setattr(routes_devices, "zwave_control", manager.zwave)
    monkeypatch.setattr(routes_devices, "acknowledge_alerts", lambda ieee: None)
    monkeypatch.setattr(routes_network, "ota_manager", manager)
    rebuild, ping, update = (POST_ROUTES[p] for p in ("/api/zwave/rebuild", "/api/ping", "/api/ota"))
    assert rebuild({}, PLUG) == (403, {"ok": False, "error": zwave.NOT_ALLOWED})
    assert ping({}, PLUG)[0] == 400
    tracker.options["zwave_actions"] = True
    tracker.reread()
    assert rebuild({}, PLUG)[1]["state"] == "done" and rebuild({}, "nonsense")[0] == 400
    assert ping({}, PLUG)[1]["ok"]
    # An automation asks without the page's question: a lock is left alone.
    assert update({"action": "update"}, LOCK)[1]["error"] == "It is a lock or an alarm"
    assert update({"action": "update", "confirmed": True}, LOCK)[0] == 200
    assert not update({"action": "check"}, PLUG)[1]["ok"]


def test_which_requests_a_zwave_node_takes():
    assert zc.takes("/api/ping", "zwave", True, False)  # the ping itself says what to turn on
    assert not zc.takes("/api/rename", "zwave", True, True)
    assert not zc.takes("/api/ota", "zha", True, True) and not zc.takes("/api/ping", "matter", True, True)
    # The queue's requests name no device: with ZHA beside Z-Wave they are for Z-Wave, once allowed.
    assert zc.takes("/api/ota/queue", None, False, True) and not zc.takes("/api/ota/queue", None, False, False)
    assert not zc.takes("/api/ota/check", None, False, True)


def test_page_texts_exist():
    texts = json.loads((ROOT / "z2m_tracker/app/www/i18n/en.json").read_text(encoding="utf-8"))
    source = "".join(p.read_text(encoding="utf-8") for p in (ROOT / "z2m_tracker/app/www/js").glob("*.js"))
    used = set(re.findall(r'"((?:zwave\.|settings\.zwave_)(?:rebuild|fw|actions)[a-z_]*)"', source))
    used |= {f"zwave.rebuild_{s}" for s in ("done", "failed", "running", "asleep")}
    assert len(used) >= 14 and used <= set(texts)
    reasons = source.split("const OTA_REASONS = ")[1].split("];")[0]
    for text in ("It sleeps, so you have to wake it up", "It is a lock or an alarm", "It is marked critical"):
        assert text in reasons
