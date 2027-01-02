"""Constants for Shepherd, and the pure rules for what goes into Repairs (no HA imports)."""

from __future__ import annotations

import re

DOMAIN = "z2m_tracker"
VERSION = "4.6.0-beta.1"

CONF_APP_URL = "app_url"
# The app's API token, entered by hand when there is no Supervisor to hand it over (plain Docker).
CONF_TOKEN = "token"
CONF_REPAIRS = "repairs"
# Off: no calendar or to-do entities, so Home Assistant adds no Calendar or To-do sidebar panel for them.
CONF_CALENDAR_TODO = "calendar_todo"
DEFAULT_APP_URL = "http://local-z2m-tracker:8099"
APP_SLUG_SUFFIX = "z2m_tracker"
APP_PORT = 8099
# Supervisor discovery service the app announces itself with (address and API token).
DISCOVERY_SERVICE = "z2m_tracker"

SIGNAL_UPDATED = f"{DOMAIN}_updated"

URL_BASE = "/z2m_tracker"
CARD_FILE = "z2m-tracker-card.js"
CARDS_FILE = "z2m-tracker-cards.js"
I18N_FILE = "z2m-tracker-i18n.js"

# What the dashboard cards read from a device record. The rest (history, readings, routing, notes)
# stays in the app: a card that gets the whole record downloads far more than it draws.
CARD_FIELDS = (
    "ieee",
    "instance",
    "friendly_name",
    "names",
    "ha_name",
    "area",
    "type",
    "status",
    "availability",
    "battery",
    "battery_low",
    "battery_record",
    "limits",
    "issues",
    "rssi",
    "rssi_summary",
    "reboots_week",
)

STATUS_ACTIVE = "active"
STATUS_REMOVED = "removed"


_RADIO_NAMES = {
    "bluetooth": "Bluetooth",
    "wifi": "Wi-Fi",
    "matter": "Matter",
    "zwave": "Z-Wave",
    "hue": "Philips Hue",
    "deconz": "deCONZ",
    "picked": "Picked devices",
}


def radio_name(instance: object) -> str:
    """The radio a Repairs title names for an issue's network: Zigbee for Zigbee2MQTT base topics and ZHA.
    Mirrors the app's alert titles (health.py); the integration can't import the app."""
    return _RADIO_NAMES.get(str(instance or ""), "Zigbee")


def serious_repair(issue: dict) -> str | None:
    """The Repairs translation key for a serious problem (a critical device offline, a Zigbee2MQTT
    network offline, a coordinator backup problem), or None for any other issue."""
    kind = issue.get("kind")
    if kind == "offline" and issue.get("critical"):
        return "critical_offline"
    if kind == "network_offline" and issue.get("expected"):
        # It goes offline at this time most days and comes back: listed in the app, not a repair.
        return None
    if kind in ("network_offline", "coordinator_backup"):
        return str(kind)
    return None


def repairs_on(options: dict) -> bool:
    """False while the app's alerts or its "Show problems in HA Repairs" switch are off."""
    return options.get("alerts_enabled") is not False and options.get("ha_repairs") is not False


def repairs_wanted(issues: list[dict], options: dict, limit: int) -> dict[str, dict]:
    """The app's issues to show in Repairs, by issue ID: warnings, checks set to notify and the
    serious problems. Serious ones come first, so a flood of other issues can't push them out.
    A device behind an offline router (or folded into another device's issue) is covered by that issue."""
    notify = set(options.get("notify_checks") or []) - set(options.get("disabled_checks") or [])
    keys = {str(issue.get("key", "")) for issue in issues}
    wanted: dict[str, dict] = {}
    for issue in sorted(issues, key=lambda issue: serious_repair(issue) is None):
        if issue.get("behind") and f"{issue.get('kind')}:{issue['behind']}" in keys:
            continue
        if len(wanted) >= limit:
            # A flood of (possibly spoofed) devices must not bury real problems in Settings > Repairs.
            break
        if serious_repair(issue) or issue.get("severity") == "warning" or issue.get("kind") in notify:
            wanted["issue_" + re.sub(r"[^a-z0-9_]+", "_", str(issue.get("key", "")).lower())] = issue
    return wanted


def card_device(record: dict) -> dict:
    """A device record cut down to what the dashboard cards draw."""
    item = {key: record[key] for key in CARD_FIELDS if key in record}
    estimate = (record.get("metrics") or {}).get("battery_estimate_days")
    if estimate is not None:
        item["metrics"] = {"battery_estimate_days": estimate}
    return item


# What the single-device card adds to a device's card view. These change with every message
# (signal, last seen), so they stay out of CARD_FIELDS and the live updates: the card asks for them.
DETAIL_FIELDS = ("vendor", "model", "kind", "power_source", "lqi", "last_seen")
DETAIL_EVENTS = 4


def card_detail(record: dict, events: list[dict]) -> dict:
    """One device for the single-device card: what it is, signal and last seen, the battery and
    signal history as [time, value] points, and its latest events (newest first)."""
    metrics = record.get("metrics") or {}
    ieee = record.get("ieee")
    own = [event for event in events if event.get("ieee") == ieee][-DETAIL_EVENTS:]
    return {
        "ieee": ieee,
        **{key: record.get(key) for key in DETAIL_FIELDS},
        "battery_spark": metrics.get("battery_spark") or [],
        "lqi_spark": metrics.get("lqi_spark") or [],
        "events": [{"time": event.get("time"), "kind": event.get("kind")} for event in reversed(own)],
    }


# The floor plan card. A floor's id as the app makes it, and the image types the app stores.
FLOOR_ID_RE = re.compile(r"^[a-z0-9]{1,32}\Z")
FLOORPLAN_URL = "/api/z2m_tracker/floorplan/{floor_id}"
# The app takes images up to this size.
FLOORPLAN_MAX_BYTES = 5_000_000


def card_floorplans(plan: object, devices: dict) -> list[dict]:
    """The app's floors for the floor plan card: id, name, the image's revision (None without an
    image) and where each device sits, as fractions of the image. Devices the cards don't get
    (frozen ones, ones the app no longer has) are left out."""
    out = []
    floors = plan.get("floors") if isinstance(plan, dict) else None
    for floor in floors if isinstance(floors, list) else ():
        if not isinstance(floor, dict):
            continue
        fid, name = floor.get("id"), floor.get("name")
        if not isinstance(fid, str) or not FLOOR_ID_RE.match(fid) or not isinstance(name, str):
            continue
        positions = {}
        raw = floor.get("positions")
        for ieee, point in raw.items() if isinstance(raw, dict) else ():
            record = devices.get(ieee)
            if not isinstance(record, dict) or record.get("frozen"):
                continue
            if (
                isinstance(point, list)
                and len(point) == 2
                and all(_number(v) is not None and 0 <= v <= 1 for v in point)
            ):
                positions[ieee] = [point[0], point[1]]
        image = floor.get("image")
        out.append(
            {
                "id": fid,
                "name": name,
                "image": image if isinstance(image, int) and not isinstance(image, bool) else None,
                "positions": positions,
            }
        )
    return out


def floorplan_revision(plan: object, floor_id: object) -> int | None:
    """The revision of a floor's image, or None for a floor that isn't there or has no image."""
    for floor in card_floorplans(plan, {}):
        if floor["id"] == floor_id:
            return floor["image"]
    return None


def image_content_type(data: bytes) -> str | None:
    """The content type of a PNG, JPEG or WebP image from its first bytes, or None for anything
    else: what the browser is told never comes from the app's answer alone."""
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def etag_matches(header: object, etag: str) -> bool:
    """Whether an If-None-Match header names this ETag (weak or strong, or "*")."""
    tags = [tag.strip().removeprefix("W/") for tag in str(header or "").split(",")]
    return "*" in tags or etag in tags


# The app's mesh score weights (z2m_tracker/app/mesh_score.py), to name the part that costs most.
SCORE_WEIGHTS = {"online": 40, "lqi": 20, "backup": 20, "problems": 20}
SCORE_FIELDS = ("score", "online", "total", "lqi", "signal", "backup", "backup_of", "problems")
# The incidents card shows a handful; the app keeps up to 50.
CARD_INCIDENTS = 20


def _number(value: object) -> float | None:
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def card_scores(scores: object) -> dict[str, dict]:
    """Each network's mesh score for the score card: the score and its numbers, the score a week
    ago, and `worst`, the part that costs the most points (None at full marks). No 30-day trend."""
    out: dict[str, dict] = {}
    for topic, entry in scores.items() if isinstance(scores, dict) else ():
        if not isinstance(entry, dict) or _number(entry.get("score")) is None:
            continue
        parts = entry.get("parts") if isinstance(entry.get("parts"), dict) else {}
        lost = {
            key: SCORE_WEIGHTS[key] * (1 - share)
            for key, share in parts.items()
            if key in SCORE_WEIGHTS and _number(share) is not None
        }
        worst = max(lost, key=lambda key: lost[key]) if lost else None
        week = entry.get("week") if isinstance(entry.get("week"), dict) else {}
        out[str(topic)] = {
            **{key: entry[key] for key in SCORE_FIELDS if _number(entry.get(key)) is not None},
            "week": _number(week.get("score")),
            "worst": worst if worst and lost[worst] >= 0.5 else None,
        }
    return out


def card_incidents(incidents: object, limit: int = CARD_INCIDENTS) -> list[dict]:
    """The app's newest incidents for the incidents card: what, where, when and whether it is over.
    The device and event lists stay in the app."""
    out = []
    for incident in incidents if isinstance(incidents, list) else ():
        if not isinstance(incident, dict):
            continue
        router = incident.get("router") if isinstance(incident.get("router"), dict) else {}
        power = incident.get("power") if isinstance(incident.get("power"), dict) else {}
        out.append(
            {
                "id": incident.get("id"),
                "instance": incident.get("instance"),
                "start": incident.get("start"),
                "end": incident.get("end"),
                "ongoing": bool(incident.get("ongoing")),
                "cause": incident.get("cause"),
                "router": router.get("name") or router.get("ieee"),
                "area": power.get("area"),
                "affected": incident.get("affected") or 0,
                "recovered": incident.get("recovered") or 0,
            }
        )
        if len(out) >= limit:
            break
    return out


# The update card shows a handful of rows; the app keeps the whole list.
CARD_UPDATE_MODELS = 50


def card_updates(updates: object) -> list[dict]:
    """The Zigbee2MQTT updates that are waiting, for the update card: the versions, which devices each one
    names and the first line about them."""

    def first(lines: object) -> dict | None:
        rows = [x for x in lines if isinstance(x, dict)] if isinstance(lines, list) else []
        return {"kind": rows[0].get("kind"), "text": rows[0].get("text"), "more": len(rows) - 1} if rows else None

    out = []
    for entry in updates if isinstance(updates, list) else ():
        if not isinstance(entry, dict) or not entry.get("latest"):
            continue
        models = []
        for model in entry.get("models") or []:
            line = first(model.get("lines"))
            if line:
                devices = [{"ieee": x.get("ieee"), "name": x.get("name")} for x in model.get("devices") or []]
                models.append({"devices": devices, **line})
        out.append(
            {
                "version": entry.get("version"),
                "latest": entry["latest"],
                "networks": entry.get("networks") or [],
                "notes": first(entry.get("notes")),
                "adapter": first(entry.get("adapter")),
                "models": models[:CARD_UPDATE_MODELS],
            }
        )
    return out


def view_changes(old: dict, new: dict) -> dict | None:
    """What an open card needs to turn the data it has (`old`) into `new`: the devices that are new
    or different, the ones that are gone, and the other parts that changed. None when nothing did."""
    before = {device["ieee"]: device for device in old.get("devices") or []}
    after = {device["ieee"]: device for device in new.get("devices") or []}
    devices = [device for ieee, device in after.items() if before.get(ieee) != device]
    removed = [ieee for ieee in before if ieee not in after]
    rest = {key: value for key, value in new.items() if key != "devices" and old.get(key) != value}
    if not (devices or removed or rest):
        return None
    return {"devices": devices, "removed": removed, "rest": rest}


# The kinds of event the app records, as the Activity event entity's event types (spaces and
# hyphens become underscores). A kind a newer app adds arrives as "other", with the app's own
# word for it in the `kind` attribute.
ACTIVITY_KINDS = (
    "added",
    "joined",
    "rejoined",
    "re-paired",
    "left",
    "removed",
    "offline",
    "online",
    "renamed",
    "moved",
    "replaced",
    "replaced by",
    "linked",
    "rebooted",
    "stored",
    "unstored",
    "battery replaced",
    "battery change suggested",
    "update available",
    "firmware update started",
    "firmware updated",
    "firmware update failed",
    "firmware update stopped",
    "firmware update waits for the device",
    "coordinator firmware updated",
    "reconfigured",
    "reconfigure failed",
    "model changed",
    "payload changed",
    "binding added",
    "binding removed",
    "binding restored",
    "binding restore failed",
    "binding restore requested",
    "binding change accepted",
    "unbound",
    "bound to removed device",
    "bindings cleared",
    "clearing bindings failed",
    "reporting changed",
    "reporting change failed",
    "maintenance done",
    "network online",
    "network offline",
    "zigbee2mqtt restarted",
    "restart asked for",
    "interviewed again",
    "set up again",
    "interview again failed",
    "zigbee2mqtt updated",
    "routing scanned",
    "install code added",
    "touchlink reset",
    "settings changed",
    "device list held",
)
ACTIVITY_OTHER = "other"


def activity_type(kind: object) -> str:
    """The event type for one of the app's event kinds."""
    return re.sub(r"[ -]", "_", str(kind)) if kind in ACTIVITY_KINDS else ACTIVITY_OTHER


ACTIVITY_TYPES = [*(activity_type(kind) for kind in ACTIVITY_KINDS), ACTIVITY_OTHER]


def event_marker(event: dict) -> tuple:
    return (event.get("time"), event.get("ieee"), event.get("kind"), event.get("detail"))


def events_after(events: list[dict], marker: tuple | None, limit: int = 20) -> list[dict]:
    """The events recorded after the one `marker` stands for, oldest first and at most `limit` (the
    newest ones). The app's list runs oldest to newest. A marker that is no longer in the list
    (trimmed away, or the history was restored) gives only the newest event, never a replay of
    the whole list."""
    if not events:
        return []
    if marker is None:
        return events[-1:]
    for back, event in enumerate(reversed(events)):
        if event_marker(event) == marker:
            return events[len(events) - back :][-limit:] if back else []
    return events[-1:]


# The Repairs issue raised when the app and the integration are a feature release apart.
VERSION_ISSUE = "version_mismatch"


def version_gap(app: object, integration: object) -> str | None:
    """ "app_newer" or "integration_newer" when the two differ in major or minor version, else None.
    A patch release apart (2.7.0 and 2.7.1) is fine: those only fix bugs. A version that can't be
    read gives None, so an odd version string never raises a repair."""

    def feature(version: object) -> tuple[int, int] | None:
        match = re.match(r"\s*v?(\d+)\.(\d+)", str(version or ""))
        return (int(match[1]), int(match[2])) if match else None

    ours, theirs = feature(integration), feature(app)
    if ours is None or theirs is None or ours == theirs:
        return None
    return "app_newer" if theirs > ours else "integration_newer"


# "Shepherd connected" turns off when the app has not answered for this long: an app update or a
# restart of a minute or two stays quiet.
CONNECTED_LIMIT = 300


def app_connected(answered_at: float | None, now: float, limit: float = CONNECTED_LIMIT) -> bool:
    """Whether the app counts as connected: it answered a request within the limit (same clock for both)."""
    return answered_at is not None and now - answered_at < limit
