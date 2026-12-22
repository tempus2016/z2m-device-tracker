"""Saved views of the Devices tab: the server-side check, loading old data, and the settings file."""

from __future__ import annotations

from pathlib import Path

import pytest
import saved_views
import settings_file
import yaml
from saved_views import MAX_NAME, MAX_QUERY, MAX_VIEWS, clean_view, clean_views, load_views

ROOT = Path(__file__).resolve().parent.parent
VALIDATORS = {"saved_views": clean_views}

FULL = {
    "name": "Sim upstairs batteries",
    "query": "sim upstairs",
    "filter": "battery",
    "protocol": "zigbee",
    "sort": "battery",
    "dir": "asc",
    "mode": "rooms",
}


def test_a_full_view_is_kept_as_it_is():
    assert clean_views([FULL]) == [FULL]


def test_only_the_name_is_required():
    assert clean_views([{"name": "Sim everything"}]) == [{"name": "Sim everything"}]


def test_empty_and_default_values_are_left_out():
    raw = {"name": "Sim plain", "query": "", "filter": "", "protocol": None, "sort": "", "dir": ""}
    assert clean_view(raw) == {"name": "Sim plain"}


def test_text_is_trimmed_and_control_characters_go():
    view = clean_view({"name": "  Sim\n routers\t ", "query": " sim   plug\r\n"})
    assert view == {"name": "Sim routers", "query": "sim plug"}


def test_none_is_an_empty_list():
    assert clean_views(None) == []


@pytest.mark.parametrize("key", ["filter", "protocol", "sort"])
def test_an_unknown_filter_is_ignored_and_the_view_still_loads(key):
    view = clean_view({**FULL, key: "no_longer_exists"})
    assert key not in view
    assert view["name"] == FULL["name"] and view["query"] == FULL["query"]


def test_all_is_not_stored_as_a_filter():
    assert "filter" not in clean_view({"name": "Sim all", "filter": "all"})


def test_direction_needs_a_known_sort_and_a_known_value():
    assert "dir" not in clean_view({"name": "Sim a", "dir": "asc"})
    assert "dir" not in clean_view({"name": "Sim b", "sort": "gone", "dir": "asc"})
    assert "dir" not in clean_view({"name": "Sim c", "sort": "name", "dir": "sideways"})
    assert clean_view({"name": "Sim d", "sort": "name", "dir": "desc"})["dir"] == "desc"


def test_keys_this_version_does_not_know_are_dropped():
    assert clean_view({"name": "Sim extra", "colour": "red", "group": True}) == {"name": "Sim extra"}


@pytest.mark.parametrize(
    "value",
    [
        "a view",
        {"name": "Sim not a list"},
        ["Sim text"],
        [{"query": "sim"}],
        [{"name": ""}],
        [{"name": "   "}],
        [{"name": 7}],
        [{"name": None}],
        [{"name": "x" * (MAX_NAME + 1)}],
        [{"name": "Sim long search", "query": "x" * (MAX_QUERY + 1)}],
        [{"name": "Sim typed search", "query": ["sim"]}],
        [{"name": "Sim typed filter", "filter": 3}],
        [{"name": "Sim typed protocol", "protocol": ["zigbee"]}],
        [{"name": "Sim typed sort", "sort": {"by": "name"}}],
        [{"name": "Sim typed dir", "sort": "name", "dir": 1}],
        [{"name": "Sim twice"}, {"name": "sim TWICE"}],
        [{"name": f"Sim {n}"} for n in range(MAX_VIEWS + 1)],
    ],
)
def test_bad_lists_are_refused(value):
    with pytest.raises(ValueError):
        clean_views(value)


def test_limits_are_inclusive():
    views = [{"name": f"Sim {n}"} for n in range(MAX_VIEWS)]
    assert len(clean_views(views)) == MAX_VIEWS
    assert clean_view({"name": "x" * MAX_NAME, "query": "y" * MAX_QUERY})["name"] == "x" * MAX_NAME


def test_known_keys_match_the_page():
    """The server's lists are the page's: every filter chip and sortable column, and nothing else."""
    core = (ROOT / "z2m_tracker/app/www/js/core.js").read_text(encoding="utf-8")
    chips = core.split("const CHIPS = [", 1)[1].split("];", 1)[0]
    keys = {line.strip().split('"')[1] for line in chips.splitlines() if line.strip().startswith('["')}
    assert keys - {"all"} == set(saved_views.FILTERS)
    devices = (ROOT / "z2m_tracker/app/www/js/devices.js").read_text(encoding="utf-8")
    sorts = devices.split("const VIEW_SORTS = [", 1)[1].split("]", 1)[0]
    assert {s.strip().strip('"') for s in sorts.split(",")} == set(saved_views.SORTS)
    for key in saved_views.SORTS:
        assert f'col("{key}"' in devices
    modes = devices.split("const VIEW_MODES = [", 1)[1].split("]", 1)[0]
    assert {s.strip().strip('"') for s in modes.split(",")} == set(saved_views.MODES)
    assert f"VIEW_MAX = {MAX_VIEWS}, VIEW_NAME_MAX = {MAX_NAME}, VIEW_QUERY_MAX = {MAX_QUERY}" in devices


# ------------------------------------------------------------------ stored data


@pytest.mark.parametrize("stored", [None, "", 5, {"name": "Sim"}, []])
def test_old_or_broken_options_load_as_no_views(stored):
    assert load_views(stored) == []


def test_loading_drops_only_the_views_it_cannot_read():
    stored = [
        FULL,
        "not a view",
        {"name": ""},
        {"name": "Sim old filter", "filter": "retired_filter", "query": "sim"},
        {"name": "SIM UPSTAIRS BATTERIES"},
    ]
    assert load_views(stored) == [FULL, {"name": "Sim old filter", "query": "sim"}]


def test_loading_stops_at_the_cap():
    stored = [{"name": f"Sim {n}"} for n in range(MAX_VIEWS + 5)]
    assert len(load_views(stored)) == MAX_VIEWS


# ------------------------------------------------------------------ settings file


def _file(views) -> dict:
    return settings_file.build({"saved_views": views}, VALIDATORS, {}, "2026-06-01T12:00:00+00:00", "0.0.0")


def test_views_travel_in_the_settings_group():
    content = _file([FULL])
    assert content["settings"]["saved_views"] == [FULL]
    assert "saved_views" not in content["routes"]
    planned = settings_file.plan(content, VALIDATORS, set(), {"saved_views": []})
    assert planned["ok"] and planned["settings"]["saved_views"] == [FULL]
    assert planned["counts"]["settings_changed"] == 1
    assert "settings" not in planned["errors"]


def test_a_file_with_a_retired_filter_still_imports():
    content = _file([{**FULL, "filter": "retired_filter"}])
    planned = settings_file.plan(content, VALIDATORS, set(), {})
    assert planned["ok"] and not planned["errors"]
    assert planned["settings"]["saved_views"] == [{k: v for k, v in FULL.items() if k != "filter"}]


def test_a_file_with_broken_views_is_an_error_not_a_crash():
    content = _file([{"name": "x" * (MAX_NAME + 1)}])
    planned = settings_file.plan(content, VALIDATORS, set(), {})
    assert planned["ok"]
    assert planned["errors"]["settings"][0].startswith("saved_views: ")
    assert "saved_views" not in planned["settings"]


# ------------------------------------------------------------------ wiring


def test_main_checks_saves_and_loads_the_views():
    source = (ROOT / "z2m_tracker/app/main.py").read_text(encoding="utf-8")
    settings = (ROOT / "z2m_tracker/app/app_options.py").read_text(encoding="utf-8")
    assert '"saved_views": saved_views.clean_views,' in settings
    assert '"saved_views": [],' in settings
    assert 'options["saved_views"] = saved_views.load_views(options.get("saved_views"))' in source


def test_option_is_in_config_docs_and_labels():
    root = ROOT / "z2m_tracker"
    config = yaml.safe_load((root / "config.yaml").read_text(encoding="utf-8"))
    assert config["options"]["saved_views"] == []
    entry = config["schema"]["saved_views"][0]
    assert entry["name"] == "str"
    # Everything but the name is optional, and the schema knows every key a clean view can hold.
    assert set(entry) == set(FULL)
    assert all(str(entry[key]).endswith("?") for key in entry if key != "name")
    assert "`saved_views`" in (root / "DOCS.md").read_text(encoding="utf-8")
    labels = yaml.safe_load((root / "translations/en.yaml").read_text(encoding="utf-8"))
    assert labels["configuration"]["saved_views"]["name"] == "Saved views"


def test_mode_is_list_or_rooms_and_an_unknown_one_is_left_out():
    assert clean_view({"name": "Sim rooms", "mode": "rooms"}) == {"name": "Sim rooms", "mode": "rooms"}
    assert clean_view({"name": "Sim list", "mode": "list"}) == {"name": "Sim list", "mode": "list"}
    assert clean_view({"name": "Sim floors", "mode": "floors"}) == {"name": "Sim floors"}
    with pytest.raises(ValueError, match="mode must be text"):
        clean_view({"name": "Sim wrong", "mode": 1})
