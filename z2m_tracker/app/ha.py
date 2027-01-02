"""Home Assistant access: Core API and WebSocket (via Supervisor, or HA_URL in standalone mode),
registry files as a fallback."""

from __future__ import annotations

import http.client
import json
import logging
import os
import re
import threading
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

import adapter_info
import bluetooth
import coordinator_temp
import ha_parts
import hub_devices
from matter import device_key as matter_key
from zha import zha_ieee
from zwave import device_key as zwave_key

_LOGGER = logging.getLogger("z2m_tracker")

API = "http://supervisor/core/api"
WEBSOCKET = "ws://supervisor/core/websocket"
# Registry changes that can alter a device's link, name, area or Battery Notes entities.
REGISTRY_EVENTS = ("device_registry_updated", "area_registry_updated", "entity_registry_updated")
# What an entity can change without altering any of that. A media player that updates its list of apps
# does it every minute, and each one would have the whole registry read again.
IGNORED_ENTITY_CHANGES = frozenset(
    {
        "aliases",
        "capabilities",
        "categories",
        "icon",
        "labels",
        "options",
        "original_icon",
        "suggested_object_id",
        "supported_features",
    }
)
# A button pressed on a Companion app notification.
ACTION_EVENT = "mobile_app_notification_action"
IDENT_RE = re.compile(r"zigbee2mqtt_(0x[0-9a-f]{16})$")
# Discovery service name: Supervisor hands this app's address and API token to the integration in Core.
DISCOVERY_SERVICE = "z2m_tracker"
# Markdown the HA frontend would turn into links, images or HTML in a notification.
_MARKDOWN_RE = re.compile(r"([\\\[\]<>`])")


def matters(event: dict) -> bool:
    """False for a registry event that changed only details of an entity the app never reads."""
    data = event.get("data")
    if not isinstance(data, dict) or data.get("action") != "update":
        return True
    changes = data.get("changes")
    if event.get("event_type") != "entity_registry_updated" or not isinstance(changes, dict) or not changes:
        return True
    return not IGNORED_ENTITY_CHANGES.issuperset(changes)


def markdown_safe(text: str) -> str:
    """Text for a persistent notification, with device names unable to add links, images or HTML."""
    text = _MARKDOWN_RE.sub(r"\\\1", str(text or ""))
    # Bare URLs are linked too: break the scheme and www. so they stay plain text.
    text = re.sub(r"(?i)\b([a-z][a-z0-9+.-]*):(?=//)", r"\1:\\", text)
    return re.sub(r"(?i)\b(www)\.", r"\1\\.", text)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Refuses redirects: urllib would send the access token on to wherever a redirect points."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: ARG002 - signature defined by base class
        return None


_OPENER = urllib.request.build_opener(_NoRedirect)


# Entity states that mean nothing is providing the entity any more.
DEAD_STATES = (None, "unavailable", "unknown")


def identifier_ieee(identifier: list | tuple) -> str | None:
    """IEEE address from one HA device identifier: Zigbee2MQTT's ("mqtt", "zigbee2mqtt_0x...") or
    ZHA's ("zha", "88:1a:..."). A Matter device ("matter", "deviceid_...") gives the tracker's key
    for it. The Zigbee2MQTT bridge device and groups don't match."""
    if len(identifier) < 2:
        return None
    if identifier[0] == "zha":
        return zha_ieee(identifier[1])
    if identifier[0] == "matter":
        return matter_key({"identifiers": [list(identifier)]})
    if identifier[0] == "zwave_js":
        return zwave_key({"identifiers": [list(identifier)]})
    match = IDENT_RE.search(str(identifier[1]))
    return match.group(1) if match else None


def _by_ieee(devices: list[dict], stack: str) -> dict[str, dict]:
    """IEEE -> HA device. The stack the app reads wins; the other only fills addresses it lacks."""
    preferred = "zha" if stack == "zha" else "mqtt"
    out: dict[str, dict] = {}
    rank: dict[str, int] = {}
    for device in devices:
        for identifier in device.get("identifiers") or []:
            ieee = identifier_ieee(identifier)
            if not ieee:
                continue
            score = 1 if identifier[0] == preferred else 0
            if ieee not in out or score > rank[ieee]:
                out[ieee] = device
                rank[ieee] = score
    return out


def _device_ieee(device: dict) -> str | None:
    """IEEE address of a Zigbee2MQTT or ZHA device (or a Matter device's key) in HA's device registry."""
    for identifier in device.get("identifiers") or []:
        ieee = identifier_ieee(identifier)
        if ieee:
            return ieee
    return None


def find_leftovers(
    devices: list[dict],
    entities: list[dict],
    states: dict[str, str | None],
    mqtt_entries: set[str],
    known: dict[str, dict],
) -> list[dict]:
    """HA devices from Zigbee2MQTT's MQTT discovery whose IEEE address is not an
    active device in any tracked Zigbee2MQTT network.

    known maps IEEE -> {"active", "name", "removed_at", "successor"} from the
    tracker's records. A device is only listed when the MQTT config entry owns it
    and none of its MQTT entities still has a live state (so a device of a
    Zigbee2MQTT network the tracker doesn't watch is never listed).
    """
    by_device: dict[str, list[dict]] = {}
    for entity in entities:
        if entity.get("device_id"):
            by_device.setdefault(entity["device_id"], []).append(entity)
    out = []
    for device in devices:
        ieee = _device_ieee(device)
        if not ieee or not device.get("id"):
            continue
        record = known.get(ieee)
        if record and record.get("active"):
            continue
        owners = set(device.get("config_entries") or [])
        if device.get("config_entry_id"):
            owners.add(device["config_entry_id"])
        entry = next((e for e in sorted(owners) if e in mqtt_entries), None)
        if entry is None:
            continue
        own = by_device.get(device["id"], [])
        if any(
            e.get("platform") == "mqtt"
            and not e.get("disabled_by")
            and states.get(e.get("entity_id")) not in DEAD_STATES
            for e in own
        ):
            continue
        name = device.get("name_by_user") or device.get("name")
        if not name or str(name).lower() == ieee:
            name = (record or {}).get("name") or ieee
        out.append(
            {
                "device_id": device["id"],
                "config_entry_id": entry,
                # HA 2025+ registries name one owning entry; only then may the plain
                # remove command be used as a fallback.
                "sole_owner": device.get("config_entry_id") == entry,
                "ieee": ieee,
                "name": str(name),
                "entities": len(own),
                "known": record is not None,
                "removed_at": (record or {}).get("removed_at"),
                "successor": (record or {}).get("successor"),
                "automations": None,
                "scripts": None,
            }
        )
    out.sort(key=lambda d: d["name"].lower())
    return out


def plan_removal(requested: list[str], leftovers: list[dict]) -> tuple[list[dict], list[str]]:
    """Split requested HA device ids into still-leftover devices and refused ids."""
    allowed = {d["device_id"]: d for d in leftovers}
    go, refused = [], []
    for device_id in dict.fromkeys(str(x) for x in requested):
        if device_id in allowed:
            go.append(allowed[device_id])
        else:
            refused.append(device_id)
    return go, refused


# What search/related lists for a device, and the key each list gets in the tracker's snapshot.
def z2m_entity_ids(devices: list[dict], entities: list[dict], ieee: str, base_topic: str) -> dict[str, str]:
    """A Zigbee2MQTT device's HA entities by what they are: object id → entity id.

    Zigbee2MQTT's discovery gives each entity the unique id "<ieee>_<object id>_<base topic>", so the
    object id ("light", "power", "linkquality") is the same for the same feature on any device.
    """
    device = _by_ieee(devices, "z2m").get(ieee)
    if not device:
        return {}
    prefix, suffix = f"{ieee}_", f"_{base_topic}"
    found: dict[str, str] = {}
    for entity in entities:
        unique_id = str(entity.get("unique_id") or "")
        if (
            entity.get("device_id") != device["id"]
            or entity.get("platform") != "mqtt"
            or not unique_id.startswith(prefix)
            or not entity.get("entity_id")
        ):
            continue
        key = unique_id[len(prefix) :]
        found[key[: -len(suffix)] if key.endswith(suffix) else key] = entity["entity_id"]
    return found


def plan_entity_ids(old: dict[str, str], new: dict[str, str]) -> list[tuple[str, str]]:
    """(new device's entity id, the old device's id it should take) for each feature both devices have.

    Only within one domain (a light stays a light), and only where the IDs differ.
    """
    moves = []
    for key, current in sorted(new.items()):
        wanted = old.get(key)
        if wanted and wanted != current and wanted.split(".", 1)[0] == current.split(".", 1)[0]:
            moves.append((current, wanted))
    return moves


USAGE_KINDS = (("automation", "automations"), ("script", "scripts"), ("scene", "scenes"))


def build_usage(related: dict | None, states: dict[str, dict]) -> dict[str, list[dict]]:
    """The automations, scripts and scenes from one search/related answer, each as
    {"entity_id", "name", "id"}. id is what HA's editor needs in its URL: an automation's
    or scene's "id" attribute (None when it isn't editable in the UI, such as YAML ones
    without an id) or a script's object id. states maps entity id -> state object."""
    out: dict[str, list[dict]] = {}
    for domain, key in USAGE_KINDS:
        items = []
        for entity_id in sorted({str(x) for x in (related or {}).get(domain) or []}):
            attributes = (states.get(entity_id) or {}).get("attributes") or {}
            object_id = entity_id.split(".", 1)[-1]
            edit_id = object_id if domain == "script" else attributes.get("id")
            items.append(
                {
                    "entity_id": entity_id,
                    "name": str(attributes.get("friendly_name") or object_id),
                    "id": str(edit_id) if edit_id not in (None, "") else None,
                }
            )
        items.sort(key=lambda x: x["name"].lower())
        out[key] = items
    return out


def device_id_places(config: Any, device_id: str) -> list[str]:
    """Where an automation or script config names a device by its id: "trigger", "condition" and/or
    "action". Empty when it doesn't (it may use the device's entities instead, which keep working)."""
    places = []
    if not isinstance(config, dict):
        return places
    sections = (
        ("trigger", ("triggers", "trigger")),
        ("condition", ("conditions", "condition")),
        ("action", ("actions", "action", "sequence")),
    )
    for place, keys in sections:
        if any(_names_device(config.get(k), device_id) for k in keys):
            places.append(place)
    return places


def _names_device(node: Any, device_id: str, depth: int = 0) -> bool:
    if depth > 30:
        return False
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "device_id" and (value == device_id or (isinstance(value, list) and device_id in value)):
                return True
            if _names_device(value, device_id, depth + 1):
                return True
    elif isinstance(node, list):
        return any(_names_device(item, device_id, depth + 1) for item in node)
    return False


DEVICE_REFERENCES_MAX = 20
# Automation and script configs asked for at a time.
AUTOMATION_BATCH = 50


class HomeAssistant:
    def __init__(
        self, config_dir: str, api: str = API, websocket_url: str = WEBSOCKET, token: str | None = None
    ) -> None:
        self.config_dir = config_dir
        # Standalone mode passes Home Assistant's own URLs and a long-lived access token.
        self.api = api
        self.websocket_url = websocket_url
        self.token = (os.environ.get("SUPERVISOR_TOKEN") or "") if token is None else token
        # Which Zigbee stack the app reads ("z2m" or "zha"): its HA devices win when an old device
        # of the other stack with the same IEEE address is still in HA's registry.
        self.stack = "z2m"
        self.device_ids: dict[str, str] = {}
        self.identify: dict[str, str] = {}
        self.areas: dict[str, str | None] = {}
        # Address -> area name, for the room a Bluetooth receiver is in.
        self.address_areas: dict[str, str] = {}
        self.names: dict[str, str | None] = {}
        self.battery: dict[str, dict[str, Any]] = {}
        # IEEE -> {the rest of a Zigbee2MQTT entity's unique id after "<ieee>_" -> entity id}.
        self.entities: dict[str, dict[str, str]] = {}
        # SMLIGHT coordinators with a temperature sensor (coordinator_temp.smlight_candidates).
        self.coordinator_candidates: list[dict] = []
        # Every SMLIGHT adapter, with the entities that say how it is doing (adapter_info.candidates).
        self.adapter_candidates: list[dict] = []
        # Hub integrations with devices in the registry (hub_devices.found): name -> how many.
        self.hubs: dict[str, int] = {}

    @property
    def available(self) -> bool:
        return bool(self.token)

    def _request(self, method: str, path: str, body: dict | None = None) -> Any:
        if not self.token:
            return None
        data = json.dumps(body).encode("utf-8") if body is not None else None
        request = urllib.request.Request(
            f"{self.api}{path}",
            data=data,
            method=method,
            headers={"Authorization": f"Bearer {self.token}", "Content-Type": "application/json"},
        )
        try:
            with _OPENER.open(request, timeout=15) as response:
                raw = response.read()
                return json.loads(raw) if raw else None
        except (OSError, http.client.HTTPException, ValueError) as err:
            # OSError covers URLError, timeouts and a connection Home Assistant drops while restarting.
            _LOGGER.warning("Home Assistant API %s %s failed: %s", method, path, err)
            return None

    def save_app_options(self, app_options: dict) -> bool:
        """Persist options to this app's Supervisor configuration (needs hassio_api)."""
        if not self.token:
            return False
        request = urllib.request.Request(
            "http://supervisor/addons/self/options",
            data=json.dumps({"options": app_options}).encode("utf-8"),
            method="POST",
            headers={"Authorization": f"Bearer {self.token}", "Content-Type": "application/json"},
        )
        try:
            with _OPENER.open(request, timeout=15) as response:
                return (json.loads(response.read() or b"{}") or {}).get("result") == "ok"
        except (urllib.error.URLError, TimeoutError, ValueError) as err:
            _LOGGER.warning("Saving app options failed: %s", err)
            return False

    def restart_app(self) -> bool:
        """Ask Supervisor to restart this app (needs hassio_api). False only when it refused: a restart
        that went through ends this process, or cuts the answer off."""
        if not self.token:
            return False
        request = urllib.request.Request(
            "http://supervisor/addons/self/restart",
            data=b"{}",
            method="POST",
            headers={"Authorization": f"Bearer {self.token}", "Content-Type": "application/json"},
        )
        try:
            with _OPENER.open(request, timeout=60) as response:
                response.read()
        except urllib.error.HTTPError as err:
            _LOGGER.warning("Restarting the app failed: HTTP %s", err.code)
            return False
        except TimeoutError:
            return True
        except urllib.error.URLError as err:
            _LOGGER.warning("Restarting the app failed: %s", err)
            return isinstance(err.reason, TimeoutError)
        except OSError:
            return True
        return True

    def announce(self, host: str, port: int, token: str) -> bool:
        """Tell Supervisor where this app is and its API token; only Home Assistant Core can read it back."""
        if not self.token:
            return False
        request = urllib.request.Request(
            "http://supervisor/discovery",
            data=json.dumps(
                {"service": DISCOVERY_SERVICE, "config": {"host": host, "port": port, "token": token}}
            ).encode("utf-8"),
            method="POST",
            headers={"Authorization": f"Bearer {self.token}", "Content-Type": "application/json"},
        )
        try:
            with _OPENER.open(request, timeout=15) as response:
                return (json.loads(response.read() or b"{}") or {}).get("result") == "ok"
        except (urllib.error.URLError, TimeoutError, ValueError) as err:
            _LOGGER.warning("Announcing the app to Home Assistant failed: %s", err)
            return False

    def battery_notes_replaced(self, device_id: str, when_iso: str) -> bool:
        result = self._request(
            "POST",
            "/services/battery_notes/set_battery_replaced",
            {"device_id": device_id, "datetime_replaced": when_iso},
        )
        return result is not None

    def _ws_connect(self, timeout: float = 15):
        import websocket  # websocket-client, installed in the Dockerfile

        if not self.token:
            raise RuntimeError("No Home Assistant access")
        ws = websocket.create_connection(self.websocket_url, timeout=timeout)
        try:
            json.loads(ws.recv())
            ws.send(json.dumps({"type": "auth", "access_token": self.token}))
            if json.loads(ws.recv()).get("type") != "auth_ok":
                raise RuntimeError("Home Assistant rejected the app's token")
        except Exception:
            ws.close()
            raise
        return ws

    def _ws_call(self, messages: list[dict], timeout: float = 15) -> list:
        """Run HA WebSocket commands (area registry etc. have no REST API)."""
        ws = self._ws_connect(timeout)
        try:
            results = []
            for index, message in enumerate(messages, 1):
                ws.send(json.dumps({"id": index, **message}))
                while True:
                    reply = json.loads(ws.recv())
                    if reply.get("id") == index:
                        break
                if not reply.get("success"):
                    raise RuntimeError((reply.get("error") or {}).get("message") or "Home Assistant returned an error")
                results.append(reply.get("result"))
            return results
        finally:
            ws.close()

    def ping_matter(self, device_id: str) -> dict[str, bool]:
        """matter/ping_node: the Matter server pings the node's known IP addresses. {address: answered}."""
        result = self._ws_call([{"type": "matter/ping_node", "device_id": device_id}], timeout=40)[0]
        return {str(k): bool(v) for k, v in result.items()} if isinstance(result, dict) else {}

    def press_button(self, entity_id: str) -> None:
        """Press a button entity (button.press)."""
        self._ws_call(
            [{"type": "call_service", "domain": "button", "service": "press", "target": {"entity_id": entity_id}}]
        )

    def list_areas(self) -> list[dict]:
        areas = self._ws_call([{"type": "config/area_registry/list"}])[0] or []
        return sorted(
            ({"id": a["area_id"], "name": a["name"], "floor_id": a.get("floor_id")} for a in areas),
            key=lambda a: a["name"].lower(),
        )

    def list_floors(self) -> list[dict]:
        """HA floors (2024.4+). Empty on older versions or if the registry can't be read."""
        try:
            floors = self._ws_call([{"type": "config/floor_registry/list"}])[0] or []
        except Exception:  # noqa: BLE001 - floors are optional, areas still work without them
            return []
        return [{"id": f["floor_id"], "name": f["name"], "level": f.get("level")} for f in floors]

    def find_device(self, ieee: str) -> str | None:
        """Look one device up live; the registry file on disk can lag behind HA."""
        devices, _ = ha_parts.whole_devices(self._ws_call([{"type": "config/device_registry/list"}])[0], [])
        device = _by_ieee(devices, self.stack).get(ieee)
        return device["id"] if device else None

    def leftovers(self, known: dict[str, dict], usage: bool = False) -> list[dict]:
        """Zigbee2MQTT devices left behind in HA (see find_leftovers), read live.
        With usage, also count the automations and scripts that refer to each one."""
        devices, entities, entries = self._ws_call(
            [
                {"type": "config/device_registry/list"},
                {"type": "config/entity_registry/list"},
                {"type": "config_entries/get", "domain": "mqtt"},
            ]
        )
        states = self._request("GET", "/states")
        if not isinstance(states, list):
            # Without states every entity would look dead, so list nothing.
            raise RuntimeError("Couldn't read Home Assistant's entity states")
        devices, entities = ha_parts.whole_devices(devices, entities)
        found = find_leftovers(
            devices,
            entities,
            {s.get("entity_id"): s.get("state") for s in states},
            {e["entry_id"] for e in entries or [] if e.get("domain", "mqtt") == "mqtt" and e.get("entry_id")},
            known,
        )
        if usage and found:
            try:
                related = self._ws_call(
                    [{"type": "search/related", "item_type": "device", "item_id": d["device_id"]} for d in found]
                )
                for device, hits in zip(found, related, strict=True):
                    device["automations"] = len((hits or {}).get("automation") or [])
                    device["scripts"] = len((hits or {}).get("script") or [])
            except Exception as err:  # noqa: BLE001 - usage is extra info, unknown is shown as such
                _LOGGER.warning("Looking up automations for leftover devices failed: %s", err)
        return found

    def device_usage(self, device_ids: list[str]) -> dict[str, dict[str, list[dict]]]:
        """The automations, scripts and scenes that use each HA device (see build_usage).
        One WebSocket connection for the searches, plus one read of the states for names,
        only when something was found. Raises when HA can't be asked."""
        device_ids = list(dict.fromkeys(device_ids))
        if not device_ids:
            return {}
        related = self._ws_call([{"type": "search/related", "item_type": "device", "item_id": d} for d in device_ids])
        states: dict[str, dict] = {}
        if any((hits or {}).get(domain) for hits in related for domain, _ in USAGE_KINDS):
            # Without states the names fall back to entity ids and the edit links are left out.
            listed = self._request("GET", "/states")
            if isinstance(listed, list):
                states = {s.get("entity_id"): s for s in listed if isinstance(s, dict)}
        return {d: build_usage(hits, states) for d, hits in zip(device_ids, related, strict=True)}

    def device_references(self, device_id: str) -> list[dict]:
        """Automations and scripts that name this HA device by its id (device triggers, conditions
        and actions), as {"kind", "name", "id", "places"}. A new device has another id, so these keep
        pointing at the old one. Raises when HA can't be asked."""
        usage = self.device_usage([device_id]).get(device_id) or {}
        items = [("automation", x) for x in usage.get("automations") or []]
        items += [("script", x) for x in usage.get("scripts") or []]
        items = items[:DEVICE_REFERENCES_MAX]
        if not items:
            return []
        configs = self._ws_call([{"type": f"{kind}/config", "entity_id": x["entity_id"]} for kind, x in items])
        out = []
        for (kind, item), answer in zip(items, configs, strict=True):
            places = device_id_places((answer or {}).get("config"), device_id)
            if places:
                out.append({"kind": kind, "name": item["name"], "id": item.get("id"), "places": places})
        return out

    def entity_usage(self, entity_ids: list[str]) -> dict[str, dict[str, list[dict]]]:
        """The automations, scripts and scenes that use each entity, like device_usage."""
        entity_ids = list(dict.fromkeys(entity_ids))
        if not entity_ids:
            return {}
        related = self._ws_call([{"type": "search/related", "item_type": "entity", "item_id": e} for e in entity_ids])
        states: dict[str, dict] = {}
        if any((hits or {}).get(domain) for hits in related for domain, _ in USAGE_KINDS):
            listed = self._request("GET", "/states")
            if isinstance(listed, list):
                states = {s.get("entity_id"): s for s in listed if isinstance(s, dict)}
        return {e: build_usage(hits, states) for e, hits in zip(entity_ids, related, strict=True)}

    def automation_sources(self) -> dict | None:
        """What automation_refs.check needs, over one connection: the configs of every automation and
        script, the entities of every scene, and the devices, entities, states and actions there are.
        None while Home Assistant is still starting. Raises when it can't be asked. "unread" lists the
        automations whose config Home Assistant wouldn't give."""
        ws = self._ws_connect(30)
        last_id = 0

        def batch(messages: list[dict]) -> list[dict]:
            """Send all, then collect the replies: hundreds of configs without a round trip each."""
            nonlocal last_id
            first = last_id + 1
            for message in messages:
                last_id += 1
                ws.send(json.dumps({"id": last_id, **message}))
            replies: dict[int, dict] = {}
            while len(replies) < len(messages):
                reply = json.loads(ws.recv())
                if reply.get("type") == "result" and first <= (reply.get("id") or 0) <= last_id:
                    replies[reply["id"]] = reply
            return [replies[i] for i in range(first, last_id + 1)]

        def needed(replies: list[dict]) -> list:
            for reply in replies:
                if not reply.get("success") or not reply.get("result"):
                    raise RuntimeError((reply.get("error") or {}).get("message") or "Home Assistant sent an empty list")
            return [reply["result"] for reply in replies]

        try:
            if needed(batch([{"type": "get_config"}]))[0].get("state") != "RUNNING":
                return None
            devices, entities, states, services = needed(
                batch(
                    [
                        {"type": "config/device_registry/list"},
                        {"type": "config/entity_registry/list"},
                        {"type": "get_states"},
                        {"type": "get_services"},
                    ]
                )
            )
            sources, unread = [], []
            for state in states:
                entity_id = str(state.get("entity_id") or "")
                kind, _, object_id = entity_id.partition(".")
                if kind not in ("automation", "script", "scene"):
                    continue
                attributes = state.get("attributes") or {}
                if attributes.get("restored"):
                    continue  # only its registry entry is left: there is no automation to read
                edit_id = object_id if kind == "script" else attributes.get("id")
                source = {
                    "entity_id": entity_id,
                    "kind": kind,
                    "name": str(attributes.get("friendly_name") or object_id),
                    "id": str(edit_id) if edit_id not in (None, "") else None,
                    # Scripts read "off" whenever they aren't running, so only an automation can be turned off.
                    "off": kind == "automation" and state.get("state") == "off",
                }
                if kind == "scene":
                    listed = attributes.get("entity_id")
                    source["entities"] = listed if isinstance(listed, list) else []
                sources.append(source)
            configs = [s for s in sources if s["kind"] != "scene"]
            for start in range(0, len(configs), AUTOMATION_BATCH):
                part = configs[start : start + AUTOMATION_BATCH]
                replies = batch([{"type": f"{s['kind']}/config", "entity_id": s["entity_id"]} for s in part])
                for source, reply in zip(part, replies, strict=True):
                    config = (reply.get("result") or {}).get("config") if reply.get("success") else None
                    if isinstance(config, dict):
                        source["config"] = config
                    else:
                        unread.append(source["entity_id"])
            return {
                "devices": devices,
                "entities": entities,
                "states": states,
                "services": {f"{domain}.{name}" for domain, names in services.items() for name in names},
                "sources": sources,
                "unread": unread,
            }
        finally:
            ws.close()

    def remove_leftovers(self, device_ids: list[str], known: dict[str, dict]) -> dict:
        """Remove the given HA devices, but only those that are still leftovers now.
        Each is removed from the MQTT config entry that owns it, nothing else."""
        go, refused = plan_removal(device_ids, self.leftovers(known))
        removed, failed = [], []
        for device in go:
            try:
                self._remove_from_mqtt(device)
                removed.append(device["device_id"])
                _LOGGER.info("Removed leftover device %s (%s) from Home Assistant", device["name"], device["ieee"])
            except Exception as err:  # noqa: BLE001 - report per device
                _LOGGER.warning("Removing leftover device %s failed: %s", device["name"], err)
                failed.append({"device_id": device["device_id"], "name": device["name"], "error": str(err)})
        return {"ok": not failed and not refused, "removed": removed, "refused": refused, "failed": failed}

    def _remove_from_mqtt(self, device: dict) -> None:
        remove = {"type": "config/device_registry/remove", "device_id": device["device_id"]}
        legacy = {
            "type": "config/device_registry/remove_config_entry",
            "device_id": device["device_id"],
            "config_entry_id": device["config_entry_id"],
        }
        if not device.get("sole_owner"):
            # Before HA 2026.8 a device could belong to several config entries: only the MQTT one goes.
            self._ws_call([legacy])
            return
        # A device owned by the MQTT entry alone is removed outright. remove_config_entry is
        # deprecated since HA 2026.8 and goes in 2027.9; older HA has no remove command.
        try:
            self._ws_call([remove])
        except RuntimeError as err:
            if "unknown command" not in str(err).lower():
                raise
            self._ws_call([legacy])

    def set_device_area(self, device_id: str, area_id: str | None) -> None:
        self._ws_call([{"type": "config/device_registry/update", "device_id": device_id, "area_id": area_id}])

    def device_entity_ids(self, ieee: str, base_topic: str) -> dict[str, str]:
        """A Zigbee2MQTT device's entities read live (see z2m_entity_ids)."""
        devices, entities = self._ws_call(
            [{"type": "config/device_registry/list"}, {"type": "config/entity_registry/list"}]
        )
        return z2m_entity_ids(*ha_parts.whole_devices(devices, entities), ieee, base_topic)

    def set_device_name(self, device_id: str, name: str) -> None:
        """The name the user gives a device, which is also the name ZHA shows for it."""
        self._ws_call([{"type": "config/device_registry/update", "device_id": device_id, "name_by_user": name}])

    def device_lists(self) -> tuple[list[dict], list[dict], list[dict]]:
        """(devices, entities, states), read live, the parts of a device counted in with it."""
        devices, entities, states = self._ws_call(
            [{"type": "config/device_registry/list"}, {"type": "config/entity_registry/list"}, {"type": "get_states"}]
        )
        return *ha_parts.whole_devices(devices, entities), states or []

    def daily_statistics(self, statistic_ids: list[str], days: int) -> dict[str, list[dict]]:
        """Daily rows (min, max, mean, state) from the recorder's long-term statistics, oldest first.
        Entities the recorder keeps no statistics for are missing from the result."""
        start = datetime.now(timezone.utc) - timedelta(days=days)
        result = self._ws_call(
            [
                {
                    "type": "recorder/statistics_during_period",
                    "start_time": start.isoformat(),
                    "statistic_ids": statistic_ids,
                    "period": "day",
                    "types": ["min", "max", "mean", "state"],
                }
            ]
        )[0]
        return result if isinstance(result, dict) else {}

    def set_entity_id(self, entity_id: str, new_entity_id: str) -> None:
        """Change an entity's ID. HA refuses when another entity already has new_entity_id."""
        self._ws_call(
            [{"type": "config/entity_registry/update", "entity_id": entity_id, "new_entity_id": new_entity_id}]
        )

    # --------------------------------------------------------------- outbound

    def fire_event(self, event_type: str, data: dict) -> None:
        self._request("POST", f"/events/{event_type}", data)

    def persistent_notification(self, title: str, message: str, notification_id: str, link: str | None = None) -> None:
        """`link`: a page of Home Assistant to offer under the message."""
        text = markdown_safe(message) + (f"\n\n[Open Shepherd]({link})" if link else "")
        self._request(
            "POST",
            "/services/persistent_notification/create",
            {"title": markdown_safe(title), "message": text, "notification_id": notification_id},
        )

    def dismiss_notification(self, notification_id: str) -> None:
        self._request("POST", "/services/persistent_notification/dismiss", {"notification_id": notification_id})

    def notify(self, service: str, title: str, message: str, data: dict | None = None) -> None:
        service = service.strip()
        if not service:
            return
        # Only notify services: the setting must never be able to run a script or shell command.
        domain, name = service.split(".", 1) if "." in service else ("notify", service)
        if domain != "notify" or not re.fullmatch(r"[a-z0-9_]+", name):
            _LOGGER.warning("Not sending to %s: only notify services are allowed", service)
            return
        if not name.startswith("mobile_app_"):
            # The phone app shows plain text. Other targets (the notification drawer, chat apps) may
            # render Markdown, where a device named "[Sign in](https://...)" becomes a link.
            title, message = markdown_safe(title), markdown_safe(message)
        payload: dict = {"title": title, "message": message}
        if data:
            payload["data"] = data
        self._request("POST", f"/services/{domain}/{name}", payload)

    def logbook(self, device_id: str, name: str, message: str) -> None:
        """Add a logbook entry tied to one of the device's entities, so it shows on the device page."""
        entities = [
            e
            for e in self._load_storage("core.entity_registry").get("entities", [])
            if e.get("device_id") == device_id and not e.get("disabled_by")
        ]
        if not entities:
            return
        entities.sort(key=lambda e: (not str(e.get("entity_id", "")).startswith("update."), e.get("entity_id", "")))
        self._request(
            "POST",
            "/services/logbook/log",
            {"name": name, "message": message, "entity_id": entities[0]["entity_id"], "domain": "z2m_tracker"},
        )

    # ---------------------------------------------------------------- inbound

    def _load_storage(self, name: str) -> dict:
        try:
            with open(os.path.join(self.config_dir, ".storage", name), encoding="utf-8") as handle:
                return (json.load(handle) or {}).get("data") or {}
        except (OSError, ValueError):
            return {}

    def _registries(self) -> tuple[list, list, list]:
        """Device, area and entity registries, the parts of a device counted in with it. Asked live, because HA writes the files
        to disk a few seconds after a change; the files are the fallback."""
        if self.token:
            try:
                devices, areas, entities = self._ws_call(
                    [
                        {"type": "config/device_registry/list"},
                        {"type": "config/area_registry/list"},
                        {"type": "config/entity_registry/list"},
                    ]
                )
                devices, entities = ha_parts.whole_devices(devices, entities)
                return devices, areas or [], entities
            except Exception as err:  # noqa: BLE001 - fall back to the files
                _LOGGER.warning("Reading HA registries over the WebSocket failed, using the files: %s", err)
        devices, entities = ha_parts.whole_devices(
            ha_parts.stored(self._load_storage("core.device_registry")),
            self._load_storage("core.entity_registry").get("entities", []),
        )
        return devices, self._load_storage("core.area_registry").get("areas", []), entities

    def refresh(self) -> None:
        """Map IEEE → HA device id, name and area, and collect Battery Notes info."""
        devices, area_list, entities = self._registries()
        area_names = {area.get("area_id"): area.get("name") for area in area_list}
        device_to_ieee: dict[str, str] = {}
        ieee_to_device: dict[str, str] = {}
        areas: dict[str, str | None] = {}
        names: dict[str, str | None] = {}
        for ieee, device in _by_ieee(devices, self.stack).items():
            ieee_to_device[ieee] = device["id"]
            device_to_ieee[device["id"]] = ieee
            areas[ieee] = area_names.get(device.get("area_id"))
            name = device.get("name_by_user") or device.get("name")
            names[ieee] = str(name) if name and str(name).lower() != ieee else None
        self.device_ids = ieee_to_device
        self.hubs = hub_devices.found(devices)
        self.areas = areas
        self.address_areas = bluetooth.areas_by_address(devices, area_names)
        self.names = names
        self.coordinator_candidates = coordinator_temp.smlight_candidates(devices, entities)
        self.adapter_candidates = adapter_info.candidates(devices, entities)

        # Zigbee2MQTT's discovery gives each entity the unique id "<ieee>_<object id>_<base topic>".
        z2m_entities: dict[str, dict[str, str]] = {}
        for entity in entities:
            ieee = device_to_ieee.get(entity.get("device_id") or "")
            unique_id = str(entity.get("unique_id") or "")
            if (
                ieee
                and entity.get("platform") == "mqtt"
                and unique_id.startswith(f"{ieee}_")
                and entity.get("entity_id")
            ):
                z2m_entities.setdefault(ieee, {})[unique_id[len(ieee) + 1 :]] = entity["entity_id"]
        self.entities = z2m_entities

        # Each device's Identify button (ZHA, Matter and others give one), pressed for Identify in the app.
        identify: dict[str, str] = {}
        for entity in entities:
            ieee = device_to_ieee.get(entity.get("device_id") or "")
            entity_id = str(entity.get("entity_id") or "")
            if not ieee or not entity_id.startswith("button.") or entity.get("disabled_by"):
                continue
            kind = entity.get("device_class") or entity.get("original_device_class")
            if kind == "identify" or (kind is None and entity_id.endswith("_identify")):
                identify.setdefault(ieee, entity_id)
        self.identify = identify

        wanted: dict[str, tuple[str, str]] = {}
        for entity in entities:
            if entity.get("platform") != "battery_notes":
                continue
            ieee = device_to_ieee.get(entity.get("device_id") or "")
            key = entity.get("translation_key")
            if ieee and key in ("battery_type", "battery_last_replaced"):
                wanted[entity["entity_id"]] = (ieee, key)
        battery: dict[str, dict[str, Any]] = {}
        if wanted and self.token:
            states = self._request("GET", "/states") or []
            for state in states:
                hit = wanted.get(state.get("entity_id"))
                if not hit or state.get("state") in (None, "unknown", "unavailable", ""):
                    continue
                ieee, key = hit
                battery.setdefault(ieee, {})["type" if key == "battery_type" else "last_replaced"] = state["state"]
        self.battery = battery

    def render(self, template: str) -> Any:
        """A template's result, parsed when it is JSON. None when Home Assistant doesn't answer."""
        return self._request("POST", "/template", {"template": template})

    def watch(
        self,
        on_change: Callable[[], None],
        stop_event: threading.Event,
        on_action: Callable[[dict], None] | None = None,
    ) -> None:
        """Call on_change whenever HA's device, area or entity registry changes, and on_action with
        the event data when a notification button is pressed.
        Runs until stop_event is set, reconnecting after a dropped connection."""
        import websocket  # websocket-client, installed in the Dockerfile

        event_types = REGISTRY_EVENTS + ((ACTION_EVENT,) if on_action else ())
        while not stop_event.is_set():
            ws = None
            try:
                ws = self._ws_connect()
                for index, event_type in enumerate(event_types, 1):
                    ws.send(json.dumps({"id": index, "type": "subscribe_events", "event_type": event_type}))
                ws.settimeout(60)
                _LOGGER.info("Watching Home Assistant's device registry for changes")
                on_change()  # catch anything missed while disconnected
                while not stop_event.is_set():
                    try:
                        message = json.loads(ws.recv())
                    except websocket.WebSocketTimeoutException:
                        continue
                    if message.get("type") != "event":
                        continue
                    event = message.get("event") or {}
                    if event.get("event_type") == ACTION_EVENT:
                        if on_action is not None:
                            try:
                                on_action(event.get("data") or {})
                            except Exception:  # noqa: BLE001 - a bad press must not drop the watch
                                _LOGGER.exception("Handling a notification button failed")
                    elif matters(event):
                        on_change()
            except Exception as err:  # noqa: BLE001 - reconnect below
                _LOGGER.warning("Home Assistant registry watch lost, retrying in 30 s: %s", err)
            finally:
                if ws is not None:
                    ws.close()
            stop_event.wait(30)
