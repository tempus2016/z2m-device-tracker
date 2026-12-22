"""The floor plan card: what the integration sends it (pure rules in const.py: Home Assistant isn't
installed for the tests), the view that hands the image to the browser, and how the card files
register it."""

from __future__ import annotations

import importlib.util
import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).parent.parent
ROOT = REPO / "custom_components" / "z2m_tracker"
_spec = importlib.util.spec_from_file_location("z2m_const_floorplan_card", ROOT / "const.py")
const = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(const)

sys.path.insert(0, str(REPO / "z2m_tracker" / "app"))
import floorplan  # noqa: E402

CARDS = (ROOT / "www" / "z2m-tracker-cards.js").read_text(encoding="utf-8")
EDITORS = (ROOT / "www" / "z2m-tracker-cards-editor.js").read_text(encoding="utf-8")
VIEW = (ROOT / "floorplan.py").read_text(encoding="utf-8")
EN = json.loads((REPO / "z2m_tracker/app/www/i18n/en.json").read_text(encoding="utf-8"))
CARD = "z2m-tracker-floorplan-card"

A, B, C = "0xf00dcafe00000001", "0xf00dcafe00000002", "0xf00dcafe00000003"
DEVICES = {A: {"ieee": A}, B: {"ieee": B, "frozen": True}}


def _plan(**extra) -> dict:
    floor = {"id": "ground", "name": "Sim ground floor", "image": 3, "positions": {A: [0.25, 0.5]}, "weak_spots": []}
    return {"floors": [{**floor, **extra}], "max_floors": 10, "max_image_bytes": 5_000_000}


def test_a_floor_keeps_its_name_revision_and_positions():
    assert const.card_floorplans(_plan(), DEVICES) == [
        {"id": "ground", "name": "Sim ground floor", "image": 3, "positions": {A: [0.25, 0.5]}}
    ]


def test_the_app_payload_shape_is_the_one_the_card_rule_reads():
    """floorplan_payload (the app) gives each floor the keys card_floorplans (the integration) reads."""
    source = (REPO / "z2m_tracker/app/floorplan.py").read_text(encoding="utf-8")
    payload = source[source.index("def floorplan_payload") : source.index("def floorplan_timeline")]
    for key in (
        '"id": floor["id"]',
        '"name": floor["name"]',
        '"image": floor["image"]["rev"]',
        '"positions": positions',
    ):
        assert key in payload, key
    assert '"floorplan": payload.get("floorplan") or {}' in (ROOT / "tracker.py").read_text(encoding="utf-8")


def test_frozen_and_unknown_devices_are_left_off_the_plan():
    plan = _plan(positions={A: [0.1, 0.2], B: [0.3, 0.4], C: [0.5, 0.6]})
    assert const.card_floorplans(plan, DEVICES)[0]["positions"] == {A: [0.1, 0.2]}


def test_positions_outside_the_image_or_unreadable_are_dropped():
    devices = {ieee: {"ieee": ieee} for ieee in (A, B, C, "d", "e")}
    plan = _plan(positions={A: [1.2, 0.5], B: [0.5], C: "x", "d": [True, 0.5], "e": [0, 1]})
    assert const.card_floorplans(plan, devices)[0]["positions"] == {"e": [0, 1]}


def test_a_floor_without_an_image_has_no_revision():
    assert const.card_floorplans(_plan(image=None), DEVICES)[0]["image"] is None
    assert const.card_floorplans(_plan(image=True), DEVICES)[0]["image"] is None


def test_plans_that_cannot_be_read_are_left_out():
    assert const.card_floorplans(None, DEVICES) == []
    assert const.card_floorplans({}, DEVICES) == []
    assert const.card_floorplans({"floors": "x"}, DEVICES) == []
    bad = [None, {"id": "../etc", "name": "x"}, {"id": "UPPER", "name": "x"}, {"id": "ok1"}, {"id": 5, "name": "x"}]
    assert const.card_floorplans({"floors": bad}, DEVICES) == []
    # A floor with no positions yet is still a plan to pick.
    assert const.card_floorplans({"floors": [{"id": "attic", "name": "Sim attic"}]}, DEVICES) == [
        {"id": "attic", "name": "Sim attic", "image": None, "positions": {}}
    ]


def test_revision_of_a_floor_image():
    assert const.floorplan_revision(_plan(), "ground") == 3
    assert const.floorplan_revision(_plan(image=None), "ground") is None
    assert const.floorplan_revision(_plan(), "attic") is None
    assert const.floorplan_revision(None, "ground") is None


def test_floor_id_rule_is_the_apps():
    assert const.FLOOR_ID_RE.pattern == floorplan.FLOOR_ID.pattern
    assert const.FLOORPLAN_MAX_BYTES == floorplan.MAX_IMAGE_BYTES
    for bad in ("", "a/b", "..", "a b", "A", "a" * 33, "abc\n"):
        assert not const.FLOOR_ID_RE.match(bad), bad


def test_image_type_comes_from_the_bytes():
    png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 8
    jpg = b"\xff\xd8\xff\xe0" + b"\x00" * 8
    webp = b"RIFF\x00\x00\x00\x00WEBPVP8 "
    assert const.image_content_type(png) == "image/png"
    assert const.image_content_type(jpg) == "image/jpeg"
    assert const.image_content_type(webp) == "image/webp"
    for data in (
        b"",
        b"<svg xmlns='http://www.w3.org/2000/svg'/>",
        b"<html>",
        b'{"error": "x"}',
        b"RIFF\x00\x00\x00\x00WAVE",
    ):
        assert const.image_content_type(data) is None
    # The same answer as the app gives for what it stores.
    for data in (png, jpg, webp):
        assert const.image_content_type(data) == floorplan.CONTENT_TYPES[floorplan.image_type(data)]


def test_etag_match():
    etag = '"ground-3"'
    assert const.etag_matches('"ground-3"', etag)
    assert const.etag_matches('W/"ground-3"', etag)
    assert const.etag_matches('"other-1", "ground-3"', etag)
    assert const.etag_matches("*", etag)
    assert not const.etag_matches('"ground-2"', etag)
    assert not const.etag_matches(None, etag) and not const.etag_matches("", etag)


def test_the_cards_get_the_plans_in_every_view():
    websocket = (ROOT / "websocket.py").read_text(encoding="utf-8")
    shared = re.search(r"payload = \{(.*?)\n    \}", websocket, re.S).group(1)
    assert '"floorplans": card_floorplans(tracker.data.get("floorplan"), tracker.data["devices"])' in shared


def test_the_image_view_needs_a_sign_in_and_hides_the_app():
    assert "requires_auth = True" in VIEW
    assert const.FLOORPLAN_URL == "/api/z2m_tracker/floorplan/{floor_id}"
    assert "hass.http.register_view(Z2MTrackerFloorplanView())" in (ROOT / "__init__.py").read_text(encoding="utf-8")
    # The browser asks Home Assistant: the app's address and token are in neither card file.
    for source in (CARDS, EDITORS):
        assert "app_url" not in source and "/api/floorplan/image" not in source
    assert "/api/z2m_tracker/floorplan/" in CARDS
    # What the browser is told the bytes are comes from the bytes, and nothing in them may run.
    assert "image_content_type(data)" in VIEW and "nosniff" in VIEW and "sandbox" in VIEW


def test_the_card_is_registered_with_an_editor():
    assert f'["{CARD}", ' in CARDS
    assert f'static getConfigElement() {{ return editor("{CARD}"); }}' in CARDS
    assert re.search(rf'"{CARD}": \w+Editor', EDITORS)
    for option in ("plan", "show_legend", "show_names", "only_problems"):
        assert f'name: "{option}"' in EDITORS, option
        assert EN.get(f"card.editor.{option}"), option


def test_every_text_the_card_uses_is_in_english():
    used = set(re.findall(r'"(card\.floorplan\.[a-z_.]+)"', CARDS))
    assert used and not used - set(EN), used - set(EN)
    for key in ("none", "missing", "no_image", "image_failed", "empty"):
        assert f"card.floorplan.{key}" in used, key


def test_the_card_is_in_the_guide():
    for page in ("Integration-and-Card.md", "Floor-Plans.md"):
        assert f"type: custom:{CARD}" in (REPO / "docs/guide" / page).read_text(encoding="utf-8"), page
