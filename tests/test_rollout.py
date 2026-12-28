"""Staged firmware rollout: one device of a model first, 48 hours of watching, then the user's click."""

from __future__ import annotations

import json
from datetime import datetime, timezone

import pytest
import rollout
from conftest import coordinator, send, z2m_device
from ota import OtaManager

IEEES = [f"0xf00dcafe000001{n:02x}" for n in range(1, 5)]
FIRST, SECOND, THIRD, OTHER = IEEES
NAMES = {FIRST: "Sim Plug One", SECOND: "Sim Plug Two", THIRD: "Sim Plug Three", OTHER: "Sim Bulb"}
HOUR, DAY = 3600, 86400
NOW = 1_780_000_000 // HOUR * HOUR


# ---------------------------------------------------------------- the pure part


def device(ieee=FIRST, model="SP-1", latest=33, state="available", **extra):
    return {
        "ieee": ieee,
        "vendor": "Sim",
        "model": model,
        "update": {"state": state, "installed_version": 32, "latest_version": latest},
        **extra,
    }


def watching(now=NOW):
    entry = rollout.new_entry(device(), "Sim Plug One", 33, [FIRST, SECOND], [], now)
    rollout.updated(entry, None, now)
    return entry


def facts(now, begin=NOW, **extra):
    """A device that behaves as before: 4 messages an hour, link quality 100, online."""
    hours = range(int(begin - 7 * DAY), int(now) + 1, HOUR)
    return {
        "app_started": 0,
        "update_state": "idle",
        "installed": 33,
        "availability": "online",
        "outages": [],
        "network_outages": [],
        "lefts": 0,
        "lqi": [[h, 400, 4] for h in hours],
        "msg": [[h, 4] for h in hours],
        "bat": [],
        "cmd": [],
        "last_seen": now - 60,
        "issues": [],
        **extra,
    }


def run(entry, hours, make=facts, minutes=10, **extra):
    """Step every `minutes` for `hours`; returns the time it stopped at."""
    now = begin = rollout.ts(entry["from"])
    while now < begin + hours * HOUR and entry["state"] == "watching":
        now += minutes * 60
        rollout.step(entry, make(now, **extra), now)
    return now


def test_offers_group_by_model_and_version():
    records = [device(), device(SECOND), device(THIRD, latest=34), device(OTHER, model="SB-1", state="idle")]
    assert {k: [r["ieee"] for r in v] for k, v in rollout.offers(records).items()} == {
        "sim|sp-1|33": [FIRST, SECOND],
        "sim|sp-1|34": [THIRD],
    }
    assert rollout.offer_key(device(latest=-1)) is None
    assert rollout.offer_key(device(model=None)) is None


def test_rank_suggests_the_least_risky_device():
    def choice(ieee, **extra):
        return {"ieee": ieee, "name": ieee, "critical": False, "relays": 0, "mains": True, "lqi": 100, **extra}

    ranked = rollout.rank(
        [
            choice("critical", critical=True, lqi=255),
            choice("relay", relays=3, lqi=250),
            choice("low", mains=False, battery=35, lqi=240),
            choice("weak", lqi=40),
            choice("good", mains=False, battery=90, lqi=180),
            choice("unknown", lqi=None),
        ]
    )
    assert [c["ieee"] for c in ranked] == ["good", "weak", "unknown", "low", "relay", "critical"]


def test_48_quiet_hours_end_in_ready_and_not_before():
    entry = watching()
    run(entry, 47.5)
    assert entry["state"] == "watching"
    end = run_on(entry, 1)
    assert entry["state"] == "ready" and entry["reasons"] == []
    assert end - NOW == 48 * HOUR
    # Ready is where it stays: nothing moves on without the user.
    assert not rollout.step(entry, facts(end + 30 * DAY), end + 30 * DAY)


def run_on(entry, hours):
    now = rollout.ts(entry["checked"])
    for _ in range(int(hours * 6)):
        if entry["state"] != "watching":
            break
        now += 600
        rollout.step(entry, facts(now), now)
    return now


@pytest.mark.parametrize(
    ("extra", "reason"),
    [
        ({"lefts": 1}, {"code": "left"}),
        ({"availability": "offline", "offline_since": NOW + 2 * HOUR}, {"code": "offline"}),
        ({"outages": [(NOW + 2 * HOUR, NOW + 3 * HOUR)]}, {"code": "dropped", "n": 1}),
        ({"outages": [(NOW + n * HOUR, NOW + n * HOUR + 60) for n in (2, 3)]}, {"code": "dropped", "n": 2}),
        ({"cmd": [[NOW + 2 * HOUR, 20, 8]]}, {"code": "commands", "percent": 40}),
        ({"last_seen": NOW}, {"code": "quiet"}),
        ({"issues": ["odd_behaviour"]}, {"code": "odd"}),
        ({"issues": ["late"]}, {"code": "quiet"}),
    ],
)
def test_something_worse_needs_a_look(extra, reason):
    entry = watching()
    now = NOW + 8 * HOUR
    assert rollout.step(entry, facts(now, **extra), now)
    assert entry["state"] == "look" and entry["reasons"] == [reason]


def test_signal_and_battery_against_before():
    entry = watching()
    now = NOW + 12 * HOUR
    lqi = [[h, 400 if h < NOW else 200, 4] for h in range(NOW - 7 * DAY, now, HOUR)]
    rollout.step(entry, facts(now, lqi=lqi), now)
    assert entry["reasons"] == [{"code": "signal", "from": 100, "to": 50}]

    bat = [[NOW - n * DAY, 80 + n // 10] for n in range(30, 0, -1)]
    entry = {**watching(), "battery": 80}
    parts, reasons = rollout.judge(entry, facts(now, bat=bat, battery=73), now)
    assert reasons == [{"code": "battery", "from": 80, "to": 73}] and parts["battery"] == "bad"
    parts, reasons = rollout.judge(entry, facts(now, bat=bat, battery=79), now)
    assert reasons == [] and parts["battery"] == "ok"
    # No usual rate to compare with is never "ok".
    assert rollout.judge(entry, facts(now, battery=79), now)[0]["battery"] == "unknown"


def test_what_is_not_the_updates_fault():
    entry = watching()
    # The restart right after the update.
    now = NOW + 30 * 60
    assert not rollout.step(entry, facts(now, availability="offline", offline_since=NOW, lefts=1), now)
    now = NOW + 8 * HOUR
    for extra in (
        # The whole network was down.
        {"outages": [(NOW + 2 * HOUR, NOW + 4 * HOUR)], "network_outages": [(NOW + 2 * HOUR - 60, NOW + 4 * HOUR)]},
        {"availability": "offline", "offline_since": NOW + 2 * HOUR, "last_seen": NOW, "network_down": True},
        # It dropped out this often before too.
        {"outages": [(NOW - n * 6 * HOUR, NOW - n * 6 * HOUR + 60) for n in range(1, 28)] + [(NOW + 2 * HOUR, now)]},
    ):
        assert rollout.judge(entry, facts(now, **extra), now)[1] == [], extra
    # A problem it had before the update.
    entry["known"] = ["late"]
    assert rollout.judge(entry, facts(now, issues=["late"]), now)[1] == []


def test_thin_data_is_not_called_fine():
    entry = watching()
    run(entry, 49, availability=None, msg=[], lqi=[])
    assert entry["state"] == "look" and entry["reasons"] == [{"code": "thin"}]
    # Only online, nothing else to compare: still too little.
    entry = watching()
    run(entry, 49, msg=[], lqi=[])
    assert entry["reasons"] == [{"code": "thin"}]
    # The app was off for most of the watch.
    entry = watching()
    now = NOW + 49 * HOUR
    rollout.step(entry, facts(now), now)
    assert entry["state"] == "look" and entry["reasons"] == [{"code": "not_watched"}]


def test_update_lost_in_a_restart():
    entry = rollout.new_entry(device(), "Sim Plug One", 33, [FIRST, SECOND], [], NOW)
    lost = {"update_state": "available", "installed": 32, "app_started": NOW + HOUR}
    assert not rollout.step(entry, {**lost, "update_state": "updating"}, NOW + 9 * HOUR)
    assert not rollout.step(entry, lost, NOW + HOUR + 60)
    assert rollout.step(entry, lost, NOW + 2 * HOUR)
    assert entry["state"] == "look" and entry["reasons"] == [{"code": "interrupted"}]
    entry = rollout.new_entry(device(), "Sim Plug One", 33, [FIRST, SECOND], [], NOW)
    assert rollout.step(entry, {"update_state": "idle", "installed": 33}, NOW + 60) and entry["state"] == "watching"
    entry = rollout.new_entry(device(), "Sim Plug One", 33, [FIRST, SECOND], [], NOW)
    assert rollout.step(entry, None, NOW + 60) and entry["reasons"] == [{"code": "left"}]


def test_clean_drops_what_it_cannot_use():
    good = {**watching(), "extra": 1}
    kept = rollout.clean(
        {"a": good, "b": {"state": "nope"}, "c": 3, "d": {**good, "from": None}, "e": {**good, "to": None}}
    )
    assert list(kept) == ["a"] and "extra" not in kept["a"]
    assert kept["a"] == rollout.clean(json.loads(json.dumps(kept)))["a"]
    assert rollout.clean([1]) == {}


# ---------------------------------------------------------------- the queue


KEY = "sim|sp-1|33"


def plug(ieee, model="SP-1", dtype="Router"):
    definition = {"model": model, "vendor": "Sim", "description": "Plug", "exposes": []}
    return z2m_device(ieee, NAMES[ieee], dtype, definition=definition)


def offer(tracker, ieee, latest=33, state="available", installed=32):
    update = {"state": state, "installed_version": installed, "latest_version": latest}
    send(tracker, NAMES[ieee], {"update": update, "linkquality": 100})


@pytest.fixture
def ota(make_tracker, clock):
    tracker = make_tracker()
    fill(tracker)
    manager = OtaManager(tracker, {"ota_window": ""}, clock=clock.time)
    answers = []
    tracker.request = lambda *a, **k: answers.pop(0) if answers else {"status": "ok", "data": {}}
    manager.answers = answers
    return manager


def fill(tracker):
    send(tracker, "bridge/devices", [coordinator(), *map(plug, IEEES[:3]), plug(OTHER, "SB-1")])
    for ieee in IEEES:
        offer(tracker, ieee)
        send(tracker, f"{NAMES[ieee]}/availability", "online")


def update_next(ota):
    """What the worker loop does with the next device in the queue."""
    item = ota._next()
    assert item
    ota._run(item)
    record = ota._record(item["ieee"])
    if ota.answers == [] and record["update"]["state"] == "updating":
        offer(ota.tracker, item["ieee"], state="idle", installed=33)
    return item["ieee"]


def entry_of(ota):
    return ota.tracker.data["ota_rollouts"][KEY]


def test_first_device_goes_and_the_others_wait(ota, clock):
    snap = ota.snapshot()
    [tip] = snap["rollout_offers"]
    assert (tip["key"], tip["count"], len(tip["choices"])) == (KEY, 3, 3)
    assert ota.rollout_start(KEY, SECOND) == {"ok": True}
    assert [i["ieee"] for i in ota.queue] == [SECOND]
    assert not ota.rollout_start(KEY, FIRST)["ok"]

    assert update_next(ota) == SECOND
    assert entry_of(ota)["state"] == "watching"
    snap = ota.snapshot()
    assert snap["rollout_offers"] == [] and snap["held"] == [FIRST, THIRD]
    [row] = snap["rollouts"]
    assert (row["state"], row["first"], row["rest"]) == ("watching", SECOND, 2)

    # Update all takes only the other model, and says who was left out.
    result = ota.enqueue_all(force=True)
    assert result["queued"] == [OTHER] and result["held"] == [FIRST, THIRD]
    # One device by hand still works.
    assert ota.enqueue([FIRST])["queued"] == [FIRST]


@pytest.mark.parametrize("state", ["updating", "watching", "ready", "look"])
def test_overnight_run_leaves_the_others_alone(ota, clock, state):
    ota.rollout_start(KEY, FIRST)
    update_next(ota)
    entry_of(ota)["state"] = state
    now = datetime.now(timezone.utc)
    ota.options["ota_window"] = f"{now:%H}:00-{(now.hour + 2) % 24:02d}:00"
    ota.tracker.local_tz = timezone.utc
    assert ota._next()["ieee"] == OTHER
    assert ota._next() is None
    ota.rollout_stop(KEY)
    assert {ota._next()["ieee"], ota._next()["ieee"]} == {SECOND, THIRD}


def test_rest_needs_the_click(ota, clock):
    ota.rollout_start(KEY, FIRST)
    assert not ota.rollout_rest(KEY)["ok"]
    update_next(ota)
    assert not ota.rollout_rest(KEY)["ok"]
    rollout.move(entry_of(ota), "ready", clock.time())
    for _ in range(100):
        clock.advance(hours=1)
        ota.rollout_tick()
    assert ota.queue == [] and entry_of(ota)["state"] == "ready"
    assert ota.rollout_rest(KEY)["queued"] == [SECOND, THIRD]
    [row] = ota.snapshot()["rollouts"]
    assert (row["state"], row["total"], row["rest"], row["queued"]) == ("done", 2, 2, 2)
    update_next(ota)
    assert ota.snapshot()["rollouts"][0]["rest"] == 1
    clock.advance(days=8)
    ota.rollout_tick()
    assert ota.tracker.data["ota_rollouts"] == {}


def test_two_real_days_through_the_ticks(ota, clock):
    tracker = ota.tracker
    for _ in range(4 * 24):
        clock.advance(hours=1)
        for ieee in IEEES:
            offer(tracker, ieee)
    ota.rollout_start(KEY, FIRST)
    update_next(ota)
    start = clock.time()
    while entry_of(ota)["state"] == "watching" and clock.time() < start + 3 * DAY:
        clock.advance(minutes=10)
        offer(tracker, FIRST, state="idle", installed=33)
        ota.rollout_tick()
    assert entry_of(ota)["state"] == "ready", entry_of(ota)["reasons"]
    assert 48 * HOUR <= clock.time() - start <= 48 * HOUR + 600


def test_failed_first_device_needs_a_look(ota):
    ota.answers.append({"status": "error", "error": "boom"})
    ota.rollout_start(KEY, FIRST)
    update_next(ota)
    assert entry_of(ota)["state"] == "look"
    assert entry_of(ota)["reasons"][0]["code"] == "failed" and entry_of(ota)["reasons"][0]["text"]
    assert ota.snapshot()["held"] == IEEES[:3]
    # The user may go on anyway.
    assert ota.rollout_rest(KEY)["queued"] == [SECOND, THIRD]


def test_skipped_cancelled_and_stopped(ota):
    ota.rollout_start(KEY, FIRST)
    ota.cancel(FIRST)
    assert ota.tracker.data["ota_rollouts"] == {} and ota.snapshot()["rollout_offers"]
    ota.rollout_start(KEY, FIRST)
    send(ota.tracker, f"{NAMES[FIRST]}/availability", "offline")
    assert ota._next() is None
    assert entry_of(ota)["reasons"] == [{"code": "failed", "text": "Device is offline"}]
    assert ota.rollout_stop(KEY)["ok"] and not ota.rollout_stop(KEY)["ok"]
    assert ota.snapshot()["held"] == []
    ota.rollout_start(KEY, SECOND)
    assert ota.rollout_stop(KEY)["ok"] and ota.queue == [] and entry_of(ota)["why"] == "user"


def test_another_version_ends_it(ota, clock):
    ota.rollout_start(KEY, FIRST)
    update_next(ota)
    offer(ota.tracker, SECOND, latest=34)
    offer(ota.tracker, THIRD, latest=34)
    clock.advance(minutes=2)
    ota.rollout_tick()
    assert (entry_of(ota)["state"], entry_of(ota)["why"]) == ("stopped", "version")
    snap = ota.snapshot()
    assert snap["held"] == [] and snap["rollouts"] == []
    assert [(o["to"], o["replaced"]) for o in snap["rollout_offers"]] == [(34, True)]


def test_nothing_offered_without_a_second_device_or_a_good_first_one(ota):
    offer(ota.tracker, FIRST, state="idle", installed=33)
    offer(ota.tracker, SECOND, state="idle", installed=33)
    assert ota.snapshot()["rollout_offers"] == []
    assert not ota.rollout_start(KEY, THIRD)["ok"]
    offer(ota.tracker, SECOND)
    for ieee in (SECOND, THIRD):
        send(ota.tracker, f"{NAMES[ieee]}/availability", "offline")
    assert ota.snapshot()["rollout_offers"] == []
    assert ota.rollout_start(KEY, THIRD)["error"] == "Device is offline"


def test_a_queued_device_blocks_the_start(ota):
    ota.enqueue([SECOND])
    assert not ota.rollout_start(KEY, FIRST)["ok"]
    assert ota.tracker.data["ota_rollouts"] == {}


def test_kept_over_a_restart_and_a_restore(ota, make_tracker, clock):
    ota.rollout_start(KEY, FIRST)
    update_next(ota)
    assert ota.tracker.save()
    again = make_tracker()
    again.load()
    assert again.data["ota_rollouts"][KEY]["state"] == "watching"
    fresh = OtaManager(again, {}, clock=clock.time)
    assert fresh.snapshot()["held"] == [SECOND, THIRD]
    backup = json.loads(ota.tracker.backup())
    backup["history"]["ota_rollouts"]["bad"] = {"state": 1}
    assert again.restore(backup)["ok"]
    assert list(again.data["ota_rollouts"]) == [KEY]


def test_route_is_only_for_zigbee2mqtt():
    from zha import ZHA_BLOCKED_PATHS

    assert "/api/ota/rollout" in ZHA_BLOCKED_PATHS
