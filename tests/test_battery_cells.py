"""Numbered rechargeable cells: where they are, their history, and which ones are worn."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path

import battery_cells as bc
import pytest
import settings_file
from conftest import coordinator, send, z2m_device

WWW = Path(__file__).parents[1] / "z2m_tracker/app/www"
A, B, C = (f"0xf00dcafe00000ce{n}" for n in range(1, 4))
START = date(2024, 1, 1)


def cell(n: int, **extra) -> dict:
    base = {"id": f"{n:08x}", "name": str(n), "size": "AA", "count": 1, "brand": "Sim", "capacity": 2000}
    return {**base, "bought": "", "charges": 0, "older": 0, "charged": None, "retired": None, "past": [], **extra}


def lives(ieee: str, *steps, model="Sim M1", quantity=1, begin=0) -> dict:
    """A device whose changes put in cells: steps are (cell numbers, days until the next change)."""
    day, changes = begin, []
    for numbers, days in steps:
        entry = {"date": (START + timedelta(days=day)).isoformat(), "stamp": float(day), "cells_at": float(day)}
        if numbers is not None:
            entry["cells"] = [f"{n:08x}" for n in numbers]
        changes.append(entry)
        day += days
    return {"ieee": ieee, "name": ieee[-3:], "model": model, "quantity": quantity, "changes": changes}


def judge(cells: list[dict], *devices) -> dict:
    known = {c["id"]: c for c in cells}
    return {known[i]["name"]: v for i, v in bc.worn(known, bc.all_runs(devices, known)).items()}


# ------------------------------------------------------------------ worn or not


def test_a_cell_that_lasts_shorter_than_it_used_to_says_so():
    steps = [([1], 90), ([1], 92), ([1], 88), ([1], 45), ([1], 41), ([1], 0)]
    found = judge([cell(1)], lives(A, *steps))["1"]
    assert (found["basis"], found["days"], found["usual"], found["runs"]) == ("own", 41, 90, 3)
    assert found["alone"] is True and found["with"] == []


def test_it_takes_enough_runs_and_two_short_ones():
    assert judge([cell(1)], lives(A, ([1], 90), ([1], 90), ([1], 45), ([1], 41), ([1], 0))) == {}
    assert judge([cell(1)], lives(A, ([1], 90), ([1], 90), ([1], 90), ([1], 90), ([1], 41), ([1], 0))) == {}
    assert judge([cell(1)], lives(A, ([1], 90), ([1], 90), ([1], 90), ([1], 70), ([1], 70), ([1], 0))) == {}


def test_a_hungrier_device_is_not_the_cells_fault():
    steps = [([1], 90), ([2], 90), ([1], 90), ([2], 90), ([1], 90), ([2], 90)]
    worse = [([1], 40), ([2], 42), ([1], 41), ([2], 40), ([1], 0)]
    assert judge([cell(1), cell(2)], lives(A, *steps, *worse)) == {}


def test_worse_than_its_siblings_in_the_same_device():
    steps = [([2], 90), ([1], 40), ([3], 88), ([1], 42), ([2], 95), ([3], 0)]
    found = judge([cell(1), cell(2), cell(3)], lives(A, *steps))
    assert list(found) == ["1"] and found["1"]["basis"] == "device" and found["1"]["usual"] == 90


def test_unlike_cells_are_never_compared():
    steps = [([2], 90), ([1], 40), ([2], 88), ([1], 42), ([2], 95), ([2], 0)]
    assert "1" in judge([cell(1), cell(2)], lives(A, *steps))
    assert judge([cell(1, capacity=900), cell(2)], lives(A, *steps)) == {}
    assert judge([cell(1, size="AAA"), cell(2)], lives(A, *steps)) == {}
    assert judge([cell(1, capacity=None), cell(2)], lives(A, *steps)) == {}
    assert "1" in judge([cell(1, brand="Other"), cell(2)], lives(A, *steps))


def test_the_same_model_only_when_the_device_itself_is_not_hungry():
    cells = [cell(1), cell(2), cell(3)]
    others = (lives(B, ([2], 90), ([2], 90), ([2], 0)), lives(C, ([3], 90), ([3], 90), ([3], 0)))
    hungry = lives(A, ([1], 40), ([1], 40), ([1], 0))
    assert judge(cells, *others, hungry) == {}
    # Another cell did well in that same device: then it is the cell.
    fine = lives(A, ([2], 90), ([1], 40), ([1], 40), ([1], 0), begin=400)
    assert judge(cells, *others, fine)["1"]["basis"] == "model"
    other_model = lives(A, ([2], 90), ([1], 40), ([1], 40), ([1], 0), begin=400, model="Sim M2")
    assert judge(cells, *others, other_model) == {}


def test_two_that_always_go_together_cannot_be_told_apart():
    pair = [([1, 2], 90)] * 3 + [([1, 2], 40), ([1, 2], 41), ([1, 2], 0)]
    found = judge([cell(1), cell(2)], lives(A, *pair, quantity=2))
    assert found["1"]["with"] == ["00000002"] and found["2"]["with"] == ["00000001"]


def test_mixed_and_half_numbered_sets_are_not_judged():
    steps = [([1, 2], 90)] * 3 + [([1, 2], 40), ([1, 2], 41), ([1, 2], 0)]
    assert judge([cell(1), cell(2, capacity=800)], lives(A, *steps, quantity=2)) == {}
    single = [([1], 90)] * 3 + [([1], 40), ([1], 41), ([1], 0)]
    assert judge([cell(1)], lives(A, *single, quantity=2)) == {}
    assert "1" in judge([cell(1, count=2)], lives(A, *single, quantity=2))


def test_runs_that_did_not_run_out_say_nothing():
    device = lives(A, ([1], 90), ([1], 90), ([1], 90), ([1], 40), ([1], 41), ([1], 0))
    device["changes"][5]["early"] = True
    assert judge([cell(1)], device) == {}
    assert judge([cell(1, retired="2024-12-01")], lives(A, *[([1], 90)] * 3, ([1], 40), ([1], 41), ([1], 0))) == {}


# ------------------------------------------------------------------ runs


def test_a_detected_change_right_after_is_the_same_change():
    known = {c["id"]: c for c in [cell(1)]}
    same = bc.all_runs([lives(A, ([1], 2), (None, 0))], known)["00000001"]
    assert same[-1]["end"] is None
    later = bc.all_runs([lives(A, ([1], 60), (None, 0))], known)["00000001"]
    assert later[-1]["how"] == "change" and bc.state_of(known["00000001"], later) == "charge"


def test_names_count_on_and_skip_those_in_use():
    assert bc.next_names("AA-08", 3, {"aa-09"}) == ["AA-08", "AA-10", "AA-11"]
    assert bc.next_names("blue", 2, set()) is None


def test_clean_drops_what_is_broken():
    good = cell(1, past=[{"start": "2024-01-02", "end": "2024-01-01", "how": "change"}, "x"])
    out = bc.clean([good, {**good, "name": "z"}, cell(2, id="../x"), cell(3, name=""), cell(4, count=99), 7])
    assert [c["name"] for c in out] == ["1"] and out[0]["past"] == []
    assert bc.clean({"a": 1}) == []
    assert len(bc.clean([cell(n) for n in range(1, bc.MAX_CELLS + 5)])) == bc.MAX_CELLS
    entry = {"cells": ["00000001", "00000001", 5, "../"], "cells_at": "x", "cells_out": {"00000002": {"day": "x"}}}
    bc.clean_entry(entry)
    assert entry == {"cells": ["00000001"]}


# ------------------------------------------------------------------ tracker


@pytest.fixture
def home(tracker, clock):
    send(tracker, "bridge/devices", [coordinator(), *(z2m_device(i, f"Sim {i[-1]}") for i in (A, B, C))])
    for ieee in (A, B, C):
        tracker.set_battery_info(ieee, {"type": "AA", "quantity": 1})
    return tracker


def add(tracker, first="1", amount=1, **extra) -> list[str]:
    raw = {"name": first, "size": "AA", "brand": "Sim", "capacity": 2000, "ready": True, **extra}
    result = tracker.save_cell(raw, amount)
    assert result["ok"], result
    return result["ids"]


def put(tracker, ieee, ids, clock, plus=0, move=False, **extra):
    day = (tracker._today() + timedelta(days=plus)).isoformat()
    error = tracker.check_cells(ieee, ids, day, move)
    assert error is None, error
    return tracker.add_battery_replacement(ieee, day, "Shepherd", "", cells=ids, **extra)


def rows(tracker) -> dict:
    return {r["name"]: r for r in tracker.battery_cells()}


def page(tracker) -> dict:
    return json.loads(tracker.snapshot_json())


def test_nothing_shows_and_nothing_is_stored_without_cells(home):
    home.add_battery_replacement(A, home._today().isoformat(), "Shepherd")
    assert page(home)["battery_cells"] == []
    entry = home.data["devices"][A]["battery_info"]["replacements"][0]
    assert not [k for k in entry if k.startswith("cells")] and "battery_cells" not in home.data
    assert "cells" not in home.settings_export()["battery"]


def test_the_round_from_device_to_charger_and_back(home, clock):
    one, two = add(home, "1", 2)
    assert rows(home)["1"]["state"] == "ready" and rows(home)["1"]["charges"] == 1
    entry = put(home, A, [one], clock)
    assert entry["brand"] == "Sim"
    assert (rows(home)["1"]["state"], rows(home)["1"]["ieee"], rows(home)["1"]["charges"]) == ("in", A, 1)
    clock.advance(days=80)
    put(home, A, [two], clock)
    assert rows(home)["1"]["state"] == "charge" and rows(home)["2"]["state"] == "in"
    clock.advance(hours=5)
    assert home.set_cells_state([one], "charged")["ok"]
    assert (rows(home)["1"]["state"], rows(home)["1"]["charges"]) == ("ready", 2)
    [run] = home.cell_history(one)["runs"]
    assert (run["ieee"], run["days"], run["how"]) == (A, 80, "change")
    assert "cells 2" in home.data["events"][-1]["detail"]


def test_undo_puts_every_cell_back_where_it_was(home, clock):
    one, two = add(home, "1", 2)
    put(home, A, [one], clock)
    clock.advance(days=50)
    before = rows(home)
    put(home, A, [two], clock)
    assert home.remove_battery_replacement(A, 1)
    assert rows(home) == before


def test_a_cell_in_another_device_is_asked_about_then_moved(home, clock):
    [one] = add(home)
    put(home, A, [one], clock)
    clock.advance(days=10)
    today = home._today().isoformat()
    assert "is in Sim 1" in home.check_cells(B, [one], today, False)
    put(home, B, [one], clock, move=True)
    assert rows(home)["1"]["ieee"] == B
    assert [r["how"] for r in home.cell_history(one)["runs"]] == [None, "moved"]
    assert home.remove_battery_replacement(B, 0)
    assert rows(home)["1"]["ieee"] == A


def test_cells_can_be_named_on_a_change_that_is_already_there(home, clock):
    home.set_battery_stock("AA", count=4)
    home.add_battery_replacement(A, home._today().isoformat(), "Home Assistant")
    assert home.data["battery_stock"]["AA"] == 3
    [one] = add(home)
    assert home.set_replacement_cells(A, 0, [one]) == {"ok": True}
    # They are charged, not bought: the spare goes back, and the device needs no shopping.
    assert home.data["battery_stock"]["AA"] == 4 and rows(home)["1"]["ieee"] == A
    assert home.battery_summary(home.data["devices"][A])["rechargeable"] is True
    assert home.set_replacement_cells(A, 0, []) == {"ok": True}
    assert rows(home)["1"]["state"] == "ready"
    for bad in ([5], "x", ["ffffffff"], [one, one], None):
        assert home.set_replacement_cells(A, 0, bad)["ok"] is False
    assert home.set_replacement_cells(A, 9, [one])["ok"] is False


def test_cells_take_nothing_from_stock_even_when_the_change_is_detected_too(home, clock):
    home.set_battery_stock("AA", count=4)
    [one] = add(home)
    put(home, A, [one], clock)
    home.add_battery_replacement(A, home._today().isoformat(), "Detected")
    assert home.data["battery_stock"]["AA"] == 4 and rows(home)["1"]["state"] == "in"


def test_numbered_cells_cost_nothing(home, clock):
    home.set_battery_prices({"AA": 1.5})
    [one] = add(home)
    home.add_battery_replacement(A, home._today().isoformat(), "Detected")
    put(home, A, [one], clock)
    costs = home.running_costs()
    assert costs["battery_last_count"] == 0 and costs["battery_last_12m"] == 0


def test_take_out_retire_and_bring_back(home, clock):
    [one] = add(home)
    assert home.set_cells_state([one], "out")["ok"] is False
    put(home, A, [one], clock)
    assert home.set_cells_state([one], "charged")["ok"] is False
    clock.advance(days=3)
    assert home.set_cells_state([one], "retire")["ok"] and rows(home)["1"]["state"] == "in"
    assert home.set_cells_state([one], "out")["ok"] and rows(home)["1"]["state"] == "retired"
    assert "retired" in home.check_cells(B, [one], home._today().isoformat(), False)
    assert len(home.cell_history(one)["runs"]) == 1
    assert home.set_cells_state([one], "unretire")["ok"] and rows(home)["1"]["state"] == "charge"
    assert home.set_cells_state([one], "explode")["ok"] is False
    assert home.set_cells_state([[]], "charge")["ok"] is False


def test_a_forgotten_device_leaves_its_history_and_undo_takes_it_back(home, clock):
    [one] = add(home)
    put(home, A, [one], clock)
    clock.advance(days=30)
    before = home.cell_history(one)
    home.forget(A)
    assert rows(home)["1"]["state"] == "charge"
    [run] = home.cell_history(one)["runs"]
    assert (run["how"], run["days"], run["name"]) == ("gone", 30, "Sim 1")
    clock.advance(minutes=2)
    assert home.restore_forgotten([A])["restored"] == [A]
    assert home.cell_history(one) == before and rows(home)["1"]["ieee"] == A


def test_history_outlives_the_limit_on_changes(home, clock):
    [one, two] = add(home, "1", 2)
    for n in range(bc.MAX_RUNS * 2 + 10):
        put(home, A, [(one, two)[n % 2]], clock)
        clock.advance(days=5)
    assert len(home.data["devices"][A]["battery_info"]["replacements"]) == 50
    stored = home._cells()[one]
    assert len(stored["past"]) <= bc.MAX_RUNS
    history = home.cell_history(one)
    assert len(history["runs"]) == bc.MAX_RUNS and history["older"] == 5
    assert rows(home)["1"]["charges"] == bc.MAX_RUNS + 5


@pytest.mark.parametrize("keep_old", [False, True])
def test_the_replacement_device_takes_the_cells_along(home, clock, keep_old):
    one, two = add(home, "1", 2)
    put(home, A, [one], clock)
    clock.advance(days=40)
    put(home, A, [two], clock)
    clock.advance(days=5)
    home.carry_over(A, B, notes=False, battery=True, keep_old=keep_old)
    now = rows(home)
    assert now["2"]["ieee"] == (A if keep_old else B)
    assert now["1"]["state"] == "charge"
    assert [r["ieee"] for r in home.cell_history(one)["runs"]] == [A]
    assert len(home.cell_history(two)["runs"]) == 1


def test_the_new_devices_own_cells_win(home, clock):
    one, two = add(home, "1", 2)
    put(home, A, [one], clock)
    put(home, B, [two], clock)
    clock.advance(days=5)
    home.carry_over(A, B, notes=False, battery=True)
    assert rows(home)["2"]["ieee"] == B and rows(home)["1"]["ieee"] == A


def test_a_removed_device_is_marked(home, clock):
    [one] = add(home)
    put(home, A, [one], clock)
    home.data["devices"][A]["status"] = "removed"
    assert rows(home)["1"]["gone"] is True


def test_names_limits_and_removal(home, clock):
    ids = add(home, "1", 3)
    assert not home.save_cell({"name": "2", "size": "AA"})["ok"]
    assert not home.save_cell({"name": "blue", "size": "AA"}, 2)["ok"]
    assert not home.save_cell({"id": "ffffffff", "name": "9", "size": "AA"})["ok"]
    assert not home.save_cell({"id": ids[0], "name": "3", "size": "AA"})["ok"]
    assert home.save_cell({"id": ids[0], "name": "1", "size": "AAA", "charges": 7})["ok"]
    assert rows(home)["1"]["size"] == "AAA" and rows(home)["1"]["charges"] == 8
    for bad in ({"count": 0}, {"capacity": -1}, {"capacity": float("nan")}, {"bought": "2999-01-01"}, {"size": ""}):
        assert not home.save_cell({"name": "9", "size": "AA", **bad})["ok"]
    put(home, A, ids[:2], clock)
    # A change with no cells noted on it is left alone.
    home.data["devices"][B].setdefault("battery_info", {})["replacements"] = [{"date": "2026-01-01"}]
    assert home.remove_cell(ids[0])["ok"] and not home.remove_cell(ids[0])["ok"]
    assert home.data["devices"][A]["battery_info"]["replacements"][0]["cells"] == [ids[1]]
    while len(home.data["battery_cells"]) < bc.MAX_CELLS:
        add(home, "100", min(bc.MAX_COUNT, bc.MAX_CELLS - len(home.data["battery_cells"])))
    assert not home.save_cell({"name": "one more", "size": "AA"})["ok"]


def test_backup_restore_and_reload(home, clock, make_tracker):
    one, two = add(home, "1", 2)
    put(home, A, [one], clock)
    before = home.battery_cells()
    saved = json.loads(home.backup())
    home.remove_cell(one)
    assert home.restore(saved)["ok"] and home.battery_cells() == before
    home.save(force=True)
    again = make_tracker()
    again.load()
    assert again.battery_cells() == before


def test_settings_file_brings_the_list_but_no_history(home, clock, make_tracker):
    [one] = add(home, bought="2024-05-01")
    put(home, A, [one], clock)
    exported = home.settings_export()["battery"]
    clean, errors = settings_file._clean_battery(json.loads(json.dumps(exported)))
    assert not errors and clean["cells"][0]["charges"] == 1
    home._import_cells(clean["cells"])
    assert len(home.battery_cells()) == 1 and rows(home)["1"]["state"] == "in"
    other = make_tracker()
    other.apply_settings_file({"devices": {}, "battery": clean}, {"battery"})
    assert (rows(other)["1"]["state"], rows(other)["1"]["bought"]) == ("charge", "2024-05-01")
    assert settings_file._clean_battery({"cells": [{"name": "x"}]})[1]
    assert settings_file._clean_battery({"cells": "x"})[1]


def test_routes(home, clock, monkeypatch):
    import main  # noqa: F401 - the route modules read the state main builds, so main loads first
    import routes_upkeep as routes

    for module in (routes, sys.modules["app_replace"]):
        monkeypatch.setattr(module, "tracker", home)
    assert routes._post_cells({"cell": {"name": "1", "size": "AA"}, "amount": 2}, "")[0] == 200
    one, two = (c["id"] for c in home.data["battery_cells"])
    assert routes._post_cells({"cell": None}, "")[0] == 400
    assert routes._post_battery_replaced({"cells": [one]}, A)[0] == 200
    status, out = routes._post_battery_replaced({"cells": [one]}, B)
    assert status == 400 and "Confirm" in out["error"]
    assert not home.data["devices"][B].get("battery_info", {}).get("replacements")
    assert routes._post_battery_replaced({"cells": [one], "move": True}, B)[0] == 200
    assert routes._post_battery_cells({"index": 0, "cells": [two]}, A)[0] == 200
    assert routes._post_cells_state({"ids": [two], "action": "out"}, "")[0] == 200
    assert routes._post_cells_state({"ids": "x", "action": "out"}, "")[0] == 400
    assert routes._post_cells_remove({"id": two}, "")[0] == 200
    assert routes._post_cells_remove({"id": {}}, "")[0] == 404


def test_a_full_list_compares_each_pair_of_cells_a_few_times_at_most(monkeypatch):
    # Counted, not timed: a busy machine must not fail this. Comparing once per run instead is far over it.
    compared, alike = [], bc.alike
    monkeypatch.setattr(bc, "alike", lambda *pair: compared.append(1) or alike(*pair))
    cells = {c["id"]: c for c in (cell(n) for n in range(1, bc.MAX_CELLS + 1))}
    devices = [
        lives(f"0xf00dcafe0000{n:04x}", *[([(n * 7 + k) % bc.MAX_CELLS + 1], 30) for k in range(50)]) for n in range(60)
    ]
    bc.view(cells, bc.all_runs(devices, cells))
    assert 0 < len(compared) <= 2 * bc.MAX_CELLS**2


# ------------------------------------------------------------------ page


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_the_page_draws_cells_from_real_data():
    english = json.loads((WWW / "i18n/en.json").read_text(encoding="utf-8"))
    upkeep = (WWW / "js/upkeep.js").read_text(encoding="utf-8")
    script = (WWW / "js/cells.js").read_text(encoding="utf-8")
    shared = upkeep[upkeep.index("  const cellList") : upkeep.index("  // Next battery: the device's own")]
    pick = script[script.index("  const CELL_ORDER") : script.index('  $("#confirmDlg")')]
    dialog = script[script.index("  const cellRun") : script.index("  const cellHistory")]
    known = {c["id"]: c for c in (cell(1), cell(2, name="<i>2", charged=1e12), cell(3, size="AAA"), cell(4, count=2))}
    known["00000005"] = cell(5, retired="2024-05-01")
    devices = [lives(A, *[([1], 90)] * 3, ([1], 45), ([1], 41), ([1], 0)), lives(B, ([4], 0), quantity=2)]
    runs = bc.all_runs(devices, known)
    rows = bc.view(known, runs)
    for row in rows:
        row["gone"] = row["name"] == "4"
    history = {"runs": bc.history(runs["00000001"], START + timedelta(days=400)), "older": 2}
    run = f"""
const EN = {json.dumps(english)};
const t = (k, v = {{}}) => {{ let s = EN[k]; if (s === undefined) throw new Error("no text " + k); if (typeof s === "object") s = v.n === 1 ? s.one : s.other;
  return s.replace(/\\{{(\\w+)\\}}/g, (m, x) => {{ if (v[x] === undefined) throw new Error(k + " needs " + x); return v[x]; }}); }};
const esc = (s) => String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/"/g, "&quot;");
const th = t, ic = (x) => `[${{x}}]`, collator = new Intl.Collator("en"), nameOf = (d) => d?.name, fmtDate = (x) => x;
const boxes = {{}}, $ = (id) => (boxes[id] ||= {{ close() {{}} }});
const state = {{ byIeee: new Map([["{A}", {{ ieee: "{A}", name: "<img>" }}]]), data: {{ battery_cells: [] }} }};
{shared}{pick}{dialog}
const dev = (type, ieee = "{C}") => ({{ ieee, battery_record: {{ type, quantity: 2 }} }});
const none = [cellsCard(), cellsAsk(dev("AA")), cellsAsk(null)];
state.data.battery_cells = {json.dumps(rows)};
state.cell = {{ id: "00000001", history: {json.dumps(history)} }};
cellDraw();
const asks = ["AA", "Rechargeable AA", "CR2032", "", "AAA"].map((x) => cellsAsk(dev(x)));
console.log(JSON.stringify([none, asks, cellsCard(), cellsField(dev("AA")), cellsEarly(dev("AA", "{A}")), cellsEarly(dev("AA")), boxes["#cellDlg"].innerHTML]));"""
    done = subprocess.run(["node", "-"], input=run, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    none, asks, card, field, early, no_early, dialog_html = json.loads(done.stdout)
    assert none == ["", False, False] and asks == [True, True, False, True, True]
    for html in (card, field, dialog_html):
        assert not re.search(r"undefined|null|NaN|<img>|<i>2", html)
    text = re.sub(r"<[^>]+>", " ", card)
    assert "1 ready · 1 to charge · 2 in use" in text and "Worn out, better retired" in text
    assert "Lasted 41 days, usually 90 days in &lt;img>." in text and "1 retired" in text
    assert "which left the network" in text and "Set 4" in text
    assert "Other sizes" in field and "Cell 5" not in field and "This device takes 2" in field
    assert "cEarly" in early and no_early == ""
    assert "2 older times" in dialog_html and dialog_html.count("41 days") >= 2


def test_every_place_that_records_a_change_asks_for_cells():
    js = {n: (WWW / f"js/{n}.js").read_text(encoding="utf-8") for n in ("actions", "batteryday", "device")}
    assert "cellsAsk(d)" in js["actions"] and "cellsAsk(d)" in js["batteryday"]
    # The device's own page has no "Battery replaced" in its head while the battery is fine: its card has it.
    card = js["device"][js["device"].index("const tabBattery") : js["device"].index("// Parent per routing scan")]
    assert card.count('data-act="battery-replaced"') == 2 and "cellsHere(d, reps)" in card and "cells-edit" in card
