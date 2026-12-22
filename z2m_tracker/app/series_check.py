"""A quick look at a stored series before a loop over it.

The hourly series are read many times for every build of the page data and every health pass. A
restored backup or a hand-edited file can hold anything, so each reader checks every value of every
row. Nearly always the series is what the app wrote itself: lists of plain numbers. `plain()` says so
in a few passes at C speed, and the reader then skips its own row by row checks. For anything else it
answers False and the reader does what it always did.
"""

from __future__ import annotations

import math
from itertools import chain
from typing import Any

_LISTS = {list}
_NUMBERS = {int, float}


def plain(points: Any, width: int, exact: bool = False) -> bool:
    """True when `points` is a list of lists, each `width` values or longer (`exact`: just that long),
    holding nothing but finite ints and floats (no bool, no None, no NaN, no infinity)."""
    if not isinstance(points, list) or not points:
        return False
    try:
        if set(map(type, points)) != _LISTS:
            return False
        lengths = set(map(len, points))
        if (lengths != {width}) if exact else (min(lengths) < width):
            return False
        if not set(map(type, chain.from_iterable(points))) <= _NUMBERS:
            return False
        return all(map(math.isfinite, chain.from_iterable(points)))
    except (TypeError, OverflowError):
        # A whole number too big for a float: left to the reader's own check.
        return False
