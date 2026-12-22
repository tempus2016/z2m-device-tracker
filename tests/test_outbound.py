"""Places alerts are posted to without Home Assistant: a webhook, ntfy and Telegram (outbound.py)."""

from __future__ import annotations

import ast
import email.message
import io
import json
import logging
import threading
import urllib.error
from datetime import datetime, timezone
from pathlib import Path

import outbound
import pytest
import yaml
from conftest import SENSOR, START, send, z2m_device

ROOT = Path(__file__).resolve().parents[1]
MAIN = (ROOT / "z2m_tracker/app/main.py").read_text(encoding="utf-8")
APP_OPTIONS = (ROOT / "z2m_tracker/app/app_options.py").read_text(encoding="utf-8")
ALERTS = (ROOT / "z2m_tracker/app/app_alerts.py").read_text(encoding="utf-8")
SUMMARY = (ROOT / "z2m_tracker/app/app_summary.py").read_text(encoding="utf-8")

# An invented bot token, put together here so that no token-shaped text sits in the file: secret
# scanners take the whole thing for a real Telegram token.
BOT = ":".join(("123456789", "AAsimSIMsimSIMsimSIMsimSIMsimSIMsim"))
OPTIONS = {
    **outbound.DEFAULTS,
    "webhook_enabled": True,
    "webhook_url": "https://hooks.example/shepherd/sim-path-credential",
    "webhook_secret": "sim-secret-value",
    "ntfy_enabled": True,
    "ntfy_url": "https://ntfy.example",
    "ntfy_topic": "sim-home-alerts",
    "ntfy_token": "tk_simsimsimsim",
    "telegram_enabled": True,
    "telegram_chat_id": "-1001234567",
    "telegram_token": BOT,
}
ALERT = {
    "key": f"offline:{SENSOR}",
    "kind": "offline",
    "ieee": SENSOR,
    "name": "Sim Loft Thermostat",
    "title": "Sim Loft Thermostat is offline",
    "message": "No message since yesterday 22:40.",
    "network": "zigbee2mqtt",
}


class FakeResponse:
    def __init__(self, status: int = 200, body: bytes = b"ok") -> None:
        self.status = status
        self._body = body

    def read(self, _size: int = -1) -> bytes:
        return self._body

    def __enter__(self) -> FakeResponse:
        return self

    def __exit__(self, *_exc) -> None:
        return None


class FakeOpener:
    """Stands in for urllib's opener: remembers each request, answers from `answer`."""

    def __init__(self, answer=None) -> None:
        self.requests: list = []
        self.timeouts: list = []
        self.answer = answer or (lambda request: FakeResponse())

    def open(self, request, timeout=None):
        self.requests.append(request)
        self.timeouts.append(timeout)
        return self.answer(request)


def http_error(url: str, code: int, reason: str, body: bytes = b"") -> urllib.error.HTTPError:
    return urllib.error.HTTPError(url, code, reason, email.message.Message(), io.BytesIO(body))


def make(tmp_path, options=None, answer=None):
    opener = FakeOpener(answer)
    places = outbound.Outbound(
        dict(OPTIONS) if options is None else options,
        str(tmp_path / "outbound.json"),
        opener=opener,
        clock=lambda: START,
        start=False,
    )
    return places, opener


# ------------------------------------------------------------------ checking


@pytest.mark.parametrize(
    "value",
    [
        "ftp://files.example/x",
        "file:///etc/passwd",
        "javascript:alert(1)",
        "hooks.example/no-scheme",
        "https://",
        "https://user:pass@hooks.example/x",
        "https://user@hooks.example/x",
        "https://hooks.example/x\r\nX-Injected: 1",
        "https://hooks.example/a b",
        "https://hooks.example/x\x00",
        "https://hooks.example/x#part",
        "https://hooks.example:notaport/x",
        "https://hooks.example/" + "a" * 500,
        "https://höoks.example/x",
    ],
)
def test_bad_addresses_are_refused(value):
    with pytest.raises(ValueError) as err:
        outbound.clean_url(value)
    # The reason is shown on the page and logged: it must not repeat what was typed.
    assert "hooks.example" not in str(err.value) and "pass" not in str(err.value).replace("password", "")


def test_good_addresses_are_kept():
    assert outbound.clean_url(" https://hooks.example/shepherd?room=1 ") == "https://hooks.example/shepherd?room=1"
    assert outbound.clean_url("http://nodered.example:1880/shepherd") == "http://nodered.example:1880/shepherd"
    assert outbound.clean_url("") == "" and outbound.clean_url(None) == ""
    assert outbound.clean_server("https://ntfy.example/") == "https://ntfy.example"
    with pytest.raises(ValueError):
        outbound.clean_server("https://ntfy.example/?auth=x")


@pytest.mark.parametrize("value", ["line\r\nbreak", "tab\there", "nul\x00", "ünicode", "x" * 257, 5, ["a"]])
def test_secret_can_never_start_a_header(value):
    with pytest.raises(ValueError):
        outbound.clean_secret(value)


def test_other_fields():
    assert outbound.clean_secret(" sim secret ") == "sim secret"
    assert outbound.clean_bearer("tk_sim") == "tk_sim"
    with pytest.raises(ValueError):
        outbound.clean_bearer("two words")
    assert outbound.clean_topic("sim-home_alerts") == "sim-home_alerts"
    for bad in ("with/slash", "a b", "x" * 65, "t?x=1", "t\r\nx"):
        with pytest.raises(ValueError):
            outbound.clean_topic(bad)
    assert outbound.clean_chat_id("-1001234567") == "-1001234567"
    assert outbound.clean_chat_id(42) == "42"
    assert outbound.clean_chat_id("@sim_channel") == "@sim_channel"
    for bad in ("abc", "12 34", "@x", "1/../2"):
        with pytest.raises(ValueError):
            outbound.clean_chat_id(bad)
    assert outbound.clean_bot_token(BOT) == BOT
    for bad in ("nocolon", "123:short", BOT + "/../getMe", BOT + "\r\nx"):
        with pytest.raises(ValueError) as err:
            outbound.clean_bot_token(bad)
        assert "AAsim" not in str(err.value)
    with pytest.raises(ValueError):
        outbound.clean_bool("yes")


def test_every_option_has_a_validator_and_a_default():
    assert set(outbound.VALIDATORS) == set(outbound.DEFAULTS) == outbound.OPTION_KEYS
    assert outbound.SECRETS < outbound.OPTION_KEYS
    for key, check in outbound.VALIDATORS.items():
        assert check(outbound.DEFAULTS[key]) == outbound.DEFAULTS[key]


def test_bad_values_in_the_options_file_go_back_to_default(caplog):
    options = {**OPTIONS, "webhook_url": "https://user:hunter2@hooks.example/x", "telegram_token": "hunter2"}
    with caplog.at_level(logging.WARNING):
        outbound.clean_loaded(options)
    assert options["webhook_url"] == "" and options["telegram_token"] == ""
    assert options["ntfy_topic"] == "sim-home-alerts"
    assert "webhook_url" in caplog.text and "hunter2" not in caplog.text
    empty: dict = {}
    outbound.clean_loaded(empty)
    assert empty == outbound.DEFAULTS


def test_ready_and_active():
    assert outbound.active(OPTIONS) == ["webhook", "ntfy", "telegram"]
    assert outbound.active(outbound.DEFAULTS) == []
    assert outbound.active({**OPTIONS, "ntfy_enabled": False, "telegram_token": ""}) == ["webhook"]
    assert not outbound.ready("ntfy", {**OPTIONS, "ntfy_topic": ""})
    assert not outbound.ready("email", OPTIONS)


def test_mask_url_keeps_only_the_host():
    assert outbound.mask_url(OPTIONS["webhook_url"]) == "https://hooks.example/…"
    assert outbound.mask_url("http://nodered.example:1880") == "http://nodered.example:1880"
    assert outbound.mask_url("https://hooks.example/?token=abc") == "https://hooks.example/…"
    assert outbound.mask_url("") == "" and outbound.mask_url("nonsense") == ""


# ------------------------------------------------------------------ building


def test_alert_event_from_the_alert_path():
    event = outbound.alert_event({**ALERT, "critical": True}, START)
    assert event == {
        "event": "alert",
        "check": "offline",
        "device": "Sim Loft Thermostat",
        "ieee": SENSOR,
        "network": "zigbee2mqtt",
        "title": "Sim Loft Thermostat is offline",
        "message": "No message since yesterday 22:40.",
        "critical": True,
        "time": "2026-06-01T12:00:00Z",
    }
    digest = outbound.alert_event({"kind": "digest", "title": "Zigbee overnight: 2 issues", "message": "x"}, START)
    assert digest["event"] == "summary" and "check" not in digest and "device" not in digest
    assert outbound.summary_event("Zigbee weekly summary: all good", "ok", START)["event"] == "summary"
    assert outbound.test_event(START)["event"] == "test"
    assert outbound.alert_event({**ALERT, "escalated": True}, START)["escalated"] is True
    long = outbound.alert_event({**ALERT, "message": "x" * 9000, "title": "a\x00b\x1b[0m"}, START)
    assert len(long["message"]) == outbound.MAX_MESSAGE and long["title"] == "ab[0m"


def test_webhook_request():
    event = outbound.alert_event(ALERT, START)
    request = outbound.build("webhook", OPTIONS, event)
    assert request.url == OPTIONS["webhook_url"]
    assert request.headers["X-Shepherd-Secret"] == "sim-secret-value"
    assert request.headers["Content-Type"].startswith("application/json")
    assert json.loads(request.body) == event
    assert "sim-secret-value" not in request.body.decode()
    plain = outbound.build("webhook", {**OPTIONS, "webhook_secret": ""}, event)
    assert "X-Shepherd-Secret" not in plain.headers
    with pytest.raises(ValueError):
        outbound.build("webhook", {**OPTIONS, "webhook_url": ""}, event)
    with pytest.raises(ValueError):
        outbound.build("webhook", {**OPTIONS, "webhook_secret": "a\r\nX-Evil: 1"}, event)


def test_ntfy_request_keeps_device_text_out_of_headers():
    nasty = {**ALERT, "title": "Sim Plug\r\nAuthorization: Bearer stolen", "critical": True}
    request = outbound.build("ntfy", OPTIONS, outbound.alert_event(nasty, START))
    assert request.url == "https://ntfy.example/"
    assert request.headers["Authorization"] == "Bearer tk_simsimsimsim"
    assert not any("\r" in v or "\n" in v or "stolen" in v for v in request.headers.values())
    body = json.loads(request.body)
    assert body["topic"] == "sim-home-alerts" and body["priority"] == 5
    assert body["message"] == ALERT["message"] and "Sim Plug" in body["title"]
    open_topic = outbound.build("ntfy", {**OPTIONS, "ntfy_token": ""}, outbound.alert_event(ALERT, START))
    assert "Authorization" not in open_topic.headers and "priority" not in json.loads(open_topic.body)
    with pytest.raises(ValueError):
        outbound.build("ntfy", {**OPTIONS, "ntfy_topic": ""}, outbound.alert_event(ALERT, START))


def test_telegram_request_is_plain_text():
    request = outbound.build("telegram", OPTIONS, outbound.alert_event(ALERT, START))
    assert request.url == f"https://api.telegram.org/bot{BOT}/sendMessage"
    body = json.loads(request.body)
    assert body["chat_id"] == "-1001234567"
    assert body["text"] == "Sim Loft Thermostat is offline\n\nNo message since yesterday 22:40."
    assert "parse_mode" not in body
    assert BOT not in request.body.decode() and BOT in request.secrets
    with pytest.raises(ValueError):
        outbound.build("telegram", {**OPTIONS, "telegram_token": BOT + "/../x"}, outbound.alert_event(ALERT, START))


# ------------------------------------------------------------------ sending


def test_scrub_removes_secrets_and_bot_tokens():
    text = outbound.scrub(f"<urlopen error https://api.telegram.org/bot{BOT}/sendMessage refused>", (BOT,))
    assert "AAsim" not in text and "***" in text
    assert BOT not in outbound.scrub(f"failed for bot{BOT}")  # even when the caller forgot to name it
    assert outbound.scrub("a\r\nb\x00c") == "a b c"
    assert len(outbound.scrub("x" * 1000)) == outbound.MAX_ERROR
    assert outbound.scrub("sent my secret!", ("my secret",)) == "sent ***!"


def test_send_delivered_with_a_fake_opener():
    opener = FakeOpener()
    request = outbound.build("webhook", OPTIONS, outbound.alert_event(ALERT, START))
    assert outbound.send(request, opener) == (True, "delivered")
    sent = opener.requests[0]
    assert sent.get_method() == "POST" and sent.full_url == OPTIONS["webhook_url"]
    assert sent.get_header("X-shepherd-secret") == "sim-secret-value"
    assert json.loads(sent.data)["device"] == "Sim Loft Thermostat"
    assert opener.timeouts == [outbound.TIMEOUT] and outbound.TIMEOUT == 10


def test_send_reports_http_errors_without_the_secret():
    def refuse(request):
        raise http_error(request.full_url, 403, "Forbidden")

    request = outbound.build("webhook", OPTIONS, outbound.alert_event(ALERT, START))
    assert outbound.send(request, FakeOpener(refuse)) == (False, "HTTP 403 Forbidden")

    def moved(request):
        raise http_error(request.full_url, 302, "Found")

    ok, text = outbound.send(request, FakeOpener(moved))
    assert not ok and text.startswith("HTTP 302 Found") and "redirects are not followed" in text


def test_send_scrubs_the_bot_token_from_every_failure():
    request = outbound.build("telegram", OPTIONS, outbound.alert_event(ALERT, START))

    def unauthorized(req):
        raise http_error(req.full_url, 401, "Unauthorized", b'{"ok":false,"description":"Unauthorized"}')

    def no_chat(req):
        raise http_error(req.full_url, 400, "Bad Request", b'{"ok":false,"description":"Bad Request: chat not found"}')

    def refused(req):
        raise urllib.error.URLError(f"connection refused for {req.full_url}")

    def odd(req):
        raise RuntimeError(req.full_url)

    def slow(_req):
        raise TimeoutError("timed out")

    assert outbound.send(request, FakeOpener(unauthorized)) == (False, "HTTP 401 Unauthorized")
    assert outbound.send(request, FakeOpener(no_chat)) == (False, "HTTP 400 Bad Request: Bad Request: chat not found")
    assert outbound.send(request, FakeOpener(slow)) == (False, "No answer within 10 s")
    for answer in (refused, odd):
        ok, text = outbound.send(request, FakeOpener(answer))
        assert not ok and "AAsim" not in text and BOT.split(":")[0] not in text


def test_error_text_uses_the_standard_words_not_the_receivers():
    def odd_reason(request):
        raise http_error(request.full_url, 403, "<b>Call 0800 SIM now</b>")

    def odd_code(request):
        raise http_error(request.full_url, 799, "Made Up")

    request = outbound.build("webhook", OPTIONS, outbound.alert_event(ALERT, START))
    assert outbound.send(request, FakeOpener(odd_reason)) == (False, "HTTP 403 Forbidden")
    assert outbound.send(request, FakeOpener(odd_code)) == (False, "HTTP 799")
    assert outbound.send(request, FakeOpener(lambda r: FakeResponse(503))) == (False, "HTTP 503 Service Unavailable")


def test_redirects_are_not_followed():
    handler = outbound._NoRedirect()
    assert handler.redirect_request(None, None, 302, "Found", {}, "file:///etc/passwd") is None
    assert handler.redirect_request(None, None, 307, "Temporary Redirect", {}, "https://other.example/") is None
    assert any(isinstance(h, outbound._NoRedirect) for h in outbound.OPENER.handlers)


def test_publish_fans_out_to_the_places_that_are_on(tmp_path):
    places, opener = make(tmp_path, {**OPTIONS, "ntfy_enabled": False})
    assert places.labels() == ["Webhook", "Telegram"]
    assert places.publish(outbound.alert_event(ALERT, START)) == ["webhook", "telegram"]
    assert opener.requests == []  # nothing is sent on the caller's thread
    assert places.drain() == 2
    assert [r.full_url.split("/")[2] for r in opener.requests] == ["hooks.example", "api.telegram.org"]
    assert places.results["webhook"] == {"at": "2026-06-01T12:00:00+00:00", "ok": True, "text": "delivered"}
    assert "ntfy" not in places.results


def test_nothing_on_means_nothing_sent(tmp_path):
    places, opener = make(tmp_path, dict(outbound.DEFAULTS))
    assert places.publish(outbound.alert_event(ALERT, START)) == []
    assert places.drain() == 0 and opener.requests == []


def test_one_failing_place_does_not_stop_the_others(tmp_path, caplog):
    def answer(request):
        if "hooks.example" in request.full_url:
            raise http_error(request.full_url, 403, "Forbidden")
        if "telegram" in request.full_url:
            raise urllib.error.URLError(f"no route to {request.full_url}")
        return FakeResponse()

    places, _ = make(tmp_path, answer=answer)
    with caplog.at_level(logging.INFO):
        places.publish(outbound.alert_event(ALERT, START))
        assert places.drain() == 3
    assert places.results["webhook"]["text"] == "HTTP 403 Forbidden" and not places.results["webhook"]["ok"]
    assert places.results["ntfy"]["ok"]
    assert not places.results["telegram"]["ok"]
    # The log and the saved results name the place and the error, never a secret or the webhook address.
    saved = (tmp_path / "outbound.json").read_text(encoding="utf-8")
    for text in (caplog.text, saved, json.dumps(places.status())):
        for secret in (BOT, "AAsim", "sim-secret-value", "tk_simsimsimsim", "sim-path-credential"):
            assert secret not in text
    assert "Webhook: not delivered: HTTP 403 Forbidden" in caplog.text


def test_publish_never_raises_and_a_full_queue_drops(tmp_path, monkeypatch):
    places, _ = make(tmp_path, {**OPTIONS, "ntfy_enabled": False, "telegram_enabled": False})
    monkeypatch.setattr(outbound, "active", lambda options: 1 / 0)
    assert places.publish(outbound.alert_event(ALERT, START)) == []
    monkeypatch.undo()
    for _ in range(outbound.QUEUE_SIZE):
        assert places.publish(outbound.alert_event(ALERT, START)) == ["webhook"]
    assert places.publish(outbound.alert_event(ALERT, START)) == []
    assert places.results["webhook"]["text"] == "Not sent: too many messages waiting"


def test_last_results_survive_a_restart_and_bad_files(tmp_path):
    places, _ = make(tmp_path)
    places.publish(outbound.test_event(START))
    places.drain()
    again, _ = make(tmp_path)
    assert again.results == places.results and set(again.results) == set(outbound.PLACES)
    (tmp_path / "outbound.json").write_text('{"webhook": {"at": 5}, "smtp": {}, "ntfy": "x"}', encoding="utf-8")
    assert make(tmp_path)[0].results == {}
    (tmp_path / "outbound.json").write_text("not json", encoding="utf-8")
    assert make(tmp_path)[0].results == {}


def test_test_button_sends_to_one_place_even_when_it_is_off(tmp_path):
    places, opener = make(tmp_path, {**OPTIONS, "webhook_enabled": False})
    assert places.test("smtp") == {"ok": False, "text": "Unknown place"}
    assert places.test("webhook", wait=0)["pending"] is True
    assert places.drain() == 1
    assert json.loads(opener.requests[0].data)["event"] == "test"
    assert places.results["webhook"]["ok"]
    empty, opener = make(tmp_path, dict(outbound.DEFAULTS))
    assert empty.test("telegram") == {"ok": False, "text": "Not set up yet"}
    assert opener.requests == []


def test_test_button_gets_the_result_from_the_worker(tmp_path):
    def refuse(request):
        raise http_error(request.full_url, 403, "Forbidden")

    opener = FakeOpener(refuse)
    places = outbound.Outbound(dict(OPTIONS), str(tmp_path / "o.json"), opener=opener, clock=lambda: START)
    result = places.test("webhook", wait=5)
    assert result == {"at": "2026-06-01T12:00:00+00:00", "ok": False, "text": "HTTP 403 Forbidden"}


def test_status_for_the_page_has_flags_not_secrets(tmp_path):
    places, _ = make(tmp_path)
    status = places.status()
    assert status["webhook"] == {
        "enabled": True,
        "ready": True,
        "url": "https://hooks.example/…",
        "secret_saved": True,
        "last": None,
    }
    assert status["ntfy"]["topic"] == "sim-home-alerts" and status["ntfy"]["token_saved"] is True
    assert status["telegram"]["chat_id"] == "-1001234567" and status["telegram"]["token_saved"] is True
    text = json.dumps(status)
    for secret in (BOT, "sim-secret-value", "tk_simsimsimsim", "sim-path-credential"):
        assert secret not in text


# ------------------------------------------------------------------ wiring


def test_sidebar_snapshot_has_no_outbound_options(make_tracker):
    tracker = make_tracker(options=dict(OPTIONS))
    text = tracker.snapshot_json().decode("utf-8")
    assert not outbound.OPTION_KEYS & set(json.loads(text)["options"])
    for secret in (BOT, "sim-secret-value", "tk_simsimsimsim", "hooks.example", "sim-home-alerts"):
        assert secret not in text


def test_quiet_hours_hold_the_places_too(make_tracker, clock, tmp_path):
    """The places hang off the alerts the existing path decides to send, so a held alert reaches none."""
    options = {**OPTIONS, "quiet_hours": True, "quiet_start": "23:00", "quiet_end": "07:00"}
    tracker = make_tracker(options=options)
    places, opener = make(tmp_path, options)

    def check() -> None:
        issues, _ = tracker.evaluate_health()
        plan = tracker.plan_alerts(issues, {"battery_low"})
        for issue in plan["send"]:
            places.publish(outbound.alert_event({**issue, "title": issue["name"], "message": issue["detail"]}))
        if plan["digest"]:
            places.publish(outbound.alert_event({"kind": "digest", "title": plan["digest"][0], "message": "x"}))
        places.drain()

    clock.now = datetime(2026, 6, 1, 22, 0, tzinfo=timezone.utc).timestamp()
    send(tracker, "bridge/devices", [z2m_device(SENSOR, "Sim Kitchen Button")])
    send(tracker, "Sim Kitchen Button", {"battery": 80})
    check()
    clock.now = datetime(2026, 6, 1, 23, 30, tzinfo=timezone.utc).timestamp()
    send(tracker, "Sim Kitchen Button", {"battery": 5})
    check()
    assert opener.requests == []
    clock.now = datetime(2026, 6, 2, 7, 1, tzinfo=timezone.utc).timestamp()
    check()
    bodies = [json.loads(r.data) for r in opener.requests if "hooks.example" in r.full_url]
    assert [b["event"] for b in bodies] == ["summary"]


def _function(name: str, cls: str | None = None, source: str = MAIN) -> str:
    """Source of a function of the app, which can't be imported in tests (see test_header_injection)."""
    tree = ast.parse(source)
    scope = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == cls).body if cls else tree.body
    node = next(n for n in scope if isinstance(n, ast.FunctionDef) and n.name == name)
    return ast.get_source_segment(source, node) or ""


def test_main_fans_out_only_where_an_alert_is_already_sent():
    assert "steps = [lambda: places.publish(outbound.alert_event(data))]" in _function("_send", "Alerts", ALERTS)
    assert "places.publish(" in _function("_escalate", "Alerts", ALERTS)
    assert "channels.extend(places.labels())" in _function("test", "Alerts", ALERTS)
    for name in ("send_weekly_summary", "send_daily_summary"):
        body = _function(name, source=SUMMARY)
        gate = body.index('if options.get("alerts_enabled", True):')
        assert body.index("places.publish(outbound.summary_event(title, message))") > gate
    # Nothing else sends: quiet hours, pause, mute and repeat are decided before these points.
    assert (MAIN + ALERTS + SUMMARY).count("places.publish(") == 4


def test_main_keeps_secrets_from_the_page():
    assert "for key in SETTINGS if key not in outbound.SECRETS}" in _function("settings_payload")
    assert '"outbound": places.status()' in _function("settings_payload")
    assert "**outbound.VALIDATORS" in APP_OPTIONS and "**outbound.DEFAULTS" in APP_OPTIONS
    assert "outbound.clean_loaded(options)" in _function("load_options")
    # The settings log line names the changed keys, never their values.
    assert '_LOGGER.info("Settings changed: %s (saved to app configuration: %s)", ", ".join(clean), persisted)' in MAIN


def test_options_in_config():
    config = yaml.safe_load((ROOT / "z2m_tracker/config.yaml").read_text(encoding="utf-8"))
    for key, default in outbound.DEFAULTS.items():
        assert config["options"][key] == default
    for key in outbound.SECRETS:
        assert config["schema"][key] == "password?"
    for place in outbound.PLACES:
        assert config["schema"][f"{place}_enabled"] == "bool?"
    labels = yaml.safe_load((ROOT / "z2m_tracker/translations/en.yaml").read_text(encoding="utf-8"))
    assert outbound.OPTION_KEYS <= set(labels["configuration"])


# ------------------------------------------------------------------ a slow receiver


class Hanging:
    """An opener whose webhook never answers until `release` is set; the other places answer at once."""

    def __init__(self) -> None:
        self.release = threading.Event()
        self.started = threading.Event()
        self.calls: list[str] = []

    def open(self, request, timeout=None):
        host = request.full_url.split("/")[2]
        self.calls.append(host)
        if host == "hooks.example":
            self.started.set()
            assert self.release.wait(5)
        return FakeResponse()


def test_a_request_is_given_up_at_the_deadline(tmp_path):
    opener = Hanging()
    places = outbound.Outbound(dict(OPTIONS), str(tmp_path / "o.json"), opener=opener, start=False, deadline=0.05)
    try:
        places.publish(outbound.alert_event(ALERT, START))
        assert places.drain() == 3  # the calling thread is back although the webhook never answered
        assert places.results["webhook"]["ok"] is False
        assert places.results["webhook"]["text"] == "No answer within 0.05 s"
        assert places.results["ntfy"]["ok"] and places.results["telegram"]["ok"]
        assert places.in_flight("webhook") and not places.in_flight("ntfy")
        # While that request is still stuck, the place sends nothing new: one in flight at most.
        for _ in range(5):
            places.publish(outbound.alert_event(ALERT, START))
        places.drain()
        assert opener.calls.count("hooks.example") == 1
        assert places.results["webhook"]["text"] == "Not sent: the last message is still waiting for an answer"
        assert opener.calls.count("ntfy.example") == 6
        helper = places._stuck["webhook"]
    finally:
        opener.release.set()
    helper.join(5)
    # The answer that came too late changes nothing, and the place sends again.
    assert places.results["webhook"]["text"].startswith("Not sent")
    assert not places.in_flight("webhook")
    places.publish(outbound.alert_event(ALERT, START))
    places.drain()
    assert places.results["webhook"]["ok"] is True and opener.calls.count("hooks.example") == 2


def test_default_deadline_covers_the_whole_request():
    assert outbound.TIMEOUT < outbound.DEADLINE <= 20
    assert outbound.Outbound(dict(OPTIONS), start=False).deadline == outbound.DEADLINE
    assert f"No answer within {outbound.DEADLINE:g} s" == "No answer within 15 s"


def test_a_hanging_place_does_not_hold_up_the_others(tmp_path):
    """With the workers running: ntfy and Telegram are delivered while the webhook is still stuck."""
    opener = Hanging()
    places = outbound.Outbound(dict(OPTIONS), str(tmp_path / "o.json"), opener=opener, deadline=30)
    try:
        places.publish(outbound.alert_event(ALERT, START))
        assert opener.started.wait(5)
        assert places.test("ntfy", wait=5)["ok"] is True
        assert places.test("telegram", wait=5)["ok"] is True
        assert "webhook" not in places.results
        # The page's test of the stuck place still comes back within its wait.
        assert places.test("webhook", wait=0.05) == {"ok": False, "pending": True, "text": "Still sending"}
    finally:
        opener.release.set()


def test_each_place_has_its_own_capped_queue(tmp_path):
    places, _ = make(tmp_path)
    for _ in range(outbound.QUEUE_SIZE):
        places.queues["webhook"].put_nowait((None, None))
    assert places.publish(outbound.alert_event(ALERT, START)) == ["ntfy", "telegram"]
    assert places.results["webhook"]["text"] == "Not sent: too many messages waiting"
    assert places.queues["ntfy"].qsize() == 1 and places.queues["telegram"].qsize() == 1
