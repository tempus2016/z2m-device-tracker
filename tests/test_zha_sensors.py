"""Shepherd's entities on ZHA devices: which ones a device gets, what they show, and that nothing in the
integration makes Shepherd an owner of a ZHA device.

Home Assistant isn't installed for the tests, so the glue runs here against small stand-ins for its
registries. test_zha_entities_real_ha.py runs it against the real ones."""

from __future__ import annotations

import ast
import enum
import importlib.util
import sys
import types
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent / "custom_components" / "z2m_tracker"
IEEE = "0xf00dcafe00000001"
ZHA_IEEE = "f0:0d:ca:fe:00:00:00:01"
ROUTER = "0xf00dcafe00000002"

_spec = importlib.util.spec_from_file_location("z2m_zha_sensors", ROOT / "zha_sensors.py")
rules = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rules)


def _record(**extra) -> dict:
    return {"ieee": IEEE, "instance": "zha", "status": "active", "type": "Router", "friendly_name": "Sim Hall", **extra}


def _data(*records: dict, on: object = True) -> dict:
    return {"options": {"ha_entities": on}, "devices": {r["ieee"]: r for r in records}}


# ---------------------------------------------------------------- rules


def test_a_mains_device_gets_no_battery_entities():
    assert rules.wanted_keys(_record()) == {"attention", "lqi_24h", "uptime_30d"}


def test_a_battery_sensor_gets_the_full_set():
    record = _record(type="EndDevice", battery=0, battery_record={"label": ""}, readings={"temperature": {}})
    assert rules.wanted_keys(record) == {
        "attention",
        "frozen",
        "lqi_24h",
        "uptime_30d",
        "battery_days",
        "battery_kind",
        "battery_last_replaced",
        "battery_replaced",
        "parent",
    }


@pytest.mark.parametrize(
    "extra", [{"instance": "zigbee2mqtt"}, {"status": "removed"}, {"type": "Coordinator"}, {"frozen": True}]
)
def test_devices_that_get_nothing(extra):
    assert rules.wanted_keys(_record(**extra)) == set()


def test_the_apps_setting_decides():
    assert set(rules.wanted(_data(_record()))) == {f"zha_{IEEE}_{k}" for k in ("attention", "lqi_24h", "uptime_30d")}
    assert rules.wanted(_data(_record(), on=False)) == {}
    # An app that doesn't say, or nothing loaded yet.
    assert rules.wanted(_data(_record(), on=None)) == {}
    assert rules.wanted({"devices": {IEEE: _record()}}) == {}


def test_values():
    record = _record(
        issues=[{"kind": "weak_signal", "severity": "info", "label": "Weak", "detail": "LQI 20"}],
        metrics={"lqi_24h": 88.5, "battery_estimate_days": 0},
        uptime_30d=100.0,
        battery_record={"label": "2× AAA", "last_replaced": "2026-05-01"},
        routing={"parent": {"ieee": ROUTER}},
    )
    devices = {IEEE: record, ROUTER: {"friendly_name": "Sim Plug"}}
    shown = {key: rules.value(key, record, devices) for key in rules.wanted_keys(record) | {"parent", "battery_days"}}
    assert shown["attention"] is False
    assert shown["battery_days"] == 0
    assert shown["battery_last_replaced"] == date(2026, 5, 1)
    assert shown["battery_kind"] == "2× AAA"
    assert shown["parent"] == "Sim Plug"
    assert rules.value("parent", record, {}) == ROUTER
    assert rules.issue_texts(record) == ["Weak: LQI 20"]


def test_a_new_device_shows_unknown_not_zero():
    for key in ("lqi_24h", "uptime_30d", "battery_days", "battery_last_replaced", "battery_kind", "parent"):
        assert rules.value(key, _record(), {}) is None
    assert rules.value("battery_last_replaced", _record(battery_record={"last_replaced": "soon"}), {}) is None


def test_address_forms():
    assert rules.zha_ieee({("zha", ZHA_IEEE.upper())}) == IEEE
    assert rules.zha_ieee({("mqtt", ZHA_IEEE), ("zha", "group_1"), ("zha", f"{ZHA_IEEE}-2")}) is None


def test_a_second_press_on_the_same_day_is_no_second_battery():
    record = _record(battery_record={"replacements": [{"date": "2026-06-01", "note": rules.BUTTON_NOTE}]})
    assert rules.button_pressed_on(record, "2026-06-01")
    assert not rules.button_pressed_on(record, "2026-06-02")
    assert not rules.button_pressed_on(_record(), "2026-06-01")


def test_home_assistant_versions():
    assert not rules.supported(2025, 7)
    assert rules.supported(2025, 8)
    assert rules.supported(2026, 1)


# ---------------------------------------------------------------- never an owner


def test_nothing_in_the_integration_can_co_own_a_zha_device():
    """No device_info on the ZHA entities, no config entry added to a device, no import from ZHA."""
    for path in ROOT.glob("*.py"):
        tree = ast.parse(path.read_text())
        for node in ast.walk(tree):
            if isinstance(node, ast.keyword):
                assert node.arg != "add_config_entry_id", path.name
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                names = [getattr(node, "module", None) or "", *(alias.name for alias in node.names)]
                assert not any(name.startswith("homeassistant.components.zha") for name in names), path.name
    tree = ast.parse((ROOT / "zha_entities.py").read_text())
    used = {getattr(n, "attr", None) or getattr(n, "id", None) or getattr(n, "name", None) for n in ast.walk(tree)}
    assert not used & {"device_info", "_attr_device_info", "DeviceInfo", "async_get_or_create", "async_update_device"}


# ---------------------------------------------------------------- the glue, with stand-ins


class _Device:
    def __init__(self, device_id: str, ieee: str, owner: str) -> None:
        self.id = device_id
        self.identifiers = {("zha", ieee)}
        self.config_entries = {owner}


class _Home:
    """The registries, and an add-entities call that treats a device the way Home Assistant does."""

    def __init__(self) -> None:
        self.devices: dict[str, _Device] = {}
        self.entities: dict[str, types.SimpleNamespace] = {}
        self.signals: list = []
        self.listeners: list = []
        self.bus = types.SimpleNamespace(async_listen=lambda _event, cb: self.listeners.append(cb))
        self.loop = types.SimpleNamespace(call_soon=lambda func, *args: func(*args))
        self.config_entries = types.SimpleNamespace(
            async_entries=lambda domain: [types.SimpleNamespace(entry_id="zha-entry")] if domain == "zha" else []
        )

    # Entity registry.
    def async_get_entity_id(self, domain, _platform, unique_id):
        return next(
            (e.entity_id for e in self.entities.values() if (e.domain, e.unique_id) == (domain, unique_id)), None
        )

    def async_remove(self, entity_id):
        del self.entities[entity_id]

    # Device registry.
    def async_get(self, device_id):
        return self.devices.get(device_id)

    def pair(self, device_id: str = "dev1") -> _Device:
        self.devices[device_id] = _Device(device_id, ZHA_IEEE, "zha-entry")
        self.fire("create", device_id)
        return self.devices[device_id]

    def unpair(self, device_id: str = "dev1") -> None:
        del self.devices[device_id]
        self.fire("remove", device_id)

    def fire(self, action: str, device_id: str) -> None:
        for listener in self.listeners:
            listener(types.SimpleNamespace(data={"action": action, "device_id": device_id}))

    def add(self, entry, entities) -> None:
        for entity in entities:
            if getattr(entity, "device_info", None) or getattr(entity, "_attr_device_info", None):
                entity.device_entry.config_entries.add(entry.entry_id)
            entity_id = f"{entity.domain}.{entity._attr_unique_id}"
            assert entity_id not in self.entities, "added twice"
            self.entities[entity_id] = types.SimpleNamespace(
                entity_id=entity_id,
                domain=str(entity.domain),
                unique_id=entity._attr_unique_id,
                device_id=entity.device_entry.id,
                entity=entity,
            )

    def update(self) -> None:
        for signal in list(self.signals):
            signal()

    @property
    def keys(self) -> set[str]:
        return {e.unique_id.removeprefix(f"zha_{IEEE}_") for e in self.entities.values()}


@pytest.fixture
def glue(monkeypatch):
    home = _Home()

    class _Any(type):
        def __getattr__(cls, name):
            return name.lower()

        def __getitem__(cls, _item):
            return cls

    class Platform(enum.StrEnum):
        BINARY_SENSOR = "binary_sensor"
        BUTTON = "button"
        SENSOR = "sensor"

    def fake(name, **attrs):
        module = types.ModuleType(name)
        module.__path__ = []
        for key, item in attrs.items():
            setattr(module, key, item)
        monkeypatch.setitem(sys.modules, name, module)
        return module

    def base(name):
        return type(name, (), {})

    def constants(name):
        return _Any(name, (), {})

    entity = base("Entity")
    fake("homeassistant")
    fake("homeassistant.components")
    fake(
        "homeassistant.components.binary_sensor",
        BinarySensorDeviceClass=constants("BinarySensorDeviceClass"),
        BinarySensorEntity=type("BinarySensorEntity", (entity,), {}),
    )
    fake("homeassistant.components.button", ButtonEntity=type("ButtonEntity", (entity,), {}))
    fake(
        "homeassistant.components.sensor",
        SensorDeviceClass=constants("SensorDeviceClass"),
        SensorEntity=type("SensorEntity", (entity,), {}),
        SensorStateClass=constants("SensorStateClass"),
    )
    fake(
        "homeassistant.const",
        MAJOR_VERSION=2025,
        MINOR_VERSION=8,
        PERCENTAGE="%",
        EntityCategory=constants("EntityCategory"),
        Platform=Platform,
        UnitOfTime=constants("UnitOfTime"),
    )
    fake("homeassistant.core", Event=constants("Event"), HomeAssistant=base("HomeAssistant"), callback=lambda f: f)
    fake("homeassistant.exceptions", HomeAssistantError=type("HomeAssistantError", (Exception,), {}))
    device_registry = fake(
        "homeassistant.helpers.device_registry",
        async_get=lambda _hass: home,
        async_entries_for_config_entry=lambda reg, entry_id: [
            d for d in reg.devices.values() if entry_id in d.config_entries
        ],
        EVENT_DEVICE_REGISTRY_UPDATED="device_registry_updated",
        EventDeviceRegistryUpdatedData=dict,
        DeviceEntry=_Device,
    )
    entity_registry = fake(
        "homeassistant.helpers.entity_registry",
        async_get=lambda _hass: home,
        async_entries_for_config_entry=lambda reg, _entry_id: list(reg.entities.values()),
    )
    fake("homeassistant.helpers", device_registry=device_registry, entity_registry=entity_registry)
    fake(
        "homeassistant.helpers.dispatcher",
        async_dispatcher_connect=lambda _hass, _signal, cb: home.signals.append(cb),
    )
    fake("homeassistant.helpers.entity", Entity=entity)
    fake("homeassistant.helpers.entity_platform", AddConfigEntryEntitiesCallback=object)
    fake("homeassistant.util", dt=types.SimpleNamespace())
    package = fake("z2mt_zha", zha_sensors=rules)
    package.__path__ = [str(ROOT)]
    fake("z2mt_zha.const", SIGNAL_UPDATED="updated")
    fake("z2mt_zha.services", async_require_admin=None)
    fake("z2mt_zha.tracker", TrackerAppError=type("TrackerAppError", (Exception,), {}), Z2MTracker=object)
    spec = importlib.util.spec_from_file_location("z2mt_zha.zha_entities", ROOT / "zha_entities.py")
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, spec.name, module)
    spec.loader.exec_module(module)

    tracker = types.SimpleNamespace(available=True, data=_data(_record()))
    entry = types.SimpleNamespace(
        entry_id="shepherd-entry", domain="z2m_tracker", runtime_data=tracker, async_on_unload=lambda _undo: None
    )

    def start():
        for platform in Platform:
            module.async_setup_zha_entities(home, entry, platform, lambda new: home.add(entry, new))

    return types.SimpleNamespace(home=home, tracker=tracker, entry=entry, module=module, start=start)


def test_the_devices_owners_stay_the_same(glue):
    device = glue.home.pair()
    glue.start()
    assert glue.home.keys == {"attention", "lqi_24h", "uptime_30d"}
    assert {e.device_id for e in glue.home.entities.values()} == {"dev1"}
    glue.home.update()
    assert device.config_entries == {"zha-entry"}


def test_added_when_the_device_appears_and_removed_when_it_goes(glue):
    glue.start()
    assert glue.home.keys == set()
    glue.home.pair()
    assert "attention" in glue.home.keys
    glue.home.unpair()
    assert glue.home.entities == {}
    # The app still lists it for a minute: nothing comes back without the ZHA device.
    glue.home.update()
    assert glue.home.entities == {}
    glue.home.pair("dev2")
    assert {e.device_id for e in glue.home.entities.values()} == {"dev2"}


def test_a_device_that_starts_or_stops_needing_an_entity(glue):
    glue.home.pair()
    glue.start()
    glue.tracker.data = _data(_record(readings={"temperature": {}}))
    glue.home.update()
    assert "frozen" in glue.home.keys
    glue.tracker.data = _data(_record())
    glue.home.update()
    assert "frozen" not in glue.home.keys


def test_nothing_changes_while_the_app_is_away(glue):
    glue.home.pair()
    glue.start()
    before = set(glue.home.entities)
    glue.tracker.available, glue.tracker.data = False, {"devices": {}}
    for signal in glue.home.signals:
        signal()
    assert set(glue.home.entities) == before


def test_leftovers_from_before_a_restart_are_removed(glue):
    stale = types.SimpleNamespace(
        entity_id="sensor.old", domain="sensor", unique_id="zha_0xf00dcafe000000ff_lqi_24h", device_id=None
    )
    summary = types.SimpleNamespace(
        entity_id="sensor.z2m_device_tracker_issues", domain="sensor", unique_id="shepherd-entry_issues", device_id="s"
    )
    glue.home.entities = {stale.entity_id: stale, summary.entity_id: summary}
    glue.start()
    assert set(glue.home.entities) == {"sensor.z2m_device_tracker_issues"}


def test_an_older_home_assistant_gets_none(glue, monkeypatch):
    monkeypatch.setattr(glue.module, "MINOR_VERSION", 7)
    device = glue.home.pair()
    glue.start()
    assert glue.home.entities == {}
    assert device.config_entries == {"zha-entry"}


def test_a_state_is_written_only_when_it_changed(glue):
    glue.home.pair()
    glue.start()
    entity = next(e.entity for e in glue.home.entities.values() if e.unique_id.endswith("_attention"))
    writes = []
    entity.async_write_ha_state = lambda: writes.append(entity._attr_is_on)
    entity._refresh()
    assert writes == []
    warning = {"kind": "offline", "severity": "warning", "label": "Offline", "detail": "1 h"}
    glue.tracker.data = _data(_record(issues=[warning]))
    entity._refresh()
    entity._refresh()
    assert writes == [True]


def test_every_entity_has_a_name(glue):
    import json

    for name in ("strings.json", "translations/en.json"):
        names = json.loads((ROOT / name).read_text())["entity"]
        for key, cls in glue.module.ENTITIES.items():
            assert names[str(cls.domain)][f"zha_{key}"]["name"], (name, key)
