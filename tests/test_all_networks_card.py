"""The All networks card names networks read from Home Assistant correctly.

Matter, Wi-Fi, Z-Wave and Bluetooth never wait for Zigbee2MQTT, and a mix of networks is not
"N Zigbee2MQTT networks".
"""

from __future__ import annotations

import json
import re
from pathlib import Path

WWW = Path(__file__).resolve().parents[1] / "z2m_tracker" / "app" / "www"
EN = json.loads((WWW / "i18n" / "en.json").read_text(encoding="utf-8"))
NETWORK_JS = (WWW / "js" / "network.js").read_text(encoding="utf-8")
CARD = re.search(r"const allNetsCard = \(\) => \{.*?\n  \};", NETWORK_JS, re.S)


def test_new_keys_do_not_name_zigbee2mqtt():
    for key in ("nets.subtitle_mixed", "nets.from_ha"):
        assert EN.get(key), key
        assert "zigbee2mqtt" not in EN[key].lower(), key
    assert "{n}" in EN["nets.subtitle_mixed"]


def test_card_picks_the_text_by_where_the_network_comes_from():
    assert CARD, "allNetsCard missing from network.js"
    body = CARD.group(0)
    assert "state.data.ha_instances" in body
    assert 't(fromHa(bt) ? "nets.from_ha" : "nets.waiting")' in body
    assert 'state.data.instances.some(fromHa) ? "nets.subtitle_mixed" : "nets.subtitle"' in body
