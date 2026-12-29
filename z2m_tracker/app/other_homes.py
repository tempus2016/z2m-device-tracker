"""Other homes: reads the small summary another Shepherd shares (home_summary.py).

The user adds a home with its address and the token made there. Every INTERVAL the summary is fetched;
nothing is sent while no home is added. The answers are kept in memory only.

A request goes out only when all of this holds
----------------------------------------------
- The address is http or https, with no login, query or # part in it, and came from the user's own setup.
- No address the name stands for is this machine, link-local, or on Supervisor's network. The check runs
  on the resolved addresses, before every fetch, and the connection is made to the very address that was
  checked, so a name can't point elsewhere a moment later. Private addresses are fine: a VPN is the
  usual way to another home.
- With plain http to a public address, only after the user agreed (allow_http): the token could be read
  on the way.

One request has DEADLINE seconds from connecting to the last byte, however slowly the answer drips in. No redirect
is followed, no proxy is used, the answer has a size limit, and clean_summary() takes only the fields it
knows with the types they should have. What went wrong is a short code from CODES: no text from the
other side is shown or logged. The token is sent in a header, never in the address, and never leaves this module.
"""

from __future__ import annotations

import http.client
import ipaddress
import json
import logging
import math
import re
import secrets
import socket
import ssl
import threading
import time
from collections.abc import Callable
from typing import Any
from urllib.parse import urlsplit

import outbound
from home_summary import CHECK_RE, FORMAT, MAX_PROBLEMS, PATH, TOKEN_RE, plain_name, write_private

_LOGGER = logging.getLogger("z2m_tracker")

MAX_HOMES = 5
MAX_NAME = 60
INTERVAL = 15 * 60
# A summary older than this is marked old, even when the last try was fine.
STALE_AFTER = 2 * INTERVAL + 60
DEADLINE = 10.0
MAX_BYTES = 64 * 1024
MAX_COUNT = 100_000
# "Check now" waits this long between two tries.
CHECK_COOLDOWN = 10
# How long a home must have been silent before the optional alert.
ALERT_AFTER = 3600

CODES = frozenset(
    {
        "dns",  # the name can't be found
        "address",  # the address is this machine or Home Assistant's own network
        "insecure",  # plain http to a public address, not agreed to
        "connect",
        "timeout",
        "tls",  # the certificate can't be trusted, or no TLS at all
        "token",  # 401 or 403
        "busy",  # 429
        "redirect",
        "status",  # any other HTTP status
        "large",
        "answer",  # not a summary
    }
)
# The home gave no answer at all. The others mean something there did answer.
NO_ANSWER = frozenset({"dns", "connect", "timeout"})

# Supervisor's own network (hassio): Supervisor, Home Assistant and the other apps. From Supervisor's const.py.
_REFUSED_NETS = tuple(
    ipaddress.ip_network(net) for net in ("0.0.0.0/8", "172.30.32.0/23", "fd0c:ac1e:2100::/48", "fec0::/10")
)
_NAT64 = ipaddress.ip_network("64:ff9b::/96")
_REFUSED_NAMES = frozenset({"localhost", "supervisor", "hassio", "homeassistant"})


class ReadError(Exception):
    """A fetch that gave no summary; `code` is one of CODES."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


# ------------------------------------------------------------------ addresses


def _real_address(text: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address:
    """The address itself: an IPv4 one wrapped in IPv6 (mapped, 6to4, NAT64) is taken out."""
    ip = ipaddress.ip_address(text)
    if isinstance(ip, ipaddress.IPv6Address):
        inner = ip.ipv4_mapped or ip.sixtofour
        if inner is None and ip in _NAT64:
            inner = ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF)
        if inner is not None:
            return inner
        if int(ip) >> 32 == 0 and int(ip) > 1:  # ::a.b.c.d, the old IPv4-compatible form
            return ipaddress.IPv4Address(int(ip))
    return ip


def refused_address(text: str) -> bool:
    """True for an address no other home can have. An address that can't be read is refused too."""
    try:
        ip = _real_address(text)
    except ValueError:
        return True
    return (
        ip.is_loopback
        or ip.is_link_local
        or ip.is_unspecified
        or ip.is_multicast
        or (ip.version == 4 and ip.is_reserved)
        or any(ip.version == net.version and ip in net for net in _REFUSED_NETS)
    )


def is_public(text: str) -> bool:
    """True when the way there may leave the user's own networks (a VPN's 100.64.0.0/10 does not)."""
    return _real_address(text).is_global


def clean_address(value: Any) -> str:
    """The base address of the other Shepherd's summary port."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError("enter the other home's address")
    url = outbound.clean_server(value)
    if "?" in value or "#" in value:
        raise ValueError("the address must not have a ? or # part")
    host = (urlsplit(url).hostname or "").rstrip(".").lower()
    if host in _REFUSED_NAMES or host.endswith((".localhost", ".local.hass.io")):
        raise ValueError("this address is Home Assistant's own, not another home")
    try:
        literal = ipaddress.ip_address(host)
    except ValueError:
        return url
    if refused_address(str(literal)):
        raise ValueError("this address is Home Assistant's own, not another home")
    return url


def clean_name(value: Any) -> str:
    name = plain_name(value)
    if not name:
        raise ValueError("enter a name for the home")
    return name[:MAX_NAME].rstrip()


def clean_token(value: Any) -> str:
    """The error never repeats the value."""
    value = value.strip() if isinstance(value, str) else ""
    if not TOKEN_RE.fullmatch(value):
        raise ValueError("paste the whole token the other Shepherd showed")
    return value


# ------------------------------------------------------------------ the answer


def _count(value: Any) -> int:
    if type(value) is not int or not 0 <= value <= MAX_COUNT:
        raise ValueError("not a count")
    return value


def clean_summary(data: Any) -> dict[str, Any]:
    """The summary, rebuilt from the fields it should have. ValueError when one is missing or wrong;
    anything else in the answer is dropped."""
    if not isinstance(data, dict) or type(data.get("shepherd_summary")) is not int:
        raise ValueError("not a summary")
    if data["shepherd_summary"] != FORMAT:
        raise ValueError("another format")
    rows = data.get("problems")
    if not isinstance(rows, list) or len(rows) > MAX_PROBLEMS:
        raise ValueError("bad problem list")
    problems = []
    for row in rows:
        if not isinstance(row, dict) or "device" not in row:
            raise ValueError("bad problem")
        check, device = row.get("check"), row["device"]
        if not isinstance(check, str) or not CHECK_RE.fullmatch(check):
            raise ValueError("bad check")
        if device is not None and not isinstance(device, str):
            raise ValueError("bad device")
        problems.append({"check": check, "device": plain_name(device)})
    out = {key: _count(data.get(key)) for key in ("devices", "offline", "battery_low", "problems_total")}
    if out["problems_total"] < len(problems) or max(out["offline"], out["battery_low"]) > out["devices"]:
        raise ValueError("the numbers don't add up")
    return {**out, "problems": problems}


def _no_constant(name: str) -> None:
    raise ValueError(name)


def parse(raw: bytes) -> dict[str, Any]:
    try:
        return clean_summary(json.loads(raw.decode("utf-8"), parse_constant=_no_constant))
    except (ValueError, RecursionError):
        raise ReadError("answer") from None


# ------------------------------------------------------------------ the request


class _Request:
    """One GET to an address already checked, cut off at the deadline wherever it is by then."""

    def __init__(self, parts: Any, port: int, deadline: float) -> None:
        self.parts = parts
        self.port = port
        self.ends = time.monotonic() + deadline
        self.sock: socket.socket | None = None
        self.expired = threading.Event()
        self.timer = threading.Timer(deadline, self._cut)
        self.timer.daemon = True

    def _cut(self) -> None:
        self.expired.set()
        sock = self.sock
        if sock is not None:
            try:
                # The plain socket's shutdown, also under TLS: it wakes the thread that waits on it.
                socket.socket.shutdown(sock, socket.SHUT_RDWR)
            except OSError:
                pass

    def _left(self) -> float:
        left = self.ends - time.monotonic()
        if left <= 0 or self.expired.is_set():
            raise TimeoutError
        return left

    def _connect(self, addresses: list[str]) -> None:
        error: OSError | None = None
        for address in addresses[:4]:
            try:
                self.sock = socket.create_connection((address, self.port), timeout=self._left())
                break
            except TimeoutError:
                raise
            except OSError as err:
                error = err
        if self.sock is None:
            raise error or OSError("no address")
        if self.parts.scheme == "https":
            context = ssl.create_default_context()
            context.minimum_version = ssl.TLSVersion.TLSv1_2
            self.sock = context.wrap_socket(
                self.sock, server_hostname=self.parts.hostname, do_handshake_on_connect=False
            )
            self.sock.settimeout(self._left())
            self.sock.do_handshake()

    def run(self, addresses: list[str], token: str) -> bytes:
        self.timer.start()
        try:
            self._connect(addresses)
            return self._exchange(token)
        except ReadError:
            if self.expired.is_set():
                raise ReadError("timeout") from None
            raise
        except Exception as err:  # noqa: BLE001 - whatever the other side did, it becomes one short code
            if self.expired.is_set() or isinstance(err, TimeoutError):
                raise ReadError("timeout") from None
            if isinstance(err, ssl.SSLError):
                raise ReadError("tls") from None
            raise ReadError("connect" if isinstance(err, OSError) else "answer") from None
        finally:
            self.timer.cancel()
            if self.sock is not None:
                self.sock.close()

    def _exchange(self, token: str) -> bytes:
        # http.client follows no redirect and reads no proxy settings.
        conn = http.client.HTTPConnection(self.parts.hostname, self.port, timeout=self._left())
        if self.parts.scheme == "https":
            conn.default_port = 443  # what the Host header leaves out
        conn.sock = self.sock
        conn.request(
            "GET",
            self.parts.path.rstrip("/") + PATH,
            headers={"Authorization": f"Bearer {token}", "Accept": "application/json", "User-Agent": "Shepherd"},
        )
        response = conn.getresponse()
        try:
            status = response.status
            if status in (401, 403):
                raise ReadError("token")
            if status == 429:
                raise ReadError("busy")
            if 300 <= status < 400:
                raise ReadError("redirect")
            if status != 200:
                raise ReadError("status")
            if (response.getheader("Content-Type") or "").split(";")[0].strip().lower() != "application/json":
                raise ReadError("answer")
            if (response.length or 0) > MAX_BYTES:
                raise ReadError("large")
            raw = response.read(MAX_BYTES + 1)
        finally:
            response.close()
        if self.expired.is_set():
            raise ReadError("timeout")
        if len(raw) > MAX_BYTES:
            raise ReadError("large")
        return raw


def fetch(
    url: str,
    token: str,
    allow_http: bool = False,
    refused: Callable[[str], bool] = refused_address,
    resolve: Callable[..., list] = socket.getaddrinfo,
    deadline: float = DEADLINE,
) -> dict[str, Any]:
    """The other home's summary, or ReadError. `refused` and `resolve` are only ever replaced by the tests."""
    parts = urlsplit(url)
    port = parts.port or (443 if parts.scheme == "https" else 80)
    try:
        found = resolve(parts.hostname, port, type=socket.SOCK_STREAM)
        addresses = list(dict.fromkeys(str(info[4][0]) for info in found))
    except (OSError, UnicodeError):
        raise ReadError("dns") from None
    if not addresses:
        raise ReadError("dns")
    # One bad address among several is enough: a name for another home has no business here.
    if any(refused(address) for address in addresses):
        raise ReadError("address")
    if parts.scheme == "http" and not allow_http and any(is_public(address) for address in addresses):
        raise ReadError("insecure")
    return parse(_Request(parts, port, deadline).run(addresses, token))


# ------------------------------------------------------------------ the homes


def _clean_home(entry: Any) -> dict[str, Any]:
    """One home from the saved file, checked like one the page sends."""
    if not isinstance(entry, dict) or not re.fullmatch(r"[0-9a-f]{16}", str(entry.get("id") or "")):
        raise ValueError("no id")
    return {
        "id": entry["id"],
        "name": clean_name(entry.get("name")),
        "url": clean_address(entry.get("url")),
        "open_url": outbound.clean_url(entry.get("open_url")),
        "token": clean_token(entry.get("token")),
        "allow_http": entry.get("allow_http") is True,
        "alerted": entry.get("alerted") is True,
    }


class OtherHomes:
    """The homes the user added, and what each last answered."""

    def __init__(self, path: str, fetcher: Callable[..., dict] = fetch, clock: Callable[[], float] = time.time) -> None:
        self.path = path
        self.fetcher = fetcher
        self.clock = clock
        self.lock = threading.Lock()
        self._save_lock = threading.Lock()
        self._running = threading.Lock()
        # Per home: checked_at, ok_at, error, summary, down_since. In memory only.
        self.state: dict[str, dict[str, Any]] = {}
        self.homes = self._load()

    def _load(self) -> list[dict]:
        try:
            with open(self.path, encoding="utf-8") as handle:
                entries = json.load(handle)["homes"]
        except FileNotFoundError:
            return []
        except (OSError, ValueError, TypeError, KeyError):
            _LOGGER.warning("The list of other homes can't be read")
            return []
        homes: list[dict] = []
        for entry in entries if isinstance(entries, list) else []:
            try:
                homes.append(_clean_home(entry))
            except ValueError as err:
                _LOGGER.warning("Ignoring a saved other home: %s", err)
        return homes[:MAX_HOMES]

    def _replace(self, change: Callable[[list[dict]], list[dict]]) -> None:
        """Save the changed list, then use it: a list that can't be written changes nothing."""
        with self._save_lock:
            with self.lock:
                homes = change([dict(home) for home in self.homes])
            write_private(self.path, {"homes": homes})
            with self.lock:
                self.homes = homes
                self.state = {home["id"]: self.state.get(home["id"], {}) for home in homes}

    def _home(self, home_id: Any) -> dict | None:
        with self.lock:
            return next((dict(home) for home in self.homes if home["id"] == home_id), None)

    def save(self, body: dict) -> str:
        """Add a home, or change the one with `id`. ValueError says what is wrong. Returns its id.

        A saved token stays only with the address it was given for: with another one it must be
        entered again, so a changed address can never collect it."""
        old = self._home(body.get("id")) if body.get("id") else None
        if body.get("id") and old is None:
            raise ValueError("this home is no longer in the list")
        url = clean_address(body.get("url"))
        keep = old is not None and not body.get("token")
        if keep and old["url"] != url:
            raise ValueError("enter the token again: the address has changed")
        home = {
            "id": old["id"] if old else secrets.token_hex(8),
            "name": clean_name(body.get("name")),
            "url": url,
            "open_url": outbound.clean_url(body.get("open_url")),
            "token": old["token"] if keep else clean_token(body.get("token")),
            "allow_http": bool(old and old["url"] == url and old["allow_http"]),
            "alerted": bool(old and old["alerted"]),
        }

        def change(homes: list[dict]) -> list[dict]:
            if old:
                return [home if h["id"] == home["id"] else h for h in homes]
            if len(homes) >= MAX_HOMES:
                raise ValueError(f"{MAX_HOMES} homes at most")
            return [*homes, home]

        self._replace(change)
        if old and (old["url"], old["token"]) != (home["url"], home["token"]):
            with self.lock:
                self.state[home["id"]] = {}
        return home["id"]

    def remove(self, home_id: Any) -> bool:
        if self._home(home_id) is None:
            return False
        self._replace(lambda homes: [h for h in homes if h["id"] != home_id])
        return True

    def _set(self, home_id: str, key: str, value: bool) -> None:
        self._replace(lambda homes: [{**h, key: value} if h["id"] == home_id else h for h in homes])

    def allow_http(self, home_id: Any) -> bool:
        """The user has read the warning and wants the token sent over plain http to this address."""
        if self._home(home_id) is None:
            return False
        self._set(home_id, "allow_http", True)
        return True

    def check(self, home_id: Any, again: bool = False) -> bool:
        """Fetch one home's summary now. False for an unknown home, or when asked again too soon."""
        home, now = self._home(home_id), self.clock()
        if home is None:
            return False
        with self.lock:
            state = self.state.setdefault(home["id"], {})
            if again and now - state.get("tried_at", -math.inf) < CHECK_COOLDOWN:
                return False
            state["tried_at"] = now
        try:
            summary, error = self.fetcher(home["url"], home["token"], home["allow_http"]), None
        except ReadError as err:
            summary, error = None, err.code
        except Exception:  # noqa: BLE001 - no detail: it may hold the token
            _LOGGER.error("Reading another home's summary failed")
            summary, error = None, "answer"
        now = self.clock()
        with self.lock:
            current = next((h for h in self.homes if h["id"] == home["id"]), None)
            if current is None or (current["url"], current["token"]) != (home["url"], home["token"]):
                return True  # changed or removed meanwhile: this answer belongs to nobody
            state = self.state.setdefault(home["id"], {})
            state.update(checked_at=now, error=error)
            if summary is not None:
                state.update(ok_at=now, summary=summary)
            if error in NO_ANSWER:
                state.setdefault("down_since", now)
            else:
                state.pop("down_since", None)
        return True

    def _due(self, now: float) -> list[str]:
        with self.lock:
            return [
                h["id"] for h in self.homes if now - self.state.get(h["id"], {}).get("tried_at", -math.inf) >= INTERVAL
            ]

    def start_due(self) -> bool:
        """Fetch what is due on a thread of its own, one home after the other. Nothing without homes."""
        due = self._due(self.clock())
        if not due or not self._running.acquire(blocking=False):
            return False

        def job() -> None:
            try:
                for home_id in due:
                    self.check(home_id)
            finally:
                self._running.release()

        threading.Thread(target=job, name="other-homes", daemon=True).start()
        return True

    def alerts(self, may_send: bool) -> tuple[list[dict], list[dict]]:
        """(homes to send the alert for, homes whose alert is over). Each outage is sent once, also
        across a restart; while nothing may be sent it waits."""
        now = self.clock()
        with self.lock:
            rows = [(dict(h), dict(self.state.get(h["id"], {}))) for h in self.homes]
        send, over = [], []
        for home, state in rows:
            down = state.get("down_since")
            try:
                if home["alerted"] and state.get("checked_at") and down is None:
                    self._set(home["id"], "alerted", False)
                    over.append({"id": home["id"], "name": home["name"]})
                elif may_send and not home["alerted"] and down is not None and now - down >= ALERT_AFTER:
                    self._set(home["id"], "alerted", True)
                    send.append({"id": home["id"], "name": home["name"], "hours": int((now - down) // 3600)})
            except OSError:
                # Not written down is not sent: it would go out again after every restart.
                _LOGGER.debug("Couldn't note another home's alert")
        return send, over

    def payload(self) -> list[dict]:
        """What the page gets: never the token."""
        now = self.clock()
        out = []
        with self.lock:
            for home in self.homes:
                state = self.state.get(home["id"], {})
                ok_at = state.get("ok_at")
                out.append(
                    {
                        **{key: home[key] for key in ("id", "name", "url", "open_url", "allow_http")},
                        "checked_at": state.get("checked_at"),
                        "ok_at": ok_at,
                        "error": state.get("error"),
                        "no_answer": state.get("error") in NO_ANSWER,
                        "stale": ok_at is not None and (bool(state.get("error")) or now - ok_at > STALE_AFTER),
                        "summary": state.get("summary"),
                    }
                )
        return out
