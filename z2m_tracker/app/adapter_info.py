"""The network adapter behind a Zigbee network: its firmware, how long it has been running, how it is
connected, and why the network dropped.

Network adapters such as the SMLIGHT SLZB-06 have their own Home Assistant integration (`smlight`).
Shepherd matches one to a network the same way as for its temperature (coordinator_temp.pick) and reads
its entities every 5 minutes. The adapter itself is never contacted. Home Assistant also reads it every
5 minutes, so a cause comes some minutes after a drop, 15 at most.

Pure functions only: registries, states, events and the clock come in as arguments.

  candidate  {"device_id", "name", "host", "model", "entities": {slot: entity id}, "uptime_off"}
  reading    {"boot", "socket", "seen"} (epoch seconds or None) + {"firmware", "latest", "dev", "link"}
  record     kept as bridge["adapter"]: the newest reading, {"link": {now, since, was, was_since}},
             "restarts" [{"at", "ran", "from", "to"}] and "updates" [{"at", "from", "to", "boot"}]

Why a network dropped (cause_of), the first that fits:
  firmware    the adapter restarted in the drop, for a firmware update of its own
  restart     the adapter restarted in the drop
  z2m, radio  Zigbee2MQTT or the Zigbee chip's firmware had a new version when the network came back
  connection  the adapter kept running, and its Zigbee connection was made again in the drop
  held        the adapter kept running, and its Zigbee connection is older than the drop
Nothing is said when there was no reading after the drop, or the uptime sensors are off.
"""

from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Any

from coordinator_temp import SMLIGHT_PLATFORM, host_of

# (entity domain, the integration's sensor key) -> slot. Its unique ids end in the key.
SLOTS = {
    ("sensor", "core_uptime"): "boot",
    ("sensor", "socket_uptime"): "socket",
    ("sensor", "device_mode"): "mode",
    ("sensor", "firmware_channel"): "channel",
    ("binary_sensor", "ethernet"): "ethernet",
    ("update", "core_update"): "firmware",
    # Only for when they changed: they do so at nearly every reading, which shows that there was one.
    ("sensor", "core_temperature"): "temp",
    ("sensor", "zigbee_temperature"): "radio_temp",
}
UPTIME_SLOTS = ("boot", "socket")
CAUSES = ("firmware", "restart", "z2m", "radio", "connection", "held")

DAY = 86400
# Home Assistant works the start time out from an uptime counter, so it wanders by some seconds.
BOOT_JITTER = 60
# A drop can be noticed some minutes after the adapter went (a dead connection has to time out first).
BEFORE_DROP, AFTER_DROP = 300, 60
# Zigbee2MQTT sends its versions when it is back.
VERSION_AFTER = 300
# The adapter's update entity is read once a day when the update wasn't started from Home Assistant.
UPDATE_SEEN_LATE, UPDATE_SEEN_EARLY = 25 * 3600, 600
# Home Assistant doesn't say when it last read the adapter if nothing changed. Two rounds of 5 minutes later,
# what it shows is newer than this for sure.
READ_LATE = 660
# Home Assistant can write an old reading again (its integration reloading), so what the newest drop is put
# down to is looked at again until a round of 5 minutes has passed for sure.
RECHECK = 660
# How far back a drop can still get its cause.
EXPLAIN_BACK = 26 * 3600

MAX_KEPT = 50
RESTARTS_LIMIT = 3
DROPS_LIMIT = 5
# The adapter moved to Wi-Fi: it used Ethernet this long before, and Wi-Fi for two readings now.
WAS_WIRED, NOW_WIFI = DAY, 600


def ts(value: Any) -> float | None:
    """An ISO time as epoch seconds, or None."""
    try:
        moment = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return moment.timestamp() if moment.tzinfo else None


def iso(when: float) -> str:
    return datetime.fromtimestamp(when, tz=timezone.utc).isoformat(timespec="seconds")


def _slot(entity: dict) -> str | None:
    domain = str(entity.get("entity_id") or "").partition(".")[0]
    unique_id = str(entity.get("unique_id") or "")
    return next(
        (s for (d, key), s in SLOTS.items() if d == domain and unique_id.endswith((f"_{key}", f"-{key}"))), None
    )


def candidates(devices: list[dict], entities: list[dict]) -> list[dict]:
    """Every SMLIGHT adapter in Home Assistant's device and entity registries."""
    found: dict[str, dict[str, str]] = {}
    for entity in entities or []:
        if entity.get("platform") != SMLIGHT_PLATFORM or not entity.get("device_id") or entity.get("disabled_by"):
            continue
        slot = _slot(entity)
        if slot:
            found.setdefault(entity["device_id"], {}).setdefault(slot, entity["entity_id"])
    by_id = {d.get("id"): d for d in devices or []}
    out = []
    for device_id, slots in found.items():
        device = by_id.get(device_id) or {}
        out.append(
            {
                "device_id": device_id,
                "name": str(device.get("name_by_user") or device.get("name") or "")[:80],
                "host": host_of(device.get("configuration_url")),
                "model": str(device.get("model") or "")[:40],
                "entities": slots,
                "uptime_off": any(s not in slots for s in UPTIME_SLOTS),
            }
        )
    return sorted(out, key=lambda c: c["device_id"])


def _version(value: Any) -> str | None:
    text = str(value or "").strip()[:40]
    return (text[1:] if text[:1] in "vV" and text[1:2].isdigit() else text) or None


def reading(candidate: dict, states: dict[str, Any], now: float) -> dict:
    """What the adapter's entities say now (`states`: entity id -> HA state or None)."""

    def state(slot: str) -> dict:
        found = states.get((candidate.get("entities") or {}).get(slot) or "")
        return found if isinstance(found, dict) and found.get("state") not in ("unavailable", "unknown", None) else {}

    def started(slot: str) -> float | None:
        when = ts(state(slot).get("state"))
        return when if when is not None and when <= now + BOOT_JITTER else None

    update = state("firmware")
    attrs = update.get("attributes") if isinstance(update.get("attributes"), dict) else {}
    firmware, latest = _version(attrs.get("installed_version")), _version(attrs.get("latest_version"))
    mode, ethernet = state("mode").get("state"), state("ethernet").get("state")
    # Home Assistant reads the adapter over the network, so without Ethernet that is Wi-Fi.
    link = "usb" if mode == "usb" else {"on": "eth", "off": "wifi"}.get(ethernet)
    stamps = [ts(s.get(k)) for slot in SLOTS.values() if (s := state(slot)) for k in ("last_reported", "last_updated")]
    return {
        "boot": started("boot"),
        "socket": started("socket"),
        "seen": max([now - READ_LATE, *(s for s in stamps if s)]) if state("boot") else None,
        "firmware": firmware,
        "latest": latest if update.get("state") == "on" and latest != firmware else None,
        "dev": state("channel").get("state") == "dev" or "dev" in (firmware or "").lower(),
        "link": link,
    }


def _match_updates(record: dict) -> None:
    """Put each firmware update with the restart it caused. The update can be seen up to a day later."""
    for update in record["updates"]:
        if update.get("boot"):
            continue
        seen = ts(update.get("at")) or 0
        fits = [
            r
            for r in record["restarts"]
            if not r.get("to") and -UPDATE_SEEN_EARLY <= seen - (ts(r.get("at")) or 0) <= UPDATE_SEEN_LATE
        ]
        if fits:
            fits[-1].update({"from": update.get("from"), "to": update.get("to")})
            update["boot"] = fits[-1]["at"]


def fold(old: Any, candidate: dict, read: dict, now: float) -> tuple[dict, list[dict]]:
    """The stored record with a new reading in it, and what happened since the last one:
    [{"kind": "restart" | "firmware", "at": epoch seconds, ...}], oldest first."""
    old = old if isinstance(old, dict) and old.get("device_id") == candidate["device_id"] else {}
    record = {
        "device_id": candidate["device_id"],
        "name": candidate.get("name") or "",
        "model": candidate.get("model") or "",
        "uptime_off": bool(candidate.get("uptime_off")),
        "latest": read["latest"],
        "dev": read["dev"] if read["firmware"] else bool(old.get("dev")),
        "restarts": [dict(r) for r in old.get("restarts") or []],
        "updates": [dict(u) for u in old.get("updates") or []],
        "link": dict(old.get("link") or {}),
    }
    # An adapter that doesn't answer for a while keeps what was last known.
    for key in ("boot", "socket", "seen", "firmware"):
        record[key] = read[key] if read[key] is not None else old.get(key)
    happened = []
    restart = None
    before = old.get("boot")
    if before is not None and read["boot"] is not None and read["boot"] > before + BOOT_JITTER:
        restart = {"at": iso(read["boot"]), "ran": int(read["boot"] - before)}
        record["restarts"].append(restart)
    if old.get("firmware") and read["firmware"] and read["firmware"] != old["firmware"]:
        record["updates"].append({"at": iso(now), "from": old["firmware"], "to": read["firmware"]})
        happened.append({"kind": "firmware", "at": now, "from": old["firmware"], "to": read["firmware"]})
    _match_updates(record)
    if restart and not restart.get("to"):
        happened.insert(0, {"kind": "restart", "at": read["boot"], "ran": restart["ran"]})
    for key in ("restarts", "updates"):
        record[key] = record[key][-MAX_KEPT:]
    link = record["link"]
    if read["link"] and read["link"] != link.get("now"):
        record["link"] = {
            "now": read["link"],
            "since": iso(now),
            "was": link.get("now"),
            "was_since": link.get("since"),
        }
    return record, happened


def _version_change(events: list[dict], start: float, last: float) -> tuple[str, dict] | None:
    """A new Zigbee2MQTT or Zigbee chip version noted while this network came back."""
    for event in reversed(events):
        when = ts(event.get("time"))
        if when is None or when > last:
            continue
        if when < start:
            return None
        cause = {"zigbee2mqtt updated": "z2m", "coordinator firmware updated": "radio"}.get(event.get("kind"))
        if cause:
            old, _, new = str(event.get("detail") or "").partition(" → ")
            return cause, {"from": old, "to": new}
    return None


def cause_of(
    start: float, end: float, record: dict, events: list[dict], before: float = 0, after: float = math.inf
) -> tuple[str, dict] | None:
    """(cause, {"ran", "from", "to"}) for a drop from `start` to `end`, or None when it can't be told (yet).

    `before` is when the drop before this one ended and `after` when the next began: what happened in
    another drop, or shortly before the next, says nothing about this one."""
    first = max(start - BEFORE_DROP, before)
    last = end + AFTER_DROP if after - end > BEFORE_DROP + AFTER_DROP else end
    for restart in reversed(record.get("restarts") or []):
        if first <= (ts(restart.get("at")) or 0) <= last:
            more = {k: restart[k] for k in ("ran", "from", "to") if restart.get(k)}
            return ("firmware" if restart.get("to") else "restart"), more
    boot, socket = record.get("boot"), record.get("socket")
    if boot is not None and first <= boot <= last:
        return "restart", {}
    changed = _version_change(events, start, min(end + VERSION_AFTER, after))
    if changed:
        return changed
    if record.get("uptime_off") or boot is None or socket is None or boot > last:
        return None
    seen = record.get("seen")
    if seen is None or seen <= end:
        return None
    if socket < max(start - AFTER_DROP, before):
        return "held", {}
    return "connection", {}


def explain(outages: list[dict], record: dict, events: list[dict], now: float) -> bool:
    """Put a cause on the drops of the last day that have none yet. True when something changed.

    A "restart" is looked at again, because its firmware update can be seen later."""
    changed = False
    rows = outages or []
    for at in range(len(rows) - 1, -1, -1):
        outage = rows[at]
        start, end = ts(outage.get("start")), ts(outage.get("end"))
        if start is None or end is None:
            continue
        if now - end > EXPLAIN_BACK:
            break
        fresh = at == len(rows) - 1 and now - end <= RECHECK
        if outage.get("cause") not in (None, "restart") and not fresh:
            continue
        before = ts(rows[at - 1].get("end")) if at else None
        after = ts(rows[at + 1].get("start")) if at + 1 < len(rows) else None
        found = cause_of(start, end, record, events, before or 0, math.inf if after is None else after)
        if not found or found[0] == outage.get("cause"):
            continue
        for key in ("ran", "from", "to"):
            outage.pop(key, None)
        outage.update({"cause": found[0], **found[1]})
        changed = True
    return changed


def restarts_in_day(record: Any, now: float) -> int:
    """Restarts in the last 24 hours that were not for a firmware update."""
    rows = record.get("restarts") if isinstance(record, dict) else None
    return sum(1 for r in rows or [] if not r.get("to") and now - (ts(r.get("at")) or 0) <= DAY)


def drops_in_day(outages: Any, now: float) -> int:
    """Drops in the last 24 hours in which the adapter kept running and its connection was lost."""
    return sum(1 for o in outages or [] if o.get("cause") == "connection" and now - (ts(o.get("start")) or 0) <= DAY)


def moved_to_wifi(record: Any, now: float) -> float | None:
    """When an adapter that used Ethernet for at least a day moved to Wi-Fi, else None."""
    link = record.get("link") if isinstance(record, dict) else None
    if not isinstance(link, dict) or link.get("now") != "wifi" or link.get("was") != "eth":
        return None
    since, wired = ts(link.get("since")), ts(link.get("was_since"))
    if since is None or wired is None or since - wired < WAS_WIRED or now - since < NOW_WIFI:
        return None
    return since


def clean(raw: Any) -> dict | None:
    """A restored record with every part the type this module expects, or None."""
    if not isinstance(raw, dict) or not isinstance(raw.get("device_id"), str):
        return None

    def number(value: Any) -> float | None:
        ok = isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
        return value if ok else None

    def text(value: Any) -> str | None:
        return value[:80] if isinstance(value, str) else None

    def rows(key: str) -> list[dict]:
        kept = raw.get(key) if isinstance(raw.get(key), list) else []
        out = []
        for row in kept:
            if isinstance(row, dict) and ts(row.get("at")) is not None:
                slim = {k: text(row.get(k)) for k in ("at", "from", "to", "boot")} | {"ran": number(row.get("ran"))}
                out.append({k: v for k, v in slim.items() if v is not None})
        return out[-MAX_KEPT:]

    link = raw.get("link") if isinstance(raw.get("link"), dict) else {}
    return {
        **{k: text(raw.get(k)) or "" for k in ("device_id", "name", "model")},
        **{k: text(raw.get(k)) for k in ("firmware", "latest")},
        **{k: number(raw.get(k)) for k in ("boot", "socket", "seen")},
        "uptime_off": bool(raw.get("uptime_off")),
        "dev": bool(raw.get("dev")),
        "restarts": rows("restarts"),
        "updates": rows("updates"),
        "link": {k: text(link.get(k)) for k in ("now", "since", "was", "was_since")} if link else {},
    }
