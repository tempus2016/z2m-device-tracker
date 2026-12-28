"""Battery to-buy list and replacement dates, worked out from the app's /api/devices payload.

Plain functions with no Home Assistant imports, so the todo and calendar platforms share them.
"""

from __future__ import annotations

import re
from datetime import date, timedelta
from typing import Any

from .const import STATUS_ACTIVE

RECENT_DAYS = 30
MAX_ESTIMATE_DAYS = 3650
# Batteries added to the to-do list by hand (through Assist), on top of what the app works out.
MAX_EXTRA_TYPES = 20
MAX_EXTRA_ADD = 99
MAX_EXTRA_COUNT = 999
MAX_TYPE_LENGTH = 40
# A battery type is a short plain name: "CR2032", "AAA", "LR44 / AG13", "18650 Li-ion".
_TYPE_RE = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9 ./+-]*[A-Za-z0-9])?")


def device_name(record: dict) -> str:
    return str(record.get("friendly_name") or record.get("ha_name") or record.get("ieee") or "")


def _parse_date(value: Any) -> date | None:
    try:
        return date.fromisoformat(str(value)[:10])
    except (TypeError, ValueError):
        return None


def clean_extras(value: Any) -> dict[str, int]:
    """The stored extras as {battery type: count}, without anything that isn't a type and a count."""
    out: dict[str, int] = {}
    for btype, count in value.items() if isinstance(value, dict) else []:
        if (
            isinstance(btype, str)
            and _TYPE_RE.fullmatch(btype)
            and len(btype) <= MAX_TYPE_LENGTH
            and isinstance(count, int)
            and not isinstance(count, bool)
            and 1 <= count <= MAX_EXTRA_COUNT
            and len(out) < MAX_EXTRA_TYPES
        ):
            out[btype] = count
    return out


def known_battery_types(data: dict) -> list[str]:
    """Battery types as the app spells them: on its shopping list and in the spares."""
    types = [str(g.get("type") or "") for g in data.get("battery_shopping") or [] if isinstance(g, dict)]
    types += [str(t) for t in data.get("battery_stock") or {}]
    return [t for t in types if t and t != "Unknown type"]


def add_extra(extras: dict[str, int], battery_type: Any, count: Any, known: list[str]) -> tuple[str, int]:
    """Add `count` batteries of a type to the extras, in place. Returns the type as stored and its
    new count. The type takes the spelling already in use ("cr2032" -> "CR2032"). ValueError, with
    a sentence for the user, for a type or count that can't go on the list."""
    wanted = " ".join(str(battery_type or "").split())
    if not wanted or len(wanted) > MAX_TYPE_LENGTH or not _TYPE_RE.fullmatch(wanted):
        raise ValueError("That is not a battery type. Give a short name such as CR2032 or AAA.")
    if isinstance(count, bool) or not isinstance(count, int) or not 1 <= count <= MAX_EXTRA_ADD:
        raise ValueError(f"The count must be a whole number from 1 to {MAX_EXTRA_ADD}.")
    spelling = {name.casefold(): name for name in [*known, *extras]}
    btype = spelling.get(wanted.casefold(), wanted)
    if btype not in extras and len(extras) >= MAX_EXTRA_TYPES:
        raise ValueError(f"The list already has {MAX_EXTRA_TYPES} added battery types. Tick some off first.")
    total = extras.get(btype, 0) + count
    if total > MAX_EXTRA_COUNT:
        raise ValueError(f"That would be more than {MAX_EXTRA_COUNT} {btype} on the list.")
    extras[btype] = total
    return btype, total


def shopping_groups(data: dict, today: date, hidden: set[str] | frozenset[str] = frozenset()) -> list[dict]:
    """The app's shopping list with a due date per group, leaving out the devices in `hidden`.

    The app drops a device from its list once it's marked replaced. `hidden` covers the
    moment between ticking an item and the integration's next read of the app.
    """
    groups = []
    for group in data.get("battery_shopping") or []:
        members = [d for d in group.get("devices") or [] if d.get("ieee") not in hidden]
        if not members:
            continue
        days = [d["days"] for d in members if isinstance(d.get("days"), (int, float))]
        count = sum(int(d.get("quantity") or 1) for d in members)
        stock = group.get("stock")
        stock = int(stock) if isinstance(stock, (int, float)) and not isinstance(stock, bool) else None
        groups.append(
            {
                "type": str(group.get("type") or "Unknown type"),
                "count": count,
                "stock": stock,
                "to_buy": max(0, count - stock) if stock is not None else None,
                "devices": members,
                "due": today + timedelta(days=max(0, round(min(days)))) if days else today,
            }
        )
    return groups


def group_summary(group: dict) -> str:
    """To-do item title: what to buy when the stock of this type is known, else how many are needed."""
    if group.get("stock") is None:
        return f"{group['type']} × {group['count']}"
    if group["to_buy"]:
        return f"{group['type']} × {group['to_buy']} to buy"
    return f"{group['type']} × {group['count']}, in stock"


def stock_line(group: dict) -> str:
    """Start of the to-do item description, comparing need with stock. Empty when stock is unknown."""
    if group.get("stock") is None:
        return ""
    return f"{group['count']} needed, {group['stock']} in stock. "


def describe_member(member: dict) -> str:
    parts = []
    battery = member.get("battery")
    parts.append(f"{round(battery)}%" if isinstance(battery, (int, float)) else "low")
    days = member.get("days")
    if isinstance(days, (int, float)):
        parts.append("due now" if days <= 0 else f"about {round(days)} days")
    if int(member.get("quantity") or 1) > 1:
        parts.append(f"takes {member['quantity']}")
    return f"{member.get('name') or member.get('ieee')} ({', '.join(parts)})"


def _battery_type(record: dict) -> tuple[str, int]:
    info = record.get("battery_record") or {}
    return str(info.get("type") or "Unknown type"), int(info.get("quantity") or 1)


def _is_battery_record(record: dict) -> bool:
    # Frozen: from a network the app no longer listens to; its history stays in the app only.
    return (
        record.get("status") == STATUS_ACTIVE and not record.get("frozen") and record.get("battery_record") is not None
    )


def recent_replacements(data: dict, today: date, days: int = RECENT_DAYS) -> list[dict]:
    """Replacements recorded in the last `days` days, grouped by date and battery type, newest first."""
    groups: dict[tuple[date, str], dict] = {}
    for record in (data.get("devices") or {}).values():
        if not _is_battery_record(record):
            continue
        btype, quantity = _battery_type(record)
        seen: set[date] = set()
        for entry in (record.get("battery_record") or {}).get("replacements") or []:
            when = _parse_date(entry.get("date"))
            if when is None or when in seen or not 0 <= (today - when).days <= days:
                continue
            seen.add(when)
            group = groups.setdefault((when, btype), {"date": when, "type": btype, "count": 0, "names": []})
            group["count"] += quantity
            group["names"].append(device_name(record))
    return sorted(groups.values(), key=lambda g: (g["date"], g["type"]), reverse=True)


def predicted_replacements(data: dict, today: date) -> list[dict]:
    """One entry per active battery device that has a battery estimate, on its predicted date."""
    out = []
    for record in (data.get("devices") or {}).values():
        if not _is_battery_record(record):
            continue
        est = (record.get("metrics") or {}).get("battery_estimate_days")
        if not isinstance(est, (int, float)) or isinstance(est, bool):
            continue
        info = record.get("battery_record") or {}
        out.append(
            {
                "ieee": record["ieee"],
                "name": device_name(record),
                "date": today + timedelta(days=min(max(0, round(est)), MAX_ESTIMATE_DAYS)),
                "label": str(info.get("label") or info.get("type") or ""),
                "battery": record.get("battery"),
            }
        )
    return sorted(out, key=lambda e: (e["date"], e["name"].lower()))


def past_replacements(data: dict) -> list[dict]:
    """Every recorded replacement, plus a newer Battery Notes date the app merged in."""
    out = []
    for record in (data.get("devices") or {}).values():
        if record.get("battery_record") is None:
            continue
        info = record["battery_record"]
        dates: set[date] = set()
        for entry in info.get("replacements") or []:
            when = _parse_date(entry.get("date"))
            if when is None or when in dates:
                continue
            dates.add(when)
            out.append(
                {
                    "ieee": record["ieee"],
                    "name": device_name(record),
                    "date": when,
                    "label": str(info.get("label") or info.get("type") or ""),
                    "source": str(entry.get("source") or ""),
                    "note": str(entry.get("note") or ""),
                }
            )
        last = _parse_date(info.get("last_replaced"))
        if last is not None and last not in dates:
            out.append(
                {
                    "ieee": record["ieee"],
                    "name": device_name(record),
                    "date": last,
                    "label": str(info.get("label") or info.get("type") or ""),
                    "source": "Battery Notes",
                    "note": "",
                }
            )
    return sorted(out, key=lambda e: (e["date"], e["name"].lower()))


def due_within(data: dict, days: int, low_percent: int) -> list[dict]:
    """Active battery devices that need a battery within `days` days: the estimate says so, the
    device reports its battery low, or the level is at or under the alert limit. Soonest first."""
    out = []
    for record in (data.get("devices") or {}).values():
        if not _is_battery_record(record):
            continue
        est = (record.get("metrics") or {}).get("battery_estimate_days")
        est = est if isinstance(est, (int, float)) and not isinstance(est, bool) else None
        level = record.get("battery")
        limit = (record.get("limits") or {}).get("battery_percent")
        limit = limit if isinstance(limit, (int, float)) and not isinstance(limit, bool) else low_percent
        low = record.get("battery_low") is True or (
            isinstance(level, (int, float)) and not isinstance(level, bool) and level <= limit
        )
        if not low and (est is None or est > days):
            continue
        btype, quantity = _battery_type(record)
        out.append(
            {
                "ieee": record["ieee"],
                "name": device_name(record),
                "days": 0 if low and est is None else max(0, round(est)) if est is not None else 0,
                "type": btype,
                "quantity": quantity,
                "rechargeable": bool((record.get("battery_record") or {}).get("rechargeable")),
            }
        )
    return sorted(out, key=lambda e: (e["days"], e["name"].lower()))


def to_replace_within(data: dict, days: int, low_percent: int) -> list[dict]:
    """`due_within` without the rechargeable devices: those need charging, not a new battery."""
    return [item for item in due_within(data, days, low_percent) if not item["rechargeable"]]


def network_label(topic: str) -> str:
    """A network's name as the cards show it: "Main" for the default Zigbee2MQTT base topic."""
    known = {
        "zigbee2mqtt": "Main",
        "zha": "ZHA",
        "matter": "Matter",
        "wifi": "Wi-Fi",
        "zwave": "Z-Wave",
        "bluetooth": "Bluetooth",
        "hue": "Philips Hue",
        "deconz": "deCONZ",
        "picked": "Picked devices",
    }
    if topic in known:
        return known[topic]
    text = topic.removeprefix("zigbee2mqtt").replace("_", " ").replace("-", " ").strip()
    return (text[:1].upper() + text[1:]) if text else topic
