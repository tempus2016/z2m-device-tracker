"""Other homes: the summary this Shepherd shares, the ones it reads, their routes and the optional alert.

Part of the app that main.py starts: it reads the state main.py builds (tracker, options and the rest).
home_summary.py and other_homes.py hold the rules, web_summary.py the port the summary is served on.
"""

from __future__ import annotations

import json
import threading
import time
from collections.abc import Callable
from http.server import ThreadingHTTPServer

import home_summary
from app_alerts import alerts
from main import _LOGGER, DATA_DIR, options, tracker
from other_homes import MAX_HOMES, OtherHomes
from routes import post
from storage import is_resting
from tracker_base import STATUS_ACTIVE

# The port inside the container. It is not published: the user opens it on purpose.
SUMMARY_PORT = 9098
# A summary is built at most this often, however often it is asked for.
BODY_SECONDS = 30


def summary() -> dict:
    """This home's summary, from the devices in use and the problems the last health check found."""
    with tracker.lock:
        devices = [
            {"ieee": r["ieee"], "availability": r.get("availability")}
            for r in tracker.data["devices"].values()
            if r.get("status") == STATUS_ACTIVE
            and r.get("type") != "Coordinator"
            and not tracker.is_frozen(r)
            and not is_resting(r)
        ]
        return home_summary.build(devices, list(tracker.issues))


class Sharing:
    """The serving side: its token, and the port, which is only open with share_summary on and a token made."""

    def __init__(self, path: str) -> None:
        self.token = home_summary.SummaryToken(path)
        self.lock = threading.Lock()
        self.server: ThreadingHTTPServer | None = None
        self.failed = False
        # Set by web_summary.py: opens the port and returns the server.
        self.open: Callable[[], ThreadingHTTPServer] | None = None
        self._body: tuple[float, bytes] = (0.0, b"")

    def wanted(self) -> bool:
        return options.get("share_summary") is True and self.token.exists

    def apply(self) -> None:
        """Open or close the port, whichever the switch and the token now ask for."""
        with self.lock:
            if not self.wanted():
                self.failed = False
                self._close()
            elif self.server is None and self.open is not None:
                try:
                    self.server = self.open()
                except OSError as err:
                    self.failed = True
                    _LOGGER.warning("Couldn't open the summary port %d: %s", SUMMARY_PORT, err)
                    return
                self.failed = False
                threading.Thread(target=self.server.serve_forever, name="summary-http", daemon=True).start()
                _LOGGER.info("Sharing this home's summary on port %d", SUMMARY_PORT)

    def _close(self) -> None:
        if self.server is not None:
            self.server.shutdown()
            self.server.server_close()
            self.server = None
            self._body = (0.0, b"")
            _LOGGER.info("This home's summary is no longer shared")

    def stop(self) -> None:
        with self.lock:
            self._close()

    def allows(self, token: str) -> bool:
        return self.wanted() and self.token.matches(token)

    def body(self) -> bytes:
        at, body = self._body
        now = time.monotonic()
        if not body or now - at >= BODY_SECONDS:
            body = json.dumps(summary()).encode("utf-8")
            self._body = (now, body)
        return body

    def payload(self) -> dict:
        return {
            "on": options.get("share_summary") is True,
            "token_created": self.token.created,
            "open": self.server is not None,
            "failed": self.failed,
            "port": SUMMARY_PORT,
        }


sharing = Sharing(f"{DATA_DIR}/summary_token.json")
other_homes = OtherHomes(f"{DATA_DIR}/other_homes.json")


def homes_payload() -> dict:
    return {"share": sharing.payload(), "homes": other_homes.payload(), "max": MAX_HOMES}


def homes_tick() -> None:
    """From the scheduler: fetch what is due, and send the one alert a silent home may give."""
    other_homes.start_due()
    wanted = options.get("other_home_alert") is True and options.get("alerts_enabled", True)
    may_send = bool(wanted) and not tracker.alerts_paused() and not tracker.in_quiet_hours()
    send, over = other_homes.alerts(may_send)
    for home in send:
        hours = home["hours"]
        alerts._send(
            f"other_home:{home['id']}",
            "other_home",
            "",
            home["name"],
            f"{home['name']} doesn't answer",
            f"Shepherd at {home['name']} hasn't answered for {hours} hour{'' if hours == 1 else 's'}. "
            "The internet, the VPN or the power there may be down, or Shepherd isn't running.",
            None,
        )
    for home in over:
        alerts._dismiss(f"other_home:{home['id']}")


# ------------------------------------------------------------------ routes


@post("/api/summary_token")
def _post_summary_token(body: dict, ieee: str) -> tuple[int, dict]:
    """{action: "make"} answers with a new token, the only time it is shown; "remove" ends sharing."""
    action = body.get("action")
    if action not in ("make", "remove"):
        return 400, {"ok": False, "error": "Unknown action"}
    try:
        token = sharing.token.make(time.time()) if action == "make" else sharing.token.remove()
    except OSError:
        return 500, {"ok": False, "error": "Couldn't save the change"}
    sharing.apply()
    _LOGGER.info("Summary token %s", "made" if token else "removed")
    return 200, {"ok": True, **({"token": token} if token else {}), **homes_payload()}


@post("/api/other_homes/save")
def _post_other_home_save(body: dict, ieee: str) -> tuple[int, dict]:
    try:
        home_id = other_homes.save(body)
    except ValueError as err:
        text = str(err)
        return 400, {"ok": False, "error": text[:1].upper() + text[1:]}
    except OSError:
        return 500, {"ok": False, "error": "Couldn't save the change"}
    # At once, so the page can say whether the address and the token work.
    other_homes.check(home_id)
    return 200, {"ok": True, "id": home_id, **homes_payload()}


@post("/api/other_homes/action")
def _post_other_home_action(body: dict, ieee: str) -> tuple[int, dict]:
    """{id, action}: check now, remove, or allow_http (send the token over plain http after the warning)."""
    home_id, action = body.get("id"), body.get("action")
    try:
        if action == "check":
            done = other_homes.check(home_id, again=True) or any(h["id"] == home_id for h in other_homes.payload())
        elif action == "remove":
            done = other_homes.remove(home_id)
            if done:
                alerts._dismiss(f"other_home:{home_id}")
        elif action == "allow_http":
            done = other_homes.allow_http(home_id)
            if done:
                other_homes.check(home_id)
        else:
            return 400, {"ok": False, "error": "Unknown action"}
    except OSError:
        return 500, {"ok": False, "error": "Couldn't save the change"}
    if not done:
        return 404, {"ok": False, "error": "This home is no longer in the list"}
    return 200, {"ok": True, **homes_payload()}
