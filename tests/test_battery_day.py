"""Battery day: what is worth changing on one day, what could wait, and what is left out."""

from __future__ import annotations

import copy
import json
import re
import shutil
import subprocess
from datetime import date, timedelta
from pathlib import Path

import battery_day
import pytest
from conftest import coordinator, send, z2m_device

WWW = Path(__file__).parents[1] / "z2m_tracker/app/www"
TODAY = date(2026, 6, 1)
A, B, C, D = (f"0xf00dcafe00000d0{n}" for n in range(1, 5))


def day(plus: int) -> str:
    return (TODAY + timedelta(days=plus)).isoformat()


def dev(ieee=A, level=60, left=None, age=700, area="Hall", **extra) -> dict:
    record = {"type": "CR2032", "quantity": 1, "rechargeable": False, "unreliable": False, "installed": ""}
    record["last_replaced"] = None if age is None else day(-age)
    return {
        "ieee": ieee,
        "status": "active",
        "type": "EndDevice",
        "kind": "Temp",
        "area": area,
        "battery": level,
        "metrics": {} if left is None else {"battery_estimate_days": left},
        "issues": [],
        **extra,
        "battery_record": {**record, **extra.get("battery_record", {})},
    }


def plan(*devices, until=0, ahead=91, stock=None, options=None, fresh=()) -> dict:
    page = {"devices": list(devices), "battery_stock": stock or {}}
    return battery_day.build(page, until, ahead, TODAY, options or {}, fresh)


def ids(rows: list[dict]) -> list[str]:
    return [r["ieee"] for r in rows]


def walk(out: dict) -> list[dict]:
    return [r for a in out["areas"] for r in a["rows"]]


def test_the_day_and_the_months():
    assert battery_day.when(day(0), 1, TODAY) == ((0, 30), None)
    assert battery_day.when(day(battery_day.MAX_DAYS), 6, TODAY) == ((366, 183), None)


@pytest.mark.parametrize(
    ("when", "months"),
    [(day(-1), 3), (day(367), 3), ("", 3), (None, 3), ("20260601", 3), (day(0), 2), (day(0), "3"), (day(0), True)]
    + [(day(0), None), (day(0), [])],
)
def test_wrong_input_is_refused(when, months):
    chosen, error = battery_day.when(when, months, TODAY)
    assert chosen is None and error


def test_low_now_and_running_out_before_the_next_day_are_listed():
    out = plan(dev(A, left=91), dev(B, left=92), dev(C, level=5, left=400), dev(D, level=20))
    assert ids(walk(out)) == [C, D, A]
    assert out["counts"]["change"] == 3 and out["counts"]["fine"] == 1


def test_the_days_until_the_day_count_too():
    out = plan(dev(A, left=100), until=20)
    row = walk(out)[0]
    assert row["waste"] == 80 and row["before"] is False
    row = walk(plan(dev(A, left=10), until=20))[0]
    assert row["waste"] == 0 and row["before"] is True


def test_a_battery_with_much_life_left_could_wait():
    # 90 of 790 days is thrown away: change it. 90 of 190 days: leave it.
    out = plan(dev(A, left=90, age=700), dev(B, left=90, age=100))
    assert ids(walk(out)) == [A] and ids(out["wait"]) == [B]
    assert out["types"][0]["need"] == 1 and out["counts"]["change"] == 1
    # Without a recorded change the level stands in, then the days themselves.
    assert plan(dev(A, left=90, level=15, age=None))["wait"] == []
    assert ids(plan(dev(A, left=90, level=60, age=None))["wait"]) == [A]
    assert ids(plan(dev(A, left=61, level=None, age=None))["wait"]) == [A]
    assert plan(dev(A, left=60, level=None, age=None))["wait"] == []


def test_early_marks_a_battery_that_did_not_run_out():
    rows = {r["ieee"]: r["early"] for r in walk(plan(dev(A, left=31), dev(B, left=30), dev(C, level=3)))}
    assert rows == {A: True, B: False, C: False}


def test_grouped_by_area_with_no_area_last():
    out = plan(
        dev(A, level=5, area=None), dev(B, level=5, area="kitchen"), dev(C, left=3, area="Bath"), dev(D, level=5)
    )
    assert [a["area"] for a in out["areas"]] == ["Bath", "Hall", "kitchen", ""]


def test_totals_against_stock():
    aaa = {"type": "AAA", "quantity": 2}
    out = plan(
        dev(A, level=5, battery_record=aaa),
        dev(B, level=5, battery_record={"type": "aaa", "quantity": 3}),
        dev(C, level=5, battery_record={"type": "", "quantity": None}),
        dev(D, level=5),
        stock={"AAA": 4, "CR2032": 9},
    )
    assert out["types"] == [
        {"type": "AAA", "need": 5, "stock": 4, "buy": 1},
        {"type": "CR2032", "need": 1, "stock": 9, "buy": 0},
        {"type": "", "need": 1, "stock": 0, "buy": 1},
    ]


def test_rechargeables_are_charged_and_never_bought():
    out = plan(dev(A, left=80, age=10, battery_record={"rechargeable": True}))
    row = walk(out)[0]
    assert row["charge"] is True and row["waste"] == 0 and row["early"] is False
    assert out["types"] == [] and out["wait"] == []
    assert out["counts"]["charge"] == 1 and out["counts"]["change"] == 0


def test_what_cannot_be_judged_says_why():
    out = plan(
        dev(A, level=80),
        dev(B, level=80, left=300, availability="offline"),
        dev(C, level=3, battery_record={"unreliable": True}),
        dev(D, level=100, metrics={"battery_trust": {"reason": "cliff"}}),
    )
    assert walk(out) == [] and {r["ieee"]: r["why"] for r in out["unknown"]} == {
        A: "no_estimate",
        B: "offline",
        C: "unreliable",
        D: "untrusted",
    }


def test_just_changed_and_resting_devices_are_only_counted():
    out = plan(
        dev(A, level=3),
        dev(B, level=100, age=battery_day.NEW_DAYS),
        dev(C, level=3, stored={"at": "2026-01-01"}),
        dev(D, level=3, status="removed"),
        fresh=[A],
    )
    assert walk(out) == [] and out["unknown"] == []
    assert out["counts"] == {"fine": 0, "new": 2, "resting": 1, "change": 0, "charge": 0}


# ------------------------------------------------------------------ tracker and routes


def test_the_route_plans_and_a_tick_takes_it_off(tracker, monkeypatch):
    import main  # noqa: F401 - the route modules read the state main builds, so main loads first
    import routes_upkeep

    send(tracker, "bridge/devices", [coordinator(), z2m_device(A, "Sim Leak"), z2m_device(B, "Sim Temp")])
    send(tracker, "Sim Leak", {"battery": 4, "linkquality": 90})
    send(tracker, "Sim Temp", {"battery": 5, "linkquality": 90})
    monkeypatch.setattr(routes_upkeep, "tracker", tracker)
    tracker.set_battery_info(A, {"type": "CR2032", "quantity": 1})
    tracker.set_battery_stock("CR2032", count=2)
    tracker.snapshot_json()
    before = copy.deepcopy(tracker.data)
    ask = {"date": tracker._today().isoformat(), "months": 3}
    status, out = routes_upkeep._post_battery_day(ask, "")
    assert status == 200 and sorted(ids(walk(out))) == [A, B]
    assert routes_upkeep._post_battery_day({"date": "x", "months": 3}, "")[0] == 400
    assert tracker.data == before
    json.dumps(out, allow_nan=False)
    entry = tracker.add_battery_replacement(A, ask["date"], "Shepherd", "", "Sim Brand", True)
    assert entry["early"] is True and tracker.data["battery_stock"]["CR2032"] == 1
    again = routes_upkeep._post_battery_day(ask, "")[1]
    assert ids(walk(again)) == [B] and again["counts"]["new"] == 1
    # Undo is the existing "remove entry": the battery is back in stock and the device back on the list.
    assert tracker.remove_battery_replacement(A, 0)
    assert tracker.data["battery_stock"]["CR2032"] == 2
    assert sorted(ids(walk(routes_upkeep._post_battery_day(ask, "")[1]))) == [A, B]


# ------------------------------------------------------------------ page


def test_the_page_offers_the_same_choices():
    script = (WWW / "js/batteryday.js").read_text(encoding="utf-8")
    assert f"BD_MONTHS = {list(battery_day.AHEAD)}" in script
    assert f"BD_MAX_DAYS = {battery_day.MAX_DAYS}" in script
    assert "Storage" not in script and "location" not in script


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_the_page_draws_a_real_plan():
    english = json.loads((WWW / "i18n/en.json").read_text(encoding="utf-8"))
    script = (WWW / "js/batteryday.js").read_text(encoding="utf-8")
    source = script[script.index("  const BD_MONTHS") : script.index("  const renderBatday")]
    out = plan(
        dev(A, left=80, kind="Leak"),
        dev(B, level=90, battery_low=True, battery_record={"rechargeable": True}),
        dev(C, left=80, age=90, area="<b>"),
        dev(D, level=70, availability="offline"),
        dev("0xf00dcafe00000d05", level=5, area="<i>"),
        stock={"CR2032": 1},
    )
    stubs = """
const EN = %s;
const t = (k, v = {}) => { let s = EN[k]; if (s === undefined) throw new Error("no text " + k); if (typeof s === "object") s = v.n === 1 ? s.one : s.other;
  return s.replace(/\\{(\\w+)\\}/g, (m, x) => { if (v[x] === undefined) throw new Error(k + " needs " + x); return v[x]; }); };
const esc = (s) => String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/"/g, "&quot;");
const th = t, ic = (x) => `[${x}]`, collator = new Intl.Collator("en"), nameOf = (d) => d?.name, brandList = () => ["Sim One", "Sim Two"], batSpan = (n) => `${n}d`, photoLink = () => "";
const state = { byIeee: new Map([["%s", { name: "<img>" }]]) };
""" % (json.dumps(english), A)
    run = f"""{stubs}{source}
state.batday = {{ plan: {json.dumps(out)}, done: {{}}, saving: new Set(), brands: {{ CR2032: "Sim Two" }}, busy: false, error: null }};
const first = bdResult();
state.batday.done["{A}"] = {{ date: "2026-06-01", recorded: "x" }};
console.log(JSON.stringify([first, bdResult(), bdIndex([{{recorded: "x", date: "2026-06-02"}}, {{recorded: "x", date: "2026-06-01"}}], state.batday.done["{A}"])]));"""
    done = subprocess.run(["node", "-"], input=run, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    first, second, index = json.loads(done.stdout)
    text = re.sub(r"<[^>]+>", " ", first)
    assert "undefined" not in first and "null" not in first and "NaN" not in first
    assert "2 devices need new batteries" in text and "1 to charge" in text and "0 of 3 done" in text
    assert "throws away about 80d" in text and "Offline: the battery may be empty." in text
    assert "Could wait" in text and "The device says its battery is low." in text
    assert "&lt;img>" in first and "&lt;i>" in first and "<img>" not in first and "<i>" not in first
    assert '<option value="Sim Two" selected>' in first
    assert "1 of 3 done" in second and 'data-act="batday-undo"' in second and index == 1
