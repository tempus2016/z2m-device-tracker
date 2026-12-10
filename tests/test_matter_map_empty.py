"""The Matter card on Network > Map explains its own empty state.

A routing scan only asks Zigbee2MQTT, so the Matter map never fills from one: its empty text must
not tell people to run a scan. These check the keys exist in English and the map uses them.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

WWW = Path(__file__).resolve().parents[1] / "z2m_tracker" / "app" / "www"
EN = json.loads((WWW / "i18n" / "en.json").read_text(encoding="utf-8"))
MAP_JS = (WWW / "js" / "map.js").read_text(encoding="utf-8")
NETWORK_JS = (WWW / "js" / "network.js").read_text(encoding="utf-8")

KEYS = (
    "map.no_data_text_matter",
    "map.no_data_text_matter_no_topology",
    "map.no_data_text_matter_wifi",
    "map.no_data_text_matter_border_router_only",
)


def test_matter_empty_keys_exist_in_english():
    for key in KEYS:
        assert EN.get(key), key
        text = EN[key].lower()
        assert "run a routing scan" not in text and "nightly" not in text and "zigbee2mqtt" not in text, key
    assert "9" in EN["map.no_data_text_matter_no_topology"]
    assert "Wi-Fi" in EN["map.no_data_text_matter_wifi"]
    border = EN["map.no_data_text_matter_border_router_only"].lower()
    assert "border router" in border and "thread tab" in border


def test_helper_uses_every_key():
    helper = re.search(r"const matterMapEmptyText = \(\) => \{.*?\n  \};", NETWORK_JS, re.S)
    assert helper, "matterMapEmptyText missing from network.js"
    for key in KEYS:
        assert f'"{key}"' in helper.group(0), key


def test_border_router_case_sits_between_wifi_and_generic():
    # Thread devices that only talk to their border router leave the map empty: that case is
    # checked after the Wi-Fi-only one and before the generic text.
    helper = re.search(r"const matterMapEmptyText = \(\) => \{.*?\n  \};", NETWORK_JS, re.S).group(0)
    lines = helper.split("\n")
    wifi = next(i for i, x in enumerate(lines) if '"map.no_data_text_matter_wifi"' in x)
    border = next(i for i, x in enumerate(lines) if '"map.no_data_text_matter_border_router_only"' in x)
    generic = max(i for i, x in enumerate(lines) if 'return th("map.no_data_text_matter")' in x)
    assert wifi < border < generic
    assert "n.devices.length" in lines[border]


def test_matter_card_never_shows_the_scan_text():
    line = next(x for x in MAP_JS.split("\n") if 'th("map.no_data")' in x)
    assert 'bt === "matter" ? matterMapEmptyText()' in line
    # Zigbee2MQTT and ZHA keep their own text.
    assert 'isZha() ? "map.no_data_text_zha" : "map.no_data_text"' in line
