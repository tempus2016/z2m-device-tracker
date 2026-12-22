"""The Z-Wave switch and its option: off by default, in config.yaml, labelled, read by main.py."""

from __future__ import annotations

from pathlib import Path

import yaml
from zha import sources as read_sources

ROOT = Path(__file__).resolve().parents[1]
MAIN = (ROOT / "z2m_tracker/app/main.py").read_text(encoding="utf-8")
OPTIONS = (ROOT / "z2m_tracker/app/app_options.py").read_text(encoding="utf-8")


def test_zwave_is_off_until_switched_on():
    assert read_sources({}) == {"z2m"}
    assert read_sources({"zwave": False}) == {"z2m"}
    assert read_sources({"zwave": True}) == {"z2m", "zwave"}
    assert read_sources({"zigbee2mqtt": False, "zwave": True}) == {"zwave"}


def test_old_zha_stack_setting_gives_way_to_the_zwave_switch():
    assert read_sources({"zigbee_stack": "zha"}) == {"zha"}
    assert read_sources({"zigbee_stack": "zha", "zwave": True}) == {"z2m", "zwave"}


def test_zwave_options_in_config():
    config = yaml.safe_load((ROOT / "z2m_tracker/config.yaml").read_text(encoding="utf-8"))
    assert config["options"]["zwave"] is False
    assert config["options"]["zwave_dropped_percent"] == 5
    assert config["schema"]["zwave"] == "bool?"
    assert config["schema"]["zwave_dropped_percent"] == "int(1,100)?"
    labels = yaml.safe_load((ROOT / "z2m_tracker/translations/en.yaml").read_text(encoding="utf-8"))
    assert labels["configuration"]["zwave"]["name"] == "Z-Wave (beta)"
    assert "zwave_dropped_percent" in labels["configuration"]
    docs = (ROOT / "z2m_tracker/DOCS.md").read_text(encoding="utf-8")
    assert "| `zwave` | `false` |" in docs and "| `zwave_dropped_percent` | `5` |" in docs


def test_zwave_defaults_and_source_in_main():
    assert '"zwave": False' in OPTIONS and '"zwave_dropped_percent": 5' in OPTIONS
    assert '"zwave_dropped_percent": _int(1, 100)' in OPTIONS
    assert '[zwave.ZWAVE_INSTANCE] if "zwave" in SOURCES' in MAIN
    assert "zwave.ZwaveSource(tracker, home_assistant._ws_connect, stop_event)" in MAIN
