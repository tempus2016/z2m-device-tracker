"""Forgetting devices: one at a time, all removed ones at once, and staying gone after a history import (#101)."""

from __future__ import annotations

import shutil

from conftest import FIXTURES, send, z2m_device

HA_CONFIG = FIXTURES / "ha_config"
PLUG = "0x00158d0000600001"
BULB = "0x00158d0000700001"
PORCH = "0x00158d0000990001"


def _imported(tracker, config_dir):
    shutil.copytree(HA_CONFIG, config_dir, dirs_exist_ok=True)
    send(tracker, "bridge/devices", [z2m_device(PLUG, "Lamp", "Router")])
    tracker.import_history()
    return [i for i, r in tracker.data["devices"].items() if r["status"] == "removed"]


def test_forget_is_remembered(tracker, config_dir):
    _imported(tracker, config_dir)
    assert tracker.forget(BULB)
    assert BULB not in tracker.data["devices"]
    assert not any(e.get("ieee") == BULB for e in tracker.data["events"])
    assert tracker.data["forgotten"] == [BULB]
    assert not tracker.forget(BULB)


def test_import_skips_forgotten(tracker, config_dir):
    removed = _imported(tracker, config_dir)
    assert BULB in removed
    tracker.forget(BULB)
    summary = tracker.import_history()
    assert summary["new_devices"] == 0
    assert BULB not in tracker.data["devices"]
    assert not any(e.get("ieee") == BULB for e in tracker.data["events"])


def test_forgotten_device_that_rejoins_comes_back(tracker, config_dir):
    _imported(tracker, config_dir)
    tracker.forget(BULB)
    send(tracker, "bridge/devices", [z2m_device(PLUG, "Lamp", "Router"), z2m_device(BULB, "Bulb", "Router")])
    assert tracker.data["devices"][BULB]["status"] == "active"
    assert BULB not in tracker.data["forgotten"]


def test_forget_removed_skips_live_devices(tracker, config_dir):
    removed = _imported(tracker, config_dir)
    result = tracker.forget_removed([*removed, PLUG, "0xdeadbeefdeadbeef"])
    assert sorted(result["forgotten"]) == sorted(removed)
    assert result["skipped"] == [PLUG, "0xdeadbeefdeadbeef"]
    assert list(tracker.data["devices"]) == [PLUG]
    assert set(tracker.data["forgotten"]) == set(removed)
    assert tracker.import_history()["new_devices"] == 0
    assert list(tracker.data["devices"]) == [PLUG]


def test_forgotten_survives_restart(make_tracker, config_dir):
    tracker = make_tracker()
    _imported(tracker, config_dir)
    tracker.forget(PORCH)
    tracker.save()
    again = make_tracker()
    again.load()
    assert again.data["forgotten"] == [PORCH]


def test_restore_brings_back_record_events_and_series(tracker, config_dir):
    _imported(tracker, config_dir)
    before = dict(tracker.data["devices"][BULB])
    events = [e for e in tracker.data["events"] if e.get("ieee") == BULB]
    assert events
    tracker.metrics.add_lqi(BULB, 120)
    tracker.forget(BULB)
    result = tracker.restore_forgotten([BULB])
    assert result == {"ok": True, "restored": [BULB], "skipped": []}
    assert tracker.data["devices"][BULB] == before
    assert [e for e in tracker.data["events"] if e.get("ieee") == BULB] == events
    times = [e.get("time") or "" for e in tracker.data["events"]]
    assert times == sorted(times)
    assert BULB in tracker.metrics.series
    assert BULB not in tracker.data["forgotten"]


def test_restore_puts_replacement_links_back(tracker, config_dir):
    _imported(tracker, config_dir)
    devices = tracker.data["devices"]
    devices[PLUG]["predecessors"] = [BULB, PORCH]
    devices[PORCH]["successor"] = BULB
    tracker.forget(BULB)
    assert devices[PLUG]["predecessors"] == [PORCH]
    assert devices[PORCH]["successor"] is None
    tracker.restore_forgotten([BULB])
    assert devices[PLUG]["predecessors"] == [BULB, PORCH]
    assert devices[PORCH]["successor"] == BULB


def test_restore_only_once_and_only_known(tracker, config_dir):
    _imported(tracker, config_dir)
    tracker.forget(BULB)
    assert tracker.restore_forgotten([BULB, "0xdeadbeefdeadbeef"])["skipped"] == ["0xdeadbeefdeadbeef"]
    assert tracker.restore_forgotten([BULB]) == {"ok": True, "restored": [], "skipped": [BULB]}
    assert BULB in tracker.data["devices"]


def test_restore_expires(tracker, config_dir, clock):
    _imported(tracker, config_dir)
    tracker.forget(BULB)
    clock.advance(601)
    assert tracker.restore_forgotten([BULB])["skipped"] == [BULB]
    assert BULB not in tracker.data["devices"]
    assert tracker.data["forgotten"] == [BULB]


def test_restore_replaces_a_device_that_reappeared(tracker, config_dir):
    _imported(tracker, config_dir)
    send(tracker, "bridge/devices", [z2m_device(PLUG, "Lamp", "Router"), z2m_device(BULB, "Bulb", "Router")])
    tracker.set_note(BULB, "spare in the hall cupboard")
    kept = [e for e in tracker.data["events"] if e.get("ieee") == BULB]
    tracker.forget(BULB)
    send(tracker, "bridge/devices", [z2m_device(PLUG, "Lamp", "Router"), z2m_device(BULB, "Bulb", "Router")])
    assert not tracker.data["devices"][BULB].get("note")
    tracker.restore_forgotten([BULB])
    assert tracker.data["devices"][BULB]["note"] == "spare in the hall cupboard"
    assert [e for e in tracker.data["events"] if e.get("ieee") == BULB] == kept


def test_restore_after_forget_removed(tracker, config_dir):
    removed = _imported(tracker, config_dir)
    forgotten = tracker.forget_removed(removed)["forgotten"]
    assert sorted(tracker.restore_forgotten(forgotten)["restored"]) == sorted(removed)
    assert set(removed) <= set(tracker.data["devices"])
    assert tracker.data["forgotten"] == []
