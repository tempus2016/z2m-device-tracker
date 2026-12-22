"""The page data built with kept figures equals a build with none kept, and /api/delta tells exactly
what changed between two builds (tracker_delta.py). Every device here is invented."""

from __future__ import annotations

import json
import random
import shutil
import subprocess
import sys
from pathlib import Path

import demo
import pytest
import tracker_delta

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import loadtest  # noqa: E402 - the load test's network generator

DEVICES = 40
DAYS = 2
NOW = 1_797_000_000.0


def make(folder: Path, clock, figure_seconds: float):
    rng = random.Random(7)
    rows = loadtest.make_home(DEVICES, rng)
    tracker, _sent = loadtest.build_network(folder, rows, DAYS, NOW, clock, rng)
    tracker.snapshot_seconds = 0
    tracker.figure_seconds = figure_seconds
    return tracker, rows


@pytest.fixture
def pair(tmp_path):
    """Two trackers fed the same messages: `kept` keeps figures as the app does, `plain` keeps none."""
    clock = demo._Clock(NOW)
    with demo._patched_clock(clock):
        kept, rows = make(tmp_path / "kept", clock, 60)
        plain, _ = make(tmp_path / "plain", clock, 0)
        yield kept, plain, rows, clock


def page(tracker) -> dict:
    if not tracker.figure_seconds:
        # The tracker to compare with starts every build with nothing kept at all.
        tracker._strips.clear()
        tracker.metrics._summaries.clear()
    data = json.loads(tracker.snapshot_json())
    data.pop("version")  # holds the tracker's own boot id
    return data


def report(trackers, row, clock, lqi: int) -> None:
    for tracker in trackers:
        payload = loadtest.state_payload(row, 0.0, DAYS, clock.now, random.Random(lqi))
        payload["linkquality"] = lqi
        loadtest.send(tracker, row[1], payload)


def merge(data: dict, delta: dict) -> dict:
    """What core.js mergeDelta does."""
    assert delta["full"] is False
    devices = []
    seen = set()
    for device in data["devices"]:
        ieee = device["ieee"]
        if ieee in delta["removed"] and ieee not in delta["devices"]:
            continue
        seen.add(ieee)
        devices.append(delta["devices"].get(ieee, device))
    devices += [device for ieee, device in delta["devices"].items() if ieee not in seen]
    assert delta["count"] == len(devices)
    return {**data, **delta["sections"], "devices": devices}


def test_kept_figures_give_the_same_page_data(pair):
    kept, plain, rows, clock = pair
    both = (kept, plain)
    assert page(kept) == page(plain)

    def step(change) -> None:
        # Past every kept figure's age, then the change and a second one at the same clock reading:
        # the second build has figures kept from the first for every device the change left alone.
        clock.now += 120
        change(0)
        assert page(kept) == page(plain)
        change(1)
        assert page(kept) == page(plain)

    step(lambda n: report(both, rows[3 + n], clock, 41 + n))
    step(lambda n: [loadtest.send(t, f"{rows[5][1]}/availability", {"state": ("offline", "online")[n]}) for t in both])
    # A setting the strip's verdict reads, changed as the options dict is: nothing says "changed".
    step(lambda n: [t.options.__setitem__("weak_signal_lqi", 60 + 90 * n) for t in both])
    step(lambda n: [t.evaluate_health() for t in both])
    step(lambda n: [loadtest.send(t, "bridge/devices", loadtest.device_list(rows[: -1 - n])) for t in both])
    gone = loadtest.ieee_of(rows[-1][0])
    step(lambda n: [t.forget(gone) for t in both] if n == 0 else report(both, rows[7], clock, 77))
    assert gone not in {d["ieee"] for d in page(kept)["devices"]}


def test_a_device_that_reports_is_fresh_before_its_figures_are_old(pair):
    kept, plain, rows, clock = pair
    page(kept)
    for n in range(1, 6):
        clock.now += 5
        row = rows[n]
        report((kept, plain), row, clock, 30 + n)
        ieee = loadtest.ieee_of(row[0])
        mine = {d["ieee"]: d for d in page(kept)["devices"]}
        theirs = {d["ieee"]: d for d in page(plain)["devices"]}
        assert mine[ieee] == theirs[ieee]
        assert mine[ieee]["lqi"] == 30 + n
        # Everything that is not a kept figure is built anew for every device.
        skip = ("metrics", "strip", "reporting_profile", "offline_timing", "reporting_audit")
        for other in theirs:
            assert {k: v for k, v in mine[other].items() if k not in skip} == {
                k: v for k, v in theirs[other].items() if k not in skip
            }


def test_delta_tells_what_changed(pair):
    kept, _plain, rows, clock = pair
    body, token = kept.snapshot_with_token()
    have = json.loads(body)
    assert tracker_delta.TOKEN_RE.match(token)
    # Nothing changed: the same token and nothing to merge.
    same = json.loads(kept.delta_json(token))
    assert (same["token"], same["devices"], same["removed"], same["sections"]) == (token, {}, [], {})

    def follow(change, only: str | None = None) -> dict:
        nonlocal have, token
        change()
        delta = json.loads(kept.delta_json(token))
        have, token = merge(have, delta), delta["token"]
        assert have == json.loads(kept.snapshot_json())
        if only:
            assert list(delta["devices"]) == [only]
        return delta

    one = loadtest.ieee_of(rows[2][0])
    delta = follow(lambda: report((kept,), rows[2], clock, 99), one)
    assert len(kept.delta_json(token)) < 400 < len(json.dumps(delta)) < 20_000
    follow(lambda: loadtest.send(kept, f"{rows[4][1]}/availability", {"state": "offline"}))
    follow(lambda: setattr(clock, "now", clock.now + 300))
    follow(kept.evaluate_health)
    follow(lambda: loadtest.send(kept, "bridge/devices", loadtest.device_list(rows[:-1])))
    gone = loadtest.ieee_of(rows[-1][0])
    delta = follow(lambda: kept.forget(gone))
    assert delta["removed"] == [gone]
    # Several builds behind: one answer covers them all.
    old = token
    for n in range(3):
        report((kept,), rows[n], clock, 120 + n)
        kept.snapshot_json()
    delta = json.loads(kept.delta_json(old))
    assert sorted(delta["devices"]) == sorted(loadtest.ieee_of(rows[n][0]) for n in range(3))
    assert merge(have, delta) == json.loads(kept.snapshot_json())


def test_delta_says_full_when_it_cannot_tell(pair, monkeypatch):
    kept, _plain, rows, clock = pair
    full = {"full": True}
    assert json.loads(kept.delta_json("00000000-1")) == full  # no build yet, and another start of the app
    _body, token = kept.snapshot_with_token()
    for bad in ("", "nonsense", "00000000-1", f"{kept.boot_id}-999999", f"{kept.boot_id}-0", token + "x"):
        assert json.loads(kept.delta_json(bad)) == full
    # The page's version is still the tracker's: nothing is built.
    builds = []
    monkeypatch.setattr(kept, "_build_parts", lambda now: builds.append(now))
    idle = json.loads(kept.delta_json(token, kept.version))
    assert idle == {"token": token, "full": False, "devices": {}, "removed": [], "sections": {}}
    assert not builds
    monkeypatch.undo()
    # More builds behind than are remembered.
    for n in range(tracker_delta.DELTA_LOG + 2):
        report((kept,), rows[n % 5], clock, 10 + n)
        kept.snapshot_json()
    assert json.loads(kept.delta_json(token)) == full
    # A build with other top-level keys can't be told as a difference.
    _body, token = kept.snapshot_with_token()
    kept.data["setup_done"] = False
    assert json.loads(kept.delta_json(token)) == full
    _body, token = kept.snapshot_with_token()
    assert json.loads(kept.delta_json(token))["full"] is False


def test_stored_page_data_is_shared_and_named(pair):
    kept, _plain, rows, clock = pair
    kept.snapshot_seconds = 5
    body, token = kept.snapshot_with_token()
    assert kept.snapshot_with_token() == (body, token)
    assert kept.snapshot_json() == kept._build_snapshot(clock.now)
    packed, again = kept.snapshot_with_token(gzipped=True)
    assert again == token and packed[:2] == b"\x1f\x8b"


MERGE_CASES = """
const base = { version: "a-1", issues: [1], devices: [{ ieee: "0x1", n: 1 }, { ieee: "0x2", n: 2 }, { ieee: "0x3", n: 3 }] };
const ok = (d) => ({ token: "aaaaaaaa-2", full: false, devices: {}, removed: [], sections: {}, ...d });
const out = [];
out.push(mergeDelta(base, ok({})) === base);
let m = mergeDelta(base, ok({ devices: { "0x2": { ieee: "0x2", n: 9 }, "0x4": { ieee: "0x4", n: 4 } }, removed: ["0x1"], sections: { version: "a-2" }, count: 3 }));
out.push(JSON.stringify(m) === JSON.stringify({ version: "a-2", issues: [1], devices: [{ ieee: "0x2", n: 9 }, { ieee: "0x3", n: 3 }, { ieee: "0x4", n: 4 }] }));
out.push(base.devices.length === 3 && base.version === "a-1");
for (const bad of [null, { full: true }, ok({ devices: [] }), ok({ removed: {} }), ok({ sections: null }), ok({ token: 5 }),
  ok({ sections: { devices: [] } }), ok({ devices: { "0x2": { ieee: "0x9" } }, count: 3 }), ok({ removed: ["0x1"], count: 3 }),
  ok({ sections: { version: "a-2" } })]) out.push(mergeDelta(base, bad) === null);
out.push(mergeDelta(null, ok({})) === null);
console.log(JSON.stringify(out));
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_the_page_merges_a_delta():
    core = (ROOT / "z2m_tracker/app/www/js/core.js").read_text(encoding="utf-8")
    source = core.split("// delta-merge:start")[1].split("// delta-merge:end")[0]
    done = subprocess.run(["node", "-e", source + MERGE_CASES], capture_output=True, text=True, check=True)
    results = json.loads(done.stdout)
    assert len(results) == 14 and all(results)


ROWS_CASES = r"""
const out = [];
const row = (id, html, sig = "") => ({ id, html, sig });
const list = (key, rows, parts = { chips: "3", count: "3 of 3" }) => ({ key, rows, parts });
const base = list("k", [row("0x1", "a", "s"), row("0x2", "b", "s"), row("0x3", "c", "s")]);
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
// Nothing changed: nothing to redraw.
out.push(same(rowsPatch(base, list("k", base.rows.map((r) => ({ ...r })))), { parts: [], rows: [], flash: [] }));
// One row's markup changed, with and without a change worth marking.
out.push(same(rowsPatch(base, list("k", [base.rows[0], row("0x2", "b2", "s"), base.rows[2]])), { parts: [], rows: [1], flash: [] }));
out.push(same(rowsPatch(base, list("k", [base.rows[0], row("0x2", "b2", "s2"), row("0x3", "c2", "s")])), { parts: [], rows: [1, 2], flash: [1] }));
// A count changed.
out.push(same(rowsPatch(base, list("k", base.rows, { chips: "4", count: "3 of 3" })), { parts: ["chips"], rows: [], flash: [] }));
// Anything else: draw in full.
out.push(rowsPatch(base, list("other", base.rows)) === null);
out.push(rowsPatch(base, list("k", base.rows.slice(0, 2))) === null);
out.push(rowsPatch(base, list("k", [...base.rows, row("0x4", "d")])) === null);
out.push(rowsPatch(base, list("k", [base.rows[1], base.rows[0], base.rows[2]])) === null);
out.push(rowsPatch(base, list("k", [base.rows[0], base.rows[1], row("0x9", "c", "s")])) === null);
out.push(rowsPatch(base, list("k", base.rows, { chips: "3" })) === null);
out.push(rowsPatch(base, list("k", base.rows, { chips: "3", total: "3 of 3" })) === null);
out.push(rowsPatch(null, base) === null && rowsPatch(base, null) === null && rowsPatch(base, { key: "k", rows: "x", parts: {} }) === null);
out.push(same(rowsPatch(list("k", []), list("k", [])), { parts: [], rows: [], flash: [] }));
console.log(JSON.stringify(out));
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_the_page_decides_which_rows_to_redraw():
    devices = (ROOT / "z2m_tracker/app/www/js/devices.js").read_text(encoding="utf-8")
    source = devices.split("// rows-patch:start")[1].split("// rows-patch:end")[0]
    done = subprocess.run(["node", "-e", source + ROWS_CASES], capture_output=True, text=True, check=True)
    results = json.loads(done.stdout)
    assert len(results) == 13 and all(results)


def test_a_background_refresh_patches_the_devices_list():
    render = (ROOT / "z2m_tracker/app/www/js/render.js").read_text(encoding="utf-8")
    assert "renderDevices(false, background)" in render


# Health's list: group headers, problem rows and "show all" lines are all rows; a part that is not
# shown is left out of parts.
HEALTH_CASES = r"""
const out = [];
const row = (id, html, sig = "") => ({ id, html, sig });
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
const parts = { status: "2 problems", week: "quiet" };
const base = { key: "k", parts, rows: [row("group offline true", "h1"), row("row a", "a", "s"), row("row b", "b", "s"), row("group tidy false", "h2")] };
const next = (rows, p = parts) => ({ key: "k", parts: p, rows });
// A duration ticked over on one problem: replace it, no highlight.
out.push(same(rowsPatch(base, next([base.rows[0], row("row a", "a later", "s"), base.rows[2], base.rows[3]])), { parts: [], rows: [1], flash: [] }));
// A header's count and a score changed.
out.push(same(rowsPatch(base, next([row("group offline true", "h1 new"), ...base.rows.slice(1)], { ...parts, status: "3 problems" })), { parts: ["status"], rows: [0], flash: [] }));
// A group was closed or opened, a problem went away, came, or changed places: draw in full.
out.push(rowsPatch(base, next([row("group offline false", "h1"), base.rows[3]])) === null);
out.push(rowsPatch(base, next([...base.rows.slice(0, 3), row("group tidy true", "h2")])) === null);
out.push(rowsPatch(base, next([base.rows[0], base.rows[1], base.rows[3]])) === null);
out.push(rowsPatch(base, next([base.rows[0], base.rows[2], base.rows[1], base.rows[3]])) === null);
out.push(rowsPatch(base, next([base.rows[0], base.rows[1], row("row c", "b", "s"), base.rows[3]])) === null);
// A part came (the "do these first" card), went, or was swapped for another: draw in full.
out.push(rowsPatch(base, next(base.rows, { ...parts, dofirst: "1 action" })) === null);
out.push(rowsPatch(base, next(base.rows, { status: "2 problems" })) === null);
out.push(rowsPatch(base, next(base.rows, { status: "2 problems", inc: "power" })) === null);
console.log(JSON.stringify(out));
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_the_page_decides_which_health_rows_to_redraw():
    devices = (ROOT / "z2m_tracker/app/www/js/devices.js").read_text(encoding="utf-8")
    source = devices.split("// rows-patch:start")[1].split("// rows-patch:end")[0]
    done = subprocess.run(["node", "-e", source + HEALTH_CASES], capture_output=True, text=True, check=True)
    results = json.loads(done.stdout)
    assert len(results) == 10 and all(results)


def test_a_background_refresh_patches_health():
    render = (ROOT / "z2m_tracker/app/www/js/render.js").read_text(encoding="utf-8")
    assert "renderHealth(background)" in render
    health = (ROOT / "z2m_tracker/app/www/js/health.js").read_text(encoding="utf-8")
    # Health uses the Devices helper, not a copy of it.
    assert "patchList(healthDrawn, now" in health and "const rowsPatch" not in health
    # A click on a group or "show all" always draws in full.
    actions = (ROOT / "z2m_tracker/app/www/js/actions.js").read_text(encoding="utf-8")
    assert "renderHealth(true)" not in actions
