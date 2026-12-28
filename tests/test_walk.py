"""The walk test: the judging (walk_test.py), the running walk (tracker_walk.py), the wait on the carried
device's alerts, the routes and the page."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest
import tracker_walk
import walk_test as wt
from conftest import COORD, START, coordinator, events_of, send, z2m_device
from health import active_mutes

WWW = Path(__file__).resolve().parents[1] / "z2m_tracker" / "app" / "www"
SCRIPT = (WWW / "js/walk.js").read_text(encoding="utf-8")
CORE = (WWW / "js/core.js").read_text(encoding="utf-8")
ENGLISH = json.loads((WWW / "i18n/en.json").read_text(encoding="utf-8"))
PLUG, BUTTON, LOCK, SMOKE, BLIND, ROUTER = (f"0xf00dcafe0000200{n}" for n in range(1, 7))
NAMES = {PLUG: "Sim Plug", BUTTON: "Sim Button", LOCK: "Sim Lock", SMOKE: "Sim Smoke", BLIND: "Sim Blind", ROUTER: "Sim Router"}  # fmt: skip
EXPOSES = {
    LOCK: [{"type": "lock", "features": [{"property": "state", "name": "state"}]}],
    SMOKE: [{"type": "binary", "name": "smoke", "property": "smoke", "access": 1, "value_on": True}],
    BLIND: [{"type": "cover", "features": [{"property": "position"}]}],
}


# ------------------------------------------------------------------ judging


def room(lqi=(), ms=(), missed=0, tries=0) -> dict:
    return {**wt.new_room("Kitchen", START), "lqi": list(lqi), "ms": list(ms), "missed": missed, "tries": tries}


@pytest.mark.parametrize(
    ("given", "mode", "verdict", "why"),
    [
        (room([80, 90, 85], [30] * 5), "ask", "good", "ok"),
        (room([], [30] * 5), "ask", "good", "answers"),
        (room([20, 22, 90], [30] * 5), "ask", "weak", "signal"),
        (room([90], [30] * 4, missed=1), "ask", "good", "ok"),
        (room([90], [30] * 3, missed=2), "ask", "weak", "missed"),
        # Silence while it rejoins isn't counted against the room.
        (room([90], [30] * 5, tries=4), "ask", "good", "ok"),
        (room(tries=5), "ask", "none", "none"),
        # It was heard, but never answered.
        (room([90], tries=5), "ask", "weak", "missed"),
        (room([60]), "wait", "good", "ok"),
        (room([0, 0, 0]), "wait", "weak", "signal"),
    ],
)
def test_verdicts(given, mode, verdict, why):
    out = wt.judge(given, mode, 30, None)
    assert (out["verdict"], out["why"]) == (verdict, why)


def test_nothing_to_go_on_is_no_verdict():
    assert wt.judge(room(), "ask", 30, None) is None and wt.judge(room(tries=4), "ask", 30, None) is None
    assert wt.judge(room(), "wait", 30, None) is None


def test_no_answer_needs_time_as_well_as_questions():
    silent = room(tries=wt.NONE_ASKS)
    assert not wt.is_done(silent, "ask", START + wt.NONE_AFTER - 1) and wt.is_done(silent, "ask", START + wt.NONE_AFTER)
    assert wt.is_done(room(ms=[30] * 4, missed=1), "ask", START) and not wt.is_done(room([9, 9]), "wait", START + 999)


def test_one_press_is_one_reading():
    r = room()
    for at, lqi in ((0, 50), (0.4, 52), (5, 60)):
        wt.add_reading(r, lqi, START + at)
    assert r["lqi"] == [52, 60]


def test_rooms_are_ranked_and_a_second_visit_replaces_the_first():
    def res(name, lqi, verdict="good"):
        return {**wt.unheard(wt.new_room(name, START), None), "lqi": lqi, "verdict": verdict}

    rooms = [res("Hall", 40), res("Attic", None, "none"), res("Bath", 200, "weak"), res("Den", 120), res("Loft", None)]
    assert [r["room"] for r in wt.ranked(rooms)] == ["Den", "Hall", "Loft", "Bath", "Attic"]
    again = wt.put(rooms, res("hall", 90))
    assert len(again) == 5 and again[-1]["lqi"] == 90


def test_locks_covers_alarms_and_safety_devices_are_fixed():
    assert all(wt.fixed(EXPOSES[i]) for i in (LOCK, SMOKE, BLIND))
    assert wt.fixed([{"type": "binary", "name": "alarm", "property": "alarm"}])
    assert wt.fixed([], "Smart siren") and wt.fixed([], None, "Water leak sensor") and wt.fixed([], "Keypad")
    child = [{"type": "lock", "features": [{"property": "child_lock"}]}, {"property": "state"}]
    assert not wt.fixed(child, "Smart plug with power monitoring", "SW-1") and not wt.fixed(None, None)


def test_room_names_are_checked():
    assert wt.room_label("  Living\n room ") == "Living room" and len(wt.room_label("x" * 500)) == wt.MAX_LABEL
    assert wt.room_label(" \n") is wt.room_label(None) is wt.room_label({"a": 1}) is None


def test_stored_walks_are_checked():
    good = {"id": "a" * 12, "ieee": PLUG, "name": "Sim", "net": "zigbee2mqtt", "mode": "ask", "from": 1, "to": 2}
    row = wt.judge(room([80], [30]), "ask", 30, ROUTER)
    assert wt.clean_walks([{**good, "rooms": [row]}])[0]["rooms"] == [row]
    bad_rows = [{**row, "verdict": "x"}, {**row, "room": ""}, {**row, "at": float("nan")}, 4]
    assert wt.clean_walks([{**good, "rooms": bad_rows}, {**good, "id": "<b>", "rooms": [row]}, None]) == []
    assert wt.clean_walks("x") == [] and wt.clean_running({"id": 4}) is None
    assert wt.clean_walks([{**good, "rooms": [{**row, "lqi": "9", "parent": "<b>"}]}])[0]["rooms"][0]["lqi"] is None
    assert len(wt.clean_walks([{**good, "rooms": [row]}] * 30)) == wt.MAX_WALKS


# ------------------------------------------------------------------ the running walk


class Now:
    """Runs a thread's work at once."""

    def __init__(self, target, args=(), **_kw):
        self.run = lambda: target(*args)

    def start(self):
        self.run()


@pytest.fixture
def home(make_tracker, monkeypatch):
    tracker = make_tracker()
    devices = []
    for ieee, name in NAMES.items():
        kind = "Router" if ieee in (PLUG, ROUTER) else "EndDevice"
        device = z2m_device(ieee, name, kind, network_address=100, endpoints={"1": {}})
        device["definition"]["description"] = "Fake device"
        if ieee in EXPOSES:
            device["definition"]["exposes"] = EXPOSES[ieee]
        devices.append(device)
    send(tracker, "bridge/devices", [coordinator(), *devices])
    send(tracker, "bridge/state", {"state": "online"})
    for ieee in NAMES:
        tracker.addresses[ieee] = {"nwk": 100, "ep": 1}
        send(tracker, f"{NAMES[ieee]}/availability", {"state": "online"})
    tracker.asked = []
    tracker.answer = {"ok": True, "ms": 30}

    def ping(ieee):
        tracker.asked.append(ieee)
        return dict(tracker.answer)

    monkeypatch.setattr(tracker, "ping", ping)
    monkeypatch.setattr(tracker_walk, "threading", SimpleNamespace(Thread=Now))
    return tracker


def start(tracker, ieee: str = PLUG) -> str:
    out = tracker.start_walk(ieee)
    assert out["ok"], out
    return out["id"]


def look(tracker, clock, walk: str, times: int = 1, every: float = 4) -> dict:
    out = {}
    for _ in range(times):
        clock.advance(seconds=every)
        out = tracker.walk_look(walk)
    return out


def test_only_devices_that_can_be_carried_are_offered(home):
    found = {d["ieee"]: d["mode"] for d in home.walk_view()["devices"]}
    assert found == {PLUG: "ask", ROUTER: "ask", BUTTON: "wait"}
    for ieee in (LOCK, SMOKE, BLIND, COORD, "0xf00dcafe0000ffff", ""):
        assert not home.start_walk(ieee)["ok"]
    # Not known yet what it is: it could be a lock.
    home.exposed.pop(PLUG)
    assert not home.start_walk(PLUG)["ok"]


def test_a_walk_from_start_to_table(home, clock):
    walk = start(home)
    assert not home.start_walk(ROUTER)["ok"]
    look(home, clock, walk, 5)
    assert home.asked == []  # no room yet
    assert home.walk_room(walk, "Kitchen")["ok"]
    out = look(home, clock, walk)
    assert home.asked == [PLUG] and out["running"]["room"]["n"] == 1
    send(home, "Sim Plug", {"linkquality": 120, "state": "ON"})
    look(home, clock, walk, 4)
    done = look(home, clock, walk, 10)["running"]
    assert len(home.asked) == 5 and done["room"] is None  # no more questions once the room is done
    assert done["rooms"][0]["verdict"] == "good" and done["rooms"][0]["lqi"] == 120
    home.answer = {"ok": False, "timeout": True}
    home.walk_room(walk, "Attic")
    look(home, clock, walk, 25)
    assert home.walk_view()["running"]["rooms"][1]["verdict"] == "none"
    assert home.stop_walk(walk) == {"ok": True, "kept": True}
    view = home.walk_view()
    assert view["running"] is None and [r["room"] for r in view["walks"][0]["rooms"]] == ["Kitchen", "Attic"]
    asked = len(home.asked)
    assert not home.walk_look(walk)["ok"] and not home.walk_room(walk, "Hall")["ok"] and len(home.asked) == asked


def test_questions_keep_their_distance(home, clock):
    walk = start(home)
    home.walk_room(walk, "Kitchen")
    clock.advance(seconds=5)
    for _ in range(20):
        home.walk_look(walk)
    assert len(home.asked) == 1


def test_a_sleeping_device_is_never_asked(home, clock):
    walk = start(home, BUTTON)
    home.walk_room(walk, "Kitchen")
    assert look(home, clock, walk, 20)["running"]["room"]["n"] == 0
    for _ in range(3):
        send(home, "Sim Button", {"linkquality": 25, "action": "single"})
        send(home, "Sim Button", {"linkquality": 25, "action": ""})
        look(home, clock, walk)
    result = home.walk_view()["running"]["rooms"][0]
    assert home.asked == [] and result["readings"] == 3 and (result["verdict"], result["why"]) == ("weak", "signal")
    home.walk_room(walk, "Attic")
    assert home.walk_unheard(walk)["ok"] and not home.walk_unheard(walk)["ok"]
    assert home.walk_view()["running"]["rooms"][1]["verdict"] == "none"


def test_only_readings_from_after_the_tap_count(home, clock, monkeypatch):
    walk = start(home)
    send(home, "Sim Plug", {"linkquality": 200})
    waiting = []
    later = SimpleNamespace(Thread=lambda target, args, **_kw: waiting.append((target, args)) or Now(lambda: None))
    monkeypatch.setattr(tracker_walk, "threading", later)
    home.walk_room(walk, "Kitchen")
    look(home, clock, walk)
    assert len(waiting) == 1
    # The user moves on while a question is out: its answer and its message belong to the kitchen.
    home.walk_room(walk, "Hall")
    send(home, "Sim Plug", {"linkquality": 201})
    target, args = waiting.pop()
    target(*args)
    send(home, "Sim Plug", {"linkquality": 202})
    here = home.data["walk_test"]["room"]
    assert here["room"] == "Hall" and here["lqi"] == [] and here["ms"] == []
    clock.advance(seconds=2)
    # A retained message and a cached state are no news either.
    home.handle_message("zigbee2mqtt", "zigbee2mqtt/Sim Plug", b'{"linkquality": 203}', retained=True)
    assert here["lqi"] == []
    send(home, "Sim Plug", {"linkquality": 90})
    assert here["lqi"] == [90]


def test_nobody_looking_stops_the_questions_and_pauses_the_room(home, clock):
    walk = start(home)
    home.walk_room(walk, "Kitchen")
    look(home, clock, walk, 2)
    clock.advance(minutes=5)
    home.check_walk(clock.now)
    assert len(home.asked) == 2
    send(home, "Sim Plug", {"linkquality": 90})
    assert home.data["walk_test"]["room"]["lqi"] == []
    out = home.walk_look(walk)["running"]
    assert out["room"]["paused"] and len(home.asked) == 2 and not out["rooms"]
    assert home.walk_room(walk, "Kitchen")["ok"]
    assert not look(home, clock, walk)["running"]["room"]["paused"] and len(home.asked) == 3


def test_a_walk_ends_by_itself(home, clock):
    walk = start(home)
    home.walk_room(walk, "Kitchen")
    look(home, clock, walk, 5)
    clock.advance(seconds=wt.IDLE + 60)
    home.check_walk(clock.now)
    assert home.walk_view()["running"] is None and home.walk_view()["walks"][0]["to"] < clock.now - 1000
    walk = start(home)
    look(home, clock, walk, wt.LIMIT // 40 + 1, every=40)
    assert home.walk_view()["running"] is None and len(home.walk_view()["walks"]) == 1  # nothing measured, not kept


def test_only_so_many_walks_are_kept_and_one_can_be_deleted(home, clock):
    for _ in range(wt.MAX_WALKS + 2):
        walk = start(home)
        home.walk_room(walk, "Kitchen")
        look(home, clock, walk, 5)
        home.stop_walk(walk)
    assert len(home.walk_view()["walks"]) == wt.MAX_WALKS
    assert home.delete_walk(walk)["ok"] and not home.delete_walk(walk)["ok"]
    assert len(home.walk_view()["walks"]) == wt.MAX_WALKS - 1
    walk = start(home)
    home.walk_room(walk, "Kitchen")
    look(home, clock, walk, 5)
    assert home.stop_walk(walk, keep=False)["kept"] is False and len(home.walk_view()["walks"]) == wt.MAX_WALKS - 1


def test_dropping_off_is_quiet_and_only_for_a_while(home, clock):
    record = home.data["devices"][PLUG]
    record["muted"] = {"chatty": None}
    walk = start(home)
    assert {"offline", "silent", "late", "chatty"} <= set(active_mutes(record, clock.now))
    assert "offline" not in active_mutes(home.data["devices"][ROUTER], clock.now)
    before = len(events_of(home))
    send(home, "Sim Plug/availability", {"state": "offline"})
    send(home, "Sim Plug/availability", {"state": "online"})
    send(home, "Sim Plug/availability", {"state": "offline"})
    assert not record.get("outages") and len(events_of(home)) == before
    home.stop_walk(walk)
    assert "offline" in active_mutes(record, clock.now) and record["muted"] == {"chatty": None}
    # Left unplugged: the alert comes back by itself.
    clock.advance(seconds=wt.HOLD_AFTER + 1)
    assert active_mutes(record, clock.now) == ["chatty"]
    clock.advance(hours=1)
    assert PLUG in {i["ieee"] for i in home.evaluate_health()[0] if i["kind"] == "offline"}


def test_a_critical_device_keeps_its_alerts(home, clock):
    record = home.data["devices"][PLUG]
    record["critical"] = True
    start(home)
    assert active_mutes(record, clock.now) == [] and home.walk_view()["running"]["critical"]
    send(home, "Sim Plug/availability", {"state": "offline"})
    assert len(record["outages"]) == 1


def test_other_rooms_stay_out_of_the_devices_own_history(home, clock):
    send(home, "Sim Plug", {"linkquality": 150})
    walk = start(home)
    clock.advance(seconds=5)
    send(home, "Sim Plug", {"linkquality": 5})
    assert home.metrics.summary(PLUG, clock.now)["lqi_24h"] == 150 and home.data["devices"][PLUG]["lqi"] == 5
    home.stop_walk(walk)
    clock.advance(seconds=wt.HOLD_AFTER + 1)
    send(home, "Sim Plug", {"linkquality": 50})
    assert home.metrics.summary(PLUG, clock.now)["lqi_24h"] == 100


def test_it_goes_on_after_a_restart_and_a_restore(home, clock, make_tracker):
    backup = json.loads(home.backup())
    backup["history"]["devices"][ROUTER]["walk_until"] = "2099-01-01T00:00:00+00:00"
    walk = start(home)
    home.walk_room(walk, "Kitchen")
    look(home, clock, walk, 5)
    home.walk_room(walk, "Hall")
    home.save(force=True)
    again = make_tracker()
    again.load()
    view = again.walk_view()["running"]
    assert view["id"] == walk and view["room"]["paused"] and view["rooms"][0]["room"] == "Kitchen"
    assert "offline" in active_mutes(again.data["devices"][PLUG], clock.now)
    assert home.restore(backup)["ok"] and home.data["walk_test"]["id"] == walk
    assert "walk_until" not in home.data["devices"][ROUTER]


def test_a_refused_question_is_said_and_not_judged(home, clock):
    home.answer = {"ok": False, "error": "MQTT is not connected"}
    walk = start(home)
    home.walk_room(walk, "Kitchen")
    here = look(home, clock, walk, 30)["running"]["room"]
    assert here["error"] == "MQTT is not connected" and here["n"] == 0 and here["tries"] == 0


def test_routes(home, clock, monkeypatch):
    import main  # noqa: F401 - the routes read the state main builds, so main loads first
    import routes_network as routes
    import web_server

    monkeypatch.setattr(routes, "tracker", home)
    monkeypatch.setitem(web_server.Handler._get.__globals__, "tracker", home)
    handler, answers = object.__new__(web_server.Handler), []
    handler.path, handler._allowed, handler._demo_view = "/api/walk", lambda: True, lambda: None
    handler._json = lambda status, payload: answers.append((status, json.dumps(payload, allow_nan=False)))
    handler._get()
    assert answers[0][0] == 200
    assert routes._post_walk_start({}, LOCK)[0] == 409 and routes._post_walk_look({}, "")[0] == 409
    status, made = routes._post_walk_start({}, PLUG)
    walk = {"id": made["id"]}
    assert status == 200 and routes._post_walk_room({**walk, "room": ["x"]}, "")[0] == 409
    assert routes._post_walk_room({**walk, "room": "Hall"}, "")[0] == 200
    assert routes._post_walk_unheard(walk, "")[0] == 409  # this one can be asked
    assert routes._post_walk_look(walk, "")[1]["running"]["room"]["room"] == "Hall"
    look(home, clock, made["id"], 5)
    assert routes._post_walk_stop(walk, "")[1]["kept"] and routes._post_walk_stop(walk, "")[0] == 409
    assert routes._post_walk_delete({"id": {}}, "")[0] == 404 and routes._post_walk_delete(walk, "")[0] == 200


# ------------------------------------------------------------------ the page

STUB = r"""
const [EN, VIEWS] = JSON.parse(require('fs').readFileSync(process.argv[2], 'utf-8'));
const missing = new Set();
const t = (key, vars = {}) => { let s = EN[key]; if (s === undefined) { missing.add(key); return key; }
  if (typeof s === "object") s = vars.n === 1 ? s.one : s.other;
  return s.replace(/\{(\w+)\}/g, (m, k) => { if (vars[k] === undefined || vars[k] === null) missing.add(`${key} {${k}}`); return String(vars[k]); }); };
const esc = (s) => String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/"/g, "&quot;");
const th = (key, vars) => t(key, vars), ic = () => "<i></i>", span = (s) => `${s} s`, fmtDate = (x) => `date ${x}`;
const nameOf = (d) => (d ? "<b>Sim" : ""), emptyState = (a, b, c) => b + c, load = () => {}, loadAreas = async () => {};
const device = { ieee: "x", type: "Router", area: "<b>Sim Area" };
const state = { byIeee: { get: () => device }, areas: [{ name: "<b>Sim Hall" }], data: { devices: [device] } }, actions = {};
const window = {}, CSS = { escape: (x) => x }, navigator = {}, document = { addEventListener() {}, activeElement: null };
const els = {}, $ = (id) => (els[id] ||= { innerHTML: "", textContent: "", className: "", addEventListener() {}, contains: () => false, querySelector: () => ({ focus() {} }) });
"""
RUN = r"""
const out = VIEWS.map(([data, extra]) => { for (const k of Object.keys(els)) if (k !== "#walkDlg") delete els[k];
  state.walk = { data, find: "", pick: null, show: null, with: "", ...extra }; renderWalk();
  const html = Object.values(els).map((e) => e.innerHTML).join("\n"), said = Object.values(els).map((e) => e.textContent).join("\n");
  if (html.includes("<b>Sim") || /undefined|\[object|NaN|null/.test(html + said)) throw new Error(html + said);
  return html + said; });
const a = { rooms: [["A", "good", 90], ["B", "none", null], ["C", "good", 90], ["D", "weak", 20]] }, b = { rooms: [["a", "good", 95], ["B", "good", 50], ["C", "good", 60], ["E", "good", 1]] };
for (const w of [a, b]) w.rooms = w.rooms.map(([room, verdict, lqi]) => ({ room, verdict, lqi }));
console.log(JSON.stringify({ out, missing: [...missing], compare: walkCompare(a, b).map((x) => [x.room, x.change]), rooms: walkRooms(["b", "A"], ["B", null, "c"]) }));
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_every_state_draws_with_all_its_texts(home, clock, tmp_path):
    idle = home.walk_view()
    views = [[None, {}], [idle, {}], [idle, {"pick": PLUG}], [idle, {"pick": BUTTON}], [idle, {"pick": LOCK}]]
    views.append([{**idle, "devices": []}, {}])
    walk = start(home)
    run = home.walk_view()
    views.append([run, {}])
    home.walk_room(walk, "<b>Sim Kitchen")
    look(home, clock, walk)
    send(home, "Sim Plug", {"linkquality": 120})
    mid = json.loads(json.dumps(home.walk_view()))
    views += [[mid, {}], [mid, {"lost": True}]]
    for change in (
        {"paused": True},
        {"error": "<b>Sim error"},
        {"n": 0},
        {"n": 0, "tries": 2},
    ):
        live = mid["running"]
        views.append([{**mid, "running": {**live, "room": {**live["room"], **change}}}, {}])
        views.append([{**mid, "running": {**live, "mode": "wait", "battery": change.get("n") == 0, "room": {**live["room"], **change}}}, {}])  # fmt: skip
    views.append([{**mid, "running": {**mid["running"], "critical": True, "no_signal": True, "parent": ROUTER, "live": {"lqi": 3, "age": 90}}}, {}])  # fmt: skip
    look(home, clock, walk, 5)
    row = home.data["walk_test"]["rooms"][0]
    results = [{**row, "why": why, "verdict": verdict, "room": why, "parent": parent} for verdict, why, parent in (("good", "ok", PLUG), ("good", "answers", ROUTER), ("weak", "signal", PLUG), ("weak", "missed", None), ("none", "none", None))]  # fmt: skip
    results[-1].update(lqi=None, ms=None, asked=0)
    done = home.walk_view()
    for n in range(1, 6):
        views.append([{**done, "running": {**done["running"], "rooms": results[:n]}}, {}])
    home.stop_walk(walk)
    kept = home.walk_view()
    first = {**kept["walks"][0], "rooms": results}
    second = {**first, "id": "b" * 12, "from": first["from"] + 900, "ieee": BUTTON, "rooms": results[1:4]}
    both = {**kept, "walks": [second, first]}
    views += [[both, {}], [both, {"show": first["id"]}], [both, {"show": first["id"], "with": second["id"]}]]
    page, data = tmp_path / "page.js", tmp_path / "data.json"
    page.write_text(STUB + SCRIPT.replace('"use strict";', "") + RUN, encoding="utf-8")
    data.write_text(json.dumps([ENGLISH, views]), encoding="utf-8")
    run = subprocess.run(["node", str(page), str(data)], capture_output=True, text=True, timeout=60, check=False)
    assert run.returncode == 0, run.stderr[-2000:]
    got = json.loads(run.stdout)
    assert got["missing"] == []
    assert got["compare"] == [["a", "same"], ["B", "better"], ["C", "worse"], ["E", "new"], ["D", "gone"]]
    assert got["rooms"] == ["A", "b", "c"]
    assert 'data-act="walk-start"' in got["out"][2] and ENGLISH["walk.not_this"] in got["out"][4]
    assert ENGLISH["walk.other_device"] in got["out"][-1]


def test_no_text_is_left_over_and_the_icons_exist():
    used = SCRIPT + CORE + (WWW / "js/device.js").read_text(encoding="utf-8")
    for key in (k for k in ENGLISH if k.startswith("walk.")):
        stem = re.escape(key.rsplit(".", 1)[0]) + r"\.\$\{"
        assert f'"{key}"' in used or re.search(stem, used), key
    icons = set(re.findall(r'(?:ic|wkAlert|emptyState)\("([a-z-]+)"', SCRIPT))
    icons |= {
        "check-circle",
        "alert",
        "alert-circle",
        "power-plug",
        "gesture-tap-button",
        "information-outline",
        "signal",
    }
    assert all(f'"{icon}":' in CORE for icon in icons)


def test_the_device_page_shows_the_note_and_the_page_stops_when_closed():
    source = (WWW / "js/device.js").read_text(encoding="utf-8")
    assert "${walkNote(d)}" in source[source.index("const pageHtml =") :]
    assert 'addEventListener("close", () => { clearTimeout(state.walk?.timer); state.walk = null;' in SCRIPT
