"""The Devices tab's Rooms view groups devices by area (www/js/rooms.js), run in node. Skipped when node isn't installed."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "z2m_tracker" / "app" / "www" / "js" / "rooms.js"
NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(NODE is None, reason="node is not installed")

BAD = {"kind": "offline", "label": "Offline", "level": "bad"}
WARN = {"kind": "weak_signal", "label": "Weak signal", "level": "warn"}


def item(n: int, area: str | None, *lines: dict, **facts) -> dict:
    return {"ieee": f"0xf00dcafe000000{n:02x}", "name": f"Sim {n}", "area": area, "lines": list(lines), **facts}


def run(expr: str, *args):
    code = f"const r = require({json.dumps(str(SCRIPT))}); const a = {json.dumps(list(args))}; console.log(JSON.stringify({expr}));"
    out = subprocess.run([NODE, "-e", code], capture_output=True, text=True, check=True, timeout=30)
    return json.loads(out.stdout)


def rooms(items: list[dict]) -> list[dict]:
    return run("r.roomsOf(a[0])", items)


def test_rooms_sort_worst_first_then_by_name_with_no_area_last():
    items = [
        item(1, "Sim loft"),
        item(2, "Sim hall", WARN),
        item(3, None, BAD),
        item(4, "Sim garage", BAD),
        item(5, "Sim attic"),
        item(6, "Sim den", WARN),
    ]
    got = rooms(items)
    assert [r["area"] for r in got] == ["Sim garage", "Sim den", "Sim hall", "Sim attic", "Sim loft", ""]
    assert [r["level"] for r in got] == ["bad", "warn", "warn", "ok", "ok", "bad"]


def test_a_room_counts_its_devices_and_puts_the_worst_line_first():
    items = [item(1, "Sim hall", WARN), item(2, "Sim hall"), item(3, "Sim hall", WARN, BAD), item(4, "Sim hall")]
    (room,) = rooms(items)
    assert (room["count"], room["fine"], room["level"]) == (4, 2, "bad")
    assert [(line["ieee"], line["level"]) for line in room["lines"]] == [
        (items[2]["ieee"], "bad"),
        (items[0]["ieee"], "warn"),
        (items[2]["ieee"], "warn"),
    ]
    assert room["lines"][0]["name"] == "Sim 3" and room["lines"][0]["label"] == "Offline"
    assert room["ieees"] == [x["ieee"] for x in items]


def test_updates_are_counted_and_do_not_make_a_room_unhealthy():
    (room,) = rooms([item(1, "Sim kitchen", update=True), item(2, "Sim kitchen")])
    assert (room["level"], room["fine"], room["updates"], room["lines"]) == ("ok", 2, 1, [])


def test_removed_devices_are_neither_fine_nor_a_problem():
    got = rooms(
        [item(1, "Sim shed", BAD, gone=True, update=True), item(2, "Sim porch", gone=True), item(3, "Sim porch")]
    )
    by_area = {r["area"]: r for r in got}
    shed, porch = by_area["Sim shed"], by_area["Sim porch"]
    assert (shed["level"], shed["fine"], shed["gone"], shed["updates"], shed["lines"]) == ("none", 0, 1, 0, [])
    assert (porch["level"], porch["fine"], porch["gone"], porch["count"]) == ("ok", 1, 1, 2)


def test_healthy_devices_without_an_area_have_no_level():
    got = rooms([item(1, None), item(2, ""), item(3, "  ")])
    assert len(got) == 1
    assert (got[0]["area"], got[0]["count"], got[0]["fine"], got[0]["level"]) == ("", 3, 3, "none")


def test_no_devices_make_no_rooms():
    assert rooms([]) == []


def test_a_card_shows_three_lines_and_counts_the_rest():
    (room,) = rooms([item(n, "Sim hall", WARN) for n in range(1, 6)])
    top = run("r.roomTop(a[0])", room)
    assert len(top["shown"]) == 3 and top["more"] == 2
    assert run("r.roomTop(a[0])", {**room, "lines": room["lines"][:2]})["more"] == 0
