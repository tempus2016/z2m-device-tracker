"""The Wi-Fi switch, the integration setting and what the page gets."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import sources
import wifi
import yaml
from conftest import START
from zha import ZHA_BLOCKED_PATHS, path_blocked
from zha import sources as read_sources

ROOT = Path(__file__).resolve().parents[1]
MAIN = (ROOT / "z2m_tracker/app/main.py").read_text(encoding="utf-8")
OPTIONS = (ROOT / "z2m_tracker/app/app_options.py").read_text(encoding="utf-8")
WEB_SERVER = (ROOT / "z2m_tracker/app/web_server.py").read_text(encoding="utf-8")


def test_sources_include_wifi_when_switched_on():
    assert read_sources({"wifi": True}) == {"z2m", "wifi"}
    assert read_sources({"zigbee2mqtt": False, "wifi": True}) == {"wifi"}
    assert read_sources({}) == {"z2m"}


def test_domains_validator_rejects_bad_names():
    with pytest.raises(ValueError):
        wifi.clean_domains(["esphome", "Bad Name"])
    with pytest.raises(ValueError):
        wifi.clean_domains("esphome")
    with pytest.raises(ValueError):
        wifi.clean_domains([f"d{i}" for i in range(51)])
    assert wifi.clean_domains(["shelly", "esphome", "shelly"]) == ["esphome", "shelly"]
    assert wifi.clean_domains([]) == []


def test_wifi_options_in_config():
    config = yaml.safe_load((ROOT / "z2m_tracker/config.yaml").read_text(encoding="utf-8"))
    assert config["options"]["wifi"] is False
    assert config["options"]["wifi_integrations"] == ["esphome", "shelly"]
    assert config["schema"]["wifi"] == "bool?"
    assert config["schema"]["wifi_integrations"] == ["match(^[a-z0-9_]+$)?"]
    labels = yaml.safe_load((ROOT / "z2m_tracker/translations/en.yaml").read_text(encoding="utf-8"))
    assert {"wifi", "wifi_integrations"} <= set(labels["configuration"])


def test_wifi_integrations_live_setting_saved():
    assert '"wifi_integrations": wifi.clean_domains' in OPTIONS
    assert '"wifi": False' in OPTIONS and '"wifi_integrations": ["esphome", "shelly"]' in OPTIONS


def test_wifi_device_post_actions_are_409():
    assert sources.via_ha("wifi")
    assert "if path_blocked(path, stack, tracker.instance_of(ieee), tracker.base_topics):" in WEB_SERVER
    for path in ZHA_BLOCKED_PATHS:
        for stack, networks in (("z2m", ["zigbee2mqtt", "wifi"]), ("z2m", ["zigbee2mqtt", "zha", "wifi"])):
            assert path_blocked(path, stack, "wifi", networks), path


def test_state_has_protocols_and_wifi_choices(make_tracker):
    tracker = make_tracker(["zigbee2mqtt", "wifi"], {"wifi_integrations": ["esphome"]})
    tracker.apply_device_list(
        "wifi",
        [{"ieee_address": "0xff57020000000031", "friendly_name": "Sim Garage Relay", "type": "EndDevice"}],
    )
    tracker.apply_state("wifi", "Sim Garage Relay", {"rssi": -67, "ip": "192.0.2.31"})
    tracker.record_reboot("0xff57020000000031", "2026-01-01T00:00:00+00:00")
    tracker.wifi_choices = [{"domain": "esphome", "title": "ESPHome", "devices": 1, "extras": True, "ticked": True}]
    state = json.loads(tracker.snapshot_json())
    assert state["protocols"] == ["wifi", "zigbee"]
    assert set(state["ha_instances"]) == set(sources.HA_INSTANCES)
    assert state["wifi"] == {"choices": tracker.wifi_choices}
    device = next(d for d in state["devices"] if d["ieee"] == "0xff57020000000031")
    assert device["protocol"] == "wifi"
    assert device["rssi"] == -67 and device["ip"] == "192.0.2.31"
    assert device["rssi_summary"]["today"] == -67.0
    assert {"reboots_24h", "reboots_week"} <= set(device)
    assert START  # the fake clock is in use


def test_state_without_wifi_has_no_wifi_block(make_tracker):
    state = json.loads(make_tracker().snapshot_json())
    assert state["protocols"] == ["zigbee"] and "wifi" not in state
