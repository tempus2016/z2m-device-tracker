"""Playing the network map back: the stored routing scans as small frames, a few at a time.

Pure functions over the stored scans ({"at", "parents": {ieee: [parent, lqi]}, "links": [[a, b, lqi]]},
oldest first): no I/O, no clock.

- A page of frames names each device once, in "devices"; the frames point into that list. That is a
  fraction of the size of the stored scans, and any frame can be drawn without the ones before it.
- "devices" covers every stored scan, not only the page, and "home" gives each device the router it used
  last. The page lays all of them out once, so no dot moves while scans play.
- Each frame says what changed since the scan before it, also for the first frame of a page.

What counts as a change
- moved: a device with another parent than in the scan before.
- new, back, gone: a device in this scan and in no earlier stored one, in this one and an older one but
  not the last, or in the last one and not in this one. Sleepy devices miss scans, so "gone" only means
  that this scan did not find it.
- links_new, links_lost: links between routers. A stored scan holds only the strongest few of each router,
  so a link that is missing may still be there and just have lost its place to one about as strong. It
  counts when the scan without it would have kept it: one end has a link there that is LINK_SHIFT weaker,
  or next to no links at all. So "lost" means gone or clearly weaker.
"""

from __future__ import annotations

FRAMES = 8  # frames in one answer
LINK_SHIFT = 25  # LQI, the same step the map's comparison calls stronger or weaker
FEW_LINKS = 2  # a router with fewer stored links than this had no others to leave out


def present(scan: dict) -> set[str]:
    """Every device a scan shows, as a child, as a parent or at the end of a link."""
    found = set(scan["parents"])
    found.update(parent[0] for parent in scan["parents"].values())
    for link in scan["links"]:
        found.update(link[:2])
    return found


def _pairs(scan: dict) -> set[frozenset]:
    """Every connected pair in a scan, whichever way it is stored."""
    return {frozenset(link[:2]) for link in scan["links"]} | {
        frozenset((ieee, parent[0])) for ieee, parent in scan["parents"].items()
    }


def _missing_links(scan: dict, other: dict) -> list[list]:
    """The router links of `scan` that `other` would have kept, had they been there as strong."""
    pairs, there = _pairs(other), present(other)
    strengths: dict[str, list] = {}
    for a, b, lqi in other["links"]:
        for end in (a, b):
            strengths.setdefault(end, []).append(lqi or 0)

    def kept(end: str, lqi: float) -> bool:
        have = strengths.get(end, [])
        return len(have) < FEW_LINKS or lqi - min(have) >= LINK_SHIFT

    return [
        [a, b, lqi]
        for a, b, lqi in scan["links"]
        # A device that is new or gone says so itself: its links would only repeat it.
        if a in there and b in there and frozenset((a, b)) not in pairs and (kept(a, lqi or 0) or kept(b, lqi or 0))
    ]


def changes(before: dict, after: dict, earlier: set[str]) -> dict:
    """What `after` shows that `before` did not. earlier: every device in the scans before `after`."""
    was, now = present(before), present(after)
    old = before["parents"]
    return {
        "moved": [
            [ieee, old[ieee][0], parent[0], old[ieee][1], parent[1]]
            for ieee, parent in sorted(after["parents"].items())
            if ieee in old and old[ieee][0] != parent[0]
        ],
        "new": sorted(now - earlier),
        "back": sorted((now & earlier) - was),
        "gone": sorted(was - now),
        "links_new": _missing_links(after, before),
        "links_lost": _missing_links(before, after),
    }


def page(scans: list[dict], start: str, count: int = FRAMES) -> dict | None:
    """Up to `count` frames from the scan taken at `start` on, or None when no such scan is stored."""
    first = next((i for i, scan in enumerate(scans) if scan["at"] == start), None)
    if first is None:
        return None
    home: dict[str, str] = {}
    everyone: set[str] = set()
    for scan in scans:
        everyone |= present(scan)
        home.update((ieee, parent[0]) for ieee, parent in scan["parents"].items())
    devices = sorted(everyone)
    at = {ieee: i for i, ieee in enumerate(devices)}

    def short(row: list) -> list:
        """A row with its addresses replaced by their places in `devices`."""
        return [at[x] if isinstance(x, str) else x for x in row]

    earlier: set[str] = set()
    for scan in scans[:first]:
        earlier |= present(scan)
    frames = []
    for i in range(first, min(first + count, len(scans))):
        scan = scans[i]
        found = changes(scans[i - 1], scan, earlier) if i else None
        if found:
            found = {
                kind: short(rows) if kind in ("new", "back", "gone") else [short(row) for row in rows]
                for kind, rows in found.items()
            }
        frames.append(
            {
                "at": scan["at"],
                "parents": [short([ieee, *parent]) for ieee, parent in scan["parents"].items()],
                "links": [short(link) for link in scan["links"]],
                "changes": found,
            }
        )
        earlier |= present(scan)
    return {"devices": devices, "home": [short([ieee, parent]) for ieee, parent in home.items()], "frames": frames}
