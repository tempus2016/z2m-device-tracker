"""The wall view (#wall): which tiles it draws, and how the page wires it in.

The deciding lives in www/js/wall.js as plain functions with no page behind them, so node can load the
file and run them. Those tests are skipped where node is not installed.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
WWW = ROOT / "z2m_tracker" / "app" / "www"
WALL = WWW / "js" / "wall.js"
PAGE = (WWW / "index.html").read_text(encoding="utf-8")
NODE = shutil.which("node")

needs_node = pytest.mark.skipif(NODE is None, reason="node is not installed")


def run(expr: str, *args):
    """What a JavaScript expression over wall.js (`w`) and the JSON arguments (`a`) gives."""
    script = (
        "const w = require(process.argv[1]);"
        "const a = JSON.parse(process.argv[2]);"
        f"process.stdout.write(JSON.stringify({expr}));"
    )
    out = subprocess.run(  # noqa: S603 - node on a file from this repo
        [NODE, "-e", script, str(WALL), json.dumps(list(args))], capture_output=True, text=True, check=True, timeout=30
    )
    return json.loads(out.stdout)


def net(name: str, count: int = 5, offline: int = 0, down: bool = False) -> dict:
    return {"bt": name, "count": count, "offline": offline, "down": down}


@needs_node
def test_at_most_three_problems_lead():
    plan = run("w.wallPlan(a[0], a[1], a[2])", ["a", "b", "c", "d", "e"], [net("zigbee2mqtt")], {"est": 9})
    assert plan["issues"] == ["a", "b", "c"]
    assert [n["bt"] for n in plan["nets"]] == ["zigbee2mqtt"]
    assert plan["other"] is None
    assert plan["battery"] == {"est": 9}


@needs_node
def test_nothing_to_show_gives_no_tiles():
    plan = run("w.wallPlan(a[0], a[1], a[2])", [], [], None)
    assert plan == {"issues": [], "nets": [], "other": None, "battery": None}


@needs_node
def test_networks_that_do_not_fit_are_added_up_and_trouble_stays_in_view():
    nets = [net("zigbee2mqtt"), net("zha"), net("matter"), net("wifi", 11, 2), net("bluetooth"), net("zwave", 7)]
    plan = run("w.wallPlan(a[0], a[1], a[2])", ["a", "b", "c"], nets, {"est": 9})
    # 8 tiles: 3 problems, the battery, so 4 are left: 3 networks and one "more networks" tile.
    assert [n["bt"] for n in plan["nets"]] == ["wifi", "zigbee2mqtt", "zha"]
    assert plan["other"] == {"networks": 3, "count": 17, "offline": 0, "down": False}
    total = len(plan["issues"]) + len(plan["nets"]) + 1 + 1
    assert total == run("w.WALL_MAX")


@needs_node
def test_a_network_that_is_down_marks_the_summed_tile():
    nets = [net(f"zigbee2mqtt_{n}", 2, 1) for n in range(6)] + [net("zwave", 3, 0, True)]
    plan = run("w.wallPlan(a[0], a[1], a[2], 4)", [], nets, None)
    assert [n["bt"] for n in plan["nets"]] == ["zigbee2mqtt_0", "zigbee2mqtt_1", "zigbee2mqtt_2"]
    assert plan["other"] == {"networks": 4, "count": 9, "offline": 3, "down": True}


@needs_node
@pytest.mark.parametrize(
    ("tiles", "wide", "tall"),
    [(0, 1, 1), (1, 1, 1), (3, 3, 1), (4, 2, 2), (5, 3, 2), (6, 3, 2), (7, 4, 2), (8, 4, 2)],
)
def test_columns_keep_every_tile_on_screen(tiles: int, wide: int, tall: int):
    assert run("w.wallCols(a[0])", tiles) == {"wide": wide, "tall": tall}


@needs_node
@pytest.mark.parametrize(
    ("query", "theme"),
    [
        ("theme=dark", "dark"),
        ("theme=light", "light"),
        ("dark", "dark"),
        ("light", "light"),
        ("", None),
        ("theme=pink", None),
    ],
)
def test_the_address_can_force_a_theme(query: str, theme: str | None):
    assert run("w.wallThemeOf(new URLSearchParams(a[0]))", query) == theme


def test_the_page_offers_the_wall_view():
    # A menu entry, and "wall" among the views, which is where the search and the #wall address come from.
    assert re.search(r'<button data-act="wall" role="menuitem" tabindex="-1">', PAGE)
    device = (WWW / "js" / "device.js").read_text(encoding="utf-8")
    assert re.search(r'const VIEWS = \[[^\]]*"wall"[^\]]*\];', device)
    render = (WWW / "js" / "render.js").read_text(encoding="utf-8")
    assert 'else if (state.view === "wall") renderWall();' in render
    # It loads after the scripts whose names it uses at load time, and before start-up.
    scripts = re.findall(r'<script src="js/([a-z]+)\.js"></script>', PAGE)
    assert scripts.index("actions") < scripts.index("wall") < scripts.index("boot")


def test_the_wall_view_has_one_control_and_no_links():
    text = WALL.read_text(encoding="utf-8")
    assert text.count("<button") == 1
    assert 'data-act="wall-exit" aria-label=' in text
    assert "<a " not in text and "data-open" not in text
