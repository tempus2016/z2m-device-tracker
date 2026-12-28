"""Report for a helper: one device or one network as Markdown that is safe to post in public.

Pure functions, no clock and no I/O. The report is built from the fields named in this file and nothing
else: a field added to a device's record later stays out until someone adds it here. Names, areas,
addresses, notes, asset details, entity ids and problem texts are never read. Every device in a report
gets a label instead ("Router A", "Device 1"), the same one throughout that report, and times are given
as "3 days ago".

What a device says about itself (model, vendor, firmware) is free text, so it is also cleaned: anything
that looks like an address, a link or a secret goes, and so does any name used in this home. It is then
shown as code, where Markdown makes no links or mentions.

The text is English in every language, because the people who read it on a forum or on GitHub are.
"""

from __future__ import annotations

import math
import re
from datetime import datetime
from statistics import median
from typing import Any

from feedback import redact
from health import KIND_LABELS, _span_near, uptime
from incidents import is_battery
from naming import kind_of
from storage import is_resting

TEXT_MAX = 60
MAX_OUTAGES = 5
MAX_ROUTERS = 30
MAX_OFFLINE = 20
MAX_INCIDENTS = 5
# Devices named after a problem in a network report.
MAX_NAMED = 6
OUTAGE_DAYS = 30
# About how the home is kept, not about what is wrong: no help to a helper.
LEFT_OUT = frozenset(
    {"naming", "maintenance_due", "warranty_ending", "firmware_note", "community_avoid", "replacement"}
)
ROLES = {"Router": "Router", "EndDevice": "End device", "Coordinator": "Coordinator"}
POWER = {
    "Battery": "battery",
    "Mains (single phase)": "mains",
    "Mains (3 phase)": "mains",
    "Emergency mains constantly powered": "mains",
    "Emergency mains and transfer switch": "mains",
    "DC Source": "DC",
}
INTERVIEW = {"PENDING": "not started", "IN_PROGRESS": "in progress", "FAILED": "failed"}
CAUSES = {
    "z2m_down": "the network itself went down",
    "router_offline": "a router went offline",
    "power_loss": "power loss in one room",
    "network_wide": "the whole network at once",
}

# What feedback.redact() leaves alone, because in a bug report the user typed it. In a device's own
# text none of it says anything about the device.
_LINK = re.compile(r"(?i)\b(?:https?|ftp|mqtts?|wss?)://\S*|\bwww\.\S*")
_MAC = re.compile(r"(?i)(?<![0-9a-f])(?:[0-9a-f]{2}[:-]){5,7}[0-9a-f]{2}(?![0-9a-f])")
_IPV6 = re.compile(r"(?i)(?<![\w:])(?:[0-9a-f]{0,4}:){3,7}[0-9a-f]{0,4}(?![\w:])")
_UUID = re.compile(r"(?i)\b[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\b")
_HEX = re.compile(r"(?i)(?<![0-9a-z])(?:0x)?[0-9a-f]{12,}(?![0-9a-z])|(?<![0-9a-z])0x[0-9a-f]{4}(?![0-9a-z])")
# Home networks only: any other four numbers with dots are a firmware version.
_LAN = re.compile(r"(?<![\w.])(?:192\.168|10\.\d{1,3}|172\.(?:1[6-9]|2\d|3[01]))\.\d{1,3}\.\d{1,3}(?![\w.])")
_ENTITY = re.compile(
    r"(?i)\b(?:sensor|binary_sensor|switch|light|cover|climate|lock|fan|button|event|number|select|update|"
    r"device_tracker|person|automation|script|scene|notify|media_player|camera|zone|input_\w+)\.\w+"
)
_DEVICE_NAME = re.compile(r"\[device \d+\]")


class Cleaner:
    """Makes a device's own text safe to show. `names` are the names used in this home, `hosts` its servers."""

    def __init__(self, names: list[str], hosts: list[str]) -> None:
        self.names = names
        self.hosts = [h for h in hosts if len(h) >= 3]

    def __call__(self, value: Any, listed: bool = False) -> str | None:
        """The text as Markdown code, or None without one.

        listed: the text comes from Zigbee2MQTT's own device list, so a home with a device called
        "Plug" keeps the word in "Smart Plug Mini".
        """
        if isinstance(value, bool) or not isinstance(value, (str, int, float)):
            return None
        text = "".join(c if c.isprintable() else " " for c in str(value)[:400]).replace("`", "'")
        for pattern, word in (
            (_LINK, "[link]"),
            (_MAC, "[address]"),
            (_UUID, "[address]"),
            (_IPV6, "[address]"),
            (_LAN, "[address]"),
            (_ENTITY, "[entity]"),
        ):
            text = pattern.sub(word, text)
        for host in self.hosts:
            text = re.sub(rf"(?<![\w-]){re.escape(host)}(?![\w-])", "[host]", text, flags=re.IGNORECASE)
        text = _DEVICE_NAME.sub("[name]", redact(text, [] if listed else self.names))
        text = " ".join(_HEX.sub("[address]", text).split())
        if len(text) > TEXT_MAX:
            text = text[: TEXT_MAX - 1].rstrip() + "…"
        return f"`{text}`" if text else None


def _num(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    return value


def _show(value: float) -> str:
    return f"{value:.1f}".rstrip("0").rstrip(".")


def _age(value: Any, now: float) -> float | None:
    """Seconds since an ISO time."""
    try:
        return max(0.0, now - datetime.fromisoformat(str(value).replace("Z", "+00:00")).timestamp())
    except ValueError:
        return None


def _ago(value: Any, now: float) -> str | None:
    age = _age(value, now)
    return None if age is None else f"{_span_near(age)} ago"


def _count(n: int, one: str, many: str | None = None) -> str:
    return f"{n} {one if n == 1 else many or one + 's'}"


def _letters(n: int) -> str:
    """0 -> A, 25 -> Z, 26 -> AA."""
    out = ""
    n += 1
    while n:
        n, rest = divmod(n - 1, 26)
        out = chr(65 + rest) + out
    return out


class Labels:
    """What each device is called in one report, given out in the order the report mentions them."""

    def __init__(self, devices: dict[str, dict], subject: str | None = None) -> None:
        self.devices = devices
        self.given: dict[str, str] = {subject: "This device"} if subject else {}
        self.routers = self.others = 0

    def of(self, ieee: Any) -> str:
        ieee = str(ieee)
        if ieee not in self.given:
            role = (self.devices.get(ieee) or {}).get("type")
            if role == "Coordinator":
                self.given[ieee] = "Coordinator"
            elif role == "Router":
                self.given[ieee] = f"Router {_letters(self.routers)}"
                self.routers += 1
            else:
                self.others += 1
                self.given[ieee] = f"Device {self.others}"
        return self.given[ieee]


def _model(record: dict, clean: Cleaner) -> str:
    listed = record.get("supported") is True
    parts = [clean(record.get(key), listed) for key in ("vendor", "model")]
    return " ".join(p for p in parts if p) or "unknown model"


def _section(title: str, lines: list[str | None]) -> str:
    kept = [f"- {line}" for line in lines if line]
    return f"### {title}\n\n" + "\n".join(kept) + "\n" if kept else ""


def _setup_lines(net: dict, env: dict, clean: Cleaner, now: float) -> list[str | None]:
    info = net.get("info") or {}
    version = clean(info.get("version"), True)
    adapter, firmware = clean(info.get("coordinator_type"), True), clean(info.get("firmware"), True)
    channel = _num(net.get("channel"))
    state = net.get("state") if net.get("state") in ("online", "offline") else None
    since = _ago(net.get("since"), now)
    shepherd, ha = clean(env.get("app_version"), True), clean(env.get("ha_version"), True)
    return [
        f"Network: {net['label']}" + (f" {version}" if version else ""),
        f"Adapter: {adapter or 'unknown'}" + (f", firmware {firmware}" if firmware else "")
        if adapter or firmware
        else None,
        f"Zigbee channel: {int(channel)}" if channel is not None else None,
        f"State: {state}" + (f", changed {since}" if since else "") if state else None,
        f"Home Assistant: {ha}" if ha else None,
        f"Shepherd: {shepherd}" if shepherd else None,
    ]


def _size_line(records: list[dict]) -> str:
    routers = sum(r.get("type") == "Router" for r in records)
    ends = sum(r.get("type") == "EndDevice" for r in records)
    offline = sum(_offline(r) for r in records)
    parts = [_count(routers, "router") if routers else "", _count(ends, "end device") if ends else ""]
    parts.append(f"{sum(is_battery(r) for r in records)} on battery")
    parts.append(f"{offline} offline now")
    return f"Size: {_count(len(records), 'device')} ({', '.join(p for p in parts if p)})"


def _offline(record: dict) -> bool:
    return record.get("availability") == "offline" and not is_resting(record)


def _signal_lines(record: dict, summary: dict, dbm: dict | None, limit: Any) -> list[str | None]:
    if dbm is not None:
        day, week = _num(dbm.get("avg_24h")), _num(dbm.get("avg_week"))
        return [
            f"Average of the last 24 hours: {_show(day)} dBm" if day is not None else None,
            f"Average of the week before: {_show(week)} dBm" if week is not None else None,
        ]
    last, day, week = _num(record.get("lqi")), _num(summary.get("lqi_24h")), _num(summary.get("lqi_prev_7d"))
    low = _num(limit)
    return [
        f"Link quality now: {_show(last)}" if last is not None else None,
        f"Average of the last 24 hours: {_show(day)}" if day is not None else None,
        f"Average of the week before: {_show(week)}" if week is not None else None,
        f"Counted as weak below: {_show(low)}" if low is not None and (last, day) != (None, None) else None,
    ]


def _message_lines(summary: dict) -> list[str | None]:
    day, rate, usual = (_num(summary.get(k)) for k in ("msg_24h", "msg_rate_6h", "msg_rate_prev"))
    return [
        f"Last 24 hours: {int(day)}" if day is not None else None,
        f"An hour, over the last 6 hours: {_show(rate)}" if rate is not None else None,
        f"An hour, usually: {_show(usual)}" if usual is not None else None,
    ]


def _availability_lines(record: dict, now: float) -> list[str | None]:
    state = record.get("availability") if record.get("availability") in ("online", "offline") else "not known"
    since = _ago(record.get("availability_since"), now)
    heard = _ago(record.get("last_seen"), now)
    share = uptime(record, now)
    lines = [
        ("Removed from the network" if record.get("status") == "removed" else f"Now: {state}")
        + (f", changed {since}" if since and state != "not known" else ""),
        f"Last message: {heard or 'none seen'}",
        f"Online over the last {OUTAGE_DAYS} days: {_show(share)} %" if share is not None else None,
    ]
    recent = []
    for outage in record.get("outages") or []:
        start = _age(outage.get("start"), now) if isinstance(outage, dict) else None
        if start is None or start > OUTAGE_DAYS * 86400:
            continue
        end = _age(outage.get("end"), now) if outage.get("end") else None
        lasted = "still offline" if end is None else f"for {_span_near(max(0.0, start - end))}"
        recent.append((start, f"{_span_near(start)} ago, {lasted}"))
    recent.sort()
    if recent:
        shown = "; ".join(text for _, text in recent[:MAX_OUTAGES])
        lines.append(f"Times offline in {OUTAGE_DAYS} days: {len(recent)}. Latest: {shown}")
    elif share is not None:
        lines.append(f"Times offline in {OUTAGE_DAYS} days: 0")
    return lines


def _route_lines(record: dict, labels: Labels, clean: Cleaner, hops: dict, now: float) -> list[str | None]:
    """The way to the coordinator in the last routing scan, by role."""
    routing = record.get("routing")
    if not isinstance(routing, dict) or record.get("type") == "Coordinator":
        return []
    path, seen, at = [labels.of(record["ieee"])], {record["ieee"]}, record
    while len(path) < 16:
        parent = (at.get("routing") or {}).get("parent") or {}
        ieee = parent.get("ieee")
        if not ieee or ieee in seen:
            break
        seen.add(ieee)
        at = labels.devices.get(ieee) or {}
        link = _num(parent.get("lqi"))
        model = f" ({_model(at, clean)})" if at.get("type") == "Router" else ""
        path.append(labels.of(ieee) + model + (f", link {_show(link)}" if link is not None else ""))
    scanned = _ago(routing.get("scanned_at"), now)
    children = _num(routing.get("children"))
    changes, scans = _num(hops.get("changes")), _num(hops.get("scans"))
    return [
        f"Route: {' → '.join(path)}" if len(path) > 1 else "Route: none found in the last routing scan",
        f"Devices connected straight to it: {int(children)}"
        if record.get("type") == "Router" and children is not None
        else None,
        f"Router changes: {int(changes)} in {_count(int(scans), 'scan')} over {int(hops['days'])} days"
        if changes is not None and scans
        else None,
        f"Last routing scan: {scanned}" if scanned else None,
    ]


def _known(issues: list[dict]) -> list[dict]:
    """The problems a report lists. Only their kind is used: titles and details can hold names."""
    return [i for i in issues if i.get("kind") in KIND_LABELS and i["kind"] not in LEFT_OUT]


def _intro(what: str) -> str:
    return (
        f"## Shepherd report: {what}\n\n"
        "Made to share: names, areas and addresses are left out. Labels such as Router A mean the same device "
        "throughout this report.\n"
    )


def device_report(
    ieee: str,
    devices: dict[str, dict],
    issues: list[dict],
    summary: dict,
    net: dict,
    env: dict,
    clean: Cleaner,
    now: float,
    *,
    dbm: dict | None = None,
    limit: Any = None,
    hops: dict | None = None,
) -> str:
    """One device. `devices` are the records of its network, `net` its network (see network_report)."""
    record = devices[ieee]
    labels = Labels(devices, ieee)
    update = record.get("update") if isinstance(record.get("update"), dict) else {}
    battery = _num(record.get("battery"))
    firmware = clean(record.get("software_build_id"))
    about = [
        f"Model: {_model(record, clean)}",
        f"Kind: {kind_of(record)}" if kind_of(record) else None,
        f"Role: {ROLES[record['type']]}" if record.get("type") in ROLES else None,
        f"Firmware: {firmware}" + (" (update available)" if update.get("state") == "available" else "")
        if firmware
        else None,
        f"Power: {POWER[record['power_source']]}" if record.get("power_source") in POWER else None,
        f"Battery: {_show(battery)} %" if battery is not None else None,
        "Not supported by Zigbee2MQTT" if record.get("supported") is False else None,
        f"Interview: {INTERVIEW[record['interview_state']]}" if record.get("interview_state") in INTERVIEW else None,
    ]
    mine = _known([i for i in issues if i.get("ieee") == ieee])
    active = [r for r in devices.values() if r.get("status") == "active" and r.get("type") != "Coordinator"]
    parts = [
        _intro("one device"),
        _section("Device", about),
        _section("Open problems", [f"{KIND_LABELS[i['kind']]}" for i in mine] or ["None"]),
        _section("Availability", _availability_lines(record, now)),
        _section("Signal", _signal_lines(record, summary, dbm, limit)),
        _section("Messages", _message_lines(summary)),
        _section("Route", _route_lines(record, labels, clean, hops or {}, now)),
        _section("Setup", [*_setup_lines(net, env, clean, now), _size_line(active)]),
    ]
    return "\n".join(p for p in parts if p)


def network_report(
    devices: dict[str, dict],
    issues: list[dict],
    summaries: dict[str, dict],
    net: dict,
    env: dict,
    clean: Cleaner,
    now: float,
    *,
    dbm: dict[str, dict] | None = None,
    limits: dict[str, Any] | None = None,
    incidents: list[dict] | None = None,
) -> str:
    """One network. `net` is {"label" (the source's own name), "info", "state", "since", "channel", "outages",
    "restarts", "scanned_at"}; the other arguments hold only that network's devices and problems."""
    labels = Labels(devices)
    active = {
        i: r
        for i, r in devices.items()
        if r.get("status") == "active" and r.get("type") != "Coordinator" and not is_resting(r)
    }

    def children(ieee: str) -> float:
        return _num((active[ieee].get("routing") or {}).get("children")) or 0

    # The busiest routers first, and the address only to keep the order of equal ones steady.
    routers = sorted((i for i, r in active.items() if r.get("type") == "Router"), key=lambda i: (-children(i), i))
    router_lines: list[str | None] = []
    for ieee in routers[:MAX_ROUTERS]:
        record = active[ieee]
        lqi = _num((summaries.get(ieee) or {}).get("lqi_24h"))
        bits = [_model(record, clean)]
        if isinstance(record.get("routing"), dict):
            bits.append(_count(int(children(ieee)), "device") + " connected to it")
        if lqi is not None:
            bits.append(f"link quality {_show(lqi)}")
        if _offline(record):
            bits.append("offline")
        router_lines.append(f"{labels.of(ieee)}: {', '.join(bits)}")
    if len(routers) > MAX_ROUTERS:
        router_lines.append(f"And {len(routers) - MAX_ROUTERS} more")

    by_kind: dict[str, list[str]] = {}
    for issue in _known(issues):
        by_kind.setdefault(issue["kind"], []).append(str(issue.get("ieee")))
    problems: list[str | None] = []
    for kind, where in sorted(by_kind.items(), key=lambda x: (-len(x[1]), x[0])):
        found = [i for i in dict.fromkeys(where) if i in active]
        named = ", ".join(labels.of(i) for i in found[:MAX_NAMED])
        more = f" and {len(found) - MAX_NAMED} more" if len(found) > MAX_NAMED else ""
        problems.append(f"{KIND_LABELS[kind]}: {len(where)}" + (f" ({named}{more})" if named else ""))

    down = sorted(
        (i for i, r in active.items() if _offline(r)),
        key=lambda i: (active[i].get("type") != "Router", str(active[i].get("availability_since") or ""), i),
    )
    offline: list[str | None] = []
    for ieee in down[:MAX_OFFLINE]:
        since = _ago(active[ieee].get("availability_since"), now)
        offline.append(f"{labels.of(ieee)}: {_model(active[ieee], clean)}" + (f", went {since}" if since else ""))
    if len(down) > MAX_OFFLINE:
        offline.append(f"And {len(down) - MAX_OFFLINE} more")

    unit = " dBm" if dbm is not None else ""
    levels = {
        i: _num((dbm.get(i) or {}).get("avg_24h") if dbm is not None else (summaries.get(i) or {}).get("lqi_24h"))
        for i in active
    }
    heard = {i: v for i, v in levels.items() if v is not None}
    weak = sum(1 for i, v in heard.items() if _num((limits or {}).get(i)) is not None and v < limits[i])
    rates = [v for i in active if (v := _num((summaries.get(i) or {}).get("msg_rate_6h"))) is not None]
    signal = [
        f"Middle value of the last 24 hours: {_show(median(heard.values()))}{unit}" if heard else None,
        f"Lowest: {_show(min(heard.values()))}{unit}" if heard else None,
        f"Below their limit: {_count(weak, 'device')}" if heard and dbm is None else None,
        f"Messages an hour, all devices: {_show(sum(rates))}" if rates else None,
    ]

    def recent(times: list) -> int:
        return sum(1 for x in times if (age := _age(x, now)) is not None and age <= OUTAGE_DAYS * 86400)

    outages = [o.get("start") for o in net.get("outages") or [] if isinstance(o, dict)]
    scanned = _ago(net.get("scanned_at"), now)
    stability: list[str | None] = [
        f"Network offline in {OUTAGE_DAYS} days: {_count(recent(outages), 'time')}",
        f"Restarts in {OUTAGE_DAYS} days: {recent(net.get('restarts') or [])}",
    ]
    for item in (incidents or [])[:MAX_INCIDENTS]:
        when, n = _ago(item.get("start"), now), _num(item.get("affected"))
        if when and n:
            cause = CAUSES.get(item.get("cause"))
            stability.append(
                f"{when}: {_count(int(n), 'device')} dropped together" + (f", likely cause: {cause}" if cause else "")
            )
    parts = [
        _intro("one network"),
        _section(
            "Setup",
            [
                *_setup_lines(net, env, clean, now),
                _size_line(list(active.values())),
                f"Last routing scan: {scanned}" if scanned else None,
            ],
        ),
        _section("Open problems", problems or ["None"]),
        _section("Signal and traffic", signal),
        _section("Stability", stability),
        _section("Offline now", offline),
        _section("Routers", router_lines),
    ]
    return "\n".join(p for p in parts if p)
