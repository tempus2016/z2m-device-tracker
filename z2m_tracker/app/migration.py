"""Moving devices from ZHA to Zigbee2MQTT, or back: the order, what each device needs, and the stored plan.

Pure functions, no I/O, no lock (tracker_migration.py has those, app_migration.py talks to Home Assistant).
The user pairs every device again; nothing here sends anything to a device or takes one off a network.

One IEEE address is one device in Shepherd, whichever network lists it. Its record says which network it
is on ("instance"). While both networks list it (ZHA and Zigbee2MQTT keep a device until it is removed
there), one of the two lists has to be ignored, or the record would swap networks with every list:
  during a move   the new network's list, until the user confirms the device ("Carry over")
  after that      the old network's list, until the device is gone from it ("twin_on" on the record)

A device in a move: waiting, seen (the new network lists it), carried (confirmed: its record is on the new
network), done (carried, and gone from the old network or ticked off) or skipped.
"""

from __future__ import annotations

import math
from collections import deque
from typing import Any

from history_import import IEEE_RE
from incidents import is_mains
from sources import stack_of
from zha import zha_ieee

WAITING, SEEN, CARRIED, DONE, SKIPPED = "waiting", "seen", "carried", "done", "skipped"
STATES = (WAITING, SEEN, CARRIED, DONE, SKIPPED)
KINDS = ("router", "mains", "battery")
# How long the silence alerts of a device stay quiet after "I'm moving this one now".
QUIET = 2 * 3600
# After this long without the network a device is on, the other network's list counts again.
NET_GONE = 86400
MAX_DEVICES = 1000
MAX_LIST = 60
MAX_TEXT = 200
# What can be carried to the new side besides the record itself, which always moves.
CARRY = ("name", "area", "entity_ids")

# Entity domains that are what a device is for: one on each side is the same thing, whatever its class.
MAIN_DOMAINS = frozenset(
    {"light", "switch", "cover", "climate", "lock", "fan", "siren", "valve", "alarm_control_panel", "humidifier"}
)
CLASS_DOMAINS = frozenset({"sensor", "binary_sensor"})
# The two sides choose between these for the same contact or motion sensor.
SAME_CLASS = {"window": "door", "opening": "door", "garage_door": "door", "occupancy": "motion", "presence": "motion"}


# ------------------------------------------------------------------ the order


def hops(records: dict[str, dict]) -> dict[str, int]:
    """How many steps each device of one network is from its coordinator, over the links of the last routing
    scan. Devices the scan didn't reach are missing."""
    near: dict[str, set[str]] = {}
    for ieee, record in records.items():
        for link in (record.get("routing") or {}).get("neighbours") or []:
            other = link.get("ieee") if isinstance(link, dict) else None
            if other in records:
                near.setdefault(ieee, set()).add(other)
                near.setdefault(other, set()).add(ieee)
    out = {ieee: 0 for ieee, record in records.items() if record.get("type") == "Coordinator"}
    queue = deque(out)
    while queue:
        ieee = queue.popleft()
        for other in sorted(near.get(ieee, ())):
            if other not in out:
                out[other] = out[ieee] + 1
                # A battery device passes nothing on.
                if records[other].get("type") == "Router":
                    queue.append(other)
    return out


def kind_of(record: dict) -> str:
    return "router" if record.get("type") == "Router" else "mains" if is_mains(record) else "battery"


def order(rows: dict[str, dict]) -> list[str]:
    """Routers first, nearest the coordinator first, as the new network needs them to reach further. Then the
    other mains devices, then the battery ones, room by room."""

    def key(item: tuple[str, dict]) -> tuple:
        ieee, row = item
        far = row["hops"] if row["hops"] is not None else math.inf
        place = (str(row["area"] or "\uffff").casefold(), str(row["name"] or ieee).casefold(), ieee)
        return KINDS.index(row["kind"]), far if row["kind"] == "router" else 0, *place

    return [ieee for ieee, _ in sorted(rows.items(), key=key)]


# ------------------------------------------------------------------ Home Assistant's entities


def ha_device(devices: list[dict], ieee: str, stack: str) -> dict | None:
    """The Home Assistant device one side made for an address. ZHA and Zigbee2MQTT each make their own."""
    for device in devices:
        for identifier in device.get("identifiers") or []:
            if len(identifier) < 2:
                continue
            if stack == "zha":
                found = identifier[0] == "zha" and zha_ieee(identifier[1]) == ieee
            else:
                found = identifier[0] == "mqtt" and str(identifier[1]).lower() == f"zigbee2mqtt_{ieee}"
            if found:
                return device
    return None


def entities_of(device_id: str, stack: str, entities: list[dict], states: list[dict]) -> list[list]:
    """[entity id, device class] of a device's entities on one side, without disabled and settings entities.
    The registry list has no device class, so that comes from the states."""
    classes = {
        s["entity_id"]: (s.get("attributes") or {}).get("device_class")
        for s in states
        if isinstance(s, dict) and s.get("entity_id")
    }
    platform = "zha" if stack == "zha" else "mqtt"
    out = []
    for entity in entities:
        entity_id = entity.get("entity_id")
        if (
            not entity_id
            or entity.get("device_id") != device_id
            or entity.get("platform") != platform
            or entity.get("disabled_by")
        ):
            continue
        kind = classes.get(entity_id)
        if entity.get("entity_category") and kind != "battery":
            continue
        out.append([entity_id, kind if isinstance(kind, str) else None])
    return sorted(out, key=lambda e: e[0])


def match_entities(old: list[list], new: list[list]) -> tuple[list[tuple[str, str]], list[str]]:
    """([(the new entity's id, the old id it should take)], the old ids nothing was matched to).

    ZHA and Zigbee2MQTT name their entities in unrelated ways, so only what can't be anything else is matched:
    one light with one light, one temperature with one temperature. Two of a kind (a double switch) are left
    to the user, as a guess could swap them."""

    def grouped(entities: list[list]) -> dict[tuple, list[str]]:
        out: dict[tuple, list[str]] = {}
        for entity_id, kind in entities:
            domain = entity_id.split(".", 1)[0]
            if domain in MAIN_DOMAINS:
                out.setdefault((domain, None), []).append(entity_id)
            elif domain in CLASS_DOMAINS and kind:
                out.setdefault((domain, SAME_CLASS.get(kind, kind)), []).append(entity_id)
        return out

    before, after = grouped(old), grouped(new)
    pairs = {key: (ids[0], after[key][0]) for key, ids in before.items() if len(ids) == 1 == len(after.get(key, []))}
    matched = {wanted for wanted, _ in pairs.values()}
    moves = sorted((current, wanted) for wanted, current in pairs.values() if current != wanted)
    return moves, [entity_id for entity_id, _ in old if entity_id not in matched]


# ------------------------------------------------------------------ the stored plan


def opposite(old: str, new: str) -> bool:
    """One is ZHA and the other a Zigbee2MQTT network."""
    return {stack_of(old), stack_of(new)} == {"zha", "z2m"}


def _text(value: Any) -> str | None:
    return value[:MAX_TEXT] if isinstance(value, str) and value else None


def _number(value: Any) -> float | None:
    fine = isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
    return value if fine and value >= 0 else None


def _texts(value: Any) -> list[str]:
    return [text for v in value[:MAX_LIST] if (text := _text(v))] if isinstance(value, list) else []


def clean_steps(raw: Any) -> list[dict]:
    """How each part of a carry-over ended: {"key", "ok", "detail"}."""
    return [
        {"key": s["key"], "ok": s.get("ok") is True, "detail": _text(s.get("detail")) or ""}
        for s in (raw if isinstance(raw, list) else [])
        if isinstance(s, dict) and s.get("key") in CARRY
    ]


def clean_row(raw: Any) -> dict | None:
    """One device of a stored plan, or None. Whatever is wrong with it is left out."""
    if not isinstance(raw, dict) or raw.get("state") not in STATES or raw.get("kind") not in KINDS:
        return None
    entities = [
        [e[0], _text(e[1])]
        for e in (raw.get("entities") if isinstance(raw.get("entities"), list) else [])[:MAX_LIST]
        if isinstance(e, list) and len(e) == 2 and isinstance(e[0], str) and "." in e[0]
    ]
    uses = raw.get("uses")
    return {
        "state": raw["state"],
        "kind": raw["kind"],
        "name": _text(raw.get("name")),
        "area": _text(raw.get("area")),
        "hops": _number(raw.get("hops")),
        "groups": _texts(raw.get("groups")),
        "bindings": _texts(raw.get("bindings")),
        "settings": _texts(raw.get("settings")),
        "entities": entities,
        # None: Home Assistant's automations had not been read when the plan was made.
        "uses": [
            {
                "kind": _text(u.get("kind")) or "automation",
                "name": _text(u.get("name")) or "?",
                "id": _text(u.get("id")),
            }
            for u in uses[:MAX_LIST]
            if isinstance(u, dict)
        ]
        if isinstance(uses, list)
        else None,
        "seen_at": _number(raw.get("seen_at")),
        "quiet_until": _number(raw.get("quiet_until")),
        "steps": clean_steps(raw.get("steps")),
    }


def clean(raw: Any) -> dict | None:
    """A stored or restored plan, or None when it isn't one."""
    if not isinstance(raw, dict) or not isinstance(raw.get("devices"), dict):
        return None
    old, new = raw.get("from"), raw.get("to")
    if not isinstance(old, str) or not isinstance(new, str) or not opposite(old, new):
        return None
    rows = {
        ieee: row
        for ieee, value in list(raw["devices"].items())[:MAX_DEVICES]
        if IEEE_RE.match(ieee) and (row := clean_row(value))
    }
    if not rows:
        return None
    return {
        "from": old,
        "to": new,
        "started": _number(raw.get("started")) or 0,
        "paused": raw.get("paused") is True,
        "devices": rows,
    }


def counts(rows: dict[str, dict]) -> dict[str, int]:
    return {state: sum(1 for r in rows.values() if r["state"] == state) for state in STATES}
