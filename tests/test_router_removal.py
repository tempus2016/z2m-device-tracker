"""Can I do without this router?: the judging (router_removal.py), the running test (tracker_removal.py),
its quiet time on the router's alerts, the routes and the page."""

from __future__ import annotations

import json
import random
import re
import shutil
import subprocess
from pathlib import Path

import pytest
import router_removal as rr
import tracker_removal
from conftest import COORD, START, coordinator, send, z2m_device
from health import active_mutes

WWW = Path(__file__).resolve().parents[1] / "z2m_tracker" / "app" / "www"
SCRIPT = (WWW / "js/removal.js").read_text(encoding="utf-8")
ENGLISH = json.loads((WWW / "i18n/en.json").read_text(encoding="utf-8"))
HOUR, DAY = rr.HOUR, rr.DAY
OFF = START // HOUR * HOUR
END = OFF + DAY
ROUTER, OTHER, LAMP, DOOR, LEAK = (f"0xf00dcafe0000100{n}" for n in range(1, 6))
IEEES = [f"0xf00dcafe000d{i:04x}" for i in range(8)]


# ------------------------------------------------------------------ judging


def rows(seed: int, during: float = 0, noise: float = 4) -> list[list[float]]:
    """Two weeks of hourly signal around 120, `during` points different while the router is off."""
    rng = random.Random(seed)
    span = range(int(OFF - 13 * DAY), int(END), HOUR)
    return [[at, 120 + rng.uniform(-noise, noise) + (during if at >= OFF else 0), 1] for at in span]


def fact(n: int = 0, **extra) -> dict:
    base = {"offline": False, "quiet": False, "seen": END - 60, "drops": [], "parent": None, "rows": rows(n)}
    return {**base, **extra}


def judge(changes: dict[int, dict] | None = None, end: float = END, away: float = 0, base=None, busy=()) -> dict:
    facts = {ieee: fact(i, **(changes or {}).get(i, {})) for i, ieee in enumerate(IEEES)}
    start = {ieee: {"off": False, "child": i < 2, **(base or {}).get(i, {})} for i, ieee in enumerate(IEEES)}
    return rr.judge({"ieee": ROUTER, "off_at": OFF, "base": start}, facts, end, away, list(busy))


def test_a_quiet_day_is_fine():
    out = judge()
    assert out["verdict"] == "fine" and out["full"]
    assert (out["devices"], out["heard"], out["children"], out["children_heard"]) == (8, 8, 2, 2)
    assert out["lost"] == out["worse"] == out["unknown"] == [] and out["few"] == 0


def test_offline_and_unusually_silent_devices_are_lost():
    often = [OFF - k * DAY + HOUR for k in range(1, 6)]
    out = judge(
        {
            0: {"offline": True, "seen": OFF - 60},
            1: {"quiet": True, "seen": OFF - 60},
            2: {"offline": True, "drops": often},
        }
    )
    assert out["verdict"] == "lost" and out["children_heard"] == 0
    assert [(x["ieee"], x["why"], x["often"]) for x in out["lost"]] == [
        (IEEES[0], "offline", False),
        (IEEES[1], "quiet", False),
        (IEEES[2], "offline", True),
    ]


def test_a_sleepy_device_not_heard_yet_is_never_called_fine():
    out = judge({3: {"seen": OFF - HOUR}})
    assert out["verdict"] == "partly" and out["unknown"] == [IEEES[3]] and out["heard"] == 7
    # A message sent just before the router went off can still arrive: that is no proof.
    assert judge({3: {"seen": OFF + 30}})["unknown"] == [IEEES[3]]
    assert judge({i: {"seen": None} for i in range(8)})["verdict"] == "nothing"


def test_a_clearly_lower_signal_is_worse_and_noise_is_not():
    out = judge({4: {"rows": rows(4, during=-40)}})
    assert out["verdict"] == "worse" and out["worse"][0]["ieee"] == IEEES[4]
    assert out["worse"][0]["before"] - out["worse"][0]["after"] == pytest.approx(40, abs=3)
    assert judge({4: {"rows": rows(4, during=-6)}})["verdict"] == "fine"
    assert judge({4: {"rows": rows(4, during=40)}})["verdict"] == "fine"


def test_no_more_low_signals_than_on_an_ordinary_day_say_nothing():
    # A second device had just such a day three days ago.
    dip = [[at, v - (40 if OFF - 3 * DAY <= at < OFF - 2 * DAY else 0), n] for at, v, n in rows(5)]
    out = judge({4: {"rows": rows(4, during=-40)}, 5: {"rows": dip}})
    assert out["verdict"] == "fine" and out["ordinary"] == 1 and out["worse"] == []


def test_a_day_of_an_earlier_test_is_no_ordinary_day():
    dip = [[at, v - (40 if OFF - 3 * DAY <= at < OFF - 2 * DAY else 0), n] for at, v, n in rows(5)]
    changes = {4: {"rows": rows(4, during=-40)}, 5: {"rows": dip}}
    assert judge(changes, busy=[(OFF - 3 * DAY, OFF - 2 * DAY)])["verdict"] == "worse"


def test_dropping_out_counts_when_it_is_more_than_usual():
    two = [OFF + HOUR, OFF + 5 * HOUR]
    out = judge({0: {"drops": two}, 1: {"drops": [OFF + HOUR]}, 2: {"drops": two + [t - 2 * DAY for t in two]}})
    assert out["worse"] == [{"ieee": IEEES[0], "why": "drops", "n": 2, "usual": 0}] and out["blips"] == 2


def test_a_short_or_unheard_test_gives_no_all_clear():
    out = judge({i: {"seen": OFF + 3 * HOUR} for i in range(8)}, end=OFF + 3 * HOUR)
    assert out["verdict"] == "early" and not out["full"]
    assert judge(away=5 * HOUR)["verdict"] == "early"
    assert judge({0: {"offline": True}}, end=OFF + 3 * HOUR)["verdict"] == "lost"


def test_devices_that_were_down_before_and_new_ones_are_left_out():
    out = judge({0: {"offline": True}}, base={0: {"off": True}})
    assert out["verdict"] == "fine" and out["skipped"] == 1 and out["devices"] == 7
    facts = {IEEES[0]: fact(0), "0xf00dcafe00009999": fact(1, offline=True)}
    base = {IEEES[0]: {"off": False, "child": True}}
    out = rr.judge({"ieee": ROUTER, "off_at": OFF, "base": base}, facts, END, 0, [])
    assert out["devices"] == 1 and out["verdict"] == "fine"


def test_no_history_is_said_and_not_guessed():
    out = judge({i: {"rows": []} for i in range(8)})
    assert out["few"] == 8 and out["verdict"] == "fine"


def test_stored_results_and_tests_are_checked():
    good = {"ieee": ROUTER, "ended": "done", **judge({0: {"offline": True}, 4: {"rows": rows(4, during=-40)}})}
    assert rr.clean_results({"zigbee2mqtt": [good, {"verdict": "lost"}, 4]}) == {"zigbee2mqtt": [good]}
    assert rr.clean_results([]) == {} and rr.clean_results({"n": 5}) == {}
    broken = {**good, "lost": [{"ieee": 5}, "x"], "worse": 7, "unknown": 9, "moved": [{"ieee": "a"}], "heard": "x"}
    kept = rr.clean_result(broken)
    assert kept["lost"] == kept["worse"] == kept["unknown"] == kept["moved"] == [] and kept["heard"] == 0
    assert rr.clean_test({"ieee": ROUTER, "state": "watching", "started": 1, "off_at": None, "base": {}}) is None
    assert rr.clean_test("x") is None


# ------------------------------------------------------------------ the running test

NAMES = {ROUTER: "Sim Plug", OTHER: "Sim Bulb", LAMP: "Sim Lamp", DOOR: "Sim Door", LEAK: "Sim Leak"}


def say(tracker, *ieees: str) -> None:
    for ieee in ieees:
        send(tracker, NAMES[ieee], {"linkquality": 120, "state": "ON"})


def power(tracker, ieee: str, state: str) -> None:
    send(tracker, f"{NAMES[ieee]}/availability", {"state": state})


@pytest.fixture
def home(make_tracker):
    tracker = make_tracker()
    kinds = {i: "EndDevice" if i in (DOOR, LEAK) else "Router" for i in NAMES}
    send(tracker, "bridge/devices", [coordinator(), *(z2m_device(i, n, kinds[i]) for i, n in NAMES.items())])
    send(tracker, "bridge/state", {"state": "online"})
    say(tracker, *NAMES)
    for ieee in NAMES:
        power(tracker, ieee, "online")
    tracker.data["devices"][DOOR]["routing"] = {"parent": {"ieee": ROUTER, "lqi": 90}, "neighbours": []}
    return tracker


def test_of(tracker) -> dict | None:
    return (tracker.data.get("removal_tests") or {}).get("zigbee2mqtt")


test_of.__test__ = False


def results(tracker) -> list[dict]:
    return (tracker.data.get("removal_results") or {}).get("zigbee2mqtt") or []


def step(tracker, clock, **by) -> None:
    clock.advance(**by)
    tracker.check_removal_tests(clock.now)


def watch(tracker, clock, hours: int = 24, *heard: str) -> None:
    for _ in range(hours):
        for _ in range(5):
            step(tracker, clock, minutes=10)
        clock.advance(minutes=10)
        say(tracker, *(heard or (OTHER, LAMP, DOOR, LEAK)))
        tracker.check_removal_tests(clock.now)


def offline_issues(tracker) -> set[str]:
    return {i["ieee"] for i in tracker.evaluate_health()[0] if i["kind"] == "offline"}


def test_a_whole_test_from_start_to_verdict(home, clock):
    assert home.start_removal_test(ROUTER) == {"ok": True}
    assert test_of(home)["state"] == "waiting" and home.removal_view(ROUTER)["before"]["children"] == 1
    clock.advance(minutes=12)
    power(home, ROUTER, "offline")
    step(home, clock, seconds=5)
    assert test_of(home)["state"] == "watching" and test_of(home)["noticed"]
    watch(home, clock, 23)
    assert not results(home) and ROUTER not in offline_issues(home)
    assert home.removal_view(ROUTER)["test"]["so_far"]["heard"] == 4
    watch(home, clock, 1)
    assert test_of(home) is None and results(home)[0]["verdict"] == "fine" and results(home)[0]["ended"] == "done"
    # The end brings the router's own alert back at once.
    assert ROUTER in offline_issues(home)
    assert home.removal_brief()["last"][ROUTER]["verdict"] == "fine"


def test_only_the_router_is_quiet_and_the_users_own_mutes_stay(home, clock):
    home.set_muted(ROUTER, "offline", True, 30)
    home.set_muted(ROUTER, "weak_signal", True)
    before = dict(home.data["devices"][ROUTER]["muted"])
    home.start_removal_test(ROUTER)
    power(home, ROUTER, "offline")
    power(home, OTHER, "offline")
    step(home, clock, hours=2)
    assert offline_issues(home) == {OTHER}
    assert home.stop_removal_test(ROUTER) == {"ok": True}
    record = home.data["devices"][ROUTER]
    assert record["muted"] == before and "unplug_test" not in record
    assert "offline" in active_mutes(record, clock.now)


def test_the_alert_comes_back_after_a_stop(home, clock):
    home.start_removal_test(ROUTER)
    power(home, ROUTER, "offline")
    step(home, clock, hours=3)
    assert ROUTER not in offline_issues(home)
    home.stop_removal_test(ROUTER)
    assert ROUTER in offline_issues(home)
    assert results(home)[0]["ended"] == "stopped"
    assert not home.stop_removal_test(ROUTER)["ok"]


def test_the_alert_comes_back_when_the_judging_fails_or_never_runs(home, clock, monkeypatch):
    home.start_removal_test(ROUTER)
    power(home, ROUTER, "offline")
    step(home, clock, seconds=5)
    record = home.data["devices"][ROUTER]
    # The quiet time passes by itself, whatever happens to the test.
    assert "offline" in active_mutes(record, clock.now + DAY) and not active_mutes(record, clock.now + DAY + HOUR)

    def broken(*_args):
        raise ZeroDivisionError

    monkeypatch.setattr(tracker_removal.rr, "judge", broken)
    step(home, clock, days=1)
    assert test_of(home) is None and results(home)[0]["verdict"] == "failed"
    assert ROUTER in offline_issues(home)


def test_the_router_coming_back_ends_the_test(home, clock):
    home.start_removal_test(ROUTER)
    power(home, ROUTER, "offline")
    step(home, clock, seconds=5)
    watch(home, clock, 5)
    power(home, ROUTER, "online")
    step(home, clock, seconds=5)
    assert test_of(home) is None
    assert (results(home)[0]["ended"], results(home)[0]["verdict"]) == ("back", "early")


def test_the_user_can_say_it_is_unplugged(home, clock):
    assert not home.removal_unplugged(ROUTER)["ok"]
    home.start_removal_test(ROUTER)
    clock.advance(minutes=1)
    assert home.removal_unplugged(ROUTER) == {"ok": True} and not home.removal_unplugged(ROUTER)["ok"]
    # Still marked online: Zigbee2MQTT takes a while. That isn't "back".
    step(home, clock, minutes=5)
    assert test_of(home)["state"] == "watching"
    power(home, ROUTER, "offline")
    step(home, clock, minutes=5)
    assert test_of(home)["noticed"]


def test_a_router_that_still_sends_messages_was_never_unplugged(home, clock):
    home.start_removal_test(ROUTER)
    home.removal_unplugged(ROUTER)
    clock.advance(minutes=10)
    say(home, ROUTER)
    step(home, clock, seconds=5)
    assert test_of(home) is None and results(home)[0]["ended"] == "back"


def test_a_test_nobody_starts_for_real_is_dropped(home, clock):
    home.start_removal_test(ROUTER)
    step(home, clock, hours=25)
    assert test_of(home) is None and results(home) == []
    assert "unplug_test" not in home.data["devices"][ROUTER]


def test_one_test_per_network_and_only_for_a_router_that_is_on(home, clock):
    assert not home.start_removal_test(DOOR)["ok"] and not home.start_removal_test(COORD)["ok"]
    assert not home.start_removal_test("0xf00dcafe0000ffff")["ok"]
    power(home, LAMP, "offline")
    assert not home.start_removal_test(LAMP)["ok"] and home.removal_view(LAMP)["why_not"] == "offline"
    assert home.start_removal_test(ROUTER)["ok"] and not home.start_removal_test(OTHER)["ok"]
    assert home.removal_view(OTHER)["other"] == ROUTER
    assert home.removal_view(DOOR) is None


def test_it_goes_on_after_a_restart(home, clock, make_tracker):
    home.start_removal_test(ROUTER)
    power(home, ROUTER, "offline")
    step(home, clock, seconds=5)
    watch(home, clock, 2)
    home.save(force=True)
    clock.advance(hours=3)
    again = make_tracker()
    again.load()
    assert test_of(again)["state"] == "watching"
    assert "offline" in active_mutes(again.data["devices"][ROUTER], clock.now)
    # The states need a moment to arrive before anything is decided from them.
    again.check_removal_tests(clock.now)
    power(again, ROUTER, "online")
    step(again, clock, seconds=10)
    assert test_of(again) and test_of(again)["away"] == pytest.approx(3 * HOUR, abs=120)
    power(again, ROUTER, "offline")
    step(again, clock, minutes=5)
    watch(again, clock, 19)
    out = results(again)[0]
    assert test_of(again) is None and out["ended"] == "done"
    # Three hours unheard: no all clear, and it says so.
    assert out["verdict"] == "early" and out["away"] >= 3 * HOUR


def test_a_restore_keeps_the_running_test_and_drops_an_old_quiet_time(home, clock):
    backup = json.loads(home.backup())
    backup["history"]["devices"][LAMP]["unplug_test"] = "2099-01-01T00:00:00+00:00"
    home.start_removal_test(ROUTER)
    assert home.restore(backup)["ok"]
    assert test_of(home)["ieee"] == ROUTER
    assert "unplug_test" in home.data["devices"][ROUTER] and "unplug_test" not in home.data["devices"][LAMP]


def test_a_network_that_is_down_moves_nothing(home, clock):
    home.start_removal_test(ROUTER)
    send(home, "bridge/state", {"state": "offline"})
    power(home, ROUTER, "offline")
    step(home, clock, hours=1)
    assert test_of(home)["state"] == "waiting"
    send(home, "bridge/state", {"state": "online"})
    step(home, clock, seconds=5)
    assert test_of(home)["state"] == "watching"


def test_a_silent_battery_device_is_not_known(home, clock):
    home.start_removal_test(ROUTER)
    power(home, ROUTER, "offline")
    step(home, clock, seconds=5)
    watch(home, clock, 24, OTHER, LAMP, DOOR)
    assert results(home)[0]["verdict"] == "partly" and results(home)[0]["unknown"] == [LEAK]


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

    assert get(f"/api/removal?ieee={ROUTER}")[1]["test"] is None
    assert get("/api/removal?ieee=nope")[0] == get(f"/api/removal?ieee={DOOR}")[0] == 404
    assert routes._post_removal_unplugged({}, ROUTER)[0] == 409
    assert routes._post_removal_start({}, ROUTER)[0] == 200 and routes._post_removal_start({}, OTHER)[0] == 409
    assert get(f"/api/removal?ieee={ROUTER}")[1]["test"]["state"] == "waiting"
    assert routes._post_removal_unplugged({}, ROUTER)[0] == 200
    assert get(f"/api/removal?ieee={ROUTER}")[1]["test"]["so_far"]["verdict"] == "early"
    assert routes._post_removal_stop({}, ROUTER)[0] == 200 and routes._post_removal_stop({}, ROUTER)[0] == 409


# ------------------------------------------------------------------ the page

STUB = r"""
const [EN, VIEWS] = JSON.parse(require('fs').readFileSync(process.argv[2], 'utf-8'));
const missing = new Set();
const t = (key, vars = {}) => { let s = EN[key]; if (s === undefined) { missing.add(key); return key; }
  if (typeof s === "object") s = vars.n === 1 ? s.one : s.other;
  return s.replace(/\{(\w+)\}/g, (m, k) => { if (vars[k] === undefined || vars[k] === null) missing.add(`${key} {${k}}`); return String(vars[k]); }); };
const esc = (s) => String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/"/g, "&quot;");
const th = (key, vars) => t(key, vars), ic = () => "<i></i>", span = (s) => `${s} s`, fmtDate = (x) => `date ${x}`;
const nameOf = () => "<b>Sim", devLink = (i) => esc("<b>Sim " + i), kv = (rows) => rows.filter(([, v]) => v !== null).map(([k, v]) => `${k}: ${esc(v)}`).join("\n");
const state = { byIeee: new Map() }, actions = {}, document = { activeElement: null };
const part = { scrollTop: 0, focus() {} };
const el = { innerHTML: "", addEventListener() {}, contains: () => false, querySelector: () => part }, $ = () => el;
"""
RUN = r"""
const out = VIEWS.map((data) => { let html = "";
  for (const fresh of [false, true]) { state.removal = { ieee: "x", data, fresh }; renderRemoval(); html += el.innerHTML; }
  if (html.includes("<b>Sim") || /undefined|\[object|NaN/.test(html)) throw new Error(html);
  return html; });
console.log(JSON.stringify({ out, missing: [...missing] }));
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_every_state_draws_with_all_its_texts(home, clock, tmp_path):
    views = [home.removal_view(ROUTER)]
    home.start_removal_test(ROUTER)
    views += [home.removal_view(ROUTER), home.removal_view(OTHER)]
    home.removal_unplugged(ROUTER)
    views.append(home.removal_view(ROUTER))
    drops = [OFF + HOUR, OFF + 5 * HOUR]
    full = judge(
        {0: {"offline": True, "drops": [OFF - k * DAY + 9 for k in range(1, 6)]}, 1: {"quiet": True, "parent": OTHER},
         2: {"seen": None}, 3: {"drops": drops}, 4: {"rows": rows(4, during=-40)}, 5: {"drops": drops[:1]}, 6: {"rows": []}},
        away=2 * HOUR,
        base={7: {"off": True}},
    )  # fmt: skip
    idle = views[0]
    for verdict in rr.VERDICTS:
        for ended in (rr.DONE, rr.STOPPED, rr.BACK):
            result = {**full, "ordinary": 2, "ieee": ROUTER, "ended": ended, "verdict": verdict}
            views.append({**idle, "results": [result, result], "tracked": False})
    forecast = {"moves": 1, "orphans": 2, "rejoin": 3}
    views += [
        {**idle, "why_not": w, "before": {**idle["before"], "forecast": forecast}}
        for w in ("router", "network", "offline")
    ]
    page, data = tmp_path / "page.js", tmp_path / "data.json"
    page.write_text(STUB + SCRIPT.replace('"use strict";', "") + RUN, encoding="utf-8")
    data.write_text(json.dumps([ENGLISH, views]), encoding="utf-8")
    run = subprocess.run(["node", str(page), str(data)], capture_output=True, text=True, timeout=60, check=False)
    assert run.returncode == 0, run.stderr[-2000:]
    got = json.loads(run.stdout)
    assert got["missing"] == []
    assert "removal-start" in got["out"][0] and "removal-unplugged" in got["out"][1]
    assert "removal-start" not in got["out"][2] and "removal-stop" in got["out"][3]


def test_no_text_is_left_over_and_the_icons_exist():
    used = SCRIPT + (WWW / "js/core.js").read_text(encoding="utf-8")
    for key in (k for k in ENGLISH if k.startswith("removal.")):
        stem = re.escape(key.rsplit(".", 1)[0]) + r"\.\$\{"
        assert f'"{key}"' in used or re.search(stem, used), key
    core = (WWW / "js/core.js").read_text(encoding="utf-8")
    icons = set(re.findall(r'ic\("([a-z-]+)"', SCRIPT)) | set(re.findall(r'\["([a-z-]+)", "(?:warn|ok|)"\]', SCRIPT))
    assert icons and all(f'"{icon}":' in core for icon in icons | {"power-plug-outline"})


def test_the_device_page_shows_the_note_at_the_top():
    source = (WWW / "js/device.js").read_text(encoding="utf-8")
    page = source[source.index("const pageHtml =") :]
    assert '<div class="alerts">${removed}${dutyNote(d)}${removalNote(d)}${pickedNote(d)}</div>' in page
