"""The port this home's summary is served on: one GET path, one token, nothing else.

Part of the app that main.py starts. Opened by app_homes.Sharing, only while sharing is on.
"""

from __future__ import annotations

import socket
import threading
from http.server import BaseHTTPRequestHandler

import standalone
from app_homes import SUMMARY_PORT, sharing
from home_summary import PATH
from main import _LOGGER
from web_server import BoundedServer

# Wrong tokens, per address: LOGIN_TRIES misses, then LOGIN_LOCKOUT seconds of 429, with the right token too.
# There is no limit for all addresses together, which strangers could use up to lock the other home out.
throttle = standalone.LoginThrottle()


class SummaryServer(BoundedServer):
    MAX_PER_ADDRESS = 8
    MAX_TOTAL = 32


class SummaryHandler(BaseHTTPRequestHandler):
    """GET /api/summary/v1 with the token as a Bearer header. No other method exists, and no body is read."""

    # No version: a stranger learns only that something is here.
    server_version = "Shepherd"
    sys_version = ""
    timeout = 10
    # The whole request and its answer, however slowly a caller sends its headers.
    DEADLINE = 20

    def setup(self) -> None:
        super().setup()
        self._timer = threading.Timer(self.DEADLINE, self._cut)
        self._timer.daemon = True
        self._timer.start()

    def finish(self) -> None:
        self._timer.cancel()
        super().finish()

    def _cut(self) -> None:
        try:
            self.connection.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass

    def log_message(self, format, *args):  # noqa: A002 - signature defined by base class
        return

    def _answer(self, status: int, body: bytes = b"", extra: dict[str, str] | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for key, value in (extra or {}).items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802 - http.server naming
        peer = self.client_address[0]
        if throttle.blocked(peer):
            self._answer(429, extra={"Retry-After": str(standalone.LOGIN_LOCKOUT)})
            return
        auth = self.headers.get("Authorization") or ""
        if not sharing.allows(auth[7:].strip() if auth.startswith("Bearer ") else ""):
            throttle.failed(peer)
            _LOGGER.warning("Wrong token for this home's summary from %s", peer)
            self._answer(401, extra={"WWW-Authenticate": 'Bearer realm="shepherd"'})
            return
        # The path exactly: one with a query is not it, so a token put in the address never works.
        if self.path != PATH:
            self._answer(404)
            return
        self._answer(200, sharing.body(), {"Content-Type": "application/json; charset=utf-8"})


def open_server() -> SummaryServer:
    server = SummaryServer(("0.0.0.0", SUMMARY_PORT), SummaryHandler)
    server.daemon_threads = True
    return server


sharing.open = open_server
