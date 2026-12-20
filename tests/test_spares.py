"""Spare devices: validation, the rows the Spares card shows, persistence, backup and the replace wizard taking one."""

from __future__ import annotations

import json

from conftest import send, z2m_device
from spares import MAX_SPARE_COUNT, MAX_SPARE_MODEL, MAX_SPARE_ROWS, clean_spares, model_name, spare_rows

PLUG = "Sim SW-PLUG-01"


def ieee(n: int) -> str:
    return f"0xf00dcafe{n:08x}"


def plug(n: int, name: str | None = None) -> dict:
    definition = {"model": "SW-PLUG-01", "vendor": "Sim", "description": "Smart plug", "exposes": []}
    return z2m_device(ieee(n), name or f"Sim Plug {n}", "Router", definition=definition)


def record(n: int, offline: bool = False, **extra) -> dict:
    base = {"ieee": ieee(n), "status": "active", "type": "Router", "vendor": "Sim", "model": "SW-PLUG-01"}
    return {**base, "availability": "offline" if offline else "online", **extra}


def spares(tracker) -> dict:
    return tracker.data.get("device_spares") or {}


# ------------------------------------------------------------------ pure functions


def test_model_name():
    assert model_name({"vendor": "Sim", "model": "SW-PLUG-01"}) == PLUG
    assert model_name({"manufacturer": "Sim", "model_id": "plug.1"}) == "Sim plug.1"
    assert model_name({"model": "SW-PLUG-01"}) == "SW-PLUG-01"
    assert model_name({"vendor": "Sim"}) == ""
    assert model_name(None) == ""


def test_clean_spares_drops_what_is_invalid():
    raw = {PLUG: 2, "": 1, "x" * (MAX_SPARE_MODEL + 1): 1, "Sim A": "3", "Sim B": 1.5, "Sim C": True, "Sim D": 500}
    assert clean_spares(raw) == {PLUG: 2, "Sim A": 3, "Sim D": MAX_SPARE_COUNT}
    assert clean_spares({PLUG: 1, PLUG.lower(): 4}) == {PLUG: 1}
    assert clean_spares(["nope"]) == {}
    assert len(clean_spares({f"Sim M{i}": 1 for i in range(MAX_SPARE_ROWS + 20)})) == MAX_SPARE_ROWS


def test_rows_count_the_devices_of_each_model():
    records = [record(1), record(2, offline=True), record(3, status="removed"), record(4, type="Coordinator")]
    records.append(record(5, vendor="Sim", model="CONTACT-02"))
    shown = spare_rows({"sim sw-plug-01": 2, "Sim RTCGQ11LM": 0}, records)
    assert shown["rows"] == [
        {"model": "sim sw-plug-01", "count": 2, "used": 2, "offline": 1, "listed": True, "hint": False},
        {"model": "Sim RTCGQ11LM", "count": 0, "used": 0, "offline": 0, "listed": True, "hint": False},
    ]
    assert shown["models"] == ["Sim CONTACT-02"]


def test_hint_needs_five_devices_none_on_the_shelf_and_one_offline():
    five = [record(n, offline=n == 1) for n in range(1, 6)]
    # Not listed at all: an extra row, marked as not listed.
    assert spare_rows({}, five)["rows"] == [
        {"model": PLUG, "count": 0, "used": 5, "offline": 1, "listed": False, "hint": True}
    ]
    assert spare_rows({PLUG: 0}, five)["rows"][0]["hint"] is True
    assert spare_rows({PLUG: 1}, five)["rows"][0]["hint"] is False
    assert spare_rows({}, five[:4])["rows"] == []
    assert spare_rows({}, [record(n) for n in range(1, 6)])["rows"] == []
    # A stored device is offline on purpose.
    stored = [record(n, offline=n == 1, **({"stored": {"since": "2026-06-01"}} if n == 1 else {})) for n in range(1, 6)]
    assert spare_rows({}, stored)["rows"] == []


# ------------------------------------------------------------------ setting the list


def test_set_step_and_remove(tracker):
    assert tracker.set_device_spare(PLUG, count=2) == {"ok": True, "model": PLUG, "count": 2}
    assert tracker.set_device_spare(PLUG.lower(), delta=1) == {"ok": True, "model": PLUG, "count": 3}
    assert tracker.set_device_spare(PLUG, delta=-5)["count"] == 0
    assert spares(tracker) == {PLUG: 0}, "a row at 0 stays listed"
    assert tracker.set_device_spare(PLUG, delta=500)["count"] == MAX_SPARE_COUNT
    assert tracker.set_device_spare(PLUG, remove=True) == {"ok": True, "model": PLUG, "removed": True}
    assert spares(tracker) == {}
    assert tracker.set_device_spare(PLUG, remove=True)["ok"] is True


def test_validation(tracker):
    for model in ("", "   ", None, 7, "x" * (MAX_SPARE_MODEL + 1)):
        assert tracker.set_device_spare(model, count=1)["ok"] is False
    for count in (-1, MAX_SPARE_COUNT + 1, 1.5, "two", True):
        assert tracker.set_device_spare(PLUG, count=count)["ok"] is False
    assert tracker.set_device_spare(PLUG, delta="x")["ok"] is False
    assert tracker.set_device_spare(PLUG)["ok"] is False
    assert spares(tracker) == {}
    assert tracker.set_device_spare("x" * MAX_SPARE_MODEL, count=MAX_SPARE_COUNT)["ok"] is True


def test_at_most_100_models(tracker):
    for i in range(MAX_SPARE_ROWS):
        assert tracker.set_device_spare(f"Sim M{i}", count=1)["ok"] is True
    assert tracker.set_device_spare("Sim one too many", count=1)["ok"] is False
    assert tracker.set_device_spare("Sim M0", delta=1) == {"ok": True, "model": "Sim M0", "count": 2}
    assert len(spares(tracker)) == MAX_SPARE_ROWS


def test_typed_model_takes_the_spelling_of_an_owned_one(tracker):
    send(tracker, "bridge/devices", [plug(1)])
    assert tracker.set_device_spare("sim sw-plug-01", count=1)["model"] == PLUG


def test_snapshot_has_the_rows(tracker):
    send(tracker, "bridge/devices", [plug(1), plug(2)])
    tracker.set_device_spare(PLUG, count=2)
    shown = json.loads(tracker.snapshot_json())["device_spares"]
    assert shown["rows"] == [{"model": PLUG, "count": 2, "used": 2, "offline": 0, "listed": True, "hint": False}]
    assert PLUG not in shown["models"]


# ------------------------------------------------------------------ persistence


def test_saved_and_loaded(tracker, make_tracker):
    tracker.set_device_spare(PLUG, count=2)
    tracker.set_device_spare("Sim CONTACT-02", count=0)
    tracker.save(force=True)
    fresh = make_tracker()
    assert fresh.load() == "saved"
    assert spares(fresh) == {PLUG: 2, "Sim CONTACT-02": 0}


def test_old_file_without_spares_loads(tracker, make_tracker, data_dir):
    send(tracker, "bridge/devices", [plug(1)])
    tracker.save(force=True)
    path = data_dir / "history.json"
    stored = json.loads(path.read_text())
    assert "device_spares" not in stored
    fresh = make_tracker()
    assert fresh.load() == "saved"
    assert json.loads(fresh.snapshot_json())["device_spares"]["rows"] == []
    assert fresh.set_device_spare(PLUG, delta=1)["count"] == 1


def test_bad_stored_list_is_cleaned_on_load(tracker, make_tracker, data_dir):
    send(tracker, "bridge/devices", [plug(1)])
    tracker.save(force=True)
    path = data_dir / "history.json"
    stored = json.loads(path.read_text())
    stored["device_spares"] = {PLUG: 3, "": 4, "Sim X": "many"}
    path.write_text(json.dumps(stored))
    fresh = make_tracker()
    fresh.load()
    assert spares(fresh) == {PLUG: 3}
    stored["device_spares"] = ["not", "a", "dict"]
    path.write_text(json.dumps(stored))
    fresh = make_tracker()
    fresh.load()
    assert spares(fresh) == {}


def test_backup_and_restore(tracker, make_tracker):
    send(tracker, "bridge/devices", [plug(1)])
    tracker.set_device_spare(PLUG, count=4)
    payload = json.loads(tracker.backup())
    tracker.set_device_spare(PLUG, remove=True)
    assert tracker.restore(payload)["ok"] is True
    assert spares(tracker) == {PLUG: 4}
    payload["history"]["device_spares"] = {PLUG: 1000, "": 1}
    assert tracker.restore(payload)["ok"] is True
    assert spares(tracker) == {PLUG: MAX_SPARE_COUNT}
    del payload["history"]["device_spares"]
    assert tracker.restore(payload)["ok"] is True
    assert spares(tracker) == {}


# ------------------------------------------------------------------ replace wizard


def test_replacement_takes_one_off_the_shelf(tracker):
    send(tracker, "bridge/devices", [plug(1, "Sim Plug Hall"), plug(2, ieee(2))])
    tracker.set_device_spare(PLUG, count=2)
    assert tracker.take_spare(ieee(2)) == {"model": PLUG, "left": 1}
    assert tracker.take_spare(ieee(2)) == {"model": PLUG, "left": 0}
    assert tracker.take_spare(ieee(2)) is None, "never below zero"
    assert spares(tracker) == {PLUG: 0}


def test_replacement_with_another_model_leaves_the_shelf_alone(tracker):
    send(tracker, "bridge/devices", [plug(1), z2m_device(ieee(3), "Sim Sensor 3")])
    tracker.set_device_spare(PLUG, count=2)
    assert tracker.take_spare(ieee(3)) is None
    assert tracker.take_spare("0xf00dcafe99999999") is None
    assert spares(tracker) == {PLUG: 2}
