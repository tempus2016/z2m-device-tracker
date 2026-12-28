"""Holiday check: which problems count for a trip, their order, and that the dates stay out of everything."""

from __future__ import annotations

import copy
import json
import logging
import re
import shutil
import subprocess
from datetime import date, timedelta
from pathlib import Path

import holiday
import pytest
from conftest import START, coordinator, send, z2m_device

WWW = Path(__file__).parents[1] / "z2m_tracker/app/www"
TODAY = date(2026, 6, 1)
A, B, C = "0xf00dcafe00000c01", "0xf00dcafe00000c02", "0xf00dcafe00000c03"


def day(plus: int) -> str:
    return (TODAY + timedelta(days=plus)).isoformat()


def dev(ieee=A, kind="Temp", level=80, left=None, issues=(), **extra) -> dict:
    metrics = {} if left is None else {"battery_estimate_days": left}
    return {
        "ieee": ieee,
        "status": "active",
        "type": "EndDevice",
        "kind": kind,
        "battery": level,
        "battery_record": {"rechargeable": False, "unreliable": False},
        "metrics": metrics,
        "issues": [{"kind": k, "msg": k, "params": {}, "detail": k} for k in issues],
        **extra,
    }


def page(*devices, **extra) -> dict:
    return {"devices": list(devices), "instances": ["zigbee2mqtt"], **extra}


def report(*devices, leaving=5, back=20, options=None, fresh=(), **extra) -> dict:
    return holiday.build(page(*devices, **extra), leaving, back, START, options or {}, fresh)


def kinds(out: dict) -> list[str]:
    return [r["kind"] for row in out["rows"] for r in row["reasons"]]


# ------------------------------------------------------------------ dates


def test_a_trip_counts_from_today():
    assert holiday.trip(day(0), day(0), TODAY) == ((0, 0), None)
    assert holiday.trip(day(3), day(holiday.MAX_DAYS), TODAY) == ((3, holiday.MAX_DAYS), None)


@pytest.mark.parametrize(
    ("leave", "back"),
    [(day(-1), day(3)), (day(5), day(4)), (day(1), day(holiday.MAX_DAYS + 1)), ("", day(3)), (None, None)]
    + [(day(1), 5), ("2026-13-40", day(3)), (day(1), "20260620"), (day(1), "2026-W30-1"), ([], {})],
)
def test_wrong_dates_are_refused_without_repeating_them(leave, back):
    when, error = holiday.trip(leave, back, TODAY)
    assert when is None and error
    assert not re.search(r"\d", error)


# ------------------------------------------------------------------ batteries


@pytest.mark.parametrize(
    ("left", "kind"),
    [(0, "battery_out"), (20, "battery_out"), (20.4, "battery_close"), (27, "battery_close"), (28, None)],
)
def test_the_estimate_is_held_against_the_return_date(left, kind):
    out = report(dev(left=left))
    assert kinds(out) == ([kind] if kind else [])
    assert out["unknown"] == []


def test_a_battery_that_ends_before_leaving_says_so():
    assert report(dev(left=4))["rows"][0]["reasons"][0]["before"] is True
    assert report(dev(left=6))["rows"][0]["reasons"][0]["before"] is False


def test_a_low_battery_counts_whatever_the_estimate():
    assert kinds(report(dev(level=10, left=300))) == ["battery_low"]
    assert kinds(report(dev(level=90, left=300, battery_low=True))) == ["battery_low"]
    # The device's own flag against a high level: the page must not say "low now (90%)".
    assert report(dev(level=90, left=300, battery_low=True))["rows"][0]["reasons"][0]["level"] is None
    assert report(dev(level=10, left=300))["rows"][0]["reasons"][0]["level"] == 10
    # The device's own limit, then the setting.
    assert kinds(report(dev(level=30, left=300, limits={"battery_percent": 40}))) == ["battery_low"]
    assert kinds(report(dev(level=30, left=300), options={"battery_alert_percent": 30})) == ["battery_low"]


@pytest.mark.parametrize(
    ("device", "why"),
    [
        (dev(), "no_estimate"),
        (dev(level=None), "no_level"),
        (dev(level=float("nan")), "no_level"),
        (dev(level=5, left=2, battery_record={"unreliable": True}), "unreliable"),
        (dev(level=100, metrics={"battery_trust": {"reason": "cliff"}}), "untrusted"),
    ],
)
def test_a_battery_that_cannot_be_judged_is_listed(device, why):
    out = report(device)
    assert out["rows"] == []
    assert [u["why"] for u in out["unknown"]] == [why]


def test_an_untrusted_level_with_a_time_estimate_is_judged():
    device = dev(level=100, metrics={"battery_trust": {"reason": "cliff"}, "battery_estimate_days": 10.0})
    assert kinds(report(device)) == ["battery_out"]


def test_a_new_battery_without_a_reading_is_not_called_low():
    out = report(dev(level=3), fresh=[A])
    assert out["rows"] == [] and out["unknown"][0]["why"] == "new_battery"


def test_rechargeables_are_included():
    out = report(dev(left=3, battery_record={"rechargeable": True}))
    assert out["rows"][0]["reasons"][0]["charge"] is True


def test_a_mains_device_has_no_battery_line():
    out = report(dev(battery_record=None, level=None))
    assert out["rows"] == [] and out["unknown"] == [] and out["checked"]["batteries"] == 0


# ------------------------------------------------------------------ the rest


def outages(n: int, days_ago: float = 2) -> list[dict]:
    from datetime import datetime, timezone

    at = datetime.fromtimestamp(START - days_ago * 86400, tz=timezone.utc).isoformat()
    return [{"start": at, "end": at}] * n


def test_offline_and_dropping_out():
    assert kinds(report(dev(left=400, availability="offline"))) == ["offline"]
    assert kinds(report(dev(left=400, issues=["silent"]))) == ["offline"]
    assert kinds(report(dev(left=400, outages=outages(4)))) == ["dropping"]
    assert kinds(report(dev(left=400, outages=outages(3)))) == []
    assert kinds(report(dev(left=400, outages=[*outages(9, 31), {}, {"start": "x"}]))) == []
    assert kinds(report(dev(left=400, issues=["flapping"]))) == ["dropping"]


def test_the_only_path_for_many_devices():
    def point(devices):
        return {"zigbee2mqtt": [{"ieee": A, "routers": [{"ieee": B}], "devices": devices}]}

    router = dev(battery_record=None)
    assert kinds(report(router, single_points=point(4))) == ["only_path"]
    assert kinds(report(router, single_points=point(3))) == []


def test_tasks_due_before_the_return():
    tasks = [{"ieee": A, "title": f"T{d}", "days": d} for d in (-3, 20, 21)]
    out = report(dev(left=400), maintenance=tasks)
    assert [r["days"] for r in out["rows"][0]["reasons"]] == [-3, 20]


def test_an_offline_network_is_a_row_of_its_own():
    out = report(dev(left=400), bridges={"zigbee2mqtt": {"state": "offline"}})
    assert out["rows"][0]["network"] == "zigbee2mqtt" and out["rows"][0]["ieee"] is None


def test_safety_comes_first_then_rank_then_critical_then_soonest():
    out = report(
        dev("d1", left=400, issues=["weak_signal"]),
        dev("d2", left=19),
        dev("d3", left=2),
        dev("d4", left=19, critical=True),
        dev("d5", kind="Leak", left=400, issues=["weak_signal"]),
        dev("d6", kind="CO", left=8),
    )
    assert [r["ieee"] for r in out["rows"]] == ["d6", "d5", "d4", "d3", "d2", "d1"]
    unknown = report(dev("u1"), dev("u2", kind="Smoke"))["unknown"]
    assert [u["ieee"] for u in unknown] == ["u2", "u1"]


def test_one_row_per_device_with_the_worst_reason_first():
    out = report(dev(left=3, issues=["weak_signal"], availability="offline"))
    assert kinds(out) == ["offline", "battery_out", "weak_signal"] and len(out["rows"]) == 1


def test_what_was_left_out_is_counted():
    out = report(
        dev("d1", left=2, muted={"battery_soon": None}),
        dev("d2", left=2, stored={"at": "2026-01-01"}, off_duty={"since": "x"}),
        dev("d3", left=2, frozen=True),
        dev("d4", left=2, status="removed"),
        dev("d5", left=2, type="Coordinator"),
        options={"disabled_checks": ["weak_signal", "naming"]},
        back=holiday.LONG_DAYS + 1,
    )
    assert out["rows"] == [] and out["ignored"] == 1
    assert out["checked"]["devices"] == 1 and out["checked"]["resting"] == 1
    assert out["checks_off"] == ["weak_signal"] and out["no_scan"] == ["zigbee2mqtt"] and out["long"] is True


def test_every_reason_has_a_rank_and_a_mute():
    assert set(holiday._MUTED_BY) == set(holiday.RANK) - {"network_offline"}


# ------------------------------------------------------------------ tracker and route


def test_the_route_reports_and_the_dates_go_nowhere(tracker, monkeypatch, caplog):
    import main  # noqa: F401 - the route modules read the state main builds, so main loads first
    import routes_upkeep

    send(tracker, "bridge/devices", [coordinator(), z2m_device(A, "Sim Leak"), z2m_device(B, "Sim Temp")])
    send(tracker, "Sim Leak", {"battery": 8, "linkquality": 90})
    send(tracker, "Sim Temp", {"battery": 100, "linkquality": 90})
    sent = []
    tracker.publish = lambda *args, **kwargs: sent.append(args)
    monkeypatch.setattr(routes_upkeep, "tracker", tracker)
    tracker.snapshot_json()  # the first page build fills in a default of its own
    before = copy.deepcopy(tracker.data)
    leave, back = (tracker._today() + timedelta(days=n) for n in (17, 43))
    with caplog.at_level(logging.DEBUG):
        status, out = routes_upkeep._post_holiday({"leave": leave.isoformat(), "back": back.isoformat()}, "")
        bad, wrong = routes_upkeep._post_holiday({"leave": back.isoformat(), "back": leave.isoformat()}, "")
    assert status == 200 and [r["ieee"] for r in out["rows"]] == [A]
    assert [u["ieee"] for u in out["unknown"]] == [B] and out["days"] == 27
    assert bad == 400 and not wrong["ok"]
    assert tracker.data == before and sent == []
    everywhere = json.dumps([out, wrong], allow_nan=False) + caplog.text + tracker.snapshot_json().decode()
    assert leave.isoformat() not in everywhere and back.isoformat() not in everywhere


# ------------------------------------------------------------------ page


def test_the_page_has_a_text_and_an_icon_for_everything():
    script = (WWW / "js/holiday.js").read_text(encoding="utf-8")
    english = json.loads((WWW / "i18n/en.json").read_text(encoding="utf-8"))
    icons = dict(re.findall(r'(\w+): "([a-z-]+)"', re.search(r"const HC_ICON = \{(.*?)\}", script).group(1)))
    core = (WWW / "js/core.js").read_text(encoding="utf-8")
    assert set(icons) == set(holiday.RANK)
    assert all(f'"{icon}":' in core for icon in icons.values())
    for kind in set(holiday.RANK) - {"maintenance", *holiday._FROM_CHECKS}:
        assert f"holiday.r.{kind}" in english, kind
    source = Path(holiday.__file__).read_text(encoding="utf-8")
    for why in set(re.findall(r'"why": "(\w+)"', source)):
        assert f"holiday.why.{why}" in english, why
    assert f"HC_MAX_DAYS = {holiday.MAX_DAYS}" in script
    assert "Storage" not in script and "location" not in script


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_the_page_checks_the_dates_by_the_same_rules():
    script = (WWW / "js/holiday.js").read_text(encoding="utf-8")
    line = next(x for x in script.splitlines() if "const hcProblem" in x)
    cases = [("", "2026-06-02"), ("2026-05-31", "2026-06-02"), ("2026-06-05", "2026-06-04")]
    cases += [("2026-06-01", "2027-06-03"), ("2026-06-01", "2026-06-01")]
    run = f"{line}\nconsole.log(JSON.stringify({json.dumps(cases)}.map(([a, b]) => hcProblem(a, b, '2026-06-01', '2027-06-02'))))"
    out = subprocess.run(["node", "-e", run], capture_output=True, text=True, check=True).stdout
    assert json.loads(out) == ["both", "past", "order", "far", None]
