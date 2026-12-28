"""Since you last looked: the issue log and the summary behind the Health banner (since.py)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from since import MAX_CLOSED, MAX_DAYS, MAX_ITEMS, clean_log, parse_ts, summary_since, track_issues

UTC = timezone.utc
NET = "zigbee2mqtt"
T0 = datetime(2026, 12, 11, 18, 40, 0, tzinfo=UTC)
PLUG = "0xf00dcafe00000002"
DOOR = "0xf00dcafe00000003"
REMOTE = "0xf00dcafe00000004"
NEW = "0xf00dcafe00000005"
GONE = "0xf00dcafe00000006"


def at(hours: float) -> str:
    return (T0 + timedelta(hours=hours)).isoformat(timespec="seconds")


def ts(hours: float) -> float:
    return (T0 + timedelta(hours=hours)).timestamp()


def devices() -> dict:
    return {
        PLUG: {"ieee": PLUG, "friendly_name": "Sim Plug Hall", "status": "active", "first_seen": at(-900)},
        DOOR: {"ieee": DOOR, "friendly_name": "Sim Door Back", "status": "active", "first_seen": at(-900)},
        REMOTE: {"ieee": REMOTE, "friendly_name": "Sim Remote Bedroom", "status": "active", "first_seen": at(-900)},
        NEW: {"ieee": NEW, "friendly_name": "Sim Bulb Porch", "status": "active", "first_seen": at(3)},
        GONE: {"ieee": GONE, "friendly_name": "Sim Sensor Shed", "status": "removed", "first_seen": at(-900)},
    }


def ev(hours: float, ieee: str, kind: str, detail: str = "") -> dict:
    name = devices().get(ieee, {}).get("friendly_name")
    return {"time": at(hours), "instance": NET, "ieee": ieee, "name": name, "kind": kind, "detail": detail}


def issue(ieee: str, kind: str, label: str) -> dict:
    name = devices()[ieee]["friendly_name"]
    return {"key": f"{kind}:{ieee}", "kind": kind, "ieee": ieee, "name": name, "label": label, "instance": NET}


# ---------------------------------------------------------------- parse_ts


def test_parse_ts_accepts_plain_seconds() -> None:
    assert parse_ts(str(int(ts(0))), ts(10)) == int(ts(0))
    assert parse_ts(f"{ts(0):.3f}", ts(10)) == pytest.approx(ts(0))


@pytest.mark.parametrize("raw", [None, "", "abc", "-5", "1e9", "nan", "inf", "12 ", "1.2.3", "0x10", "9" * 21, 12])
def test_parse_ts_rejects_anything_else(raw) -> None:
    assert parse_ts(raw, ts(10)) is None


def test_parse_ts_rejects_the_future() -> None:
    assert parse_ts(str(int(ts(11))), ts(10)) is None


def test_parse_ts_clamps_to_thirty_days() -> None:
    now = ts(0)
    assert parse_ts("5", now) == now - MAX_DAYS * 86400


# ---------------------------------------------------------------- issue log


def test_first_run_records_open_problems_without_a_start() -> None:
    log, changed = track_issues(None, [issue(DOOR, "offline", "Offline")], ts(0))
    assert changed
    assert "first" not in log["open"][f"offline:{DOOR}"]
    assert summary_since(ts(-1), ts(1), [], devices(), log)["total"] == 0


def test_log_notes_when_a_problem_opens_and_clears() -> None:
    log, _ = track_issues(None, [], ts(0))
    log, changed = track_issues(log, [issue(DOOR, "offline", "Offline")], ts(1))
    assert changed
    assert log["open"][f"offline:{DOOR}"]["first"] == at(1)
    log, changed = track_issues(log, [issue(DOOR, "offline", "Offline")], ts(2))
    assert not changed
    log, changed = track_issues(log, [], ts(3))
    assert changed
    assert log["open"] == {}
    assert log["closed"][0]["first"] == at(1)
    assert log["closed"][0]["cleared"] == at(3)


def test_log_drops_old_and_surplus_closed_entries() -> None:
    log, _ = track_issues(None, [], ts(0))
    log["closed"] = [{"ieee": DOOR, "cleared": at(-40 * 24)}, {"ieee": DOOR, "cleared": at(-1)}]
    log, changed = track_issues(log, [], ts(0))
    assert changed
    assert log["closed"] == [{"ieee": DOOR, "cleared": at(-1)}]
    log["closed"] = [{"ieee": DOOR, "cleared": at(-1)} for _ in range(MAX_CLOSED + 5)]
    log, _ = track_issues(log, [], ts(0))
    assert len(log["closed"]) == MAX_CLOSED


def test_clean_log_survives_rubbish() -> None:
    assert clean_log("nope") == {"open": {}, "closed": []}
    assert clean_log({"open": [1], "closed": {"a": 1}}) == {"open": {}, "closed": []}
    log = clean_log({"open": {"k": {"name": "Sim Door Back", "first": "yesterday", "x": 1}, "bad": 3}, "closed": [{}]})
    assert log == {"open": {"k": {"name": "Sim Door Back"}}, "closed": []}


# ---------------------------------------------------------------- summary


def mockup_log() -> dict:
    log, _ = track_issues(None, [issue(REMOTE, "battery_low", "Battery low")], ts(-5))
    log, _ = track_issues(log, [issue(REMOTE, "battery_low", "Battery low"), issue(DOOR, "offline", "Offline")], ts(2))
    log, _ = track_issues(log, [issue(DOOR, "offline", "Offline"), issue(PLUG, "weak_signal", "Weak signal")], ts(4))
    return log


def test_summary_matches_the_mockup_sentence() -> None:
    events = [
        ev(-3, PLUG, "firmware updated", "Now on 1.0.1"),
        ev(1, DOOR, "offline"),
        ev(5, PLUG, "firmware updated", "Now on 1.0.2"),
        ev(6, REMOTE, "battery replaced"),
    ]
    out = summary_since(ts(0), ts(40), events, devices(), mockup_log())
    assert out["since"] == at(0)
    assert out["until"] == at(40)
    assert out["counts"] == {
        "new_problems": 2,
        "fixed": 1,
        "firmware": 1,
        "batteries": 1,
        "added": 0,
        "removed": 0,
        "renamed": 0,
    }
    assert out["total"] == 5
    assert out["firmware_names"] == ["Sim Plug Hall"]
    assert [item["kind"] for item in out["items"]] == [
        "battery replaced",
        "firmware updated",
        "problem",
        "problem cleared",
        "problem",
    ]
    assert out["items"][3] == {
        "time": at(4),
        "kind": "problem cleared",
        "ieee": REMOTE,
        "name": "Sim Remote Bedroom",
        "detail": "Battery low",
        "instance": NET,
    }


def test_nothing_changed_is_an_empty_summary() -> None:
    events = [ev(-3, PLUG, "firmware updated"), ev(1, DOOR, "offline"), ev(2, DOOR, "online")]
    out = summary_since(ts(0), ts(40), events, devices(), None)
    assert out["total"] == 0
    assert out["items"] == []
    assert not any(out["counts"].values())


def test_a_problem_that_opened_before_and_cleared_after_counts_as_fixed_only() -> None:
    log, _ = track_issues(None, [], ts(-10))
    log, _ = track_issues(log, [issue(DOOR, "offline", "Offline")], ts(-5))
    log, _ = track_issues(log, [], ts(5))
    out = summary_since(ts(0), ts(6), [], devices(), log)
    assert (out["counts"]["new_problems"], out["counts"]["fixed"]) == (0, 1)


def test_added_and_removed_devices() -> None:
    events = [
        ev(3, NEW, "joined"),
        ev(3.1, NEW, "added", "Appeared in the Z2M device list"),
        # Sim Door Back only rejoined: it was here long before.
        ev(4, DOOR, "joined"),
        # Sim Plug Hall left and came back: it is not gone.
        ev(5, PLUG, "left"),
        ev(6, GONE, "left"),
        ev(6.1, GONE, "removed"),
        ev(7, REMOTE, "renamed", "Sim Remote Hall"),
    ]
    out = summary_since(ts(0), ts(10), events, devices(), None)
    assert out["counts"]["added"] == 1
    assert out["counts"]["removed"] == 1
    assert out["counts"]["renamed"] == 1
    assert {item["ieee"] for item in out["items"]} == {NEW, GONE, REMOTE}


def test_firmware_counts_devices_not_updates() -> None:
    events = [ev(1, PLUG, "firmware updated"), ev(2, PLUG, "firmware updated"), ev(3, DOOR, "firmware updated")]
    out = summary_since(ts(0), ts(10), events, devices(), None)
    assert out["counts"]["firmware"] == 2
    assert out["firmware_names"] == ["Sim Door Back", "Sim Plug Hall"]


def test_items_are_capped_newest_first() -> None:
    events = [ev(1 + i / 100, REMOTE, "battery replaced") for i in range(MAX_ITEMS + 20)]
    out = summary_since(ts(0), ts(10), events, devices(), None)
    assert out["counts"]["batteries"] == MAX_ITEMS + 20
    assert len(out["items"]) == MAX_ITEMS
    assert out["items"][0]["time"] == events[-1]["time"]


def test_summary_clamps_the_start_and_skips_broken_rows() -> None:
    now = ts(0)
    events = ["x", {"time": "soon", "kind": "renamed"}, ev(-40 * 24, PLUG, "battery replaced"), ev(1, PLUG, "renamed")]
    out = summary_since(5, now, events, devices(), {"open": 3})
    assert out["since"] == at(-MAX_DAYS * 24)
    assert out["total"] == 0


# ---------------------------------------------------------------- tracker


def test_tracker_starts_the_log_after_it_has_settled(tracker, clock) -> None:
    tracker.evaluate_health()
    assert "issue_log" not in tracker.data
    clock.advance(600)
    tracker.evaluate_health()
    assert tracker.data["issue_log"] == {"open": {}, "closed": [], "since": clock.iso()}
    out = tracker.summary_since(clock.now - 3600)
    assert out["total"] == 0
    assert set(out) == {"since", "until", "counts", "total", "firmware_names", "items"}
