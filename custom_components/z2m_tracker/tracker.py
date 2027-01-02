"""Client for the Shepherd app (the app does the recording)."""

from __future__ import annotations

import asyncio
import logging
import re
import time
from collections.abc import Callable
from datetime import timedelta
from typing import Any
from urllib.parse import quote

import aiohttp
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.storage import Store

from .batteries import add_extra, clean_extras, known_battery_types
from .const import (
    DISCOVERY_SERVICE,
    DOMAIN,
    FLOORPLAN_MAX_BYTES,
    SIGNAL_UPDATED,
    STATUS_ACTIVE,
    STATUS_REMOVED,
    VERSION,
    VERSION_ISSUE,
    app_connected,
    radio_name,
    repairs_on,
    repairs_wanted,
    serious_repair,
    version_gap,
)

_LOGGER = logging.getLogger(__name__)

# An app without /api/wait (before 2.8) is asked for its version this often, and for everything
# on every 8th ask: readings and last-seen times change without a new version.
POLL_INTERVAL = timedelta(seconds=15)
FULL_REFRESH_EVERY = 8
# A newer app holds one request open and answers the moment its data changes, or after this long.
WAIT_SECONDS = 25
WAIT_TIMEOUT = aiohttp.ClientTimeout(total=WAIT_SECONDS + 15)
# Small changes (a reading, a last-seen time) are fetched at most this often, and only when there are some.
SOFT_REFRESH_SECONDS = 120
# A burst of changes (a network coming back) is fetched once per this many seconds, not once per change.
MIN_LOAD_GAP = 2.0
REQUEST_TIMEOUT = aiohttp.ClientTimeout(total=20)
TEST_TIMEOUT = aiohttp.ClientTimeout(total=10)
# Requests the app answers only after Zigbee2MQTT replies (reconfigure waits up to 40 s).
SLOW_REQUEST_TIMEOUT = aiohttp.ClientTimeout(total=60)
# Sidebar translation keys the cards reuse, and how long a fetched language is kept.
CARD_STRING_PREFIXES = ("card.", "issue.", "unit.", "reading.", "net.")
STRINGS_TTL = 3600
# Most issues mirrored into Repairs and most names in the offline sensor's attribute.
MAX_REPAIRS = 50
MAX_OFFLINE_NAMES = 50
# Serious problems get their own Repairs text and a higher severity, and are never cut by MAX_REPAIRS.
SERIOUS_SEVERITY = {
    "critical_offline": ir.IssueSeverity.ERROR,
    "network_offline": ir.IssueSeverity.ERROR,
    "coordinator_backup": ir.IssueSeverity.WARNING,
}
# Markdown the HA frontend would turn into links, images or HTML (Repairs and to-do descriptions).
_MARKDOWN_RE = re.compile(r"([\\\[\]<>`])")


def markdown_safe(text: Any) -> str:
    """Device names and details from Zigbee2MQTT, unable to add links, images or HTML to markdown."""
    text = _MARKDOWN_RE.sub(r"\\\1", str(text or ""))
    text = re.sub(r"(?i)\b([a-z][a-z0-9+.-]*):(?=//)", r"\1:\\", text)
    return re.sub(r"(?i)\b(www)\.", r"\1\\.", text)


def redact_url(url: str) -> str:
    """The URL for logs, without any user:password@."""
    scheme, sep, rest = url.partition("://")
    return f"{scheme}{sep}{rest.rsplit('@', 1)[-1]}" if sep else url


async def async_discover_token(hass: HomeAssistant) -> str | None:
    """The app's API token, which the app hands to Supervisor and only Core can read back."""
    try:
        from homeassistant.components.hassio import get_supervisor_client

        found = await get_supervisor_client(hass).discovery.list()
    except Exception as err:  # noqa: BLE001 - not on Supervisor, or the app hasn't announced itself yet
        _LOGGER.debug("No Shepherd discovery from Supervisor: %s", err)
        return None
    for item in found:
        config = getattr(item, "config", None) or {}
        if (
            getattr(item, "service", None) == DISCOVERY_SERVICE
            and from_this_app(getattr(item, "addon", None))
            and isinstance(config.get("token"), str)
        ):
            return config["token"]
    return None


def from_this_app(slug: Any) -> bool:
    """True when a Supervisor discovery entry comes from this app, not another app using its service name.

    The slug is "<repository>_z2m_tracker" ("local_z2m_tracker" for a local copy). An entry that
    doesn't say which app sent it is taken as it was before.
    """
    return slug is None or str(slug).endswith("_z2m_tracker")


def _wifi_overlap(mhz: int | None, wifi: list[int]) -> str | None:
    """Same limits as the app's channels.py: a Wi-Fi channel reaches 11 MHz either side of its centre,
    and 1 MHz further out a Zigbee channel still touches it."""
    if not mhz or not wifi:
        return None
    gap = min(abs(mhz - (2484 if w == 14 else 2407 + 5 * w)) for w in wifi)
    return "overlap" if gap <= 11 else "near" if gap <= 12 else "clear"


def _network_summary(payload: dict[str, Any]) -> list[dict[str, Any]]:
    """Per-network facts for the network card, trimmed from the app's snapshot."""
    radio = payload.get("radio") or {}
    wifi = [int(w) for w in radio.get("wifi") or [] if isinstance(w, int)]
    channels = {n.get("topic"): n for n in radio.get("networks") or []}
    out = []
    for topic in payload.get("instances") or []:
        bridge = (payload.get("bridges") or {}).get(topic) or {}
        net = channels.get(topic) or {}
        scan = (payload.get("networkmap") or {}).get(topic) or {}
        backup = (payload.get("backups") or {}).get(topic) or {}
        out.append(
            {
                "topic": topic,
                "state": bridge.get("state"),
                "channel": net.get("channel"),
                "wifi_channels": wifi,
                "wifi": _wifi_overlap(net.get("mhz"), wifi),
                "scanned_at": scan.get("scanned_at"),
                "scanning": bool(scan.get("running_since")),
                "single_points": [
                    {
                        "ieee": p.get("ieee"),
                        "name": p.get("name"),
                        "routers": len(p.get("routers") or []),
                        "devices": p.get("devices") or 0,
                    }
                    for p in (payload.get("single_points") or {}).get(topic) or []
                ],
                "backup": {
                    "exists": bool(backup.get("exists")),
                    "date": backup.get("date"),
                    "has_key": bool(backup.get("has_key")),
                    "error": bool(backup.get("error")),
                }
                if backup.get("found")
                else None,
                **({"receivers": _receivers(payload)} if topic == "bluetooth" else {}),
            }
        )
    return out


def _receivers(payload: dict[str, Any]) -> list[dict[str, Any]]:
    """The Bluetooth receivers for the network card: name, online, devices heard best, slots."""
    rows = (payload.get("bluetooth") or {}).get("receivers") or []
    return [
        {
            "name": r.get("name") or r.get("source"),
            "online": r.get("online"),
            "devices": r.get("devices") or 0,
            "slots": r.get("slots"),
            "free": r.get("free"),
        }
        for r in rows
        if isinstance(r, dict)
    ]


class TrackerAppError(Exception):
    """Raised when the app cannot be reached or returns an error."""


async def async_test_connection(hass: HomeAssistant, app_url: str, token: str | None) -> str | None:
    """Ask the app at app_url for its version, the way the integration will. None when it answers,
    otherwise the error to show on the form: "invalid_auth" or "cannot_connect"."""
    token = token or await async_discover_token(hass)
    headers = {"Authorization": f"Bearer {token}"} if token else None
    try:
        async with async_get_clientsession(hass).get(
            f"{app_url.rstrip('/')}/api/version", timeout=TEST_TIMEOUT, headers=headers, allow_redirects=False
        ) as response:
            if response.status in (401, 403):
                return "invalid_auth"
            payload = await response.json(content_type=None)
            if response.status != 200 or not isinstance(payload, dict) or "version" not in payload:
                return "cannot_connect"
    except (aiohttp.ClientError, TimeoutError, ValueError):
        return "cannot_connect"
    return None


class Z2MTracker:
    """Mirrors the app's device history and forwards edits to it."""

    def __init__(self, hass: HomeAssistant, app_url: str, repairs: bool = True, token: str | None = None) -> None:
        self.hass = hass
        self.repairs = repairs
        self.app_url = app_url.rstrip("/")
        host = self.app_url.split("://", 1)[-1].split(":", 1)[0].split("/", 1)[0]
        self.panel = f"/app/{host.replace('-', '_')}"
        self._session = async_get_clientsession(hass)
        # Typed in by hand when the app runs in plain Docker; otherwise Supervisor hands it over.
        self._manual_token = token
        self._token: str | None = token
        self.data: dict[str, Any] = {"devices": {}, "events": [], "imported": None, "issues": []}
        self.base_topics: list[str] = []
        self.available = False
        # When the app last answered a request (monotonic), for the "Shepherd connected" sensor.
        self._answered_at: float | None = None
        self._version: str | None = None
        # The app's own version (as against its data version above), from /api/version.
        self.app_version: str | None = None
        self._polls = 0
        self._unsub_poll: Callable[[], None] | None = None
        # The open /api/wait request to an app that has it; while it runs, the timed poll stands down.
        self._watch_task: asyncio.Task | None = None
        self._stopped = False
        # The app's count of small changes at the last fetch, and when that fetch was (monotonic).
        self._soft: Any = None
        self._loaded_at = 0.0
        self._listeners: set[Callable[[], None]] = set()
        self._lock = asyncio.Lock()
        # Repairs issue ids fixed from HA, hidden until the deadline (monotonic) or until the app clears them.
        self._snoozed: dict[str, float] = {}
        # Card translations and the language list: key -> (monotonic time fetched, result).
        self._strings: dict[str, tuple[float, Any]] = {}
        # Batteries put on the to-do list by hand (through Assist): {battery type: count}. Kept by
        # Home Assistant, not the app, like the list itself.
        self.shopping_extras: dict[str, int] = {}
        self._extras_store: Store = Store(hass, 1, f"{DOMAIN}.shopping_extras")

    async def async_start(self) -> None:
        try:
            self.shopping_extras = clean_extras(await self._extras_store.async_load())
        except Exception:  # noqa: BLE001
            _LOGGER.warning("Couldn't read the batteries added to the to-do list", exc_info=True)
        if not self._manual_token:
            self._token = await async_discover_token(self.hass)
        await self._async_poll(None)
        self._unsub_poll = async_track_time_interval(self.hass, self._async_poll, POLL_INTERVAL)

    async def async_stop(self) -> None:
        self._stopped = True
        if self._unsub_poll:
            self._unsub_poll()
            self._unsub_poll = None
        if self._watch_task:
            self._watch_task.cancel()
            self._watch_task = None
        self._clear_repairs(everything=True)

    async def _request(
        self, method: str, path: str, body: dict | None = None, timeout: aiohttp.ClientTimeout = REQUEST_TIMEOUT
    ) -> Any:
        headers = {"Authorization": f"Bearer {self._token}"} if self._token else None
        if self._session.closed:
            # Home Assistant closes its HTTP session as it shuts down; aiohttp would raise RuntimeError.
            raise TrackerAppError("Home Assistant is shutting down")
        try:
            async with self._session.request(
                method, f"{self.app_url}{path}", json=body, timeout=timeout, headers=headers
            ) as response:
                # Any answer counts, a refusal too: the app is running.
                self._answered_at = time.monotonic()
                if response.status == 403:
                    if self._manual_token:
                        raise TrackerAppError("The app refused the API token set in this integration's options")
                    # The app was reinstalled (new token) or announced itself after we started: ask again.
                    token = await async_discover_token(self.hass)
                    if token and token != self._token:
                        self._token = token
                        return await self._request(method, path, body, timeout)
                    raise TrackerAppError("The app refused the request (no valid API token from Supervisor)")
                payload = await response.json(content_type=None)
                if response.status >= 400:
                    message = payload.get("error") if isinstance(payload, dict) else None
                    raise TrackerAppError(message or f"HTTP {response.status}")
                return payload
        except (aiohttp.ClientError, TimeoutError, ValueError) as err:
            raise TrackerAppError(str(err) or err.__class__.__name__) from err

    async def _async_poll(self, _now: Any) -> None:
        if self._closing:
            # A timer that fires during shutdown: nothing to fetch, and nothing worth a warning.
            return
        if self._watch_task and not self._watch_task.done():
            # The app tells us about changes itself.
            return
        async with self._lock:
            self._polls += 1
            try:
                payload = await self._request("GET", "/api/version")
                self._seen_app_version(payload.get("app"))
                version = payload.get("version")
                if version != self._version or not self.available or self._polls % FULL_REFRESH_EVERY == 0:
                    await self._async_load()
                    self._soft = payload.get("soft")
            except TrackerAppError as err:
                # Logged when it goes away, and on the first poll so a wrong URL or token shows at once.
                if self.available or self._polls == 1:
                    _LOGGER.warning("Shepherd app unreachable at %s: %s", redact_url(self.app_url), err)
                    self.available = False
                    self._notify()
                return
        if payload.get("wait") is True and not self._stopped:
            self._watch_task = self.hass.async_create_background_task(self._async_watch(), f"{DOMAIN}_watch")

    async def _async_watch(self) -> None:
        """Keep one request open to the app. It answers the moment its data changes, so sensors,
        Repairs and cards follow within a second, and nothing is fetched while nothing changes.
        Ends when the app can't be reached; the timed poll then takes over and starts it again."""
        while True:
            asked = time.monotonic()
            try:
                path = f"/api/wait?version={quote(self._version or '', safe='')}&timeout={WAIT_SECONDS}"
                payload = await self._request("GET", path, timeout=WAIT_TIMEOUT)
                self._seen_app_version(payload.get("app"))
                changed = payload.get("version") != self._version
                # Readings and last-seen times: worth a fetch now and then, but only when there are some.
                stale = payload.get("soft") != self._soft and time.monotonic() - self._loaded_at >= SOFT_REFRESH_SECONDS
                if changed or stale:
                    await asyncio.sleep(max(0.0, MIN_LOAD_GAP - (time.monotonic() - self._loaded_at)))
                    async with self._lock:
                        await self._async_load()
                    self._soft = payload.get("soft")
                elif time.monotonic() - asked < 1:
                    # Answered at once with nothing new (a proxy that won't hold a request): don't spin.
                    await asyncio.sleep(1)
            except TrackerAppError as err:
                if self._closing:
                    return
                if self.available:
                    _LOGGER.warning("Shepherd app unreachable at %s: %s", redact_url(self.app_url), err)
                    self.available = False
                    self._notify()
                return

    @property
    def connected(self) -> bool:
        """False once the app has not answered for 5 minutes. Slower than `available`, which drops at the first miss."""
        return app_connected(self._answered_at, time.monotonic())

    @property
    def _closing(self) -> bool:
        """True once this entry is unloaded or Home Assistant is shutting down (it closes the HTTP
        session we share, while our timer can still fire once more)."""
        return self._stopped or self.hass.is_stopping or self._session.closed

    @property
    def live(self) -> bool:
        """True while the app tells us about changes itself (one open request), False while we ask on a timer."""
        return self._watch_task is not None and not self._watch_task.done()

    @property
    def seconds_since_load(self) -> int | None:
        return round(time.monotonic() - self._loaded_at) if self._loaded_at else None

    @callback
    def _seen_app_version(self, version: Any) -> None:
        """Raise a repair while the app and the integration are a feature release apart, and clear it when they match."""
        version = str(version) if version else None
        if version == self.app_version:
            return
        self.app_version = version
        gap = version_gap(version, VERSION) if self.repairs else None
        if gap is None:
            ir.async_delete_issue(self.hass, DOMAIN, VERSION_ISSUE)
            return
        ir.async_create_issue(
            self.hass,
            DOMAIN,
            VERSION_ISSUE,
            is_fixable=False,
            is_persistent=False,
            severity=ir.IssueSeverity.WARNING,
            translation_key=f"version_{gap}",
            translation_placeholders={"app": markdown_safe(version), "integration": VERSION},
        )

    async def _async_load(self) -> None:
        payload = await self._request("GET", "/api/devices")
        self.data = {
            "devices": {device["ieee"]: device for device in payload.get("devices") or []},
            "events": payload.get("events") or [],
            "imported": payload.get("imported"),
            "issues": payload.get("issues") or [],
            "options": payload.get("options") or {},
            "battery_shopping": payload.get("battery_shopping") or [],
            # Spares in the cupboard by battery type, as entered in the app.
            "battery_stock": payload.get("battery_stock") or {},
            # Named sets of devices put away together (Christmas lights), for the store and resume actions.
            "storage_groups": payload.get("storage_groups") or [],
            "maintenance": payload.get("maintenance") or [],
            "networks": _network_summary(payload),
            # Each network's mesh score with its parts, for the Assist answer.
            "mesh_scores": payload.get("mesh_scores") or {},
            # For the Assist answers: grouped problems with a likely cause, and the map's advice.
            "incidents": payload.get("incidents") or [],
            "single_points": payload.get("single_points") or {},
            # What a waiting Zigbee2MQTT update changes, for the update card (None from older apps).
            "z2m_updates": payload.get("z2m_updates"),
            "router_placement": payload.get("router_placement") or {},
            # Community ratings for the models on these networks (app 2.0+; None from older apps).
            "community": payload.get("community"),
            # The floors drawn in the app with where each device sits, for the floor plan card.
            "floorplan": payload.get("floorplan") or {},
        }
        if self.repairs:
            self._sync_repairs()
        self.base_topics = payload.get("instances") or []
        self._loaded_at = time.monotonic()
        self._version = payload.get("version")
        self.available = True
        # Every time, not only on a new version: readings and last-seen times change without one,
        # and the cards have no timer of their own to pick those up.
        self._notify()

    async def async_refresh_now(self) -> None:
        async with self._lock:
            try:
                await self._async_load()
            except TrackerAppError as err:
                _LOGGER.debug("Refresh after edit failed: %s", err)

    # ---------------------------------------------------------------- repairs

    @callback
    def _sync_repairs(self) -> None:
        """Mirror the app's alerting issues into Settings > Repairs; they clear when fixed."""
        options = self.data.get("options") or {}
        # The app's master alerts switch covers Repairs too, and so does its own Repairs switch.
        if not repairs_on(options):
            self._snoozed.clear()
            self._clear_repairs()
            return
        wanted = repairs_wanted(self.data.get("issues") or [], options, MAX_REPAIRS)
        self._prune_snoozed(wanted)
        registry = ir.async_get(self.hass)
        for domain, issue_id in list(registry.issues):
            if domain == DOMAIN and issue_id not in wanted and issue_id != VERSION_ISSUE:
                ir.async_delete_issue(self.hass, DOMAIN, issue_id)
        for issue_id, issue in wanted.items():
            device = str(issue.get("ieee") or "")
            # Network and group issues have no single device to fix or mute.
            network = device.startswith(("network:", "group:"))
            serious = serious_repair(issue)
            ir.async_create_issue(
                self.hass,
                DOMAIN,
                issue_id,
                data={"ieee": device, "kind": str(issue.get("kind") or "")},
                is_fixable=not network,
                is_persistent=False,
                severity=SERIOUS_SEVERITY.get(serious or "", ir.IssueSeverity.WARNING),
                translation_key=serious or ("network_issue" if network else "device_issue"),
                # Placeholders go into markdown: names from Zigbee2MQTT must not add links or images.
                translation_placeholders={
                    "name": markdown_safe(issue.get("name") or issue.get("ieee") or ""),
                    "title": markdown_safe(issue.get("label") or issue.get("title") or ""),
                    "detail": markdown_safe(issue.get("detail") or ""),
                    "panel": self.panel,
                    "radio": radio_name(issue.get("instance")),
                },
            )

    @callback
    def snooze_repair(self, issue_id: str, seconds: float) -> None:
        """Keep a fixed issue out of Repairs while the fix takes effect (e.g. a new battery reports)."""
        self._snoozed[issue_id] = time.monotonic() + seconds

    @callback
    def _prune_snoozed(self, wanted: dict[str, dict]) -> None:
        """Drop snoozes that ran out or whose problem cleared, and leave snoozed issues out of `wanted`."""
        now = time.monotonic()
        for issue_id, until in list(self._snoozed.items()):
            if issue_id not in wanted or until <= now:
                del self._snoozed[issue_id]
            else:
                del wanted[issue_id]

    @callback
    def _clear_repairs(self, everything: bool = False) -> None:
        """Remove the app's problems from Repairs. The version repair is the integration's own and
        stays unless `everything` is set (the integration is stopping)."""
        registry = ir.async_get(self.hass)
        for domain, issue_id in list(registry.issues):
            if domain == DOMAIN and (everything or issue_id != VERSION_ISSUE):
                ir.async_delete_issue(self.hass, DOMAIN, issue_id)

    @callback
    def _notify(self) -> None:
        async_dispatcher_send(self.hass, SIGNAL_UPDATED)
        for listener in list(self._listeners):
            listener()

    @callback
    def async_add_listener(self, listener: Callable[[], None]) -> Callable[[], None]:
        self._listeners.add(listener)

        @callback
        def _remove() -> None:
            self._listeners.discard(listener)

        return _remove

    # ---------------------------------------------------------------- summary

    @callback
    def counts(self) -> dict[str, int]:
        active = removed = offline = 0
        for record in self.data["devices"].values():
            # Frozen devices (a network the app no longer listens to) aren't counted.
            if record.get("type") == "Coordinator" or record.get("frozen"):
                continue
            if record.get("status") == STATUS_REMOVED:
                removed += 1
            else:
                active += 1
                if record.get("availability") == "offline":
                    offline += 1
        return {"active": active, "removed": removed, "offline": offline}

    @callback
    def offline_names(self) -> list[str]:
        return sorted(
            str(record.get("friendly_name") or record["ieee"])
            for record in self.data["devices"].values()
            if record.get("status") == STATUS_ACTIVE
            and not record.get("frozen")
            and record.get("availability") == "offline"
            and record.get("type") != "Coordinator"
        )[:MAX_OFFLINE_NAMES]

    @callback
    def issues(self) -> list[dict]:
        return self.data.get("issues") or []

    @callback
    def battery_alert_percent(self) -> int:
        try:
            return int((self.data.get("options") or {}).get("battery_alert_percent", 15))
        except (TypeError, ValueError):
            return 15

    @callback
    def battery_stock(self) -> dict[str, int]:
        """Spare batteries by type. Only whole numbers: anything else in the app's data is left out."""
        stock = self.data.get("battery_stock") or {}
        return {str(k): v for k, v in stock.items() if isinstance(v, int) and not isinstance(v, bool)}

    @callback
    def networks(self) -> list[dict]:
        return self.data.get("networks") or []

    @callback
    def last_event(self) -> dict | None:
        events = self.data["events"]
        return events[-1] if events else None

    async def async_card_strings(self, language: str) -> dict[str, Any]:
        """The app's translations the cards use, in the closest language the app has.

        Cached for an hour per language the app has. An older app without a language,
        or without the card keys, leaves the cards on their built-in English.
        """
        index = await self._cached("index", lambda: self._request("GET", "/i18n/index.json"))
        codes = [str(lang.get("code")) for lang in (index or {}).get("languages") or [] if isinstance(lang, dict)]
        low = language.lower()
        base = low.split("-")[0]
        code = (
            next((c for c in codes if c.lower() == low), None)
            or next((c for c in codes if c.lower() == base), None)
            or next((c for c in codes if c.split("-")[0].lower() == base), None)
        )
        # Cached by the language the app has, not the one asked for: any user can ask for any
        # well-formed code, and those must not each add a cache entry and two requests to the app.
        code = code or "en"

        async def fetch() -> dict[str, Any]:
            strings: dict[str, Any] = {}
            if code != "en":
                payload = await self._request("GET", f"/i18n/{code}.json")
                if isinstance(payload, dict):
                    strings = {k: v for k, v in payload.items() if k.startswith(CARD_STRING_PREFIXES)}
            return {"language": code, "strings": strings}

        return await self._cached(f"lang:{code}", fetch)

    async def async_floorplan_image(self, floor_id: str) -> bytes:
        """A floor's image from the app, as stored. Raises TrackerAppError when there is none."""
        headers = {"Authorization": f"Bearer {self._token}"} if self._token else None
        if self._session.closed:
            raise TrackerAppError("Home Assistant is shutting down")
        try:
            async with self._session.get(
                f"{self.app_url}/api/floorplan/image",
                params={"floor": floor_id},
                timeout=REQUEST_TIMEOUT,
                headers=headers,
                allow_redirects=False,
            ) as response:
                if response.status != 200:
                    raise TrackerAppError(f"HTTP {response.status}")
                data = await response.content.read(FLOORPLAN_MAX_BYTES + 1)
        except (aiohttp.ClientError, TimeoutError) as err:
            raise TrackerAppError(str(err) or err.__class__.__name__) from err
        if len(data) > FLOORPLAN_MAX_BYTES:
            raise TrackerAppError("The image is too large")
        return data

    async def _cached(self, key: str, fetch: Callable[[], Any]) -> Any:
        cached = self._strings.get(key)
        if cached and time.monotonic() - cached[0] < STRINGS_TTL:
            return cached[1]
        result = await fetch()
        self._strings[key] = (time.monotonic(), result)
        return result

    # ------------------------------------------------------------------ edits

    async def async_set_note(self, ieee: str, note: str) -> None:
        await self._request("POST", "/api/note", {"ieee": ieee, "note": note})
        await self.async_refresh_now()

    async def async_forget(self, ieee: str) -> None:
        await self._request("POST", "/api/forget", {"ieee": ieee})
        await self.async_refresh_now()

    async def async_import_history(self) -> dict[str, Any]:
        result = await self._request("POST", "/api/import")
        await self.async_refresh_now()
        return result

    async def async_mute(self, ieee: str, kinds: list[str], days: float | None = None) -> None:
        """Mute checks for one device; days=None mutes until unmuted in the app."""
        for kind in kinds:
            await self._request("POST", "/api/mute", {"ieee": ieee, "kind": kind, "muted": True, "days": days})
        await self.async_refresh_now()

    async def async_battery_replaced(
        self, ieee: str | list[str], date: str | None = None, note: str = "", brand: str = ""
    ) -> dict[str, Any]:
        """Record a battery change for one device or several; no date means today in the app's time zone."""
        ieees = [ieee] if isinstance(ieee, str) else ieee
        extra = {
            **({"date": date} if date else {}),
            **({"note": note} if note else {}),
            **({"brand": brand} if brand else {}),
        }
        result: dict[str, Any] = {}
        try:
            for one in ieees:
                body = {"ieee": one, **extra}
                result = await self._request("POST", "/api/battery/replaced", body, timeout=SLOW_REQUEST_TIMEOUT)
        finally:
            await self.async_refresh_now()
        return result

    async def async_maintenance_done(self, ieee: str, task_id: str) -> dict[str, Any]:
        """Mark a maintenance task done today (in the app's time zone)."""
        try:
            return await self._request("POST", "/api/maintenance/done", {"ieee": ieee, "id": task_id})
        finally:
            await self.async_refresh_now()

    async def async_reconfigure(self, ieee: str) -> None:
        await self._request("POST", "/api/reconfigure", {"ieee": ieee}, timeout=SLOW_REQUEST_TIMEOUT)
        await self.async_refresh_now()

    async def async_ota_update(self, ieee: str) -> None:
        await self._request("POST", "/api/ota", {"ieee": ieee, "action": "update"})
        await self.async_refresh_now()

    # --------------------------------------------------------------- services

    async def async_set_battery_type(self, ieee: str, battery_type: str) -> None:
        """Set the battery type, keeping the quantity and install date already recorded."""
        info = (self.data["devices"].get(ieee) or {}).get("battery_info") or {}
        body = {
            "ieee": ieee,
            "info": {"type": battery_type, "quantity": info.get("quantity"), "installed": info.get("installed")},
        }
        await self._request("POST", "/api/battery", body)
        await self.async_refresh_now()

    async def async_network_scan(self, base_topic: str | None = None) -> None:
        await self._request("POST", "/api/networkmap", {"instance": base_topic} if base_topic else {})

    async def async_set_stored(self, ieees: list[str], stored: bool) -> None:
        """Put devices away (no health checks while stored) or start monitoring them again."""
        await self._request("POST", "/api/stored", {"items": ieees, "stored": stored})
        await self.async_refresh_now()

    async def async_store_group(self, group_id: str, stored: bool) -> None:
        await self._request("POST", "/api/storage_group/store", {"id": group_id, "stored": stored})
        await self.async_refresh_now()

    async def async_set_critical(self, ieee: str, critical: bool) -> None:
        await self._request("POST", "/api/critical", {"ieee": ieee, "critical": critical})
        await self.async_refresh_now()

    async def async_set_battery_stock(
        self, battery_type: str, count: int | None = None, change: int | None = None
    ) -> dict[str, Any]:
        """Set the spare count for a battery type, or add `change` to it (negative takes some away)."""
        body: dict[str, Any] = {"type": battery_type}
        if count is not None:
            body["count"] = count
        else:
            body["delta"] = change
        try:
            return await self._request("POST", "/api/battery_stock", body)
        finally:
            await self.async_refresh_now()

    async def async_add_shopping_extra(self, battery_type: str, count: int) -> tuple[str, int]:
        """Put `count` batteries of a type on the battery to-do list. Returns the type as listed
        and how many of it are now on the list by hand. ValueError for a bad type or count."""
        result = add_extra(self.shopping_extras, battery_type, count, known_battery_types(self.data))
        await self._extras_store.async_save(dict(self.shopping_extras))
        self._notify()
        return result

    async def async_remove_shopping_extra(self, battery_type: str) -> None:
        """Take a type added by hand off the battery to-do list (it was bought)."""
        if self.shopping_extras.pop(battery_type, None) is not None:
            await self._extras_store.async_save(dict(self.shopping_extras))
            self._notify()

    async def async_pause_alerts(self, minutes: int | None = None) -> None:
        """Pause every alert for some minutes; None pauses until resumed."""
        await self._request("POST", "/api/alerts/pause", {"minutes": minutes})
        await self.async_refresh_now()

    async def async_resume_alerts(self) -> None:
        await self._request("POST", "/api/alerts/resume", {})
        await self.async_refresh_now()

    # ---------------------------------------------------------- repair fixes

    async def async_acknowledge_bindings(self, ieee: str) -> None:
        await self._request("POST", "/api/bindings/ack", {"ieee": ieee})
        await self.async_refresh_now()

    async def async_restore_bindings(self, ieee: str) -> dict[str, Any]:
        # One bind request per lost binding, each waiting up to 30 s for the device.
        result = await self._request(
            "POST", "/api/bindings/restore", {"ieee": ieee}, timeout=aiohttp.ClientTimeout(total=300)
        )
        await self.async_refresh_now()
        return result
