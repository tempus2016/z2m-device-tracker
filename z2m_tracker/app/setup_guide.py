"""First-run setup guide: is this a new install, or one that was set up before the guide existed?

The sidebar opens the guide by itself once, on a new install only. history.json keeps the answer
in "setup_done": False while the guide is still to be shown, True once it was finished or skipped
(or the install was already in use). No key means it was never decided: the next start decides.
An install that updates to the version with the guide must not get it by surprise, so anything
that shows the app was in use counts as set up.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import datetime, timezone
from typing import Any

# History older than this means the app ran before today's start.
SETTLED_SECONDS = 86400
# Alert settings: any of them away from its default means someone has been through Settings.
ALERT_KEYS = (
    "alerts_enabled",
    "persistent_notifications",
    "notify_service",
    "offline_alert_minutes",
    "critical_offline_minutes",
    "alert_repeat_hours",
    "quiet_hours",
    "escalate_enabled",
    "escalate_service",
    "webhook_enabled",
    "webhook_url",
    "ntfy_enabled",
    "ntfy_topic",
    "telegram_enabled",
    "telegram_chat_id",
)


def _age(iso: Any, now: float) -> float | None:
    if not isinstance(iso, str) or not iso:
        return None
    try:
        when = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    except ValueError:
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    return now - when.timestamp()


def has_old_history(devices: Iterable[Any], events: Iterable[Any], now: float) -> bool:
    """True when any device was first seen, or any event happened, more than a day ago."""
    for record in devices:
        if isinstance(record, Mapping):
            age = _age(record.get("first_seen"), now)
            if age is not None and age > SETTLED_SECONDS:
                return True
    for event in events:
        if isinstance(event, Mapping):
            age = _age(event.get("time"), now)
            if age is not None and age > SETTLED_SECONDS:
                return True
    return False


def changed_alert_settings(options: Mapping[str, Any], defaults: Mapping[str, Any]) -> list[str]:
    """The alert settings that differ from their defaults. A key missing on either side is skipped."""
    return [key for key in ALERT_KEYS if key in options and key in defaults and options[key] != defaults[key]]


def already_set_up(
    devices: Iterable[Any], events: Iterable[Any], options: Mapping[str, Any], defaults: Mapping[str, Any], now: float
) -> bool:
    """True for an install that was in use before the guide: old history, a critical device or a
    changed alert setting. Only a new install gets the guide by itself."""
    devices = list(devices)
    if any(isinstance(record, Mapping) and record.get("critical") for record in devices):
        return True
    if changed_alert_settings(options, defaults):
        return True
    return has_old_history(devices, events, now)


def decide(stored: Any, fresh: bool) -> bool | None:
    """The value to store in "setup_done" at start-up, or None to leave what is stored.

    A stored True or False is a decision already made and is never changed here: a new install
    that was not opened for a week still gets its guide.
    """
    if isinstance(stored, bool):
        return None
    return not fresh
