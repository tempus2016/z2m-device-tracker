"""Help me fix this: the steps for an offline or weak device (guided_fix.py), the facts behind them
(tracker_guided_fix.py), the two routes and the page's texts."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import demo
import guided_fix as gf
import pytest
from conftest import COORD, ROUTER_A, ROUTER_B, SENSOR, START, coordinator, send, z2m_device

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "z2m_tracker" / "app"
WWW = APP / "www"
SCRIPT = (WWW / "js/guided.js").read_text(encoding="utf-8")
ENGLISH = json.loads((WWW / "i18n/en.json").read_text(encoding="utf-8"))

A, B, C = ({"ieee": f"0xf00dcafe0000000{n}", "name": f"Sim {n}"} for n in "123")


def keys(**facts) -> list[str]:
    return [s["key"] for s in gf.plan(facts)]


def offline(**facts) -> list[str]:
    return keys(problem="offline", protocol="zigbee", offline=True, **facts)


def weak(**facts) -> list[str]:
    return keys(problem="weak", **{"protocol": "zigbee", **facts})


# ------------------------------------------------------------------ the order


def test_the_problem_comes_from_the_state_and_the_open_problems():
    assert gf.problem_of(True, set()) == "offline"
    for kind in gf.OFFLINE_KINDS:
        assert gf.problem_of(False, {kind, "weak_signal"}) == "offline"
    for kind in gf.WEAK_KINDS:
        assert gf.problem_of(False, {kind}) == "weak"
    assert gf.problem_of(False, {"battery_low", "update"}) is None
    assert gf.plan({"problem": None}) == []


def test_a_sleepy_device_is_woken_first_and_a_flat_battery_goes_before_that():
    assert offline(battery=True, level=80) == ["wake", "battery", "closer", "restart_battery"]
    assert offline(battery=True, low=True, level=4) == ["battery", "wake", "closer", "restart_battery"]


def test_a_mains_device_is_asked_then_checked_for_power():
    assert offline(can_ping=True) == ["ping", "power", "restart", "closer"]
    assert offline() == ["power", "restart", "closer"]


def test_a_weak_last_signal_moves_the_range_step_up():
    assert offline(battery=True, weak=True, signal=20) == ["wake", "closer", "battery", "restart_battery"]
    assert offline(weak=True, signal=20) == ["power", "closer", "restart"]
    step = next(s for s in gf.plan({"problem": "offline", "weak": True, "signal": 20}) if s["key"] == "closer")
    assert step["why"] == "was_weak" and step["params"]["signal"] == 20


def test_what_took_more_than_this_device_down_goes_first():
    parent = {**A, "offline": True}
    got = offline(network_down=True, together=[B], parent=parent, area="Hall", area_down=[B, C], battery=True)
    # The room is named once, by its strongest finding.
    assert got[:3] == ["network", "area", "parent"] and got.count("area") == 1
    assert offline(parent={**A, "offline": False}, battery=True)[0] == "wake"
    assert offline(area="Hall", area_down=[B])[0] == "power"
    assert offline(area="Hall", area_down=[B, C])[0] == "area"
    assert offline(parent=parent, area="Hall", area_down=[B, C])[:2] == ["parent", "area"]


def test_a_step_that_waits_for_others_watches_them():
    steps = gf.plan({"problem": "offline", "parent": {**A, "offline": True}, "area": "Hall", "area_down": [B, C]})
    by_key = {s["key"]: s for s in steps}
    assert by_key["parent"]["check"] == "back" and by_key["parent"]["watch"] == [A["ieee"]]
    assert by_key["area"]["watch"] == [B["ieee"], C["ieee"]]
    many = [{"ieee": str(n), "name": f"Sim {n}"} for n in range(40)]
    area = gf.plan({"problem": "offline", "area": "Hall", "together": many})[0]
    assert len(area["watch"]) == gf.MAX_WATCH
    assert area["params"]["names"] == ["Sim 0", "Sim 1", "Sim 2"]
    assert (area["params"]["n"], area["params"]["more"]) == (40, 37)


def test_only_a_device_that_is_silent_but_not_offline_gets_its_settings_again():
    assert "reconfigure" not in offline(battery=True)
    assert offline(battery=True, can_reconfigure=True)[:2] == ["wake", "reconfigure"]
    assert offline(can_ping=True, can_reconfigure=True)[:3] == ["ping", "reconfigure", "power"]


@pytest.mark.parametrize("protocol", ["zigbee", "zwave", "matter", "wifi", "bluetooth"])
def test_a_network_read_through_home_assistant_gets_no_button_the_app_cannot_press(protocol):
    facts = {"protocol": protocol, "via_ha": True}
    for problem in ("offline", "weak"):
        steps = gf.plan({**facts, "problem": problem})
        assert steps and not any(s["acts"] for s in steps)
    got = keys(problem="offline", **facts)
    assert got[-1] == "integration" and ("wifi" in got) == (protocol == "wifi")


def test_weak_signal_steps_by_network():
    assert weak() == ["move", "router", "rejoin", "coordinator"]
    assert weak(router=True) == ["move", "router", "coordinator"]
    assert weak(routers_near=[A], area="Hall") == ["move", "rejoin", "router", "coordinator"]
    assert weak(protocol="wifi") == ["move", "access_point"]
    assert weak(protocol="bluetooth", receiver_down=A) == ["receiver", "move", "proxy"]
    assert weak(protocol="zwave") == ["move", "router", "coordinator", "zwave_routes"]
    assert weak(protocol="matter") == ["move", "router"]
    # The button is there only while Shepherd may ask for it (zwave_actions).
    for allowed, acts in ((False, []), (True, ["rebuild"])):
        assert gf.plan({"problem": "weak", "protocol": "zwave", "can_rebuild": allowed})[-1]["acts"] == acts


def test_weak_signal_evidence():
    parent = {**A, "offline": False, "coordinator": False}
    assert weak(parent=parent, shared=[B, C])[0] == "shared"
    assert weak(parent=parent, shared=[B])[0] == "move"
    assert weak(dropped=True, signal=30, before=90)[0] == "change"
    assert weak(parent={**parent, "offline": True})[0] == "parent"
    direct = gf.plan({"problem": "weak", "protocol": "zigbee", "parent": {**A, "coordinator": True}})
    assert next(s for s in direct if s["key"] == "router")["why"] == "direct"
    assert gf.plan({"problem": "weak", "protocol": "zigbee", "can_identify": True})[0]["acts"] == ["identify"]


def test_dropped():
    assert gf.dropped(70, 100, False) and not gf.dropped(85, 100, False)
    assert gf.dropped(-80, -70, True) and not gf.dropped(-74, -70, True)
    assert not gf.dropped(None, 100, False) and not gf.dropped(50, None, True)


# ------------------------------------------------------------------ did it work


def test_heard_needs_a_message_or_the_device_back_online():
    base = {"seen": 100.0, "offline": 1}
    assert gf.progress("heard", base, {"seen": 100.0, "offline": True})["done"] is False
    # A message that comes while the network still calls it offline does not count yet.
    assert gf.progress("heard", base, {"seen": 160.0, "offline": True})["heard"] is False
    assert gf.progress("heard", base, {"seen": 160.0, "offline": False})["done"] is True
    assert gf.progress("heard", base, {"seen": 100.0, "offline": False})["heard"] is True
    silent = {"seen": 100.0, "offline": 0}
    assert gf.progress("heard", silent, {"seen": 100.0, "offline": False})["heard"] is False
    assert gf.progress("heard", silent, {"seen": 101.0, "offline": False})["heard"] is True
    assert gf.progress("heard", {}, {"seen": None, "offline": False})["heard"] is False


def test_signal_needs_a_new_reading_that_is_clearly_better_and_good_enough():
    base = {"seen": 100.0, "signal": 30.0}

    def better(seen=160.0, reading=90.0, limit=40, **now) -> bool:
        return gf.progress("signal", base, {"seen": seen, "reading": reading, "limit": limit, **now})["done"]

    assert better()
    assert not better(seen=100.0)
    assert not better(reading=42.0)  # over the limit, but within what two readings differ by themselves
    assert not better(reading=50.0, limit=60)
    assert not better(reading=None)
    assert not better(offline=True)
    dbm = {"seen": 160.0, "limit": -75, "dbm": True}
    assert gf.progress("signal", {"seen": 100.0, "signal": -80.0}, {**dbm, "reading": -70.0})["done"]
    assert not gf.progress("signal", {"seen": 100.0, "signal": -78.0}, {**dbm, "reading": -74.0})["done"]


def test_the_other_checks():
    assert gf.progress("back", {}, {}, back=True)["done"] is True
    assert gf.progress("back", {}, {})["done"] is False
    assert gf.progress("network", {}, {"network_down": True})["done"] is False
    assert gf.progress("network", {}, {"network_down": False})["done"] is True
    # Nothing to see: the page asks.
    assert gf.progress(None, {}, {})["done"] is None and gf.progress("made up", {}, {})["done"] is None
    assert gf.progress(None, {"level": 10}, {"level": 100})["battery_up"] is True
    assert gf.progress(None, {"level": 90}, {"level": 100})["battery_up"] is False


# ------------------------------------------------------------------ the tracker

LAMP = "0xf00dcafe00000c01"


@pytest.fixture
def home(make_tracker, clock):
    tracker = make_tracker()
    send(
        tracker,
        "bridge/devices",
        [
            coordinator(),
            z2m_device(ROUTER_A, "Sim Plug", "Router"),
            z2m_device(ROUTER_B, "Sim Bulb", "Router"),
            z2m_device(LAMP, "Sim Lamp", "Router"),
            z2m_device(SENSOR, "Sim Door"),
        ],
    )
    send(tracker, "bridge/state", {"state": "online"})
    for name in ("Sim Plug", "Sim Bulb", "Sim Lamp"):
        send(tracker, name, {"state": "ON", "linkquality": 120})
        send(tracker, f"{name}/availability", {"state": "online"})
    send(tracker, "Sim Door", {"contact": True, "battery": 80, "linkquality": 100})
    send(tracker, "Sim Door/availability", {"state": "online"})
    stored = tracker.data["devices"]
    for ieee in (ROUTER_A, ROUTER_B, LAMP, SENSOR):
        stored[ieee]["area"] = "Hall"
    stored[SENSOR]["routing"] = {"parent": {"ieee": ROUTER_A, "lqi": 90}, "children": 0, "neighbours": []}
    clock.advance(hours=1)
    return tracker


def drop(tracker, *names: str) -> None:
    for name in names:
        send(tracker, f"{name}/availability", {"state": "offline"})


def test_no_problem_no_steps_and_unknown_is_none(home):
    got = home.guided_fix(SENSOR)
    assert got["problem"] is None and got["steps"] == []
    assert home.guided_fix("0xf00dcafe99999999") is None
    assert home.guided_fix_check("0xf00dcafe99999999", "heard", {}, []) is None
    assert home.guided_fix(COORD)["steps"] == []


def test_a_battery_device_comes_back(home, clock):
    drop(home, "Sim Door")
    guide = home.guided_fix(SENSOR)
    assert guide["problem"] == "offline"
    assert [s["key"] for s in guide["steps"]] == ["wake", "battery", "closer", "restart_battery"]
    clock.advance(minutes=1)
    before = json.dumps(home.data, sort_keys=True, default=str)
    look = home.guided_fix_check(SENSOR, "heard", guide["now"], [])
    assert look["done"] is False and look["problem"] == "offline"
    assert json.dumps(home.data, sort_keys=True, default=str) == before
    send(home, "Sim Door", {"contact": False, "battery": 100, "linkquality": 100})
    send(home, "Sim Door/availability", {"state": "online"})
    look = home.guided_fix_check(SENSOR, "heard", guide["now"], [])
    assert look["heard"] and look["done"] and look["problem"] is None


def test_the_router_it_used_is_offline(home, clock):
    drop(home, "Sim Plug")
    clock.advance(hours=2)
    drop(home, "Sim Door")
    guide = home.guided_fix(SENSOR)
    first = guide["steps"][0]
    assert first["key"] == "parent" and first["params"]["router"] == "Sim Plug" and first["watch"] == [ROUTER_A]
    assert home.guided_fix_check(SENSOR, "back", guide["now"], first["watch"])["done"] is False
    send(home, "Sim Plug/availability", {"state": "online"})
    look = home.guided_fix_check(SENSOR, "back", guide["now"], first["watch"])
    assert look["done"] is True and look["heard"] is False


def test_a_room_that_went_at_once_and_a_low_battery(home):
    home.data["devices"][SENSOR]["battery"] = 5
    drop(home, "Sim Bulb", "Sim Door")
    steps = home.guided_fix(SENSOR)["steps"]
    assert [s["key"] for s in steps][:2] == ["area", "battery"]
    assert steps[0]["why"] == "together" and steps[0]["params"]["names"] == ["Sim Bulb"]
    assert steps[1]["why"] == "battery_low" and steps[1]["params"]["level"] == 5


def test_a_low_flag_beside_a_good_level_does_not_name_the_level(home):
    """Its number says 100, its flag says low: "its last level was 100 %" would be no reason."""
    home.data["devices"][SENSOR].update(battery=100, battery_low=True)
    drop(home, "Sim Door")
    step = next(s for s in home.guided_fix(SENSOR)["steps"] if s["key"] == "battery")
    assert step["why"] == "battery_flag"


def test_the_whole_network_down(home):
    send(home, "bridge/state", {"state": "offline"})
    drop(home, "Sim Door")
    guide = home.guided_fix(SENSOR)
    assert guide["steps"][0]["key"] == "network"
    assert home.guided_fix_check(SENSOR, "network", guide["now"], [])["done"] is False
    send(home, "bridge/state", {"state": "online"})
    assert home.guided_fix_check(SENSOR, "network", guide["now"], [])["done"] is True


def test_a_device_off_on_purpose_gets_no_steps(home):
    drop(home, "Sim Door")
    record = home.data["devices"][SENSOR]
    record["off_duty"] = {"since": record["availability_since"]}
    assert home.guided_fix(SENSOR)["problem"] is None
    del record["off_duty"]
    record["status"] = "removed"
    assert home.guided_fix(SENSOR)["steps"] == []


def test_a_weak_device(home, clock):
    for _ in range(30):
        send(home, "Sim Door", {"contact": True, "battery": 80, "linkquality": 12})
        clock.advance(hours=1)
    home.issues = [{"key": f"weak_signal:{SENSOR}", "kind": "weak_signal", "ieee": SENSOR, "instance": "zigbee2mqtt"}]
    guide = home.guided_fix(SENSOR)
    assert guide["problem"] == "weak" and guide["now"]["signal"] == 12
    near = next(s for s in guide["steps"] if s["key"] == "rejoin")
    assert near["why"] == "near" and near["params"]["n"] == 3
    clock.advance(minutes=1)
    send(home, "Sim Door", {"contact": True, "battery": 80, "linkquality": 110})
    look = home.guided_fix_check(SENSOR, "signal", guide["now"], [])
    assert look["better"] and look["done"] and look["now"]["reading"] == 110


# ------------------------------------------------------------------ routes


@pytest.fixture
def get(home, monkeypatch):
    import main  # noqa: F401 - web_server reads the state main builds, so main loads first
    import web_server

    monkeypatch.setitem(web_server.Handler._get.__globals__, "tracker", home)

    def ask(path: str, view=None) -> tuple[int, dict]:
        handler = object.__new__(web_server.Handler)
        handler.path = path
        answers = []
        handler._allowed = lambda: True
        handler._demo_view = lambda: view
        handler._json = lambda status, payload: answers.append(
            (status, json.loads(json.dumps(payload, allow_nan=False)))
        )
        handler._get()
        return answers[0]

    return ask


def test_routes(get, home, clock):
    drop(home, "Sim Plug", "Sim Door")
    status, guide = get(f"/api/guide?ieee={SENSOR}")
    assert status == 200 and guide["problem"] == "offline"
    seen = guide["now"]["seen"]
    path = f"/api/guide/check?ieee={SENSOR}&check=heard&seen={seen}&offline=1&watch={ROUTER_A}%2C{LAMP}"
    status, look = get(path)
    assert status == 200 and look["done"] is False
    clock.advance(minutes=1)
    send(home, "Sim Door/availability", {"state": "online"})
    assert get(path)[1]["done"] is True
    # Whatever the query holds, the answer is about the device, never an error page.
    assert get(f"/api/guide/check?ieee={SENSOR}&check=%3Cb%3E&seen=nan&signal=inf&level=x&watch=,,")[0] == 200
    assert get("/api/guide")[0] == get("/api/guide?ieee=../x")[0] == 404
    assert get("/api/guide/check?ieee=nope")[0] == 404


def test_the_demo_answers_from_the_demo_home(get, home, tmp_path):
    demo.build(tmp_path / "demo", START)
    view = demo.DemoSource(tmp_path / "demo")
    assert get(f"/api/guide?ieee={demo.ieee_of(1)}", view)[0] == 200
    assert get(f"/api/guide?ieee={SENSOR}", view)[0] == 404


# ------------------------------------------------------------------ the page


def every_plan() -> list[dict]:
    """Facts that together bring up every step and every finding."""
    parent = {**A, "offline": True, "coordinator": False}
    many = {"area": "Hall", "area_down": [B, C], "parent": parent, "receiver_down": C, "network_down": True}
    out = [
        {"problem": "offline", "protocol": "wifi", "via_ha": True, "can_ping": True, "can_reconfigure": True, **many},
        {"problem": "offline", "protocol": "zigbee", "battery": True, "low": True, "level_low": True, "level": 4, "together": [B], **many},
        {"problem": "offline", "protocol": "zigbee", "battery": True, "low": True, "level": None, "weak": True, "signal": 9},
        {"problem": "weak", "protocol": "zwave", "shared": [B, C], "dropped": True, "signal": 9, "before": 90, **many},
        {"problem": "weak", "protocol": "zigbee", "routers_near": [A], "area": "Hall", "can_identify": True,
         "parent": {**A, "coordinator": True}},
        {"problem": "weak", "protocol": "zwave", "can_rebuild": True},
        {"problem": "weak", "protocol": "wifi"},
        {"problem": "weak", "protocol": "bluetooth", "receiver_down": C},
    ]  # fmt: skip
    return [{"problem": f["problem"], "steps": gf.plan(f)} for f in out]


def test_every_step_has_a_text_and_an_icon():
    source = (APP / "guided_fix.py").read_text(encoding="utf-8")
    steps = set(re.findall(r'_step\(\s*"(\w+)"', source))
    shown = {s["key"] for p in every_plan() for s in p["steps"]}
    assert shown == steps
    icons = dict(re.findall(r'(\w+): "([a-z-]+)"', re.search(r"const GF_ICON = \{(.*?)\}", SCRIPT).group(1)))
    core = (WWW / "js/core.js").read_text(encoding="utf-8")
    assert set(icons) == steps and all(f'"{icon}":' in core for icon in icons.values())
    for key in steps:
        assert f"guide.step.{key}.title" in ENGLISH and f"guide.step.{key}.text" in ENGLISH
    for act in ("ping", "identify", "reconfigure"):
        assert f"guide.do.{act}" in ENGLISH and f"guide.did.{act}" in ENGLISH
    # A rebuild ends in the app's own words (rebuildText in device.js).
    assert "guide.do.rebuild" in ENGLISH and "guide.step.zwave_routes.text_here" in ENGLISH


def test_the_page_offers_the_steps_for_the_same_problems():
    devices = (WWW / "js/devices.js").read_text(encoding="utf-8")
    kinds = re.search(r"const GUIDE_KINDS = new Set\(\[(.*?)\]\)", devices).group(1)
    assert set(re.findall(r'"(\w+)"', kinds)) == {*gf.OFFLINE_KINDS, *gf.WEAK_KINDS}
    # The place in the steps is never kept in the browser.
    assert "store." not in SCRIPT and "Storage" not in SCRIPT


STUB = r"""
const [EN, PLANS] = JSON.parse(require('fs').readFileSync(process.argv[2], 'utf-8'));
const missing = new Set();
const t = (key, vars = {}) => { let s = EN[key]; if (s === undefined) { missing.add(key); return key; }
  if (typeof s === "object") s = vars.n === 1 ? s.one : s.other;
  return s.replace(/\{(\w+)\}/g, (m, k) => { if (vars[k] === undefined || vars[k] === null) missing.add(`${key} {${k}}`); return String(vars[k]); }); };
const esc = (s) => String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/"/g, "&quot;");
const th = (key, vars) => esc(t(key, vars)), ic = () => "<i></i>", listOf = (x) => x.join(", ");
const relTime = () => "1 min ago", span = (s) => `${s} s`, nameOf = (d) => d.friendly_name, photoThumb = () => "";
const dev = { ieee: "x", friendly_name: "<b>Sim", instance: "zigbee2mqtt", ha_device_id: "h", reporting_profile: { every: 3600 } };
const state = { byIeee: new Map([["x", dev]]) }, actions = {}, store = {};
const isZha = () => false, viaHa = () => false, canSwap = () => true, PING = new Map();
const el = { innerHTML: "", addEventListener() {}, focus() {} }, $ = () => el;
"""
RUN = r"""
const now = { seen: 100, offline: false, signal: 30, reading: 30, limit: 40, dbm: false, level: 4 };
let n = 0;
for (const p of PLANS) p.steps.forEach((s, i) => {
  for (const result of [null, { now, done: false }, { now, done: true, better: true, message: true, problem: "weak" }, { now, message: true }]) {
    state.guide = { ieee: "x", ...p, now, base: now, stepBase: now, i, did: new Map([[s.key, "done"]]), result };
    renderGuide(); n++;
    if (el.innerHTML.includes("<b>Sim") || /undefined|\[object/.test(el.innerHTML)) throw new Error(el.innerHTML);
    for (const end of ["fixed", "failed", "none"]) { state.guide.end = end; renderGuide(); }
  }
  gfQuery({ ...state.guide }, s);
});
console.log(JSON.stringify({ n, missing: [...missing] }));
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_every_step_and_ending_draws_with_all_its_texts(tmp_path):
    page, data = tmp_path / "page.js", tmp_path / "data.json"
    page.write_text(STUB + SCRIPT.replace('"use strict";', "") + RUN, encoding="utf-8")
    data.write_text(json.dumps([ENGLISH, every_plan()]), encoding="utf-8")
    done = subprocess.run(["node", page, data], capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stderr[-1500:]
    answer = json.loads(done.stdout)
    assert answer["n"] > 80 and answer["missing"] == []
