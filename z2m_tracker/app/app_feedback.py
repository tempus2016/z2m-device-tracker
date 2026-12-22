"""The feedback report: what the app knows about where it runs.

Part of the app that main.py starts: it reads the state main.py builds (tracker, options and the rest).
"""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from urllib.parse import urlsplit

import feedback
import sources as source_registry
from main import (
    _LOGGER,
    HA_URL,
    LOG_BUFFER,
    MQTT_HOST,
    MQTT_MANUAL,
    STANDALONE,
    VERSION,
    base_topics,
    home_assistant,
    mqtt_topics,
    tracker,
)

_integration_seen = [0.0]
_feedback_env: dict = {"at": 0.0, "env": {}}
SOURCE_LABELS = {key: source.label for key, source in source_registry.REGISTRY.items()}


def _supervisor_get(path: str) -> dict:
    """GET a Supervisor API path and return its `data`, or {} without Supervisor."""
    token = os.environ.get("SUPERVISOR_TOKEN")
    if STANDALONE or not token:
        return {}
    request = urllib.request.Request(f"http://supervisor{path}", headers={"Authorization": f"Bearer {token}"})
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return (json.loads(response.read() or b"{}") or {}).get("data") or {}
    except (urllib.error.URLError, TimeoutError, ValueError) as err:
        _LOGGER.debug("Supervisor %s failed: %s", path, err)
        return {}


def feedback_environment() -> dict:
    """What a bug report says about this install. Asked of Supervisor/HA at most every 10 minutes."""
    if time.time() - _feedback_env["at"] < 600 and _feedback_env["env"]:
        env = dict(_feedback_env["env"])
    else:
        info = _supervisor_get("/info")
        ha_version = str(info.get("homeassistant") or "")
        if not ha_version and home_assistant.available:
            ha_version = str((home_assistant._request("GET", "/config") or {}).get("version") or "")
        if STANDALONE:
            install = "Docker (standalone app)"
        elif info.get("hassos"):
            install = f"Home Assistant OS {info['hassos']}"
        elif info:
            install = "Home Assistant Supervised"
        else:
            install = ""
        env = {"ha_version": ha_version, "install": install, "arch": str(info.get("arch") or "")}
        _feedback_env.update(at=time.time(), env=dict(env))
    env["app_version"] = VERSION
    env["mode"] = "Docker" if STANDALONE else "Home Assistant app"
    with tracker.lock:
        records = list(tracker.data["devices"].values())
        bridges = dict(tracker.data.get("bridges") or {})
    networks = []
    z2m_count = len(mqtt_topics)
    for topic in base_topics:
        source = source_registry.stack_of(topic)
        info = (bridges.get(topic) or {}).get("info") or {}
        label = SOURCE_LABELS[source] + (
            f" #{mqtt_topics.index(topic) + 1}" if source == "z2m" and z2m_count > 1 else ""
        )
        networks.append(
            {
                "source": source,
                "label": label,
                "version": str(info.get("version") or "") if source == "z2m" else "",
                "coordinator": str(info.get("coordinator_type") or "") if source == "z2m" else "",
                "devices": sum(1 for r in records if r.get("instance") == topic and r.get("status") != "removed"),
            }
        )
    env["networks"] = networks
    if not mqtt_topics:
        env["broker"] = ""
    elif MQTT_MANUAL or STANDALONE:
        env["broker"] = "External broker (set in the app options)"
    else:
        env["broker"] = "Mosquitto broker app"
    env["integration"] = time.time() - _integration_seen[0] < 3600
    return env


def feedback_names() -> list[str]:
    """Every device name, so a report can leave them out."""
    with tracker.lock:
        return [str(r.get("friendly_name") or "") for r in tracker.data["devices"].values() if r.get("friendly_name")]


def feedback_hosts() -> list[str]:
    """The broker's and Home Assistant's host names when they are the user's own, to keep out of a report."""
    hosts = {MQTT_HOST, urlsplit(HA_URL).hostname or ""}
    return sorted(hosts - {"", "localhost", "core-mosquitto", "homeassistant", "supervisor"})


def feedback_report(body: dict) -> dict:
    env = feedback_environment()
    env["language"] = str(body.get("language") or "")[:20]
    env["browser"] = str(body.get("browser") or "")[:60]
    return feedback.build(
        str(body.get("kind") or "bug"),
        body.get("form") if isinstance(body.get("form"), dict) else {},
        env,
        LOG_BUFFER.snapshot(),
        feedback_names(),
        include_setup=body.get("setup") is not False,
        include_logs=body.get("logs") is not False,
        hosts=feedback_hosts(),
    )
