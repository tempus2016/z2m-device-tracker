"""An action called for one part of a device (Home Assistant 2026.9's child devices), against a real Home
Assistant's device registry. Skipped where Home Assistant isn't installed, see test_zha_entities_real_ha.py."""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import device_registry as dr
from pytest_homeassistant_custom_component.common import MockConfigEntry

ROOT = Path(__file__).parent.parent
MATTER_KEY = "0xff4d000000000001"


@pytest.fixture
def services(monkeypatch):
    import custom_components

    monkeypatch.setattr(custom_components, "__path__", [str(ROOT / "custom_components"), *custom_components.__path__])
    from custom_components.z2m_tracker import services

    yield services
    for name in [n for n in sys.modules if n.startswith("custom_components.z2m_tracker")]:
        sys.modules.pop(name)


async def test_a_part_stands_for_its_device(hass, services):
    entry = MockConfigEntry(domain="zha")
    entry.add_to_hass(hass)
    registry = dr.async_get(hass)

    def add(ident):
        whole = registry.async_get_or_create(config_entry_id=entry.entry_id, identifiers={ident}, name="Sim switch")
        return whole, registry.async_get_or_create_child(
            config_entry_id=entry.entry_id,
            identifiers={(ident[0], f"{ident[1]}-2")},
            name="Right",
            parent_device_id=whole.id,
        )

    _, zigbee = add(("zha", "f0:0d:ca:fe:00:00:00:01"))
    whole, other = add(("matter", "deviceid_sim"))
    tracker = SimpleNamespace(data={"devices": {MATTER_KEY: {"ha_device_id": whole.id}}})
    assert services.ieee_from_device(hass, zigbee.id, tracker) == "0xf00dcafe00000001"
    assert services.ieee_from_device(hass, other.id, tracker) == MATTER_KEY
    with pytest.raises(ServiceValidationError):
        services.ieee_from_device(hass, add(("rfx", "sim"))[1].id, tracker)
