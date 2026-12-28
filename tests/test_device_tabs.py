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
ACTIONS = (WWW / "js" / "actions.js").read_text(encoding="utf-8")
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


def test_the_about_card_does_not_clip_its_more_menu():
    base = re.search(r"^  \.page-sec \{[^}]*overflow: hidden;[^}]*\}", CSS, re.M)
    # The :has() rule is more specific than .card and .page-sec, and also comes after both.
    out = re.search(r"^  \.page-sec:has\(\.dev-more\) \{ overflow: visible; \}", CSS, re.M)
    assert base and out
    assert out.start() > base.start() > CSS.index("\n  .card {")


def test_last_tab_is_remembered_and_a_linked_tab_wins():
    assert 'const TAB_KEY = "z2mt.devTab";' in DEVICE
    assert "store.set(TAB_KEY, state.moreTab);" in BOOT
    assert "state.moreTab = tab || prefTab();" in DEVICE


def test_the_reports_tab_is_in_both_layouts_and_in_simple_mode():
    assert _block('["reports", "more.tab.reports"', "]").endswith('"more.tab.reports"]')
    assert DEVICE.count("reports: tabReports") == 2
    core = (WWW / "js" / "core.js").read_text(encoding="utf-8")
    assert '"reports"' not in re.search(r"const EXPERT_TABS = .*", core).group(0)


NODE = shutil.which("node")


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_the_reports_tile_opens_its_tab_and_the_others_still_jump_to_their_card():
    tiles = dict(re.findall(r'return \{ key: "(\w+)", (sec: .*?, tab: .*?), label:', DEVICE))
    assert set(tiles) == {"battery", "signal", "reports"}
    actions = (WWW / "js" / "actions.js").read_text(encoding="utf-8")
    start = actions.index('"strip-jump"(b) {')
    jump = actions[start : actions.index("\n    },", start) + len("\n    }")]
    script = (
        "let page; const usePage = () => page, renderMore = () => {}, drawHeat = () => {}, HEAT = {}, dbmNet = () => false, d = {}, dbm = false;"
        "let state; const acts = { %s };\nconst tiles = { %s };\n"
        "const out = {}; for (page of [true, false]) for (const k in tiles) { state = {}; acts['strip-jump']({ dataset: tiles[k] }); out[k + (page ? ' page' : ' sheet')] = [state.moreTab, state.pageJump ?? null]; }\n"
        "console.log(JSON.stringify(out));"
    ) % (jump, ", ".join(f"{k}: {{ {v} }}" for k, v in tiles.items()))
    out = subprocess.run([NODE, "-e", script], capture_output=True, text=True, check=True, timeout=30)
    assert json.loads(out.stdout) == {
        "battery page": ["overview", "battery"],
        "signal page": ["overview", "signal"],
        "reports page": ["reports", None],
        "battery sheet": ["battery", None],
        "signal sheet": ["trends", None],
        "reports sheet": ["reports", None],
    }


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_a_late_answer_leaves_the_open_devices_hours_alone():
    start = DEVICE.index("const loadHeat = async")
    load = DEVICE[start : DEVICE.index("\n  };", start) + len("\n  };")]
    script = (
        "const HEAT = { cache: new Map(), pending: new Set() }, state = { open: 'a' }, answer = {}, drawn = [];"
        "const drawHeat = () => drawn.push(state.open), api = (url) => new Promise((ok) => { answer[url.slice(-1)] = ok; });\n"
        "%s\n(async () => { const a = loadHeat('a'); state.open = 'b'; const b = loadHeat('b');"
        " answer.b(2); await b; answer.a(1); await a;"
        " console.log(JSON.stringify([[...HEAT.cache.keys()], HEAT.pending.size, drawn])); })();"
    ) % load
    out = subprocess.run([NODE, "-e", script], capture_output=True, text=True, check=True, timeout=30)
    assert json.loads(out.stdout) == [["b"], 0, ["b"]]


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_the_more_menu_stays_inside_the_left_edge():
    start = ACTIONS.index('"dev-more"(b) {')
    action = ACTIONS[start : ACTIONS.index("\n    },", start) + len("\n    }")]
    # The stub menu is right-aligned to its button, so a negative right moves it that far right.
    script = (
        "const state = {}, closeDevMenu = () => {}, out = [];"
        "const acts = { %s };\n"
        "for (const [left, old] of [[-112, ''], [7, ''], [8, ''], [77, ''], [77, '-120px'], [-20, '-300px']]) {"
        " const m = { hidden: true, style: { right: old }, scrollIntoView() {},"
        " getBoundingClientRect() { return { left: m.hidden ? 0 : left - (parseFloat(m.style.right) || 0) }; } };"
        " let focused; globalThis.devMenuItems = () => [{ focus() { focused = m.getBoundingClientRect().left; } }];"
        " acts['dev-more']({ nextElementSibling: m, setAttribute() {} }); out.push([m.style.right, focused]); }\n"
        "console.log(JSON.stringify(out));"
    ) % action
    out = subprocess.run([NODE, "-e", script], capture_output=True, text=True, check=True, timeout=30)
    # Each pair: the inline right, and where the left edge was when the first item got the focus.
    assert json.loads(out.stdout) == [["-120px", 8], ["-1px", 8], ["", 8], ["", 77], ["", 77], ["-28px", 8]]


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
    ("Sim Reporting Plug", {"type": "Router", "strip": {"reports": {"days": []}}}, {}, {"reports", "messages"}),
    ("Sim Wi-Fi Plug", {"type": "Router", "strip": {"reports": {"days": []}}}, {"viaHa": True}, {"reports"}),
    ("Sim Signal Only", {"type": "Router", "strip": {"signal": {}}}, {}, {"messages"}),
    ("Sim Counted Coordinator", {"type": "Coordinator", "strip": {"reports": {"days": []}}}, {}, set()),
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


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_the_ignored_alerts_of_a_device_are_listed():
    """The server sends {kind: until}. Read as a list it always looked empty."""
    core = (WWW / "js" / "core.js").read_text(encoding="utf-8")
    line = re.search(r"const ignoredKinds = .*", core).group(0)
    muted = {"offline": None, "weak_signal": "2999-01-01T00:00:00+00:00", "chatty": "2020-01-01T00:00:00+00:00"}
    script = (
        f"{line}process.stdout.write(JSON.stringify([ignoredKinds({{muted:{json.dumps(muted)}}}),ignoredKinds({{}})]));"
    )
    out = subprocess.run([NODE, "-e", script], capture_output=True, text=True, check=True).stdout  # noqa: S603
    assert json.loads(out) == [["offline", "weak_signal"], []]
    assert DEVICE.count("ignoredKinds(d).map(") == 2 and "d.muted" not in DEVICE
