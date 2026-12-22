"""The Prometheus endpoint's request handler.

Part of the app that main.py starts: it reads the state main.py builds (tracker, options and the rest).
"""

from __future__ import annotations

import hmac
from http.server import BaseHTTPRequestHandler

import prometheus
from main import VERSION, options, tracker


class MetricsHandler(BaseHTTPRequestHandler):
    """GET /metrics in Prometheus text format, for a scraper that sends the metrics_token."""

    server_version = f"Z2MTracker/{VERSION}"
    timeout = 30

    def log_message(self, format, *args):  # noqa: A002 - signature defined by base class
        return

    def do_GET(self) -> None:  # noqa: N802 - http.server naming
        token = str(options.get("metrics_token") or "")
        auth = self.headers.get("Authorization") or ""
        if not (auth.startswith("Bearer ") and hmac.compare_digest(auth[7:].strip().encode(), token.encode())):
            self.send_response(401)
            self.send_header("WWW-Authenticate", 'Bearer realm="z2m_tracker"')
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if self.path.split("?", 1)[0] != "/metrics":
            self.send_error(404)
            return
        body = prometheus.render(prometheus.collect(tracker.prometheus_snapshot(), VERSION)).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; version=0.0.4; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)
