"""Map playback: the frames made from stored scans, what counts as a change, the route and the page's script."""

from __future__ import annotations

import gzip
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest
import scan_playback
from scan_playback import FRAMES, LINK_SHIFT, changes, page, present

WWW = Path(__file__).resolve().parents[1] / "z2m_tracker" / "app" / "www"
COORD = "0xf00dcafe00000001"
HALL = "0xf00dcafe00000002"
LANDING = "0xf00dcafe00000003"
PORCH = "0xf00dcafe00000004"
DOOR = "0xf00dcafe00000005"
SHED = "0xf00dcafe00000006"


def scan(day: int, parents: dict | None = None, links: list | None = None) -> dict:
    return {"at": f"2026-06-{day:02}T03:00:00+00:00", "parents": parents or {}, "links": links or []}


def test_moved_new_back_and_gone():
    before = scan(1, {PORCH: [HALL, 90], DOOR: [HALL, 80]})
    after = scan(2, {PORCH: [LANDING, 120], SHED: [HALL, None]})
    found = changes(before, after, {PORCH, HALL, DOOR, LANDING})
    assert found["moved"] == [[PORCH, HALL, LANDING, 90, 120]]
    assert found["new"] == [SHED]
    assert found["back"] == [LANDING]
    assert found["gone"] == [DOOR]


def test_the_same_scan_twice_changes_nothing():
    one = scan(1, {PORCH: [HALL, 90]}, [[COORD, HALL, 100]])
    assert not any(changes(one, scan(2, one["parents"], one["links"]), present(one)).values())


def test_a_link_that_lost_its_place_to_one_about_as_strong_is_not_lost():
    # Each router stores its strongest few links only: these two took turns.
    before = scan(1, links=[[COORD, HALL, 100], [COORD, LANDING, 90], [HALL, LANDING, 95], [HALL, SHED, 91]])
    after = scan(2, links=[[COORD, HALL, 100], [COORD, LANDING, 90], [HALL, LANDING, 95], [LANDING, SHED, 88]])
    # SHED keeps fewer than two links, so the link it had there would have been stored.
    found = changes(before, after, present(before))
    assert found["links_lost"] == [[HALL, SHED, 91]] and found["links_new"] == [[LANDING, SHED, 88]]
    more = [[SHED, COORD, 85], [SHED, PORCH, 84], [HALL, PORCH, 90]]
    before["links"] += more
    after["links"] += more
    found = changes(before, after, present(before))
    assert found["links_lost"] == [] and found["links_new"] == []


def test_a_link_much_stronger_than_what_was_kept_is_lost():
    rest = [[COORD, HALL, 100], [HALL, LANDING, 60], [COORD, LANDING, 70]]
    before = scan(1, links=[*rest, [HALL, PORCH, 60 + LINK_SHIFT], [PORCH, LANDING, 60], [PORCH, COORD, 90]])
    after = scan(2, links=[*rest, [PORCH, LANDING, 60], [PORCH, COORD, 90]])
    assert changes(before, after, present(before))["links_lost"] == [[HALL, PORCH, 60 + LINK_SHIFT]]
    assert changes(after, before, present(before))["links_new"] == [[HALL, PORCH, 60 + LINK_SHIFT]]


def test_links_of_a_device_that_is_gone_or_now_a_parent_are_not_listed():
    before = scan(1, links=[[COORD, HALL, 100], [HALL, LANDING, 90]])
    assert changes(before, scan(2, links=[[COORD, HALL, 100]]), present(before))["links_lost"] == []
    # The same pair, stored as child and parent this time.
    joined = scan(2, {LANDING: [HALL, 90]}, [[COORD, HALL, 100]])
    assert changes(before, joined, present(before))["links_lost"] == []


def test_links_without_a_strength():
    before = scan(1, links=[[COORD, HALL, None], [HALL, LANDING, None], [COORD, LANDING, None]])
    after = scan(2, links=[[HALL, LANDING, None], [COORD, LANDING, None]])
    assert changes(before, after, present(before))["links_lost"] == [[COORD, HALL, None]]


def test_page_points_into_one_device_list():
    scans = [scan(1, {PORCH: [HALL, 90]}), scan(2, {PORCH: [LANDING, 80]}, [[HALL, LANDING, 70]]), scan(3)]
    got = page(scans, scans[0]["at"])
    assert got["devices"] == [HALL, LANDING, PORCH]
    # Where each device was last, also when the last scan missed it.
    assert got["home"] == [[2, 1]]
    first, second, third = got["frames"]
    assert first == {"at": scans[0]["at"], "parents": [[2, 0, 90]], "links": [], "changes": None}
    assert second["changes"]["moved"] == [[2, 0, 1, 90, 80]] and second["changes"]["new"] == [1]
    assert third["changes"]["gone"] == [0, 1, 2]


def test_page_is_short_and_starts_anywhere():
    scans = [scan(day, {PORCH: [HALL if day % 2 else LANDING, 90]}) for day in range(1, 21)]
    got = page(scans, scans[4]["at"])
    assert [f["at"] for f in got["frames"]] == [s["at"] for s in scans[4 : 4 + FRAMES]]
    # The first frame of a page knows the scan before it, and the scans before that.
    assert got["frames"][0]["changes"]["moved"] and got["frames"][0]["changes"]["back"] == [0]
    assert len(page(scans, scans[-1]["at"])["frames"]) == 1
    assert page(scans, "2026-06-01") is None and page([], "") is None


def test_forty_big_scans_stay_small_on_the_way():
    # 150 devices, 40 of them routers with 4 links each.
    ids = [f"0xf00dcafe{n:08x}" for n in range(150)]
    scans = [
        scan(
            1 + n % 28,
            {i: [ids[(k + n) % 40], 40 + (k * 7 + n) % 200] for k, i in enumerate(ids[40:])},
            [[ids[a], ids[(a + b + n) % 40], 30 + (a * b + n) % 220] for a in range(40) for b in range(1, 5)],
        )
        for n in range(FRAMES)
    ]
    small = json.dumps(page(scans, scans[0]["at"]), separators=(",", ":")).encode()
    assert len(small) < len(json.dumps(scans)) * 0.6
    assert len(gzip.compress(small, 5)) < 40_000


# ------------------------------------------------------------------ route


@pytest.fixture
def get(tracker, monkeypatch):
    import main  # noqa: F401 - web_server reads the state main builds, so main loads first
    import web_server

    tracker.scans = {"zigbee2mqtt": [scan(1, {PORCH: [HALL, 90]}), scan(2, {PORCH: [LANDING, 80]})]}
    monkeypatch.setitem(web_server.Handler._get.__globals__, "tracker", tracker)

    def ask(path: str, encoding: str = "") -> tuple[int, dict]:
        handler = object.__new__(web_server.Handler)
        handler.path, handler.headers = path, {"Accept-Encoding": encoding}
        answers = []
        handler._allowed = lambda: True
        handler._demo_view = lambda: None
        handler._json = lambda status, payload: answers.append((status, payload))
        handler._send = lambda status, body, extra=None: answers.append(
            (status, json.loads(gzip.decompress(body) if encoding else body))
        )
        handler._get()
        return answers[0]

    return ask


@pytest.mark.parametrize("plus", ["%2B", "+", "%20"])
def test_route_finds_the_scan_however_the_plus_arrives(get, plus):
    status, answer = get(f"/api/scans/frames?net=zigbee2mqtt&from=2026-06-01T03%3A00%3A00{plus}00%3A00")
    assert status == 200 and len(answer["frames"]) == 2


def test_route_zips_and_refuses_what_it_does_not_know(get):
    url = "/api/scans/frames?net=zigbee2mqtt&from="
    assert get(f"{url}2026-06-02T03:00:00%2B00:00", "gzip")[1]["frames"][0]["changes"]["moved"]
    assert get("/api/scans/frames?net=other&from=x")[0] == 400
    assert get("/api/scans/frames")[0] == 400
    assert get(url)[0] == 404
    assert get(f"{url}../scans.json")[0] == 404


# ------------------------------------------------------------------ page


def test_the_page_has_a_text_for_everything():
    english = json.loads((WWW / "i18n/en.json").read_text(encoding="utf-8"))
    script = (WWW / "js/playback.js").read_text(encoding="utf-8")
    speeds = re.findall(r"(\w+): \d+", re.search(r"PB_SPEED = \{(.*?)\}", script).group(1))
    wanted = [f"playback.speed_{s}" for s in speeds]
    wanted += [f"playback.key.{k}" for k in ("moved", "was", "link_new", "link_lost", "same", "in", "gone")]
    wanted += re.findall(r'"(playback\.[a-z_.]+)"', script)
    assert speeds and [k for k in wanted if k not in english] == []


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_the_page_reads_the_frames_the_app_sends():
    script = (WWW / "js/playback.js").read_text(encoding="utf-8")
    code = script[script.index("  const pbUnpack") : script.index("  // Everything the stored scans show")]
    scans = [scan(1, {PORCH: [HALL, 90]}, [[COORD, HALL, 99]]), scan(2, {PORCH: [LANDING, 80]})]
    out = subprocess.run(
        [
            "node",
            "-e",
            f"{code}\nconst f = pbUnpack({json.dumps(page(scans, scans[0]['at']))});"
            "console.log(JSON.stringify([[...f[0].present].sort(), f[0].links, f[0].changes, [...f[1].parents], f[1].changes]))",
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    there, links, first, parents, second = json.loads(out.stdout)
    assert there == [COORD, HALL, PORCH] and first is None
    assert links == [{"a": COORD, "b": HALL, "lqi": 99, "parent": False}]
    assert parents == [[PORCH, {"ieee": LANDING, "lqi": 80}]]
    assert second["moved"] == [{"dev": PORCH, "from": HALL, "to": LANDING, "oldQ": 90, "newQ": 80}]
    assert second["new"] == [LANDING] and second["gone"] == [COORD, HALL]
    assert scan_playback.FRAMES == int(re.search(r"PB_STEP = (\d+)", script).group(1))
