"""The report for a helper: nothing that names a person, a room or an address may come out."""

from __future__ import annotations

import json
import re

import demo
import helper_report as hr
import pytest
from conftest import COORD, ROUTER_A, ROUTER_B, SENSOR, START, coordinator, send, z2m_device
from health import KIND_LABELS

# One distinctive word for each place that holds something private.
SECRETS = [
    "Zanzibar Sensor", "Quokka Lamp", "Old Wombat", "Ha Numbat", "Pangolin Room", "noteaardvark", "serialokapi",
    "descnarwhal", "axolotl.local", "ssidtapir", "tokencapybara", "keydugong", "entityibex", "topicgecko",
    "usermarmot", "titlejerboa", "detailkakapo", "paramfossa", "192.168.77.88", "00:11:22:aa:bb:cc", "0xbeef",
    "48879", "incidentlynx", "reasondingo", "f00dcafe",
]  # fmt: skip
ENV = {
    "app_version": "9.9.9",
    "ha_version": "2026.12.3",
    "broker": "axolotl.local",
    "browser": "usermarmot",
    "token": "tokencapybara",
}
HOSTS = ["axolotl.local"]
NET = "topicgecko"


def plant(record: dict, name: str) -> None:
    """Put something private in every field a report doesn't name, and in the free text it does."""
    record.update(
        friendly_name=name,
        ha_name="Ha Numbat",
        area="Pangolin Room",
        names=[{"name": "Old Wombat", "from": None, "until": None}],
        note="noteaardvark",
        asset={"serial": "serialokapi", "location": "Pangolin Room"},
        description="descnarwhal",
        z2m_description="descnarwhal",
        predecessors=[{"name": "Old Wombat", "ieee": "0xf00dcafe000000aa"}],
        readings={"ssid": "ssidtapir", "network_key": "keydugong"},
        wifi={"ssid": "ssidtapir", "ip": "192.168.77.88", "mac": "00:11:22:aa:bb:cc"},
        network_address=48879,
        user="usermarmot",
        lost_bindings=[{"target": "Old Wombat"}],
        maintenance=[{"id": "1", "name": "noteaardvark"}],
        a_field_added_later="tokencapybara",
        supported=None,
        vendor="Vend Zanzibar Sensor 00:11:22:aa:bb:cc",
        model="Mod-1 light.entityibex 0xbeef",
        software_build_id="1.2.3.4 http://axolotl.local/x axolotl.local 192.168.77.88 token=tokencapybara",
    )


@pytest.fixture
def home(make_tracker, clock):
    tracker = make_tracker([NET])
    ago = clock.iso()
    devices = [
        coordinator(),
        z2m_device(ROUTER_A, "Quokka Lamp", "Router"),
        z2m_device(ROUTER_B, "Old Wombat", "Router"),
        z2m_device(SENSOR, "Zanzibar Sensor"),
    ]
    send(tracker, "bridge/devices", devices, NET)
    send(
        tracker,
        "bridge/info",
        {
            "version": "2.14.4",
            "coordinator": {"type": "zStack3x0", "ieee_address": COORD, "meta": {"revision": 20250321}},
            "network": {"channel": 15, "pan_id": 48879, "extended_pan_id": "0xf00dcafef00dcafe"},
            "config": {"advanced": {"network_key": "keydugong"}, "mqtt": {"server": "mqtt://axolotl.local"}},
        },
        NET,
    )
    send(tracker, "bridge/state", {"state": "online"}, NET)
    for hour in range(30):
        send(tracker, "Zanzibar Sensor", {"temperature": 20 + hour / 10, "linkquality": 50}, NET)
        clock.advance(hours=1)
    stored = tracker.data["devices"]
    for ieee, name in ((ROUTER_A, "Quokka Lamp"), (ROUTER_B, "Old Wombat"), (SENSOR, "Zanzibar Sensor")):
        plant(stored[ieee], name)
    stored[SENSOR]["routing"] = {
        "scanned_at": clock.iso(), "parent": {"ieee": ROUTER_B, "lqi": 61}, "children": 0, "neighbours": []
    }  # fmt: skip
    stored[ROUTER_B]["routing"] = {
        "scanned_at": clock.iso(), "parent": {"ieee": COORD, "lqi": 140}, "children": 1, "neighbours": []
    }  # fmt: skip
    stored[SENSOR]["outages"] = [{"start": ago, "end": clock.iso()}]
    stored[ROUTER_A]["availability"] = "offline"
    stored[ROUTER_A]["availability_since"] = ago
    tracker.issues = [
        {
            "key": f"{kind}:{ieee}",
            "kind": kind,
            "severity": "warning",
            "ieee": ieee,
            "instance": NET,
            "title": "titlejerboa",
            "detail": "detailkakapo Zanzibar Sensor",
            "msg": "x",
            "params": {"name": "paramfossa"},
        }
        for kind, ieee in (
            ("weak_signal", SENSOR),
            ("weak_signal", ROUTER_A),
            ("channel_overlap", "network:topicgecko"),
            ("maintenance_due", SENSOR),
            ("kind_titlejerboa", SENSOR),
        )
    ]
    tracker._incidents_cache = None
    tracker.incidents = lambda: [
        {
            "instance": NET,
            "start": ago,
            "affected": 4,
            "cause": "router_offline",
            "router": {"name": "incidentlynx", "ieee": ROUTER_A},
            "devices": [{"name": "incidentlynx"}],
        },
        {"instance": NET, "start": ago, "affected": 3, "cause": "reasondingo"},
    ]
    return tracker


def reports(tracker) -> dict[str, str]:
    return {
        "device": tracker.helper_report(ENV, HOSTS, ieee=SENSOR),
        "router": tracker.helper_report(ENV, HOSTS, ieee=ROUTER_A),
        "network": tracker.helper_report(ENV, HOSTS, instance=NET),
    }


@pytest.mark.parametrize("which", ["device", "router", "network"])
def test_nothing_private_comes_out(home, which):
    # Every planted word really is somewhere in what the tracker holds or is given.
    held = json.dumps([home.data["devices"], home.issues, home.incidents(), home.data["bridges"], ENV, NET]).lower()
    for word in SECRETS:
        if word != "f00dcafe":
            assert word.lower() in held, word
    text = reports(home)[which]
    for word in [*SECRETS, *home.data["devices"]]:
        assert word.lower() not in text.lower(), word
    assert not re.search(r"\d{4}-\d\d-\d\d|\d\d:\d\d", text)
    assert not re.search(r"(?i)0x[0-9a-f]{4}", text)


def test_device_report_says_what_a_helper_asks_for(home):
    text = reports(home)["device"]
    assert "Role: End device" in text and "Power: battery" in text
    assert "Vend [name] [address]" in text and "`Mod-1 [entity] [address]`" in text
    assert "Average of the last 24 hours: 50" in text
    assert "Last 24 hours: 2" in text
    assert "Route: This device → Router A (" in text and "link 61 → Coordinator, link 140" in text
    assert "- Weak" in text or KIND_LABELS["weak_signal"] in text
    assert KIND_LABELS["maintenance_due"] not in text
    assert "Times offline in 30 days: 1. Latest: 30 h ago, for 30 h" in text
    assert "Network: Zigbee2MQTT `2.14.4`" in text and "Zigbee channel: 15" in text
    assert "Size: 3 devices (2 routers, 1 end device, 1 on battery, 1 offline now)" in text


def test_network_report(home):
    text = reports(home)["network"]
    assert f"{KIND_LABELS['weak_signal']}: 2 (" in text
    # The problem about the network itself names no device.
    assert f"{KIND_LABELS['channel_overlap']}: 1\n" in text
    assert "4 devices dropped together, likely cause: a router went offline" in text
    assert "3 devices dropped together\n" in text
    assert "1 device connected to it" in text
    assert "### Offline now" in text


def test_labels_are_the_same_all_through_a_report(home):
    text = reports(home)["network"]
    # The busiest router comes first and is A; the offline one is B wherever it is mentioned.
    assert re.search(r"### Offline now\n\n- Router B: ", text)
    assert re.search(r"Router B: .*offline\n", text)
    assert re.search(rf"{KIND_LABELS['weak_signal']}: 2 \(Device 1, Router B\)", text)


def test_letters():
    assert [hr._letters(n) for n in (0, 25, 26, 27, 51, 52)] == ["A", "Z", "AA", "AB", "AZ", "BA"]


@pytest.mark.parametrize(
    "raw",
    [
        "`](https://evil.example) @someone",
        "a\n\n# Big\n![x](http://evil.example/a.png)",
        "@org/team <img src=x>",
        "``@x``",
    ],
)
def test_a_devices_text_cannot_make_markdown(raw):
    shown = hr.Cleaner([], [])(raw)
    assert shown[0] == shown[-1] == "`" and shown.count("`") == 2
    assert "\n" not in shown and "evil.example" not in shown


def test_cleaner():
    clean = hr.Cleaner(["Plug", "Hall"], ["nas"])
    assert clean("Smart Plug Mini") == "`Smart [name] Mini`"
    # Zigbee2MQTT's own words for a model it knows stay.
    assert clean("Smart Plug Mini", True) == "`Smart Plug Mini`"
    assert clean("_TZE200_ztvwu4nk") == "`_TZE200_ztvwu4nk`"
    assert clean("2.0.0.12") == "`2.0.0.12`"
    assert clean("10.0.0.12") == "`[address]`"
    assert clean("fe80::1:2:3") == "`[address]`"
    assert clean("on nas, nasal") == "`on [host], nasal`"
    assert clean("x" * 500).endswith("…`")
    assert [clean(x) for x in (None, "", " \n", True, {"a": 1}, ["x"])] == [None] * 6
    # A secret that the length limit would cut in half is still recognised.
    assert "aabbccdd" not in clean("y" * 50 + " 00112233aabbccdd")


def test_a_route_that_loops_or_a_bad_record_still_gives_a_report(home):
    stored = home.data["devices"]
    stored[ROUTER_B]["routing"]["parent"] = {"ieee": SENSOR, "lqi": "x"}
    stored[SENSOR].update(outages=[None, {"start": "bad"}], update=None, lqi=float("nan"), battery="?", type="Odd")
    text = home.helper_report(ENV, HOSTS, ieee=SENSOR)
    assert "Route: This device → Router A" in text and "nan" not in text and "Odd" not in text


def test_unknown_device_or_network(home):
    assert home.helper_report(ENV, HOSTS, ieee="0xf00dcafe000000ff") is None
    assert home.helper_report(ENV, HOSTS, instance="other") is None
    assert home.helper_report(ENV, HOSTS) is None


@pytest.fixture
def get(home, monkeypatch):
    import main  # noqa: F401 - web_server reads the state main builds, so main loads first
    import web_server

    names = web_server.Handler._get.__globals__
    monkeypatch.setitem(names, "tracker", home)
    monkeypatch.setitem(names, "feedback_environment", lambda: dict(ENV))
    monkeypatch.setitem(names, "feedback_hosts", lambda: HOSTS)

    def ask(path: str, view=None) -> tuple[int, dict]:
        handler = object.__new__(web_server.Handler)
        handler.path = path
        answers = []
        handler._allowed = lambda: True
        handler._demo_view = lambda: view
        handler._json = lambda status, payload: answers.append((status, payload))
        handler._get()
        return answers[0]

    return ask


def test_route(get):
    status, answer = get(f"/api/helper_report?ieee={SENSOR}")
    assert status == 200 and answer["markdown"].startswith("## Shepherd report: one device")
    status, answer = get(f"/api/helper_report?net={NET}")
    assert status == 200 and answer["markdown"].startswith("## Shepherd report: one network")
    assert get("/api/helper_report")[0] == 404
    assert get("/api/helper_report?ieee=../x")[0] == 404


def test_route_in_the_demo_reads_only_the_demo_home(get, tmp_path):
    demo.build(tmp_path / "demo", START)
    view = demo.DemoSource(tmp_path / "demo")
    status, answer = get("/api/helper_report?net=zigbee2mqtt", view)
    assert status == 200 and "2026.12.3" not in answer["markdown"]
    for record in view.tracker.data["devices"].values():
        assert record["friendly_name"] not in answer["markdown"] or record["type"] == "Coordinator"
        assert record["ieee"] not in answer["markdown"]
    assert get(f"/api/helper_report?ieee={SENSOR}", view)[0] == 404
    print(answer["markdown"])
