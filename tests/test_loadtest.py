"""scripts/loadtest.py: a small run end to end, so the load test keeps working as the app changes."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

SCRIPT = Path(__file__).parent.parent / "scripts" / "loadtest.py"


def _load():
    spec = importlib.util.spec_from_file_location("loadtest", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_small_network_is_measured():
    loadtest = _load()
    result = loadtest.measure(20, days=1, runs=1, profile=False, http=False)
    assert result["devices"] == 20 and result["routers"] == 6
    # Every device reported through handle_message and is in the page data.
    assert result["build"]["messages"] > 20 * 24
    snapshot = result["snapshot"]
    assert snapshot["raw_bytes"] > snapshot["gzip_bytes"] > 0
    assert snapshot["per_device_raw_bytes"] > 500
    for step in (snapshot["build"], snapshot["build_after_one_change"], result["health"], result["load"]):
        assert step["median_ms"] > 0
    assert result["messages_1000"]["total_ms"] > 0
    assert {"history.json", "metrics.json", "scans.json"} <= set(result["files"])
    assert all(size > 0 for size in result["files"].values())
    assert result["memory"]["rss_peak_mb"] > 0
    assert result["assets"]["raw"] > result["assets"]["gzip"] > 0
    assert any(row["file"] == "index.html" for row in result["assets"]["files"])
    # The table and --json are both made from this.
    json.dumps(result)
    assert len(loadtest.table_rows(result)) > 15


def test_home_is_the_same_every_run():
    loadtest = _load()
    import random

    first = loadtest.make_home(40, random.Random(1))
    assert first == loadtest.make_home(40, random.Random(1))
    assert len({row[1] for row in first}) == 40
    assert all(row[0] != row[4] for row in first)


def test_temporary_folder_is_removed(monkeypatch, tmp_path):
    loadtest = _load()
    made = []

    def mkdtemp(prefix=""):
        path = tmp_path / f"{prefix}{len(made)}"
        path.mkdir()
        made.append(path)
        return str(path)

    monkeypatch.setattr(loadtest.tempfile, "mkdtemp", mkdtemp)
    loadtest.measure(5, days=0.5, runs=1, profile=False, http=False)
    assert made and not made[0].exists()
