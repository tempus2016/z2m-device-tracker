"""Simple or Advanced: how much of the sidebar the user sees.

Simple hides the expert pages and uses plain words; Advanced shows everything. Nothing is removed in
either mode, the page only draws less. history.json keeps the choice in "ui_mode", so it follows the
user to every browser. No key means it was never decided: the next start decides, once. A new install
starts in Simple. An install already in use stays in Advanced, so an update changes nothing by surprise.
"""

from __future__ import annotations

from typing import Any

SIMPLE = "simple"
ADVANCED = "advanced"
MODES = (SIMPLE, ADVANCED)


def clean(value: Any) -> str:
    """The mode the page asked for, or ValueError."""
    if isinstance(value, str) and value in MODES:
        return value
    raise ValueError("must be simple or advanced")


def current(stored: Any) -> str:
    """The mode the page shows: what is stored, or Advanced when nothing usable is."""
    return stored if isinstance(stored, str) and stored in MODES else ADVANCED


def decide(stored: Any, fresh: bool) -> str | None:
    """The value to store in "ui_mode" at start-up, or None to leave what is stored.

    A stored mode is the user's choice (or a decision already made) and is never changed here.
    """
    if isinstance(stored, str) and stored in MODES:
        return None
    return SIMPLE if fresh else ADVANCED
