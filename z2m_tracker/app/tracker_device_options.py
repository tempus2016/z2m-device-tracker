"""A device's options in Zigbee2MQTT: the ones its model has (calibration, precision, ...) and the ones
every device has (retain, debounce, availability, ...).

These are kept by Zigbee2MQTT, not by the device: they say how it treats the device's messages. The settings
a device keeps itself are in tracker_settings.py.

Zigbee2MQTT takes any value, so what is sent is checked here against what the option can be. Only what
changed is sent, and None puts an option back to its default.

Part of Tracker (tracker.py): these methods use its lock and data.
"""

from __future__ import annotations

from typing import Any

from tracker_base import (
    MAX_SETTINGS,
    NEVER_COPY,
    NOT_OPTIONS,
    SETTING_VALUE_MAX,
    _finite,
    _text,
    friendly_z2m_error,
    setting_value,
)

NO_ANSWER = "No answer from Zigbee2MQTT. Check that it is running"
OPTIONS_TIMEOUT = 20
MAX_ENUM = 60
MAX_LIST = 50
MAX_HELP = 400
# Minutes: a battery device can be quiet for days before it counts as offline.
MAX_AVAILABILITY = 43200

# Options of every device. "restart": Zigbee2MQTT uses a change only after a restart.
COMMON: tuple[dict[str, Any], ...] = (
    {"key": "availability", "type": "availability"},
    {"key": "debounce", "type": "numeric", "min": 0, "max": 3600, "unit": "s", "restart": True},
    {"key": "debounce_ignore", "type": "list"},
    {"key": "throttle", "type": "numeric", "min": 0, "max": 86400, "unit": "s", "restart": True},
    {"key": "retain", "type": "binary", "default": False},
    {"key": "qos", "type": "enum", "values": [0, 1, 2]},
    {"key": "optimistic", "type": "binary", "default": True},
    {"key": "filtered_attributes", "type": "list"},
    {"key": "filtered_cache", "type": "list"},
    {"key": "filtered_optimistic", "type": "list"},
    {"key": "disable_automatic_update_check", "type": "binary", "default": False},
    {"key": "description", "type": "text"},
    {"key": "disabled", "type": "binary", "default": False, "restart": True},
)
COMMON_KEYS = frozenset(spec["key"] for spec in COMMON)


def option_specs(options: Any) -> list[dict]:
    """The plain options of a Zigbee2MQTT device definition: on/off, a number or one of a list."""
    found: dict[str, dict] = {}
    for item in options if isinstance(options, list) else []:
        if not isinstance(item, dict) or len(found) >= MAX_SETTINGS:
            continue
        key, kind = item.get("property") or item.get("name"), item.get("type")
        if not isinstance(key, str) or not key or len(key) > 80 or key in NOT_OPTIONS | COMMON_KEYS:
            continue
        if NEVER_COPY.search(key):
            continue
        spec: dict[str, Any] = {"key": key, "type": kind, "help": _text(item.get("description"), MAX_HELP)}
        if kind == "numeric":
            spec["min"] = item["value_min"] if _finite(item.get("value_min")) else None
            spec["max"] = item["value_max"] if _finite(item.get("value_max")) else None
            spec["step"] = item["value_step"] if _finite(item.get("value_step")) else None
            spec["unit"] = _text(item.get("unit"), 20)
        elif kind == "binary":
            on, off = item.get("value_on", True), item.get("value_off", False)
            if not (setting_value(on) and setting_value(off)):
                continue
            if on is not True or off is not False:
                spec["values"] = [on, off]
        elif kind == "enum":
            values = [v for v in (item.get("values") or [])[:MAX_ENUM] if setting_value(v)]
            if not values:
                continue
            spec["values"] = values
        else:
            continue
        found[key] = spec
    return list(found.values())


def _same(a: Any, b: Any) -> bool:
    return type(a) is type(b) and a == b


def clean_option(spec: dict, value: Any) -> tuple[bool, Any]:
    """(fits, the value as Zigbee2MQTT takes it). None always fits: it puts the default back."""
    kind = spec["type"]
    if value is None:
        return True, None
    if kind == "binary" and "values" not in spec:
        return isinstance(value, bool), value
    if kind in ("binary", "enum"):
        return any(_same(value, v) for v in spec["values"]), value
    if kind == "numeric":
        low, high = spec.get("min"), spec.get("max")
        fits = (
            _finite(value) and abs(value) <= 1e9 and (low is None or value >= low) and (high is None or value <= high)
        )
        return fits, value
    if kind == "availability":
        # False: never judged offline. A number: minutes of silence.
        if value is False:
            return True, False
        fits = _finite(value) and 1 <= value <= MAX_AVAILABILITY
        return fits, {"timeout": value} if fits else None
    if kind == "list":
        if not isinstance(value, list) or len(value) > MAX_LIST:
            return False, None
        names = [v.strip() for v in value if isinstance(v, str) and 0 < len(v.strip()) <= 80]
        return len(names) == len(value), list(dict.fromkeys(names))
    return isinstance(value, str) and len(value) <= SETTING_VALUE_MAX, str(value).strip() or None


def shown_option(spec: dict, value: Any) -> Any:
    """What the page shows for an option as it is in Zigbee2MQTT's configuration; None = its default."""
    if spec["type"] == "availability":
        if value is False:
            return False
        minutes = value.get("timeout") if isinstance(value, dict) else value
        return minutes if _finite(minutes) and not isinstance(minutes, bool) else None
    if spec["type"] == "list":
        return [str(v)[:80] for v in value[:MAX_LIST]] if isinstance(value, list) and value else None
    return value if setting_value(value) else None


class DeviceOptionsMixin:
    """Reading and changing one device's Zigbee2MQTT options."""

    def _option_rows(self, ieee: str) -> list[dict]:
        """Every option of a device with its value now, the model's own first. Caller holds the lock."""
        record = self.data["devices"][ieee]
        devices = self._config_devices.get(record["instance"]) or {}
        config = next((v for k, v in devices.items() if str(k).lower() == ieee and isinstance(v, dict)), {})
        own = [{**spec, "own": True} for spec in self.option_specs.get(ieee) or []]
        return [{**spec, "value": shown_option(spec, config.get(spec["key"]))} for spec in (*own, *COMMON)]

    def device_options(self, ieee: str) -> dict:
        with self.lock:
            record, error = self._admin_target(ieee)
            if record is None:
                return {"ok": False, "refused": True, "error": error}
            if record["instance"] not in self._config_devices:
                return {"ok": False, "error": "Zigbee2MQTT hasn't sent its settings yet. Try again in a minute"}
            return {"ok": True, "options": self._option_rows(ieee)}

    def set_device_options(self, ieee: str, raw: Any) -> dict:
        """Send the options that changed. {"ok", "changed", "restart_required"} or {"ok": False, "error"}."""
        with self.lock:
            record, error = self._admin_target(ieee)
            if record is None:
                return {"ok": False, "refused": True, "error": error}
            rows = {row["key"]: row for row in self._option_rows(ieee)}
            if not isinstance(raw, dict) or not raw or any(key not in rows for key in raw):
                return {"ok": False, "refused": True, "error": "This device has no such option"}
            wanted: dict[str, Any] = {}
            for key, value in raw.items():
                fits, clean = clean_option(rows[key], value)
                if not fits:
                    return {"ok": False, "refused": True, "key": key, "error": f"{key}: that value isn't allowed"}
                if not _same(shown_option(rows[key], clean), rows[key]["value"]):
                    wanted[key] = clean
            base_topic = record["instance"]
        if not wanted:
            return {"ok": True, "changed": [], "restart_required": False}
        try:
            reply = self.request(base_topic, "device/options", {"id": ieee, "options": wanted}, timeout=OPTIONS_TIMEOUT)
        except RuntimeError as err:
            return {"ok": False, "error": str(err)}
        if reply is None:
            return {"ok": False, "error": NO_ANSWER}
        if reply.get("status") != "ok":
            return {"ok": False, "error": friendly_z2m_error(reply.get("error"))}
        data = reply.get("data") if isinstance(reply.get("data"), dict) else {}
        # Zigbee2MQTT's flag stays up until it restarts, so it can be about an older change.
        restart = data.get("restart_required") is True and any(rows[key].get("restart") for key in wanted)
        return {"ok": True, "changed": sorted(wanted), "restart_required": restart}
