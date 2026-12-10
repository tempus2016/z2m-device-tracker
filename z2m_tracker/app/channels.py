"""Zigbee and 2.4 GHz Wi-Fi channels: where each sits in the band and which overlap.

Zigbee channel k (11 to 26) is centred on 2405 + 5(k - 11) MHz and about 2 MHz wide.
Wi-Fi channel n (1 to 13) is centred on 2407 + 5n MHz (channel 14 on 2484 MHz) and 22 MHz wide.

A Zigbee channel overlaps a Wi-Fi channel when its centre lies inside the Wi-Fi channel's 22 MHz,
from 11 MHz below the Wi-Fi centre to 11 MHz above it, ends included. A clear Zigbee channel
sits outside every Wi-Fi channel in use. It is on the edge when its own 2 MHz still touches one,
that is when its centre is at most 1 MHz outside.
"""

from __future__ import annotations

from collections.abc import Iterable

ZIGBEE_CHANNELS = tuple(range(11, 27))
WIFI_HALF_WIDTH = 11
ZIGBEE_HALF_WIDTH = 1


def zigbee_mhz(channel: int) -> int:
    return 2405 + 5 * (int(channel) - 11)


def wifi_mhz(channel: int) -> int:
    return 2484 if int(channel) == 14 else 2407 + 5 * int(channel)


def wifi_span(channel: int) -> tuple[int, int]:
    """The lowest and highest MHz a Wi-Fi channel covers."""
    centre = wifi_mhz(channel)
    return centre - WIFI_HALF_WIDTH, centre + WIFI_HALF_WIDTH


def gap(zigbee: int, wifi: int) -> int:
    """MHz between a Zigbee channel's centre and a Wi-Fi channel's centre."""
    return abs(zigbee_mhz(zigbee) - wifi_mhz(wifi))


def overlapping(zigbee: int, wifi: Iterable[int]) -> list[int]:
    """The Wi-Fi channels whose span holds the Zigbee channel's centre, closest first."""
    return sorted((w for w in wifi if gap(zigbee, w) <= WIFI_HALF_WIDTH), key=lambda w: (gap(zigbee, w), w))


def edge_of(zigbee: int, wifi: Iterable[int]) -> list[int]:
    """The Wi-Fi channels a clear Zigbee channel still touches with its own width."""
    return sorted(w for w in wifi if WIFI_HALF_WIDTH < gap(zigbee, w) <= WIFI_HALF_WIDTH + ZIGBEE_HALF_WIDTH)


def clear_channels(wifi: Iterable[int]) -> list[int]:
    """The Zigbee channels outside every given Wi-Fi channel."""
    wifi = list(wifi)
    return [c for c in ZIGBEE_CHANNELS if not overlapping(c, wifi)]


def parse_wifi(value: object) -> list[int]:
    """Wi-Fi channels from the wifi_channels setting ("1, 6"), or a list: 1 to 14, no repeats, in order given."""
    parts = value if isinstance(value, (list, tuple)) else str(value or "").replace(";", ",").split(",")
    out: list[int] = []
    for part in parts:
        text = str(part).strip()
        if text.isdigit() and 1 <= int(text) <= 14 and int(text) not in out:
            out.append(int(text))
    return out


def join(items: Iterable[object], word: str = "and") -> str:
    """ "15, 25 and 26" """
    items = [str(i) for i in items]
    return items[0] if len(items) == 1 else f"{', '.join(items[:-1])} {word} {items[-1]}" if items else ""
