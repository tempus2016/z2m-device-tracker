"""The Bluetooth source: devices with a Bluetooth connection, adverts, receivers and their checks (invented data)."""

from __future__ import annotations

import json
import threading
from pathlib import Path

import bluetooth as bt
import ha_devices as hd
import pytest
import sources
import yaml
from zha import sources as read_sources

ROOT = Path(__file__).resolve().parents[1]
NOW = 1_800_000_000.0

ENTRIES = [
    {"entry_id": "e_bthome", "domain": "bthome", "state": "loaded"},
    {"entry_id": "e_xiaomi", "domain": "xiaomi_ble", "state": "loaded"},
    {"entry_id": "e_esphome", "domain": "esphome", "state": "loaded"},
    {"entry_id": "e_bt", "domain": "bluetooth", "state": "loaded"},
    {"entry_id": "e_pble", "domain": "private_ble_device", "state": "loaded"},
    {"entry_id": "e_gone", "domain": "govee_ble", "state": "not_loaded"},
]


def dev(id_, entry, name, connections, **extra):
    return {"id": id_, "config_entries": [entry], "name": name, "connections": connections, **extra}


REGISTRY = [
    dev("d1", "e_bthome", "Sim Fridge Temp", [["bluetooth", "F0:0D:CA:FE:00:01"]], model="BTHome", sw_version="1.2"),
    dev("d2", "e_xiaomi", "Sim Shed Temp", [["bluetooth", "f0:0d:ca:fe:00:02"]], model="LYWSD03MMC"),
    # A Bluetooth proxy: a Wi-Fi MAC of its own, so it stays a Wi-Fi device.
    dev(
        "p1",
        "e_esphome",
        "Sim Kitchen Proxy",
        [["mac", "02:00:00:00:00:31"], ["bluetooth", "02:00:00:00:00:32"]],
    ),
    # Home Assistant's own adapter and a phone: never tracked.
    dev("a1", "e_bt", "Sim Adapter", [["bluetooth", "00:00:00:00:00:A1"]]),
    dev("ph", "e_pble", "Sim Phone", [["bluetooth", "F0:0D:CA:FE:00:99"]]),
    # An integration that failed to load: read as offline.
    dev("d3", "e_gone", "Sim Govee", [["bluetooth", "F0:0D:CA:FE:00:03"]]),
]
ENTITIES = [
    {"entity_id": "sensor.sim_fridge_battery", "device_id": "d1"},
    {"entity_id": "sensor.sim_fridge_temp", "device_id": "d1"},
    {"entity_id": "sensor.sim_shed_signal", "device_id": "d2"},
]
STATES = [
    {
        "entity_id": "sensor.sim_fridge_battery",
        "state": "71",
        "last_reported": "2027-01-15T08:00:00+00:00",
        "attributes": {"device_class": "battery", "unit_of_measurement": "%"},
    },
    {
        "entity_id": "sensor.sim_fridge_temp",
        "state": "4.2",
        "last_reported": "2027-01-15T08:00:00+00:00",
        "attributes": {"device_class": "temperature"},
    },
    {
        "entity_id": "sensor.sim_shed_signal",
        "state": "-93",
        "last_reported": "2027-01-15T08:01:00+00:00",
        "attributes": {"device_class": "signal_strength", "unit_of_measurement": "dBm"},
    },
]
KEY1, KEY2, KEY3 = "0xff42f00dcafe0001", "0xff42f00dcafe0002", "0xff42f00dcafe0003"


@pytest.fixture
def make_source(make_tracker):
    def factory():
        tracker = make_tracker(["bluetooth"])
        return bt.BluetoothSource(tracker, lambda: None, threading.Event()), tracker

    return factory


def poll(source):
    picked, paused = source.select(ENTRIES, REGISTRY, ENTITIES)
    source._owners = bt.proxy_owners(REGISTRY)
    source.apply(picked, hd.readings(picked, ENTITIES, STATES), paused)
    return picked


def test_switch_options_and_registry():
    assert read_sources({}) == {"z2m"}
    assert read_sources({"bluetooth": True}) == {"z2m", "bluetooth"}
    assert read_sources({"zigbee_stack": "zha", "bluetooth": True}) == {"z2m", "bluetooth"}
    config = yaml.safe_load((ROOT / "z2m_tracker/config.yaml").read_text(encoding="utf-8"))
    assert config["options"]["bluetooth"] is False and config["schema"]["bluetooth"] == "bool?"
    labels = yaml.safe_load((ROOT / "z2m_tracker/translations/en.yaml").read_text(encoding="utf-8"))
    assert labels["configuration"]["bluetooth"]["name"] == "Bluetooth (beta)"
    assert "| `bluetooth` | `false` |" in (ROOT / "z2m_tracker/DOCS.md").read_text(encoding="utf-8")
    main = (ROOT / "z2m_tracker/app/main.py").read_text(encoding="utf-8")
    options = (ROOT / "z2m_tracker/app/app_options.py").read_text(encoding="utf-8")
    assert '"bluetooth": False' in options and "bluetooth.BluetoothSource(tracker" in main
    assert sources.label("bluetooth") == "Bluetooth" and sources.protocol_of("bluetooth") == "bluetooth"
    unused = sources.REGISTRY["bluetooth"].unused_checks
    assert not unused & sources.BLUETOOTH_CHECKS and "weak_signal" not in unused and "reboots" in unused
    for key, source in sources.REGISTRY.items():
        if key != "bluetooth":
            assert sources.BLUETOOTH_CHECKS <= source.unused_checks, key


def test_picks_bluetooth_devices_only():
    source = bt.BluetoothSource(None, lambda: None, threading.Event())
    picked, paused = source.select(ENTRIES, REGISTRY, ENTITIES)
    assert [d["id"] for d in picked] == ["d1", "d2", "d3"]
    assert [d["_loaded"] for d in picked] == [True, True, False]
    assert paused == set()
    assert bt.bt_key(REGISTRY[0]) == KEY1 and bt.bt_key(REGISTRY[1]) == KEY2
    assert bt.address_of(REGISTRY[1]) == "F0:0D:CA:FE:00:02"


def test_feeds_tracker_with_adverts_and_sensor_fallback(make_source):
    source, tracker = make_source()
    source.supported.update(adverts=True, scanners=True, allocations=True)
    source._subs = {5: "adverts", 6: "scanners", 7: "allocations"}
    source.other(
        {
            "id": 6,
            "type": "event",
            "event": {"add": [{"source": "00:00:00:00:00:A1", "name": "hci0 (Sim)", "adapter": "hci0"}]},
        }
    )
    source.other(
        {
            "id": 6,
            "type": "event",
            "event": {"add": [{"source": "02:00:00:00:00:32", "name": "sim-proxy", "adapter": "sim-proxy"}]},
        }
    )
    source.other({"id": 7, "type": "event", "event": [{"source": "02:00:00:00:00:32", "slots": 3, "free": 0}]})
    source.other(
        {
            "id": 5,
            "type": "event",
            "event": {
                "add": [
                    {"address": "F0:0D:CA:FE:00:01", "rssi": -71, "source": "02:00:00:00:00:32", "time": NOW},
                    # A passing phone nobody tracks: dropped at the next read.
                    {"address": "AA:00:00:00:00:00", "rssi": -50, "source": "02:00:00:00:00:32", "time": NOW},
                ]
            },
        }
    )
    poll(source)
    assert set(source.adverts) == {"F0:0D:CA:FE:00:01"}
    fridge, shed, govee = (tracker.data["devices"][k] for k in (KEY1, KEY2, KEY3))
    assert fridge["friendly_name"] == "Sim Fridge Temp" and fridge["instance"] == "bluetooth"
    assert fridge["rssi"] == -71 and fridge["battery"] == 71 and fridge["power_source"] == "Battery"
    assert fridge["bluetooth"]["receiver"] == "02:00:00:00:00:32"
    assert fridge["bluetooth"]["receiver_name"] == "Sim Kitchen Proxy"
    # No advert for the shed: its own signal sensor gives the dBm.
    assert shed["rssi"] == -93 and "bluetooth" not in shed
    assert govee["availability"] == "offline"
    receivers = tracker.data["bt_receivers"]
    assert receivers["02:00:00:00:00:32"]["name"] == "Sim Kitchen Proxy"
    assert receivers["02:00:00:00:00:32"]["type"] == "proxy" and receivers["02:00:00:00:00:32"]["free"] == 0
    assert receivers["02:00:00:00:00:32"]["wifi_key"] == "0xff57020000000031"
    assert receivers["00:00:00:00:00:A1"]["type"] == "adapter" and receivers["00:00:00:00:00:A1"]["online"] is True
    state = json.loads(tracker.snapshot_json())
    rows = {r["source"]: r for r in state["bluetooth"]["receivers"]}
    assert rows["02:00:00:00:00:32"]["devices"] == 1 and rows["00:00:00:00:00:A1"]["devices"] == 0
    device = next(d for d in state["devices"] if d["ieee"] == KEY1)
    assert device["protocol"] == "bluetooth"
    assert device["heard_by"] == [
        {"source": "02:00:00:00:00:32", "share": 1.0, "samples": 1, "avg": -71, "name": "Sim Kitchen Proxy"}
    ]


def test_missing_subscriptions_degrade(make_source):
    source, tracker = make_source()

    class Refusing:
        def __init__(self):
            self.sent = []

        def send(self, text):
            self.sent.append(json.loads(text))

        def recv(self):
            last = self.sent[-1]
            return json.dumps(
                {"id": last["id"], "type": "result", "success": False, "error": {"message": "Unknown command."}}
            )

    source.subscribe(Refusing())
    assert source.supported == {"adverts": False, "scanners": False, "allocations": False}
    poll(source)
    # Signal from the sensor, no receivers known, slots unknown.
    assert tracker.data["devices"][KEY2]["rssi"] == -93
    state = json.loads(tracker.snapshot_json())
    assert state["bluetooth"] == {"receivers": [], "scanner_list": False, "slots": False}


def test_heard_by_keeps_a_week():
    heard = {}
    for day in range(10):
        heard = bt.add_heard(heard, NOW + day * 86400, "rx1" if day < 8 else "rx2", -80.0)
    assert len(heard) == bt.HEARD_DAYS
    summary = bt.heard_summary(heard)
    assert [(r["source"], r["samples"], r["avg"]) for r in summary] == [("rx1", 5, -80), ("rx2", 2, -80)]
    assert summary[0]["share"] == round(5 / 7, 3)


def test_receivers_go_offline_and_full():
    owners = {}
    first = bt.update_receivers(
        {}, {"rx1": {"source": "rx1", "name": "Sim Hall Proxy", "adapter": "sim"}}, {}, set(), owners, NOW
    )
    assert first["rx1"]["online"] is True
    full = bt.update_receivers(first, {"rx1": {"source": "rx1"}}, {"rx1": {"slots": 3, "free": 0}}, set(), owners, NOW)
    assert full["rx1"]["full_since"]
    records = [
        {
            "ieee": "0xff42f00dcafe0010",
            "friendly_name": "Sim Door Lock",
            "bluetooth": {"receiver": "rx1", "heard": bt.add_heard({}, NOW, "rx1", -70)},
        }
    ]
    issues = bt.receiver_issues(full, records, NOW + 3600, set())
    assert [i["kind"] for i in issues] == ["receiver_full"]
    gone = bt.update_receivers(full, {}, {}, set(), owners, NOW + 3600)
    assert gone["rx1"]["online"] is False
    issues = bt.receiver_issues(gone, records, NOW + 3600 + 600, set())
    assert [i["kind"] for i in issues] == ["receiver_offline"]
    assert issues[0]["params"]["names"] == ["Sim Door Lock"] and issues[0]["title"] == "Sim Hall Proxy offline"
    assert bt.receiver_issues(gone, records, NOW + 3600 + 600, {"receiver_offline"}) == []
    # Forgotten after two weeks away.
    assert bt.update_receivers(gone, {}, {}, set(), owners, NOW + 3600 + bt.FORGET_AFTER + 1) == {}


def _proxy(device_id, wifi, *bt_addresses):
    return {
        "id": device_id,
        "name": f"Sim Proxy {device_id}",
        "connections": [["mac", wifi]] + [["bluetooth", a] for a in bt_addresses],
    }


WIFI = "F0:0D:CA:FE:00:01"
OLD_BT = "F0:0D:CA:FE:00:02"
NEW_BT = "F0:0D:CA:FE:00:03"


def test_proxy_owners_index_every_address():
    proxy = _proxy("dev1", WIFI.lower(), OLD_BT, NEW_BT.replace(":", "").lower())
    owners = bt.proxy_owners([proxy])
    assert set(owners) == {WIFI, OLD_BT, NEW_BT}
    assert all(o is proxy for o in owners.values())
    # Bluetooth-only devices are not proxies.
    plain = {"id": "b1", "connections": [["bluetooth", "F0:0D:CA:FE:00:10"]]}
    same = {"id": "b2", "connections": [["mac", "F0:0D:CA:FE:00:11"], ["bluetooth", "f0:0d:ca:fe:00:11"]]}
    assert bt.proxy_owners([plain, same]) == {}
    # Junk values are skipped.
    assert set(bt.proxy_owners([_proxy("dev2", "not-a-mac", OLD_BT)])) == {OLD_BT}


def test_proxy_with_new_address_shows_once():
    stored = {OLD_BT: {"name": "Old", "type": "proxy", "online": True, "since": "x", "ha_device_id": "dev1"}}
    owners = bt.proxy_owners([_proxy("dev1", WIFI, NEW_BT)])
    out = bt.update_receivers(stored, {NEW_BT: {"source": NEW_BT, "name": "esp"}}, {}, set(), owners, NOW)
    assert list(out) == [NEW_BT]
    assert out[NEW_BT]["online"] is True and out[NEW_BT]["ha_device_id"] == "dev1"
    assert out[NEW_BT]["name"] == "Sim Proxy dev1"
    assert bt.receiver_issues(out, [], NOW + 3600, set()) == []


def test_proxy_moving_off_wifi_mac_shows_once():
    # The old row never got an owner: its source was the proxy's Wi-Fi MAC.
    stored = {WIFI: {"name": "esp", "type": "proxy", "online": True, "since": "x"}}
    owners = bt.proxy_owners([_proxy("dev1", WIFI, OLD_BT, NEW_BT)])
    out = bt.update_receivers(stored, {NEW_BT: {"source": NEW_BT, "name": "esp"}}, {}, set(), owners, NOW)
    assert list(out) == [NEW_BT]


def test_real_outage_still_reported():
    owners = bt.proxy_owners([_proxy("dev1", WIFI, OLD_BT), _proxy("dev2", "F0:0D:CA:FE:00:21", NEW_BT)])
    both = {OLD_BT: {"source": OLD_BT}, NEW_BT: {"source": NEW_BT}}
    first = bt.update_receivers({}, both, {}, set(), owners, NOW)
    first["rx9"] = {"name": "rx9", "type": "proxy", "online": True, "since": "x"}
    gone = bt.update_receivers(first, {NEW_BT: {"source": NEW_BT}}, {}, set(), owners, NOW + 60)
    assert gone[OLD_BT]["online"] is False and gone[NEW_BT]["online"] is True
    assert gone["rx9"]["online"] is False
    issues = bt.receiver_issues(gone, [], NOW + 60 + bt.OFFLINE_AFTER, set())
    assert sorted(i["key"] for i in issues) == [f"receiver_offline:{OLD_BT}", "receiver_offline:rx9"]


def test_proxy_from_3_2_0_matched_by_wifi_key():
    # A row stored by 3.2.0: wifi_key but no ha_device_id, and HA no longer lists its old address.
    proxy = _proxy("dev1", WIFI, NEW_BT)
    stored = {
        OLD_BT: {
            "name": "Kitchen proxy",
            "type": "proxy",
            "online": True,
            "since": "x",
            "wifi_key": bt.device_key("0xff57", proxy),
        }
    }
    owners = bt.proxy_owners([proxy])
    out = bt.update_receivers(stored, {NEW_BT: {"source": NEW_BT, "name": "esp"}}, {}, set(), owners, NOW)
    assert list(out) == [NEW_BT]
    assert [i for i in bt.receiver_issues(out, [], NOW + 3600, set()) if OLD_BT in i["key"]] == []


def test_unlinked_new_address_keeps_old_until_forgotten(tracker):
    # HA lists only the old address, so the new row gets no owner and nothing proves they are one proxy.
    proxy = _proxy("dev1", WIFI, OLD_BT)
    owners = bt.proxy_owners([proxy])
    first = bt.update_receivers({}, {OLD_BT: {"source": OLD_BT}}, {}, set(), owners, NOW)
    assert first[OLD_BT]["ha_device_id"] == "dev1" and first[OLD_BT]["wifi_key"]
    out = bt.update_receivers(first, {NEW_BT: {"source": NEW_BT, "name": "esp"}}, {}, set(), owners, NOW + 60)
    assert set(out) == {OLD_BT, NEW_BT}
    assert out[OLD_BT]["online"] is False and "ha_device_id" not in out[NEW_BT]
    later = NOW + 60 + bt.OFFLINE_AFTER
    assert [i["key"] for i in bt.receiver_issues(out, [], later, set())] == [f"receiver_offline:{OLD_BT}"]
    tracker.data["bt_receivers"] = out
    before = tracker.revision
    assert tracker.forget_bluetooth_receiver(OLD_BT) is True
    assert tracker.revision > before
    assert set(tracker.data["bt_receivers"]) == {NEW_BT}
    assert bt.receiver_issues(tracker.data["bt_receivers"], [], later, set()) == []


def test_esphome_proxy_switching_source_on_one_chip_shows_once():
    # HA links neither address to the proxy's device; the source moves from the Bluetooth address
    # (base + 2) to the Wi-Fi MAC (base) after an ESPHome update.
    first = bt.update_receivers({}, {"F0:0D:CA:FE:00:E6": {"name": "sim-proxy-e4"}}, {}, set(), {}, NOW)
    out = bt.update_receivers(first, {"F0:0D:CA:FE:00:E4": {"name": "Sim-Proxy-E4"}}, {}, set(), {}, NOW + 60)
    assert list(out) == ["F0:0D:CA:FE:00:E4"]
    assert bt.receiver_issues(out, [], NOW + 60 + bt.OFFLINE_AFTER, set()) == []


def test_esphome_proxy_named_with_its_address_shows_once():
    # Home Assistant's scanner names carry the address, so the two rows' names differ by it.
    old, new = "F0:0D:CA:FE:00:82", "F0:0D:CA:FE:00:80"
    first = bt.update_receivers({}, {old: {"name": f"sim-proxy-80 ({old})"}}, {}, set(), {}, NOW)
    out = bt.update_receivers(first, {new: {"name": f"sim-proxy-80 ({new})"}}, {}, set(), {}, NOW + 60)
    assert list(out) == [new]
    assert bt._name_key("Sim Proxy (f0-0d-ca-fe-00-80)") == "sim proxy"
    assert bt._name_key("Sim Proxy (kitchen)") == "sim proxy (kitchen)"


def test_same_name_on_another_chip_still_reported():
    # Next chip's block (E8) or a different name: not the same proxy.
    first = bt.update_receivers(
        {},
        {"F0:0D:CA:FE:00:E6": {"name": "sim-proxy"}, "F0:0D:CA:FE:00:F2": {"name": "sim-other"}},
        {},
        set(),
        {},
        NOW,
    )
    live = {"F0:0D:CA:FE:00:E8": {"name": "sim-proxy"}, "F0:0D:CA:FE:00:F0": {"name": "sim-third"}}
    out = bt.update_receivers(first, live, {}, set(), {}, NOW + 60)
    assert out["F0:0D:CA:FE:00:E6"]["online"] is False and out["F0:0D:CA:FE:00:F2"]["online"] is False


def test_forget_receiver_only_offline(tracker):
    tracker.data["bt_receivers"] = {
        "rx1": {"name": "Sim Hall Proxy", "type": "proxy", "online": True, "since": "x"},
        "rx2": {"name": "Sim Shed Proxy", "type": "proxy", "online": None, "since": "x"},
        "rx3": {"name": "Sim Loft Proxy", "type": "proxy", "online": False, "since": "x"},
    }
    snapshot = json.loads(json.dumps(tracker.data["bt_receivers"]))
    for source in ("rx1", "rx2", "nope", "", None):
        assert tracker.forget_bluetooth_receiver(source) is False
    assert tracker.data["bt_receivers"] == snapshot
    assert tracker.forget_bluetooth_receiver("rx3") is True
    assert set(tracker.data["bt_receivers"]) == {"rx1", "rx2"}


def test_forget_receiver_route():
    """The app starts on import, so the route is checked in the source."""
    import ast

    tree = ast.parse(
        (Path(__file__).resolve().parent.parent / "z2m_tracker/app/routes_devices.py").read_text(encoding="utf-8")
    )
    route = next(
        n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "_post_bluetooth_forget_receiver"
    )
    assert [ast.unparse(d) for d in route.decorator_list] == ["post('/api/bluetooth/forget_receiver')"]
    assert "tracker.forget_bluetooth_receiver" in ast.unparse(route)


def test_device_checks_use_bluetooth_limits():
    found = []

    def add(kind, severity, title, detail, msg, **params):
        found.append((kind, msg, params))

    record = {"ieee": "0xff42f00dcafe0002", "bluetooth": {}}
    bt.issues(record, {"rssi": {"avg_24h": -88}}, add, "warning", "info")
    assert found == []
    bt.issues(record, {"rssi": {"avg_24h": -93}}, add, "warning", "info")
    assert found == [("weak_signal", "weak_signal_bt", {"dbm": -93})]
    found.clear()
    bt.issues(record, {"rssi": {"avg_24h": -80, "today": -85, "avg_week": -72}}, add, "warning", "info")
    assert [f[0] for f in found] == ["signal_drop"]
    found.clear()
    heard = {}
    for i in range(bt.SINGLE_MIN_SAMPLES):
        heard = bt.add_heard(heard, NOW + i * 60, "rx1", -70)
    record = {"ieee": "x", "bluetooth": {"receiver": "rx1", "receiver_name": "Sim Hall Proxy", "heard": heard}}
    bt.issues(record, {"bt_receivers": 1, "bt_load": 5}, add, "warning", "info")
    assert found == []  # one receiver in the home: not used
    bt.issues(record, {"bt_receivers": 2, "bt_load": 5}, add, "warning", "info")
    assert found == [("single_receiver", "single_receiver", {"receiver": "Sim Hall Proxy", "n": 5})]


def test_parsers_ignore_junk():
    assert bt.parse_adverts(None) == ([], [])
    assert bt.parse_adverts({"add": [{"address": 5}, "x"], "remove": [{"address": "f0:0d"}]}) == ([], ["F0:0D"])
    assert bt.parse_scanners({"add": [{"name": "no source"}]}) == ([], [])
    assert bt.parse_allocations([{"source": "rx", "slots": "3", "free": 1}, {"source": "rx2"}]) == {
        "rx": {"slots": 3, "free": 1}
    }


def test_alert_title_names_the_radio():
    import health

    issue = {"name": "Sim Shed Temp", "label": "Weak signal", "instance": "bluetooth"}
    assert health.alert_title(issue) == "Bluetooth: Sim Shed Temp - Weak signal"
    assert health.alert_title({**issue, "instance": "wifi"}).startswith("Wi-Fi: ")
    assert health.alert_title({**issue, "instance": "zigbee2mqtt"}).startswith("Zigbee: ")
    assert health.alert_title({**issue, "instance": None}).startswith("Zigbee: ")


def test_event_title_names_the_radio():
    import health

    assert health.event_title("joined", "zwave") == "Z-Wave device joined"
    assert health.event_title("joined", "matter") == "Matter device joined"
    assert health.event_title("joined", "zigbee2mqtt") == "Zigbee device joined"
    assert health.event_title("left", "zha") == "Zigbee device left"
    assert health.event_title("interview failed", "zigbee2mqtt") == "Zigbee interview failed"
    assert health.event_title("other", "wifi") == "Wi-Fi: other"


# One sensor read by two integrations: two registry devices, one Bluetooth address (in two cases).
KEY_DUP = "0xff42f00dcafe0044"
DUP_A = dev("dup_a", "e_bthome", "Sim Plant BLE", [["bluetooth", "f0:0d:ca:fe:00:44"]], model="Sim Plant BLE")
DUP_B = dev("dup_b", "e_xiaomi", "Sim Plant Gateway", [["bluetooth", "F0:0D:CA:FE:00:44"]], model="Sim Gateway")
DUP_ENTITIES = [
    {"entity_id": "sensor.sim_plant_temp", "device_id": "dup_a"},
    {"entity_id": "sensor.sim_plant_battery", "device_id": "dup_b"},
]
DUP_STATES = [
    {
        "entity_id": "sensor.sim_plant_temp",
        "state": "18.5",
        "last_reported": "2027-01-15T08:00:00+00:00",
        "attributes": {"device_class": "temperature"},
    },
    {
        "entity_id": "sensor.sim_plant_battery",
        "state": "64",
        "last_reported": "2027-01-15T08:05:00+00:00",
        "attributes": {"device_class": "battery", "unit_of_measurement": "%"},
    },
]


def poll_dup(source, registry, entries=ENTRIES, states=DUP_STATES):
    picked, paused = source.select(entries, registry, DUP_ENTITIES)
    every = picked + [a for d in picked for a in d.get("_also", [])]
    source.apply(picked, hd.readings(every, DUP_ENTITIES, states), paused)
    return picked


def test_same_address_twice_tracked_once(make_source, monkeypatch):
    from conftest import events_of

    source, tracker = make_source()
    sent = []
    real = tracker.apply_device_list
    monkeypatch.setattr(
        tracker, "apply_device_list", lambda inst, entries: (sent.append(entries), real(inst, entries))[1]
    )
    for _ in range(3):
        poll_dup(source, [DUP_A, DUP_B])
    churn = [e for e in events_of(tracker) if e["ieee"] == KEY_DUP and e["kind"] in ("renamed", "model changed")]
    assert churn == []
    rows = [e for e in sent[-1] if e["ieee_address"] == KEY_DUP]
    assert len(rows) == 1
    assert rows[0]["friendly_name"] == "Sim Plant BLE" and rows[0]["definition"]["model"] == "Sim Plant BLE"
    record = tracker.data["devices"][KEY_DUP]
    assert record["friendly_name"] == "Sim Plant BLE" and record["model"] == "Sim Plant BLE"


def test_same_address_main_copy_ignores_registry_order(make_source):
    source, _ = make_source()
    forward = source.select(ENTRIES, [DUP_A, DUP_B], DUP_ENTITIES)[0]
    backward = source.select(ENTRIES, [DUP_B, DUP_A], DUP_ENTITIES)[0]
    assert [d["id"] for d in forward] == [d["id"] for d in backward] == ["dup_a"]
    assert [a["id"] for a in forward[0]["_also"]] == [a["id"] for a in backward[0]["_also"]] == ["dup_b"]


def test_same_address_loaded_copy_wins(make_source):
    source, tracker = make_source()
    gone = {**DUP_A, "config_entries": ["e_gone"]}
    picked = poll_dup(source, [gone, DUP_B])
    assert [d["id"] for d in picked] == ["dup_b"] and picked[0]["_loaded"] is True
    record = tracker.data["devices"][KEY_DUP]
    assert record["friendly_name"] == "Sim Plant Gateway" and record["availability"] != "offline"


def test_same_address_one_loaded_counts_as_loaded():
    first = {**DUP_A, "_loaded": False}
    second = {**DUP_B, "_loaded": True}
    merged = bt.merge_same_address([first, second])
    assert merged[0]["id"] == "dup_b" and merged[0]["_loaded"] is True
    both_off = bt.merge_same_address([{**DUP_A, "_loaded": False}, {**DUP_B, "_loaded": False}])
    assert both_off[0]["id"] == "dup_a" and both_off[0]["_loaded"] is False


def test_same_address_readings_combined(make_source):
    source, tracker = make_source()
    poll_dup(source, [DUP_A, DUP_B])
    record = tracker.data["devices"][KEY_DUP]
    # The battery comes only from the other copy; the later of the two reports is used.
    assert record["battery"] == 64 and record["power_source"] == "Battery"
    assert source._last[KEY_DUP] == hd._ts("2027-01-15T08:05:00+00:00")
    assert record["last_seen"].startswith("2027-01-15T08:05:00")


def test_same_address_name_by_user_from_other_copy(make_source):
    source, tracker = make_source()
    named = {**DUP_B, "name_by_user": "Sim Basil Pot"}
    picked = poll_dup(source, [DUP_A, named])
    assert picked[0]["id"] == "dup_a" and picked[0]["name_by_user"] == "Sim Basil Pot"
    assert tracker.data["devices"][KEY_DUP]["friendly_name"] == "Sim Basil Pot"


def test_merge_keeps_unique_and_keyless_devices():
    keyless = {"config_entries": ["e_bthome"], "name": "Sim No Id", "connections": []}
    one = dev("u1", "e_bthome", "Sim One", [["bluetooth", "F0:0D:CA:FE:00:51"]])
    two = dev("u2", "e_bthome", "Sim Two", [["bluetooth", "F0:0D:CA:FE:00:52"]])
    out = bt.merge_same_address([two, keyless, one])
    assert out == [two, keyless, one] and all("_also" not in d for d in out)
