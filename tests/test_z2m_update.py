"""The card for a waiting Zigbee2MQTT update (z2m_update.py)."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest
import z2m_releases as zr
import z2m_update as zu
from conftest import send, z2m_device

NET, SHED = "zigbee2mqtt", "zigbee2mqtt_shed"
IEEE = "0xf00dcafe00000001"
ROOT = Path(__file__).parent.parent / "custom_components" / "z2m_tracker"
RELEASES = zr.parse_releases(
    [
        {"tag_name": "2.16.0", "body": "# Fixes\n- SimWorks SW-PLUG-01: not out here yet"},
        {"tag_name": "2.15.0", "body": "# Improvements\n- SimWorks SW-PLUG-01: expose `x`\n- Ember: y\n- Other Z-9: z"},
        {"tag_name": "2.14.0", "body": "# Fixes\n- SimWorks SW-PLUG-01: old"},
    ]
)


def row(installed="2.14.0-1", latest="2.15.0-1", state="on", slug="45df7312_zigbee2mqtt", title="Zigbee2MQTT") -> dict:
    return {"state": state, "title": title, "installed": installed, "latest": latest, "ids": [slug]}


CORE = row("2026.12.1", "2026.12.2", slug="core", title="Home Assistant Core")


@pytest.fixture
def home(tracker):
    definition = {"model": "SW-PLUG-01", "vendor": "SimWorks", "exposes": []}
    send(tracker, "bridge/devices", [z2m_device(IEEE, "Sim Plug", "Router", definition=definition)])
    send(tracker, "bridge/info", {"version": "2.14.0", "coordinator": {"type": "EmberZNet"}})
    return tracker


def check(tracker, rows) -> list[dict]:
    tracker.set_z2m_updates(zu.parse(json.dumps([CORE, *rows])), RELEASES)
    return tracker.z2m_updates()


def test_only_zigbee2mqtt_apps_are_read():
    assert zu.parse([CORE, row()]) == [{"slug": "45df7312_zigbee2mqtt", "installed": (2, 14, 0), "latest": (2, 15, 0)}]
    assert zu.parse([CORE, row(state="off")])[0]["latest"] is None, "up to date, or skipped in Home Assistant"
    assert zu.parse([CORE]) == []
    for starting in ("[]", "", None, "{}", 3):
        assert zu.parse(starting) is None
    assert zu.parse([CORE, "junk", {"ids": None}]) == []


def test_which_app_runs_a_network():
    apps = zu.parse([CORE, row(slug="a_zigbee2mqtt", installed="2.15.0-1", state="off"), row(slug="b_zigbee2mqtt")])
    assert zu.app_update(apps, (2, 14, 0), "") == (True, (2, 15, 0))
    assert zu.app_update(apps, (2, 15, 0), "") == (True, None)
    assert zu.app_update(apps, (2, 14, 0), "a_zigbee2mqtt") == (True, None), "installed, not restarted yet"
    assert zu.app_update(apps, (2, 9, 0), "") == (False, None), "runs somewhere else"


def test_the_card_follows_home_assistants_notice(home):
    assert check(home, [row(state="off")]) == [], "no card before the update can be installed"
    [entry] = check(home, [row()])
    assert (entry["version"], entry["latest"], entry["networks"]) == ("2.14.0", "2.15.0", [NET])
    assert [x["text"] for x in entry["models"][0]["lines"]] == ["SimWorks SW-PLUG-01: expose `x`"], "nothing of 2.16"
    assert len(entry["adapter"]) == 1 and entry["other"] == 1
    send(home, "bridge/info", {"version": "2.15.0", "coordinator": {"type": "EmberZNet"}})
    assert home.z2m_updates() == [], "gone as soon as the new version runs, without waiting for a check"


def test_without_an_app_here_the_newest_release_counts(home):
    assert check(home, [])[0]["latest"] == "2.16.0"
    assert home.z2m_notes_wanted([]) == (set(), True)
    assert home.z2m_notes_wanted(zu.parse([CORE, row()])) == ({(2, 15, 0)}, False)


def test_nothing_to_say_without_the_notes(home):
    home.set_z2m_updates(zu.parse([CORE, row()]), [])
    assert home.z2m_updates() == []
    assert check(home, [row(latest="2.15.3-1")]) == [], "the notes of that version aren't there yet"


def test_hidden_until_the_next_version(home):
    check(home, [row()])
    assert not home.hide_z2m_update("junk") and len(home.z2m_updates()) == 1
    assert home.hide_z2m_update("2.15.0") and home.z2m_updates() == []
    assert check(home, [row(latest="2.16.0-1")])[0]["latest"] == "2.16.0"
    check(home, [row()])
    assert home.hide_z2m_update("2.15.0", restore=True) and len(home.z2m_updates()) == 1


def test_switched_off_in_settings(home):
    check(home, [row()])
    home.options["z2m_update_card"] = False
    assert home.z2m_updates() == []


def test_networks_with_the_same_update_share_a_card(home):
    home.base_topics = [NET, SHED]
    send(home, "bridge/info", {"version": "2.14.0", "coordinator": {"type": "EmberZNet"}}, base=SHED)
    assert [e["networks"] for e in check(home, [row()])] == [[NET, SHED]]
    send(home, "bridge/info", {"version": "2.15.0", "coordinator": {"type": "EmberZNet"}}, base=SHED)
    assert [e["networks"] for e in home.z2m_updates()] == [[NET]]


def test_an_unchanged_home_is_not_worked_out_again(home, monkeypatch):
    check(home, [row()])
    monkeypatch.setattr(zu, "preview", lambda *a: pytest.fail("worked out again"))
    assert len(check(home, [row()])) == 1


def test_github_is_asked_only_when_needed(monkeypatch):
    now, asked = [1_000_000.0], []
    store = zr.Releases()

    def fetch():
        asked.append(now[0])
        return RELEASES

    monkeypatch.setattr(zr.time, "time", lambda: now[0])
    monkeypatch.setattr(store, "_fetch", fetch)
    assert store.keep(set(), False) == [] and asked == [], "no update waiting: GitHub is left alone"
    assert store.keep({(2, 15, 0)}, False) == RELEASES and len(asked) == 1
    now[0] += 90_000
    store.keep({(2, 15, 0)}, False)
    assert len(asked) == 1, "the notes are here already"
    store.keep(set(), True)
    store.keep({(9, 9, 9)}, True)
    assert len(asked) == 2, "once a day without an app, and a try an hour at most"
    now[0] += 3601
    store.keep({(9, 9, 9)}, False)
    assert len(asked) == 3


def test_what_the_dashboard_card_gets(home):
    spec = importlib.util.spec_from_file_location("z2m_const_update", ROOT / "const.py")
    const = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(const)
    [card] = const.card_updates(check(home, [row()]))
    assert card["models"] == [
        {
            "devices": [{"ieee": IEEE, "name": "Sim Plug"}],
            "kind": "new",
            "text": "SimWorks SW-PLUG-01: expose `x`",
            "more": 0,
        }
    ]
    assert card["adapter"]["text"] == "Ember: y" and card["notes"] is None
    assert const.card_updates(None) == [] and const.card_updates([None, {}]) == []
    cards = (ROOT / "www" / "z2m-tracker-cards.js").read_text(encoding="utf-8")
    editors = (ROOT / "www" / "z2m-tracker-cards-editor.js").read_text(encoding="utf-8")
    assert '["z2m-tracker-update-card", Z2MTrackerUpdateCard' in cards
    assert '"z2m-tracker-update-card": UpdateEditor' in editors


def test_settings_list_a_hidden_update_and_the_last_one(home):
    assert home.z2m_update_settings() == {"waiting": [], "last": []}
    check(home, [row()])
    waiting = {"version": "2.14.0", "latest": "2.15.0", "networks": [NET]}
    assert home.z2m_update_settings()["waiting"] == [{**waiting, "hidden": False}]
    home.hide_z2m_update("2.15.0")
    assert home.z2m_update_settings()["waiting"] == [{**waiting, "hidden": True}], "still there to look at"
    send(home, "bridge/info", {"version": "2.15.0", "coordinator": {"type": "EmberZNet"}})
    found = home.z2m_update_settings()
    assert found["waiting"] == []
    assert [(u["network"], u["from"], u["to"]) for u in found["last"]] == [(NET, "2.14.0", "2.15.0")]


def test_what_the_last_update_changed(home):
    assert home.upgrade_preview(NET, RELEASES, last=True)["refused"], "no update seen yet"
    send(home, "bridge/info", {"version": "2.15.0", "coordinator": {"type": "EmberZNet"}})
    found = home.upgrade_preview(NET, RELEASES, last=True)
    assert [r["version"] for r in found["newer"]] == ["2.15.0"], "not 2.16, which isn't installed"
    assert [x["text"] for x in found["models"][0]["lines"]] == ["SimWorks SW-PLUG-01: expose `x`"]
    assert (found["updated"]["from"], found["updated"]["to"]) == ("2.14.0", "2.15.0")
    assert home.upgrade_preview(NET, RELEASES)["updated"] is None
    assert home.upgrade_preview(NET, RELEASES[:1], last=True)["error"], "its notes are not in the list"


def test_going_back_to_an_older_version_is_not_the_last_update(home):
    for version in ("2.15.0", "2.14.0"):
        home.data.setdefault("upgrades", {}).setdefault(NET, []).append(
            {
                "at": "2027-01-01T10:00:00+00:00",
                "changes": [
                    {"what": "firmware", "from": "1", "to": "2"},
                    {"what": "zigbee2mqtt", "from": "2.14.0" if version == "2.15.0" else "2.15.0", "to": version},
                ],
                "before": None,
                "after": None,
            }
        )
    assert home.last_z2m_update(NET)["to"] == "2.15.0"


def told(tracker) -> list[tuple[str, str]]:
    return [(title, message) for _, title, message in tracker.z2m_update_notices()]


def test_an_update_about_this_home_is_notified_once(home):
    check(home, [row()])
    [(title, message)] = told(home)
    assert title == "Zigbee2MQTT 2.15.0 changes one of your devices and your adapter"
    assert message == "You run 2.14.0. Devices: Sim Plug. Look at the changes in Shepherd before you update."
    assert told(home) == [] and home.dirty
    check(home, [row(latest="2.16.0-1")])
    assert told(home)[0][0].startswith("Zigbee2MQTT 2.16.0 "), "the next version is news again"


def test_an_update_about_other_devices_is_not_notified(home):
    releases = zr.parse_releases([{"tag_name": "2.15.0", "body": "# Notes\n- To all\n# Fixes\n- Other Z-9: z"}])
    home.set_z2m_updates(zu.parse([CORE, row()]), releases)
    assert len(home.z2m_updates()) == 1 and told(home) == []


@pytest.mark.parametrize("option", ["z2m_update_notify", "z2m_update_card"])
def test_no_notification_when_switched_off(home, option):
    check(home, [row()])
    home.options[option] = False
    assert told(home) == []
    home.options[option] = True
    assert len(told(home)) == 1


def test_a_long_list_of_devices_is_cut_short():
    devices = [{"ieee": str(n), "name": f"Plug {n}"} for n in range(7)]
    entry = {"version": "2.14.0", "latest": "2.15.0", "models": [{"devices": devices}], "adapter": []}
    title, message = zu.notice(entry, SHED)
    assert title == "Zigbee2MQTT 2.15.0 changes 7 of your devices"
    assert f"You run 2.14.0 on {SHED}. Devices: Plug 0, Plug 1, Plug 2, Plug 3, Plug 4 and 2 more." in message


def test_the_notification_goes_after_the_update_or_when_hidden(home):
    check(home, [row()])
    assert len(told(home)) == 1 and home.z2m_notices_over() == []
    send(home, "bridge/info", {"version": "2.15.0", "coordinator": {"type": "EmberZNet"}})
    assert home.z2m_notices_over() == [f"z2m_update:{NET}"]
    assert home.z2m_notices_over() == [], "cleared once"
    check(home, [row("2.15.0-1", "2.16.0-1")])
    assert len(told(home)) == 1
    home.hide_z2m_update("2.16.0")
    assert home.z2m_notices_over() == [f"z2m_update:{NET}"]
    home.hide_z2m_update("2.16.0", restore=True)
    assert told(home) == [], "shown again, but not news"


def test_two_networks_are_told_together_and_stay_until_both_are_updated(home):
    home.base_topics = [NET, SHED]
    send(home, "bridge/info", {"version": "2.14.0", "coordinator": {"type": "EmberZNet"}}, base=SHED)
    check(home, [row()])
    [(_, message)] = told(home)
    assert f"on {NET}, {SHED}." in message
    send(home, "bridge/info", {"version": "2.15.0", "coordinator": {"type": "EmberZNet"}})
    assert home.z2m_notices_over() == [] and told(home) == []
    send(home, "bridge/info", {"version": "2.15.0", "coordinator": {"type": "EmberZNet"}}, base=SHED)
    assert home.z2m_notices_over() == [f"z2m_update:{NET}"]
