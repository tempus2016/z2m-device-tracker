"""Device settings that changed by themselves, putting them back, and copying them to the same model."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import device_settings as engine
import health
import pytest
import sources
import tracker_settings
from conftest import coordinator, send, z2m_device

PLUG = "0xf00dcafe00000c01"
TWIN = "0xf00dcafe00000c02"
BATTERY = "0xf00dcafe00000c03"
OTHER = "0xf00dcafe00000c04"
JS = Path(__file__).parent.parent / "z2m_tracker/app/www/js"


def config(prop: str, kind: str = "numeric", access: int = 7, **extra) -> dict:
    return {"type": kind, "property": prop, "name": prop, "access": access, "category": "config", **extra}


EXPOSES = [
    config("led", "binary", value_on="ON", value_off="OFF"),
    config("sensitivity", "enum", values=["low", "medium", "high"]),
    config("fade_time", value_min=0, value_max=60),
    config("temperature_calibration", value_min=-5, value_max=5),
    config("countdown", access=3),
    config("factory_reset", "enum", values=["a", "b"]),
    {"type": "numeric", "property": "power", "access": 1},
]
START = {"led": "ON", "sensitivity": "high", "fade_time": 5, "temperature_calibration": 1.5, "countdown": 0}
FACTORY = {**START, "led": "OFF", "sensitivity": "low"}


def device(ieee: str, name: str, dtype: str = "Router", exposes=EXPOSES, model: str = "PL-1", **extra) -> dict:
    entry = z2m_device(ieee, name, dtype, **extra)
    entry["definition"] = {**entry["definition"], "model": model, "exposes": exposes}
    return entry


def devices(**extra) -> list[dict]:
    return [
        coordinator(),
        device(PLUG, "Plug", **extra),
        device(TWIN, "Twin"),
        device(BATTERY, "Remote", "EndDevice"),
        device(OTHER, "Other", model="PL-2"),
    ]


def event(kind: str, ieee: str = PLUG, name: str = "Plug", **data) -> dict:
    return {"type": kind, "data": {"ieee_address": ieee, "friendly_name": name, **data}}


@pytest.fixture
def home(tracker, clock, monkeypatch):
    sent: list = []
    tracker.sent = sent
    tracker.publish = lambda topic, payload: sent.append((topic, payload))
    monkeypatch.setattr(tracker_settings, "SEND_GAP", 0)
    monkeypatch.setattr(tracker_settings, "CONFIRM_SECONDS", 0)
    send(tracker, "bridge/devices", devices())
    for name in ("Plug", "Twin", "Remote", "Other"):
        send(tracker, name, START)
    clock.advance(days=3)
    return tracker


def drift(tracker, ieee: str = PLUG) -> dict:
    return {r["key"]: r for r in tracker.settings_drift(tracker.data["devices"][ieee])}


# ------------------------------------------------------------------ pure logic


def test_kind_tells_a_child_lock_from_a_lock():
    lock = {"type": "lock", "features": [{"property": "state"}]}
    assert engine.kind([lock]) == "lock"
    assert engine.kind([{"type": "lock", "features": [{"property": "child_lock"}]}]) is None
    assert engine.kind([{"type": "cover", "features": []}]) == "cover"
    assert engine.kind(None) is None


def test_what_is_never_sent():
    assert engine.blocked("led", None) is None
    assert engine.blocked("auto_lock_time", "lock") == "lock"
    assert engine.blocked("motor_direction", "cover") == "moves"
    assert engine.blocked("led", "cover") is None
    assert engine.blocked("alarm", None) == "action"
    assert engine.blocked("valve_boost", None) == "action"
    assert engine.blocked("temperature_calibration", None) is None
    assert engine.blocked("temperature_calibration", None, copying=True) == "unit"


def test_a_command_explains_its_value():
    assert engine.explained(("on", 0), "ON", 3600)
    assert not engine.explained(("on", 0), "OFF", 3600)
    assert engine.explained(("toggle", 0), "OFF", 5)
    assert not engine.explained(None, "OFF", 5)


def test_a_setting_that_keeps_moving_is_live():
    moves: dict = {}
    for n in range(3):
        assert not engine.live("mode_time", moves, n * 100)
        engine.moved(moves, "mode_time", n * 100)
    assert engine.live("mode_time", moves, 300)
    assert not engine.live("mode_time", moves, 300 + engine.LIVE_GAP)


# ------------------------------------------------------------------ noticing


def test_changes_after_pairing_again_are_listed(home, clock):
    send(home, "bridge/event", event("device_joined"))
    clock.advance(hours=1)
    send(home, "Plug", {**START, "led": "OFF"})

    rows = drift(home)
    assert set(rows) == {"led"}
    assert (rows["led"]["was"], rows["led"]["now"], rows["led"]["why"]) == ("ON", "OFF", "rejoined")
    assert rows["led"]["blocked"] is None


def test_the_old_value_coming_back_clears_it(home):
    send(home, "bridge/event", event("device_joined"))
    send(home, "Plug", FACTORY)
    send(home, "Plug", {**FACTORY, "led": "ON"})
    assert set(drift(home)) == {"sensitivity"}
    send(home, "Plug", START)
    assert "settings_drift" not in home.data["devices"][PLUG]


def test_firmware_and_restart_are_reasons(home, clock):
    send(home, "bridge/devices", devices(software_build_id="1.0"))
    send(home, "bridge/devices", devices(software_build_id="2.0"))
    # The announce that follows doesn't shorten the watch.
    send(home, "bridge/event", event("device_announce"))
    clock.advance(hours=2)
    send(home, "Plug", {**START, "fade_time": 0})
    assert drift(home)["fade_time"]["why"] == "firmware"

    send(home, "bridge/event", event("device_announce", TWIN, "Twin"))
    clock.advance(minutes=30)
    send(home, "Twin", {**START, "fade_time": 0})
    assert drift(home, TWIN) == {}


def test_one_change_by_hand_is_the_new_normal(home):
    send(home, "Plug", {**START, "led": "OFF"})
    send(home, "Plug", {**START, "led": "OFF", "fade_time": 9})
    assert drift(home) == {}


def test_several_at_once_look_like_a_reset(home):
    send(home, "Plug", FACTORY)
    assert {r["why"] for r in drift(home).values()} == {"reset"}


def test_commands_never_nag(home):
    send(home, "bridge/event", event("device_joined"))
    send(home, "Plug/set", {"led": "OFF", "sensitivity": "low"})
    send(home, "Plug", FACTORY)
    assert drift(home) == {}
    # And a command that changes a listed setting settles it.
    send(home, "Plug", {**FACTORY, "fade_time": 0})
    assert set(drift(home)) == {"fade_time"}
    send(home, "Plug/set/fade_time", "20")
    send(home, "Plug", {**FACTORY, "fade_time": 20})
    assert drift(home) == {}


def test_an_endpoint_command_counts_for_that_endpoint(home):
    exposes = [config("led_l1", "binary", value_on="ON", value_off="OFF"), config("fade_time")]
    send(home, "bridge/devices", [coordinator(), device(PLUG, "Plug", exposes=exposes)])
    send(home, "Plug", {"led_l1": "ON", "fade_time": 5})
    send(home, "bridge/event", event("device_joined"))
    send(home, "Plug/l1/set", {"led": "OFF"})
    send(home, "Plug", {"led_l1": "OFF", "fade_time": 6})
    assert set(drift(home)) == {"fade_time"}


def test_live_values_and_new_devices_are_left_out(home, clock):
    send(home, "bridge/event", event("device_joined"))
    send(home, "Plug", {**START, "countdown": 30})
    assert drift(home) == {}
    new = "0xf00dcafe00000c09"
    send(home, "bridge/devices", [*devices(), device(new, "New")])
    send(home, "New", START)
    send(home, "New", FACTORY)
    assert drift(home, new) == {}


def test_what_changed_while_away_is_not_blamed(home, make_tracker, clock):
    home.save()
    again = make_tracker()
    again.load()
    send(again, "bridge/devices", devices())
    send(again, "Plug", FACTORY)
    assert drift(again) == {}


def test_drift_survives_a_restart_and_a_new_model_drops_it(home, make_tracker):
    send(home, "Plug", FACTORY)
    home.save()
    again = make_tracker()
    again.load()
    assert drift(again) == {}  # The definition hasn't come yet.
    send(again, "bridge/devices", devices())
    assert set(drift(again)) == {"led", "sensitivity"}
    send(again, "bridge/devices", [coordinator(), device(PLUG, "Plug", model="PL-9"), *devices()[2:]])
    assert drift(again) == {}


# ------------------------------------------------------------------ the check and the page


def page(tracker, ieee: str = PLUG) -> dict:
    tracker._snapshot = None
    return next(d for d in json.loads(tracker.snapshot_json())["devices"] if d["ieee"] == ieee)


def test_the_health_line(home):
    send(home, "Plug", FACTORY)
    home.evaluate_health()
    issue = next(i for i in page(home)["issues"] if i["kind"] == "settings_drift")
    assert (issue["severity"], issue["msg"]) == ("info", "settings_drift_reset")
    assert issue["params"]["names"] == "led, sensitivity"
    assert "settings_drift" in {c[0] for c in health.CHECKS}
    assert "settings_drift" in sources.HA_UNUSED_CHECKS
    home.keep_settings(PLUG, ["led", "sensitivity"])
    home.evaluate_health()
    assert not [i for i in page(home)["issues"] if i["kind"] == "settings_drift"]


def test_the_page_gets_rows_not_the_store(home):
    send(home, "bridge/event", event("device_joined"))
    send(home, "Plug", FACTORY)
    item = page(home)
    assert {r["key"] for r in item["settings_drift"]} == {"led", "sensitivity"}
    assert "settings_watch" not in item and "settings_moves" not in item


def test_the_page_leaves_out_settings_the_model_does_not_have(home):
    home.data["devices"][PLUG]["device_settings"]["occupancy_timeout"] = 90
    shown = page(home)["device_settings"]
    assert "led" in shown and "occupancy_timeout" not in shown


def test_every_reason_has_its_texts():
    en = json.loads((JS.parent / "i18n/en.json").read_text(encoding="utf-8"))
    for why in [*engine.WINDOWS, "reset"]:
        assert f"devset.why.{why}" in en and f"issue.settings_drift_{why}.detail" in en
    for reason in ("lock", "moves", "action", "gone"):
        assert f"devset.blocked.{reason}" in en


# ------------------------------------------------------------------ keep, put back, check now


def test_keep(home):
    send(home, "Plug", FACTORY)
    assert home.keep_settings(PLUG, ["led"]) == {"ok": True, "kept": ["led"]}
    assert set(drift(home)) == {"sensitivity"}
    assert not home.keep_settings(PLUG, ["led"])["ok"]
    assert not home.keep_settings(PLUG, "led")["ok"]
    send(home, "Plug", FACTORY)
    assert set(drift(home)) == {"sensitivity"}


def test_put_back_waits_for_the_device(home, monkeypatch):
    send(home, "Plug", FACTORY)
    monkeypatch.setattr(tracker_settings, "sleep", lambda s: None)

    def answer(topic, payload):
        home.sent.append((topic, payload))
        send(home, "Plug", {**FACTORY, "led": payload["led"]})

    home.publish = answer
    result = home.restore_settings(PLUG, ["led", "sensitivity", "fade_time"])
    assert home.sent == [("zigbee2mqtt/Plug/set", {"led": "ON", "sensitivity": "high"})]
    row = result["results"][0]
    assert (row["done"], row["waiting"], row["sleepy"]) == (["led"], ["sensitivity"], False)
    assert set(drift(home)) == {"sensitivity"}


def test_nothing_is_sent_to_an_offline_device_or_a_lock(home):
    send(home, "Plug", FACTORY)
    send(home, "Plug/availability", {"state": "offline"})
    assert home.restore_settings(PLUG, ["led"])["results"][0]["error"] == "The device is offline"
    lock = [{"type": "lock", "features": [{"property": "state"}]}, *EXPOSES]
    send(home, "bridge/devices", [coordinator(), device(PLUG, "Plug", exposes=lock), *devices()[2:]])
    assert drift(home)["led"]["blocked"] == "lock"
    assert not home.restore_settings(PLUG, ["led"])["ok"]
    assert home.sent == []


def test_check_now_asks_only_for_readable_settings(home, clock):
    result = home.check_settings(PLUG)
    assert (result["asked"], result["sleepy"]) == (4, False)
    topic, payload = home.sent[0]
    assert topic == "zigbee2mqtt/Plug/get" and "countdown" not in payload
    send(home, "Plug", {**START, "fade_time": 1})
    assert drift(home)["fade_time"]["why"] == "check"
    assert home.check_settings(BATTERY)["sleepy"]
    assert not home.check_settings("0xf00dcafe0000ffff")["ok"]


# ------------------------------------------------------------------ copying


def test_preview_lists_the_same_model_only(home):
    home.data["devices"][BATTERY]["critical"] = True
    preview = home.copy_preview(PLUG)
    assert set(preview["settings"]) == {"led", "sensitivity", "fade_time"}
    assert {x["key"]: x["why"] for x in preview["left_out"]} == {
        "temperature_calibration": "unit",
        "countdown": "action",
    }
    targets = {t["ieee"]: t for t in preview["targets"]}
    assert set(targets) == {TWIN, BATTERY}
    assert targets[TWIN]["values"]["led"] == "ON" and targets[TWIN]["refused"] is None
    assert targets[BATTERY]["refused"] == "It is marked critical" and targets[BATTERY]["sleepy"]
    assert home.copy_preview("0xf00dcafe0000ffff") is None


def test_copy_sends_only_what_differs(home):
    send(home, "Twin", {**START, "led": "OFF"})
    result = home.copy_settings_to(PLUG, ["led", "fade_time", "temperature_calibration"], [TWIN, BATTERY, OTHER, PLUG])
    assert home.sent == [("zigbee2mqtt/Twin/set", {"led": "ON"})]
    rows = {r["ieee"]: r for r in result["results"]}
    assert (rows[TWIN]["waiting"], rows[TWIN]["same"]) == (["led"], ["fade_time"])
    assert rows[BATTERY]["same"] == ["led", "fade_time"] and rows[BATTERY]["sleepy"]
    assert "same model" in rows[OTHER]["error"] and "same model" in rows[PLUG]["error"]


def test_copy_leaves_out_what_a_target_does_not_accept(home):
    small = [config("fade_time", value_min=0, value_max=3), EXPOSES[0]]
    send(home, "bridge/devices", [coordinator(), device(PLUG, "Plug"), device(TWIN, "Twin", exposes=small)])
    result = home.copy_settings_to(PLUG, ["led", "fade_time"], [TWIN])
    assert result["results"][0]["left_out"] == ["fade_time"]


def test_a_critical_device_is_refused_by_the_server_too(home):
    home.data["devices"][TWIN]["critical"] = True
    result = home.copy_settings_to(PLUG, ["led"], [TWIN])
    assert result["results"][0]["error"] == "It is marked critical"
    assert not home.copy_settings_to(PLUG, [], [TWIN])["ok"]
    assert not home.copy_settings_to(PLUG, ["led"], [])["ok"]
    assert home.sent == []


# ------------------------------------------------------------------ routes and drawing


def test_routes(home, monkeypatch):
    main = pytest.importorskip("main")
    import routes_devices

    monkeypatch.setattr(routes_devices, "tracker", home)
    from routes import POST_ROUTES

    assert main
    send(home, "Plug", FACTORY)
    assert POST_ROUTES["/api/device_settings/keep"]({"keys": ["led"]}, PLUG)[0] == 200
    assert POST_ROUTES["/api/device_settings/keep"]({}, PLUG)[0] == 400
    assert POST_ROUTES["/api/device_settings/restore"]({"keys": ["sensitivity"]}, PLUG)[0] == 200
    assert POST_ROUTES["/api/device_settings/check"]({}, PLUG)[0] == 200
    with home._settings_busy:
        assert POST_ROUTES["/api/device_settings/copy"]({"keys": ["fade_time"], "targets": [TWIN]}, PLUG)[0] == 409


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_the_card_escapes_and_offers_the_right_buttons():
    source = (JS / "device.js").read_text(encoding="utf-8")
    part = source[source.index("  const setName = (key)") : source.index("  const aboutCard = (d) =>")]
    row = {"key": "<b>led", "was": "<i>", "now": False, "at": "", "why": "reset", "blocked": None}
    base = {"ieee": PLUG, "status": "active", "model": "PL-1", "vendor": "V", "device_settings": {"<b>led": False}}
    cases = [
        {**base, "settings_drift": [row, {**row, "key": "x", "blocked": "lock"}]},
        base,
        {**base, "status": "removed"},
    ]
    harness = (
        'const esc=(s)=>String(s).replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/"/g,"&quot;");'
        "const t=(k,v)=>k+(v?JSON.stringify(v):''),th=(k,v)=>esc(t(k,v)),ic=()=>'',cap=(s)=>s,fmtDate=(s)=>s;"
        "const isZha=()=>false,viaHa=()=>false,expertOn=()=>true;"
        "const kv=(rows)=>rows.map(([k,v])=>k+'='+esc(v)).join();"
        f"const state={{data:{{devices:[{{ieee:'x',status:'active',model:'PL-1',vendor:'V'}}]}}}};{part}"
        f"process.stdout.write(JSON.stringify({json.dumps(cases)}.map(settingsBody)));"
    )
    drifted, quiet, removed = json.loads(
        subprocess.run(["node", "-e", harness], capture_output=True, text=True, check=True).stdout  # noqa: S603, S607
    )
    assert "<b>led" not in drifted and "<i>" not in drifted
    assert drifted.count('data-act="devset-restore"') == 1 and "devset.blocked.lock" in drifted
    assert drifted.count('data-act="devset-keep"') == 3
    assert "devset-keep" not in quiet and "devset-check" in quiet and "devset-copy" in quiet
    assert removed == ""


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_the_copy_dialog_previews_and_escapes():
    source = (JS / "devsettings.js").read_text(encoding="utf-8")
    data = {
        "settings": {"led": "<b>", "fade_time": 5},
        "left_out": [{"key": "countdown", "why": "action"}],
        "targets": [
            {"ieee": TWIN, "name": "<i>Twin", "area": None, "sleepy": True, "refused": None}
            | {"values": {"led": None, "fade_time": 5}},
            {"ieee": OTHER, "name": "Lamp", "area": "Hall", "sleepy": False, "refused": "It is marked critical"}
            | {"values": {}},
        ],
    }
    harness = (
        'const esc=(s)=>String(s).replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/"/g,"&quot;");'
        "const t=(k,v)=>k+(v?JSON.stringify(v):''),th=(k,v)=>esc(t(k,v)),ic=()=>'',listOf=(x)=>x.join();"
        "const setName=(k)=>k,setValue=String,nameOf=(d)=>d?.friendly_name,actions={};"
        "const box={addEventListener(){}};const $=(s)=>s==='#devsetDlg'?box:null;"
        f"const state={{byIeee:new Map(),devset:{{ieee:'{PLUG}',data:{json.dumps(data)},"
        f"keys:new Set(['led','fade_time']),targets:new Set(['{TWIN}'])}}}};"
        f"{source.replace(chr(34) + 'use strict' + chr(34) + ';', '')}"
        "renderDevset();const pick=box.innerHTML,count=dsCount();"
        f"state.devset.results=[{{ieee:'{TWIN}',done:['fade_time'],same:[],waiting:['led'],left_out:[],sleepy:true}}];"
        "renderDevset();process.stdout.write(JSON.stringify([pick,count,box.innerHTML]));"
    )
    pick, count, done = json.loads(
        subprocess.run(["node", "-e", harness], capture_output=True, text=True, check=True).stdout  # noqa: S603, S607
    )
    assert count == 1
    assert "<i>Twin" not in pick + done and "&lt;b>" in pick
    assert pick.count("disabled") == 1 and "It is marked critical" in pick and "devset-send" in pick
    assert "devset.r.sleepy" in done and "devset-send" not in done
