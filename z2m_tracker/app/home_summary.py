"""The summary one Shepherd shows another: what is in it, and the token that opens it.

For someone with Shepherd in two places. The serving side is off until share_summary is on and a token
was made; web_summary.py then answers one GET path on its own port. This module is the pure part.

build() writes the answer from an allow-list, field by field, so nothing gets in by being added to a
device or a problem later:

- devices, offline, battery_low: counts of the devices in use (not stored or off duty)
- problems: the check and the device's name, warnings only, MAX_PROBLEMS at most; problems_total counts all

Never in it: device addresses, network names and keys, areas, notes, photos, options, logs, and nothing
that says whether anybody is home (a trip, off duty, paused alerts, stored devices). A device that has only
its address for a name is sent without one.

The token is 256 random bits, shown once. Only its SHA-256 is kept, in its own file, so neither the page,
a backup nor the settings file can give it away. A plain hash is enough for a random token of that size.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import secrets
from collections.abc import Collection, Iterable
from typing import Any

PATH = "/api/summary/v1"
FORMAT = 1
MAX_PROBLEMS = 50
MAX_NAME = 120
TOKEN_RE = re.compile(r"[A-Za-z0-9_-]{32,128}")
CHECK_RE = re.compile(r"[a-z][a-z0-9_]{0,39}")
_ADDRESS = re.compile(
    r"(?<![0-9a-z])(?:0x)?(?:[0-9a-f]{16}|[0-9a-f]{12}|[0-9a-f]{2}(?:[:-][0-9a-f]{2}){5,7})(?![0-9a-z])", re.IGNORECASE
)
# Control characters, and the ones that turn the reading direction or show nothing (joiners stay: emoji use them).
_UNSEEN = re.compile(r"[\x00-\x1f\x7f-\x9f\u061c\u200b\u200e\u200f\u2028-\u202e\u2060-\u206f\ufeff\ud800-\udfff]")


def plain_name(value: Any) -> str | None:
    """A name as one line of visible text, cut to MAX_NAME; None when nothing is left of it."""
    text = " ".join(_UNSEEN.sub(" ", value).split()) if isinstance(value, str) else ""
    return text[:MAX_NAME].rstrip() or None


def shared_name(value: Any) -> str | None:
    """A device's name without any device address in it."""
    return plain_name(_ADDRESS.sub(" ", value)) if isinstance(value, str) else None


def build(devices: Collection[dict], issues: Iterable[dict]) -> dict[str, Any]:
    """The summary. devices: the records in use. issues: the open problems (Tracker.issues)."""
    known = {d["ieee"] for d in devices}
    offline = {d["ieee"] for d in devices if d.get("availability") == "offline"}
    low: set[str] = set()
    problems = []
    for issue in issues:
        kind, ieee = str(issue.get("kind") or ""), issue.get("ieee")
        if ieee in known and kind == "offline":
            offline.add(ieee)
        if ieee in known and kind == "battery_low":
            low.add(ieee)
        if issue.get("severity") == "warning" and CHECK_RE.fullmatch(kind):
            # Anything that isn't a device (a network, a group, an automation) is sent without its name.
            problems.append({"check": kind, "device": shared_name(issue.get("name")) if ieee in known else None})
    return {
        "shepherd_summary": FORMAT,
        "devices": len(known),
        "offline": len(offline),
        "battery_low": len(low),
        "problems_total": len(problems),
        "problems": problems[:MAX_PROBLEMS],
    }


def write_private(path: str, content: Any) -> None:
    """Write JSON in one step, readable by this app only."""
    tmp = f"{path}.tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        json.dump(content, handle)
    os.replace(tmp, path)


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


class SummaryToken:
    """The one token that opens the summary. make() is the only time anybody sees it."""

    def __init__(self, path: str) -> None:
        self.path = path
        self._digest = ""
        self.created: float | None = None
        try:
            with open(path, encoding="utf-8") as handle:
                saved = json.load(handle)
            if re.fullmatch(r"[0-9a-f]{64}", saved["sha256"]):
                self._digest, self.created = saved["sha256"], float(saved["created"])
        except (OSError, ValueError, TypeError, KeyError):
            pass

    @property
    def exists(self) -> bool:
        return bool(self._digest)

    def make(self, now: float) -> str:
        """A new token. The one before it stops working. Raises OSError when it can't be saved."""
        token = secrets.token_urlsafe(32)
        write_private(self.path, {"sha256": _digest(token), "created": now})
        self._digest, self.created = _digest(token), now
        return token

    def remove(self) -> None:
        try:
            os.remove(self.path)
        except FileNotFoundError:
            pass
        self._digest, self.created = "", None

    def matches(self, given: str) -> bool:
        """Constant-time: digests of equal length are compared, whatever was sent."""
        expected = self._digest
        return bool(expected) and hmac.compare_digest(_digest(given), expected)
