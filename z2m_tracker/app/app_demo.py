"""Demo mode: the invented home the sidebar shows while it is on.

Part of the app that main.py starts: it reads the state main.py builds (tracker, options and the rest).
"""

from __future__ import annotations

import threading

import demo
from main import _LOGGER, tracker

# ------------------------------------------------------------------ demo mode
# The invented home the sidebar shows while demo mode is on (demo.py), or None. Memory only: after a
# restart the page shows the real devices again. The real tracker never reads or writes it.
_demo: list[demo.DemoSource | None] = [None]


_demo_lock = threading.Lock()


def demo_state() -> dict:
    source = _demo[0]
    return {"on": source is not None, "devices": source.device_count if source is not None else 0}


def demo_set(on: bool) -> tuple[int, dict]:
    """Turn demo mode on (build the invented home, which takes a few seconds) or off (drop it)."""
    with _demo_lock:
        source = _demo[0]
        if on and source is None:
            try:
                _demo[0] = demo.start(tracker.local_tz)
            except Exception:  # noqa: BLE001 - the page gets a plain message, the log the reason
                _LOGGER.exception("Building the demo home failed")
                return 500, {"ok": False, "error": "The demo home could not be built. The log says why."}
            _LOGGER.info("Demo mode on: the page shows an invented home, the real devices are tracked as before")
        elif not on and source is not None:
            _demo[0] = None
            source.close()
            _LOGGER.info("Demo mode off")
    return 200, {"ok": True, **demo_state()}
