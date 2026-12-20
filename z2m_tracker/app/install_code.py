"""Zigbee install codes: check what the user typed before it goes to Zigbee2MQTT.

Some devices (locks, meters, some thermostats) only join with the install code printed on them.
Zigbee2MQTT takes it on bridge/request/install_code/add as {"value": "<code>"} and accepts either the
bare hex code or the whole text of the device's QR code, which it parses itself.

An install code is 6, 8, 12 or 16 bytes followed by a 2-byte CRC (CRC-16/X-25, low byte first), so
16, 20, 28 or 36 hex characters. Labels sometimes leave the CRC off: 12, 16, 24 or 32 characters.
The code is a secret: nothing here logs it, and callers log only its last 4 characters.
"""

from __future__ import annotations

import re

# Hex lengths with the CRC, and without it. 16 is in both (6 bytes + CRC, or 8 bytes without).
WITH_CRC = (16, 20, 28, 36)
WITHOUT_CRC = (12, 16, 24, 32)
MAX_LENGTH = 400

_SEPARATORS = re.compile(r"[\s\-:.,_]+")
_HEX = re.compile(r"[0-9a-fA-F]+")
# What the QR codes Zigbee2MQTT understands hold: "Z:<address>$I:<code>", "...%G$M:...", "DLK:<code>",
# pipe-separated fields, or a maker prefix such as RB01SG / ZB10SG.
_QR_MARKS = ("$I:", "$i:", "DLK:", "%G$", "|")
_QR_START = re.compile(r"^(Z:|G\$M:|RB01SG|ZB\d\dSG)", re.IGNORECASE)


def crc16_x25(data: bytes) -> int:
    """CRC-16/X-25, the checksum at the end of a Zigbee install code."""
    crc = 0xFFFF
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = (crc >> 1) ^ 0x8408 if crc & 1 else crc >> 1
    return crc ^ 0xFFFF


def _crc_matches(code: bytes) -> bool:
    return crc16_x25(code[:-2]) == int.from_bytes(code[-2:], "little")


def looks_like_qr(text: str) -> bool:
    """Whether the text reads like a device's QR code rather than a typed hex code."""
    return len(text) >= 20 and (bool(_QR_START.match(text)) or any(mark in text for mark in _QR_MARKS))


def check_install_code(raw: object) -> dict:
    """What to send for the text the user gave, or why it can't be sent.

    Returns {"ok", "value", "kind", "code", "length", "tail"}: `value` is what goes to Zigbee2MQTT
    (hex without separators, or the QR text untouched), `kind` is "hex" or "qr", `code` names the hint or
    the error for the UI, `tail` is the last 4 characters (the only part that may be logged).
    """
    text = str(raw or "").strip()
    if not text:
        return _result(False, "empty")
    if len(text) > MAX_LENGTH:
        return _result(False, "too_long")
    plain = _SEPARATORS.sub("", text)
    if _HEX.fullmatch(plain):
        length = len(plain)
        if length not in WITH_CRC and length not in WITHOUT_CRC:
            return _result(False, "bad_length", length=length)
        value = plain.upper()
        if length in WITH_CRC and _crc_matches(bytes.fromhex(value)):
            return _result(True, "hex_crc_ok", value, "hex", length)
        if length in WITHOUT_CRC:
            return _result(True, "hex_ok", value, "hex", length)
        # The length only fits a code with a checksum, and the checksum is wrong: most likely a typo.
        # Not refused: Zigbee2MQTT has the last word.
        return _result(True, "hex_crc_bad", value, "hex", length)
    if looks_like_qr(text):
        return _result(True, "qr", text, "qr", len(text))
    return _result(False, "bad_chars")


MESSAGES = {
    "empty": "Enter the install code or the text from the device's QR code.",
    "too_long": "That is too long to be an install code or a QR code.",
    "bad_length": "An install code has 12, 16, 20, 24, 28, 32 or 36 characters. This has {length}.",
    "bad_chars": "An install code only has the digits 0-9 and the letters A-F. Check for a letter O or I.",
    "hex_crc_ok": "Looks right: {length} characters, checksum matches.",
    "hex_ok": "Looks right: {length} characters.",
    "hex_crc_bad": "{length} characters, but the checksum does not match. Check each character against the label.",
    "qr": "Looks like a QR code. Zigbee2MQTT reads the install code from it.",
}


def _result(ok: bool, code: str, value: str | None = None, kind: str | None = None, length: int = 0) -> dict:
    return {
        "ok": ok,
        "code": code,
        "value": value,
        "kind": kind,
        "length": length,
        "tail": value[-4:] if value else None,
        "message": MESSAGES[code].format(length=length),
    }


def redact(text: object, value: str | None) -> str:
    """An error text from Zigbee2MQTT with the install code taken out (it may echo what was sent)."""
    out = str(text or "")
    if value and len(value) > 4:
        out = re.sub(re.escape(value), f"…{value[-4:]}", out, flags=re.IGNORECASE)
    return out
