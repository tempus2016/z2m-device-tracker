"""Bluetooth coverage per room and proxy advice (invented data only)."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import bluetooth as bt
import bt_coverage as bc
import pytest

WWW = Path(__file__).resolve().parents[1] / "z2m_tracker/app/www"
NOW = datetime(2026, 6, 10, 12, 0, tzinfo=timezone.utc).timestamp()
DAY = 86400
HALL, LOFT, STUDY = "F0:0D:CA:FE:10:01", "F0:0D:CA:FE:20:01", "F0:0D:CA:FE:30:01"
AREAS = {HALL: "Hall", LOFT: "Loft", STUDY: "Study"}


def ago(days: float) -> str:
    return datetime.fromtimestamp(NOW - days * DAY, tz=timezone.utc).isoformat(timespec="seconds")


def rx(**extra) -> dict:
    return {"name": "Sim", "type": "proxy", "online": True, "since": ago(30), "slots": 3, "free": 3, **extra}


def levels(*parts, days: int = 7) -> dict:
    """parts: (receiver, dBm or list of dBm, readings a day)."""
    out: dict = {}
    for back in range(days):
        day = bt._day(NOW - back * DAY)
        for source, values, n in parts:
            values = values if isinstance(values, list) else [values]
            for value in values:
                row = out.setdefault(day, {}).setdefault(source, {})
                row[str(value)] = row.get(str(value), 0) + n
    return out


def dev(n: int, area: str | None, stored: dict, choice: str | None = None) -> dict:
    return {"ieee": f"0xff42f00dcafe{n:04x}", "area": area, "levels": stored, "choice": choice}


def run(devices, receivers=None, areas=AREAS):
    return bc.coverage(devices, {HALL: rx(), LOFT: rx()} if receivers is None else receivers, areas, NOW)


def room(result, area):
    return next(r for r in result["rooms"] if r["area"] == area)


def kinds(result):
    return [a["kind"] for a in result["advice"]]


def test_readings_are_kept_for_a_week_and_never_changed_in_place():
    first = bc.add_level(None, NOW, HALL, -80.4)
    second = bc.add_level(first, NOW, HALL, -80)
    assert first == {"2026-06-10": {HALL: {"-80": 1}}} and second == {"2026-06-10": {HALL: {"-80": 2}}}
    later = bc.add_level(second, NOW + 7 * DAY, LOFT, -70)
    assert later == {"2026-06-17": {LOFT: {"-70": 1}}}
    assert bc.add_level("junk", NOW, HALL, -80) == first


def test_a_weak_room_gets_advice_and_a_good_one_does_not():
    weak = [dev(n, "Garage", levels((HALL, -90 - n, 50))) for n in range(3)]
    good = [dev(9, "Hall", levels((HALL, -60, 40), (LOFT, -70, 10)))]
    result = run(weak + good)
    assert result["verdict"] == "help" and kinds(result)[0] == "add"
    advice = result["advice"][0]
    assert (advice["area"], advice["n"], advice["level"], advice["source"]) == ("Garage", 3, -90, HALL)
    assert room(result, "Garage")["state"] == "weak" and room(result, "Hall")["state"] == "good"
    assert result["rooms"][0]["area"] == "Garage"


def test_the_middle_value_ignores_a_bad_spell():
    # A quarter of the readings are awful; the average would be about -73.
    row = run([dev(1, "Hall", levels((HALL, -60, 45), (HALL, -78, 15)))])["rooms"][0]["devices"][0]
    assert row["level"] == -60 and row["state"] == "good"


def test_a_room_with_a_receiver_or_a_single_device_reads_differently():
    two = [dev(n, "Loft", levels((LOFT, -92, 50))) for n in (1, 2)]
    advice = run(two)["advice"][0]
    assert advice["kind"] == "has_receiver" and advice["here"] == LOFT
    result = run([dev(1, "Garage", levels((HALL, -92, 50)))])
    assert kinds(result) == ["one_device"] and result["verdict"] == "single_weak"


def test_fine_says_so():
    result = run([dev(n, "Hall", levels((HALL, -60, 40), (LOFT, -70, 10))) for n in (1, 2)])
    assert result["verdict"] == "good" and result["advice"] == []


def test_no_advice_until_there_is_enough_data():
    result = run([dev(n, "Garage", levels((HALL, -95, 60), days=2)) for n in (1, 2)])
    assert result["verdict"] == "waiting" and result["advice"] == []
    assert result["ready_on"] == "2026-06-11"
    assert room(result, "Garage")["state"] == "few" and room(result, "Garage")["level"] is None
    # Three days, but too few readings: at 10 a day it never gets there, at 25 it does.
    assert run([dev(1, "Garage", levels((HALL, -95, 10), days=3))])["ready_on"] is None
    assert run([dev(1, "Garage", levels((HALL, -95, 25), days=3))])["ready_on"] == "2026-06-11"
    first_use = run([dev(1, "Garage", None)])
    assert first_use["verdict"] == "waiting" and first_use["readings"] == 0 and first_use["ready_on"] is None


def test_devices_that_move_or_are_left_out_count_in_no_room():
    swing = levels((HALL, [-55, -70, -95], 20))
    result = run([dev(1, "Garage", swing), dev(2, "Garage", levels((HALL, -95, 50)), "out")])
    assert [d["state"] for d in room(result, "Garage")["devices"]] == ["moves", "out"]
    assert room(result, "Garage")["state"] == "none"
    assert result["verdict"] == "no_devices" and result["advice"] == []
    # The user knows better.
    kept = run([dev(1, "Garage", swing, "in")])
    assert room(kept, "Garage")["devices"][0]["state"] == "good"


def test_no_area_is_its_own_line_without_placement_advice():
    result = run([dev(n, None, levels((HALL, -95, 50))) for n in (1, 2)] + [dev(3, "Hall", levels((HALL, -60, 50)))])
    assert result["rooms"][-1]["area"] is None and result["rooms"][-1]["state"] == "weak"
    assert not {"add", "one_device"} & set(kinds(result)) and result["verdict"] == "single_weak"


def test_one_receiver_only():
    many = [dev(n, "Hall", levels((HALL, -60, 50))) for n in range(6)]
    result = run(many)
    depends = next(a for a in result["advice"] if a["kind"] == "depends")
    assert depends["source"] == HALL and depends["n"] == 6
    assert room(result, "Hall")["state"] == "one"
    # With a single receiver that is no news, and a local adapter alone works.
    alone = run(many, {HALL: rx(type="adapter")})
    assert alone["advice"] == [] and room(alone, "Hall")["state"] == "good" and alone["verdict"] == "good"


def test_no_receivers_at_all():
    for receivers in ({}, None):
        result = bc.coverage([dev(1, "Hall", levels((HALL, -60, 50)))], receivers, {}, NOW)
        assert result["verdict"] == "no_receivers" and result["advice"] == []
    assert run([])["verdict"] == "no_devices"


def test_a_proxy_that_adds_nothing():
    devices = [dev(n, "Hall", levels((HALL, -60, 40), (LOFT, -65, 40))) for n in range(3)]
    three = {HALL: rx(), LOFT: rx(), STUDY: rx()}
    idle = [a for a in run(devices, three)["advice"] if a["kind"] == "idle"]
    assert [(a["source"], a["share"], a["slots"]) for a in idle] == [(STUDY, 0, 3)]
    for reason in (
        {"added": ago(3)},
        {"back": ago(2)},
        {"free": 2},
        {"free": 0},
        {"type": "adapter"},
        {"online": None},
    ):
        assert "idle" not in kinds(run(devices, {**three, STUDY: rx(**reason)})), reason
    # Another receiver has no connection left: the spare one is worth having.
    assert "idle" not in kinds(run(devices, {**three, HALL: rx(free=0)}))
    # It is there for a device that is still being learned.
    assert "idle" not in kinds(run([*devices, dev(9, "Study", levels((STUDY, -60, 5), days=1))], three))
    # Not a full week yet.
    short = [dev(n, "Hall", levels((HALL, -60, 60), days=4)) for n in range(3)]
    assert "idle" not in kinds(run(short, three))


def test_readings_through_an_offline_or_replaced_receiver_are_left_out():
    device = dev(1, "Garage", levels((LOFT, -60, 60), (HALL, -93, 40)))
    result = run([device], {HALL: rx(), LOFT: rx(online=False, since=ago(1))})
    row = result["rooms"][0]["devices"][0]
    assert result["away"] == [LOFT] and row["level"] == -93 and [h["source"] for h in row["heard"]] == [HALL]
    # A short restart changes nothing.
    restart = run([device], {HALL: rx(), LOFT: rx(online=False, since=ago(0.001))})
    assert restart["away"] == [] and restart["rooms"][0]["devices"][0]["level"] == -60
    # Gone from the list for good (another proxy took its place).
    assert run([device], {HALL: rx()})["rooms"][0]["devices"][0]["level"] == -93


def test_days_before_the_newest_receiver_are_left_out():
    device = dev(1, "Garage", levels((HALL, -95, 60)))
    result = run([device], {HALL: rx(), LOFT: rx(added=ago(1))})
    assert result["verdict"] == "waiting" and result["since"] == "2026-06-09" and result["days"] == 2


def test_a_renamed_proxy_keeps_its_readings():
    old, new = "F0:0D:CA:FE:00:E6", "F0:0D:CA:FE:00:E4"
    first = bt.update_receivers({}, {old: {"name": f"sim-proxy ({old})"}}, {}, set(), {}, NOW - 20 * DAY)
    moved = bt.update_receivers(first, {new: {"name": f"sim-proxy ({new})"}}, {}, set(), {}, NOW)
    assert set(moved) == {new} and moved[new]["was"] == [old] and moved[new]["added"] == first[old]["added"]
    result = run([dev(1, "Hall", levels((old, -70, 50)))], moved)
    assert result["rooms"][0]["devices"][0]["heard"][0]["source"] == new and result["verdict"] == "good"
    # And back again: never listed as its own earlier address.
    back = bt.update_receivers(moved, {old: {"name": f"sim-proxy ({old})"}}, {}, set(), {}, NOW + 60)
    assert back[old]["was"] == [new] and back[old]["added"] == first[old]["added"]


def test_a_long_absence_is_remembered_and_a_restart_is_not():
    rows = bt.update_receivers({}, {HALL: {"name": "a"}}, {}, set(), {}, NOW)
    off = bt.update_receivers(rows, {}, {}, set(), {}, NOW + 60)
    assert "back" not in bt.update_receivers(off, {HALL: {"name": "a"}}, {}, set(), {}, NOW + 120)[HALL]
    assert bt.update_receivers(off, {HALL: {"name": "a"}}, {}, set(), {}, NOW + 2 * DAY)[HALL]["back"]


def test_junk_in_the_stored_readings_is_ignored():
    junk = {"2026-06-10": {HALL: {"x": 3, "-60": "y"}, LOFT: 4}, "2026-06-09": []}
    assert run([dev(1, "Hall", junk)])["readings"] == 0


def test_a_receivers_area_comes_from_its_own_device_first():
    registry = [
        {"id": "s", "connections": [["bluetooth", HALL]], "area_id": "old"},
        {"id": "p", "connections": [["mac", "02:00:00:00:00:31"], ["bluetooth", HALL]], "area_id": "hall"},
        {"id": "a", "connections": [["bluetooth", LOFT]], "area_id": "loft"},
        {"id": "n", "connections": [["bluetooth", STUDY]], "area_id": None},
    ]
    found = bt.areas_by_address(registry, {"old": "Old", "hall": "Hall", "loft": "Loft"})
    assert found == {HALL: "Hall", "02:00:00:00:00:31": "Hall", LOFT: "Loft"}


# ------------------------------------------------------------------ tracker and routes


@pytest.fixture
def home(make_tracker, clock):
    tracker = make_tracker(["bluetooth"])
    key = "0xff42f00dcafe0001"
    tracker.apply_device_list(
        "bluetooth", [{"ieee_address": key, "friendly_name": "Sim Shed Temp", "type": "EndDevice"}]
    )
    return tracker, key


def test_the_tracker_collects_and_answers(home, clock):
    tracker, key = home
    tracker.set_bluetooth_receivers({HALL: {"name": "Sim Hall"}}, {}, {HALL}, {}, clock.now, True, True)
    tracker.data["devices"][key]["area"] = "Shed"
    for _ in range(3):
        for _ in range(40):
            tracker.set_bluetooth(key, "F0:0D:CA:FE:00:01", HALL, "Sim Hall", -94, clock.now)
        tracker.set_bluetooth(key, "F0:0D:CA:FE:00:01", HALL, "Sim Hall", None, clock.now)
        clock.advance(days=1)
    result = tracker.bt_coverage_view()
    assert result["readings"] == 120 and kinds(result) == ["one_device"]
    # Not in the page data: only the card's own request gives it.
    item = next(d for d in json.loads(tracker.snapshot_json())["devices"] if d["ieee"] == key)
    assert "levels" not in item["bluetooth"] and item["heard_by"]
    assert tracker.set_bt_place(key, "out") and tracker.bt_coverage_view()["verdict"] == "no_devices"
    assert tracker.set_bt_place(key, "auto") and "bt_place" not in tracker.data["devices"][key]
    assert not tracker.set_bt_place("0xff42f00dcafe9999", "out") and not tracker.set_bt_place(key, "maybe")


def test_only_with_bluetooth(tracker):
    assert tracker.bt_coverage_view() is None


def test_the_route_checks_what_it_is_given(home, monkeypatch):
    import main  # noqa: F401 - the routes read the state main builds, so main loads first
    import routes_devices as routes

    tracker, key = home
    monkeypatch.setattr(routes, "tracker", tracker)
    assert routes._post_bluetooth_place({"choice": "out"}, key)[0] == 200
    assert routes._post_bluetooth_place({"choice": ["out"]}, key)[0] == 400
    assert routes._post_bluetooth_place({}, key)[0] == 400
    assert routes._post_bluetooth_place({"choice": "out"}, "0xf00dcafe00000001")[0] == 404


# ------------------------------------------------------------------ page


def test_the_page_has_every_text():
    english = json.loads((WWW / "i18n/en.json").read_text(encoding="utf-8"))
    script = (WWW / "js/btcoverage.js").read_text(encoding="utf-8")
    wanted = re.findall(r'"(btcov\.[a-z_.]+)"', script)
    verdicts = re.findall(r"(\w+): \[", re.search(r"BC_TONE = \{(.*)\};", script).group(1))
    advice = re.findall(r"(\w+): ", re.search(r"BC_ICON = \{(.*)\};", script).group(1))
    states = re.findall(r"(\w+): ", re.search(r"BC_PILL = \{(.*)\};", script).group(1))
    for group, names in (("v", verdicts), ("advice", advice)):
        wanted += [f"btcov.{group}.{n}{end}" for n in names for end in ("", "_text")]
    wanted += [f"btcov.room.{s}" for s in states]
    assert len(verdicts) == 7 and len(advice) == 5 and len(states) == 6
    assert [k for k in wanted if k not in english] == []


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_the_card_draws_every_case_with_names_escaped():
    swing = levels((HALL, [-55, -70, -95], 20))
    devices = [dev(n, "<i>Garage", levels((HALL, -91, 50))) for n in (1, 2)]
    devices += [dev(3, None, None), dev(4, "Hall", swing), dev(5, "Hall", levels((LOFT, -60, 50)), "out")]
    devices += [dev(6, "Loft", levels((LOFT, -92, 50)))]
    cases = [run(devices), run(devices, {HALL: rx()}), run([]), run(devices, {}), run([dev(1, "Hall", None)])]
    cases.append(
        run(
            [dev(n, "Hall", levels((HALL, -60, 40), (LOFT, -65, 40))) for n in range(3)],
            {HALL: rx(), LOFT: rx(), STUDY: rx()},
        )
    )
    stubs = f"""
const TX = {(WWW / "i18n/en.json").read_text(encoding="utf-8")};
const esc = (s) => String(s ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
const fill = (s, v) => s.replace(/\\{{(\\w+)\\}}/g, (m, k) => (v && k in v ? String(v[k] ?? "") : m));
const text = (k, v) => {{ const x = TX[k]; if (x === undefined) throw new Error(k); return typeof x === "object" ? (v.n === 1 ? x.one : x.other) : x; }};
const t = (k, v) => fill(text(k, v), v), th = (k, v) => fill(esc(text(k, v)), v);
const ic = (n) => `[${{n}}]`, devLink = (i) => `<a>${{esc(i)}}</a>`, listOf = (l) => l.join(", "), fmtDate = (d) => d.slice(0, 10);
const nameOf = () => "<b>Sim", btRxName = () => "<b>Proxy", dbmBars = () => "", BT_DBM = [], actions = {{}}, state = {{ byIeee: new Map() }};
"""
    script = (WWW / "js/btcoverage.js").read_text(encoding="utf-8")
    draw = f"""
const out = {json.dumps(cases)}.map((c) => {{ BTC.res = c; c.rooms.forEach((r) => BTC.open.add(r.area ?? "")); return bcBody(c); }});
console.log(JSON.stringify(out));"""
    done = subprocess.run(["node", "-"], input=stubs + script + draw, capture_output=True, text=True, check=True)
    pages = json.loads(done.stdout)
    for page in pages:
        assert "undefined" not in page and "null" not in page and "NaN" not in page
        assert "<b>Sim" not in page and "<b>Proxy" not in page and "<i>Garage" not in page
        assert not re.search(r"\{\w+\}", page)
    assert "all heard at -91 dBm or worse" in pages[0] and "No area set" in pages[0]
    assert 'data-choice="in"' in pages[0] and 'data-choice="auto"' in pages[0]
    assert "is your only receiver" in pages[1]
    assert "used it for 0 %" in pages[5] and "It also gives 3 connections" in pages[5]
