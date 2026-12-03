"""Which of the app's events the Activity event entity fires for (pure rules in const.py)."""

from __future__ import annotations

import ast
import importlib.util
from pathlib import Path

ROOT = Path(__file__).parent.parent
_spec = importlib.util.spec_from_file_location("z2m_const_ev", ROOT / "custom_components" / "z2m_tracker" / "const.py")
const = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(const)


def _event(n: int, kind: str = "offline") -> dict:
    return {"time": f"2026-06-01T12:00:{n:02d}+00:00", "ieee": "0xf00dcafe00000001", "kind": kind, "detail": ""}


def test_types_are_slugs_and_unknown_kinds_are_other():
    assert const.activity_type("battery replaced") == "battery_replaced"
    assert const.activity_type("re-paired") == "re_paired"
    assert const.activity_type("something a newer app records") == "other"
    assert const.activity_type(None) == "other"
    assert len(set(const.ACTIVITY_TYPES)) == len(const.ACTIVITY_TYPES)


def test_nothing_new_fires_nothing():
    events = [_event(1), _event(2)]
    assert const.events_after(events, const.event_marker(events[-1])) == []
    assert const.events_after([], None) == []


def test_only_events_after_the_marker_oldest_first():
    events = [_event(n) for n in range(1, 6)]
    assert const.events_after(events, const.event_marker(events[1])) == events[2:]


def test_a_burst_is_capped_at_the_newest():
    events = [_event(n) for n in range(1, 41)]
    new = const.events_after(events, const.event_marker(events[0]), limit=20)
    assert new == events[-20:]


def test_a_lost_marker_never_replays_the_list():
    events = [_event(n) for n in range(1, 6)]
    assert const.events_after(events, ("gone", "x", "y", "")) == events[-1:]


def test_every_kind_the_app_records_has_a_type():
    """A kind passed to the app's _add_event as a plain string should be in ACTIVITY_KINDS, so it
    gets its own event type rather than "other"."""
    found: set[str] = set()
    for path in (ROOT / "z2m_tracker" / "app").glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, ast.Call) and getattr(node.func, "attr", "") == "_add_event" and len(node.args) >= 5:
                kind = node.args[4]
                options = [kind.body, kind.orelse] if isinstance(kind, ast.IfExp) else [kind]
                found |= {o.value for o in options if isinstance(o, ast.Constant) and isinstance(o.value, str)}
    assert found, "no _add_event calls found"
    assert not found - set(const.ACTIVITY_KINDS), found - set(const.ACTIVITY_KINDS)
