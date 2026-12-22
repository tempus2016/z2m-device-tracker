"""Who is dealing with a problem: validation, the 24-hour expiry, reminders, the tracker wiring."""

from __future__ import annotations

import json
from datetime import date, datetime, timezone
from pathlib import Path

import assignments as owners
import daily_summary
import pytest
from conftest import coordinator, send

NOW = datetime(2026, 6, 1, 12, 0, 0, tzinfo=timezone.utc).timestamp()  # a Monday
TODAY = date(2026, 6, 1)
HOUR = 3600
KEY = "offline:0xf00dcafe00000001"
OPEN = {KEY, "battery_low:0xf00dcafe00000002"}
ADVICE = "last_seen_off:zigbee2mqtt"


def give(kept, people, key=KEY, who="Sam", remind=None, now=NOW, today=TODAY, open_keys=OPEN):
    return owners.assign(kept, people, open_keys, key, who, remind, now, today)


def test_give_a_problem_to_someone():
    kept, people = give({}, [])
    assert kept == {KEY: {"who": "Sam", "since": "2026-06-01T12:00:00+00:00", "remind": None}}
    assert people == ["Sam"]


def test_nothing_is_changed_in_place():
    before, names = {}, []
    give(before, names)
    assert before == {} and names == []


def test_reminder_choices():
    assert give({}, [], remind=1)[0][KEY]["remind"] == "2026-06-02"
    assert give({}, [], remind=3)[0][KEY]["remind"] == "2026-06-04"
    assert give({}, [], remind=7)[0][KEY]["remind"] == "2026-06-08"
    for bad in (0, 2, 365, -1, 1.0, True, "1", "2026-06-04", "tomorrow", [1], {}):
        with pytest.raises(ValueError, match="remind"):
            give({}, [], remind=bad)


def test_names_are_checked():
    for bad in ("", "   ", "\n\t", 5, True, ["Sam"], {"name": "Sam"}, "x" * (owners.MAX_NAME + 1)):
        with pytest.raises(ValueError):
            give({}, [], who=bad)
    assert give({}, [], who="  Sam \n the  elder ")[0][KEY]["who"] == "Sam the elder"
    assert give({}, [], who="x" * owners.MAX_NAME)[0][KEY]["who"] == "x" * owners.MAX_NAME


def test_keys_are_checked():
    for bad in ("", None, 5, ["a"], "k" * (owners.MAX_KEY + 1)):
        with pytest.raises(ValueError, match="key"):
            give({}, [], key=bad)
    with pytest.raises(ValueError, match="no open problem"):
        give({}, [], key="offline:0xf00dcafe000000ff")


def test_a_known_name_is_reused_and_the_list_is_capped():
    kept, people = give({}, ["Sam"], who="sam")
    assert kept[KEY]["who"] == "Sam" and people == ["Sam"]
    full = [f"Person {n}" for n in range(owners.MAX_PEOPLE)]
    assert give({}, full, who="person 3")[1] == full
    with pytest.raises(ValueError, match="at most 12 names"):
        give({}, full, who="One More")


def test_at_most_200_assignments():
    keys = {f"offline:0xf00dcafe{n:08x}" for n in range(owners.MAX_ASSIGNMENTS + 1)}
    kept: dict = {}
    for key in sorted(keys)[: owners.MAX_ASSIGNMENTS]:
        kept, _ = give(kept, ["Sam"], key=key, open_keys=keys)
    last = sorted(keys)[-1]
    with pytest.raises(ValueError, match="at most 200"):
        give(kept, ["Sam"], key=last, open_keys=keys)
    # Changing one that is already there still works.
    assert give(kept, ["Sam"], key=sorted(keys)[0], who="Alex", open_keys=keys)[0][sorted(keys)[0]]["who"] == "Alex"


def test_change_keeps_since_for_the_same_person_and_can_keep_the_reminder():
    kept, people = give({}, [], remind=3)
    later = NOW + 2 * 86400
    same, _ = give(kept, people, remind="keep", now=later, today=date(2026, 6, 3))
    assert same[KEY] == kept[KEY]
    moved, people = give(kept, people, who="Alex", remind=None, now=later, today=date(2026, 6, 3))
    assert moved[KEY] == {"who": "Alex", "since": "2026-06-03T12:00:00+00:00", "remind": None}
    assert people == ["Sam", "Alex"]


def test_done_clears_only_the_assignment():
    kept, people = give({}, [])
    cleared, names = give(kept, people, who=None)
    assert cleared == {} and names == ["Sam"]
    with pytest.raises(ValueError, match="nobody"):
        give({}, [], who=None)
    with pytest.raises(ValueError, match="remind must be null"):
        give(kept, people, who=None, remind=1)
    # A problem that just cleared can still have its name taken off.
    assert give(kept, people, who=None, open_keys=set())[0] == {}


def test_forget_person():
    assert owners.forget_person(["Sam", "Alex"], " sam ") == ["Alex"]
    assert owners.forget_person(["Sam"], "Nobody") == ["Sam"]
    with pytest.raises(ValueError):
        owners.forget_person(["Sam"], None)


# ---------------------------------------------------------------- expiry


def test_an_open_problem_keeps_its_owner():
    kept, _ = give({}, [])
    assert owners.expire(kept, OPEN, NOW + 90 * 86400) == (kept, False)


def test_dropped_only_after_24_hours_gone():
    kept, _ = give({}, [])
    kept, changed = owners.expire(kept, set(), NOW)
    assert changed and kept[KEY]["gone"] == "2026-06-01T12:00:00+00:00"
    assert owners.expire(kept, set(), NOW + 23 * HOUR + 3599) == (kept, False)
    assert owners.expire(kept, set(), NOW + 24 * HOUR) == ({}, True)


def test_a_flapping_problem_keeps_its_owner():
    kept, _ = give({}, [])
    kept, _ = owners.expire(kept, set(), NOW)
    back, changed = owners.expire(kept, OPEN, NOW + 20 * HOUR)
    assert changed and "gone" not in back[KEY] and back[KEY]["who"] == "Sam"
    # Gone again: the 24 hours start over.
    again, _ = owners.expire(back, set(), NOW + 21 * HOUR)
    assert owners.expire(again, set(), NOW + 44 * HOUR) == (again, False)
    assert owners.expire(again, set(), NOW + 45 * HOUR) == ({}, True)


# ---------------------------------------------------------------- reminders


def test_reminder_due_from_the_day_on():
    entry = give({}, [], remind=3)[0][KEY]
    assert not owners.reminder_due(entry, date(2026, 6, 3))
    assert owners.reminder_due(entry, date(2026, 6, 4))
    assert owners.reminder_due(entry, date(2026, 6, 20))
    assert not owners.reminder_due({"who": "Sam", "remind": None}, date(2030, 1, 1))
    assert not owners.reminder_due({"who": "Sam", "remind": "soon"}, date(2030, 1, 1))


def test_view_lists_open_problems_only():
    kept, _ = give({}, [], remind=1)
    assert owners.view(kept, OPEN, TODAY) == {
        KEY: {"who": "Sam", "since": "2026-06-01T12:00:00+00:00", "remind": "2026-06-02", "due": False}
    }
    assert owners.view(kept, OPEN, date(2026, 6, 2))[KEY]["due"] is True
    assert owners.view(kept, set(), TODAY) == {}


ISSUE = {"key": KEY, "name": "Sim Door Back", "label": "Offline", "severity": "warning"}


def test_waiting_is_listed_once():
    kept, _ = give({}, [], remind=1)
    assert owners.waiting(kept, [ISSUE], TODAY) == {}
    due = owners.waiting(kept, [ISSUE], date(2026, 6, 2))
    assert due == {KEY: "Sim Door Back (offline): Sam, since Monday"}
    assert owners.waiting(kept, [], date(2026, 6, 2)) == {}
    told = owners.mark_reminded(kept, due)
    assert owners.waiting(told, [ISSUE], date(2026, 6, 3)) == {}
    # A new reminder day is told again; keeping the same day is not.
    assert "reminded" in give(told, ["Sam"], remind="keep", today=date(2026, 6, 3))[0][KEY]
    assert "reminded" not in give(told, ["Sam"], remind=1, today=date(2026, 6, 3))[0][KEY]


def test_daily_summary_line():
    now_open = daily_summary.snapshot([ISSUE])
    _, message = daily_summary.build(now_open, dict(now_open), waiting=["Sim Door Back (offline): Sam, since Monday"])
    assert message.splitlines()[-1] == "Waiting on someone (1): Sim Door Back (offline): Sam, since Monday"
    assert "Waiting on someone" not in daily_summary.build(now_open, dict(now_open))[1]
    assert daily_summary.build({}, {}, waiting=[]) is None


# ---------------------------------------------------------------- stored data


def test_load_drops_what_it_cannot_read():
    good = {"who": "Sam", "since": "2026-06-01T12:00:00+00:00", "remind": "2026-06-04"}
    raw = {
        KEY: {**good, "gone": "2026-06-01T13:00:00+00:00", "reminded": True, "extra": 1},
        "a": {**good, "who": ""},
        "b": {**good, "since": "yesterday"},
        "c": "Sam",
        "d": {**good, "remind": "soon", "gone": 5, "reminded": "yes"},
        "": good,
    }
    assert owners.load(raw) == {
        KEY: {**good, "gone": "2026-06-01T13:00:00+00:00", "reminded": True},
        "d": {**good, "remind": None},
    }
    for bad in (None, [], "x", 5):
        assert owners.load(bad) == {}
        assert owners.load_people(bad) == []
    many = {f"k{n}": good for n in range(owners.MAX_ASSIGNMENTS + 50)}
    assert len(owners.load(many)) == owners.MAX_ASSIGNMENTS
    assert owners.load_people(["Sam", "sam", 5, "", "x" * 31, "Alex"]) == ["Sam", "Alex"]
    assert len(owners.load_people([f"P{n}" for n in range(40)])) == owners.MAX_PEOPLE


# ---------------------------------------------------------------- tracker


def with_advice(tracker) -> None:
    send(tracker, "bridge/devices", [coordinator()])
    send(tracker, "bridge/info", {"version": "2.6.0", "config": {"advanced": {"channel": 15, "last_seen": "disable"}}})
    tracker.evaluate_health()


def test_tracker_assign_and_snapshot(tracker, clock):
    with_advice(tracker)
    assert tracker.assign_issue("offline:0xf00dcafe00000009", "Sam", None)["ok"] is False
    assert tracker.assign_issue(ADVICE, "Sam", 2) == {"ok": False, "error": 'remind must be null, 1, 3, 7 or "keep"'}
    assert tracker.assign_issue(ADVICE, "Sam", 1) == {"ok": True}
    shown = json.loads(tracker.snapshot_json())["assignments"]
    assert shown["people"] == ["Sam"]
    assert shown["by_key"][ADVICE] == {"who": "Sam", "since": clock.iso(), "remind": "2026-06-02", "due": False}
    # The problem itself is still listed.
    assert any(i["key"] == ADVICE for i in tracker.issues)
    assert tracker.assign_issue(ADVICE, None, None) == {"ok": True}
    assert json.loads(tracker.snapshot_json())["assignments"] == {"by_key": {}, "people": ["Sam"]}
    assert any(i["key"] == ADVICE for i in tracker.issues)
    assert tracker.forget_assignee("Sam") == {"ok": True}
    assert tracker.data["assignment_people"] == []


def test_tracker_reminder_is_listed_once(tracker, clock):
    with_advice(tracker)
    tracker.assign_issue(ADVICE, "Sam", 1)
    assert tracker.waiting_on(mark=True) == {}
    clock.advance(days=1)
    assert tracker.assignment_view()["by_key"][ADVICE]["due"] is True
    [text] = tracker.waiting_on().values()
    assert text.endswith(": Sam, since Monday")
    assert len(tracker.waiting_on(mark=True)) == 1
    assert tracker.waiting_on(mark=True) == {}


def test_tracker_drops_the_owner_a_day_after_the_problem_went(tracker, clock):
    with_advice(tracker)
    tracker.assign_issue(ADVICE, "Sam", None)
    send(tracker, "bridge/info", {"version": "2.6.0", "config": {"advanced": {"channel": 15, "last_seen": "ISO_8601"}}})
    tracker.evaluate_health()
    assert "gone" in tracker.data["assignments"][ADVICE]
    clock.advance(hours=23)
    tracker.evaluate_health()
    assert ADVICE in tracker.data["assignments"]
    clock.advance(hours=1)
    tracker.evaluate_health()
    assert tracker.data["assignments"] == {}


def test_saved_loaded_and_in_the_backup(tracker, make_tracker, clock):
    with_advice(tracker)
    tracker.assign_issue(ADVICE, "Sam", 7)
    tracker.save(force=True)
    again = make_tracker()
    again.load()
    assert again.data["assignments"][ADVICE]["who"] == "Sam"
    assert again.data["assignment_people"] == ["Sam"]
    backup = json.loads(tracker.backup())
    backup["history"]["assignments"]["bad"] = {"who": 5}
    fresh = make_tracker()
    assert fresh.restore(backup)["ok"]
    assert fresh.data["assignments"] == {ADVICE: tracker.data["assignments"][ADVICE]}
    assert fresh.data["assignment_people"] == ["Sam"]


def test_old_data_files_load(make_tracker, data_dir, clock):
    (data_dir / "history.json").write_text(json.dumps({"devices": {}, "events": []}), encoding="utf-8")
    old = make_tracker()
    old.load()
    assert old.assignment_view() == {"by_key": {}, "people": []}
    assert old.waiting_on(mark=True) == {}


def test_route_is_wired():
    app = Path(__file__).resolve().parents[1] / "z2m_tracker" / "app"
    assert '@post("/api/assign")' in (app / "routes_upkeep.py").read_text(encoding="utf-8")
    assert "tracker.waiting_on(mark=bool(day))" in (app / "app_summary.py").read_text(encoding="utf-8")
    actions = (app / "www" / "js" / "actions.js").read_text(encoding="utf-8")
    assert f'maxlength="{owners.MAX_NAME}"' in actions
    for days in owners.REMIND_DAYS:
        assert f'<option value="{days}">' in actions
