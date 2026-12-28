"""Publishes per-device entities to Home Assistant via MQTT discovery.

Entities attach to the device Zigbee2MQTT already created (shared identifier
"zigbee2mqtt_<ieee>"), so they show up on that device's page in HA. They also
carry the device's name, so the device is still named when Zigbee2MQTT's own
HA discovery is off.
"""

from __future__ import annotations

import json
import logging
import re
import threading
import time
from collections.abc import Callable

import sources
import stand_in

_LOGGER = logging.getLogger("z2m_tracker")

PREFIX = "homeassistant"
BASE = "z2m_tracker"
AVAILABILITY = f"{BASE}/status"
# The app says "online" on the status topic again this often, so Home Assistant can tell a live app
# from a retained message left by one that died without the broker noticing.
HEARTBEAT_SECONDS = 60
# Home Assistant marks "Shepherd running" unavailable after this long without one.
HEARTBEAT_EXPIRE = 300
# A stand-in pair's entity: homeassistant/<component>/z2m_tracker/pair_<id>/config.
PAIR_CONFIG = re.compile(rf"^{PREFIX}/[a-z_]+/{BASE}/pair_([0-9a-f]+)/config$")
RUNNING_TOPIC = f"{PREFIX}/binary_sensor/{BASE}/app_running/config"


def heartbeat_due(last: float, now: float, connected: bool) -> bool:
    """Whether to say "online" again: connected, and a full interval since the last one (or a clock set back)."""
    return connected and not 0 <= now - last < HEARTBEAT_SECONDS


def running_entity(version: str) -> dict:
    """The "Shepherd running" binary sensor, on a device of the app's own.

    It reads the status topic as its state rather than as its availability: off the moment the broker
    sends the last will or the app stops cleanly, and unavailable when no "online" came for 5 minutes
    (the app hangs, or dies with the broker). An automation in Home Assistant can then tell you."""
    return {
        "device": {
            "identifiers": [f"{BASE}_app"],
            "name": "Shepherd app",
            "manufacturer": "Shepherd",
            "model": "App",
            "sw_version": version,
        },
        "origin": {"name": "Shepherd", "sw_version": version},
        "unique_id": f"{BASE}_app_running",
        # The same fixed prefix as the integration's sensors, so the ID in the docs fits every install.
        # Not "..._running": Home Assistant's Supervisor integration names its own sensor for the app that.
        "default_entity_id": "binary_sensor.z2m_device_tracker_app_running",
        "name": "Running",
        "device_class": "running",
        "entity_category": "diagnostic",
        "state_topic": AVAILABILITY,
        "payload_on": "online",
        "payload_off": "offline",
        "expire_after": HEARTBEAT_EXPIRE,
    }


def pair_topic(pair_id: str) -> str:
    return f"{BASE}/pair/{pair_id}"


class Discovery:
    def __init__(self, tracker, version: str, enabled: bool) -> None:
        self.tracker = tracker
        self.version = version
        self.enabled = enabled
        self.publish: Callable[[str, str, bool], None] | None = None
        # Tells whether the broker is connected; None when nobody said (always publish).
        self.connected: Callable[[], bool] | None = None
        self.lock = threading.Lock()
        self._configs: dict[str, str] = {}
        self._states: dict[str, str] = {}
        # Stand-in pair id -> its state message as last published. Guarded by the tracker's lock.
        self._pair_states: dict[str, str] = {}

    # ------------------------------------------------------------- building

    def _entities(self, record: dict, summary: dict, issues: list[dict]) -> dict[str, dict]:
        ieee = record["ieee"]
        state_topic = f"{BASE}/{ieee}"
        # Same name Zigbee2MQTT gives the device. Without one HA creates a nameless device and names it
        # and every entity after the MQTT broker. A device seen only in a join event has no friendly name
        # yet; Zigbee2MQTT will call it by its address, so use that.
        device = {"identifiers": [f"zigbee2mqtt_{ieee}"], "name": record.get("friendly_name") or ieee}
        base = {
            "availability_topic": AVAILABILITY,
            "device": device,
            "origin": {"name": "Shepherd", "sw_version": self.version},
        }

        def entity(component: str, key: str, config: dict) -> tuple[str, dict]:
            payload = {**base, "unique_id": f"z2m_tracker_{ieee}_{key}", **config}
            return f"{PREFIX}/{component}/{BASE}/{ieee}_{key}/config", payload

        out: dict[str, dict] = {}
        topic, cfg = entity(
            "binary_sensor",
            "attention",
            {
                "name": "Needs attention",
                "device_class": "problem",
                "state_topic": state_topic,
                "value_template": "{{ 'ON' if value_json.attention else 'OFF' }}",
                "json_attributes_topic": state_topic,
                "json_attributes_template": "{{ {'issues': value_json.issues} | tojson }}",
            },
        )
        out[topic] = cfg
        if record.get("readings"):
            topic, cfg = entity(
                "binary_sensor",
                "frozen",
                {
                    "name": "Reading frozen",
                    "device_class": "problem",
                    "icon": "mdi:snowflake-alert",
                    "state_topic": state_topic,
                    "value_template": "{{ 'ON' if value_json.frozen else 'OFF' }}",
                },
            )
            out[topic] = cfg
        topic, cfg = entity(
            "button",
            "reconfigure",
            {
                "name": "Reconfigure",
                "icon": "mdi:refresh",
                "entity_category": "config",
                "command_topic": f"{BASE}/{ieee}/reconfigure",
                "payload_press": "PRESS",
            },
        )
        out[topic] = cfg
        topic, cfg = entity(
            "sensor",
            "lqi_24h",
            {
                "name": "Signal (24 h avg)",
                "icon": "mdi:signal",
                "state_class": "measurement",
                "entity_category": "diagnostic",
                "enabled_by_default": False,
                "state_topic": state_topic,
                "value_template": "{{ value_json.lqi_24h }}",
            },
        )
        out[topic] = cfg
        topic, cfg = entity(
            "sensor",
            "uptime_30d",
            {
                "name": "Uptime (30 days)",
                "icon": "mdi:percent-circle-outline",
                "unit_of_measurement": "%",
                "state_class": "measurement",
                "entity_category": "diagnostic",
                "enabled_by_default": False,
                "state_topic": state_topic,
                "value_template": "{{ value_json.uptime_30d }}",
            },
        )
        out[topic] = cfg
        if record.get("power_source") == "Battery" or isinstance(record.get("battery"), (int, float)):
            topic, cfg = entity(
                "sensor",
                "battery_days",
                {
                    "name": "Battery days left",
                    "icon": "mdi:battery-clock",
                    "device_class": "duration",
                    "unit_of_measurement": "d",
                    "state_class": "measurement",
                    "entity_category": "diagnostic",
                    "enabled_by_default": False,
                    "state_topic": state_topic,
                    "value_template": "{{ value_json.battery_days }}",
                },
            )
            out[topic] = cfg
        if self.tracker.is_battery_device(record):
            topic, cfg = entity(
                "button",
                "battery_replaced",
                {
                    "name": "Battery replaced",
                    "icon": "mdi:battery-sync",
                    "entity_category": "config",
                    "command_topic": f"{BASE}/{ieee}/battery_replaced",
                    "payload_press": "PRESS",
                },
            )
            out[topic] = cfg
            topic, cfg = entity(
                "sensor",
                "battery_last_replaced",
                {
                    "name": "Battery last replaced",
                    "icon": "mdi:battery-clock-outline",
                    "device_class": "date",
                    "entity_category": "diagnostic",
                    "state_topic": state_topic,
                    "value_template": "{{ value_json.battery_replaced }}",
                },
            )
            out[topic] = cfg
            topic, cfg = entity(
                "sensor",
                "battery_kind",
                {
                    "name": "Battery type",
                    "icon": "mdi:battery-unknown",
                    "entity_category": "diagnostic",
                    "enabled_by_default": False,
                    "state_topic": state_topic,
                    "value_template": "{{ value_json.battery_type }}",
                },
            )
            out[topic] = cfg
        if record.get("type") == "EndDevice":
            topic, cfg = entity(
                "sensor",
                "parent",
                {
                    "name": "Connected via",
                    "icon": "mdi:router-wireless",
                    "entity_category": "diagnostic",
                    "enabled_by_default": False,
                    "state_topic": state_topic,
                    "value_template": "{{ value_json.parent }}",
                },
            )
            out[topic] = cfg
        return out

    def _state(self, record: dict, summary: dict, issues: list[dict]) -> dict:
        names = {}
        battery = self.tracker.battery_summary(record) if self.tracker.is_battery_device(record) else {}
        parent = (record.get("routing") or {}).get("parent") or {}
        if parent.get("ieee"):
            other = self.tracker.data["devices"].get(parent["ieee"])
            names["parent"] = (other and (other.get("friendly_name") or other["ieee"])) or parent["ieee"]
        return {
            "attention": any(issue["severity"] == "warning" for issue in issues),
            "frozen": any(issue["kind"] == "frozen" for issue in issues),
            "issues": [f"{issue['label']}: {issue['detail']}" for issue in issues],
            "lqi_24h": summary.get("lqi_24h"),
            "uptime_30d": record.get("_uptime"),
            "battery_days": summary.get("battery_estimate_days"),
            "parent": names.get("parent"),
            "battery_replaced": battery.get("last_replaced"),
            "battery_type": battery.get("label") or None,
        }

    def _network(self, bt: str) -> tuple[dict[str, dict], str]:
        """The mesh score sensor of one network, on a device named after its base topic, and its state topic.

        Named that way, HA gives it the entity ID sensor.<base_topic>_mesh_score."""
        slug = re.sub(r"[^A-Za-z0-9_]", "_", bt)
        state_topic = f"{BASE}/network/{slug}"
        payload = {
            "availability_topic": AVAILABILITY,
            "device": {
                "identifiers": [f"z2m_tracker_network_{slug}"],
                "name": bt,
                "manufacturer": "Shepherd",
                "model": "Zigbee network",
            },
            "origin": {"name": "Shepherd", "sw_version": self.version},
            "unique_id": f"z2m_tracker_network_{slug}_mesh_score",
            "name": "Mesh score",
            "icon": "mdi:hexagon-multiple-outline",
            "state_class": "measurement",
            "state_topic": state_topic,
            "value_template": "{{ value_json.score }}",
            "json_attributes_topic": state_topic,
            "json_attributes_template": "{{ value_json.parts | tojson }}",
        }
        return {f"{PREFIX}/sensor/{BASE}/network_{slug}_mesh_score/config": payload}, state_topic

    @staticmethod
    def _network_state(mesh: dict) -> dict:
        week = mesh.get("week") or {}
        return {
            "score": mesh["score"],
            "parts": {
                "devices_online": mesh.get("online"),
                "devices": mesh.get("total"),
                "average_link_quality": mesh.get("lqi"),
                "devices_with_backup_route": mesh.get("backup"),
                "devices_in_routing_scan": mesh.get("backup_of"),
                "open_problems": mesh.get("problems"),
                "score_a_week_ago": week.get("score"),
            },
        }

    def _pair(self, pair: dict) -> tuple[str, dict]:
        """The entity of a stand-in pair (stand_in.py), on a device of its own: it outlives either sensor.

        MQTT rather than the integration, so a reading goes on the moment it arrives, and the entity is
        there without the integration too."""
        kind, topic = stand_in.KINDS[pair["kind"]], pair_topic(pair["id"])
        binary = stand_in.is_binary(pair["kind"])
        payload = {
            "availability": [
                {"topic": AVAILABILITY},
                {"topic": topic, "value_template": "{{ value_json.available }}"},
            ],
            "availability_mode": "all",
            "device": {
                "identifiers": [f"z2m_tracker_pair_{pair['id']}"],
                "name": pair["name"],
                "manufacturer": "Shepherd",
                "model": "Sensor with stand-in",
            },
            "origin": {"name": "Shepherd", "sw_version": self.version},
            "unique_id": f"z2m_tracker_pair_{pair['id']}",
            # The device's main feature: the entity takes the device's name.
            "name": None,
            "device_class": kind.device_class,
            "state_topic": topic,
            "value_template": "{{ value_json.state }}",
            "json_attributes_topic": topic,
            "json_attributes_template": "{{ value_json.attributes | tojson }}",
        }
        if not binary:
            payload |= {"state_class": "measurement", "unit_of_measurement": pair["unit"]}
        component = "binary_sensor" if binary else "sensor"
        return f"{PREFIX}/{component}/{BASE}/pair_{pair['id']}/config", payload

    def push_stand_ins(self, force: bool = False) -> None:
        """Publish what changed for the stand-in pairs. The tracker calls this while it handles a message, so
        a motion goes straight on. All under the tracker's lock: an older state can't overtake a newer one."""
        if not self.publish or (self.connected is not None and not self.connected()):
            return
        with self.tracker.lock:
            pairs = self.enabled and self.tracker.data.get("stand_ins")
            states = {
                pair["id"]: json.dumps(state, separators=(",", ":"))
                for pair, state in (self.tracker.stand_in_entities() if pairs else [])
            }
            for pair_id, payload in states.items():
                if force or self._pair_states.get(pair_id) != payload:
                    self.publish(pair_topic(pair_id), payload, True)
            for pair_id in set(self._pair_states) - set(states):
                self.publish(pair_topic(pair_id), "", True)
            self._pair_states = states

    # ------------------------------------------------------------- syncing

    def cleanup_topics(self) -> list[str]:
        """Every retained topic this app may have left on the broker: the entity configs it last
        published, and the state topics of its devices and networks. For removing them all when the
        app stops using MQTT (ZHA). Empty when there are no entity configs to remove."""
        with self.tracker.lock:
            configs = list(self.tracker.data.get("discovery_topics") or [])
            if not configs:
                return []
            states = [f"{BASE}/{ieee}" for ieee in self.tracker.data["devices"]]
            networks = {r.get("instance") for r in self.tracker.data["devices"].values()}
            networks |= set(self.tracker.data.get("bridges") or {})
        states += [pair_topic(m[1]) for m in map(PAIR_CONFIG.match, configs) if m]
        for bt in sorted(n for n in networks if isinstance(n, str) and n):
            states.append(f"{BASE}/network/{re.sub(r'[^A-Za-z0-9_]', '_', bt)}")
        return configs + states

    def sync(self, force: bool = False) -> None:
        # Nothing is sent while the broker is away (it would only queue up): the connect that follows
        # publishes everything again.
        if not self.publish or (self.connected is not None and not self.connected()):
            return
        from health import uptime

        self.tracker.flush_health()
        now = time.time()
        desired: dict[str, str] = {}
        states: dict[str, str] = {}
        with self.tracker.lock:
            issues_by_device: dict[str, list[dict]] = {}
            for issue in self.tracker.issues:
                issues_by_device.setdefault(issue["ieee"], []).append(issue)
            if self.enabled:
                desired[RUNNING_TOPIC] = json.dumps(running_entity(self.version), separators=(",", ":"))
                for record in self.tracker.data["devices"].values():
                    if record.get("status") != "active" or record.get("type") == "Coordinator":
                        continue
                    # A device of a network the app doesn't listen to (the other Zigbee stack, a base
                    # topic that was removed) gets no entities: it would be a second device in HA.
                    if self.tracker.is_frozen(record):
                        continue
                    # A ZHA device read next to Zigbee2MQTT gets none either: the entities attach to
                    # a Zigbee2MQTT device in HA (zigbee2mqtt_<ieee>), which a ZHA device doesn't have.
                    if sources.via_ha(record.get("instance")):
                        continue
                    summary = self.tracker.summary(record["ieee"], now)
                    issues = issues_by_device.get(record["ieee"], [])
                    for topic, cfg in self._entities(record, summary, issues).items():
                        desired[topic] = json.dumps(cfg, separators=(",", ":"))
                    record_for_state = dict(record, _uptime=uptime(record, now))
                    states[f"{BASE}/{record['ieee']}"] = json.dumps(
                        self._state(record_for_state, summary, issues), separators=(",", ":")
                    )
                for bt, mesh in self.tracker.mesh.items():
                    configs, state_topic = self._network(bt)
                    for topic, cfg in configs.items():
                        desired[topic] = json.dumps(cfg, separators=(",", ":"))
                    states[state_topic] = json.dumps(self._network_state(mesh), separators=(",", ":"))
                for pair in self.tracker.data.get("stand_ins") or []:
                    topic, cfg = self._pair(pair)
                    desired[topic] = json.dumps(cfg, separators=(",", ":"))
            previous_topics = set(self.tracker.data.get("discovery_topics") or [])

        with self.lock:
            stale = (set(self._configs) | previous_topics) - set(desired)
            for topic in stale:
                self.publish(topic, "", True)
                self._configs.pop(topic, None)
                pair = PAIR_CONFIG.match(topic)
                if pair:
                    # Also when it was deleted before a restart or while the broker was away.
                    self.publish(pair_topic(pair[1]), "", True)
            for topic, payload in desired.items():
                if force or self._configs.get(topic) != payload:
                    self.publish(topic, payload, True)
                    self._configs[topic] = payload
            for topic, payload in states.items():
                if force or self._states.get(topic) != payload:
                    self.publish(topic, payload, True)
                    self._states[topic] = payload
            for topic in set(self._states) - set(states):
                self.publish(topic, "", True)
                self._states.pop(topic, None)
        self.push_stand_ins(force)

        with self.tracker.lock:
            if sorted(desired) != sorted(previous_topics):
                self.tracker.data["discovery_topics"] = sorted(desired)
                self.tracker.dirty = True
        if stale or force:
            _LOGGER.info("HA entities: %d published, %d removed", len(desired), len(stale))
