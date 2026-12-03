"""The app's change counters behind /api/wait: `version` for changes the integration must fetch at
once, `soft_revision` for the small ones (a reading, a last-seen time) it fetches now and then."""

from __future__ import annotations

import ast
from pathlib import Path

APP = Path(__file__).parent.parent / "z2m_tracker" / "app"
INTEGRATION = Path(__file__).parent.parent / "custom_components" / "z2m_tracker"


def test_a_structural_change_makes_a_new_version(tracker):
    before = tracker.version
    tracker._changed(structural=True)
    assert tracker.version != before


def test_a_small_change_keeps_the_version_and_counts_as_soft(tracker):
    version, soft = tracker.version, tracker.soft_revision
    tracker._changed(structural=False)
    assert tracker.version == version
    assert tracker.soft_revision == soft + 1


def test_the_app_says_it_can_wait():
    """The integration only opens /api/wait when /api/version carries "wait": true."""
    tree = ast.parse((APP / "main.py").read_text())
    payload = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "version_payload")
    keys = {k.value for node in ast.walk(payload) if isinstance(node, ast.Dict) for k in node.keys}
    assert {"version", "app", "soft", "wait"} <= keys


def test_wait_is_bounded_below_the_request_timeouts():
    """The app holds the request for at most WAIT_MAX_SECONDS: under its own socket timeout, and
    under the integration's request timeout so a quiet wait is never mistaken for a dead app."""
    source = (APP / "main.py").read_text()
    wait_max = float(source.split("WAIT_MAX_SECONDS = ", 1)[1].split("\n", 1)[0])
    client = (INTEGRATION / "tracker.py").read_text()
    wait_seconds = float(client.split("WAIT_SECONDS = ", 1)[1].split("\n", 1)[0])
    assert wait_seconds <= wait_max < 60
