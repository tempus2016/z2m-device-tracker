"""Touchlink: reset a bulb that is stuck on an old network (Zigbee2MQTT networks only).

Zigbee2MQTT's requests:
  bridge/request/touchlink/scan            no payload; answers {"found": [{"ieee_address", "channel"}]}
  bridge/request/touchlink/identify        {"ieee_address", "channel"}: the device blinks
  bridge/request/touchlink/factory_reset   {"ieee_address", "channel"}: the device leaves its network

A factory reset with no payload resets whichever device is closest. Shepherd never sends that one, and
it only blinks or resets a device that the latest search on the same network found in the last
10 minutes, so the routes can't be used to reset an address nobody has looked at.
"""

from __future__ import annotations

import re

CHANNEL_MIN = 11
CHANNEL_MAX = 26
# A search goes through every channel and can take up to a minute.
SCAN_TIMEOUT = 90
ACTION_TIMEOUT = 30
# How long what a search found may be acted on.
SCAN_MAX_AGE = 600
MAX_FOUND = 50

_IEEE = re.compile(r"0x[0-9a-f]{16}")


def clean_ieee(raw: object) -> str | None:
    """The address in Zigbee2MQTT's form (0x + 16 lower-case hex digits), or None when it isn't one."""
    if not isinstance(raw, str):
        return None
    text = raw.strip().lower()
    return text if _IEEE.fullmatch(text) else None


def clean_channel(raw: object) -> int | None:
    """A Zigbee channel from 11 to 26 as a whole number, or None."""
    if isinstance(raw, bool):
        return None
    if isinstance(raw, float):
        if not raw.is_integer():
            return None
        raw = int(raw)
    elif isinstance(raw, str):
        if not raw.strip().isdecimal():
            return None
        raw = int(raw.strip())
    if not isinstance(raw, int):
        return None
    return raw if CHANNEL_MIN <= raw <= CHANNEL_MAX else None


def check_target(ieee: object, channel: object) -> dict:
    """The device a blink or a reset is for: {"ok", "ieee", "channel", "error"}."""
    address = clean_ieee(ieee)
    if address is None:
        return {"ok": False, "ieee": None, "channel": None, "error": "That is not a Zigbee device address"}
    number = clean_channel(channel)
    if number is None:
        return {
            "ok": False,
            "ieee": address,
            "channel": None,
            "error": f"The channel must be a number from {CHANNEL_MIN} to {CHANNEL_MAX}",
        }
    return {"ok": True, "ieee": address, "channel": number, "error": None}


def parse_found(data: object) -> list[dict]:
    """What a search answered, as [{"ieee", "channel"}]: bad entries dropped, each device once."""
    found = data.get("found") if isinstance(data, dict) else None
    if not isinstance(found, list):
        return []
    result: list[dict] = []
    seen: set[tuple[str, int]] = set()
    for item in found:
        if not isinstance(item, dict):
            continue
        address = clean_ieee(item.get("ieee_address"))
        channel = clean_channel(item.get("channel"))
        if address is None or channel is None or (address, channel) in seen:
            continue
        seen.add((address, channel))
        result.append({"ieee": address, "channel": channel})
        if len(result) >= MAX_FOUND:
            break
    return result


def scan_allows(scan: object, ieee: str, channel: int, now: float, max_age: float = SCAN_MAX_AGE) -> bool:
    """Whether the latest search ({"at", "found"}) found this device on this channel recently enough."""
    if not isinstance(scan, dict):
        return False
    at = scan.get("at")
    if not isinstance(at, (int, float)) or not 0 <= now - at <= max_age:
        return False
    return any(x.get("ieee") == ieee and x.get("channel") == channel for x in scan.get("found") or [])
