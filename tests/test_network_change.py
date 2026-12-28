"""A new channel or coordinator: the rules (network_change.py), the followed change (tracker_net_change.py),
its quiet hour, ZHA's network settings, the routes and the page."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import threading
from pathlib import Path

import network_change as nc
import pytest
import tracker_net_change
from conftest import coordinator, send, z2m_device
from health import active_mutes
from zha import ZhaSource

WWW = Path(__file__).resolve().parents[1] / "z2m_tracker" / "app" / "www"
SCRIPT = (WWW / "js/netchange.js").read_text(encoding="utf-8")
ENGLISH = json.loads((WWW / "i18n/en.json").read_text(encoding="utf-8"))
HOUR, DAY = nc.HOUR, nc.DAY
PLUG, BULB, DOOR, BUTTON = (f"0xf00dcafe0000200{n}" for n in range(1, 5))
NAMES = {PLUG: "Sim Plug", BULB: "Sim Bulb", DOOR: "Sim Door", BUTTON: "Sim Button"}
NET = "zigbee2mqtt"
AT = 1_000_000


# ------------------------------------------------------------------ the rules


@pytest.mark.parametrize(
    ("stack", "adapter", "kind", "want"),
    [
        ("z2m", "zstack", "zStack3x0", {"zstack": "keep", "ember": "maybe", "other": "repair"}),
        ("z2m", "zstack", "zStack12", {"zstack": "repair", "ember": "maybe", "other": "repair"}),
        ("z2m", "ember", "EmberZNet", {"zstack": "maybe", "ember": "keep", "other": "repair"}),
        ("z2m", "deconz", "ConBee", {"zstack": "repair", "ember": "repair", "other": "repair"}),
        ("z2m", "ezsp", None, {"zstack": "repair", "ember": "repair", "other": "repair"}),
        ("z2m", None, None, {"zstack": "unknown", "ember": "unknown", "other": "repair"}),
        ("zha", "ezsp", None, {"zstack": "keep", "ember": "keep", "deconz": "keep", "other": "repair"}),
        ("zha", "zigate", None, {"zstack": "repair", "ember": "repair", "deconz": "repair", "other": "repair"}),
    ],
)
def test_which_moves_keep_the_devices_paired(stack, adapter, kind, want):
    assert nc.paths(stack, adapter, kind) == want


def test_channel_changes_need_a_supported_adapter():
    assert [nc.channel_support("z2m", a) for a in ("zstack", "ember", "zboss", None)] == ["yes", "yes", "no", "unknown"]
    assert nc.channel_support("zha", "deconz") == "yes"


def device(ieee: str, **extra) -> dict:
    return {
        "ieee": ieee,
        "model": "FK-1",
        "off": False,
        "lqi": None,
        "drops": 0,
        "sleeps": False,
        "wait": HOUR,
        **extra,
    }


def test_risk_only_names_what_was_seen_here():
    found = nc.before(
        [device(PLUG), device(DOOR, sleeps=True, wait=5 * HOUR), device(BUTTON, sleeps=True, wait=None)], []
    )
    assert found["risk"] == [] and [s["ieee"] for s in found["sleepy"]] == [BUTTON, DOOR]
    earlier = [{"at": AT, "check": [{"ieee": PLUG, "model": "FK-1"}], "paired": []}]
    found = nc.before(
        [device(BULB, drops=3), device(PLUG, model="FK-1"), device(DOOR, model="FK-2", lqi=12.4), device(BUTTON, off=True, model=None)],
        earlier,
    )  # fmt: skip
    assert [(r["ieee"], [w["why"] for w in r["why"]]) for r in found["risk"]] == [
        (BUTTON, ["off"]),
        (PLUG, ["before"]),
        (BULB, ["model", "drops"]),
        (DOOR, ["weak"]),
    ]


def test_fair_wait():
    assert nc.fair_wait(False, 1200, None, None) == HOUR and nc.fair_wait(False, 3 * HOUR, None, None) == 3 * HOUR
    assert nc.fair_wait(True, None, 2 * HOUR, 9 * HOUR) == 9 * HOUR and nc.fair_wait(True, None, 300, None) == HOUR
    assert nc.fair_wait(True, None, 99 * DAY, None) == nc.WATCH
    # No rhythm and nothing that asks after it: silence never says anything.
    assert nc.fair_wait(True, 1200, 0, None) is None and nc.fair_wait(False, None, None, None) is None


def test_noticing_and_a_new_network():
    was = nc.clean_facts({"channel": 11, "type": "zStack3x0", "ieee": "0x1", "pan": 5, "ext": "0xa"})
    assert nc.noticed("channel", was, {**was, "channel": 15}) and not nc.noticed("channel", was, {**was, "type": "x"})
    assert nc.noticed("swap", was, {**was, "ieee": "0x2"}) and not nc.noticed("swap", was, {**was, "channel": 15})
    # Not known on one side: that is no change.
    assert not nc.noticed("swap", was, {**was, "port": "/dev/ttyUSB0", "type": None})
    assert not nc.new_network(was, {**was, "pan": 6}) and nc.new_network(was, {**was, "ext": "0xb"})
    assert nc.new_network({**was, "ext": None}, {**was, "pan": 6})


def judge(facts: dict, now: float, away: float = 0, **base) -> dict:
    start = {i: {"off": False, "wait": HOUR, "model": None, **base.get(NAMES[i].split()[1].lower(), {})} for i in facts}
    seen = {
        i: {"seen": None, "left": None, "joined": None, "vouched": False, **f}
        for i, f in facts.items()
        if f is not None
    }
    return nc.judge({"at": AT, "base": start}, seen, now, away)


def test_each_device_gets_its_own_time():
    out = judge({PLUG: {"seen": AT + 300}, BULB: {}, DOOR: {}, BUTTON: {}}, AT + 2 * HOUR,
                door={"wait": 8 * HOUR}, button={"wait": None})  # fmt: skip
    assert out["back"] == 1 and out["check"] == [{"ieee": BULB, "model": None, "why": "late"}]
    assert out["waiting"] == [{"ieee": DOOR, "due": AT + 8 * HOUR}, {"ieee": BUTTON, "due": None}]
    # Time nobody listened is given back.
    assert judge({BULB: {}}, AT + 2 * HOUR, away=2 * HOUR)["waiting"] == [{"ieee": BULB, "due": AT + 3 * HOUR}]


def test_a_repeated_old_message_and_an_early_online_are_no_proof():
    assert judge({PLUG: {"seen": AT + 30}}, AT + 600)["back"] == 0
    assert judge({PLUG: {"vouched": True}}, AT + 600)["back"] == 0
    assert judge({PLUG: {"vouched": True}}, AT + HOUR)["back"] == 1


def test_left_gone_joined_again_and_off_before():
    out = judge({PLUG: {"seen": AT + 500, "left": AT + 500}, BULB: None, DOOR: {"seen": AT + 900, "left": AT + 500, "joined": AT + 800},
                 BUTTON: {}}, AT + DAY, button={"off": True})  # fmt: skip
    assert {r["ieee"]: r["why"] for r in out["check"]} == {PLUG: "left", BULB: "gone"}
    assert out["back"] == 1 and out["paired"][0]["ieee"] == DOOR and out["off"] == [BUTTON]


def test_stored_changes_are_checked():
    assert nc.clean_test({"kind": "swap", "state": "watching", "started": 1, "at": None, "base": {}}) is None
    assert (
        nc.clean_test("x") is None
        and nc.clean_test({"kind": "other", "state": "waiting", "started": 1, "base": {}}) is None
    )
    assert nc.clean_results([]) == {} and nc.clean_results({NET: [{"kind": "swap"}, 4]}) == {}
    raw = {
        "kind": "swap",
        "ended": "done",
        "at": 1,
        "to": 2,
        "check": [{"ieee": 5}, "x", {"ieee": "a", "why": "late"}],
        "off": 3,
    }
    kept = nc.clean_result(raw)
    assert kept["check"] == [{"ieee": "a", "model": None, "why": "late"}] and kept["off"] == kept["silent"] == []


# ------------------------------------------------------------------ the followed change


def info(tracker, channel: int = 11, **coord) -> None:
    c = {
        "type": "zStack3x0",
        "ieee_address": "0xf00dcafe00000001",
        "port": "/dev/serial/by-id/usb-Sim_Old-if00",
        **coord,
    }
    config = {
        "serial": {"adapter": c.pop("adapter", "zstack"), "port": c.pop("port")},
        "advanced": {"channel": channel},
    }
    network = {"channel": channel, "pan_id": 4660, "extended_pan_id": c.pop("ext", "0xf00dcafef00dcafe")}
    config["availability"] = {"enabled": True, "active": {"timeout": 10}, "passive": {"timeout": 1500}}
    send(tracker, "bridge/info", {"version": "2.5.0", "coordinator": c, "network": network, "config": config})


def say(tracker, *ieees: str) -> None:
    for ieee in ieees:
        send(tracker, NAMES[ieee], {"linkquality": 120})


@pytest.fixture
def home(make_tracker):
    tracker = make_tracker()
    kinds = {i: "EndDevice" if i in (DOOR, BUTTON) else "Router" for i in NAMES}
    send(tracker, "bridge/devices", [coordinator(), *(z2m_device(i, n, kinds[i]) for i, n in NAMES.items())])
    send(tracker, "bridge/state", {"state": "online"})
    info(tracker)
    say(tracker, *NAMES)
    for ieee in (PLUG, BULB):
        send(tracker, f"{NAMES[ieee]}/availability", {"state": "online"})
    tracker._report_limits[DOOR] = 6 * HOUR
    return tracker


def running(tracker) -> dict | None:
    return (tracker.data.get("network_changes") or {}).get(NET)


def results(tracker) -> list[dict]:
    return (tracker.data.get("network_change_results") or {}).get(NET) or []


def step(tracker, clock, **by) -> None:
    clock.advance(**by)
    tracker.check_net_changes(clock.now)


def test_a_channel_change_from_check_to_end(home, clock):
    view = home.net_change_view(NET, "channel")
    assert view["why_not"] is None and view["support"] == "yes" and view["channels"] == [15, 20, 25]
    assert [s["ieee"] for s in view["before"]["sleepy"]] == [BUTTON, DOOR]
    assert home.start_net_change(NET, "channel") == {"ok": True}
    step(home, clock, minutes=5)
    assert running(home)["state"] == "waiting"
    info(home, 20)
    step(home, clock, seconds=1)
    assert running(home)["state"] == "watching" and running(home)["noticed"]
    clock.advance(minutes=5)
    say(home, PLUG)
    step(home, clock, minutes=2)
    far = home.net_change_view(NET, "channel")["test"]["so_far"]
    assert far["back"] == 1 and {w["ieee"] for w in far["waiting"]} == {BULB, DOOR, BUTTON}
    # The bulb says nothing, but Zigbee2MQTT still calls it online after its pings.
    send(home, f"{NAMES[PLUG]}/availability", {"state": "offline"})
    for _ in range(37):
        step(home, clock, minutes=10)
    far = home.net_change_view(NET, "channel")["test"]["so_far"]
    assert far["back"] == 2 and far["check"][0]["ieee"] == DOOR and far["check"][0]["why"] == "late"
    say(home, DOOR, BUTTON)
    step(home, clock, minutes=2)
    assert running(home) is None
    out = results(home)[0]
    assert (out["ended"], out["back"], out["was"]["channel"], out["became"]["channel"]) == ("done", 4, 11, 20)


def test_a_swap_is_noticed_by_type_address_or_port(home, clock):
    for change in (
        {"type": "EmberZNet", "adapter": "ember"},
        {"ieee_address": "0xf00dcafe00000002"},
        {"port": "/dev/ttyACM9"},
    ):
        info(home)
        assert home.start_net_change(NET, "swap", "ember")["ok"] and running(home)["target"] == "ember"
        info(home, **change)
        step(home, clock, minutes=1)
        assert running(home)["state"] == "watching", change
        assert home.stop_net_change(NET)["ok"] and running(home) is None
    assert [r["ended"] for r in results(home)] == ["stopped"] * 3


def test_a_look_alike_is_told_by_hand_and_a_later_sight_starts_again(home, clock):
    assert not home.net_changed(NET)["ok"]
    home.start_net_change(NET, "swap", "nonsense")
    assert running(home)["target"] is None
    assert home.net_changed(NET) == {"ok": True} and not home.net_changed(NET)["ok"]
    first = running(home)["at"]
    info(home, ext="0xf00dcafe11111111", port="/dev/ttyACM9")
    step(home, clock, minutes=20)
    assert running(home)["noticed"] and running(home)["at"] > first
    assert home.net_change_view(NET, "swap")["test"]["new_network"]


def test_a_channel_change_is_never_told_by_hand(home):
    home.start_net_change(NET, "channel")
    assert not home.net_changed(NET)["ok"]


def test_alerts_are_quiet_for_an_hour_only(home, clock):
    home.data["devices"][BULB]["critical"] = True
    home.set_muted(PLUG, "weak_signal", True)
    muted = dict(home.data["devices"][PLUG]["muted"])
    home.start_net_change(NET, "channel")
    assert "offline" not in active_mutes(home.data["devices"][PLUG], clock.now)
    info(home, 20)
    step(home, clock, seconds=1)
    plug = home.data["devices"][PLUG]
    assert "offline" in active_mutes(plug, clock.now + HOUR) and "offline" not in active_mutes(
        plug, clock.now + 2 * HOUR
    )
    assert "offline" not in active_mutes(home.data["devices"][BULB], clock.now)
    home.stop_net_change(NET)
    assert "change_quiet" not in plug and plug["muted"] == muted


def test_nobody_makes_the_change(home, clock):
    home.start_net_change(NET, "channel")
    step(home, clock, hours=25)
    assert running(home) is None and results(home) == []


def test_it_goes_on_after_a_restart_and_a_restore(home, clock, make_tracker):
    backup = json.loads(home.backup())
    home.start_net_change(NET, "channel")
    info(home, 20)
    step(home, clock, seconds=1)
    home.save(force=True)
    clock.advance(hours=3)
    again = make_tracker()
    again.load()
    assert running(again)["state"] == "watching" and "change_quiet" in again.data["devices"][PLUG]
    again.check_net_changes(clock.now)
    step(again, clock, minutes=5)
    assert running(again)["away"] == pytest.approx(3 * HOUR, abs=120)
    # Three hours unheard: nothing is called late yet.
    assert again.net_change_view(NET, "channel")["test"]["so_far"]["check"] == []
    assert home.restore(backup)["ok"] and running(home)["state"] == "watching"


def test_a_network_that_is_down_moves_nothing(home, clock):
    home.start_net_change(NET, "channel")
    send(home, "bridge/state", {"state": "offline"})
    step(home, clock, hours=25)
    assert running(home)["state"] == "waiting"
    info(home, 20)
    send(home, "bridge/state", {"state": "online"})
    step(home, clock, seconds=1)
    assert running(home)["state"] == "watching"


def test_a_broken_judge_ends_it(home, clock, monkeypatch):
    home.start_net_change(NET, "swap")
    home.net_changed(NET)
    monkeypatch.setattr(tracker_net_change.nc, "judge", lambda *_a: 1 / 0)
    assert home.stop_net_change(NET)["ok"]
    assert running(home) is None and results(home) == [] and "change_quiet" not in home.data["devices"][PLUG]


def test_one_thing_at_a_time_on_a_network(home):
    assert not home.start_net_change("nope", "channel")["ok"] and not home.start_net_change(NET, "x")["ok"]
    assert not home.start_net_change(["a"], "channel")["ok"] and home.net_change_view("nope", "channel") is None
    assert home.start_removal_test(PLUG)["ok"]
    assert not home.start_net_change(NET, "channel")["ok"] and home.net_change_view(NET, "swap")["why_not"] == "unplug"
    home.stop_removal_test(PLUG)
    assert home.start_net_change(NET, "channel")["ok"] and not home.start_net_change(NET, "swap")["ok"]
    assert home.net_change_view(NET, "swap")["other"] == "channel"
    assert not home.start_removal_test(PLUG)["ok"] and home.removal_view(PLUG)["why_not"] == "change"


def test_the_backup_is_part_of_the_check(home):
    assert home.net_change_view(NET, "swap")["backup"] == {"state": "unseen"}
    home._backups = {NET: {"found": True, "exists": False}}
    home._backups_at = tracker_net_change.time.time()
    found = home.net_change_view(NET, "swap")["backup"]
    assert found["state"] == "problem" and f"issue.{found['msg']}.detail" in ENGLISH


def test_zha_settings_tell_the_adapter_and_never_the_key(make_tracker):
    tracker = make_tracker(["zha"])
    source = ZhaSource(tracker, lambda: None, threading.Event())
    source.apply_network(
        {
            "radio_type": "ezsp",
            "device": {"path": "socket://sim-adapter:6638"},
            "settings": {
                "node_info": {"ieee": "f0:0d:ca:fe:00:00:00:01"},
                "network_info": {"channel": 15, "pan_id": "1A2B", "extended_pan_id": "f0:0d:ca:fe:00:00:00:02", "network_key": {"key": "SECRETKEY"}},
            },
        }
    )  # fmt: skip
    found = tracker.data["bridges"]["zha"]["info"]
    assert (found["adapter"], found["coordinator_ieee"]) == ("ezsp", "0xf00dcafe00000001")
    assert found["connection"]["mode"] == "tcp" and "SECRETKEY" not in json.dumps(tracker.data)
    view = tracker.net_change_view("zha", "swap")
    assert view["paths"]["zstack"] == "keep" and view["why_not"] == "devices"


def test_routes(home, monkeypatch):
    import main  # noqa: F401 - the routes read the state main builds, so main loads first
    import routes_network as routes
    import web_server

    monkeypatch.setattr(routes, "tracker", home)
    monkeypatch.setitem(web_server.Handler._get.__globals__, "tracker", home)

    def get(path: str) -> tuple[int, dict]:
        handler, answers = object.__new__(web_server.Handler), []
        handler.path, handler._allowed, handler._demo_view = path, lambda: True, lambda: None
        handler._json = lambda status, payload: answers.append(
            (status, json.loads(json.dumps(payload, allow_nan=False)))
        )
        handler._get()
        return answers[0]

    assert get("/api/network_change?net=nope&kind=swap")[0] == get(f"/api/network_change?net={NET}")[0] == 404
    assert routes._post_network_change_changed({"net": NET}, "")[0] == 409
    assert routes._post_network_change_start({"net": {}, "kind": []}, "")[0] == 409
    assert routes._post_network_change_start({"net": NET, "kind": "swap", "target": "ember"}, "")[0] == 200
    assert get(f"/api/network_change?net={NET}&kind=swap")[1]["test"]["target"] == "ember"
    assert routes._post_network_change_changed({"net": NET}, "")[0] == 200
    assert get(f"/api/network_change?net={NET}&kind=swap")[1]["test"]["so_far"]["total"] == 4
    assert routes._post_network_change_stop({"net": NET}, "")[0] == 200
    assert routes._post_network_change_stop({"net": NET}, "")[0] == 409


# ------------------------------------------------------------------ the page

STUB = r"""
const [EN, VIEWS] = JSON.parse(require('fs').readFileSync(process.argv[2], 'utf-8'));
const missing = new Set();
const t = (key, vars = {}) => { let s = EN[key]; if (s === undefined) { missing.add(key); return key; }
  if (typeof s === "object") s = vars.n === 1 ? s.one : s.other;
  return s.replace(/\{(\w+)\}/g, (m, k) => { if (vars[k] === undefined || vars[k] === null) missing.add(`${key} {${k}}`); return String(vars[k]); }); };
const esc = (s) => String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/"/g, "&quot;");
const th = (key, vars) => t(key, vars), ic = () => "<i></i>", span = (s) => `${s} s`, fmtDate = (x) => `date ${x}`, relTime = fmtDate;
const netLabel = () => "<b>Net", listOf = (x) => x.join(", "), ADAPTERS = {}, RM_POLL = 1, load = () => {};
const devLink = (i) => esc("<b>Sim " + i), state = {}, actions = {}, document = { activeElement: null };
const part = { scrollTop: 0, focus() {} };
const el = { innerHTML: "", addEventListener() {}, contains: () => false, querySelector: () => part, querySelectorAll: () => [] }, $ = () => el;
"""
RUN = r"""
const out = VIEWS.map((data) => { let html = "";
  for (const fresh of [false, true]) for (const target of ["", ...Object.keys(data.paths)]) {
    state.netchange = { net: data.net, kind: data.kind, target, data, fresh }; renderNetChange(); html += el.innerHTML; }
  if (html.includes("<b>Sim") || html.includes("<b>Net") || html.includes("<b>Evil") || /undefined|\[object|NaN|>null/.test(html)) throw new Error(html);
  return html; });
console.log(JSON.stringify({ out, missing: [...missing] }));
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_every_state_draws_with_all_its_texts(home, tmp_path):
    views = []
    rows = [{"ieee": f"0xf00dcafe000d{n:04x}", "model": "<b>Evil", "why": w} for n, w in enumerate(nc.REASONS * 4)]
    result = {"back": 3, "total": 9, "away": 2 * HOUR, "paired": rows[:1], "check": rows, "silent": [DOOR], "off": [PLUG], "at": AT,
              "to": AT + DAY, "was": nc.clean_facts({"channel": 11, "type": "<b>Evil"}), "became": nc.clean_facts({"channel": 15, "type": "x"})}  # fmt: skip
    why = [
        {"why": "off"},
        {"why": "before", "at": AT},
        {"why": "model", "at": AT, "model": "<b>Evil"},
        {"why": "weak", "lqi": 9},
        {"why": "drops", "n": 3},
    ]
    before = {
        "devices": 9,
        "risk": [{"ieee": PLUG, "sleeps": False, "why": why}],
        "sleepy": [{"ieee": DOOR, "wait": 9}, {"ieee": BUTTON, "wait": None}],
    }
    for kind in nc.KINDS:
        idle = home.net_change_view(NET, kind)
        home.start_net_change(NET, kind)
        waiting = home.net_change_view(NET, kind)
        home._change_watch(running(home), AT, noticed=True)
        watching = home.net_change_view(NET, kind)
        home.data.pop("network_changes")
        for stack, adapter in (
            ("z2m", "zstack"),
            ("z2m", "deconz"),
            ("z2m", None),
            ("zha", "ezsp"),
            ("zha", "zigate"),
            ("zha", None),
        ):
            extra = {
                "stack": stack,
                "paths": nc.paths(stack, adapter, None),
                "support": nc.channel_support(stack, adapter),
            }
            views += [{**idle, **extra, "before": before}, {**waiting, **extra}]
            views += [{**waiting, **extra, "test": {**waiting["test"], "target": k}} for k in extra["paths"]]
        far = {
            **watching["test"],
            "new_network": True,
            "so_far": {**result, "waiting": [{"ieee": DOOR, "due": AT}, {"ieee": BUTTON, "due": None}]},
        }
        views += [watching, {**watching, "test": far, "last_seen_off": True}]
        views += [{**idle, "why_not": w} for w in ("network", "channel", "unplug", "devices")]
        views += [{**idle, "other": k} for k in nc.KINDS]
        views += [{**idle, "channels": [], "backup": {"state": "ok", "date": "x"}}, {**idle, "wifi": True}]
        views += [{**idle, "backup": {"state": "problem", "msg": "backup_old", "params": {"n": 5}}}]
        done = {**result, "check": [], "silent": []}
        views += [
            {**idle, "results": [{**r, "kind": kind, "ended": e, "new_network": True}] * 2}
            for r in (result, done)
            for e in ("done", "stopped")
        ]
    page, data = tmp_path / "page.js", tmp_path / "data.json"
    removal = (WWW / "js/removal.js").read_text(encoding="utf-8")
    shared = "\n".join(re.findall(r"^  const (?:rmHead|rmList) = .*$", removal, re.M))
    page.write_text(STUB + shared + SCRIPT.replace('"use strict";', "") + RUN, encoding="utf-8")
    data.write_text(json.dumps([ENGLISH, views]), encoding="utf-8")
    run = subprocess.run(["node", str(page), str(data)], capture_output=True, text=True, timeout=60, check=False)
    assert run.returncode == 0, run.stderr[-2000:]
    got = json.loads(run.stdout)
    assert got["missing"] == []
    assert "netchange-start" in got["out"][0] and "netchange-stop" in got["out"][1]


def test_no_text_is_left_over_and_the_icons_exist():
    core = (WWW / "js/core.js").read_text(encoding="utf-8")
    used = SCRIPT + core
    for key in (k for k in ENGLISH if k.startswith("netchange.")):
        stems = [key[: m.start()] for m in re.finditer(r"[._]", key)]
        assert f'"{key}"' in used or any(re.search(re.escape(s) + r"[._]\$\{", used) for s in stems), key
    icons = set(re.findall(r'(?:ic|ncLine|rmHead)\("([a-z-]+)"', SCRIPT)) | set(
        re.findall(r'\["([a-z-]+)", "(?:warn|ok|)"\]', SCRIPT)
    )
    assert icons and all(f'"{icon}":' in core for icon in icons | {"swap-horizontal", "alert", "help-circle-outline"})


def test_the_buttons_sit_on_radio_and_coordinator():
    source = (WWW / "js/upkeep.js").read_text(encoding="utf-8")
    assert 'netChangeRow(n.topic, "channel")' in source and 'netChangeRow(bt, "swap")' in source
