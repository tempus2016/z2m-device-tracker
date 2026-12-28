"""Alert replay (alert_replay.py): how many alerts the last 30 days would have given with other settings."""

from __future__ import annotations

import copy
import json
import re
from datetime import datetime, timezone
from pathlib import Path

import alert_replay as ar
import pytest
from conftest import START, send, z2m_device

ROOT = Path(__file__).resolve().parent.parent
WWW = ROOT / "z2m_tracker/app/www"
UTC = timezone.utc
HOUR = 3600
DAY = 86400
A, B, C, D = (f"0xf00dcafe0000000{n}" for n in range(1, 5))
BASE = {
    "alerts_enabled": True,
    "notify_checks": [
        "offline",
        "weak_signal",
        "battery_low",
        "leak",
        "router_outage",
        "power_loss",
        "network_offline",
    ],
    "disabled_checks": [],
    "offline_alert_minutes": 60,
    "critical_offline_minutes": 5,
    "alert_repeat_hours": 24,
    "weak_signal_lqi": 30,
    "battery_alert_percent": 15,
    "quiet_hours": False,
    "quiet_start": "23:00",
    "quiet_end": "07:00",
}


def iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, tz=UTC).isoformat(timespec="seconds")


def ago(days: float = 0, hours: float = 0) -> float:
    return START - days * DAY - hours * HOUR


def outage(start: float, minutes: float | None) -> dict:
    return {"start": iso(start), "end": None if minutes is None else iso(start + minutes * 60)}


def device(ieee: str, name: str, *outages: dict, **extra) -> dict:
    return {
        "ieee": ieee,
        "friendly_name": name,
        "status": "active",
        "type": "EndDevice",
        "instance": "zigbee2mqtt",
        "availability": "online",
        "first_seen": iso(ago(60)),
        "outages": list(outages),
        **extra,
    }


def history(*devices: dict, options: dict | None = None, **data) -> ar.History:
    data = {"devices": {d["ieee"]: d for d in devices}, **data}
    return ar.History(data, START, UTC, options or BASE)


def opts(**changes) -> dict:
    return {**BASE, **changes}


def log_entry(kind: str, ieee: str, name: str, first: float, hours: float = 1) -> dict:
    times = {"first": iso(first), "cleared": iso(first + hours * HOUR)}
    return {"kind": kind, "ieee": ieee, "name": name, "instance": "zigbee2mqtt", **times}


def what(result: dict) -> dict:
    return {row["what"]: row for row in result["not_tested"]}


# ---------------------------------------------------------------- offline


def test_only_outages_longer_than_the_delay_alert():
    past = history(device(A, "Sim Plug", outage(ago(5), 90), outage(ago(3), 30), outage(ago(1), 200)))
    assert ar.replay(past, BASE)["alerts"] == 2
    assert ar.replay(past, opts(offline_alert_minutes=10))["alerts"] == 3
    assert ar.replay(past, opts(offline_alert_minutes=180))["alerts"] == 1
    assert ar.replay(past, opts(offline_alert_minutes=600))["alerts"] == 0


def test_an_outage_that_lasts_the_delay_exactly_is_over_before_the_alert():
    past = history(device(A, "Sim Plug", outage(ago(5), 60)))
    assert ar.replay(past, BASE)["alerts"] == 0


def test_an_outage_still_running_alerts_once():
    past = history(device(A, "Sim Plug", outage(ago(hours=5), None), availability="offline"))
    result = ar.replay(past, BASE)
    assert result["alerts"] == 1
    assert result["daily"] == {iso(ago(hours=4))[:10]: 1}


def test_a_critical_device_uses_its_own_delay():
    past = history(device(A, "Sim Siren", outage(ago(5), 30), critical=True))
    assert ar.replay(past, BASE)["alerts"] == 1
    assert ar.replay(past, opts(critical_offline_minutes=45))["alerts"] == 0


@pytest.mark.parametrize(
    "extra",
    [{"status": "stored"}, {"status": "removed"}, {"type": "Coordinator"}, {"muted": {"offline": None}}],
)
def test_devices_that_are_not_checked_are_left_out(extra):
    past = history(device(A, "Sim Plug", outage(ago(5), 300), **extra))
    assert ar.replay(past, BASE)["alerts"] == 0


def test_an_ignore_with_an_end_does_not_hide_the_days_before_it():
    past = history(device(A, "Sim Plug", outage(ago(5), 300), muted={"offline": iso(START + DAY)}))
    assert ar.replay(past, BASE)["alerts"] == 1


def test_a_power_cut_is_one_alert_where_the_live_rules_group_it():
    names = ("Sim Lamp", "Sim Plug", "Sim Strip", "Sim Fan")
    lost = [
        device(i, n, outage(ago(5), 300), area="Sim Room", type="Router", power_source="Mains (single phase)")
        for i, n in zip((A, B, C, D), names, strict=True)
    ]
    # A battery device that stayed online is what tells a power cut from a mesh problem.
    sensor = device("0xf00dcafe00000005", "Sim Sensor", area="Sim Room", power_source="Battery")
    assert ar.replay(history(*lost, sensor), BASE)["alerts"] == 1
    assert ar.replay(history(*lost), BASE)["alerts"] == 4
    # In rooms of their own nothing says they went down together.
    apart = [{**d, "area": f"Sim Room {n}", "outages": [outage(ago(5 + n), 300)]} for n, d in enumerate(lost)]
    assert ar.replay(history(*apart), BASE)["alerts"] == 4


# ---------------------------------------------------------------- quiet hours, repeats


def test_quiet_hours_turn_night_alerts_into_one_digest():
    night = START - START % DAY - 2 * DAY + 1 * HOUR  # 01:00
    past = history(
        device(A, "Sim Plug", outage(night, 180)),
        device(B, "Sim Lamp", outage(night + 600, 900)),
        device(C, "Sim Siren", outage(night + 1200, 180), critical=True),
    )
    loud = ar.replay(past, BASE)
    assert (loud["alerts"], loud["digests"]) == (3, 0)
    quiet = ar.replay(past, opts(quiet_hours=True))
    # The critical one goes out at once, the other two in one digest.
    assert (quiet["alerts"], quiet["digests"]) == (2, 1)
    assert quiet["told"][("offline", C, "Sim Siren")] == [1, 0]
    assert quiet["told"][("offline", A, "Sim Plug")] == [0, 1]
    changes = {d["name"]: d["change"] for d in ar.compare(past, BASE, opts(quiet_hours=True))["differences"]}
    assert changes == {"Sim Plug": "digest", "Sim Lamp": "digest"}


def test_the_repeat_hold_covers_threshold_checks():
    midnight = START - START % DAY
    rows = [[midnight - n * DAY, 10 if n % 2 else 40] for n in range(8, 0, -1)]
    past = history(device(A, "Sim Sensor", battery=40), bat={A: rows})
    often = ar.replay(past, opts(alert_repeat_hours=0))["checks"]["battery_low"]
    held = ar.replay(past, opts(alert_repeat_hours=168))["checks"]["battery_low"]
    assert often == 4
    assert held < often


# ---------------------------------------------------------------- readings


def test_battery_limit_is_replayed_from_the_daily_level():
    midnight = START - START % DAY
    rows = [[midnight - n * DAY, 10 + n] for n in range(20, -1, -1)]
    past = history(device(A, "Sim Sensor", battery=10), bat={A: rows})
    assert ar.replay(past, BASE)["checks"] == {"battery_low": 1}
    assert ar.replay(past, opts(battery_alert_percent=5))["checks"] == {}


def lqi(value) -> list:
    first = int(ago(14) // HOUR * HOUR)
    return [[first + n * HOUR, value(n) * 2, 2] for n in range(14 * 24)]


def test_weak_signal_limit_is_replayed_from_hourly_link_quality():
    past = history(device(A, "Sim Sensor"), lqi={A: lqi(lambda n: 100 if n < 200 else 40)})
    assert ar.replay(past, BASE)["alerts"] == 0
    assert ar.replay(past, opts(weak_signal_lqi=60))["checks"] == {"weak_signal": 1}


def test_a_signal_weak_from_the_first_hour_is_no_new_alert():
    past = history(device(A, "Sim Sensor"), lqi={A: lqi(lambda n: 20)})
    assert ar.replay(past, BASE)["alerts"] == 0


# ---------------------------------------------------------------- the problem log


def test_other_checks_come_from_the_log_and_only_notify_changes_them():
    log = {"open": {}, "closed": [log_entry("leak", A, "Sim Leak", ago(4))], "since": iso(ago(20))}
    past = history(device(A, "Sim Leak"), log=log)
    assert ar.replay(past, BASE)["checks"] == {"leak": 1}
    without = opts(notify_checks=[k for k in BASE["notify_checks"] if k != "leak"])
    result = ar.compare(past, BASE, without)
    assert result["differences"] == [
        {"kind": "leak", "ieee": A, "name": "Sim Leak", "change": "gone", "before": 1, "after": 0}
    ]
    assert what(result)["log_days"]["days"] == 20


def test_offline_in_the_log_is_not_counted_twice():
    log = {"open": {}, "closed": [log_entry("offline", A, "Sim Plug", ago(4))], "since": iso(ago(40))}
    past = history(device(A, "Sim Plug", outage(ago(4), 120)), log=log)
    assert ar.replay(past, BASE)["alerts"] == 1


def test_a_check_that_was_off_is_named_not_counted_as_nothing():
    old, new = opts(disabled_checks=["leak"]), BASE
    result = ar.compare(history(device(A, "Sim Leak"), log={"since": iso(ago(40))}), old, new)
    assert what(result)["was_off"]["kinds"] == ["leak"]


def test_no_log_is_said():
    assert "leak" in what(ar.compare(history(device(A, "Sim Leak")), BASE, BASE))["no_log"]["kinds"]


# ---------------------------------------------------------------- compare


def test_compare_counts_days_and_names():
    past = history(device(A, "Sim Plug", outage(ago(5), 90)), device(B, "Sim Lamp", outage(ago(3), 30)))
    result = ar.compare(past, BASE, opts(offline_alert_minutes=20))
    assert result["days"] == 30
    assert len(result["dates"]) == 31 == len(result["before"]["daily"]) == len(result["after"]["daily"])
    assert (result["before"]["alerts"], result["after"]["alerts"]) == (1, 2)
    assert sum(result["after"]["daily"]) == 2
    assert result["differences"] == [
        {"kind": "offline", "ieee": B, "name": "Sim Lamp", "change": "added", "before": 0, "after": 1}
    ]
    json.dumps(result)


def test_a_young_install_says_how_many_days_it_has():
    past = history(device(A, "Sim Plug", outage(ago(5), 90), first_seen=iso(ago(9))))
    result = ar.compare(past, BASE, BASE)
    assert result["days"] == 9
    assert result["differences"] == []


def test_alerts_off_gives_none():
    past = history(device(A, "Sim Plug", outage(ago(5), 90)))
    result = ar.compare(past, opts(alerts_enabled=False), BASE)
    assert (result["before"]["alerts"], result["after"]["alerts"]) == (0, 1)


def test_too_much_history_shortens_both_sides_alike(monkeypatch):
    monkeypatch.setattr(ar, "MAX_MOMENTS", 700)
    outages = [outage(ago(29) + n * 3 * HOUR, 90) for n in range(200)]
    many = [device(ieee, f"Sim {n}", *outages) for n, ieee in enumerate((A, B))]
    many[1]["outages"] = [outage(ago(29) + n * 3 * HOUR + 1800, 90) for n in range(200)]
    result = ar.compare(history(*many), BASE, opts(offline_alert_minutes=20))
    assert 0 < result["days"] < 29
    assert result["before"]["alerts"] > 0
    assert what(result)["capped"]["n"] == 2


def test_empty_history():
    result = ar.compare(ar.History({}, START, UTC, BASE), BASE, BASE)
    assert result["days"] == 0 and result["before"]["alerts"] == 0


# ---------------------------------------------------------------- tracker and route


def test_the_route_answers_and_changes_nothing(tracker, monkeypatch):
    import main  # noqa: F401 - the route modules read the state main builds, so main loads first
    import routes_settings

    send(tracker, "bridge/devices", [z2m_device(A, "Sim Plug", "Router")])
    now = datetime.now(tz=UTC).timestamp()
    record = tracker.data["devices"][A]
    record.update(first_seen=iso(now - 40 * DAY), outages=[outage(now - 5 * DAY, 30)])
    saved = dict(BASE)
    monkeypatch.setattr(routes_settings, "tracker", tracker)
    monkeypatch.setattr(routes_settings, "options", saved)
    data, options = copy.deepcopy(tracker.data), copy.deepcopy(saved)
    post = routes_settings._post_alerts_replay

    status, out = post({"changes": {"offline_alert_minutes": 10}}, "")
    assert status == 200 and out["ok"]
    assert (out["before"]["alerts"], out["after"]["alerts"]) == (0, 1)
    json.dumps(out)
    assert tracker.data == data and saved == options

    status, out = post({"changes": {"offline_alert_minutes": -5, "language": "en"}}, "")
    assert status == 400 and set(out["errors"]) == {"offline_alert_minutes", "language"}
    assert post({"changes": "x"}, "")[0] == 200
    assert not routes_settings._replay_lock.locked()


def test_settings_that_can_be_tested_exist():
    import main  # noqa: F401
    from app_options import SETTINGS

    assert set(ar.SETTINGS) <= set(SETTINGS)


# ---------------------------------------------------------------- page


def test_the_dialog_offers_every_setting_and_has_every_text():
    script = (WWW / "js/replay.js").read_text(encoding="utf-8")
    english = json.loads((WWW / "i18n/en.json").read_text(encoding="utf-8"))
    for key in ar.SETTINGS:
        assert f'"{key}"' in script, key
    source = (ROOT / "z2m_tracker/app/alert_replay.py").read_text(encoding="utf-8")
    for name in set(re.findall(r'"what": "(\w+)"', source)):
        assert f"replay.skip.{name}" in english, name
    for change in ("gone", "added", "fewer", "more", "digest", "at_once"):
        assert f"replay.change.{change}" in english
        assert re.search(rf"\b{change}: \"", script)
    lazy = (WWW / "js/lazy.js").read_text(encoding="utf-8")
    assert 'replay: ["replay"]' in lazy and '"replay-open": "replay"' in lazy
