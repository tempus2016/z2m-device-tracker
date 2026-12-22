"""Simple or Advanced mode: a new install starts in Simple, an install in use stays in Advanced."""

from __future__ import annotations

import json

import pytest
import ui_mode


def test_a_new_install_starts_simple_and_one_in_use_stays_advanced():
    assert ui_mode.decide(None, fresh=True) == "simple"
    assert ui_mode.decide(None, fresh=False) == "advanced"


def test_a_stored_choice_is_never_changed_at_start():
    assert ui_mode.decide("advanced", fresh=True) is None
    assert ui_mode.decide("simple", fresh=False) is None
    # Anything else was never a choice.
    assert ui_mode.decide("expert", fresh=False) == "advanced"
    assert ui_mode.decide(True, fresh=True) == "simple"


def test_clean_takes_the_two_modes_only():
    assert ui_mode.clean("simple") == "simple"
    assert ui_mode.clean("advanced") == "advanced"
    for bad in ("Simple", "", None, 1, ["simple"]):
        with pytest.raises(ValueError):
            ui_mode.clean(bad)


def test_page_data_names_the_mode_and_falls_back_to_advanced(tracker):
    assert json.loads(tracker.snapshot_json())["ui_mode"] == "advanced"
    tracker.data["ui_mode"] = "simple"
    tracker._changed(structural=True)
    assert json.loads(tracker.snapshot_json())["ui_mode"] == "simple"
    tracker.data["ui_mode"] = "expert"
    tracker._changed(structural=True)
    assert json.loads(tracker.snapshot_json())["ui_mode"] == "advanced"


def test_the_mode_survives_a_save_and_load(tracker, make_tracker):
    tracker.data["ui_mode"] = "simple"
    tracker._changed(structural=True)
    tracker.save(force=True)
    again = make_tracker()
    again.load()
    assert again.data["ui_mode"] == "simple"
