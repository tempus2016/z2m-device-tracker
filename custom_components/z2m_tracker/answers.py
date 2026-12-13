"""What the "get" actions answer with, built from the app's data.

Plain functions with no Home Assistant imports. The answers leave out notes and asset details
(serials, prices), which only admins see elsewhere.
"""

from __future__ import annotations

from typing import Any

from .batteries import device_name, due_within, network_label
from .const import STATUS_ACTIVE, STATUS_REMOVED

MAX_ROWS = 500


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
