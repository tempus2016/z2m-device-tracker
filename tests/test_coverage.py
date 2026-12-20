"""The floor plan's Coverage mode: the sums in www/js/coverage.js, run in node.

The file is a plain browser script that also exports its functions when node loads it, so these
tests call the same code the page runs. They are skipped when node is not installed.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "z2m_tracker" / "app" / "www" / "js" / "coverage.js"
NODE = shutil.which("node")

pytestmark = pytest.mark.skipif(NODE is None, reason="node is not installed")

# Invented devices: three in a row along the top of a floor, strong on the left and weak on the right.
POINTS = [
    {"x": 0.1, "y": 0.1, "value": 0.9, "name": "Sim Plug Kitchen"},
    {"x": 0.3, "y": 0.1, "value": 0.5, "name": "Sim Bulb Lounge"},
    {"x": 0.5, "y": 0.1, "value": 0.1, "name": "Sim Motion Hall"},
]


def run(name: str, *args):
    """Call one exported function with JSON arguments and return its JSON result."""
    code = "const c = require(process.argv[1]); const a = JSON.parse(process.argv[3]); console.log(JSON.stringify(c[process.argv[2]](...a) ?? null));"
    out = subprocess.run(
        [NODE, "-e", code, str(SCRIPT), name, json.dumps(args)], capture_output=True, text=True, timeout=30, check=True
    )
    return json.loads(out.stdout)


def test_grid_has_the_asked_size():
    grid = run("coverageGrid", POINTS, 20, 10, 0.3)
    assert len(grid) == 10
    assert all(len(row) == 20 for row in grid)


def test_cell_at_a_device_takes_about_its_value_and_values_stay_in_range():
    grid = run("coverageGrid", POINTS, 20, 10, 0.3)
    assert grid[1][2] > 0.8  # x 0.1 of 20 columns, y 0.1 of 10 rows: the strong device's own cell
    assert grid[1][10] < 0.2  # the weak device's own cell
    shaded = [v for row in grid for v in row if v is not None]
    assert min(shaded) >= 0.1 - 1e-9 and max(shaded) <= 0.9 + 1e-9


def test_value_falls_from_the_strong_device_to_the_weak_one():
    row = run("coverageGrid", POINTS, 20, 10, 0.3)[1]
    assert row[2] > row[4] > row[6] > row[8] > row[10]


def test_cells_out_of_reach_stay_empty():
    grid = run("coverageGrid", POINTS, 20, 10, 0.3)
    # Reach is 0.3 of the long side, 6 cells: the far right and the bottom right have no device that close.
    assert grid[1][19] is None
    assert grid[9][19] is None
    assert grid[1][13] is not None


def test_fewer_than_three_points_gives_nothing():
    assert run("coverageGrid", POINTS[:2], 20, 10, 0.3) is None
    assert run("coverageGrid", [], 20, 10, 0.3) is None
    assert run("coverageGrid", POINTS[:2], 20, 10, 0.3, 2) is not None


def test_points_without_a_value_are_ignored():
    no_signal = {"x": 0.9, "y": 0.9, "value": None, "name": "Sim Remote Bedroom"}
    assert run("coverageGrid", [*POINTS[:2], no_signal], 20, 10, 0.3) is None
    grid = run("coverageGrid", [*POINTS, no_signal], 20, 10, 0.3)
    assert grid[9][18] is None


def test_bad_grid_or_radius_gives_nothing():
    assert run("coverageGrid", POINTS, 0, 10, 0.3) is None
    assert run("coverageGrid", POINTS, 20, 10, 0) is None


def test_norm_puts_zigbee_and_dbm_on_one_scale():
    # Link quality: weak under 50, strong from 100.
    assert run("coverageNorm", 0, None) == 0
    assert run("coverageNorm", 50, None) == pytest.approx(1 / 3)
    assert run("coverageNorm", 100, None) == pytest.approx(2 / 3)
    assert run("coverageNorm", 255, None) == 1
    # dBm with limits [strong, fair, weak]: the same thirds.
    cut = [-55, -67, -75]
    assert run("coverageNorm", -75, cut) == pytest.approx(1 / 3)
    assert run("coverageNorm", -67, cut) == pytest.approx(2 / 3)
    assert run("coverageNorm", -40, cut) == 1
    assert run("coverageNorm", -120, cut) == 0
    assert run("coverageNorm", None, None) is None
    assert run("coverageNorm", "80", None) is None


def test_ends_name_the_strongest_and_weakest_device():
    ends = run("coverageEnds", POINTS)
    assert ends["strong"]["name"] == "Sim Plug Kitchen"
    assert ends["weak"]["name"] == "Sim Motion Hall"
    assert run("coverageEnds", []) is None


def test_cells_follow_the_image_shape():
    assert run("coverageCells", 1600, 800) == [48, 24]
    assert run("coverageCells", 800, 1600) == [24, 48]
    assert run("coverageCells", 0, 0) == [48, 48]


def test_colour_ramp_runs_red_amber_green():
    red, amber, green = [219, 68, 55], [255, 166, 0], [67, 160, 71]
    assert run("coverageColour", 0, red, amber, green) == red
    assert run("coverageColour", 0.5, red, amber, green) == amber
    assert run("coverageColour", 1, red, amber, green) == green
