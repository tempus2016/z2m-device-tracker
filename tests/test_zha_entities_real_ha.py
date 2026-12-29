"""Shepherd's entities on ZHA devices, against a real Home Assistant's registries and entity platform.

Skipped where Home Assistant isn't installed, as in this repository's normal test run (test_zha_sensors.py
covers the same ground with stand-ins there). To run it:

    pip install pytest-homeassistant-custom-component paho-mqtt
    pytest -p no:cacheprovider tests/test_zha_entities_real_ha.py
"""

from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import patch

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

ROOT = Path(__file__).parent.parent
IEEE = "0xf00dcafe00000001"
ZHA_IEEE = "f0:0d:ca:fe:00:00:00:01"
ROUTER = "0xf00dcafe00000002"
BINARY = "binary_sensor.sim_hall_needs_attention"


@pytest.fixture(autouse=True)
def _integration(enable_custom_integrations, hass):
    import custom_components

    path = str(ROOT / "custom_components")
    if path not in custom_components.__path__:
        custom_components.__path__ = [path, *custom_components.__path__]
    hass.config.components |= {"http", "frontend", "websocket_api"}
    yield
    for name in [n for n in sys.modules if n.startswith("custom_components.z2m_tracker")]:
        sys.modules.pop(name)


def _payload(**record) -> dict:
    device = {
        "ieee": IEEE,
        "instance": "zha",
        "status": "active",
        "type": "EndDevice",
        "friendly_name": "Sim Hall",
        "battery": 50,
        "battery_record": {"label": "CR2032", "last_replaced": "2026-05-01", "replacements": []},
        "readings": {"temperature": {"value": 20}},
        "uptime_30d": 99.5,
        "metrics": {"lqi_24h": 120.5, "battery_estimate_days": 80},
        "routing": {"parent": {"ieee": ROUTER}},
        "issues": [{"severity": "warning", "kind": "frozen", "label": "Frozen", "detail": "2 h"}],
        **record,
    }
    router = {"ieee": ROUTER, "instance": "zha", "status": "active", "type": "Router", "friendly_name": "Sim Plug"}
    return {"version": "1", "options": {"ha_entities": True}, "instances": ["zha"], "devices": [device, router]}


class App:
    def __init__(self) -> None:
        self.payload = _payload()
        self.posts: list = []

    async def request(self, method, path, body=None, timeout=None):
        if method == "POST":
            self.posts.append((path, body))
            return {"ok": True}
        return {"version": self.payload["version"], "app": None} if path == "/api/version" else self.payload


@pytest.fixture
async def home(hass):
    app = App()
    zha = MockConfigEntry(domain="zha")
    zha.add_to_hass(hass)
    devices = dr.async_get(hass)

    def pair():
        return devices.async_get_or_create(
            config_entry_id=zha.entry_id,
            identifiers={("zha", ZHA_IEEE)},
            connections={(dr.CONNECTION_ZIGBEE, ZHA_IEEE)},
            name="Sim Hall",
        )

    device = pair()
    # Without the calendar and to-do lists: those need Home Assistant's web server.
    entry = MockConfigEntry(
        domain="z2m_tracker",
        data={"app_url": "http://sim.invalid:8099"},
        options={"calendar_todo": False},
        title="Shepherd",
    )
    entry.add_to_hass(hass)

    async def update():
        await entry.runtime_data.async_refresh_now()
        await hass.async_block_till_done()

    with (
        patch("custom_components.z2m_tracker._async_register_frontend"),
        patch("custom_components.z2m_tracker.async_setup_assist", return_value=lambda: None),
        patch("custom_components.z2m_tracker.tracker.Z2MTracker._request", side_effect=app.request),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        yield app, zha, entry, device, pair, update
        await hass.config_entries.async_unload(entry.entry_id)
        await hass.async_block_till_done()


def _ours(hass, entry) -> dict[str, er.RegistryEntry]:
    found = er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
    return {e.unique_id.removeprefix(f"zha_{IEEE}_"): e for e in found if e.unique_id.startswith("zha_")}


def _owners(device) -> set[str]:
    """The config entries that own a device: a set until 2026.8, exactly one since."""
    return {device.config_entry_id} if hasattr(device, "config_entry_id") else device.config_entries


async def test_on_the_device_without_owning_it(hass, home):
    _app, zha, entry, before, _pair, _update = home
    ours = _ours(hass, entry)
    assert set(ours) == {
        "attention",
        "frozen",
        "battery_replaced",
        "battery_last_replaced",
        "lqi_24h",
        "uptime_30d",
        "battery_days",
        "battery_kind",
        "parent",
    }
    assert {e.device_id for e in ours.values()} == {before.id}
    assert {k for k, e in ours.items() if not e.disabled_by} == {
        "attention",
        "frozen",
        "battery_replaced",
        "battery_last_replaced",
    }
    device = dr.async_get(hass).async_get(before.id)
    assert _owners(device) == {zha.entry_id}
    assert device == before
    # And no second device was made: Shepherd owns its own service device only.
    owned = dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)
    assert [d.identifiers for d in owned] == [{("z2m_tracker", entry.entry_id)}]
    state = hass.states.get(BINARY)
    assert state.state == "on"
    assert state.attributes["issues"] == ["Frozen: 2 h"]
    assert state.attributes["friendly_name"] == "Sim Hall Needs attention"
    assert hass.states.get("sensor.sim_hall_battery_last_replaced").state == "2026-05-01"


async def test_a_changed_device_keeps_the_entities_and_its_owner(hass, home):
    _app, zha, entry, device, _pair, update = home
    dr.async_get(hass).async_update_device(device.id, sw_version="2", name_by_user="Hall")
    await hass.async_block_till_done()
    await update()
    assert len(_ours(hass, entry)) == 9
    assert _owners(dr.async_get(hass).async_get(device.id)) == {zha.entry_id}


async def test_removed_from_zha_then_paired_again(hass, home):
    _app, zha, entry, device, pair, update = home
    dr.async_get(hass).async_remove_device(device.id)
    await hass.async_block_till_done()
    assert _ours(hass, entry) == {}
    assert dr.async_get(hass).async_get(device.id) is None
    assert hass.states.get(BINARY) is None
    # The app still lists it until it next reads ZHA.
    await update()
    assert _ours(hass, entry) == {}
    again = pair()
    await hass.async_block_till_done()
    assert {e.device_id for e in _ours(hass, entry).values()} == {again.id}
    assert hass.states.get(BINARY).state == "on"
    assert _owners(dr.async_get(hass).async_get(again.id)) == {zha.entry_id}


async def test_removed_while_shepherd_was_not_loaded(hass, home):
    _app, _zha, entry, device, _pair, _update = home
    await hass.config_entries.async_unload(entry.entry_id)
    dr.async_get(hass).async_remove_device(device.id)
    await hass.async_block_till_done()
    assert len(_ours(hass, entry)) == 9, "Home Assistant only unlinks them"
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert _ours(hass, entry) == {}


async def test_the_app_no_longer_lists_it_or_the_setting_goes_off(hass, home):
    app, _zha, entry, device, _pair, update = home
    app.payload = _payload(status="removed")
    await update()
    assert _ours(hass, entry) == {}
    app.payload = _payload()
    await update()
    assert len(_ours(hass, entry)) == 9
    app.payload["options"] = {"ha_entities": False}
    await update()
    assert _ours(hass, entry) == {}
    assert dr.async_get(hass).async_get(device.id) is not None


async def test_only_changes_are_written(hass, home):
    app, _zha, _entry, _device, _pair, update = home
    first = hass.states.get(BINARY)
    await update()
    assert hass.states.get(BINARY).last_reported == first.last_reported
    app.payload = _payload(issues=[])
    await update()
    assert hass.states.get(BINARY).state == "off"


async def test_battery_replaced_button(hass, home):
    app, _zha, entry, _device, _pair, _update = home
    button = _ours(hass, entry)["battery_replaced"].entity_id
    await hass.services.async_call("button", "press", {"entity_id": button}, blocking=True)
    [(path, body)] = app.posts
    assert path == "/api/battery/replaced"
    assert body["ieee"] == IEEE and body["note"] == "Home Assistant"


async def test_no_entities_on_a_home_assistant_that_would_need_co_owning(hass, home):
    _app, zha, entry, device, _pair, _update = home
    with (
        patch("custom_components.z2m_tracker.zha_entities.MAJOR_VERSION", 2025),
        patch("custom_components.z2m_tracker.zha_entities.MINOR_VERSION", 7),
    ):
        await hass.config_entries.async_reload(entry.entry_id)
        await hass.async_block_till_done()
    assert _ours(hass, entry) == {}
    assert _owners(dr.async_get(hass).async_get(device.id)) == {zha.entry_id}
