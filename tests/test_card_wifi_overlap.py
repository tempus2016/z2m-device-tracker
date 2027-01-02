"""The network card's Wi-Fi verdict is the app's own, for every Zigbee and Wi-Fi channel.

Home Assistant isn't installed for the tests, so the function is read from the integration's source."""

from __future__ import annotations

import ast
from pathlib import Path

import channels

SOURCE = Path(__file__).parent.parent / "custom_components" / "z2m_tracker" / "tracker.py"


def _card_verdict():
    nodes = [n for n in ast.parse(SOURCE.read_text()).body if getattr(n, "name", None) == "_wifi_overlap"]
    assert nodes, "_wifi_overlap not found"
    scope: dict = {}
    exec(compile(ast.Module(nodes, []), str(SOURCE), "exec"), scope)  # noqa: S102 - our own source
    return scope["_wifi_overlap"]


def test_the_card_says_what_the_radio_page_says():
    verdict = _card_verdict()
    for zigbee in channels.ZIGBEE_CHANNELS:
        for wifi in range(1, 15):
            want = (
                "overlap"
                if channels.overlapping(zigbee, [wifi])
                else "near"
                if channels.edge_of(zigbee, [wifi])
                else "clear"
            )
            assert verdict(channels.zigbee_mhz(zigbee), [wifi]) == want, (zigbee, wifi)


def test_channel_15_only_touches_wifi_6():
    verdict = _card_verdict()
    assert verdict(channels.zigbee_mhz(15), [6]) == "near"
    assert verdict(channels.zigbee_mhz(15), [1, 6, 11]) == "near"
    assert verdict(channels.zigbee_mhz(16), [6]) == "overlap"


def test_nothing_to_compare_gives_no_verdict():
    verdict = _card_verdict()
    assert verdict(None, [6]) is None and verdict(2425, []) is None
