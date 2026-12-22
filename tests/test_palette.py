"""The "Jump to anything" search: its matching and ranking, and how the page wires it in.

The matching lives in www/js/palette.js as plain functions with no page behind them, so node can load
the file and run them. Those tests are skipped where node is not installed.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
WWW = ROOT / "z2m_tracker" / "app" / "www"
PALETTE = WWW / "js" / "palette.js"
PAGE = (WWW / "index.html").read_text(encoding="utf-8")
NODE = shutil.which("node")

ITEMS = [
    {"kind": "page", "title": "Health", "sub": "Page"},
    {"kind": "page", "title": "Network", "sub": "Page"},
    {"kind": "page", "title": "Map", "sub": "Network"},
    {"kind": "page", "title": "Batteries", "sub": "Upkeep"},
    {"kind": "page", "title": "Settings", "sub": "Page"},
    {"kind": "action", "title": "Run routing scan", "sub": "Action"},
    {"kind": "action", "title": "Theme: Auto", "sub": "Action", "keys": "Auto Light Dark"},
    {"kind": "action", "title": "Hall lights check", "sub": "Action"},
    {"kind": "device", "title": "Sim Motion Hall", "sub": "Hall · Sim Co SM-1", "keys": "0xf00dcafe00000001"},
    {"kind": "device", "title": "Sim Plug Hall", "sub": "Hall · Sim Co SP-2", "keys": "0xf00dcafe00000002"},
    {"kind": "device", "title": "Sim Door Kitchen", "sub": "Kitchen · Sim Co SD-3", "keys": "0xf00dcafe00000003"},
    {"kind": "device", "title": "Sim Marshall Speaker", "sub": "Lounge · Sim Co SS-4", "keys": "0xf00dcafe00000004"},
    {"kind": "device", "title": "Hall Sim Remote", "sub": "Landing · Sim Co SR-5", "keys": "0xf00dcafe00000005"},
    {"kind": "device", "title": "Sim Bulb Network Room", "sub": "Office · Sim Co SB-6", "keys": "0xf00dcafe00000006"},
]

needs_node = pytest.mark.skipif(NODE is None, reason="node is not installed")


def search(query: str, items: list[dict] | None = None, limit: int | None = None) -> list[str]:
    """Titles paletteSearch returns, in order."""
    script = (
        "const p = require(process.argv[1]);"
        "const a = JSON.parse(process.argv[2]);"
        "const out = a.limit === null ? p.paletteSearch(a.items, a.query) : p.paletteSearch(a.items, a.query, a.limit);"
        "console.log(JSON.stringify(out.map((x) => x.title)));"
    )
    args = json.dumps({"items": ITEMS if items is None else items, "query": query, "limit": limit})
    done = subprocess.run(
        [NODE, "-e", script, str(PALETTE), args], capture_output=True, text=True, timeout=30, check=True
    )
    return json.loads(done.stdout)


@needs_node
def test_case_is_ignored():
    assert search("KITCHEN") == search("kitchen") == ["Sim Door Kitchen"]


@needs_node
def test_every_word_must_match_somewhere():
    assert search("sim hall plug") == ["Sim Plug Hall"]
    assert search("sim hall garage") == []
    # Words may match in different places: the name, the second line, the address.
    assert search("door sd-3") == ["Sim Door Kitchen"]
    assert search("0xf00dcafe00000004") == ["Sim Marshall Speaker"]


@needs_node
def test_a_name_that_starts_with_the_word_comes_first():
    got = search("hall")
    # Starts the name, then starts a word of the name, then inside a word, then only in the second line.
    assert got[0] == "Hall Sim Remote"
    assert got[1] == "Hall lights check"
    assert got[2:4] == ["Sim Motion Hall", "Sim Plug Hall"]
    assert got[4] == "Sim Marshall Speaker"


@needs_node
def test_a_match_in_the_name_beats_one_in_the_second_line():
    assert search("network") == ["Network", "Sim Bulb Network Room", "Map"]
    assert search("land") == ["Hall Sim Remote"]


@needs_node
def test_devices_lead_when_the_match_is_equally_good():
    items = [
        {"kind": "action", "title": "Sim scan", "sub": "Action"},
        {"kind": "page", "title": "Sim page", "sub": "Page"},
        {"kind": "device", "title": "Sim Zed", "sub": ""},
        {"kind": "device", "title": "Sim Alpha", "sub": ""},
    ]
    assert search("sim", items) == ["Sim Alpha", "Sim Zed", "Sim page", "Sim scan"]


@needs_node
def test_hidden_keys_match_but_rank_last():
    assert search("dark") == ["Theme: Auto"]
    assert search("light") == ["Hall lights check", "Theme: Auto"]


@needs_node
def test_at_most_eight_are_shown():
    many = [
        {"kind": "device", "title": f"Sim Lamp {n:02d}", "sub": "", "keys": f"0xf00dcafe000001{n:02d}"}
        for n in range(20)
    ]
    assert search("sim", many) == [f"Sim Lamp {n:02d}" for n in range(8)]
    assert len(search("sim", many, 3)) == 3


@needs_node
def test_nothing_typed_lists_pages_and_actions_only():
    got = search("   ")
    assert got == [
        "Health",
        "Network",
        "Map",
        "Batteries",
        "Settings",
        "Run routing scan",
        "Theme: Auto",
        "Hall lights check",
    ]


@needs_node
def test_odd_input_does_not_break_it():
    items = [
        {"kind": "device", "title": "Sim <b>Plug</b> (1)", "sub": None},
        {"kind": "other", "title": "Sim [x", "sub": ""},
    ]
    assert search("(1)", items) == ["Sim <b>Plug</b> (1)"]
    assert search("[x", items) == ["Sim [x"]
    assert search(".*", items) == []


def test_page_has_the_dialog_the_button_and_the_script():
    assert '<dialog class="more palette" id="paletteDlg" aria-labelledby="palTitle"></dialog>' in PAGE
    assert 'id="paletteBtn" data-act="palette"' in PAGE
    # The search button sits beside Settings. The script loads on demand (js/lazy.js): the button's
    # action and the shortcut keys both fetch it first.
    assert PAGE.index('id="paletteBtn"') < PAGE.index('id="settingsBtn"') < PAGE.index('id="menuBtn"')
    lazy = (WWW / "js" / "lazy.js").read_text(encoding="utf-8")
    assert 'palette: ["palette"],' in lazy and 'palette: "palette"' in lazy
    assert 'src="js/palette.js"' not in PAGE


def test_script_keeps_the_matching_apart_from_the_page():
    text = PALETTE.read_text(encoding="utf-8")
    # Node has no document: everything that touches the page stays behind this check.
    assert 'if (typeof document !== "undefined") {' in text
    assert text.index("module.exports") < text.index('if (typeof document !== "undefined") {')
    for attr in (
        'role="combobox"',
        'role="listbox"',
        'role="option"',
        "aria-activedescendant",
        'aria-controls="palList"',
    ):
        assert attr in text, attr
