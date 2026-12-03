"""Wi-Fi health: signal in dBm and restarts."""

from __future__ import annotations

from datetime import datetime, timezone

import health
from conftest import START

IEEE = "0xff57020000000031"


def iso(seconds_ago: float) -> str:
    return datetime.fromtimestamp(START - seconds_ago, tz=timezone.utc).isoformat(timespec="seconds")


def record(**overrides) -> dict:
    base = {
        "ieee": IEEE,
        "instance": "wifi",
        "type": "EndDevice",
        "status": "active",
        "availability": "online",
        "availability_since": iso(86400),
        "last_seen": iso(60),
        "interview_state": "SUCCESSFUL",
        "readings": {},
        "battery": None,
        "update": None,
        "lost_bindings": [],
        "muted": {},
    }
    base.update(overrides)
    return base


def issues(rec, summary=None, options=None):
    return health.device_issues(rec, summary or {}, options or {}, START, [])


def rssi(avg_24h=None, avg_week=None, today=None):
    return {"rssi": {"avg_24h": avg_24h, "avg_week": avg_week, "today": today, "hourly": []}}


def test_wifi_weak_signal_below_minus_75():
    found = [i for i in issues(record(), rssi(-79, -78, -79)) if i["kind"] == "weak_signal"]
    assert len(found) == 1
    assert found[0]["msg"] == "weak_signal_dbm" and found[0]["params"] == {"dbm": -79}
    assert found[0]["detail"] == "Average Wi-Fi signal -79 dBm over the last 24 hours."


def test_wifi_signal_ok_at_minus_70():
    assert not [i for i in issues(record(), rssi(-70, -70, -70)) if i["kind"] in ("weak_signal", "signal_drop")]


def test_wifi_signal_drop_10db():
    found = [i for i in issues(record(), rssi(-68, -58, -68)) if i["kind"] == "signal_drop"]
    assert len(found) == 1
    assert found[0]["msg"] == "signal_drop_dbm" and found[0]["params"] == {"today": -68, "drop": 10}
    assert found[0]["detail"] == "Wi-Fi signal today -68 dBm, 10 dB below the previous week."
    assert not [i for i in issues(record(), rssi(-66, -58, -66)) if i["kind"] == "signal_drop"]


def test_reboots_three_in_24h_warns():
    rec = record(reboots=[iso(3600 * 30), iso(3600 * 5), iso(3600 * 3), iso(600)])
    found = [i for i in issues(rec) if i["kind"] == "reboots"]
    assert len(found) == 1
    assert found[0]["severity"] == "warning" and found[0]["params"] == {"n": 3}
    assert found[0]["detail"] == "Restarted 3 times in the last 24 hours. Usually power supply or a weak Wi-Fi signal."


def test_two_reboots_no_issue():
    rec = record(reboots=[iso(3600 * 5), iso(600)])
    assert "reboots" not in [i["kind"] for i in issues(rec)]


def test_zigbee_device_ignores_rssi_fields():
    rec = record(instance="zigbee2mqtt", ieee="0x00124b0000000001")
    assert not [i for i in issues(rec, rssi(-90, -60, -90)) if i["kind"] in ("weak_signal", "signal_drop")]


def test_reboots_check_listed():
    keys = [c[0] for c in health.CHECKS]
    assert "reboots" in keys and keys.index("reboots") < keys.index("joined")
    assert health.KIND_LABELS["reboots"] == "Rebooting a lot"
