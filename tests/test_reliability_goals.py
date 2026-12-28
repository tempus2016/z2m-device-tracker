"""Reliability goals: the figure, what counts, closing a month, the check, storage and the routes. Invented data."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
import reliability_goals as rg
import review
import settings_file
from conftest import coordinator, send, z2m_device

ROOT = Path(__file__).resolve().parents[1]
WWW = ROOT / "z2m_tracker/app/www"
A, B, C = "0xf00dcafe00000a01", "0xf00dcafe00000a02", "0xf00dcafe00000a03"
HOUR, DAY = 3600, 86400
JUNE = datetime(2026, 6, 1, tzinfo=timezone.utc).timestamp()
JULY = JUNE + 30 * DAY


def iso(when: float) -> str:
    return datetime.fromtimestamp(when, tz=timezone.utc).isoformat(timespec="seconds")


def device(ieee: str = A, outages=(), first: float = JUNE - 90 * DAY, **extra) -> dict:
    return {
        "ieee": ieee,
        "status": "active",
        "first_seen": iso(first),
        "outages": [{"start": iso(s), "end": None if e is None else iso(e)} for s, e in outages],
        **extra,
    }


def figure(records: list[dict], percent: float, stop: float, spans: dict | None = None, unknown=()) -> dict:
    goal = {"percent": percent, "spans": spans or {r["ieee"]: [[JUNE, None]] for r in records}, "month": "2026-06"}
    times = {
        r["ieee"]: rg.device_time(r, goal["spans"][r["ieee"]], list(unknown), JUNE, min(stop, JULY)) for r in records
    }
    return rg.measure(goal, times, JUNE, min(stop, JULY), JULY)


# ------------------------------------------------------------------ the figure


def test_the_allowance_is_for_the_whole_month_and_what_is_left_goes_down():
    found = figure([device(outages=[(JUNE + DAY, JUNE + DAY + HOUR)])], 99.5, JUNE + 15 * DAY)
    assert found["allowed"] == round(30 * DAY * 0.005) == 12960
    assert (found["down"], found["left"]) == (3600, 9360)
    assert found["percent"] == 99.72 and found["status"] == "on_course"
    assert found["worst"] == [{"ieee": A, "seconds": 3600}]


def test_a_group_is_the_mean_over_device_time_not_the_worst_device():
    records = [device(A, [(JUNE, None)]), device(B), device(C)]
    found = figure(records, 95, JUNE + 3 * DAY)
    assert found["percent"] == 66.67 and found["devices"] == 3
    assert found["allowed"] == round(3 * 30 * DAY * 0.05)


@pytest.mark.parametrize(
    "hours, days, status",
    [(1, 15, "on_course"), (2.5, 15, "behind"), (3.2, 15, "close"), (3.7, 15, "missed"), (3.2, 29, "on_course")],
)
def test_status(hours, days, status):
    found = figure([device(outages=[(JUNE + DAY, JUNE + DAY + hours * HOUR)])], 99.5, JUNE + days * DAY)
    assert found["status"] == status


def test_no_percentage_in_the_first_day_but_a_certain_miss_is_said():
    young = figure([device(outages=[(JUNE, JUNE + HOUR)])], 99.5, JUNE + 20 * HOUR)
    assert young["percent"] is None and young["status"] == "early" and young["left"] == 12960 - 3600
    assert figure([device(outages=[(JUNE, None)])], 99.5, JUNE + 20 * HOUR)["status"] == "missed"
    empty = figure([], 99.5, JUNE + 5 * DAY)
    assert empty["percent"] is None and empty["status"] == "early" and empty["allowed"] == 0


def test_a_goal_met_as_shown_is_met():
    # 99.496 % shows as 99.5 %.
    found = figure([device(outages=[(JUNE, JUNE + 30 * DAY * 0.00504)])], 99.5, JULY)
    assert found["percent"] == 99.5 and found["status"] == "on_course"


def test_unknown_time_counts_neither_as_online_nor_as_offline():
    out = [(JUNE + 2 * DAY, JUNE + 4 * DAY)]
    found = figure([device(outages=out)], 99, JUNE + 10 * DAY, unknown=[(JUNE + 3 * DAY, JUNE + 5 * DAY)])
    assert found["down"] == DAY and found["unknown"] == 2 * DAY
    assert found["percent"] == 87.5
    assert found["allowed"] == round((8 + 20) * DAY * 0.01)


def test_a_device_counts_only_while_it_is_in_the_goal():
    out = [(JUNE + DAY, JUNE + 2 * DAY), (JUNE + 8 * DAY, JUNE + 9 * DAY)]
    spans = {A: [[JUNE, JUNE + 5 * DAY]], B: [[JUNE + 5 * DAY, None]]}
    found = figure([device(A, out), device(B)], 90, JUNE + 10 * DAY, spans)
    assert found["down"] == DAY and found["percent"] == 90.0
    assert found["counting"] == 1 and found["devices"] == 2
    # New on the network in the middle of the month: from its first day.
    fresh = figure([device(first=JUNE + 6 * DAY)], 99, JUNE + 10 * DAY)
    assert fresh["allowed"] == round(24 * DAY * 0.01)


def test_same_figure_as_the_review():
    records = [
        device(A, [(JUNE - DAY, JUNE + DAY), (JUNE + 20 * DAY, None)]),
        device(B, [(JUNE + 5 * DAY, JUNE + 5 * DAY + 7 * HOUR)], status="removed", removed_at=iso(JUNE + 12 * DAY)),
        device(C, first=JUNE + 3 * DAY),
    ]
    spans = rg.begin({A: None, B: JUNE + 12 * DAY, C: None}, JUNE)
    whole = review.build({"devices": {r["ieee"]: r for r in records}}, "month", JULY + HOUR, timezone.utc)
    assert figure(records, 99, JULY, spans)["percent"] == whole["online"]["percent"]


# ------------------------------------------------------------------ months, spans, gaps


def test_months_are_local_and_an_hour_shorter_or_longer_when_the_clocks_change():
    london = ZoneInfo("Europe/London")
    march, october, june = (rg.bounds(m, london) for m in ("2026-03", "2026-10", "2026-06"))
    assert march[1] - march[0] == 31 * DAY - HOUR and october[1] - october[0] == 31 * DAY + HOUR
    assert june[0] == JUNE - HOUR and rg.month_of(june[0], london) == "2026-06"
    assert rg.month_of(june[0] - 1, london) == "2026-05"
    assert rg.bounds("2026-12", timezone.utc)[1] == datetime(2027, 1, 1, tzinfo=timezone.utc).timestamp()


def test_begin_and_follow():
    spans = rg.begin({A: None, B: JUNE + DAY, C: JUNE - DAY}, JUNE)
    assert spans == {A: [[JUNE, None]], B: [[JUNE, JUNE + DAY]]}
    now = JUNE + 2 * DAY
    assert not rg.follow(spans, {A: None, B: JUNE + DAY}, now)
    # A left the group, B is back, C stopped before it ever counted.
    assert rg.follow(spans, {B: None, C: JUNE}, now)
    assert spans == {A: [[JUNE, now]], B: [[JUNE, JUNE + DAY], [now, None]]}
    # A stop from before the span opened can't make it negative.
    rg.follow(spans, {B: JUNE}, now + HOUR)
    assert spans[B][-1] == [now, now]


def test_gaps_join_and_old_ones_go():
    gaps = rg.add_gap([[JUNE - 100 * DAY, JUNE - 99 * DAY, ""]], JUNE, JUNE + HOUR)
    assert gaps == [[JUNE, JUNE + HOUR, ""]]
    gaps = rg.add_gap(rg.add_gap(gaps, JUNE + HOUR, JUNE + 2 * HOUR), JUNE, JUNE + 5 * HOUR, "mqtt")
    assert sorted(gaps, key=lambda g: g[2]) == [[JUNE, JUNE + 2 * HOUR, ""], [JUNE, JUNE + 5 * HOUR, "mqtt"]]
    net = [{"start": iso(JUNE + 4 * HOUR), "end": None}, "junk", {"start": None}]
    assert rg.unknown_spans(gaps, True, net, JUNE + 9 * HOUR) == [(JUNE, JUNE + 9 * HOUR)]
    assert rg.unknown_spans(gaps, False, [], JUNE + 9 * HOUR) == [(JUNE, JUNE + 2 * HOUR)]


def test_stored_goals_are_cleaned():
    good = {"kind": "area", "net": "", "target": "Hall", "percent": 99.5, "month": "2026-06", "name": "Hall"}
    spans = {A: [[JUNE, None]], "<b>": [[1, 2]], B: "x", C: [[5, 1], [1, 2], ["a", 3]]}
    months = [
        {"month": "2026-05", "goal": 99.5, "percent": 99.4, "met": True, "worst": [{"name": "x", "seconds": 5}, 3]},
        {"month": "2026-13", "goal": 99.5},
        {"month": "2026-04", "goal": 99.5, "percent": float("nan")},
    ]
    raw = [{**good, "spans": spans, "months": months, "id": "forged"}, good, {**good, "percent": 5}, 7, {"kind": "x"}]
    (goal,) = rg.clean(raw)
    assert goal["id"] == rg.goal_id("area", "", "Hall")
    assert goal["spans"] == {A: [[JUNE, None]], C: [[1, 2]]}
    assert [(m["month"], m["met"]) for m in goal["months"]] == [("2026-04", None), ("2026-05", False)]
    assert rg.clean({"a": 1}) == [] and rg.clean_gaps([[1, 2, "x"], [3, 2, ""], None]) == []
    many = [{**good, "target": f"Area {i}"} for i in range(30)]
    assert len(rg.clean(many)) == rg.MAX_GOALS


@pytest.mark.parametrize("value", [None, "99", True, 89.9, 100, float("nan"), float("inf"), -1])
def test_bad_percentages(value):
    assert rg.check_percent(value) is None


# ------------------------------------------------------------------ in the tracker


@pytest.fixture
def home(tracker, clock):
    """Three devices, seen since before June; now is 1 June 12:00 UTC."""
    clock.now = JUNE - 10 * DAY
    listed = [coordinator(), *(z2m_device(i, f"Sim {n}") for i, n in ((A, "One"), (B, "Two"), (C, "Three")))]
    send(tracker, "bridge/state", "online")
    send(tracker, "bridge/devices", listed)
    for name in ("Sim One", "Sim Two", "Sim Three"):
        send(tracker, f"{name}/availability", "online")
    tracker.started = clock.now
    clock.now = JUNE + 12 * HOUR
    tracker.data["devices"][A]["area"] = tracker.data["devices"][B]["area"] = "Hall"
    return tracker


def run(tracker, clock, until: float) -> None:
    """The health check's part in this, every 5 minutes."""
    while clock.now < until:
        clock.now = min(until, clock.now + 300)
        with tracker.lock:
            tracker._goal_issues(clock.now)


def only(tracker) -> dict:
    (goal,) = tracker.goals_view()["goals"]
    return goal


def test_set_change_and_remove(home):
    assert home.save_goal({"kind": "area", "target": "Hall", "percent": 99.5})["ok"]
    goal = only(home)
    assert (goal["name"], goal["percent"], goal["now"]["counting"]) == ("Hall", 99.5, 2)
    # Counted from the 1st, not from when the goal was set.
    assert goal["now"]["allowed"] == round(2 * 30 * DAY * 0.005)
    assert [g["kind"] for g in home.goals_view()["groups"]] == ["all"]
    assert home.save_goal({"kind": "area", "target": "Hall", "percent": 98})["ok"] and only(home)["percent"] == 98
    assert not home.save_goal({"kind": "area", "target": "Nowhere", "percent": 98})["ok"]
    for bad in (None, {}, {"kind": "area", "target": ["Hall"], "percent": 99}, {"kind": "all", "percent": 100}):
        assert not home.save_goal(bad)["ok"]
    assert home.remove_goal(goal["id"]) and not home.remove_goal(goal["id"]) and not home.remove_goal(None)


def test_at_most_ten_goals(home):
    for i in range(rg.MAX_GOALS + 1):
        home.data["devices"][A]["area"] = f"Area {i}"
        assert home.save_goal({"kind": "area", "target": f"Area {i}", "percent": 99})["ok"] is (i < rg.MAX_GOALS)


def test_storage_and_leaving_the_area_stop_the_count(home, clock):
    home.save_goal({"kind": "area", "target": "Hall", "percent": 99})
    run(home, clock, JUNE + 2 * DAY)
    home.set_stored([A], True)
    send(home, "Sim One/availability", "offline")
    home.data["devices"][B]["area"] = "Attic"
    run(home, clock, JUNE + 5 * DAY)
    now = only(home)["now"]
    assert now["down"] == 0 and now["counting"] == 0 and now["devices"] == 2 and now["percent"] == 100
    # Back from storage it counts again, but its time in storage never does.
    send(home, "Sim One/availability", "online")
    home.set_stored([A], False)
    run(home, clock, JUNE + 6 * DAY)
    now = only(home)["now"]
    assert now["counting"] == 1 and now["down"] == 0


def test_off_duty_and_an_unplug_test_are_left_out(home, clock):
    home.save_goal({"kind": "all", "percent": 99})
    home.data["devices"][A]["off_duty"] = {"since": iso(clock.now)}
    home.data["devices"][B]["unplug_test"] = iso(clock.now + 2 * DAY)
    run(home, clock, JUNE + 2 * DAY)
    assert only(home)["now"]["counting"] == 1
    run(home, clock, JUNE + 4 * DAY)
    assert only(home)["now"]["counting"] == 2


def test_time_without_shepherd_is_unknown(home, clock):
    home.save_goal({"kind": "all", "percent": 99})
    run(home, clock, JUNE + DAY)
    send(home, "Sim One/availability", "offline")
    run(home, clock, JUNE + DAY + HOUR)
    clock.now = JUNE + 3 * DAY  # stopped for almost two days
    run(home, clock, JUNE + 3 * DAY + 300)
    send(home, "Sim One/availability", "online")
    run(home, clock, JUNE + 4 * DAY)
    now = only(home)["now"]
    assert 3600 <= now["down"] <= 4500 and now["unknown"] > DAY
    assert len(home.data["listening"]["gaps"]) == 1


def test_a_lost_mqtt_connection_is_unknown_too(home, clock):
    run(home, clock, JUNE + DAY)
    home.mqtt_lost()
    lost = clock.now
    clock.advance(hours=2)
    home.mqtt_connected()
    assert [lost, clock.now, "mqtt"] in home.data["listening"]["gaps"]


def test_a_month_is_closed_once_and_kept(home, clock):
    home.save_goal({"kind": "area", "target": "Hall", "percent": 99})
    run(home, clock, JUNE + 10 * DAY)
    send(home, "Sim One/availability", "offline")
    run(home, clock, JUNE + 11 * DAY)
    send(home, "Sim One/availability", "online")
    run(home, clock, JULY + HOUR)
    goal = only(home)
    (row,) = goal["months"]
    assert row["month"] == "2026-06" and row["percent"] == 98.33 and row["met"] is False and row["goal"] == 99
    assert row["worst"] == [{"name": "Sim One", "seconds": DAY}] and row["devices"] == 2
    assert goal["month"] == "2026-07" and goal["now"]["down"] == 0 and goal["now"]["counting"] == 2
    # Later changes to the group, the goal or the history leave it alone.
    home.data["devices"][A].update(area="Attic", outages=[])
    home.save_goal({"kind": "area", "target": "Hall", "percent": 95})
    run(home, clock, JULY + DAY)
    assert only(home)["months"] == [row]


def test_a_month_with_little_data_is_not_judged(home, clock):
    clock.now = JULY - 3 * DAY
    for record in home.data["devices"].values():
        record["first_seen"] = iso(clock.now)
    home.save_goal({"kind": "all", "percent": 99})
    run(home, clock, JULY + 600)
    (row,) = only(home)["months"]
    assert row["percent"] is None and row["met"] is None


def test_a_forgotten_device_does_not_break_the_figure(home, clock):
    home.save_goal({"kind": "all", "percent": 99})
    del home.data["devices"][A]
    run(home, clock, JUNE + 2 * DAY)
    assert only(home)["now"]["counting"] == 2


def test_a_zigbee_group_waits_for_the_group_list(home, clock, make_tracker):
    group = {"id": 5, "friendly_name": "Sim lights", "members": [{"ieee_address": A, "endpoint": 1}]}
    send(home, "bridge/groups", [group])
    assert home.save_goal({"kind": "z2m", "net": "zigbee2mqtt", "target": "5", "percent": 99})["ok"]
    assert only(home)["name"] == "Sim lights"
    home.save(force=True)
    again = make_tracker()
    again.load()
    again.started = clock.now - DAY
    run(again, clock, clock.now + HOUR)
    assert only(again)["now"]["counting"] == 1 and only(again)["name"] == "Sim lights"
    send(again, "bridge/groups", [])
    run(again, clock, clock.now + HOUR)
    assert only(again)["now"]["counting"] == 0


# ------------------------------------------------------------------ the check


def goal_issues(tracker) -> list[dict]:
    return [i for i in tracker.evaluate_health()[0] if i["kind"] == "reliability_goal"]


def test_one_problem_a_month_from_close_to_missed(home, clock):
    home.save_goal({"kind": "all", "percent": 99.5})
    assert not goal_issues(home)
    send(home, "Sim One/availability", "offline")
    home.data["devices"][A]["outages"][-1]["start"] = iso(clock.now - 9 * HOUR)
    clock.advance(minutes=1)
    home._goal_found = None
    assert not goal_issues(home)  # under a day of data: too early
    home.data["devices"][A]["outages"] = [{"start": iso(JUNE), "end": iso(JUNE + 9 * HOUR)}]
    run(home, clock, JUNE + 2 * DAY)
    (issue,) = goal_issues(home)
    assert issue["msg"] == "reliability_goal" and issue["severity"] == "info" and issue["params"]["left"] == 6480
    # On course again later in the month: still the same problem, so it is told once.
    run(home, clock, JUNE + 29 * DAY)
    assert only(home)["now"]["status"] == "on_course"
    assert [i["key"] for i in goal_issues(home)] == [issue["key"]]
    home.data["devices"][A]["outages"] = [{"start": iso(JUNE), "end": iso(JUNE + 12 * HOUR)}]
    home._goal_found = None
    (missed,) = goal_issues(home)
    assert missed["msg"] == "reliability_goal_missed" and missed["key"] == issue["key"]
    assert "missed" in home.goals_line()
    # Hidden from Health, listed under Ignored alerts, and gone with the month.
    assert home.dismiss_advice(issue["key"]) and not goal_issues(home)
    assert [h["key"] for h in home.hidden_goals()] == [issue["key"]]
    run(home, clock, JULY + HOUR)
    assert not goal_issues(home) and not home.data["dismissed_advice"] and home.goals_line() == ""


def test_the_check_can_be_switched_off_and_never_notifies_by_default(home):
    from health import ALERT_KINDS, DEFAULT_NOTIFY

    assert "reliability_goal" not in ALERT_KINDS and "reliability_goal" not in DEFAULT_NOTIFY
    home.save_goal({"kind": "all", "percent": 99.9})
    home.data["devices"][A]["outages"] = [{"start": iso(JUNE), "end": iso(JUNE + 9 * HOUR)}]
    home._goal_found = None
    assert goal_issues(home)
    home.options["disabled_checks"] = ["reliability_goal"]
    assert not goal_issues(home)


# ------------------------------------------------------------------ backup, settings file, routes, page


def test_backup_brings_goals_and_results_back(home, clock, make_tracker):
    home.save_goal({"kind": "all", "percent": 99})
    run(home, clock, JULY + HOUR)
    payload = json.loads(home.backup())
    payload["history"]["reliability_goals"].append({"kind": "nonsense"})
    clock.advance(days=2)
    assert home.restore(payload)["ok"]
    assert len(only(home)["months"]) == 1
    # Between the backup and the restore nothing is on record.
    run(home, clock, clock.now + 300)
    assert home.data["listening"]["gaps"][-1][1] - home.data["listening"]["gaps"][-1][0] >= 2 * DAY


def test_settings_file_carries_goals_without_results(home):
    home.save_goal({"kind": "area", "target": "Hall", "percent": 99})
    content = settings_file.build({}, [], home.settings_export(), "2026-06-01", "1")
    assert content["goals"] == [{"kind": "area", "net": "", "target": "Hall", "percent": 99.0, "name": "Hall"}]
    content["goals"][0]["percent"] = 97
    content["goals"].append({"kind": "storage", "target": "gone", "percent": 99, "name": "Not here"})
    planned = settings_file.plan(content, {}, set(home.data["devices"]), {})
    assert planned["counts"]["goals"] == 2 and not planned["errors"]
    assert home.apply_settings_file(planned, {"goals"})["goals"] == 1 and only(home)["percent"] == 97
    for bad in ("x", [{"kind": "area"}], [{"kind": "all", "percent": 5}], [{}] * 11):
        assert settings_file.plan({**content, "goals": bad}, {}, set(), {})["errors"]["goals"]


def test_routes_are_wired_and_the_demo_only_reads():
    import demo

    source = (ROOT / "z2m_tracker/app/routes_upkeep.py").read_text(encoding="utf-8")
    assert '@post("/api/goals")' in source and '@post("/api/goals/remove")' in source
    assert not demo.refuses_get("/api/goals")
    assert demo.refuses_post("/api/goals") and demo.refuses_post("/api/goals/remove")


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_the_page_draws_real_goals(home, clock):
    home.data["devices"][A]["friendly_name"] = "<img>"
    home.data["devices"][A]["area"] = home.data["devices"][B]["area"] = "<i>Hall"
    home.data["devices"][A]["outages"] = [{"start": iso(JUNE + DAY), "end": iso(JUNE + DAY + 85 * 60)}]
    home.save_goal({"kind": "all", "percent": 99.5})
    home.save_goal({"kind": "area", "target": "<i>Hall", "percent": 99})
    clock.now = JUNE + 5 * DAY
    data = home.goals_view()
    data["goals"][0]["months"] = [
        {"month": "2026-05", "goal": 99.5, "percent": 99.1, "met": False, "worst": [{"name": "<u>", "seconds": 7200}]},
        {"month": "2026-04", "goal": 99.5, "percent": None, "met": None, "worst": []},
    ]
    core = (WWW / "js/core.js").read_text(encoding="utf-8")
    script = (WWW / "js/goals.js").read_text(encoding="utf-8")
    exact, name = (re.search(rf"^  const {n} = .*$", core, re.M).group(0) for n in ("spanExact", "goalName"))
    source = script[script.index("  const RG_KEEP_MS") : script.index("  const goalDialog")]
    stubs = """
const EN = %s;
const t = (k, v = {}) => { let s = EN[k]; if (s === undefined) throw new Error("no text " + k); if (typeof s === "object") s = v.n === 1 ? s.one : s.other;
  return s.replace(/\\{(\\w+)\\}/g, (m, x) => { if (v[x] === undefined) throw new Error(k + " needs " + x); return v[x]; }); };
const esc = (s) => String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/"/g, "&quot;");
const th = t, ic = (x) => `[${x}]`, num2 = String, rvMonth = String, listOf = (x) => x.join(", ");
const state = { goals: { at: Date.now(), data: %s } };
""" % ((WWW / "i18n/en.json").read_text(encoding="utf-8"), json.dumps(data))
    tail = (
        "\nconsole.log(JSON.stringify([goalsCard(), rgHint(99.5, 1), rgHint('', 1), rgHint(99, 2), spanExact(7800)]));"
    )
    done = subprocess.run(
        ["node", "-"], input="\n".join((stubs, exact, name, source, tail)), capture_output=True, text=True
    )
    assert done.returncode == 0, done.stderr
    html, hint, empty, many, span = json.loads(done.stdout)
    text = re.sub(r"<[^>]+>", " ", html)
    assert not re.search(r"undefined|null|NaN", html)
    assert "All devices" in text and "99.61 % online" in text and "Used most of it" in text and "1 h 25 min" in text
    assert "Met in 0 of 1 past month" in text and "Missed: 99.1 % online, goal 99.5 %." in text
    assert "&lt;img>" in html and "<img>" not in html and "&lt;i>Hall" in html and "<i>Hall" not in html
    assert "&lt;u>" in html and "<u>" not in html
    assert hint == "Leaves 3 h 36 min of offline time in a 30-day month." and "90 to 99.99" in empty
    assert "7 h 12 min of offline time for each device" in many and span == "2 h 10 min"
