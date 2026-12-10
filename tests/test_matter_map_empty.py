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

KEYS = ("map.no_data_text_matter", "map.no_data_text_matter_no_topology", "map.no_data_text_matter_wifi")


def test_matter_empty_keys_exist_in_english():
    for key in KEYS:
        assert EN.get(key), key
        text = EN[key].lower()
        assert "run a routing scan" not in text and "nightly" not in text and "zigbee2mqtt" not in text, key
    assert "9" in EN["map.no_data_text_matter_no_topology"]
    assert "Wi-Fi" in EN["map.no_data_text_matter_wifi"]


def test_helper_uses_every_key():
    helper = re.search(r"const matterMapEmptyText = \(\) => \{.*?\n  \};", NETWORK_JS, re.S)
    assert helper, "matterMapEmptyText missing from network.js"
    for key in KEYS:
        assert f'"{key}"' in helper.group(0), key


def test_matter_card_never_shows_the_scan_text():
    line = next(x for x in MAP_JS.split("\n") if 'th("map.no_data")' in x)
    assert 'bt === "matter" ? matterMapEmptyText()' in line
    # Zigbee2MQTT and ZHA keep their own text.
    assert 'isZha() ? "map.no_data_text_zha" : "map.no_data_text"' in line
