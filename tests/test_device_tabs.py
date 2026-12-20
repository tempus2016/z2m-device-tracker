"""Device tabs: empty tabs are hidden, extra tabs go in a More menu, the last tab is remembered.

There is no JS test harness, so the wiring tests read the sidebar's source. The predicate table
(TAB_HAS) is a plain object of small functions: when node is installed it is cut out of device.js
and run against invented devices; without node that test is skipped.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

WWW = Path(__file__).parent.parent / "z2m_tracker" / "app" / "www"
DEVICE = (WWW / "js" / "device.js").read_text(encoding="utf-8")
BOOT = (WWW / "js" / "boot.js").read_text(encoding="utf-8")
RENDER = (WWW / "js" / "render.js").read_text(encoding="utf-8")
CSS = (WWW / "app.css").read_text(encoding="utf-8")


def _block(start: str, end: str) -> str:
    i = DEVICE.index(start)
    return DEVICE[i : DEVICE.index(end, i) + len(end)]


def _tab_keys() -> set[str]:
    return set(re.findall(r'\["([a-z]+)", "[a-z_.]+"', _block("const DEVICE_TABS = [", "\n  ];")))


def test_every_tab_has_a_predicate_and_the_reverse():
    table = _block("const TAB_HAS = {", "\n  };")
    keys = set(re.findall(r"^\s{4}([a-z]+): \(", table, re.M))
    assert keys == _tab_keys()
    assert {"overview", "history", "asset", "battery", "messages", "community"} <= keys


def test_overview_history_and_notes_always_show():
    table = _block("const TAB_HAS = {", "\n  };")
    for key in ("overview", "info", "history", "asset"):
        assert f"{key}: () => true," in table


def test_both_layouts_build_their_tabs_from_the_table():
    assert 'const tabs = deviceTabs(d, "sheet");' in DEVICE
    assert 'const tabs = deviceTabs(d, "page");' in DEVICE
    assert DEVICE.count("${tabStrip(tabs)}") == 2


def test_more_menu_has_menu_semantics_and_keeps_the_open_tab():
    strip = _block("const tabStrip = ", "</span></span></div>`;")
    assert 'role="tablist"' in strip
    assert 'data-act="dev-more" aria-haspopup="menu" aria-expanded="false"' in strip
    assert 'class="menu" role="menu" hidden' in strip
    fit = _block("const fitTabs = ", "\n  });")
    assert 'getAttribute("aria-selected") === "true") continue;' in fit
    assert 'role="menuitem" tabindex="-1" data-tab=' in fit
    # The shared device menu code gives arrow keys, Home, End, Escape and Tab.
    assert 'closest?.(".dev-more")' in BOOT


def test_tab_row_does_not_wrap_or_scroll():
    assert re.search(r"\.more-tabs \.tab-row \{[^}]*overflow: hidden;", CSS)
    assert not re.search(r"\.more-tabs \{[^}]*overflow-x", CSS)
    # A fade mask on the row would clip the menu.
    assert ".more-tabs" not in re.search(r"[^\n]*mask-image[^\n]*", CSS).group(0)
    assert "fitTabs();" in RENDER
    assert DEVICE.count("fitTabs();") >= 3


def test_last_tab_is_remembered_and_a_linked_tab_wins():
    assert 'const TAB_KEY = "z2mt.devTab";' in DEVICE
    assert "store.set(TAB_KEY, state.moreTab);" in BOOT
    assert "state.moreTab = tab || prefTab();" in DEVICE


NODE = shutil.which("node")
CASES = [
    # name, device, facts, tabs expected to have content
    ("Sim Plug", {"type": "Router", "model": "SIM-P1"}, {}, {"messages", "community"}),
    ("Sim Door", {"type": "EndDevice", "model": "SIM-D1", "battery": 80}, {}, {"battery", "messages", "community"}),
    (
        "Sim Old Remote",
        {"type": "EndDevice", "battery_record": {"type": "CR2032"}, "model_id": "sim.r1"},
        {},
        {"battery", "messages", "community"},
    ),
    ("Sim Unknown", {"type": "EndDevice"}, {}, {"messages"}),
    ("Sim Unknown Rated", {"type": "EndDevice"}, {"rated": True}, {"messages", "community"}),
    ("Sim Coordinator", {"type": "Coordinator", "model": "SIM-C"}, {"rated": True}, set()),
    ("Sim ZHA Bulb", {"type": "Router", "model": "SIM-B1"}, {"zha": True}, {"community"}),
    ("Sim Matter Plug", {"type": "Router", "model": "SIM-M1"}, {"viaHa": True}, {"community"}),
    ("Sim Flat", {"type": "EndDevice", "model": "SIM-D1", "battery": 0}, {}, {"battery", "messages", "community"}),
]
ALWAYS = {"overview", "info", "health", "trends", "history", "asset"}


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_predicates_on_invented_devices():
    table = _block("const TAB_HAS = {", "\n  };")
    script = (
        table
        + "\nconst cases = "
        + json.dumps([[d, x] for _, d, x, _ in CASES])
        + ";\nconsole.log(JSON.stringify(cases.map(([d, x]) => Object.keys(TAB_HAS).filter((k) => TAB_HAS[k](d, x)))));"
    )
    out = subprocess.run([NODE, "-e", script], capture_output=True, text=True, check=True, timeout=30)
    got = json.loads(out.stdout)
    for (name, _, _, want), have in zip(CASES, got, strict=True):
        assert set(have) == ALWAYS | want, name
