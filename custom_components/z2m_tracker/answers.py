"""What the "get" actions answer with, built from the app's data.

Plain functions with no Home Assistant imports. The answers leave out notes and asset details
(serials, prices), which only admins see elsewhere.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from .batteries import device_name, due_within, network_label
from .const import STATUS_ACTIVE, STATUS_REMOVED

MAX_ROWS = 500
# The Assist answers are read by a voice or an AI agent, so their lists are short.
MAX_INCIDENTS = 10
# Networks that are not a Zigbee2MQTT base topic (the app's fixed names for them).
OTHER_NETWORKS = frozenset({"zha", "matter", "wifi", "zwave", "bluetooth", "hue", "deconz", "picked"})
MAX_INCIDENT_NAMES = 5
MAX_ADVICE = 10
MAX_PLACES = 5
# The map's own limits (www/js/map.js): a parent link under 60 is weak, and another router is
# better when it hears the device at 80 or more and at least 40 above the parent.
WEAK_PARENT_LQI = 60
BETTER_LQI = 80
BETTER_GAIN = 40


def _listed(record: dict) -> bool:
    # The coordinator isn't a device to report on; frozen devices stay in the app's history only.
    return record.get("type") != "Coordinator" and not record.get("frozen")


def issue_rows(data: dict, severity: str = "warning") -> list[dict[str, Any]]:
    """Open issues, warnings first. severity: "warning", "info" or "all"."""
    devices = data.get("devices") or {}
    rows = []
    for issue in data.get("issues") or []:
        level = "warning" if issue.get("severity") == "warning" else "info"
        if severity != "all" and level != severity:
            continue
        ieee = str(issue.get("ieee") or "")
        record = devices.get(ieee) or {}
        rows.append(
            {
                "device": str(issue.get("name") or device_name(record) or ieee),
                "ieee": ieee,
                "area": record.get("area") or None,
                "network": network_label(str(issue.get("instance") or record.get("instance") or "")) or None,
                "issue": str(issue.get("label") or issue.get("kind") or ""),
                "check": str(issue.get("kind") or ""),
                "detail": str(issue.get("detail") or ""),
                "severity": level,
                "critical": bool(issue.get("critical")),
            }
        )
    rows.sort(key=lambda row: (row["severity"] != "warning", not row["critical"], row["device"].lower()))
    return rows[:MAX_ROWS]


def device_rows(data: dict, state: str = "all", area: str = "", network: str = "") -> list[dict[str, Any]]:
    """Tracked devices by name. state: "all" (on a network), "online", "offline" or "removed".
    area and network match without regard to case; network takes the name shown ("Main") or the base topic."""
    area = area.strip().lower()
    network = network.strip().lower()
    rows = []
    for record in (data.get("devices") or {}).values():
        if not _listed(record):
            continue
        status = record.get("status")
        if state == "removed":
            if status != STATUS_REMOVED:
                continue
        elif status != STATUS_ACTIVE or (state in ("online", "offline") and record.get("availability") != state):
            continue
        topic = str(record.get("instance") or "")
        if area and str(record.get("area") or "").lower() != area:
            continue
        if network and network not in (topic.lower(), network_label(topic).lower()):
            continue
        battery = record.get("battery")
        rows.append(
            {
                "device": device_name(record),
                "ieee": record["ieee"],
                "area": record.get("area") or None,
                "network": network_label(topic) or None,
                "type": record.get("type"),
                "vendor": record.get("vendor"),
                "model": record.get("model"),
                "status": status,
                "availability": record.get("availability"),
                "since": record.get("availability_since"),
                "last_seen": record.get("last_seen"),
                "battery": battery if isinstance(battery, (int, float)) and not isinstance(battery, bool) else None,
                "issues": len(record.get("issues") or []),
            }
        )
    rows.sort(key=lambda row: row["device"].lower())
    return rows[:MAX_ROWS]


def battery_answer(data: dict, days: int, low_percent: int) -> dict[str, Any]:
    """Devices that need a battery within `days` days, and what to buy after the spares in stock.

    Rechargeable devices are listed in `devices` (flagged `rechargeable`) but need nothing bought."""
    due = due_within(data, days, low_percent)
    needed: dict[str, int] = {}
    for item in due:
        if item["rechargeable"]:
            continue
        needed[item["type"]] = needed.get(item["type"], 0) + item["quantity"]
    stock = {
        str(btype): count
        for btype, count in (data.get("battery_stock") or {}).items()
        if isinstance(count, int) and not isinstance(count, bool)
    }
    return {
        "devices": [
            {
                "device": i["name"],
                "ieee": i["ieee"],
                "days": i["days"],
                "battery_type": i["type"],
                "quantity": i["quantity"],
                "rechargeable": i["rechargeable"],
            }
            for i in due[:MAX_ROWS]
        ],
        "needed": needed,
        "stock": {btype: stock[btype] for btype in needed if btype in stock},
        "to_buy": {btype: max(0, count - stock.get(btype, 0)) for btype, count in needed.items()},
    }


def _timestamp(value: Any) -> float | None:
    try:
        when = datetime.fromisoformat(str(value))
    except (TypeError, ValueError):
        return None
    return (when if when.tzinfo else when.replace(tzinfo=timezone.utc)).timestamp()


def incident_rows(data: dict, hours: int, now: datetime) -> list[dict[str, Any]]:
    """The app's incidents (related problems grouped, with a likely cause) that started in the last
    `hours` hours or are still going on, newest first."""
    since = now.timestamp() - hours * 3600
    rows = []
    for incident in data.get("incidents") or []:
        if not isinstance(incident, dict):
            continue
        start = _timestamp(incident.get("start"))
        if start is None or (start < since and not incident.get("ongoing")):
            continue
        members = [m for m in incident.get("devices") or [] if isinstance(m, dict)]
        names = [str(m.get("name") or "") for m in members if m.get("name")]
        router = incident.get("router") if isinstance(incident.get("router"), dict) else {}
        power = incident.get("power") if isinstance(incident.get("power"), dict) else {}
        rows.append(
            {
                "start": incident.get("start"),
                "end": incident.get("end"),
                "ongoing": bool(incident.get("ongoing")),
                "network": network_label(str(incident.get("instance") or "")) or None,
                "zigbee2mqtt": str(incident.get("instance") or "") not in OTHER_NETWORKS,
                "cause": str(incident.get("cause") or "unknown"),
                "router": str(router.get("name") or "") or None,
                "area": str(power.get("area") or "") or None,
                "affected": int(incident.get("affected") or len(members)),
                "recovered": int(incident.get("recovered") or 0),
                "devices": names[:MAX_INCIDENT_NAMES],
            }
        )
    rows.sort(key=lambda row: str(row["start"]), reverse=True)
    return rows[:MAX_INCIDENTS]


def _lqi(value: Any) -> float | None:
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def _on_network(record: dict) -> bool:
    return _listed(record) and record.get("status") == STATUS_ACTIVE


def router_advice(data: dict, ieee: str | None = None) -> list[dict[str, Any]]:
    """End devices on a weak link to their router, weakest first, each with the router that hears
    it better when the last routing scan found one. With `ieee`, that device whatever its link."""
    devices = data.get("devices") or {}
    rows = []
    for key, record in devices.items():
        if ieee is not None and key != ieee:
            continue
        routing = record.get("routing") or {}
        parent = routing.get("parent") or {}
        lqi = _lqi(parent.get("lqi"))
        if not _on_network(record) or record.get("type") != "EndDevice" or lqi is None:
            continue
        if lqi >= WEAK_PARENT_LQI and ieee is None:
            continue
        better = None
        if lqi < WEAK_PARENT_LQI:
            heard = [
                n
                for n in routing.get("neighbours") or []
                if isinstance(n, dict)
                and n.get("ieee") != parent.get("ieee")
                and (devices.get(n.get("ieee")) or {}).get("type") == "Router"
                and (_lqi(n.get("lqi")) or 0) >= max(BETTER_LQI, lqi + BETTER_GAIN)
            ]
            better = max(heard, key=lambda n: n["lqi"]) if heard else None
        parent_record = devices.get(parent.get("ieee")) or {}
        rows.append(
            {
                "device": device_name(record),
                "area": record.get("area") or None,
                "router": "the coordinator"
                if parent_record.get("type") == "Coordinator"
                else device_name(parent_record) or "an unknown router",
                "lqi": round(lqi),
                "weak": lqi < WEAK_PARENT_LQI,
                "better_router": device_name(devices.get(better["ieee"]) or {}) if better else None,
                "better_lqi": round(better["lqi"]) if better else None,
            }
        )
    rows.sort(key=lambda row: (row["lqi"], row["device"].lower()))
    return rows[:MAX_ADVICE]


def single_point_rows(data: dict, ieee: str | None = None) -> list[dict[str, Any]]:
    """Routers that are the only path to the coordinator for other routers, most behind them first.
    With `ieee`, only those that are that device, or that it sits behind."""
    devices = data.get("devices") or {}
    parent = (((devices.get(ieee) or {}).get("routing") or {}).get("parent") or {}).get("ieee") if ieee else None
    rows = []
    for topic, points in (data.get("single_points") or {}).items():
        for point in points if isinstance(points, list) else []:
            if not isinstance(point, dict):
                continue
            behind = [r for r in point.get("routers") or [] if isinstance(r, dict)]
            if ieee is not None:
                path = {point.get("ieee"), *(r.get("ieee") for r in behind)}
                if ieee not in path and (parent is None or parent not in path):
                    continue
            rows.append(
                {
                    "router": str(point.get("name") or ""),
                    "network": network_label(str(topic)) or None,
                    "routers_behind": len(behind),
                    "devices_behind": int(point.get("devices") or 0) + int(point.get("children") or 0),
                    "routers": [str(r.get("name") or "") for r in behind[:MAX_INCIDENT_NAMES]],
                }
            )
    rows.sort(key=lambda row: (-(row["routers_behind"] + row["devices_behind"]), row["router"].lower()))
    return rows[:MAX_ADVICE]


def placement_rows(data: dict, ieee: str | None = None) -> list[dict[str, Any]]:
    """The areas where the app says an extra plug-in router would help most, best first. With
    `ieee`, only the areas that device counts towards."""
    rows = []
    for topic, placement in (data.get("router_placement") or {}).items():
        for area in (placement or {}).get("areas") or [] if isinstance(placement, dict) else []:
            if not isinstance(area, dict) or not area.get("area"):
                continue
            members = [m for m in area.get("devices") or [] if isinstance(m, dict)]
            if ieee is not None and not any(m.get("ieee") == ieee for m in members):
                continue
            rows.append(
                {
                    "area": str(area["area"]),
                    "network": network_label(str(topic)) or None,
                    "score": int(area.get("score") or 0),
                    "routers": int(area.get("routers") or 0),
                    "devices": len(members),
                    "no_backup": int(area.get("no_backup") or 0),
                    "weak": int(area.get("weak") or 0),
                }
            )
    rows.sort(key=lambda row: (-row["score"], row["area"].lower()))
    return rows[:MAX_PLACES]


def map_advice(data: dict, ieee: str | None = None) -> dict[str, Any]:
    """The network map's advice from the last routing scan: which router a device should use,
    single points of failure and where to add a router. With `ieee`, only what concerns that device."""
    scanned = any(_on_network(r) and r.get("routing") for r in (data.get("devices") or {}).values())
    return {
        "scanned": scanned,
        "routers": router_advice(data, ieee),
        "single_points": single_point_rows(data, ieee),
        "add_router": placement_rows(data, ieee),
    }


# What a device report carries from the record as it is, for a bug report or a look at one device.
REPORT_FIELDS = (
    "type",
    "kind",
    "protocol",
    "power_source",
    "vendor",
    "model",
    "model_id",
    "manufacturer",
    "software_build_id",
    "date_code",
    "interview_state",
    "status",
    "availability",
    "availability_since",
    "first_seen",
    "last_seen",
    "lqi",
    "battery",
    "battery_low",
    "uptime_30d",
    "sources",
)
REPORT_METRICS = ("lqi_24h", "lqi_7d", "lqi_prev_7d", "battery_estimate_days")
REPORT_OUTAGES = 20
REPORT_EVENTS = 25
REDACTED = "**REDACTED**"
# With `redact` on, everything that names the device, its address or where it is.
REPORT_PRIVATE = ("friendly_name", "ieee", "area", "network", "parent", "detail")


def device_report(
    data: dict, ieee: str, app_version: str | None, integration_version: str, redact: bool = True
) -> dict[str, Any]:
    """One device's facts, signal and battery figures, outages, open issues and latest events.
    Never the note or the asset details. `redact` also hides the name, addresses, area and network,
    and the free text of issues and events, so the report can go in a public bug report."""
    record = (data.get("devices") or {})[ieee]
    metrics = record.get("metrics") or {}
    routing = record.get("routing") or {}
    update = record.get("update") or {}
    battery = record.get("battery_record") or {}
    outages = [o for o in record.get("outages") or [] if isinstance(o, dict)]
    events = [e for e in data.get("events") or [] if e.get("ieee") == ieee]
    report: dict[str, Any] = {
        "friendly_name": device_name(record),
        "ieee": ieee,
        "area": record.get("area") or None,
        "network": network_label(str(record.get("instance") or "")) or None,
        **{key: record.get(key) for key in REPORT_FIELDS},
        **{key: metrics.get(key) for key in REPORT_METRICS},
        "battery_type": battery.get("label") or battery.get("type") or None,
        "update": update.get("state"),
        "critical": bool(record.get("critical")),
        "stored": bool(record.get("stored")),
        "muted_checks": sorted(record.get("muted") or {}),
        "routing": {
            "scanned_at": routing.get("scanned_at"),
            "parent": routing.get("parent"),
            "depth": routing.get("depth"),
            "children": routing.get("children"),
            "neighbours": len(routing.get("neighbours") or []),
        },
        "outage_count": len(outages),
        "outages": [{"start": o.get("start"), "end": o.get("end")} for o in outages[-REPORT_OUTAGES:]],
        "issues": [
            {"check": str(i.get("kind") or ""), "severity": i.get("severity"), "detail": str(i.get("detail") or "")}
            for i in record.get("issues") or []
        ],
        "events": [
            {"time": e.get("time"), "kind": e.get("kind"), "detail": str(e.get("detail") or "")}
            for e in events[-REPORT_EVENTS:]
        ],
        "app_version": app_version,
        "integration_version": integration_version,
        "redacted": redact,
    }
    return _redacted(report) if redact else report


def _redacted(value: Any) -> Any:
    if isinstance(value, list):
        return [_redacted(item) for item in value]
    if isinstance(value, dict):
        return {
            key: (REDACTED if key in REPORT_PRIVATE and item not in (None, "") else _redacted(item))
            for key, item in value.items()
        }
    return value
