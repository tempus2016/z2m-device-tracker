"""Devices on a floor plan: the user's own floor images with a dot where each device sits.

Stored in history.json under "floorplan":
  {"floors": [{"id": str, "name": str, "image": {"ext": "png", "rev": 3} or None,
               "positions": {ieee: [x, y]}}]}
x and y are fractions (0..1) of the image's width and height, so a position survives any resizing.
A device sits on one floor at most.

The images are files next to history.json, in floorplans/<floor id>.<ext>. The name is made here from
the floor's id and the type found in the file's first bytes: nothing a caller sends becomes part of
a path. Only PNG, JPEG and WebP are taken (an SVG can carry script, so never).

The first half of this file is pure functions; FloorplanMixin is the part of Tracker (tracker.py)
that uses its lock and data.
"""

from __future__ import annotations

import base64
import binascii
import logging
import math
import os
import re
import threading
import uuid
from datetime import datetime, timezone
from typing import Any

import bluetooth as bt_source
import sources
import zwave as zwave_source
from health import WIFI_WEAK_DBM
from router_placement import WEAK_LQI

_LOGGER = logging.getLogger("z2m_tracker")

MAX_FLOORS = 10
MAX_NAME = 40
# Placed devices over all floors together.
MAX_POSITIONS = 2000
MAX_IMAGE_BYTES = 5_000_000
# The image arrives as base64 inside JSON: a third larger, plus the rest of the request.
IMAGE_BODY_LIMIT = MAX_IMAGE_BYTES * 4 // 3 + 10_000
# Requests that may be larger than the usual limit, by path (read by main.py).
BODY_LIMITS = {"/api/floorplan/image": IMAGE_BODY_LIMIT}
# Images a backup file carries, all floors together, counted as the base64 text that goes into the
# file. A restore takes 50 MB at most, and the history needs its share: floors past this keep
# their name and positions, not their image.
BACKUP_IMAGE_BYTES = 20_000_000
# \Z, not $: "$" also matches before a line break at the end.
FLOOR_ID = re.compile(r"^[a-z0-9]{1,32}\Z")
IEEE = re.compile(r"^[0-9A-Za-z_:.-]{1,64}\Z")
CONTENT_TYPES = {"png": "image/png", "jpg": "image/jpeg", "webp": "image/webp"}
FOLDER = "floorplans"

# Signal steps, the ones the sidebar's signal bars use: below "weak" is weak, below "fair" is fair.
FAIR_LQI = 100
# (weak, fair) in dBm for the radios that report it, each on its own scale: ZWAVE_DBM and BT_DBM in core.js.
DBM_LIMITS = {
    "wifi": (WIFI_WEAK_DBM, -67),
    "zwave": (zwave_source.WEAK_DBM, -75),
    "bluetooth": (bt_source.WEAK_DBM, -75),
}
MAX_WEAK_SPOTS = 5
# The day slider under the plan: this many days before today, plus today so far.
TIMELINE_DAYS = 30
DAY = 86400
# A battery reading stands for the days after it until the next one, for this many days at most.
BATTERY_CARRY_DAYS = 7


# ------------------------------------------------------------------ pure functions
def image_type(data: bytes) -> str | None:
    """ "png", "jpg" or "webp" from the file's first bytes, or None for anything else."""
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if data[:3] == b"\xff\xd8\xff":
        return "jpg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return None


def check_image(raw: Any) -> tuple[bytes | None, str | None, str | None]:
    """An uploaded image (base64 text) as (bytes, type, None), or (None, None, what is wrong)."""
    if not isinstance(raw, str) or not raw:
        return None, None, "No image"
    if len(raw) > MAX_IMAGE_BYTES * 4 // 3 + 4:
        return None, None, "The image is too large (5 MB at most)"
    try:
        data = base64.b64decode(raw, validate=True)
    except (binascii.Error, ValueError):
        return None, None, "The image could not be read"
    if len(data) > MAX_IMAGE_BYTES:
        return None, None, "The image is too large (5 MB at most)"
    kind = image_type(data)
    if kind is None:
        return None, None, "Use a PNG, JPEG or WebP image"
    return data, kind, None


def clean_name(value: Any) -> str:
    return " ".join(str(value or "").split())[:MAX_NAME]


def clean_point(x: Any, y: Any) -> list[float] | None:
    """[x, y] as fractions of the image, or None unless both are real numbers from 0 to 1."""
    out = []
    for value in (x, y):
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return None
        if not math.isfinite(value) or not 0 <= value <= 1:
            return None
        out.append(round(float(value), 4))
    return out


def _clean_image(value: Any) -> dict | None:
    if not isinstance(value, dict) or value.get("ext") not in CONTENT_TYPES:
        return None
    rev = value.get("rev")
    return {"ext": value["ext"], "rev": rev if isinstance(rev, int) and not isinstance(rev, bool) and rev > 0 else 1}


def clean(value: Any) -> dict:
    """Saved floors with valid ids, names and positions. A device placed twice keeps its first spot."""
    floors: list[dict] = []
    seen: set[str] = set()
    placed: set[str] = set()
    for floor in (value.get("floors") if isinstance(value, dict) else None) or []:
        if not isinstance(floor, dict) or len(floors) >= MAX_FLOORS:
            continue
        fid, name = floor.get("id"), clean_name(floor.get("name"))
        if not isinstance(fid, str) or not FLOOR_ID.match(fid) or fid in seen or not name:
            continue
        positions: dict[str, list[float]] = {}
        raw = floor.get("positions") if isinstance(floor.get("positions"), dict) else {}
        for ieee, point in raw.items():
            if not isinstance(ieee, str) or not IEEE.match(ieee) or ieee in placed or len(placed) >= MAX_POSITIONS:
                continue
            xy = clean_point(*point) if isinstance(point, list) and len(point) == 2 else None
            if xy is not None:
                positions[ieee] = xy
                placed.add(ieee)
        seen.add(fid)
        floors.append({"id": fid, "name": name, "image": _clean_image(floor.get("image")), "positions": positions})
    return {"floors": floors}


def weak_spots(positions: dict, rows: dict[str, dict], limit: int = MAX_WEAK_SPOTS) -> list[dict]:
    """The areas with placed devices on one floor that have a low average signal or offline devices.

    rows: ieee -> {"area": HA area name or None, "protocol": a key of DBM_LIMITS or another, "signal":
    link quality (dBm for DBM_LIMITS) or None, "offline": bool}. Devices without an area are left out,
    and an offline device's last signal doesn't count towards the average. Each radio is averaged and
    judged by itself; "avg_dbm" is the average of the one in the most trouble. Worst first.
    """
    areas: dict[str, dict] = {}
    for ieee in positions:
        row = rows.get(ieee)
        if not row or not row.get("area"):
            continue
        entry = areas.setdefault(row["area"], {"area": row["area"], "devices": 0, "offline": 0, "lqi": [], "dbm": {}})
        entry["devices"] += 1
        if row.get("offline"):
            entry["offline"] += 1
            continue
        signal = row.get("signal")
        if isinstance(signal, (int, float)) and not isinstance(signal, bool) and math.isfinite(signal):
            protocol = row.get("protocol")
            (entry["dbm"].setdefault(protocol, []) if protocol in DBM_LIMITS else entry["lqi"]).append(signal)
    out = []
    for entry in areas.values():
        lqi = round(sum(entry["lqi"]) / len(entry["lqi"])) if entry["lqi"] else None
        # (steps below strong: 0 to 2, average).
        radios = []
        for protocol, values in entry["dbm"].items():
            avg = round(sum(values) / len(values))
            radios.append((sum(avg < limit for limit in DBM_LIMITS[protocol]), avg))
        steps, dbm = max(radios, key=lambda r: (r[0], -r[1])) if radios else (0, None)
        if lqi is not None:
            steps = max(steps, (lqi < WEAK_LQI) + (lqi < FAIR_LQI))
        level = ("ok", "fair", "weak")[steps]
        if level == "ok" and not entry["offline"]:
            continue
        out.append(
            {
                "area": entry["area"],
                "devices": entry["devices"],
                "offline": entry["offline"],
                "avg_lqi": lqi,
                "avg_dbm": dbm,
                "level": level,
            }
        )
    order = {"weak": 0, "fair": 1, "ok": 2}
    out.sort(
        key=lambda a: (
            order[a["level"]],
            -a["offline"],
            a["avg_lqi"] if a["avg_lqi"] is not None else 999,
            a["avg_dbm"] if a["avg_dbm"] is not None else 0,
            a["area"].lower(),
        )
    )
    return out[:limit]


# ------------------------------------------------------------------ the day slider
def timeline_days(now: float) -> list[int]:
    """Start of each day on the slider (UTC, like the metrics' daily rows): TIMELINE_DAYS days, then today."""
    today = int(now // DAY * DAY)
    return [today - (TIMELINE_DAYS - i) * DAY for i in range(TIMELINE_DAYS + 1)]


def _ts(value: Any) -> float | None:
    """An ISO time as a Unix time, or None."""
    if not isinstance(value, str) or not value:
        return None
    try:
        stamp = datetime.fromisoformat(value)
    except ValueError:
        return None
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=timezone.utc)
    return stamp.timestamp()


def daily_signal(rows: Any, days: list[int]) -> list[int | None]:
    """Each day's average from daily rows [[day, min, sum, count, max], ...]; None for a day without readings."""
    by_day = {}
    for row in rows if isinstance(rows, list) else []:
        if isinstance(row, list) and len(row) == 5 and all(_number(v) for v in row) and row[3] > 0:
            by_day[int(row[0])] = round(row[2] / row[3])
    return [by_day.get(day) for day in days]


def daily_battery(points: Any, days: list[int]) -> list[int | None]:
    """The battery level at the end of each day: the last reading on or before it, from [[day, %], ...].

    A reading counts for BATTERY_CARRY_DAYS days at most: a battery device that went quiet has no level."""
    known = sorted(
        (int(p[0]), p[1])
        for p in (points if isinstance(points, list) else [])
        if isinstance(p, list) and len(p) == 2 and _number(p[0]) and _number(p[1]) and 0 <= p[1] <= 100
    )
    out: list[int | None] = []
    at = 0
    last = None
    for day in days:
        while at < len(known) and known[at][0] <= day:
            last = known[at]
            at += 1
        out.append(round(last[1]) if last and day - last[0] < BATTERY_CARRY_DAYS * DAY else None)
    return out


def daily_health(outages: Any, days: list[int], now: float) -> list[int]:
    """For each day: 2 offline at its end (or now, for today), 1 offline for a while, 0 online all day.

    outages: [{"start": ISO, "end": ISO or None}, ...], as each device record keeps them."""
    spans = []
    for outage in outages if isinstance(outages, list) else []:
        start = _ts(outage.get("start")) if isinstance(outage, dict) else None
        if start is None:
            continue
        end = _ts(outage.get("end"))
        spans.append((start, end if end is not None else math.inf))
    out = []
    for day in days:
        close = min(day + DAY, now)
        if any(start < close <= end for start, end in spans):
            out.append(2)
        elif any(start < close and end > day for start, end in spans):
            out.append(1)
        else:
            out.append(0)
    return out


def joined_after(first_seen: dict[str, Any], start: float) -> dict[str, int]:
    """ieee -> when it first showed up, for devices that joined after the first day on the slider.

    Devices found when Shepherd itself started (within a day of the first one seen) were already
    there, not new: their first_seen is the install day."""
    seen = {ieee: _ts(v) for ieee, v in first_seen.items()}
    known = [v for v in seen.values() if v is not None]
    if not known:
        return {}
    installed = min(known) + DAY
    return {ieee: int(v) for ieee, v in seen.items() if v is not None and v > installed and v >= start}


def _number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


# ------------------------------------------------------------------ files
def _write_bytes(path: str, data: bytes) -> None:
    """Write a file whole or not at all, readable by the app only."""
    tmp = f"{path}.{os.getpid()}.{threading.get_ident()}.tmp"
    try:
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise


class FloorplanMixin:
    """Part of Tracker: the floors, their images and where each device sits."""

    @property
    def _floorplan_dir(self) -> str:
        return os.path.join(os.path.dirname(self.data_path) or ".", FOLDER)

    def _floors(self) -> list[dict]:
        """The stored floors, to change in place. Call with the lock held."""
        plan = self.data.get("floorplan")
        if not isinstance(plan, dict) or not isinstance(plan.get("floors"), list):
            plan = self.data["floorplan"] = clean(plan)
        return plan["floors"]

    def _floor(self, floor_id: Any) -> dict | None:
        return next((f for f in self._floors() if f["id"] == floor_id), None) if isinstance(floor_id, str) else None

    def _floor_image_path(self, floor: dict) -> str | None:
        image = floor.get("image")
        # Both parts were checked when stored: the id against FLOOR_ID, the type against CONTENT_TYPES.
        if not image or not FLOOR_ID.match(floor["id"]) or image.get("ext") not in CONTENT_TYPES:
            return None
        return os.path.join(self._floorplan_dir, f"{floor['id']}.{image['ext']}")

    def _remove_floor_files(self, floor_id: str, keep: str | None = None) -> None:
        for ext in CONTENT_TYPES:
            if ext != keep:
                try:
                    os.remove(os.path.join(self._floorplan_dir, f"{floor_id}.{ext}"))
                except OSError:
                    pass

    # -------------------------------------------------------------- floors
    def floorplan_save_floor(self, raw: Any) -> tuple[dict | None, str | None]:
        """Add a floor ({"name"}) or rename one ({"id", "name"}): (the floor, None) or (None, error)."""
        if not isinstance(raw, dict):
            return None, "Not a floor"
        name = clean_name(raw.get("name"))
        if not name:
            return None, "Give the floor a name"
        with self.lock:
            floors = self._floors()
            floor_id = raw.get("id")
            if floor_id is not None:
                floor = self._floor(floor_id)
                if floor is None:
                    return None, "Unknown floor"
            elif len(floors) >= MAX_FLOORS:
                return None, f"At most {MAX_FLOORS} floors"
            else:
                floor = None
            if any(f["name"].casefold() == name.casefold() and f is not floor for f in floors):
                return None, "A floor with that name already exists"
            if floor is None:
                floor = {"id": uuid.uuid4().hex[:12], "name": name, "image": None, "positions": {}}
                floors.append(floor)
            else:
                floor["name"] = name
            self._changed(structural=True)
            return {"id": floor["id"], "name": floor["name"]}, None

    def floorplan_remove_floor(self, floor_id: Any) -> bool:
        """Delete a floor with its image and the positions on it."""
        with self.lock:
            floor = self._floor(floor_id)
            if floor is None:
                return False
            self._floors().remove(floor)
            self._changed(structural=True)
            self._remove_floor_files(floor["id"])
        return True

    def floorplan_set_image(self, floor_id: Any, raw: Any) -> str | None:
        """Store a floor's image from base64 text. Returns what is wrong, or None when stored."""
        data, kind, error = check_image(raw)
        if error:
            return error
        with self.lock:
            floor = self._floor(floor_id)
            if floor is None:
                return "Unknown floor"
            os.makedirs(self._floorplan_dir, mode=0o700, exist_ok=True)
            _write_bytes(os.path.join(self._floorplan_dir, f"{floor['id']}.{kind}"), data)
            floor["image"] = {"ext": kind, "rev": ((floor.get("image") or {}).get("rev") or 0) + 1}
            self._changed(structural=True)
            # With the lock held: a second upload of another type must not find its new file removed.
            self._remove_floor_files(floor["id"], keep=kind)
        return None

    def floorplan_image(self, floor_id: Any) -> tuple[bytes, str] | None:
        """A floor's image and its content type, or None. The type comes from the bytes on disk."""
        with self.lock:
            floor = self._floor(floor_id)
            path = self._floor_image_path(floor) if floor else None
        if not path:
            return None
        try:
            with open(path, "rb") as handle:
                data = handle.read(MAX_IMAGE_BYTES + 1)
        except OSError:
            return None
        kind = image_type(data)
        if kind is None or len(data) > MAX_IMAGE_BYTES:
            return None
        return data, CONTENT_TYPES[kind]

    # -------------------------------------------------------------- positions
    def floorplan_place(self, floor_id: Any, ieee: Any, x: Any, y: Any) -> str | None:
        """Put a known device on a floor, or move it. Returns what is wrong, or None when placed."""
        point = clean_point(x, y)
        if point is None:
            return "The position must be inside the image"
        with self.lock:
            floor = self._floor(floor_id)
            if floor is None:
                return "Unknown floor"
            if not isinstance(ieee, str) or ieee not in self.data["devices"]:
                return "Unknown device"
            floors = self._floors()
            if not any(ieee in f["positions"] for f in floors):
                if sum(len(f["positions"]) for f in floors) >= MAX_POSITIONS:
                    return f"At most {MAX_POSITIONS} devices on the floor plans"
            for other in floors:
                other["positions"].pop(ieee, None)
            floor["positions"][ieee] = point
            self._changed(structural=True)
        return None

    def floorplan_unplace(self, ieee: Any) -> bool:
        with self.lock:
            return self._floorplan_drop(ieee) is not None

    def _floorplan_drop(self, ieee: Any) -> dict | None:
        """Take a device off the plan: {"floor", "at"} for where it was, or None. Lock held."""
        for floor in self._floors():
            if ieee in floor["positions"]:
                at = floor["positions"].pop(ieee)
                self._changed(structural=True)
                return {"floor": floor["id"], "at": at}
        return None

    def _floorplan_put_back(self, ieee: str, was: dict | None) -> None:
        """Undo of _floorplan_drop, when the floor is still there. Lock held."""
        floor = self._floor(was.get("floor")) if isinstance(was, dict) else None
        point = clean_point(*was["at"]) if floor and isinstance(was.get("at"), list) and len(was["at"]) == 2 else None
        if point is not None and not any(ieee in f["positions"] for f in self._floors()):
            floor["positions"][ieee] = point

    def _floorplan_move(self, old_ieee: str, new_ieee: str) -> None:
        """A replacement takes the old device's spot, unless it was placed already. Lock held."""
        floors = self._floors()
        if any(new_ieee in f["positions"] for f in floors):
            return
        for floor in floors:
            if old_ieee in floor["positions"]:
                floor["positions"][new_ieee] = floor["positions"].pop(old_ieee)
                return

    # -------------------------------------------------------------- what the page gets
    def floorplan_payload(self, now: float) -> dict:
        """The floors for the sidebar: positions of devices that still exist, and each floor's weak spots."""
        devices = self.data["devices"]
        floors = []
        for floor in clean(self.data.get("floorplan"))["floors"]:
            positions = {i: p for i, p in floor["positions"].items() if i in devices}
            rows = {}
            for ieee in positions:
                record = devices[ieee]
                protocol = sources.protocol_of(record.get("instance"))
                if record.get("status") != "active":
                    signal = None
                elif protocol in DBM_LIMITS:
                    signal = self.metrics.rssi_summary(ieee, now).get("avg_24h")
                    signal = record.get("rssi") if signal is None else signal
                else:
                    signal = self.metrics.summary(ieee, now).get("lqi_24h")
                    signal = record.get("lqi") if signal is None else signal
                rows[ieee] = {
                    "area": record.get("area"),
                    "protocol": protocol,
                    "signal": signal,
                    "offline": record.get("availability") == "offline",
                }
            floors.append(
                {
                    "id": floor["id"],
                    "name": floor["name"],
                    "image": floor["image"]["rev"] if floor["image"] else None,
                    "positions": positions,
                    "weak_spots": weak_spots(positions, rows),
                }
            )
        return {"floors": floors, "max_floors": MAX_FLOORS, "max_image_bytes": MAX_IMAGE_BYTES}

    def floorplan_timeline(self, floor_id: Any, now: float) -> dict | None:
        """Daily values for the devices on one floor, for the day slider, or None for an unknown floor.

        {"days": [day start, ...], "devices": {ieee: {"s": signal, "b": battery %, "h": health}},
        "joined": {ieee: unix time}}. Each list runs along "days"; None where nothing is known.
        Signal is the daily average link quality, or dBm for the radios in DBM_LIMITS. Health is
        online/offline only (see daily_health): the other checks keep no day-by-day history.
        A day before a device joined is None in every list."""
        days = timeline_days(now)
        with self.lock:
            floor = self._floor(floor_id)
            if floor is None:
                return None
            devices = self.data["devices"]
            placed = {i: devices[i] for i in floor["positions"] if i in devices}
            records = {
                i: (sources.protocol_of(r.get("instance")), list(r.get("outages") or [])) for i, r in placed.items()
            }
            joined = joined_after({i: r.get("first_seen") for i, r in devices.items()}, days[0])
        out: dict[str, dict] = {}
        for ieee, (protocol, outages) in records.items():
            series = self.metrics.daily_rows(ieee)
            row = {
                "s": daily_signal(series.get("rssi_d" if protocol in DBM_LIMITS else "lqid"), days),
                "b": daily_battery(series.get("bat"), days),
                "h": daily_health(outages, days, now),
            }
            since = joined.get(ieee)
            if since is not None:
                for values in row.values():
                    for i, day in enumerate(days):
                        if day + DAY <= since:
                            values[i] = None
            # Lists with nothing in them stay out: most devices have no battery.
            out[ieee] = {k: v for k, v in row.items() if any(x is not None for x in v)}
        return {"days": days, "devices": out, "joined": {i: v for i, v in joined.items() if i in placed}}

    # -------------------------------------------------------------- backup and restore
    def _floorplan_backup_images(self) -> dict[str, str]:
        """floor id -> base64 image for the backup file, until BACKUP_IMAGE_BYTES is used up."""
        out: dict[str, str] = {}
        left = BACKUP_IMAGE_BYTES
        for floor in clean(self.data.get("floorplan"))["floors"]:
            found = self.floorplan_image(floor["id"])
            text = base64.b64encode(found[0]).decode("ascii") if found else ""
            if text and len(text) <= left:
                left -= len(text)
                out[floor["id"]] = text
        return out

    def _floorplan_restore_images(self, images: Any) -> None:
        """After a restore: write the backup's images (checked like an upload) and drop every other file.

        A floor whose image isn't in the backup keeps its name and positions and asks for an image."""
        images = images if isinstance(images, dict) else {}
        with self.lock:
            floors = self._floors()
            devices = self.data["devices"]
            keep: set[str] = set()
            for floor in floors:
                floor["positions"] = {i: p for i, p in floor["positions"].items() if i in devices}
                data, kind, error = check_image(images.get(floor["id"]))
                if error:
                    floor["image"] = None
                    continue
                try:
                    os.makedirs(self._floorplan_dir, mode=0o700, exist_ok=True)
                    _write_bytes(os.path.join(self._floorplan_dir, f"{floor['id']}.{kind}"), data)
                except OSError as err:
                    _LOGGER.warning("Could not restore the image of floor %s: %s", floor["name"], err)
                    floor["image"] = None
                    continue
                floor["image"] = {"ext": kind, "rev": ((floor.get("image") or {}).get("rev") or 0) + 1}
                keep.add(f"{floor['id']}.{kind}")
            try:
                names = os.listdir(self._floorplan_dir)
            except OSError:
                names = []
            for name in names:
                if name not in keep:
                    try:
                        os.remove(os.path.join(self._floorplan_dir, name))
                    except OSError:
                        pass
