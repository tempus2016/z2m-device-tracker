"""Devices and entities the user picks from Home Assistant (invented data)."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import threading
from datetime import datetime, timezone
from pathlib import Path

import picked
import pytest
import settings_file
import sources
import yaml
from health import CHECKS
from zha import sources as read_sources

ROOT = Path(__file__).resolve().parents[1]
JS = ROOT / "z2m_tracker/app/www/js"
BASE = datetime(2026, 6, 1, 6, 0, tzinfo=timezone.utc).timestamp()
HOUR = 3600
BAT = {"device_class": "battery", "unit_of_measurement": "%"}


def iso(ts):
    return datetime.fromtimestamp(ts, tz=timezone.utc).isoformat()


def dev(id_, **extra):
    return {"id": id_, "config_entries": [f"c-{id_}"], "name": f"Sim {id_}", "identifiers": [["rfx", id_]], **extra}


def ent(entity_id, device=None, entry=None, **extra):
    row = {"id": f"reg-{entity_id}", "entity_id": entity_id, "device_id": device, "platform": "rfx", **extra}
    return {**row, "config_entry_id": entry or (f"c-{device}" if device else None)}


def st(entity_id, value, at=BASE, changed=None, **attrs):
    return {
        "entity_id": entity_id,
        "state": value,
        "last_updated": iso(at),
        "last_changed": iso(at if changed is None else changed),
        "last_reported": iso(at),
        "attributes": attrs,
    }


def home(**over):
    return {
        "registry": [
            dev("shed", manufacturer="Sim Maker", model="433 sensor", area_id="garden"),
            dev("lamp", connections=[["mac", "02:00:00:00:00:01"]]),
            dev("lamp-router", connections=[["mac", "02:00:00:00:00:01"]]),
        ],
        "entities": [
            ent("sensor.shed_temp", "shed"),
            ent("sensor.shed_bat", "shed"),
            ent("sensor.shed_note", "shed", entry="other", platform="battery_notes"),
            ent("light.lamp", "lamp"),
            ent("device_tracker.lamp", "lamp-router"),
            ent("sensor.template", platform="template", area_id="garden"),
            ent("automation.x", platform="automation"),
        ],
        "states": [
            st("sensor.shed_temp", "20.5", friendly_name="Shed temperature"),
            st("sensor.shed_bat", "80", **BAT),
            st("sensor.shed_note", "CR2032"),
            st("light.lamp", "on"),
            st("sensor.template", "1", friendly_name="Sim template"),
            st("sensor.yaml_only", "5", friendly_name="Sim yaml"),
            st("zone.home", "0"),
        ],
        **over,
    }


class FakeSocket:
    """Home Assistant's websocket, answering from `data`, which a test may change between polls."""

    def __init__(self, data, state="RUNNING"):
        self.data, self.state = data, state
        self.sent, self.replies = [], []

    def send(self, text):
        message = json.loads(text)
        self.sent.append(message["type"])
        answer = {
            "config/device_registry/list": self.data["registry"],
            "config/entity_registry/list": self.data["entities"],
            "config/area_registry/list": [{"area_id": "garden", "name": "Sim garden"}],
            "get_config": {"state": self.state},
        }.get(message["type"], [])
        self.replies.append({"id": message["id"], "success": True, "result": answer})
        if message["type"] == "render_template":
            rows = [s for s in self.data["states"] if s["entity_id"] in message["variables"]["ids"]]
            self.replies.append({"id": message["id"], "type": "event", "event": {"result": rows}})

    def recv(self):
        return json.dumps(self.replies.pop(0))


@pytest.fixture
def tracker(make_tracker):
    return make_tracker(["zigbee2mqtt", "picked"])


@pytest.fixture
def source(tracker, clock, monkeypatch):
    monkeypatch.setattr(picked, "time", type("T", (), {"time": staticmethod(clock.time), "monotonic": lambda: 1e6}))
    clock.now = BASE + 60
    return picked.PickedSource(tracker, lambda: None, threading.Event())


def pick(tracker, kind, id_, every=0, entity_id=""):
    row, error = tracker.add_pick(kind, id_, f"Sim {id_}", entity_id, every)
    assert error is None
    return row["key"]


def record(tracker, key):
    return tracker.data["devices"][key]


def test_registered_as_a_source_with_the_right_checks():
    assert read_sources({"picked": True}) == {"z2m", "picked"}
    config = yaml.safe_load((ROOT / "z2m_tracker/config.yaml").read_text(encoding="utf-8"))
    labels = yaml.safe_load((ROOT / "z2m_tracker/translations/en.yaml").read_text(encoding="utf-8"))["configuration"]
    assert config["options"]["picked"] is False and config["schema"]["picked"] == "bool?" and "picked" in labels
    offered = {c[0] for c in sources.usable_checks(CHECKS, {"picked"})}
    assert {"offline", "battery_low", "network_offline"} <= offered
    assert not offered & {"late", "silent", "weak_signal", "update", "frozen", "stuck_measurement", "ghost_router"}


def test_clean_keeps_only_what_is_sound():
    good = {"kind": "entity", "id": "abc", "name": "A\x00b", "every": 6, "key": "forged"}
    bad = [None, 3, {}, {"kind": "x", "id": "a"}, {"kind": "entity", "id": ""}, {"kind": "entity", "id": "a" * 300}]
    out = picked.clean([good, *bad, dict(good)])
    assert len(out) == 1 and out[0]["name"] == "Ab" and re.fullmatch(r"0xff70[0-9a-f]{12}", out[0]["key"])
    assert picked.clean([{**good, "every": "no"}])[0]["every"] == 0 and picked.clean("x") == []
    assert len(picked.clean([{"kind": "state", "id": f"sensor.x{n}"} for n in range(150)])) == picked.MAX_PICKS
    for wrong in (True, -1, 1.5, 721, "6", float("nan")):
        with pytest.raises(ValueError):
            picked.clean_every(wrong)
    assert picked.clean_every(None) == 0 and picked.clean_every(6.0) == 6


# ------------------------------------------------------------------ the picker


def catalog(**over):
    h = home(**over)
    return picked.build_catalog(
        h["registry"], h["entities"], h["states"], [{"area_id": "garden", "name": "Sim garden"}]
    )


def test_search_finds_devices_entities_and_yaml_ones():
    found = picked.search(catalog(), "shed", {}, [])
    assert [r["kind"] for r in found["results"]] == ["device", "entity", "entity", "entity"]
    assert found["results"][0]["maker"] == "Sim Maker 433 sensor" and found["results"][0]["entities"] == 3
    assert {r["id"] for r in picked.search(catalog(), "garden", {}, [])["results"]} >= {"shed", "reg-sensor.template"}
    assert picked.search(catalog(), "yaml sim", {}, [])["results"][0]["kind"] == "state"
    for nothing in ("automation", "zone.home", "a", "", None, 5):
        assert picked.search(catalog(), nothing, {}, [])["results"] == []


def test_search_leaves_out_what_another_source_tracks():
    found = picked.search(catalog(), "lamp", {"lamp": "Wi-Fi"}, [])
    # Also the router's entry for the same hardware, by its MAC.
    assert found["results"] == [] and found["covered"] == 4 and found["covered_by"] == ["Wi-Fi"]
    child = [*home()["registry"], {"id": "part", "parent_device_id": "lamp"}]
    assert picked.covered(child, {"lamp": "Wi-Fi"})["part"] == "Wi-Fi"


def test_search_leaves_out_shepherds_own_and_disabled_things():
    own = dev("own", identifiers=[["mqtt", "z2m_tracker_app"]])
    c = catalog(
        registry=[own, dev("off", disabled_by="user")],
        entities=[ent("sensor.own", "own"), ent("sensor.off", "off"), ent("sensor.dis", disabled_by="user")],
        states=[st("sensor.own", "1")],
    )
    assert c["things"] == []


def test_search_marks_what_is_picked_and_caps_the_list():
    picks = [picked.make("device", "shed", "Sim shed")]
    assert all(r["picked"] for r in picked.search(catalog(), "shed", {}, picks)["results"])
    many = catalog(states=[st(f"sensor.many_{n}", "1") for n in range(60)])
    found = picked.search(many, "many", {}, [])
    assert len(found["results"]) == picked.MAX_RESULTS and found["more"] == 20


# ------------------------------------------------------------------ reading


def test_a_picked_device(source, tracker):
    key = pick(tracker, "device", "shed")
    assert source.poll(FakeSocket(home())) == 1
    r = record(tracker, key)
    assert r["friendly_name"] == "Sim shed" and r["manufacturer"] == "Sim Maker" and r["model"] == "433 sensor"
    assert r["area"] == "Sim garden" and r["battery"] == 80 and r["power_source"] == "Battery"
    assert r["availability"] == "online" and r["last_seen"].startswith("2026-06-01T06:00:00")
    page = next(d for d in json.loads(tracker.snapshot_json())["devices"] if d["ieee"] == key)
    assert page["protocol"] == "picked" and page["ha_device_id"] == "shed" and "strip" not in page


def test_offline_when_its_own_entities_are_whatever_a_helper_says(source, tracker):
    key = pick(tracker, "device", "shed")
    h = home()
    ws = FakeSocket(h)
    source.poll(ws)
    h["states"][0]["state"], h["states"][1]["state"] = "unavailable", "unknown"
    source.poll(ws)
    r = record(tracker, key)
    assert r["availability"] == "offline" and r["picked"]["why"] == "unavailable" and r["battery"] == 80
    assert r["last_seen"].startswith("2026-06-01T06:00:00")


def test_availability_rules():
    def read(*states, own=None):
        rows = {s["entity_id"]: s for s in states}
        return picked.availability(own or [{"entity_id": e} for e in rows], rows)

    link = {"device_class": "connectivity"}
    assert read(st("sensor.a", "unknown")) == (False, "unknown")
    assert read(st("button.a", "unknown")) == (True, None)
    assert read(st("button.a", "unavailable")) == (False, "unavailable")
    assert read(st("binary_sensor.c", "off", **link)) == (False, "disconnected")
    assert read(st("binary_sensor.c", "on", **link)) == (True, None)
    assert read(st("binary_sensor.c", "on", **link), st("sensor.a", "unavailable")) == (False, "unavailable")
    assert read(own=[{"entity_id": "sensor.gone"}]) == (False, "unavailable")
    assert picked.availability([], {}) == (None, None)


def test_battery_zero_low_flag_and_attribute():
    def level(*states):
        return picked.battery([{"entity_id": s["entity_id"]} for s in states], {s["entity_id"]: s for s in states})

    assert level(st("sensor.b", "0", **BAT)) == {"battery": 0}
    assert level(st("binary_sensor.b", "on", device_class="battery")) == {"battery_low": True}
    assert level(st("climate.t", "heat", battery_level=55)) == {"battery": 55}
    assert level(st("climate.t", "heat", battery_level=55), st("sensor.b", "40", **BAT)) == {"battery": 40}
    assert level(st("sensor.b", "unknown", **BAT)) == {} and level() == {}


def test_a_picked_entity_takes_the_battery_of_its_device(source, tracker):
    key = pick(tracker, "entity", "reg-sensor.shed_temp")
    template = pick(tracker, "entity", "reg-sensor.template")
    plain = pick(tracker, "state", "sensor.yaml_only")
    source.poll(FakeSocket(home()))
    assert record(tracker, key)["friendly_name"] == "Shed temperature" and record(tracker, key)["battery"] == 80
    assert record(tracker, template)["area"] == "Sim garden" and record(tracker, template)["manufacturer"] is None
    assert record(tracker, plain)["friendly_name"] == "Sim yaml" and record(tracker, plain)["battery"] is None


def test_a_renamed_entity_is_still_followed_at_once(source, tracker, clock):
    key = pick(tracker, "entity", "reg-sensor.template")
    h = home()
    ws = FakeSocket(h)
    source.poll(ws)
    h["entities"] = [{**e, "entity_id": "sensor.new"} if e["id"] == "reg-sensor.template" else e for e in h["entities"]]
    h["states"] = [st("sensor.new", "2", BASE + 50, friendly_name="Sim new")]
    source.poll(ws)
    r = record(tracker, key)
    assert r["status"] == "active" and r["availability"] == "online" and r["friendly_name"] == "Sim new"
    row = tracker.pick_rows()["rows"][0]
    assert row["entity_id"] == "sensor.new" and row["name"] == "Sim new" and row["problem"] is None


def test_removed_then_back_and_disabled(source, tracker):
    key = pick(tracker, "entity", "reg-sensor.template")
    h = home()
    entities, states = h["entities"], h["states"]
    ws = FakeSocket(h)
    source.poll(ws)
    # Home Assistant drops the state together with the registry entry.
    h["entities"] = [e for e in entities if e["id"] != "reg-sensor.template"]
    h["states"] = [x for x in states if x["entity_id"] != "sensor.template"]
    source.poll(ws)
    row = tracker.pick_rows()["rows"][0]
    assert record(tracker, key)["status"] == "removed" and row["problem"] == "gone" and row["name"] == "Sim template"
    # Only a newly missing pick reads the registries again.
    before = ws.sent.count("config/entity_registry/list")
    source.poll(ws)
    assert ws.sent.count("config/entity_registry/list") == before
    source._registry = (0.0, [], [])
    h["entities"], h["states"] = entities, states
    source.poll(ws)
    assert record(tracker, key)["status"] == "active"
    source._registry = (0.0, [], [])
    h["entities"] = [{**e, "disabled_by": "user"} for e in entities]
    source.poll(ws)
    assert tracker.is_frozen(record(tracker, key)) and tracker.pick_rows()["rows"][0]["problem"] == "disabled"


def test_a_missing_yaml_entity_is_gone(source, tracker):
    pick(tracker, "state", "sensor.nowhere")
    source.poll(FakeSocket(home()))
    assert tracker.pick_rows()["rows"][0]["problem"] == "gone" and not tracker.data["devices"]


def test_home_assistant_restart_is_no_change_and_no_outage(source, tracker):
    key = pick(tracker, "entity", "reg-sensor.template")
    source.poll(FakeSocket(home()))
    down = home(states=[st("sensor.template", "unavailable", BASE + 30)])
    with pytest.raises(picked.NotReady):
        source.poll(FakeSocket(down, "STARTING"))
    source.apply(None, {}, set())
    assert record(tracker, key)["availability"] == "online" and tracker.data["bridges"]["picked"]["state"] == "offline"
    source.poll(FakeSocket(home(states=[st("sensor.template", "1", BASE + 40)])))
    assert record(tracker, key)["last_seen"].startswith("2026-06-01T06:00:00")
    # A thermostat that stays on "heat": its attributes moved on.
    source.poll(FakeSocket(home(states=[st("sensor.template", "1", BASE + 55, changed=BASE + 40)])))
    assert record(tracker, key)["last_seen"].startswith("2026-06-01T06:00:55")


# ------------------------------------------------------------------ "should change at least every"


def test_no_change_for_too_long_is_offline(source, tracker, clock):
    key = pick(tracker, "entity", "reg-sensor.template", every=6)
    ws = FakeSocket(home())
    for _ in range(6 * 12):
        source.poll(ws)
        clock.advance(300)
    assert record(tracker, key)["availability"] == "online"
    source.poll(ws)
    r = record(tracker, key)
    assert r["availability"] == "offline" and r["picked"]["why"] == "no_change"
    clock.advance(HOUR * 2)
    tracker.evaluate_health()
    issue = next(i for i in tracker.issues if i["kind"] == "offline")
    assert issue["msg"] == "offline_no_change" and issue["params"]["hours"] == 6
    assert issue["params"]["seconds"] > 6 * HOUR
    # A long gap doesn't bring it back; a change, or a longer limit, does.
    source.poll(ws)
    assert record(tracker, key)["availability"] == "offline"
    tracker.set_pick_every(key, 24)
    source.poll(ws)
    assert record(tracker, key)["availability"] == "online"


def test_time_without_reading_does_not_count(source, tracker, clock):
    key = pick(tracker, "entity", "reg-sensor.template", every=6)
    ws = FakeSocket(home())
    source.poll(ws)
    clock.advance(hours=10)
    source.poll(ws)
    assert record(tracker, key)["availability"] == "online"
    for _ in range(6 * 12 + 1):
        clock.advance(300)
        source.poll(ws)
    assert record(tracker, key)["availability"] == "offline"


# ------------------------------------------------------------------ the list


def test_add_limit_remove_and_pick_again(source, tracker):
    woken = []
    tracker.picks_changed = lambda: woken.append(1)
    key = pick(tracker, "device", "shed")
    assert tracker.add_pick("device", "shed", "x", "", 0)[0] is None
    source.poll(FakeSocket(home()))
    assert tracker.remove_pick(key) and not tracker.remove_pick(key) and not tracker.set_pick_every(key, 1)
    assert record(tracker, key)["status"] == "removed" and tracker.pick_list() == [] and len(woken) == 2
    source.poll(FakeSocket(home()))
    assert record(tracker, key)["status"] == "removed"
    assert pick(tracker, "device", "shed") == key
    source.poll(FakeSocket(home()))
    assert record(tracker, key)["status"] == "active" and record(tracker, key)["availability"] == "online"


def test_the_number_of_picks_is_limited(tracker):
    for n in range(picked.MAX_PICKS):
        pick(tracker, "state", f"sensor.x{n}")
    assert tracker.add_pick("state", "sensor.more", "x", "", 0)[0] is None


def test_removing_most_picks_works_at_once(source, tracker):
    keys = [
        pick(tracker, "entity", f"reg-{e}")
        for e in ("sensor.shed_temp", "sensor.shed_bat", "sensor.shed_note", "sensor.template")
    ]
    source.poll(FakeSocket(home()))
    for key in keys:
        tracker.remove_pick(key)
    source.poll(FakeSocket(home()))
    assert {record(tracker, k)["status"] for k in keys} == {"removed"}


def test_warns_when_another_source_covers_a_pick_later(source, tracker):
    key = pick(tracker, "entity", "reg-light.lamp")
    source.poll(FakeSocket(home()))
    assert record(tracker, key)["picked"]["covered"] is None
    z2m = "0xf00dcafe00000001"
    tracker.apply_device_list("zigbee2mqtt", [{"ieee_address": z2m, "friendly_name": "Sim", "type": "Router"}])
    tracker.ha_device_ids = {z2m: "lamp", "0xf00dcafe00000002": "shed"}
    assert tracker.tracked_elsewhere() == {"lamp": "Zigbee2MQTT"}
    source.poll(FakeSocket(home()))
    assert record(tracker, key)["picked"]["covered"] == "Zigbee2MQTT"
    assert tracker.pick_rows()["rows"][0]["covered"] == "Zigbee2MQTT"
    # A picked device is no reason to call itself covered.
    tracker.set_source_ids("picked", {"shed": key})
    assert "shed" not in tracker.tracked_elsewhere()


def test_backup_reload_and_settings_file(source, tracker, make_tracker):
    key = pick(tracker, "entity", "reg-sensor.template", every=12)
    source.poll(FakeSocket(home()))
    tracker.save(force=True)
    again = make_tracker(["picked"])
    again.load()
    assert again.pick_list()[0]["every"] == 12 and again.pick_values(key) == tracker.pick_values(key)
    backup = json.loads(tracker.backup())
    backup["history"]["picks"].append({"kind": "bad"})
    assert again.restore(backup)["ok"] and [p["key"] for p in again.pick_list()] == [key]

    content = settings_file.build({}, [], tracker.settings_export(), "now", "1")
    assert content["picks"][0]["id"] == "reg-sensor.template"
    planned = settings_file.plan(content, {}, set(), {})
    assert "picks" in settings_file.preview(planned)["groups"] and planned["counts"]["picks"] == 1
    fresh = make_tracker(["picked"])
    pick(fresh, "device", "shed")
    assert fresh.apply_settings_file(planned, {"picks"})["picks"] == 1
    assert [p["every"] for p in fresh.pick_list()] == [0, 12]
    empty = settings_file.plan({**content, "picks": []}, {}, set(), {})
    assert "picks" not in settings_file.preview(empty)["groups"]
    broken = settings_file.plan({**content, "picks": [{"kind": "x"}]}, {}, set(), {})
    assert broken["errors"]["picks"] and "picks" in settings_file.preview(broken)["groups"]


# ------------------------------------------------------------------ routes


def test_routes(tracker, monkeypatch):
    import main  # noqa: F401 - the route modules read the state main builds, so main loads first
    import routes_picks as routes

    asked = []

    def call(messages, timeout):
        asked.append([m["type"] for m in messages])
        h = home()
        return [h["registry"], h["entities"], h["states"], []]

    monkeypatch.setattr(routes, "tracker", tracker)
    monkeypatch.setattr(routes, "catalog", picked.Catalog(call))
    assert routes._post_picks_search({"query": "shed"}, "")[0] == 409  # the source is off
    monkeypatch.setattr(routes, "SOURCES", {"picked"})
    monkeypatch.setattr(routes, "home_assistant", type("H", (), {"available": True}))
    monkeypatch.setattr(tracker, "tracked_elsewhere", lambda: {"lamp": "Wi-Fi"})
    status, found = routes._post_picks_search({"query": "shed"}, "")
    assert status == 200 and len(found["results"]) == 4 and len(asked) == 1
    add = routes._post_picks_add
    assert add({"kind": "device", "id": "shed", "every": 6}, "")[0] == 200 and len(asked) == 1
    assert add({"kind": "device", "id": "shed"}, "")[0] == 409
    assert add({"kind": "entity", "id": "reg-sensor.shed_temp"}, "")[0] == 409  # its device is picked
    assert add({"kind": "device", "id": "lamp-router"}, "")[0] == 409  # Wi-Fi has it
    assert add({"kind": "entity", "id": "made-up"}, "")[0] == 404 and len(asked) == 2
    for bad in (
        {},
        {"kind": "x", "id": "a"},
        {"kind": "device", "id": ["shed"]},
        {"kind": "device", "id": "a", "every": -1},
    ):
        assert add(bad, "")[0] == 400
    key = tracker.pick_list()[0]["key"]
    assert routes._post_picks_limit({"every": 1.5}, key)[0] == 400
    assert routes._post_picks_limit({"every": 3}, key)[0] == 200 and tracker.pick_list()[0]["every"] == 3
    assert routes._post_picks_limit({"every": 3}, "nope")[0] == 404
    assert routes._post_picks_remove({}, key)[0] == 200 and routes._post_picks_remove({}, key)[0] == 404

    def fail(*_):
        raise RuntimeError("ws://host/secret")

    monkeypatch.setattr(routes, "catalog", picked.Catalog(fail))
    status, answer = routes._post_picks_search({"query": "shed"}, "")
    assert status == 502 and "secret" not in answer["error"]


# ------------------------------------------------------------------ the page


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_the_page_draws_picks_escaped():
    core, lazy, settings, picks = (
        (JS / f"{n}.js").read_text(encoding="utf-8") for n in ("core", "lazy", "settings", "picks")
    )
    code = "\n".join(
        re.search(rf"  const {n} = .*?\n  \}};", s, re.S).group(0)
        for n, s in (
            ("pickedNote", core),
            ("pickedCard", lazy),
            ("picksBlock", settings),
            ("pickRow", picks),
            ("pickResults", picks),
        )
    )
    script = (
        """const esc = (s) => String(s ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;");
        const t = (k, v) => k + (v ? JSON.stringify(v) : ""), th = t, ic = () => "", listOf = (x) => x.join();
        const collator = { compare: (a, b) => (a < b ? -1 : 1) };
        const row = (name, more) => ({ key: "k", kind: "entity", name, entity_id: "sensor.<i>", every: 0, read: true, ...more });
        const d = { ieee: "k", availability: "offline", picked: { kind: "entity", entity_id: "<i>", every: 6, why: "no_change", covered: "<i>" } };
        """
        + code
        + """
        console.log(JSON.stringify([
          picksBlock({ rows: [row("A<i>"), row("B", { problem: "gone" }), row("C", { read: false })], max: 3 }),
          pickedCard(d) + pickedNote(d), pickedCard({ picked: { kind: "device", entities: 2, why: "unknown" }, availability: "offline" }),
          pickResults({ found: { results: [{ kind: "device", name: "<i>", entities: 2, maker: "<i>" }, { kind: "entity", name: "x", entity_id: "e", picked: true }], more: 2, covered: 1, covered_by: ["<i>"] } }),
          pickResults({ found: { results: [], more: 0, covered: 0 } }), pickResults({ error: "<i>" })]));"""
    )
    done = subprocess.run(["node", "-e", script], capture_output=True, text=True)
    assert not done.returncode, done.stderr
    block, card, plain, found, none, error = out = json.loads(done.stdout)
    assert not any("<i>" in x or "undefined" in x for x in out)
    assert block.index("picks.problem.gone") < block.index("A&lt;i>") and "picks.waiting" in block
    assert "disabled" in block and "picks.full" in block
    assert "picks.covered_note" in card and "picks.why.no_change" in card and "picks.offline_limit" in card
    assert "picks.why.unknown" in plain and "picks.offline_plain" in plain
    assert found.count("pick-add") == 1 and "picks.more" in found and "picks.covered_n" in found
    assert "picks.none" in none and 'role="alert"' in error


def test_every_text_the_page_asks_for_exists():
    texts = json.loads((ROOT / "z2m_tracker/app/www/i18n/en.json").read_text(encoding="utf-8"))
    for name in ("core", "lazy", "settings", "picks", "network", "device", "render"):
        used = set(re.findall(r'"(picks\.[a-z_.]+)"', (JS / f"{name}.js").read_text(encoding="utf-8")))
        assert used <= set(texts), used - set(texts)
    assert {f"picks.why.{w}" for w in ("unavailable", "unknown", "disconnected", "no_change")} <= set(texts)
    assert {"picks.problem.gone", "picks.problem.disabled", "net.picked", "devices.protocol.picked"} <= set(texts)
