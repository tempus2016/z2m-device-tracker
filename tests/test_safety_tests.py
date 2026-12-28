"""Safety tests: which readings count, the running test, the log, the reminders and a restart in the middle."""

from __future__ import annotations

import json
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import pytest
import safety_tests
from conftest import coordinator, events_of, send, z2m_device
from tracker_base import MAX_TASKS

SMOKE = "0xf00dcafe00000c01"
LEAK = "0xf00dcafe00000c02"
METER = "0xf00dcafe00000c03"


def binary(prop, name=None, access=1, on=True):
    return {
        "type": "binary",
        "name": name or prop,
        "property": prop,
        "access": access,
        "value_on": on,
        "value_off": False,
    }


def device(ieee, name, *exposes):
    entry = z2m_device(ieee, name)
    entry["definition"] = {**entry["definition"], "exposes": list(exposes)}
    return entry


DEVICES = [
    coordinator(),
    device(SMOKE, "Hall smoke", binary("smoke"), binary("test")),
    device(LEAK, "Sink leak", binary("water_leak")),
    device(METER, "Gas meter", {"type": "numeric", "name": "gas", "property": "gas", "access": 1}),
]


@pytest.fixture
def home(tracker):
    send(tracker, "bridge/devices", DEVICES)
    return tracker


def say(tracker, name, **payload):
    send(tracker, name, payload)


def replayed(tracker, name, **payload):
    tracker.handle_message("zigbee2mqtt", f"zigbee2mqtt/{name}", json.dumps(payload).encode(), retained=True)


def row(tracker, ieee) -> dict:
    return next(r for r in tracker.safety_view()["devices"] if r["ieee"] == ieee)


def results(tracker, ieee) -> list[str]:
    return [e["result"] for e in row(tracker, ieee)["log"]]


# ------------------------------------------------------------------ pure logic


def test_only_on_off_alarm_readings_make_a_safety_sensor():
    found = safety_tests.signals([binary("smoke"), binary("test"), binary("contact")])
    assert {k: s["kind"] for k, s in found.items()} == {"smoke": "smoke", "test": "test"}
    assert safety_tests.signals([{"type": "numeric", "name": "gas", "property": "gas", "access": 1}]) == {}
    assert safety_tests.signals([binary("test")]) == {}
    assert list(safety_tests.signals([binary("water_leak_l1", "water_leak")])) == ["water_leak_l1"]


def test_a_test_reading_that_can_be_set_is_a_command_not_a_signal():
    assert list(safety_tests.signals([binary("smoke"), binary("test", access=3)])) == ["smoke"]


@pytest.mark.parametrize("raw", [None, "x", [None, 3], [{"type": "binary", "property": 5, "name": "smoke"}]])
def test_damaged_exposes_give_nothing(raw):
    assert safety_tests.signals(raw) == {}


def test_only_a_change_to_on_is_a_signal():
    found, known = safety_tests.signals([binary("gas", on="ON")]), {}
    assert safety_tests.observe(known, found, {"gas": "OFF"}) == []
    assert safety_tests.observe(known, found, {"battery": 90}) == []
    assert safety_tests.observe(known, found, {"gas": "ON"}) == ["gas"]
    assert safety_tests.observe(known, found, {"gas": "ON"}) == []


def test_stored_data_is_cleaned():
    good = {"at": "2026-06-01T12:00:00+00:00", "result": "ok", "kind": "smoke"}
    assert safety_tests.clean_log([good, {"at": "soon", "result": "ok"}, {**good, "result": "fine"}, 4]) == [good]
    assert len(safety_tests.clean_log([good] * 100)) == safety_tests.MAX_LOG
    for raw in (None, [], {"devices": {}}, {"started": "x", "ends": "y", "devices": {SMOKE: None}}):
        assert safety_tests.clean_window(raw) is None


# ------------------------------------------------------------------ a test


def test_only_the_safety_sensors_are_listed(home):
    assert {r["ieee"]: r["kinds"] for r in home.safety_view()["devices"]} == {SMOKE: ["smoke"], LEAK: ["water_leak"]}


def test_no_card_without_a_safety_sensor(tracker):
    send(tracker, "bridge/devices", [coordinator(), DEVICES[3]])
    assert tracker.safety_view() is None


def test_a_signal_ticks_the_device_off(home, clock):
    home.set_safety_reminder([SMOKE], "Test smoke alarm", 30)
    clock.advance(days=31)
    say(home, "Hall smoke", smoke=False)
    assert row(home, SMOKE)["days"] == -1
    assert home.start_safety_test([SMOKE], 10)["ok"]
    clock.advance(minutes=2)
    say(home, "Hall smoke", smoke=True)
    assert results(home, SMOKE) == ["ok"]
    assert row(home, SMOKE)["days"] == 30
    assert home.safety_view()["running"] is None  # everyone was heard
    assert len(events_of(home, "maintenance done")) == 1
    assert not [i for i in home.evaluate_health()[0] if i["kind"] == "maintenance_due"]


def test_the_sensors_own_test_reading_counts(home):
    home.start_safety_test([SMOKE])
    say(home, "Hall smoke", smoke=False, test=True)
    assert row(home, SMOKE)["log"][0]["kind"] == "test"


def test_an_alarm_without_a_test_or_after_it_is_never_a_test(home, clock):
    home.set_safety_reminder([SMOKE, LEAK], "Test", 30)
    before = row(home, SMOKE)["due"]
    say(home, "Hall smoke", smoke=True)
    say(home, "Hall smoke", smoke=False)
    clock.advance(days=3)
    home.start_safety_test([SMOKE], 5)
    say(home, "Sink leak", water_leak=True)  # not one of the chosen ones
    clock.advance(minutes=6)
    say(home, "Hall smoke", smoke=True)  # too late, and the scheduler hasn't closed the test yet
    assert results(home, SMOKE) == results(home, LEAK) == []
    assert home.end_safety_test(clock.now)
    assert results(home, SMOKE) == ["none"]
    assert row(home, SMOKE)["due"] == before
    assert events_of(home, "maintenance done") == []


def test_repeats_and_replays_dont_count(home, clock):
    old = datetime.fromtimestamp(clock.now - 7200, tz=timezone.utc).isoformat()
    say(home, "Hall smoke", smoke=False, last_seen=clock.iso())
    clock.advance(minutes=30)
    home.start_safety_test([SMOKE])
    replayed(home, "Hall smoke", smoke=True, last_seen=clock.iso())
    assert results(home, SMOKE) == []
    # The replay is where the reading stands now, so a message repeating it isn't news either.
    say(home, "Hall smoke", smoke=True, battery=90, last_seen=clock.iso())
    assert results(home, SMOKE) == []
    say(home, "Hall smoke", smoke=False, last_seen=clock.iso())
    clock.advance(minutes=2)
    say(home, "Hall smoke", smoke=True, last_seen=old)
    assert results(home, SMOKE) == []
    say(home, "Hall smoke", smoke=False, last_seen=clock.iso())
    say(home, "Hall smoke", smoke=True, last_seen=clock.iso())
    assert results(home, SMOKE) == ["ok"]


def test_an_old_state_of_a_device_never_heard_doesnt_count(home, clock):
    home.data["devices"][SMOKE]["last_seen"] = None
    home.start_safety_test([SMOKE])
    old = datetime.fromtimestamp(clock.now - 7200, tz=timezone.utc).isoformat()
    say(home, "Hall smoke", smoke=True, last_seen=old)
    assert results(home, SMOKE) == []


def test_no_test_starts_while_the_alarm_is_on(home):
    say(home, "Hall smoke", smoke=True)
    result = home.start_safety_test([LEAK, SMOKE])
    assert not result["ok"] and result["alarm"] and "Hall smoke" in result["error"]
    assert home.safety_view()["running"] is None
    assert row(home, SMOKE)["alarm"]


def test_one_test_at_a_time_and_stopping_logs_nothing(home):
    assert home.start_safety_test([SMOKE, LEAK])["ok"]
    assert home.start_safety_test([LEAK])["busy"]
    say(home, "Sink leak", water_leak=True)
    assert home.stop_safety_test()["ok"]
    assert results(home, LEAK) == ["ok"] and results(home, SMOKE) == []
    assert not home.stop_safety_test()["ok"]


@pytest.mark.parametrize(
    ("devices", "minutes"),
    [([], 10), (None, 10), ([METER], 10), (["0x1"], 10), ([[1]], 10), ([SMOKE], 0), ([SMOKE], 61), ([SMOKE], True)],
)
def test_bad_requests_are_refused(home, devices, minutes):
    assert not home.start_safety_test(devices, minutes)["ok"]
    assert home.safety_view()["running"] is None


def test_a_test_only_listens(home, clock):
    sent = []
    home.publish = lambda *args: sent.append(args)
    home.start_safety_test([SMOKE, LEAK], 5)
    say(home, "Hall smoke", smoke=True)
    clock.advance(minutes=6)
    home.end_safety_test(clock.now)
    assert sent == []


def test_the_log_is_bounded(home, clock):
    for _ in range(safety_tests.MAX_LOG + 5):
        home.start_safety_test([SMOKE], 1)
        clock.advance(minutes=2)
        home.end_safety_test(clock.now)
    assert len(row(home, SMOKE)["log"]) == safety_tests.MAX_LOG


# ------------------------------------------------------------------ restarts and backups


def test_a_restart_carries_on_with_the_test(home, make_tracker, clock):
    say(home, "Hall smoke", smoke=False)
    home.start_safety_test([SMOKE, LEAK], 10)
    again = make_tracker()
    again.load()
    send(again, "bridge/devices", DEVICES)
    clock.advance(minutes=3)
    say(again, "Hall smoke", smoke=True)
    clock.advance(minutes=8)
    assert again.end_safety_test(clock.now)
    assert results(again, SMOKE) == ["ok"]
    # It may have been sent while the app was down: not called silent.
    assert results(again, LEAK) == ["cut"]


def test_a_backup_brings_the_log_but_no_running_test(home, clock):
    home.start_safety_test([SMOKE, LEAK], 10)
    say(home, "Hall smoke", smoke=True)
    backup = json.loads(home.backup())
    home.stop_safety_test()
    assert home.restore(backup)["ok"]
    assert home.safety_view()["running"] is None
    assert results(home, SMOKE) == ["ok"]


# ------------------------------------------------------------------ reminders


def test_a_reminder_is_one_maintenance_task(home):
    assert home.set_safety_reminder([SMOKE, LEAK, METER], "Test smoke alarm", 30) == {"ok": True, "set": 2, "full": []}
    assert home.set_safety_reminder([SMOKE], "Another title", 90)["ok"]
    tasks = home.data["devices"][SMOKE]["maintenance"]
    assert [(x["title"], x["every"], x["unit"]) for x in tasks] == [("Test smoke alarm", 90, "days")]
    assert home.data["devices"][METER]["maintenance"] == []


def test_a_task_added_by_hand_becomes_the_reminder_and_stays_it(home):
    mine = home.set_maintenance_task(SMOKE, {"title": "Test smoke alarm", "every": 1, "unit": "months"})["task"]
    home.set_safety_reminder([SMOKE], "Test smoke alarm", 30)
    assert row(home, SMOKE)["every"] == {"n": 30, "unit": "days"}
    home.set_maintenance_task(SMOKE, {"id": mine["id"], "title": "Press the button", "every": 2, "unit": "weeks"})
    assert row(home, SMOKE)["every"] == {"n": 2, "unit": "weeks"}


@pytest.mark.parametrize(("title", "days"), [("", 30), ("Test", 0), ("Test", 9999), ("Test", "30"), (None, 30)])
def test_bad_reminders_are_refused(home, title, days):
    assert not home.set_safety_reminder([SMOKE], title, days)["ok"]
    assert home.data["devices"][SMOKE]["maintenance"] == []


def test_a_full_task_list_is_said(home):
    for n in range(MAX_TASKS):
        home.set_maintenance_task(SMOKE, {"title": f"Job {n}", "every": 1, "unit": "months"})
    assert not home.set_safety_reminder([SMOKE], "Test", 30)["ok"]
    assert home.set_safety_reminder([SMOKE, LEAK], "Test", 30)["full"] == ["Hall smoke"]


def test_the_page_gets_the_card_and_not_the_stored_fields(home):
    say(home, "Hall smoke", smoke=False)
    home.start_safety_test([SMOKE])
    page = json.loads(home.snapshot_json())
    assert page["safety"]["running"]["devices"] == {SMOKE: None}
    device_row = next(d for d in page["devices"] if d["ieee"] == SMOKE)
    assert "safety_on" not in device_row and "safety_log" not in device_row


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_card_shows_the_running_test_and_escapes_names(home):
    source = (Path(__file__).parent.parent / "z2m_tracker/app/www/js/upkeep.js").read_text(encoding="utf-8")
    part = source[source.index("  const ST = {") : source.index("  const stStart = ")]
    idle = home.safety_view()
    home.start_safety_test([SMOKE, LEAK])
    say(home, "Hall smoke", smoke=True)
    devices = [[SMOKE, {"friendly_name": "<b>Hall</b>"}], [LEAK, {"friendly_name": "Sink"}]]
    harness = (
        'const esc=(s)=>String(s).replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/"/g,"&quot;");'
        "const t=(k,v)=>k+(v?JSON.stringify(v):''),th=(k,v)=>esc(t(k,v)),ic=()=>'',nameOf=(d)=>d?.friendly_name;"
        "const fmtDate=(x)=>x,fmtTime=(x)=>x,mtDue=()=>'',mtEvery=()=>'';"
        f"const state={{data:{{safety:{json.dumps(idle)}}},byIeee:new Map({json.dumps(devices)})}};{part}"
        f"const plain=safetyCard();ST.picked.add({json.dumps(SMOKE)});const ticked=safetyCard();"
        f"state.data.safety={json.dumps(home.safety_view())};const running=safetyCard();"
        "state.data.safety=null;process.stdout.write(JSON.stringify([plain,ticked,running,safetyCard()]));"
    )
    plain, ticked, running, empty = json.loads(
        subprocess.run(["node", "-e", harness], capture_output=True, text=True, check=True).stdout  # noqa: S603, S607
    )
    assert empty == ""
    assert "&lt;b>Hall" in plain and "<b>Hall" not in plain
    assert "st-start" not in plain and "st-start" in ticked
    # While it runs: no ticks, one sensor heard, one waiting, the alarm that is on now is said.
    assert "data-stpick" not in running and "st-stop" in running and "st-start" not in running
    assert running.count("safety.heard") == 1 and running.count("safety.waiting") == 1
    assert running.count("safety.alarm_now") == 1
