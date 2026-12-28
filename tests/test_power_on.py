"""After a power cut: finding each model's power-on setting, sorting its values, and changing it."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import demo
import power_on
import pytest
import tracker_power_on
from conftest import coordinator, send, z2m_device

BULB = "0xf00dcafe00000b01"
DOUBLE = "0xf00dcafe00000b02"
MEMORY = "0xf00dcafe00000b03"
PLAIN = "0xf00dcafe00000b04"
SENSOR = "0xf00dcafe00000b05"
LIGHT = {"type": "light", "features": [{"type": "binary", "property": "state", "access": 7}]}
SWITCH = {"type": "switch", "features": [{"type": "binary", "property": "state", "access": 7}]}


def enum(prop="power_on_behavior", values=("off", "on", "toggle", "previous"), access=7):
    return {"type": "enum", "name": prop, "property": prop, "values": list(values), "access": access}


def binary(prop="power_outage_memory", on=True, off=False, access=7):
    return {"type": "binary", "name": prop, "property": prop, "value_on": on, "value_off": off, "access": access}


def device(ieee, name, *exposes, dtype="Router", **extra):
    entry = z2m_device(ieee, name, dtype, **extra)
    entry["definition"] = {**entry["definition"], "model": f"M-{name}", "exposes": list(exposes)}
    return entry


# ------------------------------------------------------------------ pure logic


@pytest.mark.parametrize(
    ("value", "found"),
    [("on", "on"), ("ON", "on"), ("default", "on"), ("off", "off"), ("previous", "previous"), ("restore", "previous")]
    + [("memory", "previous"), ("recover", "previous"), ("toggle", "other"), ("custom", "other"), (None, "unknown")],
)
def test_values_of_different_models_mean_the_same(value, found):
    spec = power_on.specs([enum()])["settings"]["power_on_behavior"]
    assert power_on.behaviour(spec, value) == found


def test_an_on_off_memory_only_promises_the_last_state():
    spec = power_on.specs([SWITCH, binary()])["settings"]["power_outage_memory"]
    assert power_on.behaviour(spec, True) == "previous"
    assert power_on.behaviour(spec, False) == "other"
    assert power_on.choices(spec) == {"previous": True}


def test_choices_send_the_models_own_value():
    spec = power_on.specs([enum(values=("default", "on", "off", "recover", "custom"))])["settings"]["power_on_behavior"]
    assert power_on.choices(spec) == {"on": "on", "off": "off", "previous": "recover"}
    read_only = power_on.specs([enum(access=1)])["settings"]["power_on_behavior"]
    assert power_on.choices(read_only) == {}
    assert not power_on.accepts(read_only, "on")


def test_only_a_listed_value_is_accepted():
    spec = power_on.specs([enum()])["settings"]["power_on_behavior"]
    assert power_on.accepts(spec, "toggle")
    assert not power_on.accepts(spec, "restore")
    # 1 equals True in Python, but not on the device.
    assert not power_on.accepts(power_on.specs([binary()])["settings"]["power_outage_memory"], 1)


def test_one_setting_per_outlet():
    found = power_on.specs([SWITCH, enum("power_on_behavior_l1"), enum("power_on_behavior_l2"), enum("power_monitor")])
    assert found["kind"] == "switch"
    assert {k: s["endpoint"] for k, s in found["settings"].items()} == {
        "power_on_behavior_l1": "l1",
        "power_on_behavior_l2": "l2",
    }


@pytest.mark.parametrize("exposes", [None, "x", [None, 3], [{"type": "enum", "property": "power_on_behavior"}]])
def test_damaged_exposes_give_nothing(exposes):
    assert power_on.specs(exposes) == {"kind": None, "settings": {}}
    assert power_on.rows(BULB, power_on.specs(exposes), {}) == []


# ------------------------------------------------------------------ the tracker


@pytest.fixture
def home(tracker, monkeypatch):
    """A bulb, a double socket, a plug with a memory, a plain light and a battery sensor."""
    tracker.sent = []
    tracker.publish = lambda topic, payload: tracker.sent.append((topic, payload))
    clock = {"now": 1000.0}
    monkeypatch.setattr(tracker_power_on, "monotonic", lambda: clock["now"])
    monkeypatch.setattr(tracker_power_on, "sleep", lambda s: clock.update(now=clock["now"] + s))
    tracker.fake = clock
    send(
        tracker,
        "bridge/devices",
        [
            coordinator(),
            device(BULB, "Bulb", LIGHT, enum()),
            device(DOUBLE, "Double", SWITCH, enum("power_on_behavior_l1"), enum("power_on_behavior_l2")),
            device(MEMORY, "Memory", SWITCH, binary()),
            device(PLAIN, "Plain", LIGHT),
            device(SENSOR, "Sensor", enum(), dtype="EndDevice"),
        ],
    )
    send(tracker, "Bulb", {"state": "ON", "power_on_behavior": "on"})
    send(tracker, "Double", {"power_on_behavior_l1": "previous"})
    return tracker


def groups(tracker):
    return {(r["ieee"], r.get("key")): r["group"] for r in tracker.power_on_rows()}


def test_rows_in_the_page_data(home):
    assert groups(home) == {
        (BULB, "power_on_behavior"): "on",
        (DOUBLE, "power_on_behavior_l1"): "previous",
        (DOUBLE, "power_on_behavior_l2"): "unknown",
        (MEMORY, "power_outage_memory"): "unknown",
        (PLAIN, None): "fixed",
    }
    assert json.loads(home.snapshot_json())["power_on"] == home.power_on_rows()


def test_no_card_when_no_device_has_the_setting(tracker):
    send(tracker, "bridge/devices", [coordinator(), device(PLAIN, "Plain", LIGHT)])
    assert tracker.power_on_rows() == []


def test_a_value_received_before_this_was_kept_counts(home):
    record = home.data["devices"][DOUBLE]
    record["device_settings"] = {"power_on_behavior_l2": "off"}
    assert groups(home)[(DOUBLE, "power_on_behavior_l2")] == "off"
    send(home, "Double", {"power_on_behavior_l2": "on"})
    assert groups(home)[(DOUBLE, "power_on_behavior_l2")] == "on"


def test_change_is_sent_and_confirmed_by_the_devices_answer(home):
    def publish(topic, payload):
        home.sent.append((topic, payload))
        if topic == "zigbee2mqtt/Bulb/set":
            send(home, "Bulb", payload)

    home.publish = publish
    result = home.set_power_on(
        [
            {"ieee": BULB, "key": "power_on_behavior", "value": "off"},
            {"ieee": DOUBLE, "key": "power_on_behavior_l1", "value": "previous"},
            {"ieee": DOUBLE, "key": "power_on_behavior_l2", "value": "off"},
        ]
    )
    assert result["ok"]
    assert [(r["result"], r["before"]) for r in result["results"]] == [
        ("done", "on"),
        ("same", "previous"),
        ("sent", None),
    ]
    assert home.sent == [
        ("zigbee2mqtt/Bulb/set", {"power_on_behavior": "off"}),
        ("zigbee2mqtt/Double/set", {"power_on_behavior_l2": "off"}),
    ]
    assert groups(home)[(BULB, "power_on_behavior")] == "off"
    # Undo sends the value from before.
    back = home.set_power_on([{"ieee": BULB, "key": "power_on_behavior", "value": "on"}])
    assert back["results"][0]["result"] == "done" and home.sent[-1][1] == {"power_on_behavior": "on"}


def test_what_the_device_does_not_offer_is_refused(home):
    send(home, "Bulb/availability", {"state": "offline"})
    items = [
        {"ieee": BULB, "key": "power_on_behavior", "value": "off"},
        {"ieee": DOUBLE, "key": "power_on_behavior_l1", "value": "restore"},
        {"ieee": DOUBLE, "key": "state", "value": "ON"},
        {"ieee": SENSOR, "key": "power_on_behavior", "value": "on"},
        {"ieee": "0xf00dcafe0000ffff", "key": "power_on_behavior", "value": "on"},
        "nonsense",
    ]
    result = home.set_power_on(items)
    assert [r["result"] for r in result["results"]] == ["refused"] * 6
    assert result["results"][0]["error"] == "The device is offline"
    assert result["results"][1]["error"] == "The device doesn't list this value"
    assert home.sent == []
    for bad in (None, [], [items[0]] * 101):
        assert not home.set_power_on(bad)["ok"]


def test_one_change_at_a_time_and_only_with_mqtt(home):
    item = [{"ieee": BULB, "key": "power_on_behavior", "value": "off"}]
    with home._power_on_busy:
        assert home.set_power_on(item)["busy"] and home.read_power_on()["busy"]
    home.publish = None
    assert home.set_power_on(item)["error"] == home.read_power_on()["error"] == "MQTT is not connected"


def test_reading_asks_only_for_what_is_not_known_and_not_too_often(home, monkeypatch):
    monkeypatch.setattr(tracker_power_on, "MAX_READS", 1)
    assert home.read_power_on() == {"ok": True, "asked": 1, "later": 1}
    assert home.sent == [("zigbee2mqtt/Double/get", {"power_on_behavior_l2": ""})]
    assert home.read_power_on() == {"ok": True, "asked": 1, "later": 1}
    assert home.sent[-1] == ("zigbee2mqtt/Memory/get", {"power_outage_memory": ""})
    assert home.read_power_on()["asked"] == 0
    home.fake["now"] += 61
    assert home.read_power_on()["asked"] == 1


def test_a_setting_that_cannot_be_read_is_not_asked_for(tracker):
    tracker.publish = lambda *a: pytest.fail("nothing to ask")
    send(tracker, "bridge/devices", [coordinator(), device(BULB, "Bulb", LIGHT, enum(access=3))])
    assert tracker.read_power_on()["asked"] == 0


def test_demo_shows_the_card_and_refuses_changes():
    entries = {e["friendly_name"]: e for e in demo.device_list()}
    spec = power_on.specs(entries["Sim Bulb Hall"]["definition"]["exposes"])
    assert spec["kind"] == "light" and "power_on_behavior" in spec["settings"]
    assert not power_on.specs(entries["Sim Door Front"]["definition"]["exposes"])["settings"]
    assert demo.refuses_post("/api/power_on/set") and demo.refuses_post("/api/power_on/read")


# ------------------------------------------------------------------ the routes and the card


def test_routes(home, monkeypatch):
    main = pytest.importorskip("main")
    import routes_upkeep

    monkeypatch.setattr(routes_upkeep, "tracker", home)
    from routes import POST_ROUTES

    assert main
    status, body = POST_ROUTES["/api/power_on/set"](
        {"items": [{"ieee": BULB, "key": "power_on_behavior", "value": "off"}]}, ""
    )
    assert (status, body["results"][0]["result"]) == (200, "sent")
    assert POST_ROUTES["/api/power_on/set"]({}, "")[0] == 400
    assert POST_ROUTES["/api/power_on/read"]({}, "")[0] == 200
    with home._power_on_busy:
        assert POST_ROUTES["/api/power_on/read"]({}, "")[0] == 409


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_card_groups_devices_and_escapes_names(home):
    source = (Path(__file__).parent.parent / "z2m_tracker/app/www/js/upkeep.js").read_text(encoding="utf-8")
    part = source[source.index("  const PO = {") : source.index("  // Send items ({ieee")]
    names = {BULB: "<b>Bulb</b>", DOUBLE: "Double", MEMORY: "Memory", PLAIN: "Plain"}
    devices = [[i, {"friendly_name": n, "area": "Hall" if i == BULB else ""}] for i, n in names.items()]
    harness = (
        'const esc=(s)=>String(s).replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/"/g,"&quot;");'
        "const t=(k,v)=>k+(v?JSON.stringify(v):''),th=(k,v)=>esc(t(k,v)),ic=()=>'',nameOf=(d)=>d?.friendly_name;"
        f"const state={{data:{{power_on:{json.dumps(home.power_on_rows())}}},byIeee:new Map({json.dumps(devices)})}};"
        f"{part}"
        "const plain=powerOnCard();PO.picked.add(poId(poRows()[0]));const ticked=powerOnCard();"
        "state.data.power_on=[];process.stdout.write(JSON.stringify([plain,ticked,powerOnCard()]));"
    )
    plain, ticked, empty = json.loads(
        subprocess.run(["node", "-e", harness], capture_output=True, text=True, check=True).stdout  # noqa: S603, S607
    )
    assert empty == ""
    assert "&lt;b>Bulb" in plain and "<b>Bulb" not in plain
    assert '"on":1,"n":4'.replace('"', "&quot;") in plain
    assert "po-bar" not in plain and "po-bar" in ticked
    assert plain.count('aria-expanded="true"') == 2
