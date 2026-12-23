"""What Shepherd stores: sizes per group, growth from the daily points, and what a trim deletes."""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone

import disk_usage
import pytest
from backup_history import BackupHistory
from conftest import START
from disk_usage import AGES, GROUPS, SizeLog

DAY = 86400
IEEE = "0xf00dcafe00000001"


def iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, tz=timezone.utc).isoformat(timespec="seconds")


def write(path, size: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x" * size)


# ------------------------------------------------------------------ sizes


@pytest.mark.parametrize(
    ("relative", "group"),
    [
        ("history.json", "history"),
        ("history.json.bak", "history"),
        ("history.json.broken-20260601", "history"),
        ("metrics.json", "trends"),
        ("metrics.json.12.34.tmp", "trends"),
        ("scans.json", "scans"),
        ("coordinator_backups/index.json", "backups"),
        ("coordinator_backups/zigbee2mqtt-20260601T120000Z.json", "backups"),
        ("options.json", "other"),
        ("api_token", "other"),
        ("storage_sizes.json", "other"),
        ("floorplans/ground.png", "other"),
        ("history.jsonx", "other"),
        ("elsewhere/history.json", "other"),
    ],
)
def test_classify(relative, group):
    assert disk_usage.classify(relative) == group


def test_measure_groups_the_real_files(tmp_path):
    write(tmp_path / "history.json", 1000)
    write(tmp_path / "history.json.bak", 900)
    write(tmp_path / "metrics.json", 500)
    write(tmp_path / "scans.json", 40)
    write(tmp_path / "coordinator_backups" / "index.json", 7)
    write(tmp_path / "coordinator_backups" / "zigbee2mqtt-20260601T120000Z.json", 300)
    write(tmp_path / "options.json", 11)
    write(tmp_path / "floorplans" / "deep" / "ground.png", 5)
    assert disk_usage.measure(str(tmp_path)) == {
        "history": 1900,
        "trends": 500,
        "scans": 40,
        "backups": 307,
        "other": 16,
    }


def test_measure_never_follows_symlinks(tmp_path):
    data, outside = tmp_path / "data", tmp_path / "outside"
    write(data / "history.json", 10)
    write(outside / "big.bin", 5000)
    write(outside / "folder" / "more.bin", 7000)
    os.symlink(outside / "big.bin", data / "metrics.json")
    os.symlink(outside / "folder", data / "coordinator_backups")
    os.symlink(outside, data / "link")
    sizes = disk_usage.measure(str(data))
    assert sizes == {"history": 10, "trends": 0, "scans": 0, "backups": 0, "other": 0}


def test_measure_of_a_linked_or_missing_folder_is_empty(tmp_path):
    write(tmp_path / "real" / "history.json", 10)
    os.symlink(tmp_path / "real", tmp_path / "data")
    assert sum(disk_usage.measure(str(tmp_path / "data")).values()) == 0
    assert sum(disk_usage.measure(str(tmp_path / "missing")).values()) == 0


def test_measure_stops_at_the_depth_limit(tmp_path):
    deep = tmp_path
    for n in range(disk_usage.MAX_DEPTH + 2):
        deep = deep / f"d{n}"
    write(deep / "far.bin", 99)
    write(tmp_path / "d0" / "near.bin", 1)
    assert disk_usage.measure(str(tmp_path))["other"] == 1


# ------------------------------------------------------------------ growth


def sizes(history=0, trends=0, scans=0, backups=0, other=0):
    return {"history": history, "trends": trends, "scans": scans, "backups": backups, "other": other}


def test_one_point_a_day_and_at_most_90():
    points: list = []
    assert disk_usage.add_point(points, sizes(history=1), START)
    assert not disk_usage.add_point(points, sizes(history=2), START + 3600)
    assert points[0][1]["history"] == 1
    for n in range(1, 120):
        assert disk_usage.add_point(points, sizes(history=n), START + n * DAY)
    assert len(points) == disk_usage.KEEP_DAYS
    assert points[-1][1]["history"] == 119
    assert points[0][1]["history"] == 30


def test_growth_needs_three_days_then_scales_to_30():
    points: list = []
    disk_usage.add_point(points, sizes(history=1000), START)
    assert disk_usage.growth(points, "history") is None
    disk_usage.add_point(points, sizes(history=1100), START + DAY)
    disk_usage.add_point(points, sizes(history=1200), START + 2 * DAY)
    assert disk_usage.growth(points, "history") is None
    disk_usage.add_point(points, sizes(history=1300), START + 3 * DAY)
    assert disk_usage.growth(points, "history") == pytest.approx(3000)
    # Oldest and newest only: a dip in between changes nothing.
    disk_usage.add_point(points, sizes(history=1), START + 4 * DAY)
    disk_usage.add_point(points, sizes(history=1600), START + 6 * DAY)
    assert disk_usage.growth(points, "history") == pytest.approx(3000)
    assert disk_usage.growth(points, "scans") == 0


def test_total_growth_and_restart_after_a_trim():
    points: list = []
    for n in range(5):
        disk_usage.add_point(points, sizes(history=1000 + 100 * n, trends=50 * n), START + n * DAY)
    assert disk_usage.total_growth(points) == pytest.approx(4500)
    disk_usage.restart(points, "history")
    assert disk_usage.growth(points, "history") is None
    assert disk_usage.growth(points, "trends") == pytest.approx(1500)
    # The total waits for whole points again rather than showing the trim as shrinking.
    assert disk_usage.total_growth(points) is None
    for n in range(5, 9):
        disk_usage.add_point(points, sizes(history=200 + 10 * (n - 5), trends=50 * n), START + n * DAY)
    assert disk_usage.growth(points, "history") == pytest.approx(300)
    assert disk_usage.total_growth(points) == pytest.approx(300 + 1500)


def test_clean_points_drops_what_is_malformed():
    raw = [
        [START + DAY, {"history": 5, "bogus": 9, "scans": -1, "trends": True, "other": "7"}],
        [START, {"history": 1}],
        "junk",
        [True, {"history": 1}],
        [START, []],
        [0, {"history": 1}],
        [START],
    ]
    assert disk_usage.clean_points(raw) == [[START, {"history": 1}], [START + DAY, {"history": 5}]]
    assert disk_usage.clean_points({"not": "a list"}) == []
    assert disk_usage.clean_points(None) == []


def test_size_log_persists_and_survives_a_bad_file(tmp_path):
    path = tmp_path / disk_usage.SIZES_FILE
    log = SizeLog(str(path))
    assert len(log.record(sizes(history=10), START)) == 1
    assert len(log.record(sizes(history=20), START + 60)) == 1
    assert len(log.record(sizes(history=30), START + DAY)) == 2
    again = SizeLog(str(path))
    points = again.record(sizes(history=40), START + 2 * DAY)
    assert [p[1]["history"] for p in points] == [10, 30, 40]
    again.restart("history")
    assert all("history" not in p[1] for p in SizeLog(str(path)).record(sizes(), START + 2 * DAY))

    path.write_text("{not json", encoding="utf-8")
    assert len(SizeLog(str(path)).record(sizes(history=1), START)) == 1
    path.write_text('["a list"]', encoding="utf-8")
    assert len(SizeLog(str(path)).record(sizes(history=1), START)) == 1


def test_no_size_file_yet_is_an_empty_log(tmp_path):
    """An install from before this feature has no storage_sizes.json: it just starts one."""
    log = SizeLog(str(tmp_path / disk_usage.SIZES_FILE))
    points = log.record(sizes(history=1), START)
    assert len(points) == 1
    assert disk_usage.report(sizes(history=1), points)["groups"][0]["growth"] is None


def test_report_rows_total_and_trim_flags():
    points: list = []
    for n in range(4):
        disk_usage.add_point(points, sizes(history=100 * n, other=5), START + n * DAY)
    out = disk_usage.report(sizes(history=300, trends=20, other=5), points)
    assert out["total"] == 325
    assert [g["key"] for g in out["groups"]] == list(GROUPS)
    assert {g["key"]: g["trim"] for g in out["groups"]} == {
        "history": True,
        "trends": True,
        "scans": True,
        "backups": True,
        "other": False,
    }
    assert out["groups"][0]["growth"] == pytest.approx(3000)
    assert out["ages"] == list(AGES)
    json.dumps(out)


# ------------------------------------------------------------------ trims


@pytest.mark.parametrize(
    ("group", "days", "ok"),
    [
        ("scans", 30, True),
        ("history", 7, True),
        ("trends", 365, True),
        ("backups", 90, True),
        ("other", 30, False),
        ("options", 30, False),
        ("../history", 30, False),
        ("scans", 31, False),
        ("scans", 0, False),
        ("scans", -30, False),
        ("scans", "30", False),
        ("scans", 30.0, False),
        ("scans", True, False),
        ("scans", None, False),
        (None, 30, False),
        (["scans"], 30, False),
    ],
)
def test_valid_trim_is_strict(group, days, ok):
    assert disk_usage.valid_trim(group, days) is ok


def events():
    return [
        {"time": iso(START - 400 * DAY), "ieee": IEEE, "name": "Sim Plug Hall", "kind": "offline"},
        {"time": iso(START - 100 * DAY), "ieee": IEEE, "name": "Sim Plug Hall", "kind": "online"},
        {"time": iso(START - 31 * DAY), "ieee": IEEE, "name": "Sim Plug Hall", "kind": "offline"},
        {"time": iso(START - 2 * DAY), "ieee": IEEE, "name": "Sim Plug Hall", "kind": "online"},
        {"time": "not a time", "kind": "odd"},
        {"kind": "no time"},
        "junk",
    ]


def test_plan_dated_counts_per_age_and_deletes_nothing():
    items = events()
    plan = disk_usage.plan_dated(items, "time", START)
    assert {days: plan[days]["count"] for days in AGES} == {7: 3, 30: 3, 90: 2, 180: 1, 365: 1}
    assert plan[365]["bytes"] == len(json.dumps(items[0], separators=(",", ":"))) + 1
    assert plan[7]["bytes"] > plan[90]["bytes"] > plan[365]["bytes"] > 0
    assert items == events()


def test_trim_dated_matches_its_plan_and_keeps_undated_items():
    items = events()
    plan = disk_usage.plan_dated(items, "time", START)
    done = disk_usage.trim_dated(items, "time", START - 90 * DAY)
    assert done == plan[90]
    assert [e["time"] for e in items if isinstance(e, dict) and "time" in e] == [
        iso(START - 31 * DAY),
        iso(START - 2 * DAY),
        "not a time",
    ]
    assert {"kind": "no time"} in items
    assert "junk" in items
    assert disk_usage.trim_dated(items, "time", START - 90 * DAY) == {"count": 0, "bytes": 0}


def test_an_item_exactly_at_the_age_is_kept():
    items = [{"at": iso(START - 30 * DAY)}]
    assert disk_usage.plan_dated(items, "at", START)[30]["count"] == 0
    assert disk_usage.trim_dated(items, "at", START - 30 * DAY)["count"] == 0
    assert len(items) == 1


def series():
    return {
        IEEE: {
            "lqi": [[START - 10 * DAY, 100.0, 2], [START - DAY, 90.0, 1]],
            "lqid": [[START - 80 * DAY, 40, 100.0, 2, 60], [START - DAY, 40, 90.0, 1, 50]],
            "bat": [[START - 380 * DAY, 100.0], [START - 200 * DAY, 90.0], [START - DAY, 80.0]],
            "gaps": {"0": [[START - 500 * DAY, 3]]},
            "lqi_run": {"since": START - 500 * DAY, "value": 80, "count": 3},
            "rhythm_since": START - 500 * DAY,
            "ping": "not a list",
        },
        "0xf00dcafe00000002": {"rssi_h": [[START - 8 * DAY, -60.0, 1], "junk", [True, 1], []]},
        "0xf00dcafe00000003": "junk",
    }


def test_plan_series_counts_readings_only():
    data = series()
    plan = disk_usage.plan_series(data, START)
    assert {days: plan[days]["count"] for days in AGES} == {7: 5, 30: 3, 90: 2, 180: 2, 365: 1}
    assert plan[365]["bytes"] == len("[%s,100.0]," % json.dumps(START - 380 * DAY))
    assert data == series()
    assert disk_usage.plan_series(None, START)[7] == {"count": 0, "bytes": 0}


def test_trim_series_covers_what_changed_per_hour():
    old, new = [START - 8 * DAY, 3, 1, {"temperature": 2}], [START - DAY, 2, 2, {}]
    data = {IEEE: {"chg": [old, new]}}
    assert disk_usage.plan_series(data, START)[7]["count"] == 1
    assert disk_usage.trim_series(data, START - 7 * DAY)["count"] == 1
    assert data == {IEEE: {"chg": [new]}}


def test_trim_series_matches_its_plan_and_leaves_the_rhythm_alone():
    data = series()
    plan = disk_usage.plan_series(data, START)
    assert disk_usage.trim_series(data, START - 30 * DAY) == plan[30]
    device = data[IEEE]
    assert device["lqi"] == [[START - 10 * DAY, 100.0, 2], [START - DAY, 90.0, 1]]
    assert device["lqid"] == [[START - DAY, 40, 90.0, 1, 50]]
    assert device["bat"] == [[START - DAY, 80.0]]
    assert device["gaps"] == series()[IEEE]["gaps"]
    assert device["lqi_run"] == series()[IEEE]["lqi_run"]
    assert device["rhythm_since"] == START - 500 * DAY
    assert device["ping"] == "not a list"
    # Malformed points are not readings with a time: they stay.
    assert data["0xf00dcafe00000002"]["rssi_h"] == [[START - 8 * DAY, -60.0, 1], "junk", [True, 1], []]
    assert disk_usage.trim_series(data, START - 30 * DAY) == {"count": 0, "bytes": 0}


# ------------------------------------------------------------------ coordinator backup copies


def copy(history: BackupHistory, bt: str, n: int, now: float) -> None:
    backup = {
        "channel": 11,
        "pan_id": f"{n:04x}",
        "extended_pan_id": "dddddddddddddddd",
        "network_key": {"key": "0123456789abcdef0123456789abcdef"},
        "devices": [{"ieee_address": "f00dcafe00000001"}],
    }
    assert history.consider(bt, json.dumps(backup).encode(), backup, iso(now), now)


def test_backup_trim_keeps_the_newest_copy_of_each_network(tmp_path):
    folder = tmp_path / "coordinator_backups"
    history = BackupHistory(str(folder))
    for n, age in enumerate((200, 100, 40)):
        copy(history, "zigbee2mqtt", n, START - age * DAY)
    copy(history, "zigbee2mqtt_garage", 9, START - 300 * DAY)
    files = lambda: sorted(p.name for p in folder.iterdir() if p.name != "index.json")  # noqa: E731
    assert len(files()) == 4

    plan = history.trim(START - 30 * DAY, apply=False)
    assert plan["count"] == 2
    assert plan["bytes"] > 0
    assert len(files()) == 4

    assert history.trim(START - 30 * DAY) == plan
    assert len(files()) == 2
    assert [r["id"] for r in history.rows("zigbee2mqtt")] == [
        datetime.fromtimestamp(START - 40 * DAY, tz=timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    ]
    # The only copy of the second network is far older than the age and still stays.
    assert len(history.rows("zigbee2mqtt_garage")) == 1
    # A fresh instance reads the same index back.
    assert len(BackupHistory(str(folder)).rows("zigbee2mqtt")) == 1
    assert history.trim(START - 30 * DAY) == {"count": 0, "bytes": 0}


def test_backup_trim_with_no_copies(tmp_path):
    assert BackupHistory(str(tmp_path / "none")).trim(START) == {"count": 0, "bytes": 0}
