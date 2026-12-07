"""The HA devices core: Home Assistant's registries and states as tracker readings (invented data)."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import ha_devices as hd
import pytest

FIXTURES = Path(__file__).parent / "fixtures" / "ha_devices"


@pytest.fixture
def ha():
    return {
        name: json.loads((FIXTURES / f"{name}.json").read_text())
        for name in ("entries", "registry", "entities", "states")
    }


def _ids(devices):
    return sorted(d["id"] for d in devices)


def test_domains_by_entry_only_loaded(ha):
    domains = hd.domains_by_entry(ha["entries"])
    assert domains == {"e_esp1": "esphome", "e_esp2": "esphome", "e_sh": "shelly", "e_wled": "wled"}


def test_owner_entries_reads_both_fields():
    assert hd.owner_entries({"config_entries": ["a"], "config_entry_id": "b"}) == {"a", "b"}
    assert hd.owner_entries({}) == set()


def test_has_connection():
    device = {"connections": [["mac", "02:00:00:00:00:31"], ["bluetooth", "x"]]}
    assert hd.has_connection(device, "bluetooth") == "x"
    assert hd.has_connection(device, "zigbee") is None


def test_pick_devices_only_ticked_domains(ha):
    domains = hd.domains_by_entry(ha["entries"])
    picked = hd.pick_devices(ha["registry"], domains, {"shelly"}, lambda d: False)
    assert _ids(picked) == ["d2", "d6"]
    assert {d["_domain"] for d in picked} == {"shelly"}
    picked = hd.pick_devices(ha["registry"], domains, {"wled"}, lambda d: False)
    assert _ids(picked) == ["d3", "d8"]  # d8 owned through config_entry_id only


def test_pick_devices_skips_disabled_and_skip_callback(ha):
    domains = hd.domains_by_entry(ha["entries"])
    picked = hd.pick_devices(
        ha["registry"], domains, {"esphome"}, lambda d: hd.has_connection(d, "bluetooth") is not None
    )
    assert _ids(picked) == ["d1", "d7"]  # d4 skipped (bluetooth), d5 disabled


def test_device_key_from_mac_and_fallback_hash(ha):
    by_id = {d["id"]: d for d in ha["registry"]}
    assert hd.device_key("0xff57", by_id["d1"]) == "0xff57020000000031"
    fallback = hd.device_key("0xff57", by_id["d3"])
    assert fallback.startswith("0xff57") and len(fallback) == 18
    assert all(c in "0123456789abcdef" for c in fallback[2:])
    assert hd.device_key("0xff57", dict(by_id["d3"])) == fallback
    assert hd.device_key("0xff57", {}) is None


def test_readings_rssi_battery_boot_update(ha):
    readings = hd.readings(ha["registry"], ha["entities"], ha["states"])
    relay = readings["d1"]
    assert relay["rssi"] == -67.0
    assert relay["boot"] == datetime.fromisoformat("2026-12-01T08:00:00+00:00").timestamp()
    assert relay["update"] is True
    assert relay["available"] is True
    assert relay["last_reported"] == datetime.fromisoformat("2026-12-03T10:05:00+00:00").timestamp()
    assert relay["battery"] is None
    porch = readings["d2"]
    assert porch["battery"] == 84.0 and porch["rssi"] == -79.0
    assert porch["boot"] == datetime.fromisoformat("2026-12-02T23:30:00+00:00").timestamp()
    assert porch["update"] is None
    lamp = readings["d3"]
    assert lamp["rssi"] is None and lamp["boot"] is None


def test_device_without_entities_has_unknown_availability(ha):
    readings = hd.readings(ha["registry"], ha["entities"], ha["states"])
    assert readings["d7"]["available"] is None
    assert readings["d7"]["last_reported"] is None


def test_all_entities_unavailable_is_offline(ha):
    readings = hd.readings(ha["registry"], ha["entities"], ha["states"])
    assert readings["d8"]["available"] is False


def test_ip_of_parses_configuration_url():
    assert hd.ip_of({"configuration_url": "http://192.0.2.31/"}) == "192.0.2.31"
    assert hd.ip_of({"configuration_url": "http://sim-porch.local:80/settings"}) == "sim-porch.local"
    assert hd.ip_of({"configuration_url": "homeassistant://hassio/ingress/x"}) is None
    assert hd.ip_of({"configuration_url": "https://cloud.example.com/"}) is None
    assert hd.ip_of({}) is None


def test_duplicate_names_get_key_suffix(ha):
    by_id = {d["id"]: d for d in ha["registry"]}
    entries = hd.device_entries([by_id["d1"], by_id["d6"], by_id["d2"]], "0xff57")
    names = [e["friendly_name"] for e in entries]
    assert names == ["Sim Garage Relay (0031)", "Sim Garage Relay (0036)", "Sim Porch Light"]
    relay = entries[0]
    assert relay["ieee_address"] == "0xff57020000000031"
    assert relay["type"] == "EndDevice" and relay["interview_state"] == "SUCCESSFUL"
    assert relay["software_build_id"] == "1.0.0"
    assert relay["definition"] == {"model": "SIM-D1", "vendor": "Sim Works"}
    assert relay["power_source"] is None


def test_matter_still_uses_shared_helpers():
    import matter

    assert matter.DEAD_STATES is hd.DEAD_STATES
    assert matter._ts is hd._ts and matter._iso is hd._iso


def test_unknown_entities_are_not_offline(ha):
    ha["states"] = [
        dict(s, state="unknown") if s["entity_id"].startswith("sensor.sim_dead_plug") else s for s in ha["states"]
    ]
    ha["states"] = [s for s in ha["states"] if s["entity_id"] != "switch.sim_dead_plug"]
    readings = hd.readings(ha["registry"], ha["entities"], ha["states"])
    assert readings["d8"]["available"] is None
    ha["states"].append({"entity_id": "switch.sim_dead_plug", "state": "unavailable", "attributes": {}})
    readings = hd.readings(ha["registry"], ha["entities"], ha["states"])
    assert readings["d8"]["available"] is False


def test_esphome_duration_uptime_gives_boot_time(ha):
    ha["states"] = [s for s in ha["states"] if s["entity_id"] != "sensor.sim_garage_relay_uptime"]
    ha["states"].append(
        {
            "entity_id": "sensor.sim_garage_relay_uptime",
            "state": "3600",
            "last_reported": "2026-12-03T10:00:00+00:00",
            "last_updated": "2026-12-03T10:00:00+00:00",
            "attributes": {"device_class": "duration", "unit_of_measurement": "s"},
        }
    )
    readings = hd.readings(ha["registry"], ha["entities"], ha["states"])
    assert readings["d1"]["boot"] == datetime.fromisoformat("2026-12-03T09:00:00+00:00").timestamp()
    ha["states"][-1]["state"], ha["states"][-1]["attributes"]["unit_of_measurement"] = "2", "h"
    readings = hd.readings(ha["registry"], ha["entities"], ha["states"])
    assert readings["d1"]["boot"] == datetime.fromisoformat("2026-12-03T08:00:00+00:00").timestamp()


def test_sub_device_is_named_after_its_parent_and_borrows_its_model(ha):
    parent = {
        "id": "p1",
        "name": "Sim Kitchen Relay",
        "manufacturer": "Sim Works",
        "model": "SIM-2CH",
        "sw_version": "2.0",
        "config_entries": ["e_sh"],
    }
    registry = [
        parent,
        {"id": "c1", "name": "Channel 1", "via_device_id": "p1", "config_entries": ["e_sh"], "connections": []},
        {"id": "c2", "name": "Channel 2", "via_device_id": "p1", "config_entries": ["e_sh"], "connections": []},
        {"id": "c3", "name": "Sim Kitchen Relay Lights", "via_device_id": "p1", "config_entries": ["e_sh"]},
        {"id": "c4", "name": "Channel 1", "via_device_id": "gone", "config_entries": ["e_sh"]},
    ]
    picked = hd.pick_devices(registry, {"e_sh": "shelly"}, {"shelly"}, lambda d: False)
    assert [d.get("_parent", {}).get("id") for d in picked] == [None, "p1", "p1", "p1", None]
    entries = hd.device_entries(picked[1:4], "0xff57")
    assert [e["friendly_name"] for e in entries] == [
        "Sim Kitchen Relay Channel 1",
        "Sim Kitchen Relay Channel 2",
        "Sim Kitchen Relay Lights",
    ]
    assert entries[0]["definition"] == {"model": "SIM-2CH", "vendor": "Sim Works"}
    assert entries[0]["software_build_id"] == "2.0"
    # A parent the registry no longer has: the name stays as it is.
    assert hd.device_entries(picked[4:], "0xff57")[0]["friendly_name"] == "Channel 1"


def test_sub_device_found_by_identifier_without_via_device():
    # A Shelly EM's channels on prod: no via_device_id, identifier "<MAC>-emeter_N" under "<MAC>".
    registry = [
        {"id": "p", "name": "Sim Meter", "identifiers": [["shelly", "02AA"]], "config_entries": ["e_sh"]},
        {"id": "c1", "name": "Channel 1", "identifiers": [["shelly", "02AA-emeter_0"]], "config_entries": ["e_sh"]},
        {"id": "c2", "name": "Channel 1", "identifiers": [["other", "02AA-emeter_0"]], "config_entries": ["e_sh"]},
        {"id": "c3", "name": "Lone-Wolf", "identifiers": [["shelly", "Lone-Wolf"]], "config_entries": ["e_sh"]},
    ]
    picked = hd.pick_devices(registry, {"e_sh": "shelly"}, {"shelly"}, lambda d: False)
    parents = {d["id"]: d.get("_parent", {}).get("id") for d in picked}
    assert parents == {"p": None, "c1": "p", "c2": None, "c3": None}
    assert hd.device_entries(picked[1:2], "0xff57")[0]["friendly_name"] == "Sim Meter Channel 1"


def test_device_with_every_entity_disabled_is_not_read():
    registry = [
        {"id": "a", "name": "Sim Used", "config_entries": ["e_sh"]},
        {"id": "b", "name": "Sim Unused Clamp", "config_entries": ["e_sh"]},
        {"id": "c", "name": "Sim No Entities", "config_entries": ["e_sh"]},
    ]
    entities = [
        {"entity_id": "sensor.a_power", "device_id": "a", "disabled_by": None},
        {"entity_id": "sensor.a_pf", "device_id": "a", "disabled_by": "user"},
        {"entity_id": "sensor.b_power", "device_id": "b", "disabled_by": "user"},
        {"entity_id": "sensor.b_energy", "device_id": "b", "disabled_by": "integration"},
    ]
    picked = hd.pick_devices(registry, {"e_sh": "shelly"}, {"shelly"}, lambda d: False, entities)
    assert [d["id"] for d in picked] == ["a", "c"]


def test_router_link_reads_band_rate_and_connection_start():
    state = {
        "last_updated": "2026-12-05T12:00:00+00:00",
        "attributes": {
            "source_type": "router",
            "connection": "host",
            "band": "2G",
            "online_time": 600.0,
            "tx_rate": 72000,
            "rx_rate": "144400",
        },
    }
    link = hd.router_link(state)
    assert link["band"] == "2.4 GHz" and link["link_rate"] == 144.4
    assert link["since"] == datetime.fromisoformat("2026-12-05T11:50:00+00:00").timestamp()
    assert hd.router_link({"attributes": {"source_type": "router", "connection": "wired"}}) == {"band": "wired"}
    assert hd.router_link({"attributes": {"source_type": "gps", "band": "5G"}}) is None
    assert hd.router_link({"attributes": {}}) is None


def _signal_state(entity_id, value, unit="dBm", device_class="signal_strength", when="2026-12-03T10:00:00+00:00"):
    attrs = {"unit_of_measurement": unit}
    if device_class:
        attrs["device_class"] = device_class
    return {"entity_id": entity_id, "state": value, "last_reported": when, "last_updated": when, "attributes": attrs}


def test_wifi_named_signal_wins_over_earlier_signal():
    registry = [{"id": "t1", "name": "Sim Tasmota Plug"}]
    entities = [
        {"entity_id": "sensor.t1_bt", "device_id": "t1", "original_name": "Bluetooth signal"},
        {"entity_id": "sensor.t1_signal", "device_id": "t1", "original_name": "WiFi signal"},
        {"entity_id": "sensor.t1_other", "device_id": "t1", "original_name": "Signal"},
    ]
    states = [
        _signal_state("sensor.t1_bt", "-80"),
        _signal_state("sensor.t1_signal", "-55"),
        _signal_state("sensor.t1_other", "-90"),
    ]
    assert hd.readings(registry, entities, states)["t1"]["rssi"] == -55.0


def test_first_signal_wins_without_a_wifi_name():
    registry = [{"id": "t1", "name": "Sim Plug"}]
    entities = [
        {"entity_id": "sensor.t1_signal", "device_id": "t1", "original_name": "Signal"},
        {"entity_id": "sensor.t1_link", "device_id": "t1", "original_name": "Link"},
    ]
    states = [_signal_state("sensor.t1_signal", "-61"), _signal_state("sensor.t1_link", "-77")]
    assert hd.readings(registry, entities, states)["t1"]["rssi"] == -61.0


def test_percent_rssi_and_classless_signal_are_ignored():
    registry = [{"id": "t1", "name": "Sim Tasmota Plug"}]
    entities = [
        {"entity_id": "sensor.t1_rssi", "device_id": "t1", "original_name": "RSSI"},
        {"entity_id": "sensor.t1_wifi_level", "device_id": "t1", "original_name": "WiFi level"},
    ]
    states = [
        _signal_state("sensor.t1_rssi", "84", unit="%"),
        _signal_state("sensor.t1_wifi_level", "-50", device_class=None),
    ]
    assert hd.readings(registry, entities, states)["t1"]["rssi"] is None


def test_unavailable_signal_keeps_the_number_found():
    registry = [{"id": "t1", "name": "Sim Plug"}]
    entities = [
        {"entity_id": "sensor.t1_signal", "device_id": "t1", "original_name": "Signal"},
        {"entity_id": "sensor.t1_wifi_signal", "device_id": "t1", "original_name": "WiFi signal"},
    ]
    states = [_signal_state("sensor.t1_signal", "-63"), _signal_state("sensor.t1_wifi_signal", "unavailable")]
    assert hd.readings(registry, entities, states)["t1"]["rssi"] == -63.0


def test_router_only_device_reads_its_signal_but_not_its_reports():
    registry = [{"id": "r1", "name": "Sim Phone", "_presence": True}]
    entities = [
        {"entity_id": "device_tracker.r1", "device_id": "r1"},
        {"entity_id": "sensor.r1_signal", "device_id": "r1", "original_name": "Signal"},
    ]
    states = [
        {
            "entity_id": "device_tracker.r1",
            "state": "home",
            "last_reported": "2026-12-03T10:00:00+00:00",
            "attributes": {},
        },
        _signal_state("sensor.r1_signal", "-66", when="2026-12-03T11:00:00+00:00"),
    ]
    reading = hd.readings(registry, entities, states)["r1"]
    assert reading["rssi"] == -66.0
    assert reading["available"] is True
    assert reading["last_reported"] == datetime.fromisoformat("2026-12-03T10:00:00+00:00").timestamp()
    states[0]["state"] = "not_home"
    reading = hd.readings(registry, entities, states)["r1"]
    assert reading["available"] is False and reading["last_reported"] is None and reading["rssi"] == -66.0
