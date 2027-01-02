"""Devices on a floor plan: image checks, floors, positions, replace, forget, backup, weak spots."""

from __future__ import annotations

import ast
import base64
import json
import os
import stat
from pathlib import Path

import floorplan
import pytest
from conftest import PLUG, ROUTER_A, SENSOR, send, z2m_device

ROOT = Path(__file__).resolve().parent.parent
NEW = "0x00158d0000700001"

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 24
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 24
WEBP = b"RIFF\x24\x00\x00\x00WEBPVP8 " + b"\x00" * 16
SVG = b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'


def b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def floor_with_image(tracker, name: str = "Ground", image: bytes = PNG) -> str:
    floor, error = tracker.floorplan_save_floor({"name": name})
    assert error is None
    assert tracker.floorplan_set_image(floor["id"], b64(image)) is None
    return floor["id"]


def devices(tracker) -> None:
    send(
        tracker,
        "bridge/devices",
        [z2m_device(SENSOR, "Hall sensor"), z2m_device(PLUG, "Plug", "Router"), z2m_device(ROUTER_A, "Lamp", "Router")],
    )


def positions(tracker) -> dict:
    return {f["name"]: f["positions"] for f in tracker.floorplan_payload(0)["floors"]}


# ------------------------------------------------------------------ images
def test_the_type_comes_from_the_first_bytes():
    assert floorplan.image_type(PNG) == "png"
    assert floorplan.image_type(JPEG) == "jpg"
    assert floorplan.image_type(WEBP) == "webp"
    for other in (SVG, b"GIF89a" + b"\x00" * 20, b"just some text", b"", b"RIFF\x00\x00\x00\x00WAVEfmt "):
        assert floorplan.image_type(other) is None


def test_an_svg_and_a_renamed_text_file_are_refused(tracker, data_dir):
    floor, _ = tracker.floorplan_save_floor({"name": "Ground"})
    for data in (SVG, b"plan.png\nthis is a text file called .png", b"<html><script>alert(1)</script></html>"):
        assert tracker.floorplan_set_image(floor["id"], b64(data)) == "Use a PNG, JPEG or WebP image"
    assert tracker.floorplan_image(floor["id"]) is None
    assert not (data_dir / "floorplans").exists()


def test_an_image_over_the_size_limit_is_refused(tracker, monkeypatch):
    floor, _ = tracker.floorplan_save_floor({"name": "Ground"})
    monkeypatch.setattr(floorplan, "MAX_IMAGE_BYTES", 64)
    assert "too large" in tracker.floorplan_set_image(floor["id"], b64(PNG + b"\x00" * 64))
    assert tracker.floorplan_set_image(floor["id"], b64(PNG)) is None


def test_what_is_not_base64_is_refused(tracker):
    floor, _ = tracker.floorplan_save_floor({"name": "Ground"})
    for raw in (None, "", 12, ["x"], "not base64 !!", "data:image/png;base64," + b64(PNG)):
        assert tracker.floorplan_set_image(floor["id"], raw) is not None
    assert tracker.floorplan_set_image("nofloor", b64(PNG)) == "Unknown floor"


def test_the_file_name_is_the_floor_id_and_the_found_type(tracker, data_dir):
    old = os.umask(0o022)
    try:
        fid = floor_with_image(tracker, "../../etc/passwd", JPEG)
    finally:
        os.umask(old)
    files = list((data_dir / "floorplans").iterdir())
    assert [p.name for p in files] == [f"{fid}.jpg"]
    assert stat.S_IMODE(files[0].stat().st_mode) == 0o600
    assert tracker.floorplan_image(fid) == (JPEG, "image/jpeg")
    # A new image of another type replaces the old file.
    assert tracker.floorplan_set_image(fid, b64(WEBP)) is None
    assert [p.name for p in (data_dir / "floorplans").iterdir()] == [f"{fid}.webp"]
    assert tracker.floorplan_image(fid) == (WEBP, "image/webp")
    assert tracker.floorplan_payload(0)["floors"][0]["image"] == 2


def test_a_path_is_never_a_floor_id(tracker, data_dir):
    floor_with_image(tracker)
    (data_dir / "secret.png").write_bytes(PNG)
    for bad in ("../secret", "..%2Fsecret", "/etc/passwd", "", None, 5, "A" * 40):
        assert tracker.floorplan_image(bad) is None
        assert tracker.floorplan_set_image(bad, b64(PNG)) == "Unknown floor"


def test_a_file_changed_on_disk_to_something_else_is_not_served(tracker, data_dir):
    fid = floor_with_image(tracker)
    (data_dir / "floorplans" / f"{fid}.png").write_bytes(SVG)
    assert tracker.floorplan_image(fid) is None


# ------------------------------------------------------------------ floors
def test_add_rename_and_delete_a_floor(tracker, data_dir):
    devices(tracker)
    fid = floor_with_image(tracker)
    assert tracker.floorplan_place(fid, SENSOR, 0.25, 0.5) is None
    renamed, error = tracker.floorplan_save_floor({"id": fid, "name": "  Ground   floor "})
    assert error is None and renamed == {"id": fid, "name": "Ground floor"}
    assert positions(tracker) == {"Ground floor": {SENSOR: [0.25, 0.5]}}
    assert tracker.floorplan_save_floor({"id": "nope", "name": "X"}) == (None, "Unknown floor")
    assert tracker.floorplan_save_floor({"name": "   "}) == (None, "Give the floor a name")
    assert tracker.floorplan_save_floor({"name": "ground FLOOR"})[1] == "A floor with that name already exists"
    assert tracker.floorplan_remove_floor(fid) is True
    assert tracker.floorplan_remove_floor(fid) is False
    assert tracker.floorplan_payload(0)["floors"] == []
    assert list((data_dir / "floorplans").iterdir()) == []


def test_names_are_cut_and_floors_are_limited(tracker):
    floor, _ = tracker.floorplan_save_floor({"name": "x" * 500})
    assert len(floor["name"]) == floorplan.MAX_NAME
    for n in range(floorplan.MAX_FLOORS - 1):
        assert tracker.floorplan_save_floor({"name": f"Floor {n}"})[1] is None
    assert tracker.floorplan_save_floor({"name": "One more"}) == (None, f"At most {floorplan.MAX_FLOORS} floors")


# ------------------------------------------------------------------ positions
@pytest.mark.parametrize(
    ("x", "y"),
    [
        (float("nan"), 0.5),
        (0.5, float("inf")),
        (-0.01, 0.5),
        (0.5, 1.01),
        ("0.5", 0.5),
        (None, 0.5),
        (True, 0.5),
        ([0.5], 0.5),
    ],
)
def test_positions_outside_the_image_are_refused(tracker, x, y):
    devices(tracker)
    fid = floor_with_image(tracker)
    assert tracker.floorplan_place(fid, SENSOR, x, y) == "The position must be inside the image"
    assert positions(tracker) == {"Ground": {}}


def test_place_move_and_remove(tracker):
    devices(tracker)
    ground, up = floor_with_image(tracker), floor_with_image(tracker, "Upstairs")
    assert tracker.floorplan_place(ground, SENSOR, 0, 1) is None
    assert tracker.floorplan_place(ground, SENSOR, 0.123456, 0.9) is None
    assert positions(tracker)["Ground"] == {SENSOR: [0.1235, 0.9]}
    # Placing it on another floor moves it: a device sits on one floor.
    assert tracker.floorplan_place(up, SENSOR, 0.5, 0.5) is None
    assert positions(tracker) == {"Ground": {}, "Upstairs": {SENSOR: [0.5, 0.5]}}
    assert tracker.floorplan_place(up, "0xdoesnotexist", 0.5, 0.5) == "Unknown device"
    assert tracker.floorplan_place(up, {"a": 1}, 0.5, 0.5) == "Unknown device"
    assert tracker.floorplan_place("nope", SENSOR, 0.5, 0.5) == "Unknown floor"
    assert tracker.floorplan_unplace(SENSOR) is True
    assert tracker.floorplan_unplace(SENSOR) is False
    assert positions(tracker) == {"Ground": {}, "Upstairs": {}}


def test_the_number_of_placed_devices_is_limited(tracker, monkeypatch):
    devices(tracker)
    fid = floor_with_image(tracker)
    monkeypatch.setattr(floorplan, "MAX_POSITIONS", 2)
    assert tracker.floorplan_place(fid, SENSOR, 0.1, 0.1) is None
    assert tracker.floorplan_place(fid, PLUG, 0.2, 0.2) is None
    assert "At most 2" in tracker.floorplan_place(fid, ROUTER_A, 0.3, 0.3)
    # Moving one that is placed already is still allowed.
    assert tracker.floorplan_place(fid, PLUG, 0.4, 0.4) is None


def test_saved_data_is_cleaned_when_loaded(tracker, make_tracker, data_dir):
    devices(tracker)
    fid = floor_with_image(tracker)
    tracker.floorplan_place(fid, SENSOR, 0.5, 0.5)
    tracker.save(force=True)
    stored = json.loads((data_dir / "history.json").read_text())
    assert stored["floorplan"]["floors"][0]["positions"] == {SENSOR: [0.5, 0.5]}
    stored["floorplan"]["floors"][0]["positions"].update({PLUG: [2, 0.5], "bad key!": [0.1, 0.1], ROUTER_A: "x"})
    stored["floorplan"]["floors"] += [
        {"id": "../x", "name": "Path", "positions": {}},
        {"id": "dup", "name": "", "positions": {}},
        {"id": "two", "name": "Two", "image": {"ext": "svg"}, "positions": {SENSOR: [0.9, 0.9]}},
        "junk",
    ]
    (data_dir / "history.json").write_text(json.dumps(stored), encoding="utf-8")
    fresh = make_tracker()
    fresh.load()
    assert fresh.data["floorplan"]["floors"] == [
        {"id": fid, "name": "Ground", "image": {"ext": "png", "rev": 1}, "positions": {SENSOR: [0.5, 0.5]}},
        {"id": "two", "name": "Two", "image": None, "positions": {}},
    ]
    for junk in (None, [], "x", {"floors": "x"}, {"floors": [None]}):
        assert floorplan.clean(junk) == {"floors": []}


# ------------------------------------------------------------------ replace and forget
def test_a_replacement_takes_over_the_spot(tracker):
    devices(tracker)
    send(tracker, "bridge/devices", [z2m_device(SENSOR, "Hall sensor"), z2m_device(NEW, "New hall sensor")])
    fid = floor_with_image(tracker)
    tracker.floorplan_place(fid, SENSOR, 0.3, 0.7)
    tracker.carry_over(SENSOR, NEW, notes=False, battery=False)
    assert positions(tracker) == {"Ground": {NEW: [0.3, 0.7]}}


def test_an_old_device_that_stays_in_use_keeps_its_spot(tracker):
    send(tracker, "bridge/devices", [z2m_device(SENSOR, "Hall sensor"), z2m_device(NEW, "New hall sensor")])
    fid = floor_with_image(tracker)
    tracker.floorplan_place(fid, SENSOR, 0.3, 0.7)
    tracker.carry_over(SENSOR, NEW, notes=False, battery=False, keep_old=True)
    assert positions(tracker) == {"Ground": {SENSOR: [0.3, 0.7]}}


def test_a_replacement_already_placed_stays_where_it_is(tracker):
    send(tracker, "bridge/devices", [z2m_device(SENSOR, "Hall sensor"), z2m_device(NEW, "New hall sensor")])
    fid = floor_with_image(tracker)
    tracker.floorplan_place(fid, SENSOR, 0.3, 0.7)
    tracker.floorplan_place(fid, NEW, 0.1, 0.1)
    tracker.carry_over(SENSOR, NEW, notes=False, battery=False)
    assert positions(tracker)["Ground"][NEW] == [0.1, 0.1]


def test_a_forgotten_device_loses_its_spot_and_undo_gives_it_back(tracker):
    devices(tracker)
    fid = floor_with_image(tracker)
    tracker.floorplan_place(fid, SENSOR, 0.3, 0.7)
    tracker.floorplan_place(fid, PLUG, 0.6, 0.6)
    assert tracker.forget(SENSOR) is True
    assert tracker.data["floorplan"]["floors"][0]["positions"] == {PLUG: [0.6, 0.6]}
    assert tracker.restore_forgotten([SENSOR])["restored"] == [SENSOR]
    assert positions(tracker)["Ground"] == {PLUG: [0.6, 0.6], SENSOR: [0.3, 0.7]}


# ------------------------------------------------------------------ backup
def test_a_backup_brings_floors_positions_and_images_back(tracker, make_tracker, data_dir):
    devices(tracker)
    ground, up = floor_with_image(tracker), floor_with_image(tracker, "Upstairs", JPEG)
    tracker.floorplan_place(ground, SENSOR, 0.2, 0.4)
    tracker.floorplan_place(up, PLUG, 0.6, 0.8)
    backup = json.loads(tracker.backup())
    assert backup["floorplan_images"] == {ground: b64(PNG), up: b64(JPEG)}

    for path in (data_dir / "floorplans").iterdir():
        path.unlink()
    (data_dir / "history.json").unlink(missing_ok=True)
    fresh = make_tracker()
    # A floor made after the backup goes, with its file.
    later = floor_with_image(fresh, "Later")
    assert fresh.restore(backup)["ok"] is True
    assert positions(fresh) == {"Ground": {SENSOR: [0.2, 0.4]}, "Upstairs": {PLUG: [0.6, 0.8]}}
    assert fresh.floorplan_image(ground) == (PNG, "image/png")
    assert fresh.floorplan_image(up) == (JPEG, "image/jpeg")
    assert fresh.floorplan_image(later) is None
    assert sorted(p.name for p in (data_dir / "floorplans").iterdir()) == sorted([f"{ground}.png", f"{up}.jpg"])


def test_a_restore_checks_the_images_like_an_upload(tracker):
    devices(tracker)
    ground, up = floor_with_image(tracker), floor_with_image(tracker, "Upstairs")
    tracker.floorplan_place(ground, SENSOR, 0.2, 0.4)
    backup = json.loads(tracker.backup())
    backup["floorplan_images"] = {ground: b64(SVG), "../../evil": b64(PNG)}
    backup["history"]["floorplan"]["floors"][0]["positions"]["0xgone"] = [0.5, 0.5]
    assert tracker.restore(backup)["ok"] is True
    # Positions and names stay; a floor without a usable image asks for one again.
    assert positions(tracker) == {"Ground": {SENSOR: [0.2, 0.4]}, "Upstairs": {}}
    assert [f["image"] for f in tracker.floorplan_payload(0)["floors"]] == [None, None]
    assert tracker.floorplan_image(ground) is None and tracker.floorplan_image(up) is None


def test_a_backup_without_floors_still_restores(tracker):
    devices(tracker)
    floor_with_image(tracker)
    backup = json.loads(tracker.backup())
    del backup["floorplan_images"]
    del backup["history"]["floorplan"]
    assert tracker.restore(backup)["ok"] is True
    assert tracker.floorplan_payload(0)["floors"] == []


def test_images_past_the_backup_budget_are_left_out(tracker, monkeypatch):
    ground, up = floor_with_image(tracker), floor_with_image(tracker, "Upstairs", JPEG)
    # The budget is the base64 text in the file, not the raw bytes: enough raw room is not enough.
    assert len(b64(PNG)) > len(PNG)
    monkeypatch.setattr(floorplan, "BACKUP_IMAGE_BYTES", len(PNG))
    assert json.loads(tracker.backup())["floorplan_images"] == {}
    monkeypatch.setattr(floorplan, "BACKUP_IMAGE_BYTES", len(b64(PNG)))
    backup = json.loads(tracker.backup())
    assert list(backup["floorplan_images"]) == [ground]
    assert [f["id"] for f in backup["history"]["floorplan"]["floors"]] == [ground, up]


def test_the_image_budget_leaves_the_history_most_of_a_restore():
    source = (ROOT / "z2m_tracker/app/web_server.py").read_text(encoding="utf-8")
    assert "RESTORE_LIMIT = 50_000_000" in source and "self._body(limit=RESTORE_LIMIT)" in source
    assert floorplan.BACKUP_IMAGE_BYTES <= 20_000_000
    # A file over the limit is told so, not called "not a backup".
    assert "The backup file is too large" in source


def test_an_id_with_a_line_break_at_the_end_is_refused(tracker, data_dir):
    devices(tracker)
    fid = floor_with_image(tracker)
    assert floorplan.FLOOR_ID.match("abc") and not floorplan.FLOOR_ID.match("abc\n")
    assert floorplan.IEEE.match(SENSOR) and not floorplan.IEEE.match(SENSOR + "\n")
    assert tracker.floorplan_image(fid + "\n") is None
    assert tracker.floorplan_set_image(fid + "\n", b64(PNG)) == "Unknown floor"
    assert tracker.floorplan_place(fid + "\n", SENSOR, 0.5, 0.5) == "Unknown floor"
    assert tracker.floorplan_place(fid, SENSOR + "\n", 0.5, 0.5) == "Unknown device"
    stored = {
        "floors": [
            {"id": "abc\n", "name": "Break", "positions": {}},
            {"id": "abc", "name": "Fine", "positions": {SENSOR + "\n": [0.5, 0.5], SENSOR: [0.1, 0.1]}},
        ]
    }
    assert floorplan.clean(stored) == {
        "floors": [{"id": "abc", "name": "Fine", "image": None, "positions": {SENSOR: [0.1, 0.1]}}]
    }


def test_old_image_files_are_removed_with_the_lock_held(tracker, data_dir, monkeypatch):
    fid = floor_with_image(tracker)
    held = []
    remove = tracker._remove_floor_files

    def watched(floor_id, keep=None):
        held.append((keep, tracker.lock._is_owned()))
        remove(floor_id, keep)

    monkeypatch.setattr(tracker, "_remove_floor_files", watched)
    assert tracker.floorplan_set_image(fid, b64(JPEG)) is None
    assert [p.name for p in (data_dir / "floorplans").iterdir()] == [f"{fid}.jpg"]
    assert tracker.floorplan_remove_floor(fid) is True
    assert held == [("jpg", True), (None, True)]


# ------------------------------------------------------------------ weak spots
def test_weak_spots_average_each_area_and_count_offline():
    rows = {
        "a": {"area": "Garage", "protocol": "zigbee", "signal": 30, "offline": False},
        "b": {"area": "Garage", "protocol": "zigbee", "signal": 50, "offline": False},
        "c": {"area": "Garage", "protocol": "zigbee", "signal": 200, "offline": True},
        "d": {"area": "Office", "protocol": "zigbee", "signal": 71, "offline": False},
        "e": {"area": "Lounge", "protocol": "zigbee", "signal": 180, "offline": False},
        "f": {"area": "Hall", "protocol": "zigbee", "signal": 150, "offline": True},
        "g": {"area": None, "protocol": "zigbee", "signal": 5, "offline": False},
        "h": {"area": "Shed", "protocol": "wifi", "signal": -80, "offline": False},
        "i": {"area": "Attic", "protocol": "wifi", "signal": -70, "offline": False},
        "j": {"area": "Kitchen", "protocol": "wifi", "signal": -50, "offline": False},
        "k": {"area": "Lounge", "protocol": "matter", "signal": None, "offline": False},
    }
    placed = dict.fromkeys(rows, [0.5, 0.5]) | {"not a device": [0.1, 0.1]}
    spots = floorplan.weak_spots(placed, rows, limit=10)
    assert [(s["area"], s["level"]) for s in spots] == [
        ("Garage", "weak"),
        ("Shed", "weak"),
        ("Office", "fair"),
        ("Attic", "fair"),
        ("Hall", "ok"),
    ]
    garage = spots[0]
    # The offline device's last reading doesn't lift the average.
    assert garage == {"area": "Garage", "devices": 3, "offline": 1, "avg_lqi": 40, "avg_dbm": None, "level": "weak"}
    assert spots[1]["avg_dbm"] == -80 and spots[1]["avg_lqi"] is None
    assert spots[4]["offline"] == 1 and spots[4]["avg_lqi"] is None
    assert len(floorplan.weak_spots(placed, rows, limit=2)) == 2
    # Only devices on this floor count.
    assert floorplan.weak_spots({"e": [0.1, 0.1]}, rows) == []


def test_weak_spots_judge_each_radio_by_its_own_limits():
    def spot(*signals):
        rows = {
            str(n): {"area": "Garage", "protocol": protocol, "signal": signal, "offline": False}
            for n, (protocol, signal) in enumerate(signals)
        }
        found = floorplan.weak_spots(dict.fromkeys(rows, [0.5, 0.5]), rows)
        return (found[0]["level"], found[0]["avg_dbm"]) if found else None

    # -80 dBm is weak for Wi-Fi, fair for Z-Wave and Bluetooth.
    assert spot(("wifi", -80)) == ("weak", -80)
    assert spot(("zwave", -80)) == ("fair", -80)
    assert spot(("bluetooth", -80)) == ("fair", -80)
    assert spot(("zwave", -86)) == ("weak", -86)
    assert spot(("bluetooth", -86)) == ("fair", -86)
    assert spot(("bluetooth", -91)) == ("weak", -91)
    assert spot(("bluetooth", -70)) is None
    # The radio in trouble gives the figure: a strong Wi-Fi device doesn't hide it.
    assert spot(("wifi", -40), ("bluetooth", -94)) == ("weak", -94)


def test_a_bluetooth_device_makes_a_weak_spot(tracker):
    devices(tracker)
    fid = floor_with_image(tracker)
    tracker.data["devices"][SENSOR].update({"instance": "bluetooth", "area": "Garage", "lqi": None, "rssi": -95})
    tracker.floorplan_place(fid, SENSOR, 0.2, 0.2)
    assert tracker.floorplan_payload(0)["floors"][0]["weak_spots"] == [
        {"area": "Garage", "devices": 1, "offline": 0, "avg_lqi": None, "avg_dbm": -95, "level": "weak"}
    ]


def test_the_page_gets_weak_spots_for_placed_devices_only(tracker):
    devices(tracker)
    fid = floor_with_image(tracker)
    for ieee, lqi in ((SENSOR, 20), (PLUG, 30)):
        tracker.data["devices"][ieee].update({"area": "Garage", "lqi": lqi})
    tracker.floorplan_place(fid, SENSOR, 0.2, 0.2)
    floor = tracker.floorplan_payload(0)["floors"][0]
    assert floor["weak_spots"] == [
        {"area": "Garage", "devices": 1, "offline": 0, "avg_lqi": 20, "avg_dbm": None, "level": "weak"}
    ]
    assert "floorplan" in json.loads(tracker.snapshot_json())


# ------------------------------------------------------------------ routes
def test_the_routes_exist_and_the_image_is_served_safely():
    source = (ROOT / "z2m_tracker/app/routes_network.py").read_text(encoding="utf-8")
    routes = {
        deco.args[0].value
        for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.FunctionDef)
        for deco in node.decorator_list
        if isinstance(deco, ast.Call) and getattr(deco.func, "id", "") == "post"
    }
    assert {
        "/api/floorplan/floor",
        "/api/floorplan/floor/remove",
        "/api/floorplan/image",
        "/api/floorplan/place",
        "/api/floorplan/unplace",
    } <= routes
    # Only the upload may be larger than an ordinary request, and not by more than base64 needs.
    assert list(floorplan.BODY_LIMITS) == ["/api/floorplan/image"]
    assert floorplan.MAX_IMAGE_BYTES < floorplan.BODY_LIMITS["/api/floorplan/image"] < 2 * floorplan.MAX_IMAGE_BYTES
    assert set(floorplan.CONTENT_TYPES.values()) == {"image/png", "image/jpeg", "image/webp"}
