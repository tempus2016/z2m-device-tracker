"""Saved views of the Devices tab: a named search, filter, protocol, sort order and List or Rooms.

Kept in the app's options as `saved_views` (a setting like any other, saved through /api/settings),
so the views follow the user to every browser and travel in the settings file.

One view, with only its name required:

    {"name": "Upstairs batteries", "query": "upstairs", "filter": "battery",
     "protocol": "zigbee", "sort": "battery", "dir": "asc", "mode": "rooms"}

A key that is left out means "as the list starts": no search, the All filter, every protocol, the
list's own sort order, and List or Rooms as the page is. A filter, protocol or sort this version doesn't know (a view saved by a newer
or older Shepherd) is left out of the view and not an error, so the view still loads and still
applies the rest. Wrong types and names or searches that are too long are errors.
"""

from __future__ import annotations

from typing import Any

MAX_VIEWS = 20
MAX_NAME = 40
MAX_QUERY = 100

# The Devices tab's filter chips (CHIPS in www/js/core.js). "all" is the list with no filter.
FILTERS = frozenset({"attention", "offline", "ghost", "battery", "critical", "stored", "removed"})
PROTOCOLS = frozenset({"zigbee", "matter", "wifi", "zwave", "bluetooth", "hue", "deconz", "picked"})
# The Devices table's sortable columns (keyFns in www/js/core.js).
SORTS = frozenset({"name", "area", "model", "status", "battery", "signal", "last_seen"})
DIRS = frozenset({"asc", "desc"})
# List or Rooms (VIEW_MODES in www/js/devices.js).
MODES = frozenset({"list", "rooms"})

_CHOICES = (("filter", FILTERS), ("protocol", PROTOCOLS), ("sort", SORTS), ("mode", MODES))


def _text(value: Any, what: str, limit: int) -> str:
    if not isinstance(value, str):
        raise ValueError(f"a view's {what} must be text")
    # Line breaks and other control characters have no place in a name or a search.
    text = " ".join("".join(ch if ch.isprintable() else " " for ch in value).split())
    if len(text) > limit:
        raise ValueError(f"a view's {what} must be at most {limit} characters")
    return text


def clean_view(raw: Any) -> dict:
    """One view with only the keys this version knows. Raises ValueError for a wrong type or length."""
    if not isinstance(raw, dict):
        raise ValueError("each view must be an object")
    name = _text(raw.get("name"), "name", MAX_NAME)
    if not name:
        raise ValueError("a view needs a name")
    view: dict[str, str] = {"name": name}
    query = _text(raw.get("query") or "", "search", MAX_QUERY)
    if query:
        view["query"] = query
    for key, known in _CHOICES:
        value = raw.get(key)
        if value is None or value == "":
            continue
        if not isinstance(value, str):
            raise ValueError(f"a view's {key} must be text")
        # Not known here: the view keeps working without it.
        if value in known:
            view[key] = value
    direction = raw.get("dir")
    if direction is not None and direction != "":
        if not isinstance(direction, str):
            raise ValueError("a view's dir must be text")
        if direction in DIRS and "sort" in view:
            view["dir"] = direction
    return view


def clean_views(value: Any) -> list[dict]:
    """The validator behind the `saved_views` setting: the clean list, or ValueError."""
    if value is None:
        return []
    if not isinstance(value, list):
        raise ValueError("must be a list of views")
    if len(value) > MAX_VIEWS:
        raise ValueError(f"at most {MAX_VIEWS} views can be saved")
    views = [clean_view(item) for item in value]
    seen: set[str] = set()
    for view in views:
        key = view["name"].casefold()
        if key in seen:
            raise ValueError(f"two views are named {view['name']!r}")
        seen.add(key)
    return views


def load_views(value: Any) -> list[dict]:
    """Stored views as they are read at start: a view that can't be read is dropped, never fatal."""
    if not isinstance(value, list):
        return []
    views: list[dict] = []
    seen: set[str] = set()
    for item in value[:MAX_VIEWS]:
        try:
            view = clean_view(item)
        except ValueError:
            continue
        if view["name"].casefold() not in seen:
            seen.add(view["name"].casefold())
            views.append(view)
    return views
