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
        metrics._described.clear()
        self.tracker._strips.clear()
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
