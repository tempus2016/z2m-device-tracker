"""Other homes: the summary one Shepherd shares, its token and port, and the reader on the other side.

Everything is invented and stays on loopback, on servers these tests start. The reader refuses loopback,
so the tests that fetch hand it another check; the real one is tested by itself and is the default.
"""

from __future__ import annotations

import http.client
import json
import logging
import os
import re
import shutil
import socket
import subprocess
import threading
import time
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import home_summary
import other_homes
import pytest
from conftest import coordinator, send, z2m_device
from other_homes import OtherHomes, ReadError

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "z2m_tracker" / "app"
WWW = APP / "www"
A, B, C = (f"0xf00dcafe0000000{n}" for n in (1, 2, 3))
TOKEN = "sim-" + "t" * 40
URL = "http://10.20.30.40:9098"
GOOD = {
    "shepherd_summary": 1,
    "devices": 12,
    "offline": 1,
    "battery_low": 2,
    "problems_total": 3,
    "problems": [{"check": "offline", "device": "Sim Porch Light"}, {"check": "network_offline", "device": None}],
}
CLEAN = {key: value for key, value in GOOD.items() if key != "shepherd_summary"}


# ------------------------------------------------------------------ what is shared


def test_summary_counts_and_names_problems_only():
    devices = [{"ieee": A, "availability": "offline"}, {"ieee": B, "availability": "online"}, {"ieee": C}]
    issues = [
        {"kind": "offline", "severity": "warning", "ieee": A, "name": "Sim Porch", "detail": "secret", "area": "Hall"},
        {"kind": "battery_low", "severity": "warning", "ieee": B, "name": B},
        {"kind": "naming", "severity": "info", "ieee": C, "name": "Sim C"},
        {"kind": "network_offline", "severity": "warning", "ieee": "network:loft", "name": "loft", "instance": "loft"},
    ]
    out = home_summary.build(devices, issues)
    assert out == {
        "shepherd_summary": 1,
        "devices": 3,
        "offline": 1,
        "battery_low": 1,
        "problems_total": 3,
        "problems": [
            {"check": "offline", "device": "Sim Porch"},
            {"check": "battery_low", "device": None},
            {"check": "network_offline", "device": None},
        ],
    }
    assert home_summary.build([], [])["problems"] == []
    # What one side sends, the other side takes.
    assert other_homes.clean_summary(json.loads(json.dumps(out)))["devices"] == 3


def test_summary_is_cut_and_counts_the_rest():
    devices = [{"ieee": f"0xf00dcafe{n:08x}"} for n in range(80)]
    issues = [{"kind": "silent", "severity": "warning", "ieee": d["ieee"], "name": "x" * 500} for d in devices]
    out = home_summary.build(devices, issues)
    assert out["problems_total"] == 80 and len(out["problems"]) == home_summary.MAX_PROBLEMS
    assert len(out["problems"][0]["device"]) == home_summary.MAX_NAME
    assert len(json.dumps(out)) < other_homes.MAX_BYTES


@pytest.mark.parametrize(
    ("name", "shown"),
    [
        (A, None),
        ("f0:0d:ca:fe:00:01", None),
        ("Sim plug 0xF00DCAFE00000001", "Sim plug"),
        ("Sim\u202e Lamp\n2", "Sim Lamp 2"),
        ("Sim Lamp 12", "Sim Lamp 12"),
        (None, None),
    ],
)
def test_a_shared_name_never_holds_an_address(name, shown):
    assert home_summary.shared_name(name) == shown


@pytest.fixture
def app(tracker, tmp_path, monkeypatch):
    """The glue with this test's tracker, options and files."""
    import main  # noqa: F401 - the modules it is split into read its state, so it loads first

    import app_homes  # isort: skip

    class Pager:
        def __init__(self):
            self.sent, self.gone = [], []

        def _send(self, *args, **kwargs):
            self.sent.append(args)

        def _dismiss(self, key):
            self.gone.append(key)

    options: dict = {}
    sharing = app_homes.Sharing(str(tmp_path / "summary_token.json"))
    monkeypatch.setattr(app_homes, "tracker", tracker)
    monkeypatch.setattr(app_homes, "options", options)
    monkeypatch.setattr(app_homes, "alerts", Pager())
    monkeypatch.setattr(app_homes, "sharing", sharing)
    monkeypatch.setattr(app_homes, "other_homes", OtherHomes(str(tmp_path / "homes.json"), fetcher=lambda *a: GOOD))
    yield app_homes
    sharing.stop()


def test_the_real_summary_leaks_nothing_else(app, tracker):
    send(
        tracker,
        "bridge/devices",
        [coordinator(), z2m_device(A, "Sim Leak"), z2m_device(B, "Sim Stored"), z2m_device(C, "Sim Trip")],
    )
    send(tracker, "Sim Leak", {"battery": 3, "linkquality": 90})
    records = tracker.data["devices"]
    records[A].update(area="Sim Attic", notes="Key under the mat")
    records[C]["off_duty"] = {"since": "2026-06-01T00:00:00+00:00"}
    tracker.data["alerts_paused"] = {"until": "2026-07-01T00:00:00+00:00"}
    tracker.evaluate_health()
    out = app.summary()
    assert set(out) == {"shepherd_summary", "devices", "offline", "battery_low", "problems", "problems_total"}
    assert all(set(p) == {"check", "device"} for p in out["problems"])
    assert out["devices"] == 2 and out["battery_low"] == 1
    assert {"check": "battery_low", "device": "Sim Leak"} in out["problems"]
    text = json.dumps(out).lower()
    for private in ("f00dcafe", "attic", "mat", "duty", "trip", "pause", "2026", "holiday", "zigbee2mqtt"):
        assert private not in text, private


# ------------------------------------------------------------------ token and port


def test_a_token_is_kept_as_a_hash_and_replaced(tmp_path):
    path = tmp_path / "token.json"
    store = home_summary.SummaryToken(str(path))
    assert not store.exists and not store.matches("") and not store.matches("x")
    first = store.make(1000.0)
    assert other_homes.clean_token(first) == first and len(first) >= 43
    assert first not in path.read_text() and os.stat(path).st_mode & 0o777 == 0o600
    again = home_summary.SummaryToken(str(path))
    assert again.matches(first) and again.created == 1000.0 and not again.matches(first[:-1])
    second = store.make(2000.0)
    assert store.matches(second) and not store.matches(first)
    store.remove()
    assert not path.exists() and not store.matches(second)
    path.write_text('{"sha256": "short"}')
    assert not home_summary.SummaryToken(str(path)).exists


def test_tokens_are_compared_in_constant_time():
    source = (APP / "home_summary.py").read_text(encoding="utf-8")
    assert "hmac.compare_digest(_digest(given), expected)" in source and "secrets.token_urlsafe(32)" in source


@pytest.fixture
def port(app, monkeypatch):
    """The real server and handler on a loopback port, opened by Sharing the way the app does it."""
    import web_summary

    monkeypatch.setattr(web_summary, "sharing", app.sharing)
    monkeypatch.setattr(web_summary, "throttle", web_summary.standalone.LoginThrottle())
    app.sharing.open = lambda: web_summary.SummaryServer(("127.0.0.1", 0), web_summary.SummaryHandler)
    return app


def _get(app, token=None, path=home_summary.PATH, method="GET"):
    conn = http.client.HTTPConnection("127.0.0.1", app.sharing.server.server_address[1], timeout=5)
    conn.request(method, path, headers={"Authorization": f"Bearer {token}"} if token else {})
    response = conn.getresponse()
    body = response.read()
    conn.close()
    return response, body


def test_nothing_listens_until_the_switch_and_a_token(port):
    sharing = port.sharing
    sharing.apply()
    assert sharing.server is None
    port.options["share_summary"] = True
    sharing.apply()
    assert sharing.server is None  # no token yet
    token = sharing.token.make(time.time())
    sharing.apply()
    address = sharing.server.server_address
    assert _get(port, token)[0].status == 200
    port.options["share_summary"] = False
    assert not sharing.allows(token)  # at once, before the port has closed
    sharing.apply()
    assert sharing.server is None
    with pytest.raises(OSError):
        socket.create_connection(address, timeout=2).close()


def test_the_port_answers_one_path_for_the_right_token(port, caplog):
    port.options["share_summary"] = True
    token = port.sharing.token.make(time.time())
    port.sharing.apply()
    response, body = _get(port, token)
    assert response.status == 200 and other_homes.parse(body)["devices"] == 0
    assert response.getheader("Server").strip() == "Shepherd" and response.getheader("Cache-Control") == "no-store"
    for path in ("/", "/api/devices", "/api/settings", "/api/backup", f"{home_summary.PATH}?token={token}"):
        assert _get(port, token, path)[0].status == 404, path
    assert _get(port, None, f"{home_summary.PATH}?token={token}")[0].status == 401
    assert _get(port, token, method="POST")[0].status == 501
    # The wrong token, until the address has to wait, which also holds for the right one.
    with caplog.at_level(logging.DEBUG):
        seen = [_get(port, "wrong-token-value")[0].status for _ in range(5)]
    assert seen == [401, 401, 401, 401, 429]
    response, body = _get(port, token)
    assert response.status == 429 and body == b""
    assert token not in caplog.text and "wrong-token-value" not in caplog.text


def test_the_port_has_the_servers_limits():
    import main  # noqa: F401
    import web_server
    import web_summary

    assert issubclass(web_summary.SummaryServer, web_server.BoundedServer)
    assert web_summary.SummaryServer.MAX_TOTAL <= 32 and web_summary.SummaryHandler.timeout <= 10
    assert not [m for m in dir(web_summary.SummaryHandler) if m.startswith("do_") and m != "do_GET"]


def test_a_caller_that_sends_nothing_is_cut_off(port, monkeypatch):
    import web_summary

    monkeypatch.setattr(web_summary.SummaryHandler, "DEADLINE", 0.3)
    port.options["share_summary"] = True
    port.sharing.token.make(time.time())
    port.sharing.apply()
    with socket.create_connection(port.sharing.server.server_address, timeout=5) as sock:
        sock.sendall(b"GET / HTTP/1.1\r\nX-Slow: ")
        assert sock.recv(10) == b""


def test_a_port_in_use_is_reported_and_not_fatal(app):
    def taken():
        raise OSError("in use")

    app.options["share_summary"] = True
    app.sharing.token.make(time.time())
    app.sharing.open = taken
    app.sharing.apply()
    assert app.sharing.payload()["failed"] and not app.sharing.payload()["open"]


# ------------------------------------------------------------------ addresses


@pytest.mark.parametrize(
    "address",
    [
        "127.0.0.1", "127.9.9.9", "::1", "0.0.0.0", "0.1.2.3", "::", "169.254.169.254", "fe80::1", "fe80::1%eth0",
        "172.30.32.1", "172.30.32.2", "172.30.33.7", "fd0c:ac1e:2100::2", "::ffff:127.0.0.1", "::ffff:172.30.32.2",
        "64:ff9b::7f00:1", "2002:7f00:1::", "::127.0.0.1", "224.0.0.1", "255.255.255.255", "ff02::1", "nonsense", "",
    ],
)  # fmt: skip
def test_refused_addresses(address):
    assert other_homes.refused_address(address)


@pytest.mark.parametrize("address", ["10.1.2.3", "192.168.7.7", "172.16.0.9", "100.64.1.2", "fd12::9", "8.8.8.8"])
def test_private_and_public_addresses_are_fine(address):
    assert not other_homes.refused_address(address)
    assert other_homes.is_public(address) is (address == "8.8.8.8")


@pytest.mark.parametrize(
    "url",
    [
        "", None, 5, "ftp://10.0.0.1", "file:///etc/passwd", "http://", "http://user:pw@10.0.0.1", "http://10.0.0.1/?t=1",
        "http://10.0.0.1/?", "http://10.0.0.1/#x", "http://10.0.0.1/a b", "http://10.0.0.1\r\nX: y", "http://127.0.0.1:8099",
        "http://localhost:8099", "http://LOCALHOST.:80", "http://supervisor/info", "http://homeassistant:8123",
        "http://core-ssh.local.hass.io", "http://172.30.32.2", "http://[::1]:80", "http://10.0.0.1:99999",
    ],
)  # fmt: skip
def test_addresses_that_are_not_taken(url):
    with pytest.raises(ValueError):
        other_homes.clean_address(url)


def _resolver(*addresses):
    return lambda host, port, type: [(socket.AF_INET, type, 6, "", (a, port)) for a in addresses]


@pytest.fixture
def no_connection(monkeypatch):
    def never(*args, **kwargs):
        raise AssertionError("a connection was made")

    monkeypatch.setattr(other_homes.socket, "create_connection", never)


@pytest.mark.usefixtures("no_connection")
def test_a_name_is_checked_after_it_was_looked_up():
    for found in (["127.0.0.1"], ["10.0.0.1", "172.30.32.2"], ["169.254.169.254"]):
        with pytest.raises(ReadError) as err:
            other_homes.fetch("https://home.example", TOKEN, resolve=_resolver(*found))
        assert err.value.code == "address"
    with pytest.raises(ReadError) as err:
        other_homes.fetch("https://home.example", TOKEN, resolve=_resolver())
    assert err.value.code == "dns"


@pytest.mark.usefixtures("no_connection")
def test_plain_http_to_the_internet_waits_for_a_yes():
    with pytest.raises(ReadError) as err:
        other_homes.fetch("http://home.example", TOKEN, resolve=_resolver("8.8.8.8"))
    assert err.value.code == "insecure"
    # Agreed to, or not needed: these get as far as connecting.
    for url, allow, address in (("http://a.example", True, "8.8.8.8"), ("http://a.example", False, "100.64.0.9")):
        with pytest.raises(ReadError) as err:
            other_homes.fetch(url, TOKEN, allow, resolve=_resolver(address))
        assert err.value.code == "answer"  # what the refused connection of this test turns into


def test_the_connection_goes_to_the_address_that_was_checked(monkeypatch):
    went = []

    def connect(address, timeout):
        went.append(address)
        raise ConnectionRefusedError

    monkeypatch.setattr(other_homes.socket, "create_connection", connect)
    asked = []

    def resolve(host, port, type):
        asked.append(host)
        return _resolver("10.0.0.5")(host, port, type)

    with pytest.raises(ReadError) as err:
        other_homes.fetch("https://home.example:9443/base", TOKEN, resolve=resolve)
    assert err.value.code == "connect" and went == [("10.0.0.5", 9443)] and asked == ["home.example"]


# ------------------------------------------------------------------ hostile answers


@contextmanager
def _serve(answer):
    """A loopback server that lets `answer(handler)` write whatever it likes."""
    seen = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            seen.append((self.path, dict(self.headers)))
            try:
                answer(self)
            except OSError:
                pass

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}", seen
    finally:
        server.shutdown()
        server.server_close()


def _reply(body, status=200, kind="application/json", **headers):
    raw = body if isinstance(body, bytes) else json.dumps(body).encode()

    def answer(handler):
        handler.send_response(status)
        handler.send_header("Content-Type", kind)
        for key, value in headers.items():
            handler.send_header(key, value)
        handler.end_headers()
        handler.wfile.write(raw)

    return answer


def _fetch(url, deadline=5.0):
    return other_homes.fetch(url, TOKEN, refused=lambda address: False, deadline=deadline)


def _code(answer, deadline=5.0):
    with _serve(answer) as (url, seen):
        with pytest.raises(ReadError) as err:
            _fetch(url, deadline)
    assert err.value.code in other_homes.CODES and len(seen) == 1
    return err.value.code


def test_a_good_answer_and_what_was_sent_for_it():
    with _serve(_reply({**GOOD, "extra": "<b>dropped</b>"})) as (url, seen):
        assert _fetch(f"{url}/base/") == CLEAN
        # Without the tests' own check the very same address is refused, before anything is sent.
        with pytest.raises(ReadError) as err:
            other_homes.fetch(url, TOKEN)
    assert err.value.code == "address" and len(seen) == 1
    path, headers = seen[0]
    assert path == "/base" + home_summary.PATH and TOKEN not in path
    assert headers["Authorization"] == f"Bearer {TOKEN}"


def test_statuses_and_redirects():
    assert _code(_reply(b"", 401)) == "token"
    assert _code(_reply(b"", 429)) == "busy"
    assert _code(_reply(b"", 500)) == "status"
    # Not followed: the server sees one request only (checked in _code).
    assert _code(_reply(b"", 302, Location="/elsewhere")) == "redirect"


def test_huge_answers():
    huge = b"[" + b" " * (other_homes.MAX_BYTES + 10)
    assert _code(_reply(huge)) == "large"
    assert _code(_reply(b"{}", **{"Content-Length": str(10**9)})) == "large"


def test_slow_answers_are_cut_off_wherever_they_are():
    def drip_body(handler):
        handler.send_response(200)
        handler.send_header("Content-Type", "application/json")
        handler.end_headers()
        for _ in range(100):
            handler.wfile.write(b" ")
            time.sleep(0.05)

    def drip_headers(handler):
        for _ in range(100):
            handler.connection.sendall(b"H")
            time.sleep(0.05)

    def silent(handler):
        time.sleep(1.5)

    for answer in (drip_body, drip_headers, silent):
        start = time.monotonic()
        assert _code(answer, deadline=0.4) == "timeout"
        assert time.monotonic() - start < 4


def test_https_never_falls_back_to_plain_http():
    with _serve(_reply(GOOD)) as (url, seen):
        with pytest.raises(ReadError) as err:
            _fetch(url.replace("http:", "https:"))
    assert err.value.code == "tls" and seen == []


def test_answers_that_are_not_a_summary():
    assert _code(_reply(GOOD, kind="text/html")) == "answer"
    assert _code(_reply(b"\xff\xfe{}")) == "answer"
    assert _code(_reply(b"[" * 50_000)) == "answer"
    assert _code(lambda h: h.connection.sendall(b"SSH-2.0-sim\r\n")) == "answer"


@pytest.mark.parametrize(
    "change",
    [
        {"shepherd_summary": 2}, {"shepherd_summary": True}, {"shepherd_summary": None}, {"devices": "12"},
        {"devices": True}, {"devices": 1.0}, {"devices": -1}, {"devices": 10**9}, {"offline": None}, {"offline": 13},
        {"battery_low": [1]}, {"problems_total": 1}, {"problems": None}, {"problems": {}}, {"problems": ["x"]},
        {"problems": [{"check": "offline"}]}, {"problems": [{"check": "<b>", "device": None}]},
        {"problems": [{"check": "offline", "device": 5}]}, {"problems": [{"check": ["offline"], "device": None}]},
        {"problems": [{"check": "offline", "device": None}] * 51, "problems_total": 51},
    ],
)  # fmt: skip
def test_wrong_types_are_refused(change):
    with pytest.raises(ReadError) as err:
        other_homes.parse(json.dumps({**GOOD, **change}).encode())
    assert err.value.code == "answer"
    for raw in (b"null", b"[]", b"", b'{"shepherd_summary": NaN}'):
        with pytest.raises(ReadError):
            other_homes.parse(raw)


def test_names_become_one_plain_line_and_the_page_escapes_them():
    evil = "<img src=x onerror=alert(1)>\u202e\n\x00" + "y" * 500
    out = other_homes.clean_summary({**GOOD, "problems": [{"check": "offline", "device": evil}]})
    name = out["problems"][0]["device"]
    assert len(name) <= home_summary.MAX_NAME and not re.search(r"[\u202e\n\x00]", name)
    health = (WWW / "js/health.js").read_text(encoding="utf-8")
    card = health[health.index("const homeCard = ") : health.index("const homesCard = ")]
    assert 'esc(p.device || t("homes.no_device"))' in card and "esc(label(p))" in card and "esc(h.name)" in card
    assert 'rel="noopener noreferrer"' in card and 'href="${esc(h.open_url)}"' in card


# ------------------------------------------------------------------ the list of homes


class Fetcher:
    """Answers with `answer`: a summary, or an error code."""

    def __init__(self, answer=GOOD):
        self.answer, self.asked = answer, []

    def __call__(self, url, token, allow_http):
        self.asked.append((url, token, allow_http))
        if isinstance(self.answer, str):
            raise ReadError(self.answer)
        return self.answer


@pytest.fixture
def homes(tmp_path, clock):
    return OtherHomes(str(tmp_path / "homes.json"), Fetcher(), clock.time)


def _body(**more):
    return {"name": "Sim Cabin", "url": URL, "open_url": "https://cabin.example/shepherd", "token": TOKEN, **more}


def test_nothing_is_fetched_without_a_home(homes):
    assert homes.payload() == [] and homes.start_due() is False and homes.fetcher.asked == []


def test_a_home_is_kept_private_and_its_token_never_comes_back(homes, clock):
    home_id = homes.save(_body())
    assert os.stat(homes.path).st_mode & 0o777 == 0o600
    homes.check(home_id)
    assert homes.fetcher.asked == [(URL, TOKEN, False)]
    assert TOKEN not in json.dumps(homes.payload())
    row = homes.payload()[0]
    assert row["summary"] == GOOD and row["error"] is None and not row["stale"]
    # The list survives a restart, the answers don't.
    again = OtherHomes(homes.path, Fetcher(), clock.time)
    assert again.payload()[0]["name"] == "Sim Cabin" and again.payload()[0]["summary"] is None


def test_a_token_never_follows_a_changed_address(homes):
    home_id = homes.save(_body())
    homes.save(_body(id=home_id, name="Sim Chalet", token=""))
    assert homes.homes[0]["token"] == TOKEN and homes.payload()[0]["name"] == "Sim Chalet"
    with pytest.raises(ValueError, match="token again"):
        homes.save(_body(id=home_id, url="http://10.66.66.66", token=""))
    homes.allow_http(home_id)
    homes.save(_body(id=home_id, url="http://10.66.66.66"))
    assert homes.homes[0]["allow_http"] is False


def test_what_a_home_may_not_be(homes):
    for bad in ({"name": " "}, {"url": "http://127.0.0.1"}, {"token": "short"}, {"open_url": "javascript:alert(1)"}):
        with pytest.raises(ValueError) as err:
            homes.save(_body(**bad))
        assert "short" not in str(err.value).split()
    with pytest.raises(ValueError):
        homes.save(_body(id="feedfeedfeedfeed"))
    for _ in range(other_homes.MAX_HOMES):
        homes.save(_body())
    with pytest.raises(ValueError, match="at most"):
        homes.save(_body())
    assert homes.remove(homes.homes[0]["id"]) and not homes.remove("nope")


def test_old_numbers_stay_and_are_marked_old(homes, clock):
    home_id = homes.save(_body())
    homes.check(home_id)
    clock.advance(minutes=20)
    homes.fetcher.answer = "timeout"
    homes.check(home_id)
    row = homes.payload()[0]
    assert row["summary"] == GOOD and row["stale"] and row["no_answer"] and row["error"] == "timeout"
    assert clock.now - row["ok_at"] == 1200
    homes.fetcher.answer = GOOD
    clock.advance(minutes=20)
    homes.check(home_id)
    assert not homes.payload()[0]["stale"]
    clock.advance(hours=1)
    assert homes.payload()[0]["stale"]


def test_the_schedule_is_slow_and_check_now_has_a_cooldown(homes, clock):
    home_id = homes.save(_body())
    assert homes._due(clock.now) == [home_id]
    homes.check(home_id)
    assert homes._due(clock.now + other_homes.INTERVAL - 1) == []
    assert homes._due(clock.now + other_homes.INTERVAL) == [home_id]
    assert homes.check(home_id, again=True) is False
    clock.advance(other_homes.CHECK_COOLDOWN)
    assert homes.check(home_id, again=True) and len(homes.fetcher.asked) == 2


def test_an_unexpected_failure_says_nothing_about_the_token(homes, caplog):
    def broken(url, token, allow):
        raise RuntimeError(f"Invalid header Bearer {token}")

    homes.fetcher = broken
    with caplog.at_level(logging.DEBUG):
        homes.check(homes.save(_body()))
    assert homes.payload()[0]["error"] == "answer" and TOKEN not in caplog.text


def test_a_broken_file_gives_no_homes(tmp_path):
    path = tmp_path / "homes.json"
    good = {"id": "0123456789abcdef", "name": "Sim", "url": URL, "token": TOKEN}
    for content, n in (("{", 0), ("[]", 0), (json.dumps({"homes": [good, {**good, "url": "http://localhost"}, 5]}), 1)):
        path.write_text(content)
        assert len(OtherHomes(str(path)).homes) == n


def test_one_alert_per_outage_also_across_a_restart(homes, clock):
    home_id = homes.save(_body())
    homes.fetcher.answer = "token"  # something answers there: never an alert
    homes.check(home_id)
    clock.advance(hours=5)
    assert homes.alerts(True) == ([], [])
    homes.fetcher.answer = "connect"
    homes.check(home_id)
    clock.advance(minutes=59)
    assert homes.alerts(True) == ([], [])
    clock.advance(minutes=2)
    assert homes.alerts(False) == ([], [])  # paused, quiet or off: it waits
    assert homes.alerts(True) == ([{"id": home_id, "name": "Sim Cabin", "hours": 1}], [])
    assert homes.alerts(True) == ([], [])
    again = OtherHomes(homes.path, Fetcher("connect"), clock.time)
    again.check(home_id)
    clock.advance(hours=3)
    assert again.alerts(True) == ([], [])
    again.fetcher.answer = GOOD
    again.check(home_id)
    assert again.alerts(True) == ([], [{"id": home_id, "name": "Sim Cabin"}])


# ------------------------------------------------------------------ routes and glue


def test_routes_show_a_token_once(app, tracker, caplog):
    app.sharing.open = lambda: (_ for _ in ()).throw(OSError("not in this test"))
    with caplog.at_level(logging.DEBUG):
        status, made = app._post_summary_token({"action": "make"}, "")
        assert status == 200 and app.sharing.token.matches(made["token"])
        status, saved = app._post_other_home_save(_body(), "")
        assert status == 200 and saved["homes"][0]["summary"] == GOOD
        bad, wrong = app._post_other_home_save(_body(token="oops-not-a-token"), "")
    assert bad == 400 and "oops" not in wrong["error"]
    app.other_homes.fetcher = Fetcher()
    everywhere = json.dumps([app.homes_payload(), saved, wrong]) + caplog.text + tracker.snapshot_json().decode()
    everywhere += tracker.backup().decode()
    assert made["token"] not in everywhere and TOKEN not in everywhere
    home_id = saved["id"]
    assert app._post_other_home_action({"id": home_id, "action": "check"}, "")[0] == 200
    assert app._post_other_home_action({"id": home_id, "action": "allow_http"}, "")[1]["homes"][0]["allow_http"]
    assert app._post_other_home_action({"id": home_id, "action": "fetch"}, "")[0] == 400
    assert app._post_other_home_action({"id": home_id, "action": "remove"}, "")[1]["homes"] == []
    assert app._post_other_home_action({"id": home_id, "action": "check"}, "")[0] == 404
    assert app._post_summary_token({"action": "remove"}, "")[1]["share"]["token_created"] is None
    assert app._post_summary_token({}, "")[0] == 400


def test_the_alert_is_off_by_default_and_has_its_own_words(app, monkeypatch):
    home_id = app.other_homes.save(_body())
    monkeypatch.setattr(app.other_homes, "start_due", lambda: False)
    app.other_homes.state[home_id] = {"checked_at": 1, "error": "connect", "down_since": time.time() - 7300}
    app.homes_tick()
    assert app.alerts.sent == []
    app.options["other_home_alert"] = True
    app.homes_tick()
    app.homes_tick()
    assert [a[:5] for a in app.alerts.sent] == [
        (f"other_home:{home_id}", "other_home", "", "Sim Cabin", "Sim Cabin doesn't answer")
    ]
    assert "2 hours" in app.alerts.sent[0][5]


def test_defaults_are_off_and_no_port_is_published():
    import yaml
    from app_options import DEFAULT_OPTIONS, SETTINGS

    config = yaml.safe_load((ROOT / "z2m_tracker/config.yaml").read_text(encoding="utf-8"))
    for key in ("share_summary", "other_home_alert"):
        assert config["options"][key] is False and DEFAULT_OPTIONS[key] is False and key in SETTINGS
    assert config["ports"]["9098/tcp"] is None
    # Neither the homes nor a token is a setting, so no settings file or options page holds them.
    assert not [key for key in SETTINGS if "summary_token" in key or key == "other_homes"]


def test_every_code_has_words_on_the_page():
    english = json.loads((WWW / "i18n/en.json").read_text(encoding="utf-8"))
    for code in other_homes.CODES:
        assert f"homes.err.{code}" in english, code
    used = set()
    for name in ("health.js", "settings.js"):
        used |= set(re.findall(r'"(homes\.[a-z_]+)"', (WWW / "js" / name).read_text(encoding="utf-8")))
    assert used and not used - set(english)


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_the_cards_draw_every_state_and_let_no_markup_through():
    health = (WWW / "js/health.js").read_text(encoding="utf-8")
    settings = (WWW / "js/settings.js").read_text(encoding="utf-8")
    code = health[health.index("  const HOMES = ") : health.index("  const scanLine = ")]
    code += settings[settings.index("  const homeBtn = ") : settings.index("  const homesSettings = ")]
    evil = '<img src=x onerror="alert(1)">'
    row = {"id": "ab", "name": evil, "url": URL, "open_url": f"https://a.example/{evil}", "allow_http": False}
    row |= {"checked_at": 1, "ok_at": 1, "error": None, "no_answer": False, "stale": False}
    bad = {"check": "constructor", "device": evil}
    homes_ = [
        {**row, "summary": {**CLEAN, "problems": [bad] * 7, "problems_total": 60}},
        {**row, "summary": {**CLEAN, "problems": [], "problems_total": 0}, "stale": True, "error": "timeout"},
        {**row, "summary": None, "ok_at": None, "error": "insecure"},
        {**row, "summary": None, "ok_at": None, "checked_at": None, "error": "a-code-from-later"},
    ]
    share = {"on": True, "token_created": 5, "open": True, "failed": False, "port": 9098}
    run = f"""
      const en = {(WWW / "i18n/en.json").read_text(encoding="utf-8")};
      const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => `&#${{c.charCodeAt(0)}};`);
      const hasT = (k) => Object.hasOwn(en, k);
      const t = (k, v = {{}}) => {{ if (!hasT(k)) throw new Error(k); const x = en[k]; return (x.other ?? x).replace(/\\{{(\\w+)\\}}/g, (m, n) => v[n] ?? m); }};
      const th = t, tx = (k, v, f) => (hasT(k) ? t(k, v) : f), ic = () => "", relTime = () => "1 h ago", fmtDate = () => "today";
      const state = {{ data: {{}}, view: "health" }};
      {code}
      HOMES.at = Date.now();
      const out = {{ none: homesCard() }};
      HOMES.data = {{ homes: {json.dumps(homes_)}, share: {json.dumps(share)}, max: 5 }};
      out.card = homesCard(); out.settings = homesBody();
      state.data.demo = 24; out.demo = homesCard() + homesBody();
      console.log(JSON.stringify(out));"""
    out = json.loads(subprocess.run(["node", "-"], input=run, capture_output=True, text=True, check=True).stdout)
    assert out["none"] == "" and out["demo"] == ""
    assert "<img" not in out["card"] + out["settings"] and "undefined" not in out["card"] + out["settings"]
    assert out["card"].count('class="ohome') == 4 and "Another problem" in out["card"] and "55 more" in out["card"]
    assert "No open problems." in out["card"] and "Numbers from 1 h ago." in out["card"]
    assert out["settings"].count('data-act="homes-http"') == 1 and "port 9098" in out["settings"]
