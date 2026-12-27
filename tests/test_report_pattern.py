"""The device page's Reports tab: which readings changed in each hour, and the week of hours it draws."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import demo
import pytest
import report_pattern as rp
from conftest import PLUG, ROUTER_A, ROUTER_B, SENSOR, START, coordinator, send, z2m_device
from metrics import CHG_KEEP_HOURS, CHG_MAX_KEYS, Metrics

HOUR = 3600
DAY = 86400
UTC = timezone.utc
IEEE = "0xf00dcafe00000001"


def ts(*args, tz=UTC) -> float:
    return datetime(*args, tzinfo=tz).timestamp()


def cell(out: dict, date: str, hour: int):
    return next(d for d in out["days"] if d["date"] == date)["hours"][hour]


# ---------------------------------------------------------------- what changed


def test_first_message_has_nothing_to_compare_with():
    known, changed = rp.compare(None, {"temperature": 20, "linkquality": 90})
    assert changed is None
    assert known == {"temperature": 20}


def test_same_values_and_noise_are_no_change():
    known, _ = rp.compare(None, {"temperature": 20, "linkquality": 90, "last_seen": "a", "elapsed": 1})
    again = {"temperature": 20, "linkquality": 12, "last_seen": "b", "elapsed": 9, "update": {"state": "available"}}
    assert rp.compare(known, again)[1] == []


def test_partial_payload_is_compared_on_its_own_keys():
    known, _ = rp.compare(None, {"temperature": 20, "humidity": 50})
    known, changed = rp.compare(known, {"humidity": 51})
    assert changed == ["humidity"]
    # The temperature is still known, so the same value again is a repeat.
    known, changed = rp.compare(known, {"temperature": 20, "humidity": 51})
    assert changed == []


def test_new_key_counts_as_changed():
    known, _ = rp.compare(None, {"temperature": 20})
    assert rp.compare(known, {"temperature": 20, "battery": 90})[1] == ["battery"]


def test_equal_actions_are_two_events_but_an_empty_one_is_not():
    known, _ = rp.compare(None, {"action": "single"})
    known, changed = rp.compare(known, {"action": "single"})
    assert changed == ["action"]
    known, _ = rp.compare(known, {"action": ""})
    assert rp.compare(known, {"action": ""})[1] == []


def test_a_device_that_only_sends_link_quality_repeats_itself():
    known, changed = rp.compare(None, {"linkquality": 90})
    assert changed is None
    assert rp.compare(known, {"linkquality": 80})[1] == []


def test_known_values_stay_bounded():
    known = None
    for n in range(rp.MAX_KNOWN + 50):
        known, _ = rp.compare(known, {f"k{n}": n})
    assert len(known) == rp.MAX_KNOWN


# ---------------------------------------------------------------- the week


def test_days_and_hours_in_utc():
    now = START + 20 * 60  # 2026-06-01 12:20
    out = rp.build([[START - 8 * DAY, 9], [START - DAY, 4], [START, 2]], [], now, UTC)
    assert [d["date"] for d in out["days"]] == [f"2026-05-{n}" for n in range(26, 32)] + ["2026-06-01"]
    assert all(len(d["hours"]) == 24 for d in out["days"])
    assert cell(out, "2026-05-31", 12)["n"] == 4
    assert cell(out, "2026-06-01", 12) == {"n": 2, "level": 2, "now": True}
    assert cell(out, "2026-06-01", 13) is None
    assert cell(out, "2026-05-26", 0) == {"n": 0, "level": 0}
    assert out["minute"] == 0


def test_hours_before_the_first_message_are_empty_not_zero():
    out = rp.build([[START - DAY, 4]], [], START, UTC)
    assert cell(out, "2026-05-31", 11) is None
    assert cell(out, "2026-05-31", 12)["n"] == 4
    assert cell(out, "2026-05-31", 13) == {"n": 0, "level": 0}


def test_no_rows_and_bad_rows():
    out = rp.build([], [], START, UTC)
    assert out["usual"] is None
    assert not any(h for d in out["days"] for h in d["hours"])
    bad = [None, "x", [START], [START, "5"], [None, 5], [START, float("nan")], [START, True]]
    assert rp.build(bad, [None, [START, 1]], START, UTC) == out
    assert rp.build("nonsense", {"a": 1}, START, UTC) == out


def test_half_hour_timezone():
    tz = timezone(timedelta(hours=5, minutes=30))
    # 12:00 UTC is 17:30 there: the row belongs to the 17 hour, also at 18:15 local.
    out = rp.build([[START - HOUR, 3], [START, 3]], [[START, 3, 3, {}]], START + 45 * 60, tz)
    assert cell(out, "2026-06-01", 17) == {"n": 3, "level": 2, "now": True, "compared": 3, "same": 3, "keys": []}
    assert cell(out, "2026-06-01", 16)["n"] == 3
    assert cell(out, "2026-06-01", 18) is None
    assert out["minute"] == 30
    assert rp.slot(START + 45 * 60, tz) == ("2026-06-01", 17)


def test_clocks_forward_leaves_the_skipped_hour_empty():
    tz = ZoneInfo("Europe/London")  # 2026-03-29 01:00 becomes 02:00
    now = ts(2026, 3, 30, 12)
    rows = [[ts(2026, 3, 29) + n * HOUR, n + 1] for n in range(5)]
    out = rp.build(rows, [], now, tz)
    assert [h and h["n"] for h in out["days"][-2]["hours"][:6]] == [1, None, 2, 3, 4, 5]


def test_clocks_back_adds_the_repeated_hour_together():
    tz = ZoneInfo("Europe/London")  # 2026-10-25 02:00 becomes 01:00
    first = ts(2026, 10, 25, 0)  # 01:00 summer time
    rows = [[first, 4], [first + HOUR, 6]]
    chg = [[first, 4, 1, {"temperature": 3}], [first + HOUR, 5, 2, {"temperature": 1, "humidity": 9}]]
    got = cell(rp.build(rows, chg, ts(2026, 10, 25, 12), tz), "2026-10-25", 1)
    assert (got["n"], got["compared"], got["same"]) == (10, 9, 3)
    assert got["keys"] == [["humidity", 9], ["temperature", 4]]


def test_two_rows_for_one_hour_are_added_together():
    chg = [[START, 4, 1, {"a": 3}], [START - HOUR, 1, 1, {}], [START, 2, 1, {"a": 1}]]
    got = cell(rp.build([[START, 5], [START - HOUR, 1], [START, 2]], chg, START, UTC), "2026-06-01", 12)
    assert (got["n"], got["compared"], got["same"], got["keys"]) == (7, 6, 2, [["a", 4]])


def test_levels_against_the_usual_hour():
    counts = [10, 10, 10, 4, 5, 14, 15, 39, 40, 0]
    rows = [[START - (len(counts) - i) * HOUR, n] for i, n in enumerate(counts) if n]
    out = rp.build(rows, [], START + 60, UTC)
    assert out["usual"] == 10
    hours = out["days"][-1]["hours"]
    assert [hours[2 + i]["level"] for i in range(len(counts))] == [2, 2, 2, 1, 2, 2, 3, 3, 4, 0]


def test_changed_keys_most_frequent_first_and_damaged_counts_left_out():
    chg = [
        [START, 5, 1, {"a": 1, "b": 3, "c": "x", "d": -1}],
        [START - HOUR, 2, 0, "no"],
        [START - 2 * HOUR, 1, "1", {}],
    ]
    out = rp.build([[START - 2 * HOUR, 5], [START, 5]], chg, START, UTC)
    assert cell(out, "2026-06-01", 12)["keys"] == [["b", 3], ["a", 1]]
    assert "compared" not in cell(out, "2026-06-01", 11)
    assert "compared" not in cell(out, "2026-06-01", 10)


# ---------------------------------------------------------------- the stored series


def test_changes_roll_over_by_the_hour_and_are_kept_8_days(tmp_path):
    m = Metrics(str(tmp_path / "metrics.json"))
    m.add_changes(IEEE, ["temperature"], START)
    m.add_changes(IEEE, [], START + 60)
    m.add_changes(IEEE, ["temperature", "humidity"], START + 120)
    m.add_changes(IEEE, [], START + HOUR)
    assert m.series[IEEE]["chg"] == [
        [START, 3, 1, {"temperature": 2, "humidity": 1}],
        [START + HOUR, 1, 1, {}],
    ]
    m.add_changes(IEEE, [], START + (CHG_KEEP_HOURS + 1) * HOUR)
    assert [r[0] for r in m.series[IEEE]["chg"]] == [START + HOUR, START + (CHG_KEEP_HOURS + 1) * HOUR]
    assert CHG_KEEP_HOURS == 24 * 8


def test_changes_keep_12_keys_an_hour_and_skip_long_names(tmp_path):
    m = Metrics(str(tmp_path / "metrics.json"))
    m.add_changes(IEEE, ["x" * 41, *(f"k{n}" for n in range(20))], START)
    m.add_changes(IEEE, ["k0", "k19"], START)
    [[_, compared, same, keys]] = m.series[IEEE]["chg"]
    assert (compared, same) == (2, 0)
    assert len(keys) == CHG_MAX_KEYS == 12
    assert keys["k0"] == 2 and "k19" not in keys and "x" * 41 not in keys


def test_changes_survive_a_restart_and_older_files_have_none(tmp_path):
    path = tmp_path / "metrics.json"
    path.write_text(json.dumps({IEEE: {"msg": [[START, 3]]}}))
    m = Metrics(str(path))
    m.load()
    assert m.pattern_rows(IEEE) == ([[START, 3]], [])
    m.add_changes(IEEE, ["temperature"], START)
    m.save()
    again = Metrics(str(path))
    again.load()
    assert again.pattern_rows(IEEE) == ([[START, 3]], [[START, 1, 0, {"temperature": 1}]])


def test_damaged_changes_are_treated_as_missing(tmp_path):
    m = Metrics(str(tmp_path / "metrics.json"))
    for damaged in (
        "x",
        5,
        {"a": 1},
        [None],
        [[START]],
        [[START, 1, 1, None]],
        [[START, "1", 1, {}]],
        [["a", 1, 1, {}]],
    ):
        m.series[IEEE] = {"chg": damaged}
        m.pattern_rows(IEEE)
        m.add_changes(IEEE, ["temperature"], START)
        assert m.series[IEEE]["chg"][-1] == [START, 1, 0, {"temperature": 1}]
        m.add_changes(IEEE, [], START + HOUR)
        assert len(m.series[IEEE]["chg"]) == 2
    m.series[IEEE] = {"chg": [[START, 1, 0, {"temperature": "many"}]]}
    m.add_changes(IEEE, ["temperature"], START)
    assert m.series[IEEE]["chg"] == [[START, 2, 0, {"temperature": 1}]]


# ---------------------------------------------------------------- the tracker


def setup(tracker) -> None:
    send(
        tracker,
        "bridge/devices",
        [
            coordinator(),
            z2m_device(PLUG, "Lamp", "Router"),
            z2m_device(ROUTER_A, "Hall plug", "Router"),
            z2m_device(ROUTER_B, "Shed plug", "Router"),
            z2m_device(SENSOR, "Door"),
        ],
    )


def test_repeats_and_changes_are_recorded(tracker, clock):
    setup(tracker)
    for value in (20, 20, 20, 21):
        send(tracker, "Door", {"temperature": value, "linkquality": 90 + value})
    assert tracker.metrics.series[SENSOR]["msg"] == [[START, 4]]
    assert tracker.metrics.series[SENSOR]["chg"] == [[START, 3, 2, {"temperature": 1}]]
    out = tracker.report_pattern(SENSOR)
    assert out["breakdown"] is True
    got = cell(out, "2026-06-01", 12)
    assert (got["n"], got["compared"], got["same"], got["keys"]) == (4, 3, 2, [["temperature", 1]])


def test_retained_other_payloads_and_other_sources_record_no_changes(tracker, clock):
    setup(tracker)
    for value in (20, 21):
        body = json.dumps({"temperature": value}).encode()
        tracker.handle_message("zigbee2mqtt", "zigbee2mqtt/Door", body, retained=True)
        send(tracker, "Lamp", "ON")
    assert "chg" not in tracker.metrics.series.get(SENSOR, {})
    assert "chg" not in tracker.metrics.series.get(PLUG, {})
    tracker.data["devices"][PLUG]["instance"] = "zha"
    tracker.names["zha"] = {"Lamp": PLUG}
    for value in (1, 2):
        with tracker.lock:
            tracker._handle_state("zha", "Lamp", json.dumps({"power": value}))
    assert tracker.metrics.series[PLUG]["msg"][0][1] == 2
    assert "chg" not in tracker.metrics.series[PLUG]
    assert tracker.report_pattern(PLUG)["breakdown"] is False


def rows(tracker, key: str) -> list:
    return tracker.metrics.series.get(SENSOR, {}).get(key, [])


@pytest.mark.parametrize("millis", [False, True])
def test_a_cached_state_sent_again_is_not_counted(tracker, clock, millis):
    """Zigbee2MQTT sends its cache again when Home Assistant restarts: live, with the old last_seen."""
    setup(tracker)
    seen = clock.iso()
    state = {"temperature": 20, "linkquality": 90, "last_seen": int(clock.now * 1000) if millis else seen}
    send(tracker, "Door", state)
    send(tracker, "Door/availability", {"state": "offline"})
    recent = list(tracker._recent[SENSOR])
    clock.advance(days=3)
    for _ in range(2):
        send(tracker, "Door", state)
        clock.advance(hours=1)
    assert rows(tracker, "msg") == [[START, 1]]
    assert rows(tracker, "chg") == []
    record = tracker.data["devices"][SENSOR]
    assert (record["last_seen"], record["availability"]) == (seen, "offline")
    assert list(tracker._recent[SENSOR]) == recent
    logged = [m for m in tracker.recent_messages(SENSOR) if m["kind"] == "state"]
    assert len(logged) == 3


def test_a_cached_state_after_a_restart_is_only_compared_with(tracker, clock):
    setup(tracker)
    old = clock.iso()
    tracker.data["devices"][SENSOR]["last_seen"] = old
    clock.advance(days=3)
    send(tracker, "Door", {"temperature": 20, "last_seen": old})
    assert rows(tracker, "msg") == [] and rows(tracker, "chg") == []
    clock.advance(hours=1)
    send(tracker, "Door", {"temperature": 21, "last_seen": clock.iso()})
    hour = clock.now // HOUR * HOUR
    assert rows(tracker, "msg") == [[hour, 1]]
    assert rows(tracker, "chg") == [[hour, 1, 0, {"temperature": 1}]]


def test_a_changed_reading_counts_with_an_old_last_seen(tracker, clock):
    """Occupancy goes back to false on Zigbee2MQTT's own timer, which leaves last_seen as it was."""
    setup(tracker)
    seen = clock.iso()
    send(tracker, "Door", {"occupancy": True, "last_seen": seen})
    clock.advance(90)
    send(tracker, "Door", {"occupancy": False, "last_seen": seen})
    assert rows(tracker, "msg") == [[START, 2]]
    assert rows(tracker, "chg") == [[START, 1, 0, {"occupancy": 1}]]


def test_equal_messages_in_the_same_second_both_count(tracker, clock):
    setup(tracker)
    for _ in range(2):
        send(tracker, "Door", {"temperature": 20, "last_seen": clock.iso()})
    assert rows(tracker, "msg") == [[START, 2]]
    assert rows(tracker, "chg") == [[START, 1, 1, {}]]


def test_a_newer_last_seen_with_the_same_values_is_a_repeat(tracker, clock):
    setup(tracker)
    send(tracker, "Door", {"temperature": 20, "last_seen": clock.iso()})
    clock.advance(minutes=10)
    seen = clock.iso()
    # Delivered late: old, but newer than the one before it.
    clock.advance(minutes=5)
    send(tracker, "Door", {"temperature": 20, "last_seen": seen})
    assert rows(tracker, "msg") == [[START, 2]]
    assert rows(tracker, "chg") == [[START, 1, 1, {}]]


def test_equal_messages_without_last_seen_count(tracker, clock):
    setup(tracker)
    for _ in range(3):
        send(tracker, "Door", {"temperature": 20})
        clock.advance(minutes=5)
    assert rows(tracker, "msg") == [[START, 3]]
    assert rows(tracker, "chg") == [[START, 2, 2, {}]]


def test_a_retained_state_is_not_counted(tracker, clock):
    setup(tracker)
    body = json.dumps({"temperature": 20}).encode()
    tracker.handle_message("zigbee2mqtt", "zigbee2mqtt/Door", body, retained=True)
    assert rows(tracker, "msg") == []
    assert SENSOR not in tracker._recent


def test_live_text_payloads_still_count_as_talking(tracker, clock):
    setup(tracker)
    send(tracker, "Door", "ON")
    assert len(tracker._recent[SENSOR]) == 1


def test_forget_drops_the_known_values(tracker, clock):
    setup(tracker)
    send(tracker, "Door", {"temperature": 20})
    assert SENSOR in tracker._reported_values
    tracker.forget(SENSOR)
    assert SENSOR not in tracker._reported_values
    assert tracker.report_pattern(SENSOR) is None


def test_marks_hold_events_and_router_changes(tracker, clock, tmp_path):
    tracker.load_scans(str(tmp_path / "scans.json"))
    setup(tracker)
    send(tracker, "Door", {"temperature": 20})
    tracker._record_scan("zigbee2mqtt", clock.iso(), {SENSOR: {"ieee": ROUTER_A, "lqi": 80}}, {}, "")
    clock.advance(hours=1)
    send(tracker, "Door/availability", {"state": "online"})
    send(tracker, "Door/availability", {"state": "offline"})
    clock.advance(hours=1)
    tracker._record_scan("zigbee2mqtt", clock.iso(), {SENSOR: {"ieee": ROUTER_B, "lqi": 80}}, {}, "")
    marks = tracker.report_pattern(SENSOR)["marks"]
    offline = next(m for m in marks if m.get("event", {}).get("kind") == "offline")
    assert (offline["date"], offline["hour"]) == ("2026-06-01", 13)
    [moved] = [m for m in marks if "router" in m]
    assert (moved["date"], moved["hour"]) == ("2026-06-01", 14)
    assert moved["router"] == {"at": clock.iso(), "name": "Shed plug", "previous": "Hall plug"}
    # Only the kinds that explain a flood or a silence.
    tracker._add_event(clock.iso(), "zigbee2mqtt", SENSOR, "Door", "renamed", "")
    tracker._add_event(clock.iso(), "zigbee2mqtt", PLUG, "Lamp", "offline", "")
    assert len(tracker.report_pattern(SENSOR)["marks"]) == len(marks)
    # Times no calendar can hold in some time zones are left out, not an error.
    for tz, damaged in ((-5, "0001-01-01T00:00:00+00:00"), (5, "9999-12-31T23:59:59+00:00")):
        tracker.local_tz = timezone(timedelta(hours=tz))
        tracker._add_event(damaged, "zigbee2mqtt", SENSOR, "Door", "offline", "")
        assert len(tracker.report_pattern(SENSOR)["marks"]) == len(marks)
    clock.advance(days=9)
    assert tracker.report_pattern(SENSOR)["marks"] == []


def test_backup_keeps_the_changes_and_takes_a_file_without_them(tracker, make_tracker, clock):
    setup(tracker)
    for value in (20, 21):
        send(tracker, "Door", {"temperature": value})
    blob = json.loads(tracker.backup())
    fresh = make_tracker()
    fresh.restore(blob)
    assert fresh.metrics.series[SENSOR]["chg"] == [[START, 1, 0, {"temperature": 1}]]
    del blob["metrics"][SENSOR]["chg"]
    fresh.restore(blob)
    assert cell(fresh.report_pattern(SENSOR), "2026-06-01", 12) == {"n": 2, "level": 2, "now": True}


# ---------------------------------------------------------------- the endpoint


@pytest.fixture
def get(tracker, clock, monkeypatch):
    """GET a path from the real route code, without a socket: (status, answer)."""
    import main  # noqa: F401 - web_server reads the state main builds, so main loads first
    import web_server

    monkeypatch.setitem(web_server.Handler._get.__globals__, "tracker", tracker)

    def ask(path: str, view=None) -> tuple[int, dict]:
        handler = object.__new__(web_server.Handler)
        handler.path = path
        answers = []
        handler._allowed = lambda: True
        handler._demo_view = lambda: view
        handler._json = lambda status, payload: answers.append((status, json.loads(json.dumps(payload))))
        handler._get()
        return answers[0]

    return ask


def test_endpoint_known_and_unknown_devices(get, tracker, clock):
    setup(tracker)
    send(tracker, "Door", {"temperature": 20})
    status, answer = get(f"/api/report_pattern?ieee={SENSOR.upper().replace('X', 'x')}")
    assert status == 200
    assert answer["ieee"] == SENSOR and len(answer["days"]) == 7
    for bad in ("0x0000000000000bad", "0xf00dcafe000000ff", "../etc", ""):
        assert get(f"/api/report_pattern?ieee={bad}") == (404, {"error": "Unknown device"})


def test_endpoint_answers_from_the_demo_home(get, tmp_path):
    demo.build(tmp_path / "demo", START)
    view = demo.DemoSource(tmp_path / "demo")
    ieee = next(i for i, d in view.tracker.data["devices"].items() if d["friendly_name"] == "Sim Plug Kitchen")
    status, answer = get(f"/api/report_pattern?ieee={ieee}", view)
    assert status == 200 and answer["ieee"] == ieee
    # The real tracker doesn't know the demo's devices.
    assert get(f"/api/report_pattern?ieee={ieee}")[0] == 404


def test_page_data_leaves_the_pattern_out(tracker, clock):
    setup(tracker)
    send(tracker, "Door", {"temperature": 20})
    send(tracker, "Door", {"temperature": 21})
    page = tracker.snapshot_json()
    page = page if isinstance(page, str) else page.decode()
    assert '"chg"' not in page and '"compared"' not in page
