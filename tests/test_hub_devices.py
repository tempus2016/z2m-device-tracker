"""Philips Hue and deCONZ devices read from Home Assistant (invented data)."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import threading
from pathlib import Path

import hub_devices as hubs
import pytest
import sources
import wifi
import yaml
from ha import identifier_ieee
from health import CHECKS
from zha import sources as read_sources

ROOT = Path(__file__).resolve().parents[1]
IEEE = "f0:0d:ca:fe:00:00:00:01"
T1, T2, T3 = (f"2027-01-15T{hour}:00:00+00:00" for hour in ("08", "09", "10"))
ENTRY = {"entry_id": "e1", "domain": "hue", "state": "loaded"}


def dev(id_, domain="hue", ident=None, zigbee=None, via="bridge", entry="e1", **extra):
    return {
        "id": id_,
        "config_entries": [entry],
        "identifiers": [[domain, ident or f"uuid-{id_}"]],
        "connections": [["zigbee", zigbee]] if zigbee else [],
        "via_device_id": via,
        "name": f"Sim {id_}",
        **extra,
    }


def ent(entity_id, device, platform="hue", **extra):
    return {"entity_id": entity_id, "device_id": device, "platform": platform, **extra}


def st(entity_id, value, at=T1, **attrs):
    return {"entity_id": entity_id, "state": value, "last_updated": at, "last_reported": T2, "attributes": attrs}


BAT = {"device_class": "battery", "unit_of_measurement": "%"}
BRIDGE = dev("bridge", via=None, model="Hue Bridge", connections=[["mac", "02:00:00:00:00:01"]])
REGISTRY = [
    BRIDGE,
    dev("lamp", zigbee=IEEE, model="Hue white lamp", model_id="LWB010", sw_version="1.122.2", area_id="hall"),
    dev("remote", zigbee="F0:0D:CA:FE:00:00:00:02", model="Hue dimmer switch"),
    dev("room", entry_type="service", model="Room"),
    dev("bare", zigbee="f0:0d:ca:fe:00:00:00:03"),
]
ENTITIES = [
    ent("light.lamp", "lamp"),
    ent("sensor.lamp_link", "lamp", translation_key="zigbee_connectivity"),
    ent("sensor.lamp_power", "lamp", platform="powercalc"),
    ent("sensor.remote_battery", "remote"),
    ent("event.remote_button", "remote"),
    ent("light.room", "room"),
    ent("sensor.bridge_x", "bridge"),
]


def states(lamp="on", remote="80", link="connected", at=T1):
    return [
        st("light.lamp", lamp, at),
        st("sensor.lamp_link", link, at),
        st("sensor.lamp_power", "4", T2),
        st("sensor.remote_battery", remote, at, **BAT),
        st("event.remote_button", "unknown", at),
    ]


class FakeSocket:
    """Home Assistant's websocket, answering from the test's data."""

    def __init__(self, **data):
        self.data = data
        self.sent: list[dict] = []
        self.replies: list[dict] = []

    def send(self, text):
        message = json.loads(text)
        self.sent.append(message)
        key = message["type"]
        if key == "render_template":
            self.replies += [
                {"id": message["id"], "success": True, "result": None},
                {
                    "id": message["id"],
                    "type": "event",
                    "event": {
                        "result": [s for s in self.data["states"] if s["entity_id"] in message["variables"]["ids"]]
                    },
                },
            ]
            return
        self.replies.append({"id": message["id"], "success": True, "result": self.data.get(key.split("/")[0])})
        if key == "config/device_registry/list":
            self.replies[-1]["result"] = self.data["registry"]
        elif key == "config/entity_registry/list":
            self.replies[-1]["result"] = self.data["entities"]
        elif key == "config/area_registry/list":
            self.replies[-1]["result"] = [{"area_id": "hall", "name": "Sim hall"}]

    def recv(self):
        return json.dumps(self.replies.pop(0))


def socket(**over):
    return FakeSocket(
        **{"config_entries": [ENTRY], "registry": REGISTRY, "entities": ENTITIES, "states": states(), **over}
    )


@pytest.fixture
def source(make_tracker):
    return hubs.HubSource(hubs.HUBS["hue"], make_tracker(["hue"]), lambda: None, threading.Event())


def by_name(source):
    return {r["friendly_name"]: r for r in source.tracker.data["devices"].values()}


def test_options_labels_and_registry():
    assert read_sources({}) == {"z2m"}
    assert read_sources({"hue": True, "deconz": True}) == {"z2m", "hue", "deconz"}
    assert read_sources({"zigbee_stack": "zha", "hue": True}) == {"z2m", "hue"}
    config = yaml.safe_load((ROOT / "z2m_tracker/config.yaml").read_text(encoding="utf-8"))
    labels = yaml.safe_load((ROOT / "z2m_tracker/translations/en.yaml").read_text(encoding="utf-8"))["configuration"]
    assert {k for k, s in sources.REGISTRY.items() if s.hub} == set(hubs.HUBS)
    for key, hub in hubs.HUBS.items():
        assert config["options"][key] is False and config["schema"][key] == "bool?" and key in labels
        assert sources.label(key) == hub.label and sources.is_hub(key) and sources.via_ha(key)
    assert not sources.is_hub("zigbee2mqtt") and not sources.is_hub("wifi")


def test_only_checks_with_data_are_offered():
    offered = {c[0] for c in sources.usable_checks(CHECKS, {"hue"})}
    assert {"offline", "battery_low", "network_offline", "flapping"} <= offered
    assert not offered & {
        "weak_signal",
        "signal_drop",
        "late",
        "silent",
        "update",
        "lqi_stuck",
        "frozen",
        "ghost_router",
    }


def test_address_from_connection_or_v1_identifier():
    assert hubs.ieee_of(dev("a", zigbee=IEEE.upper())) == IEEE
    assert hubs.ieee_of(dev("a", ident=IEEE)) == IEEE
    assert hubs.ieee_of(dev("a")) is None


def test_keys_survive_the_v1_to_v2_move_and_never_match_a_zigbee_address():
    v1, v2 = (hubs.with_keys([d], "0xff48")[0]["_key"] for d in (dev("x", ident=IEEE), dev("y", zigbee=IEEE)))
    assert v1 == v2 and re.fullmatch(r"0xff48[0-9a-f]{12}", v1)
    assert hubs.with_keys([dev("y", zigbee=IEEE)], "0xff64")[0]["_key"] != v1
    two = hubs.with_keys([dev("x", zigbee=IEEE), dev("y", zigbee=IEEE)], "0xff48")
    assert len({d["_key"] for d in two}) == 2
    # Nor is a Hue device's identifier taken for a Zigbee2MQTT or ZHA one.
    assert identifier_ieee(["hue", IEEE]) is None and identifier_ieee(["deconz", IEEE]) is None


def test_found_counts_devices_not_rooms_or_bridges():
    group = dev("g", "deconz", model=hubs.DECONZ_GROUP, via="gw")
    gateway = dev("gw", "deconz", via=None, entry_type="service")
    assert hubs.found(REGISTRY) == {"hue": 3}
    assert hubs.found([gateway, group]) == {} and hubs.found([]) == {} and hubs.found(None) == {}
    assert hubs.found([BRIDGE]) == {}
    assert hubs.found([gateway, group, dev("s", "deconz", via="gw", zigbee=IEEE)]) == {"deconz": 1}


def test_a_poll_feeds_the_tracker(source):
    assert source.poll(socket()) == 2
    records = by_name(source)
    assert set(records) == {"Sim lamp", "Sim remote"}
    lamp, remote = records["Sim lamp"], records["Sim remote"]
    assert lamp["availability"] == "online" and lamp["last_seen"].startswith("2027-01-15T08:00:00")
    assert lamp["area"] == "Sim hall" and lamp["software_build_id"] == "1.122.2" and lamp["model_id"] == "LWB010"
    assert lamp["hub"] == {"address": IEEE, "link": "connected"} and lamp.get("lqi") is None
    assert remote["battery"] == 80 and remote["power_source"] == "Battery"
    page = {d["friendly_name"]: d for d in json.loads(source.tracker.snapshot_json())["devices"]}["Sim lamp"]
    assert page["protocol"] == "hue" and page["ha_device_id"] == "lamp" and "strip" not in page


def test_offline_comes_from_the_hubs_own_entities(source):
    """Another integration's sensor and the always-available connectivity sensor don't keep it online."""
    source.poll(socket())
    source.poll(socket(states=states(lamp="unavailable", link="disconnected", at=T2)))
    lamp = by_name(source)["Sim lamp"]
    assert lamp["availability"] == "offline" and lamp["last_seen"].startswith("2027-01-15T08:00:00")
    assert lamp["hub"]["link"] == "disconnected" and len(lamp["outages"]) == 1
    source.poll(socket(states=states(at=T2)))
    assert by_name(source)["Sim lamp"]["availability"] == "online"


def test_readings():
    own = hubs.own_entities(
        [ent("binary_sensor.m", "m"), ent("event.b", "b"), ent("sensor.l", "l", translation_key="zigbee_connectivity")],
        "hue",
    )
    read = hubs.hub_readings(
        own, [st("binary_sensor.m", "off", battery_level=55), st("event.b", "unknown"), st("sensor.l", "disconnected")]
    )
    assert read["m"]["battery"] == 55  # Hue API v1: an attribute, not a sensor
    assert read["b"]["available"] is True and read["b"]["changed_at"] is None
    assert read["l"]["available"] is False and read["l"]["link"] == "disconnected"
    low = hubs.hub_readings([ent("binary_sensor.d", "d")], [st("binary_sensor.d", "on", device_class="battery")])
    assert low["d"]["battery_low"] is True and low["d"]["battery"] is None
    zero = hubs.hub_readings([ent("sensor.d", "d")], [st("sensor.d", "0", **BAT)])
    assert zero["d"]["battery"] == 0
    assert hubs.hub_readings(own, []) == {}


def test_a_home_assistant_restart_is_not_a_change(source):
    source.poll(socket())
    source.apply(None, {}, set())
    source.poll(socket(states=states(at=T2)))
    assert by_name(source)["Sim lamp"]["last_seen"].startswith("2027-01-15T08:00:00")
    source.apply(None, {}, set())
    source.poll(socket(states=states(lamp="off", at=T3)))
    assert by_name(source)["Sim lamp"]["last_seen"].startswith("2027-01-15T10:00:00")


def test_integration_not_loaded_is_the_network_offline(source):
    with pytest.raises(hubs.HubUnavailable):
        source.poll(socket(config_entries=[{**ENTRY, "state": "setup_retry"}]))
    # Ignored, disabled or missing: not set up, so nothing is wrong.
    for entries in ([], [{**ENTRY, "state": "not_loaded", "source": "ignore"}], [{**ENTRY, "disabled_by": "user"}]):
        assert source.select(entries, REGISTRY, ENTITIES) == ([], set())


def test_every_device_gone_at_once_is_the_hub(source):
    many = [dev(f"d{n}", zigbee=f"f0:0d:ca:fe:00:00:01:0{n}") for n in range(hubs.ALL_DOWN_MIN)]
    own = [ent(f"light.d{n}", f"d{n}") for n in range(len(many))]
    down = [st(e["entity_id"], "unavailable") for e in own]
    source.poll(socket(registry=[BRIDGE, *many], entities=own, states=[st(e["entity_id"], "on") for e in own]))
    with pytest.raises(hubs.HubUnavailable):
        source._registry = (0.0, [], [])
        source.poll(socket(registry=[BRIDGE, *many], entities=own, states=down))
    source.apply(None, {}, set())
    tracker = source.tracker
    assert {r["availability"] for r in tracker.data["devices"].values()} == {"online"}
    tracker.data["bridges"]["hue"]["since"] = T1
    issue = next(i for i in tracker._network_issues(1_800_100_000.0) if i["kind"] == "network_offline")
    assert issue["msg"] == "network_offline_hub" and issue["params"]["hub"] == "Philips Hue"
    assert "Zigbee2MQTT" not in issue["title"] + issue["detail"]


def test_no_silence_check_even_with_a_reporting_profile(source):
    source.poll(socket())
    tracker = source.tracker
    tracker.started = 0.0
    for record in tracker.data["devices"].values():
        record.update(report_profile="custom", report_every=600, last_seen="2020-01-01T00:00:00+00:00")
    tracker.evaluate_health()
    assert not {i["kind"] for i in tracker.issues} & {"late", "silent", "frozen", "weak_signal"}


def test_same_address_in_zigbee2mqtt_stays_apart(make_tracker):
    tracker = make_tracker(["zigbee2mqtt", "hue"])
    z2m = "0x" + IEEE.replace(":", "")
    tracker.apply_device_list(
        "zigbee2mqtt", [{"ieee_address": z2m, "friendly_name": "Sim lamp", "type": "Router", "definition": {}}]
    )
    hubs.HubSource(hubs.HUBS["hue"], tracker, lambda: None, threading.Event()).poll(socket())
    devices = tracker.data["devices"]
    assert devices[z2m]["instance"] == "zigbee2mqtt" and devices[z2m]["status"] == "active"
    assert sum(r["friendly_name"] == "Sim lamp" for r in devices.values()) == 2


def test_wifi_leaves_a_hub_that_has_its_own_source():
    options = {"wifi_integrations": ["hue", "shelly"]}
    assert wifi.ticked_domains(options) == {"hue", "shelly"}
    assert wifi.ticked_domains({**options, "hue": True}) == {"shelly"}
    assert [c["domain"] for c in wifi.integration_choices([ENTRY], REGISTRY, set())] == ["hue"]
    assert wifi.integration_choices([ENTRY], REGISTRY, set(), claimed={"hue"}) == []


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_page_hub_names_match_the_app():
    core = (ROOT / "z2m_tracker/app/www/js/core.js").read_text(encoding="utf-8")
    line = next(x for x in core.splitlines() if "const HUBS = " in x)
    out = subprocess.run(["node", "-e", f"{line} console.log(JSON.stringify(HUBS))"], capture_output=True, text=True)
    assert json.loads(out.stdout) == {key: hub.label for key, hub in hubs.HUBS.items()}
    texts = json.loads((ROOT / "z2m_tracker/app/www/i18n/en.json").read_text(encoding="utf-8"))
    assert all(f"hub.link.{state}" in texts for state in hubs.LINK_STATES)
    assert all(f"devices.protocol.{key}" in texts for key in hubs.HUBS)


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_the_page_draws_hub_devices_escaped_and_without_a_signal():
    js = ROOT / "z2m_tracker/app/www/js"
    core, lazy, network = ((js / f"{n}.js").read_text(encoding="utf-8") for n in ("core", "lazy", "network"))
    names = ("  const HUBS = ", "  const isHub = ", "  const seenAgo = ")
    code = "\n".join(x for x in core.splitlines() if x.startswith(names))
    code += re.search(r"  const hubCard = .*?\n  \};", lazy, re.S).group(0)
    code += re.search(r"  const hubDevicesCard = .*?\n  \};", network, re.S).group(0)
    script = (
        """const esc = (s) => String(s ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;");
        const t = (k) => k, th = t, ic = () => "", term = (k, v) => v, relTime = () => "ago", batColor = () => "c", batLow = () => 15;
        const nameOf = (d) => d.friendly_name, deviceLine = (d) => d.model || "", collator = { compare: (a, b) => (a < b ? -1 : 1) };
        const emptyState = (i, title) => title;
        const dev = (friendly_name, more) => ({ ieee: friendly_name, friendly_name, instance: "hue", protocol: "hue", status: "active", ...more });
        const state = { data: { devices: [dev("B", { battery: 0 }), dev("A<b>", { hub: { address: "<x>", link: "connected" }, last_seen: "x" }), dev("C", { availability: "offline" })] } };
        """
        + code
        + """
        console.log(JSON.stringify([hubDevicesCard("hue"), hubDevicesCard("deconz"), ...state.data.devices.map(hubCard)]));"""
    )
    done = subprocess.run(["node", "-e", script], capture_output=True, text=True)
    assert not done.returncode, done.stderr
    table, empty, plain, linked, _ = json.loads(done.stdout)
    assert re.findall(r'data-open="([^"]*)"', table) == ["C", "B", "A&lt;b>"]  # offline, then lowest battery
    assert "0 %" in table and "hub.no_change" in table and "time.never" not in table and "<b>" not in table
    assert "hub.empty" in empty
    assert "hub.link_hint" in plain and "hub.no_signal" in plain and "undefined" not in plain
    assert "hub.link.connected" in linked and "&lt;x>" in linked and "hub.link_hint" not in linked
