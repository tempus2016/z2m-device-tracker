"""Places Shepherd posts alerts to by itself, without Home Assistant: a webhook, ntfy and Telegram.

Home Assistant's notify service stays the main way out. These places get the same alerts, summaries
and test message, after the same rules (quiet hours, pause, mute, repeat), so the Docker image with no
Home Assistant, or an app whose Home Assistant is down, can still tell someone.

Options (flat, like every other option; the page saves them through /api/settings)
---------------------------------------------------------------------------------
webhook_enabled, webhook_url, webhook_secret      JSON POST; the secret goes in the X-Shepherd-Secret header
ntfy_enabled, ntfy_url, ntfy_topic, ntfy_token    ntfy's JSON publish; the token is sent as a Bearer token
telegram_enabled, telegram_chat_id, telegram_token   the Bot API's sendMessage, plain text

SECRETS never go back to the page, a snapshot or a log line. A webhook address counts as one: with
Discord or Slack the address is the whole credential. The page gets "saved" flags and the address
cut down to its host (status()).

The functions that check a value or build a request are pure, so they are tested without a network.
Sending happens on this module's own threads: a slow or dead server never holds up the MQTT thread, a
web request or the Home Assistant channels. Each place has its own queue and worker, so one place
that hangs can't hold up the others, and each request has a deadline for the whole of it (DEADLINE):
TIMEOUT only limits one read, which a server that drips a byte now and then would never reach.
Redirects are not followed, so a secret header is never passed on to another host.
"""

from __future__ import annotations

import http
import http.client
import json
import logging
import os
import queue
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

_LOGGER = logging.getLogger("z2m_tracker.outbound")

PLACES = ("webhook", "ntfy", "telegram")
LABELS = {"webhook": "Webhook", "ntfy": "ntfy", "telegram": "Telegram"}

DEFAULTS: dict[str, Any] = {
    "webhook_enabled": False,
    "webhook_url": "",
    "webhook_secret": "",
    "ntfy_enabled": False,
    "ntfy_url": "https://ntfy.sh",
    "ntfy_topic": "",
    "ntfy_token": "",
    "telegram_enabled": False,
    "telegram_chat_id": "",
    "telegram_token": "",
}
OPTION_KEYS = frozenset(DEFAULTS)
SECRETS = frozenset({"webhook_url", "webhook_secret", "ntfy_token", "telegram_token"})

TIMEOUT = 10
# The longest one request may take from start to finish, however slowly the answer drips in.
DEADLINE = 15
MAX_URL = 500
MAX_SECRET = 256
MAX_TITLE = 250
MAX_MESSAGE = 3500
MAX_ERROR = 200
QUEUE_SIZE = 100
SECRET_HEADER = "X-Shepherd-Secret"
TELEGRAM_API = "https://api.telegram.org"
USER_AGENT = "Shepherd"

_CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f  ]")
_TOPIC = re.compile(r"[A-Za-z0-9_-]{1,64}")
_CHAT_ID = re.compile(r"-?\d{1,20}|@[A-Za-z0-9_]{5,32}")
_BOT_TOKEN = re.compile(r"\d{5,15}:[A-Za-z0-9_-]{20,80}")
# A bot token wherever it turns up, such as in the address inside an error message.
_BOT_IN_TEXT = re.compile(r"bot\d{5,15}:[A-Za-z0-9_-]{5,}")


# ------------------------------------------------------------------ checking


def clean_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    raise ValueError("must be true or false")


def clean_url(value: Any) -> str:
    """An http(s) address with no login in it, or "" for none. The message never repeats the value."""
    value = str(value or "").strip()
    if not value:
        return ""
    if len(value) > MAX_URL:
        raise ValueError(f"the address is too long ({MAX_URL} characters at most)")
    if _CONTROL.search(value) or any(c.isspace() for c in value) or "\\" in value:
        raise ValueError("the address has a space, a line break or another character it can't have")
    if not value.isascii():
        raise ValueError("the address may only have plain ASCII characters")
    try:
        parts = urllib.parse.urlsplit(value)
        host, _ = parts.hostname, parts.port
    except ValueError:
        raise ValueError("this is not a valid address") from None
    if parts.scheme not in ("http", "https"):
        raise ValueError("the address must start with http:// or https://")
    if not host:
        raise ValueError("the address has no host name")
    if parts.username is not None or parts.password is not None or "@" in parts.netloc:
        raise ValueError("the address must not have a user name or password in it")
    if parts.fragment:
        raise ValueError("the address must not have a # part")
    return value


def clean_server(value: Any) -> str:
    """An ntfy server: an address with no query, the last slash left off."""
    value = clean_url(value).rstrip("/")
    if "?" in value:
        raise ValueError("the server address must not have a ? part")
    return value


def clean_secret(value: Any) -> str:
    """A value sent in a request header: printable ASCII only, so it can never start a new header."""
    if not isinstance(value, str) and value is not None:
        raise ValueError("must be text")
    value = (value or "").strip()
    if len(value) > MAX_SECRET:
        raise ValueError(f"too long ({MAX_SECRET} characters at most)")
    if not re.fullmatch(r"[\x20-\x7e]*", value):
        raise ValueError("only plain ASCII characters, with no line breaks")
    return value


def clean_bearer(value: Any) -> str:
    value = clean_secret(value)
    if " " in value:
        raise ValueError("an access token has no spaces")
    return value


def clean_topic(value: Any) -> str:
    value = str(value or "").strip()
    if value and not _TOPIC.fullmatch(value):
        raise ValueError("a topic is up to 64 letters, digits, - and _")
    return value


def clean_chat_id(value: Any) -> str:
    value = str(value if value is not None else "").strip()
    if value and not _CHAT_ID.fullmatch(value):
        raise ValueError("enter a chat id (a number, negative for a group) or a channel name like @mychannel")
    return value


def clean_bot_token(value: Any) -> str:
    value = str(value or "").strip()
    if value and not _BOT_TOKEN.fullmatch(value):
        raise ValueError("this doesn't look like a bot token from BotFather (digits, a colon, then letters)")
    return value


VALIDATORS = {
    "webhook_enabled": clean_bool,
    "webhook_url": clean_url,
    "webhook_secret": clean_secret,
    "ntfy_enabled": clean_bool,
    "ntfy_url": clean_server,
    "ntfy_topic": clean_topic,
    "ntfy_token": clean_bearer,
    "telegram_enabled": clean_bool,
    "telegram_chat_id": clean_chat_id,
    "telegram_token": clean_bot_token,
}


def clean_loaded(options: dict) -> None:
    """Check the values read from the options file, in place. A bad one goes back to its default; the
    log names the option and the reason, never the value."""
    for key, check in VALIDATORS.items():
        try:
            options[key] = check(options.get(key, DEFAULTS[key]))
        except ValueError as err:
            _LOGGER.warning("Ignoring %s: %s", key, err)
            options[key] = DEFAULTS[key]


def _text(options: dict, key: str) -> str:
    value = options.get(key)
    return value if isinstance(value, str) else ""


def ready(place: str, options: dict) -> bool:
    """True when the place has everything it needs to send (switched on or not)."""
    if place == "webhook":
        return bool(_text(options, "webhook_url"))
    if place == "ntfy":
        return bool(_text(options, "ntfy_url") and _text(options, "ntfy_topic"))
    if place == "telegram":
        return bool(_text(options, "telegram_chat_id") and _text(options, "telegram_token"))
    return False


def active(options: dict) -> list[str]:
    """The places that are switched on and set up."""
    return [p for p in PLACES if options.get(f"{p}_enabled") is True and ready(p, options)]


def mask_url(url: str) -> str:
    """The address cut down to scheme and host, for the page: the path may be the credential."""
    try:
        parts = urllib.parse.urlsplit(url or "")
        host = parts.hostname or ""
        port = parts.port
    except ValueError:
        return ""
    if not host or parts.scheme not in ("http", "https"):
        return ""
    if ":" in host:
        host = f"[{host}]"
    rest = "/…" if parts.path.strip("/") or parts.query else ""
    return f"{parts.scheme}://{host}{f':{port}' if port else ''}{rest}"


# ------------------------------------------------------------------ building


def _plain(value: Any, limit: int) -> str:
    """Text for a message: no control characters except line breaks and tabs, cut to a length."""
    text = re.sub(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]", "", str(value or ""))
    return text if len(text) <= limit else text[: limit - 1] + "…"


def alert_event(data: dict, now: float | None = None) -> dict:
    """The message for the places, from what the alert path sends to Home Assistant's event."""
    kind = str(data.get("kind") or "")
    event = {"test": "test", "digest": "summary", "summary": "summary"}.get(kind, "alert")
    stamp = datetime.fromtimestamp(time.time() if now is None else now, tz=timezone.utc)
    out: dict[str, Any] = {
        "event": event,
        "title": _plain(data.get("title"), MAX_TITLE),
        "message": _plain(data.get("message"), MAX_MESSAGE),
        "time": stamp.isoformat(timespec="seconds").replace("+00:00", "Z"),
    }
    if event == "alert":
        out["check"] = kind
        if data.get("ieee"):
            out["device"] = _plain(data.get("name") or data["ieee"], MAX_TITLE)
            out["ieee"] = str(data["ieee"])[:64]
        if data.get("network"):
            out["network"] = _plain(data["network"], MAX_TITLE)
        out["critical"] = bool(data.get("critical"))
        if data.get("escalated"):
            out["escalated"] = True
    return out


def summary_event(title: str, message: str, now: float | None = None) -> dict:
    return alert_event({"kind": "summary", "title": title, "message": message}, now)


def test_event(now: float | None = None) -> dict:
    return alert_event(
        {"kind": "test", "title": "Shepherd test", "message": "Notifications from Shepherd are working."}, now
    )


@dataclass(frozen=True)
class Request:
    """One POST, ready to send. `secrets` are the values an error message must not show."""

    place: str
    url: str
    headers: dict[str, str]
    body: bytes
    secrets: tuple[str, ...] = ()


def _json(payload: dict) -> bytes:
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


_JSON_HEADERS = {"Content-Type": "application/json; charset=utf-8", "User-Agent": USER_AGENT}


def build_webhook(options: dict, event: dict) -> Request:
    url = clean_url(options.get("webhook_url"))
    secret = clean_secret(options.get("webhook_secret"))
    if not url:
        raise ValueError("no address set")
    headers = dict(_JSON_HEADERS)
    if secret:
        headers[SECRET_HEADER] = secret
    return Request("webhook", url, headers, _json(event), tuple(s for s in (secret, url) if s))


def build_ntfy(options: dict, event: dict) -> Request:
    """ntfy's JSON publish (a POST to the server's root): the title is in the body, so no text from
    a device name ever reaches a header."""
    server = clean_server(options.get("ntfy_url"))
    topic = clean_topic(options.get("ntfy_topic"))
    token = clean_bearer(options.get("ntfy_token"))
    if not server or not topic:
        raise ValueError("no server or topic set")
    payload: dict[str, Any] = {"topic": topic, "title": event.get("title") or "", "message": event.get("message") or ""}
    if event.get("critical"):
        payload["priority"] = 5
    elif event.get("event") == "summary":
        payload["priority"] = 2
    headers = dict(_JSON_HEADERS)
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return Request("ntfy", f"{server}/", headers, _json(payload), (token,) if token else ())


def build_telegram(options: dict, event: dict) -> Request:
    """sendMessage with plain text (no parse_mode), so a device name can't add a link or formatting."""
    token = clean_bot_token(options.get("telegram_token"))
    chat = clean_chat_id(options.get("telegram_chat_id"))
    if not token or not chat:
        raise ValueError("no bot token or chat id set")
    text = "\n\n".join(part for part in (event.get("title"), event.get("message")) if part)
    payload = {"chat_id": chat, "text": _plain(text, 4000), "disable_web_page_preview": True}
    return Request("telegram", f"{TELEGRAM_API}/bot{token}/sendMessage", dict(_JSON_HEADERS), _json(payload), (token,))


_BUILDERS = {"webhook": build_webhook, "ntfy": build_ntfy, "telegram": build_telegram}


def build(place: str, options: dict, event: dict) -> Request:
    return _BUILDERS[place](options, event)


# ------------------------------------------------------------------ sending


def scrub(text: Any, secrets: tuple[str, ...] = ()) -> str:
    """An error message that is safe to show and to log: no secret, no control characters, one line."""
    out = str(text)
    for secret in sorted((s for s in secrets if s), key=len, reverse=True):
        out = out.replace(secret, "***")
        out = out.replace(urllib.parse.quote(secret, safe=""), "***")
    out = _BOT_IN_TEXT.sub("bot***", out)
    out = " ".join(_CONTROL.sub(" ", out).split())
    return out if len(out) <= MAX_ERROR else out[: MAX_ERROR - 1] + "…"


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """A redirect is an error: the secret header and the message stay with the host that was typed."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: ANN001, ARG002 - urllib's signature
        return None


# No proxy from the environment either: the request goes where the address says.
OPENER = urllib.request.build_opener(_NoRedirect, urllib.request.ProxyHandler({}))


def _telegram_reason(err: urllib.error.HTTPError) -> str:
    """Telegram says what was wrong in the body ("Bad Request: chat not found")."""
    try:
        detail = json.loads(err.read(2048) or b"{}").get("description")
    except (OSError, ValueError, AttributeError):
        return ""
    return detail if isinstance(detail, str) else ""


def _status_text(code: Any) -> str:
    """ "HTTP 403 Forbidden", with the standard words for the code: what the server chose to call it
    is its own text, and is not shown."""
    try:
        return f"HTTP {int(code)} {http.HTTPStatus(int(code)).phrase}"
    except (TypeError, ValueError):
        return f"HTTP {int(code)}" if isinstance(code, int) else "HTTP error"


def send(request: Request, opener: Any = None, timeout: float = TIMEOUT) -> tuple[bool, str]:
    """POST the request. Returns (delivered, text), text being "delivered" or the error to show.
    Never raises, and the text never has a secret in it."""
    try:
        http_request = urllib.request.Request(  # noqa: S310 - the scheme was checked: http or https only
            request.url, data=request.body, method="POST", headers=request.headers
        )
        with (opener or OPENER).open(http_request, timeout=timeout) as response:
            response.read(1024)
            status = int(getattr(response, "status", 200) or 200)
        if 200 <= status < 300:
            return True, "delivered"
        return False, _status_text(status)
    except urllib.error.HTTPError as err:
        text = _status_text(err.code)
        if 300 <= err.code < 400:
            text += " (redirects are not followed: enter the final address)"
        elif request.place == "telegram":
            detail = _telegram_reason(err)
            if detail and f"HTTP {err.code} {detail}".lower() != text.lower():
                text += f": {detail}"
        return False, scrub(text, request.secrets)
    except urllib.error.URLError as err:
        if isinstance(err.reason, TimeoutError):
            return False, f"No answer within {int(timeout)} s"
        return False, scrub(f"Couldn't connect: {err.reason}", request.secrets)
    except TimeoutError:
        return False, f"No answer within {int(timeout)} s"
    except (OSError, ValueError, http.client.HTTPException) as err:
        return False, scrub(f"Couldn't send: {err or type(err).__name__}", request.secrets)
    except Exception as err:  # noqa: BLE001 - a place that fails in a new way must not stop the others
        return False, scrub(f"Couldn't send: {type(err).__name__}", request.secrets)


def _stamp(now: float) -> str:
    return datetime.fromtimestamp(now, tz=timezone.utc).isoformat(timespec="seconds")


def clean_results(value: Any) -> dict[str, dict]:
    """The last result per place from the saved file; anything malformed is dropped."""
    out: dict[str, dict] = {}
    if not isinstance(value, dict):
        return out
    for place in PLACES:
        item = value.get(place)
        if (
            isinstance(item, dict)
            and isinstance(item.get("at"), str)
            and len(item["at"]) <= 40
            and isinstance(item.get("ok"), bool)
            and isinstance(item.get("text"), str)
        ):
            out[place] = {"at": item["at"], "ok": item["ok"], "text": scrub(item["text"])}
    return out


class Outbound:
    """Queues messages for the places and sends them, each place on its own worker thread.

    `options` is the app's live options dict. `path` is where the last result of each place is kept
    (no secret is ever written there). `start=False` leaves the workers off, for tests: call drain().

    A request that has no answer after `deadline` seconds is given up: the place's result says so and
    its worker moves on. The thread still stuck in that request can't be stopped, so it is left to
    end by itself, and until it has, that place sends nothing new (its messages fail at once). So
    there is never more than one request in flight per place, however long a server hangs.
    """

    def __init__(
        self,
        options: dict,
        path: str | None = None,
        opener: Any = None,
        clock: Any = time.time,
        start: bool = True,
        deadline: float = DEADLINE,
    ) -> None:
        self.options = options
        self.path = path
        self.opener = opener
        self.clock = clock
        self.lock = threading.Lock()
        self.deadline = deadline
        self.queues: dict[str, queue.Queue] = {place: queue.Queue(maxsize=QUEUE_SIZE) for place in PLACES}
        # Per place: the thread of a request that was given up and hasn't ended yet.
        self._stuck: dict[str, threading.Thread] = {}
        self.results: dict[str, dict] = self._load()
        if start:
            for place in PLACES:
                threading.Thread(target=self._worker, args=(place,), name=f"outbound-{place}", daemon=True).start()

    # -------------------------------------------------------------- results

    def _load(self) -> dict[str, dict]:
        if not self.path:
            return {}
        try:
            with open(self.path, encoding="utf-8") as handle:
                return clean_results(json.load(handle))
        except (OSError, ValueError):
            return {}

    def _save(self) -> None:
        if not self.path:
            return
        tmp = f"{self.path}.tmp"
        try:
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(self.results, handle)
            os.replace(tmp, self.path)
        except OSError as err:
            _LOGGER.debug("Couldn't save the last results: %s", err)

    def record(self, place: str, ok: bool, text: str) -> dict:
        result = {"at": _stamp(self.clock()), "ok": bool(ok), "text": scrub(text)}
        with self.lock:
            self.results[place] = result
            self._save()
        return result

    def status(self) -> dict:
        """What the page gets: switches, the fields that are safe to show, "saved" flags, last results."""
        options = self.options
        with self.lock:
            last = {place: dict(self.results[place]) if place in self.results else None for place in PLACES}
        return {
            "webhook": {
                "enabled": options.get("webhook_enabled") is True,
                "ready": ready("webhook", options),
                "url": mask_url(_text(options, "webhook_url")),
                "secret_saved": bool(_text(options, "webhook_secret")),
                "last": last["webhook"],
            },
            "ntfy": {
                "enabled": options.get("ntfy_enabled") is True,
                "ready": ready("ntfy", options),
                "url": _text(options, "ntfy_url"),
                "topic": _text(options, "ntfy_topic"),
                "token_saved": bool(_text(options, "ntfy_token")),
                "last": last["ntfy"],
            },
            "telegram": {
                "enabled": options.get("telegram_enabled") is True,
                "ready": ready("telegram", options),
                "chat_id": _text(options, "telegram_chat_id"),
                "token_saved": bool(_text(options, "telegram_token")),
                "last": last["telegram"],
            },
        }

    # -------------------------------------------------------------- sending

    def labels(self) -> list[str]:
        """The names of the places an alert goes to now, for "Test sent to ..."."""
        return [LABELS[p] for p in active(self.options)]

    def publish(self, event: dict) -> list[str]:
        """Queue the message for every place that is switched on and set up. Returns those places.
        Never raises and never waits: the caller is the alert path."""
        queued = []
        try:
            for place in active(self.options):
                if self._queue(place, event, None):
                    queued.append(place)
        except Exception:  # noqa: BLE001 - the Home Assistant channels still get the alert
            _LOGGER.exception("Queueing a message for the places failed")
        return queued

    def _queue(self, place: str, event: dict, done: dict | None) -> bool:
        try:
            request = build(place, self.options, event)
        except ValueError as err:
            self.record(place, False, f"Not sent: {err}")
            return False
        try:
            self.queues[place].put_nowait((request, done))
        except queue.Full:
            _LOGGER.warning("%s: too many messages waiting, this one is not sent", LABELS[place])
            self.record(place, False, "Not sent: too many messages waiting")
            return False
        return True

    def test(self, place: str, wait: float = DEADLINE + 3) -> dict:
        """Send the test message to one place, switched on or not, and wait for its result.
        Returns {"ok", "text", "at"}; "pending" is set when the answer didn't come in time."""
        if place not in PLACES:
            return {"ok": False, "text": "Unknown place"}
        if not ready(place, self.options):
            return {"ok": False, "text": "Not set up yet"}
        done: dict = {"event": threading.Event(), "result": None}
        if not self._queue(place, test_event(self.clock()), done):
            with self.lock:
                return dict(self.results.get(place) or {"ok": False, "text": "Not sent"})
        if not done["event"].wait(wait):
            return {"ok": False, "pending": True, "text": "Still sending"}
        return dict(done["result"])

    def in_flight(self, place: str) -> bool:
        """True while a request to the place that was given up is still stuck."""
        helper = self._stuck.get(place)
        return helper is not None and helper.is_alive()

    def _send_within(self, request: Request) -> tuple[bool, str]:
        """send(), but back within the deadline whatever the server does. Only the place's worker
        calls this, so the place has one request in flight at most."""
        place = request.place
        if self.in_flight(place):
            return False, "Not sent: the last message is still waiting for an answer"
        self._stuck.pop(place, None)
        box: list[tuple[bool, str]] = []
        helper = threading.Thread(
            target=lambda: box.append(send(request, self.opener)), name=f"outbound-{place}-send", daemon=True
        )
        helper.start()
        helper.join(self.deadline)
        if helper.is_alive():
            self._stuck[place] = helper
            return False, f"No answer within {self.deadline:g} s"
        return box[0] if box else (False, "Couldn't send")

    def _deliver(self, request: Request, done: dict | None) -> None:
        ok, text = self._send_within(request)
        result = self.record(request.place, ok, text)
        if ok:
            _LOGGER.info("%s: delivered", LABELS[request.place])
        else:
            _LOGGER.warning("%s: not delivered: %s", LABELS[request.place], result["text"])
        if done is not None:
            done["result"] = result
            done["event"].set()

    def drain(self) -> int:
        """Send everything that is waiting, on the calling thread (tests)."""
        sent = 0
        for place in PLACES:
            while True:
                try:
                    request, done = self.queues[place].get_nowait()
                except queue.Empty:
                    break
                self._deliver(request, done)
                sent += 1
        return sent

    def _worker(self, place: str) -> None:
        while True:
            request, done = self.queues[place].get()
            try:
                self._deliver(request, done)
            except Exception:  # noqa: BLE001 - never let one failure stop the worker
                _LOGGER.exception("Sending to %s failed", LABELS[place])
                if done is not None:
                    done["result"] = {"ok": False, "text": "Couldn't send"}
                    done["event"].set()
