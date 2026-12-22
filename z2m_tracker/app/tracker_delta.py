"""The page's data in parts, and what changed between two builds of it (GET /api/delta).

Each build of the page data is kept as one piece of JSON text per device and per top-level key.
The next build is compared with it piece by piece, as text: what differs is what changed, whatever
caused it, so nothing has to say "this device changed" for the page to hear of it. The last
DELTA_LOG builds' differences are remembered; a page that names the build it has (its token) gets
only the pieces that changed since, and a page whose token is unknown, too old or from before a
restart is told to load everything.
"""

from __future__ import annotations

import json
import re
import zlib

# How many builds' differences are remembered. A page asks every few seconds, so this is minutes.
DELTA_LOG = 120
TOKEN_RE = re.compile(r"^([0-9a-f]{8})-(\d{1,12})$")
FULL = b'{"full": true}'


def join_parts(devices: dict[str, str], sections: dict[str, str]) -> bytes:
    """The whole page data from its parts."""
    keys = ", ".join(f"{json.dumps(name)}: {text}" for name, text in sections.items())
    return ('{"devices":[' + ",".join(devices.values()) + "]," + keys + "}").encode("utf-8")


def age_share(ieee: str) -> float:
    """0.5 to 1, fixed per device: devices' kept figures run out at different moments, so one build
    never has to work them all out again."""
    return 0.5 + (zlib.crc32(ieee.encode("utf-8")) % 512) / 1024


class DeltaMixin:
    """Tracker's memory of its last builds. `_delta_lock` guards every `_delta_*` attribute."""

    def _delta_commit(self, devices: dict[str, str], sections: dict[str, str]) -> str:
        """Note a finished build. Returns its token."""
        with self._delta_lock:
            before = self._delta_parts
            self._delta_parts = (devices, sections)
            if before is None:
                self._delta_seq += 1
                self._delta_floor = self._delta_seq
                self._delta_log.clear()
                return self._delta_token()
            old_devices, old_sections = before
            changed = {ieee for ieee, text in devices.items() if old_devices.get(ieee) != text}
            removed = {ieee for ieee in old_devices if ieee not in devices}
            names = {name for name, text in sections.items() if old_sections.get(name) != text}
            if not (changed or removed or names or old_sections.keys() != sections.keys()):
                return self._delta_token()
            self._delta_seq += 1
            # The page keeps the devices in the order it has and adds new ones at the end. A build
            # that orders them otherwise, or has other top-level keys, can't be told as a difference.
            stayed = [ieee for ieee in old_devices if ieee in devices]
            if old_sections.keys() != sections.keys() or list(devices)[: len(stayed)] != stayed:
                self._delta_floor = self._delta_seq
                self._delta_log.clear()
            else:
                self._delta_log.append((self._delta_seq, changed, removed, names))
            return self._delta_token()

    def _delta_token(self) -> str:
        return f"{self.boot_id}-{self._delta_seq}"

    def delta_json(self, since: str, version: str | None = None) -> bytes:
        """What changed in the page data since the build with token `since`, or {"full": true}.

        version: the data version the page has. While it is still the tracker's, nothing is built
        and the answer is empty: the page's frequent "anything new?" costs what /api/version does.
        """
        match = TOKEN_RE.match(since or "")
        if match is None or match.group(1) != self.boot_id:
            return FULL
        if version is not None and version == self.version:
            return self._delta_body(since, {}, [], {}, None)
        self._current_snapshot()
        seq = int(match.group(2))
        with self._delta_lock:
            if self._delta_parts is None or not self._delta_floor <= seq <= self._delta_seq:
                return FULL
            log = [row for row in self._delta_log if row[0] > seq]
            # Every build from the page's own to the newest must still be remembered.
            if [row[0] for row in log] != list(range(seq + 1, self._delta_seq + 1)):
                return FULL
            devices, sections = self._delta_parts
            changed: set[str] = set()
            removed: set[str] = set()
            names: set[str] = set()
            for _seq, row_changed, row_removed, row_names in log:
                changed |= row_changed
                removed |= row_removed
                names |= row_names
            return self._delta_body(
                self._delta_token(),
                {ieee: devices[ieee] for ieee in devices if ieee in changed},
                sorted(ieee for ieee in removed if ieee not in devices),
                {name: sections[name] for name in sections if name in names},
                len(devices),
            )

    @staticmethod
    def _delta_body(token: str, devices: dict, removed: list, sections: dict, count: int | None) -> bytes:
        parts = [
            f'"token": {json.dumps(token)}',
            '"full": false',
            '"devices": {' + ", ".join(f"{json.dumps(k)}: {v}" for k, v in devices.items()) + "}",
            f'"removed": {json.dumps(removed)}',
            '"sections": {' + ", ".join(f"{json.dumps(k)}: {v}" for k, v in sections.items()) + "}",
        ]
        if count is not None:
            # How many devices the page must have after merging: any other number and it loads everything.
            parts.append(f'"count": {count}')
        return ("{" + ", ".join(parts) + "}").encode("utf-8")
