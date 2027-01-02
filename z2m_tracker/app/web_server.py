"""The web server: the request handler with every GET route, and the server that bounds its threads.

Part of the app that main.py starts: it reads the state main.py builds (tracker, options and the rest).
"""

from __future__ import annotations

import gzip
import hmac
import html
import json
import math
import re
import secrets
import sys
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, unquote_plus

import demo
import device_photo
import disk_usage
import floorplan
import main
import review
import settings_file
import since as since_last
import sources
import standalone
import tracker_delta
from app_demo import _demo
from app_feedback import _integration_seen, feedback_environment, feedback_hosts
from app_homes import homes_payload
from app_jobs import refresh_leftovers
from app_options import SETTINGS
from app_replace import replace_check
from main import (
    _LOGGER,
    API_TOKEN,
    FONTS,
    HA_URL,
    INGRESS_PROXY,
    LOOPBACK,
    STANDALONE,
    VERSION,
    WWW,
    broker_stats,
    community,
    discovery,
    home_assistant,
    options,
    ota_manager,
    settings_payload,
    stack,
    stop_event,
    zwave_control,
)
from routes import POST_ROUTES
from routes_settings import storage_payload, storage_plan
from tracker import Tracker
from tracker_base import IEEE_RE
from web_assets import (
    ASSETS,
    GZIP_HEADERS,
    LOGIN_CSP,
    TRUSTED_PROXIES,
    UI_PAGES,
    UI_PASSWORD,
    i18n_bytes,
    login_throttle,
    page_csp,
    page_with_nonce,
    sessions,
    www_bytes,
)
from z2m_releases import NEWS as z2m_news
from zha import path_blocked
from zwave_control import takes as zwave_takes

# Read through globals() too: a demo view stands in for them per request.
base_topics = main.base_topics
metrics = main.metrics
tracker = main.tracker


# /api/wait: the longest it holds a request open, and how often it looks for a change meanwhile.
WAIT_MAX_SECONDS = 25.0
WAIT_STEP_SECONDS = 0.2


def version_payload(tracker: Tracker = tracker) -> dict:
    """What /api/version and /api/wait answer. `soft` counts the small changes that leave `version`
    alone (a reading, a last-seen time); `wait` tells the integration that /api/wait exists."""
    return {"version": tracker.version, "app": VERSION, "soft": tracker.soft_revision, "wait": True}


# The largest backup file a restore reads.
RESTORE_LIMIT = 50_000_000
# A settings file is sent inside {"file": ..., "groups": [...]}: room for the wrapper too.
SETTINGS_FILE_PATHS = ("/api/settings_file/preview", "/api/settings_file/import")
SETTINGS_FILE_BODY = settings_file.MAX_BYTES + 10_000
# Requests with an image in them may be larger than the usual limit, by path.
BODY_LIMITS = {**floorplan.BODY_LIMITS, device_photo.UPLOAD_PATH: device_photo.BODY_LIMIT}


class ClientLeft(ConnectionAbortedError):
    """The caller hung up before its answer was sent. BoundedServer.handle_error logs it as one debug line."""


class BoundedServer(ThreadingHTTPServer):
    """One thread per connection, but not without end: a caller that opens connections and sends
    nothing (or a byte a minute) would otherwise hold a thread each until memory runs out."""

    # Supervisor's ingress proxy and a reverse proxy bring every browser in from one address.
    MAX_PER_ADDRESS = 64
    MAX_TOTAL = 256

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._open: dict[str, int] = {}
        self._open_lock = threading.Lock()

    def process_request(self, request, client_address) -> None:
        peer = client_address[0]
        with self._open_lock:
            full = self._open.get(peer, 0) >= self.MAX_PER_ADDRESS or sum(self._open.values()) >= self.MAX_TOTAL
            if not full:
                self._open[peer] = self._open.get(peer, 0) + 1
        if full:
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except BaseException:
            self._closed(peer)
            raise

    def process_request_thread(self, request, client_address) -> None:
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._closed(client_address[0])

    def handle_error(self, request, client_address) -> None:
        """A caller that hangs up before the answer is sent is normal: Home Assistant restarting or
        the integration reloading drops its held-open /api/wait. Log that as one debug line, not as
        a traceback on stderr; anything else still gets the full traceback."""
        error = sys.exc_info()[1]
        if isinstance(error, (BrokenPipeError, ConnectionResetError, ConnectionAbortedError)):
            _LOGGER.debug("Client %s went away before its answer was sent", client_address[0])
            return
        super().handle_error(request, client_address)

    def _closed(self, peer: str) -> None:
        with self._open_lock:
            left = self._open.get(peer, 0) - 1
            if left > 0:
                self._open[peer] = left
            else:
                self._open.pop(peer, None)


def query_number(text: str | None) -> float | None:
    """A number from the query string; None when it is missing or isn't one."""
    try:
        value = float(text or "")
    except ValueError:
        return None
    return value if math.isfinite(value) else None


def changes_span(since: str | None, until: str | None) -> tuple[float, float] | None | bool:
    """The /api/changes window from its query values: None when neither is given, False when invalid."""
    if since is None and until is None:
        return None
    try:
        start, end = float(since or ""), float(until or "")
    except ValueError:
        return False
    if not (math.isfinite(start) and math.isfinite(end)) or not 0 < end - start <= 7 * 86400:
        return False
    return start, end


class Handler(BaseHTTPRequestHandler):
    server_version = f"Z2MTracker/{VERSION}"
    # A client that connects and then sends nothing (or half a request) must not hold a thread forever.
    timeout = 60

    def log_message(self, format, *args):  # noqa: A002 - signature defined by base class
        return

    def _allowed(self) -> bool:
        client = self.client_address[0]
        # In plain Docker nothing has checked the caller: neither address proves anything there.
        if not STANDALONE and (client == INGRESS_PROXY or client in LOOPBACK):
            return True
        if self._integration():
            # Only the integration holds the API token: a bug report says whether it is connected.
            _integration_seen[0] = time.time()
            return True
        if STANDALONE and sessions.valid(standalone.cookie_value(self.headers.get("Cookie"))):
            return True
        if STANDALONE and self.command == "GET" and self.path.split("?", 1)[0] in UI_PAGES:
            self._send(303, b"", "text/plain", {"Location": "login"})
            return False
        self.send_error(403)
        return False

    def _integration(self) -> bool:
        """True when the caller sent the API token, which only the integration holds."""
        auth = self.headers.get("Authorization") or ""
        return auth.startswith("Bearer ") and hmac.compare_digest(auth[7:].strip().encode(), API_TOKEN.encode())

    def _demo_view(self) -> demo.DemoSource | None:
        """The demo home when this request is the page's and demo mode is on, else None.

        The integration (summary sensors, cards, services) always gets the real tracker: the demo is
        something to look at in the sidebar, it must not reach Home Assistant's entities."""
        source = _demo[0]
        if source is None or self._integration():
            return None
        source.tick(time.time())
        return source

    def _login_page(self, status: int = 200, error: str = "") -> None:
        if not UI_PASSWORD:
            message = "Set the UI_PASSWORD environment variable (8 characters or more) and restart the container."
        elif len(UI_PASSWORD) < standalone.MIN_UI_CHARS:
            message = f"UI_PASSWORD is too short: use {standalone.MIN_UI_CHARS} characters or more, then restart."
        else:
            message = ""
        body = (WWW / "login.html").read_text(encoding="utf-8")
        note = html.escape(error or message)
        body = body.replace("{{note}}", f'<p class="note" role="alert">{note}</p>' if note else "")
        body = body.replace("{{disabled}}", " disabled" if message else "")
        self._send(status, body.encode("utf-8"), "text/html; charset=utf-8", {"Content-Security-Policy": LOGIN_CSP})

    def _login(self) -> None:
        """POST /login from the sign-in form: a session cookie for the right password."""
        client = self.client_address[0]
        site = (self.headers.get("Sec-Fetch-Site") or "").lower()
        if site in ("cross-site", "same-site"):
            self.send_error(403)
            return
        keys = standalone.throttle_keys(client, self.headers.get("X-Forwarded-For"), TRUSTED_PROXIES)
        if any(login_throttle.blocked(key, tries) for key, tries in keys):
            self._login_page(429, "Too many wrong passwords. Wait 15 minutes, then try again.")
            return
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        raw = self.rfile.read(length).decode("utf-8", "replace") if 0 < length <= 4096 else ""
        given = (parse_qs(raw).get("password") or [""])[0]
        if len(UI_PASSWORD) < standalone.MIN_UI_CHARS or not standalone.password_ok(given, UI_PASSWORD):
            for key, _tries in keys:
                login_throttle.failed(key)
            _LOGGER.warning("Wrong web UI password from %s", keys[0][0])
            self._login_page(401, "Wrong password.")
            return
        # Only this visitor's count is cleared: one right password doesn't forgive a proxy's other callers.
        login_throttle.succeeded(keys[0][0])
        secure = (self.headers.get("X-Forwarded-Proto") or "").lower() == "https"
        cookie = standalone.session_cookie(sessions.create(), secure)
        self._send(303, b"", "text/plain", {"Location": "./", "Set-Cookie": cookie})

    def _cross_site(self) -> bool:
        """True for a POST a browser sent from another page, or one that isn't JSON.

        The ingress cookie is SameSite=Strict, but a page on another port of the HA host counts as the
        same site. Requiring application/json forces the browser to ask first (CORS), which HA refuses
        for ingress; Sec-Fetch-Site rejects what the browser itself marks as coming from elsewhere.
        """
        content_type = (self.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
        site = (self.headers.get("Sec-Fetch-Site") or "").lower()
        if content_type != "application/json" or site in ("cross-site", "same-site"):
            self._json(403, {"ok": False, "error": "Requests must come from the Shepherd page"})
            return True
        return False

    def _query(self) -> dict[str, str]:
        """The query string as it came (still percent-encoded): each route decodes its own values."""
        text = self.path.split("?", 1)[1] if "?" in self.path else ""
        return dict(part.split("=", 1) for part in text.split("&") if "=" in part)

    def _wait(self) -> None:
        """Answer when the data version is no longer the one the caller has, or after `timeout` seconds
        (25 at most). The integration keeps one of these open, so it hears of a change at once
        without asking every few seconds."""
        query = self._query()
        asked = unquote_plus(query.get("version", ""))
        try:
            seconds = min(max(float(query.get("timeout", WAIT_MAX_SECONDS)), 0.0), WAIT_MAX_SECONDS)
        except ValueError:
            seconds = WAIT_MAX_SECONDS
        view = self._demo_view()
        tracker = view.tracker if view is not None else globals()["tracker"]
        deadline = time.monotonic() + seconds
        while tracker.version == asked and time.monotonic() < deadline and not stop_event.is_set():
            stop_event.wait(WAIT_STEP_SECONDS)
        self._json(200, version_payload(tracker))

    def _gzip_ok(self) -> bool:
        accepted = (self.headers.get("Accept-Encoding") or "").lower()
        return "gzip" in (part.split(";")[0].strip() for part in accepted.split(","))

    def _send(
        self, status: int, body: bytes, content_type: str = "application/json", extra: dict | None = None
    ) -> None:
        if self.command == "POST":
            # The page asks for its data again right after a request: it must see what that changed.
            tracker.drop_snapshot()
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        if "Cache-Control" not in (extra or {}):
            self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for key, value in (extra or {}).items():
            # A header value never holds a line break: one taken from a request can't add headers.
            # Written with replace(), which CodeQL knows as a guard; it does not see one in re.sub().
            self.send_header(key, str(value).replace("\r", "").replace("\n", ""))
        self._finish(body)

    def _finish(self, body: bytes) -> None:
        """Send the headers and the body. A caller that is gone gets its own error: a connection that
        broke anywhere else, such as to Home Assistant, is a real problem and stays one."""
        try:
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError) as err:
            raise ClientLeft(*err.args) from err

    def _json(self, status: int, payload: dict) -> None:
        self._send(status, json.dumps(payload).encode("utf-8"))

    def _body(self, limit: int = 100_000) -> dict:
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            return {}
        if length <= 0 or length > limit:
            return {}
        try:
            parsed = json.loads(self.rfile.read(length))
        except ValueError:
            return {}
        return parsed if isinstance(parsed, dict) else {}

    def do_GET(self) -> None:  # noqa: N802 - http.server naming
        try:
            self._get()
        except ClientLeft:
            raise  # nobody to answer, and nothing went wrong here
        except Exception as err:  # noqa: BLE001 - log it (it reaches bug reports) and answer, as do_POST does
            _LOGGER.exception("API %s failed", self.path.split("?", 1)[0])
            try:
                self._json(500, {"ok": False, "error": str(err)})
            except Exception:  # noqa: BLE001 - the answer had already started or the client left
                pass

    def _get(self) -> None:
        if STANDALONE and self.path.split("?", 1)[0] == "/login":
            self._login_page()
            return
        if not self._allowed():
            return
        path = self.path.split("?", 1)[0]
        # Demo mode: the page's requests read the invented home. The three names below are the only
        # way a route in this method reaches device data, so every route follows, also one added later.
        view = self._demo_view()
        if view is not None and demo.refuses_get(path):
            self._json(409, {"ok": False, "error": demo.REFUSED})
            return
        fixed = view.fixed(path) if view is not None else None
        if fixed is not None:
            self._json(200, fixed)
            return
        tracker = view.tracker if view is not None else globals()["tracker"]
        metrics = view.metrics if view is not None else globals()["metrics"]
        base_topics = view.base_topics if view is not None else globals()["base_topics"]
        if STANDALONE and path.startswith("/config/") and HA_URL:
            # "Used by" links point at HA's own editor pages, which live on Home Assistant, not here.
            self._send(302, b"", "text/plain", {"Location": HA_URL + re.sub(r"[\r\n]", "", path)})
        elif path in UI_PAGES:
            nonce = secrets.token_urlsafe(18)
            raw = page_with_nonce(nonce)
            headers = {"Content-Security-Policy": page_csp(nonce), "Vary": "Accept-Encoding"}
            if self._gzip_ok():
                packed = gzip.compress(raw, compresslevel=6)
                self._send(200, packed, "text/html; charset=utf-8", {**headers, "Content-Encoding": "gzip"})
            else:
                self._send(200, raw, "text/html; charset=utf-8", headers)
        elif path in ASSETS:
            file, content_type = ASSETS[path]
            raw, packed = www_bytes(file)
            if self._gzip_ok():
                self._send(200, packed, content_type, GZIP_HEADERS)
            else:
                self._send(200, raw, content_type, {"Vary": "Accept-Encoding"})
        elif path.startswith("/fonts/"):
            font = FONTS.get(path.removeprefix("/fonts/"))
            if font is not None:
                body = font.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "font/woff2")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "public, max-age=31536000, immutable")
                self._finish(body)
            else:
                self.send_error(404)
        elif path.startswith("/i18n/") and path.endswith(".json"):
            found = i18n_bytes(path[len("/i18n/") : -len(".json")])
            if found is None:
                self.send_error(404)
            elif self._gzip_ok():
                self._send(200, found[1], "application/json; charset=utf-8", GZIP_HEADERS)
            else:
                self._send(200, found[0], "application/json; charset=utf-8", {"Vary": "Accept-Encoding"})
        elif path == "/api/devices" and view is not None:
            body = view.devices_json()
            if self._gzip_ok():
                self._send(200, gzip.compress(body, compresslevel=6), extra=GZIP_HEADERS)
            else:
                self._send(200, body, extra={"Vary": "Accept-Encoding"})
        elif path == "/api/devices":
            packed = self._gzip_ok()
            body, token = tracker.snapshot_with_token(gzipped=packed)
            # The ETag names this build: the page sends it back (If-None-Match) at its safety reload
            # and as `since` to /api/delta.
            headers = {**(GZIP_HEADERS if packed else {"Vary": "Accept-Encoding"}), "ETag": f'"{token}"'}
            if self.headers.get("If-None-Match") == headers["ETag"]:
                self._send(304, b"", extra=headers)
            else:
                self._send(200, body, extra=headers)
        elif path == "/api/delta":
            # Only what changed in the page data since the build the page has (tracker_delta.py).
            # The demo home is small and never changes: its page always loads everything.
            query = self._query()
            body = (
                tracker_delta.FULL
                if view is not None
                else tracker.delta_json(
                    unquote_plus(query.get("since", "")),
                    unquote_plus(query["version"]) if "version" in query else None,
                )
            )
            if self._gzip_ok():
                self._send(200, gzip.compress(body, compresslevel=5), extra=GZIP_HEADERS)
            else:
                self._send(200, body, extra={"Vary": "Accept-Encoding"})
        elif path == "/api/settings":
            self._json(200, settings_payload(view))
        elif path == "/api/community":
            self._json(200, community.all_models())
        elif path == "/api/model_advice":
            # Should I buy it? The search runs here, on files the app has; nothing is asked of anyone else.
            query = unquote_plus(self._query().get("q", ""))
            self._json(200, tracker.model_advice(query, community, globals()["tracker"].battery_lib))
        elif path == "/api/version":
            self._json(200, version_payload(tracker))
        elif path == "/api/wait":
            self._wait()
        elif path == "/api/ota":
            self._json(200, ota_manager.snapshot())
        elif path == "/api/scans":
            query = self._query()
            # HA ingress re-encodes a space as "+"; a base topic can't hold a real "+" (an MQTT wildcard).
            net = unquote_plus(query.get("net", ""))
            if net not in base_topics:
                self._json(400, {"error": "Unknown network"})
            else:
                self._json(200, {"scans": tracker.scan_history(net)})
        elif path == "/api/scans/frames":
            # The map's playback: at most scan_playback.FRAMES scans from the one taken at `from` on.
            query = self._query()
            net = unquote_plus(query.get("net", ""))
            # A scan time has no spaces: one here is the "+" of its offset, decoded twice on the way.
            start = unquote_plus(query.get("from", "")).replace(" ", "+")
            if net not in base_topics:
                self._json(400, {"error": "Unknown network"})
            elif (frames := tracker.scan_frames(net, start)) is None:
                self._json(404, {"error": "No routing scan stored with that time"})
            else:
                body = json.dumps(frames, separators=(",", ":")).encode("utf-8")
                if self._gzip_ok():
                    self._send(200, gzip.compress(body, compresslevel=5), extra=GZIP_HEADERS)
                else:
                    self._send(200, body, extra={"Vary": "Accept-Encoding"})
        elif path == "/api/changes":
            # What changed on one network before its score fell. since/until (epoch seconds) are optional:
            # without them the window is picked from the score history (changes.drop_window).
            query = self._query()
            net = unquote_plus(query.get("net", ""))
            span = changes_span(query.get("since"), query.get("until"))
            if net not in base_topics:
                self._json(400, {"error": "Unknown network"})
            elif span is False:
                self._json(400, {"error": "since and until must be epoch seconds, at most 7 days apart"})
            else:
                self._json(200, tracker.changes(net, *(span or (None, None))))
        elif path == "/api/since":
            # What changed since this browser last had the page open; ts is epoch seconds (since.parse_ts).
            ts = since_last.parse_ts(self._query().get("ts"), time.time())
            if ts is None:
                self._json(400, {"error": "ts must be epoch seconds, not in the future"})
            else:
                self._json(200, tracker.summary_since(ts))
        elif path == "/api/problems":
            found = tracker.problem_history()
            if found is None:
                self._json(409, {"error": "The problem history is switched off"})
            else:
                self._json(200, found)
        elif path == "/api/whatif":
            query = self._query()
            net = unquote_plus(query.get("net", ""))
            ieee = unquote(query.get("ieee", "")).lower()
            if net not in base_topics:
                self._json(400, {"error": "Unknown network"})
            elif not IEEE_RE.match(ieee):
                self._json(400, {"error": "Not a device address"})
            else:
                result = tracker.router_what_if(net, ieee)
                if result is None:
                    self._json(404, {"error": "Not a router in the last routing scan"})
                else:
                    self._json(200, result)
        elif path == "/api/replace/proof":
            query = self._query()
            ieee = unquote(query.get("ieee", "")).lower()
            try:
                since = float(query.get("since", ""))
            except ValueError:
                since = None
            proof = tracker.replacement_proof(ieee, since) if IEEE_RE.match(ieee) and since is not None else None
            if proof is None:
                self._json(400, {"error": "Unknown device, or since isn't epoch seconds"})
            else:
                self._json(200, proof)
        elif path == "/api/replace/check":
            query = self._query()
            old_ieee, new_ieee = (unquote(query.get(k, "")).lower() for k in ("old", "new"))
            if not (IEEE_RE.match(old_ieee) and IEEE_RE.match(new_ieee)):
                self._json(400, {"error": "Not a device address"})
            else:
                self._json(200, replace_check(old_ieee, new_ieee))
        elif path == "/api/binding":
            result = tracker.binding_view(unquote(self._query().get("ieee", "")))
            if result is None:
                self._json(404, {"error": "Unknown device"})
            else:
                self._json(200, result)
        elif path == "/api/groupable":
            query = self._query()
            result = tracker.groupable(unquote(query.get("instance", "")), unquote(query.get("group", "")))
            self._json(200 if result["ok"] else 400, result)
        elif path == "/api/z2m/news":
            # {instance}: what a newer version changes. With last=1, what the last update changed.
            query = self._query()
            net = unquote(query.get("instance", ""))
            notes = z2m_news.get() if net in tracker.mqtt_topics else []
            result = tracker.upgrade_preview(net, notes, query.get("last") == "1")
            self._json(200 if result["ok"] else 400 if result.get("refused") else 502, result)
        elif path == "/api/setup_log":
            self._json(200, tracker.setup_page(unquote(self._query().get("net", ""))))
        elif path == "/api/setups/compare":
            query = self._query()
            result = tracker.compare_setups(query.get("id", ""), query.get("to", ""))
            self._json(200 if result["ok"] else 400 if result.get("refused") else 502, result)
        elif path == "/api/put_back":
            query = self._query()
            result = tracker.put_back_plan(
                unquote(query.get("ieee", "")).lower(), query.get("again") == "1", query.get("snap", "")
            )
            self._json(200 if result["ok"] else 400, result)
        elif path == "/api/group/rooms":
            result = tracker.group_rooms(unquote(self._query().get("instance", "")))
            self._json(200 if result["ok"] else 400, result)
        elif path == "/api/zha/groupable":
            result = main.zha_network.groupable(unquote(self._query().get("group", "")))
            self._json(200 if result["ok"] else 400 if result.get("refused") else 502, result)
        elif path == "/api/parents":
            query = self._query()
            result = tracker.parent_history(unquote(query.get("ieee", "")))
            if result is None:
                self._json(400, {"error": "Unknown device"})
            else:
                self._json(200, result)
        elif path == "/api/messages":
            query = self._query()
            ieee = unquote(query.get("ieee", "")).lower()
            messages = tracker.recent_messages(ieee) if IEEE_RE.match(ieee) else None
            if messages is None:
                self._json(404, {"error": "Unknown device"})
            else:
                self._json(200, {"ieee": ieee, "messages": messages, "now": time.time()})
        elif path == "/api/z2m_log":
            # ?ieee= for one device, ?net= for a whole network.
            query = self._query()
            ieee = unquote(query.get("ieee", "")).lower()
            lines = tracker.z2m_log(unquote_plus(query.get("net", "")), ieee or None)
            if lines is None:
                self._json(404, {"error": "Unknown device or network"})
            else:
                self._json(200, {"lines": lines, "now": time.time()})
        elif path == "/api/helper_report":
            # Text to share, about one device (?ieee=) or a whole network (?net=). It is only shown, never sent.
            query = self._query()
            env = feedback_environment() if view is None else {"app_version": VERSION}
            text = tracker.helper_report(
                env,
                feedback_hosts() if view is None else [],
                ieee=unquote(query.get("ieee", "")),
                instance=unquote_plus(query.get("net", "")),
            )
            if text is None:
                self._json(404, {"error": "Unknown device or network"})
            else:
                self._json(200, {"markdown": text})
        elif path == "/api/guide":
            # Help me fix this: the steps to try for one device (guided_fix.py).
            guide = tracker.guided_fix(unquote(self._query().get("ieee", "")))
            if guide is None:
                self._json(404, {"error": "Unknown device"})
            else:
                self._json(200, guide)
        elif path == "/api/guide/check":
            # What changed since a step was shown. The page sends back the state it was shown with.
            query = self._query()
            base = {key: query_number(query.get(key)) for key in ("seen", "signal", "level", "offline")}
            watch = [unquote(x) for x in query.get("watch", "").split(",") if x][:12]
            result = tracker.guided_fix_check(unquote(query.get("ieee", "")), query.get("check"), base, watch)
            if result is None:
                self._json(404, {"error": "Unknown device"})
            else:
                self._json(200, result)
        elif path == "/api/device_settings":
            # The settings one device can give to others of its model, with what those have now.
            ieee = unquote(self._query().get("ieee", "")).lower()
            preview = tracker.copy_preview(ieee) if IEEE_RE.match(ieee) else None
            if preview is None:
                self._json(404, {"error": "Unknown device"})
            else:
                self._json(200, preview)
        elif path == "/api/bt_coverage":
            # Bluetooth coverage per room and proxy advice (bt_coverage.py).
            found = tracker.bt_coverage_view()
            if found is None:
                self._json(404, {"error": "Bluetooth is not read"})
            else:
                self._json(200, found)
        elif path == "/api/removal":
            # The unplug test of one router (router_removal.py).
            ieee = unquote(self._query().get("ieee", "")).lower()
            found = tracker.removal_view(ieee) if IEEE_RE.match(ieee) else None
            if found is None:
                self._json(404, {"error": "Not a router of a Zigbee network"})
            else:
                self._json(200, found)
        elif path == "/api/walk":
            # The walk test (walk_test.py): the running one, the kept ones and the devices to choose from.
            self._json(200, tracker.walk_view())
        elif path == "/api/migration":
            # The move between ZHA and Zigbee2MQTT (migration.py).
            self._json(200, tracker.migration_view())
        elif path == "/api/network_change":
            # The check before a new channel or coordinator, and who came back after it (network_change.py).
            query = self._query()
            found = tracker.net_change_view(unquote(query.get("net", "")), query.get("kind", ""))
            if found is None:
                self._json(404, {"error": "Not a Zigbee network"})
            else:
                self._json(200, found)
        elif path == "/api/signal_marks":
            # The interference log for one network (signal_marks.py).
            found = tracker.signal_marks_view(unquote_plus(self._query().get("net", "")))
            if found is None:
                self._json(400, {"error": "Unknown network"})
            else:
                self._json(200, found)
        elif path == "/api/stand_in":
            # The readings of a device and the devices that could stand in for each.
            ieee = unquote(self._query().get("ieee", "")).lower()
            choices = tracker.stand_in_choices(ieee) if IEEE_RE.match(ieee) else None
            if choices is None:
                self._json(404, {"error": "Unknown device"})
            else:
                self._json(200, choices)
        elif path == "/api/battery_cells":
            # Where one numbered cell has been.
            found = tracker.cell_history(self._query().get("id", ""))
            self._json(200 if found else 404, found or {"error": "That cell isn't there any more"})
        elif path == "/api/report_pattern":
            ieee = unquote(self._query().get("ieee", "")).lower()
            pattern = tracker.report_pattern(ieee) if IEEE_RE.match(ieee) else None
            if pattern is None:
                self._json(404, {"error": "Unknown device"})
            else:
                self._json(200, pattern)
        elif path == "/api/metrics":
            query = self._query()
            ieee = unquote(query.get("ieee", ""))
            result = metrics.history(ieee, query.get("range", "")) if ieee else None
            if result is None:
                self._json(400, {"error": "Unknown device or range"})
            else:
                if view is None:
                    result["marks"] = tracker.chart_marks(result["start"], result["end"])
                self._json(200, result)
        elif path == "/api/backup":
            stamp = datetime.now().strftime("%Y-%m-%d")
            self._send(
                200,
                tracker.backup(),
                "application/json",
                {"Content-Disposition": f'attachment; filename="zigbee-tracker-backup-{stamp}.json"'},
            )
        elif path == "/api/settings_file":
            stamp = datetime.now().strftime("%Y-%m-%d")
            content = settings_file.build(
                options,
                SETTINGS,
                tracker.settings_export(),
                datetime.now(timezone.utc).isoformat(timespec="seconds"),
                VERSION,
            )
            self._send(
                200,
                json.dumps(content, ensure_ascii=False, indent=1).encode("utf-8"),
                "application/json",
                {"Content-Disposition": f'attachment; filename="shepherd-settings-{stamp}.json"'},
            )
        elif path == "/api/coordinator_backup":
            query = self._query()
            # HA ingress re-encodes a space as "+"; a base topic can't hold a real "+" (an MQTT wildcard).
            net, copy_id = unquote_plus(query.get("net", "")), unquote(query.get("id", ""))
            found = tracker.backup_history.path(net, copy_id) if net in base_topics else None
            if not found:
                self._json(404, {"error": "No such backup copy"})
            else:
                with open(found, "rb") as handle:
                    body = handle.read()
                name = re.sub(r"[^A-Za-z0-9_-]", "_", net)
                stamp = re.sub(r"[^A-Za-z0-9_-]", "_", copy_id)
                self._send(
                    200,
                    body,
                    "application/json",
                    {"Content-Disposition": f'attachment; filename="coordinator_backup-{name}-{stamp}.json"'},
                )
        elif path == "/api/floorplan/image":
            found = tracker.floorplan_image(unquote(self._query().get("floor", "")))
            if found is None:
                self._json(404, {"error": "No such floor image"})
            else:
                self._send(200, found[0], found[1], {"Content-Security-Policy": "default-src 'none'; sandbox"})
        elif path == "/api/photo":
            # One device's photo. Each new photo has another address (v), so a browser may keep it a while.
            found = tracker.photo_file(unquote(self._query().get("ieee", "")))
            if found is None:
                self._json(404, {"error": "This device has no photo"})
            else:
                headers = {
                    "Cache-Control": "private, max-age=3600",
                    "Content-Security-Policy": "default-src 'none'; sandbox",
                    "Cross-Origin-Resource-Policy": "same-origin",
                }
                self._send(200, found, "image/jpeg", headers)
        elif path == "/api/floorplan/timeline":
            result = tracker.floorplan_timeline(unquote(self._query().get("floor", "")), time.time())
            if result is None:
                self._json(404, {"error": "Unknown floor"})
            else:
                self._json(200, result)
        elif path == "/api/areas":
            try:
                self._json(200, {"areas": home_assistant.list_areas(), "floors": home_assistant.list_floors()})
            except Exception as err:  # noqa: BLE001 - report HA errors to the caller
                self._json(502, {"error": str(err)})
        elif path == "/api/ha/leftovers":
            try:
                found = refresh_leftovers(usage=True)
            except Exception as err:  # noqa: BLE001 - report HA errors to the caller
                self._json(502, {"error": str(err)})
            else:
                self._json(200, {"ready": found is not None, "leftovers": found or []})
        elif path == "/api/other_homes":
            self._json(200, homes_payload())
        elif path == "/api/storage":
            self._json(200, storage_payload())
        elif path == "/api/storage/plan":
            group = self._query().get("group", "")
            if group not in disk_usage.TRIMMABLE:
                self._json(400, {"error": "Unknown data group"})
            else:
                self._json(200, {"group": group, "plans": {str(d): p for d, p in storage_plan(group).items()}})
        elif path == "/api/retained":
            self._json(200, tracker.retained_payload())
        elif path == "/api/broker":
            # The demo home has no broker: the same answer as with broker statistics switched off.
            self._json(200, broker_stats.snapshot(view is None and bool(options.get("broker_stats", True))))
        elif path == "/api/goals":
            # The reliability goals (reliability_goals.py) and the groups one can be set for.
            self._json(200, tracker.goals_view())
        elif path == "/api/review":
            query = self._query()
            with tracker.lock:
                result = review.build(
                    tracker.data, query.get("period", "month"), time.time(), tracker.local_tz, query.get("year")
                )
            if result is None:
                self._json(400, {"error": "Unknown period"})
            else:
                self._json(200, result)
        elif path == "/api/export.csv":
            stamp = datetime.now().strftime("%Y-%m-%d")
            self._send(
                200,
                tracker.export_csv(),
                "text/csv; charset=utf-8",
                {"Content-Disposition": f'attachment; filename="zigbee-devices-{stamp}.csv"'},
            )
        else:
            self.send_error(404)

    def do_POST(self) -> None:  # noqa: N802 - http.server naming
        if STANDALONE and self.path.split("?", 1)[0] == "/login":
            self._login()
            return
        if not self._allowed() or self._cross_site():
            return
        path = self.path.split("?", 1)[0]
        # Demo mode: the page can change nothing. Decided here, before any route is looked at, so a
        # route added later is refused too. Only the demo switch itself gets through. The integration
        # (which sends the API token) never sees the demo and keeps working on the real tracker.
        if _demo[0] is not None and not self._integration() and demo.refuses_post(path):
            self._json(409, {"ok": False, "error": demo.REFUSED})
            return
        if path == "/api/restore":
            try:
                too_large = int(self.headers.get("Content-Length") or 0) > RESTORE_LIMIT
            except ValueError:
                too_large = False
            if too_large:
                error = f"The backup file is too large ({RESTORE_LIMIT // 1_000_000} MB at most)"
                self._json(413, {"ok": False, "error": error})
                return
            payload = self._body(limit=RESTORE_LIMIT)
            try:
                result = tracker.restore(payload)
            except Exception as err:  # noqa: BLE001 - report restore errors to the caller
                _LOGGER.exception("Restore failed")
                result = {"ok": False, "error": str(err)}
            if result.get("ok"):
                threading.Thread(target=discovery.sync, kwargs={"force": True}, daemon=True).start()
            self._json(200 if result["ok"] else 400, result)
            return
        limit = SETTINGS_FILE_BODY if path in SETTINGS_FILE_PATHS else BODY_LIMITS.get(path, 100_000)
        if path in SETTINGS_FILE_PATHS or path == device_photo.UPLOAD_PATH:
            try:
                too_large = int(self.headers.get("Content-Length") or 0) > limit
            except ValueError:
                too_large = False
            if too_large:
                error = f"The settings file is too large ({settings_file.MAX_BYTES // 1_000_000} MB at most)"
                if path == device_photo.UPLOAD_PATH:
                    error = device_photo.TOO_LARGE
                self._json(413, {"ok": False, "error": error})
                return
        body = self._body(limit)
        ieee = str(body.get("ieee") or "")
        # Actions that go through Zigbee2MQTT: not without it, nor for a device on the ZHA network.
        # ZHA devices have some of them through Home Assistant, and Matter devices the ping (zha.py).
        # Z-Wave nodes have a ping and updates too, when that is allowed.
        network = tracker.instance_of(ieee)
        via_ha = sources.via_ha(network)
        if path_blocked(path, stack, network, tracker.base_topics) and not zwave_takes(
            path, network, via_ha, zwave_control.allowed
        ):
            self._json(409, {"ok": False, "error": "Only for Zigbee2MQTT devices"})
            return
        route = POST_ROUTES.get(path)
        if route is None:
            self.send_error(404)
            return
        try:
            status, result = route(body, ieee)
        except Exception as err:  # noqa: BLE001 - report errors to the caller
            _LOGGER.exception("API %s failed", path)
            status, result = 500, {"ok": False, "error": str(err)}
        self._json(status, result)
