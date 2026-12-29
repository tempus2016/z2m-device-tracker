"""Parts of a device in Home Assistant's device registry.

Since Home Assistant 2026.9 one part of a device (one side of a double switch, a Shelly's second channel) can
be a child device: a registry row with a `parent_device_id` and without connections, maker or model. It comes in
the same list as the devices. A part without an area of its own is in its parent's area.

Networks where one device is one thing to track (Zigbee, Matter, Z-Wave, a hub) read the registry through
whole_devices(), so a part is never listed by itself and its entities count as the device's own."""

from __future__ import annotations

from typing import Any


def _rows(value: Any) -> list[dict]:
    return [v for v in value if isinstance(v, dict)] if isinstance(value, list) else []


def parents(registry: Any) -> dict[str, str]:
    """The id of every part to the id of the device it is a part of. A part can't have parts."""
    return {d["id"]: d["parent_device_id"] for d in _rows(registry) if d.get("id") and d.get("parent_device_id")}


def with_parents(registry: Any) -> list[dict]:
    """The registry with each part given its device ("_parent"), and that one's area when it has none itself."""
    rows = _rows(registry)
    by_id = {d["id"]: d for d in rows if d.get("id")}
    out = []
    for device in rows:
        parent = by_id.get(device.get("parent_device_id"))
        if parent:
            device = {**device, "_parent": parent, "area_id": device.get("area_id") or parent.get("area_id")}
        out.append(device)
    return out


def whole_devices(registry: Any, entities: Any) -> tuple[list[dict], list[dict]]:
    """(the devices without their parts, the entities with those of a part moved to its device). A part
    switched off in Home Assistant takes its entities with it: they are left out."""
    rows, entity_rows = _rows(registry), _rows(entities)
    parent_of = parents(rows)
    if not parent_of:
        return rows, entity_rows
    off = {d["id"] for d in rows if d.get("id") in parent_of and d.get("disabled_by")}
    return (
        [d for d in rows if not d.get("parent_device_id")],
        [
            {**e, "device_id": parent_of[e["device_id"]]} if e.get("device_id") in parent_of else e
            for e in entity_rows
            if e.get("device_id") not in off
        ],
    )


def stored(data: Any) -> list[dict]:
    """Every row of the stored device registry (core.device_registry), which keeps the parts in a list of
    their own."""
    data = data if isinstance(data, dict) else {}
    return _rows(data.get("devices")) + _rows(data.get("child_devices"))
