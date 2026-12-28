"""Buttons for Shepherd: "Battery replaced" on ZHA devices."""

from __future__ import annotations

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .zha_entities import async_setup_zha_entities


async def async_setup_entry(hass: HomeAssistant, entry, async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    async_setup_zha_entities(hass, entry, Platform.BUTTON, async_add_entities)
