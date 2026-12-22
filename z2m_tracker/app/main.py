"""Shepherd app: MQTT listener, health monitor, alerts and web UI/API on the ingress port."""

from __future__ import annotations

import json
import logging
import os
import queue
import re
import secrets
import signal
import socket
import ssl
import sys
import threading
import time
from datetime import datetime
from http.server import ThreadingHTTPServer
from pathlib import Path
from zoneinfo import ZoneInfo

import bluetooth
import coordinator_temp
import daily_summary
import demo
import disk_usage
import energy_use
import feedback
import outbound
import paho.mqtt.client as mqtt
import saved_views
import settings_defaults
import settings_file
import setup_guide
import sources as source_registry
import standalone
import ui_mode
import wifi
import zwave
from battery_library import BatteryLibrary, clean_shop_url
from broker_stats import FILTER as SYS_FILTER
from broker_stats import BrokerStats
from community import CommunityRatings
from discovery import AVAILABILITY, Discovery, heartbeat_due
from discovery import BASE as DISCOVERY_BASE
from discovery import PREFIX as DISCOVERY_PREFIX
from ha import HomeAssistant
from health import CHECKS, DEFAULT_NOTIFY, mutes_of, offer_new_kinds
from matter import MATTER_INSTANCE, MatterSource
from metrics import Metrics
from mqtt_status import NOTIFICATION_ID, NOTIFICATION_TITLE, MqttStatus, explain_error, explain_refusal, probe
from naming import clean_pattern
from ota import OtaManager, parse_window
from retained import OLD_NAME, RetainedStore
from retained import collect as collect_retained
from stuck import SEED_DAYS as STUCK_SEED_DAYS
from tracker import Tracker
from tracker_base import IEEE_RE, base_topic_list
from usage import UsageRefresher
from zha import ZHA_INSTANCE, ZhaSource, sources

# The modules this file is split into import names from `main`. Run as a script this module is
# `__main__`: without this line their import would load and start a second copy of it.
sys.modules.setdefault("main", sys.modules[__name__])

# Everything the app writes (history, coordinator backup copies with the network key, the API token)
# is for this app alone: no other user in the container or on a shared /data folder can read it.
os.umask(0o077)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", stream=sys.stdout)
_LOGGER = logging.getLogger("z2m_tracker")
# The last warnings and errors, for Settings > Help & feedback.
LOG_BUFFER = feedback.LogBuffer()
logging.getLogger().addHandler(LOG_BUFFER)

VERSION = "3.5.2"
PORT = 8099
# Prometheus scrape port: only opened when metrics_token is set.
METRICS_PORT = 9099
METRICS_TOKEN_MIN = 16
# Plain Docker, no Supervisor (Home Assistant Container): see standalone.py.
STANDALONE = standalone.is_standalone()
DATA_DIR = os.environ.get("DATA_DIR") or "/data"
DATA_PATH = f"{DATA_DIR}/history.json"
METRICS_PATH = f"{DATA_DIR}/metrics.json"
SCANS_PATH = f"{DATA_DIR}/scans.json"
OPTIONS_PATH = f"{DATA_DIR}/options.json"
TOKEN_PATH = f"{DATA_DIR}/api_token"
COMMUNITY_PATH = f"{DATA_DIR}/community_ratings.json"
COMMUNITY_ID_PATH = f"{DATA_DIR}/community_id"
STORAGE_SIZES_PATH = f"{DATA_DIR}/{disk_usage.SIZES_FILE}"
STORAGE_SAMPLE_INTERVAL = 3600
CONFIG_DIR = os.environ.get("HA_CONFIG_DIR") or "/homeassistant"
MIGRATE_FROM = f"{CONFIG_DIR}/.storage/z2m_tracker"
APP_DIR = Path(__file__).parent
WWW = APP_DIR / "www"
I18N_DIR = WWW / "i18n"
LANG_RE = re.compile(r"^[a-z]{2,3}(-[A-Za-z0-9]{2,8})?$")
# Fonts are served from this fixed list, so a request path never becomes a file path.
FONTS = {font.name: font for font in (WWW / "fonts").glob("*.woff2")}
SAVE_INTERVAL = 30
METRICS_SAVE_INTERVAL = 900
HEALTH_INTERVAL = 60
HA_REFRESH_INTERVAL = 6 * 3600
# Newly watched readings are checked against HA's long-term statistics this often, over this many days.
STUCK_SEED_INTERVAL = 600
# The coordinator's temperature sensors are read from Home Assistant this often.
COORDINATOR_TEMP_INTERVAL = 300
# Wait this long after a registry change before re-reading, so a burst of changes
# (a new device brings a dozen entities) costs one refresh.
HA_CHANGE_DELAY = 5
FIRST_IMPORT_WAIT = 120

# Who may use the API. Supervisor's ingress proxy has already checked the HA login (and that the user
# is an admin), so it needs nothing more. Everything else, including HA Core, which shares its address
# with every host-network app, must send the API token. Supervisor hands that token to the integration
# through discovery, which only Core can read.
INGRESS_PROXY = "172.30.32.2"
LOOPBACK = {"127.0.0.1", "::1"}
# Commands from Home Assistant over MQTT (reconfigure, battery replaced): one per device per minute.
COMMAND_COOLDOWN = 60

DEFAULT_OPTIONS = {
    "zigbee2mqtt": True,
    "zha": False,
    "matter": False,
    "wifi": False,
    "wifi_integrations": ["esphome", "shelly"],
    "zwave": False,
    "zwave_dropped_percent": 5,
    "bluetooth": False,
    "base_topics": ["zigbee2mqtt"],
    "z2m_panels": [],
    "persistent_notifications": True,
    "notify_service": "",
    "alert_actions": True,
    "alert_on_join": True,
    "offline_alert_minutes": 60,
    "critical_offline_minutes": 5,
    "alert_repeat_hours": 24,
    "frozen_alert_hours": 24,
    "stuck_measurement_enabled": True,
    "stuck_measurement_days": 5,
    "battery_alert_percent": 15,
    "networkmap_hour": 3,
    "networkmap_timeout_minutes": 60,
    "scan_after_change": True,
    "ha_entities": True,
    "weekly_summary": True,
    "summary_day": 0,
    "summary_hour": 9,
    "daily_summary": False,
    "alerts_enabled": True,
    "fire_events": True,
    "ha_repairs": True,
    "disabled_checks": [],
    "notify_checks": list(DEFAULT_NOTIFY),
    "wifi_channels": "",
    "chatty_per_hour": 1200,
    "weak_signal_lqi": 30,
    "coordinator_hot_celsius": coordinator_temp.DEFAULT_LIMIT,
    "ota_window": "",
    "ota_min_battery": 30,
    "battery_auto_detect": True,
    "battery_confirm_detected": False,
    "quiet_hours": False,
    "learn_rhythm": True,
    "expected_outages": True,
    "storage_auto_resume": True,
    "quiet_start": "23:00",
    "quiet_end": "07:00",
    "escalate_enabled": False,
    "escalate_hours": 2,
    "escalate_service": "",
    "escalate_critical_only": True,
    "naming_pattern": "",
    "battery_shop_url": "",
    "retained_autoclear": False,
    "broker_stats": True,
    "impossible_temp_min": -30,
    "impossible_temp_max": 60,
    "humidity_stuck_hours": 6,
    "energy_price": 0,
    "community_ratings_fetch": True,
    "saved_views": [],
    **outbound.DEFAULTS,
}

CHECK_KEYS = {key for key, _, _, _ in CHECKS}
# Companion app data for a critical device's alert: Android delivers it at once (high priority,
# no time to live), iOS shows it as time-sensitive, which breaks through Focus modes.
CRITICAL_PUSH = {"priority": "high", "ttl": 0, "push": {"interruption-level": "time-sensitive"}}
EVENT_KEYS = {"joined": "joined", "left": "left", "interview failed": "interview_failed"}
# Health checks a "Mute 24 h" button may mute (events like joined happen once, so there is nothing to mute).
MUTABLE_KINDS = {key for key, _, _, event in CHECKS if not event}
# Alerts that don't get a "Used by" line: nothing in HA uses a device that has only just joined.
NO_USAGE_KINDS = {"joined", "interview failed", "test", "digest"}


# Settings the web UI may change, with validators returning the clean value (or raising ValueError).
def _bool(value):
    if isinstance(value, bool):
        return value
    raise ValueError("must be true or false")


def _int(low, high):
    def check(value):
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not low <= int(value) <= high:
            raise ValueError(f"must be a number from {low} to {high}")
        return int(value)

    return check


def _service(value):
    """A notify service, as notify.<name> (a bare name gets notify. added). Nothing else may be called."""
    value = str(value or "").strip()
    if value and "." not in value:
        value = f"notify.{value}"
    if value and not re.fullmatch(r"notify\.[a-z0-9_]+", value):
        raise ValueError("must be a notify service, like notify.mobile_app_phone")
    return value


def _wifi(value):
    parts = [p.strip() for p in str(value or "").replace(";", ",").split(",") if p.strip()]
    if len(parts) > 6 or any(not p.isdigit() or not 1 <= int(p) <= 14 for p in parts):
        raise ValueError("enter 2.4 GHz Wi-Fi channels from 1 to 14, separated by commas")
    return ", ".join(str(int(p)) for p in dict.fromkeys(parts))


def _ota_window(value):
    value = str(value or "").replace(" ", "")
    if value and parse_window(value) is None:
        raise ValueError("enter a time range like 02:00-05:00, or leave it empty")
    return value


def _clock(value):
    value = str(value or "").strip()
    if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", value):
        raise ValueError("enter a time like 23:00")
    return value


def _kinds(value):
    if not isinstance(value, list) or any(item not in CHECK_KEYS for item in value):
        raise ValueError("unknown check")
    return sorted(set(value))


SETTINGS = {
    "alerts_enabled": _bool,
    "persistent_notifications": _bool,
    "fire_events": _bool,
    "ha_repairs": _bool,
    "notify_service": _service,
    "offline_alert_minutes": _int(0, 10080),
    "critical_offline_minutes": _int(0, 1440),
    "alert_repeat_hours": _int(0, 168),
    "frozen_alert_hours": _int(0, 720),
    "stuck_measurement_enabled": _bool,
    "stuck_measurement_days": _int(1, 60),
    "battery_alert_percent": _int(0, 100),
    "networkmap_hour": _int(-1, 23),
    "networkmap_timeout_minutes": _int(5, 240),
    "scan_after_change": _bool,
    "ha_entities": _bool,
    "weekly_summary": _bool,
    "summary_day": _int(0, 6),
    "summary_hour": _int(0, 23),
    "daily_summary": _bool,
    "wifi_channels": _wifi,
    "chatty_per_hour": _int(60, 36000),
    "weak_signal_lqi": _int(1, 255),
    "coordinator_hot_celsius": _int(coordinator_temp.LIMIT_MIN, coordinator_temp.LIMIT_MAX),
    "disabled_checks": _kinds,
    "notify_checks": _kinds,
    "ota_window": _ota_window,
    "ota_min_battery": _int(0, 100),
    "battery_auto_detect": _bool,
    "battery_confirm_detected": _bool,
    "quiet_hours": _bool,
    "learn_rhythm": _bool,
    "expected_outages": _bool,
    "storage_auto_resume": _bool,
    "quiet_start": _clock,
    "quiet_end": _clock,
    "escalate_enabled": _bool,
    "escalate_hours": _int(1, 168),
    "escalate_service": _service,
    "escalate_critical_only": _bool,
    "naming_pattern": clean_pattern,
    "battery_shop_url": clean_shop_url,
    "retained_autoclear": _bool,
    "broker_stats": _bool,
    "impossible_temp_min": _int(-100, 100),
    "impossible_temp_max": _int(-100, 100),
    "humidity_stuck_hours": _int(1, 168),
    "energy_price": energy_use.clean_price,
    "community_ratings_fetch": _bool,
    # Read on every Wi-Fi poll: a change counts from the next one, no restart.
    "wifi_integrations": wifi.clean_domains,
    "zwave_dropped_percent": _int(1, 100),
    # The Devices tab's saved views (saved_views.py): they follow the user to every browser.
    "saved_views": saved_views.clean_views,
    # Places alerts are posted to without Home Assistant (outbound.py). Their secrets never go back to the page.
    **outbound.VALIDATORS,
}


def load_options() -> dict:
    options = dict(DEFAULT_OPTIONS)
    try:
        with open(OPTIONS_PATH, encoding="utf-8") as handle:
            options.update(json.load(handle) or {})
    except (OSError, ValueError):
        pass
    panels = {}
    for entry in options.get("z2m_panels") or []:
        if "=" in str(entry):
            topic, slug = str(entry).split("=", 1)
            panels[topic.strip("/")] = f"/app/{slug.strip()}"
            panels.setdefault(topic.strip().strip("/"), f"/app/{slug.strip()}")
    options["_panels"] = panels
    try:
        options["notify_service"] = _service(options.get("notify_service"))
    except ValueError:
        _LOGGER.warning("Ignoring notify_service %r: only notify services are allowed", options.get("notify_service"))
        options["notify_service"] = ""
    try:
        options["naming_pattern"] = clean_pattern(options.get("naming_pattern"))
    except ValueError as err:
        _LOGGER.warning("Ignoring naming_pattern %r: %s", options.get("naming_pattern"), err)
        options["naming_pattern"] = ""
    try:
        options["battery_shop_url"] = clean_shop_url(options.get("battery_shop_url"))
    except ValueError as err:
        _LOGGER.warning("Ignoring battery_shop_url %r: %s", options.get("battery_shop_url"), err)
        options["battery_shop_url"] = ""
    try:
        options["energy_price"] = energy_use.clean_price(options.get("energy_price", 0))
    except ValueError as err:
        _LOGGER.warning("Ignoring energy_price %r: %s", options.get("energy_price"), err)
        options["energy_price"] = 0
    outbound.clean_loaded(options)
    options["saved_views"] = saved_views.load_views(options.get("saved_views"))
    if not options.get("alert_on_join", True) and "joined" in options["notify_checks"]:
        options["notify_checks"] = [k for k in options["notify_checks"] if k != "joined"]
    return options


def app_panel() -> str | None:
    """This app's sidebar page, /app/<slug>. Supervisor names the container after the slug
    (7066b6f6_z2m_tracker runs as 7066b6f6-z2m-tracker); None when that doesn't look like one."""
    slug = socket.gethostname().replace("-", "_").lower()
    return f"/app/{slug}" if re.fullmatch(r"[a-z0-9]+_z2m_tracker", slug) else None


def decide_setup_guide(lost: bool = False) -> None:
    """Once per install: a new one gets the setup guide, one already in use never does."""
    with tracker.lock:
        # A history file that could not be read is an install in use, however empty it looks now.
        fresh = not lost and not setup_guide.already_set_up(
            tracker.data["devices"].values(), tracker.data["events"], options, DEFAULT_OPTIONS, time.time()
        )
        done = setup_guide.decide(tracker.data.get("setup_done"), fresh)
        if done is None:
            return
        tracker.data["setup_done"] = done
        tracker._changed(structural=True)
    _LOGGER.info("Setup guide: %s", "already set up, not shown" if done else "new install, shown on first open")


def decide_ui_mode(lost: bool = False) -> None:
    """Once per install: a new one starts in Simple mode, one already in use stays in Advanced."""
    with tracker.lock:
        # The setup guide's test for a new install: the two always agree.
        fresh = not lost and not setup_guide.already_set_up(
            tracker.data["devices"].values(), tracker.data["events"], options, DEFAULT_OPTIONS, time.time()
        )
        mode = ui_mode.decide(tracker.data.get("ui_mode"), fresh)
        if mode is None:
            return
        tracker.data["ui_mode"] = mode
        tracker._changed(structural=True)
    _LOGGER.info("Mode: %s (%s)", mode, "new install" if fresh else "install already in use")


def offer_new_notify_kinds() -> None:
    with tracker.lock:
        checks, offered, added = offer_new_kinds(
            list(options.get("notify_checks") or []), list(tracker.data.get("notify_offered") or [])
        )
        if offered == sorted(tracker.data.get("notify_offered") or []):
            return
        tracker.data["notify_offered"] = offered
        tracker.dirty = True
    # The settings file decides the alert list: new checks are not added to it here.
    if not added or "notify_checks" in managed_keys:
        return
    options["notify_checks"] = checks
    _LOGGER.info("Alerts now notify for new check(s): %s", ", ".join(added))
    persisted = save_options()
    if not persisted:
        _LOGGER.warning("Couldn't save the updated alert list to the app configuration")


def save_options() -> bool:
    """Keep the options for the next start: in Supervisor's app configuration, or in plain Docker
    in /data/options.json, the file the app reads them from."""
    current = {k: v for k, v in options.items() if not k.startswith("_")}
    # Settings from the settings file stay in the file: what was saved before it is saved again.
    current = settings_file.unmanaged(current, managed_before, managed_keys)
    if STANDALONE:
        return standalone.save_options(OPTIONS_PATH, current)
    return home_assistant.save_app_options(current)


def local_timezone():
    try:
        return ZoneInfo(os.environ.get("TZ") or "UTC")
    except Exception:  # noqa: BLE001 - unknown zone name falls back to UTC
        return ZoneInfo("UTC")


def load_api_token() -> str:
    """The token HA Core sends with each request; made once and kept in /data (readable by this app only)."""
    try:
        with open(TOKEN_PATH, encoding="utf-8") as handle:
            token = handle.read().strip()
        if len(token) >= 32:
            return token
    except OSError:
        pass
    token = secrets.token_urlsafe(32)
    try:
        fd = os.open(TOKEN_PATH, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(token)
    except OSError as err:
        _LOGGER.warning("Couldn't save the API token (%s); the integration reconnects after a restart", err)
    return token


def load_oui() -> dict[str, str]:
    try:
        with open(APP_DIR / "oui.json", encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError):
        return {}


options = load_options()
SETTINGS_FILE_PATH, SETTINGS_FILE_SHOWN = settings_file.managed_path(STANDALONE, DATA_DIR, CONFIG_DIR, os.environ)
# What the settings the file decides held before it was laid over them: save_options() keeps saving these.
managed_before: dict = {}
managed_keys: frozenset = frozenset()


def load_managed_settings() -> dict:
    """Lay the settings file over the saved settings, once, at start. Returns what the page shows.

    Uses the import's file format and /api/settings's validators. A bad file or value is logged
    with its reason and left out; nothing here can stop the app. The log names settings, never values.
    """
    global managed_before, managed_keys  # noqa: PLW0603 - set once at start
    try:
        payload, error = settings_file.read_managed(SETTINGS_FILE_PATH)
        if payload is None and error is None:
            return settings_file.managed_status(SETTINGS_FILE_SHOWN, False)
        if error:
            _LOGGER.warning("Settings file %s ignored: %s", SETTINGS_FILE_SHOWN, error)
            return settings_file.managed_status(SETTINGS_FILE_SHOWN, True, read_error=error)
        result = settings_file.managed(payload, SETTINGS, options)
        if result["error"]:
            _LOGGER.warning("Settings file %s ignored: %s", SETTINGS_FILE_SHOWN, result["error"])
            return settings_file.managed_status(SETTINGS_FILE_SHOWN, True, result)
        for entry in result["rejected"][: settings_file.MAX_REJECTED]:
            _LOGGER.warning("Settings file: ignoring %r: %s", entry["key"], entry["reason"])
        merged, managed_before = settings_file.overlay(options, result["values"])
        managed_keys = settings_file.shadowed_keys(result["values"])
        options.update(merged)
        _LOGGER.info(
            "Settings file %s: %d settings set from it (%s), %d ignored",
            SETTINGS_FILE_SHOWN,
            len(result["values"]),
            ", ".join(sorted(result["values"])) or "none",
            len(result["rejected"]),
        )
        return settings_file.managed_status(SETTINGS_FILE_SHOWN, True, result)
    except Exception:  # noqa: BLE001 - the settings file is optional and must never stop the app
        _LOGGER.exception("Settings file %s ignored", SETTINGS_FILE_SHOWN)
        return settings_file.managed_status(SETTINGS_FILE_SHOWN, True, read_error="The file couldn't be loaded")


managed_settings = load_managed_settings()
# The places alerts are posted to without Home Assistant, sent on their own thread.
places = outbound.Outbound(options, f"{DATA_DIR}/outbound.json")
API_TOKEN = load_api_token()
SOURCES = sources(options)
# Zigbee2MQTT networks (one per base topic) and the ZHA network can be read side by side.
# `stack` is "z2m" whenever any Zigbee2MQTT network is read: what needs MQTT runs only then.
stack = "z2m" if "z2m" in SOURCES else "zha"
base_topics = (
    (base_topic_list(options.get("base_topics")) if "z2m" in SOURCES else [])
    + ([ZHA_INSTANCE] if "zha" in SOURCES else [])
    + ([MATTER_INSTANCE] if "matter" in SOURCES else [])
    + ([wifi.WIFI_INSTANCE] if "wifi" in SOURCES else [])
    + ([zwave.ZWAVE_INSTANCE] if "zwave" in SOURCES else [])
    + ([bluetooth.BLUETOOTH_INSTANCE] if "bluetooth" in SOURCES else [])
)
# The Zigbee2MQTT base topics only: what is read and sent over MQTT. The ZHA network is not a topic.
mqtt_topics = [t for t in base_topics if not source_registry.via_ha(t)]
if not SOURCES:
    _LOGGER.warning(
        "zigbee2mqtt, zha, matter, wifi, zwave and bluetooth are all switched off: there is nothing to read"
    )
for _topic in base_topics:
    if _topic != _topic.strip():
        _LOGGER.warning("Base topic %r starts or ends with a space; it is used exactly as written", _topic)
metrics = Metrics(METRICS_PATH)
size_log = disk_usage.SizeLog(STORAGE_SIZES_PATH)
tracker = Tracker(DATA_PATH, base_topics, CONFIG_DIR, local_timezone(), metrics, options, load_oui())
HA_URL = ""
if STANDALONE:
    _endpoints = standalone.ha_endpoints(os.environ.get("HA_URL"))
    if _endpoints and os.environ.get("HA_TOKEN"):
        HA_URL = (os.environ.get("HA_URL") or "").strip().rstrip("/")
        home_assistant = HomeAssistant(CONFIG_DIR, *_endpoints, token=os.environ.get("HA_TOKEN") or "")
    else:
        if os.environ.get("HA_URL") and not _endpoints:
            # The address itself stays out of the log: a rejected one may hold "user:password@".
            _LOGGER.warning("Ignoring HA_URL: use an http:// or https:// address without a user name or password")
        _LOGGER.warning("No Home Assistant access: set HA_URL and HA_TOKEN (a long-lived access token)")
        home_assistant = HomeAssistant(CONFIG_DIR, token="")
else:
    home_assistant = HomeAssistant(CONFIG_DIR)
home_assistant.stack = stack
retained_store = RetainedStore()
tracker.retained = retained_store
broker_stats = BrokerStats()
tracker.broker_stats = broker_stats
tracker.battery_lib = BatteryLibrary(APP_DIR / "battery_library.json")
community = CommunityRatings(APP_DIR / "community_ratings.json", Path(COMMUNITY_PATH), Path(COMMUNITY_ID_PATH))
tracker.community = community
discovery = Discovery(tracker, VERSION, bool(options.get("ha_entities", True)))
stop_event = threading.Event()
ha_changed_at = 0.0


def ha_registry_changed() -> None:
    global ha_changed_at
    ha_changed_at = time.time()


scan_lock = threading.Lock()
ping_lock = threading.Lock()
ota_manager = OtaManager(tracker, options, home_assistant.logbook)
usage_refresher = UsageRefresher(tracker, home_assistant)


# ---------------------------------------------------------------------- MQTT


if STANDALONE and not os.environ.get("MQTT_HOST") and options.get("mqtt_host"):
    # Plain Docker has no run.sh: the broker from the options file, the way run.sh would pass it on.
    os.environ["MQTT_HOST"] = str(options["mqtt_host"])
    os.environ["MQTT_PORT"] = str(options.get("mqtt_port") or 1883)
    os.environ["MQTT_USER"] = str(options.get("mqtt_user") or "")
    os.environ["MQTT_PASS"] = str(options.get("mqtt_password") or "")
    os.environ["MQTT_SSL"] = "true" if options.get("mqtt_ssl") else "false"
    os.environ["MQTT_SSL_VERIFY"] = "false" if options.get("mqtt_ssl_verify") is False else "true"
    os.environ["MQTT_MANUAL"] = "true"
MQTT_HOST = os.environ.get("MQTT_HOST") or ("localhost" if STANDALONE else "core-mosquitto")
MQTT_PORT = int(os.environ.get("MQTT_PORT") or 1883)
# Set by run.sh when the broker comes from this app's options rather than the Mosquitto app.
# In plain Docker every broker is one the user named, in the options file or in MQTT_HOST.
MQTT_MANUAL = os.environ.get("MQTT_MANUAL") == "true" or (STANDALONE and bool(os.environ.get("MQTT_HOST")))
mqtt_status = MqttStatus(MQTT_HOST, MQTT_PORT, configured=bool(os.environ.get("MQTT_HOST")))
discovery.connected = lambda: mqtt_status.connected
# Open pages and the integration all ask again within seconds of a change: they share one build.
tracker.snapshot_seconds = 5
# A device's summary and headline strip are worked out again when it reports, else once a minute at most.
tracker.figure_seconds = 60
# A run of settings (muting every check of a device is thirty requests) costs one health check, not thirty.
tracker.defer_health = True


def on_connect(client, userdata, flags, reason_code, properties):
    if reason_code.is_failure:
        line = mqtt_status.failed(explain_refusal(str(reason_code), manual=MQTT_MANUAL), refused=True)
        if line:
            _LOGGER.error("MQTT: %s", line)
        return
    if mqtt_status.up():
        alerts.queue.put(lambda: home_assistant.dismiss_notification(NOTIFICATION_ID))
    # Devices may have reported while we were away: Stopped reporting counts from now.
    tracker.mqtt_connected()
    _LOGGER.info("Connected to MQTT, subscribing to %s", ", ".join(f"{topic}/#" for topic in mqtt_topics))
    client.subscribe(
        [(f"{topic}/#", 0) for topic in mqtt_topics]
        + [(f"{DISCOVERY_BASE}/+/reconfigure", 0), (f"{DISCOVERY_BASE}/+/battery_replaced", 0)]
    )
    if options.get("broker_stats", True):
        client.subscribe(SYS_FILTER, 0)
        broker_stats.subscribed()
    client.publish(AVAILABILITY, "online", qos=1, retain=True)
    threading.Thread(target=discovery.sync, kwargs={"force": True}, name="discovery", daemon=True).start()
    retained_scan_soon(RETAINED_FIRST_DELAY)


def on_disconnect(client, userdata, flags, reason_code, properties):
    if stop_event.is_set():
        return
    if not mqtt_status.connected:
        # Dropped before the broker accepted us: a failed attempt, not a lost connection.
        # After a refusal, on_connect has already said why.
        if not mqtt_status.refused:
            on_connect_fail(client, userdata)
        return
    mqtt_status.lost()
    # Whatever the devices send while we're away is not heard: no rhythm gap spans it.
    tracker.mqtt_lost()
    _LOGGER.warning("MQTT disconnected (%s), reconnecting", reason_code)


def on_connect_fail(client, userdata):
    """paho retries on its own but doesn't say why; probe the broker to find out."""
    if stop_event.is_set():
        return
    line = mqtt_status.failed(explain_error(probe(MQTT_HOST, MQTT_PORT), MQTT_HOST, MQTT_PORT, manual=MQTT_MANUAL))
    if line:
        _LOGGER.error("MQTT: %s Retrying.", line)


def check_mqtt() -> None:
    """Tell Home Assistant when the broker has been unreachable for a while."""
    message = mqtt_status.notification_due()
    if message and options.get("persistent_notifications"):
        alerts.queue.put(lambda: home_assistant.persistent_notification(NOTIFICATION_TITLE, message, NOTIFICATION_ID))


# Commands from Home Assistant's buttons, run one at a time off the MQTT thread.
commands: queue.Queue = queue.Queue(maxsize=50)
command_seen: dict[tuple[str, str], float] = {}


def queue_command(kind: str, ieee: str) -> None:
    """Accept a reconfigure / battery-replaced command for a known device, at most once a minute each.

    Anything on the broker can publish these topics, so a flood must not start a thread per message.
    """
    with tracker.lock:
        known = IEEE_RE.match(ieee) and ieee in tracker.data["devices"]
    if not known:
        return
    now = time.monotonic()
    if now - command_seen.get((kind, ieee), -COMMAND_COOLDOWN) < COMMAND_COOLDOWN:
        _LOGGER.info("Ignoring repeated %s for %s (less than a minute since the last one)", kind, ieee)
        return
    command_seen[(kind, ieee)] = now
    try:
        commands.put_nowait((kind, ieee))
    except queue.Full:
        _LOGGER.warning("Too many commands from Home Assistant waiting; dropped %s for %s", kind, ieee)


def command_worker() -> None:
    while True:
        kind, ieee = commands.get()
        try:
            if kind == "battery_replaced":
                today = datetime.now(tracker.local_tz).date().isoformat()
                with tracker.lock:
                    record = tracker.data["devices"].get(ieee) or {}
                    replacements = (record.get("battery_info") or {}).get("replacements") or []
                    done = any(r.get("date") == today and r.get("source") == "Home Assistant" for r in replacements)
                if done:
                    _LOGGER.info("Battery replacement for %s is already recorded today", ieee)
                    continue
                _LOGGER.info("Battery replacement recorded from Home Assistant for %s", ieee)
                record_battery_replaced(ieee, today, "Home Assistant", "")
            elif kind == "reconfigure":
                _LOGGER.info("Reconfigure requested from Home Assistant for %s", ieee)
                tracker.reconfigure(ieee)
        except Exception:  # noqa: BLE001 - one failed command must not stop the next
            _LOGGER.exception("%s for %s failed", kind, ieee)


def on_message(client, userdata, message):
    # Never let an exception out: paho would stop its network thread, and with it all tracking.
    try:
        topic = message.topic
        if topic.startswith("$SYS/"):
            broker_stats.handle(topic, message.payload)
            return
        if topic.startswith(f"{DISCOVERY_BASE}/"):
            parts = topic.split("/")
            if len(parts) == 3 and parts[2] in ("battery_replaced", "reconfigure"):
                queue_command(parts[2], parts[1])
            return
        for base_topic in mqtt_topics:
            if topic.startswith(f"{base_topic}/"):
                tracker.handle_message(base_topic, topic, message.payload, bool(message.retain))
                return
    except Exception:  # noqa: BLE001 - malformed input from the broker
        _LOGGER.exception("Handling an MQTT message failed")


def _internal_broker(host: str) -> bool:
    """A broker on Supervisor's internal network (an app such as core-mosquitto), not reachable from outside."""
    return "." not in host or host.endswith(".local.hass.io") or host.startswith("172.30.")


def new_client(client_id: str) -> mqtt.Client:
    """An MQTT client with the broker login and TLS settings, not yet connected."""
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=client_id)
    # What can wait for a broker that is away: beyond this, publishing fails instead of filling memory.
    client.max_queued_messages_set(2000)
    user = os.environ.get("MQTT_USER")
    if user:
        client.username_pw_set(user, os.environ.get("MQTT_PASS") or None)
    if (os.environ.get("MQTT_SSL") or "").lower() == "true":
        if MQTT_MANUAL:
            # A broker from this app's options: checked against the system CAs unless mqtt_ssl_verify is off.
            verify = (os.environ.get("MQTT_SSL_VERIFY") or "true").lower() != "false"
        else:
            # The broker app on Supervisor's internal network: its certificate is for its public name,
            # not this hostname, so it can't be verified. Any other broker Supervisor offers is checked.
            verify = not _internal_broker(MQTT_HOST)
        if verify:
            client.tls_set(cert_reqs=ssl.CERT_REQUIRED)
        else:
            client.tls_set(cert_reqs=ssl.CERT_NONE)
            client.tls_insecure_set(True)
    client.suppress_exceptions = True
    return client


# The tracker's MQTT client, once started.
mqtt_client: mqtt.Client | None = None


def start_mqtt() -> mqtt.Client:
    global publish_retained, mqtt_client
    client = new_client(f"z2m-tracker-{tracker.boot_id}")
    client.on_connect = on_connect
    client.on_disconnect = on_disconnect
    client.on_connect_fail = on_connect_fail
    client.on_message = on_message
    client.reconnect_delay_set(min_delay=1, max_delay=60)
    client.will_set(AVAILABILITY, "offline", qos=1, retain=True)
    discovery.publish = lambda topic, payload, retain: client.publish(topic, payload, qos=1, retain=retain)
    if not mqtt_status.configured:
        _LOGGER.error("MQTT: %s", mqtt_status.failed(""))
    client.connect_async(MQTT_HOST, MQTT_PORT, keepalive=60)
    client.loop_start()
    tracker.publish = lambda topic, payload: client.publish(topic, json.dumps(payload), qos=0)

    def clear_topic(topic: str) -> bool:
        return client.publish(topic, b"", qos=1, retain=True).rc == mqtt.MQTT_ERR_SUCCESS

    publish_retained = clear_topic
    mqtt_client = client
    return client


def remove_mqtt_entities() -> None:
    """ZHA mode: remove, once, what the app left on the broker while it read Zigbee2MQTT.

    The sensors it made through MQTT discovery would otherwise stay in Home Assistant as unavailable
    for good. This is the only time the app talks to the broker with ZHA; afterwards there is
    nothing left to remove and it never connects again. No broker (any more): nothing to do.
    """
    topics = discovery.cleanup_topics()
    if not topics:
        return
    if not mqtt_status.configured:
        _LOGGER.info("Old MQTT sensors can't be removed: Home Assistant offers no MQTT broker")
        return
    client = new_client(f"z2m-tracker-cleanup-{tracker.boot_id}")
    try:
        client.connect(MQTT_HOST, MQTT_PORT, keepalive=30)
        client.loop_start()
        sent = [client.publish(topic, b"", qos=1, retain=True) for topic in [*topics, AVAILABILITY]]
        for info in sent:
            info.wait_for_publish(10)
        if not all(info.is_published() for info in sent):
            raise RuntimeError("the broker didn't confirm every message")
        with tracker.lock:
            tracker.data["discovery_topics"] = []
            tracker.dirty = True
        _LOGGER.info("Removed the app's old MQTT sensors from Home Assistant (%d topics)", len(topics))
    except Exception as err:  # noqa: BLE001 - optional clean-up, tried again at the next start
        _LOGGER.warning("Couldn't remove the app's old MQTT sensors (%s); trying again at the next start", err)
    finally:
        client.loop_stop()
        client.disconnect()


# ------------------------------------------------------- retained messages

# First scan after connecting: long enough for every network's device list to arrive.
RETAINED_FIRST_DELAY = 30
# After a rename or removal: a short wait, so a burst of renames costs one scan.
RETAINED_CHANGE_DELAY = 20
RETAINED_RESCAN = 6 * 3600
# A scan ends once no retained message has arrived for this long, or after RETAINED_MAX_WAIT.
RETAINED_SETTLE = 2.0
RETAINED_MAX_WAIT = 30.0
retained_lock = threading.Lock()
retained_next = 0.0
# Publishes an empty retained message (deletes the topic on the broker). Set by start_mqtt.
publish_retained = None


def retained_scan_soon(delay: float = 0) -> None:
    global retained_next
    due = time.time() + delay
    if not retained_next or due < retained_next:
        retained_next = due


def scan_retained() -> bool:
    """Start a scan of the broker's retained messages on its own thread. False if one is running."""
    if not retained_lock.acquire(blocking=False):
        return False
    retained_store.running = True

    def job() -> None:
        try:
            _scan_retained()
        except Exception:  # noqa: BLE001 - scans are best effort
            _LOGGER.exception("Scanning retained messages failed")
            retained_store.failed("The scan failed, see the app log")
        finally:
            retained_store.running = False
            with tracker.lock:
                tracker.revision += 1
            retained_lock.release()

    threading.Thread(target=job, name="retained-scan", daemon=True).start()
    return True


def _scan_retained() -> None:
    """Connect a second, short-lived client and collect what the broker sends as retained.

    The broker replays every retained message on a fresh subscription. Doing it on a separate
    connection leaves the tracker's own subscription alone, so old states aren't read again as
    new messages. Live traffic arrives without the retain flag and is ignored."""
    found: dict[str, dict] = {}
    seen = {"last": 0.0, "subscribed": False, "full": False, "error": None}
    client = new_client(f"z2m-tracker-scan-{tracker.boot_id}")
    filters = [(f"{topic}/#", 0) for topic in mqtt_topics] + [
        (f"{DISCOVERY_PREFIX}/+/+/config", 0),
        (f"{DISCOVERY_PREFIX}/+/+/+/config", 0),
    ]

    def connected(c, userdata, flags, reason_code, properties):
        if reason_code.is_failure:
            seen["error"] = explain_refusal(str(reason_code), manual=MQTT_MANUAL)
            return
        c.subscribe(filters)

    def subscribed(c, userdata, mid, reason_codes, properties):
        seen["subscribed"] = True
        seen["last"] = time.monotonic()

    def message(c, userdata, msg):
        if not msg.retain:
            return
        seen["last"] = time.monotonic()
        if not seen["full"] and not collect_retained(found, msg.topic, msg.payload, mqtt_topics, DISCOVERY_PREFIX):
            seen["full"] = True

    client.on_connect = connected
    client.on_subscribe = subscribed
    client.on_message = message
    client.connect_async(MQTT_HOST, MQTT_PORT, keepalive=30)
    client.loop_start()
    start = time.monotonic()
    try:
        while time.monotonic() - start < RETAINED_MAX_WAIT and not stop_event.is_set():
            if seen["error"] or (seen["subscribed"] and time.monotonic() - seen["last"] >= RETAINED_SETTLE):
                break
            time.sleep(0.25)
    finally:
        client.disconnect()
        client.loop_stop()
    if not seen["subscribed"]:
        retained_store.failed(seen["error"] or "Couldn't reach the MQTT broker")
        _LOGGER.warning("Retained message scan: %s", seen["error"] or "couldn't reach the broker")
        return
    retained_store.replace(dict(found), seen["full"])
    stale = tracker.stale_retained() or []
    _LOGGER.info("Retained message scan: %d topics, %d stale", len(found), len(stale))
    if options.get("retained_autoclear"):
        old = [e["topic"] for e in stale if e["reason"] == OLD_NAME]
        if old:
            result = clear_retained(old)
            _LOGGER.info("Cleared %d retained topics under old device names", len(result["cleared"]))


def clear_retained(topics: list[str]) -> dict:
    """Delete stale retained topics from the broker by publishing an empty retained message.

    Only topics the last scan lists as stale right now are touched; anything else (a current
    device, a bridge topic, a topic the app never saw) is refused."""
    stale = tracker.stale_retained()
    if stale is None:
        return {"ok": False, "error": "The broker hasn't been scanned yet. Try again in a minute.", "cleared": []}
    allowed = {entry["topic"] for entry in stale}
    cleared, refused = [], []
    for topic in dict.fromkeys(str(t) for t in topics):
        if topic in allowed and publish_retained is not None and publish_retained(topic):
            cleared.append(topic)
        else:
            refused.append(topic)
    retained_store.forget(cleared)
    if cleared:
        _LOGGER.info("Cleared %d stale retained topic(s)", len(cleared))
        tracker.evaluate_health()
    with tracker.lock:
        tracker.revision += 1
    return {"ok": bool(cleared) or not refused, "cleared": cleared, "refused": refused}


def clear_retained_commands(ieee: str) -> dict:
    """Delete a device's retained /set topics from the broker with an empty retained message.
    Only topics the broker replayed as retained commands for this device are touched."""
    topics = tracker.retained_commands_of(ieee)
    if not topics:
        return {"ok": False, "error": "No retained command for this device", "cleared": []}
    cleared = [topic for topic in topics if publish_retained is not None and publish_retained(topic)]
    tracker.forget_retained_commands(cleared)
    if cleared:
        _LOGGER.info("Cleared retained command(s): %s", ", ".join(cleared))
        tracker.evaluate_health()
    ok = len(cleared) == len(topics)
    return {"ok": ok, "topics": topics, "cleared": cleared, "error": None if ok else "MQTT is not connected"}


# ------------------------------------------------------------------ threads


def networkmap_timeout() -> int:
    """Seconds to wait for Zigbee2MQTT's routing scan answer. Large meshes can take over 20 minutes."""
    try:
        minutes = int(options.get("networkmap_timeout_minutes", 60))
    except (TypeError, ValueError):
        minutes = 60
    return min(max(minutes, 5), 240) * 60


def run_networkmap(instance: str | None = None, causes: list[tuple[str, dict]] | None = None) -> bool:
    """Start a routing scan on its own thread. False if one is running. `causes` lists the networks
    to scan after a change, one after the other, each with the change that set it off."""
    if not scan_lock.acquire(blocking=False):
        return False

    def job() -> None:
        try:
            for topic, cause in causes or []:
                _LOGGER.info("Routing scan started (%s, after %s %s)", topic, cause.get("name"), cause.get("kind"))
                result = tracker.scan_networkmap(topic, timeout=networkmap_timeout(), cause=cause)
                _LOGGER.info("Routing scan finished: %s", result)
            if causes:
                return
            _LOGGER.info("Routing scan started (%s)", instance or "all networks")
            result = tracker.scan_networkmap(instance, timeout=networkmap_timeout())
            _LOGGER.info("Routing scan finished: %s", result)
        except Exception:  # noqa: BLE001 - scans are best effort
            _LOGGER.exception("Routing scan failed")
        finally:
            scan_lock.release()

    threading.Thread(target=job, name="networkmap", daemon=True).start()
    return True


def run_change_scans(now: float) -> None:
    """Scan after a change: one routing scan 30 minutes after the mesh last changed (scan_after_change.py)."""
    if stack != "z2m" or not mqtt_status.connected:
        return
    due = tracker.change_scans_due(
        now,
        enabled=bool(options.get("scan_after_change", True)),
        scans_off=int(options.get("networkmap_hour", -1)) < 0,
        running=scan_lock.locked(),
    )
    if due:
        run_networkmap(causes=due)


def run_router_pings() -> bool:
    if not ping_lock.acquire(blocking=False):
        return False

    def job() -> None:
        try:
            # Don't overlap a routing scan that's still running: wait as long as the scan may take.
            if scan_lock.acquire(timeout=networkmap_timeout() + 60):
                scan_lock.release()
            _LOGGER.info("Nightly router ping started")
            result = tracker.ping_routers(stop_event.wait)
            metrics.save()
            _LOGGER.info("Nightly router ping finished: %s", result)
        except Exception:  # noqa: BLE001 - pings are best effort
            _LOGGER.exception("Nightly router ping failed")
        finally:
            ping_lock.release()

    threading.Thread(target=job, name="router-ping", daemon=True).start()
    return True


# ------------------------------------------------------------------ demo mode
# The invented home the sidebar shows while demo mode is on (demo.py), or None. Memory only: after a
# restart the page shows the real devices again. The real tracker never reads or writes it.
_demo: list[demo.DemoSource | None] = [None]
_demo_lock = threading.Lock()


def demo_state() -> dict:
    source = _demo[0]
    return {"on": source is not None, "devices": source.device_count if source is not None else 0}


def demo_set(on: bool) -> tuple[int, dict]:
    """Turn demo mode on (build the invented home, which takes a few seconds) or off (drop it)."""
    with _demo_lock:
        source = _demo[0]
        if on and source is None:
            try:
                _demo[0] = demo.start(tracker.local_tz)
            except Exception:  # noqa: BLE001 - the page gets a plain message, the log the reason
                _LOGGER.exception("Building the demo home failed")
                return 500, {"ok": False, "error": "The demo home could not be built. The log says why."}
            _LOGGER.info("Demo mode on: the page shows an invented home, the real devices are tracked as before")
        elif not on and source is not None:
            _demo[0] = None
            source.close()
            _LOGGER.info("Demo mode off")
    return 200, {"ok": True, **demo_state()}


def settings_payload(view: demo.DemoSource | None = None) -> dict:
    """What /api/settings answers. `view` is the demo home when the page is showing it."""
    tracker = view.tracker if view is not None else globals()["tracker"]
    base_topics = view.base_topics if view is not None else globals()["base_topics"]
    with tracker.lock:
        now_ts = time.time()
        muted = [
            {"ieee": r["ieee"], "name": r.get("friendly_name") or r["ieee"], "kind": kind, "until": until}
            for r in tracker.data["devices"].values()
            for kind, until in mutes_of(r).items()
            if until is None or datetime.fromisoformat(until).timestamp() > now_ts
        ]
        # Ghost routers are in no device list, so they are hidden by the problem's key.
        muted += tracker.hidden_ghost_routers()
        networkmap = dict(tracker.data.get("networkmap") or {})
    return {
        "settings": {key: options.get(key) for key in SETTINGS if key not in outbound.SECRETS},
        # What each setting is when nothing has changed it: the page marks the ones that differ.
        "defaults": settings_defaults.shown(DEFAULT_OPTIONS, SETTINGS),
        "outbound": places.status(),
        # The settings file read at start: which settings it locks and what it ignored. No values.
        "settings_file": managed_settings,
        # With ZHA, the checks that need Zigbee2MQTT are left out: they can never fire.
        "checks": [
            {"key": k, "label": label, "description": d, "event": e}
            for k, label, d, e in source_registry.usable_checks(CHECKS, SOURCES)
        ],
        "networks": [{"topic": t, "label": t, "panel": options["_panels"].get(t)} for t in base_topics],
        "muted": sorted(muted, key=lambda m: m["name"].lower()),
        "entities": len(discovery._configs),
        "networkmap": networkmap,
        "version": VERSION,
        "home_assistant": home_assistant.available,
        "stack": stack,
        "sources": sorted(SOURCES),
        "demo": demo_state(),
    }


def apply_settings(changes: dict) -> dict:
    clean = {}
    errors = {}
    for key, value in (changes or {}).items():
        validator = SETTINGS.get(key)
        if validator is None:
            errors[key] = "not a setting"
            continue
        try:
            clean[key] = validator(value)
        except ValueError as err:
            errors[key] = str(err)
    low = clean.get("impossible_temp_min", options.get("impossible_temp_min"))
    high = clean.get("impossible_temp_max", options.get("impossible_temp_max"))
    if {"impossible_temp_min", "impossible_temp_max"} & set(clean) and not low < high:
        key = "impossible_temp_min" if "impossible_temp_min" in clean else "impossible_temp_max"
        errors[key] = "the lowest temperature must be below the highest"
    if errors:
        return {"ok": False, "errors": errors}
    options.update(clean)
    options["alert_on_join"] = "joined" in (options.get("notify_checks") or [])
    if "ha_entities" in clean:
        discovery.enabled = clean["ha_entities"]
    if "broker_stats" in clean and mqtt_client is not None and mqtt_client.is_connected():
        if clean["broker_stats"]:
            mqtt_client.subscribe(SYS_FILTER, 0)
            broker_stats.subscribed()
        else:
            mqtt_client.unsubscribe(SYS_FILTER)
            broker_stats.reset()
    if {
        "disabled_checks",
        "offline_alert_minutes",
        "critical_offline_minutes",
        "frozen_alert_hours",
        "stuck_measurement_enabled",
        "stuck_measurement_days",
        "battery_alert_percent",
        "chatty_per_hour",
        "weak_signal_lqi",
        "coordinator_hot_celsius",
        "naming_pattern",
        "impossible_temp_min",
        "impossible_temp_max",
        "humidity_stuck_hours",
    } & set(clean):
        tracker.evaluate_health()
    if clean.get("community_ratings_fetch"):
        community.fetched_at = 0.0
    if {"alerts_enabled", "notify_checks", "disabled_checks"} & set(clean):
        alerts.rebaseline()
    threading.Thread(target=discovery.sync, daemon=True).start()
    with tracker.lock:
        tracker._changed(structural=True)
    persisted = save_options()
    _LOGGER.info("Settings changed: %s (saved to app configuration: %s)", ", ".join(clean), persisted)
    return {"ok": True, "persisted": persisted, **settings_payload()}


def refresh_home_assistant() -> None:
    try:
        home_assistant.refresh()
        with tracker.lock:
            tracker.ha_device_ids = dict(home_assistant.device_ids)
            tracker.ha_identify = dict(home_assistant.identify)
            tracker.ha_battery = dict(home_assistant.battery)
            tracker.coordinator_candidates = list(home_assistant.coordinator_candidates)
            for ieee, found in home_assistant.entities.items():
                tracker.ha_entities.setdefault(ieee, {}).update(found)
            for ieee, record in tracker.data["devices"].items():
                if ieee in home_assistant.device_ids:
                    record["area"] = home_assistant.areas.get(ieee)
                    record["ha_name"] = home_assistant.names.get(ieee)
            tracker._changed(structural=True)
        _LOGGER.info(
            "Linked %d HA devices, %d with Battery Notes", len(home_assistant.device_ids), len(home_assistant.battery)
        )
    except Exception:  # noqa: BLE001 - HA lookups are optional
        _LOGGER.exception("Reading Home Assistant registries failed")


def refresh_leftovers(usage: bool = False) -> list[dict] | None:
    """Re-read Zigbee2MQTT devices left behind in HA. None until it can be answered."""
    ready, known = tracker.leftover_context()
    if not ready or not home_assistant.available:
        return None
    found = home_assistant.leftovers(known, usage=usage)
    tracker.set_ha_leftovers(found)
    return found


def last_name_change() -> str | None:
    """Time of the latest rename or removal, which can leave retained topics behind."""
    with tracker.lock:
        events = tracker.data["events"][-200:]
        return next((e.get("time") for e in reversed(events) if e.get("kind") in ("renamed", "removed")), None)


entity_usage_lock = threading.Lock()


def refresh_entity_usage(entity_ids: list[str]) -> None:
    """Look up what uses the entities of keys a device stopped sending. One lookup at a time."""
    if not entity_usage_lock.acquire(blocking=False):
        return
    try:
        found = home_assistant.entity_usage(entity_ids)
    except Exception as err:  # noqa: BLE001 - tried again after USAGE_MAX_AGE
        _LOGGER.warning("Looking up what uses %d entities in Home Assistant failed: %s", len(entity_ids), err)
        found = {}
    finally:
        entity_usage_lock.release()
    tracker.set_entity_usage(found, entity_ids)


stuck_seed_lock = threading.Lock()


def seed_stuck_history(wanted: dict[str, tuple[str, str]]) -> None:
    """Read HA's long-term statistics for newly watched readings, so the stuck measurement check knows
    which ones used to change (and since when one has been flat) without weeks of learning first."""
    if not stuck_seed_lock.acquire(blocking=False):
        return
    try:
        stats = home_assistant.daily_statistics(list(wanted), STUCK_SEED_DAYS)
    except Exception as err:  # noqa: BLE001 - tried again on the next round
        _LOGGER.warning("Reading long-term statistics for %d entities from Home Assistant failed: %s", len(wanted), err)
        return
    finally:
        stuck_seed_lock.release()
    tracker.apply_stuck_seed(wanted, stats)
    _LOGGER.info("Read long-term statistics for %d readings (%d had some)", len(wanted), len(stats))


coordinator_temp_lock = threading.Lock()


def read_states(entity_ids: list[str]) -> dict:
    """entity id -> Home Assistant state (None when it can't be read)."""
    return {entity_id: home_assistant._request("GET", f"/states/{entity_id}") for entity_id in entity_ids}


def poll_coordinator_temps() -> None:
    """Read each network's coordinator temperature sensors from Home Assistant (coordinator_temp.py)."""
    if not coordinator_temp_lock.acquire(blocking=False):
        return
    try:
        wanted = tracker.coordinator_temp_wanted()
        ids = sorted({e for want in wanted.values() for e in (want["main"], want.get("radio")) if e})
        tracker.record_coordinator_temps(wanted, read_states(ids))
    finally:
        coordinator_temp_lock.release()


community_lock = threading.Lock()


def fetch_community() -> None:
    """Daily refresh of the community ratings from GitHub; a new file re-runs the health checks."""
    if not community_lock.acquire(blocking=False):
        return
    try:
        if community.fetch(time.time()):
            _LOGGER.info("Community ratings updated (%s, %d models)", community.updated, len(community.data["models"]))
            tracker.evaluate_health()
            with tracker.lock:
                tracker._changed(structural=True)
        elif community.fetch_error:
            _LOGGER.info("Couldn't fetch the community ratings (%s); trying again in an hour", community.fetch_error)
    finally:
        community_lock.release()


def scheduler() -> None:
    global ha_changed_at, retained_next
    last_save = last_metrics = last_ha = last_health = last_stuck_seed = last_coordinator_temp = 0.0
    last_heartbeat = 0.0
    leftovers_due = False
    name_change = last_name_change()
    last_scan_day = last_ping_day = None
    last_storage = 0.0
    while not stop_event.wait(5):
        now = time.time()
        try:
            if now - last_storage >= STORAGE_SAMPLE_INTERVAL:
                # Only measures and notes the sizes (one point a day). Nothing is ever trimmed from here.
                last_storage = now
                size_log.record(disk_usage.measure(DATA_DIR), now)
            if stack == "z2m":
                check_mqtt()
                # From this thread, not the MQTT one: a stuck scheduler then shows in Home Assistant
                # as "Shepherd running" going unavailable, though the broker connection is still up.
                if mqtt_client is not None and heartbeat_due(last_heartbeat, now, mqtt_status.connected):
                    last_heartbeat = now
                    mqtt_client.publish(AVAILABILITY, "online", qos=1, retain=True)
            tracker.flush_health()
            # A save that fails (full disk) must not skip the checks and alerts below.
            if now - last_save >= SAVE_INTERVAL:
                last_save = now
                try:
                    tracker.save()
                except OSError as err:
                    _LOGGER.error("Saving the history failed: %s", err)
            if now - last_metrics >= METRICS_SAVE_INTERVAL:
                last_metrics = now
                try:
                    metrics.save()
                except OSError as err:
                    _LOGGER.error("Saving the metrics failed: %s", err)
            changed = ha_changed_at and now - ha_changed_at >= HA_CHANGE_DELAY
            if changed or now - last_ha >= HA_REFRESH_INTERVAL:
                ha_changed_at = 0.0
                refresh_home_assistant()
                leftovers_due = True
                usage_refresher.request_full()
                last_ha = now
            # Waits for every network's device list; until then all devices look unknown.
            if leftovers_due and tracker.lists_ready.is_set():
                leftovers_due = False
                try:
                    refresh_leftovers()
                except Exception as err:  # noqa: BLE001 - optional, try again next refresh
                    _LOGGER.warning("Checking for leftover devices in Home Assistant failed: %s", err)
            if now - last_health >= HEALTH_INTERVAL or tracker.late_due(now):
                alerts.check()
                if stack == "z2m":
                    discovery.sync()
                last_health = now
            # Retained messages: after connecting, shortly after a rename or removal, and every 6 hours.
            changed_names = last_name_change()
            if changed_names != name_change:
                name_change = changed_names
                retained_scan_soon(RETAINED_CHANGE_DELAY)
            if (
                stack == "z2m"
                and retained_next
                and now >= retained_next
                and mqtt_status.connected
                and tracker.lists_ready.is_set()
            ):
                if scan_retained():
                    retained_next = now + RETAINED_RESCAN
            if options.get("community_ratings_fetch", True) and community.fetch_due(now):
                threading.Thread(target=fetch_community, name="community", daemon=True).start()
            # What uses devices with a problem: after a registry refresh, for new issues,
            # and retries after a failure. Kept for the next round while a lookup runs.
            usage_refresher.start_due()
            if home_assistant.available and not entity_usage_lock.locked():
                wanted = tracker.entity_usage_wanted()
                if wanted:
                    threading.Thread(
                        target=refresh_entity_usage, args=(wanted,), name="ha-entity-usage", daemon=True
                    ).start()
            if (
                options.get("stuck_measurement_enabled", True)
                and home_assistant.available
                and now - last_stuck_seed >= STUCK_SEED_INTERVAL
                and not stuck_seed_lock.locked()
            ):
                last_stuck_seed = now
                wanted = tracker.stuck_seed_wanted()
                if wanted:
                    threading.Thread(
                        target=seed_stuck_history, args=(wanted,), name="ha-statistics", daemon=True
                    ).start()
            if home_assistant.available and now - last_coordinator_temp >= COORDINATOR_TEMP_INTERVAL:
                last_coordinator_temp = now
                threading.Thread(target=poll_coordinator_temps, name="coordinator-temp", daemon=True).start()
            tracker.metrics.decay_rhythm()
            hour = int(options.get("networkmap_hour", -1))
            local = datetime.now(tracker.local_tz)
            if stack == "z2m" and hour >= 0 and local.hour == hour and last_scan_day != local.date():
                last_scan_day = local.date()
                run_networkmap()
            run_change_scans(now)
            # Nightly router pings run the hour after the routing scan (04:00 when scans are off).
            ping_hour = (hour if hour >= 0 else 3) + 1
            if stack == "z2m" and local.hour == ping_hour % 24 and last_ping_day != local.date():
                last_ping_day = local.date()
                run_router_pings()
            if (
                options.get("weekly_summary")
                and local.weekday() == int(options.get("summary_day", 0))
                and local.hour == int(options.get("summary_hour", 9))
                and tracker.data.get("summary_sent") != local.date().isoformat()
            ):
                with tracker.lock:
                    tracker.data["summary_sent"] = local.date().isoformat()
                    tracker.dirty = True
                send_weekly_summary()
            daily = daily_summary.due(
                options, local, daily_summary.clean_state(tracker.data.get("daily_summary"))["sent"]
            )
            if daily:
                send_daily_summary(local.date().isoformat(), quiet=daily == "skip")
        except Exception:  # noqa: BLE001 - keep the scheduler alive
            _LOGGER.exception("Scheduler step failed")


def first_import() -> None:
    if not tracker.lists_ready.wait(FIRST_IMPORT_WAIT):
        _LOGGER.info("Not every Z2M instance published a device list; importing anyway")
    try:
        result = tracker.import_history()
        tracker.save()
        _LOGGER.info("Imported history: %s", result)
    except Exception:  # noqa: BLE001 - import is best effort, never kill the app
        _LOGGER.exception("History import failed")


def start_metrics_server() -> ThreadingHTTPServer | None:
    """Open the Prometheus port when metrics_token is set and long enough; otherwise stay closed."""
    token = str(options.get("metrics_token") or "")
    if not token:
        return None
    if len(token) < METRICS_TOKEN_MIN:
        _LOGGER.warning("Prometheus metrics stay off: metrics_token must be at least %d characters", METRICS_TOKEN_MIN)
        return None
    try:
        server = ThreadingHTTPServer(("0.0.0.0", METRICS_PORT), MetricsHandler)
    except OSError as err:
        _LOGGER.warning("Couldn't open the Prometheus metrics port %d: %s", METRICS_PORT, err)
        return None
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, name="metrics-http", daemon=True).start()
    _LOGGER.info("Prometheus metrics on port %d at /metrics", METRICS_PORT)
    return server


def history_notice(source: str) -> None:
    """history.json could not be read at start: say so in Home Assistant, not only in the log."""
    if source == "backup":
        text = (
            "The history file could not be read, so the app loaded the copy from the save before it. "
            "At most the last few minutes of readings are missing. The unreadable file was kept in "
            "the app's data folder."
        )
    else:
        text = (
            "The history file could not be read and there was no earlier copy, so the app started "
            "with an empty history. The unreadable file was kept in the app's data folder. Restore "
            "a backup under Settings → Backup to get your history back."
        )
    stop_event.wait(30)
    try:
        home_assistant.persistent_notification("Shepherd: history file", text, "z2m_tracker_history_file")
    except Exception:  # noqa: BLE001 - the log already says it
        _LOGGER.exception("Sending the history notice failed")


def main() -> None:
    source = tracker.load(migrate_from=MIGRATE_FROM)
    metrics.load()
    tracker.load_scans(SCANS_PATH)
    with tracker.lock:
        count = len(tracker.data["devices"])
    _LOGGER.info("Shepherd %s: %d devices loaded (%s), base topics: %s", VERSION, count, source, base_topics)
    if source in ("migrated", "backup"):
        tracker.save(force=True)
    decide_ui_mode(lost=source in ("backup", "corrupt"))
    decide_setup_guide(lost=source in ("backup", "corrupt"))
    if source in ("backup", "corrupt"):
        threading.Thread(target=history_notice, args=(source,), name="history-notice", daemon=True).start()
    if STANDALONE:
        _LOGGER.info(
            "Standalone mode (no Supervisor): web UI on port %d, Home Assistant %s. The integration's API token is in %s",
            PORT,
            HA_URL or "not set",
            TOKEN_PATH,
        )
        if len(UI_PASSWORD) < standalone.MIN_UI_CHARS:
            _LOGGER.warning("The web UI stays locked: set UI_PASSWORD (%d characters or more)", standalone.MIN_UI_CHARS)
    threading.Thread(target=offer_new_notify_kinds, name="notify-kinds", daemon=True).start()

    client = None
    if "zha" in SOURCES:
        if stack == "zha":
            _LOGGER.info("ZHA mode (beta): reading Home Assistant's ZHA integration, MQTT is off")
            threading.Thread(target=remove_mqtt_entities, name="mqtt-cleanup", daemon=True).start()
        else:
            _LOGGER.info("Reading Zigbee2MQTT and Home Assistant's ZHA integration (beta) side by side")
        if home_assistant.available:
            source = ZhaSource(tracker, home_assistant._ws_connect, stop_event)
            threading.Thread(target=source.run, name="zha", daemon=True).start()
        else:
            _LOGGER.error("ZHA mode needs Home Assistant access, which the app doesn't have")
    if "matter" in SOURCES:
        _LOGGER.info("Reading Home Assistant's Matter integration (beta)")
        if home_assistant.available:
            matter_source = MatterSource(tracker, home_assistant._ws_connect, stop_event)
            threading.Thread(target=matter_source.run, name="matter", daemon=True).start()
        else:
            _LOGGER.error("Matter needs Home Assistant access, which the app doesn't have")
    if "wifi" in SOURCES:
        _LOGGER.info(
            "Reading Wi-Fi devices of Home Assistant integrations: %s", ", ".join(options["wifi_integrations"])
        )
        if home_assistant.available:
            wifi_source = wifi.WifiSource(tracker, home_assistant._ws_connect, stop_event)
            threading.Thread(target=wifi_source.run, name="wifi", daemon=True).start()
        else:
            _LOGGER.error("Wi-Fi devices need Home Assistant access, which the app doesn't have")
    if "zwave" in SOURCES:
        _LOGGER.info("Reading Home Assistant's Z-Wave JS integration (beta)")
        if home_assistant.available:
            zwave_source = zwave.ZwaveSource(tracker, home_assistant._ws_connect, stop_event)
            threading.Thread(target=zwave_source.run, name="zwave", daemon=True).start()
        else:
            _LOGGER.error("Z-Wave needs Home Assistant access, which the app doesn't have")
    if "bluetooth" in SOURCES:
        _LOGGER.info("Reading Home Assistant's Bluetooth devices and receivers (beta)")
        if home_assistant.available:
            bluetooth_source = bluetooth.BluetoothSource(tracker, home_assistant._ws_connect, stop_event)
            threading.Thread(target=bluetooth_source.run, name="bluetooth", daemon=True).start()
        else:
            _LOGGER.error("Bluetooth needs Home Assistant access, which the app doesn't have")
    if stack == "z2m":
        client = start_mqtt()
        threading.Thread(target=command_worker, name="commands", daemon=True).start()
    threading.Thread(target=scheduler, name="scheduler", daemon=True).start()
    if home_assistant.available and not STANDALONE:
        # The container's hostname is the app's hostname on Supervisor's network.
        threading.Thread(
            target=home_assistant.announce, args=(socket.gethostname(), PORT, API_TOKEN), name="announce", daemon=True
        ).start()
    if stack == "z2m":
        ota_manager.start(stop_event)
    if home_assistant.available:
        threading.Thread(
            target=home_assistant.watch,
            args=(ha_registry_changed, stop_event, on_notification_action),
            name="ha-watch",
            daemon=True,
        ).start()
    if stack == "z2m" and not tracker.data.get("imported"):
        threading.Thread(target=first_import, name="first-import", daemon=True).start()

    server = BoundedServer(("0.0.0.0", PORT), Handler)
    server.daemon_threads = True
    metrics_server = start_metrics_server()

    def shutdown(signum, frame):
        _LOGGER.info("Stopping, saving history")
        stop_event.set()
        threading.Thread(target=server.shutdown, daemon=True).start()
        if metrics_server is not None:
            threading.Thread(target=metrics_server.shutdown, daemon=True).start()

    signal.signal(signal.SIGTERM, shutdown)
    signal.signal(signal.SIGINT, shutdown)

    try:
        server.serve_forever()
    finally:
        # Save first: nothing below may stop the history reaching disk.
        tracker.save(force=True)
        metrics.save(force=True)
        if client is not None and client.is_connected():
            try:
                client.publish(AVAILABILITY, "offline", qos=1, retain=True).wait_for_publish(2)
            except (RuntimeError, ValueError) as err:
                _LOGGER.warning("Couldn't mark the tracker offline in MQTT: %s", err)
        if client is not None:
            client.loop_stop()
            client.disconnect()
        time.sleep(0.2)


# The rest of the app. These modules import the state built above, so they load last.
import app_feedback  # noqa: E402, F401
import routes  # noqa: E402, F401
import routes_devices  # noqa: E402, F401
import routes_network  # noqa: E402, F401
import routes_settings  # noqa: E402, F401
import routes_upkeep  # noqa: E402, F401
from app_alerts import alerts, on_notification_action  # noqa: E402
from app_replace import record_battery_replaced  # noqa: E402
from app_summary import send_daily_summary, send_weekly_summary  # noqa: E402
from web_assets import UI_PASSWORD  # noqa: E402
from web_metrics import MetricsHandler  # noqa: E402
from web_server import BoundedServer, Handler  # noqa: E402

if __name__ == "__main__":
    main()
