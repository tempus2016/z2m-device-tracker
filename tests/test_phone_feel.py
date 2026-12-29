"""Rules that keep the sidebar comfortable on a phone. A desktop browser doesn't show any of these faults."""

from __future__ import annotations

import re
from pathlib import Path

WWW = Path(__file__).parents[1] / "z2m_tracker/app/www"
CSS = (WWW / "app.css").read_text(encoding="utf-8")


def test_a_hover_look_needs_a_real_mouse():
    """A touch screen keeps :hover on after a tap, so the look would stick."""
    gate = "@media (hover: hover) and (pointer: fine)"
    loose = [line.strip()[:90] for line in CSS.splitlines() if ":hover" in line and gate not in line]
    # This one only darkens text on a grey row, so it can stay on.
    assert [line for line in loose if not line.startswith(":is(.mode-seg")] == []


def test_the_page_reaches_the_screen_edges_and_keeps_clear_of_them():
    assert "viewport-fit=cover" in (WWW / "index.html").read_text(encoding="utf-8")
    for side, name in (("top", "sat"), ("bottom", "sab"), ("left", "sal"), ("right", "sar")):
        assert f"--{name}: env(safe-area-inset-{side}, 0px);" in CSS


def test_the_wifi_channels_field_can_take_a_comma():
    """A phone's number pad has no comma, and the field takes "1, 6, 11"."""
    fields = [
        tag
        for path in (WWW / "js").glob("*.js")
        for tag in re.findall(r"<input [^\n]*?>", path.read_text(encoding="utf-8"))
        if "settings.wifi_placeholder" in tag
    ]
    assert fields and not [tag for tag in fields if "inputmode" in tag]
