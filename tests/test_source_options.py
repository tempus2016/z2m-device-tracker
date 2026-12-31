"""Settings > Sources: the source switches and networks saved from the page (source_options.py)."""

from __future__ import annotations

import pytest
import source_options
from app_options import DEFAULT_OPTIONS
from zha import sources


def options(**changes) -> dict:
    return {**DEFAULT_OPTIONS, **changes}


def test_a_switch_changes_only_its_source():
    before = options(zha=True)
    clean = source_options.clean(before, {"matter": True}, None)
    assert sources({**before, **clean}) == {"z2m", "zha", "matter"}
    assert before["matter"] is False  # nothing is changed in place
    assert "base_topics" in clean and clean["base_topics"] == ["zigbee2mqtt"]


def test_the_older_single_choice_keeps_what_it_reads():
    old = options(zigbee_stack="zha")
    assert sources(old) == {"zha"}
    clean = source_options.clean(old, {"wifi": True}, None)
    assert "zigbee_stack" not in clean
    assert sources({**{k: v for k, v in old.items() if k != "zigbee_stack"}, **clean}) == {"zha", "wifi"}
    # Zigbee2MQTT back on and ZHA off reads Zigbee2MQTT, not ZHA again.
    clean = source_options.clean(old, {"z2m": True, "zha": False}, None)
    assert sources(clean) == {"z2m"}


@pytest.mark.parametrize("bad", [{"nope": True}, {"zha": "yes"}, {"zha": 1}, ["zha"], {"z2m": False}])
def test_switches_that_are_refused(bad):
    with pytest.raises(ValueError):
        source_options.clean(options(), bad, None)


def test_networks_and_their_apps():
    nets = [{"topic": "zigbee2mqtt", "app": "45df7312_zigbee2mqtt"}, {"topic": "/home/shed ", "app": ""}]
    clean = source_options.clean(options(), None, nets)
    assert clean["base_topics"] == ["zigbee2mqtt", "home/shed "]  # the trailing space is part of the topic
    assert clean["z2m_panels"] == ["zigbee2mqtt=45df7312_zigbee2mqtt"]
    assert source_options.networks(clean) == [
        {"topic": "zigbee2mqtt", "app": "45df7312_zigbee2mqtt"},
        {"topic": "home/shed ", "app": ""},
    ]
    assert source_options.panels(clean)["zigbee2mqtt"] == "/app/45df7312_zigbee2mqtt"


@pytest.mark.parametrize(
    "pasted",
    ["45df_z2m", " 45df_z2m ", "/app/45df_z2m", "http://ha.local:8123/app/45df_z2m/", "/config/app/45df_z2m/info?x=1"],
)
def test_the_app_can_be_pasted_as_an_address(pasted):
    clean = source_options.clean(options(), None, [{"topic": "z", "app": pasted}])
    assert clean["z2m_panels"] == ["z=45df_z2m"]


@pytest.mark.parametrize(
    "bad",
    [
        [],
        "zigbee2mqtt",
        ["zigbee2mqtt"],
        [{"topic": " "}],
        [{"topic": None}],
        [{"topic": "a/#"}],
        [{"topic": "a\n"}],
        [{"topic": "zha"}],
        [{"topic": "x" * 201}],
        [{"topic": "a"}, {"topic": "/a/"}],
        [{"topic": "a", "app": "javascript:alert(1)"}],
        [{"topic": "a", "app": '"><b>'}],
        [{"topic": "a=b", "app": "45df_z2m"}],
        [{"topic": f"n{i}"} for i in range(21)],
    ],
)
def test_networks_that_are_refused(bad):
    with pytest.raises(ValueError):
        source_options.clean(options(), None, bad)


def test_what_needs_a_restart():
    now = source_options.reading(options())
    assert source_options.reading(options(z2m_panels=["zigbee2mqtt=45df_z2m"])) == now  # a link doesn't
    assert source_options.reading(options(matter=True)) != now
    assert source_options.reading(options(base_topics=["zigbee2mqtt", "shed"])) != now
    zha = options(zigbee2mqtt=False, zha=True)
    assert source_options.reading(zha) == source_options.reading({**zha, "base_topics": ["shed"]})


# ------------------------------------------------------------------ the route


class Supervisor:
    def __init__(self, saves=True, restarts=True):
        self.saves, self.restarts, self.saved, self.asked = saves, restarts, None, 0

    def restart_app(self):
        self.asked += 1
        return self.restarts


@pytest.fixture
def app(monkeypatch):
    import main
    import routes_settings

    live = options(_panels={})
    supervisor = Supervisor()

    def save():
        supervisor.saved = dict(live)
        return supervisor.saves

    class Now:
        def __init__(self, target, **_):
            self.target = target

        def start(self):
            self.target()

    monkeypatch.setattr(main, "options", live)
    monkeypatch.setattr(main, "STANDALONE", False)
    monkeypatch.setattr(main, "READING", source_options.reading(live))
    monkeypatch.setattr(main, "restart_state", {"failed": False})
    monkeypatch.setattr(main, "save_options", save)
    monkeypatch.setattr(main.home_assistant, "restart_app", supervisor.restart_app, raising=False)
    monkeypatch.setattr(main.threading, "Thread", Now)
    monkeypatch.setattr(main.time, "sleep", lambda s: None)
    monkeypatch.setattr(main, "settings_payload", lambda: {"reading": main.sources_payload()})
    return main, live, supervisor, lambda body: routes_settings._post_sources(body, "")


def test_save_and_restart(app):
    _main, live, supervisor, post = app
    status, result = post({"switches": {"matter": True}, "restart": True})
    assert status == 200 and result["restarting"] is True and supervisor.asked == 1
    assert supervisor.saved["matter"] is True and live["matter"] is True
    assert result["reading"]["pending"] is True and result["reading"]["switches"]["matter"] is True


def test_a_link_is_saved_without_a_restart(app):
    _main, live, supervisor, post = app
    status, result = post({"networks": [{"topic": "zigbee2mqtt", "app": "45df_z2m"}], "restart": True})
    assert status == 200 and result["restarting"] is False and supervisor.asked == 0
    assert live["_panels"] == {"zigbee2mqtt": "/app/45df_z2m"} and result["reading"]["pending"] is False


def test_nothing_changes_when_saving_fails(app):
    _main, live, supervisor, post = app
    live["zigbee_stack"] = "zha"
    before = dict(live)
    supervisor.saves = False
    status, result = post({"switches": {"matter": True}, "restart": True})
    assert status == 400 and "Nothing was changed" in result["error"]
    assert live == before and supervisor.asked == 0


def test_a_refused_restart_is_told_and_can_be_tried_again(app):
    main, _live, supervisor, post = app
    supervisor.restarts = False
    post({"switches": {"matter": True}, "restart": True})
    assert main.sources_payload()["restart_failed"] is True and main.sources_payload()["pending"] is True
    supervisor.restarts = True
    status, result = post({"restart": True})
    assert status == 200 and result["restarting"] is True and supervisor.asked == 2


def test_plain_docker_saves_and_leaves_the_restart_to_the_user(app, monkeypatch):
    main, _live, supervisor, post = app
    monkeypatch.setattr(main, "STANDALONE", True)
    status, result = post({"switches": {"matter": True}, "restart": True})
    assert status == 200 and result["restarting"] is False and supervisor.asked == 0
    assert result["reading"]["pending"] is True and result["reading"]["can_restart"] is False


def test_a_bad_value_answers_400(app):
    _main, live, _supervisor, post = app
    before = dict(live)
    assert post({"switches": {"z2m": False}})[0] == 400
    assert live == before


def test_every_setting_has_a_control_on_the_page():
    """A setting the page may change but shows nowhere can only be found on the Configuration tab."""
    from pathlib import Path

    from app_options import SETTINGS

    scripts = Path(source_options.__file__).parent.glob("www/js/*.js")
    page = "\n".join(path.read_text(encoding="utf-8") for path in scripts)
    keys = [k for k in SETTINGS if not k.startswith(("webhook_", "ntfy_", "telegram_"))]  # built by place
    assert [k for k in keys if k not in page] == []
