"""After a replacement: which readings the new device has sent, and an alert when it sends nothing."""

from __future__ import annotations

from conftest import SENSOR, send, z2m_device

EXPOSES = [
    {"type": "binary", "property": "occupancy", "access": 1},
    {"type": "numeric", "property": "illuminance", "access": 1},
    {"type": "numeric", "property": "battery", "access": 1},
    {"type": "numeric", "property": "occupancy_timeout", "access": 7, "category": "config"},
    {"type": "numeric", "property": "linkquality", "access": 1},
]


def setup(tracker, power="Battery"):
    entry = z2m_device(SENSOR, "Hall")
    entry["power_source"] = power
    entry["definition"] = {**entry["definition"], "exposes": EXPOSES}
    send(tracker, "bridge/devices", [entry])


def issues(tracker):
    return [i for i in tracker.evaluate_health()[0] if i["kind"] == "replacement_silent"]


def test_proof_ticks_readings_heard_since(tracker, clock):
    setup(tracker)
    send(tracker, "Hall", {"occupancy": False, "battery": 90})
    since = clock.now + 1
    clock.now += 5
    send(tracker, "Hall", {"occupancy": True, "illuminance": 143, "occupancy_timeout": 60, "linkquality": 120})

    proof = tracker.replacement_proof(SENSOR, since)

    assert [k["key"] for k in proof["keys"]] == ["battery", "illuminance", "occupancy"]
    heard = {k["key"]: k.get("value") for k in proof["keys"]}
    assert heard == {"battery": None, "illuminance": "143", "occupancy": "True"}
    assert proof["heard"] == 2 and proof["messages"] == 1


def test_unknown_device_has_no_proof(tracker):
    assert tracker.replacement_proof("0x0000000000000001", 0) is None


def test_silent_mains_replacement_alerts_after_ten_minutes(tracker, clock):
    setup(tracker, power="Mains (single phase)")
    send(tracker, "Hall", {"occupancy": False})
    clock.now += 60
    tracker.mark_replaced(SENSOR)
    clock.now += 300
    assert issues(tracker) == []
    clock.now += 400
    assert [i["msg"] for i in issues(tracker)] == ["replacement_silent"]
    send(tracker, "Hall", {"occupancy": True})
    assert issues(tracker) == []


def test_battery_replacement_gets_four_hours(tracker, clock):
    setup(tracker)
    tracker.mark_replaced(SENSOR)
    clock.now += 3600
    assert issues(tracker) == []
    clock.now += 4 * 3600
    assert len(issues(tracker)) == 1
    clock.now += 2 * 86400
    assert issues(tracker) == []


def test_unlinking_stops_the_watch(tracker, clock):
    other = "0x00158d0000700009"
    entry = z2m_device(SENSOR, "Hall")
    entry["power_source"] = "Mains (single phase)"
    send(tracker, "bridge/devices", [entry, z2m_device(other, "Old")])
    tracker.link_replacement(other, SENSOR, [])
    tracker.mark_replaced(SENSOR)
    clock.now += 700
    assert len(issues(tracker)) == 1

    tracker.unlink(other, SENSOR)

    assert issues(tracker) == []
