"""The four Assist tools added after the first six: incidents, map advice, mute a device and
add a battery to the shopping list.

answers.py, batteries.py and speech.py are plain Python and load as they are. intents.py needs
Home Assistant and voluptuous, which the suite doesn't install, so the few names it uses are
stood in for here."""

from __future__ import annotations

import asyncio
import importlib.util
import json
import shutil
import subprocess
import sys
import types
from datetime import datetime, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent / "custom_components" / "z2m_tracker"
NOW = datetime(2026, 12, 3, 12, 0, tzinfo=timezone.utc)
PKG = "z2mt_assist"

COORD = "0xf00dcafe00000001"
PLUG_KITCHEN = "0xf00dcafe00000002"
PLUG_HALL = "0xf00dcafe00000003"
MOTION_HALL = "0xf00dcafe00000004"
DOOR_HALL = "0xf00dcafe00000005"
BULB_LOUNGE = "0xf00dcafe00000006"


def _load(name: str):
    spec = importlib.util.spec_from_file_location(f"{PKG}.{name}", ROOT / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[f"{PKG}.{name}"] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def package(monkeypatch: pytest.MonkeyPatch):
    pkg = types.ModuleType(PKG)
    pkg.__path__ = [str(ROOT)]
    monkeypatch.setitem(sys.modules, PKG, pkg)
    yield pkg
    for name in [n for n in sys.modules if n.startswith(f"{PKG}.")]:
        sys.modules.pop(name, None)


@pytest.fixture
def speech(package):
    return _load("speech")


@pytest.fixture
def answers(speech):
    return sys.modules[f"{PKG}.answers"]


@pytest.fixture
def batteries(speech):
    return sys.modules[f"{PKG}.batteries"]


def _device(ieee: str, name: str, kind: str = "EndDevice", **extra) -> dict:
    return {
        "ieee": ieee,
        "friendly_name": name,
        "status": "active",
        "availability": "online",
        "instance": "zigbee2mqtt",
        "type": kind,
        **extra,
    }


def _data() -> dict:
    """A scanned network: the hall motion sensor hangs on the kitchen plug by a weak link while the
    hall plug hears it well; the hall door sensor has a fine link."""
    devices = [
        _device(COORD, "Coordinator", "Coordinator", routing={"neighbours": []}),
        _device(PLUG_KITCHEN, "Sim Plug Kitchen", "Router", area="Kitchen", routing={"neighbours": []}),
        _device(PLUG_HALL, "Sim Plug Hall", "Router", area="Hall", routing={"neighbours": []}),
        _device(BULB_LOUNGE, "Sim Bulb Lounge", "Router", area="Lounge", routing={"neighbours": []}),
        _device(
            MOTION_HALL,
            "Sim Motion Hall",
            area="Hall",
            routing={
                "parent": {"ieee": PLUG_KITCHEN, "lqi": 35},
                "neighbours": [{"ieee": PLUG_KITCHEN, "lqi": 35}, {"ieee": PLUG_HALL, "lqi": 120}],
            },
        ),
        _device(
            DOOR_HALL,
            "Sim Door Hall",
            area="Hall",
            routing={"parent": {"ieee": PLUG_HALL, "lqi": 140}, "neighbours": [{"ieee": PLUG_HALL, "lqi": 140}]},
        ),
    ]
    return {
        "devices": {d["ieee"]: d for d in devices},
        "issues": [],
        "single_points": {
            "zigbee2mqtt": [
                {
                    "ieee": PLUG_KITCHEN,
                    "name": "Sim Plug Kitchen",
                    "routers": [{"ieee": BULB_LOUNGE, "name": "Sim Bulb Lounge"}],
                    "devices": 2,
                    "children": 1,
                }
            ]
        },
        "router_placement": {
            "zigbee2mqtt": {
                "areas": [
                    {
                        "area": "Hall",
                        "score": 5,
                        "routers": 1,
                        "no_backup": 1,
                        "weak": 1,
                        "hopping": 0,
                        "unstable": 0,
                        "devices": [{"ieee": MOTION_HALL, "name": "Sim Motion Hall", "reasons": ["no_backup", "weak"]}],
                    }
                ],
                "no_area": 0,
            }
        },
        "incidents": [
            {
                "id": "zigbee2mqtt|2026-12-03T02:10:00+00:00",
                "instance": "zigbee2mqtt",
                "start": "2026-12-03T02:10:00+00:00",
                "end": "2026-12-03T02:40:00+00:00",
                "ongoing": False,
                "cause": "router_offline",
                "router": {"ieee": PLUG_KITCHEN, "name": "Sim Plug Kitchen"},
                "power": None,
                "affected": 3,
                "recovered": 3,
                "devices": [
                    {"ieee": PLUG_KITCHEN, "name": "Sim Plug Kitchen", "kinds": ["offline"], "back": True},
                    {"ieee": MOTION_HALL, "name": "Sim Motion Hall", "kinds": ["offline"], "back": True},
                    {"ieee": BULB_LOUNGE, "name": "Sim Bulb Lounge", "kinds": ["offline"], "back": True},
                ],
                "events": [{"time": "2026-12-03T02:10:00+00:00", "ieee": PLUG_KITCHEN, "kind": "offline"}],
                "events_total": 6,
            },
            {
                "id": "zigbee2mqtt|2026-11-20T09:00:00+00:00",
                "instance": "zigbee2mqtt",
                "start": "2026-11-20T09:00:00+00:00",
                "end": "2026-11-20T09:05:00+00:00",
                "ongoing": False,
                "cause": "z2m_down",
                "router": None,
                "power": None,
                "affected": 0,
                "recovered": 0,
                "devices": [],
                "events": [],
                "events_total": 1,
            },
        ],
    }


# ---------------------------------------------------------------- incidents


def test_incident_rows_keep_the_window_and_leave_out_ids_and_events(answers):
    rows = answers.incident_rows(_data(), 24, NOW)
    assert rows == [
        {
            "start": "2026-12-03T02:10:00+00:00",
            "end": "2026-12-03T02:40:00+00:00",
            "ongoing": False,
            "network": answers.network_label("zigbee2mqtt") or None,
            "zigbee2mqtt": True,
            "cause": "router_offline",
            "router": "Sim Plug Kitchen",
            "area": None,
            "affected": 3,
            "recovered": 3,
            "devices": ["Sim Plug Kitchen", "Sim Motion Hall", "Sim Bulb Lounge"],
        }
    ]
    assert "0xf00dcafe" not in str(rows)
    assert [r["cause"] for r in answers.incident_rows(_data(), 720, NOW)] == ["router_offline", "z2m_down"]


def test_incident_rows_keep_an_old_incident_that_is_still_going_on(answers):
    data = _data()
    data["incidents"][1].update(ongoing=True, end=None)
    assert [r["cause"] for r in answers.incident_rows(data, 1, NOW)] == ["z2m_down"]


def test_incident_rows_are_capped_and_survive_bad_entries(answers):
    data = {
        "incidents": [None, {"start": "not a time"}]
        + [
            {
                "start": f"2026-12-03T{hour:02d}:00:00+00:00",
                "cause": "unknown",
                "devices": [{"name": f"Sim Plug {n}"} for n in range(9)],
            }
            for hour in range(12)
        ]
    }
    rows = answers.incident_rows(data, 24, NOW)
    assert len(rows) == answers.MAX_INCIDENTS
    assert rows[0]["start"] > rows[-1]["start"]
    assert len(rows[0]["devices"]) == answers.MAX_INCIDENT_NAMES
    assert rows[0]["affected"] == 9


def test_incidents_speech_gives_the_time_the_devices_and_the_cause(speech):
    said = speech.incidents_speech(_data(), 24, NOW)
    assert said.startswith("1 incident in the last 24 hours. About 10 hours ago")
    assert "3 devices had problems: Sim Plug Kitchen, Sim Motion Hall and Sim Bulb Lounge." in said
    assert "Likely cause: the router Sim Plug Kitchen went offline" in said
    assert said.endswith("All are back.")
    assert "0x" not in said


def test_incidents_speech_does_not_blame_zigbee2mqtt_on_another_network(speech):
    data = _data()
    data["incidents"][1].update(instance="wifi", ongoing=True, end=None)
    said = speech.incidents_speech(data, 24, NOW)
    assert "Likely cause: the Wi-Fi network went down." in said
    assert "Zigbee2MQTT" not in said
    data["incidents"][1]["instance"] = "zigbee2mqtt_upstairs"
    assert "or Zigbee2MQTT restarted." in speech.incidents_speech(data, 24, NOW)


def test_incidents_speech_other_causes_and_nothing_found(speech):
    data = _data()
    assert speech.incidents_speech({"incidents": []}, 24, NOW) == "Shepherd saw no incidents in the last 24 hours."
    assert speech.incidents_speech(data, 2, NOW) == "Shepherd saw no incidents in the last 2 hours."
    said = speech.incidents_speech(data, 720, NOW)
    assert said.startswith("2 incidents in the last 30 days.")
    assert (
        "About 13 days ago" in said and "the network had problems. Likely cause: the network itself went down" in said
    )
    data["incidents"][0].update(cause="power_loss", power={"area": "Kitchen", "n": 3}, ongoing=True, recovered=1)
    said = speech.incidents_speech(data, 24, NOW)
    assert "Likely cause: a power cut in Kitchen. It is still going on, 2 not back yet." in said


# ---------------------------------------------------------------- map advice


def test_map_advice_names_the_better_router_for_a_weak_link(answers):
    advice = answers.map_advice(_data())
    assert advice["scanned"] is True
    assert advice["routers"] == [
        {
            "device": "Sim Motion Hall",
            "area": "Hall",
            "router": "Sim Plug Kitchen",
            "lqi": 35,
            "weak": True,
            "better_router": "Sim Plug Hall",
            "better_lqi": 120,
        }
    ]
    assert advice["single_points"] == [
        {
            "router": "Sim Plug Kitchen",
            "network": answers.network_label("zigbee2mqtt") or None,
            "routers_behind": 1,
            "devices_behind": 3,
            "routers": ["Sim Bulb Lounge"],
        }
    ]
    assert [(p["area"], p["devices"], p["no_backup"], p["weak"]) for p in advice["add_router"]] == [("Hall", 1, 1, 1)]
    assert "0xf00dcafe" not in str(advice)


def test_map_advice_wants_a_clear_gain_before_it_names_another_router(answers):
    data = _data()
    # 70 is under 80, and under 35 + 40.
    data["devices"][MOTION_HALL]["routing"]["neighbours"][1]["lqi"] = 70
    row = answers.router_advice(data)[0]
    assert row["weak"] is True and row["better_router"] is None and row["better_lqi"] is None


def test_map_advice_for_one_device(answers):
    data = _data()
    fine = answers.map_advice(data, DOOR_HALL)
    assert [(r["device"], r["router"], r["weak"]) for r in fine["routers"]] == [
        ("Sim Door Hall", "Sim Plug Hall", False)
    ]
    assert fine["single_points"] == [] and fine["add_router"] == []
    weak = answers.map_advice(data, MOTION_HALL)
    assert weak["routers"][0]["better_router"] == "Sim Plug Hall"
    # Its router is the single point of failure, and it counts towards the Hall.
    assert [p["router"] for p in weak["single_points"]] == ["Sim Plug Kitchen"]
    assert [p["area"] for p in weak["add_router"]] == ["Hall"]
    assert [p["router"] for p in answers.map_advice(data, BULB_LOUNGE)["single_points"]] == ["Sim Plug Kitchen"]


def test_map_advice_lists_are_capped(answers):
    data = _data()
    for n in range(30):
        ieee = f"0xf00dcafe000010{n:02d}"
        data["devices"][ieee] = _device(
            ieee, f"Sim Sensor {n:02d}", routing={"parent": {"ieee": PLUG_KITCHEN, "lqi": 20}, "neighbours": []}
        )
    data["router_placement"]["zigbee2mqtt"]["areas"] = [
        {"area": f"Room {n}", "score": n + 2, "devices": [{"ieee": MOTION_HALL}]} for n in range(9)
    ]
    advice = answers.map_advice(data)
    assert len(advice["routers"]) == answers.MAX_ADVICE
    assert len(advice["add_router"]) == answers.MAX_PLACES
    assert advice["add_router"][0]["area"] == "Room 8"


def test_map_advice_speech(speech):
    data = _data()
    said = speech.map_advice_speech(data)
    assert "1 device is on a weak link." in said
    assert "Sim Motion Hall connects through Sim Plug Kitchen, link quality 35, which is weak." in said
    assert "Sim Plug Hall hears it better, at 120" in said
    assert "Sim Plug Kitchen is the only path to the coordinator for 1 router and 3 battery devices." in said
    assert "Where a router would help most: Hall, for 1 device" in said
    assert "0x" not in said
    assert speech.map_advice_speech(data, DOOR_HALL) == (
        "Sim Door Hall connects through Sim Plug Hall, link quality 140. That link is fine."
    )
    assert speech.map_advice_speech(data, PLUG_HALL) == "Shepherd has no map advice for Sim Plug Hall."


def test_map_advice_speech_without_a_scan_or_without_the_device_in_it(speech):
    data = _data()
    data["devices"][DOOR_HALL].pop("routing")
    assert speech.map_advice_speech(data, DOOR_HALL) == "Sim Door Hall was not in the last routing scan."
    for record in data["devices"].values():
        record.pop("routing", None)
    assert speech.map_advice_speech(data) == speech.NO_SCAN
    assert speech.map_advice_speech({"devices": {}}) == speech.NO_SCAN


def test_map_advice_speech_with_nothing_to_say(speech):
    data = _data()
    data["devices"][MOTION_HALL]["routing"]["parent"]["lqi"] = 150
    data["single_points"] = {}
    data["router_placement"] = {}
    assert speech.map_advice_speech(data) == "The map has no advice: every device has a reasonable link."


# ---------------------------------------------------------------- shopping extras


def test_add_extra_takes_the_spelling_in_use_and_adds_up(batteries):
    extras: dict[str, int] = {}
    known = batteries.known_battery_types({"battery_shopping": [{"type": "CR2032"}], "battery_stock": {"AAA": 4}})
    assert known == ["CR2032", "AAA"]
    assert batteries.add_extra(extras, " cr2032 ", 2, known) == ("CR2032", 2)
    assert batteries.add_extra(extras, "CR2032", 3, known) == ("CR2032", 5)
    assert batteries.add_extra(extras, "lr44 / ag13", 1, known) == ("lr44 / ag13", 1)
    assert batteries.add_extra(extras, "LR44 / AG13", 1, known) == ("lr44 / ag13", 2)
    assert extras == {"CR2032": 5, "lr44 / ag13": 2}


@pytest.mark.parametrize("bad", ["", "   ", "x" * 41, "[link](http://x)", "<b>AA</b>", "AA\nBB!", None, "-AA"])
def test_add_extra_refuses_what_is_not_a_battery_type(batteries, bad):
    extras: dict[str, int] = {}
    with pytest.raises(ValueError, match="not a battery type"):
        batteries.add_extra(extras, bad, 1, [])
    assert extras == {}


@pytest.mark.parametrize("bad", [0, -1, 100, 1.5, "2", True, None])
def test_add_extra_refuses_a_count_out_of_range(batteries, bad):
    extras: dict[str, int] = {}
    with pytest.raises(ValueError, match="from 1 to 99"):
        batteries.add_extra(extras, "AA", bad, [])
    assert extras == {}


def test_add_extra_limits_the_list(batteries):
    extras = {f"Type {n}": 1 for n in range(batteries.MAX_EXTRA_TYPES)}
    with pytest.raises(ValueError, match="already has 20"):
        batteries.add_extra(extras, "AA", 1, [])
    extras = {"AA": 950}
    with pytest.raises(ValueError, match="more than 999"):
        batteries.add_extra(extras, "AA", 50, [])
    assert extras == {"AA": 950}
    assert batteries.add_extra(extras, "AA", 49, []) == ("AA", 999)


def test_clean_extras_drops_anything_odd_from_the_stored_file(batteries):
    assert batteries.clean_extras(None) == {}
    assert batteries.clean_extras(["AA"]) == {}
    stored = {"AA": 2, "CR2032": 0, "<x>": 1, "AAA": "3", "C": True, "D": 1000, 5: 1}
    assert batteries.clean_extras(stored) == {"AA": 2}
    assert len(batteries.clean_extras({f"Type {n}": 1 for n in range(40)})) == batteries.MAX_EXTRA_TYPES


def test_change_speech(speech):
    assert speech.muted_speech("Sim Plug Hall", 24) == (
        "OK, Sim Plug Hall is muted for 24 hours. Shepherd will not flag its problems until then."
    )
    assert "for 1 hour." in speech.muted_speech("Sim Plug Hall", 1)
    assert "for 3 days." in speech.muted_speech("Sim Plug Hall", 72)
    assert "for 50 hours." in speech.muted_speech("Sim Plug Hall", 50)
    assert speech.battery_added_speech("CR2032", 2, 2) == "OK, I added 2 CR2032 to the battery list."
    assert speech.battery_added_speech("CR2032", 2, 5) == "OK, I added 2 CR2032 to the battery list. That makes 5."


# ---------------------------------------------------------------- intents.py, with stand-ins


class _Invalid(Exception):
    pass


class _Marker(str):
    """vol.Optional / vol.Required: the key itself, with its description kept."""

    def __new__(cls, key, description=None, default=None):
        marker = super().__new__(cls, key)
        marker.description = description
        return marker


class _Range:
    def __init__(self, min=None, max=None):  # noqa: A002
        self.min, self.max = min, max

    def __call__(self, value):
        if (self.min is not None and value < self.min) or (self.max is not None and value > self.max):
            raise _Invalid(f"{value} is out of range")
        return value


class _Length(_Range):
    def __call__(self, value):
        super().__call__(len(value))
        return value


def _all(*checks):
    def run(value):
        for check in checks:
            value = check(value)
        return value

    return run


def _coerce(kind):
    def run(value):
        try:
            return kind(value)
        except (TypeError, ValueError) as err:
            raise _Invalid(str(err)) from err

    return run


class _Unauthorized(Exception):
    pass


class _HomeAssistantError(Exception):
    pass


class _Context:
    def __init__(self, user_id=None):
        self.user_id = user_id


class _Services:
    def __init__(self, error: Exception | None = None):
        self.calls: list[tuple] = []
        self.error = error

    async def async_call(self, domain, service, data, blocking=False, context=None):
        self.calls.append((domain, service, data, blocking, context.user_id))
        if self.error:
            raise self.error


class _Tracker:
    def __init__(self, data: dict, batteries):
        self.data = data
        self.available = True
        self.shopping_extras: dict[str, int] = {}
        self._batteries = batteries

    async def async_add_shopping_extra(self, battery_type, count):
        known = self._batteries.known_battery_types(self.data)
        return self._batteries.add_extra(self.shopping_extras, battery_type, count, known)


ADMIN, GUEST = "sim-admin", "sim-guest"


@pytest.fixture
def intents(monkeypatch: pytest.MonkeyPatch, speech):
    def module(name: str, **names) -> types.ModuleType:
        mod = types.ModuleType(name)
        mod.__dict__.update(names)
        monkeypatch.setitem(sys.modules, name, mod)
        return mod

    module(
        "voluptuous",
        Optional=_Marker,
        Required=_Marker,
        All=_all,
        Coerce=_coerce,
        Range=_Range,
        Length=_Length,
        Invalid=_Invalid,
    )
    intent = module(
        "homeassistant.helpers.intent",
        IntentHandler=object,
        Intent=object,
        IntentResponse=object,
        IntentResponseType=None,
    )
    cv = module("homeassistant.helpers.config_validation", string=str)
    module("homeassistant")
    module("homeassistant.core", HomeAssistant=object, Context=_Context, callback=lambda f: f)
    module("homeassistant.exceptions", HomeAssistantError=_HomeAssistantError, Unauthorized=_Unauthorized)
    module("homeassistant.helpers", intent=intent, config_validation=cv)

    async def require_admin(hass, user_id):
        if user_id not in (None, ADMIN):
            raise _Unauthorized

    module(f"{PKG}.services", async_require_admin=require_admin)
    module(f"{PKG}.tracker", TrackerAppError=type("TrackerAppError", (Exception,), {}), Z2MTracker=object)
    return _load("intents")


def _hass(intents, batteries, services: _Services | None = None):
    tracker = _Tracker(_data(), batteries)
    hass = types.SimpleNamespace(data={intents.DOMAIN: tracker}, services=services or _Services())
    return hass, tracker


def _ask(intents, hass, intent_type, device=None, user=ADMIN, **slots) -> str:
    return asyncio.run(intents.async_answer(hass, intent_type, device, user, slots))


def test_every_intent_has_a_title_and_the_changing_ones_say_to_confirm(intents, speech):
    names = {getattr(speech, name) for name in dir(speech) if name.startswith("INTENT_")}
    assert set(intents.INTENTS) == names
    assert set(intents.SLOTS) <= names
    for name in (speech.INTENT_MUTE_DEVICE, speech.INTENT_ADD_BATTERY):
        assert name in intents.CHANGE_INTENTS
        description = intents.INTENTS[name][1]
        assert "only call it after they have confirmed" in description
        assert "Never guess" in description
    assert speech.INTENT_INCIDENTS not in intents.CHANGE_INTENTS
    assert speech.INTENT_MAP_ADVICE not in intents.CHANGE_INTENTS


def test_slot_limits(intents, speech):
    def check(intent_type: str, slot: str):
        return next(v for k, v in intents.SLOTS[intent_type].items() if k == slot)

    hours = check(speech.INTENT_MUTE_DEVICE, "hours")
    assert hours("12") == 12 and hours(720) == 720
    for bad in (0, 721, -5, "soon"):
        with pytest.raises(_Invalid):
            hours(bad)
    count = check(speech.INTENT_ADD_BATTERY, "count")
    assert count(99) == 99
    for bad in (0, 100):
        with pytest.raises(_Invalid):
            count(bad)
    with pytest.raises(_Invalid):
        check(speech.INTENT_ADD_BATTERY, "battery_type")("x" * 41)
    with pytest.raises(_Invalid):
        check(speech.INTENT_INCIDENTS, "hours")(721)


def test_read_only_answers_through_the_intents(intents, speech, batteries):
    hass, _tracker = _hass(intents, batteries)
    assert _ask(intents, hass, speech.INTENT_INCIDENTS, hours=2).startswith("Shepherd saw no incidents in the last 2")
    assert "weak link" in _ask(intents, hass, speech.INTENT_MAP_ADVICE)
    assert _ask(intents, hass, speech.INTENT_MAP_ADVICE, "door hall").endswith("That link is fine.")
    assert _ask(intents, hass, speech.INTENT_MAP_ADVICE, "sim plug") == (
        "More than one device matches sim plug: Sim Plug Hall or Sim Plug Kitchen. Which one?"
    )
    assert hass.services.calls == []


def test_mute_goes_through_the_action_with_the_user_and_the_time(intents, speech, batteries):
    hass, _tracker = _hass(intents, batteries)
    said = _ask(intents, hass, speech.INTENT_MUTE_DEVICE, "the motion hall", hours=48)
    assert said == "OK, Sim Motion Hall is muted for 2 days. Shepherd will not flag its problems until then."
    assert hass.services.calls == [
        ("z2m_tracker", "mute_device", {"ieee": MOTION_HALL, "duration": {"hours": 48}}, True, ADMIN)
    ]


def test_mute_never_guesses_the_device_or_the_time(intents, speech, batteries):
    hass, _tracker = _hass(intents, batteries)
    assert _ask(intents, hass, speech.INTENT_MUTE_DEVICE, "sim plug", hours=2) == (
        "More than one device matches sim plug: Sim Plug Hall or Sim Plug Kitchen. Which one?"
    )
    assert _ask(intents, hass, speech.INTENT_MUTE_DEVICE, "garage plug", hours=2).startswith(
        "Shepherd has no device called garage plug."
    )
    assert _ask(intents, hass, speech.INTENT_MUTE_DEVICE, None, hours=2) == speech.NO_DEVICE_NAME
    assert _ask(intents, hass, speech.INTENT_MUTE_DEVICE, "motion hall") == speech.NO_MUTE_TIME
    assert hass.services.calls == []


def test_mute_reports_a_refusal_or_a_failure(intents, speech, batteries):
    hass, _tracker = _hass(intents, batteries, _Services(_Unauthorized()))
    assert _ask(intents, hass, speech.INTENT_MUTE_DEVICE, "motion hall", GUEST, hours=2) == speech.MUTE_ADMIN_ONLY
    assert hass.services.calls[0][4] == GUEST
    hass, _tracker = _hass(intents, batteries, _Services(_HomeAssistantError("Shepherd app error: timed out.")))
    assert _ask(intents, hass, speech.INTENT_MUTE_DEVICE, "motion hall", hours=2) == (
        "Shepherd couldn't mute Sim Motion Hall: Shepherd app error: timed out."
    )


def test_add_battery(intents, speech, batteries):
    hass, tracker = _hass(intents, batteries)
    tracker.data["battery_stock"] = {"CR2032": 1}
    assert _ask(intents, hass, speech.INTENT_ADD_BATTERY, battery_type="cr2032", count=2) == (
        "OK, I added 2 CR2032 to the battery list."
    )
    assert _ask(intents, hass, speech.INTENT_ADD_BATTERY, battery_type="CR2032") == (
        "OK, I added 1 CR2032 to the battery list. That makes 3."
    )
    assert tracker.shopping_extras == {"CR2032": 3}
    # A voice satellite has no user, like an automation.
    assert _ask(intents, hass, speech.INTENT_ADD_BATTERY, None, None, battery_type="AAA").startswith(
        "OK, I added 1 AAA"
    )


def test_add_battery_refusals_change_nothing(intents, speech, batteries):
    hass, tracker = _hass(intents, batteries)
    assert _ask(intents, hass, speech.INTENT_ADD_BATTERY) == speech.NO_BATTERY_TYPE
    assert _ask(intents, hass, speech.INTENT_ADD_BATTERY, battery_type="  ") == speech.NO_BATTERY_TYPE
    assert _ask(intents, hass, speech.INTENT_ADD_BATTERY, None, GUEST, battery_type="AA") == (
        speech.ADD_BATTERY_ADMIN_ONLY
    )
    assert "not a battery type" in _ask(intents, hass, speech.INTENT_ADD_BATTERY, battery_type="<script>")
    hass.data["z2m_tracker_platforms"] = ["sensor", "binary_sensor"]
    assert _ask(intents, hass, speech.INTENT_ADD_BATTERY, battery_type="AA") == speech.NO_BATTERY_LIST
    assert tracker.shopping_extras == {}


def test_not_loaded_or_unreachable(intents, speech, batteries):
    hass, tracker = _hass(intents, batteries)
    tracker.available = False
    assert _ask(intents, hass, speech.INTENT_MUTE_DEVICE, "motion hall", hours=2) == speech.APP_UNREACHABLE
    hass.data.clear()
    assert _ask(intents, hass, speech.INTENT_ADD_BATTERY, battery_type="AA") == speech.NOT_LOADED
    assert hass.services.calls == []


def test_sidebar_names_the_network_when_one_that_is_not_zigbee2mqtt_goes_down():
    """The Incidents view keeps "Zigbee2MQTT or coordinator down" for Zigbee2MQTT networks only."""
    root = Path(__file__).resolve().parents[1] / "z2m_tracker" / "app" / "www"
    script = (root / "js" / "activity.js").read_text(encoding="utf-8")
    core = (root / "js" / "core.js").read_text(encoding="utf-8")
    nets = [x for x in core.splitlines() if x.startswith(("  const HUBS = ", "  const OTHER_NETS = "))]
    start = script.index("  const incidentCause")
    code = "\n".join(nets) + script[start : script.index("\n", script.index('"unknown"}`);', start))]
    assert json.loads((root / "i18n" / "en.json").read_text(encoding="utf-8"))["incident.cause.network_down"]
    harness = (
        "const th = (key, vars) => key + (vars ? JSON.stringify(vars) : ''); const esc = (x) => x;"
        "const netLabel = (x) => x.toUpperCase();" + code + ";"
        "console.log(JSON.stringify(['wifi', 'zha', 'hue', 'zigbee2mqtt', 'zigbee2mqtt_upstairs']"
        ".map((instance) => incidentCause({ cause: 'z2m_down', instance }))))"
    )
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not installed")
    out = json.loads(subprocess.run([node, "-e", harness], capture_output=True, text=True, check=True).stdout)
    assert out == [
        'incident.cause.network_down{"network":"WIFI"}',
        'incident.cause.network_down{"network":"ZHA"}',
        'incident.cause.network_down{"network":"HUE"}',
        "incident.cause.z2m_down",
        "incident.cause.z2m_down",
    ]
