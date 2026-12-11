"""Matter border routers as hubs on the live Matter map (issue #248).

When every Thread device talks straight to its border router, the Matter server reports no link
between two tracked devices, so the scan-based map had nothing to draw. The live map now adds each
border router as a hub from the Thread view's links. Scans keep storing device-to-device links only,
so scan history, comparisons, what-if and the floor plan must not see a hub.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

WWW = Path(__file__).resolve().parents[1] / "z2m_tracker" / "app" / "www"
EN = json.loads((WWW / "i18n" / "en.json").read_text(encoding="utf-8"))
MAP_JS = (WWW / "js" / "map.js").read_text(encoding="utf-8")
BOOT_JS = (WWW / "js" / "boot.js").read_text(encoding="utf-8")


def _fn(name: str) -> str:
    m = re.search(rf"  const {name} = \(.*?\n  }};", MAP_JS, re.S)
    assert m, f"{name} missing from map.js"
    return m.group(0)


def test_hubs_only_on_the_live_matter_map():
    graph = _fn("mapGraph")
    assert "(bt, hubs = false)" in graph
    # Added after the historic-scan return, so an older scan never gets a hub.
    assert graph.index("return { devs, links, historic: true }") < graph.index("matterHubs(")
    assert 'if (hubs && bt === "matter") matterHubs(devs, ids, links);' in graph


def test_the_map_card_and_force_map_ask_for_hubs_the_floor_plan_does_not():
    calls = re.findall(r"mapGraph\(bt(, true)?\)", MAP_JS)
    assert calls.count(", true") == 2
    assert calls.count("") >= 2  # the floor plan and its routes
    assert "mapGraph(bt, true).devs" in BOOT_JS


def test_a_map_with_only_hub_links_is_not_empty():
    line = next(x for x in MAP_JS.split("\n") if 'th("map.no_data")' in x)
    assert "!g.links.length" in line


def test_hub_nodes_are_not_devices():
    hubs = _fn("matterHubs")
    assert "state.data.thread" in hubs and "state.byIeee.get(r.ieee)" in hubs
    assert 'BR_PREFIX = "br:"' in MAP_JS
    info = _fn("showMapInfo")
    assert "hubFor(bt, ieee)" in info and "if (d.hub)" in info


def test_english_text():
    for key in ("map.matter_hubs_only", "map.hub_model", "map.hub_network", "map.hub_devices", "map.hub_note"):
        assert EN.get(key), key
        assert f'"{key}"' in MAP_JS, key
