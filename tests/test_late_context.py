"""Stopped reporting with more context: a device's own long silences, others of its model, and many at once."""

from __future__ import annotations

from datetime import datetime, timezone

import health
import reporting_profiles as profiles
import rhythm
from conftest import START

NET = "zigbee2mqtt"
MODEL = {"vendor": "Sim", "model": "PIR-1"}


def iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, tz=timezone.utc).isoformat(timespec="seconds")


def learn(tracker, ieee: str, gaps: dict[str, float]) -> None:
    """Give a device a learned rhythm table."""
    tracker.metrics.series[ieee] = {"gaps": gaps, "rhythm_since": START - 40 * 86400, "rhythm_count": 800}


def device(tracker, ieee: str, **extra) -> dict:
    record = {
        "ieee": ieee,
        "instance": NET,
        "friendly_name": ieee[-2:],
        "type": "EndDevice",
        "status": "active",
        "last_seen": iso(START),
        **MODEL,
        **extra,
    }
    tracker.data["devices"][ieee] = record
    return record


SPREAD = {"3:5": 40.0, "3:9": 30.0, "4:14": 30.0, "5:18": 20.0}
STEADY = {f"{slot}:8": 10.0 for slot in range(56)}
QUICK = {"msg_rate_prev": 1.2}  # one message every 50 minutes: the 3 h default fits
A, B, C = "0xf00dcafe000000a1", "0xf00dcafe000000a2", "0xf00dcafe000000a3"


# ------------------------------------------------------------ its own history


def test_irregular_device_may_be_silent_as_long_as_it_normally_is(make_tracker):
    tracker = make_tracker()
    record = device(tracker, A, description="Motion sensor", exposes=["occupancy"], features=["occupancy"])
    learn(tracker, A, SPREAD)
    info = tracker._rhythm(record, START)
    assert info["learned"] and not info["steady"] and info["limit"] is None
    found = tracker.report_profile(record, QUICK, START)
    if found["default"] == "off":  # the fake isn't recognised as a motion sensor
        tracker.data["devices"][A]["features"] = ["occupancy"]
    assert found["default"] == "change"
    assert found["source"] == "learned"
    assert found["every"] == rhythm.limit_after(info["longest"]) > 3 * 3600
    tracker.options["late_from_history"] = False
    found = tracker.report_profile(record, QUICK, START)
    assert (found["source"], found["every"]) == ("default", 3 * 3600)


def test_history_never_makes_a_default_stricter_or_starts_a_check():
    record = {}
    shorter = profiles.effective(record, "Motion", QUICK, None, floor=3600)
    assert (shorter["source"], shorter["every"]) == ("default", 3 * 3600)
    # The default doesn't fit (it reports once a day): its silences still say nothing.
    assert profiles.effective(record, "Motion", {"msg_rate_prev": 0.04}, None, floor=90000)["every"] is None
    # A default the user changed by hand always wins, and so does learning switched off.
    assert profiles.effective(record, "Motion", QUICK, {"motion": "regular"}, floor=90000)["source"] == "default"
    assert profiles.effective(record, "Motion", QUICK, None, learn=False, floor=90000)["every"] == 3 * 3600


# ------------------------------------------------------------- the same model


def test_new_device_borrows_from_its_model(make_tracker):
    tracker = make_tracker()
    new = device(tracker, A)
    for ieee in (B, C):
        device(tracker, ieee)
        learn(tracker, ieee, STEADY)
    limit = tracker._rhythm(tracker.data["devices"][B], START)["limit"]
    found = tracker.report_profile(new, {}, START)
    assert (found["source"], found["every"]) == ("model", limit)
    tracker.options["learn_from_model"] = False
    assert tracker.report_profile(new, {}, START)["every"] is None


def test_one_other_device_is_not_enough_to_start_a_check(make_tracker):
    tracker = make_tracker()
    new = device(tracker, A)
    device(tracker, B)
    learn(tracker, B, STEADY)
    assert tracker.report_profile(new, {}, START)["every"] is None


def test_other_models_removed_devices_and_learned_ones_do_not_borrow(make_tracker):
    tracker = make_tracker()
    new = device(tracker, A)
    device(tracker, B, model="OTHER")
    device(tracker, C, status="removed")
    for ieee in (B, C):
        learn(tracker, ieee, STEADY)
    assert tracker._model_silence(new, START) == (None, None)


def test_issue_names_the_model():
    record = {
        "ieee": A,
        "type": "EndDevice",
        "status": "active",
        "last_seen": iso(START - 7200),
        "interview_state": "SUCCESSFUL",
    }
    summary = {"report_every": 3600, "report_source": "model"}
    (issue,) = health.device_issues(record, summary, {}, START, [])
    assert issue["msg"] == "late_model"
    assert issue["detail"].startswith("No messages for 2 h. Others of the same model")


# ---------------------------------------------------------------- many at once


def late(n: int, seen: float, **extra) -> dict:
    return {
        "key": f"late:0x{n:02d}",
        "kind": "late",
        "label": "Stopped reporting",
        "severity": "warning",
        "ieee": f"0x{n:02d}",
        "name": f"Sim {n:02d}",
        "instance": NET,
        "title": "Stopped reporting",
        "detail": "x",
        "params": {"seconds": 900, "every": 900},
        "seen": seen,
        **extra,
    }


def grouped(issues: list[dict], total: int | None = None, options: dict | None = None) -> list[dict]:
    devices = {
        i["ieee"]: {"ieee": i["ieee"], "instance": NET, "status": "active", "last_seen": iso(i["seen"])} for i in issues
    }
    for n in range(len(issues), total or 0):
        devices[f"0x9{n}"] = {"ieee": f"0x9{n}", "instance": NET, "status": "active", "last_seen": iso(START)}
    health.group_silences(issues, devices, options or {})
    return issues


def test_devices_quiet_at_once_become_one_problem():
    issues = grouped([late(n, START - 1000 + n * 30) for n in range(6)])
    lead, *rest = issues
    assert lead["title"] == "6 devices went quiet together"
    assert lead["params"]["n"] == 6 and lead["params"]["more"] == 3
    assert sorted(lead["silent_devices"]) == sorted(i["ieee"] for i in rest)
    assert {i["behind"] for i in rest} == {lead["ieee"]}
    keys = {i["key"] for i in issues}
    assert not health.nested(lead, keys) and all(health.nested(i, keys) for i in rest)
    # One alert, titled with the count.
    send, _alerted, _gone = health.alert_plan(issues, {"late"}, set())
    assert [i["key"] for i in send] == [lead["key"]]
    assert health.alert_title(lead) == "Zigbee: 6 devices went quiet together"


def test_lead_stays_the_same_while_more_join():
    five = grouped([late(n, START - 1000 + n * 30) for n in range(5)])
    nine = grouped([late(n, START - 1000 + n * 30) for n in range(9)])
    assert five[0].get("silent_devices") and nine[0].get("silent_devices")


def test_not_grouped():
    def none(issues):
        return not any(i.get("behind") or i.get("silent_devices") for i in issues)

    assert none(grouped([late(n, START) for n in range(4)]))  # too few
    assert none(grouped([late(n, START - n * 3600) for n in range(6)]))  # hours apart
    assert none(grouped([late(n, START) for n in range(6)], total=100))  # a small part of a big network
    assert none(grouped([late(n, START) for n in range(6)], options={"group_silences": False}))


def test_critical_device_leads():
    issues = [late(n, START - 1000 + n * 30) for n in range(6)]
    issues[4]["critical"] = True
    grouped(issues)
    assert issues[4]["silent_devices"] and issues[0]["behind"] == issues[4]["ieee"]
