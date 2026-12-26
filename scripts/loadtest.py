#!/usr/bin/env python3
"""Load test: how the app behaves with a big network. No MQTT broker and no Home Assistant.

It builds a Tracker in a temporary folder, feeds it N invented Zigbee2MQTT devices through
`Tracker.handle_message` (the call main.py makes for every MQTT message), replays some days of
their reports over a fake clock, then measures:

- the page data (`snapshot_json()`): size raw and gzipped, time to build and to compress;
- the health checks pass (`evaluate_health()`);
- saving and loading the files in the data folder;
- handling 1,000 incoming state messages;
- memory;
- the sidebar's own files (HTML, CSS, scripts, English texts, fonts), raw and gzipped.

With --http it also starts the real app (main.py, in plain Docker mode, on port 8099) on the data
it built, pointed at a broker address nobody listens on, and times the page's requests.

Standard library and the app's own modules only:

    uv run --no-project --python 3.15 --with paho-mqtt==2.2.0 --with PyYAML==6.0.5 \
        --with websocket-client==1.9.2 python scripts/loadtest.py --devices 300

Several sizes (`--devices 50 300 1000`) run one after the other, each in its own process so the
memory figure of one doesn't include the others. Every device is invented and every run with the
same arguments builds the same network.
"""

from __future__ import annotations

import argparse
import cProfile
import gc
import gzip
import io
import json
import logging
import os
import pstats
import random
import resource
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APP = ROOT / "z2m_tracker" / "app"
WWW = APP / "www"
sys.path.insert(0, str(APP))

import demo  # noqa: E402 - the app's modules import each other as top-level modules

BASE = demo.BASE
SEED = 20261222
ROOMS = ("Kitchen", "Lounge", "Hall", "Bedroom", "Office", "Garage", "Bathroom", "Attic", "Cellar", "Porch")
ROUTER_KINDS = ("plug", "bulb")
BATTERY_KINDS = ("motion", "door", "climate", "leak", "button")
# Three devices in ten are mains-powered routers, as in a house with smart plugs and bulbs.
ROUTER_SHARE = 0.3
STEP_MINUTES = 30
ROUTER_MINUTES = 30
BATTERY_MINUTES = 60
HTTP_PORT = 8099
HTTP_PASSWORD = "loadtest-only-0000"


def ieee_of(n: int) -> str:
    return f"0xf00dcafe{n:08x}"


def make_home(count: int, rng: random.Random) -> list[tuple]:
    """Rows shaped like demo.HOME: n, name, area, model key, parent n, link quality, battery then and now."""
    routers = max(1, round(count * ROUTER_SHARE))
    rows: list[tuple] = []
    for n in range(1, count + 1):
        room = ROOMS[n % len(ROOMS)]
        if n <= routers:
            key = ROUTER_KINDS[n % len(ROUTER_KINDS)]
            # The first few routers hang off the coordinator, the rest off an earlier router.
            parent = 0 if n <= 6 else rng.randint(1, n - 1)
            battery = (None, None)
        else:
            key = BATTERY_KINDS[n % len(BATTERY_KINDS)]
            parent = rng.randint(1, routers)
            now_level = rng.randint(8, 100)
            battery = (min(now_level + rng.randint(0, 6), 100), now_level)
        name = f"Sim {key.title()} {room} {n}"
        rows.append((n, name, room, key, parent, rng.randint(25, 220), *battery))
    return rows


def device_list(rows: list[tuple]) -> list[dict]:
    coordinator = demo.device_list(demo.DAYS + 2)[0]
    return [coordinator] + [demo.device_entry(row) for row in rows]


def network_map(rows: list[tuple]) -> dict:
    nodes = [{"ieeeAddr": demo.COORDINATOR, "friendlyName": "Coordinator", "type": "Coordinator", "networkAddress": 0}]
    links = []
    for n, name, _room, key, parent, lqi, _b0, _b1 in rows:
        dtype = demo.MODELS[key][2]
        nodes.append(
            {"ieeeAddr": ieee_of(n), "friendlyName": name, "type": dtype, "networkAddress": 4096 + n, "failed": []}
        )
        links.append(
            {
                "source": {"ieeeAddr": ieee_of(n), "networkAddress": 4096 + n},
                "target": {
                    "ieeeAddr": ieee_of(parent) if parent else demo.COORDINATOR,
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


def state_payload(row: tuple, days_ago: float, days: float, when: float, rng: random.Random) -> dict:
    payload = demo.state_payload((*row[:6], None, None), 0.0, when, rng)
    if row[6] is not None:
        payload["battery"] = round(row[7] + (row[6] - row[7]) * days_ago / max(days, 1))
    return payload


def send(tracker, topic: str, payload) -> None:
    """Deliver one MQTT message the way main.py's on_message does."""
    raw = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
    tracker.handle_message(BASE, f"{BASE}/{topic}", raw)


def like_the_app(tracker) -> None:
    """The two switches main.py sets on its tracker."""
    tracker.snapshot_seconds = 5
    tracker.figure_seconds = 60
    tracker.defer_health = True


def build_network(folder: Path, rows: list[tuple], days: float, now: float, clock, rng: random.Random):
    """Replay `days` of reports ending at `now`. Returns the tracker and how many messages it took."""
    tracker = demo.make_tracker(folder)
    like_the_app(tracker)
    start = now - days * 86400
    clock.now = start
    sent = 0
    send(tracker, "bridge/state", {"state": "online"})
    send(tracker, "bridge/info", demo.bridge_info())
    send(tracker, "bridge/devices", device_list(rows))
    for row in rows:
        send(tracker, f"{row[1]}/availability", {"state": "online"})
    sent += 3 + len(rows)
    # One device in twenty drops off the network once and comes back a few hours later.
    steps = int(days * 24 * 60 // STEP_MINUTES)
    outages: dict[int, list[tuple[int, str]]] = {}
    for row in rows:
        if row[0] % 20 == 0 and steps > 12:
            at = rng.randint(1, steps - 10)
            outages.setdefault(at, []).append((row[0], "offline"))
            outages.setdefault(at + rng.randint(2, 8), []).append((row[0], "online"))
    by_n = {row[0]: row for row in rows}
    offline: set[int] = set()
    scan_every = max(steps // 4, 1)
    for step in range(steps + 1):
        clock.now = start + step * STEP_MINUTES * 60
        days_ago = (now - clock.now) / 86400
        for n, state in outages.get(step, ()):
            send(tracker, f"{by_n[n][1]}/availability", {"state": state})
            sent += 1
            (offline.add if state == "offline" else offline.discard)(n)
        if step % scan_every == 0:
            send(tracker, "bridge/response/networkmap", {**network_map(rows), "transaction": f"z2mt-load{step}"})
            sent += 1
        for row in rows:
            n = row[0]
            if n in offline:
                continue
            every = BATTERY_MINUTES if row[6] is not None else ROUTER_MINUTES
            if (step * STEP_MINUTES + (n % 2) * STEP_MINUTES) % every == 0:
                send(tracker, row[1], state_payload(row, days_ago, days, clock.now, rng))
                sent += 1
        # The app runs its checks about once a minute; every six hours is enough to file the issues.
        if step % (6 * 60 // STEP_MINUTES) == 0:
            tracker.evaluate_health()
    clock.now = now
    with tracker.lock:
        for row in rows:
            record = tracker.data["devices"].get(ieee_of(row[0]))
            if record is not None:
                record["area"] = row[2]
    tracker.evaluate_health()
    return tracker, sent


def timed(call, runs: int) -> dict:
    """Median, fastest and slowest of `runs` calls, in milliseconds."""
    times = []
    for _ in range(runs):
        started = time.perf_counter()
        call()
        times.append((time.perf_counter() - started) * 1000)
    return {
        "median_ms": round(statistics.median(times), 2),
        "min_ms": round(min(times), 2),
        "max_ms": round(max(times), 2),
    }


def rss_now_mb() -> float | None:
    """Memory the process holds right now (Linux only)."""
    try:
        pages = int(Path("/proc/self/statm").read_text().split()[1])
    except (OSError, ValueError, IndexError):
        return None
    return round(pages * os.sysconf("SC_PAGE_SIZE") / 1e6, 1)


def rss_peak_mb() -> float:
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    # Kilobytes on Linux, bytes on macOS.
    return round(peak / (1e6 if sys.platform == "darwin" else 1e3), 1)


def top_functions(call, limit: int = 8) -> list[dict]:
    """The functions `call` spends most of its own time in, with the time below them too."""
    profile = cProfile.Profile()
    profile.enable()
    call()
    profile.disable()
    stats = pstats.Stats(profile, stream=io.StringIO())
    rows = []
    for (file, line, name), (_cc, calls, own, total, _callers) in stats.stats.items():  # type: ignore[attr-defined]
        path = Path(file)
        where = str(path.relative_to(ROOT)) if path.is_absolute() and ROOT in path.parents else path.name
        rows.append(
            {"where": f"{where}:{name}", "line": line, "calls": calls, "own_ms": own * 1000, "total_ms": total * 1000}
        )
    rows.sort(key=lambda row: -row["own_ms"])
    return [{**row, "own_ms": round(row["own_ms"], 2), "total_ms": round(row["total_ms"], 2)} for row in rows[:limit]]


def sidebar_assets() -> dict:
    """The files a browser downloads to show the sidebar, raw and gzipped as main.py sends them."""
    files = [WWW / "index.html", WWW / "app.css", *sorted((WWW / "js").glob("*.js")), WWW / "i18n" / "en.json"]
    rows = []
    for path in files:
        raw = path.read_bytes()
        rows.append(
            {"file": str(path.relative_to(WWW)), "raw": len(raw), "gzip": len(gzip.compress(raw, compresslevel=6))}
        )
    fonts = sorted((WWW / "fonts").glob("*.woff2"))
    return {
        "files": rows,
        "raw": sum(row["raw"] for row in rows),
        "gzip": sum(row["gzip"] for row in rows),
        # woff2 is compressed already and the app sends it as it is.
        "fonts": {"count": len(fonts), "raw": sum(font.stat().st_size for font in fonts)},
    }


def measure(devices: int, days: float, runs: int, profile: bool, http: bool) -> dict:
    """One network size, start to finish."""
    rng = random.Random(SEED + devices)
    rows = make_home(devices, rng)
    folder = Path(tempfile.mkdtemp(prefix="shepherd-loadtest-"))
    now = time.time()
    result: dict = {"devices": devices, "routers": sum(1 for row in rows if row[6] is None), "days": days}
    try:
        clock = demo._Clock(now)
        with demo._patched_clock(clock):
            started = time.perf_counter()
            tracker, sent = build_network(folder, rows, days, now, clock, rng)
            took = time.perf_counter() - started
            result["build"] = {
                "messages": sent,
                "seconds": round(took, 2),
                "per_message_us": round(took / sent * 1e6, 1),
            }
            result["events"] = len(tracker.data["events"])
            result["issues"] = len(tracker.issues)

            def fresh() -> bytes:
                # What the app does when a request finds no stored page data: build all of it again.
                tracker._snapshot = None
                return tracker.snapshot_json()

            def after_change(counter=[0]) -> bytes:  # noqa: B006 - a counter kept between calls
                # One device reports. The stored page data is dropped by a change that reaches the page.
                counter[0] += 1
                row = rows[counter[0] % len(rows)]
                payload = state_payload(row, 0.0, days, clock.now, rng)
                payload["linkquality"] = 30 + counter[0] % 200
                send(tracker, row[1], payload)
                tracker._snapshot = None
                return tracker.snapshot_json()

            def delta_after_change(sizes=[], counter=[0]) -> bytes:  # noqa: B006 - kept between calls
                # What an open page does: one device reports six seconds after the page's last
                # look, and the page asks for what changed since the build it has (GET /api/delta).
                clock.now += 6
                counter[0] += 1
                row = rows[(counter[0] * 7) % len(rows)]
                payload = state_payload(row, 0.0, days, clock.now, rng)
                payload["linkquality"] = 30 + counter[0] % 200
                send(tracker, row[1], payload)
                tracker._snapshot = None
                answer = tracker.delta_json(delta_after_change.token)
                delta_after_change.token = json.loads(answer).get("token", delta_after_change.token)
                sizes.append((len(answer), len(gzip.compress(answer, compresslevel=5))))
                delta_after_change.sizes = sizes
                return answer

            # Page data.
            started = time.perf_counter()
            body = fresh()
            first_ms = (time.perf_counter() - started) * 1000
            parsed = json.loads(body)
            by_key = {
                key: len(json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode())
                for key, value in parsed.items()
            }
            started = time.perf_counter()
            packed = gzip.compress(body, compresslevel=5)
            gzip_ms = (time.perf_counter() - started) * 1000
            result["snapshot"] = {
                "raw_bytes": len(body),
                "gzip_bytes": len(packed),
                "per_device_raw_bytes": round(by_key.get("devices", 0) / max(len(parsed.get("devices") or []), 1)),
                "biggest_keys": dict(sorted(by_key.items(), key=lambda item: -item[1])[:6]),
                "first_build_ms": round(first_ms, 2),
                "build": timed(fresh, runs),
                "build_after_one_change": timed(after_change, runs),
                "gzip_ms": round(gzip_ms, 2),
                "cached_read": timed(tracker.snapshot_json, runs),
                "json_parse": timed(lambda: json.loads(body), runs),
            }

            # The same change as the page sees it: clock moving, only the difference sent.
            delta_after_change.token = tracker.snapshot_with_token()[1]
            moving = clock.now
            result["delta"] = {"build": timed(delta_after_change, max(runs, 12))}
            sizes = delta_after_change.sizes
            result["delta"]["raw_bytes"] = round(statistics.median(size[0] for size in sizes))
            result["delta"]["gzip_bytes"] = round(statistics.median(size[1] for size in sizes))
            clock.now = moving

            # Health checks.
            result["health"] = timed(tracker.evaluate_health, runs)

            # 1,000 incoming state messages, encoded beforehand so only the handling is timed.
            batch = []
            for index in range(1000):
                row = rows[index % len(rows)]
                batch.append((row[1], json.dumps(state_payload(row, 0.0, days, clock.now, rng)).encode()))
            started = time.perf_counter()
            for name, raw in batch:
                send(tracker, name, raw)
            took = time.perf_counter() - started
            result["messages_1000"] = {"total_ms": round(took * 1000, 2), "per_message_us": round(took * 1000, 1)}
            # Zigbee2MQTT sends the whole device list again whenever any device in it changes.
            started = time.perf_counter()
            send(tracker, "bridge/devices", device_list(rows))
            result["device_list_ms"] = round((time.perf_counter() - started) * 1000, 2)

            # Save to disk.
            def save_all() -> None:
                tracker.save(force=True)
                tracker.metrics.save(force=True)
                tracker._save_scans()

            result["save"] = {
                "history": timed(lambda: tracker.save(force=True), runs),
                "metrics": timed(lambda: tracker.metrics.save(force=True), runs),
                "scans": timed(tracker._save_scans, runs),
                "all": timed(save_all, runs),
            }
            result["files"] = {path.name: path.stat().st_size for path in sorted(folder.iterdir()) if path.is_file()}

            # Load from disk, as at start-up.
            def load_all() -> None:
                again = demo.make_tracker(folder)
                again.load()
                again.metrics.load()

            result["load"] = timed(load_all, max(runs // 2, 1))

            if profile:
                result["profile"] = {
                    "snapshot": top_functions(fresh),
                    "health": top_functions(tracker.evaluate_health),
                    "save": top_functions(save_all),
                    "messages_1000": top_functions(lambda: [send(tracker, name, raw) for name, raw in batch]),
                }
        gc.collect()
        result["memory"] = {"rss_now_mb": rss_now_mb(), "rss_peak_mb": rss_peak_mb()}
        result["assets"] = sidebar_assets()
        if http:
            del tracker
            gc.collect()
            result["http"] = measure_http(folder, runs)
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    return result


# ------------------------------------------------------------------ the real app over HTTP


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def _fetch(opener, path: str, cookie: str = "", data: bytes | None = None) -> tuple[int, bytes, dict, float]:
    headers = {"Accept-Encoding": "gzip"}
    if cookie:
        headers["Cookie"] = cookie
    request = urllib.request.Request(f"http://127.0.0.1:{HTTP_PORT}{path}", data=data, headers=headers)  # noqa: S310
    started = time.perf_counter()
    try:
        with opener.open(request, timeout=120) as response:
            body = response.read()
            status, got = response.status, dict(response.headers)
    except urllib.error.HTTPError as err:
        body, status, got = err.read(), err.code, dict(err.headers)
    return status, body, got, (time.perf_counter() - started) * 1000


def measure_http(folder: Path, runs: int) -> dict:
    """Start main.py on the data in `folder` and time the requests the page makes when it opens.

    The app runs as it does in plain Docker: no Supervisor, no Home Assistant, a password for the
    web UI. The broker address is this machine on a port nobody listens on, so it reads no messages;
    fetching the community ratings is switched off, so it makes no outside request.
    """
    import socket

    with socket.socket() as probe:
        if probe.connect_ex(("127.0.0.1", HTTP_PORT)) == 0:
            return {"skipped": f"port {HTTP_PORT} is in use"}
    config = folder / "config"
    (folder / "options.json").write_text(json.dumps({"community_ratings_fetch": False}), encoding="utf-8")
    env = {
        key: value
        for key, value in os.environ.items()
        if key not in ("SUPERVISOR_TOKEN", "HA_URL", "HA_TOKEN", "MQTT_USER", "MQTT_PASS", "TRUSTED_PROXIES")
    }
    env.update(
        DATA_DIR=str(folder),
        HA_CONFIG_DIR=str(config),
        UI_PASSWORD=HTTP_PASSWORD,
        MQTT_HOST="127.0.0.1",
        MQTT_PORT="9",
        TZ="UTC",
    )
    started = time.perf_counter()
    app = subprocess.Popen(  # noqa: S603 - our own file, no outside input
        [sys.executable, str(APP / "main.py")],
        cwd=str(APP),
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    opener = urllib.request.build_opener(_NoRedirect)
    try:
        deadline = time.time() + 90
        while True:
            if app.poll() is not None:
                return {"skipped": f"main.py stopped with code {app.returncode}"}
            try:
                status, *_ = _fetch(opener, "/login")
                if status == 200:
                    break
            except OSError:
                pass
            if time.time() > deadline:
                return {"skipped": "main.py did not answer within 90 seconds"}
            time.sleep(0.2)
        ready_s = time.perf_counter() - started
        status, _body, headers, _ms = _fetch(opener, "/login", data=f"password={HTTP_PASSWORD}".encode())
        cookie = (headers.get("Set-Cookie") or "").split(";", 1)[0]
        if status != 303 or not cookie:
            return {"skipped": f"sign-in answered {status}"}
        out: dict = {"start_to_first_answer_s": round(ready_s, 2), "requests": {}}
        status, body, headers, first_ms = _fetch(opener, "/api/devices", cookie)
        if status != 200:
            return {"skipped": f"/api/devices answered {status}"}
        out["devices_first_ms"] = round(first_ms, 2)
        out["devices_wire_bytes"] = len(body)
        out["devices_encoding"] = headers.get("Content-Encoding") or "none"
        paths = ["/api/devices", "/", "/app.css", "/js/core.js", "/i18n/en.json", "/api/settings", "/api/version"]
        for path in paths:
            times, size, code = [], 0, 0
            for _ in range(runs):
                code, body, _headers, ms = _fetch(opener, path, cookie)
                times.append(ms)
                size = len(body)
            out["requests"][path] = {
                "status": code,
                "wire_bytes": size,
                "median_ms": round(statistics.median(times), 2),
            }
        # The page data is stored for 5 seconds: after that the next request builds it again.
        time.sleep(5.2)
        _status, _body, _headers, ms = _fetch(opener, "/api/devices", cookie)
        out["devices_after_5s_ms"] = round(ms, 2)
        return out
    finally:
        app.terminate()
        try:
            app.wait(timeout=20)
        except subprocess.TimeoutExpired:
            app.kill()


# ------------------------------------------------------------------ output


def kb(size: float) -> str:
    return f"{size / 1000:,.1f} kB"


def ms(value: float) -> str:
    return f"{value:,.1f} ms"


def table_rows(result: dict) -> list[tuple[str, str]]:
    snapshot, save, files = result["snapshot"], result["save"], result["files"]
    rows = [
        ("Devices (routers)", f"{result['devices']} ({result['routers']})"),
        ("History replayed", f"{result['days']:g} days, {result['build']['messages']:,} messages"),
        ("Replay speed", f"{result['build']['per_message_us']:,.0f} us per message"),
        ("Events / open issues", f"{result['events']:,} / {result['issues']:,}"),
        ("Page data, raw", kb(snapshot["raw_bytes"])),
        ("Page data, gzipped", kb(snapshot["gzip_bytes"])),
        ("Page data per device, raw", kb(snapshot["per_device_raw_bytes"])),
        ("Build page data, first", ms(snapshot["first_build_ms"])),
        ("Build page data, median", ms(snapshot["build"]["median_ms"])),
        ("Build after one device changes", ms(snapshot["build_after_one_change"]["median_ms"])),
        ("Same, clock moving 6 s a time", ms(result["delta"]["build"]["median_ms"])),
        (
            "Sent to the page for that change",
            f"{kb(result['delta']['raw_bytes'])}, {kb(result['delta']['gzip_bytes'])} gzipped",
        ),
        ("Gzip page data", ms(snapshot["gzip_ms"])),
        ("Read stored page data", ms(snapshot["cached_read"]["median_ms"])),
        ("Parse page data (Python json)", ms(snapshot["json_parse"]["median_ms"])),
        ("Health checks pass", ms(result["health"]["median_ms"])),
        ("1,000 state messages", ms(result["messages_1000"]["total_ms"])),
        ("Device list message (bridge/devices)", ms(result["device_list_ms"])),
        ("Save history.json", f"{ms(save['history']['median_ms'])}, {kb(files.get('history.json', 0))}"),
        ("Save metrics.json", f"{ms(save['metrics']['median_ms'])}, {kb(files.get('metrics.json', 0))}"),
        ("Save scans.json", f"{ms(save['scans']['median_ms'])}, {kb(files.get('scans.json', 0))}"),
        ("Save all three", ms(save["all"]["median_ms"])),
        ("Load history + metrics", ms(result["load"]["median_ms"])),
        ("Memory now / peak", f"{result['memory']['rss_now_mb']} MB / {result['memory']['rss_peak_mb']} MB"),
    ]
    http = result.get("http")
    if http and "skipped" in http:
        rows.append(("App over HTTP", f"skipped: {http['skipped']}"))
    elif http:
        rows += [
            ("App start to first answer", f"{http['start_to_first_answer_s']} s"),
            ("GET /api/devices, first", f"{ms(http['devices_first_ms'])}, {kb(http['devices_wire_bytes'])} sent"),
            ("GET /api/devices, stored", ms(http["requests"]["/api/devices"]["median_ms"])),
            ("GET /api/devices, after 5 s", ms(http["devices_after_5s_ms"])),
            ("GET / (index.html)", ms(http["requests"]["/"]["median_ms"])),
        ]
    return rows


def print_table(results: list[dict]) -> None:
    columns = [table_rows(result) for result in results]
    labels: list[str] = []
    for column in columns:
        labels += [label for label, _value in column if label not in labels]
    values = [dict(column) for column in columns]
    width = max(len(label) for label in labels)
    widths = [max(len(column.get(label, "")) for label in labels) for column in values]
    for label in labels:
        cells = "  ".join(column.get(label, "").rjust(size) for column, size in zip(values, widths, strict=True))
        print(f"{label.ljust(width)}  {cells}")
    assets = results[0]["assets"]
    print()
    print(
        f"Sidebar files: {len(assets['files'])} files, {kb(assets['raw'])} raw, {kb(assets['gzip'])} gzipped;"
        f" {assets['fonts']['count']} fonts, {kb(assets['fonts']['raw'])} (sent as they are)"
    )
    for row in sorted(assets["files"], key=lambda item: -item["raw"]):
        print(f"  {row['file'].ljust(18)} {kb(row['raw']).rjust(10)} raw  {kb(row['gzip']).rjust(9)} gzipped")
    for result in results:
        if "profile" not in result:
            continue
        for part, rows in result["profile"].items():
            print()
            print(f"Slowest functions, {part}, {result['devices']} devices (own time, time with calls, calls):")
            for row in rows:
                print(f"  {row['own_ms']:9.2f} ms  {row['total_ms']:9.2f} ms  {row['calls']:8d}  {row['where']}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Measure the app with a big invented Zigbee2MQTT network.")
    parser.add_argument("--devices", type=int, nargs="+", default=[300], help="network sizes to test (default 300)")
    parser.add_argument("--days", type=float, default=14, help="days of reports to replay first (default 14)")
    parser.add_argument("--runs", type=int, default=7, help="times each step is run; the median is shown (default 7)")
    parser.add_argument("--profile", action="store_true", help="also list the slowest functions of each step")
    parser.add_argument("--http", action="store_true", help=f"also start the app on port {HTTP_PORT} and time requests")
    parser.add_argument("--json", action="store_true", help="print the results as JSON instead of a table")
    args = parser.parse_args(argv)
    if any(count < 1 for count in args.devices) or args.days <= 0 or args.runs < 1:
        parser.error("--devices, --days and --runs must be above zero")
    # Thousands of invented devices make the tracker warn about its limits: not what is measured.
    logging.disable(logging.CRITICAL)
    if len(args.devices) == 1:
        results = [measure(args.devices[0], args.days, args.runs, args.profile, args.http)]
    else:
        # One process per size: the peak memory of a small network must not be that of a big one.
        results = []
        for count in args.devices:
            command = [sys.executable, __file__, "--json", "--devices", str(count)]
            command += ["--days", str(args.days), "--runs", str(args.runs)]
            command += (["--profile"] if args.profile else []) + (["--http"] if args.http else [])
            done = subprocess.run(command, check=True, capture_output=True, text=True)  # noqa: S603 - this file
            results += json.loads(done.stdout)
    if args.json:
        print(json.dumps(results, indent=2))
    else:
        print_table(results)
    return 0


if __name__ == "__main__":
    sys.exit(main())
