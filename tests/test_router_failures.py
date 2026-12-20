"""Failed deliveries by router: parsing invented Zigbee2MQTT log lines, attribution, counters, the tracker wiring."""

from __future__ import annotations

import json
from datetime import date

import router_failures as rf
from conftest import coordinator, send, z2m_device

COORD = "0xf00dcafe00000001"
PLUG_KITCHEN = "0xf00dcafe00000002"
PLUG_HALL = "0xf00dcafe00000003"
BULB = "0xf00dcafe00000004"
SENSOR = "0xf00dcafe00000005"
TODAY = date(2026, 6, 1)

NO_ACK = (
    "Publish 'set' 'state' to 'Sim Bulb Lounge' failed: 'Error: ZCL command 0xf00dcafe00000004/1 "
    'genOnOff.on({}, {"timeout":10000,"disableResponse":false}) failed '
    "(Data request failed with error: 'MAC no ack' (233))'"
)
NO_ROUTE = (
    "Publish 'set' 'state' to 'Sim Bulb Lounge' failed: 'Error: ZCL command 0xf00dcafe00000004/1 "
    "genOnOff.off({}, {}) failed (Data request failed with error: 'No network route' (205))'"
)
DELIVERY = "Publish 'set' 'brightness' to 'Sim Bulb Lounge' failed: 'Error: Delivery failed for '41234'.'"
PING = (
    "Failed to ping 'Sim Sensor Door' (attempt 1/1, ZCL command 0xf00dcafe00000005/1 "
    'genBasic.read(["zclVersion"], {}) failed (MAC_NO_ACK))'
)
TIMEOUT = (
    "Publish 'get' 'state' to 'Sim Bulb Lounge' failed: 'Error: ZCL command 0xf00dcafe00000004/1 "
    'genOnOff.read(["onOff"], {}) failed (Timeout - 41234 - 1 - 12 - 6 - 1 after 10000ms)\''
)


# ------------------------------------------------------------------ parse


def test_parse_recognises_each_kind_of_failed_delivery():
    assert rf.parse(NO_ACK) == {"kind": "no_ack", "ieee": BULB, "name": "Sim Bulb Lounge"}
    assert rf.parse(NO_ROUTE)["kind"] == "no_route"
    assert rf.parse(DELIVERY) == {"kind": "delivery", "ieee": None, "name": "Sim Bulb Lounge"}
    assert rf.parse(PING) == {"kind": "no_ack", "ieee": SENSOR, "name": "Sim Sensor Door"}
    assert rf.parse("zh: MAC channel access failure for 0xF00DCAFE00000004")["ieee"] == BULB


def test_parse_ignores_timeouts_and_everything_else():
    assert rf.parse(TIMEOUT) is None
    assert rf.parse("MQTT publish: topic 'zigbee2mqtt/Sim Bulb Lounge', payload '{}'") is None
    assert rf.parse("") is None
    assert rf.parse(None) is None
    assert rf.parse({"no": "text"}) is None


# ------------------------------------------------------------------ attribute


def test_attribute_blames_the_parent_or_the_device_itself():
    parents = {BULB: [PLUG_KITCHEN, 80], SENSOR: PLUG_HALL, PLUG_HALL: [PLUG_HALL, 1], PLUG_KITCHEN: []}
    assert rf.attribute(BULB, parents) == ("via", PLUG_KITCHEN)
    assert rf.attribute(SENSOR, parents) == ("via", PLUG_HALL)
    # No parent, an empty entry or itself as parent: the route isn't known.
    assert rf.attribute("0xf00dcafe000000ff", parents) == ("self", "0xf00dcafe000000ff")
    assert rf.attribute(PLUG_KITCHEN, parents) == ("self", PLUG_KITCHEN)
    assert rf.attribute(PLUG_HALL, parents) == ("self", PLUG_HALL)


# ------------------------------------------------------------------ record / clean


def test_record_counts_per_day_and_keeps_seven_days():
    store: dict = {}
    for offset in range(10):
        day = date(2026, 6, 1 + offset)
        assert rf.record(store, day, "via", PLUG_KITCHEN)
        assert rf.record(store, day, "via", PLUG_KITCHEN)
        assert rf.record(store, day, "self", BULB)
    assert sorted(store["days"]) == [f"2026-06-{d:02d}" for d in range(4, 11)]
    assert store["days"]["2026-06-10"] == {"via": {PLUG_KITCHEN: 2}, "self": {BULB: 1}}


def test_record_stops_at_the_daily_cap(monkeypatch):
    monkeypatch.setattr(rf, "MAX_KEYS", 2)
    store: dict = {}
    assert rf.record(store, TODAY, "via", PLUG_KITCHEN)
    assert rf.record(store, TODAY, "self", BULB)
    assert not rf.record(store, TODAY, "via", PLUG_HALL)
    # A router already counted today still counts.
    assert rf.record(store, TODAY, "via", PLUG_KITCHEN)
    assert store["days"][TODAY.isoformat()] == {"via": {PLUG_KITCHEN: 2}, "self": {BULB: 1}}


def test_saw_log_changes_once_a_day():
    store: dict = {}
    assert rf.saw_log(store, TODAY)
    assert not rf.saw_log(store, TODAY)
    assert rf.saw_log(store, date(2026, 6, 2))
    assert store["log_seen"] == "2026-06-02"


def test_clean_drops_what_record_would_not_write():
    raw = {
        "zigbee2mqtt": {
            "days": {
                "2026-06-01": {"via": {PLUG_KITCHEN: 3, "nonsense": 4, PLUG_HALL: -1, BULB: True}, "self": "x"},
                "yesterday": {"via": {PLUG_KITCHEN: 1}},
                "2026-05-31": [],
            },
            "log_seen": 5,
        },
        "other": "text",
    }
    assert rf.clean(raw) == {"zigbee2mqtt": {"days": {"2026-06-01": {"via": {PLUG_KITCHEN: 3}}}, "log_seen": None}}
    assert rf.clean(None) == {}
    assert rf.clean([1]) == {}


# ------------------------------------------------------------------ summary


def test_summary_ranks_routers_and_marks_worst_and_fine():
    store = {
        "days": {
            "2026-05-20": {"via": {PLUG_HALL: 500}},  # older than 7 days: not counted
            "2026-05-26": {"via": {PLUG_KITCHEN: 14}},
            "2026-06-01": {"via": {PLUG_KITCHEN: 200, BULB: 31, PLUG_HALL: 2}, "self": {SENSOR: 6}},
        },
        "log_seen": "2026-06-01",
    }
    parents = {BULB: [PLUG_KITCHEN, 90], SENSOR: [PLUG_KITCHEN, 40], "0xf00dcafe00000009": [PLUG_HALL, 70]}
    names = {PLUG_KITCHEN: "Sim Plug Kitchen", PLUG_HALL: "Sim Plug Hall", BULB: "Sim Bulb Lounge"}
    out = rf.summary(store, TODAY, parents, names, "info")
    assert out["days"] == 7
    assert out["total"] == 253
    assert [(r["name"], r["failed"], r["behind"], r["route_known"], r["level"]) for r in out["rows"]] == [
        ("Sim Plug Kitchen", 214, 2, True, "worst"),
        ("Sim Bulb Lounge", 31, 0, True, None),
        (SENSOR, 6, 0, False, None),
        ("Sim Plug Hall", 2, 1, True, "fine"),
    ]
    assert out["log_seen"] == "2026-06-01"
    assert out["log_full"] is True


def test_summary_without_data_and_with_a_reduced_log_level():
    out = rf.summary(None, TODAY, {}, {}, "error")
    assert out == {"days": 7, "total": 0, "rows": [], "log_seen": None, "log_level": "error", "log_full": False}
    assert rf.summary({}, TODAY, {}, {}, None)["log_full"] is True
    # A log that went quiet more than a week ago counts as not seen.
    assert rf.summary({"log_seen": "2026-05-25"}, TODAY, {}, {})["log_seen"] is None
    assert rf.summary({"log_seen": "2026-05-26"}, TODAY, {}, {})["log_seen"] == "2026-05-26"
    # A few failures are never "worst".
    few = rf.summary({"days": {"2026-06-01": {"via": {PLUG_HALL: 7}}}}, TODAY, {}, {})
    assert few["rows"][0]["level"] is None


# ------------------------------------------------------------------ tracker


def _network(tracker):
    send(
        tracker,
        "bridge/devices",
        [
            coordinator(COORD),
            z2m_device(PLUG_KITCHEN, "Sim Plug Kitchen", "Router"),
            z2m_device(PLUG_HALL, "Sim Plug Hall", "Router"),
            z2m_device(BULB, "Sim Bulb Lounge", "Router"),
            z2m_device(SENSOR, "Sim Sensor Door"),
        ],
    )


def _scan(tracker):
    def link(source, target):
        return {"source": {"ieeeAddr": source}, "target": {"ieeeAddr": target}, "lqi": 120, "relationship": 1}

    nodes = [{"ieeeAddr": i} for i in (COORD, PLUG_KITCHEN, PLUG_HALL, BULB, SENSOR)]
    links = [link(SENSOR, PLUG_KITCHEN), link(BULB, PLUG_KITCHEN), link(PLUG_KITCHEN, COORD)]
    send(
        tracker,
        "bridge/response/networkmap",
        {"status": "ok", "data": {"type": "raw", "value": {"nodes": nodes, "links": links}}},
    )


def _log(tracker, message, level="error"):
    send(tracker, "bridge/logging", {"level": level, "message": message, "namespace": "z2m"})


def test_tracker_counts_failures_against_the_router_in_the_latest_scan(tracker):
    _network(tracker)
    _scan(tracker)
    _log(tracker, NO_ACK)
    _log(tracker, DELIVERY)  # no address in the line: found by its name
    _log(tracker, PING, "warning")
    _log(tracker, TIMEOUT)
    _log(tracker, NO_ACK, "info")  # only errors and warnings count
    out = tracker.router_failures("zigbee2mqtt")
    assert [(r["name"], r["failed"], r["behind"], r["route_known"]) for r in out["rows"]] == [
        ("Sim Plug Kitchen", 3, 2, True)
    ]
    assert out["log_seen"] == "2026-06-01"
    assert json.loads(tracker.snapshot_json())["router_failures"]["zigbee2mqtt"]["total"] == 3


def test_tracker_files_a_failure_under_the_device_when_the_route_is_unknown(tracker):
    _network(tracker)
    _log(tracker, NO_ACK)
    row = tracker.router_failures("zigbee2mqtt")["rows"][0]
    assert (row["ieee"], row["failed"], row["route_known"]) == (BULB, 1, False)


def test_tracker_skips_offline_and_unknown_devices(tracker):
    _network(tracker)
    _scan(tracker)
    send(tracker, "Sim Bulb Lounge/availability", {"state": "offline"})
    _log(tracker, NO_ACK)
    _log(tracker, NO_ACK.replace(BULB, "0xf00dcafe000000ee").replace("Sim Bulb Lounge", "Sim Stranger"))
    _log(tracker, "not json at all")
    send(tracker, "bridge/logging", "plain text")
    out = tracker.router_failures("zigbee2mqtt")
    assert out["rows"] == []
    # The log itself was seen, so the sidebar can say "nothing failed" and mean it.
    assert out["log_seen"] == "2026-06-01"


def test_tracker_says_when_no_log_line_ever_arrived(tracker):
    _network(tracker)
    send(tracker, "bridge/info", {"version": "2.1.0", "log_level": "error"})
    out = tracker.router_failures("zigbee2mqtt")
    assert (out["log_seen"], out["log_level"], out["log_full"]) == (None, "error", False)


def test_counts_survive_a_restart_and_old_files_still_load(tracker, make_tracker, clock, data_dir):
    _network(tracker)
    _scan(tracker)
    _log(tracker, NO_ACK)
    tracker.save(force=True)
    again = make_tracker()
    again.load()
    assert again.router_failures("zigbee2mqtt")["total"] == 1
    clock.advance(days=8)
    assert again.router_failures("zigbee2mqtt")["total"] == 0

    # A file written before this feature has no "router_failures" key.
    path = data_dir / "history.json"
    stored = json.loads(path.read_text())
    assert stored.pop("router_failures")["zigbee2mqtt"]["days"]
    path.write_text(json.dumps(stored))
    old = make_tracker()
    old.load()
    assert old.data["devices"][BULB]["friendly_name"] == "Sim Bulb Lounge"
    assert old.router_failures("zigbee2mqtt")["rows"] == []
    assert json.loads(old.snapshot_json())["router_failures"]["zigbee2mqtt"]["total"] == 0
