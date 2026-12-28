"""Freezer and fridge watch: what the hourly averages say about a sensor the user put in one."""

from __future__ import annotations

import json
import random
import shutil
import subprocess
from pathlib import Path

import cold_watch
import health
import pytest
import settings_file
import sources
from conftest import START, send, z2m_device

HOUR = 3600
DAY = 86400
PROBE = "0xf00dcafe00000c01"
SPARE = "0xf00dcafe00000c02"
FREEZER = {"kind": "freezer", "limit": None}
FRIDGE = {"kind": "fridge", "limit": None}
NOW = START // HOUR * HOUR + 1800


def rows(values, end: float = NOW) -> list[list]:
    """One row an hour, the last one in the running hour. None leaves the hour out."""
    last = int(end // HOUR * HOUR)
    first = last - (len(values) - 1) * HOUR
    return [[first + n * HOUR, v * 2, 2] for n, v in enumerate(values) if v is not None]


def steady(hours: int, level: float, seed: int = 1, noise: float = 0.4) -> list[float]:
    dice = random.Random(seed)
    return [level + dice.uniform(-noise, noise) for _ in range(hours)]


def state(mark, values, now: float = NOW) -> dict:
    return cold_watch.assess(mark, rows(values), now)


# ------------------------------------------------------------------ pure


def test_a_normal_fortnight_is_ok_defrosts_and_door_openings_included():
    values = steady(330, -18)
    for hour in range(5, 329, 12):
        values[hour] = -9  # a defrost
        values[hour + 1] = -13
    for end in range(250, 330):
        found = state(FREEZER, values[:end])
        assert found["state"] == "ok", end
    assert found["normal"] == pytest.approx(-18, abs=0.3)


@pytest.mark.parametrize(("mark", "limit"), [(FREEZER, -12), (FRIDGE, 8)])
def test_the_limit_works_without_any_history(mark, limit):
    assert state(mark, [limit - 3] * 3)["state"] == "learning"
    # The first hour may have started below the limit, so it doesn't count: half an hour here, 2.5 there.
    assert state(mark, [limit - 3, limit + 1, limit + 1])["state"] == "learning"
    found = state(mark, [limit - 3, limit + 1, limit + 1, limit + 1, limit + 1])
    assert found["state"] == "limit" and found["seconds"] >= 2 * HOUR and found["limit"] == limit


def test_two_hours_means_two_hours():
    three = [-15, -10, -10, -10]
    assert cold_watch.assess(FREEZER, rows(three), NOW)["state"] == "learning"  # 1.5 h known
    assert cold_watch.assess(FREEZER, rows(three), NOW + 1800)["seconds"] == 2 * HOUR


def test_your_own_limit_replaces_the_default():
    warm = [6] * 5
    assert state(FRIDGE, warm)["state"] == "learning"
    found = state({"kind": "fridge", "limit": 5.0}, warm)
    assert found["state"] == "limit" and found["own_limit"]


def test_well_above_its_own_normal_but_under_the_limit():
    values = steady(300, 3)
    assert state(FRIDGE, [*values, 6, 6, 6, 6])["state"] == "ok"
    found = state(FRIDGE, [*values, 6, 6, 6, 6, 6, 6])
    assert found["state"] == "warm" and found["seconds"] >= 4 * HOUR and found["normal"] == pytest.approx(3, abs=0.2)
    # Still said after three days, and the new normal after most of a fortnight.
    assert state(FRIDGE, [*values, *[6] * 72])["state"] == "warm"
    assert state(FRIDGE, [*values[:80], *[6] * 256])["state"] == "ok"


def test_a_restless_fridge_needs_a_bigger_step():
    values = [2 if n % 24 < 12 else 5 for n in range(312)]
    assert state(FRIDGE, [*values, *[6.4] * 6])["state"] == "ok"


def test_creeping_up_is_not_a_jump():
    assert state(FREEZER, [-20 + n * 4 / 335 for n in range(336)])["state"] == "creep"
    assert state(FREEZER, [-20 + n * 1 / 335 for n in range(336)])["state"] == "ok"
    for jump in range(12, 336, 12):
        assert state(FREEZER, [*[-20] * jump, *[-17.5] * (336 - jump)])["state"] == "ok", jump


def test_hours_before_it_went_in_are_not_its_normal():
    shelf = [21.0] * 200
    found = state(FREEZER, [*shelf, *steady(72, -18)])
    assert found["state"] == "learning" and found["days"] <= 4
    # Out of the freezer and into the fridge: -18 is not a fridge's normal.
    assert state(FRIDGE, [*steady(200, -18), *steady(48, 4)])["state"] == "learning"


def test_silence_is_not_fine():
    assert cold_watch.assess(FREEZER, None, NOW)["state"] == "silent"
    values = steady(300, -18)
    assert state(FREEZER, [*values, *[None] * 6])["state"] == "ok"
    found = state(FREEZER, [*values, *[None] * 7])
    assert found["state"] == "silent" and found["last"] == NOW // HOUR * HOUR - 6 * HOUR


def test_hours_that_were_not_heard_do_not_count_as_warm():
    assert state(FREEZER, [-5, *[None] * 7, -5])["state"] == "learning"
    # A sensor that reports every few hours still counts.
    assert state(FREEZER, [-5, None, None, -5, None, -5])["state"] == "limit"


@pytest.mark.parametrize(
    ("values", "kind"),
    [
        (steady(60, -18), "freezer"),
        (steady(60, 4), "fridge"),
        (steady(60, 21), None),
        (steady(20, 4), None),
        ([4 + 5 * (n % 24 > 12) for n in range(60)], None),
        ([-18] * 50 + [20], None),
    ],
)
def test_suggested_only_when_steadily_cold(values, kind):
    assert cold_watch.suggest(rows(values), NOW) == kind


@pytest.mark.parametrize("raw", [None, [], [[1]], [["x"] * 3] * 30, [[1, 2, 0]] * 30, "x"])
def test_a_damaged_history_never_breaks_it(raw):
    assert cold_watch.suggest(raw, NOW) is None
    assert cold_watch.assess(FREEZER, raw, NOW)["state"] == "silent"


def test_marks_are_checked():
    assert cold_watch.check("", 5) == (None, None)
    assert cold_watch.check("fridge", 6.04) == ({"kind": "fridge", "limit": 6.0}, None)
    for kind, limit in (("oven", None), (["freezer"], None), ("freezer", 5), ("fridge", "6"), ("fridge", float("nan"))):
        assert cold_watch.check(kind, limit)[1]
    assert cold_watch.clean({"kind": "freezer", "limit": 99}) == FREEZER
    assert cold_watch.clean({"kind": ["freezer"]}) is None


def test_both_scales_are_written():
    assert cold_watch.degrees(-12.0) == "-12 °C (10 °F)" and cold_watch.step(2.5) == "2.5 °C (4.5 °F)"


# ------------------------------------------------------------------ in the tracker


def _home(make_tracker, clock, values, options=None):
    tracker = make_tracker(options=options or {})
    send(tracker, "bridge/state", "online")
    send(tracker, "bridge/devices", [z2m_device(PROBE, "Sim Probe"), z2m_device(SPARE, "Sim Spare")])
    tracker.metrics.series.setdefault(PROBE, {})["clim"] = {"temperature": rows(values, clock.now)}
    tracker.metrics._touch(PROBE)
    return tracker


def flagged(tracker) -> list[dict]:
    tracker.evaluate_health()
    return [i for i in tracker.issues if i["kind"] == "cold_storage"]


def page(tracker, ieee: str = PROBE) -> dict:
    return next(d for d in json.loads(tracker.snapshot_json())["devices"] if d["ieee"] == ieee)


def test_nothing_is_watched_until_the_user_says_so(make_tracker, clock):
    tracker = _home(make_tracker, clock, [*steady(60, -18)])
    assert page(tracker)["cold"] == {"suggest": "freezer"}
    assert "cold" not in page(tracker, SPARE)
    tracker.metrics.series[PROBE]["clim"]["temperature"] = rows([-2] * 9, clock.now)
    assert flagged(tracker) == []


def test_messages_feed_it_and_each_stage_is_its_own_problem(make_tracker, clock):
    tracker = _home(make_tracker, clock, steady(300, -18))
    assert tracker.set_cold(PROBE, "freezer") == {"ok": True}
    assert flagged(tracker) == [] and page(tracker)["cold"]["state"] == "ok"
    keys = []
    for value in [-13.5] * 6 + [-6] * 4:
        clock.advance(hours=1)
        send(tracker, "Sim Probe", {"temperature": value})
        keys += [i["key"] for i in flagged(tracker) if i["key"] not in keys]
    assert keys == [f"cold_storage:{PROBE}:warm", f"cold_storage:{PROBE}:limit"]
    (issue,) = flagged(tracker)
    assert issue["severity"] == "warning" and issue["msg"] == "cold_limit_freezer"
    assert issue["title"] == "Freezer too warm" and issue["detail"].startswith(
        "-6 °C (21 °F), above the limit of -12 °C"
    )
    assert tracker.set_cold(PROBE, "")["ok"] and flagged(tracker) == []


def test_silence_is_shown_after_shepherd_itself_listened_long_enough(make_tracker, clock):
    tracker = _home(make_tracker, clock, [*steady(300, -18), *[None] * 10])
    tracker.set_cold(PROBE, "freezer")
    assert page(tracker)["cold"]["state"] == "silent"
    assert flagged(tracker) == []
    clock.advance(hours=7)
    (issue,) = flagged(tracker)
    assert issue["msg"] == "cold_silent_freezer"
    send(tracker, "bridge/state", "offline")
    assert flagged(tracker) == []


def test_offline_says_it_already_unless_that_check_is_off(make_tracker, clock):
    for options, expected in (({"offline_alert_minutes": 0}, 0), ({"disabled_checks": ["offline"]}, 1)):
        tracker = _home(make_tracker, clock, [*steady(300, -18)], options)
        tracker.set_cold(PROBE, "freezer")
        send(tracker, "Sim Probe/availability", "offline")
        clock.advance(hours=9)
        assert len(flagged(tracker)) == expected


def test_a_stored_sensor_is_not_checked_and_the_page_says_so(make_tracker, clock):
    tracker = _home(make_tracker, clock, [-2] * 9)
    tracker.set_cold(PROBE, "freezer")
    assert flagged(tracker)
    tracker.set_stored([PROBE], True)
    assert flagged(tracker) == [] and page(tracker)["cold"]["state"] == "resting"


def test_the_mark_is_saved_exported_and_moves_to_a_replacement(make_tracker, clock):
    tracker = _home(make_tracker, clock, steady(60, 4))
    tracker.set_cold(PROBE, "fridge", 6)
    mark = {"kind": "fridge", "limit": 6.0}
    tracker.save(force=True)
    again = make_tracker()
    again.load()
    assert again.data["devices"][PROBE]["cold_watch"] == mark
    entry = tracker.settings_export()["devices"][PROBE]
    assert entry["cold_watch"] == mark
    clean, errors = settings_file._clean_device(entry)
    assert not errors and clean["details"]["cold_watch"] == mark
    assert "cold_watch" in tracker.carry_over(PROBE, SPARE, True, True)
    assert tracker.data["devices"][SPARE]["cold_watch"] == mark
    assert "cold_watch" not in tracker.data["devices"][PROBE]


def test_route(make_tracker, clock, monkeypatch):
    import main  # noqa: F401 - first: the route modules import from it
    import routes_devices

    tracker = _home(make_tracker, clock, steady(60, -18))
    monkeypatch.setattr(routes_devices, "tracker", tracker)
    post = routes_devices._post_cold
    assert post({"kind": "freezer", "limit": -15}, PROBE)[0] == 200
    assert page(tracker)["cold"]["limit"] == -15
    assert post({"kind": "freezer", "limit": 20}, PROBE)[0] == 400
    assert post({"kind": "freezer"}, "0xf00dcafe0000ffff")[0] == 404
    assert post({"kind": ""}, PROBE)[0] == 200 and "suggest" in page(tracker)["cold"]


def test_not_notifying_by_default_and_only_where_temperatures_are_read():
    assert ("cold_storage", False) in [(c[0], c[3]) for c in health.CHECKS]
    assert "cold_storage" not in health.ALERT_KINDS
    assert {k for k, s in sources.REGISTRY.items() if "cold_storage" not in s.unused_checks} == {"z2m", "zha"}


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_the_card_draws_with_the_ignored_checks_as_the_server_sends_them():
    """They come as {kind: until}, not as a list: the whole device page failed on that."""
    source = (Path(health.__file__).parent / "www/js/device.js").read_text(encoding="utf-8")
    part = source[source.index("  const coldRow = (d)") : source.index("  // How long the door of a contact sensor")]
    core = (Path(health.__file__).parent / "www/js/core.js").read_text(encoding="utf-8")
    kinds = next(line for line in core.splitlines() if "const ignoredKinds = " in line)
    cold = {"kind": "fridge", "limit": 8, "own_limit": False, "state": "limit", "value": 18.8, "last": 1, "seconds": 9}
    cold.update(normal=None, days=0, need_days=5)
    mutes = [{}, {"cold_storage": None}, {"cold_storage": "2999-01-01T00:00:00+00:00"}]
    mutes += [{"cold_storage": "2020-01-01T00:00:00+00:00"}, {"offline": None}]
    cases = [{"ieee": "0xf00dcafe00000001", "status": "active", "muted": m, "cold": cold} for m in mutes]
    script = (
        "const esc=String,t=(k)=>k,th=t,ic=()=>'',span=String,num1=String,degBoth=String,relTime=String;"
        "const kv=(rows)=>rows.map(String).join();"
        "const state={data:{options:{notify_checks:[]}}};"
        f"{kinds}{part}process.stdout.write(JSON.stringify({json.dumps(cases)}.map(coldBody)));"
    )
    out = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True).stdout  # noqa: S603, S607
    assert ["cold.alerts.muted" in html for html in json.loads(out)] == [False, True, True, False, False]
