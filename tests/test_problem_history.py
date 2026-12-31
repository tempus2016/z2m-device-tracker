"""The list of past problems: when each opened and cleared, and which keep coming back (problem_history.py)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from problem_history import MAX_REPEATS, build

T0 = datetime(2026, 12, 11, 18, 0, 0, tzinfo=timezone.utc)
PLUG = "0xf00dcafe00000002"
DOOR = "0xf00dcafe00000003"


def at(hours: float) -> str:
    return (T0 + timedelta(hours=hours)).isoformat(timespec="seconds")


NOW = (T0 + timedelta(hours=100)).timestamp()


def entry(ieee: str, kind: str, first: float | None, cleared: float | None = None, name: str = "Sim Plug") -> dict:
    out = {"ieee": ieee, "name": name, "kind": kind, "label": kind.title(), "instance": "zigbee2mqtt"}
    if first is not None:
        out["first"] = at(first)
    if cleared is not None:
        out["cleared"] = at(cleared)
    return out


def test_each_problem_has_its_times_and_how_long_it_lasted():
    log = {
        "since": at(0),
        "open": {"a": entry(PLUG, "offline", 98), "b": entry(DOOR, "battery_low", None)},
        "closed": [entry(DOOR, "late", 10, 12), entry(PLUG, "weak_signal", 20, 20.5)],
    }
    out = build(log, NOW)
    assert out["since"] == at(0)
    assert [(i["kind"], i["seconds"], i["cleared"]) for i in out["items"]] == [
        ("offline", 7200, None),
        ("battery_low", None, None),  # open before the log started: nobody knows since when
        ("weak_signal", 1800, at(20.5)),
        ("late", 7200, at(12)),
    ]
    assert out["repeats"] == []


def test_a_warning_that_keeps_coming_back_is_counted():
    log = {
        "open": {"a": entry(PLUG, "late", 99, name="New name")},
        "closed": [entry(PLUG, "late", n, n + 1, name="Old name") for n in (1, 5, 9)]
        + [entry(PLUG, "offline", n, n + 1) for n in (1, 5)]
        + [entry(DOOR, "late", 1, 2)],
    }
    [one] = build(log, NOW)["repeats"]
    assert (one["ieee"], one["kind"], one["n"], one["seconds"]) == (PLUG, "late", 4, 4 * 3600)
    assert one["name"] == "New name"


def test_repeats_are_capped_and_sorted():
    closed = [entry(f"0x{d:016x}", "late", n, n + 1) for d in range(15) for n in range(3 + (d == 7))]
    repeats = build({"open": {}, "closed": closed}, NOW)["repeats"]
    assert len(repeats) == MAX_REPEATS
    assert repeats[0]["ieee"] == f"0x{7:016x}"


def test_pending_firmware_is_left_out_and_a_bad_log_is_empty():
    assert build({"open": {"a": entry(PLUG, "update", 1)}, "closed": []}, NOW)["items"] == []
    for bad in (None, [], {"open": 3, "closed": "x"}):
        assert build(bad, NOW) == {"since": None, "items": [], "repeats": []}


def test_the_tracker_answers_nothing_when_switched_off(make_tracker):
    tracker = make_tracker()
    tracker.data["issue_log"] = {"open": {"a": entry(PLUG, "offline", 1)}, "closed": []}
    assert len(tracker.problem_history()["items"]) == 1
    tracker.options["problem_history"] = False
    assert tracker.problem_history() is None
