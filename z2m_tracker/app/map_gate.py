"""When a network map read from Home Assistant is worth giving to the tracker.

ZHA and Matter are read every minute, and each map the tracker gets is a routing scan in its history
(40 kept per network) and a write to scans.json. A map passes once two reads in a row show the same
links and those differ from the last map passed, or once a day so link quality stays current. That
keeps the scan history as long as Zigbee2MQTT's nightly scan does.

A scan the user (or a change in the mesh) asked for is always passed once, also when no link changed:
after the time it takes at least, and once nothing, link quality included, changed for QUIET_SECONDS.
"""

from __future__ import annotations

import time

# The map is taken again after this long even when no link changed.
MAP_REFRESH_SECONDS = 24 * 3600
# A requested scan is done when the tables stayed the same this long.
QUIET_SECONDS = 60


class MapGate:
    def __init__(self, refresh_seconds: float = MAP_REFRESH_SECONDS) -> None:
        self.refresh_seconds = refresh_seconds
        # The links of the last read, of the last map passed, and when that was.
        self.seen: frozenset | None = None
        self.applied: frozenset | None = None
        self.applied_at = 0.0
        # A requested scan: the earliest it can be done (None: none asked for), its links with their
        # link quality, and when those last changed.
        self.not_before: float | None = None
        self.full: frozenset | None = None
        self.full_at = 0.0

    @property
    def requested(self) -> bool:
        return self.not_before is not None

    def request(self, least_seconds: float) -> None:
        """A scan was started that takes at least this long: hold every map back until it settled."""
        self.full = None
        self.full_at = time.monotonic()
        self.not_before = time.monotonic() + least_seconds

    def cancel(self) -> None:
        self.not_before = None

    def due(self, value: dict) -> bool:
        """True when this map (a Zigbee2MQTT-style {"links": [...]}) should go to the tracker now."""
        shape = frozenset(
            (link.get("sourceIeeeAddr"), link.get("targetIeeeAddr"), link.get("relationship"))
            for link in value.get("links") or []
            if isinstance(link, dict)
        )
        settled = shape == self.seen
        self.seen = shape
        not_before = self.not_before
        if not_before is not None:
            return self._requested_done(value, shape, not_before)
        if not settled:
            return False
        stale = time.monotonic() - self.applied_at >= self.refresh_seconds
        if shape == self.applied and not stale:
            return False
        self.applied = shape
        self.applied_at = time.monotonic()
        return True

    def _requested_done(self, value: dict, shape: frozenset, not_before: float) -> bool:
        now = time.monotonic()
        full = frozenset(
            (link.get("sourceIeeeAddr"), link.get("targetIeeeAddr"), link.get("relationship"), link.get("lqi"))
            for link in value.get("links") or []
            if isinstance(link, dict)
        )
        if full != self.full:
            self.full, self.full_at = full, now
            return False
        if now < not_before or now - self.full_at < QUIET_SECONDS:
            return False
        self.not_before = None
        self.applied, self.applied_at = shape, now
        return True
