"""Shepherd's block under Settings > System > Repairs > System information."""

from __future__ import annotations

from typing import Any

from homeassistant.components import system_health
from homeassistant.core import HomeAssistant, callback

from .batteries import network_label
from .const import DOMAIN, VERSION


@callback
def async_register(hass: HomeAssistant, register: system_health.SystemHealthRegistration) -> None:
    register.async_register_info(system_health_info, "/config/integrations/integration/z2m_tracker")


async def system_health_info(hass: HomeAssistant) -> dict[str, Any]:
    tracker = hass.data.get(DOMAIN)
    if tracker is None:
        return {"integration_version": VERSION, "app_reachable": False}
    counts = tracker.counts()
    return {
        "app_reachable": tracker.available,
        "app_version": tracker.app_version or "unknown",
        "integration_version": VERSION,
        "live_updates": tracker.live,
        "seconds_since_update": tracker.seconds_since_load,
        "devices": counts["active"] + counts["removed"],
        "networks": ", ".join(network_label(topic) for topic in tracker.base_topics) or "none",
    }
