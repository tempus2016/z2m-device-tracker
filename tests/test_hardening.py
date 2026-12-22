"""Fixes from the November 2026 security review: what untrusted input may not do."""

from __future__ import annotations

import importlib.util
import json
import os
import stat
from pathlib import Path

import community
import feedback
import ha
import standalone
import tracker_groups
import tracker_intake
from backup_history import BackupHistory
from conftest import PLUG, SENSOR, coordinator, events_of, send, z2m_device
from ha import HomeAssistant

ROOT = Path(__file__).resolve().parent.parent


def load_script(name: str):
    spec = importlib.util.spec_from_file_location(f"{name}_script", ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


ratings_script = load_script("community_ratings")
battery_script = load_script("update_battery_library")

LINK = "[Sign in](https://evil.example)"


# ------------------------------------------------------------------ notifications


def sent_by(tmp_path, service: str) -> dict:
    home = HomeAssistant(str(tmp_path))
    home.token = "token"
    calls = []
    home._request = lambda method, path, body=None: calls.append((path, body))
    home.notify(service, f"{LINK} offline", f"{LINK} stopped reporting")
    return {"path": calls[0][0], **calls[0][1]}


def test_notify_services_cannot_be_given_links(tmp_path):
    drawer = sent_by(tmp_path, "notify.persistent_notification")
    assert drawer["path"] == "/services/notify/persistent_notification"
    assert "[Sign in](" not in drawer["title"] and "[Sign in](" not in drawer["message"]
    assert "https://" not in drawer["message"]
    # The phone app shows plain text, so names stay as they are.
    assert sent_by(tmp_path, "notify.mobile_app_phone")["message"] == f"{LINK} stopped reporting"


def test_the_token_is_never_sent_on_to_a_redirect():
    assert ha._NoRedirect().redirect_request(None, None, 302, "Found", {}, "https://evil.example/") is None
    assert any(isinstance(h, ha._NoRedirect) for h in ha._OPENER.handlers)


# ------------------------------------------------------------------ bug report text


def test_redaction_catches_quoted_keys_and_logins_in_addresses():
    assert "hunter2" not in feedback.redact('{"mqtt_password": "hunter2"}')
    assert "hunter2" not in feedback.redact("password: 'hunter2'")
    assert "abc123" not in feedback.redact('{"access_token":"abc123"}')
    assert "s3cret" not in feedback.redact("HA_URL http://admin:s3cret@homeassistant:8123 refused")
    assert "dXNlcjpwYXNz" not in feedback.redact("Authorization: Basic dXNlcjpwYXNz")
    assert feedback.redact("token=abc&x=1") == "token=[hidden]&x=1"


# ------------------------------------------------------------------ made-up devices


def joined(n: int) -> dict:
    return {"type": "device_joined", "data": {"ieee_address": f"0x{n:016x}", "friendly_name": f"fake {n}"}}


def test_join_events_add_a_limited_number_of_new_devices_an_hour(tracker, clock, monkeypatch):
    monkeypatch.setattr(tracker_intake, "MAX_EVENT_DEVICES", 3)
    send(tracker, "bridge/devices", [coordinator(), z2m_device(SENSOR, "Sensor")])
    notified = []
    tracker.on_event = notified.append
    for n in range(1, 11):
        send(tracker, "bridge/event", joined(n))
    assert len(tracker.data["devices"]) == 2 + 3
    assert len(notified) == 3
    # A device the tracker knows is never held back, and the limit lifts with time.
    send(
        tracker, "bridge/event", {"type": "device_joined", "data": {"ieee_address": SENSOR, "friendly_name": "Sensor"}}
    )
    assert len(notified) == 4
    clock.advance(hours=1, seconds=1)
    send(tracker, "bridge/event", joined(50))
    assert f"0x{50:016x}" in tracker.data["devices"]


def test_the_device_list_stops_at_the_overall_limit(tracker, monkeypatch):
    monkeypatch.setattr(tracker_intake, "MAX_DEVICES", 5)
    devices = [coordinator(), *(z2m_device(f"0x{n:016x}", f"fake {n}") for n in range(1, 30))]
    send(tracker, "bridge/devices", devices)
    assert len(tracker.data["devices"]) == 5


def test_groups_keep_only_real_addresses_and_a_limited_number(tracker, monkeypatch):
    monkeypatch.setattr(tracker_groups, "MAX_GROUPS", 2)
    send(tracker, "bridge/devices", [coordinator(), z2m_device(SENSOR, "Sensor")])
    groups = [
        {
            "id": 1,
            "friendly_name": "g1",
            "members": [{"ieee_address": SENSOR}, {"ieee_address": "<b>x</b>"}, {"ieee_address": 7}],
        },
        {"id": {"a": 1}, "friendly_name": "bad id", "members": []},
        {"id": "x" * 500, "friendly_name": "g2", "members": []},
        {"id": 3, "friendly_name": "g3", "members": []},
    ]
    send(tracker, "bridge/groups", groups)
    members = tracker.group_members["zigbee2mqtt"]
    assert members["1"] == [SENSOR]
    assert len(members) == 2 and all(len(gid) <= 64 for gid in members)


def test_update_and_pairing_fields_are_cleaned(tracker):
    send(tracker, "bridge/devices", [coordinator(), z2m_device(PLUG, "Plug", "Router")])
    send(
        tracker, "Plug", {"update": {"state": "available", "installed_version": {"x": 1}, "latest_version": "v" * 5000}}
    )
    update = tracker.data["devices"][PLUG]["update"]
    assert update["installed_version"] is None and len(update["latest_version"]) == 64
    send(tracker, "Plug", {"update": {"state": "available", "installed_version": 16777218, "latest_version": 16777220}})
    assert tracker.data["devices"][PLUG]["update"]["installed_version"] == 16777218
    send(tracker, "Plug", {"update": {"state": "updating", "progress": "<i>", "remaining": 30}})
    update = tracker.data["devices"][PLUG]["update"]
    assert update["progress"] is None and update["remaining"] == 30
    tracker._handle_permit_request("zigbee2mqtt", json.dumps({"time": 254, "device": {"not": "text"}}))
    assert tracker._permit_hint["zigbee2mqtt"]["device"] is None
    tracker._handle_permit_request("zigbee2mqtt", json.dumps({"time": 254, "device": "x" * 5000}))
    assert len(tracker._permit_hint["zigbee2mqtt"]["device"]) == 256


# ------------------------------------------------------------------ restore


def test_restore_cleans_events_and_network_state(tracker):
    send(tracker, "bridge/devices", [coordinator(), z2m_device(SENSOR, "Sensor")])
    backup = json.loads(tracker.backup())
    backup["history"]["events"] = [
        {"time": 5, "ieee": SENSOR, "name": ["x"], "kind": "k" * 500, "detail": {"a": 1}},
        "not an event",
    ]
    backup["history"]["bridges"] = {"zigbee2mqtt": {"state": "weird", "outages": "nope", "info": [1]}, "other": 3}
    assert tracker.restore(backup)["ok"]
    (event,) = tracker.data["events"]
    assert event["time"] == "" and event["name"] is None and event["detail"] == "" and len(event["kind"]) == 64
    assert tracker.data["bridges"] == {
        "zigbee2mqtt": {"state": None, "since": None, "outages": [], "restarts": [], "info": {}, "health": {}}
    }
    # Network state keeps working after it: this raised before.
    send(tracker, "bridge/state", "offline")
    assert events_of(tracker, "network offline")


# ------------------------------------------------------------------ files


def test_coordinator_backup_copies_are_private(tmp_path):
    old = os.umask(0o022)
    try:
        history = BackupHistory(str(tmp_path))
        backup = {"channel": 15, "pan_id": "1a62", "extended_pan_id": "d" * 16, "network_key": {"key": "0" * 32}}
        raw = json.dumps(backup).encode()
        assert history.consider("zigbee2mqtt", raw, backup, "2026-06-01T03:00:00+00:00", 1.0, None)
        copies = [p for p in tmp_path.iterdir() if p.name != "index.json"]
        assert copies and all(stat.S_IMODE(p.stat().st_mode) == 0o600 for p in copies)
        # A copy an older version left readable by everyone is tightened when the index is next read.
        os.chmod(copies[0], 0o644)
        BackupHistory(str(tmp_path)).rows("zigbee2mqtt")
        assert stat.S_IMODE(copies[0].stat().st_mode) == 0o600
    finally:
        os.umask(old)


# ------------------------------------------------------------------ sign-in limits


def test_trusted_proxies_are_the_only_callers_believed_about_their_visitors():
    trusted = standalone.trusted_proxies("172.18.0.2, 10.9.0.0/24, nonsense")
    assert len(trusted) == 2
    everyone = (standalone.EVERYONE, standalone.LOGIN_TRIES_TOTAL)
    tries = standalone.LOGIN_TRIES
    # No shared count for the proxy: nobody can use it up to lock the other visitors out.
    assert standalone.throttle_keys("172.18.0.2", "198.51.100.7", trusted) == [
        ("172.18.0.2>198.51.100.7", tries),
        everyone,
    ]
    assert standalone.throttle_keys("10.9.0.44", "198.51.100.7", trusted) == [
        ("10.9.0.44>198.51.100.7", tries),
        everyone,
    ]
    # Anyone else is counted by their own address, whatever header they send.
    assert standalone.throttle_keys("192.168.1.50", "198.51.100.7", trusted) == [("192.168.1.50", tries), everyone]
    assert standalone.trusted_proxies(None) == []


def test_all_callers_together_have_a_limit():
    throttle = standalone.LoginThrottle(lambda: 1000.0)
    for n in range(standalone.LOGIN_TRIES_TOTAL):
        for key, _tries in standalone.throttle_keys(f"203.0.113.{n % 250}", None):
            throttle.failed(key)
    keys = standalone.throttle_keys("198.51.100.1", None)
    assert any(throttle.blocked(key, tries) for key, tries in keys)


# ------------------------------------------------------------------ community ratings


def rating_issue(number: int, user: str, verdict: str = "avoid") -> dict:
    fields = {
        "schema": 1,
        "vendor": "FakeCo",
        "model": "FK-1",
        "verdict": verdict,
        "devices": 1,
        "months": 6,
        "reporter": f"{number:016x}",
    }
    text = "\n".join(f"{k}: {v}" for k, v in fields.items())
    return {
        "number": number,
        "body": f"### Report\n\n```yaml\n{text}\n```\n\n### Comment\n\n_No response_\n",
        "user": {"login": user},
        "created_at": f"2026-11-{number:02d}T10:00:00Z",
        "labels": [{"name": "rating"}],
    }


def test_reports_from_new_accounts_wait():
    issues = [rating_issue(n, f"user{n}") for n in range(1, 6)]
    accounts = {"user1": "2020-01-01T00:00:00Z", "user2": "2026-11-20T00:00:00Z", "user3": "2026-10-20T00:00:00Z"}
    reports, skipped = ratings_script.collect(issues, accounts, today="2026-11-29")
    # user2 is nine days old, user4 and user5 are unknown (deleted accounts).
    assert sorted(r["issue"] for r in reports) == [1, 3] and skipped == 3
    # Without account dates (a saved list of issues) every report counts, as before.
    assert len(ratings_script.collect(issues)[0]) == 5


def test_the_pull_request_lists_changed_verdicts_with_their_issues():
    issues = [rating_issue(n, f"user{n}") for n in range(1, 6)]
    issues[0]["body"] = issues[0]["body"].replace("FakeCo", "Fake`Co")
    reports, _ = ratings_script.collect(issues)
    models = community.aggregate(reports)
    text = ratings_script.changes({}, models, reports)
    assert "no verdict → avoid" in text and "#1 #2 #3 #4 #5" in text and "0 recommend, 0 ok, 5 avoid" in text
    assert text.count("`") == 2
    assert ratings_script.changes(models, models, reports) == "No verdict changed."


def test_a_ratings_file_with_wrong_types_is_refused():
    good = {
        "vendor": "FakeCo",
        "model": "FK-1",
        "reports": 6,
        "counts": {"recommend": 1, "ok": 1, "avoid": 4},
        "verdict": "avoid",
    }
    assert community._valid_file(community.ratings_file({"k": good}, "2026-11-01T00:00:00Z"))
    for bad in (
        {**good, "reports": "6"},
        {**good, "counts": {"avoid": "x"}},
        {**good, "counts": None},
        {**good, "reports": True},
    ):
        assert not community._valid_file(community.ratings_file({"k": bad}, "2026-11-01T00:00:00Z"))


def test_the_battery_library_takes_upstream_as_plain_text():
    upstream = {
        "devices": [
            {"manufacturer": "Fake\nCo", "model": "M" * 500, "battery_type": "CR2032", "battery_quantity": 2},
            {"manufacturer": "FakeCo", "model": "FK-2", "battery_type": "AA", "battery_quantity": 10**9},
            {"manufacturer": "FakeCo", "model": "FK-3", "battery_type": "AA", "battery_quantity": "many"},
            "junk",
        ]
    }
    assert battery_script.convert(upstream)["devices"] == [["FakeCo", "M" * 120, "", "CR2032", 2]]


def test_log_lines_in_a_report_lose_addresses_and_host_names():
    line = "MQTT: Nothing is accepting connections at 203.0.113.9:1883 (broker.my-house.example)"
    out = feedback.redact(line, None, ["broker.my-house.example"])
    assert out == "MQTT: Nothing is accepting connections at [address]:1883 ([host])"
    # What the user typed keeps its numbers: four of them with dots are as likely a firmware version.
    assert feedback.redact("Firmware 1.0.1.2 drops off") == "Firmware 1.0.1.2 drops off"
    report = feedback.build("bug", {"title": "t", "what_happened": "on 1.0.1.2"}, {}, [line], [], hosts=[])
    assert "203.0.113.9" not in report["markdown"] and "1.0.1.2" in report["markdown"]
