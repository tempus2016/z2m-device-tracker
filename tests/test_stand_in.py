"""Stand-in sensors: pairing, switching without flapping, the entity over MQTT, and keeping pairs."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest
import stand_in
import tracker_stand_in
from conftest import coordinator, events_of, send, z2m_device
from discovery import Discovery

A, B, C, SMOKE = (f"0xf00dcafe00000d0{n}" for n in range(1, 5))
JS = Path(__file__).parent.parent / "z2m_tracker/app/www/js"


def binary(name: str, on=True, off=False, **extra) -> dict:
    return {"type": "binary", "name": name, "property": name, "access": 1, "value_on": on, "value_off": off, **extra}


def numeric(name: str, unit: str, prop: str | None = None, **extra) -> dict:
    return {"type": "numeric", "name": name, "property": prop or name, "access": 1, "unit": unit, **extra}


EXPOSES = [
    binary("occupancy"),
    binary("water_leak"),
    binary("contact", False, True),
    numeric("temperature", "°C"),
    numeric("illuminance", "lx"),
    numeric("linkquality", "lqi"),
]


def device(ieee: str, name: str, exposes=EXPOSES) -> dict:
    entry = z2m_device(ieee, name)
    entry["definition"] = {**entry["definition"], "exposes": exposes}
    return entry


LIST = [
    coordinator(),
    device(A, "Hall 1"),
    device(B, "Hall 2"),
    device(C, "Hall 3"),
    device(SMOKE, "Smoke", [binary("smoke"), numeric("temperature", "°C")]),
]


class Broker:
    """What a retained-message broker holds after the app published."""

    def __init__(self, tracker) -> None:
        self.kept: dict[str, str] = {}
        self.log: list[tuple[str, str]] = []
        self.discovery = Discovery(tracker, "9.9.9", True)
        self.discovery.publish = self.publish
        tracker.on_stand_in = self.discovery.push_stand_ins

    def publish(self, topic: str, payload: str, retain: bool) -> None:
        assert retain
        self.log.append((topic, payload))
        if payload:
            self.kept[topic] = payload
        else:
            self.kept.pop(topic, None)

    def pair_topics(self) -> list[str]:
        return sorted(t for t in self.kept if "/pair" in t)

    def state(self, pair_id: str) -> dict:
        return json.loads(self.kept[f"z2m_tracker/pair/{pair_id}"])


@pytest.fixture
def home(tracker):
    tracker.load()
    send(tracker, "bridge/state", "online")
    send(tracker, "bridge/devices", LIST)
    for name in ("Hall 1", "Hall 2", "Hall 3"):
        send(tracker, f"{name}/availability", "online")
    return tracker


@pytest.fixture
def broker(home):
    return Broker(home)


def pair(home, key: str = "occupancy", main: str = A, other: str = B, name: str = "Hall") -> str:
    result = home.add_stand_in(main, key, other, key, name)
    assert result["ok"], result
    return result["id"]


# ------------------------------------------------------------ the rules


def test_which_readings_can_be_paired():
    found = stand_in.readings(EXPOSES)
    assert {k: v["kind"] for k, v in found.items()} == {
        k: k for k in ("occupancy", "water_leak", "contact", "temperature", "illuminance")
    }
    # An unknown unit, a setting, a write-only value and a running total are no readings to pair.
    assert not stand_in.readings(
        [
            numeric("illuminance", ""),
            numeric("temperature", "°C", category="config"),
            {**numeric("humidity", "%"), "access": 2},
            numeric("energy", "kWh"),
            {"type": "numeric", "name": ["x"]},
            "x",
        ]
    )
    assert stand_in.readings([numeric("illuminance_lux", "lx")])["illuminance_lux"]["kind"] == "illuminance"
    assert stand_in.readings(None) == {}


@pytest.mark.parametrize("alarm", ["smoke", "gas", "carbon_monoxide", "smoke_state"])
def test_never_for_a_smoke_gas_or_co_alarm(alarm):
    assert stand_in.readings([binary(alarm), numeric("temperature", "°C"), binary("water_leak")]) == {}


def test_values():
    spec = stand_in.readings(EXPOSES)
    assert stand_in.value_of(spec["contact"], False) is True  # open
    assert stand_in.value_of(spec["contact"], True) is False
    assert stand_in.value_of(spec["occupancy"], 1) is False  # 1 is not true
    assert stand_in.value_of(spec["temperature"], "21") is None
    assert stand_in.value_of(spec["temperature"], float("nan")) is None
    assert stand_in.value_of({"kind": "vibration", "unit": None, "on": "ON"}, "ON") is True


def test_every_kind_has_a_reason_text_and_a_name():
    words = json.loads((JS.parent / "i18n/en.json").read_text(encoding="utf-8"))
    assert set(tracker_stand_in.WHY) == stand_in.REASONS
    assert all(f"standin.why.{reason}" in words for reason in stand_in.REASONS)
    assert all(f"reading.{kind}" in words for kind in stand_in.KINDS)


# ------------------------------------------------------------ the entity


def test_a_motion_goes_straight_to_the_entity(home, broker):
    pid = pair(home)
    broker.discovery.sync()
    config = json.loads(broker.kept[f"homeassistant/binary_sensor/z2m_tracker/pair_{pid}/config"])
    assert config["device_class"] == "motion" and config["name"] is None and config["device"]["name"] == "Hall"
    assert "unit_of_measurement" not in config
    broker.log.clear()
    send(home, "Hall 1", {"occupancy": True})
    # Published while the message was handled: no sync, no health check.
    ((topic, payload),) = broker.log
    assert topic == f"z2m_tracker/pair/{pid}" and json.loads(payload)["state"] == "ON"
    send(home, "Hall 1", {"occupancy": False})
    assert broker.state(pid)["state"] == "OFF"
    # The other one's motion is not this entity's while the first works.
    send(home, "Hall 2", {"occupancy": True})
    assert broker.state(pid)["state"] == "OFF"
    assert broker.state(pid)["attributes"]["in_use"] == "Hall 1"


def test_a_number_keeps_its_class_and_unit(home, broker):
    send(home, "Hall 1", {"temperature": 20.5})
    pid = pair(home, "temperature")
    broker.discovery.sync()
    config = json.loads(broker.kept[f"homeassistant/sensor/z2m_tracker/pair_{pid}/config"])
    assert (config["device_class"], config["unit_of_measurement"], config["state_class"]) == (
        "temperature",
        "°C",
        "measurement",
    )
    # Heard before the pair was made.
    assert broker.state(pid)["state"] == 20.5


def test_stand_in_takes_over_and_gives_back_without_flapping(home, broker, clock):
    pid = pair(home, "temperature")
    send(home, "Hall 1", {"temperature": 20})
    send(home, "Hall 2", {"temperature": 22})
    clock.advance(minutes=1)
    send(home, "Hall 1/availability", "offline")
    state = broker.state(pid)
    assert (state["state"], state["available"]) == (22, "online")
    assert state["attributes"]["in_use"] == "Hall 2" and state["attributes"]["stand_in_active"]
    assert state["attributes"]["sensor_problem"] == "offline"
    assert state["attributes"]["since"] == clock.iso()
    (event,) = events_of(home, "stand-in took over")
    assert event["ieee"] == A and event["detail"] == "Hall: Hall 2 (offline)"

    clock.advance(minutes=5)
    send(home, "Hall 1/availability", "online")
    clock.advance(minutes=30)
    home.evaluate_health()
    # Online, but no reading since: the old 20 is not trusted.
    assert broker.state(pid)["state"] == 22
    send(home, "Hall 1", {"temperature": 19})
    clock.advance(minutes=14)
    home.evaluate_health()
    assert broker.state(pid)["state"] == 22
    # A new drop starts the wait again.
    send(home, "Hall 1/availability", "offline")
    clock.advance(minutes=2)
    send(home, "Hall 1/availability", "online")
    send(home, "Hall 1", {"temperature": 18})
    clock.advance(minutes=14)
    home.evaluate_health()
    assert broker.state(pid)["state"] == 22
    clock.advance(minutes=1)
    home.evaluate_health()
    assert broker.state(pid)["state"] == 18 and not broker.state(pid)["attributes"]["stand_in_active"]
    assert len(events_of(home, "stand-in took over")) == len(events_of(home, "back from stand-in")) == 1


def test_both_gone_is_unavailable_never_stale(home, broker, clock):
    pid = pair(home, "temperature")
    send(home, "Hall 1", {"temperature": 20})
    send(home, "Hall 2", {"temperature": 22})
    clock.advance(minutes=1)
    send(home, "Hall 1/availability", "offline")
    send(home, "Hall 2/availability", "offline")
    assert broker.state(pid)["available"] == "offline" and broker.state(pid)["state"] is None
    assert len(events_of(home, "no stand-in left")) == 1
    # Either one that sends again is used at once.
    clock.advance(minutes=1)
    send(home, "Hall 1/availability", "online")
    send(home, "Hall 1", {"temperature": 21})
    assert broker.state(pid)["state"] == 21


def test_impossible_reading_is_never_shown(home, broker):
    pid = pair(home, "temperature")
    send(home, "Hall 2", {"temperature": 22})
    send(home, "Hall 1", {"temperature": 20})
    send(home, "Hall 1", {"temperature": 850})
    assert broker.state(pid)["state"] == 22
    assert broker.state(pid)["attributes"]["sensor_problem"] == "impossible"
    assert not any('"state":850' in payload for _topic, payload in broker.log)


def test_stuck_and_silent_come_from_the_health_check(home, broker, clock):
    pid = pair(home, "temperature")
    send(home, "Hall 2", {"temperature": 22})
    send(home, "Hall 1", {"temperature": 20})
    base = {"ieee": A, "severity": "warning", "key": "x", "name": "Hall 1", "instance": "zigbee2mqtt"}
    home.issues = [{**base, "kind": "stuck_measurement", "params": {"readings": ["humidity"]}}]
    home.refresh_stand_ins()
    assert broker.state(pid)["state"] == 20
    home.issues = [{**base, "kind": "frozen", "params": {"reading": "temperature"}}]
    home.refresh_stand_ins()
    assert broker.state(pid)["state"] == 22
    assert broker.state(pid)["attributes"]["sensor_problem"] == "stuck"

    home.issues = []
    motion = pair(home, "occupancy")
    send(home, "Hall 1", {"occupancy": False})
    send(home, "Hall 2", {"occupancy": False})
    clock.advance(hours=1)
    home._summaries = (clock.now, {})
    home.issues = [{**base, "kind": "late"}]
    home.refresh_stand_ins()
    assert broker.state(motion)["attributes"]["sensor_problem"] == "silent"
    # A message is proof of life before the next check says so.
    clock.advance(minutes=1)
    send(home, "Hall 1", {"occupancy": True})
    assert broker.state(motion)["attributes"]["sensor_problem"] is None


def test_leak_of_either_sensor_shows(home, broker, clock):
    pid = pair(home, "water_leak")
    for name in ("Hall 1", "Hall 2"):
        send(home, name, {"water_leak": False})
    assert broker.state(pid)["state"] == "OFF"
    send(home, "Hall 2", {"water_leak": True})
    state = broker.state(pid)
    assert state["state"] == "ON" and state["attributes"]["leak_reported_by"] == ["Hall 2"]
    assert state["attributes"]["in_use"] == "Hall 1"
    # A drowned sensor goes quiet: its alarm stays while the other one says dry.
    clock.advance(minutes=1)
    send(home, "Hall 2/availability", "offline")
    assert broker.state(pid)["state"] == "ON"
    send(home, "Hall 1/availability", "offline")
    assert broker.state(pid)["available"] == "offline"


def test_zigbee2mqtt_restart_is_unavailable_but_no_switch(home, broker):
    pid = pair(home)
    send(home, "Hall 1", {"occupancy": False})
    send(home, "bridge/state", "offline")
    assert broker.state(pid)["available"] == "offline"
    send(home, "bridge/state", "online")
    assert broker.state(pid)["available"] == "online" and broker.state(pid)["state"] == "OFF"
    assert not events_of(home, "no stand-in left") and not events_of(home, "stand-in took over")


def test_a_retained_state_is_not_a_reading(home, broker):
    pid = pair(home)
    home.handle_message("zigbee2mqtt", "zigbee2mqtt/Hall 1", b'{"occupancy": true}', retained=True)
    assert broker.state(pid)["state"] is None and broker.state(pid)["available"] == "online"


# ------------------------------------------------------------ making, keeping and ending pairs


def test_only_the_same_reading_pairs(home):
    assert not home.add_stand_in(A, "temperature", B, "illuminance", "x")["ok"]
    assert not home.add_stand_in(A, "temperature", A, "temperature", "x")["ok"]
    assert not home.add_stand_in(A, "temperature", SMOKE, "temperature", "x")["ok"]
    assert not home.add_stand_in(SMOKE, "temperature", A, "temperature", "x")["ok"]
    assert not home.add_stand_in(A, ["x"], {"a": 1}, None, None)["ok"]
    assert home.add_stand_in("0xf00dcafe00000fff", "temperature", A, "temperature", "x")["error"] == "Unknown device"
    pair(home)
    assert not home.add_stand_in(A, "occupancy", C, "occupancy", "x")["ok"]
    choices = home.stand_in_choices(A)["readings"]
    assert "occupancy" not in [r["key"] for r in choices]
    assert {x["ieee"] for r in choices for x in r["devices"]} == {B, C}
    assert home.stand_in_choices("0xf00dcafe00000fff") is None


def test_deleting_a_pair_or_a_device_removes_the_entity(home, broker):
    first, second = pair(home), pair(home, "temperature", name="Hall temperature")
    broker.discovery.sync()
    assert len(broker.pair_topics()) == 4
    assert home.remove_stand_in(first)["ok"] and not home.remove_stand_in(first)["ok"]
    broker.discovery.sync()
    assert all(second in t for t in broker.pair_topics()) and len(broker.pair_topics()) == 2
    # Forgetting the stand-in ends the pair too, and the undo brings it back.
    assert home.forget(B)
    broker.discovery.sync()
    assert broker.pair_topics() == [] and home.data["stand_ins"] == []
    home.restore_forgotten([B])
    broker.discovery.sync()
    assert len(broker.pair_topics()) == 2


def test_entities_off_removes_them_and_cleanup_knows_the_topics(home, broker):
    pid = pair(home)
    broker.discovery.sync()
    assert f"z2m_tracker/pair/{pid}" in broker.discovery.cleanup_topics()
    broker.discovery.enabled = False
    broker.discovery.sync()
    assert broker.pair_topics() == [] and home.data["stand_ins"]


def test_the_replacement_takes_the_place(home, broker):
    pid = pair(home, "temperature")
    broker.discovery.sync()
    assert "stand_in" not in home.carry_over(A, C, True, True, keep_old=True)
    assert "stand_in" in home.carry_over(A, C, True, True)
    send(home, "Hall 3", {"temperature": 17})
    assert broker.state(pid)["state"] == 17 and broker.state(pid)["attributes"]["sensor"] == "Hall 3"
    # The stand-in takes the first one's place for good: nobody is left to stand in.
    assert "stand_in" not in home.carry_over(C, B, True, True)
    broker.discovery.sync()
    assert home.data["stand_ins"] == [] and broker.pair_topics() == []


def test_backup_keeps_pairs_and_drops_broken_ones(home, broker):
    pid = pair(home, "temperature")
    send(home, "Hall 1", {"temperature": 20})
    backup = json.loads(home.backup())
    good = backup["history"]["stand_ins"][0]
    backup["history"]["stand_ins"] += [
        "x",
        {**good, "id": "../x"},
        {**good, "id": "00000000aa", "kind": "smoke"},
        {**good, "id": "00000000ab", "unit": "W"},
        {**good, "id": "00000000ac", "main": {"ieee": "0xf00dcafe00000fff", "key": "temperature"}},
        {**good, "id": "00000000ad"},
    ]
    home.remove_stand_in(pid)
    assert home.restore(backup)["ok"]
    (kept,) = home.data["stand_ins"]
    # Who was in use and the last values are from another day.
    assert kept["id"] == pid and kept["seen"] == {} and kept["using"] is None


@pytest.mark.parametrize(("minutes", "value"), [(5, 20), (60, None)])
def test_after_a_restart_only_recent_values_count(home, make_tracker, monkeypatch, clock, minutes, value):
    pid = pair(home, "temperature")
    send(home, "Hall 1", {"temperature": 20})
    home.save(force=True)
    monkeypatch.setattr(tracker_stand_in.os.path, "getmtime", lambda path: clock.now - minutes * 60)
    again = make_tracker()
    again.load()
    broker = Broker(again)
    # Nothing is known before the device list is in.
    again.refresh_stand_ins()
    assert broker.state(pid)["available"] == "offline"
    send(again, "bridge/devices", LIST)
    assert broker.state(pid)["available"] == "online" and broker.state(pid)["state"] == value
    assert not events_of(again, "stand-in took over")


def test_a_long_broker_outage_drops_the_values(home, broker, clock):
    pid = pair(home)
    send(home, "Hall 1", {"occupancy": True})
    home.mqtt_lost()
    clock.advance(minutes=30)
    home.mqtt_connected()
    home.refresh_stand_ins()
    assert broker.state(pid)["state"] is None


# ------------------------------------------------------------ health and the page


def test_health_says_so(home, broker, clock):
    pair(home, "temperature")
    send(home, "Hall 2", {"temperature": 22})
    clock.advance(minutes=1)
    send(home, "Hall 1/availability", "offline")
    issues, _ = home.evaluate_health()
    (issue,) = [i for i in issues if i["kind"] == "stand_in"]
    assert (issue["ieee"], issue["severity"], issue["msg"]) == (A, "info", "stand_in")
    send(home, "Hall 2/availability", "offline")
    issues, _ = home.evaluate_health()
    (issue,) = [i for i in issues if i["kind"] == "stand_in"]
    assert (issue["severity"], issue["key"]) == ("warning", f"stand_in:{A}:none")


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_the_card_draws_with_the_page_data(home, broker, clock):
    pair(home, "temperature", name="<b>Hall</b>")
    send(home, "Hall 2", {"temperature": 22})
    clock.advance(minutes=1)
    send(home, "Hall 1/availability", "offline")
    send(home, "Hall 1/availability", "online")
    send(home, "Hall 1", {"temperature": 20})
    page = {d["ieee"]: d for d in json.loads(home.snapshot_json())["devices"]}
    assert page[A]["can_stand_in"] and "stand_ins" not in page[C] and "can_stand_in" not in page[SMOKE]
    source = (JS / "device.js").read_text(encoding="utf-8")
    code = source[source.index("  const standInRow") : source.index("  // How long the door of a contact")]
    harness = f"""
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => "&#" + c.charCodeAt(0) + ";");
const t = (k, v) => k + (v ? JSON.stringify(v) : ""), th = (k) => k, ic = (n) => n, span = (s) => Math.round(s) + "s";
const fmtDate = (d) => d, nameOf = (d) => d.friendly_name, devLink = (i) => i, expertOn = () => true;
const state = {{ data: {{ options: {{ ha_entities: false }} }} }};
{code}
const d = {json.dumps(page[A])}, other = {json.dumps(page[C])};
console.log(JSON.stringify([standInCard(d), standInRow(d), standInRow(other)]));
"""
    card, row, empty = json.loads(
        subprocess.run(["node", "-e", harness], capture_output=True, text=True, check=True).stdout  # noqa: S603, S607
    )
    assert "standin.state.stand_in" in card and "standin.back_in" in card and "standin.entities_off" in card
    assert "<b>Hall" not in card and "undefined" not in card
    assert row == "" and "standin-add" in empty


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_the_dialog_sends_the_choice(home):
    home.data["devices"][A]["area"] = home.data["devices"][C]["area"] = "Hall"
    choices = home.stand_in_choices(A)
    near = {x["name"]: x["near"] for x in choices["readings"][0]["devices"]}
    assert near == {"Hall 3": True, "Hall 2": False}
    source = (JS / "standin.js").read_text(encoding="utf-8")
    harness = f"""
const esc = (v) => String(v ?? ""), t = (k) => k, th = (k) => k, ic = (n) => n, readingName = (k) => k, nameOf = (d) => d.friendly_name;
const state = {{ byIeee: new Map([["{A}", {{ friendly_name: "Hall 1" }}]]) }}, actions = {{}}, sent = [], said = [], html = [];
const fields = {{}}, $ = (id) => (fields[id] ||= {{ value: "", addEventListener(k, f) {{ this.fire = f; }} }});
const api = async (path, body) => {{ if (body) {{ sent.push([path, body]); return {{ ok: true }}; }} return {json.dumps(choices)}; }};
const snack = (m) => said.push(m), load = async () => {{}};
let round = 0;
const confirmDialog = (o) => {{ html.push(o.html); return Promise.resolve().then(() => {{
  if (!round++) {{ $("#siKey").value = "temperature"; $("#siName").value = "Hall 1 occupancy"; $("#siKey").fire({{ target: $("#siKey") }}); }}
  else {{ $("#siKey").value = "temperature"; $("#siOther").value = "{C}|temperature"; $("#siName").value = " Hall "; }}
  return true; }}); }};
{source.replace('"use strict";', "")}
actions["standin-add"]({{ dataset: {{ ieee: "{A}" }} }}).then(() => console.log(JSON.stringify([sent, said, html, fields["#siOther"].innerHTML])));
"""
    sent, said, html, other = json.loads(
        subprocess.run(["node", "-e", harness], capture_output=True, text=True, check=True).stdout  # noqa: S603, S607
    )
    # The first try had no device picked: asked again with the reason, then sent once.
    assert len(html) == 2 and "standin.need_device" in html[1] and said == ["standin.added"]
    body = {"ieee": A, "key": "temperature", "other": C, "other_key": "temperature", "name": "Hall"}
    assert sent == [["api/stand_in", body]]
    assert other.index("Hall 3") < other.index("standin.elsewhere") < other.index("Hall 2")


def test_the_routes(home, monkeypatch):
    main = pytest.importorskip("main")
    import routes_devices
    from routes import POST_ROUTES

    assert main
    monkeypatch.setattr(routes_devices, "tracker", home)
    synced = []
    monkeypatch.setattr(routes_devices.discovery, "sync", lambda: synced.append(1))
    add, remove = POST_ROUTES["/api/stand_in"], POST_ROUTES["/api/stand_in/remove"]
    body = {"key": "occupancy", "other": B, "other_key": "occupancy", "name": "Hall"}
    code, result = add(body, A)
    assert code == 200 and result["id"]
    assert add(body, A)[0] == 400 and add(body, "0xf00dcafe00000fff")[0] == 404 and add({}, A)[0] == 400
    assert remove({"id": result["id"]}, A)[0] == 200 and remove({"id": result["id"]}, A)[0] == 404
    assert remove({"id": ["x"]}, A)[0] == 404


def test_what_a_plug_measures_is_not_offered():
    # Two meters never measure the same thing, so one can't fill in for the other.
    exposes = [numeric("power", "W"), numeric("current", "A"), numeric("energy", "kWh"), numeric("temperature", "°C")]
    assert set(stand_in.readings(exposes)) == {"temperature"}
