"""Devices that are off on purpose, as the Off Duty integration for Home Assistant says.

Off Duty (https://github.com/tempus2016/off-duty) knows when a device is meant to be off: its plug is
switched off, it is out of season, the house is on holiday. It has one binary sensor per device it
watches, which also names the devices that follow it and have no sensor of their own (a printer's
filament units, for example). While that sensor is on, no check runs on the device here either, the
same as for a stored device (storage.py), and its time offline doesn't count as an outage.

Pure functions over what Home Assistant answered, no I/O and no clock. Nothing needs setting up:
without Off Duty the answer is an empty list.

Device record
-------------
record["off_duty"] = {"since": ISO, "reason": text or None}   only while it is off duty
record["on_duty_since"] = ISO                                 when it last came back on duty
"""

from __future__ import annotations

import json
from typing import Any

MAX_REASON = 200

TEMPLATE = (
    "{% set ns = namespace(out=[]) %}{% for e in integration_entities('off_duty') %}"
    "{% set s = states[e] %}{% if e.startswith('binary_sensor.') and s %}"
    "{% set ns.out = ns.out + [{'state': s.state, 'device_id': s.attributes.device_id | default('', true),"
    " 'rule': s.attributes.rule | default('', true), 'since': s.attributes.since | default('', true),"
    " 'reason': s.attributes.reason | default('', true),"
    " 'included': s.attributes.included_devices | default([], true)}] %}"
    "{% endif %}{% endfor %}{{ ns.out | tojson }}"
)


def clean_mark(value: Any) -> dict | None:
    """The off duty mark from saved data or an answer, or None when it's missing or malformed."""
    if not isinstance(value, dict):
        return None
    since, reason = value.get("since"), value.get("reason")
    if not isinstance(since, str) or not 0 < len(since) <= 40:
        return None
    return {"since": since, "reason": reason[:MAX_REASON] if isinstance(reason, str) and reason else None}


def parse(answer: Any, now: str) -> tuple[dict[str, dict], bool] | None:
    """The devices off duty, by Home Assistant device id, and whether every sensor had an answer.

    None when Home Assistant gave no usable answer. While Home Assistant or Off Duty starts, the
    sensors are unavailable for a moment: that says nothing about the devices, so a device that was
    off duty stays so until all of them answer."""
    try:
        rows = json.loads(answer) if isinstance(answer, str) else answer
    except ValueError:
        return None
    if not isinstance(rows, list):
        return None
    marks: dict[str, dict] = {}
    included: dict[str, dict] = {}
    complete = True
    for row in rows:
        if not isinstance(row, dict):
            continue
        if row.get("state") not in ("on", "off"):
            complete = False
        # A device that must stay on has a sensor too. That one is on when the device is missing.
        elif row["state"] == "on" and row.get("rule") != "must_stay_on" and isinstance(row.get("device_id"), str):
            mark = clean_mark({"since": row.get("since") or now, "reason": row.get("reason")})
            if row["device_id"] and mark:
                marks[row["device_id"]] = mark
                ids = row.get("included")
                for device_id in ids if isinstance(ids, list) else []:
                    if isinstance(device_id, str) and device_id:
                        included.setdefault(device_id, mark)
    return {**included, **marks}, complete
