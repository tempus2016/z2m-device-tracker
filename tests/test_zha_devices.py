"""What Shepherd does to ZHA devices (zha_devices.py) and the firmware ZHA's update entities show. Invented data."""

from __future__ import annotations

import json
import threading
from types import SimpleNamespace

import ota
import pytest
import zha_devices
import zha_firmware
from ota import OtaManager
from tracker_base import name_problem
from zha import ZhaSource, path_blocked
from zha_control import NOT_ALLOWED
from zha_devices import ASK_FIRST, ZhaDevices, colon_ieee, tally

COORD, PLUG, LOCK, SENSOR, PLUG2 = (f"0xf00dcafe0000000{n}" for n in range(1, 6))
ENTITY = {PLUG: "update.sim_plug", LOCK: "update.sim_lock", SENSOR: "update.sim_sensor", PLUG2: "update.sim_plug_2"}
OLD, NEW = "0x00000010", "0x00000020"


def zha_device(ieee: str, name: str, kind="Router", power="Mains", model="SIM-PLUG", **extra) -> dict:
    return {
        "ieee": colon_ieee(ieee),
        "name": name,
        "device_type": kind,
        "power_source": power,
        "manufacturer": "Sim",
        "model": model,
        "available": True,
        "device_reg_id": f"reg-{ieee[-1]}",
        **extra,
    }


DEVICES = [
    zha_device(COORD, "Sim Stick", "Coordinator"),
    zha_device(PLUG, "Sim Plug"),
    zha_device(LOCK, "Sim Lock", "EndDevice", model="SIM-LOCK"),
    zha_device(SENSOR, "Sim Sensor", "EndDevice", "Battery or Unknown", "SIM-TH"),
    zha_device(PLUG2, "Sim Plug Two"),
]


def entry(entity_id: str, ieee: str, tail: str, **extra) -> dict:
    return {"entity_id": entity_id, "platform": "zha", "unique_id": f"{colon_ieee(ieee)}-1-{tail}", **extra}


REGISTRY = [entry(entity_id, ieee, "25-firmware_update") for ieee, entity_id in ENTITY.items()] + [
    entry("lock.sim_lock", LOCK, "257", disabled_by="user")
]


def state(ieee: str, value="on", installed=OLD, latest=NEW, **extra) -> dict:
    attributes = {"installed_version": installed, "latest_version": latest, "in_progress": False, **extra}
    return {"entity_id": ENTITY[ieee], "state": value, "attributes": attributes}


class Error(str):
    """An error answer of Home Assistant."""


class HomeAssistant:
    """Answers each command with what `answers` holds for it: a result, an Error, an exception, or a function."""

    def __init__(self) -> None:
        self.answers: dict[str, object] = {}
        self.sent: list[dict] = []

    def connect(self):
        return Socket(self)


class Socket:
    def __init__(self, ha: HomeAssistant) -> None:
        self.ha, self.queue = ha, []

    def settimeout(self, _):
        pass

    def close(self):
        pass

    def send(self, text):
        message = json.loads(text)
        self.ha.sent.append(message)
        answer = self.ha.answers.get(message["type"])
        if isinstance(answer, list) and message["type"] == "zha/devices/reconfigure":
            self.queue.append({"id": message["id"], "type": "result", "success": True, "result": None})
            self.queue += [{"id": message["id"], "type": "event", "event": e} for e in answer]
        elif isinstance(answer, Error):
            self.queue.append({"id": message["id"], "success": False, "error": {"code": "x", "message": answer}})
        elif isinstance(answer, Exception):
            self.queue.append(answer)
        else:
            self.queue.append({"id": message["id"], "type": "result", "success": True, "result": answer})

    def recv(self):
        if not self.queue:
            raise TimeoutError
        message = self.queue.pop(0)
        if isinstance(message, Exception):
            raise message
        return json.dumps(message)


@pytest.fixture
def home(make_tracker):
    """A tracker with ZHA devices, an update on offer for each, and changes to ZHA allowed."""
    options = {"zha_actions": True}
    tracker = make_tracker(["zigbee2mqtt", "zha"], options=options)
    ha = HomeAssistant()
    states = [state(ieee) for ieee in ENTITY]
    source = ZhaSource(tracker, ha.connect, threading.Event())
    source._updates, guarded = zha_firmware.find(zha_owner(), REGISTRY, states)
    tracker.set_zha_firmware(source._updates, guarded)
    source.apply_devices(DEVICES)
    source._apply_firmware(states)
    source.read_now = lambda wait: True

    class Control:
        connect = staticmethod(ha.connect)

        @property
        def allowed(self):
            return options["zha_actions"]

    control = Control()
    control.source = source
    devices = ZhaDevices(tracker, control)
    manager = OtaManager(tracker, options)
    manager.zha = devices
    return SimpleNamespace(
        tracker=tracker, ha=ha, source=source, devices=devices, ota=manager, options=options, control=control
    )


def zha_owner():
    from zha import owner_of

    return owner_of(DEVICES)


def record(home, ieee: str) -> dict:
    return home.tracker.data["devices"][ieee]


def kinds(home, ieee: str) -> list[str]:
    return [e["kind"] for e in home.tracker.data["events"] if e.get("ieee") == ieee]


# ------------------------------------------------------------ reading the update entities


def test_find_firmware_locks_and_alarms():
    registry = [
        *REGISTRY,
        entry("update.off", COORD, "25-firmware_update", disabled_by="user"),
        entry("binary_sensor.smoke", SENSOR, "1280"),
        entry("binary_sensor.door", PLUG, "1280"),
        {**entry("siren.other", PLUG2, "1282"), "platform": "mqtt"},
        None,
    ]
    states = [
        {"entity_id": "binary_sensor.smoke", "attributes": {"device_class": "smoke"}},
        {"entity_id": "binary_sensor.door", "attributes": {"device_class": "door"}},
    ]
    updates, guarded = zha_firmware.find(zha_owner(), registry, states)
    assert updates == {entity_id: ieee for ieee, entity_id in ENTITY.items()}
    assert guarded == {LOCK: "lock", SENSOR: "alarm"}


def test_payload_of_each_state():
    def shape(value, previous=None, **attributes):
        return zha_firmware.payload(state(PLUG, value, **attributes), previous)

    assert shape("on") == {"state": "available", "installed_version": OLD, "latest_version": NEW}
    assert shape("off", latest=OLD)["state"] == "idle"
    assert shape("unavailable") is None and zha_firmware.payload(None, None) is None
    # Progress in whole percents; 0 is a real value and None means it isn't known yet.
    assert shape("on", in_progress=True, update_percentage=41.98)["progress"] == 41
    assert shape("on", in_progress=True, update_percentage=0)["progress"] == 0
    assert shape("on", in_progress=True)["progress"] is None
    # After a restart of Home Assistant ZHA doesn't know the version on offer: keep what was known.
    known = {"state": "available", "installed_version": OLD, "latest_version": NEW}
    assert shape("unknown", known, latest=None) == known
    assert shape("unknown", {**known, "state": "updating"}, latest=None) == known
    assert shape("unknown", known, installed=NEW, latest=None)["state"] == "idle"
    assert shape("unknown", None, latest=None)["state"] == "idle"
    assert shape("unknown", None, installed=None, latest=None) is None


def test_updates_are_listed_without_the_setting(home):
    home.options["zha_actions"] = False
    assert record(home, PLUG)["update"]["state"] == "available"
    assert "update available" in kinds(home, PLUG)
    assert "update" in {i["kind"] for i in _issues(home, PLUG)}
    snap = home.ota.snapshot()
    assert snap["zha_blocked"][PLUG] == NOT_ALLOWED and snap["rollout_offers"] == []


def _issues(home, ieee):
    home.tracker.evaluate_health()
    return [i for i in home.tracker.issues if i.get("ieee") == ieee]


def test_a_firmware_state_is_no_message(home):
    before = record(home, PLUG)["last_seen"]
    home.source._entity_changed(ENTITY[PLUG], None, state(PLUG, in_progress=True, update_percentage=5))
    assert record(home, PLUG)["update"]["progress"] == 5 and record(home, PLUG)["last_seen"] == before
    revision = home.tracker.revision
    home.source._entity_changed(ENTITY[PLUG], None, state(PLUG, in_progress=True, update_percentage=5.4))
    assert home.tracker.revision == revision
    home.source._entity_changed(ENTITY[PLUG], None, state(PLUG, "off", installed=NEW))
    assert kinds(home, PLUG)[-1] == "firmware updated"


def test_a_vanished_entity_takes_its_update_along(home):
    home.tracker.set_zha_firmware({ENTITY[LOCK]: LOCK}, {LOCK: "lock"})
    assert record(home, PLUG)["update"] is None and record(home, LOCK)["update"]


# ------------------------------------------------------------ installing


def run_next(home):
    item = home.ota._next()
    assert item
    home.ota._run(item)
    return home.tracker.data["ota_history"][-1]


def test_install_through_the_queue(home):
    home.ha.answers["call_service"] = {}
    assert home.ota.enqueue([PLUG])["queued"] == [PLUG]
    done = run_next(home)
    assert (done["result"], done["from"], done["to"]) == ("ok", OLD, NEW)
    assert home.ha.sent == [
        {
            "id": 1,
            "type": "call_service",
            "domain": "update",
            "service": "install",
            "target": {"entity_id": ENTITY[PLUG]},
        }
    ]


def test_a_failed_install_keeps_zhas_own_words(home):
    home.ha.answers["call_service"] = Error("The device stopped downloading the firmware at 41%.")
    home.ota.enqueue([PLUG])
    done = run_next(home)
    assert (done["result"], done["error"]) == ("failed", "The device stopped downloading the firmware at 41%.")
    assert record(home, PLUG)["update"]["state"] == "available"
    offers = kinds(home, PLUG).count("update available")
    home.source._entity_changed(ENTITY[PLUG], None, state(PLUG, in_progress=True))
    home.source._entity_changed(ENTITY[PLUG], None, state(PLUG))
    assert kinds(home, PLUG).count("update available") == offers


def test_a_lost_connection_is_not_called_a_result(home):
    home.ha.answers["call_service"] = OSError("gone")
    home.ota.enqueue([PLUG])
    assert "its result isn't known" in run_next(home)["error"]
    home.control.connect = lambda: (_ for _ in ()).throw(OSError("down"))
    assert home.devices.install(PLUG, 1, lambda: None)["error"] == "Home Assistant couldn't be reached"


def test_install_waits_as_long_as_it_moves(home, monkeypatch):
    clock = iter(range(0, 10_000, 100))
    monkeypatch.setattr(zha_devices, "_monotonic", lambda: next(clock))
    home.ha.answers["call_service"] = TimeoutError()
    asked = []

    def keep_waiting():
        asked.append(1)
        return 50 if len(asked) < 3 else None

    result = home.devices.install(PLUG, 50, keep_waiting)
    assert result["status"] == "error" and "didn't say how the update ended" in result["error"] and len(asked) == 3


def test_locks_alarms_and_critical_devices_need_their_own_yes(home):
    record(home, PLUG)["critical"] = True
    for ieee in (LOCK, PLUG):
        assert home.ota.enqueue([ieee], force=True)["skipped"] == [{"ieee": ieee, "reason": ASK_FIRST}]
        assert home.devices.install(ieee, 1, lambda: None) == {"status": "error", "error": ASK_FIRST}
        assert home.devices.reconfigure(ieee)["error"] == ASK_FIRST
    assert home.ota.enqueue_all()["queued"] == [SENSOR, PLUG2]
    assert home.ha.sent == []
    home.ota.queue.clear()
    home.ha.answers["call_service"] = {}
    assert home.ota.enqueue([LOCK], confirmed=True)["queued"] == [LOCK]
    assert run_next(home)["result"] == "ok"


def test_the_setting_is_checked_again_when_it_starts(home):
    home.ota.enqueue([PLUG])
    home.options["zha_actions"] = False
    assert home.ota._next() is None and home.ota.status[PLUG]["reason"] == NOT_ALLOWED
    assert home.ha.sent == []


def test_the_overnight_run_leaves_zha_alone(home, monkeypatch):
    home.options["ota_window"] = "00:00-23:59"
    monkeypatch.setattr(ota, "window_state", lambda window, now: (True, "2026-06-01", None))
    assert home.ota._next() is None


def test_one_device_first(home):
    offers = home.ota.snapshot()["rollout_offers"]
    assert [(o["model"], o["count"], o["to"]) for o in offers] == [("SIM-PLUG", 2, NEW)]
    assert home.ota.rollout_start(offers[0]["key"], PLUG)["ok"]
    home.ha.answers["call_service"] = {}
    run_next(home)
    assert [r["state"] for r in home.ota.snapshot()["rollouts"]] == ["watching"]
    assert home.ota.snapshot()["held"] == [PLUG2]


def test_check_asks_the_whole_network_once(home):
    assert home.devices.check() == {"ok": True, "asked": True, "error": None}
    (sent,) = home.ha.sent
    assert (sent["domain"], sent["service"]) == ("homeassistant", "update_entity")
    assert len(sent["service_data"]["entity_id"]) == 1
    home.options["zha_actions"] = False
    assert home.devices.check()["error"] == NOT_ALLOWED
    assert home.ota.check_all() == {"ok": False, "error": NOT_ALLOWED}
    assert len(home.ha.sent) == 1


# ------------------------------------------------------------ reconfigure


def bind(ok=True):
    return {"type": "zha_channel_bind", "zha_channel_msg_data": {"cluster_name": "on_off", "success": ok}}


DONE = {"type": "zha_channel_cfg_done"}


def test_tally():
    reporting = {"a": {"status": "SUCCESS"}, "b": {"status": "FAILURE"}, "c": {"status": None}}
    event = {"type": "zha_channel_configure_reporting", "zha_channel_msg_data": {"attributes": reporting}}
    assert tally(event) == (1, 2)
    assert tally(bind()) == (1, 0) and tally(bind(False)) == (0, 1) and tally(DONE) == tally(None) == (0, 0)


def test_reconfigure_counts_only_what_was_confirmed(home):
    home.ha.answers["zha/devices/reconfigure"] = [bind(), bind(False), DONE]
    assert home.devices.reconfigure(PLUG) == {"ok": True, "error": None, "confirmed": 1, "failed": 1}
    assert home.ha.sent[0]["ieee"] == "f0:0d:ca:fe:00:00:00:02"
    assert kinds(home, PLUG)[-1] == "reconfigured"
    # ZHA says "done" for a device that never answered too.
    for events in ([DONE], [bind(False), DONE]):
        home.ha.answers["zha/devices/reconfigure"] = events
        result = home.devices.reconfigure(PLUG)
        assert not result["ok"] and "confirmed nothing" in result["error"]
    assert kinds(home, PLUG)[-1] == "reconfigure failed"


def test_reconfigure_that_never_ends_or_is_refused(home, monkeypatch):
    clock = iter(range(0, 1000, 10))
    monkeypatch.setattr(zha_devices, "_monotonic", lambda: next(clock))
    home.ha.answers["zha/devices/reconfigure"] = [bind()]
    assert "hadn't finished after 90 seconds" in home.devices.reconfigure(PLUG)["error"]
    home.ha.answers["zha/devices/reconfigure"] = Error("ZHA Device not found")
    assert home.devices.reconfigure(PLUG)["error"] == "ZHA couldn't finish it: ZHA Device not found"
    assert not home.devices.reconfiguring.locked()


# ------------------------------------------------------------ rename and ping


def test_rename_uses_the_device_registry_only(home):
    home.ha.answers["zha/device"] = {"device_reg_id": "reg-2"}
    home.ha.answers["config/device_registry/update"] = {"id": "reg-2", "name_by_user": "Sim Kettle"}
    assert home.devices.rename(PLUG, " Sim Kettle ") == {"ok": True, "error": None}
    assert [m["type"] for m in home.ha.sent] == ["zha/device", "config/device_registry/update"]
    assert home.ha.sent[1] == {
        "id": 2,
        "type": "config/device_registry/update",
        "device_id": "reg-2",
        "name_by_user": "Sim Kettle",
    }
    home.ha.answers["config/device_registry/update"] = {"id": "reg-2", "name_by_user": None}
    assert "didn't confirm" in home.devices.rename(PLUG, "Sim Kettle")["error"]
    assert not home.devices.rename(PLUG, "a/#")["ok"] and name_problem("") and name_problem("Sim Plug") is None


def test_ping_reads_from_the_device(home):
    home.ha.answers["zha/devices/clusters"] = [
        {"type": "out", "id": 0, "endpoint_id": 1},
        {"type": "in", "id": 0, "endpoint_id": 11},
    ]
    home.ha.answers["zha/devices/clusters/attributes/value"] = "3"
    result = home.devices.ping(PLUG)
    assert result["ok"] and result["ms"] >= 0
    assert (home.ha.sent[1]["endpoint_id"], home.ha.sent[1]["cluster_id"]) == (11, 0)
    home.ha.answers["zha/devices/clusters/attributes/value"] = Error("Failed to send request: device did not respond")
    result = home.devices.ping(PLUG)
    assert result["timeout"] and not result["ok"] and "did not respond" in result["detail"]
    # An answer that has nothing to do with the device isn't "no reply".
    home.ha.answers["zha/devices/clusters/attributes/value"] = Error("Unauthorized")
    result = home.devices.ping(PLUG)
    assert "timeout" not in result and result["error"].endswith("Unauthorized")
    home.ha.answers["zha/devices/clusters"] = []
    assert "nothing ZHA can ask" in home.devices.ping(PLUG)["error"]


def test_only_mains_devices_can_be_pinged_and_only_when_allowed(home):
    can = home.tracker.can_ping
    assert can(record(home, PLUG)) is None
    assert can(record(home, SENSOR)) and can(record(home, COORD))
    home.options["zha_actions"] = False
    assert can(record(home, PLUG)) == NOT_ALLOWED


def test_everything_is_refused_when_it_should_be(home):
    def refused(ieee):
        return [
            home.devices.reconfigure(ieee, True)["ok"],
            home.devices.rename(ieee, "Sim New")["ok"],
            home.devices.ping(ieee)["ok"],
            home.devices.install(ieee, 1, lambda: None, True)["status"] == "ok",
        ] == [False] * 4

    assert refused("0xf00dcafe000000ff") and refused(COORD) and refused("../x")
    home.source._online = False
    assert refused(PLUG)
    home.source._online = True
    home.options["zha_actions"] = False
    assert refused(PLUG)
    assert home.ha.sent == []


# ------------------------------------------------------------ the page and the routes


def test_page_data(home):
    shown = {d["ieee"]: d for d in json.loads(home.tracker.snapshot_json())["devices"]}
    assert shown[PLUG]["zha_tools"] and shown[PLUG]["can_ping"] and "guarded" not in shown[PLUG]
    assert shown[LOCK]["guarded"] == "lock" and "zha_tools" not in shown[COORD]


def test_paths_open_for_zha_devices_only():
    both = ["zigbee2mqtt", "zha"]
    assert not path_blocked("/api/rename", "z2m", "zha", both) and not path_blocked(
        "/api/rename", "zha", "zha", ["zha"]
    )
    assert path_blocked("/api/rename", "z2m", "matter", both) and path_blocked("/api/rename", "zha", "wifi", ["zha"])
    assert path_blocked("/api/bind", "z2m", "zha", both) and path_blocked("/api/pairing", "zha", None, ["zha"])
    assert not path_blocked("/api/ota/queue", "zha", None, ["zha"]) and path_blocked("/api/ota/queue", "zha", None, [])
    assert not path_blocked("/api/ping", "z2m", "matter", both) and not path_blocked("/api/note", "zha", "zha", ["zha"])


def test_routes_pick_the_way_by_network(home, monkeypatch):
    import main  # noqa: F401 - the routes read the state main builds, so main loads first
    import routes_devices
    import routes_network
    import routes_upkeep
    from routes import POST_ROUTES

    for module in (routes_devices, routes_network, routes_upkeep):
        monkeypatch.setattr(module, "tracker", home.tracker)
        monkeypatch.setattr(module, "zha_devices", home.devices)
    monkeypatch.setattr(routes_network, "ota_manager", home.ota)
    monkeypatch.setattr(routes_devices, "acknowledge_alerts", lambda ieee: None)
    home.ha.answers["zha/devices/reconfigure"] = [bind(), DONE]
    assert POST_ROUTES["/api/reconfigure"]({}, LOCK)[0] == 409
    assert POST_ROUTES["/api/reconfigure"]({"confirmed": "yes"}, LOCK)[0] == 409
    assert POST_ROUTES["/api/reconfigure"]({"confirmed": True}, LOCK)[0] == 200
    assert POST_ROUTES["/api/ota"]({"action": "check"}, PLUG)[1]["asked"]
    assert POST_ROUTES["/api/ota"]({"action": "update"}, LOCK)[0] == 502
    # One yes covers one device, not a list.
    queue = POST_ROUTES["/api/ota/queue"]
    assert queue({"ieees": [LOCK, SENSOR], "confirmed": True}, "")[1]["queued"] == [SENSOR]
    assert queue({"ieees": [LOCK], "confirmed": True}, "")[1]["queued"] == [LOCK]
    assert POST_ROUTES["/api/rename"]({"name": ""}, PLUG)[0] == 400
    home.ha.answers["zha/devices/clusters"] = [{"type": "in", "id": 0, "endpoint_id": 1}]
    assert POST_ROUTES["/api/ping"]({}, PLUG)[0] == 200


def test_source_reads_the_list_again_when_asked(make_tracker):
    """read_now() ends the wait of a session that would only poll a minute later."""
    tracker = make_tracker(["zha"])
    ha, stop = HomeAssistant(), threading.Event()
    ha.answers.update({"zha/devices": DEVICES, "config/entity_registry/list": REGISTRY, "get_states": [state(PLUG)]})
    source = ZhaSource(tracker, ha.connect, stop)
    thread = threading.Thread(target=source.run, daemon=True)
    thread.start()
    try:
        ha.answers["zha/devices"] = [{**d, "user_given_name": f"{d['name']} new"} for d in DEVICES]
        assert source.read_now(10)
    finally:
        stop.set()
        thread.join(10)
    assert tracker.data["devices"][PLUG]["friendly_name"] == "Sim Plug new"
    assert tracker.data["devices"][PLUG]["update"]["state"] == "available"
    watched = [m for m in ha.sent if m["type"] == "subscribe_trigger"]
    assert ENTITY[PLUG] in watched[0]["trigger"]["entity_id"]
