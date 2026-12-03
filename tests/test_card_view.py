"""The cards' view of the data and the changes sent to an open dashboard (pure rules in const.py:
Home Assistant isn't installed for the tests)."""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path

ROOT = Path(__file__).parent.parent / "custom_components" / "z2m_tracker"
_spec = importlib.util.spec_from_file_location("z2m_const", ROOT / "const.py")
const = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(const)


def _device(ieee: str, **extra) -> dict:
    return {"ieee": ieee, "friendly_name": f"Sim {ieee[-2:]}", "status": "active", "availability": "online", **extra}


def test_card_device_keeps_only_what_cards_draw():
    record = _device(
        "0xf00dcafe00000001",
        battery=61,
        note="spare key under the mat",
        asset={"serial": "S1"},
        readings={"temperature": [1, 2, 3]},
        metrics={"battery_estimate_days": 40.5, "messages_24h": 900},
    )
    item = const.card_device(record)
    assert item["battery"] == 61
    assert item["metrics"] == {"battery_estimate_days": 40.5}
    assert not {"note", "asset", "readings"} & set(item)


def test_card_device_has_no_admin_only_field():
    """The cards' view goes to every user, so none of the admin-only fields may be in it."""
    source = (ROOT / "websocket.py").read_text()
    private = re.search(r"PRIVATE_FIELDS = \(([^)]*)\)", source).group(1)
    assert not set(re.findall(r'"(\w+)"', private)) & set(const.CARD_FIELDS)


def test_every_field_the_cards_read_is_in_the_view():
    """A device field a card reads (`d.something`) must be in CARD_FIELDS, or the card draws a blank."""
    fields: set[str] = set()
    for name in ("z2m-tracker-card.js", "z2m-tracker-cards.js", "z2m-tracker-cards-editor.js"):
        fields |= set(re.findall(r"\b(?:d|x\.d)\.([a-z_0-9]+)", (ROOT / "www" / name).read_text()))
    not_device_fields = {"get", "length", "slice", "js", "metrics"}
    # Translation keys start "card.", and their parts match the pattern too.
    words = {
        "summary",
        "community",
        "more",
        "editor",
        "unreachable",
        "nothing",
        "loading",
        "battery",
        "network",
        "health",
    }
    missing = fields - set(const.CARD_FIELDS) - not_device_fields - (words - set(const.CARD_FIELDS))
    assert not missing, missing


def test_nothing_changed_sends_nothing():
    data = {"devices": [_device("0xf00dcafe00000001")], "networks": [{"topic": "zigbee2mqtt"}]}
    same = {"devices": [_device("0xf00dcafe00000001")], "networks": [{"topic": "zigbee2mqtt"}]}
    assert const.view_changes(data, same) is None


def test_only_the_changed_device_is_sent():
    old = {
        "devices": [_device("0xf00dcafe00000001", battery=62), _device("0xf00dcafe00000002", battery=90)],
        "networks": [],
    }
    new = {
        "devices": [_device("0xf00dcafe00000001", battery=61), _device("0xf00dcafe00000002", battery=90)],
        "networks": [],
    }
    assert const.view_changes(old, new) == {
        "devices": [_device("0xf00dcafe00000001", battery=61)],
        "removed": [],
        "rest": {},
    }


def test_new_and_removed_devices_and_other_parts():
    old = {"devices": [_device("0xf00dcafe00000001")], "networks": [{"state": "online"}], "panel": "/app/x"}
    new = {"devices": [_device("0xf00dcafe00000003")], "networks": [{"state": "offline"}], "panel": "/app/x"}
    assert const.view_changes(old, new) == {
        "devices": [_device("0xf00dcafe00000003")],
        "removed": ["0xf00dcafe00000001"],
        "rest": {"networks": [{"state": "offline"}]},
    }


def test_card_detail_carries_what_the_device_card_adds():
    record = {
        "ieee": "0x01",
        "vendor": "SimWorks",
        "model": "SW-1",
        "kind": "Motion",
        "power_source": "Battery",
        "lqi": 140,
        "last_seen": "2026-12-03T10:00:00+00:00",
        "note": "behind the sofa",
        "asset": {"serial": "X1"},
        "metrics": {"battery_spark": [[1, 90], [2, 80]], "lqi_spark": [[1, 140]], "lqi_24h": 139},
    }
    events = [{"ieee": "0x01", "kind": str(n), "time": f"t{n}", "detail": "free text"} for n in range(6)]
    events.insert(3, {"ieee": "0x02", "kind": "other", "time": "x"})
    detail = const.card_detail(record, events)
    assert detail["vendor"] == "SimWorks" and detail["lqi"] == 140 and detail["kind"] == "Motion"
    assert detail["battery_spark"] == [[1, 90], [2, 80]] and detail["lqi_spark"] == [[1, 140]]
    # Newest first, this device only, and no free text.
    assert detail["events"] == [{"time": f"t{n}", "kind": str(n)} for n in (5, 4, 3, 2)]
    assert "note" not in detail and "asset" not in detail and "metrics" not in detail


def test_card_detail_of_a_bare_record():
    detail = const.card_detail({"ieee": "0x01"}, [])
    assert detail["battery_spark"] == [] and detail["lqi_spark"] == [] and detail["events"] == []
    assert detail["lqi"] is None and detail["last_seen"] is None


def test_editors_are_not_in_the_file_every_dashboard_loads():
    """The editors' file is fetched on the first edit; the cards' file must not carry or need them."""
    www = ROOT / "www"
    cards = (www / "z2m-tracker-cards.js").read_text()
    editors = (www / "z2m-tracker-cards-editor.js").read_text()
    assert "ha-form" not in cards and "ha-form" in editors
    types = set(re.findall(r'\["(z2m-tracker-[a-z]+-card)", ', cards))
    assert types and types == set(re.findall(r'"(z2m-tracker-[a-z]+-card)": \w+Editor', editors))
    # Every card hands out its editor through the loader.
    assert cards.count("static getConfigElement() { return editor(") == len(types)
    assert "/z2m_tracker/z2m-tracker-cards-editor.js" in cards and const.URL_BASE == "/z2m_tracker"
