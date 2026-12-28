"""Install codes for ZHA: check everything Home Assistant would check, before anything is sent.

Home Assistant writes a code it can't read into its own log and into its error answer, so a code with a
mistake in it must never get that far. ZHA takes a typed code only with the device's address and only as
16 bytes plus the checksum; a QR code holds both. The formats are those of the zha library (QR_CODES in
zha/application/helpers.py).

The code is a secret: nothing here logs it, and no message repeats any part of it.
"""

from __future__ import annotations

import re

from install_code import check_install_code, crc16_x25

FULL, WITHOUT_CRC = 36, 32
_CODE = r"([0-9a-fA-F]{36})"
_IEEE = r"([0-9a-fA-F]{16})"
_QR = (
    re.compile(rf"^{_IEEE}\|{_CODE}$"),  # Consciot
    re.compile(rf"^Z:{_IEEE}\$I:{_CODE}$"),  # Enbrighten
    re.compile(rf"\$A:{_IEEE}\$I:{_CODE}$"),  # Aqara
    re.compile(rf"^RB01SG[0-9a-fA-F]{{34}}{_IEEE}DLK([0-9a-fA-F]{{36}}|[0-9a-fA-F]{{32}})$"),  # Bosch
)

MESSAGES = {
    "zha_length": "ZHA only takes install codes of 32 or 36 characters. This has {length}.",
    "zha_crc": "The checksum does not match, so ZHA would refuse it. Check each character against the label.",
    "zha_qr": "ZHA can't read this kind of QR code. Type the code and the address from the label instead.",
    "zha_qr_ok": "Looks like a QR code ZHA can read. It holds the device's address too.",
    "zha_address": "Enter the device's address too: 16 characters, called IEEE, EUI64 or MAC on the label.",
}


def zha_address(raw: object) -> str | None:
    """A typed address ("F00DCAFE00000001", with or without 0x and separators) as ZHA writes it."""
    text = re.sub(r"[\s:.\-]+", "", str(raw or "")).lower().removeprefix("0x")
    if not re.fullmatch(r"[0-9a-f]{16}", text) or text in ("0" * 16, "f" * 16):
        return None
    return ":".join(text[i : i + 2] for i in range(0, 16, 2))


def _crc_ok(code: str) -> bool:
    data = bytes.fromhex(code)
    return crc16_x25(data[:-2]) == int.from_bytes(data[-2:], "little")


def _answer(ok: bool, code: str, message: str, length: int, kind: str | None, fields: dict | None = None) -> dict:
    return {"ok": ok, "code": code, "message": message, "length": length, "kind": kind, "fields": fields}


def check_zha_code(raw: object, address: object = None, starting: bool = False) -> dict:
    """{"ok", "code", "message", "length", "kind", "fields"}: `fields` is what zha/devices/permit takes and
    holds the secret; the rest is for the page. The address is only asked for when `starting`."""
    checked = check_install_code(raw)
    length, kind = checked["length"], checked["kind"]

    def own(ok: bool, code: str, fields: dict | None = None) -> dict:
        return _answer(ok, code, MESSAGES[code].format(length=length), length, kind, fields)

    if not checked["ok"]:
        return _answer(False, checked["code"], checked["message"], length, kind)
    value = checked["value"]
    if kind == "qr":
        found = next((m for pattern in _QR if (m := pattern.search(value))), None)
        if found is None:
            return own(False, "zha_qr")
        if len(found[2]) == FULL and not _crc_ok(found[2]):
            return own(False, "zha_crc")
        return own(True, "zha_qr_ok", {"qr_code": found[0]})
    if length not in (FULL, WITHOUT_CRC):
        return own(False, "zha_length")
    if length == WITHOUT_CRC:
        value += crc16_x25(bytes.fromhex(value)).to_bytes(2, "little").hex().upper()
    elif not _crc_ok(value):
        return own(False, "zha_crc")
    ieee = zha_address(address)
    if starting and ieee is None:
        return own(False, "zha_address")
    fields = {"source_ieee": ieee, "install_code": value} if ieee else None
    return _answer(True, checked["code"], checked["message"], length, kind, fields)
