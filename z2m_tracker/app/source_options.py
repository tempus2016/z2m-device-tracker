"""Settings > Sources: which sources are read, and the Zigbee2MQTT networks, changed from the page.

The app reads both once, when it starts, so a change is saved to the app's options and counts from the
next start. The functions here are pure: main.py passes in the options and saves the result.
"""

from __future__ import annotations

import re
from typing import Any

import sources as registry
from tracker_base import base_topic_list
from zha import SOURCE_SWITCHES, sources

OPTION_OF = {name: key for key, name in SOURCE_SWITCHES}
# The options clean() may change. "zigbee_stack" is the older single choice: it goes once a switch is saved.
KEYS = (*OPTION_OF.values(), "base_topics", "z2m_panels", "zigbee_stack")
MAX_NETWORKS = 20
MAX_TOPIC = 200
SLUG_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,99}\Z")


def panel_slugs(options: dict) -> dict[str, str]:
    """{base topic: app slug} from the z2m_panels option ("base_topic=app_slug" lines)."""
    slugs: dict[str, str] = {}
    for entry in options.get("z2m_panels") or []:
        if "=" in str(entry):
            topic, slug = str(entry).split("=", 1)
            slugs[topic.strip("/")] = slug.strip()
            slugs.setdefault(topic.strip().strip("/"), slug.strip())
    return slugs


def panels(options: dict) -> dict[str, str]:
    """{base topic: the page of that network's Zigbee2MQTT app}."""
    return {topic: f"/app/{slug}" for topic, slug in panel_slugs(options).items()}


def networks(options: dict) -> list[dict]:
    slugs = panel_slugs(options)
    return [{"topic": t, "app": slugs.get(t, "")} for t in base_topic_list(options.get("base_topics"))]


def reading(options: dict) -> tuple[frozenset, tuple]:
    """What a start with these options reads: the sources, and the base topics while Zigbee2MQTT is one."""
    on = sources(options)
    return frozenset(on), tuple(base_topic_list(options.get("base_topics"))) if "z2m" in on else ()


def _topic(value: Any) -> str:
    # Kept as written apart from outer slashes: a base topic may start or end with a space.
    topic = value.strip("/") if isinstance(value, str) else ""
    if not topic.strip():
        raise ValueError("Enter a base topic for each network")
    if len(topic) > MAX_TOPIC or any(c in "+#" or ord(c) < 32 for c in topic):
        raise ValueError(f"{topic[:40]!r} can't be a base topic: + and # aren't allowed")
    if registry.via_ha(topic):
        raise ValueError(f"{topic!r} is the name of another source and can't be a base topic")
    return topic


def _slug(value: Any) -> str:
    """The app slug, also when the whole address of the app's page was pasted."""
    slug = value.strip() if isinstance(value, str) else ""
    if "/app/" in slug:
        slug = slug.split("/app/", 1)[1]
    slug = re.split(r"[/?#]", slug.strip("/"), maxsplit=1)[0]
    if slug and not SLUG_RE.match(slug):
        raise ValueError(f"{slug[:40]!r} isn't an app slug, like 45df7312_zigbee2mqtt")
    return slug


def clean(options: dict, switches: Any, nets: Any) -> dict:
    """The options with these source switches and networks. Either may be None: left as it is.

    Raises ValueError with the reason when they can't be used. Nothing is changed here.
    """
    out = {key: options[key] for key in KEYS if key in options}
    if switches is not None:
        if not isinstance(switches, dict) or any(
            name not in OPTION_OF or not isinstance(value, bool) for name, value in switches.items()
        ):
            raise ValueError("Unknown source")
        on = sources(options)
        # All of them are written: an install that still has the older single choice keeps what it reads.
        out.update({key: switches.get(name, name in on) for name, key in OPTION_OF.items()})
        out.pop("zigbee_stack", None)
        if not any(out[key] for key in OPTION_OF.values()):
            raise ValueError("Leave at least one source on")
    if nets is not None:
        if not isinstance(nets, list) or not nets or any(not isinstance(n, dict) for n in nets):
            raise ValueError("Keep at least one network")
        if len(nets) > MAX_NETWORKS:
            raise ValueError(f"At most {MAX_NETWORKS} networks")
        topics, links = [], []
        for net in nets:
            topic, slug = _topic(net.get("topic")), _slug(net.get("app"))
            if topic in topics:
                raise ValueError(f"{topic!r} is listed twice")
            if slug and "=" in topic:
                raise ValueError(f"{topic[:40]!r} can't have an app: its base topic has a = in it")
            topics.append(topic)
            if slug:
                links.append(f"{topic}={slug}")
        out["base_topics"], out["z2m_panels"] = topics, links
    return out
