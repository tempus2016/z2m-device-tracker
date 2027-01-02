"""The floor plan's day slider: daily signal, battery and online values for the last 30 days."""

from __future__ import annotations

import base64
from datetime import datetime, timezone
from pathlib import Path

import floorplan
from conftest import PLUG, SENSOR, send, z2m_device

DAY = 86400
# Noon, 10 Dec 2026 (UTC).
NOW = datetime(2026, 12, 10, 12, tzinfo=timezone.utc).timestamp()
TODAY = int(NOW // DAY * DAY)
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 24


def iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, tz=timezone.utc).isoformat(timespec="seconds")


def test_the_slider_has_thirty_days_and_today():
    days = floorplan.timeline_days(NOW)
    assert len(days) == floorplan.TIMELINE_DAYS + 1 == 31
    assert days[-1] == TODAY
    assert days[0] == TODAY - 30 * DAY
    assert all(b - a == DAY for a, b in zip(days, days[1:], strict=False))


def test_daily_signal_is_the_average_of_each_day():
    days = [TODAY - 2 * DAY, TODAY - DAY, TODAY]
    rows = [[TODAY - 2 * DAY, 40, 150, 3, 60], [TODAY, 100, 230, 2, 130], [TODAY - 9 * DAY, 1, 1, 1, 1], "junk"]
    assert floorplan.daily_signal(rows, days) == [50, None, 115]
    assert floorplan.daily_signal(None, days) == [None, None, None]
    # A day with no count, or a reading that isn't a number, is no reading.
    assert floorplan.daily_signal([[TODAY, 1, 0, 0, 1], [TODAY - DAY, 1, "x", 1, 1]], days) == [None, None, None]


def test_dbm_averages_stay_negative():
    assert floorplan.daily_signal([[TODAY, -80, -140, 2, -60]], [TODAY]) == [-70]


def test_battery_is_the_last_level_at_the_end_of_each_day():
    days = [TODAY - i * DAY for i in range(12, -1, -1)]
    points = [[TODAY - 12 * DAY, 90.0], [TODAY - 10 * DAY, 88.4], [TODAY - 1 * DAY, 60.0], [TODAY - 3 * DAY, 120.0]]
    values = floorplan.daily_battery(points, days)
    assert values[0] == 90  # 12 days ago
    assert values[1] == 90  # carried from the day before
    assert values[2] == 88  # 10 days ago
    # Carried for 7 days, then unknown until the next reading (120 % is not a level).
    assert values[2:9] == [88] * 7
    assert values[9:11] == [None, None]
    assert values[11:] == [60, 60]
    assert floorplan.daily_battery(None, days) == [None] * 13


def test_health_is_offline_at_day_end_or_for_a_while():
    days = [TODAY - 3 * DAY, TODAY - 2 * DAY, TODAY - DAY, TODAY]
    outages = [
        # A short drop three days ago.
        {"start": iso(TODAY - 3 * DAY + 3600), "end": iso(TODAY - 3 * DAY + 7200)},
        # Offline from the evening two days ago until the morning after.
        {"start": iso(TODAY - DAY - 3600), "end": iso(TODAY - DAY + 3600)},
        {"start": "not a time", "end": None},
    ]
    assert floorplan.daily_health(outages, days, NOW) == [1, 2, 1, 0]
    # Still offline now: today counts as offline at its end.
    still = [{"start": iso(NOW - 600), "end": None}]
    assert floorplan.daily_health(still, days, NOW) == [0, 0, 0, 2]
    assert floorplan.daily_health(None, days, NOW) == [0, 0, 0, 0]


def test_devices_found_at_install_did_not_join_later():
    start = TODAY - 30 * DAY
    seen = {
        "a": iso(TODAY - 60 * DAY),  # the install
        "b": iso(TODAY - 60 * DAY + 3600),  # found with it
        "c": iso(TODAY - 5 * DAY),  # joined in the window
        "d": iso(TODAY - 45 * DAY),  # joined before the window
        "e": None,
    }
    assert floorplan.joined_after(seen, start) == {"c": int(TODAY - 5 * DAY)}
    # Installed inside the window: what was there on day one is not "added".
    assert floorplan.joined_after({"a": iso(TODAY - 10 * DAY), "b": iso(TODAY - 10 * DAY + 60)}, start) == {}
    assert floorplan.joined_after({}, start) == {}


def test_the_floor_gets_daily_values_for_its_devices(tracker, clock):
    send(
        tracker,
        "bridge/devices",
        [z2m_device(SENSOR, "Sim Sensor Kitchen"), z2m_device(PLUG, "Sim Plug Kitchen", "Router")],
    )
    floor, _ = tracker.floorplan_save_floor({"name": "Ground"})
    assert tracker.floorplan_set_image(floor["id"], base64.b64encode(PNG).decode()) is None
    tracker.floorplan_place(floor["id"], SENSOR, 0.2, 0.2)
    tracker.floorplan_place(floor["id"], PLUG, 0.6, 0.6)
    devices = tracker.data["devices"]
    devices[SENSOR]["first_seen"] = iso(TODAY - 90 * DAY)
    # The plug joined five days ago, well after Shepherd started.
    devices[PLUG]["first_seen"] = iso(TODAY - 5 * DAY + 3600)
    for days_ago, lqi in ((20, 40), (20, 56), (1, 120)):
        tracker.metrics.add_lqi(SENSOR, lqi, TODAY - days_ago * DAY + 600)
    tracker.metrics.add_battery(SENSOR, 77, TODAY - 2 * DAY + 600)
    tracker.metrics.add_lqi(PLUG, 200, TODAY - 2 * DAY + 600)

    result = tracker.floorplan_timeline(floor["id"], NOW)
    assert result["days"] == floorplan.timeline_days(NOW)
    sensor = result["devices"][SENSOR]
    assert sensor["s"][10] == 48  # 20 days ago
    assert sensor["s"][29] == 120
    assert sensor["s"][30] is None
    assert sensor["b"][28:] == [77, 77, 77]
    assert sensor["h"] == [0] * 31
    plug = result["devices"][PLUG]
    assert "b" not in plug  # no battery: no list
    # Before the day it joined there is nothing, not "online".
    assert plug["h"][:25] == [None] * 25
    assert plug["h"][25:] == [0] * 6
    assert plug["s"][28] == 200
    assert result["joined"] == {PLUG: int(TODAY - 5 * DAY + 3600)}

    assert tracker.floorplan_timeline("nosuchfloor", NOW) is None
    assert tracker.floorplan_timeline(None, NOW) is None


def test_bluetooth_days_are_in_dbm(tracker):
    send(tracker, "bridge/devices", [z2m_device(SENSOR, "Sim Sensor Kitchen")])
    floor, _ = tracker.floorplan_save_floor({"name": "Ground"})
    assert tracker.floorplan_set_image(floor["id"], base64.b64encode(PNG).decode()) is None
    tracker.floorplan_place(floor["id"], SENSOR, 0.2, 0.2)
    tracker.data["devices"][SENSOR].update({"instance": "bluetooth", "first_seen": iso(TODAY - 90 * DAY)})
    tracker.metrics.add_rssi(SENSOR, -82, TODAY - DAY + 600)
    assert tracker.floorplan_timeline(floor["id"], NOW)["devices"][SENSOR]["s"][29] == -82


def test_the_page_reads_dbm_for_every_radio_that_has_it():
    """Signal, Coverage and the day slider each decide through planDbm: none names the radios itself."""
    page = (Path(floorplan.__file__).parent / "www" / "js" / "network.js").read_text()
    assert "const planDbm = (d) => isWifi(d) || isZwave(d) || isBt(d);" in page
    assert 'isWifi(d) || d.instance === "zwave"' not in page


def test_the_route_is_served():
    from pathlib import Path

    source = (Path(__file__).resolve().parent.parent / "z2m_tracker/app/web_server.py").read_text(encoding="utf-8")
    assert 'path == "/api/floorplan/timeline"' in source
