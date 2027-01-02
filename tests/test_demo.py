"""Demo mode: the invented home is stable, stays inside its own folder and can't be changed."""

from __future__ import annotations

import builtins
import json
import os
import re
import time
from pathlib import Path

import demo
import pytest
import tracker_base

ROOT = Path(__file__).resolve().parents[1]
MAIN = (ROOT / "z2m_tracker/app/main.py").read_text(encoding="utf-8")
WEB_SERVER = (ROOT / "z2m_tracker/app/web_server.py").read_text(encoding="utf-8")
ROUTES_DEVICES = (ROOT / "z2m_tracker/app/routes_devices.py").read_text(encoding="utf-8")
# Routes the page's GET dispatcher has that the demo refuses on purpose: files of the user's own data.
REFUSED_GETS = {
    "/api/backup",
    "/api/settings_file",
    "/api/coordinator_backup",
    "/api/device_settings",
    "/api/stand_in",
    "/api/photo",
    "/api/battery_cells",
    "/api/zha/groupable",
    "/api/groupable",
    "/api/setup_log",
    "/api/setups/compare",
    "/api/group/rooms",
    "/api/put_back",
    "/api/z2m/news",
    "/api/replace/check",
    "/api/since",
    "/api/storage",
    "/api/other_homes",
    "/api/storage/plan",
    "/api/signal_marks",
    "/api/removal",
    "/api/walk",
    "/api/bt_coverage",
    "/api/migration",
    "/api/network_change",
}


@pytest.fixture(scope="module")
def now() -> float:
    return time.time()


@pytest.fixture(scope="module")
def built(tmp_path_factory, now) -> Path:
    folder = tmp_path_factory.mktemp("demo")
    assert demo.build(folder, now) == 24
    return folder


def _history(folder: Path) -> dict:
    return json.loads((folder / "history.json").read_text(encoding="utf-8"))


def _method(name: str) -> str:
    """The source of one Handler method in web_server.py."""
    start = WEB_SERVER.index(f"    def {name}(self")
    end = WEB_SERVER.find("\n    def ", start + 1)
    return WEB_SERVER[start : end if end != -1 else len(WEB_SERVER)]


def test_home_has_24_invented_devices_in_six_or_more_areas(built):
    devices = [d for d in _history(built)["devices"].values() if d.get("type") != "Coordinator"]
    assert len(devices) == demo.DEVICE_COUNT == 24
    assert all(d["friendly_name"].startswith("Sim ") and d["ieee"].startswith("0xf00dcafe") for d in devices)
    assert all(d["instance"] == "zigbee2mqtt" for d in devices)
    assert len({d["area"] for d in devices}) >= 6
    kinds = {d["type"] for d in devices}
    assert kinds == {"Router", "EndDevice"}
    assert sum(d["type"] == "Router" for d in devices) >= 6
    assert sum(d.get("battery") is not None for d in devices) >= 12


def test_history_tells_the_story(built):
    data = _history(built)
    devices = data["devices"]
    events = data["events"]
    actions = [e.get("action") or e.get("event") or "" for e in events]
    text = json.dumps(events)
    assert "Sim Door Hall" in text and devices[demo.ieee_of(17)]["friendly_name"] == "Sim Door Front"
    assert any("joined" in a for a in actions) or "joined" in text
    plug = devices[demo.ieee_of(1)]
    assert plug["software_build_id"] == "1.1.0-sim" and plug["firmware_changed"]
    for n in demo.REPLACED:
        assert len(devices[demo.ieee_of(n)]["battery_info"]["replacements"]) == 1
    assert devices[demo.ieee_of(16)]["battery"] < 15
    first = min(d["first_seen"] for d in devices.values())
    assert 29 <= (time.time() - tracker_base.datetime.fromisoformat(first).timestamp()) / 86400 <= 31
    scans = json.loads((built / "scans.json").read_text(encoding="utf-8"))["zigbee2mqtt"]
    assert len(scans) == len(demo.SCANS)
    assert data["networkmap"]["zigbee2mqtt"]["status"] == "ok"


def test_two_builds_at_the_same_moment_are_the_same(built, now, tmp_path):
    assert demo.build(tmp_path, now) == 24
    for name in ("history.json", "scans.json", "metrics.json"):
        assert json.loads((tmp_path / name).read_text()) == json.loads((built / name).read_text()), name


def test_build_writes_only_inside_its_folder_and_puts_the_clock_back(tmp_path, monkeypatch):
    folder = tmp_path / "home"
    folder.mkdir()
    written: list[str] = []
    real_open, real_os_open, real_replace = builtins.open, os.open, os.replace

    def spy_open(file, mode="r", *args, **kwargs):
        if isinstance(file, (str, os.PathLike)) and set(mode) & set("wax+"):
            written.append(os.fspath(file))
        return real_open(file, mode, *args, **kwargs)

    def spy_os_open(path, flags, *args, **kwargs):
        if flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT):
            written.append(os.fspath(path))
        return real_os_open(path, flags, *args, **kwargs)

    def spy_replace(src, dst, *args, **kwargs):
        written.extend((os.fspath(src), os.fspath(dst)))
        return real_replace(src, dst, *args, **kwargs)

    monkeypatch.setattr(builtins, "open", spy_open)
    monkeypatch.setattr(os, "open", spy_os_open)
    monkeypatch.setattr(os, "replace", spy_replace)
    clock_before = tracker_base._now
    demo.build(folder, time.time())
    monkeypatch.undo()

    assert written
    assert all(Path(path).resolve().is_relative_to(folder.resolve()) for path in written), written
    assert tracker_base._now is clock_before
    assert sorted(p.name for p in tmp_path.iterdir()) == ["home"]


def test_loaded_home_has_no_way_out_and_shows_its_problems(built, tmp_path):
    import shutil

    folder = tmp_path / "copy"
    shutil.copytree(built, folder)
    source = demo.DemoSource(folder)
    tracker = source.tracker
    # Nothing can be published, no alert goes anywhere, and every file is in the demo's own folder.
    assert tracker.publish is None and tracker.on_event is None
    assert Path(tracker.data_path).parent == folder and Path(tracker.scans_path).parent == folder
    assert Path(tracker.metrics.path).parent == folder and Path(tracker.config_dir).parent == folder
    # The map's playback has scans to play, with changes between them.
    times = [scan["at"] for scan in tracker.scans["zigbee2mqtt"]]
    frames = tracker.scan_frames("zigbee2mqtt", times[0])["frames"]
    assert [f["at"] for f in frames] == times and any(any(f["changes"].values()) for f in frames[1:])
    assert tracker.base_topics == ["zigbee2mqtt"] == source.base_topics

    snapshot = json.loads(source.devices_json())
    assert snapshot["demo"] == 24
    assert len([d for d in snapshot["devices"] if d["type"] != "Coordinator"]) == 24
    by_kind = {(i["kind"], i["name"]) for i in snapshot["issues"]}
    assert ("offline", "Sim Bulb Garage") in by_kind
    assert ("battery_low", "Sim Motion Hall") in by_kind
    assert ("weak_signal", "Sim Motion Garage") in by_kind
    assert len(tracker.scan_history("zigbee2mqtt")) == len(demo.SCANS)

    # The devices keep reporting while the demo is watched, at most once a minute.
    version = tracker.soft_revision
    source.tick(time.time())
    assert tracker.soft_revision == version
    source.tick(time.time() + demo.TICK_SECONDS + 1, force=True)
    # Routes that would ask Home Assistant or Zigbee2MQTT get a fixed answer instead.
    assert source.fixed("/api/areas")["areas"][0] == {"id": "kitchen", "name": "Kitchen"}
    assert source.fixed("/api/ha/leftovers") == {"ready": True, "leftovers": []}
    assert source.fixed("/api/ota")["queue"] == []
    assert source.fixed("/api/devices") is None

    source.close()
    assert not folder.exists()


def test_start_builds_in_a_child_process_and_cleans_up():
    source = demo.start()
    try:
        assert source.folder.name.startswith("shepherd-demo-")
        assert not str(source.folder).startswith("/data")
        assert source.device_count == 24
        assert json.loads(source.devices_json())["demo"] == 24
    finally:
        source.close()
    assert not source.folder.exists()


def test_post_gate_refuses_every_route_but_the_switch():
    assert demo.refuses_post("/api/forget")
    assert demo.refuses_post("/api/settings")
    assert demo.refuses_post("/api/restore")
    assert demo.refuses_post("/api/a_route_added_next_year")
    assert not demo.refuses_post(demo.POST_PATH)


def test_get_gate_refuses_routes_it_has_no_answer_for():
    assert demo.refuses_get("/api/backup")
    assert demo.refuses_get("/api/a_route_added_next_year")
    assert not demo.refuses_get("/api/devices")
    assert not demo.refuses_get("/js/core.js")
    assert not demo.refuses_get("/")


def test_main_decides_the_post_gate_once_before_any_route():
    """main.py starts threads and writes /data on import, so its wiring is checked in the source."""
    body = _method("do_POST")
    gate = body.index("demo.refuses_post(path)")
    assert body.count("demo.refuses_post(") == 1
    assert "self._json(409" in body[gate : gate + 200]
    for later in ('"/api/restore"', "self._body(", "POST_ROUTES.get(path)"):
        assert gate < body.index(later), later
    assert "@post(demo.POST_PATH)\ndef _post_demo" in ROUTES_DEVICES


def test_main_get_routes_all_have_a_demo_decision():
    body = _method("_get")
    switch = body.index('tracker = view.tracker if view is not None else globals()["tracker"]')
    assert body.index("demo.refuses_get(path)") < switch
    routes = set(re.findall(r'path == "(/api/[^"]+)"', body))
    assert routes, "no routes found"
    assert all(body.index(f'path == "{route}"') > switch for route in routes)
    undecided = routes - demo.GET_PATHS - REFUSED_GETS
    assert not undecided, f"say what demo mode shows for {sorted(undecided)}: add to demo.GET_PATHS or refuse"
    assert not demo.GET_PATHS & REFUSED_GETS
    assert demo.GET_PATHS <= routes


def test_the_integration_never_gets_the_demo():
    view = _method("_demo_view")
    assert "self._integration()" in view and "return None" in view
    assert "not self._integration() and demo.refuses_post(path)" in _method("do_POST")
    wait = _method("_wait")
    assert "self._demo_view()" in wait
