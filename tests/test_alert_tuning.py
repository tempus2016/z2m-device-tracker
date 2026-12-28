"""Alert tuning (alert_tuning.py): quieter alert settings suggested from ignores and problems that clear fast."""

from __future__ import annotations

import copy
import json
import re
from datetime import datetime, timezone
from pathlib import Path

import alert_tuning as at
import pytest
from conftest import START, send, z2m_device

ROOT = Path(__file__).resolve().parent.parent
WWW = ROOT / "z2m_tracker/app/www"
UTC = timezone.utc
DAY = 86400
IDS = [f"0xf00dcafe0000000{n}" for n in range(1, 8)]
OPTIONS = {
    "alerts_enabled": True,
    "notify_checks": ["offline", "battery_low", "weak_signal", "update", "network_offline", "pairing_open"],
    "disabled_checks": [],
    "offline_alert_minutes": 30,
}


def iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, tz=UTC).isoformat(timespec="seconds")


def outages(*minutes: float) -> list[dict]:
    return [
        {"start": iso(START - (n + 1) * DAY), "end": iso(START - (n + 1) * DAY + m * 60)} for n, m in enumerate(minutes)
    ]


def device(ieee: str, **extra) -> dict:
    return {
        "ieee": ieee,
        "friendly_name": f"Sim {ieee[-1]}",
        "status": "active",
        "type": "EndDevice",
        "instance": "zigbee2mqtt",
        **extra,
    }


def home(count: int = 3, **extra) -> dict:
    return {ieee: device(ieee, **copy.deepcopy(extra)) for ieee in IDS[:count]}


def mutes(kind: str, *rows: tuple[int, float]) -> list:
    return [[START - days * DAY, IDS[n], kind] for n, days in rows]


def problems(kind: str, *rows: tuple[int, int], minutes: float = 5) -> dict:
    """{device number: how many} problems, each cleared after `minutes`."""
    closed = [
        {
            "ieee": IDS[n],
            "kind": kind,
            "first": iso(START - (i + 1) * DAY / 4),
            "cleared": iso(START - (i + 1) * DAY / 4 + minutes * 60),
        }
        for n, count in rows
        for i in range(count)
    ]
    return {"open": {}, "closed": closed}


def ask(devices: dict, log=None, ignored=None, options=None, **extra) -> list[dict]:
    return at.suggestions(devices, log, ignored, {**OPTIONS, **(options or {})}, START, UTC, **extra)


def ids(found: list[dict]) -> list[str]:
    return [s["id"] for s in found]


MANY = mutes("weak_signal", (0, 1), (1, 1), (2, 1), (0, 9), (1, 9))
SHORT = [("weak_signal", (0, 4), (1, 4), (2, 4))]


# ---------------------------------------------------------------- evidence


def test_ignoring_a_check_on_many_devices_suggests_no_more_notifications():
    (found,) = ask(home(), ignored=MANY)
    assert (found["id"], found["action"], found["why"]) == ("stop:weak_signal", "stop", "ignored")
    assert (found["n"], found["devices"], found["days"]) == (5, 3, 90)


@pytest.mark.parametrize(
    "rows",
    [
        MANY[:4],
        mutes("weak_signal", (0, 1), (1, 1), (2, 1), (3, 1), (4, 1)),  # one bulk action on one day
        mutes("weak_signal", (0, 1), (1, 1), (0, 2), (1, 2), (0, 1)),  # two devices
        mutes("weak_signal", (0, 91), (1, 91), (2, 92), (0, 95), (1, 95)),  # long ago
    ],
)
def test_too_little_evidence_suggests_nothing(rows):
    assert ask(home(5), ignored=rows) == []


def test_a_check_that_does_not_notify_is_left_alone():
    assert ask(home(), ignored=MANY, options={"notify_checks": ["offline"]}) == []
    assert ask(home(), ignored=MANY, options={"disabled_checks": ["weak_signal"]}) == []
    assert ask(home(), ignored=MANY, options={"alerts_enabled": False}) == []


def test_problems_that_clear_within_minutes():
    (found,) = ask(home(), problems(*SHORT[0]))
    assert (found["id"], found["why"], found["n"], found["devices"]) == ("stop:weak_signal", "short", 12, 3)
    assert ask(home(), problems(*SHORT[0], minutes=16)) == []


def test_most_must_clear_fast():
    log = problems(*SHORT[0])
    log["closed"] += problems("weak_signal", (0, 6), minutes=300)["closed"]
    assert ask(home(), log) == []


def test_one_noisy_device_gets_an_ignore():
    (found,) = ask(home(), problems("battery_low", (1, 5), (0, 4)))
    assert found["id"] == f"mute:battery_low:{IDS[1]}"
    assert (found["name"], found["ieee"], found["for_days"], found["n"]) == ("Sim 2", IDS[1], 30, 5)
    rows = mutes("battery_low", (0, 1), (0, 5), (0, 9))
    assert ids(ask(home(), ignored=rows)) == [f"mute:battery_low:{IDS[0]}"]
    assert ask(home(), ignored=mutes("battery_low", (0, 1), (0, 1), (0, 1))) == []
    assert ask(home(muted={"battery_low": None}), ignored=rows) == []


def test_a_longer_offline_delay():
    (found,) = ask(home(outages=outages(33, 36, 38, 41)))
    assert (found["action"], found["setting"], found["current"], found["value"]) == (
        "raise",
        "offline_alert_minutes",
        30,
        45,
    )
    assert (found["n"], found["devices"], found["why"]) == (12, 3, "outages")
    # Once it is applied the same outages say nothing more.
    assert ask(home(outages=outages(33, 36, 38, 41)), options={"offline_alert_minutes": 45}) == []
    # Never alerted, or a real outage.
    assert ask(home(outages=outages(5, 10, 20, 30))) == []
    assert ask(home(outages=outages(300, 400, 500, 36))) == []


def test_the_new_delay_is_past_most_of_the_outages():
    for minutes in (31, 35, 39.9, 40, 45):
        value = at._longer_delay([("a", minutes)] * 10)
        assert minutes < value <= minutes + 5 and value % 5 == 0
    assert at._longer_delay([("a", 20000)]) == at.OFFLINE_MAX


# ---------------------------------------------------------------- what is never suggested


@pytest.mark.parametrize(
    "detector",
    [
        {"features": ["water_leak"]},
        {"features": ["occupancy", "smoke"]},
        {"features": ["gas"]},
        {"features": ["carbon_monoxide"]},
        {"description": "Smoke alarm with siren"},
        {"friendly_name": "kitchen_co_alarm"},
        {"friendly_name": "Boiler flood"},
    ],
)
def test_a_detector_is_never_made_quieter(detector):
    assert at.is_safety(device(IDS[0], **detector))
    devices = {**home(), IDS[3]: device(IDS[3], **detector, outages=outages(33, 34, 35, 36, 37, 38))}
    for ieee in IDS[:3]:
        devices[ieee]["outages"] = outages(33, 34, 35, 36)
    log = problems("battery_low", (3, 9))
    rows = MANY + mutes("weak_signal", (3, 1), (3, 5), (3, 9))
    assert ask(devices, log, rows) == []


def test_ordinary_devices_are_not_detectors():
    for text in ("Motion sensor", "Radiator thermostat", "Gateway plug", "Colour bulb", "Firmware tester"):
        assert not at.is_safety(device(IDS[0], description=text)), text
    assert not at.is_safety(device(IDS[0], features=["occupancy", "battery"]))


def test_a_critical_device_keeps_its_alerts():
    devices = home()
    devices[IDS[0]]["critical"] = True
    assert ask(devices, ignored=MANY + mutes("weak_signal", (0, 3), (0, 4))) == []
    assert ask(devices, problems("battery_low", (0, 9))) == []


def test_critical_devices_have_their_own_delay_so_the_other_one_may_grow():
    devices = home(4, outages=outages(33, 36, 38, 41))
    devices[IDS[3]].update(critical=True, features=["smoke"])
    (found,) = ask(devices)
    assert (found["action"], found["n"], found["devices"]) == ("raise", 12, 3)
    del devices[IDS[3]]["critical"]
    assert ask(devices) == []


def test_a_check_that_says_nothing_about_working_can_stop_in_any_home():
    devices = {**home(), IDS[3]: device(IDS[3], features=["smoke"])}
    rows = [[when, ieee, "update"] for when, ieee, _ in MANY]
    assert ids(ask(devices, ignored=rows)) == ["stop:update"]


def test_network_and_coordinator_checks_are_never_looked_at():
    from health import CHECKS

    known = {kind for kind, *_ in CHECKS}
    assert known >= at.QUIETABLE
    never = (
        "network_offline",
        "coordinator_backup",
        "coordinator_hot",
        "pairing_open",
        "maintenance_due",
        "z2m_memory",
    )
    assert not at.QUIETABLE & {*never, "impossible_reading", "group_member_offline", "receiver_offline"}
    rows = [[when, ieee, "pairing_open"] for when, ieee, _ in MANY]
    assert ask(home(), problems("network_offline", *SHORT[0][1:]), rows) == []


def test_removed_stored_and_unknown_devices_are_no_evidence():
    assert ask(home(status="removed"), ignored=MANY) == []
    assert ask({}, problems(*SHORT[0]), MANY) == []


def test_locked_settings_are_not_suggested():
    assert ask(home(), ignored=MANY, locked=["notify_checks"]) == []
    found = ask(home(outages=outages(33, 36, 38, 41, 42)), locked=["offline_alert_minutes"])
    assert {s["action"] for s in found} == {"mute"} and len(found) == 3
    assert found[0]["why"] == "outages" and found[0]["current"] == 30


def test_a_hidden_suggestion_comes_back_later():
    hidden = at.hide(None, "stop:weak_signal", iso(START + DAY), START)
    assert ask(home(), ignored=MANY, hidden=hidden) == []
    assert ids(ask(home(), ignored=MANY, hidden={"stop:weak_signal": iso(START - 1)})) == ["stop:weak_signal"]
    assert at.hide(hidden, "stop:weak_signal", None, START) == {}


def test_no_more_than_a_handful():
    log = problems("battery_low", *((n, 5 + n) for n in range(7)))
    log["closed"] = log["closed"][: 5 + 6]
    devices = home(7)
    rows = [r for n in range(7) for r in mutes("weak_signal", (n, 1), (n, 5), (n, 9))]
    rows += [r for n in range(2) for r in mutes("battery_low", (n, 1), (n, 5), (n, 9))]
    options = {"notify_checks": ["weak_signal", "battery_low"]}
    assert len(ask(devices, log, rows, options)) <= at.MAX_SUGGESTIONS
    locked = ask(devices, None, rows, options, locked=["notify_checks"])
    assert len(locked) == at.MAX_SUGGESTIONS
    assert len(ask(devices, None, rows, options, locked=["notify_checks"], limit=None)) == 9


def test_damaged_data_is_ignored():
    bad = [None, 5, [1, 2], ["x", IDS[0], "offline"], [float("nan"), IDS[0], "offline"], [True, IDS[0], "offline"]]
    assert at.clean_mute_log(bad, START) == [] and at.clean_mute_log("x", START) == []
    assert ask(home(), {"closed": [3, {}]}, bad, hidden=["x"]) == []


# ---------------------------------------------------------------- the log of ignores


def test_the_log_is_bounded_and_forgets_an_undone_ignore():
    log = None
    for n in range(at.MUTE_LOG_MAX + 20):
        log = at.note_mute(log, IDS[0], "offline", True, START + n)
    assert len(log) == at.MUTE_LOG_MAX
    assert at.note_mute(log, IDS[0], "offline", True, START + 100 * DAY) == [
        [int(START + 100 * DAY), IDS[0], "offline"]
    ]
    one = at.note_mute([], IDS[0], "offline", True, START)
    assert at.note_mute(one, IDS[0], "frozen", False, START + 5) == one
    assert at.note_mute(one, IDS[0], "offline", False, START + 5) == []
    assert at.note_mute(one, IDS[0], "offline", False, START + 601) == one


def test_ignoring_through_the_tracker_leads_to_a_suggestion(tracker, clock):
    send(tracker, "bridge/devices", [z2m_device(i, f"Sim {i[-1]}") for i in IDS[:3]])
    tracker.options.update(OPTIONS)
    for _ in range(2):
        for ieee in IDS[:3]:
            assert tracker.set_muted(ieee, "weak_signal", True, 1)
        clock.advance(2 * DAY)
    assert len(tracker.data["mute_log"]) == 6
    before = copy.deepcopy(tracker.options)
    assert ids(tracker.tuning_suggestions()) == ["stop:weak_signal"]
    assert tracker.options == before
    assert not tracker.hide_tuning("stop:offline", True)
    assert not tracker.hide_tuning("stop:weak_signal", False)
    assert tracker.hide_tuning("stop:weak_signal", True)
    assert tracker.tuning_suggestions() == []
    assert tracker.hide_tuning("stop:weak_signal", False)
    assert ids(tracker.tuning_suggestions()) == ["stop:weak_signal"]
    assert tracker.hide_tuning("stop:weak_signal", True)
    clock.advance(at.HIDE_DAYS * DAY + 1)
    assert tracker.tuning_suggestions() == []  # the ignores are too old by then


def test_the_route(tracker, monkeypatch):
    import main  # noqa: F401 - the route modules read the state main builds, so main loads first
    import routes_settings

    monkeypatch.setattr(routes_settings, "tracker", tracker)
    post = routes_settings._post_alerts_tuning
    assert post({"id": "stop:offline"}, "") == (404, {"ok": False})
    assert post({}, "")[0] == 404
    monkeypatch.setattr(tracker, "tuning_suggestions", lambda *a: [{"id": "stop:offline"}])
    assert post({"id": "stop:offline"}, "")[0] == 200
    assert post({"id": "stop:offline", "restore": True}, "")[0] == 200
    assert tracker.data["tuning_hidden"] == {}


# ---------------------------------------------------------------- page


def test_the_page_has_every_text_and_figure():
    english = json.loads((WWW / "i18n/en.json").read_text(encoding="utf-8"))
    for action in ("stop", "raise", "mute"):
        assert {f"tune.{action}", f"tune.do_{action}"} <= set(english)
    for why in ("ignored", "short", "outages"):
        assert {f"tune.why_{why}", f"tune.why_{why}_one"} <= set(english)
    script = (WWW / "js/settings.js").read_text(encoding="utf-8")
    assert f"minutes: {at.SHORT_SECONDS // 60}," in script
    assert str(at.HIDE_DAYS) in english["tune.hidden"]
    assert set(re.findall(r'"(tune-[a-z]+)"\(', script)) == {"tune-apply", "tune-hide"}
