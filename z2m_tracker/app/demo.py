"""Demo mode: an invented home the sidebar can show instead of the user's own devices.

Safety comes first. The demo is a second Tracker that shares nothing with the real one:

- its files live in a temporary folder that is deleted when the demo is turned off (never /data);
- it has no MQTT client (`publish` stays None), no alert callback (`on_event` stays None) and no
  Home Assistant client, so nothing can leave it;
- main.py refuses every POST from the page while the demo is shown, so nothing can change it.

The 30 days of history are made by replaying generated Zigbee2MQTT messages over a fake clock. A fake
clock means patching the tracker modules' time, which the real tracker (running in the same process)
must never see, so `start()` does the replay in a child process (`python demo.py <folder>`) and the
app only loads the files it wrote. Everything is worked out from a fixed seed and is relative to
"now": two builds at the same moment give the same home.
"""

from __future__ import annotations

import json
import logging
import random
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import types
from datetime import datetime, timezone, tzinfo
from pathlib import Path

_LOGGER = logging.getLogger("z2m_tracker")

BASE = "zigbee2mqtt"
SEED = 20261220
DAYS = 30
COORDINATOR = "0xf00dcafe00000000"
# How often a mains device and a battery device report in the replay, in minutes.
ROUTER_MINUTES = 30
BATTERY_MINUTES = 60
STEP_MINUTES = 30
BUILD_TIMEOUT = 120
# While the demo is shown its devices keep reporting, at most this often (seconds).
TICK_SECONDS = 60

# The one request the page may still send while the demo is shown: the switch itself.
POST_PATH = "/api/demo"
REFUSED = "Not available in demo mode"
# The /api/ routes the page may read while the demo is shown. main.py answers each from the demo home
# or with a fixed empty answer, never from the real tracker. A route that isn't listed is refused, so
# one added later stays shut until someone decides what the demo should show for it.
GET_PATHS = frozenset(
    {
        "/api/devices",
        "/api/delta",
        "/api/settings",
        "/api/community",
        "/api/model_advice",
        "/api/version",
        "/api/wait",
        "/api/ota",
        "/api/scans",
        "/api/scans/frames",
        "/api/changes",
        "/api/problems",
        "/api/whatif",
        "/api/replace/proof",
        "/api/binding",
        "/api/parents",
        "/api/messages",
        "/api/z2m_log",
        "/api/report_pattern",
        "/api/helper_report",
        "/api/guide",
        "/api/guide/check",
        "/api/metrics",
        "/api/floorplan/image",
        "/api/floorplan/timeline",
        "/api/areas",
        "/api/ha/leftovers",
        "/api/retained",
        "/api/broker",
        "/api/review",
        "/api/goals",
        "/api/export.csv",
    }
)


def refuses_post(path: str) -> bool:
    """True for every POST the page sends while the demo is shown, except the demo switch."""
    return path != POST_PATH


def refuses_get(path: str) -> bool:
    """True for an /api/ GET the demo has no answer for (a backup download, a route added later)."""
    return path.startswith("/api/") and path not in GET_PATHS


# model key -> (model, description, type, exposed readings, battery type)
MODELS = {
    "plug": ("SW-PLUG-01", "Smart plug with power monitoring", "Router", ("state", "power"), None),
    "bulb": ("SW-BULB-02", "Dimmable bulb", "Router", ("state", "brightness"), None),
    "motion": ("SW-MOT-03", "Motion sensor", "EndDevice", ("occupancy", "illuminance", "battery"), "CR2450"),
    "door": ("SW-DOOR-04", "Door and window sensor", "EndDevice", ("contact", "battery"), "CR2032"),
    "climate": (
        "SW-TH-05",
        "Temperature and humidity sensor",
        "EndDevice",
        ("temperature", "humidity", "battery"),
        "CR2032",
    ),
    "leak": ("SW-LEAK-06", "Water leak sensor", "EndDevice", ("water_leak", "battery"), "CR2032"),
    "button": ("SW-BTN-07", "Wireless button", "EndDevice", ("action", "battery"), "CR2032"),
}

# n, name, area, model key, parent n (0 = coordinator), link quality, battery % 30 days ago and now.
HOME = (
    (1, "Sim Plug Kitchen", "Kitchen", "plug", 0, 190, None, None),
    (2, "Sim Plug Lounge", "Lounge", "plug", 0, 175, None, None),
    (3, "Sim Bulb Lounge", "Lounge", "bulb", 2, 150, None, None),
    (4, "Sim Bulb Hall", "Hall", "bulb", 0, 160, None, None),
    (5, "Sim Plug Hall", "Hall", "plug", 0, 140, None, None),
    (6, "Sim Bulb Bedroom", "Bedroom", "bulb", 5, 130, None, None),
    (7, "Sim Plug Office", "Office", "plug", 5, 120, None, None),
    (8, "Sim Plug Garage", "Garage", "plug", 1, 95, None, None),
    (9, "Sim Bulb Garage", "Garage", "bulb", 8, 80, None, None),
    (10, "Sim Motion Kitchen", "Kitchen", "motion", 1, 160, 93, 88),
    (11, "Sim Door Kitchen", "Kitchen", "door", 1, 145, 78, 74),
    (12, "Sim Leak Kitchen Sink", "Kitchen", "leak", 1, 150, 100, 97),
    (13, "Sim Climate Lounge", "Lounge", "climate", 2, 155, 72, 67),
    (14, "Sim Motion Lounge", "Lounge", "motion", 3, 135, 95, 91),
    (15, "Sim Button Lounge", "Lounge", "button", 2, 140, 58, 55),
    (16, "Sim Motion Hall", "Hall", "motion", 4, 125, 31, 9),
    (17, "Sim Door Front", "Hall", "door", 4, 130, 84, 80),
    (18, "Sim Climate Bedroom", "Bedroom", "climate", 6, 110, 14, 98),
    (19, "Sim Button Bedroom", "Bedroom", "button", 6, 105, 49, 45),
    (20, "Sim Climate Bathroom", "Bathroom", "climate", 5, 115, 75, 71),
    (21, "Sim Leak Bathroom", "Bathroom", "leak", 5, 100, 11, 96),
    (22, "Sim Climate Office", "Office", "climate", 7, 98, 100, 96),
    (23, "Sim Motion Garage", "Garage", "motion", 8, 22, 69, 64),
    (24, "Sim Door Garage", "Garage", "door", 8, 61, 100, 99),
)
DEVICE_COUNT = len(HOME)
AREAS = tuple(dict.fromkeys(row[2] for row in HOME))

# What happens in the 30 days, as days before now.
JOINS = {22: 18.0, 24: 6.0}  # paired later than the rest
RENAME = (17, "Sim Door Hall", 14.0)  # was called this until then
FIRMWARE = (1, "1.0.2-sim", "1.1.0-sim", 9.0)
OFFLINE = (9, 2.0)  # stopped answering
REPLACED = {18: 12.0, 21: 20.0}  # new battery put in: the level jumps and the tracker notices
SCANS = (20.0, 10.0, 3.0, 0.04)  # routing scans


def ieee_of(n: int) -> str:
    return f"0xf00dcafe{n:08x}"


def _iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, tz=timezone.utc).isoformat(timespec="seconds")


def _name_at(n: int, name: str, days_ago: float) -> str:
    return RENAME[1] if n == RENAME[0] and days_ago > RENAME[2] else name


def device_entry(row: tuple, days_ago: float = 0.0) -> dict:
    """One bridge/devices entry, as the device was `days_ago` days before now."""
    n, name, _area, key, _parent, _lqi, _b0, _b1 = row
    model, description, dtype, readings, _battery = MODELS[key]
    build = "1.0.0-sim"
    if n == FIRMWARE[0]:
        build = FIRMWARE[1] if days_ago > FIRMWARE[3] else FIRMWARE[2]
    return {
        "ieee_address": ieee_of(n),
        "friendly_name": _name_at(n, name, days_ago),
        "type": dtype,
        "network_address": 4096 + n,
        "supported": True,
        "disabled": False,
        "interview_state": "SUCCESSFUL",
        "interview_completed": True,
        "interviewing": False,
        "power_source": "Battery" if dtype == "EndDevice" else "Mains (single phase)",
        "model_id": model,
        "manufacturer": "SimWorks",
        "software_build_id": build,
        "date_code": "20260101",
        "definition": {
            "model": model,
            "vendor": "SimWorks",
            "description": description,
            "exposes": [
                {"property": p, **({"type": "binary"} if p == "water_leak" else {})} for p in (*readings, "linkquality")
            ]
            + _power_on_exposes(key),
            "supports_ota": dtype == "Router",
        },
        "endpoints": {},
    }


def _power_on_exposes(key: str) -> list[dict]:
    """The bulbs and plugs have a setting for what they do after a power cut (power_on.py)."""
    if key not in POWER_ON:
        return []
    return [
        {"type": "light" if key == "bulb" else "switch", "features": []},
        {
            "type": "enum",
            "name": "power_on_behavior",
            "property": "power_on_behavior",
            "access": 7,
            "values": ["off", "on", "toggle", "previous"],
        },
    ]


def device_list(days_ago: float = 0.0) -> list[dict]:
    """bridge/devices as it was `days_ago` days before now: devices that joined later are missing."""
    coordinator = {
        "ieee_address": COORDINATOR,
        "friendly_name": "Coordinator",
        "type": "Coordinator",
        "network_address": 0,
        "supported": True,
        "disabled": False,
        "interview_state": "SUCCESSFUL",
        "interview_completed": True,
        "interviewing": False,
        "definition": None,
        "endpoints": {},
    }
    return [coordinator] + [device_entry(row, days_ago) for row in HOME if JOINS.get(row[0], DAYS + 1) >= days_ago]


def bridge_info() -> dict:
    return {
        "version": "2.7.0",
        "commit": "demo",
        "log_level": "info",
        "permit_join": False,
        "restart_required": False,
        "coordinator": {
            "type": "EmberZNet",
            "ieee_address": COORDINATOR,
            "meta": {"revision": "8.0.2 [GA]", "maintrel": 2, "majorrel": 8},
        },
        "network": {"channel": 15, "pan_id": 4660, "extended_pan_id": "0xf00dcafef00dcafe"},
        "config": {
            "advanced": {"channel": 15, "last_seen": "ISO_8601"},
            "availability": {"enabled": True},
            "homeassistant": {"enabled": True},
            "devices": {},
        },
    }


def network_map(days_ago: float = 0.0) -> dict:
    """A bridge/response/networkmap answer: every device linked to its parent."""
    nodes = [{"ieeeAddr": COORDINATOR, "friendlyName": "Coordinator", "type": "Coordinator", "networkAddress": 0}]
    links = []
    for n, name, _area, key, parent, lqi, _b0, _b1 in HOME:
        if JOINS.get(n, DAYS + 1) < days_ago or (n == OFFLINE[0] and days_ago < OFFLINE[1]):
            continue
        dtype = MODELS[key][2]
        nodes.append(
            {
                "ieeeAddr": ieee_of(n),
                "friendlyName": _name_at(n, name, days_ago),
                "type": dtype,
                "networkAddress": 4096 + n,
                "failed": [],
            }
        )
        links.append(
            {
                "source": {"ieeeAddr": ieee_of(n), "networkAddress": 4096 + n},
                "target": {
                    "ieeeAddr": ieee_of(parent) if parent else COORDINATOR,
                    "networkAddress": 4096 + parent if parent else 0,
                },
                "lqi": lqi,
                "linkquality": lqi,
                "depth": 2 if parent else 1,
                "relationship": 1 if dtype == "EndDevice" else 2,
                "routes": [],
            }
        )
    return {"status": "ok", "data": {"type": "raw", "routes": False, "value": {"nodes": nodes, "links": links}}}


def battery_at(row: tuple, days_ago: float) -> int | None:
    """The battery level `days_ago` days before now: a straight fall, with a jump where it was replaced."""
    n, b0, b1 = row[0], row[6], row[7]
    if b0 is None:
        return None
    changed = REPLACED.get(n)
    if changed is None:
        return round(b1 + (b0 - b1) * days_ago / DAYS)
    if days_ago > changed:
        # Falling towards empty before the change.
        return max(round(4 + (b0 - 4) * (days_ago - changed) / (DAYS - changed)), 1)
    return round(b1 + (100 - b1) * days_ago / changed)


# What each of them does after a power cut.
POWER_ON = {"plug": "previous", "bulb": "on"}


def state_payload(row: tuple, days_ago: float, when: float, rng: random.Random) -> dict:
    """One state message of a device, with readings that move a little."""
    n, _name, _area, key, _parent, lqi, _b0, _b1 = row
    payload: dict = {"linkquality": max(min(lqi + rng.randint(-6, 6), 255), 1), "last_seen": _iso(when)}
    if key in POWER_ON:
        payload["power_on_behavior"] = POWER_ON[key]
    hour = (when % 86400) / 3600
    if key == "plug":
        on = 7 <= hour < 23
        payload.update(state="ON" if on else "OFF", power=round(40 + n * 3 + rng.uniform(-4, 4), 1) if on else 0)
    elif key == "bulb":
        payload.update(state="ON" if 17 <= hour < 23 else "OFF", brightness=180)
    elif key == "motion":
        payload.update(occupancy=rng.random() < 0.3, illuminance=rng.randint(5, 400))
    elif key == "door":
        payload.update(contact=rng.random() > 0.1)
    elif key == "climate":
        payload.update(
            temperature=round(19 + (n % 4) + 2 * abs(12 - hour) / 12 + rng.uniform(-0.3, 0.3), 1),
            humidity=round(48 + (n % 7) + rng.uniform(-2, 2), 1),
        )
    elif key == "leak":
        payload.update(water_leak=False)
    elif key == "button":
        payload.update(action="single" if rng.random() < 0.2 else "")
    battery = battery_at(row, days_ago)
    if battery is not None:
        payload["battery"] = battery
    return payload


class _Clock:
    def __init__(self, start: float) -> None:
        self.now = start

    def time(self) -> float:
        return self.now

    def iso(self) -> str:
        return _iso(self.now)


def _clock_modules() -> list:
    import importlib

    import metrics as metrics_module
    import tracker as tracker_module

    parts = [importlib.import_module(name) for name in ("tracker_base", *tracker_module.PARTS)]
    return [tracker_module, *parts, metrics_module]


class _patched_clock:  # noqa: N801 - used as a context manager
    """Point the tracker modules at a fake clock, and put the real one back afterwards.

    Every Tracker in the process sees the fake clock while this is open: only for the child process
    that `start()` runs, and for tests.
    """

    def __init__(self, clock: _Clock) -> None:
        self.clock = clock
        self.saved: list[tuple] = []

    def __enter__(self) -> _Clock:
        fake_time = types.SimpleNamespace(time=self.clock.time)
        for module in _clock_modules():
            for name, value in (("_now", self.clock.iso), ("time", fake_time)):
                if hasattr(module, name):
                    self.saved.append((module, name, getattr(module, name)))
                    setattr(module, name, value)
        return self.clock

    def __exit__(self, *exc) -> None:
        for module, name, value in reversed(self.saved):
            setattr(module, name, value)


def _send(tracker, topic: str, payload) -> None:
    tracker.handle_message(BASE, f"{BASE}/{topic}", json.dumps(payload).encode())


def make_tracker(folder: Path, local_tz: tzinfo = timezone.utc):
    """A Tracker whose every file is inside `folder`, with nothing wired to the outside."""
    from metrics import Metrics
    from tracker import Tracker

    config = folder / "config"
    config.mkdir(parents=True, exist_ok=True)
    tracker = Tracker(
        str(folder / "history.json"),
        [BASE],
        str(config),
        local_tz,
        Metrics(str(folder / "metrics.json")),
        {},
        {},
    )
    tracker.load_scans(str(folder / "scans.json"))
    return tracker


def build(folder: Path, now: float) -> int:
    """Replay 30 days of invented messages ending at `now` and save the result in `folder`.

    Patches the tracker modules' clock while it runs: call it from the child process (or a test),
    never from the running app. Returns how many devices the home has.
    """
    folder = Path(folder)
    rng = random.Random(SEED)
    start = now - DAYS * 86400
    with _patched_clock(_Clock(start)) as clock:
        tracker = make_tracker(folder)
        _send(tracker, "bridge/state", {"state": "online"})
        _send(tracker, "bridge/info", bridge_info())
        _send(tracker, "bridge/devices", device_list(DAYS))
        listed = {row[0] for row in HOME if row[0] not in JOINS}
        for row in HOME:
            if row[0] in listed:
                _send(tracker, f"{_name_at(row[0], row[1], DAYS)}/availability", {"state": "online"})
        # One-off happenings, oldest first: (days ago, what, argument).
        todo = sorted(
            [(days, "join", n) for n, days in JOINS.items()]
            + [(RENAME[2], "list", None), (FIRMWARE[3], "list", None)]
            + [(OFFLINE[1], "offline", OFFLINE[0])]
            + [(days, "scan", None) for days in SCANS],
            key=lambda item: -item[0],
        )
        by_n = {row[0]: row for row in HOME}
        offline: set[int] = set()
        steps = DAYS * 24 * 60 // STEP_MINUTES
        for step in range(steps + 1):
            clock.now = start + step * STEP_MINUTES * 60
            days_ago = (now - clock.now) / 86400
            while todo and todo[0][0] >= days_ago:
                _days, what, n = todo.pop(0)
                if what == "join":
                    row = by_n[n]
                    _send(
                        tracker,
                        "bridge/event",
                        {"type": "device_joined", "data": {"friendly_name": ieee_of(n), "ieee_address": ieee_of(n)}},
                    )
                    _send(tracker, "bridge/devices", device_list(days_ago))
                    _send(tracker, f"{row[1]}/availability", {"state": "online"})
                    listed.add(n)
                elif what == "list":
                    _send(tracker, "bridge/devices", device_list(days_ago))
                elif what == "offline":
                    _send(tracker, f"{by_n[n][1]}/availability", {"state": "offline"})
                    offline.add(n)
                elif what == "scan":
                    _send(
                        tracker,
                        "bridge/response/networkmap",
                        {**network_map(days_ago), "transaction": f"z2mt-demo{step}"},
                    )
            for row in HOME:
                n = row[0]
                if n not in listed or n in offline:
                    continue
                every = BATTERY_MINUTES if row[6] is not None else ROUTER_MINUTES
                # Battery devices don't all report on the same minute: each has its own offset.
                if (step * STEP_MINUTES + (n % 2) * STEP_MINUTES) % every == 0:
                    _send(tracker, _name_at(n, row[1], days_ago), state_payload(row, days_ago, clock.now, rng))
            if step % (6 * 60 // STEP_MINUTES) == 0:
                tracker.evaluate_health()
        with tracker.lock:
            for row in HOME:
                record = tracker.data["devices"].get(ieee_of(row[0]))
                if record is not None:
                    record["area"] = row[2]
        # The replay checks every six hours, which reads as a stopped app in between.
        tracker.data["listening"] = {"alive": now, "gaps": []}
        tracker.save_goal({"kind": "all", "percent": 99.5})
        tracker.evaluate_health()
        tracker.save(force=True)
        tracker.metrics.save(force=True)
        tracker._save_scans()
    return DEVICE_COUNT


class DemoSource:
    """The loaded demo home: a Tracker and its Metrics, in a temporary folder."""

    def __init__(self, folder: Path, local_tz: tzinfo = timezone.utc) -> None:
        self.folder = Path(folder)
        self.tracker = make_tracker(self.folder, local_tz)
        self.metrics = self.tracker.metrics
        self.tracker.load()
        self.metrics.load()
        self.tracker.snapshot_seconds = 5
        self.base_topics = [BASE]
        self._rng = random.Random(SEED + 1)
        self._ticked = 0.0
        self._tick_lock = threading.Lock()
        # What a broker would replay when the app connects: the retained bridge topics and availability.
        _send(self.tracker, "bridge/state", {"state": "online"})
        _send(self.tracker, "bridge/info", bridge_info())
        _send(self.tracker, "bridge/devices", device_list())
        for row in HOME:
            _send(self.tracker, f"{row[1]}/availability", {"state": "offline" if row[0] == OFFLINE[0] else "online"})
        self.tick(time.time(), force=True)

    @property
    def device_count(self) -> int:
        return DEVICE_COUNT

    def tick(self, now: float, force: bool = False) -> None:
        """Let the invented devices report again, so the home doesn't go silent while it is watched."""
        with self._tick_lock:
            if not force and now - self._ticked < TICK_SECONDS:
                return
            first, self._ticked = self._ticked == 0.0, now
            minute = int(now // 60)
            for row in HOME:
                n = row[0]
                if n == OFFLINE[0]:
                    continue
                every = BATTERY_MINUTES if row[6] is not None else ROUTER_MINUTES
                if first or (minute + n) % every == 0:
                    _send(self.tracker, row[1], state_payload(row, 0.0, now, self._rng))
            self.tracker.evaluate_health()

    def areas(self) -> dict:
        return {"areas": [{"id": name.lower(), "name": name} for name in AREAS], "floors": []}

    def fixed(self, path: str) -> dict | None:
        """The answer to a route that would otherwise ask Home Assistant, the broker or Zigbee2MQTT."""
        if path == "/api/areas":
            return self.areas()
        if path == "/api/ha/leftovers":
            return {"ready": True, "leftovers": []}
        if path == "/api/ota":
            return {"queue": [], "current": None, "status": {}, "check": {}, "last_check": None, "history": []}
        return None

    def devices_json(self) -> bytes:
        """The /api/devices body, marked so the page knows it is showing the demo."""
        body = self.tracker.snapshot_json()
        return b'{"demo":' + str(DEVICE_COUNT).encode() + b"," + body[1:]

    def close(self) -> None:
        shutil.rmtree(self.folder, ignore_errors=True)


def start(local_tz: tzinfo = timezone.utc) -> DemoSource:
    """Build the demo home in a child process and load it. Raises when the build fails."""
    folder = Path(tempfile.mkdtemp(prefix="shepherd-demo-"))
    try:
        subprocess.run(  # noqa: S603 - our own file, no outside input
            [sys.executable, str(Path(__file__).resolve()), str(folder), repr(time.time())],
            check=True,
            timeout=BUILD_TIMEOUT,
            capture_output=True,
            cwd=str(Path(__file__).resolve().parent),
        )
        return DemoSource(folder, local_tz)
    except Exception:
        shutil.rmtree(folder, ignore_errors=True)
        raise


if __name__ == "__main__":
    logging.disable(logging.CRITICAL)
    build(Path(sys.argv[1]), float(sys.argv[2]))
