"""MQTT: what happens on connect, disconnect and each message, commands from Home Assistant, and new clients.

Part of the app that main.py starts: it reads the state main.py builds (tracker, options and the rest).
"""

from __future__ import annotations

import os
import queue
import ssl
import threading
import time
from datetime import datetime

import paho.mqtt.client as mqtt
from app_alerts import alerts
from app_replace import record_battery_replaced
from broker_stats import FILTER as SYS_FILTER
from discovery import AVAILABILITY
from discovery import BASE as DISCOVERY_BASE
from main import (
    _LOGGER,
    COMMAND_COOLDOWN,
    MQTT_HOST,
    MQTT_MANUAL,
    MQTT_PORT,
    RETAINED_FIRST_DELAY,
    broker_stats,
    discovery,
    home_assistant,
    mqtt_status,
    mqtt_topics,
    options,
    retained_scan_soon,
    stop_event,
    tracker,
)
from mqtt_status import NOTIFICATION_ID, NOTIFICATION_TITLE, explain_error, explain_refusal, probe
from tracker_base import IEEE_RE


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
