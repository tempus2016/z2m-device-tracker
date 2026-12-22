"""Is Shepherd itself running: the MQTT heartbeat and "Running" sensor of the app, and the
integration's "has the app answered lately" decision."""

from __future__ import annotations

import importlib.util
import json
import threading
import types
from pathlib import Path

import discovery
from discovery import AVAILABILITY, HEARTBEAT_EXPIRE, HEARTBEAT_SECONDS, RUNNING_TOPIC, Discovery

ROOT = Path(__file__).parent.parent


def test_running_sensor_reads_the_status_topic_and_expires():
    cfg = discovery.running_entity("9.9.9")
    assert cfg["state_topic"] == AVAILABILITY == "z2m_tracker/status"
    # The payloads main.py publishes on connect, as the last will and on a clean stop.
    assert (cfg["payload_on"], cfg["payload_off"]) == ("online", "offline")
    assert cfg["device_class"] == "running"
    assert cfg["expire_after"] == HEARTBEAT_EXPIRE == 300
    # Several heartbeats fit in the expiry, so one lost message doesn't flip the sensor.
    assert HEARTBEAT_SECONDS * 3 <= HEARTBEAT_EXPIRE
    # Tied to availability it could only ever be on or unavailable, and off_delay would turn a live app off.
    assert not {"availability_topic", "availability", "off_delay"} & set(cfg)
    assert cfg["default_entity_id"] == "binary_sensor.z2m_device_tracker_app_running"
    assert cfg["unique_id"] == "z2m_tracker_app_running"
    assert cfg["device"]["identifiers"] == ["z2m_tracker_app"] and cfg["device"]["name"] == "Shepherd app"
    assert cfg["device"]["sw_version"] == "9.9.9"
    assert RUNNING_TOPIC == "homeassistant/binary_sensor/z2m_tracker/app_running/config"


def test_heartbeat_due():
    assert discovery.heartbeat_due(0.0, 1000.0, True)
    assert not discovery.heartbeat_due(1000.0, 1059.0, True)
    assert discovery.heartbeat_due(1000.0, 1060.0, True)
    # Not while the broker is away: it would only queue up, and the connect says "online" anyway.
    assert not discovery.heartbeat_due(0.0, 1000.0, False)
    # The clock was set back: don't go silent until it catches up.
    assert discovery.heartbeat_due(1000.0, 400.0, True)


def _discovery(enabled: bool, previous: list[str]) -> tuple[Discovery, list[tuple[str, str, bool]], dict]:
    data = {"devices": {}, "discovery_topics": list(previous)}
    tracker = types.SimpleNamespace(
        lock=threading.RLock(), data=data, issues=[], mesh={}, dirty=False, flush_health=lambda: None
    )
    disco = Discovery(tracker, "9.9.9", enabled)
    sent: list[tuple[str, str, bool]] = []
    disco.publish = lambda topic, payload, retain: sent.append((topic, payload, retain))
    return disco, sent, data


def test_sync_publishes_the_running_sensor_and_remembers_it_for_cleanup():
    disco, sent, data = _discovery(True, [])
    disco.sync()
    assert [(topic, retain) for topic, _payload, retain in sent] == [(RUNNING_TOPIC, True)]
    assert json.loads(sent[0][1]) == discovery.running_entity("9.9.9")
    # Stored, so ZHA-only mode and "entities off" know to remove it.
    assert data["discovery_topics"] == [RUNNING_TOPIC]
    assert disco.cleanup_topics() == [RUNNING_TOPIC]
    # Unchanged: not sent again.
    disco.sync()
    assert len(sent) == 1


def test_entities_turned_off_removes_the_running_sensor():
    disco, sent, data = _discovery(False, [RUNNING_TOPIC])
    disco.sync()
    assert sent == [(RUNNING_TOPIC, "", True)]
    assert data["discovery_topics"] == []


def _const():
    """The integration's const.py, loaded without Home Assistant."""
    spec = importlib.util.spec_from_file_location(
        "z2mt_watchdog_const", ROOT / "custom_components" / "z2m_tracker" / "const.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_app_connected():
    const = _const()
    assert const.CONNECTED_LIMIT == 300
    # Never answered (wrong address, app down at start): not connected.
    assert not const.app_connected(None, 5000.0)
    assert const.app_connected(5000.0, 5000.0)
    # An app update or restart of a few minutes stays "connected".
    assert const.app_connected(5000.0, 5299.0)
    assert not const.app_connected(5000.0, 5300.0)
    assert not const.app_connected(5000.0, 9000.0)
    assert const.app_connected(5000.0, 5050.0, limit=60) and not const.app_connected(5000.0, 5060.0, limit=60)


def test_main_sends_the_heartbeat_and_keeps_the_last_will():
    source = (ROOT / "z2m_tracker" / "app" / "main.py").read_text(encoding="utf-8")
    assert 'client.will_set(AVAILABILITY, "offline", qos=1, retain=True)' in source
    assert "heartbeat_due(last_heartbeat, now, mqtt_status.connected)" in source
    mqtt = (ROOT / "z2m_tracker" / "app" / "app_mqtt.py").read_text(encoding="utf-8")
    assert (source + mqtt).count('publish(AVAILABILITY, "online", qos=1, retain=True)') == 2
