"""More Wi-Fi detail: free memory, loop time and restart reasons (invented data)."""

from __future__ import annotations

import json
import threading
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import ha_devices as hd
import health
import pytest
import wifi
import wifi_detail as wd
from conftest import START

FIXTURES = Path(__file__).parent / "fixtures" / "ha_devices"
RELAY = "0xff57020000000031"
TODAY = date(2026, 6, 1)


def iso(seconds_ago: float) -> str:
    return datetime.fromtimestamp(START - seconds_ago, tz=timezone.utc).isoformat(timespec="seconds")


# ---------------------------------------------------------------- which entity is which
def entity(entity_id, name=None, key=None):
    return {"entity_id": entity_id, "original_name": name, "translation_key": key}


@pytest.mark.parametrize(
    ("ent", "attrs", "kind"),
    [
        # ESPHome debug component, default names from its documentation.
        (entity("sensor.sim_esp_greenhouse_heap_free", "Heap Free"), {"unit_of_measurement": "B"}, wd.MEMORY),
        (entity("sensor.sim_esp_greenhouse_loop_time", "Loop Time"), {"unit_of_measurement": "ms"}, wd.LOOP),
        (entity("sensor.sim_esp_greenhouse_reset_reason", "Reset Reason"), {}, wd.REASON),
        # WLED: translation key and data_size class.
        (
            entity("sensor.sim_desk_lamp_free_memory", "Free memory", "free_heap"),
            {"device_class": "data_size", "unit_of_measurement": "B"},
            wd.MEMORY,
        ),
        # A renamed entity id still matches by the integration's key.
        (entity("sensor.sim_lamp_x", None, "free_heap"), {"unit_of_measurement": "kB"}, wd.MEMORY),
        (entity("sensor.sim_plug_ram_free", "RAM free"), {"unit_of_measurement": "kB"}, wd.MEMORY),
        (entity("sensor.sim_plug_restart_reason", "Restart reason"), {}, wd.REASON),
        # Not ours: other data sizes, other durations, numbers named like a reason, other domains.
        (entity("sensor.sim_nas_free_space"), {"device_class": "data_size", "unit_of_measurement": "GB"}, None),
        (entity("sensor.sim_esp_heap_max_block", "Heap Max Block"), {"unit_of_measurement": "B"}, None),
        (entity("sensor.sim_esp_free_heap", "Free heap"), {"unit_of_measurement": "%"}, None),
        (entity("sensor.sim_esp_loop_time", "Loop Time"), {"unit_of_measurement": "s"}, None),
        (entity("sensor.sim_esp_uptime", "Uptime"), {"device_class": "duration", "unit_of_measurement": "s"}, None),
        (entity("sensor.sim_esp_reset_reason", "Reset Reason"), {"unit_of_measurement": "B"}, None),
        (entity("button.sim_esp_reset_reason", "Reset Reason"), {}, None),
    ],
)
def test_kind_of(ent, attrs, kind):
    assert wd.kind_of(ent, attrs) == kind


def test_value_of():
    assert wd.value_of(wd.MEMORY, "38912", {"unit_of_measurement": "B"}) == 38912
    assert wd.value_of(wd.MEMORY, "38.5", {"unit_of_measurement": "kB"}) == 38500
    assert wd.value_of(wd.MEMORY, "2", {"unit_of_measurement": "KiB"}) == 2048
    assert wd.value_of(wd.LOOP, "14.26", {"unit_of_measurement": "ms"}) == 14.3
    assert wd.value_of(wd.REASON, "  Power On\nReset ", {}) == "Power On Reset"
    assert len(wd.value_of(wd.REASON, "x" * 500, {})) == wd.MAX_REASON_LENGTH
    for dead in ("unavailable", "unknown", "", None):
        assert wd.value_of(wd.MEMORY, dead, {"unit_of_measurement": "B"}) is None
        assert wd.value_of(wd.REASON, dead, {}) is None
    assert wd.value_of(wd.MEMORY, "nan", {}) is None and wd.value_of(wd.LOOP, "-1", {}) is None


# ---------------------------------------------------------------- free memory
def series(start: date, lows: list[float]) -> list[list]:
    return [[(start + timedelta(days=i)).isoformat(), low] for i, low in enumerate(lows)]


def test_add_daily_min_keeps_the_days_low():
    out = wd.add_daily_min(None, TODAY, 40000)
    out = wd.add_daily_min(out, TODAY, 38000)
    out = wd.add_daily_min(out, TODAY, 39000)
    assert out == [["2026-06-01", 38000]]
    out = wd.add_daily_min(out, TODAY + timedelta(days=1), 41000)
    assert out == [["2026-06-01", 38000], ["2026-06-02", 41000]]


def test_add_daily_min_is_bounded_to_30_days_and_drops_rubbish():
    old = series(TODAY - timedelta(days=60), [50000] * 60)
    old += [["not a day", 1], ["2026-05-31", "x"], "junk", ["2026-07-01", 5]]
    out = wd.add_daily_min(old, TODAY, 30000)
    assert len(out) == wd.MEMORY_DAYS
    assert out[0][0] == (TODAY - timedelta(days=29)).isoformat() and out[-1] == ["2026-06-01", 30000]


def test_memory_falling_when_week_low_is_a_quarter_down():
    days = series(TODAY - timedelta(days=13), [40000] * 7 + [38000, 36000, 34000, 32000, 31000, 30500, 30000])
    assert wd.memory_falling(days, TODAY) == {"now": 30000, "before": 40000, "percent": 25}


def test_memory_not_falling_under_a_quarter_or_rising():
    assert wd.memory_falling(series(TODAY - timedelta(days=13), [40000] * 7 + [30001] * 7), TODAY) is None
    assert wd.memory_falling(series(TODAY - timedelta(days=13), [30000] * 7 + [40000] * 7), TODAY) is None


def test_memory_falling_needs_readings_in_both_weeks():
    assert wd.memory_falling(series(TODAY - timedelta(days=6), [10000] * 7), TODAY) is None
    two_old = series(TODAY - timedelta(days=8), [40000, 40000, 10000, 10000, 10000, 10000, 10000, 10000, 10000])
    assert wd.memory_falling(two_old, TODAY) is None
    assert wd.memory_falling(None, TODAY) is None and wd.memory_falling("junk", TODAY) is None


# ---------------------------------------------------------------- restart reasons
@pytest.mark.parametrize(
    ("raw", "bucket"),
    [
        # ESP8266, ESP.getResetReason()
        ("Power On", wd.POWER_ON),
        ("External System", wd.POWER_ON),
        ("Hardware Watchdog", wd.WATCHDOG),
        ("Software Watchdog", wd.WATCHDOG),
        ("Exception", wd.CRASH),
        ("Software/System restart", wd.SOFTWARE),
        ("Deep-Sleep Wake", wd.DEEP_SLEEP),
        # ESP32, esp_reset_reason() as ESPHome words it
        ("Reset due to power-on event", wd.POWER_ON),
        ("Reset by external pin", wd.POWER_ON),
        ("Software reset via esp_restart", wd.SOFTWARE),
        ("Software reset due to exception/panic", wd.CRASH),
        ("Reset due to interrupt watchdog", wd.WATCHDOG),
        ("Reset due to task watchdog", wd.WATCHDOG),
        ("Reset due to other watchdogs", wd.WATCHDOG),
        ("Reset after exiting deep sleep mode", wd.DEEP_SLEEP),
        ("Brownout reset (software or hardware)", wd.BROWNOUT),
        ("Reset over SDIO", wd.OTHER),
        # ESP32, the older ROM wording
        ("Power On Reset", wd.POWER_ON),
        ("Software Reset Digital Core", wd.SOFTWARE),
        ("Software Reset CPU", wd.SOFTWARE),
        ("Watch Dog Reset Digital Core", wd.WATCHDOG),
        ("Timer Group 0 Watch Dog Reset Digital Core", wd.WATCHDOG),
        ("RTC Watch Dog Reset CPU", wd.WATCHDOG),
        ("Deep Sleep Reset Digital Core", wd.DEEP_SLEEP),
        ("Reset when the VDD voltage is not stable", wd.BROWNOUT),
        ("Intrusion Reset CPU", wd.CRASH),
        # Tasmota and enum-style spellings
        ("Fatal exception:29 flag:2 (EXCEPTION) epc1:0x4000df64", wd.CRASH),
        ("Blocked Loop", wd.WATCHDOG),
        ("Vbat power on reset", wd.POWER_ON),
        ("ESP_RST_BROWNOUT", wd.BROWNOUT),
        ("ESP_RST_TASK_WDT", wd.WATCHDOG),
        ("POWERON_RESET", wd.POWER_ON),
        ("Something new", wd.OTHER),
    ],
)
def test_reason_bucket(raw, bucket):
    assert wd.reason_bucket(raw) == bucket


def test_reason_bucket_nothing_said():
    for raw in ("", "unknown", "Unknown", "unavailable", None, 5):
        assert wd.reason_bucket(raw) is None


def test_reason_counts_last_30_days_in_fixed_order():
    reasons = [
        [iso(86400 * 40), "Hardware Watchdog"],
        [iso(86400 * 20), "Reset due to task watchdog"],
        [iso(86400 * 9), "Software/System restart"],
        [iso(86400 * 3), "Power On"],
        [iso(86400 * 2), "Hardware Watchdog"],
        [iso(3600), "Power On"],
        ["not a time", "Power On"],
        "junk",
    ]
    assert wd.reason_counts(reasons, START) == {"power_on": 2, "software": 1, "watchdog": 2}
    assert list(wd.reason_counts(reasons, START)) == ["power_on", "software", "watchdog"]
    assert wd.reason_counts(None, START) == {}


def test_restart_hint_three_faults_of_a_kind_in_7_days():
    wdt = [[iso(86400 * d), "Hardware Watchdog"] for d in (1, 2, 3, 4)]
    assert wd.restart_hint(wdt, START) == {"kind": "watchdog", "n": 4}
    assert wd.restart_hint(wdt[:2], START) is None
    assert wd.restart_hint([[iso(86400 * d), "Hardware Watchdog"] for d in (8, 9, 10)], START) is None
    # Power on and software restarts are never a fault, however many.
    assert wd.restart_hint([[iso(3600 * h), "Power On"] for h in range(1, 9)], START) is None
    brown = [[iso(3600 * h), "Brownout reset (software or hardware)"] for h in (1, 2, 3)]
    assert wd.restart_hint(brown + wdt[:3], START) == {"kind": "brownout", "n": 3}
    assert wd.restart_hint(brown + wdt, START) == {"kind": "watchdog", "n": 4}
    assert wd.hint_sentence({"kind": "brownout", "n": 3}) == (
        "3 brownout restarts in the last 7 days: usually a weak or overloaded power supply."
    )


# ---------------------------------------------------------------- read from Home Assistant
@pytest.fixture
def ha():
    return {
        name: json.loads((FIXTURES / f"{name}.json").read_text())
        for name in ("entries", "registry", "entities", "states")
    }


@pytest.fixture
def make_source(make_tracker):
    def factory():
        tracker = make_tracker(["wifi"], {"wifi_integrations": ["esphome", "shelly"]})
        return wifi.WifiSource(tracker, lambda: None, threading.Event()), tracker

    return factory


def add(ha, entity_id, name, state, unit=None, device_class=None):
    attrs = {"device_class": device_class or "", "unit_of_measurement": unit or ""}
    ha["states"].append(
        {
            "entity_id": entity_id,
            "state": state,
            "last_reported": "2026-12-03T10:00:00+00:00",
            "last_updated": "2026-12-03T10:00:00+00:00",
            "attributes": attrs,
        }
    )
    ha["entities"].append({"entity_id": entity_id, "device_id": "d1", "disabled_by": None, "original_name": name})


def set_state(ha, entity_id, value):
    next(s for s in ha["states"] if s["entity_id"] == entity_id)["state"] = value


def debug_entities(ha):
    add(ha, "sensor.sim_garage_relay_heap_free", "Heap Free", "38912", "B")
    add(ha, "sensor.sim_garage_relay_loop_time", "Loop Time", "14", "ms")
    add(ha, "sensor.sim_garage_relay_reset_reason", "Reset Reason", "Power On")


def poll(source, ha):
    picked, paused = source.select(ha["entries"], ha["registry"], ha["entities"])
    every = picked + [a for d in picked for a in d.get("_also", [])]
    source.apply(picked, hd.readings(every, ha["entities"], ha["states"]), paused)


def test_readings_carry_detail_only_for_entities_the_device_has(ha):
    debug_entities(ha)
    devices = [{"id": "d1"}, {"id": "d2"}]
    out = hd.readings(devices, ha["entities"], ha["states"])
    assert out["d1"]["detail"] == {"free_memory": 38912, "loop_ms": 14.0, "reset_reason": "Power On"}
    assert out["d2"]["detail"] == {}
    set_state(ha, "sensor.sim_garage_relay_heap_free", "unavailable")
    assert hd.readings(devices, ha["entities"], ha["states"])["d1"]["detail"]["free_memory"] is None


def test_detail_is_stored_and_shown_and_forgotten(make_source, ha):
    source, tracker = make_source()
    poll(source, ha)
    record = tracker.data["devices"][RELAY]
    assert not {"free_memory", "loop_ms", "reset_reason", "memory_days"} & set(record)
    device = next(d for d in json.loads(tracker.snapshot_json())["devices"] if d["ieee"] == RELAY)
    assert not {"free_memory", "loop_ms", "reset_reason", "memory_falling", "restart_reasons"} & set(device)

    debug_entities(ha)
    poll(source, ha)
    assert record["free_memory"] == 38912 and record["loop_ms"] == 14.0 and record["reset_reason"] == "Power On"
    assert len(record["memory_days"]) == 1 and record["memory_days"][0][1] == 38912
    device = next(d for d in json.loads(tracker.snapshot_json())["devices"] if d["ieee"] == RELAY)
    assert device["free_memory"] == 38912 and device["reset_reason_kind"] == "power_on"
    assert "memory_days" not in device and "reboot_reasons" not in device and "memory_falling" not in device

    # Unavailable keeps the last value; the entity going away forgets it.
    set_state(ha, "sensor.sim_garage_relay_heap_free", "unavailable")
    poll(source, ha)
    assert record["free_memory"] == 38912
    ha["entities"] = [e for e in ha["entities"] if e["entity_id"] != "sensor.sim_garage_relay_heap_free"]
    poll(source, ha)
    assert "free_memory" not in record and "memory_days" not in record and record["loop_ms"] == 14.0


def test_falling_memory_shows_in_the_snapshot(make_source, ha):
    source, tracker = make_source()
    debug_entities(ha)
    poll(source, ha)
    record = tracker.data["devices"][RELAY]
    today = tracker._today()
    record["memory_days"] = series(today - timedelta(days=13), [60000] * 7 + [38912] * 7)
    device = next(d for d in json.loads(tracker.snapshot_json())["devices"] if d["ieee"] == RELAY)
    assert device["memory_falling"] is True


def restart(ha, at):
    set_state(ha, "sensor.sim_garage_relay_uptime", at)
    for s in ha["states"]:
        if s["entity_id"] == "sensor.sim_garage_relay_uptime":
            s["last_reported"] = s["last_updated"] = at


def test_restart_keeps_the_reason_seen_after_it(make_source, ha):
    source, tracker = make_source()
    debug_entities(ha)
    poll(source, ha)
    record = tracker.data["devices"][RELAY]
    assert "reboot_reasons" not in record
    set_state(ha, "sensor.sim_garage_relay_reset_reason", "Hardware Watchdog")
    restart(ha, "2026-12-03T10:20:00+00:00")
    poll(source, ha)
    assert record["reboot_reasons"] == [["2026-12-03T10:20:00+00:00", "Hardware Watchdog"]]
    poll(source, ha)
    assert len(record["reboot_reasons"]) == 1


def test_reason_that_comes_back_a_read_later_still_counts(make_source, ha):
    source, tracker = make_source()
    debug_entities(ha)
    poll(source, ha)
    record = tracker.data["devices"][RELAY]
    set_state(ha, "sensor.sim_garage_relay_reset_reason", "unavailable")
    restart(ha, "2026-12-03T10:20:00+00:00")
    poll(source, ha)
    assert record["reboots"] == ["2026-12-03T10:20:00+00:00"] and "reboot_reasons" not in record
    set_state(ha, "sensor.sim_garage_relay_reset_reason", "Brownout reset (software or hardware)")
    poll(source, ha)
    assert record["reboot_reasons"] == [["2026-12-03T10:20:00+00:00", "Brownout reset (software or hardware)"]]


def test_restart_without_a_reason_entity_records_no_reason(make_source, ha):
    source, tracker = make_source()
    poll(source, ha)
    restart(ha, "2026-12-03T10:20:00+00:00")
    poll(source, ha)
    record = tracker.data["devices"][RELAY]
    assert record["reboots"] == ["2026-12-03T10:20:00+00:00"] and "reboot_reasons" not in record


def test_snapshot_counts_reasons_and_hints(make_source, ha):
    source, tracker = make_source()
    poll(source, ha)
    for days, reason in (
        (1, "Hardware Watchdog"),
        (2, "Software Watchdog"),
        (3, "Hardware Watchdog"),
        (20, "Power On"),
    ):
        tracker.record_reboot_reason(RELAY, iso(86400 * days), reason)
    device = next(d for d in json.loads(tracker.snapshot_json())["devices"] if d["ieee"] == RELAY)
    assert device["restart_reasons"] == {"power_on": 1, "watchdog": 3}
    assert device["restart_hint"] == {"kind": "watchdog", "n": 3}


def test_reasons_are_bounded(make_source, ha):
    source, tracker = make_source()
    poll(source, ha)
    for n in range(80):
        tracker.record_reboot_reason(RELAY, iso(3600 * (80 - n)), "Power On")
    assert len(tracker.data["devices"][RELAY]["reboot_reasons"]) == 50


# ---------------------------------------------------------------- health
def health_record(**overrides) -> dict:
    base = {
        "ieee": RELAY,
        "instance": "wifi",
        "type": "EndDevice",
        "status": "active",
        "availability": "online",
        "availability_since": iso(86400),
        "last_seen": iso(60),
        "interview_state": "SUCCESSFUL",
        "readings": {},
        "battery": None,
        "update": None,
        "lost_bindings": [],
        "muted": {},
    }
    base.update(overrides)
    return base


def test_reboots_issue_names_the_fault_kind():
    times = [iso(3600 * 5), iso(3600 * 3), iso(600)]
    rec = health_record(reboots=times, reboot_reasons=[[at, "Brownout reset (software or hardware)"] for at in times])
    found = [i for i in health.device_issues(rec, {}, {}, START, []) if i["kind"] == "reboots"]
    assert len(found) == 1
    assert found[0]["msg"] == "reboots_brownout" and found[0]["params"] == {"n": 3, "kind_n": 3}
    assert found[0]["detail"] == (
        "Restarted 3 times in the last 24 hours. "
        "3 brownout restarts in the last 7 days: usually a weak or overloaded power supply."
    )


def test_reboots_issue_unchanged_without_a_fault_kind():
    times = [iso(3600 * 5), iso(3600 * 3), iso(600)]
    for reasons in (None, [[at, "Power On"] for at in times]):
        rec = health_record(reboots=times, reboot_reasons=reasons)
        found = [i for i in health.device_issues(rec, {}, {}, START, []) if i["kind"] == "reboots"]
        assert found[0]["msg"] == "reboots" and found[0]["params"] == {"n": 3}


def test_issue_and_hint_texts_exist_in_english():
    en = json.loads((Path(health.__file__).parent / "www" / "i18n" / "en.json").read_text())
    for kind in wd.FAULTS:
        assert f"issue.reboots_{kind}.detail" in en and f"restart.hint.{kind}" in en
    for bucket in wd.BUCKETS:
        assert f"restart.reason.{bucket}" in en
