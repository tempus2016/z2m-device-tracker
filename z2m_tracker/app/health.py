"""Health checks: turns a device record + metrics into a list of issues."""

from __future__ import annotations

import math
import re
from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any

import battery_trust
import bluetooth as bt_source
import sources
import wifi_detail
import zwave
from appliance_power import PROBLEMS as APPLIANCE_PROBLEMS
from appliance_power import SERIOUS as APPLIANCE_SERIOUS
from cold_watch import SILENT_HOURS, degrees, step
from incidents import POWER_MIN_DEVICES, POWER_WINDOW, is_battery, is_mains
from metrics import CMD_MIN, CMD_SLOW_FLOOR_MS, STUCK_SECONDS
from odd_readings import issue as odd_reading_issue
from payload_keys import SHOW_DAYS as PAYLOAD_SHOW_DAYS
from reporting import audit as reporting_audit
from reporting import findings as reporting_findings
from reporting import sending as reporting_sending
from reporting import summary_text as reporting_summary
from router_load import LIMIT_MAX, LIMIT_MIN
from storage import is_resting
from stuck import DEFAULT_DAYS as STUCK_DEFAULT_DAYS
from stuck import stuck as stuck_readings

WARNING = "warning"
INFO = "info"

# Issue kinds that notify by default; every other kind only shows in the UI until enabled.
# Keep in step with the notify_checks default in config.yaml.
ALERT_KINDS = {
    "offline",
    "frozen",
    "battery_low",
    "weak_signal",
    "silent",
    "late",
    "unidentified",
    "network_offline",
    "pairing_open",
    "stuck_measurement",
}
# Checks added to notify_checks after release. Existing installs get each one switched on once at
# upgrade (their saved list predates it); removing it in Settings afterwards sticks.
NEW_NOTIFY_KINDS = ("late", "pairing_open", "stuck_measurement")

FLAP_OUTAGES = 4
FLAP_LEAVES = 2
BINDING_GRACE_SECONDS = 600
DEFAULT_CHATTY_PER_HOUR = 1200
DEFAULT_WEAK_LQI = 30
# Shortest per-device "should report at least every" interval, and the longest (7 days).
REPORT_EVERY_MIN = 30
REPORT_EVERY_MAX = 7 * 86400
# After a router comes back, the devices behind it get this long to rejoin before they alert on their own.
ROUTER_BACK_GRACE = 300
# Router hopping: an end device whose parent changes this many times across the routing scans of the last HOP_DAYS.
HOP_CHANGES = 3
HOP_DAYS = 7
DEFAULT_CRITICAL_OFFLINE_MINUTES = 5
# Availability mismatch: "offline" while this many live messages arrived within MISMATCH_WINDOW, after
# being offline for at least MISMATCH_SETTLE (Zigbee2MQTT itself flips a device back online within
# seconds of a message, so a short overlap is just the change arriving).
MISMATCH_MESSAGES = 3
MISMATCH_WINDOW = 600
MISMATCH_SETTLE = 300
# "online" with no message for at least this long, and at least MISMATCH_GAPS of the device's usual gap.
MISMATCH_QUIET = 6 * 3600
MISMATCH_GAPS = 10

# A device that replaced another (Replace wizard) and has sent nothing since alerts after this long:
# mains devices report at once, battery ones may sleep until their next check-in. Watched for 2 days.
REPLACED_WAIT = 600
REPLACED_WAIT_BATTERY = 4 * 3600
REPLACED_WATCH = 2 * 86400

# Everything the Settings page can switch: (key, label, description, is_event)
CHECKS = [
    (
        "offline",
        "Offline",
        "Zigbee2MQTT has marked the device unavailable, and it stays that way for longer than the offline alert delay.",
        False,
    ),
    ("silent", "Not heard from", "No messages for 2 days from a device without availability reporting.", False),
    (
        "late",
        "Stopped reporting",
        "No messages for longer than the device's reporting profile allows, chosen on the device's page or by its type's default.",
        False,
    ),
    (
        "frozen",
        "Reading not changing",
        "Temperature, humidity, pressure or air quality hasn't changed while the device keeps reporting.",
        False,
    ),
    (
        "stuck_measurement",
        "Measurement stuck",
        "Power, energy, current, voltage or temperature that used to change has read the same value for days "
        "while the device keeps reporting. Power only counts while the outlet is switched on.",
        False,
    ),
    (
        "impossible_reading",
        "Impossible reading",
        "A temperature outside the limits set in Settings, humidity or battery outside 0-100%, or humidity stuck at 0 or 100% for longer than the set hours.",
        False,
    ),
    (
        "battery_low",
        "Low battery",
        "Battery at or below the battery threshold, or the device reports low battery. For a device whose "
        "level can't be trusted: under 14 days left, going by how long its last battery lasted.",
        False,
    ),
    ("battery_soon", "Battery running down", "Battery expected to reach 10% within 45 days.", False),
    (
        "weak_signal",
        "Weak signal",
        "Average link quality over the last 24 hours below the weak signal threshold.",
        False,
    ),
    ("signal_drop", "Signal dropping", "Link quality today is well below the previous week.", False),
    (
        "lqi_stuck",
        "Link quality stuck",
        "The same link quality on every report for two days, on a device whose reading used to vary.",
        False,
    ),
    ("unidentified", "Never identified", "A device joined but its interview never completed.", False),
    ("update", "Firmware update available", "Zigbee2MQTT reports a firmware update is available.", False),
    (
        "replacement",
        "Possible replacement",
        "An active device has the same name as a removed one, or a new device is the same model as one that went offline or was removed.",
        False,
    ),
    (
        "network_offline",
        "Network offline",
        "The Zigbee network or its coordinator stops responding for 2 minutes.",
        False,
    ),
    ("restart_required", "Restart needed", "Zigbee2MQTT says it needs a restart to apply settings.", False),
    (
        "pairing_open",
        "Pairing left open",
        "Pairing (permit join) stays open for 10 minutes, or something other than Shepherd opened it.",
        False,
    ),
    (
        "flapping",
        "Keeps dropping out",
        "Drops offline 4 or more times in 24 hours, or leaves the network twice, even if each drop is short.",
        False,
    ),
    (
        "chatty",
        "Chatty device",
        "Sends more messages an hour than the chatty threshold, or 5 times its usual rate. Floods the mesh for everyone.",
        False,
    ),
    (
        "battery_drain",
        "Battery draining fast",
        "Battery fell at least 3 times faster over the last 14 days than its usual rate. Often a weak link to its router.",
        False,
    ),
    (
        "binding_lost",
        "Binding lost",
        "A binding (device to device, group or coordinator reporting) disappeared and hasn't come back after 10 minutes.",
        False,
    ),
    (
        "binding_removed_target",
        "Bound to a removed device",
        "A binding still points at a device that was removed from Zigbee2MQTT. It takes a slot in the device's binding table and sends commands to nobody.",
        False,
    ),
    (
        "single_point",
        "Single point of failure",
        "A router that is the only path to the coordinator for other routers in the last routing scan.",
        False,
    ),
    (
        "ghost_router",
        "Ghost router",
        "A router that is not in the device list shows as a neighbour of your devices in 2 routing scans in a row. "
        "Usually a router that was removed but is still plugged in and relaying. One per router.",
        False,
    ),
    (
        "router_filling",
        "Router filling up",
        "A router or coordinator that carries nearly as many end devices as its limit, or will within about 30 days at the current pace. The limit is a guide until you set your own on the device's page.",
        False,
    ),
    (
        "router_hopping",
        "Changes router often",
        "An end device whose parent router changed 3 or more times in the routing scans of the last 7 days. Usually a weak link or a router that keeps dropping.",
        False,
    ),
    (
        "slow_router",
        "Router getting slower",
        "A router's nightly reply time over the last 3 days is more than 3 times its usual and above 150 ms.",
        False,
    ),
    (
        "slow_commands",
        "Slow to respond",
        "Commands to the device (from Home Assistant or automations) take more than 1 s to answer over the last 24 hours, or 3 times longer than its usual. Needs at least 10 commands.",
        False,
    ),
    (
        "missed_commands",
        "Misses commands",
        "At least 20% of the commands sent to the device over the last 24 hours got no reply within 10 s. Needs at least 10 commands.",
        False,
    ),
    (
        "coordinator_backup",
        "Coordinator backup",
        "Zigbee2MQTT's coordinator_backup.json is missing, more than 3 days old, or doesn't match the running network. "
        "With ZHA: it has no backup, or none from the last 3 days.",
        False,
    ),
    (
        "coordinator_hot",
        "Coordinator running hot",
        "The coordinator's temperature has stayed at or above the limit set in Settings (70 °C) for 3 hours. "
        "Needs a coordinator with a temperature sensor in Home Assistant, such as an SMLIGHT SLZB-06.",
        False,
    ),
    (
        "adapter_restarts",
        "Adapter keeps restarting",
        "The network adapter restarted 3 times or more in 24 hours, not counting firmware updates. Needs "
        "an SMLIGHT adapter in Home Assistant, with its uptime sensors enabled.",
        False,
    ),
    (
        "adapter_dropping",
        "Adapter connection keeps dropping",
        "The connection to the network adapter was lost 5 times or more in 24 hours while the adapter "
        "kept running. Needs an SMLIGHT adapter in Home Assistant, with its uptime sensors enabled.",
        False,
    ),
    (
        "adapter_wifi",
        "Adapter moved to Wi-Fi",
        "A network adapter that was connected by Ethernet for at least a day now uses Wi-Fi. Needs an "
        "SMLIGHT adapter in Home Assistant.",
        False,
    ),
    (
        "z2m_memory",
        "Zigbee2MQTT memory climbing",
        "Zigbee2MQTT's own memory use grew more than 50% over the last 7 days. Needs Zigbee2MQTT 2.5 or newer.",
        False,
    ),
    (
        "thread_split",
        "Thread network split",
        "Matter devices are spread over more than one Thread network, so they can't route for each other. "
        "One per Matter network. Needs a Matter server that reports its network topology.",
        False,
    ),
    (
        "thread_mesh_pieces",
        "Thread mesh in pieces",
        "The Thread links on one network fall into groups with no link between them, so devices in a group "
        "without a border router can't reach Home Assistant. From the Matter server's last reports.",
        False,
    ),
    (
        "thread_single_border_router",
        "One border router",
        "A Thread network with Matter devices on it has a single border router: one way out. "
        "Needs Home Assistant's Thread integration, which lists the border routers.",
        False,
    ),
    (
        "signal_dip",
        "Daily signal dip",
        "Link quality drops across a network at the same 1 to 4 hours on at least 4 of the last 7 days.",
        False,
    ),
    (
        "channel_overlap",
        "Zigbee channel overlaps Wi-Fi",
        "A Zigbee network's channel sits inside one of your 2.4 GHz Wi-Fi channels. "
        "Needs the Wi-Fi channels entered in Settings. One per network.",
        False,
    ),
    (
        "sensor_disagree",
        "Sensors that disagree",
        "Two devices in the same area whose temperature or humidity readings have sat a steady distance "
        "apart for at least 7 days: an offset in one of them, which a calibration value corrects.",
        False,
    ),
    (
        "upgrade_worse",
        "Worse since the upgrade",
        "After a Zigbee2MQTT or coordinator firmware update, at least 2 days of the week after look clearly worse than the week before: more devices going offline or leaving, lower link quality, fewer messages or more parent router changes.",
        False,
    ),
    (
        "router_missing",
        "Router the adapter forgot",
        "Once a week the app asks an adapter with a Texas Instruments chip which routers it has in its memory, and lists the ones it has lost. One per network.",
        False,
    ),
    (
        "custom_code",
        "Added code after an update",
        "Zigbee2MQTT was updated in the last 14 days and still loads converters or extensions you added.",
        False,
    ),
    (
        "group_missed",
        "Doesn't follow its group",
        'A device missed at least 3 of the last 10 commands to a Zigbee2MQTT group. Only for groups with "Check that everyone follows" on.',
        False,
    ),
    (
        "group_member_offline",
        "Group members offline",
        "A Zigbee2MQTT group has members that have been offline for longer than the offline threshold.",
        False,
    ),
    (
        "reliability_goal",
        "Reliability goal at risk",
        "A reliability goal you set in Upkeep > Review has at most a fifth of its offline time left this month and is behind, or it was missed. Told once a month per goal.",
        False,
    ),
    (
        "left_open",
        "Open longer than usual",
        "A door or window that has been open for at least 3 times as long as is usual for it at that time of day, and at least 30 minutes. Learned from its contact sensor over 7 days and 20 openings. Zigbee2MQTT only.",
        False,
    ),
    (
        "motion_blind",
        "Motion sensor not seeing right",
        "A motion or presence sensor that still reports but has seen nobody at least 6 times in a row, over more than a day, when other sensors, doors or buttons in its area noticed somebody and it usually sees them too. Also one that has reported motion for 24 hours while nothing else in its area noticed anybody. Learned over 7 days and 20 such times. Zigbee2MQTT only.",
        False,
    ),
    (
        "cold_storage",
        "Freezer or fridge too warm",
        "A sensor you marked as being in a freezer or fridge reads above its limit for 2 hours, well above its own normal for 4 hours, or higher and higher over two weeks. Also when it has sent no temperature for 6 hours, because then nothing is being watched.",
        False,
    ),
    (
        "stand_in",
        "Stand-in in use",
        "A sensor you gave a stand-in has stopped working, so its entity in Home Assistant shows the stand-in's reading. A warning when the stand-in doesn't work either. Zigbee2MQTT only.",
        False,
    ),
    (
        "settings_drift",
        "Settings changed by themselves",
        "Settings of a device that changed without a command after it was paired again, got new firmware or came back on the network, or two or more at once. Zigbee2MQTT only.",
        False,
    ),
    (
        "appliance_power",
        "Appliance not running as usual",
        "What you said is plugged into a metering plug draws clearly more than its own normal, runs without a break, or has stopped drawing power. Learned over 7 days, or 8 runs of a washing machine, dishwasher or dryer. Not checked while the outlet is switched off. Zigbee2MQTT only.",
        False,
    ),
    (
        "maintenance_due",
        "Maintenance overdue",
        "A maintenance task set on the device (such as testing a smoke alarm) is past its due date.",
        False,
    ),
    (
        "replacement_silent",
        "Not heard from since replacing",
        "A device that replaced another with the Replace wizard has sent nothing since: 10 minutes for a mains "
        "device, 4 hours for a battery one.",
        False,
    ),
    (
        "warranty_ending",
        "Warranty ending",
        "The warranty date in the device's asset details (Notes tab) is 30 days away or less.",
        False,
    ),
    (
        "reporting_config",
        "Reporting settings",
        "A device's attribute reporting is set to drain its battery, flood the mesh, or never report a measurement.",
        False,
    ),
    (
        "odd_behaviour",
        "Not like itself",
        "A device far from its own normal of the last 14 days: 4 times its usual messages, a battery falling 4 times faster, or link quality that dropped and stayed down for a day. Needs 7 days of history.",
        False,
    ),
    (
        "payload_changed",
        "Sends different data",
        "A device stopped sending a value it always sent (often after a firmware update), and an automation or script uses that value's entity.",
        False,
    ),
    (
        "naming",
        "Naming",
        "A device still named by its IEEE address (0x…), or, when a naming pattern is set, a name that doesn't follow it.",
        False,
    ),
    (
        "firmware_note",
        "Runs firmware you noted",
        "A device runs a firmware version you wrote a firmware note about on the Updates tab.",
        False,
    ),
    (
        "stale_retained",
        "Stale retained messages",
        "Retained MQTT messages under an old device name, of a removed device, or Home Assistant discovery for a device no longer in Zigbee2MQTT.",
        False,
    ),
    (
        "broken_automation",
        "Broken automations",
        "Automations, scripts and scenes in Home Assistant that point at a device or entity that is no longer there, or that is disabled. One line on Health for all of them.",
        False,
    ),
    (
        "retained_command",
        "Retained command",
        "A command (<name>/set) is retained on the broker, so the device repeats it every time the broker or Zigbee2MQTT restarts.",
        False,
    ),
    (
        "availability_mismatch",
        "Availability and messages disagree",
        "Zigbee2MQTT says the device is offline while it keeps sending messages (3 in 10 minutes), or online while it has sent nothing for far longer than usual. Usually a stale retained availability topic.",
        False,
    ),
    (
        "community_avoid",
        "Rated poorly by others",
        "Other Shepherd users rate the device's model Avoid in the community ratings (at least 5 reports).",
        False,
    ),
    (
        "reboots",
        "Rebooting a lot",
        "Restarted 3 or more times in 24 hours, often a power supply or a weak Wi-Fi signal.",
        False,
    ),
    (
        "reconnects",
        "Reconnecting a lot",
        "A Wi-Fi device rejoined the router 5 or more times in 24 hours without restarting: weak signal, "
        "a mesh extender or roaming between access points. Needs a router integration that reports connection time.",
        False,
    ),
    (
        "zwave_dropped",
        "Dropping commands",
        "A Z-Wave node dropped 5% or more of the commands sent to it since Z-Wave JS started. Needs at least 20 commands.",
        False,
    ),
    (
        "receiver_offline",
        "Bluetooth receiver offline",
        "A Bluetooth adapter or proxy stops for 5 minutes. Names the devices only it was hearing.",
        False,
    ),
    (
        "receiver_full",
        "Receiver out of connections",
        "A Bluetooth receiver has had no free connection slots for an hour. Devices that need a connection may fail.",
        False,
    ),
    (
        "single_receiver",
        "Heard by one receiver only",
        "Over 7 days a Bluetooth device was only heard by one receiver, which also carries 3 or more others. "
        "Not used with a single receiver.",
        False,
    ),
    ("joined", "Device joined", "A device joins one of your networks.", True),
    ("left", "Device left", "A device leaves one of your networks.", True),
    ("interview_failed", "Interview failed", "A newly joined device couldn't be identified.", True),
]
DEFAULT_NOTIFY = sorted(ALERT_KINDS | {"joined", "left", "interview_failed"})


def _finite(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def notify_kinds(options: dict) -> set[str]:
    """Issue and event kinds that send a notification with these settings."""
    if not options.get("alerts_enabled", True):
        return set()
    return set(options.get("notify_checks") or []) - set(options.get("disabled_checks") or [])


KIND_LABELS = {
    "offline": "Offline",
    "silent": "Not heard from",
    "late": "Stopped reporting",
    "frozen": "Reading not changing",
    "stuck_measurement": "Measurement stuck",
    "impossible_reading": "Impossible reading",
    "weak_signal": "Weak signal",
    "signal_drop": "Signal dropping",
    "reboots": "Rebooting a lot",
    "reconnects": "Reconnecting a lot",
    "zwave_dropped": "Dropping commands",
    "receiver_offline": "Bluetooth receiver offline",
    "receiver_full": "Receiver out of connections",
    "single_receiver": "Heard by one receiver only",
    "lqi_stuck": "Link quality stuck",
    "battery_low": "Low battery",
    "battery_soon": "Battery running down",
    "update": "Firmware update available",
    "unidentified": "Never identified",
    "replacement": "Possible replacement",
    "flapping": "Keeps dropping out",
    "chatty": "Chatty device",
    "battery_drain": "Battery draining fast",
    "binding_lost": "Binding lost",
    "binding_removed_target": "Bound to a removed device",
    "single_point": "Single point of failure",
    "ghost_router": "Ghost router",
    "router_filling": "Router filling up",
    "router_hopping": "Changes router often",
    "slow_router": "Router getting slower",
    "slow_commands": "Slow to respond",
    "missed_commands": "Misses commands",
    "coordinator_backup": "Coordinator backup",
    "coordinator_hot": "Coordinator running hot",
    "adapter_restarts": "Adapter keeps restarting",
    "adapter_dropping": "Adapter connection keeps dropping",
    "adapter_wifi": "Adapter moved to Wi-Fi",
    "z2m_memory": "Zigbee2MQTT memory climbing",
    "thread_split": "Thread network split",
    "thread_mesh_pieces": "Thread mesh in pieces",
    "thread_single_border_router": "One border router",
    "signal_dip": "Daily signal dip",
    "channel_overlap": "Zigbee channel overlaps Wi-Fi",
    "sensor_disagree": "Sensors that disagree",
    "group_member_offline": "Group members offline",
    "reliability_goal": "Reliability goal at risk",
    "left_open": "Open longer than usual",
    "motion_blind": "Motion sensor not seeing right",
    "cold_storage": "Freezer or fridge too warm",
    "appliance_power": "Appliance not running as usual",
    "stand_in": "Stand-in in use",
    "settings_drift": "Settings changed by themselves",
    "maintenance_due": "Maintenance overdue",
    "warranty_ending": "Warranty ending",
    "replacement_silent": "Not heard from since replacing",
    "upgrade_worse": "Worse since the upgrade",
    "router_missing": "Router the adapter forgot",
    "group_missed": "Doesn't follow its group",
    "custom_code": "Added code after an update",
    "reporting_config": "Reporting settings",
    "naming": "Naming",
    "firmware_note": "Runs firmware you noted",
    "stale_retained": "Stale retained messages",
    "broken_automation": "Broken automations",
    "retained_command": "Retained command",
    "availability_mismatch": "Availability and messages disagree",
    "odd_behaviour": "Not like itself",
    "payload_changed": "Sends different data",
    "community_avoid": "Rated poorly by others",
}


def offer_new_kinds(notify_checks: list[str], offered: list[str]) -> tuple[list[str], list[str], list[str]]:
    """Switch each NEW_NOTIFY_KINDS entry on once. Returns (notify_checks, offered, added)."""
    new = [kind for kind in NEW_NOTIFY_KINDS if kind not in offered]
    added = [kind for kind in new if kind not in notify_checks]
    return sorted(set(notify_checks) | set(added)), sorted(set(offered) | set(new)), added


# Per-device overrides in record["limits"]: key -> (global option, min, max, default).
# Ranges match the Settings page; frozen 0 (off) is global-only.
LIMITS = {
    "battery_percent": ("battery_alert_percent", 0, 100, 15),
    "frozen_hours": ("frozen_alert_hours", 1, 720, 24),
    "weak_lqi": ("weak_signal_lqi", 1, 255, DEFAULT_WEAK_LQI),
    # No global option: the guide depends on the network and the kind of device (router_load.default_limit).
    "max_children": ("", LIMIT_MIN, LIMIT_MAX, 0),
}
LIMIT_NAMES = {
    "battery_percent": "Low battery limit",
    "frozen_hours": "Frozen reading limit",
    "weak_lqi": "Weak signal limit",
    "max_children": "Most end devices",
}


def limit_of(record: dict, options: dict, key: str) -> int:
    """The device's own limit when set, otherwise the global option."""
    option, low, high, default = LIMITS[key]
    value = (record.get("limits") or {}).get(key)
    if isinstance(value, int) and not isinstance(value, bool) and low <= value <= high:
        return value
    return int(options.get(option, default))


def clean_limits(current: dict, changes: dict) -> tuple[dict, str | None]:
    """Apply {key: int | None} changes to a limits dict. Returns (new limits, error)."""
    out = dict(current or {})
    for key, value in changes.items():
        if key not in LIMITS:
            continue
        if value is None or value == "":
            out.pop(key, None)
            continue
        _, low, high, _ = LIMITS[key]
        whole = isinstance(value, int) or (isinstance(value, float) and value.is_integer())
        if isinstance(value, bool) or not whole or not low <= int(value) <= high:
            return dict(current or {}), f"{LIMIT_NAMES[key]} must be a whole number from {low} to {high}"
        out[key] = int(value)
    return out, None


def _age(iso: str | None, now: float) -> float | None:
    if not iso:
        return None
    try:
        return now - datetime.fromisoformat(iso).timestamp()
    except ValueError:
        return None


def _span(seconds: float) -> str:
    if seconds < 120:
        return f"{int(seconds)} s"
    if seconds < 3600:
        return f"{int(seconds // 60)} min"
    if seconds < 172800:
        return f"{int(seconds // 3600)} h"
    return f"{int(seconds // 86400)} days"


def _span_near(seconds: float) -> str:
    """_span rounded to the nearest unit, the way the sidebar shows a duration, so both read the same."""
    if seconds < 90:
        return f"{max(1, int(seconds + 0.5))} s"
    if seconds < 3600:
        return f"{max(1, int(seconds / 60 + 0.5))} min"
    if seconds < 172800:
        return f"{int(seconds / 3600 + 0.5)} h"
    return f"{int(seconds / 86400 + 0.5)} days"


def on_duty_since(record: dict) -> float:
    """When the device last came back from being off duty (off_duty.py), 0 if it never was."""
    try:
        return datetime.fromisoformat(record["on_duty_since"]).timestamp()
    except (KeyError, TypeError, ValueError):
        return 0.0


def late_deadline(record: dict, started: float, every: Any = None) -> float | None:
    """When an active device with a report interval counts as late, or None if it has no interval.

    `every` is the device's silent limit from its reporting profile (reporting_profiles.effective);
    without it, the device's own report_every. The clock starts no earlier than `started`: when the app
    could last start hearing the device (its own start, an MQTT reconnect or its network coming back), so
    messages sent while it couldn't hear don't make a device late.
    """
    every = record.get("report_every") if every is None else every
    if not every or record.get("status") != "active" or record.get("type") == "Coordinator":
        return None
    try:
        seen = datetime.fromisoformat(record["last_seen"]).timestamp()
    except (KeyError, TypeError, ValueError):
        seen = started
    # Nor does the time it was off duty count.
    return max(seen, started, on_duty_since(record)) + every


# Zigbee2MQTT's own availability defaults, in minutes: active = mains/router devices it pings,
# passive = battery devices it only listens for.
Z2M_ACTIVE_MINUTES = 10
Z2M_PASSIVE_MINUTES = 1500
SILENT_SECONDS = 2 * 86400


def _minutes(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
        return None
    return value


def _device_availability(value: Any) -> bool | float | None:
    """A device's `availability` option as False, True or a timeout in minutes (None = not set)."""
    if value is None:
        return None
    if isinstance(value, dict):
        return _minutes(value.get("timeout")) or True
    return bool(value)


def z2m_availability(info: dict) -> dict | None:
    """The availability bits of Zigbee2MQTT's bridge/info config, or None if it sent no config.

    2.x always sends `availability: {enabled, active: {timeout}, passive: {timeout}}`.
    1.x sends nothing (off), `{}` / an object (on), or turns it on with the deprecated
    `advanced.availability_timeout`, and can limit it with pass/block lists.
    Per-device options: `false`, `true` or `{timeout}`, merged over `device_options`.
    """
    config = info.get("config")
    if not isinstance(config, dict):
        return None
    try:
        major = int(str(info.get("version") or "").split(".")[0])
    except ValueError:
        major = 0
    raw = config.get("availability")
    if not major:
        major = 2 if isinstance(raw, dict) and "enabled" in raw else 1
    advanced = config.get("advanced") if isinstance(config.get("advanced"), dict) else {}
    if major >= 2:
        enabled = bool(raw.get("enabled")) if isinstance(raw, dict) else bool(raw)
    else:
        enabled = raw is True or isinstance(raw, dict) or bool(advanced.get("availability_timeout"))
    block = raw if isinstance(raw, dict) else {}
    out: dict[str, Any] = {
        "major": major,
        "enabled": enabled,
        "active": _minutes((block.get("active") or {}).get("timeout")) or Z2M_ACTIVE_MINUTES,
        "passive": _minutes((block.get("passive") or {}).get("timeout")) or Z2M_PASSIVE_MINUTES,
    }
    default = _device_availability((config.get("device_options") or {}).get("availability"))
    if default is not None:
        out["default"] = default
    devices = {}
    for ieee, opts in (config.get("devices") or {}).items():
        if not isinstance(opts, dict):
            continue
        if opts.get("disabled"):
            devices[str(ieee).lower()] = False
        elif "availability" in opts:
            devices[str(ieee).lower()] = _device_availability(opts["availability"])
    if devices:
        out["devices"] = devices
    if major < 2:
        for key, names in (
            ("passlist", ("availability_passlist", "availability_whitelist")),
            ("blocklist", ("availability_blocklist", "availability_blacklist")),
        ):
            items = [str(x) for name in names for x in advanced.get(name) or []]
            if items:
                out[key] = items
    return out


# Coordinator type from zigbee-herdsman -> adapter driver, for setups that leave serial.adapter to auto-detect.
_ADAPTER_BY_TYPE = (
    ("zstack", "zstack"),
    ("emberznet", "ember"),
    ("ezsp", "ezsp"),
    ("conbee", "deconz"),
    ("raspbee", "deconz"),
    ("zigate", "zigate"),
    ("zboss", "zboss"),
    ("zigbee on host", "zoh"),
)


def strip_credentials(url: Any) -> str | None:
    """A URL without any user:password@ part, or None if there's no URL."""
    if not isinstance(url, str) or not url.strip():
        return None
    scheme, sep, rest = url.strip().partition("://")
    if not sep:
        scheme, rest = "", scheme
    # Everything up to the last "@" is credentials: a raw password can itself hold "/", ":" or "@".
    return f"{scheme}{sep}{rest.rpartition('@')[2]}"


def z2m_connection(port: Any) -> dict | None:
    """How Zigbee2MQTT reaches its coordinator, from serial.port.

    `{mode, target, name}`: mode is tcp, mdns, usb or serial. `name` is the /dev/serial/by-id name
    shortened to the adapter's model (USB serial number and interface suffix dropped).
    """
    if not isinstance(port, str) or not port.strip():
        return None
    port = port.strip()
    scheme, sep, rest = port.partition("://")
    if sep and scheme.lower() == "tcp":
        return {"mode": "tcp", "target": strip_credentials(rest) or rest, "name": None}
    if sep and scheme.lower() == "mdns":
        return {"mode": "mdns", "target": rest, "name": None}
    name = None
    if "/serial/by-id/" in port:
        raw = port.rsplit("/", 1)[-1]
        raw = re.sub(r"^usb-", "", raw)
        raw = re.sub(r"-if\d+(-port\d+)?$", "", raw)
        parts = raw.split("_")
        # Drop the trailing USB serial number (long, has a digit, no spaces).
        if len(parts) > 1 and len(parts[-1]) >= 6 and re.search(r"\d", parts[-1]) and parts[-1].isalnum():
            parts = parts[:-1]
        name = " ".join(p for p in parts if p) or None
    usb = name is not None or re.search(r"tty(USB|ACM)\d*$", port) is not None
    return {"mode": "usb" if usb else "serial", "target": port, "name": name}


def z2m_setup(info: dict) -> dict:
    """The setup details the Coordinators card shows, from bridge/info. Never secrets.

    Zigbee2MQTT already drops the network key, MQTT password and frontend token from bridge/info;
    this keeps only a few display fields so history.json stays small, and strips credentials from URLs.
    Missing fields come back as None (1.x sends less).
    """
    config = info.get("config") if isinstance(info.get("config"), dict) else {}
    serial = config.get("serial") if isinstance(config.get("serial"), dict) else {}
    advanced = config.get("advanced") if isinstance(config.get("advanced"), dict) else {}
    mqtt = config.get("mqtt") if isinstance(config.get("mqtt"), dict) else {}
    coordinator = info.get("coordinator") if isinstance(info.get("coordinator"), dict) else {}
    network = info.get("network") if isinstance(info.get("network"), dict) else {}

    adapter = serial.get("adapter") if isinstance(serial.get("adapter"), str) else None
    if not adapter:
        ctype = str(coordinator.get("type") or "").lower()
        adapter = next((a for key, a in _ADAPTER_BY_TYPE if key in ctype), None)

    raw_frontend = config.get("frontend")
    frontend = None
    if raw_frontend is True:
        frontend = {"url": None, "port": 8080}
    elif isinstance(raw_frontend, dict) and raw_frontend.get("enabled", True):
        port = raw_frontend.get("port")
        frontend = {
            "url": strip_credentials(raw_frontend.get("url")),
            "port": port if isinstance(port, int) and not isinstance(port, bool) else 8080,
        }

    rtscts = serial.get("rtscts")
    baudrate = serial.get("baudrate")

    def version(key: str) -> str | None:
        value = info.get(key)
        value = value.get("version") if isinstance(value, dict) else value
        return str(value) if value else None

    top_mqtt = info.get("mqtt") if isinstance(info.get("mqtt"), dict) else {}
    log_level = info.get("log_level") or advanced.get("log_level")
    return {
        "connection": z2m_connection(serial.get("port")),
        "adapter": adapter,
        "baudrate": baudrate if isinstance(baudrate, int) and not isinstance(baudrate, bool) else None,
        "rtscts": rtscts if isinstance(rtscts, bool) else None,
        "extended_pan_id": str(network["extended_pan_id"]) if network.get("extended_pan_id") else None,
        "herdsman": version("zigbee_herdsman"),
        "converters": version("zigbee_herdsman_converters"),
        "log_level": str(log_level) if isinstance(log_level, str) and log_level else None,
        "mqtt_server": strip_credentials(mqtt.get("server")) or strip_credentials(top_mqtt.get("server")),
        "frontend": frontend,
    }


def _z2m_active(record: dict, major: int) -> bool:
    """Zigbee2MQTT pings "active" devices (shorter timeout); the rest are "passive" (battery)."""
    power = record.get("power_source")
    if record.get("type") == "Router" and power != "Battery":
        return True
    if major >= 2:
        return power not in (None, "Unknown", "Battery")
    return power == "Mains (single phase)"


def offline_timing(
    record: dict, availability: dict | None, options: dict, now: float, report_every: Any = None
) -> dict | None:
    """When each alert fires for a device, counted from its last message.

    Steps are in seconds after the last message. Zigbee2MQTT marks a device offline after its own
    timeout; the Offline alert then waits offline_alert_minutes more. Without Z2M availability the
    only check is Not heard from, after 2 days. None when Z2M hasn't sent its config yet.
    """
    if availability is None or record.get("type") == "Coordinator" or record.get("status") != "active":
        return None
    off = set(active_mutes(record, now)) | set(options.get("disabled_checks") or [])
    major = availability.get("major") or 2
    active = _z2m_active(record, major)
    ieee = record["ieee"].lower()
    devices = availability.get("devices") or {}
    if ieee in devices:
        setting, where = devices[ieee], "device"
    else:
        setting, where = availability.get("default"), "all"
    names = {ieee, record.get("friendly_name") or ""}
    if setting is False:
        tracked, why = False, "device" if where == "device" else "network"
    elif setting is not None:
        tracked, why = True, None
    elif not availability.get("enabled"):
        tracked, why = False, "network"
    elif availability.get("passlist"):
        tracked = bool(names & set(availability["passlist"]))
        why = None if tracked else "device"
    else:
        tracked = not names & set(availability.get("blocklist") or [])
        why = None if tracked else "device"

    out: dict[str, Any] = {"tracked": tracked, "why": why, "mode": "active" if active else "passive"}
    steps = [{"kind": "last", "at": 0}]
    if tracked:
        if _minutes(setting):
            minutes, source = setting, "device" if where == "device" else "custom"
        else:
            minutes = availability.get("active" if active else "passive")
            default = Z2M_ACTIVE_MINUTES if active else Z2M_PASSIVE_MINUTES
            minutes = _minutes(minutes) or default
            source = "default" if minutes == default else "custom"
        z2m = int(minutes * 60)
        delay = max(0, int(options.get("offline_alert_minutes", 60))) * 60
        out.update(z2m=z2m, source=source, delay=delay, total=z2m + delay)
        steps.append({"kind": "z2m", "at": z2m})
        steps.append({"kind": "offline", "at": z2m + delay, "off": "offline" in off})
    else:
        steps.append({"kind": "silent", "at": SILENT_SECONDS, "off": "silent" in off})
    every = record.get("report_every") if report_every is None else report_every
    if every:
        steps.append({"kind": "late", "at": int(every), "off": "late" in off})
    out["steps"] = sorted(steps, key=lambda s: s["at"])
    return out


def availability_mismatch(record: dict, summary: dict, options: dict, now: float) -> dict | None:
    """When the device's Zigbee2MQTT availability can't be right, given the messages it sends.

    Offline, yet MISMATCH_MESSAGES live messages came within the last MISMATCH_WINDOW, all after it
    went offline: the device is talking, so the availability topic is stale (typically a retained
    "offline" left from when availability was on). Online, yet silent for far longer than its usual
    gap, while Zigbee2MQTT either doesn't track its availability (so nothing updates the topic) or
    should have marked it offline by now (a battery device past the passive timeout). Mains devices
    Zigbee2MQTT pings are left alone: a ping keeps them online without any message.

    Devices with their own report interval are left to the Stopped reporting check. Returns
    {msg, params} or None.
    """
    if summary.get("network_down") or record.get("type") == "Coordinator" or record.get("status") != "active":
        return None
    state = record.get("availability")
    name = record.get("friendly_name") or record.get("ieee")
    topic = f"{record.get('instance')}/{name}/availability"
    if state == "offline":
        since = _age(record.get("availability_since"), now)
        if since is None or since < MISMATCH_SETTLE:
            return None
        went = now - since
        recent = [t for t in summary.get("recent_messages") or [] if t > went and now - t <= MISMATCH_WINDOW]
        if len(recent) < MISMATCH_MESSAGES:
            return None
        return {
            "msg": "availability_mismatch_offline",
            "params": {"seconds": int(since), "n": len(recent), "ago": int(now - max(recent)), "topic": topic},
        }
    if state != "online" or record.get("report_every"):
        return None
    timing = offline_timing(record, summary.get("z2m_availability"), options, now)
    if timing is None:
        return None
    quiet = _age(record.get("last_seen"), now)
    # Messages that arrived while the app was down don't count against the device.
    quiet = min(quiet, now - summary.get("started", 0.0)) if quiet is not None else None
    if quiet is None:
        return None
    rate = summary.get("msg_rate_prev")
    gap = 3600 / rate if _finite(rate) and rate > 0 else None
    if timing["tracked"]:
        if timing["mode"] == "active" or quiet < timing["z2m"] + 3600:
            return None
        why = "passive"
    else:
        why = "untracked"
    need = max(MISMATCH_QUIET, MISMATCH_GAPS * gap) if gap else SILENT_SECONDS
    if quiet < need:
        return None
    params: dict[str, Any] = {"seconds": int(quiet), "topic": topic}
    if gap:
        params["gap"] = int(gap)
    return {"msg": f"availability_mismatch_{why}", "params": params}


def _value_text(value: Any) -> str:
    return f"{value:g}" if _finite(value) else str(value)


def stuck_measurement_issue(record: dict, options: dict, now: float, skip: str | None = None) -> dict | None:
    """The stuck measurement issue's detail and i18n params, or None (see stuck.py)."""
    if not options.get("stuck_measurement_enabled", True):
        return None
    days = int(options.get("stuck_measurement_days", STUCK_DEFAULT_DAYS))
    # A battery holds its voltage for weeks: that is how it should be, not a stuck reading.
    steady_voltage = not options.get("stuck_battery_voltage", False) and is_battery(record) and not is_mains(record)
    # A reading the frozen check already flags isn't named twice.
    found = [
        item
        for item in stuck_readings(record.get("stuck_watch") or {}, now, days)
        if item["key"] != skip and not (steady_voltage and item["key"].startswith("voltage"))
    ]
    if not found:
        return None
    first = found[0]
    if all(item["value"] == first["value"] for item in found):
        names = ", ".join(item["key"].replace("_", " ") for item in found)
    else:
        # Different values: each reading carries its own, the sentence names the longest one's.
        names = ", ".join(f"{item['key'].replace('_', ' ')} ({_value_text(item['value'])})" for item in found)
    value = _value_text(first["value"])
    seconds = first["seconds"]
    via_ha = sources.via_ha(record.get("instance"))
    fix = (
        "Reconfigure the device on its Home Assistant page first: it sets up the reporting again."
        if via_ha
        else "Reconfigure the device in Zigbee2MQTT first: it sets up the reporting again."
    )
    if any(item["switched_on"] for item in found):
        detail = (
            f"{names} stuck at {value} for {_span(seconds)}, including while switched on, though the device keeps "
            f"reporting and it used to change. {fix}"
        )
        msg = "stuck_measurement_on"
    else:
        detail = (
            f"{names} stuck at {value} for {_span(seconds)}, though the device keeps reporting and it used to change. "
            f"{fix}"
        )
        msg = "stuck_measurement"
    if via_ha:
        msg += "_ha"
    return {
        "detail": detail,
        "msg": msg,
        "params": {"keys": names, "value": value, "seconds": seconds, "readings": [item["key"] for item in found]},
    }


# Percent a battery must lose in a week before it counts as falling faster than usual.
ODD_BATTERY_DROP = 8

# The checks that already report each odd measure: when one of them fires, odd behaviour says nothing.
ODD_COVERED_BY = {
    "messages": ("chatty",),
    "battery": ("battery_drain",),
    "signal": ("weak_signal", "signal_drop"),
}


def _times(factor: float) -> str:
    return f"{factor:.0f}" if factor >= 10 or float(factor).is_integer() else f"{factor:.1f}"


def odd_behaviour_issue(summary: dict, raised: set[str], options: dict | None = None) -> dict | None:
    """The first odd measure (see odd_behaviour.py) no other check already reported, or None.

    One row per device: messages first, then battery, then signal. A battery that lost less than the
    odd_battery_drop option in the week is left out; 0 leaves them all out.
    """
    least = (options or {}).get("odd_battery_drop", ODD_BATTERY_DROP)
    odd = summary.get("odd")
    if not isinstance(odd, dict):
        return None
    for measure, covered in ODD_COVERED_BY.items():
        found = odd.get(measure)
        if not isinstance(found, dict) or raised.intersection(covered):
            continue
        if measure == "messages":
            usual, rate = max(1, round(found["usual"])), round(found["rate"])
            return {
                "title": f"Sending {_times(found['factor'])} times its usual messages",
                "detail": f"Usually {usual} an hour, {rate} an hour for the last {_span(found['seconds'])}.",
                "msg": "odd_messages",
                "params": {"factor": found["factor"], "usual": usual, "rate": rate, "seconds": found["seconds"]},
            }
        if measure == "battery":
            if not least or found["dropped"] < least:
                continue
            return {
                "title": f"Battery falling {_times(found['factor'])} times faster than usual",
                "detail": (
                    f"Usually about {found['usual_month']:g}% a month, {found['dropped']:g}% in the last "
                    f"{found['days']} days."
                ),
                "msg": "odd_battery",
                "params": {
                    "factor": found["factor"],
                    "usual": found["usual_month"],
                    "dropped": found["dropped"],
                    "n": found["days"],
                },
            }
        return {
            "title": "Signal dropped and stayed down",
            "detail": (
                f"Link quality usually {found['usual']}, {found['lqi']} for the last {_span(found['seconds'])}. "
                "Something moved or was unplugged nearby."
            ),
            "msg": "odd_signal",
            "params": {"usual": found["usual"], "lqi": found["lqi"], "seconds": found["seconds"]},
        }
    return None


def mutes_of(record: dict) -> dict[str, str | None]:
    """Muted kinds as {kind: until_iso or None (forever)}; older records stored a plain list."""
    muted = record.get("muted") or {}
    if isinstance(muted, list):
        return {kind: None for kind in muted}
    return dict(muted)


# What an unplugged router would raise about itself while it is tested whether the network can do without it.
# The same goes for every device in the first hour after a new channel or coordinator.
UNPLUG_QUIET = ("offline", "silent", "late")
QUIET_TIMES = ("unplug_test", "change_quiet")


def active_mutes(record: dict, now: float) -> list[str]:
    out = []
    # Times of their own (tracker_removal.py, tracker_net_change.py), so the mutes the user set stay as they are.
    if any((left := _age(record.get(key), now)) is not None and left < 0 for key in QUIET_TIMES):
        out += UNPLUG_QUIET
    # The same while the user moves it to another network (tracker_migration.py), never for a critical device.
    left = None if record.get("critical") else _age(record.get("migrating"), now)
    if left is not None and left < 0:
        out += UNPLUG_QUIET
    # Carried about (tracker_walk.py): dropping off is part of it, but never for a critical device.
    left = _age(record.get("walk_until"), now)
    if left is not None and left < 0 and not record.get("critical"):
        out += UNPLUG_QUIET
    for kind, until in mutes_of(record).items():
        if until is None:
            out.append(kind)
            continue
        try:
            if datetime.fromisoformat(until).timestamp() > now:
                out.append(kind)
        except ValueError:
            continue
    return out


# Wi-Fi: a 24-hour average signal below this is weak; today this far below the week before is a drop.
WIFI_WEAK_DBM = -75
WIFI_DROP_DB = 10
# Restarts in 24 hours that make a "Rebooting a lot" warning.
REBOOTS_WARN = 3
# Rejoins of the router in 24 hours that make a "Reconnecting a lot" warning.
RECONNECTS_WARN = 5


def _in_last_day(times: Any, now: float) -> int:
    count = 0
    for at in times if isinstance(times, list) else []:
        try:
            when = datetime.fromisoformat(at).timestamp()
        except (TypeError, ValueError):
            continue
        if 0 <= now - when <= 86400:
            count += 1
    return count


def wifi_issues(record: dict, summary: dict, now: float, add: Callable[..., None]) -> None:
    """Signal (dBm, from summary["rssi"]) and restart issues of a Wi-Fi device."""
    rssi = summary.get("rssi") if isinstance(summary.get("rssi"), dict) else {}
    avg = rssi.get("avg_24h") if _finite(rssi.get("avg_24h")) else None
    week = rssi.get("avg_week") if _finite(rssi.get("avg_week")) else None
    today = rssi.get("today") if _finite(rssi.get("today")) else None
    if avg is not None and avg < WIFI_WEAK_DBM:
        add(
            "weak_signal",
            WARNING,
            "Weak signal",
            f"Average Wi-Fi signal {avg:.0f} dBm over the last 24 hours.",
            "weak_signal_dbm",
            dbm=round(avg),
        )
    elif today is not None and week is not None and week - today >= WIFI_DROP_DB:
        add(
            "signal_drop",
            INFO,
            "Signal dropping",
            f"Wi-Fi signal today {today:.0f} dBm, {week - today:.0f} dB below the previous week.",
            "signal_drop_dbm",
            today=round(today),
            drop=round(week - today),
        )
    reboots = record.get("reboots") if isinstance(record.get("reboots"), list) else []
    recent = 0
    for at in reboots:
        try:
            when = datetime.fromisoformat(at).timestamp()
        except (TypeError, ValueError):
            continue
        if 0 <= now - when <= 86400:
            recent += 1
    if recent >= REBOOTS_WARN:
        # What the device says about why (its reset-reason sensor), when one kind stands out.
        hint = wifi_detail.restart_hint(record.get("reboot_reasons"), now)
        if hint:
            add(
                "reboots",
                WARNING,
                "Rebooting a lot",
                f"Restarted {recent} times in the last 24 hours. {wifi_detail.hint_sentence(hint)}",
                f"reboots_{hint['kind']}",
                n=recent,
                kind_n=hint["n"],
            )
        else:
            add(
                "reboots",
                WARNING,
                "Rebooting a lot",
                f"Restarted {recent} times in the last 24 hours. Usually power supply or a weak Wi-Fi signal.",
                "reboots",
                n=recent,
            )
    # A device only the router sees comes and goes (a phone leaving the house): only a device another
    # integration owns counts its rejoins.
    rejoins = 0 if record.get("presence") else _in_last_day(record.get("reconnects"), now)
    if rejoins >= RECONNECTS_WARN:
        add(
            "reconnects",
            WARNING,
            "Reconnecting a lot",
            f"Rejoined Wi-Fi {rejoins} times in the last 24 hours. Usually a weak signal, an extender or roaming.",
            "reconnects",
            n=rejoins,
        )


def offline_delay(critical: bool, options: dict) -> int:
    """Minutes a device stays marked offline before the Offline check speaks up."""
    if critical:
        # Critical devices use their own, usually shorter, delay.
        return max(0, int(options.get("critical_offline_minutes", DEFAULT_CRITICAL_OFFLINE_MINUTES)))
    return max(0, int(options.get("offline_alert_minutes", 60)))


def weak_limit(record: dict, options: dict) -> int:
    """The device's own limit, else the setting; 0 or missing falls back to the default, never off."""
    return max(1, limit_of(record, options, "weak_lqi") or DEFAULT_WEAK_LQI)


def answers_quickly(commands: dict) -> bool:
    """Enough commands in the last 24 hours to say so, none missed and a typical reply that isn't slow
    (`commands` is Metrics.command_stats)."""
    return (
        (commands.get("commands_24h") or 0) >= CMD_MIN
        and commands.get("missed_24h") == 0
        and _finite(commands.get("median_ms"))
        and commands["median_ms"] <= CMD_SLOW_FLOOR_MS
    )


COLD_PARAMS = ("kind", "value", "limit", "normal", "seconds", "rise", "last")


def _cold_issue(cold: dict, summary: dict, issues: list[dict], now: float) -> tuple[str, str, str, str] | None:
    """(severity, title, detail, msg) for a freezer or fridge that is too warm or not being watched."""
    state, name = cold["state"], cold["kind"].capitalize()
    if state == "silent":
        # Offline says it already, and after a restart the sensor first gets the time to send something.
        said = any(issue["kind"] in ("offline", "silent", "late") for issue in issues)
        if said or summary.get("network_down") or now - (summary.get("started") or 0) < SILENT_HOURS * 3600:
            return None
        detail = f"No temperature for more than {SILENT_HOURS} hours, so Shepherd can't tell whether it is still cold."
        return WARNING, f"{name} not being watched", detail, f"cold_silent_{cold['kind']}"
    if state == "limit":
        detail = f"{degrees(cold['value'])}, above the limit of {degrees(cold['limit'])} for {_span(cold['seconds'])}."
        return WARNING, f"{name} too warm", detail, f"cold_limit_{cold['kind']}"
    if state == "warm":
        detail = (
            f"{degrees(cold['value'])} for {_span(cold['seconds'])}. It is normally around {degrees(cold['normal'])}."
        )
        return WARNING, f"{name} warmer than usual", detail, f"cold_warm_{cold['kind']}"
    detail = f"Its typical temperature rose by {step(cold['rise'])} in two weeks, a little at a time."
    return INFO, f"{name} slowly getting warmer", detail, f"cold_creep_{cold['kind']}"


APPLIANCE_PARAMS = ("kind", "label", "value", "normal", "seconds", "usual", "outlet")


def _appliance_issue(row: dict) -> tuple[str, str, str, str]:
    """(severity, title, detail, msg) for an appliance away from its own normal (appliance_power.py)."""
    state = row["state"]
    name = row["label"] or row["kind"].replace("_", " ").capitalize()
    severity = WARNING if row["kind"] in APPLIANCE_SERIOUS.get(state, ()) else INFO
    if state == "nonstop":
        detail = (
            f"Running for {_span(row['seconds'])} without a break. Its longest run is normally {_span(row['usual'])}."
        )
        return severity, f"{name} doesn't stop", detail, "appliance_nonstop"
    if state == "stopped":
        never = row["usual"] < 60
        usual = "It normally never pauses." if never else f"Its longest pause is normally {_span(row['usual'])}."
        detail = f"No real power drawn for {_span(row['seconds'])}, though the outlet is on. {usual}"
        return severity, f"{name} has stopped", detail, "appliance_stopped_always" if never else "appliance_stopped"
    if row["way"] == "runs":
        detail = f"About {row['value']} kWh in each of its last 3 runs. Normal is around {row['normal']} kWh."
        return severity, f"{name} uses more than usual", detail, "appliance_high_runs"
    level = row["way"] == "level"
    detail = (
        f"{row['value']:g} W on average{' while running' if level else ''} over the last two days. "
        f"Normal is around {row['normal']:g} W."
    )
    return severity, f"{name} uses more than usual", detail, "appliance_high_level" if level else "appliance_high"


def device_issues(
    record: dict, summary: dict, options: dict, now: float, suggestions: list[dict]
) -> list[dict[str, Any]]:
    ieee = record["ieee"]
    issues: list[dict[str, Any]] = []
    if record.get("type") == "Coordinator" or record.get("status") != "active" or is_resting(record):
        # Stored devices (put away for the season) and those off duty get no checks at all.
        return issues
    muted = set(active_mutes(record, now)) | set(options.get("disabled_checks") or [])
    critical = bool(record.get("critical"))

    # Every kind a check raised, muted or not: the odd behaviour check stays out of their way.
    raised: set[str] = set()

    def add(kind: str, severity: str, title: str, detail: str, msg: str = "", **params: Any) -> None:
        # title/detail stay English for notifications; msg + params let the sidebar translate them
        # (keys issue.<msg>.title and issue.<msg>.detail in www/i18n/*.json).
        raised.add(kind)
        if kind in muted:
            return
        issue = {
            "key": f"{kind}:{ieee}",
            "kind": kind,
            "label": KIND_LABELS[kind],
            "severity": severity,
            "ieee": ieee,
            "title": title,
            "detail": detail,
        }
        if msg:
            issue["msg"] = msg
            issue["params"] = params
        if critical:
            issue["critical"] = True
        issues.append(issue)

    offline_minutes = offline_delay(critical, options)
    mismatch = None if "availability_mismatch" in muted else availability_mismatch(record, summary, options, now)
    if mismatch:
        p = mismatch["params"]
        if mismatch["msg"] == "availability_mismatch_offline":
            detail = (
                f"Availability says offline for {_span(p['seconds'])}, but {p['n']} messages came in the last "
                f"{_span(MISMATCH_WINDOW)}. Likely a stale retained {p['topic']}."
            )
        elif mismatch["msg"] == "availability_mismatch_untracked":
            detail = (
                f"Availability says online, but no message for {_span(p['seconds'])}. Zigbee2MQTT doesn't track "
                f"this device's availability, so the online is likely a stale retained {p['topic']}."
            )
        else:
            detail = (
                f"Availability says online, but no message for {_span(p['seconds'])}, past Zigbee2MQTT's own "
                f"timeout for battery devices. Likely a stale retained {p['topic']}."
            )
        add("availability_mismatch", INFO, "Availability and messages disagree", detail, mismatch["msg"], **p)
    # A device only a router's client list sees is "offline" whenever it is away (a phone at work): not a fault.
    if (
        record.get("availability") == "offline"
        and not record.get("presence")
        and not (mismatch and mismatch["msg"].endswith("_offline"))
    ):
        # A device that keeps sending messages isn't offline: the mismatch above says so instead.
        age = _age(record.get("availability_since"), now) or 0
        if age >= offline_minutes * 60:
            detail = record.get("picked")
            quiet = _age(record.get("last_seen"), now)
            if isinstance(detail, dict) and detail.get("why") == "no_change" and detail.get("every") and quiet:
                # A picked device that never says it is unavailable: the user's own limit (picked.py).
                every = detail["every"]
                text = f"No change for {_span(quiet)}. You said it changes at least every {every} h."
                add("offline", WARNING, "Offline", text, "offline_no_change", seconds=int(quiet), hours=every)
            else:
                add("offline", WARNING, "Offline", f"Unavailable for {_span(age)}.", "offline", seconds=int(age))
    elif record.get("availability") is None:
        age = _age(record.get("last_seen"), now)
        if age is not None and min(age, now - on_duty_since(record)) > 2 * 86400:
            add("silent", WARNING, "Not heard from", f"No messages for {_span(age)}.", "silent", seconds=int(age))

    # summary["report_every"] is the limit from the reporting profile; 0 means none.
    limit = summary.get("report_every", record.get("report_every"))
    deadline = late_deadline(record, summary.get("started", 0.0), limit or 0)
    if deadline is not None and now >= deadline and not summary.get("network_down"):
        every = int(limit)
        age = _age(record.get("last_seen"), now)
        quiet = int(age) if age is not None else every
        longest = summary.get("rhythm_longest")
        if summary.get("report_source") == "learned" and longest:
            add(
                "late",
                WARNING,
                "Stopped reporting",
                f"No messages for {_span(quiet)}. Its longest normal silence is about {_span_near(longest)}.",
                "late_learned",
                seconds=quiet,
                every=every,
                longest=int(longest),
            )
        elif summary.get("report_source") == "model":
            add(
                "late",
                WARNING,
                "Stopped reporting",
                f"No messages for {_span(quiet)}. Others of the same model are not normally silent for more than "
                f"{_span(every)}.",
                "late_model",
                seconds=quiet,
                every=every,
            )
        else:
            add(
                "late",
                WARNING,
                "Stopped reporting",
                f"No messages for {_span(quiet)}. It should report at least every {_span(every)}.",
                "late",
                seconds=quiet,
                every=every,
            )

    if record.get("interview_state") and record.get("interview_state") != "SUCCESSFUL":
        add(
            "unidentified",
            WARNING,
            "Never identified",
            "Interview didn't complete, so the model is unknown. Try re-pairing it.",
            "unidentified",
        )

    frozen_key = None
    frozen_hours = max(0, limit_of(record, options, "frozen_hours"))
    if frozen_hours:
        for key, reading in (record.get("readings") or {}).items():
            age = _age(reading.get("changed_at"), now)
            if age is not None and age >= frozen_hours * 3600 and reading.get("reports", 0) >= 20:
                via_ha = sources.via_ha(record.get("instance"))
                add(
                    "frozen",
                    WARNING,
                    "Reading not changing",
                    f"{key.replace('_', ' ')} stuck at {reading.get('value')} for {_span(age)} across {reading['reports']} reports. "
                    + ("Try Reconfigure on its Home Assistant page." if via_ha else "Try Reconfigure."),
                    "frozen_ha" if via_ha else "frozen",
                    reading=key,
                    value=reading.get("value"),
                    seconds=int(age),
                    n=reading["reports"],
                )
                if "frozen" not in muted:
                    frozen_key = key
                break

    stuck_issue = stuck_measurement_issue(record, options, now, frozen_key)
    if stuck_issue:
        add(
            "stuck_measurement",
            WARNING,
            "Measurement stuck",
            stuck_issue["detail"],
            stuck_issue["msg"],
            **stuck_issue["params"],
        )

    odd = odd_reading_issue(record, options, now)
    if odd:
        add("impossible_reading", WARNING, odd["title"], odd["detail"], odd["msg"], **odd["params"])

    # Saved metrics from before input was checked can hold NaN or infinity: treat those as no data.
    lqi_24h = summary.get("lqi_24h") if _finite(summary.get("lqi_24h")) else None
    lqi_prev = summary.get("lqi_prev_7d") if _finite(summary.get("lqi_prev_7d")) else None
    weak_lqi = weak_limit(record, options)
    # A low reading is no problem for a device that answered every command quickly: enough commands
    # to say so (the command checks' own minimum), none missed and a typical reply that isn't slow.
    if lqi_24h is not None and lqi_24h < weak_lqi:
        if not answers_quickly(summary.get("cmd") or {}):
            add(
                "weak_signal",
                WARNING,
                "Weak signal",
                f"Average link quality {lqi_24h:.0f} over 24 h, below the limit of {weak_lqi}.",
                "weak_signal",
                lqi=round(lqi_24h),
                limit=weak_lqi,
            )
    elif lqi_24h is not None and lqi_prev and lqi_24h < lqi_prev * 0.6 and lqi_24h < 80:
        add(
            "signal_drop",
            INFO,
            "Signal dropping",
            f"Link quality {lqi_24h:.0f} today vs {lqi_prev:.0f} over the previous week.",
            "signal_drop",
            lqi=round(lqi_24h),
            prev=round(lqi_prev),
        )
    if sources.protocol_of(record.get("instance")) == "wifi":
        wifi_issues(record, summary, now, add)
    elif sources.protocol_of(record.get("instance")) == "zwave":
        zwave.issues(record, summary, options, add, WARNING, INFO)
    elif sources.protocol_of(record.get("instance")) == "bluetooth":
        bt_source.issues(record, summary, add, WARNING, INFO)
    stuck = summary.get("lqi_stuck")
    # Metrics knows when a Zigbee2MQTT message last changed a reading; for ZHA the record does.
    moved = any(
        (age := _age(reading.get("changed_at"), now)) is not None and age < STUCK_SECONDS
        for reading in (record.get("readings") or {}).values()
    )
    if isinstance(stuck, dict) and _finite(stuck.get("value")) and _finite(stuck.get("seconds")) and not moved:
        add(
            "lqi_stuck",
            INFO,
            "Link quality stuck",
            f"Link quality has read {stuck['value']:.0f} on every report for {_span(stuck['seconds'])}. "
            "The device may have stopped measuring it, so its signal checks can't be trusted until it changes.",
            "lqi_stuck",
            lqi=round(stuck["value"]),
            seconds=int(stuck["seconds"]),
        )

    battery = record.get("battery") if _finite(record.get("battery")) else None
    threshold = limit_of(record, options, "battery_percent")
    if record.get("battery_low") is True or (isinstance(battery, (int, float)) and battery <= threshold):
        has_level = isinstance(battery, (int, float))
        # The device's own low battery flag can be set while the level it reports is still high.
        flag_only = has_level and battery > threshold
        add(
            "battery_low",
            WARNING,
            "Low battery",
            f"Device reports low battery, though its level reads {battery:.0f}%."
            if flag_only
            else f"Battery at {battery:.0f}%."
            if has_level
            else "Device reports low battery.",
            "battery_low_flag" if flag_only else "battery_low" if has_level else "battery_low_reported",
            percent=round(battery) if has_level else None,
        )
    elif summary.get("battery_trust"):
        # The level can't be trusted (battery_trust.py), so the estimate is time-based: how long the
        # last battery lasted. Close to the end, that is the low battery warning for this device.
        days = summary.get("battery_estimate_days")
        if summary.get("battery_est_source") == "time" and days is not None and days < battery_trust.LOW_DAYS:
            left = int(days)
            add(
                "battery_low",
                WARNING,
                "Low battery",
                (f"About {left} day{'' if left == 1 else 's'} left" if left > 0 else "Due for a new battery now")
                + ", going by how long the last battery lasted. This is based on time, not on the level, "
                "which can't be trusted on this device.",
                "battery_low_time" if left > 0 else "battery_low_time_now",
                n=left,
            )
    else:
        days = summary.get("battery_estimate_days")
        if days is not None and days <= 45:
            add(
                "battery_soon",
                INFO,
                "Battery running down",
                f"Expected to reach 10% in about {int(days)} days.",
                "battery_soon",
                n=int(days),
            )

    update = record.get("update") or {}
    if update.get("state") == "available":
        add(
            "update",
            INFO,
            "Firmware update available",
            f"{update.get('installed_version')} → {update.get('latest_version')}",
            "update",
            installed=update.get("installed_version"),
            latest=update.get("latest_version"),
        )

    if summary.get("outages_24h", 0) >= FLAP_OUTAGES or summary.get("leaves_24h", 0) >= FLAP_LEAVES:
        parts = []
        if summary.get("outages_24h"):
            parts.append(f"went offline {summary['outages_24h']} times")
        if summary.get("leaves_24h"):
            parts.append(f"left the network {summary['leaves_24h']} times")
        add(
            "flapping",
            WARNING,
            "Keeps dropping out",
            f"In the last 24 h it {' and '.join(parts)}. Usually a weak or unstable link, a failing power supply, or a router nearby that keeps restarting.",
            "flapping",
            outages=summary.get("outages_24h") or 0,
            leaves=summary.get("leaves_24h") or 0,
        )

    chatty_limit = max(1, int(options.get("chatty_per_hour", DEFAULT_CHATTY_PER_HOUR) or DEFAULT_CHATTY_PER_HOUR))
    rate = summary.get("msg_rate_6h")
    usual = summary.get("msg_rate_prev")
    if rate is not None and rate >= chatty_limit:
        add(
            "chatty",
            WARNING,
            "Chatty device",
            f"About {rate:.0f} messages an hour (one every {3600 / rate:.1f} s) over the last 6 h. That much traffic slows the whole mesh. Raise its reporting interval or set debounce/throttle for it in Zigbee2MQTT.",
            "chatty_high",
            rate=round(rate),
            every=round(3600 / rate, 1),
        )
    elif rate is not None and usual and rate >= 5 * usual and rate >= 360:
        add(
            "chatty",
            INFO,
            "Chatty device",
            f"About {rate:.0f} messages an hour over the last 6 h, against its usual {usual:.0f}. Something changed: a stuck sensor, a reporting setting, or an automation sending commands in a loop.",
            "chatty_rise",
            rate=round(rate),
            usual=round(usual),
        )

    drain = summary.get("battery_drain")
    if drain:
        parent = summary.get("parent")
        via = f" It connects through {parent['name']} (LQI {parent['lqi']})." if parent and parent.get("name") else ""
        cold = summary.get("battery_temp") if options.get("battery_cold_cause", True) else None
        if cold is not None:
            why = (
                f" It averaged {cold:g} °C over the last week. Batteries read lower in the cold, so that may be all it is: "
                "the level comes back when it warms up. If it keeps falling, look for a weak link or a sensor stuck reporting."
            )
        else:
            why = " Often a weak link to its router (it keeps retrying), or a sensor stuck reporting."
        msg = "battery_drain_cold" if cold is not None else "battery_drain"
        add(
            "battery_drain",
            WARNING,
            "Battery draining fast",
            f"Dropped {drain['dropped']:.0f}% in the last {drain['days']} days, about {drain['factor']:.0f}× its usual rate of {drain['usual_rate']:.2f}% a day.{via}{why}",
            f"{msg}_via" if via else msg,
            dropped=round(drain["dropped"]),
            n=drain["days"],
            factor=round(drain["factor"]),
            usual_rate=round(drain["usual_rate"], 2),
            parent=parent.get("name") if via else None,
            lqi=parent.get("lqi") if via else None,
            **({"temp": cold} if cold is not None else {}),
        )

    odd = odd_behaviour_issue(summary, raised, options)
    if odd:
        add("odd_behaviour", WARNING, odd["title"], odd["detail"], odd["msg"], **odd["params"])

    lost = [b for b in record.get("lost_bindings") or [] if (_age(b.get("lost_at"), now) or 0) >= BINDING_GRACE_SECONDS]
    if lost:
        names = "; ".join(b.get("label") or b.get("key", "") for b in lost[:4]) + ("…" if len(lost) > 4 else "")
        to_coord = any(b.get("coordinator") for b in lost)
        fix = (
            "Reconfigure re-creates the reporting bindings to the coordinator."
            if to_coord
            else "Re-create it in Zigbee2MQTT on the device's Bind tab."
        )
        add(
            "binding_lost",
            WARNING,
            "Binding lost",
            f"{len(lost)} binding{'s' if len(lost) != 1 else ''} gone since {lost[0].get('lost_at', '')[:16].replace('T', ' ')} UTC: {names}. {fix}",
            "binding_lost_coordinator" if to_coord else "binding_lost",
            n=len(lost),
            since=lost[0].get("lost_at", ""),
            names=names,
        )

    orphaned = record.get("removed_target_bindings") or []
    if orphaned:
        names = "; ".join(b.get("label") or b.get("key", "") for b in orphaned[:4]) + ("…" if len(orphaned) > 4 else "")
        add(
            "binding_removed_target",
            INFO,
            "Bound to a removed device",
            f"{len(orphaned)} binding{'s' if len(orphaned) != 1 else ''} still point{'s' if len(orphaned) == 1 else ''} at a device that was removed: {names}. They take binding-table slots and send commands to nobody. Clear them, or ignore this if you're pairing that device again: its bindings then work again by themselves.",
            "binding_removed_target",
            n=len(orphaned),
            names=names,
        )

    spof = summary.get("single_point")
    if spof:
        routers = spof["routers"]
        devices = spof["devices"]
        shown = ", ".join(r["name"] for r in routers[:4]) + ("…" if len(routers) > 4 else "")
        extra = f", plus {devices} battery device{'s' if devices != 1 else ''} behind them" if devices else ""
        add(
            "single_point",
            INFO,
            "Single point of failure",
            f"In the last routing scan it was the only path to the coordinator for {len(routers)} router{'s' if len(routers) != 1 else ''} ({shown}){extra}. If it loses power they have to find another way in. Another router between them and the rest of the mesh removes the risk.",
            "single_point",
            n=len(routers),
            names=shown,
            devices=devices,
        )

    hops = summary.get("router_hops") or {}
    if hops.get("changes", 0) >= HOP_CHANGES:
        lo, hi = hops.get("lqi_min"), hops.get("lqi_max")
        quality = "" if lo is None else f" · link quality {lo}" if lo == hi else f" · link quality {lo} to {hi}"
        add(
            "router_hopping",
            INFO,
            "Changes router often",
            f"Changed router {hops['changes']} times in {HOP_DAYS} days{quality}.",
            "router_hopping",
            n=hops["changes"],
            days=HOP_DAYS,
            lqi_min=lo,
            lqi_max=hi,
        )
    slow = summary.get("ping_slow")
    if slow:
        add(
            "slow_router",
            INFO,
            "Router getting slower",
            f"Getting slower: {slow['from']} ms to {slow['to']} ms in 2 weeks. Often a failing plug or too many devices on one router.",
            "slow_router",
            from_ms=slow["from"],
            to_ms=slow["to"],
        )

    left_open = summary.get("left_open")
    # A sensor that isn't heard from says nothing about its door.
    if left_open and record.get("availability") != "offline" and not raised & {"silent", "late"}:
        add(
            "left_open",
            INFO,
            "Open longer than usual",
            f"Open for {_span(left_open['seconds'])}. "
            + (
                "At this time of day it is usually closed again within "
                if left_open["part"] is not None
                else "It is usually closed again within "
            )
            + f"{_span(left_open['usual'])}.",
            "left_open" if left_open["part"] is None else "left_open_part",
            seconds=left_open["seconds"],
            usual=left_open["usual"],
        )

    motion = summary.get("motion")
    if motion and record.get("availability") != "offline" and not raised & {"silent", "late"}:
        if motion["state"] == "stuck":
            stuck = int(now - motion["on_since"])
            add(
                "motion_blind",
                INFO,
                "Always sees motion",
                f"It has reported motion for {_span(stuck)} without a break, while nothing else in {motion['area']} "
                "noticed anybody. It used to clear.",
                "motion_stuck",
                seconds=stuck,
                area=motion["area"],
            )
        else:
            add(
                "motion_blind",
                INFO,
                "Doesn't see motion any more",
                f"It still reports, but saw nobody the last {motion['missed']} times something else in "
                f"{motion['area']} did. It usually sees motion {motion['rate']} % of those times.",
                "motion_blind",
                n=motion["missed"],
                area=motion["area"],
                percent=motion["rate"],
            )

    cold = summary.get("cold")
    if cold and cold["state"] not in ("ok", "learning"):
        found = _cold_issue(cold, summary, issues, now)
        if found:
            before = len(issues)
            add("cold_storage", *found)
            if len(issues) > before:
                # Each stage is its own problem: an alert for a slow rise mustn't swallow the one for the limit.
                issues[-1]["key"] += f":{cold['state']}"
                issues[-1]["params"] = {k: cold[k] for k in COLD_PARAMS if cold.get(k) is not None}
    standing_in = summary.get("stand_in")
    if standing_in:
        none, before = standing_in["none"], len(issues)
        entity, sensor, other = standing_in["entity"], standing_in["sensor"], standing_in["other"]
        add(
            "stand_in",
            WARNING if none else INFO,
            "Sensor and stand-in both down" if none else "Stand-in in use",
            f"{entity} is unavailable in Home Assistant: neither {sensor} nor {other} works."
            if none
            else f"{entity} has shown the reading of {other} for {_span(standing_in['seconds'])}.",
            "stand_in_none" if none else "stand_in",
            entity=entity,
            sensor=sensor,
            other=other,
            seconds=standing_in["seconds"],
        )
        if none and len(issues) > before:
            # Its own problem: an alert for the first step mustn't swallow this one.
            issues[-1]["key"] += ":none"
    drift = summary.get("settings_drift")
    if drift:
        names = [key.replace("_", " ") for key in drift["keys"]]
        shown = ", ".join(names[:3]) + ("…" if len(names) > 3 else "")
        when = {
            "rejoined": "after it was paired again",
            "firmware": "after a firmware update",
            "restarted": "after it came back on the network",
            "check": "since Shepherd last heard them",
        }.get(drift["why"], "at the same moment, without a command")
        add(
            "settings_drift",
            INFO,
            "Settings changed by themselves",
            f"Changed {when}: {shown}. Put them back or keep them on the device's page.",
            f"settings_drift_{drift['why']}",
            names=shown,
        )

    for row in summary.get("appliance") or []:
        if row.get("state") not in APPLIANCE_PROBLEMS:
            continue
        before = len(issues)
        add("appliance_power", *_appliance_issue(row))
        if len(issues) > before:
            # Each outlet and each problem is its own: a washing machine's mustn't swallow the freezer's.
            issues[-1]["key"] += f":{row['outlet'].strip('_') or 'main'}:{row['state']}"
            issues[-1]["params"] = {k: row[k] for k in APPLIANCE_PARAMS if row.get(k) is not None}

    overdue = summary.get("maintenance_overdue") or []
    if overdue:
        shown = ", ".join(task["title"] for task in overdue[:3]) + ("…" if len(overdue) > 3 else "")
        days = overdue[0]["days"]
        add(
            "maintenance_due",
            INFO,
            "Maintenance overdue",
            f"Overdue: {shown}. Due {days} day{'s' if days != 1 else ''} ago.",
            "maintenance_due",
            titles=shown,
            n=days,
        )
    replaced = _age(record.get("replaced_at"), now)
    if replaced is not None:
        heard = _age(record.get("last_seen"), now)
        wait = REPLACED_WAIT_BATTERY if record.get("power_source") == "Battery" else REPLACED_WAIT
        if (heard is None or heard >= replaced) and wait <= replaced <= REPLACED_WATCH:
            add(
                "replacement_silent",
                WARNING,
                "Not heard from since replacing",
                f"Nothing heard in the {_span(replaced)} since it replaced another device. "
                "Check it's paired, and press its button to wake it.",
                "replacement_silent",
                seconds=int(replaced),
            )
    warranty = summary.get("warranty")
    if warranty:
        days = warranty["days"]
        add(
            "warranty_ending",
            INFO,
            "Warranty ending",
            f"Warranty ends today ({warranty['until']}). Return or claim anything faulty now."
            if days == 0
            else f"Warranty ends in {days} day{'s' if days != 1 else ''} ({warranty['until']}). "
            "Return or claim anything faulty before then.",
            "warranty_ending_today" if days == 0 else "warranty_ending",
            n=days,
            date=warranty["until"],
        )
    cmd = summary.get("cmd") or {}
    slow_cmd = cmd.get("slow")
    if slow_cmd and slow_cmd.get("rise"):
        add(
            "slow_commands",
            INFO,
            "Slow to respond",
            f"Typical reply to commands {slow_cmd['median_ms']} ms over the last 24 h, against its usual {slow_cmd['usual_ms']} ms ({slow_cmd['n']} commands). Often a weaker link or a busy router on the way.",
            "slow_commands_rise",
            ms=slow_cmd["median_ms"],
            usual_ms=slow_cmd["usual_ms"],
            n=slow_cmd["n"],
        )
    elif slow_cmd:
        add(
            "slow_commands",
            INFO,
            "Slow to respond",
            f"Typical reply to commands {slow_cmd['median_ms']} ms over the last 24 h ({slow_cmd['n']} commands). Often a weak link or a busy router on the way.",
            "slow_commands",
            ms=slow_cmd["median_ms"],
            n=slow_cmd["n"],
        )
    missed_cmd = cmd.get("missed_share")
    if missed_cmd:
        add(
            "missed_commands",
            WARNING,
            "Misses commands",
            f"{missed_cmd['missed']} of {missed_cmd['n']} commands in the last 24 h got no reply within 10 s ({missed_cmd['percent']}%). Usually a weak link or a router that drops messages.",
            "missed_commands",
            missed=missed_cmd["missed"],
            n=missed_cmd["n"],
            percent=missed_cmd["percent"],
        )
    battery = summary.get("battery_device")
    if battery is None:
        battery = record.get("power_source") == "Battery" or _finite(record.get("battery"))
    result = reporting_audit(
        record.get("reportings"),
        record.get("reporting_inputs"),
        record.get("features"),
        bool(battery),
        summary.get("msg_rate_6h") if _finite(summary.get("msg_rate_6h")) else None,
        reporting_sending(record.get("reporting_sent"), now),
    )
    found = reporting_findings(result)
    if found:
        names = reporting_summary(found)
        n = len(found)
        backed = f" It sent about {result['rate']} messages an hour over the last 6 h." if result["confirmed"] else ""
        add(
            "reporting_config",
            INFO,
            "Reporting settings",
            f"{n} reporting setting{'s' if n != 1 else ''} to check: {names}.{backed} Recommended values are under Readings and reporting on the device's page.",
            "reporting_config_rate" if backed else "reporting_config",
            n=n,
            names=names,
            rate=result["rate"],
        )

    change = record.get("payload_change") or {}
    used = summary.get("payload_usage") or []
    change_age = _age(change.get("at"), now)
    if used and change.get("removed") and change_age is not None and change_age < PAYLOAD_SHOW_DAYS * 86400:
        gone = ", ".join(change["removed"])
        new = ", ".join(change.get("added") or [])
        users = [x["name"] for u in used for key in ("automations", "scripts") for x in u.get(key) or []]
        users = list(dict.fromkeys(users))
        names = ", ".join(users[:3]) + (f" (+{len(users) - 3} more)" if len(users) > 3 else "")
        entities = ", ".join(u["entity_id"] for u in used)
        firmware = change.get("firmware")
        lead = f"Since firmware {firmware}: " if firmware else ""
        what = f"{gone} gone" + (f", {new} new" if new else "")
        add(
            "payload_changed",
            INFO,
            "Sends different data",
            f"{lead}{what}. Still used by {names} ({entities}), which may stop working.",
            "payload_changed",
            gone=gone,
            new=new,
            firmware=firmware,
            entities=entities,
            names=names,
            n=len(users),
        )

    for suggestion in suggestions:
        reason = suggestion.get("reason")
        if reason == "model_new":
            detail = (
                f"A new {suggestion.get('model') or 'device'} of the same model joined while this one was offline: "
                f"{suggestion['name']} ({suggestion['ieee']}). If it's the replacement, replace this device with it."
            )
        elif reason == "model_old":
            detail = (
                f"Same model as {suggestion['name']} ({suggestion['ieee']}), which is offline or removed. "
                "If this is its replacement, replace it with this device."
            )
        else:
            detail = (
                f"Has the same name as removed device {suggestion['name']} ({suggestion['ieee']}). "
                "Link them to carry over history."
            )
        add(
            "replacement",
            INFO,
            "Possible replacement",
            detail,
            f"replacement_{reason}" if reason else "replacement",
            name=suggestion["name"],
            ieee=suggestion["ieee"],
            model=suggestion.get("model") or "",
        )
        break

    retained = summary.get("retained_commands") or []
    if retained:
        first = retained[0]
        more = len(retained) - 1
        add(
            "retained_command",
            WARNING,
            "Retained command",
            f"{first['topic']} holds {first['payload']}"
            + (f" (and {more} more)" if more else "")
            + ". The broker sends it again after every restart, so the device repeats it."
            " Usually an automation or Node-RED flow that publishes with retain on.",
            "retained_command",
            topic=first["topic"],
            payload=first["payload"],
            n=len(retained),
            topics=[r["topic"] for r in retained],
        )

    return issues


def _parent_of(record: dict | None) -> str | None:
    return (((record or {}).get("routing") or {}).get("parent") or {}).get("ieee")


def _names(names: list[str]) -> str:
    """'A', 'A and B', 'A, B and C', 'A, B, C and 3 more'."""
    shown = names[:3]
    more = len(names) - len(shown)
    if more:
        return f"{', '.join(shown)} and {more} more"
    return " and ".join([", ".join(shown[:-1]), shown[-1]]) if len(shown) > 1 else "".join(shown)


def group_router_outages(issues: list[dict], devices: dict[str, dict], options: dict, now: float) -> None:
    """Fold the offline issues of devices behind an offline router into that router's issue.

    A device is behind a router when the router is its parent in the routing scan that last saw it,
    or the parent's parent and so on while each of them is offline too. Its offline issue stays (HA
    entities read it) but gets `behind` = the highest offline router in that chain, so alerts skip it
    and the sidebar nests it. It counts from the moment the router drops, before the router's own
    offline delay passes, so a device never alerts first and the router after it. The router's issue,
    once it has one, lists the devices and gets the grouped text. Changes the issues in place.
    """
    if "offline" in set(options.get("disabled_checks") or []):
        return

    def down(ieee: str) -> bool:
        record = devices.get(ieee) or {}
        if record.get("type") != "Router" or record.get("status") != "active" or is_resting(record):
            return False
        if "offline" in active_mutes(record, now):
            return False
        if record.get("availability") == "offline":
            return True
        age = _age(record.get("availability_since"), now)
        return record.get("availability") == "online" and age is not None and age < ROUTER_BACK_GRACE

    def top(ieee: str) -> str | None:
        seen = {ieee}
        found = None
        parent = _parent_of(devices.get(ieee))
        while parent and parent not in seen and down(parent):
            seen.add(parent)
            found = parent
            parent = _parent_of(devices.get(parent))
        return found

    groups: dict[str, list[dict]] = {}
    for issue in issues:
        if issue["kind"] != "offline":
            continue
        router = top(issue["ieee"])
        if router:
            issue["behind"] = router
            groups.setdefault(router, []).append(issue)
    by_key = {issue["key"]: issue for issue in issues}
    for router, behind in groups.items():
        issue = by_key.get(f"offline:{router}")
        if issue is None or issue.get("behind"):
            continue
        behind.sort(key=lambda i: str(i.get("name") or i["ieee"]).lower())
        names = [str(i.get("name") or i["ieee"]) for i in behind]
        n = len(names)
        issue["title"] = "Router offline"
        issue["detail"] = (
            f"{n} device{'s' if n != 1 else ''} that route{'' if n != 1 else 's'} through it "
            f"{'are' if n != 1 else 'is'} offline too: {_names(names)}. Check its power first."
        )
        issue["msg"] = "router_offline"
        issue["params"] = {**(issue.get("params") or {}), "n": n, "names": names[:3], "more": max(0, n - 3)}
        issue["devices"] = [i["ieee"] for i in behind]


# Devices of one network heard last within SILENCE_WINDOW seconds of each other, this many of them and at
# least this share of the network: they went quiet together, so the cause is not in the devices.
SILENCE_WINDOW = 660
SILENCE_MIN_DEVICES = 5
SILENCE_MIN_SHARE = 0.1


def group_silences(issues: list[dict], devices: dict[str, dict], options: dict) -> None:
    """Fold the "Stopped reporting" issues of devices that went quiet at the same moment into one.

    A coordinator that hangs, restarts or is being updated silences part of its network while
    Zigbee2MQTT itself stays online. Devices already marked offline are left out: the offline rules
    group those. The device that counted as late first leads (a critical one before the others), so the
    lead stays the same while more devices join. Its issue gets `silent_devices` and the grouped text;
    the others get `behind` = it, like the devices behind an offline router. Changes the issues in place.
    """
    if options.get("group_silences", True) is False:
        return
    by_net: dict[str, list[tuple[float, dict]]] = {}
    for issue in issues:
        record = devices.get(issue["ieee"]) or {}
        if issue["kind"] != "late" or record.get("availability") == "offline":
            continue
        try:
            seen = datetime.fromisoformat(record["last_seen"]).timestamp()
        except (KeyError, TypeError, ValueError):
            continue
        by_net.setdefault(str(issue.get("instance") or ""), []).append((seen, issue))
    for net, quiet in by_net.items():
        if len(quiet) < SILENCE_MIN_DEVICES:
            continue
        quiet.sort(key=lambda item: (item[0], item[1]["ieee"]))
        cluster: list[tuple[float, dict]] = []
        start = 0
        for end in range(len(quiet)):
            while quiet[end][0] - quiet[start][0] > SILENCE_WINDOW:
                start += 1
            if end - start + 1 > len(cluster):
                cluster = quiet[start : end + 1]
        size = sum(
            1
            for record in devices.values()
            if str(record.get("instance") or "") == net
            and record.get("status") == "active"
            and record.get("type") != "Coordinator"
            and not is_resting(record)
        )
        if len(cluster) < max(SILENCE_MIN_DEVICES, SILENCE_MIN_SHARE * size):
            continue
        found = [issue for _seen, issue in sorted(cluster, key=lambda item: item[0] + item[1]["params"]["every"])]
        lead = next((issue for issue in found if issue.get("critical")), found[0])
        others = [issue for issue in found if issue is not lead]
        for issue in others:
            issue["behind"] = lead["ieee"]
        names = sorted((str(issue.get("name") or issue["ieee"]) for issue in found), key=str.lower)
        n = len(names)
        lead["title"] = f"{n} devices went quiet together"
        lead["detail"] = (
            f"{_names(names)} were all last heard at about the same time. The cause is most likely the "
            "coordinator or the network, not the devices. Check the coordinator first."
        )
        lead["msg"] = "late_together"
        lead["params"] = {**(lead.get("params") or {}), "n": n, "names": names[:3], "more": max(0, n - 3)}
        lead["silent_devices"] = [issue["ieee"] for issue in others]


def group_power_loss(issues: list[dict], devices: dict[str, dict], options: dict, now: float) -> None:
    """Fold the offline issues of mains devices in one area that dropped together into one issue.

    POWER_MIN_DEVICES or more mains devices in the same Home Assistant area, offline now, that went
    offline within POWER_WINDOW seconds of each other while at least one battery device in that area is
    still online: most likely the power there went off, not the mesh. Runs after group_router_outages,
    so devices already folded into a router's issue (and the router issues themselves) are left out:
    the router grouping wins. Counts from the moment the devices drop, before their offline delay
    passes, like the router grouping. The device that dropped first leads (of those with an offline
    issue already, a critical one first): its issue gets
    `power_area`, `power_devices` and the "Power loss in <area>?" text; the others get `behind` = it,
    so they don't alert on their own and the sidebar nests them. Changes the issues in place.
    """
    if "offline" in set(options.get("disabled_checks") or []):
        return
    offline_issue = {i["ieee"]: i for i in issues if i["kind"] == "offline"}
    by_area: dict[str, list[tuple[float, str]]] = {}
    batteries_up: dict[str, int] = {}
    for ieee, record in devices.items():
        area = record.get("area")
        if not area or record.get("status") != "active" or record.get("type") == "Coordinator" or is_resting(record):
            continue
        if record.get("availability") != "offline":
            if is_battery(record) and record.get("availability") is not None:
                batteries_up[area] = batteries_up.get(area, 0) + 1
            continue
        if not is_mains(record) or "offline" in active_mutes(record, now):
            continue
        issue = offline_issue.get(ieee)
        if issue is not None and (issue.get("behind") or issue.get("devices")):
            continue
        age = _age(record.get("availability_since"), now)
        if age is None:
            continue
        by_area.setdefault(area, []).append((now - age, ieee))
    for area, drops in by_area.items():
        if len(drops) < POWER_MIN_DEVICES or not batteries_up.get(area):
            continue
        drops.sort()
        cluster: list[tuple[float, str]] = []
        start = 0
        for end in range(len(drops)):
            while drops[end][0] - drops[start][0] > POWER_WINDOW:
                start += 1
            if end - start + 1 > len(cluster):
                cluster = drops[start : end + 1]
        if len(cluster) < POWER_MIN_DEVICES:
            continue
        # The lead carries the one alert, so it must have an issue to carry it: a device whose own
        # delay hasn't passed yet can't lead. A critical device (shorter delay) leads before the
        # others, so its alert is never held back behind a device that alerts later.
        ready = [ieee for _ts, ieee in cluster if ieee in offline_issue]
        if not ready:
            continue
        lead = next((ieee for ieee in ready if offline_issue[ieee].get("critical")), ready[0])
        others = [ieee for _ts, ieee in cluster if ieee != lead]
        for ieee in others:
            if ieee in offline_issue:
                offline_issue[ieee]["behind"] = lead
        issue = offline_issue[lead]
        names = sorted(
            (_display(devices.get(ieee) or {}) or ieee for _ts, ieee in cluster),
            key=str.lower,
        )
        n = len(cluster)
        spread = round(cluster[-1][0] - cluster[0][0])
        issue["title"] = "Power loss?"
        issue["detail"] = (
            f"{n} mains devices in {area} went offline within {spread} s of each other: {_names(names)}. "
            "Battery devices there are still online, so the Zigbee mesh is fine. Check the power in that area first."
        )
        issue["msg"] = "power_loss"
        issue["params"] = {
            **(issue.get("params") or {}),
            "area": area,
            "n": n,
            "spread": spread,
            "names": names[:3],
            "more": max(0, n - 3),
        }
        issue["power_area"] = area
        issue["power_devices"] = others
        issue["notify_title"] = f"{'Critical: ' if issue.get('critical') else ''}Power loss in {area}?"
        issue["notify_message"] = issue["detail"]


def _display(record: dict) -> str | None:
    return record.get("friendly_name") or record.get("ha_name")


def nested(issue: dict, keys: set[str]) -> bool:
    """True when the issue is shown inside another device's grouped issue of the same kind rather than on its own."""
    return bool(issue.get("behind")) and f"{issue.get('kind')}:{issue['behind']}" in keys


_RADIO_NAMES = {
    "zigbee": "Zigbee",
    "matter": "Matter",
    "wifi": "Wi-Fi",
    "zwave": "Z-Wave",
    "bluetooth": "Bluetooth",
    "picked": "Picked devices",
} | {key: source.label for key, source in sources.REGISTRY.items() if source.hub}


def radio_name(instance: Any) -> str:
    """The radio a network uses, for people: Zigbee for Zigbee2MQTT and ZHA."""
    return _RADIO_NAMES.get(sources.protocol_of(instance), "Zigbee")


def event_title(kind: str, instance: Any) -> str:
    """The alert title for a joined/left/interview event, naming the event's radio."""
    radio = radio_name(instance)
    return {
        "joined": f"{radio} device joined",
        "left": f"{radio} device left",
        "interview failed": f"{radio} interview failed",
    }.get(kind, f"{radio}: {kind}")


def alert_title(issue: dict) -> str:
    # The radio leads the title ("Bluetooth: Shed temp - Weak signal"); Zigbee for Zigbee2MQTT and ZHA.
    radio = radio_name(issue.get("instance"))
    prefix = "Critical" if issue.get("critical") else radio
    if issue.get("power_area"):
        return f"{'Critical: ' if issue.get('critical') else ''}Power loss in {issue['power_area']}?"
    if issue.get("silent_devices"):
        return f"{'Critical: ' if issue.get('critical') else ''}{radio}: {issue['title']}"
    if issue.get("devices"):
        return f"{'Critical: ' if issue.get('critical') else ''}Router offline: {issue['name']}"
    return f"{prefix}: {issue['name']} - {issue['label']}"


def alert_plan(issues: list[dict], enabled: set[str], sent: set[str]) -> tuple[list[dict], list[str], list[str]]:
    """Which issues to notify now, which keys count as notified afterwards, and which to dismiss.

    Devices behind an offline router never notify on their own: the router's alert covers them.
    One that already notified before its router went down stays notified, so it doesn't repeat.
    Once the router is back, a device still offline is a normal issue and notifies as usual.
    """
    current = {issue["key"]: issue for issue in issues if issue["kind"] in enabled}
    quiet = {key for key, issue in current.items() if issue.get("behind") or issue.get("expected")}
    to_send = [current[key] for key in sorted(set(current) - quiet - sent)]
    alerted = sorted((set(current) - quiet) | (quiet & sent))
    dismiss = sorted(sent - set(current))
    return to_send, alerted, dismiss


def uptime(record: dict, now: float, days: int = 30) -> float | None:
    outages = record.get("outages") or []
    window_start = now - days * 86400
    first = _age(record.get("first_seen"), now)
    if first is not None:
        window_start = max(window_start, now - first)
    window = now - window_start
    if window <= 3600:
        return None
    down = 0.0
    for outage in outages:
        try:
            start = datetime.fromisoformat(outage["start"]).timestamp()
            end = datetime.fromisoformat(outage["end"]).timestamp() if outage.get("end") else now
        except (KeyError, ValueError, TypeError):
            continue
        down += max(0.0, min(end, now) - max(start, window_start))
    return round(max(0.0, 100.0 * (1 - down / window)), 2)


def now_ts() -> float:
    return datetime.now(timezone.utc).timestamp()
