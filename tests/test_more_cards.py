"""The mesh score, incidents and batteries due cards: what the integration sends them (pure rules
in const.py: Home Assistant isn't installed for the tests) and how the card files register them."""

from __future__ import annotations

import importlib.util
import json
import re
from pathlib import Path

REPO = Path(__file__).parent.parent
ROOT = REPO / "custom_components" / "z2m_tracker"
_spec = importlib.util.spec_from_file_location("z2m_const_more_cards", ROOT / "const.py")
const = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(const)

CARDS = (ROOT / "www" / "z2m-tracker-cards.js").read_text(encoding="utf-8")
EDITORS = (ROOT / "www" / "z2m-tracker-cards-editor.js").read_text(encoding="utf-8")
EN = json.loads((REPO / "z2m_tracker/app/www/i18n/en.json").read_text(encoding="utf-8"))
NEW = ("z2m-tracker-score-card", "z2m-tracker-incidents-card", "z2m-tracker-due-card")


def _score(**extra) -> dict:
    entry = {
        "score": 87,
        "online": 12,
        "total": 14,
        "lqi": 120,
        "backup": 9,
        "backup_of": 10,
        "problems": 0,
        "parts": {"online": 0.857, "lqi": 1.0, "backup": 0.9, "problems": 1.0},
        "week": {"date": "2026-12-01", "score": 84},
        "trend": [["2026-12-01", 84], ["2026-12-08", 87]],
    }
    return {**entry, **extra}


def test_score_names_the_part_that_costs_most():
    card = const.card_scores({"zigbee2mqtt": _score()})["zigbee2mqtt"]
    # 40 x (1 - 0.857) is more than the 2 points the backup routes cost.
    assert card["worst"] == "online"
    assert card["score"] == 87 and card["online"] == 12 and card["total"] == 14
    assert card["week"] == 84


def test_score_leaves_the_trend_and_parts_in_the_app():
    card = const.card_scores({"zigbee2mqtt": _score()})["zigbee2mqtt"]
    assert "trend" not in card and "parts" not in card


def test_full_marks_have_no_worst_part():
    full = _score(score=100, online=14, parts={"online": 1.0, "lqi": 1.0, "backup": 1.0, "problems": 0.99})
    assert const.card_scores({"zigbee2mqtt": full})["zigbee2mqtt"]["worst"] is None


def test_wifi_score_keeps_its_signal():
    wifi = _score(lqi=None, signal=-82, backup=None, backup_of=None, parts={"online": 1.0, "lqi": 0.267}, week=None)
    card = const.card_scores({"wifi": wifi})["wifi"]
    assert card["worst"] == "lqi" and card["signal"] == -82
    assert "lqi" not in card and card["week"] is None


def test_scores_that_cannot_be_read_are_left_out():
    assert const.card_scores(None) == {}
    assert const.card_scores({"a": None, "b": {"score": None}, "c": {"score": True}, "d": "x"}) == {}
    # An older app's entry without parts still gives the number.
    assert const.card_scores({"zigbee2mqtt": {"score": 70}}) == {
        "zigbee2mqtt": {"score": 70, "week": None, "worst": None}
    }


def _incident(n: int, **extra) -> dict:
    return {
        "id": f"zigbee2mqtt|2026-12-0{n}T10:00:00+00:00",
        "instance": "zigbee2mqtt",
        "start": f"2026-12-0{n}T10:00:00+00:00",
        "end": f"2026-12-0{n}T10:20:00+00:00",
        "last": f"2026-12-0{n}T10:20:00+00:00",
        "ongoing": False,
        "cause": "unknown",
        "router": None,
        "power": None,
        "network_level": False,
        "affected": 3,
        "recovered": 3,
        "devices": [{"ieee": "0xf00dcafe00000001", "name": "Sim Plug", "kinds": ["offline"], "back": True}],
        "events": [{"time": "t", "ieee": "0xf00dcafe00000001", "kind": "offline", "detail": "free text"}],
        "events_total": 1,
        **extra,
    }


def test_incident_keeps_what_where_when_and_whether_over():
    router = {"ieee": "0xf00dcafe00000002", "name": "Sim Hall Plug", "behind": 4}
    power = {"area": "Sim Kitchen", "n": 3, "seconds": 20, "back_together": True}
    first, second = const.card_incidents(
        [
            _incident(2, cause="router_offline", router=router, ongoing=True, end=None),
            _incident(1, cause="power_loss", power=power),
        ]
    )
    assert first["cause"] == "router_offline" and first["router"] == "Sim Hall Plug"
    assert first["ongoing"] is True and first["end"] is None and first["start"].startswith("2026-12-02")
    assert second["cause"] == "power_loss" and second["area"] == "Sim Kitchen"
    assert second["ongoing"] is False and second["affected"] == 3 and second["recovered"] == 3


def test_incident_device_and_event_lists_stay_in_the_app():
    [item] = const.card_incidents([_incident(1)])
    assert not {"devices", "events", "events_total", "power", "last"} & set(item)
    assert "free text" not in json.dumps(item)


def test_incidents_are_capped_and_bad_entries_skipped():
    many = [_incident(1) for _ in range(const.CARD_INCIDENTS + 5)]
    assert len(const.card_incidents(many)) == const.CARD_INCIDENTS
    assert len(const.card_incidents(many, limit=2)) == 2
    assert const.card_incidents(None) == [] and const.card_incidents(["x", None]) == []
    # A router with no name falls back to its address.
    [item] = const.card_incidents([_incident(1, router={"ieee": "0xf00dcafe00000009"})])
    assert item["router"] == "0xf00dcafe00000009"


def test_the_cards_get_scores_and_incidents_in_every_view():
    """Both go into the shared part of the payload, cut down, and the integration keeps the app's incidents."""
    websocket = (ROOT / "websocket.py").read_text(encoding="utf-8")
    shared = re.search(r"payload = \{(.*?)\n    \}", websocket, re.S).group(1)
    assert '"mesh_scores": card_scores(tracker.data.get("mesh_scores"))' in shared
    assert '"incidents": card_incidents(tracker.data.get("incidents"))' in shared
    assert '"incidents": payload.get("incidents") or []' in (ROOT / "tracker.py").read_text(encoding="utf-8")


def test_new_cards_are_registered_with_an_editor():
    for card in NEW:
        assert f'["{card}", ' in CARDS, card
        assert f'static getConfigElement() {{ return editor("{card}"); }}' in CARDS, card
        assert re.search(rf'"{card}": \w+Editor', EDITORS), card


def test_new_cards_have_a_text_for_no_data():
    for key in ("card.score.none", "card.score.missing", "card.incidents.none", "card.due.none"):
        assert EN.get(key), key
        assert f'"{key}"' in CARDS, key


def test_every_text_the_new_cards_use_is_in_english():
    used = set(re.findall(r'T\("(card\.(?:score|incidents|due)\.[a-z_.]+)"', CARDS))
    assert used and not used - set(EN), used - set(EN)
    for cause in ("z2m_down", "router_offline", "power_loss", "network_wide", "unknown"):
        assert f"card.incidents.cause.{cause}" in EN
    # The editors' labels and help lines for the new settings.
    for key in ("card.editor.network", "card.editor.network_help", "card.editor.days", "card.editor.days_help"):
        assert EN.get(key), key


def test_new_cards_are_in_the_guide():
    guide = (REPO / "docs/guide/Integration-and-Card.md").read_text(encoding="utf-8")
    for card in NEW:
        assert f"type: custom:{card}" in guide, card
