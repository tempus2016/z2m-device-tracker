"""What Shepherd asks ZHA to do (zha_control.py): the switch, a requested scan, coordinator backups. Invented data."""

from __future__ import annotations

import json
import os
import re
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

import map_gate
import pytest
import yaml
import zha_control
from map_gate import QUIET_SECONDS, MapGate
from zha import SCAN_POLL_SECONDS, ZHA_BLOCKED_PATHS, ZhaSource
from zha_control import ZhaControl, as_coordinator_backup, newest, scan_seconds

ROOT = Path(__file__).resolve().parents[1]
COORD, PLUG, BUTTON = ("f0:0d:ca:fe:00:00:00:0" + n for n in "123")
KEY = "01:23:45:67:89:ab:cd:ef:01:23:45:67:89:ab:cd:ef"


def device(ieee: str, kind: str, neighbors=(), routes=0, **extra) -> dict:
    return {
        "ieee": ieee,
        "name": f"Sim {ieee[-2:]}",
        "device_type": kind,
        "available": True,
        "neighbors": [{"ieee": i, "relationship": r, "lqi": str(q)} for i, r, q in neighbors],
        "routes": [{}] * routes,
        **extra,
    }


def devices(lqi: int = 200) -> list[dict]:
    return [
        device(COORD, "Coordinator", [(PLUG, "Child", lqi)]),
        device(PLUG, "Router", [(COORD, "Parent", lqi), (BUTTON, "Child", 90)]),
        device(BUTTON, "EndDevice"),
    ]


def backup(when: str = "2026-06-01T11:00:00+00:00", ieees=(PLUG, BUTTON), key: str | None = KEY) -> dict:
    return {
        "version": 1,
        "backup_time": when,
        "network_info": {
            "extended_pan_id": "aa:bb:cc:dd:ee:ff:00:11",
            "pan_id": "1A62",
            "channel": 15,
            "network_key": {"key": key, "tx_counter": 5},
            "key_table": [],
            "children": [ieees[0]] if ieees else [],
            "nwk_addresses": {i: "1234" for i in ieees} | {COORD: "0000"},
        },
        "node_info": {"ieee": COORD},
    }


# ------------------------------------------------------------ pure parts


def test_scan_seconds_counts_what_has_to_be_asked():
    assert scan_seconds([]) == 10
    # Two tables of one answer each; end devices are not asked.
    assert scan_seconds([device(PLUG, "Router"), device(BUTTON, "EndDevice")]) == round(10 + 2 * 1.6)
    seven = [(BUTTON, "Child", 1)] * 7
    assert scan_seconds([device(PLUG, "Router", seven, routes=10)]) == round(10 + 5 * 1.6)
    assert scan_seconds([device(PLUG, "Router", available=False)]) == 50


def test_newest_skips_what_is_no_usable_backup():
    old, new = backup("2026-05-01T00:00:00+00:00"), backup("2026-06-01T00:00:00")
    assert newest([new, old, backup("2026-07-01T00:00:00", key=None), {"backup_time": "x"}, None]) is new
    assert newest([]) is None and newest(None) is None


def test_view_leaves_out_the_coordinator_itself():
    view = as_coordinator_backup(backup())
    assert [d["ieee_address"] for d in view["devices"]] == ["f00dcafe00000002", "f00dcafe00000003"]
    assert (view["channel"], view["pan_id"], view["extended_pan_id"]) == (15, "1A62", "aabbccddeeff0011")


# ------------------------------------------------------------ the gate


@pytest.fixture
def mono(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(map_gate.time, "monotonic", lambda: now[0])
    return now


def value(lqi: int = 1) -> dict:
    return {"links": [{"sourceIeeeAddr": "a", "targetIeeeAddr": "b", "relationship": 1, "lqi": lqi}]}


def test_requested_scan_passes_once_though_no_link_changed(mono):
    gate = MapGate()
    assert not gate.due(value())
    assert gate.due(value())
    assert not gate.due(value())
    gate.request(100)
    assert gate.requested
    assert not gate.due(value())
    mono[0] += 90  # quiet long enough, but the scan can't be done yet
    assert not gate.due(value())
    mono[0] += 20
    assert gate.due(value())
    assert not gate.requested and not gate.due(value())


def test_requested_scan_waits_until_link_quality_settles(mono):
    gate = MapGate()
    gate.request(10)
    assert not gate.due(value(1))
    mono[0] += QUIET_SECONDS
    assert not gate.due(value(2))  # still filling
    mono[0] += QUIET_SECONDS - 1
    assert not gate.due(value(2))
    mono[0] += 1
    assert gate.due(value(2))


def test_cancelled_request_goes_back_to_normal(mono):
    gate = MapGate()
    gate.request(10)
    assert not gate.due(value())
    gate.cancel()
    assert gate.due(value())


# ------------------------------------------------------------ routing scan


class Socket:
    """Home Assistant's websocket: silent after a scan request, as the real one is, unless told to refuse."""

    def __init__(self, refuse: bool = False) -> None:
        self.sent, self.refuse, self.closed = [], refuse, False

    def settimeout(self, _):
        pass

    def send(self, text):
        self.sent.append(json.loads(text))

    def recv(self):
        if self.refuse:
            return json.dumps({"id": 1, "success": False, "error": {"message": "secret"}})
        raise TimeoutError

    def close(self):
        self.closed = True


@pytest.fixture
def make(make_tracker):
    def factory(allowed: bool = True, answers: dict | None = None, refuse: bool = False, topics=("zha",)):
        tracker = make_tracker(list(topics), options={"zha_actions": allowed})
        socket, calls = Socket(refuse), []

        def call(messages, timeout=15):
            calls.append(messages[0]["type"])
            answer = (answers or {})[messages[0]["type"]]
            if isinstance(answer, Exception):
                raise answer
            return [answer]

        control = ZhaControl(tracker, tracker.options, call, lambda: socket)
        control.source = ZhaSource(tracker, lambda: None, threading.Event())
        control.sockets, control.calls = socket, calls
        return tracker, control

    return factory


def run_scan(control, timeout=5, cause=None) -> tuple[threading.Thread, dict]:
    result: dict = {}
    worker = threading.Thread(target=lambda: result.update(control.scan(timeout, cause)))
    worker.start()
    for _ in range(500):
        if control.sockets.closed or not worker.is_alive():
            break
        threading.Event().wait(0.01)
    return worker, result


def test_scan_runs_and_stores_the_map_though_nothing_changed(make, monkeypatch):
    tracker, control = make()
    source = control.source
    source.apply_devices(devices())
    source.apply_devices(devices())
    assert len(tracker.scans["zha"]) == 1
    monkeypatch.setattr(map_gate, "QUIET_SECONDS", 0)
    source._scan_seconds = 0
    cause = {"kind": "offline", "ieee": "0xf00dcafe00000002", "name": "Sim 02", "more": 0}
    worker, result = run_scan(control, cause=cause)
    assert control.sockets.sent == [{"id": 1, "type": "zha/topology/update"}]
    assert tracker.data["networkmap"]["zha"]["running_since"]
    source.apply_devices(devices(150))
    source.apply_devices(devices(150))
    worker.join(5)
    assert result == {"zha": "ok"}
    info = tracker.data["networkmap"]["zha"]
    assert "running_since" not in info and info["status"] == "ok"
    assert len(tracker.scans["zha"]) == 2 and tracker.scans["zha"][-1]["reason"] == "change"


def test_scan_that_never_settles_times_out_and_keeps_the_map(make):
    tracker, control = make()
    control.source.apply_devices(devices())
    control.source.apply_devices(devices())
    before = tracker.data["networkmap"]["zha"]["scanned_at"]
    assert control.scan(0.01) == {"zha": "timeout"}
    info = tracker.data["networkmap"]["zha"]
    assert info["status"] == "timeout" and info["scanned_at"] == before and "running_since" not in info
    assert not control.source._map.requested and not tracker._scan_cause


def test_scan_ends_when_zha_is_lost_or_refuses(make):
    tracker, control = make()
    control.source.apply_devices(devices())
    worker, result = run_scan(control)
    control.source.apply_devices(None)
    worker.join(5)
    assert result == {"zha": "error"}
    assert control.scan(1) == {"zha": "error"}  # offline now: not even asked
    assert len(control.sockets.sent) == 1

    tracker, control = make(refuse=True)
    control.source.apply_devices(devices())
    assert control.scan(5) == {"zha": "error"}
    assert "secret" not in json.dumps(tracker.data["networkmap"])


def test_switched_off_nothing_is_sent(make):
    tracker, control = make(allowed=False)
    control.source.apply_devices(devices())
    assert control.scan(1) == {"zha": "not allowed"}
    assert control.back_up() == {"ok": False, "error": zha_control.NOT_ALLOWED}
    assert control.sockets.sent == [] and control.calls == []
    assert "running_since" not in tracker.data["networkmap"].get("zha", {})


def test_the_source_reads_faster_while_a_scan_runs(make):
    source = make()[1].source
    assert source.poll_seconds == 60 > SCAN_POLL_SECONDS
    source.begin_scan()
    assert source._map.requested
    source.end_scan()
    assert not source._map.requested


@pytest.mark.parametrize(("allowed", "waiting"), [(True, True), (False, False)])
def test_a_change_in_zhas_mesh_starts_the_wait_only_when_allowed(make, allowed, waiting):
    tracker, control = make(allowed=allowed)
    control.source.apply_devices(devices())
    down = devices()
    down[1]["available"] = False
    control.source.apply_devices(down)
    assert bool(tracker.scan_triggers.get("zha")) is waiting
    joined = down + [device("f0:0d:ca:fe:00:00:00:04", "Router")]
    control.source.apply_devices(joined)
    kinds = [t["kind"] for t in tracker.scan_triggers.get("zha", [])]
    assert kinds == (["offline", "joined"] if waiting else [])


def test_scan_topics(make):
    assert make(topics=("zigbee2mqtt", "zha", "matter"))[0].scan_topics == ["zigbee2mqtt", "zha"]
    assert make(allowed=False, topics=("zigbee2mqtt", "zha"))[0].scan_topics == ["zigbee2mqtt"]
    assert make(topics=("matter",))[0].scan_topics == []


# ------------------------------------------------------------ backups

LIST, CREATE = "zha/network/backups/list", "zha/network/backups/create"


def problem(tracker) -> str | None:
    found = [i for i in tracker.evaluate_health()[0] if i["kind"] == "coordinator_backup"]
    return found[0]["msg"] if found else None


def test_backups_are_read_without_the_switch_and_the_key_stays_in_the_copy(make, data_dir, caplog):
    caplog.set_level("DEBUG")
    tracker, control = make(allowed=False, answers={LIST: [backup("2026-05-20T00:00:00+00:00"), backup()]})
    assert control.read_backups()
    info = tracker.coordinator_backups()["zha"]
    assert info["found"] and info["date"] == "2026-06-01T11:00:00+00:00" and info["devices"] == 2
    page = tracker.snapshot_json()
    page = page if isinstance(page, str) else page.decode()
    assert json.loads(page)["backup_copies"]["zha"][0]["devices"] == 2
    for text in (page, caplog.text, (data_dir / "coordinator_backups/index.json").read_text()):
        assert KEY not in text and KEY.replace(":", "") not in text
    copy = tracker.backup_history.path("zha", tracker.backup_copies()["zha"][0]["id"])
    assert os.stat(copy).st_mode & 0o777 == 0o600
    # The download is ZHA's own format, so Home Assistant can restore it.
    assert json.loads(Path(copy).read_text()) == backup()


def test_check_for_zha(make, clock):
    now = datetime.fromtimestamp(clock.now if hasattr(clock, "now") else clock(), tz=timezone.utc)
    ago = lambda days: (now - timedelta(days=days)).isoformat()  # noqa: E731
    tracker, control = make(answers={})
    assert problem(tracker) is None  # nothing read yet: nothing to say
    for answer, expected in (
        ([], "backup_missing_zha"),
        ([backup(ago(5))], "backup_old_zha"),
        ([backup(ago(5)), backup(ago(1))], None),
    ):
        tracker, control = make(answers={LIST: answer})
        assert control.read_backups()
        assert problem(tracker) == expected


def test_failed_read_is_quiet_and_tried_again_soon(make, caplog):
    caplog.set_level("DEBUG")
    tracker, control = make(answers={LIST: RuntimeError(KEY)})
    assert not control.read_backups()
    assert KEY not in caplog.text
    assert tracker.coordinator_backups(force=True)["zha"] == {"found": False}
    assert not control.read_due(control.read_at - 1) and control.read_due(control.read_at)


def test_back_up_now(make, caplog):
    tracker, control = make(answers={CREATE: {"backup": backup(), "is_complete": True}})
    assert control.back_up() == {"ok": True, "error": None, "kept": True}
    assert control.back_up()["kept"] is True  # asked for: kept even though nothing changed
    assert tracker.coordinator_backups()["zha"]["exists"]

    tracker, control = make(answers={CREATE: {"backup": backup(), "is_complete": False}})
    assert not control.back_up()["ok"]
    tracker, control = make(answers={CREATE: RuntimeError(KEY)})
    result = control.back_up()
    assert not result["ok"] and KEY not in result["error"] + caplog.text
    assert not control.lock.locked()


# ------------------------------------------------------------ setting and routes


def test_setting_is_off_by_default_everywhere():
    import app_options

    config = yaml.safe_load((ROOT / "z2m_tracker/config.yaml").read_text(encoding="utf-8"))
    assert config["options"]["zha_actions"] is False and config["schema"]["zha_actions"] == "bool?"
    assert app_options.DEFAULT_OPTIONS["zha_actions"] is False and "zha_actions" in app_options.SETTINGS


def test_routes_enforce_the_switch(monkeypatch):
    import main  # noqa: F401 - the routes read the state main builds, so main loads first
    import routes_devices
    from routes import POST_ROUTES

    started = []
    monkeypatch.setattr(routes_devices, "run_networkmap", lambda instance, zha: started.append((instance, zha)) or True)

    class Tracker:
        mqtt_topics: list[str] = []

    class Control:
        allowed = False

        def back_up(self):
            started.append("backup")
            return {"ok": True, "error": None, "kept": True}

    control = Control()
    monkeypatch.setattr(routes_devices, "tracker", Tracker())
    monkeypatch.setattr(routes_devices, "zha_control", control)
    monkeypatch.setattr(routes_devices, "base_topics", ["zha", "matter"])
    scan, back_up = POST_ROUTES["/api/networkmap"], POST_ROUTES["/api/zha/backup"]
    assert scan({}, "")[0] == scan({"instance": "zha"}, "")[0] == back_up({}, "")[0] == 403
    assert scan({"instance": "matter"}, "")[0] == 400
    assert started == []
    control.allowed = True
    assert scan({"instance": "zha"}, "")[0] == back_up({}, "")[0] == 200
    assert started == [("zha", True), "backup"]
    assert "/api/networkmap" not in ZHA_BLOCKED_PATHS


def test_page_texts_exist():
    texts = json.loads((ROOT / "z2m_tracker/app/www/i18n/en.json").read_text(encoding="utf-8"))
    for msg in ("backup_missing_zha", "backup_old_zha"):
        assert f"issue.{msg}.detail" in texts
    source = "".join(p.read_text(encoding="utf-8") for p in (ROOT / "z2m_tracker/app/www/js").glob("*.js"))
    used = set(re.findall(r'"((?:copies\.zha|coord\.backup_zha|zha\.|map\.zha_scan_off)[a-z_]*)"', source))
    assert len(used) >= 8 and used <= set(texts)
