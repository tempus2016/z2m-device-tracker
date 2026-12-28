"""Readings of ZHA devices, from their Home Assistant entities: which entity is which reading, and its value
in the unit the checks expect. Pure functions; zha.py feeds the result to the tracker.

ZHA's own device list holds no measurements, so they come from the sensor entities. Each one becomes the key
Zigbee2MQTT uses for the same reading ("temperature", "power", "power_2"), because the checks read those.

Home Assistant hears nothing when a device reports the value it reported before (ZHA only passes on changes),
so an unchanged state says nothing about whether the device still reports. zha.py counts a value as reported
again only when ZHA has heard from the device since.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable
from typing import Any, NamedTuple

DEAD_STATES = (None, "", "unavailable", "unknown")
SWITCH_DOMAINS = ("switch", "light")
# Readings with a power, energy, current or voltage meter behind them: one per outlet on a device with several.
METERS = ("power", "energy", "current", "voltage")
# The ones that sit at 0 while the outlet is off, so they only mean something next to the switch.
LOADS = ("power", "energy", "current")
# Endpoints that get their own key on a device with several meters; the checks know power_1 to power_8.
MAX_CHANNEL = 8

# Home Assistant device class -> reading.
CLASSES = {
    "temperature": "temperature",
    "humidity": "humidity",
    "pressure": "pressure",
    "atmospheric_pressure": "pressure",
    "carbon_dioxide": "co2",
    "volatile_organic_compounds": "voc",
    "volatile_organic_compounds_parts": "voc",
    "pm25": "pm25",
    "moisture": "soil_moisture",
    "power": "power",
    "energy": "energy",
    "current": "current",
    "voltage": "voltage",
}

# reading -> unit -> how it becomes the unit Zigbee2MQTT sends. A unit not listed is left out, not guessed.
UNITS: dict[str, dict[str, Callable[[float], float]]] = {
    "temperature": {"°C": lambda v: v, "°F": lambda v: (v - 32) / 1.8, "K": lambda v: v - 273.15},
    "pressure": {
        "hPa": lambda v: v,
        "mbar": lambda v: v,
        "Pa": lambda v: v / 100,
        "kPa": lambda v: v * 10,
        "bar": lambda v: v * 1000,
        "mmHg": lambda v: v * 1.333224,
        "inHg": lambda v: v * 33.86389,
        "psi": lambda v: v * 68.94757,
    },
    "power": {"W": lambda v: v, "mW": lambda v: v / 1000, "kW": lambda v: v * 1000, "MW": lambda v: v * 1e6},
    "energy": {"kWh": lambda v: v, "Wh": lambda v: v / 1000, "MWh": lambda v: v * 1000},
    "current": {"A": lambda v: v, "mA": lambda v: v / 1000},
    "voltage": {"V": lambda v: v, "mV": lambda v: v / 1000, "kV": lambda v: v * 1000},
}

# The end of the unique ID of the entity to take when a device has several for one reading, best first.
# Electrical measurement is cluster 2820, metering 1794; an entity with no name of its own ends in the cluster.
PREFERRED = {
    "power": ("2820", "total_active_power", "1794"),
    "energy": ("summation_delivered",),
    "current": ("rms_current",),
    "voltage": ("rms_voltage",),
}
# Other phases, energy sent back and tariff counters are different quantities, never a stand-in for the reading.
OTHER_QUANTITIES = ("ph_b", "ph_c", "received", "tier")


class Reading(NamedTuple):
    ieee: str
    key: str  # "temperature", "power", "power_2"
    family: str  # "temperature", "power"
    endpoint: int


class Switch(NamedTuple):
    ieee: str
    endpoint: int


def _split(unique_id: Any) -> tuple[str, int, str]:
    """ZHA's unique ID "aa:bb:…-1-2820-rms_voltage" as (address, endpoint, the rest)."""
    address, _, rest = str(unique_id or "").partition("-")
    endpoint, _, tail = rest.partition("-")
    return address, int(endpoint) if endpoint.isdecimal() else 1, tail


def _rank(family: str, tail: str) -> int:
    wanted = PREFERRED.get(family, ())
    last = tail.rpartition("-")[2]
    return wanted.index(last) if last in wanted else len(wanted)


def find_entities(
    ieee_of: Callable[[dict, str], str | None], registry: Iterable[Any], states: Iterable[Any]
) -> tuple[dict[str, Reading], dict[str, Switch]]:
    """The entities to read: {entity id: Reading} and {entity id: Switch}.

    `ieee_of(registry entry, address in its unique ID)` names the device, or None for one to leave out.
    A device gets at most one entity per key, the same one every time. Two endpoints never share a key: a
    device that meters on several gets power_1 and power_2, and of several temperatures (or other single
    readings) only the lowest endpoint's is read."""
    classes = {
        s.get("entity_id"): (s.get("attributes") or {}).get("device_class") for s in states if isinstance(s, dict)
    }
    # (ieee, family) -> endpoint -> [(rank, unique id, entity id)]
    found: dict[tuple[str, str], dict[int, list[tuple[int, str, str]]]] = {}
    outlets: dict[tuple[str, int], list[tuple[int, str, str]]] = {}
    for entry in registry:
        # Diagnostic and settings entities (the chip's own temperature, a calibration) are no measurements.
        if not isinstance(entry, dict) or entry.get("platform") != "zha" or entry.get("entity_category"):
            continue
        entity_id = str(entry.get("entity_id"))
        if entity_id not in classes:
            continue
        address, endpoint, tail = _split(entry.get("unique_id"))
        ieee = ieee_of(entry, address)
        if not ieee:
            continue
        unique_id, domain = str(entry.get("unique_id") or ""), entity_id.split(".")[0]
        if domain in SWITCH_DOMAINS:
            outlets.setdefault((ieee, endpoint), []).append((len(unique_id), unique_id, entity_id))
        elif domain == "sensor":
            family = CLASSES.get(classes[entity_id] or "")
            if family and not any(word in tail for word in OTHER_QUANTITIES):
                spots = found.setdefault((ieee, family), {})
                spots.setdefault(endpoint, []).append((_rank(family, tail), unique_id, entity_id))
    # The endpoints each device meters on, over all its meter readings, so power_1 goes with energy_1.
    channels: dict[str, set[int]] = {}
    for (ieee, family), spots in found.items():
        if family in METERS:
            channels.setdefault(ieee, set()).update(e for e in spots if 1 <= e <= MAX_CHANNEL)
    readings = {}
    for (ieee, family), spots in found.items():
        several = family in METERS and len(channels[ieee]) > 1
        for endpoint in sorted(channels[ieee] & spots.keys()) if several else [min(spots)]:
            key = f"{family}_{endpoint}" if several else family
            readings[min(spots[endpoint])[2]] = Reading(ieee, key, family, endpoint)
    switches = {min(options)[2]: Switch(*spot) for spot, options in outlets.items()}
    return readings, switches


def value_of(reading: Reading, state: dict) -> float | None:
    """An entity state as the reading's value, in Zigbee2MQTT's unit; None when it says nothing usable."""
    raw = state.get("state")
    if raw in DEAD_STATES:
        return None
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(value):
        return None
    units = UNITS.get(reading.family)
    if units is None:
        return value
    unit = (state.get("attributes") or {}).get("unit_of_measurement")
    convert = units.get(unit)
    return round(convert(value), 4) if convert else None


def switched_on(state: dict) -> bool | None:
    return {"on": True, "off": False}.get(state.get("state"))


def payload(values: dict[Reading, float | None], switches: dict[int, bool | None]) -> dict[str, Any]:
    """One device's readings as a Zigbee2MQTT state message, each load with the state of its outlet.

    values: its readings; switches: endpoint -> on, off or not known. A load is left out while its outlet's
    state isn't known: 0 W then says nothing. A meter on an endpoint without a switch goes with all of them."""
    out: dict[str, Any] = {}
    for reading, value in values.items():
        if value is None:
            continue
        if reading.family in LOADS and switches:
            on = switches[reading.endpoint] if reading.endpoint in switches else _any_on(switches)
            if on is None:
                continue
            out["state" + reading.key[len(reading.family) :]] = "ON" if on else "OFF"
        out[reading.key] = value
    return out


def _any_on(switches: dict[int, bool | None]) -> bool | None:
    if any(switches.values()):
        return True
    return None if None in switches.values() else False
