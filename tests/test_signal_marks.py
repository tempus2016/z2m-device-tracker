"""Interference log: what a mark is compared with, when an effect is clear, the store and the routes."""

from __future__ import annotations

import json
import random
import re
import shutil
import subprocess
from pathlib import Path

import pytest
import signal_marks as sm
from conftest import START, coordinator, send, z2m_device
from metrics import LQI_FINE_KEEP, Metrics

WWW = Path(__file__).resolve().parents[1] / "z2m_tracker" / "app" / "www"
NOW = START  # 12:00 UTC
HOUR, DAY = sm.HOUR, sm.DAY
IEEES = [f"0xf00dcafe000d{i:04x}" for i in range(8)]


def mark(start, end=None, lasting=False, label="Microwave", key="a" * 12, **extra):
    return {"id": key, "label": label, "start": start, "end": end, "lasting": lasting, **extra}


def rows(step, first, last, value, noise=3, seed=1, ieees=IEEES):
    """value(ieee index, time) at every step, with some noise."""
    rng = random.Random(seed)
    return {
        ieee: [[at, value(i, at) + rng.uniform(-noise, noise), 1] for at in range(int(first), int(last), step)]
        for i, ieee in enumerate(ieees)
    }


def series(minutes=None, hours=None, days=None):
    return {"minutes": minutes or {}, "hours": hours or {}, "days": days or {}}


def minutes_with(drop, start, end, **kw):
    return rows(60, NOW - 12 * HOUR, NOW, lambda i, at: 100 + 10 * i - (drop if start <= at < end else 0), **kw)


# ------------------------------------------------------------------ judging


def test_a_short_period_uses_minutes_and_says_who_was_hit():
    start, end = NOW - HOUR, NOW - HOUR + 600
    out = sm.judge(mark(start, end), series(minutes_with(30, start, end)), [start + 5, start - 4000], [], NOW)
    assert (out["verdict"], out["way"]) == ("lower", "minutes")
    assert out["shift"] == pytest.approx(-30, abs=2) and out["ordinary"] < 3
    assert (out["devices"], out["lower"], out["lower_usual"], out["higher"]) == (8, 8, 0, 0)
    assert out["drops"] == 1 and out["compared"] == sm.MAX_CONTROLS and len(out["worst"]) == 8
    assert out["worst"][0]["before"] - out["worst"][0]["after"] >= 28


def test_nothing_happening_is_no_clear_effect():
    start, end = NOW - HOUR, NOW - HOUR + 600
    out = sm.judge(mark(start, end), series(minutes_with(0, start, end)), [], [], NOW)
    assert out["verdict"] == "unclear" and out["worst"] == []


def test_a_small_but_steady_shift_is_not_called_clear():
    start, end = NOW - HOUR, NOW - HOUR + 600
    out = sm.judge(mark(start, end), series(minutes_with(4, start, end, noise=0)), [], [], NOW)
    assert out["verdict"] == "unclear" and out["shift"] == -4 and out["ordinary"] == 0


def test_chance_alone_is_seldom_called_clear():
    """A network whose level wanders as a whole: marks on nothing must rarely come out clear."""
    clear = 0
    for seed in range(200):
        rng = random.Random(seed)
        wander = {h: rng.gauss(0, 8) for h in range(int(NOW - 10 * DAY) // HOUR, int(NOW) // HOUR)}
        hours = rows(HOUR, NOW - 10 * DAY, NOW, lambda i, at, w=wander: 120 + w[at // HOUR], seed=seed)
        out = sm.judge(mark(NOW - 5 * HOUR, NOW - HOUR), series(hours=hours), [], [], NOW)
        assert out["way"] == "hours"
        clear += out["verdict"] != "unclear"
    assert clear <= 20  # one in ten


def test_a_daily_dip_at_that_hour_is_ordinary():
    def value(i, at):
        return 120 - (40 if (at // HOUR) % 24 in (8, 9, 10, 11) else 0)

    hours = rows(HOUR, NOW - 10 * DAY, NOW, value)
    out = sm.judge(mark(NOW - 4 * HOUR, NOW), series(hours=hours), [], [], NOW)
    assert (out["verdict"], out["way"], out["days"]) == ("unclear", "hours", 7)


def test_hours_leave_out_other_marked_periods_and_count_drop_outs():
    a, b = NOW - 4 * HOUR, NOW
    other = [mark(a - k * DAY, b - k * DAY, key=f"{k:012x}") for k in (1, 2)]

    def value(i, at):
        return 120 - (40 if at >= a or any(m["start"] <= at < m["end"] for m in other) else 0)

    hours = rows(HOUR, NOW - 10 * DAY, NOW, value)
    drops = [a + 10, a + 20, a - DAY + 10, a - 3 * DAY + 10]
    out = sm.judge(mark(a, b), series(hours=hours), drops, other, NOW)
    assert out["verdict"] == "lower" and out["days"] == 5
    assert (out["drops"], out["drops_usual"]) == (2, 0.2)
    # Without knowing about them, the marked days swell the ordinary variation.
    assert sm.judge(mark(a, b), series(hours=hours), drops, [], NOW)["ordinary"] > out["ordinary"]


def test_a_short_period_without_minutes_falls_back_to_whole_hours():
    hours = rows(HOUR, NOW - 10 * DAY, NOW, lambda i, at: 120 - (30 if at == NOW - 2 * HOUR else 0))
    whole = sm.judge(mark(NOW - 2 * HOUR - 60, NOW - HOUR + 60), series(hours=hours), [], [], NOW)
    assert (whole["verdict"], whole["way"]) == ("lower", "hours")
    part = sm.judge(mark(NOW - 2 * HOUR + 60, NOW - HOUR), series(hours=hours), [], [], NOW)
    assert part == {"verdict": "few", "why": "short"}


def test_too_little_to_go_on_says_why():
    two = rows(HOUR, NOW - 10 * DAY, NOW, lambda i, at: 100, ieees=IEEES[:2])
    young = rows(HOUR, NOW - 2 * DAY, NOW, lambda i, at: 100)
    period = mark(NOW - 5 * HOUR, NOW)
    assert sm.judge(period, series(hours=two), [], [], NOW) == {"verdict": "few", "why": "devices"}
    assert sm.judge(period, series(hours=young), [], [], NOW) == {"verdict": "few", "why": "history"}
    days = rows(DAY, NOW // DAY * DAY - 60 * DAY, NOW, lambda i, at: 100)
    assert sm.judge(mark(NOW - HOUR, lasting=True), series(days=days), [], [], NOW)["why"] == "wait"
    assert sm.judge(mark(NOW - 5 * HOUR, NOW), series(), [], [], NOW)["why"] == "devices"


def test_a_change_that_stays_is_judged_by_whole_days():
    day = NOW // DAY * DAY
    start = day - 9 * DAY + 5 * HOUR
    days = rows(DAY, day - 80 * DAY, NOW, lambda i, at: 100 + (25 if at > start else 0))
    late = sm.judge(mark(start, lasting=True), series(days=days), [], [], NOW)
    assert (late["verdict"], late["way"], late["days"]) == ("higher", "days", 7)
    assert late["shift"] == pytest.approx(25, abs=3) and late["compared"] >= sm.MIN_CONTROLS
    early = sm.judge(mark(start, lasting=True), series(days=days), [], [], start + 2 * DAY)
    assert early["days"] == 1 and early["verdict"] == "higher"
    # A period of more than two days works the same way, up to its end.
    long = sm.judge(mark(start, start + 4 * DAY), series(days=days), [], [], NOW)
    assert (long["way"], long["days"]) == ("days", 3)
    assert not sm.is_final(mark(start, lasting=True), start + 6 * DAY)
    assert sm.is_final(mark(start, lasting=True), start + 8 * DAY)


def test_marks_at_the_same_time_are_named():
    micro = mark(NOW - 3 * HOUR, NOW - 2 * HOUR)
    kettle = mark(NOW - 2.5 * HOUR, None, label="Kettle", key="b" * 12)
    point = mark(NOW - DAY, lasting=True, label="Access point", key="c" * 12)
    assert sm.together(micro, [kettle, point], NOW) == ["Kettle", "Access point"]
    assert sm.together(point, [micro, kettle], NOW) == []
    # Compared with the minutes just before it, a change from yesterday is on both sides. One just made isn't.
    assert sm.together(micro, [kettle, point], NOW, "minutes") == ["Kettle"]
    fresh = {**point, "start": micro["start"] - 600}
    assert sm.together(micro, [fresh], NOW, "minutes") == ["Access point"]


def test_repeats_are_counted_by_name():
    marks = [mark(i, i + 60, key=f"{i:012x}", label=label) for i, label in enumerate(["Oven", "oven", "OVEN", "One"])]
    verdicts = ["lower", "unclear", "few", "lower"]
    out = sm.repeats(marks, {m["id"]: {"verdict": v} for m, v in zip(marks, verdicts, strict=True)})
    assert out == [{"label": "OVEN", "marks": 3, "judged": 2, "lower": 1, "higher": 0}]


@pytest.mark.parametrize(
    ("given", "ok"),
    [
        (("Oven", None, None, False), True),
        (("Oven", NOW - 600, NOW, False), True),
        (("  ", None, None, False), False),
        ((5, None, None, False), False),
        (("Oven", NOW + 600, None, False), False),
        (("Oven", NOW - 600, NOW + 600, False), False),
        (("Oven", NOW - 600, NOW - 580, False), False),
        (("Oven", float("nan"), None, False), False),
        (("Oven", True, None, False), False),
        (("Oven", NOW - 61 * DAY, None, True), False),
        (("Oven", NOW - 40 * DAY, None, False), False),
        (("Oven", NOW - 40 * DAY, None, True), True),
    ],
)
def test_what_can_be_marked(given, ok):
    made, error = sm.check(*given, NOW)
    assert (made is not None) is ok and (error is None) is ok


def test_clean_keeps_only_what_is_sound():
    good = mark(NOW - 600, NOW, results={"zigbee2mqtt": {"verdict": "few", "why": "devices"}})
    bad = [None, {}, mark("x"), mark(5, 4, key="d" * 12), mark(5, key="<b>"), dict(good)]
    assert sm.clean([good, *bad]) == [good]
    assert sm.clean({"a": 1}) == []
    broken = sm.clean([{**good, "results": {"n": {"verdict": "lower"}, "m": {"verdict": "few", "why": "<b>"}}}])
    assert broken[0]["results"] == {}
    many = [mark(i, i + 60, key=f"{i:012x}") for i in range(100)]
    assert len(sm.clean(many)) == sm.MAX_MARKS


# ------------------------------------------------------------------ store and routes


def test_minute_readings_are_kept_for_a_while_and_not_saved(tmp_path):
    store = Metrics(str(tmp_path / "m.json"))
    for at in range(int(NOW), int(NOW) + 20 * HOUR, 30):
        store.add_lqi_fine(IEEES[0], 100, at)
    store.add_lqi_fine(IEEES[0], float("nan"), NOW)
    found = store.signal_rows([IEEES[0], IEEES[1]])["minutes"]
    assert found[IEEES[0]][-1][1:] == [200, 2] and found[IEEES[1]] == []
    assert LQI_FINE_KEEP / 60 <= len(found[IEEES[0]]) <= LQI_FINE_KEEP / 60 + 61
    assert store.series == {}
    store.forget(IEEES[0])
    assert store.signal_rows(IEEES[:1])["minutes"][IEEES[0]] == []


@pytest.fixture
def home(tracker):
    send(tracker, "bridge/devices", [coordinator(), *(z2m_device(x, f"Sim {i}") for i, x in enumerate(IEEES[:4]))])
    return tracker


def run_home(tracker, clock, minutes, lqi):
    for _ in range(minutes):
        clock.advance(60)
        for i in range(4):
            send(tracker, f"Sim {i}", {"linkquality": lqi + i, "counter": clock.now})


def test_a_mark_from_start_to_result(home, clock):
    run_home(home, clock, 150, 120)
    assert home.add_signal_mark("Microwave on")["ok"]
    assert not home.add_signal_mark("microwave ON")["ok"]  # still going
    run_home(home, clock, 10, 70)
    going = home.signal_marks_view("zigbee2mqtt")["marks"][0]
    assert not going["final"] and going["result"]["verdict"] == "lower"
    assert home.end_signal_mark(going["id"])["ok"] and not home.end_signal_mark(going["id"])["ok"]
    done = home.signal_marks_view("zigbee2mqtt")["marks"][0]
    assert done["final"] and done["result"]["shift"] <= -45 and len(done["result"]["worst"]) == 4
    # The stored result outlives the readings, a restart and a restore; a forgotten device leaves it.
    backup = json.loads(home.backup())
    home.data["signal_marks"] = []
    home.metrics._fine.clear()
    assert home.restore(backup)["ok"]
    assert home.signal_marks_view("zigbee2mqtt")["marks"][0]["result"] == done["result"]
    home.data["devices"].pop(IEEES[0])
    assert len(home.signal_marks_view("zigbee2mqtt")["marks"][0]["result"]["worst"]) == 3
    assert home.chart_marks(clock.now - DAY, clock.now)[0]["label"] == "Microwave on"
    assert home.chart_marks(clock.now - 2 * DAY, clock.now - DAY) == []
    assert home.delete_signal_mark(done["id"])["ok"] and not home.delete_signal_mark(done["id"])["ok"]
    assert home.signal_marks_view("zigbee2mqtt")["marks"] == []


def test_a_repeated_message_adds_no_minute_reading(home, clock):
    home.handle_message("zigbee2mqtt", "zigbee2mqtt/Sim 0", b'{"linkquality": 90}', retained=True)
    assert IEEES[0] not in home.metrics._fine
    send(home, "Sim 0", {"linkquality": 90, "counter": 2})
    assert IEEES[0] in home.metrics._fine


def test_a_lasting_mark_settles_by_itself_and_a_load_keeps_it(home, clock, make_tracker):
    assert home.add_signal_mark("New access point", None, None, True)["ok"]
    assert not home.settle_marks(clock.now + 6 * DAY)
    assert home.settle_marks(clock.now + 9 * DAY) and not home.settle_marks(clock.now + 9 * DAY)
    home.save(force=True)
    again = make_tracker()
    again.load()
    assert again.data["signal_marks"] == home.data["signal_marks"]


def test_the_log_is_bounded(home):
    for i in range(sm.MAX_MARKS):
        assert home.add_signal_mark(f"Mark {i}", None, None, True)["ok"]
    assert not home.add_signal_mark("One more")["ok"]


def test_only_zigbee_networks_have_a_log(make_tracker):
    tracker = make_tracker(["zigbee2mqtt", "zha", "matter", "wifi"])
    assert tracker.signal_marks_view("zha") is not None
    assert all(tracker.signal_marks_view(net) is None for net in ("matter", "wifi", "nope"))


def test_routes(home, monkeypatch):
    import main  # noqa: F401 - the route modules read the state main builds, so main loads first
    import routes_network as routes

    monkeypatch.setattr(routes, "tracker", home)
    status, out = routes._post_signal_mark({"label": "Oven"}, "")
    assert status == 200
    assert routes._post_signal_mark({"label": ""}, "")[0] == 400
    assert routes._post_signal_mark({"label": "x", "start": "soon"}, "")[0] == 400
    assert routes._post_signal_mark_end({"id": out["id"]}, "")[0] == 200
    assert routes._post_signal_mark_end({"id": out["id"]}, "")[0] == 409
    assert routes._post_signal_mark_delete({"id": out["id"]}, "")[0] == 200
    assert routes._post_signal_mark_delete({}, "")[0] == 404


# ------------------------------------------------------------------ page


def test_the_page_has_a_text_for_every_answer():
    english = json.loads((WWW / "i18n/en.json").read_text(encoding="utf-8"))
    script = (WWW / "js/marks.js").read_text(encoding="utf-8")
    wanted = [f"marks.v.{v}" for v in sm.VERDICTS if v != "few"]
    wanted += [f"marks.few.{w}" for w in sm.REASONS] + [f"marks.way.{w}" for w in sm.WAYS]
    wanted += re.findall(r'"(marks\.[a-z_.]+)"', script)
    assert [k for k in wanted if k not in english] == []


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_the_form_checks_the_times():
    script = (WWW / "js/marks.js").read_text(encoding="utf-8")
    code = script[script.index("  const slogEpoch") : script.index("  const slogForm")]
    form = {"label": "Oven", "lasting": False, "start": "", "end": ""}
    cases = [
        {},
        {"label": " "},
        {"start": "2999-01-01T10:00"},
        {"start": "2026-06-01T10:00", "end": "2026-06-01T10:00"},
    ]
    cases += [{"start": "2026-06-01T10:00", "end": "2026-06-01T10:05"}]
    given = json.dumps([{**form, **c} for c in cases])
    run = f"{code}\nconsole.log(JSON.stringify({given}.map((f) => slogProblem(f, Date.UTC(2026, 5, 10) / 1000))))"
    out = subprocess.run(["node", "-e", run], capture_output=True, text=True, check=True).stdout
    assert json.loads(out) == [None, "label", "future", "order", None]
