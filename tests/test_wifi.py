"""The Wi-Fi source: devices of chosen Home Assistant integrations fed to the tracker (invented data)."""

from __future__ import annotations

import json
import threading
from pathlib import Path

import ha_devices as hd
import pytest
import wifi

FIXTURES = Path(__file__).parent / "fixtures" / "ha_devices"


class Recorder:
    """A real tracker that also records the calls the source makes."""

    def __init__(self, tracker) -> None:
        self._tracker = tracker
        self.calls: list[tuple] = []

    def __getattr__(self, name):
        attr = getattr(self._tracker, name)
        if not callable(attr):
            return attr

        def call(*args, **kwargs):
            self.calls.append((name, args, kwargs))
            return attr(*args, **kwargs)

        return call

    def of(self, name: str) -> list[tuple]:
        return [c for c in self.calls if c[0] == name]


@pytest.fixture
def ha():
    return {
        name: json.loads((FIXTURES / f"{name}.json").read_text())
        for name in ("entries", "registry", "entities", "states")
    }


@pytest.fixture
def make_source(make_tracker):
    def factory(ticked=("esphome", "shelly")):
        tracker = make_tracker(["wifi"], {"wifi_integrations": list(ticked)})
        rec = Recorder(tracker)
        return wifi.WifiSource(rec, lambda: None, threading.Event()), rec, tracker

    return factory


def poll(source, ha, states=None):
    picked, paused = source.select(ha["entries"], ha["registry"], ha["entities"])
    every = picked + [a for d in picked for a in d.get("_also", [])]
    readings = hd.readings(every, ha["entities"], states if states is not None else ha["states"])
    source.apply(picked, readings, paused)
    return picked


def _names(rec):
    return sorted(d["friendly_name"] for d in rec.of("apply_device_list")[-1][1][1])


def _state(ha, entity_id, value):
    for s in ha["states"]:
        if s["entity_id"] == entity_id:
            s["state"] = value
            return
    raise KeyError(entity_id)


def _bump(ha, entity_id, when):
    for s in ha["states"]:
        if s["entity_id"] == entity_id:
            s["last_reported"] = s["last_updated"] = when


def test_only_ticked_integrations_are_read(make_source, ha):
    source, rec, _ = make_source(("shelly",))
    poll(source, ha)
    assert _names(rec) == ["Sim Garage Relay", "Sim Porch Light"]


def test_bluetooth_connection_devices_are_skipped(make_source, ha):
    source, rec, _ = make_source(("esphome",))
    poll(source, ha)
    assert "Sim Tag" not in _names(rec)
    assert _names(rec) == ["Sim Empty Node", "Sim Garage Relay"]


def test_never_domains_are_skipped_even_if_ticked(make_source, ha):
    ha["entries"].append({"entry_id": "e_mqtt", "domain": "mqtt", "title": "MQTT", "state": "loaded"})
    ha["registry"].append(
        {"id": "dm", "name": "Sim Mqtt Thing", "config_entries": ["e_mqtt"], "connections": [], "disabled_by": None}
    )
    source, rec, _ = make_source(("esphome", "mqtt"))
    poll(source, ha)
    assert "Sim Mqtt Thing" not in _names(rec)


def _add_sensor(ha, entity_id, device_id, state, device_class, unit=None):
    attrs = {"device_class": device_class}
    if unit:
        attrs["unit_of_measurement"] = unit
    ha["states"].append(
        {
            "entity_id": entity_id,
            "state": state,
            "last_reported": "2026-12-03T10:00:00+00:00",
            "last_updated": "2026-12-03T10:00:00+00:00",
            "attributes": attrs,
        }
    )
    ha["entities"].append({"entity_id": entity_id, "device_id": device_id, "disabled_by": None})


def _wled(ha):
    return next(d for d in ha["registry"] if d["id"] == "d3")


def test_extras_only_for_extra_detail_integrations(make_source, ha):
    ha["entries"].append({"entry_id": "e_sim", "domain": "simplug", "title": "Sim Plugs", "state": "loaded"})
    ha["registry"].append(
        {
            "id": "dp",
            "name": "Sim Wall Plug",
            "config_entries": ["e_sim"],
            "connections": [["mac", "02:00:00:00:00:51"]],
            "configuration_url": "http://192.0.2.51",
            "disabled_by": None,
        }
    )
    _add_sensor(ha, "sensor.sim_wall_plug_signal", "dp", "-60", "signal_strength", "dBm")
    _add_sensor(ha, "sensor.sim_wall_plug_uptime", "dp", "2026-12-01T08:00:00+00:00", "timestamp")
    source, rec, tracker = make_source(("simplug", "esphome"))
    poll(source, ha)
    payloads = {c[1][1]: c[1][2] for c in rec.of("apply_state")}
    plug = payloads["Sim Wall Plug"]
    # Any integration's dBm signal counts; address and restarts stay with the extra-detail ones.
    assert plug["rssi"] == -60.0 and "ip" not in plug and "booted" not in plug
    assert payloads["Sim Garage Relay"]["rssi"] == -67.0
    assert payloads["Sim Garage Relay"]["ip"] == "192.0.2.31"
    relay = tracker.data["devices"]["0xff57020000000031"]
    assert relay["integration"] == "esphome" and relay["mac"] == "02:00:00:00:00:31"
    assert relay["booted"] == "2026-12-01T08:00:00+00:00"
    assert relay["rssi"] == -67.0 and relay["ip"] == "192.0.2.31" and relay["update_available"] is True
    _state(ha, "sensor.sim_wall_plug_uptime", "2026-12-03T10:20:00+00:00")
    _bump(ha, "sensor.sim_wall_plug_uptime", "2026-12-03T10:20:05+00:00")
    poll(source, ha)
    assert not rec.of("record_reboot")


def test_wled_gets_signal_and_ip(make_source, ha):
    _wled(ha)["configuration_url"] = "http://192.0.2.40"
    _add_sensor(ha, "sensor.sim_desk_lamp_wi_fi_rssi", "d3", "-58", "signal_strength", "dBm")
    # WLED's percentage "Wi-Fi Signal" sensor is not a dBm reading and is never used.
    _add_sensor(ha, "sensor.sim_desk_lamp_wi_fi_signal", "d3", "84", None, "%")
    source, rec, tracker = make_source(("wled",))
    poll(source, ha)
    payload = {c[1][1]: c[1][2] for c in rec.of("apply_state")}["Sim Desk Lamp"]
    assert payload["integration"] == "wled"
    assert payload["rssi"] == -58.0 and payload["ip"] == "192.0.2.40"
    record = next(d for d in tracker.data["devices"].values() if d.get("friendly_name") == "Sim Desk Lamp")
    assert record["rssi"] == -58.0 and record["ip"] == "192.0.2.40"


# Home Assistant up to 2026.11 gives the Uptime entity the timestamp class; 2026.12 on gives it "uptime".
@pytest.mark.parametrize("device_class", ["timestamp", "uptime"])
def test_wled_uptime_sets_booted_and_counts_real_restarts_only(make_source, ha, device_class):
    uptime = "sensor.sim_desk_lamp_uptime"
    _add_sensor(ha, uptime, "d3", "2026-12-01T08:00:00+00:00", device_class)
    source, rec, tracker = make_source(("wled",))
    poll(source, ha)
    payload = {c[1][1]: c[1][2] for c in rec.of("apply_state")}["Sim Desk Lamp"]
    assert payload["booted"] == "2026-12-01T08:00:00+00:00"
    assert not rec.of("record_reboot")
    # WLED works the boot time out again each poll, so it drifts by seconds: not a restart.
    _state(ha, uptime, "2026-12-01T08:00:30+00:00")
    _bump(ha, uptime, "2026-12-03T10:10:00+00:00")
    poll(source, ha)
    assert not rec.of("record_reboot")
    _state(ha, uptime, "2026-12-03T10:20:00+00:00")
    _bump(ha, uptime, "2026-12-03T10:20:05+00:00")
    poll(source, ha)
    reboots = rec.of("record_reboot")
    assert len(reboots) == 1 and reboots[0][1][1] == "2026-12-03T10:20:00+00:00"
    record = tracker.data["devices"][reboots[0][1][0]]
    assert record["friendly_name"] == "Sim Desk Lamp" and record["reboots"] == ["2026-12-03T10:20:00+00:00"]


def test_uptime_class_is_a_boot_time_whatever_the_entity_is_called(make_source, ha):
    _add_sensor(ha, "sensor.sim_desk_lamp_started", "d3", "2026-12-01T08:00:00+00:00", "uptime")
    source, rec, _ = make_source(("wled",))
    poll(source, ha)
    payload = {c[1][1]: c[1][2] for c in rec.of("apply_state")}["Sim Desk Lamp"]
    assert payload["booted"] == "2026-12-01T08:00:00+00:00"


def test_timestamp_not_named_for_a_restart_is_not_a_boot_time(make_source, ha):
    _add_sensor(ha, "sensor.sim_desk_lamp_started", "d3", "2026-12-01T08:00:00+00:00", "timestamp")
    source, rec, _ = make_source(("wled",))
    poll(source, ha)
    payload = {c[1][1]: c[1][2] for c in rec.of("apply_state")}["Sim Desk Lamp"]
    assert "booted" not in payload


def test_wled_row_is_extra_detail_but_not_ticked_by_default(ha):
    choices = wifi.integration_choices(ha["entries"], ha["registry"], set(wifi.DEFAULT_INTEGRATIONS))
    wled = next(c for c in choices if c["domain"] == "wled")
    assert wled["extras"] is True and wled["ticked"] is False
    assert "wled" not in wifi.DEFAULT_INTEGRATIONS


def test_failed_read_marks_network_offline_only(make_source, ha):
    source, rec, _ = make_source()
    poll(source, ha)
    rec.calls.clear()
    source.apply(None, {}, set())
    source.apply(None, {}, set())
    assert [c[1] for c in rec.of("set_bridge_state")] == [("wifi", "offline")]
    assert not [c for c in rec.of("apply_availability") if c[1][2] == "offline"]
    assert not rec.of("apply_device_list")


def test_first_read_is_not_a_rhythm_report(make_source, ha):
    source, rec, _ = make_source(("esphome",))
    poll(source, ha)
    relay = [c for c in rec.of("apply_state") if c[1][1] == "Sim Garage Relay"]
    assert relay[0][2] == {"rhythm": False}
    _bump(ha, "switch.sim_garage_relay", "2026-12-03T10:10:00+00:00")
    rec.calls.clear()
    poll(source, ha)
    relay = [c for c in rec.of("apply_state") if c[1][1] == "Sim Garage Relay"]
    assert relay[0][2] == {"rhythm": True}


def test_reboot_recorded_when_boot_moves_over_120s(make_source, ha):
    source, rec, tracker = make_source()
    poll(source, ha)
    assert not rec.of("record_reboot")
    _state(ha, "sensor.sim_garage_relay_uptime", "2026-12-03T10:20:00+00:00")
    _bump(ha, "sensor.sim_garage_relay_uptime", "2026-12-03T10:20:05+00:00")
    poll(source, ha)
    reboots = rec.of("record_reboot")
    assert [c[1] for c in reboots] == [("0xff57020000000031", "2026-12-03T10:20:00+00:00")]
    record = tracker.data["devices"]["0xff57020000000031"]
    assert record["reboots"] == ["2026-12-03T10:20:00+00:00"]
    assert any(e["kind"] == "rebooted" and e["ieee"] == record["ieee"] for e in tracker.data["events"])


def test_uptime_jitter_is_not_a_reboot(make_source, ha):
    from datetime import datetime, timedelta

    source, rec, _ = make_source()
    boot = datetime.fromisoformat("2026-12-01T08:00:00+00:00")
    for i in range(10):
        _state(ha, "sensor.sim_garage_relay_uptime", (boot + timedelta(seconds=3 * i)).isoformat())
        _bump(ha, "sensor.sim_garage_relay_uptime", f"2026-12-03T10:{10 + i}:00+00:00")
        poll(source, ha)
    assert not rec.of("record_reboot")


def test_unticked_integration_devices_freeze_not_removed(make_source, ha):
    source, rec, tracker = make_source(("esphome", "shelly"))
    poll(source, ha)
    porch = tracker.data["devices"]["0xff57020000000032"]
    history = dict(porch)
    tracker.options["wifi_integrations"] = ["esphome"]
    rec.calls.clear()
    poll(source, ha)
    assert "Sim Porch Light" not in _names(rec)
    assert porch["status"] == "active"
    assert tracker.is_frozen(porch)
    assert not [e for e in tracker.data["events"] if e["kind"] in ("removed", "left")]
    tracker.options["wifi_integrations"] = ["esphome", "shelly"]
    poll(source, ha)
    assert not tracker.is_frozen(porch)
    assert porch["first_seen"] == history["first_seen"]


def test_joined_events_do_not_notify_for_wifi(make_source, ha):
    source, _, tracker = make_source(("esphome",))
    poll(source, ha)
    tracker.options["wifi_integrations"] = ["esphome", "shelly"]
    poll(source, ha)
    kinds = {e["kind"] for e in tracker.data["events"] if e["ieee"] == "0xff57020000000032"}
    assert "added" in kinds and "joined" not in kinds


def test_integration_choices_counts_and_order(ha):
    choices = wifi.integration_choices(ha["entries"], ha["registry"], {"shelly"})
    assert choices == [
        {"domain": "esphome", "title": "ESPHome", "devices": 2, "network": True, "extras": True, "ticked": False},
        {"domain": "shelly", "title": "Shelly", "devices": 2, "network": True, "extras": True, "ticked": True},
        {"domain": "wled", "title": "WLED", "devices": 2, "network": True, "extras": True, "ticked": False},
    ]


def test_ticked_device_whose_entry_is_not_loaded_is_offline_not_frozen(make_source, ha):
    ha["entries"][4]["state"] = "loaded"  # e_old, tplink
    ha["registry"].append(
        {"id": "d9", "name": "Sim Old Plug", "config_entries": ["e_old"], "connections": [["mac", "02:00:00:00:00:39"]]}
    )
    ha["entities"].append({"entity_id": "switch.sim_old_plug", "device_id": "d9", "disabled_by": None})
    ha["states"].append(
        {
            "entity_id": "switch.sim_old_plug",
            "state": "on",
            "last_reported": "2026-12-03T10:00:00+00:00",
            "attributes": {},
        }
    )
    source, rec, tracker = make_source(("tplink",))
    poll(source, ha)
    plug = tracker.data["devices"]["0xff57020000000039"]
    assert plug["availability"] == "online"
    ha["entries"][4]["state"] = "setup_retry"
    poll(source, ha)
    assert not tracker.is_frozen(plug)
    assert plug["status"] == "active" and plug["availability"] == "offline"


def test_network_offline_texts_name_home_assistant(make_source, ha, clock):
    source, _, tracker = make_source()
    poll(source, ha)
    source.apply(None, {}, set())
    events = [e for e in tracker.data["events"] if e["kind"] == "network offline"]
    assert events and "Zigbee2MQTT" not in events[-1]["detail"] and "Home Assistant" in events[-1]["detail"]
    clock.advance(minutes=5)
    issues, _ = tracker.evaluate_health()
    issue = next(i for i in issues if i["kind"] == "network_offline")
    assert issue["msg"] == "network_offline_wifi" and "Zigbee2MQTT" not in issue["title"]


def test_esphome_bluetooth_proxy_is_read(make_source, ha):
    ha["registry"].append(
        {
            "id": "d10",
            "name": "Sim Kitchen Proxy",
            "config_entries": ["e_esp1"],
            "connections": [["mac", "02:00:00:00:00:40"], ["bluetooth", "02:00:00:00:00:41"]],
        }
    )
    source, rec, _ = make_source(("esphome",))
    poll(source, ha)
    assert "Sim Kitchen Proxy" in _names(rec)


def test_service_devices_and_shepherd_itself_are_never_listed(make_source, ha):
    ha["entries"] += [
        {"entry_id": "e_tts", "domain": "google_translate", "title": "Google Translate", "state": "loaded"},
        {"entry_id": "e_me", "domain": "z2m_tracker", "title": "Shepherd", "state": "loaded"},
    ]
    ha["registry"] += [
        {
            "id": "dt",
            "name": "Google Translate en",
            "config_entries": ["e_tts"],
            "connections": [],
            "entry_type": "service",
        },
        {"id": "dm", "name": "Shepherd", "config_entries": ["e_me"], "connections": []},
    ]
    domains = {c["domain"] for c in wifi.integration_choices(ha["entries"], ha["registry"], set())}
    assert "google_translate" not in domains and "z2m_tracker" not in domains
    source, rec, _ = make_source(("esphome", "google_translate", "z2m_tracker"))
    poll(source, ha)
    assert not {"Google Translate en", "Shepherd"} & set(_names(rec))


def test_unticking_holds_no_device_list(make_source, ha):
    source, _, tracker = make_source(("esphome", "shelly", "wled"))
    poll(source, ha)
    tracker.options["wifi_integrations"] = []
    poll(source, ha)
    assert not [e for e in tracker.data["events"] if e["kind"] == "device list held"]
    assert all(tracker.is_frozen(r) for r in tracker.data["devices"].values() if r["instance"] == "wifi")


def test_sub_device_takes_parent_mac_and_address(make_source, ha):
    ha["registry"].append(
        {"id": "c1", "name": "Channel 1", "via_device_id": "d2", "config_entries": ["e_sh"], "connections": []}
    )
    ha["entities"].append({"entity_id": "switch.sim_porch_channel_1", "device_id": "c1", "disabled_by": None})
    ha["states"].append(
        {
            "entity_id": "switch.sim_porch_channel_1",
            "state": "on",
            "last_reported": "2026-12-03T10:00:00+00:00",
            "attributes": {},
        }
    )
    source, rec, _ = make_source(("shelly",))
    poll(source, ha)
    assert "Sim Porch Light Channel 1" in _names(rec)
    payload = next(c[1][2] for c in rec.of("apply_state") if c[1][1] == "Sim Porch Light Channel 1")
    assert payload["mac"] == "02:00:00:00:00:32" and payload["ip"] == "sim-porch.local"


def test_unused_device_is_frozen_not_listed(make_source, ha):
    ha["registry"].append({"id": "u1", "name": "Sim Spare Clamp", "config_entries": ["e_sh"], "connections": []})
    ha["entities"].append({"entity_id": "sensor.sim_spare_clamp_power", "device_id": "u1", "disabled_by": "user"})
    source, rec, _ = make_source(("shelly",))
    _, paused = source.select(ha["entries"], ha["registry"], ha["entities"])
    poll(source, ha)
    assert "Sim Spare Clamp" not in _names(rec)
    assert hd.device_key(wifi.KEY_PREFIX, ha["registry"][-1]) in paused


def test_same_mac_twice_is_one_device_owned_by_the_real_integration(make_source, ha):
    # The router's client list holds the porch light again, same MAC, same name.
    ha["entries"].append({"entry_id": "e_rt", "domain": "tplink_router", "title": "Router", "state": "loaded"})
    ha["registry"].append(
        {
            "id": "r2",
            "name": "Sim Porch Light",
            "name_by_user": "Porch",
            "config_entries": ["e_rt"],
            "connections": [["mac", "02:00:00:00:00:32"]],
            "disabled_by": None,
        }
    )
    source, rec, tracker = make_source(("shelly", "tplink_router"))
    picked, paused = source.select(ha["entries"], ha["registry"], ha["entities"])
    porch = [d for d in picked if d["id"] in ("d2", "r2")]
    assert [d["id"] for d in porch] == ["d2"] and [a["id"] for a in porch[0]["_also"]] == ["r2"]
    assert "0xff57020000000032" not in paused
    poll(source, ha)
    assert "Porch" in _names(rec) and not any(n.startswith("Sim Porch Light (") for n in _names(rec))
    assert tracker.data["devices"]["0xff57020000000032"]["integration"] == "shelly"


def test_router_only_device_still_listed(make_source, ha):
    ha["entries"].append({"entry_id": "e_rt", "domain": "tplink_router", "title": "Router", "state": "loaded"})
    ha["registry"].append(
        {"id": "r9", "name": "Sim Laptop", "config_entries": ["e_rt"], "connections": [["mac", "00:00:00:00:00:99"]]}
    )
    source, rec, _ = make_source(("tplink_router",))
    picked, _ = source.select(ha["entries"], ha["registry"], ha["entities"])
    assert [d["id"] for d in picked] == ["r9"] and "_also" not in picked[0]


def _router(ha, dev_id, name, mac, tracker_state, renamed=None):
    if not any(e["entry_id"] == "e_rt" for e in ha["entries"]):
        ha["entries"].append({"entry_id": "e_rt", "domain": "tplink_router", "title": "Router", "state": "loaded"})
    ha["registry"].append(
        {"id": dev_id, "name": name, "name_by_user": renamed, "config_entries": ["e_rt"], "connections": [["mac", mac]]}
    )
    for kind, state in (("device_tracker", tracker_state), ("sensor", "12345")):
        eid = f"{kind}.{dev_id}_x"
        ha["entities"].append({"entity_id": eid, "device_id": dev_id, "disabled_by": None})
        ha["states"].append(
            {"entity_id": eid, "state": state, "last_reported": "2026-12-03T10:00:00+00:00", "attributes": {}}
        )


def test_router_device_online_only_when_home(make_source, ha):
    _router(ha, "rh", "Sim Laptop", "00:00:00:00:00:a1", "home")
    _router(ha, "ra", "Sim Tablet", "00:00:00:00:00:a2", "not_home")
    source, rec, tracker = make_source(("tplink_router",))
    poll(source, ha)
    avail = {c[1][1]: c[1][2] for c in rec.of("apply_availability")}
    assert avail == {"Sim Laptop": "online", "Sim Tablet": "offline"}
    states = {c[1][1]: c[1][2] for c in rec.of("apply_state")}
    # Away: no report, so last seen stays at the last time it was home.
    assert "Sim Tablet" not in states and states["Sim Laptop"]["presence"] is True
    assert tracker.data["devices"]["0xff570000000000a1"]["presence"] is True


def test_router_private_address_hidden_unless_named(make_source, ha):
    _router(ha, "p1", "6A-FF-7B-00-00-01", "6a:ff:7b:00:00:01", "home")
    _router(ha, "p2", "Phone", "6a:ff:7b:00:00:02", "home", renamed="John's phone")
    _router(ha, "p3", "Printer", "00:11:22:00:00:03", "home")
    source, rec, _ = make_source(("tplink_router",))
    picked, paused = source.select(ha["entries"], ha["registry"], ha["entities"])
    assert sorted(d["id"] for d in picked) == ["p2", "p3"]
    assert "0xff576aff7b000001" not in paused


def test_hidden_private_address_device_leaves_the_list(make_source, ha):
    _router(ha, "p1", "Phone", "6a:ff:7b:00:00:01", "home", renamed="Old Phone")
    source, rec, tracker = make_source(("tplink_router",))
    poll(source, ha)
    key = "0xff576aff7b000001"
    assert tracker.data["devices"][key]["status"] == "active"
    ha["registry"][-1]["name_by_user"] = None
    poll(source, ha)
    assert tracker.data["devices"][key]["status"] == "removed" and not tracker.data["devices"][key].get("paused")


def test_bluetooth_device_listing_its_address_as_mac_is_not_wifi(make_source, ha):
    ha["entries"].append({"entry_id": "e_sb", "domain": "switchbot", "title": "Blind", "state": "loaded"})
    addr = "cd:c7:3e:00:00:01"
    ha["registry"].append(
        {
            "id": "sb",
            "name": "Sim Blind",
            "config_entries": ["e_sb"],
            "connections": [["mac", addr], ["bluetooth", addr.upper()]],
        }
    )
    assert wifi.bluetooth_only(ha["registry"][-1])
    assert not wifi.bluetooth_only({"connections": [["mac", "02:00:00:00:00:01"], ["bluetooth", "02:00:00:00:00:03"]]})
    source, rec, _ = make_source(("switchbot", "shelly"))
    picked, paused = source.select(ha["entries"], ha["registry"], ha["entities"])
    assert "sb" not in {d["id"] for d in picked} and "0xff57cdc73e000001" not in paused
    assert "switchbot" not in {c["domain"] for c in source.choices}


def test_router_copy_gives_band_and_counts_rejoins(make_source, ha):
    ha["entries"].append({"entry_id": "e_rt", "domain": "tplink_router", "title": "Router", "state": "loaded"})
    ha["registry"].append(
        {
            "id": "r2",
            "name": "Sim Porch Light",
            "config_entries": ["e_rt"],
            "connections": [["mac", "02:00:00:00:00:32"]],
        }
    )
    ha["entities"].append({"entity_id": "device_tracker.sim_porch", "device_id": "r2", "disabled_by": None})
    tracker_state = {
        "entity_id": "device_tracker.sim_porch",
        "state": "home",
        "last_reported": "2026-12-03T10:00:00+00:00",
        "last_updated": "2026-12-03T10:00:00+00:00",
        "attributes": {"source_type": "router", "connection": "host", "band": "5G", "online_time": 3600},
    }
    ha["states"].append(tracker_state)
    source, rec, tracker = make_source(("shelly", "tplink_router"))
    poll(source, ha)
    key = "0xff57020000000032"
    _bump(ha, "sensor.sim_porch_light_rssi", "2026-12-03T10:05:00+00:00")
    poll(source, ha)
    assert tracker.data["devices"][key]["band"] == "5 GHz"
    # Same connection, router polled again: no rejoin.
    tracker_state.update(
        last_updated="2026-12-03T10:10:00+00:00", attributes={**tracker_state["attributes"], "online_time": 4200}
    )
    poll(source, ha)
    assert not tracker.data["devices"][key].get("reconnects")
    # Connection time restarted: a rejoin.
    tracker_state.update(
        last_updated="2026-12-03T10:20:00+00:00", attributes={**tracker_state["attributes"], "online_time": 30}
    )
    poll(source, ha)
    assert tracker.data["devices"][key]["reconnects"] == ["2026-12-03T10:19:30+00:00"]


def test_account_device_is_not_wifi_and_tick_list_uses_integration_names(make_source, ha):
    ha["entries"].append({"entry_id": "e_am", "domain": "alexa_media", "title": "me", "state": "loaded"})
    ha["registry"].append(
        {"id": "acct", "name": "Sim Account (01K9)", "model": "Alexa Account", "config_entries": ["e_am"]}
    )
    ha["registry"].append({"id": "dot", "name": "Sim Echo", "model": "Echo Dot", "config_entries": ["e_am"]})
    source, rec, _ = make_source(("alexa_media",))
    source.names = {"alexa_media": "Alexa Media Player"}
    picked, paused = source.select(ha["entries"], ha["registry"], ha["entities"])
    assert [d["id"] for d in picked] == ["dot"]
    assert not any(k.endswith(hd.device_key("", ha["registry"][-2])[-12:]) for k in paused)
    titles = {c["domain"]: c["title"] for c in source.choices}
    assert titles["alexa_media"] == "Alexa Media Player" and titles["shelly"] == "Shelly"


def test_integration_names_fetched_once_per_domain(make_source, ha):
    source, _, _ = make_source(("shelly",))
    calls = []

    def fake_call(ws, message):
        calls.append(message)
        if message["type"] == "manifest/list":
            return [{"domain": d, "name": d.upper()} for d in message["integrations"]]
        return {"config_entries/get": ha["entries"], "config/device_registry/list": ha["registry"]}.get(
            message["type"], ha["entities"]
        )

    source._call = fake_call
    source.read(None)
    source.read(None)
    lists = [c for c in calls if c["type"] == "manifest/list"]
    assert len(lists) == 1 and source.names["shelly"] == "SHELLY"


def test_zwave_js_is_never_wifi():
    assert "zwave_js" in wifi.NEVER_DOMAINS and "zwave_js" not in wifi.ticked_domains(
        {"wifi_integrations": ["zwave_js"]}
    )


def test_tick_list_marks_integrations_with_network_devices(make_source, ha):
    ha["entries"].append({"entry_id": "e_car", "domain": "dvla", "title": "Car", "state": "loaded"})
    ha["registry"].append(
        {"id": "car", "name": "Sim Car", "config_entries": ["e_car"], "configuration_url": "https://example.gov/"}
    )
    source, _, _ = make_source(("shelly",))
    source.select(ha["entries"], ha["registry"], ha["entities"])
    net = {c["domain"]: c["network"] for c in source.choices}
    assert net["shelly"] is True and net["dvla"] is False


def test_any_ticked_integration_gives_signal(make_source, ha):
    ha["entries"].append({"entry_id": "e_tas", "domain": "tasmota", "title": "Tasmota", "state": "loaded"})
    ha["registry"].append(
        {
            "id": "ta",
            "name": "Sim Tasmota Plug",
            "config_entries": ["e_tas"],
            "connections": [["mac", "02:00:00:00:00:61"]],
            "configuration_url": "http://192.0.2.61",
            "disabled_by": None,
        }
    )
    _add_sensor(ha, "sensor.sim_tasmota_plug_rssi", "ta", "84", None, "%")
    _add_sensor(ha, "sensor.sim_tasmota_plug_signal", "ta", "-62", "signal_strength", "dBm")
    source, rec, tracker = make_source(("tasmota",))
    poll(source, ha)
    payload = {c[1][1]: c[1][2] for c in rec.of("apply_state")}["Sim Tasmota Plug"]
    assert payload["integration"] == "tasmota" and payload["rssi"] == -62.0
    assert "ip" not in payload and "booted" not in payload
    assert tracker.data["devices"]["0xff57020000000061"]["rssi"] == -62.0


def test_owning_device_borrows_signal_from_merged_copy(make_source, ha):
    ha["entries"].append({"entry_id": "e_tas", "domain": "tasmota", "title": "Tasmota", "state": "loaded"})
    ha["registry"].append(
        {
            "id": "tb",
            "name": "Sim Tasmota Bulb",
            "config_entries": ["e_tas"],
            "connections": [["mac", "02:00:00:00:00:62"]],
            "disabled_by": None,
        }
    )
    _add_sensor(ha, "sensor.sim_tasmota_bulb_power", "tb", "5", "power", "W")
    _router(ha, "rb", "Sim Tasmota Bulb", "02:00:00:00:00:62", "home")
    _add_sensor(ha, "sensor.rb_signal", "rb", "-71", "signal_strength", "dBm")
    source, rec, _ = make_source(("tasmota", "tplink_router"))
    picked = poll(source, ha)
    bulb = next(d for d in picked if d["id"] == "tb")
    assert [a["id"] for a in bulb["_also"]] == ["rb"]
    payload = {c[1][1]: c[1][2] for c in rec.of("apply_state")}["Sim Tasmota Bulb"]
    assert payload["rssi"] == -71.0
