"""Picked devices: any Home Assistant device or entity the user chooses, as one network named "picked".

For what no other source covers: a 433 MHz sensor, a cloud thermostat, a template sensor. Read-only, through
Home Assistant's registries and states (see ha_devices.py).

A pick is kept in the tracker's data["picks"] and names what it follows by an id that survives a rename:

- "device": the device registry's id.
- "entity": the entity registry's id, not the entity id (which the user can change).
- "state": the entity id itself, for an entity that isn't in the registry (YAML without a unique_id). Home
  Assistant can't rename those either.

Online and offline: an entity that is "unavailable" or "unknown" is offline; a device is offline when all of its
own entities are. "unknown" is normal for a button or an event nobody used yet. A connectivity sensor that says
"off" is offline too, and one that says "on" doesn't hide that the rest of the device is gone. An entity that
never becomes unavailable can get a limit: with no change for that many hours it counts as offline.

The time shown is when a value last changed. Home Assistant sets that time again for everything when it
restarts, so a value is compared with the one read before (kept as a short hash in data["pick_state"]).
"""

from __future__ import annotations

import hashlib
import math
import threading
import time
import zlib
from collections.abc import Callable
from typing import Any

from ha_devices import (
    HaDeviceSource,
    _float,
    _iso,
    _name,
    _own_name,
    _ts,
    device_entries,
    owner_entries,
    parent_or_own,
)
from ha_parts import with_parents

PICKED_INSTANCE = "picked"
KEY_PREFIX = "0xff70"
KINDS = ("device", "entity", "state")
MAX_PICKS = 100
# The longest "should change at least every" limit: a month.
MAX_EVERY_HOURS = 720
MAX_ID = 255
MAX_NAME = 120
MAX_ENTITIES = 60  # read per picked device
MIN_QUERY = 2
MAX_QUERY = 100
MAX_RESULTS = 40
CATALOG_SECONDS = 60
# After this long without a read, "no change for N hours" counts from now: nothing could be seen meanwhile.
GAP_SECONDS = 600

# Not things that can be gone: Home Assistant's own helpers for talking and running, and automations, which have
# their own check.
SKIP_DOMAINS = frozenset(
    {
        "ai_task",
        "automation",
        "conversation",
        "persistent_notification",
        "scene",
        "script",
        "stt",
        "sun",
        "tts",
        "wake_word",
        "zone",
    }
)
# "unknown" until first used, and fine.
STATELESS = frozenset({"button", "event", "input_button", "notify"})
# The start of every identifier Shepherd gives its own devices in Home Assistant.
OWN = "z2m_tracker"
NOT_READY = ("NOT_RUNNING", "STARTING")


class NotReady(RuntimeError):
    """Home Assistant is still starting: nothing says yet what is unavailable for real."""


# ------------------------------------------------------------------ the picks


def key_of(kind: str, id_: str) -> str:
    """The tracker's key for a pick. The same thing picked again gets its history back."""
    digest = hashlib.sha1(f"{kind}:{id_}".encode(), usedforsecurity=False).hexdigest()
    return KEY_PREFIX + digest[:12]


def clean_every(value: Any) -> int:
    """The "should change at least every" limit in whole hours, 0 for none, or ValueError."""
    if value in (None, ""):
        return 0
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError("The limit must be a whole number of hours")
    if value != int(value) or not 0 <= value <= MAX_EVERY_HOURS:
        raise ValueError(f"The limit must be a whole number of hours from 0 to {MAX_EVERY_HOURS}")
    return int(value)


def _short(value: Any, limit: int) -> str:
    return "".join(c for c in value if c.isprintable()).strip()[:limit] if isinstance(value, str) else ""


def make(kind: str, id_: str, name: str, every: int = 0, entity_id: str = "") -> dict:
    return {
        "key": key_of(kind, id_),
        "kind": kind,
        "id": id_,
        "name": _short(name, MAX_NAME) or entity_id or id_,
        "entity_id": id_ if kind == "state" else entity_id,
        "every": every,
    }


def clean(raw: Any) -> list[dict]:
    """The picks from a saved history, a backup or a settings file. What isn't a pick is left out."""
    out: dict[str, dict] = {}
    for entry in raw if isinstance(raw, list) else []:
        if not isinstance(entry, dict) or entry.get("kind") not in KINDS:
            continue
        id_ = entry.get("id")
        if not isinstance(id_, str) or not id_ or len(id_) > MAX_ID or not id_.isprintable():
            continue
        try:
            every = clean_every(entry.get("every"))
        except ValueError:
            every = 0
        pick = make(entry["kind"], id_, entry.get("name"), every, _short(entry.get("entity_id"), MAX_ID))
        out.setdefault(pick["key"], pick)
        if len(out) >= MAX_PICKS:
            break
    return list(out.values())


def export(picks: list[dict]) -> list[dict]:
    """The picks for the settings file."""
    return [{k: p[k] for k in ("kind", "id", "name", "entity_id", "every")} for p in picks]


# ------------------------------------------------------------------ what Home Assistant has


def _rows(value: Any) -> list[dict]:
    return [v for v in value if isinstance(v, dict)] if isinstance(value, list) else []


def _domain(entity_id: Any) -> str:
    return str(entity_id or "").partition(".")[0]


def _is_own(device: dict) -> bool:
    """A device Shepherd made itself (its summary, a network, a stand-in)."""
    return any(
        isinstance(i, (list, tuple)) and any(str(part).startswith(OWN) for part in i)
        for i in device.get("identifiers") or []
    )


def usable(entity: dict) -> bool:
    return (
        isinstance(entity.get("entity_id"), str)
        and not entity.get("disabled_by")
        and entity.get("platform") != OWN
        and _domain(entity["entity_id"]) not in SKIP_DOMAINS
    )


def covered(registry: list[dict], tracked: dict[str, str]) -> dict[str, str]:
    """Home Assistant device id to the source that tracks it. `tracked` has the ids the sources know; a second
    device entry of the same hardware (the same MAC in a router's list) and a part of it count as well."""
    out = dict(tracked)
    links: dict[tuple[str, str], str] = {}
    devices = _rows(registry)
    for device in devices:
        for conn in device.get("connections") or []:
            if device.get("id") in tracked and isinstance(conn, (list, tuple)) and len(conn) == 2:
                links.setdefault((str(conn[0]), str(conn[1]).lower()), tracked[device["id"]])
    for device in devices:
        for conn in device.get("connections") or []:
            if isinstance(conn, (list, tuple)) and len(conn) == 2:
                label = links.get((str(conn[0]), str(conn[1]).lower()))
                if label and device.get("id"):
                    out.setdefault(device["id"], label)
    for device in devices:
        parent = device.get("parent_device_id")
        if parent in out and device.get("id"):
            out.setdefault(device["id"], out[parent])
    return out


def _entity_name(entity: dict, device: dict | None) -> str:
    own = str(entity.get("name") or entity.get("original_name") or "")
    lead = _own_name(device) if device else ""
    if own and lead and not own.lower().startswith(lead.lower()):
        return f"{lead} {own}"
    return own or lead or str(entity.get("entity_id") or "")


def build_catalog(registry: Any, entities: Any, states: Any, areas: Any) -> dict:
    """Everything that can be picked, small enough to keep for a minute: {"things", "devices"}."""
    area_name = {a.get("area_id"): str(a.get("name") or "") for a in _rows(areas)}
    devices = {d["id"]: d for d in with_parents(registry) if d.get("id")}
    friendly = {
        s["entity_id"]: str((s.get("attributes") or {}).get("friendly_name") or "")
        for s in _rows(states)
        if isinstance(s.get("entity_id"), str)
    }
    skip = {id_ for id_, d in devices.items() if d.get("disabled_by") or _is_own(d)}
    counts: dict[str, int] = {}
    listed: set[str] = set()
    things: list[dict] = []
    for entity in _rows(entities):
        listed.add(entity.get("entity_id"))
        device_id = entity.get("device_id")
        if not usable(entity) or device_id in skip or not isinstance(entity.get("id"), str):
            continue
        device = devices.get(device_id)
        if device:
            counts[device_id] = counts.get(device_id, 0) + 1
        area = area_name.get(entity.get("area_id")) or area_name.get((device or {}).get("area_id")) or ""
        things.append(
            {
                "kind": "entity",
                "id": entity["id"],
                "name": friendly.get(entity["entity_id"]) or _entity_name(entity, device),
                "entity_id": entity["entity_id"],
                "device_id": device_id if device else None,
                "area": area,
                "maker": "",
                "platform": str(entity.get("platform") or ""),
                "minor": bool(entity.get("entity_category") or entity.get("hidden_by")),
            }
        )
    for id_, count in counts.items():
        device = devices[id_]
        things.append(
            {
                "kind": "device",
                "id": id_,
                "name": _name(device),
                "entity_id": "",
                "device_id": id_,
                "area": area_name.get(device.get("area_id")) or "",
                "maker": " ".join(str(x) for x in (parent_or_own(device, k) for k in ("manufacturer", "model")) if x),
                "platform": "",
                "minor": device.get("entry_type") == "service",
                "entities": count,
            }
        )
    for entity_id, name in friendly.items():
        if entity_id not in listed and _domain(entity_id) not in SKIP_DOMAINS:
            things.append(
                {
                    "kind": "state",
                    "id": entity_id,
                    "name": name or entity_id,
                    "entity_id": entity_id,
                    "device_id": None,
                    "area": "",
                    "maker": "",
                    "platform": "",
                    "minor": False,
                }
            )
    slim = [{k: d.get(k) for k in ("id", "connections", "parent_device_id")} for d in devices.values()]
    return {"things": things, "devices": slim}


def picked_already(thing: dict, picks: list[dict]) -> bool:
    """Picked itself, or an entity of a device that is picked."""
    return any(
        (p["kind"], p["id"]) == (thing["kind"], thing["id"])
        or (p["kind"] == "device" and thing["kind"] == "entity" and p["id"] == thing["device_id"])
        or (p["kind"] == "state" and p["id"] == thing["entity_id"])
        for p in picks
    )


def search(catalog: dict, query: Any, tracked: dict[str, str], picks: list[dict]) -> dict:
    """What matches every word of the query: devices first. A match another source tracks is only counted,
    with the names of those sources."""
    words = _short(query, MAX_QUERY).lower().split()
    if len("".join(words)) < MIN_QUERY:
        return {"results": [], "more": 0, "covered": 0, "covered_by": []}
    taken = covered(catalog["devices"], tracked)
    found, by = [], []
    for thing in catalog["things"]:
        hay = " ".join(thing[k] for k in ("name", "entity_id", "area", "maker", "platform")).lower()
        if not all(word in hay for word in words):
            continue
        label = taken.get(thing["device_id"])
        if label:
            by.append(label)
        else:
            found.append(thing)
    found.sort(key=lambda x: (x["kind"] != "device", x["minor"], x["name"].lower(), x["entity_id"]))
    return {
        "results": [
            {
                **{k: x[k] for k in ("kind", "id", "name", "entity_id", "area", "maker")},
                "entities": x.get("entities", 0),
                "picked": picked_already(x, picks),
            }
            for x in found[:MAX_RESULTS]
        ],
        "more": max(0, len(found) - MAX_RESULTS),
        "covered": len(by),
        "covered_by": sorted(set(by)),
    }


class Catalog:
    """What Home Assistant has, read when the picker asks and kept for a minute: a search box asks often."""

    def __init__(self, call: Callable[..., list]) -> None:
        self._call = call
        self._lock = threading.Lock()
        self._read: tuple[float, dict] | None = None

    def get(self, fresh: bool = False) -> dict:
        with self._lock:
            if fresh or self._read is None or time.monotonic() - self._read[0] >= CATALOG_SECONDS:
                answers = self._call(
                    [
                        {"type": "config/device_registry/list"},
                        {"type": "config/entity_registry/list"},
                        {"type": "get_states"},
                        {"type": "config/area_registry/list"},
                    ],
                    30,
                )
                self._read = (time.monotonic(), build_catalog(*answers))
            return self._read[1]

    def find(self, kind: Any, id_: Any) -> dict | None:
        """One thing, by kind and id. Read again when it isn't in the last answer."""
        for fresh in (False, True):
            for thing in self.get(fresh)["things"]:
                if thing["kind"] == kind and thing["id"] == id_:
                    return thing
        return None


# ------------------------------------------------------------------ one read


def resolve(pick: dict, registry: list[dict], entities: list[dict], known: set[str] | None = None) -> dict:
    """What a pick points at now: {"pick", "device", "entities", "battery" (entities to look for a level in),
    "problem"}. problem: "gone" from Home Assistant, "disabled" there, or None. `known`: the entity ids that have a
    state, needed for a "state" pick only."""
    out: dict[str, Any] = {"pick": pick, "device": None, "entities": [], "battery": [], "problem": None}
    if pick["kind"] == "state":
        # It may have got a registry entry since (a unique_id added in YAML): that one has more to tell.
        entity = next((e for e in entities if e.get("entity_id") == pick["id"]), None)
        if entity is None:
            out["entities"] = [{"entity_id": pick["id"]}]
            out["problem"] = "gone" if known is not None and pick["id"] not in known else None
            return out
    elif pick["kind"] == "entity":
        entity = next((e for e in entities if e.get("id") == pick["id"]), None)
    else:
        device = next((d for d in registry if d.get("id") == pick["id"]), None)
        if device is None:
            return {**out, "problem": "gone"}
        mine = [e for e in entities if e.get("device_id") == pick["id"]]
        live = [e for e in mine if usable(e)]
        # Another integration's helper on the device (a battery note, a power estimate) says nothing about it.
        owners = owner_entries(device)
        own = [e for e in live if e.get("config_entry_id") in owners] or live
        out.update(device=device, entities=own[:MAX_ENTITIES], battery=live[:MAX_ENTITIES])
        if device.get("disabled_by") or not live:
            out["problem"] = "disabled"
        return out
    if entity is None:
        return {**out, "problem": "gone"}
    device = (
        next((d for d in registry if d.get("id") == entity.get("device_id")), None) if entity.get("device_id") else None
    )
    beside = [
        e for e in entities if device and e.get("device_id") == device.get("id") and usable(e) and e is not entity
    ]
    out.update(device=device, entities=[entity], battery=[entity, *beside[: MAX_ENTITIES - 1]])
    if entity.get("disabled_by"):
        out["problem"] = "disabled"
    return out


def _state(entity: dict, state_of: dict[str, dict]) -> dict:
    return state_of.get(entity.get("entity_id")) or {"state": "unavailable"}


def availability(entities: list[dict], state_of: dict[str, dict]) -> tuple[bool | None, str | None]:
    """(online, why not): "disconnected", "unavailable" or "unknown". (None, None) when nothing says."""
    live, reasons = 0, set()
    for entity in entities:
        state = _state(entity, state_of)
        value = state.get("state")
        if value in ("unavailable", None):
            reasons.add("unavailable")
        elif value == "unknown":
            if _domain(entity.get("entity_id")) in STATELESS:
                live += 1
            else:
                reasons.add("unknown")
        elif (state.get("attributes") or {}).get("device_class") == "connectivity":
            if value == "off":
                reasons.add("disconnected")
            elif len(entities) == 1:
                live += 1
        else:
            live += 1
    if live:
        return True, None
    return (
        (False, next(r for r in ("disconnected", "unavailable", "unknown") if r in reasons))
        if reasons
        else (None, None)
    )


def battery(entities: list[dict], state_of: dict[str, dict]) -> dict:
    """{"battery": %} and {"battery_low": bool}, what the entities have. The first level wins."""
    out: dict[str, Any] = {}
    fallback = None
    for entity in entities:
        state = _state(entity, state_of)
        attrs, value = state.get("attributes") or {}, state.get("state")
        if value in ("unavailable", "unknown", None):
            continue
        if attrs.get("device_class") == "battery":
            if _domain(entity["entity_id"]) == "binary_sensor" and value in ("on", "off"):
                out.setdefault("battery_low", value == "on")
            elif attrs.get("unit_of_measurement") == "%" and _float(value) is not None:
                out.setdefault("battery", _float(value))
        elif fallback is None:
            fallback = _float(attrs.get("battery_level"))
    if fallback is not None:
        out.setdefault("battery", fallback)
    return out


def _hash(value: Any) -> str:
    return f"{zlib.crc32(str(value).encode('utf-8', 'replace')):08x}"


def last_change(entities: list[dict], state_of: dict[str, dict], before: dict[str, str]) -> tuple[float | None, dict]:
    """(when a value last changed, the hashes to compare the next read with). None: nothing changed.

    Home Assistant's own times start again with it, so a value that is the same as before is no change,
    unless its attributes moved on since (a thermostat that stays on "heat" as the room warms up)."""
    after = {}
    newest = None
    for entity in entities:
        id_ = _hash(entity.get("id") or entity.get("entity_id"))
        state = _state(entity, state_of)
        value = state.get("state")
        if value in ("unavailable", "unknown", None):
            if id_ in before:
                after[id_] = before[id_]
            continue
        after[id_] = _hash(value)
        updated = _ts(state.get("last_updated"))
        changed = _ts(state.get("last_changed")) or updated
        if updated is None or (before.get(id_) == after[id_] and updated - changed < 1):
            continue
        newest = max(updated, newest or 0)
    return newest, after


class PickedSource(HaDeviceSource):
    """Feeds the tracker what the user picked under the "picked" network."""

    label = "picked devices"

    def __init__(self, tracker: Any, connect: Callable[[], Any], stop_event: threading.Event, **kwargs: Any) -> None:
        super().__init__(tracker, connect, stop_event, PICKED_INSTANCE, **kwargs)
        self.areas: dict[str, str] = {}
        self._areas_at: float | None = None
        # Picks not found on the last read: only a new one is worth reading the registries again for.
        self._missing: set[str] = set()
        self._sent: dict[str, tuple] = {}
        self.wake = threading.Event()

    def _idle(self, ws: Any, seconds: float) -> bool:
        """Between reads. A changed list of picks (wake) is read at once, with fresh registries."""
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline and not self.wake.is_set():
            if super()._idle(ws, min(2.0, max(0.0, deadline - time.monotonic()))):
                return True
        if self.wake.is_set():
            self.wake.clear()
            self._registry = (0.0, [], [])
        return self.stop_event.is_set()

    def _read(self, ws: Any, picks: list[dict]) -> tuple[list[dict], list[dict], dict[str, dict], list[dict]]:
        _, registry, entities = self.read(ws)
        registry, entities = with_parents(registry), _rows(entities)
        found = [resolve(p, registry, entities) for p in picks]
        wanted = {e["entity_id"] for f in found for e in [*f["entities"], *f["battery"]] if e.get("entity_id")}
        # One made-up device holds them all, so states() asks for exactly these.
        asked = [{"entity_id": e, "device_id": "picks"} for e in sorted(wanted)]
        rows = self.states(ws, [{"id": "picks"}], asked)
        state_of = {s["entity_id"]: s for s in rows if s.get("entity_id") in wanted}
        found = [resolve(p, registry, entities, set(state_of)) for p in picks]
        return registry, entities, state_of, found

    def poll(self, ws: Any) -> int:
        picks = self.tracker.pick_list()
        if not picks:
            self.feed([], {}, {})
            return 0
        config = self._call(ws, {"type": "get_config"})
        if isinstance(config, dict) and config.get("state") in NOT_READY:
            raise NotReady("Home Assistant is still starting")
        registry, _, state_of, found = self._read(ws, picks)
        # The registries are read every ten minutes: an entity renamed since would look gone.
        missing = {
            f["pick"]["key"]
            for f in found
            if f["problem"] or any(e.get("entity_id") not in state_of for e in f["entities"])
        }
        if missing - self._missing:
            self._registry = (0.0, [], [])
            registry, _, state_of, found = self._read(ws, picks)
        self._missing = missing
        if not registry and any(f["problem"] and f["pick"]["kind"] != "state" for f in found):
            raise RuntimeError("Home Assistant gave no devices")
        if self._areas_at != self._registry[0]:
            rows = _rows(self._call(ws, {"type": "config/area_registry/list"}))
            self.areas = {r["area_id"]: str(r.get("name") or "") for r in rows if r.get("area_id")}
            self._areas_at = self._registry[0]
        self.feed(found, state_of, covered(registry, self.tracker.tracked_elsewhere()))
        return len(found)

    def apply(self, devices: list[dict] | None, readings: dict[str, dict], paused: set[str]) -> None:
        if devices is None:
            self._mark(False)

    def _as_device(self, found: dict, state_of: dict[str, dict]) -> dict:
        """The device behind a pick, in the shape device_entries takes. A picked entity keeps its own name."""
        pick, device = found["pick"], found["device"] or {}
        if pick["kind"] == "device":
            name = _name(device)
        else:
            entity = found["entities"][0]
            attrs = _state(entity, state_of).get("attributes") or {}
            name = attrs.get("friendly_name") or pick["name"] or _entity_name(entity, found["device"])
        return {
            "id": device.get("id"),
            "_key": pick["key"],
            "name": _short(name, MAX_NAME) or pick["name"],
            **{k: parent_or_own(device, k) for k in ("manufacturer", "model", "sw_version")},
        }

    def feed(self, found: list[dict], state_of: dict[str, dict], taken: dict[str, str]) -> None:
        self._mark(True)
        tracker, net = self.tracker, self.instance
        # One removed while Home Assistant was being read must not come back.
        current = {p["key"] for p in tracker.pick_list()}
        found = [f for f in found if f["pick"]["key"] in current]
        now = time.time()
        resumed = tracker.note_picks_read(now)
        read = [f for f in found if not f["problem"]]
        tracker.set_paused(net, {f["pick"]["key"] for f in found if f["problem"] == "disabled"})
        devices = [self._as_device(f, state_of) for f in read]
        # An entity's device can be shared with other picks: only a picked device stands for it.
        tracker.set_source_ids(
            net, {f["device"]["id"]: f["pick"]["key"] for f in read if f["pick"]["kind"] == "device"}
        )
        listed = device_entries(devices, KEY_PREFIX)
        levels = [battery(f["battery"], state_of) for f in read]
        for entry, device, level in zip(listed, devices, levels, strict=True):
            entry["model_id"] = device.get("model") or None
            if level:
                entry["power_source"] = "Battery"
        tracker.apply_device_list(net, listed)
        info: dict[str, dict] = {}
        for f in found:
            pick = f["pick"]
            entity_id = "" if pick["kind"] == "device" else (f["entities"] or [pick])[0].get("entity_id") or ""
            info[pick["key"]] = {
                "problem": f["problem"],
                "covered": taken.get((f["device"] or {}).get("id")),
                "entity_id": entity_id,
                "entities": len(f["entities"]),
            }
        for f, entry, level in zip(read, listed, levels, strict=True):
            key, name = f["pick"]["key"], entry["friendly_name"]
            info[key]["name"] = name
            at, values = last_change(f["entities"], state_of, tracker.pick_values(key))
            tracker.set_pick_values(key, values)
            last = tracker.last_seen_ts(key)
            if at is not None and (last is None or at >= last):
                last = at
            sent = (last, *sorted(level.items()))
            if last is not None and self._sent.get(key) != sent:
                self._sent[key] = sent
                tracker.apply_state(net, name, {"last_seen": _iso(last), **level}, rhythm=False)
            online, why = availability(f["entities"], state_of)
            if online and f["pick"]["every"]:
                if tracker.pick_overdue(key, last, resumed, now):
                    online, why = False, "no_change"
            if online is not None:
                tracker.apply_availability(net, name, "online" if online else "offline")
            entity = f["entities"][0] if f["pick"]["kind"] != "device" else {}
            area = entity.get("area_id") or (f["device"] or {}).get("area_id")
            tracker.set_pick_detail(key, self.areas.get(area or "") or None, why, info[key])
        tracker.set_pick_info(info)
