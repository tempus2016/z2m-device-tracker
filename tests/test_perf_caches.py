"""The speed-ups of the page data build and the health pass change no output.

A network from the load test's generator is built once. Every check works the page data and the
issue list out twice: the plain way (no kept summaries, no kept rhythm descriptions, every row of
every series checked one by one) and the fast way, cold and warm. Both must give the same bytes,
also after a device reports, after the clock moves on and with damaged rows in the store.
"""

from __future__ import annotations

import ast
import copy
import gzip
import importlib.util
import itertools
import json
import random
import re
import threading
import types
from datetime import datetime, timezone
from pathlib import Path

import demo
import device_strip
import metrics as metrics_module
import odd_behaviour
import pytest
import rhythm
import sensor_disagree
import series_check
from metrics import Metrics

ROOT = Path(__file__).parent.parent
SCRIPT = ROOT / "scripts" / "loadtest.py"
MAIN = ROOT / "z2m_tracker" / "app" / "main.py"
DEVICES = 40
DAYS = 9
NOW = 1797940000.0


def _loadtest():
    spec = importlib.util.spec_from_file_location("loadtest", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Home:
    def report(self, row: tuple, linkquality: int) -> None:
        payload = self.loadtest.state_payload(row, 0.0, DAYS, self.clock.now, self.rng)
        payload["linkquality"] = linkquality
        self.loadtest.send(self.tracker, row[1], payload)

    def output(self) -> tuple[bytes, str]:
        """The page data and the issue list, both worked out now."""
        self.tracker._snapshot = None
        self.tracker.evaluate_health()
        issues = json.dumps(self.tracker.issues, sort_keys=True, default=str)
        self.tracker._snapshot = None
        return self.tracker.snapshot_json(), issues

    def plain_output(self) -> tuple[bytes, str]:
        """The same, the way it was worked out before anything was kept or skipped."""
        metrics = self.tracker.metrics
        with pytest.MonkeyPatch.context() as patch:
            for module in (odd_behaviour, sensor_disagree, device_strip):
                patch.setattr(module, "plain", lambda *args, **kwargs: False)
            patch.setattr(
                Metrics,
                "summary",
                lambda self, ieee, now=None, max_age=0.0: self._summary(
                    ieee, now or metrics_module.time.time(), bool(self.no_battery_estimate(ieee))
                ),
            )
            patch.setattr(
                Metrics,
                "_describe",
                lambda self, ieee, gaps, since, now, count, slot: rhythm.describe(gaps, since, now, count, slot),
            )
            out = self.output()
        metrics._summaries.clear()
        metrics._steady.clear()
        metrics._climates.clear()
        metrics._described.clear()
        self.tracker._strips.clear()
        self.tracker._texts.clear()
        return out

    def check(self) -> bytes:
        """Plain, fast with nothing kept, fast with everything kept: one answer. Returns the page data."""
        plain = self.plain_output()
        cold = self.output()
        warm = self.output()
        assert cold[0] == plain[0] and cold[1] == plain[1]
        assert warm[0] == plain[0] and warm[1] == plain[1]
        return plain[0]


@pytest.fixture(scope="module")
def home(tmp_path_factory):
    clock_holder = demo._Clock(NOW)
    with demo._patched_clock(clock_holder):
        made = Home()
        made.loadtest = _loadtest()
        made.rng = random.Random(made.loadtest.SEED + DEVICES)
        made.rows = made.loadtest.make_home(DEVICES, made.rng)
        made.clock = clock_holder
        made.tracker, _sent = made.loadtest.build_network(
            tmp_path_factory.mktemp("home"), made.rows, DAYS, NOW, clock_holder, made.rng
        )
        made.tracker.boot_id = "boot"
        # These tests compare clock reading by clock reading; figures kept for a minute are test_delta.py's.
        made.tracker.figure_seconds = 0
        yield made


def _devices(body: bytes) -> dict[str, dict]:
    return {d["ieee"]: d for d in json.loads(body)["devices"]}


def test_the_network_has_something_to_get_wrong(home):
    body = home.check()
    devices = _devices(body)
    assert len(devices) >= DEVICES
    assert sum(1 for d in devices.values() if "lqi_24h" in json.dumps(d)) >= DEVICES // 2
    assert home.tracker.issues
    # The kept answers are in use: one per device.
    assert len(home.tracker.metrics._summaries) >= DEVICES
    assert len(home.tracker.metrics._described) >= DEVICES


def test_same_output_after_one_device_reports(home):
    before = _devices(home.check())
    row = home.rows[3]
    ieee = home.loadtest.ieee_of(row[0])
    was = home.tracker.metrics.summary(ieee, home.clock.now)
    for _ in range(3):
        home.report(row, 7)
    after = _devices(home.check())
    now = home.tracker.metrics.summary(ieee, home.clock.now)
    # Nothing stale: the device's own figures moved.
    assert now["msg_24h"] == was["msg_24h"] + 3
    assert now["lqi_24h"] < was["lqi_24h"]
    assert after[ieee] != before[ieee]
    assert json.dumps(after[ieee]).count(str(now["lqi_24h"])) >= 1
    # The others kept theirs.
    other = home.loadtest.ieee_of(home.rows[10][0])
    assert after[other] == before[other]


def test_same_output_as_the_clock_moves_on(home):
    seen = set()
    for seconds in (1, 59, 3600, 86400 + 1800):
        home.clock.now += seconds
        seen.add(home.check())
    assert len(seen) > 1
    # A device that reports after the move is picked up too.
    row = home.rows[20]
    ieee = home.loadtest.ieee_of(row[0])
    was = home.tracker.metrics.summary(ieee, home.clock.now)["msg_24h"]
    home.report(row, 120)
    home.check()
    assert home.tracker.metrics.summary(ieee, home.clock.now)["msg_24h"] != was


def test_same_output_with_damaged_rows_in_the_store(home):
    metrics = home.tracker.metrics
    ieee = home.loadtest.ieee_of(home.rows[30][0])
    climate = next(
        home.loadtest.ieee_of(r[0]) for r in home.rows if (metrics.series[home.loadtest.ieee_of(r[0])]).get("clim")
    )
    with metrics.lock:
        device = metrics.series[ieee]
        # The summary itself only stands rows of numbers; a true/false among them is as far as it goes.
        device["lqi"][5:5] = [[NOW - 3 * 86400, True, 1], [NOW - 86400 - 60, 77.0, 1]]
        device["msg"][2:2] = [[NOW - 4 * 86400, 3.0], [NOW - 2 * 86400 - 5, True]]
        for rows in metrics.series[climate]["clim"].values():
            rows[3:3] = [[1, 2], None, [NOW - 86400, "x", 1], [NOW - 90000, 20.0, 0], [NOW - 93600, 21.0, True]]
        metrics.dirty = True
    home.check()


def test_rhythm_follows_every_change_to_the_table(home):
    metrics = home.tracker.metrics
    ieee = home.loadtest.ieee_of(home.rows[35][0])

    def both(now: float, seen: float | None) -> None:
        fresh = Metrics(metrics.path)
        fresh.series = copy.deepcopy(metrics.series)
        fresh.local_tz = metrics.local_tz
        assert metrics.rhythm(ieee, now, seen) == fresh.rhythm(ieee, now, seen)
        assert metrics.rhythm(ieee, now, seen) == fresh.rhythm(ieee, now, seen)

    now = home.clock.now
    first = metrics.rhythm(ieee, now, now - 600)
    assert first["learned"] and first["gaps"] > 30
    # The caller may change what it gets back without changing what is kept.
    first["usual"].append("mine")
    first["mine"] = True
    both(now, now - 600)
    both(now, now - 5 * 3600)
    both(now + 3 * 86400, now)
    metrics.add_message(ieee, now + 40000)
    both(now + 40001, now + 40000)
    metrics.decay_rhythm(now + 2 * 86400)
    both(now + 2 * 86400, now)
    assert metrics.teach(ieee, now) in (True, False)
    both(now + 100, now)
    metrics.forget_rhythm(ieee)
    assert metrics.rhythm(ieee, now + 100, now)["gaps"] == 0
    both(now + 100, now)


def test_a_build_works_each_device_out_once_while_the_clock_runs(home):
    """The real clock moves during a build: every section must ask about the build's own moment, or
    nothing kept is ever used."""
    metrics = home.tracker.metrics
    calls = []
    ticks = itertools.count()
    ticking = types.SimpleNamespace(time=lambda: home.clock.now + next(ticks) * 0.001)
    worked_out = metrics._summary
    with pytest.MonkeyPatch.context() as patch:
        for module in demo._clock_modules():
            if hasattr(module, "time"):
                patch.setattr(module, "time", ticking)
        patch.setattr(metrics, "_summary", lambda ieee, now, flag: calls.append(ieee) or worked_out(ieee, now, flag))
        # Start cold: summaries kept from before are still right, so a build would work nothing out.
        metrics._summaries.clear()
        metrics._steady.clear()
        home.tracker._snapshot = None
        home.tracker.snapshot_json()
    assert len(calls) >= DEVICES
    assert len(calls) == len(set(calls))


def test_summary_is_kept_only_for_the_same_moment_and_state(tmp_path):
    metrics = Metrics(str(tmp_path / "metrics.json"))
    calls = []
    worked_out = metrics._summary
    metrics._summary = lambda *args: calls.append(args) or worked_out(*args)
    for hour in range(48):
        metrics.add_lqi("a", 100 + hour, NOW - hour * 3600)
        metrics.add_message("a", NOW - hour * 3600)
    for day in range(40):
        metrics.add_battery("a", 100 - day, NOW - (40 - day) * 86400)
    first = metrics.summary("a", NOW)
    again = metrics.summary("a", NOW)
    assert again == first and len(calls) == 1
    # A copy each time: the health pass adds its own keys to what it gets.
    again["report_every"] = 5
    assert "report_every" not in metrics.summary("a", NOW)
    assert len(calls) == 1
    # What is kept while the clock runs (test_steady_*) is switched off here: this is about the same moment.
    metrics._keep_steady = lambda *args: None
    metrics._steady.clear()
    metrics.summary("a", NOW + 1)
    assert len(calls) == 2
    metrics.summary("a", NOW + 1)
    # Another device's report leaves this one's summary good; its own ends it.
    metrics.add_message("b", NOW)
    metrics.summary("a", NOW + 1)
    assert len(calls) == 2
    # The page data takes one up to max_age old, but never one from before the device's own report.
    metrics.summary("a", NOW + 31, 30)
    assert len(calls) == 2
    metrics.summary("a", NOW + 32, 30)
    assert len(calls) == 3
    metrics.add_message("a", NOW)
    metrics.summary("a", NOW + 33, 30)
    assert len(calls) == 4
    metrics.summary("a", NOW + 1)
    assert len(calls) == 5
    # The battery estimate is the Tracker's call: a change of mind is seen at once.
    assert "battery_estimate_days" in metrics.summary("a", NOW + 1)
    metrics.no_battery_estimate = lambda ieee: True
    assert "battery_estimate_days" not in metrics.summary("a", NOW + 1)
    assert len(calls) == 6
    # A restored backup replaces everything.
    metrics.adopt({"a": {"msg": [[NOW - 3600, 2]]}})
    assert metrics.summary("a", NOW + 1)["msg_24h"] == 2
    # A forgotten device leaves nothing behind.
    metrics.forget("a")
    assert metrics.summary("a", NOW + 1) == {} and "a" not in metrics._summaries


def test_summaries_from_many_threads_match(tmp_path):
    metrics = Metrics(str(tmp_path / "metrics.json"))
    for n in range(8):
        for hour in range(200):
            metrics.add_lqi(f"d{n}", 80 + (hour * (n + 3)) % 60, NOW - hour * 3600)
            metrics.add_message(f"d{n}", NOW - hour * 3600)
    wrong = []
    stop = threading.Event()

    def write() -> None:
        tick = 0
        while not stop.is_set():
            tick += 1
            metrics.add_message(f"d{tick % 8}", NOW)

    def read() -> None:
        for turn in range(150):
            ieee = f"d{turn % 8}"
            got = metrics.summary(ieee, NOW + 5)
            if got["lqi_24h"] != expected[ieee] or got["msg_24h"] < 24:
                wrong.append((ieee, got["lqi_24h"]))

    expected = {f"d{n}": metrics.summary(f"d{n}", NOW + 5)["lqi_24h"] for n in range(8)}
    writer = threading.Thread(target=write)
    readers = [threading.Thread(target=read) for _ in range(4)]
    writer.start()
    for thread in readers:
        thread.start()
    for thread in readers:
        thread.join()
    stop.set()
    writer.join()
    assert not wrong
    # After the writer stops the kept answer is the true one.
    for n in range(8):
        fresh = Metrics(metrics.path)
        fresh.series = copy.deepcopy(metrics.series)
        assert metrics.summary(f"d{n}", NOW + 5) == fresh.summary(f"d{n}", NOW + 5)


def test_plain_only_says_yes_to_rows_the_app_writes():
    assert series_check.plain([[1, 2.5, 3], [4, 5.0, 6]], 3)
    assert series_check.plain([[1, 2.5, 3], [4, 5.0, 6]], 3, exact=True)
    assert series_check.plain([[1, 2, 3], [4, 5]], 2)
    assert not series_check.plain([[1, 2, 3], [4, 5]], 2, exact=True)
    assert not series_check.plain([[1, 2, 3], [4, 5]], 3)
    for bad in (
        None,
        [],
        "abc",
        {"a": [1, 2]},
        [[1, 2], (3, 4)],
        [[1, 2], None],
        [[1, 2], 5],
        [[1, 2], "ab"],
        [[1, True]],
        [[1, None]],
        [[1, "2"]],
        [[1, float("nan")]],
        [[1, float("inf")]],
        [[1, -float("inf")]],
        [[1, 10**400]],
        [[1, 2, [3]]],
        [[1, 2, "x"]],
    ):
        assert not series_check.plain(bad, 2), bad


def test_disagreeing_pairs_match_the_pair_by_pair_way():
    """find() works each sensor's hours out once and looks at the size of a gap before its spread:
    the pairs it reports are the ones gap() gives one pair at a time."""
    rng = random.Random(5)
    hours = [int(NOW // 3600 * 3600) - n * 3600 for n in range(1, 300)]
    sensors = []
    for n in range(14):
        offset = rng.choice([0.0, 0.0, 0.4, 1.3, 2.2, -1.6])
        noise = rng.choice([0.05, 0.2, 0.6])
        rows = [
            [h, round((20 + offset + rng.gauss(0, noise)) * 2, 3), 2] for h in reversed(hours) if rng.random() > 0.2
        ]
        damp = [[h, round(50 + 6 * offset + rng.gauss(0, noise * 4), 3), 1] for h in reversed(hours)]
        if n == 3:
            rows[4:4] = [None, [1, 2], [hours[0], "x", 1], [hours[1], 20.0, True]]
        sensors.append(
            {"ieee": f"s{n:02d}", "area": "Hall" if n % 2 else "Attic", "clim": {"temperature": rows, "humidity": damp}}
        )

    def one_by_one(skip=frozenset()):
        found = []
        areas = {}
        for sensor in sensors:
            areas.setdefault(sensor["area"], []).append(sensor)
        for members in areas.values():
            members = sorted(members, key=lambda s: s["ieee"])
            for reading, (min_gap, max_spread, unit, _option) in sensor_disagree.READINGS.items():
                candidates = []
                for index, a in enumerate(members):
                    for b in members[index + 1 :]:
                        key = sensor_disagree.pair_key(reading, a["ieee"], b["ieee"])
                        result = sensor_disagree.gap(a["clim"][reading], b["clim"][reading], NOW)
                        if key in skip or result is None or result["spread"] >= max_spread:
                            continue
                        size = round(abs(result["mean"]), 1)
                        if size < min_gap:
                            continue
                        high, low = (a, b) if result["mean"] > 0 else (b, a)
                        candidates.append(
                            {
                                "key": key,
                                "reading": reading,
                                "high": high["ieee"],
                                "low": low["ieee"],
                                "gap": size,
                                "spread": round(result["spread"], 2),
                                "days": result["days"],
                                "pairs": result["pairs"],
                                "unit": unit,
                            }
                        )
                candidates.sort(key=lambda c: (-c["gap"], c["key"]))
                used = set()
                for candidate in candidates:
                    if candidate["high"] in used or candidate["low"] in used:
                        continue
                    used.update((candidate["high"], candidate["low"]))
                    found.append(candidate)
        found.sort(key=lambda c: (-c["gap"], c["key"]))
        return found

    expected = one_by_one()
    assert len(expected) >= 3
    assert sensor_disagree.find(copy.deepcopy(sensors), NOW) == expected
    skip = frozenset({expected[0]["key"]})
    assert sensor_disagree.find(copy.deepcopy(sensors), NOW, skip) == one_by_one(skip)


def test_disagreeing_pairs_match_with_no_shortcut_taken(monkeypatch):
    """find() leaves a pair out early when two sensors' own means are too close, and settles most
    spreads from a quick sum. With both shortcuts off (every pair compared hour by hour, the exact
    spread for every gap) the answer is the same, also for sensors with missing, short and old history."""
    rng = random.Random(11)
    hour = int(NOW // 3600 * 3600)
    sensors = []
    for n in range(36):
        offset = rng.choice([0.0, 0.0, 0.94, 0.95, 0.96, 1.3, 2.2, -1.6])
        noise = rng.choice([0.0, 0.05, 0.39, 0.4, 0.41, 0.7])
        shape = rng.choice(["full", "full", "holes", "short", "old"])
        first = rng.choice([60, 150, 200]) if shape == "short" else 330
        last = rng.choice([47, 48, 49, 60]) if shape == "old" else 0
        clim = {}
        for reading, scale in (("temperature", 1.0), ("humidity", 5.0)):
            rows = []
            for back in range(first, last - 1, -1):
                if shape == "holes" and rng.random() < 0.2:
                    continue
                count = rng.randint(1, 3)
                value = (20 + offset + rng.uniform(-noise, noise) + (0.5 if back % 24 < 6 else 0)) * scale
                rows.append([hour - back * 3600, round(value * count, 3), count])
            clim[reading] = rows
        sensors.append({"ieee": f"s{n:02d}", "area": ("Hall", "Attic", "Porch")[n % 3], "clim": clim})

    exact_spreads = []
    real_pstdev = sensor_disagree.pstdev
    monkeypatch.setattr(sensor_disagree, "pstdev", lambda gaps: exact_spreads.append(1) or real_pstdev(gaps))
    for now in (NOW, NOW + 47 * 3600, NOW + 49 * 3600):
        fast = sensor_disagree.find(copy.deepcopy(sensors), now)
        quick_count = len(exact_spreads)
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(sensor_disagree, "_steady", lambda gaps, mean, max_spread: None)
            patch.setattr(sensor_disagree, "_PLAIN_SIZE", -1.0)
            slow = sensor_disagree.find(copy.deepcopy(sensors), now)
        assert fast == slow
        if now == NOW:
            assert len(fast) >= 4
            # The quick sum settled most pairs: the exact spread was worked out for few more than those reported.
            assert quick_count < (len(exact_spreads) - quick_count) / 3
        skip = frozenset(row["key"] for row in fast[:2])
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(sensor_disagree, "_steady", lambda gaps, mean, max_spread: None)
            patch.setattr(sensor_disagree, "_PLAIN_SIZE", -1.0)
            slow = sensor_disagree.find(copy.deepcopy(sensors), now, skip)
        assert sensor_disagree.find(copy.deepcopy(sensors), now, skip) == slow
        exact_spreads.clear()


def test_quick_spread_never_decides_a_gap_near_the_limit():
    """_steady() only answers when the quick sum is clear of the limit; at the limit it says "work it out"."""
    limit = 0.4
    steady = [1.0 + limit * 0.5 * (-1) ** n for n in range(200)]
    loose = [1.0 + limit * 2 * (-1) ** n for n in range(200)]
    edge = [1.0 + limit * (-1) ** n for n in range(200)]
    for gaps, expected in ((steady, True), (loose, False), (edge, None)):
        mean = sensor_disagree.fmean(gaps)
        assert sensor_disagree._steady(gaps, mean, limit) is expected
    huge = [1e200, -1e200] * 50
    assert sensor_disagree._steady(huge, 0.0, limit) is None
    assert sensor_disagree._steady([float("nan")] * 80, float("nan"), limit) is None


def test_battery_trust_reasons_are_kept_until_readings_or_changes_move(tracker, monkeypatch):
    """Why a battery level isn't trusted is kept per device (Tracker.battery_trust). A new reading,
    a recorded battery change, restored series and a device that is gone each end what was kept:
    the kept answer always equals the one worked out from nothing."""
    import battery_trust
    from conftest import START, send, z2m_device

    day = 86400
    today = int(START // day * day)
    names = {f"0xf00dcafe000000{i:02x}": f"Sim Remote {i}" for i in range(1, 5)}
    a, b, c, d = names
    send(tracker, "bridge/devices", [z2m_device(ieee, name) for ieee, name in names.items()])

    def flat(first_ago: int, last_ago: int) -> list[list[float]]:
        return [[today - n * day, 100.0] for n in range(first_ago, last_ago - 1, -1)]

    def ago(days: int) -> str:
        return datetime.fromtimestamp(START - days * day, timezone.utc).date().isoformat()

    for ieee in (a, b, c, d):
        tracker.metrics.series.setdefault(ieee, {})["bat"] = flat(200, 1)
        send(tracker, names[ieee], {"battery": 100})
    for days in (200, 40):
        tracker.add_battery_replacement(a, ago(days), "Manual")

    worked_out = []
    real_reason = battery_trust.reason
    monkeypatch.setattr(
        battery_trust, "reason", lambda points, changes: worked_out.append(1) or real_reason(points, changes)
    )

    def reasons(flags: dict) -> dict:
        return {ieee: flag["reason"] for ieee, flag in flags.items()}

    def kept() -> dict:
        with tracker.lock:
            return reasons(tracker.battery_trust())

    def both() -> dict:
        """The kept answer, checked against the one worked out with nothing kept."""
        with tracker.lock:
            first = tracker.battery_trust()
            tracker._trust_reasons = {}
            fresh = tracker.battery_trust()
        assert first == fresh
        return reasons(first)

    assert both() == {a: "cliff"}
    worked_out.clear()
    assert kept() == {a: "cliff"}
    assert worked_out == []  # nothing changed: nothing worked out again

    # A recorded battery change ends a battery that sat at 100 %: b is flagged, and with two of
    # the model flagged the others take the model's flag.
    tracker.add_battery_replacement(b, ago(30), "Manual")
    assert kept() == {a: "cliff", b: "cliff", c: "model", d: "model"}
    assert len(worked_out) == 1  # b only
    assert both() == {a: "cliff", b: "cliff", c: "model", d: "model"}

    # A reading: c's battery falls straight to 5 % (today's point is changed in place).
    send(tracker, names[c], {"battery": 5})
    worked_out.clear()
    assert kept() == {a: "cliff", b: "cliff", c: "cliff", d: "model"}
    assert len(worked_out) == 1  # c only
    assert both() == {a: "cliff", b: "cliff", c: "cliff", d: "model"}

    # Series taken from a backup (Metrics.adopt): every kept answer ends.
    series = copy.deepcopy(tracker.metrics.series)
    series[a]["bat"] = [[today - 3 * day, 80.0], [today - 2 * day, 78.0]]
    tracker.metrics.adopt(series)
    worked_out.clear()
    assert kept() == {a: "model", b: "cliff", c: "cliff", d: "model"}
    assert len(worked_out) == 4
    assert both() == {a: "model", b: "cliff", c: "cliff", d: "model"}

    # A device that is gone keeps nothing behind, and the model's flag goes with it.
    with tracker.lock:
        tracker.data["devices"].pop(b)
    assert kept() == {c: "cliff"}
    assert b not in tracker._trust_reasons
    assert both() == {c: "cliff"}


def test_battery_lists_are_the_two_lists(home):
    """The page data works the shopping and the charging list out in one pass (battery_lists)."""
    now = home.clock.now
    shopping, charging = home.tracker.battery_lists(60, now)
    assert shopping and shopping == home.tracker.battery_shopping(60, now)
    assert charging == home.tracker.battery_charging(60, now)


def _main_functions(*names: str, **scope) -> dict:
    """Functions from main.py without importing it (it starts the app)."""
    return _app_functions(MAIN, *names, **scope)


def _app_functions(path: Path, *names: str, **scope) -> dict:
    """Functions from one of the app's modules that import main.py, without importing it."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    nodes = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in names]
    assert len(nodes) == len(names)
    exec(compile(ast.Module(body=nodes, type_ignores=[]), "main.py", "exec"), scope)
    return scope


def test_translation_files_are_kept_gzipped(tmp_path):
    folder = tmp_path / "i18n"
    folder.mkdir()
    text = json.dumps({"language.name": "English", "a": "word " * 400}).encode()
    (folder / "en.json").write_bytes(text)
    (folder / "not a language.json").write_bytes(b"{}")
    scope = _app_functions(
        MAIN.with_name("web_assets.py"),
        "www_bytes",
        "_machine_count",
        "i18n_file",
        "i18n_bytes",
        gzip=gzip,
        json=json,
        Path=Path,
        I18N_DIR=folder,
        LANG_RE=re.compile(r"^[a-z]{2}(-[A-Z]{2})?$"),
        _files={},
    )
    raw, packed = scope["i18n_bytes"]("en")
    assert raw == text and gzip.decompress(packed) == text and len(packed) < len(raw) / 4
    # Kept: the same object the second time, a new one once the file changes.
    assert scope["i18n_bytes"]("en")[1] is packed
    (folder / "en.json").write_bytes(text + b" ")
    assert gzip.decompress(scope["i18n_bytes"]("en")[1]) == text + b" "
    raw, packed = scope["i18n_bytes"]("index")
    assert (
        json.loads(raw) == {"languages": [{"code": "en", "name": "English", "machine": 0}]}
        and gzip.decompress(packed) == raw
    )
    assert scope["i18n_bytes"]("zz") is None
    assert scope["i18n_bytes"]("../en") is None


def test_translation_route_answers_gzipped_only_when_asked():
    source = MAIN.with_name("web_server.py").read_text(encoding="utf-8")
    route = source.split('elif path.startswith("/i18n/") and path.endswith(".json"):', 1)[1].split("elif path ==", 1)[0]
    assert "self._gzip_ok()" in route and "GZIP_HEADERS" in route
    assert '{"Vary": "Accept-Encoding"}' in route
    assert "found[1]" in route and "found[0]" in route


# ---------------------------------------------------------------- kept while the clock runs


def _steady_metrics(tmp_path, at: float = NOW) -> tuple[Metrics, list]:
    """One device with 14 days of hourly link quality and messages and 60 days of battery readings."""
    metrics = Metrics(str(tmp_path / "metrics.json"))
    hour_now = int(at // 3600 * 3600)
    for hour in range(14 * 24, -1, -1):
        metrics.add_lqi("a", 90 + hour % 37, hour_now - hour * 3600 + 5)
        for _ in range(20 + hour % 4):
            metrics.add_message("a", hour_now - hour * 3600 + 5)
    for day in range(60, -1, -1):
        metrics.add_battery("a", 40 + day * 0.9, at - day * 86400)
    calls: list = []
    worked_out = metrics._summary
    metrics._summary = lambda *args: calls.append(args) or worked_out(*args)
    metrics.plain = worked_out
    return metrics, calls


def _same(metrics: Metrics, now: float) -> dict:
    """The summary at `now`, checked against the one worked out from nothing."""
    got = metrics.summary("a", now)
    plain = metrics.plain("a", now, False)
    assert json.dumps(got) == json.dumps(plain), now
    assert list(got) == list(plain)
    return got


def test_steady_summary_is_kept_while_the_clock_runs_and_matches(tmp_path):
    metrics, calls = _steady_metrics(tmp_path)
    first = _same(metrics, NOW)
    assert len(calls) == 1 and "a" in metrics._steady and "msg_rate_6h" in first
    # NOW is 46 min 40 s into its hour: the next full hour is 800 s on.
    rates = set()
    for step in (1, 6, 60, 300, 799):
        rates.add(_same(metrics, NOW + step)["msg_rate_6h"])
    assert len(calls) == 1, "nothing in it could turn before the hour"
    assert len(rates) > 1, "the message rate still follows the minutes"
    # A copy each time, also of what was kept.
    _same(metrics, NOW + 799)["report_every"] = 5
    assert "report_every" not in metrics.summary("a", NOW + 799)
    # Past the hour every window has moved: worked out again, and kept again.
    # On the hour itself a row sits on the edge of its window: not kept at all.
    _same(metrics, NOW + 800)
    assert len(calls) == 2 and "a" not in metrics._steady
    _same(metrics, NOW + 801)
    _same(metrics, NOW + 900)
    assert len(calls) == 3
    # Steps of 6 s to 25 h, and the clock going back: always the plain answer.
    now = NOW + 900
    for step in (6, 60, 600, 3600, 25 * 3600, 6, 60, 600, 3600, 25 * 3600, -7200, 7260, 0.25, 3599.5):
        now += step
        _same(metrics, now)
    before = len(calls)
    _same(metrics, now - 30)
    assert len(calls) == before + 1, "an earlier moment is never served from what was kept"


def test_steady_summary_ends_at_a_row_that_leaves_its_window(tmp_path):
    """A row stamped off the hour leaves the 24 hour window in the middle of an hour: the kept
    summary must end there, not at the full hour."""
    metrics, calls = _steady_metrics(tmp_path)
    hour_now = int(NOW // 3600 * 3600)
    with metrics.lock:
        rows = metrics.series["a"]["lqi"]
        row = next(r for r in rows if r[0] == hour_now - 23 * 3600)
        row[0] = NOW - 86400 + 120.5
        row[1] = row[2] * 250.0
        metrics.dirty = True
    turn = row[0] + 86400
    assert NOW < turn < hour_now + 3600
    before = _same(metrics, NOW)
    assert metrics._steady["a"][4] <= turn
    assert _same(metrics, turn - 1) == {**before, "msg_rate_6h": metrics.summary("a", turn - 1)["msg_rate_6h"]}
    assert _same(metrics, turn)["lqi_24h"] == before["lqi_24h"]
    after = _same(metrics, turn + 0.001)
    assert after["lqi_24h"] != before["lqi_24h"], "the row left the last 24 hours"
    assert _same(metrics, turn + 1)["lqi_24h"] == after["lqi_24h"]
    # Battery readings leave their windows too (7, 14, 67 and 120 days).
    with metrics.lock:
        point = metrics.series["a"]["bat"][-8]
        point[0] = NOW - 7 * 86400 + 400.25
        metrics.dirty = True
    _same(metrics, NOW + 100)
    assert metrics._steady["a"][4] <= point[0] + 7 * 86400
    for step in (399, 400.2, 400.25, 400.3, 500):
        _same(metrics, NOW + step)


def test_steady_summary_ends_with_the_series_and_the_trust(tmp_path):
    metrics, calls = _steady_metrics(tmp_path)
    _same(metrics, NOW)
    _same(metrics, NOW + 10)
    assert len(calls) == 1
    # The device's own report ends it; another device's does not.
    metrics.add_message("b", NOW + 11)
    _same(metrics, NOW + 12)
    assert len(calls) == 1
    metrics.add_message("a", NOW + 13)
    assert _same(metrics, NOW + 14)["msg_24h"] == _same(metrics, NOW)["msg_24h"]
    calls.clear()
    metrics.add_lqi("a", 12, NOW + 15)
    _same(metrics, NOW + 16)
    assert len(calls) == 1
    # A battery level that stops being trusted: no estimate any more.
    untrusted = [False]
    metrics.no_battery_estimate = lambda ieee: untrusted[0]
    with_estimate = metrics.summary("a", NOW + 17)
    untrusted[0] = True
    without = metrics.summary("a", NOW + 18)
    assert "battery_estimate_days" in with_estimate and "battery_estimate_days" not in without
    assert json.dumps(without) == json.dumps(metrics.plain("a", NOW + 18, True))
    untrusted[0] = False
    _same(metrics, NOW + 19)
    # A change that names no device (a restore, a merge) ends every kept summary.
    calls.clear()
    with metrics.lock:
        metrics.series["a"]["lqi"][-1][1] += 50
        metrics.dirty = True
    _same(metrics, NOW + 20)
    assert len(calls) == 1
    # Restored series and a forgotten device leave nothing behind.
    metrics.adopt(copy.deepcopy(metrics.series))
    assert metrics._steady == {} and metrics._climates == {}
    _same(metrics, NOW + 21)
    metrics.forget("a")
    assert "a" not in metrics._steady and metrics.summary("a", NOW + 22) == {}


def test_steady_summary_is_not_kept_when_it_counts_seconds_or_holds_odd_rows(tmp_path):
    metrics, calls = _steady_metrics(tmp_path)
    # A stuck link quality says for how many seconds: worked out at every clock reading.
    with metrics.lock:
        metrics.series["a"]["lqi_run"] = {
            "value": 77,
            "count": metrics_module.STUCK_REPORTS + 5,
            "since": NOW - metrics_module.STUCK_SECONDS - 500,
            "previous": [[70 + i, NOW - metrics_module.STUCK_SECONDS - 5000 - i] for i in range(4)],
        }
        metrics.dirty = True
    first = _same(metrics, NOW)
    assert first["lqi_stuck"]["seconds"] == metrics_module.STUCK_SECONDS + 500 and "a" not in metrics._steady
    assert _same(metrics, NOW + 7)["lqi_stuck"]["seconds"] == metrics_module.STUCK_SECONDS + 507
    # One that is not stuck yet is kept only up to the moment it becomes stuck.
    with metrics.lock:
        metrics.series["a"]["lqi_run"]["since"] = NOW - metrics_module.STUCK_SECONDS + 90.5
        metrics.dirty = True
    assert "lqi_stuck" not in _same(metrics, NOW)
    assert NOW < metrics._steady["a"][4] <= NOW + 90.5
    assert "lqi_stuck" not in _same(metrics, NOW + 90)
    assert "lqi_stuck" in _same(metrics, NOW + 90.5) and "lqi_stuck" in _same(metrics, NOW + 91)
    # A time that is not a plain number: nothing is kept for the device.
    with metrics.lock:
        del metrics.series["a"]["lqi_run"]
        metrics.series["a"]["lqi"][3][0] = float("nan")
        metrics.dirty = True
    calls.clear()
    _same(metrics, NOW)
    _same(metrics, NOW + 1)
    assert "a" not in metrics._steady and len(calls) == 2
    with metrics.lock:
        metrics.series["a"]["lqi"][3][0] = True
        metrics.dirty = True
    _same(metrics, NOW + 2)
    assert "a" not in metrics._steady


def test_steady_summary_follows_an_odd_signal_that_counts_seconds(tmp_path):
    metrics = Metrics(str(tmp_path / "metrics.json"))
    hour_now = int(NOW // 3600 * 3600)
    for hour in range(13 * 24, -1, -1):
        metrics.add_lqi("a", 40 if hour < 30 else 180, hour_now - hour * 3600 + 5)
    first = metrics.summary("a", NOW)
    assert first["odd"]["signal"]["seconds"] and "a" not in metrics._steady
    later = metrics.summary("a", NOW + 9)
    assert later["odd"]["signal"]["seconds"] == first["odd"]["signal"]["seconds"] + 9
    assert later == metrics._summary("a", NOW + 9, False)


def test_climate_copy_is_kept_until_the_rows_change(tmp_path):
    metrics = Metrics(str(tmp_path / "metrics.json"))
    hour = int(NOW // 3600 * 3600)
    metrics.add_climate("a", "temperature", 20.0, hour)
    first = metrics.climate("a")
    assert first == {"temperature": [[hour, 20.0, 1]]}
    assert metrics.climate("a") is first, "kept: one copy while nothing changes"
    assert first["temperature"][0] is not metrics.series["a"]["clim"]["temperature"][0], "still a copy"
    metrics.add_message("b", NOW)
    assert metrics.climate("a") is first
    metrics.add_climate("a", "temperature", 22.0, hour + 60)
    assert metrics.climate("a") == {"temperature": [[hour, 42.0, 2]]}
    assert first == {"temperature": [[hour, 20.0, 1]]}, "the earlier copy is left alone"
    metrics.add_climate("a", "humidity", 50.0, hour)
    assert set(metrics.climate("a")) == {"temperature", "humidity"}
    metrics.clear_climate("a", "temperature")
    assert metrics.climate("a") == {"humidity": [[hour, 50.0, 1]]}
    metrics.adopt({"a": {"clim": {"humidity": [[hour, 61.0, 1]]}}})
    assert metrics.climate("a") == {"humidity": [[hour, 61.0, 1]]}
    metrics.forget("a")
    assert metrics.climate("a") == {} and "a" not in metrics._climates


def test_device_text_is_encoded_again_for_any_difference(tracker):
    import enum

    from tracker_base import _dumps

    class Level(enum.IntEnum):
        LOW = 1

    item = {"ieee": "0xf00dcafe00000001", "n": 1, "name": "Sim Plug é", "rows": [[1, 2.5], None], "on": True}
    first = tracker._device_text("x", item)
    assert first == _dumps(item, ensure_ascii=False)
    # The same entry, built again from new objects: the kept text itself.
    again = json.loads(json.dumps(item))
    assert again is not item and tracker._device_text("x", again) is first
    # Kept per device.
    assert tracker._device_text("y", again) is not first
    # Equal in Python, not in JSON: 1, 1.0 and True; and another order of the keys.
    for changed in (
        {**item, "n": 1.0},
        {**item, "n": True},
        {**item, "on": 1},
        {**item, "rows": [[1, 2.5], 0]},
        {**item, "rows": [[1.0, 2.5], None]},
        {**item, "name": "Sim Plug e"},
        dict(reversed(list(item.items()))),
        {**item, "more": None},
    ):
        text = tracker._device_text("x", changed)
        assert text == _dumps(changed, ensure_ascii=False)
        assert text != first
        assert tracker._device_text("x", item) == first
    # What marshal can't take is encoded every time and nothing is kept for it.
    odd = {**item, "n": Level.LOW}
    assert tracker._device_text("x", odd) == _dumps(odd, ensure_ascii=False)
    assert "x" not in tracker._texts
    # Not a number: the encoder's own second way, as before.
    nan = {**item, "n": float("nan")}
    assert tracker._device_text("x", nan) == _dumps(nan, ensure_ascii=False) == tracker._device_text("x", nan)


def test_page_data_matches_with_kept_texts_and_the_body_is_joined_on_demand(home, monkeypatch):
    import tracker_snapshot

    tracker = home.tracker
    monkeypatch.setattr(tracker, "boot_id", "0badf00d")
    home.clock.now += 6
    home.report(home.rows[3], 77)
    tracker._snapshot = None
    token = tracker.snapshot_with_token()[1]
    joins = []
    joined = tracker_snapshot.join_parts
    monkeypatch.setattr(tracker_snapshot, "join_parts", lambda *parts: joins.append(1) or joined(*parts))
    pauses = []
    monkeypatch.setattr(tracker_snapshot, "_give_way", lambda: pauses.append(1))
    home.clock.now += 6
    home.report(home.rows[5], 78)
    tracker._snapshot = None
    answer = json.loads(tracker.delta_json(token))
    assert answer["full"] is False and answer["devices"]
    assert joins == [], "the difference needs no whole body"
    count = len(tracker.data["devices"])
    assert count // tracker_snapshot.GIVE_WAY_EVERY <= len(pauses) <= count // tracker_snapshot.GIVE_WAY_EVERY + 5
    body = tracker.snapshot_json()
    assert joins == [1] and tracker.snapshot_json() is body
    assert gzip.decompress(tracker.snapshot_json(gzipped=True)) == body
    kept = dict(tracker._texts)
    assert len(kept) == count
    # The kept texts are the ones a build from nothing encodes.
    tracker._texts.clear()
    assert tracker._build_snapshot(home.clock.now) == body
    assert tracker._texts == kept
    # A device that is gone leaves no text behind once enough are.
    for i in range(80):
        tracker._texts[f"gone-{i}"] = (b"", "{}")
    tracker._snapshot = None
    tracker.snapshot_json()
    assert len(tracker._texts) == count
    home.check()
