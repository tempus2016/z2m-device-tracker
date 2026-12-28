"""Broken automations: automations, scripts and scenes that name a device or entity Home Assistant no longer has.

Pure functions over what HomeAssistant.automation_sources reads, plus AutomationCheck, which decides when to
read it. A false alarm is worse than a miss, so anything that can't be judged for certain is left out:
templates, event data, variables, disabled steps, steps that make an entity themselves (scene.create), and
blueprint inputs that aren't clearly entities. A reference is only reported once two reads at least
CONFIRM_SECONDS apart both found it broken: entities come and go while integrations load.

The result is one dict, kept in history.json ("automation_check"):
{"at": ISO, "items": [...], "pending": {key: first seen}, "seen": {reference: what it was called}}.
The same dict holds "needs", which devices each automation uses (automation_risk.py).
"""

from __future__ import annotations

import logging
import re
import threading
import time
from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any

_LOGGER = logging.getLogger("z2m_tracker")

KIND = "broken_automation"
KINDS = ("automation", "script", "scene")
CONFIRM_SECONDS = 240
# When to read again: after a clean read, to confirm something new, while Home Assistant is starting, after a failure.
DAY = 86400
CONFIRM_AGAIN = 300
RETRY = 900
# The first read after the app starts, and the shortest time between two reads set off by registry changes.
FIRST_READ = 120
CHANGE_GAP = 1800
MAX_DEPTH = 40
MAX_SEEN = 3000

ENTITY_RE = re.compile(r"^[a-z0-9_]+\.[a-z0-9_]+$")
# Device ids, and entities named by their registry id (what the device pickers store).
ID_RE = re.compile(r"^[0-9a-f]{32}$")
# Keys whose content is not Home Assistant's own reference to a device or entity.
SKIP_KEYS = frozenset(
    {
        "alias",
        "description",
        "id",
        "enabled",
        "event",
        "event_data",
        "event_data_template",
        "event_type",
        "variables",
        "trigger_variables",
        "fields",
        "metadata",
        "response_variable",
        "stored_traces",
        "trace",
    }
)
# Actions of these integrations may make the entity they name, or name one on purpose after it is gone.
SKIP_ACTIONS = frozenset({"python_script", "pyscript", "appdaemon", "recorder"})
# Actions that make an entity while running: the action, the domain it makes and the key with its object id.
MAKERS = {"scene.create": ("scene", "scene_id"), "group.set": ("group", "object_id")}
# A bare text in a blueprint's inputs is only taken as an entity in one of these domains. "notify" and
# "script" are left out (they are also action names), as is anything that reads like a file name.
INPUT_DOMAINS = frozenset(
    "alarm_control_panel binary_sensor button calendar camera climate cover device_tracker fan group humidifier "
    "input_boolean input_button input_datetime input_number input_select input_text lawn_mower light lock "
    "media_player number person remote scene select sensor siren switch timer todo vacuum valve water_heater "
    "weather zone".split()
)


def _strings(value: Any) -> list[str]:
    """An id, a comma separated list or a list of ids, as a list of texts."""
    items = value if isinstance(value, list) else [value]
    return [part.strip().lower() for item in items if isinstance(item, str) for part in item.split(",")]


def _is_template(text: str) -> bool:
    return "{{" in text or "{%" in text or "{#" in text


class References:
    """What one or more configs name, and the entities they make themselves."""

    def __init__(self) -> None:
        self.devices: set[str] = set()
        self.entities: set[str] = set()
        # Entities of a device trigger, condition or action: entity -> the devices it was named with.
        self.tied: dict[str, set[str]] = {}
        self.made: set[str] = set()
        # Domains in which an action makes entities whose id is a template.
        self.made_any: set[str] = set()


def collect(config: Any, services: frozenset[str] | set[str] = frozenset()) -> References:
    """Every device and entity an automation or script config names for certain."""
    out = References()
    if isinstance(config, dict):
        blueprint = config.get("use_blueprint")
        if isinstance(blueprint, dict):
            inputs = blueprint.get("input")
            for value in inputs.values() if isinstance(inputs, dict) else ():
                _walk_input(value, out, services)
        walk({k: v for k, v in config.items() if k != "use_blueprint"}, out, 0)
    return out


def _walk_input(value: Any, out: References, services: frozenset[str] | set[str]) -> None:
    texts = value if isinstance(value, list) else [value]
    for text in texts:
        if not isinstance(text, str):
            walk(text, out, 1)
            continue
        if ENTITY_RE.match(text) and text.split(".", 1)[0] in INPUT_DOMAINS and text not in services:
            out.entities.add(text)


def _action(node: dict) -> str:
    name = node.get("action") or node.get("service")
    return name.strip().lower() if isinstance(name, str) else ""


def walk(node: Any, out: References, depth: int) -> None:
    """Add everything a part of a config names to out."""
    if depth > MAX_DEPTH:
        return
    if isinstance(node, list):
        for item in node:
            walk(item, out, depth + 1)
        return
    if not isinstance(node, dict) or node.get("enabled") is False:
        return
    action = _action(node)
    if action.split(".", 1)[0] in SKIP_ACTIONS:
        return
    if action in MAKERS:
        domain, key = MAKERS[action]
        data = node.get("data") or node.get("data_template")
        name = data.get(key) if isinstance(data, dict) else None
        if isinstance(name, str) and not _is_template(name):
            out.made.add(f"{domain}.{name.strip().lower()}")
        else:
            out.made_any.add(domain)
        return
    devices = {text for text in _strings(node.get("device_id")) if ID_RE.match(text)}
    out.devices |= devices
    for entity in _strings(node.get("entity_id")):
        if not (ENTITY_RE.match(entity) or ID_RE.match(entity)):
            continue  # "all", "none", a template
        if devices and "domain" in node:
            out.tied.setdefault(entity, set()).update(devices)
        else:
            out.entities.add(entity)
    for key, value in node.items():
        if key not in SKIP_KEYS and key not in ("device_id", "entity_id") and isinstance(value, (dict, list)):
            walk(value, out, depth + 1)


class Inventory:
    """The devices and entities Home Assistant has now, from its registries and states."""

    def __init__(self, devices: list[dict], entities: list[dict], states: list[dict]) -> None:
        self.devices = {d["id"]: d for d in devices if isinstance(d, dict) and d.get("id")}
        self.entities = {e["entity_id"]: e for e in entities if isinstance(e, dict) and e.get("entity_id")}
        self.by_id = {e["id"]: e for e in self.entities.values() if e.get("id")}
        self.states = {s["entity_id"]: s for s in states if isinstance(s, dict) and s.get("entity_id")}

    def device(self, device_id: str) -> str | None:
        """Why a device can't work: "missing", "disabled" or None."""
        device = self.devices.get(device_id)
        if device is None:
            return "missing"
        return "disabled" if device.get("disabled_by") else None

    def entity(self, ref: str) -> str | None:
        if ref in self.states:
            return None
        entry = self.by_id.get(ref) if ID_RE.match(ref) else self.entities.get(ref)
        if entry is None:
            return "missing"
        return "disabled" if entry.get("disabled_by") else None

    def describe(self, kind: str, ref: str) -> dict:
        """What to remember about a reference that works: its name, and an entity's registry id."""
        if kind == "device":
            device = self.devices.get(ref) or {}
            return {"name": device.get("name_by_user") or device.get("name")}
        entry = (self.by_id.get(ref) if ID_RE.match(ref) else self.entities.get(ref)) or {}
        attributes = (self.states.get(entry.get("entity_id") or ref) or {}).get("attributes") or {}
        out = {"name": attributes.get("friendly_name") or entry.get("name") or entry.get("original_name")}
        if ID_RE.match(ref):
            out["entity_id"] = entry.get("entity_id")
        elif entry.get("id"):
            out["rid"] = entry["id"]
        return out


def find(
    sources: list[dict],
    inventory: Inventory,
    services: set[str] | frozenset[str],
    seen: dict[str, dict],
    ieees: dict[str, str] | None = None,
) -> tuple[list[dict], dict[str, dict]]:
    """(what is broken, what to remember).

    sources: {"entity_id", "kind", "name", "id", "off", "config"} per automation or script; a scene has
    "entities" instead of a config. ieees: HA device id or entity id -> the tracker's own device."""
    ieees = ieees or {}
    named: list[tuple[dict, References]] = []
    made: set[str] = set()
    made_any: set[str] = set()
    for source in sources:
        if source["kind"] == "scene":
            refs = References()
            refs.entities = {e for e in _strings(source.get("entities") or []) if ENTITY_RE.match(e)}
        else:
            refs = collect(source.get("config"), services)
        made |= refs.made
        made_any |= refs.made_any
        named.append((source, refs))
    remember: dict[str, dict] = {}
    items = []
    for source, refs in named:
        broken = []

        def judge(kind: str, ref: str, why: str | None, into: list = broken) -> None:
            if why != "missing":
                known = inventory.describe(kind, ref)
                if ref in ieees:
                    known["ieee"] = ieees[ref]
            else:
                known = dict(seen.get(ref) or {})
                if ref in ieees:
                    known.setdefault("ieee", ieees[ref])
            if known and len(remember) < MAX_SEEN:
                remember[ref] = known
            if why is None:
                return
            row = {"type": kind, "ref": ref, "why": why, "name": known.get("name"), "ieee": known.get("ieee")}
            if kind == "entity":
                now_called = (inventory.by_id.get(known.get("rid") or "") or {}).get("entity_id")
                row["now"] = now_called if why == "missing" and now_called != ref else None
                if ID_RE.match(ref):
                    row["entity_id"] = known.get("entity_id")
            into.append(row)

        for ref in sorted(refs.devices):
            judge("device", ref, inventory.device(ref))
        entities = set(refs.entities)
        # An entity picked through a device says nothing more once that device is gone.
        entities |= {e for e, devices in refs.tied.items() if any(d in inventory.devices for d in devices)}
        for ref in sorted(entities):
            if ref in made or ref.split(".", 1)[0] in made_any:
                continue
            judge("entity", ref, inventory.entity(ref))
        if broken:
            items.append({**{k: source.get(k) for k in ("entity_id", "kind", "name", "id", "off")}, "refs": broken})
    items.sort(key=lambda i: (bool(i["off"]), str(i["name"]).lower()))
    return items, remember


def _key(item: dict, ref: dict) -> str:
    return f"{item['entity_id']}|{ref['type']}|{ref['ref']}"


def confirm(state: dict, found: list[dict], now: float) -> tuple[list[dict], dict[str, float]]:
    """(the items to show, the references still waiting). A reference shows once a read at least
    CONFIRM_SECONDS after the first one found it broken as well, with no read in between that didn't."""
    shown = {_key(i, r) for i in state.get("items") or [] for r in i.get("refs") or []}
    pending = state.get("pending") or {}
    items, waiting = [], {}
    for item in found:
        refs = []
        for ref in item["refs"]:
            key = _key(item, ref)
            first = pending.get(key, now)
            if key in shown or now - first >= CONFIRM_SECONDS:
                refs.append(ref)
            else:
                waiting[key] = min(first, now)
        if refs:
            items.append({**item, "refs": refs})
    return items, waiting


def clean(raw: Any) -> dict:
    """The stored result, or an empty one when it isn't in the expected form."""
    empty = {"at": None, "items": [], "pending": {}, "seen": {}}
    if not isinstance(raw, dict):
        return empty
    items = [
        i
        for i in (raw.get("items") if isinstance(raw.get("items"), list) else [])
        if isinstance(i, dict)
        and isinstance(i.get("entity_id"), str)
        and i.get("kind") in KINDS
        and isinstance(i.get("refs"), list)
        and all(isinstance(r, dict) and isinstance(r.get("ref"), str) and r.get("type") for r in i["refs"])
    ]
    pending = raw.get("pending") if isinstance(raw.get("pending"), dict) else {}
    seen = raw.get("seen") if isinstance(raw.get("seen"), dict) else {}
    return {
        "at": raw.get("at") if isinstance(raw.get("at"), str) else None,
        "items": items,
        "pending": {k: v for k, v in pending.items() if isinstance(v, (int, float)) and not isinstance(v, bool)},
        "seen": {k: v for k, v in seen.items() if isinstance(v, dict)},
    }


def check(state: dict, read: dict, ieees: dict[str, str], now: float) -> dict:
    """The next result from the last one and a new read (HomeAssistant.automation_sources)."""
    inventory = Inventory(read["devices"], read["entities"], read["states"])
    found, seen = find(read["sources"], inventory, read["services"], state.get("seen") or {}, ieees)
    items, pending = confirm(state, found, now)
    # An automation whose config couldn't be read this time keeps what was known about it.
    unread = set(read.get("unread") or [])
    items += [i for i in state.get("items") or [] if i["entity_id"] in unread]
    if unread:
        kept = {**(state.get("seen") or {}), **seen}
        seen = dict(list(kept.items())[-MAX_SEEN:])
    return {
        "at": datetime.fromtimestamp(now, tz=timezone.utc).isoformat(timespec="seconds"),
        "items": items,
        "pending": pending,
        "seen": seen,
    }


class AutomationCheck:
    """Runs the check: after a start, when Home Assistant's registries change, daily, and on request."""

    def __init__(self, tracker: Any, home_assistant: Any, clock: Callable[[], float] = time.time) -> None:
        self.tracker = tracker
        self.home_assistant = home_assistant
        self.clock = clock
        self.lock = threading.Lock()
        self.due_at = clock() + FIRST_READ
        self.last_read = 0.0

    def request(self) -> None:
        """Home Assistant's registries changed: read again soon, but not after every one of many changes."""
        self.due_at = min(self.due_at, max(self.clock() + FIRST_READ, self.last_read + CHANGE_GAP))

    def enabled(self) -> bool:
        return KIND not in set(self.tracker.options.get("disabled_checks") or [])

    def start_due(self) -> None:
        if self.clock() < self.due_at or self.lock.locked() or not self.home_assistant.available or not self.enabled():
            return
        threading.Thread(target=self.run, name="ha-automations", daemon=True).start()

    def run(self) -> str:
        """Read and judge now, blocking: "ok", "busy", "starting" (Home Assistant is) or "failed".
        Anything but "ok" leaves the last result as it was."""
        if not self.home_assistant.available:
            return "failed"
        if not self.lock.acquire(blocking=False):
            return "busy"
        try:
            now = self.clock()
            self.last_read = now
            read = self.home_assistant.automation_sources()
            if read is None:
                self.due_at = now + CONFIRM_AGAIN
                return "starting"
            waiting = self.tracker.set_automation_read(read, now)
            self.due_at = now + (CONFIRM_AGAIN if waiting else DAY)
            return "ok"
        except Exception as err:  # noqa: BLE001 - Home Assistant is optional; tried again later
            _LOGGER.warning("Reading Home Assistant's automations failed: %s", err)
            self.due_at = self.clock() + RETRY
            return "failed"
        finally:
            self.lock.release()
