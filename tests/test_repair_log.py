"""Repair log: what is filled in, the result worked out from the problem log, and where the entries go."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from datetime import timezone
from pathlib import Path

import pytest
import repair_log
from conftest import START, coordinator, send, z2m_device

WWW = Path(__file__).resolve().parents[1] / "z2m_tracker" / "app" / "www"
SENSOR = "0xf00dcafe00000d01"
SPARE = "0xf00dcafe00000d02"
UTC = timezone.utc
DAY = 86400
HOUR = 3600
SECRET = "behind the loose brick"


def at(days: float) -> str:
    return repair_log.iso(START + days * DAY)


def problem(kind="offline", first=None, cleared=None, ieee=SENSOR) -> dict:
    row = {"ieee": ieee, "kind": kind}
    if first is not None:
        row["first"] = at(first)
    if cleared is not None:
        row["cleared"] = at(cleared)
    return row


def log(*rows: dict) -> dict:
    return {
        "open": {str(n): r for n, r in enumerate(rows) if "cleared" not in r},
        "closed": [r for r in rows if "cleared" in r],
    }


def tried(action: str, days: float, *rows: dict) -> list[dict]:
    entries = repair_log.add_auto([], action, START + days * DAY, log(*rows), SENSOR)
    assert entries
    return entries


def result(entries: list[dict], days: float, n: int = 0) -> tuple:
    row = repair_log.view(entries, START + days * DAY)[n]
    return row["result"], row["lasted"]


# ---------------------------------------------------------------- filling in


def test_a_change_on_a_device_without_a_problem_is_no_repair():
    assert repair_log.add_auto([], "battery", START, log(), SENSOR) is None
    # Nor is one while the device only has a due task, or while another device has the problem.
    rows = log(problem("maintenance_due", -1), problem("offline", -1, ieee=SPARE))
    assert repair_log.add_auto([], "battery", START, rows, SENSOR) is None


def test_the_same_repair_is_filled_in_once():
    rows = log(problem("offline", -1))
    entries = repair_log.add_auto([], "repaired", START, rows, SENSOR)
    assert repair_log.add_auto(entries, "repaired", START + 60, rows, SENSOR) is None
    assert len(repair_log.add_auto(entries, "battery", START + 60, rows, SENSOR)) == 2


def test_a_problem_that_ended_just_before_still_counts_as_the_reason():
    entry = tried("repaired", 0, problem("offline", -2, -0.5))[0]
    assert entry["kinds"] == ["offline"] and entry["cleared"] == at(0)
    assert repair_log.add_auto([], "repaired", START, log(problem("offline", -9, -3)), SENSOR) is None


# ---------------------------------------------------------------- the suggested result


def test_worked_once_the_problem_stays_away_for_three_days():
    entries = tried("battery", 0, problem("battery_low", -1))
    assert result(entries, 0.1) == ("pending", None)
    assert repair_log.follow(entries, [], [], START + HOUR)
    assert not repair_log.follow(entries, [], [], START + 2 * HOUR)
    assert result(entries, 2) == ("pending", None)
    assert result(entries, 4) == ("worked", None)
    # It comes back four months later: how long it held.
    assert repair_log.follow(entries, ["battery_low"], [], START + 120 * DAY)
    assert result(entries, 200) == ("worked", 120 * DAY)


def test_failed_when_it_comes_back_soon_or_never_went():
    back = tried("repaired", 0, problem("offline", -1))
    repair_log.follow(back, [], [], START + HOUR)
    repair_log.follow(back, ["offline"], [], START + DAY)
    assert result(back, 1) == ("failed", None)
    stuck = tried("reconfigured", 0, problem("weak_signal", -1))
    assert not repair_log.follow(stuck, ["weak_signal"], [], START + 2 * DAY)
    assert result(stuck, 2) == ("pending", None)
    assert repair_log.follow(stuck, ["weak_signal"], [], START + 3 * DAY)
    assert result(stuck, 3) == ("failed", None)


def test_another_problem_says_nothing_about_the_repair():
    entries = tried("battery", 0, problem("battery_low", -1))
    repair_log.follow(entries, [], [], START + HOUR)
    assert not repair_log.follow(entries, ["offline"], [], START + DAY)
    assert result(entries, 5) == ("worked", None)


def test_an_ignored_check_is_not_taken_for_a_fix():
    entries = tried("battery", 0, problem("battery_low", -1))
    assert not repair_log.follow(entries, [], ["battery_low"], START + 5 * DAY)
    assert result(entries, 9) == ("pending", None)


def test_the_next_attempt_means_the_first_did_not_help():
    rows = log(problem("offline", -1))
    entries = repair_log.add_auto([], "reconfigured", START, rows, SENSOR)
    entries = repair_log.add_auto(entries, "battery", START + 2 * HOUR, rows, SENSOR)
    repair_log.follow(entries, [], [], START + 3 * HOUR)
    assert [r["result"] for r in repair_log.view(entries, START + 4 * DAY)] == ["worked", "failed"]
    # Done in one go, they can't be told apart.
    entries = repair_log.add_auto([], "reconfigured", START, rows, SENSOR)
    entries = repair_log.add_auto(entries, "battery", START + 600, rows, SENSOR)
    repair_log.follow(entries, [], [], START + HOUR)
    assert [r["result"] for r in repair_log.view(entries, START + 4 * DAY)] == ["worked", "worked"]


def test_last_time_prefers_what_worked_for_the_same_problem():
    rows = [
        {"id": "c", "result": "failed", "kinds": ["offline"]},
        {"id": "b", "result": "worked", "kinds": ["weak_signal"]},
        {"id": "a", "result": "worked", "kinds": ["offline"]},
    ]
    assert repair_log.last_time(rows, ["offline"])["id"] == "a"
    assert repair_log.last_time(rows[:2], ["offline"])["id"] == "c"
    assert repair_log.last_time(rows, ["chatty"]) is None
    assert repair_log.last_time([{"id": "d", "result": "pending", "kinds": ["offline"]}], ["offline"]) is None


# ---------------------------------------------------------------- the user's entries


def save(entries, now=START, rows=(), **raw):
    return repair_log.save(
        entries, {"action": "moved", "date": at(0)[:10], "note": "", **raw}, now, UTC, log(*rows), SENSOR
    )


@pytest.mark.parametrize(
    "raw",
    [
        {"action": "prayed"},
        {"action": "other", "note": "  "},
        {"outcome": "maybe"},
        {"date": "2026-02-31"},
        {"date": "2026-06-02"},
        {"date": "1999-12-31"},
        {"date": None},
        {"id": "00000000"},
    ],
)
def test_a_bad_entry_is_refused(raw):
    entries, entry, error = save([], **raw)
    assert entries == [] and entry is None and error


def test_the_users_word_wins_and_can_be_taken_back():
    entries, entry, _ = save([], rows=[problem("offline", -1)], outcome="worked")
    repair_log.follow(entries, ["offline"], [], START + 4 * DAY)
    assert result(entries, 4) == ("worked", None)
    entries, _, _ = save(entries, id=entry["id"], now=START + 5 * DAY)
    assert result(entries, 5) == ("failed", None)
    assert len(entries) == 1


def test_adding_what_shepherd_filled_in_completes_that_entry():
    entries = tried("battery", 0, problem("battery_low", -1))
    entries, entry, _ = save(entries, action="battery", note="Better brand")
    assert len(entries) == 1 and entry["auto"] and entry["note"] == "Better brand"
    # With a note of its own, another one that day is a second attempt.
    entries, _, _ = save(entries, action="battery", note="And again")
    assert len(entries) == 2


def test_an_older_date_takes_its_problem_and_result_from_the_log():
    rows = [problem("offline", -20, -9.9), problem("offline", -2)]
    entries, entry, _ = save([], rows=rows, date=at(-10)[:10])
    assert entry["kinds"] == ["offline"]
    assert result(entries, 0) == ("worked", 8 * DAY)


def test_the_list_is_bounded_and_a_stored_one_is_cleaned():
    entries = []
    for n in range(repair_log.MAX_ENTRIES + 5):
        entries, _, _ = save(entries, note=str(n), date=at(n)[:10], now=START + 60 * DAY)
    assert len(entries) == repair_log.MAX_ENTRIES and entries[0]["note"] == "5"
    assert save(entries, date="2020-01-01", now=START + 60 * DAY)[1] is None
    bad = [None, {"action": "x", "at": at(0)}, {"action": "moved", "at": "soon"}, {"action": "moved", "at": at(0)}]
    bad.append({"action": "other", "at": at(1), "note": ["x"], "kinds": ["offline", "nope", 3], "outcome": "great"})
    got = repair_log.clean(bad)
    assert [(e["action"], e["note"], e["kinds"]) for e in got] == [("moved", "", []), ("other", "", ["offline"])]
    assert all(re.fullmatch(r"[0-9a-f]{8}", e["id"]) for e in got) and "outcome" not in got[1]
    assert repair_log.clean("x") == []
    assert repair_log.clean(entries) == entries


# ---------------------------------------------------------------- in the tracker


@pytest.fixture
def house(tracker, clock):
    devices = [coordinator(), z2m_device(SENSOR, "Sim Sensor Shed"), z2m_device(SPARE, "Sim Sensor Spare")]
    send(tracker, "bridge/devices", devices)
    send(tracker, "Sim Sensor Shed", {"battery": 60, "temperature": 20})
    clock.advance(minutes=10)
    tracker.evaluate_health()
    return tracker


def page(tracker, ieee=SENSOR) -> dict:
    return next(d for d in json.loads(tracker.snapshot_json())["devices"] if d["ieee"] == ieee)


def battery(tracker, clock, level: int) -> None:
    clock.advance(minutes=5)
    send(tracker, "Sim Sensor Shed", {"battery": level, "temperature": 20 + clock.now % 7})
    tracker.evaluate_health()


def test_a_battery_change_is_followed_to_the_next_low_battery(house, clock):
    battery(house, clock, 3)
    assert "battery_low" in {i["kind"] for i in page(house)["issues"]}
    battery(house, clock, 100)
    row = page(house)["repairs"][0]
    assert (row["action"], row["auto"], row["result"]) == ("battery", True, "pending")
    assert "battery_low" in row["kinds"] and "last_repair" not in page(house)
    for _ in range(100):
        clock.advance(days=1)
        battery(house, clock, 90)
    assert page(house)["repairs"][0]["result"] == "worked"
    battery(house, clock, 3)
    shown = page(house)
    assert shown["last_repair"] == shown["repairs"][0]["id"]
    assert 99 * DAY < shown["repairs"][0]["lasted"] < 102 * DAY


def test_a_routine_change_and_a_mistake_leave_no_entry(house, clock):
    house._record_replacement(house.data["devices"][SENSOR], at(0)[:10], "Shepherd")
    assert "repairs" not in page(house)
    battery(house, clock, 3)
    clock.advance(days=1)
    house._record_replacement(house.data["devices"][SENSOR], at(1)[:10], "Shepherd")
    assert len(page(house)["repairs"]) == 1
    assert house.remove_battery_replacement(SENSOR, 1)
    assert "repairs" not in page(house)


def test_events_fill_in_and_an_outage_does_not_judge(house, clock):
    battery(house, clock, 3)
    house._add_event(clock.iso(), "zigbee2mqtt", SENSOR, "Sim Sensor Shed", "reconfigured", "")
    house._add_event(clock.iso(), "zigbee2mqtt", SENSOR, "Sim Sensor Shed", "reconfigure failed", "")
    assert [r["action"] for r in page(house)["repairs"]] == ["reconfigured"]
    send(house, "bridge/state", {"state": "offline"})
    clock.advance(days=4)
    house.evaluate_health()
    assert page(house)["repairs"][0]["result"] == "pending"


def test_save_change_and_remove(house):
    added = house.save_repair(SENSOR, {"action": "other", "note": SECRET, "date": at(0)[:10], "outcome": "worked"})
    assert added["ok"]
    changed = {"id": added["id"], "action": "moved", "date": at(0)[:10], "outcome": "failed"}
    assert house.save_repair(SENSOR, changed)["id"] == added["id"]
    assert [(r["action"], r["result"]) for r in page(house)["repairs"]] == [("moved", "failed")]
    assert not house.save_repair("0xf00dcafe0000ffff", changed)["ok"]
    assert not house.remove_repair(SENSOR, "nope")
    assert house.remove_repair(SENSOR, added["id"]) and "repairs" not in page(house)


def test_the_log_survives_a_backup_a_restart_and_an_undone_forget(house, make_tracker):
    house.save_repair(SENSOR, {"action": "moved", "note": SECRET, "date": at(0)[:10]})
    before = page(house)["repairs"]
    saved = json.loads(house.backup())
    house.remove_repair(SENSOR, before[0]["id"])
    assert house.restore(saved)["ok"] and page(house)["repairs"] == before
    house.save(force=True)
    again = make_tracker()
    again.load()
    assert page(again)["repairs"] == before
    house.forget(SENSOR)
    assert house.restore_forgotten([SENSOR])["restored"] == [SENSOR]
    assert page(house)["repairs"] == before


def test_a_replacement_takes_the_log_with_the_notes_only(house, clock):
    battery(house, clock, 3)
    battery(house, clock, 100)
    clock.advance(days=5)
    house.evaluate_health()
    assert "repair log" not in house.carry_over(SENSOR, SPARE, notes=False, battery=False)
    assert "repairs" not in page(house, SPARE)
    assert "repair log" in house.carry_over(SENSOR, SPARE, notes=True, battery=False)
    house.carry_over(SENSOR, SPARE, notes=True, battery=False)
    rows = page(house, SPARE)["repairs"]
    assert [(r["action"], r["result"]) for r in rows] == [("battery", "worked")]
    # What the new device does says nothing about the old one's battery.
    entries = house.data["devices"][SPARE]["repairs"]
    assert not repair_log.follow(entries, ["battery_low"], [], clock.now)


def test_the_note_is_in_no_report_metrics_or_log(house, caplog):
    caplog.set_level("DEBUG")
    house.save_repair(SENSOR, {"action": "other", "note": SECRET, "date": at(0)[:10]})
    assert SECRET in house.snapshot_json().decode()
    assert SECRET not in house.helper_report({}, [], ieee=SENSOR)
    assert SECRET not in json.dumps(house.community_report(SENSOR, {"rating": "good", "verdict": "recommend"}))
    assert SECRET not in json.dumps(house.metrics.series) + str(house.prometheus_snapshot())
    assert SECRET not in json.dumps(house.data["events"])
    assert SECRET not in caplog.text


def test_the_page_names_every_action_and_problem():
    script = (WWW / "js" / "device.js").read_text(encoding="utf-8")
    listed = re.search(r"const REPAIR_ACTIONS = \[(.*?)\];", script).group(1)
    assert tuple(re.findall(r'"(\w+)"', listed)) == repair_log.ACTIONS
    english = json.loads((WWW / "i18n" / "en.json").read_text(encoding="utf-8"))
    assert all(f"repair.action.{a}" in english for a in repair_log.ACTIONS)
    assert [k for k in repair_log.FIXABLE if f"check.{k}.label" not in english] == []


def test_the_routes_answer_with_the_right_status(house, monkeypatch):
    import main  # noqa: F401 - the route modules read the state main builds, so main loads first
    import routes_upkeep

    monkeypatch.setattr(routes_upkeep, "tracker", house)
    post, remove = routes_upkeep._post_repairs, routes_upkeep._post_repairs_remove
    entry = {"action": "moved", "date": at(0)[:10]}
    assert post({"entry": entry}, "0xf00dcafe0000ffff")[0] == 404
    assert post({"entry": {**entry, "id": "00000000"}}, SENSOR)[0] == 404
    assert post({}, SENSOR)[0] == 400
    status, saved = post({"entry": entry}, SENSOR)
    assert status == 200
    assert remove({"id": saved["id"]}, SENSOR) == (200, {"ok": True})
    assert remove({"id": saved["id"]}, SENSOR) == (404, {"ok": False})


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_what_the_page_writes():
    script = (WWW / "js" / "device.js").read_text(encoding="utf-8")
    code = script[script.index("  const REPAIR_ACTIONS") : script.index("  const tabAsset")]
    texts = json.loads((WWW / "i18n" / "en.json").read_text(encoding="utf-8"))
    english = json.dumps({k: v for k, v in texts.items() if k.startswith("repair.") or k == "check.offline.label"})
    stubs = f"""const EN = {english};
    const esc = (v) => String(v ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/"/g, "&quot;");
    const t = (k, v = {{}}) => {{ let s = EN[k]; if (typeof s === "object") s = v.n === 1 ? s.one : s.other;
      if (s === undefined) throw new Error(k); return s.replace(/{{(\\w+)}}/g, (_, x) => v[x]); }};
    const th = t, ic = () => "", listOf = (x) => x.join(" and "), fmtDate = (x) => x.slice(0, 10);
    const span = (s) => `${{Math.round(s / 3600)}} hours`, batSpan = (n) => `${{Math.round(n / 30.44)}} months`;
    const row = (id, x) => ({{ id, at: "2026-06-01T12:00:00+00:00", action: "battery", note: "", auto: false, kinds: ["offline"], outcome: null, result: "worked", lasted: null, ...x }});
    """
    calls = """
    const say = (x) => lastRepair({ last_repair: "a", repairs: [row("a", x)] }).replace(/<[^>]*>/g, "");
    const many = repairSection({ ieee: "0x1", repairs: Array.from({ length: 7 }, (_, n) => row(String(n), { action: "other", note: "<b>x" })) });
    console.log(JSON.stringify([say({ lasted: 121 * 86400 }), say({}), say({ result: "failed", action: "other", note: "<b>x" }), lastRepair({ repairs: [] }),
      many.includes("<b>x"), (many.match(/data-act="repair-edit"/g) || []).length, many.includes("2 older entries"),
      repairSection({ ieee: "0x1" }).includes("Nothing yet"), repairSection({ type: "Coordinator" })]));"""
    done = subprocess.run(["node", "-e", stubs + code + calls], capture_output=True, text=True, timeout=30)
    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout) == [
        "Last time: New battery, worked for 4 months",
        "Last time: New battery, worked",
        "Last time: “&lt;b>x”, did not help",
        "",
        False,
        7,
        True,
        True,
        "",
    ]


def test_a_door_left_open_is_no_reason_for_a_repair():
    """Someone left it open: a new battery that day has nothing to do with it."""
    assert "left_open" not in repair_log.FIXABLE
