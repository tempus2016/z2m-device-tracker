"""What is plugged into a metering plug: its own normal power, and when it is clearly away from it."""

from __future__ import annotations

import json
import random
import shutil
import subprocess
from pathlib import Path

import appliance_power as ap
import health
import pytest
import settings_file
import sources
from conftest import START, send, z2m_device

MIN = 60
HOUR = 3600
DAY = 86400
PLUG = "0xf00dcafe00000d01"
SPARE = "0xf00dcafe00000d02"
T0 = START // DAY * DAY


class Sim:
    """An entry fed by an invented appliance, one message every `step` seconds."""

    def __init__(self, kind: str, step: int = 120, seed: int = 1):
        self.entry = ap.start({"kind": kind, "label": ""}, T0)
        self.now, self.step, self.dice = float(T0), step, random.Random(seed)

    def feed(self, watts: float, seconds: float, on: bool | None = True, noise: float = 0.03) -> Sim:
        end = self.now + seconds
        while self.now < end:
            self.now += self.step
            ap.observe(self.entry, watts * (1 + self.dice.uniform(-noise, noise)), on, self.now)
        return self

    def cycles(self, days: float, watts: float = 80, run: int = 20 * MIN, rest: int = 40 * MIN) -> Sim:
        end = self.now + days * DAY
        while self.now < end:
            self.feed(watts, run * self.dice.uniform(0.8, 1.2)).feed(2, rest * self.dice.uniform(0.8, 1.2))
        return self

    def washes(self, count: int, watts: float = 1000) -> Sim:
        for _ in range(count):
            self.feed(watts * self.dice.uniform(0.8, 1.2), 30 * MIN).feed(3, 10 * MIN).feed(150, 40 * MIN)
            self.feed(0.5, 20 * HOUR)
        return self

    def look(self, **kw) -> dict:
        return ap.assess(self.entry, self.now, **kw)


# ------------------------------------------------------------------ pure


def test_a_fridge_teaches_its_normal_and_stays_ok():
    sim = Sim("fridge").cycles(3)
    found = sim.look()
    assert found["state"] == "learning" and 2 <= found["have"] <= 4 and found["need"] == 7
    for _ in range(25):
        assert sim.cycles(1).look()["state"] in ("learning", "ok")
    found = sim.look()
    assert found["state"] == "ok"
    assert found["running_w"] == pytest.approx(80, rel=0.05) and found["idle_w"] == pytest.approx(2, abs=0.5)
    assert found["share"] == pytest.approx(33, abs=4) and found["cycle"] == pytest.approx(HOUR, rel=0.1)
    assert len(sim.entry["blocks"]) <= ap.KEEP_DAYS * 4
    assert len(json.dumps(sim.entry, separators=(",", ":"))) < 7000


def test_a_fridge_that_never_stops():
    sim = Sim("fridge").cycles(10)
    assert sim.feed(80, 23 * HOUR).look()["state"] == "ok"  # a big shop on a hot day
    found = sim.feed(80, 2 * HOUR).look()
    assert found["state"] == "nonstop" and found["seconds"] >= DAY and found["usual"] < HOUR
    assert sim.feed(80, 5 * DAY).look()["state"] == "nonstop"
    # The very same number for hours is the meter, not the motor.
    assert sim.look(flat_since=sim.now - 7 * HOUR)["state"] == "frozen"
    assert sim.cycles(0.2).look()["state"] != "nonstop"


def test_a_fridge_that_has_always_run_is_not_flagged_for_it():
    sim = Sim("fridge")
    assert sim.feed(30, 12 * DAY).look()["state"] == "ok"
    # But it is when it stops.
    assert sim.feed(0, 7 * HOUR, noise=0).look()["state"] == "stopped"


def test_stopped_needs_a_far_longer_pause_than_usual():
    sim = Sim("fridge").cycles(10)
    assert sim.feed(0, 5 * HOUR).look()["state"] == "ok"
    found = sim.feed(0, 2 * HOUR).look()
    assert found["state"] == "stopped" and found["seconds"] >= 6 * HOUR
    assert sim.feed(0, 5 * DAY).look()["state"] == "stopped"
    # A pump that pauses for 10 hours every night isn't stopped after 11.
    pump = Sim("pump")
    for _ in range(10):
        pump.feed(40, 14 * HOUR).feed(0, 10 * HOUR)
    pump.feed(40, 14 * HOUR)
    assert pump.feed(0, 11 * HOUR).look()["state"] == "ok"
    assert pump.feed(0, 21 * HOUR).look()["state"] == "stopped"


def test_draws_more_for_two_days():
    sim = Sim("fridge").cycles(10)
    assert sim.cycles(1.0, run=45 * MIN, rest=15 * MIN).look()["state"] == "ok"
    found = sim.cycles(1.3, run=45 * MIN, rest=15 * MIN).look()
    assert found["state"] == "high" and found["value"] > found["normal"] * 1.5
    assert found["normal"] == pytest.approx(28, abs=3)
    assert sim.cycles(3, run=45 * MIN, rest=15 * MIN).look()["state"] == "high"
    # Weeks later that is what it does.
    assert sim.cycles(21, run=45 * MIN, rest=15 * MIN).look()["state"] == "ok"


def test_a_day_that_differs_is_nothing_for_an_unsteady_appliance():
    sim = Sim("always_on")
    for n in range(14):
        sim.feed(20 if n % 2 else 60, DAY)
    assert sim.feed(70, 2.2 * DAY).look()["state"] == "ok"
    steady = Sim("always_on").feed(20, 10 * DAY)
    assert steady.look()["mean_w"] == pytest.approx(20, abs=0.5)
    assert steady.feed(35, 2.3 * DAY).look()["state"] == "high"


def test_always_on_that_goes_quiet():
    sim = Sim("always_on").feed(9, 10 * DAY)
    assert sim.feed(0, HOUR).look()["state"] == "ok"
    found = sim.feed(0, 1.5 * HOUR).look()
    assert found["state"] == "stopped" and found["usual"] == 0


def test_a_heater_is_only_judged_on_its_power_while_on():
    sim = Sim("heater")
    for hours in (1, 2, 5, 3, 1, 2, 8, 12, 10):
        sim.feed(1000, hours * HOUR).feed(0, (24 - hours) * HOUR)
    assert sim.look()["state"] == "ok"
    assert sim.feed(0, 5 * DAY).look()["state"] == "ok"
    for _ in range(3):
        sim.feed(2000, 5 * HOUR).feed(0, 19 * HOUR)
    found = sim.look()
    assert found["state"] == "high" and found["value"] == pytest.approx(2000, rel=0.05)


def test_washes_are_counted_as_whole_runs():
    sim = Sim("washing_machine").washes(5)
    found = sim.look()
    # The 10 minute soak doesn't split a wash; the first one began when the plug was first heard.
    assert found["state"] == "learning" and found["have"] == 4 and found["need"] == 8
    assert found["run_s"] == pytest.approx(80 * MIN, abs=5 * MIN)
    assert found["run_kwh"] == pytest.approx(0.6, abs=0.1)
    assert sim.washes(8).look()["state"] == "ok"
    assert sim.washes(2, 2500).look()["state"] == "ok"
    found = sim.washes(1, 2500).look()
    assert found["state"] == "high" and found["value"] > found["normal"] * 1.5
    # A holiday isn't a fault.
    assert Sim("dryer").washes(10).feed(0.5, 14 * DAY).look()["state"] == "ok"


def test_a_machine_that_does_not_finish():
    sim = Sim("dishwasher").washes(10)
    assert sim.feed(60, 5 * HOUR).look()["state"] == "ok"
    assert sim.feed(60, 2 * HOUR).look()["state"] == "nonstop"


def test_switched_off_is_never_judged_and_not_counted():
    sim = Sim("freezer").cycles(9)
    heard = sum(b[1] for b in sim.entry["blocks"])
    found = sim.feed(0, 3 * DAY, on=False).look()
    assert found["state"] == "off" and "seconds" not in found
    assert sum(b[1] for b in sim.entry["blocks"]) - heard < 300
    # Back on: the pause starts now, not when it was switched off.
    assert sim.feed(0, HOUR).look()["state"] == "ok"
    # Off right after the wash: the wash still counts.
    washer = Sim("washing_machine").washes(3).feed(900, HOUR).feed(1, 6 * MIN)
    before = len(washer.entry["runs"])
    washer.feed(0, 10 * MIN, on=False)
    assert len(washer.entry["runs"]) == before + 1


def test_silence_is_unknown_time():
    sim = Sim("fridge").cycles(9)
    assert ap.assess(sim.entry, sim.now + 3 * HOUR)["state"] == "silent"
    sim.now += 2 * DAY
    assert sim.feed(0, HOUR).look()["state"] == "ok"
    # The clock set back doesn't count either.
    ap.observe(sim.entry, 80, True, sim.now - DAY)
    assert sim.entry["seen_from"] is False


def test_a_plug_that_sends_every_second_learns_the_same_for_the_same_size():
    slow, fast = Sim("fridge", 60).cycles(2), Sim("fridge", 1).cycles(2)
    a, b = slow.look(), fast.look()
    assert a["share"] == pytest.approx(b["share"], abs=3) and a["running_w"] == pytest.approx(b["running_w"], rel=0.02)
    assert len(json.dumps(fast.entry)) < len(json.dumps(slow.entry)) + 200


@pytest.mark.parametrize("value", [None, "80", True, float("nan"), float("inf"), 1e9])
def test_a_value_that_is_no_power_is_left_out(value):
    sim = Sim("fridge").feed(80, HOUR)
    before = json.dumps(sim.entry)
    ap.observe(sim.entry, value, True, sim.now + 60)
    assert json.dumps(sim.entry) == before


def test_marks_are_checked_and_damaged_ones_cleaned():
    assert ap.check("", "x") == (None, None)
    assert ap.check("fridge", "  Garage \n fridge ") == ({"kind": "fridge", "label": "Garage fridge"}, None)
    for kind, label in (("oven", ""), (["fridge"], ""), ("fridge", 5), ("fridge", "x" * 41)):
        assert ap.check(kind, label)[1]
    assert ap.clean(None) == ap.clean([1]) == ap.clean({"_left": 5, "_factor": {"kind": "fridge"}}) == {}
    sim = Sim("fridge").cycles(9)
    saved = json.loads(json.dumps({"_left": sim.entry}))
    assert ap.clean(saved)["_left"] == sim.entry
    saved["_left"].update(blocks=[[1], "x", None], runs="x", side="yes", at=[], w=None)
    assert ap.assess(ap.clean(saved)["_left"], sim.now)["state"] == "silent"


# ------------------------------------------------------------------ in the tracker


def _plug(ieee: str, name: str, *keys: str) -> dict:
    device = z2m_device(ieee, name, "Router")
    device["definition"]["exposes"] = [{"property": k} for k in ("state", "state_left", "state_right", *keys)]
    return device


def _home(make_tracker, *keys: str, options=None):
    tracker = make_tracker(options=options or {})
    send(tracker, "bridge/state", "online")
    keys = keys or ("power",)
    send(tracker, "bridge/devices", [_plug(PLUG, "Sim Plug", *keys), _plug(SPARE, "Sim Spare", *keys)])
    return tracker


def _known(tracker, clock, kind: str = "fridge", outlet: str = "", **state) -> Sim:
    """The outlet with ten days of a normal fridge behind it, ending now."""
    sim = Sim(kind)
    sim.now = clock.now - 10 * DAY
    sim.cycles(10)
    shift = sim.now - clock.now
    assert abs(shift) < 2 * HOUR
    clock.advance(seconds=max(0, shift))
    tracker.data["devices"][PLUG]["appliance"][outlet].update(sim.entry)
    return sim


def flagged(tracker) -> list[dict]:
    tracker.evaluate_health()
    return [i for i in tracker.issues if i["kind"] == "appliance_power"]


def page(tracker, ieee: str = PLUG) -> dict:
    return next(d for d in json.loads(tracker.snapshot_json())["devices"] if d["ieee"] == ieee)


def _run(tracker, clock, hours: float, payload: dict) -> None:
    for _ in range(int(hours * 4)):
        clock.advance(minutes=15)
        send(tracker, "Sim Plug", payload)


def test_nothing_is_learned_until_the_user_says_what_it_is(make_tracker, clock):
    tracker = _home(make_tracker)
    assert "appliance" not in page(tracker)
    send(tracker, "Sim Plug", {"state": "ON", "power": 80})
    assert page(tracker)["appliance"] == [{"outlet": ""}]
    assert "appliance" not in tracker.data["devices"][PLUG]
    assert tracker.set_appliance(PLUG, "", "fridge", "Garage fridge") == {"ok": True}
    send(tracker, "Sim Plug", {"state": "ON", "power": 80})
    (row,) = page(tracker)["appliance"]
    assert row["state"] == "learning" and row["label"] == "Garage fridge" and row["now_w"] == 80
    assert "blocks" not in row and "runs" not in row
    assert not tracker.set_appliance(PLUG, "_left", "fridge")["ok"]
    assert not tracker.set_appliance(PLUG, ["x"], "fridge")["ok"]


def test_stopped_is_a_warning_and_off_is_not(make_tracker, clock):
    tracker = _home(make_tracker)
    send(tracker, "Sim Plug", {"state": "ON", "power": 80})
    tracker.set_appliance(PLUG, "", "fridge", "Garage fridge")
    _known(tracker, clock)
    tracker.set_appliance(PLUG, "", "fridge", "Garage fridge")
    assert flagged(tracker) == []
    _run(tracker, clock, 8, {"state": "ON", "power": 0})
    (issue,) = flagged(tracker)
    assert issue["key"] == f"appliance_power:{PLUG}:main:stopped" and issue["severity"] == "warning"
    assert issue["title"] == "Garage fridge has stopped" and issue["msg"] == "appliance_stopped"
    assert "7 h" in issue["detail"] or "8 h" in issue["detail"]
    send(tracker, "Sim Plug", {"state": "OFF", "power": 0})
    assert flagged(tracker) == [] and page(tracker)["appliance"][0]["state"] == "off"


def test_each_socket_of_a_double_plug_is_its_own(make_tracker, clock):
    tracker = _home(make_tracker, "power_left", "power_right")
    both = {"state_left": "ON", "state_right": "OFF", "power_left": 80, "power_right": 0}
    send(tracker, "Sim Plug", both)
    assert [a["outlet"] for a in page(tracker)["appliance"]] == ["_left", "_right"]
    for outlet in ("_left", "_right"):
        tracker.set_appliance(PLUG, outlet, "fridge")
        _known(tracker, clock, outlet=outlet)
    _run(tracker, clock, 8, {**both, "power_left": 0})
    assert [i["key"] for i in flagged(tracker)] == [f"appliance_power:{PLUG}:left:stopped"]
    assert [a["state"] for a in page(tracker)["appliance"]] == ["stopped", "off"]


def test_a_stuck_meter_is_one_problem_not_two(make_tracker, clock):
    tracker = _home(make_tracker)
    send(tracker, "Sim Plug", {"state": "ON", "power": 80})
    tracker.set_appliance(PLUG, "", "fridge")
    _known(tracker, clock)
    watch = tracker.data["devices"][PLUG]["stuck_watch"]["power"]
    watch.update(changes=50, first=clock.now - 9 * DAY, loaded=20, nonzero=True)
    seen = set()
    for _ in range(12):
        _run(tracker, clock, 12, {"state": "ON", "power": 0})
        tracker.evaluate_health()
        kinds = {i["kind"] for i in tracker.issues} & {"appliance_power", "stuck_measurement"}
        assert len(kinds) == 1
        seen |= kinds
    assert seen == {"appliance_power", "stuck_measurement"}
    assert page(tracker)["appliance"][0]["state"] == "stuck"


def test_another_kind_starts_over_another_name_does_not(make_tracker, clock):
    tracker = _home(make_tracker)
    send(tracker, "Sim Plug", {"state": "ON", "power": 80})
    tracker.set_appliance(PLUG, "", "fridge")
    _known(tracker, clock)
    blocks = lambda: len(tracker.data["devices"][PLUG]["appliance"][""]["blocks"])  # noqa: E731
    assert blocks() > 30
    tracker.set_appliance(PLUG, "", "fridge", "Cellar")
    assert blocks() > 30
    tracker.set_appliance(PLUG, "", "freezer", "Cellar")
    assert blocks() == 0
    _known(tracker, clock)
    tracker.set_appliance(PLUG, "", "fridge", "Cellar", relearn=True)
    assert blocks() == 0
    tracker.set_appliance(PLUG, "", "")
    assert "appliance" not in tracker.data["devices"][PLUG]


def test_a_stored_plug_is_not_checked(make_tracker, clock):
    tracker = _home(make_tracker)
    send(tracker, "Sim Plug", {"state": "ON", "power": 80})
    tracker.set_appliance(PLUG, "", "fridge")
    _known(tracker, clock)
    tracker.set_stored([PLUG], True)
    _run(tracker, clock, 9, {"state": "ON", "power": 0})
    assert flagged(tracker) == [] and page(tracker)["appliance"][0]["state"] == "resting"
    tracker.set_stored([PLUG], False)
    send(tracker, "Sim Plug", {"state": "ON", "power": 0})
    assert flagged(tracker) == []


def test_saved_exported_and_handed_to_a_replacement(make_tracker, clock):
    tracker = _home(make_tracker)
    send(tracker, "Sim Plug", {"state": "ON", "power": 80})
    tracker.set_appliance(PLUG, "", "fridge")
    _known(tracker, clock)
    tracker.set_appliance(PLUG, "", "fridge", "Cellar")
    learned = tracker.data["devices"][PLUG]["appliance"][""]["blocks"]
    tracker.save(force=True)
    again = make_tracker()
    again.load()
    assert again.data["devices"][PLUG]["appliance"][""]["blocks"] == learned
    entry = tracker.settings_export()["devices"][PLUG]
    assert entry["appliance"] == {"": {"kind": "fridge", "label": "Cellar"}}
    clean, errors = settings_file._clean_device(entry)
    assert not errors and clean["details"]["appliance"] == entry["appliance"]
    assert settings_file._clean_device({"appliance": {"": {"kind": "oven"}}})[1]
    assert settings_file._clean_device({"appliance": 5})[1]
    record = tracker.data["devices"][PLUG]
    tracker._put_appliance_marks(record, {"": {"kind": "fridge", "label": "Shed"}})
    assert record["appliance"][""]["label"] == "Shed" and record["appliance"][""]["blocks"] == learned
    assert "appliance" in tracker.carry_over(PLUG, SPARE, True, True)
    assert tracker.data["devices"][SPARE]["appliance"][""]["blocks"] == learned
    assert "appliance" not in tracker.data["devices"][PLUG]


def test_route(make_tracker, clock, monkeypatch):
    import demo
    import main  # noqa: F401 - first: the route modules import from it
    import routes_devices

    tracker = _home(make_tracker)
    send(tracker, "Sim Plug", {"state": "ON", "power": 80})
    monkeypatch.setattr(routes_devices, "tracker", tracker)
    post = routes_devices._post_appliance
    assert post({"kind": "pump", "label": "Sump"}, PLUG)[0] == 200
    assert page(tracker)["appliance"][0]["kind"] == "pump"
    assert post({"kind": "oven"}, PLUG)[0] == 400
    assert post({"kind": "pump", "outlet": "_left"}, PLUG)[0] == 400
    assert post({"kind": "pump"}, "0xf00dcafe0000ffff")[0] == 404
    assert post({"kind": ""}, PLUG)[0] == 200 and page(tracker)["appliance"] == [{"outlet": ""}]
    assert demo.refuses_post("/api/appliance")


def test_every_state_has_its_words_and_it_does_not_notify_by_default():
    assert ("appliance_power", False) in [(c[0], c[3]) for c in health.CHECKS]
    assert "appliance_power" not in health.ALERT_KINDS
    assert {k for k, s in sources.REGISTRY.items() if "appliance_power" not in s.unused_checks} == {"z2m"}
    words = json.loads((Path(health.__file__).parent / "www/i18n/en.json").read_text(encoding="utf-8"))
    states = [*ap.PROBLEMS, "off", "silent", "waiting", "frozen", "learning", "ok", "stuck", "resting"]
    assert all(f"appliance.state.{s}" in words for s in states)
    assert all(f"appliance.kind_{k}" in words for k in ap.KINDS)
    row = {"outlet": "", "label": "", "value": 3.5, "normal": 2.0, "seconds": 90000}
    for kind, rule in ap.KINDS.items():
        for state in ap.PROBLEMS:
            for usual in (0, 4000):
                msg = health._appliance_issue({**row, "kind": kind, "way": rule.way, "state": state, "usual": usual})[3]
                assert f"issue.{msg}.title" in words and f"issue.{msg}.detail" in words


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_the_card_draws_and_says_whether_alerts_are_sent():
    www = Path(health.__file__).parent / "www/js"
    source = (www / "device.js").read_text(encoding="utf-8")
    part = source[source.index("  const coldRow = (d)") : source.index("  // How long the door of a contact sensor")]
    core = (www / "core.js").read_text(encoding="utf-8").splitlines()
    lines = "".join(line for line in core if "const ignoredKinds = " in line or "const APPLIANCES = " in line)
    sim = Sim("fridge").cycles(10)
    marked = {"outlet": "_left", **sim.look(), "label": "<b>Cellar"}
    washer = {"outlet": "_right", **Sim("washing_machine").washes(4).look()}
    double = {"ieee": PLUG, "status": "active", "muted": {}, "appliance": [marked, washer]}
    cases = [double, {**double, "muted": {"appliance_power": None}}, {**double, "appliance": [{"outlet": ""}]}]
    cases.append({**double, "appliance": [marked, {"outlet": "_right"}]})
    script = (
        "const esc=(s)=>String(s).replace(/</g,'&lt;'),t=(k)=>k,th=t,ic=()=>'',span=String,num1=String,num2=String,"
        "degBoth=String,relTime=String,listOf=(x)=>x.join();const kv=(rows)=>rows.map((r)=>esc(r)).join();"
        "const state={openApps:new Set(['" + PLUG + "_right']),data:{options:{notify_checks:[]}}};"
        f"{lines}{part}process.stdout.write(JSON.stringify({json.dumps(cases)}.map(appBody)));"
    )
    out = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True).stdout  # noqa: S603, S607
    first, muted, unset, half = json.loads(out)
    assert "cold.alerts.show" in first and 'data-kind="appliance_power"' in first and "<b>Cellar" not in first
    assert 'id="appKind_left"' in first and 'id="appKind_right"' in first and "appliance.learning_runs" in first
    # One row per outlet, folded until opened; a name comes before the outlet, and a bar shows the learning.
    assert first.count('class="app-head"') == 2 and first.index("&lt;b>Cellar") < first.index("appliance.outlet_left")
    assert 'id="appMore_left" hidden' in first and 'id="appMore_right">' in first
    assert first.count('class="app-bar"') == 1
    # An outlet with nothing set is a row of its own next to one that has.
    assert "appliance.kind_none" in half and half.count('class="app-head"') == 2 and 'id="appLabel_right"' not in half
    assert "cold.alerts.muted" in muted and "check-notify" not in muted
    assert unset == ""


def test_a_fresh_choice_is_learning_not_silent():
    entry = ap.start({"kind": "fridge", "label": ""}, 1_700_000_000)
    assert ap.assess(entry, 1_700_000_060)["state"] == "learning"
    assert ap.assess(entry, 1_700_000_000 + 3 * HOUR)["state"] == "silent"
