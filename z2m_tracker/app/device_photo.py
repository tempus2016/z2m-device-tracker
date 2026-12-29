"""One photo per device, showing where it is hidden: what is accepted, and what is taken out of the file.

A photo shows the inside of a home, so nothing a camera adds to the picture is kept. The page shrinks a
photo and sends a JPEG. That is checked here again, whoever sent it: only JPEG is taken, the file is
walked segment by segment, and a new file is written from the few segments that draw the picture. EXIF
(with the GPS position and a small copy of the uncut picture), XMP, IPTC, colour profiles, comments and
anything after the end of the picture are left out. A file with a segment not known here is refused.

In a device's record: {"photo": {"id", "caption", "w", "h", "bytes", "at"}}. The id is random, made by
Shepherd, and the only thing a file name is made from. tracker_photos.py holds the files.

Pure functions, no files and no tracker.
"""

from __future__ import annotations

import base64
import binascii
import re
from typing import Any

UPLOAD_PATH = "/api/photo"
FOLDER = "photos"
# The page sends 1280 pixels on the long side (photo.js), about 200 KB.
MAX_SIDE = 1600
MAX_BYTES = 1_000_000
# All photos together. They are part of Home Assistant's backup of the app, so not without end.
MAX_TOTAL = 60_000_000
# Room left on the disk after a photo is stored: the history needs it more.
KEEP_FREE = 100_000_000
MAX_CAPTION = 120
# The photo arrives as base64 inside JSON: a third larger, plus the rest of the request.
BODY_LIMIT = MAX_BYTES * 4 // 3 + 10_000
# \Z, not $: "$" also matches before a line break at the end.
PHOTO_ID = re.compile(r"[0-9a-f]{32}\Z")

TOO_LARGE = f"The photo is too large ({MAX_BYTES // 1_000_000} MB at most)"
NOT_READ = "The photo could not be read"
NOT_JPEG = "Only JPEG photos are accepted"
UNKNOWN_PART = "The photo has a part Shepherd doesn't know, so it was refused"

# JPEG markers. Baseline, extended and progressive pictures only: what every browser can draw.
_SOF = (0xC0, 0xC1, 0xC2)
_DHT, _EOI, _SOS, _DQT, _DRI, _COM = 0xC4, 0xD9, 0xDA, 0xDB, 0xDD, 0xFE
_APP = range(0xE0, 0xF0)
# More scans than any camera writes: each one makes the browser go over the whole picture again.
_MAX_SCANS = 100
# The end of a scan's picture data: 0xFF that isn't a stuffed byte (00) or a restart marker (D0 to D7).
_SCAN_END = re.compile(rb"\xff[^\x00\xd0-\xd7]")
# A plain JFIF header (no density, no thumbnail), so every reader takes the colours the usual way.
_HEADER = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00"


class BadPhoto(ValueError):
    """The photo is refused. The text is shown to the user."""


def _tables_ok(marker: int, body: bytes) -> bool:
    """Is a table segment exactly as long as its tables? Nothing else can be tucked in behind them."""
    if marker == _DRI:
        return len(body) == 2
    at = 0
    while at < len(body):
        kind, slot = body[at] >> 4, body[at] & 15
        if kind > 1 or slot > 3:
            return False
        if marker == _DQT:
            at += 1 + 64 * (kind + 1)
        else:
            counts = body[at + 1 : at + 17]
            if len(counts) != 16 or sum(counts) > 256:
                return False
            at += 17 + sum(counts)
    return bool(body) and at == len(body)


def _frame_size(body: bytes) -> tuple[int, int, int]:
    """(width, height, colour components) from the frame header, which must be exactly as long as it says."""
    if len(body) < 6 or body[0] != 8 or body[5] not in (1, 3) or len(body) != 6 + 3 * body[5]:
        raise BadPhoto(NOT_READ)
    return int.from_bytes(body[3:5], "big"), int.from_bytes(body[1:3], "big"), body[5]


def clean_jpeg(data: bytes) -> tuple[bytes, int, int]:
    """The picture without anything else in the file, its width and its height. BadPhoto when refused."""
    if data[:3] != b"\xff\xd8\xff":
        raise BadPhoto(NOT_JPEG)
    out = [_HEADER]
    size: tuple[int, int, int] | None = None
    scans = 0
    at = 2
    while True:
        if data[at : at + 1] != b"\xff":
            raise BadPhoto(NOT_READ)
        # Any number of 0xFF bytes may stand before a marker.
        while data[at + 1 : at + 2] == b"\xff":
            at += 1
        if at + 1 >= len(data):
            raise BadPhoto(NOT_READ)
        marker = data[at + 1]
        if marker == _EOI:
            break
        length = int.from_bytes(data[at + 2 : at + 4], "big")
        body = data[at + 4 : at + 2 + length]
        if length < 2 or len(body) != length - 2:
            raise BadPhoto(NOT_READ)
        after = at + 2 + length
        if marker in _APP or marker == _COM:
            at = after
            continue
        if marker in _SOF:
            if size is not None:
                raise BadPhoto(NOT_READ)
            size = _frame_size(body)
            if not size[0] or not size[1]:
                raise BadPhoto(NOT_READ)
            if max(size[:2]) > MAX_SIDE:
                raise BadPhoto(f"The photo has too many pixels ({MAX_SIDE} at most on each side)")
        elif marker in (_DHT, _DQT, _DRI):
            if not _tables_ok(marker, body):
                raise BadPhoto(NOT_READ)
        elif marker == _SOS:
            scans += 1
            if size is None or scans > _MAX_SCANS or not body:
                raise BadPhoto(NOT_READ)
            if not 1 <= body[0] <= size[2] or len(body) != 4 + 2 * body[0]:
                raise BadPhoto(NOT_READ)
            end = _SCAN_END.search(data, after)
            if end is None:
                raise BadPhoto(NOT_READ)
            after = end.start()
        else:
            raise BadPhoto(UNKNOWN_PART)
        out.append(data[at:after])
        at = after
    if size is None or not scans:
        raise BadPhoto(NOT_READ)
    out.append(b"\xff\xd9")
    return b"".join(out), size[0], size[1]


def read_upload(raw: Any) -> tuple[bytes, int, int]:
    """An uploaded photo (base64 text) as (clean JPEG, width, height). BadPhoto when refused."""
    if not isinstance(raw, str) or not raw:
        raise BadPhoto("No photo")
    if len(raw) > MAX_BYTES * 4 // 3 + 4:
        raise BadPhoto(TOO_LARGE)
    try:
        data = base64.b64decode(raw, validate=True)
    except (binascii.Error, ValueError):
        raise BadPhoto(NOT_READ) from None
    if len(data) > MAX_BYTES:
        raise BadPhoto(TOO_LARGE)
    return clean_jpeg(data)


def clean_caption(value: Any) -> str:
    """One line of text, at most MAX_CAPTION characters, without control characters."""
    text = " ".join(value.split()) if isinstance(value, str) else ""
    return "".join(c for c in text if c.isprintable())[:MAX_CAPTION].strip()


def clean(value: Any) -> dict | None:
    """A device's stored photo entry, or None when it can't be one."""
    if not isinstance(value, dict) or not isinstance(value.get("id"), str) or not PHOTO_ID.match(value["id"]):
        return None
    out: dict[str, Any] = {"id": value["id"], "caption": clean_caption(value.get("caption"))}
    for key, most in (("w", MAX_SIDE), ("h", MAX_SIDE), ("bytes", MAX_BYTES)):
        number = value.get(key)
        if isinstance(number, bool) or not isinstance(number, int) or not 0 < number <= most:
            return None
        out[key] = number
    out["at"] = value["at"][:40] if isinstance(value.get("at"), str) else ""
    return out
