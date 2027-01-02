"""Every network Shepherd can read, described once: its name, protocol, whether it comes through Home
Assistant and which health checks can never fire for it.

A network's instance is its Zigbee2MQTT base topic, or the registry key for a source read through Home
Assistant ("zha", "matter"). Every base topic is the "z2m" source."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

# Checks on Matter's Thread networks (thread.py): only the Matter source can fire them.
THREAD_CHECKS = frozenset({"thread_split", "thread_mesh_pieces", "thread_single_border_router"})
# Checks on a Zigbee network's radio channel and its adapter: only Zigbee2MQTT and ZHA networks have them.
ZIGBEE_CHANNEL_CHECKS = frozenset(
    {"channel_overlap", "coordinator_hot", "adapter_restarts", "adapter_dropping", "adapter_wifi"}
)

# Checks on Bluetooth receivers and the receivers that hear a device: only the Bluetooth source fires them.
BLUETOOTH_CHECKS = frozenset({"receiver_offline", "receiver_full", "single_receiver"})

# Checks on what a device measures. Zigbee2MQTT sends the readings; ZHA's come from its Home Assistant
# entities (zha_readings.py). Nothing reads them for the other sources.
READING_CHECKS = frozenset({"frozen", "stuck_measurement", "impossible_reading", "sensor_disagree", "cold_storage"})

# Checks that need what a source read through Home Assistant doesn't provide (readings, firmware, bindings,
# commands, Zigbee2MQTT's own settings and health, the broker). They can never fire, so Settings doesn't
# list them.
HA_UNUSED_CHECKS = frozenset(
    {
        "silent",
        "unidentified",
        "update",
        "restart_required",
        "pairing_open",
        "chatty",
        "binding_lost",
        "binding_removed_target",
        "slow_router",
        "slow_commands",
        "missed_commands",
        "z2m_memory",
        "upgrade_worse",
        "router_missing",
        "group_missed",
        "custom_code",
        "group_member_offline",
        "replacement_silent",
        "reporting_config",
        "payload_changed",
        "firmware_note",
        "stale_retained",
        "retained_command",
        "availability_mismatch",
        "interview_failed",
        "reboots",
        "reconnects",
        "zwave_dropped",
        "left_open",
        "motion_blind",
        "settings_drift",
        "appliance_power",
        "stand_in",
    }
    | READING_CHECKS
    | THREAD_CHECKS
    | BLUETOOTH_CHECKS
)
# ZHA's firmware comes from its update entities (zha_firmware.py). Lost adapter connections can't be told
# from restarts of Home Assistant there.
ZHA_UNUSED_CHECKS = (
    (HA_UNUSED_CHECKS | {"adapter_dropping"}) - READING_CHECKS - {"group_member_offline", "update", "firmware_note"}
)

# Wi-Fi devices are read from Home Assistant's entities: no Zigbee links, routing, bindings,
# reporting setup, commands or Zigbee2MQTT. They do report firmware updates.
WIFI_UNUSED_CHECKS = (
    HA_UNUSED_CHECKS
    | {
        "lqi_stuck",
        "signal_dip",
        "binding_lost",
        "binding_removed_target",
        "single_point",
        "ghost_router",
        "router_filling",
        "router_hopping",
        "slow_router",
        "slow_commands",
        "missed_commands",
        "coordinator_backup",
        "z2m_memory",
        "reporting_config",
        "payload_changed",
        "stale_retained",
        "retained_command",
        "availability_mismatch",
        "pairing_open",
        "interview_failed",
        "joined",
        "left",
        "group_member_offline",
        "unidentified",
        "restart_required",
        "chatty",
        "frozen",
        "impossible_reading",
    }
    | ZIGBEE_CHANNEL_CHECKS
) - {"update", "reboots", "reconnects"}

# Z-Wave nodes are read from Home Assistant's Z-Wave JS integration: no Zigbee links, bindings, reporting
# setup or Zigbee2MQTT, and no restart counter. They do report firmware updates and dropped commands,
# and a node included in or excluded from the network counts as joined or left.
ZWAVE_UNUSED_CHECKS = (WIFI_UNUSED_CHECKS | {"reboots", "reconnects"}) - {"zwave_dropped", "joined", "left"}

# Bluetooth devices are read like Wi-Fi ones, with no restarts or rejoins: they have their receivers'
# checks instead. Their firmware updates come from update entities.
BLUETOOTH_UNUSED_CHECKS = (WIFI_UNUSED_CHECKS | {"reboots", "reconnects"}) - BLUETOOTH_CHECKS

# Devices behind a Philips Hue bridge or a deCONZ gateway (hub_devices.py): Home Assistant gives neither
# signal nor firmware updates, and says when a value changed, not when the device was heard.
HUB_UNUSED_CHECKS = WIFI_UNUSED_CHECKS | {"update", "reboots", "reconnects", "late", "weak_signal", "signal_drop"}

# What the user picked from Home Assistant (picked.py): the same, any kind of device.
PICKED_UNUSED_CHECKS = HUB_UNUSED_CHECKS


@dataclass(frozen=True)
class Source:
    key: str
    label: str
    protocol: str  # "zigbee", or the key of a source that is its own protocol
    via_ha: bool
    unused_checks: frozenset[str]
    hub: bool = False  # read by hub_devices.py


REGISTRY: dict[str, Source] = {
    "z2m": Source(
        "z2m",
        "Zigbee2MQTT",
        "zigbee",
        False,
        frozenset({"reboots", "reconnects", "zwave_dropped"}) | THREAD_CHECKS | BLUETOOTH_CHECKS,
    ),
    "zha": Source("zha", "ZHA", "zigbee", True, ZHA_UNUSED_CHECKS),
    # Matter is read through Home Assistant like ZHA, so the Zigbee2MQTT-only checks can't fire either.
    "matter": Source(
        "matter",
        "Matter",
        "matter",
        True,
        (HA_UNUSED_CHECKS - THREAD_CHECKS) | ZIGBEE_CHANNEL_CHECKS | {"ghost_router", "coordinator_backup"},
    ),
    "wifi": Source("wifi", "Wi-Fi", "wifi", True, WIFI_UNUSED_CHECKS),
    "zwave": Source("zwave", "Z-Wave", "zwave", True, ZWAVE_UNUSED_CHECKS),
    "bluetooth": Source("bluetooth", "Bluetooth", "bluetooth", True, BLUETOOTH_UNUSED_CHECKS),
    "hue": Source("hue", "Philips Hue", "hue", True, HUB_UNUSED_CHECKS, hub=True),
    "deconz": Source("deconz", "deCONZ", "deconz", True, HUB_UNUSED_CHECKS, hub=True),
    "picked": Source("picked", "Picked devices", "picked", True, PICKED_UNUSED_CHECKS),
}

# The instances read through Home Assistant rather than over MQTT.
HA_INSTANCES: tuple[str, ...] = tuple(key for key, source in REGISTRY.items() if source.via_ha)

# Short names used in event text for the stack a device list comes from.
_LIST_LABELS = {"z2m": "Z2M", "picked": "picked"}


def stack_of(instance: Any) -> str:
    """The registry key for a network: its own key when read through Home Assistant, else "z2m"."""
    return instance if instance in REGISTRY and instance != "z2m" else "z2m"


def via_ha(instance: Any) -> bool:
    return REGISTRY[stack_of(instance)].via_ha


def is_hub(instance: Any) -> bool:
    return REGISTRY[stack_of(instance)].hub


def can_fire(check: str, instance: Any) -> bool:
    """Whether a network's source gives what a check needs."""
    return check not in REGISTRY[stack_of(instance)].unused_checks


def protocol_of(instance: Any) -> str:
    return REGISTRY[stack_of(instance)].protocol


def label(instance: Any) -> str:
    """A network's name for people: "Main" for the default base topic, the source's name for one read
    through Home Assistant, the capitalised base topic otherwise."""
    stack = stack_of(instance)
    if stack != "z2m":
        return REGISTRY[stack].label
    if instance == "zigbee2mqtt":
        return "Main"
    return str(instance).replace("zigbee2mqtt_", "").replace("_", " ").capitalize()


def list_label(instance: Any) -> str:
    """Short name of the stack whose device list a network comes from, for event text."""
    stack = stack_of(instance)
    return _LIST_LABELS.get(stack, REGISTRY[stack].label)


def usable_checks(checks: list, enabled: set[str]) -> list:
    """The checks at least one enabled source can fire, from health.CHECKS."""
    if not enabled:
        enabled = {"zha"}  # nothing switched on: as before the registry, list what ZHA could fire
    return [check for check in checks if any(check[0] not in REGISTRY[s].unused_checks for s in enabled)]
