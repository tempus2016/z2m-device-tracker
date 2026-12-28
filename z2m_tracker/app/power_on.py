"""After a power cut: what each light, plug and switch does when the power comes back.

Pure functions, no tracker state. Zigbee2MQTT models name the setting differently (power_on_behavior,
one per outlet as power_on_behavior_l1, power_outage_memory, ...) and give it different values (previous,
restore, memory, ...). This finds the setting in a definition's exposes and sorts its values into three
behaviours the page can offer for every model: "on", "off" and "previous" (as it was before the cut).
"""

from __future__ import annotations

import re
from typing import Any

# The setting's names, each optionally with an endpoint after it: power_on_behavior_l1, ..._left.
SETTING_RE = re.compile(
    r"^(power_on_behavior|hue_power_on_behavior|power_on_state|power_outage_memory|relay_status)(?:_([a-z0-9_]+))?$"
)
MAX_PER_DEVICE = 12
BEHAVIOURS = ("on", "off", "previous")
ON = frozenset({"on", "power_on", "always_on", "default"})
OFF = frozenset({"off", "power_off", "always_off"})
PREVIOUS = frozenset({"previous", "restore", "memory", "last_state", "last", "recover", "restore_previous"})

STATE, SET, GET = 1, 2, 4


def specs(exposes: Any) -> dict:
    """What a definition's exposes say about the relay or light and its power-on setting.

    {"kind": "light", "switch" or None, "settings": {property: {"values", "access", "endpoint", "switch"}}}.
    "switch" is True for an on/off setting (its values are then [on value, off value])."""
    kind, settings = None, {}
    stack = list(exposes) if isinstance(exposes, list) else []
    while stack:
        item = stack.pop(0)
        if not isinstance(item, dict):
            continue
        sort = item.get("type")
        if sort == "light" or (sort == "switch" and kind is None):
            kind = sort
        if isinstance(item.get("features"), list):
            stack.extend(item["features"])
            continue
        prop, access = item.get("property"), item.get("access")
        match = SETTING_RE.match(prop) if isinstance(prop, str) else None
        if not match or not isinstance(access, int) or len(settings) >= MAX_PER_DEVICE:
            continue
        if sort == "enum":
            values = [v for v in item.get("values") or [] if isinstance(v, str)]
        elif sort == "binary":
            values = [item.get("value_on"), item.get("value_off")]
            if any(not isinstance(v, (str, bool)) for v in values):
                continue
        else:
            continue
        if values:
            settings[prop] = {
                "values": values,
                "access": access,
                "endpoint": match.group(2),
                "switch": sort == "binary",
            }
    return {"kind": kind, "settings": settings}


def behaviour(spec: dict, value: Any) -> str:
    """One value of a setting as "on", "off" or "previous", "other" for a value that says something else
    (toggle, a memory switched off), "unknown" when it was never received."""
    if value is None:
        return "unknown"
    if spec["switch"]:
        # An on/off setting is a memory: on brings the last state back; what off does depends on the model.
        return "previous" if value == spec["values"][0] else "other"
    text = str(value).strip().lower()
    return "on" if text in ON else "off" if text in OFF else "previous" if text in PREVIOUS else "other"


def choices(spec: dict) -> dict[str, Any]:
    """The behaviours this setting can be given, each with the value to send."""
    out: dict[str, Any] = {}
    if not spec["access"] & SET:
        return out
    for value in spec["values"]:
        found = behaviour(spec, value)
        # "on" itself wins over a value that only means it ("default").
        if found in BEHAVIOURS and (found not in out or value == found):
            out[found] = value
    return out


def accepts(spec: dict, value: Any) -> bool:
    """Whether the device lists this exact value and lets it be set."""
    return bool(spec["access"] & SET) and any(type(v) is type(value) and v == value for v in spec["values"])


def rows(ieee: str, spec: dict, values: dict) -> list[dict]:
    """The page's rows for one device: one per setting, or a single "fixed" one for a light or switch
    that has no such setting. Nothing for any other device."""
    if not spec["settings"]:
        return [{"ieee": ieee, "group": "fixed", "kind": spec["kind"]}] if spec["kind"] else []
    out = []
    for key, setting in spec["settings"].items():
        value = values.get(key)
        out.append(
            {
                "ieee": ieee,
                "key": key,
                "kind": spec["kind"],
                "endpoint": setting["endpoint"],
                "group": behaviour(setting, value),
                "value": value,
                "choices": choices(setting),
                "readable": bool(setting["access"] & GET),
            }
        )
    return out
