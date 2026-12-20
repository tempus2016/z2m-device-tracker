"""Which ticked devices a bulk action applies to (www/js/select.js), run in node. Skipped when node isn't installed."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "z2m_tracker" / "app" / "www" / "js" / "select.js"
NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(NODE is None, reason="node is not installed")


def item(n: int, **facts) -> dict:
    base = {"ieee": f"0xf00dcafe000000{n:02x}", "status": "active", "type": "EndDevice", "profile": "default"}
    return {**base, "critical": False, "open": [], "muted": [], "suggests": [], "tasks": [], **facts}


def run(expr: str, *args):
    code = f"const s = require({json.dumps(str(SCRIPT))}); const a = {json.dumps(list(args))}; console.log(JSON.stringify({expr}));"
    out = subprocess.run([NODE, "-e", code], capture_output=True, text=True, check=True, timeout=30)
    return json.loads(out.stdout)


def plan(action: str, items: list[dict], arg=None) -> tuple[list[str], list[list]]:
    result = run("s.selPlan(a[0], a[1], a[2])", action, items, arg)
    return [x["ieee"] for x in result["todo"]], result["skipped"]


def test_profile_skips_removed_devices_and_ones_already_on_it():
    items = [
        item(1),
        item(2, profile="regular"),
        item(3, status="removed"),
        item(4, type="Coordinator"),
        item(5, profile="custom"),
    ]
    todo, skipped = plan("profile", items, "regular")
    assert todo == [items[0]["ieee"], items[4]["ieee"]]
    assert skipped == [["removed", 2], ["same", 1]]


def test_profile_default_counts_a_device_with_no_profile_as_already_set():
    items = [item(1, profile=None), item(2, profile="chatty")]
    assert plan("profile", items, "default") == ([items[1]["ieee"]], [["same", 1]])


def test_critical_and_not_critical_are_mirror_images():
    items = [item(1), item(2, critical=True), item(3, status="removed", critical=True)]
    assert plan("critical", items) == ([items[0]["ieee"]], [["removed", 1], ["same", 1]])
    assert plan("uncritical", items) == ([items[1]["ieee"]], [["removed", 1], ["same", 1]])


def test_mute_needs_an_open_problem_and_unmute_an_ignored_one():
    items = [item(1, open=["offline"]), item(2, muted=[["battery_low", None]]), item(3)]
    assert plan("mute", items) == ([items[0]["ieee"]], [["no_problems", 2]])
    assert plan("unmute", items) == ([items[1]["ieee"]], [["not_muted", 2]])


def test_task_goes_only_to_devices_it_suits_that_lack_it():
    key, title = "maint.s.smoke_test", "Test smoke alarm"
    items = [
        item(1, suggests=[key]),
        item(2, suggests=["maint.s.leak_test"]),
        item(3, suggests=[key], tasks=[title]),
        item(4, suggests=[key], status="removed"),
    ]
    todo, skipped = plan("task", items, {"key": key, "title": title})
    assert todo == [items[0]["ieee"]]
    assert skipped == [["removed", 1], ["not_kind", 1], ["has_task", 1]]


def test_everything_applies_gives_no_skips_and_unknown_action_does_nothing():
    items = [item(1), item(2)]
    assert plan("critical", items) == ([x["ieee"] for x in items], [])
    assert plan("no-such-action", items)[0] == []


def test_days_left_for_putting_an_ignore_back():
    now = 1_800_000_000_000
    assert run("s.selDaysLeft(a[0], a[1])", None, now) is None
    assert run("s.selDaysLeft(a[0], a[1])", "2027-01-17T08:00:00+00:00", now) == pytest.approx(2.0)
    assert run("s.selDaysLeft(a[0], a[1])", "2020-01-01T00:00:00+00:00", now) == 0
