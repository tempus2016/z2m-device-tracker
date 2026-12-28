"""Each device's photo of where it is: storing, showing, carrying over and clearing up the files.

Part of Tracker (tracker.py): these methods use its lock and data. device_photo.py says what is accepted.
The files are in photos/ next to history.json, readable by the app only, named by a random id that
Shepherd made. Nothing here logs a caption, and the photos are in no report, export or backup file.
"""

from __future__ import annotations

import logging
import os
import secrets
import shutil
import time
from typing import Any

import device_photo
from device_photo import BadPhoto
from floorplan import _write_bytes
from tracker_base import _now

_LOGGER = logging.getLogger("z2m_tracker")

SWEEP_SECONDS = 600
UNKNOWN_DEVICE = "Unknown device"
NO_PHOTO = "This device has no photo"
NOT_SAVED = "The photo couldn't be saved: the disk is full or can't be written to. Nothing was changed."


class PhotosMixin:
    # Set per tracker at the first use: ids of photos given up on purpose, and when the folder was last checked.
    _photos_gone: frozenset[str] = frozenset()
    _photos_swept = 0.0

    @property
    def _photo_dir(self) -> str:
        return os.path.join(os.path.dirname(self.data_path) or ".", device_photo.FOLDER)

    def _photo_path(self, photo: Any) -> str | None:
        # Checked again here: this is the one place where an id becomes part of a path.
        photo = device_photo.clean(photo)
        return os.path.join(self._photo_dir, f"{photo['id']}.jpg") if photo else None

    def _photo_files(self) -> dict[str, int]:
        """File name -> size of everything in the photo folder."""
        out = {}
        try:
            with os.scandir(self._photo_dir) as entries:
                for entry in entries:
                    if entry.is_file(follow_symlinks=False):
                        out[entry.name] = entry.stat(follow_symlinks=False).st_size
        except OSError:
            pass
        return out

    def _photos_used(self, now: float) -> set[str]:
        """Photo ids of the devices, and of forgotten ones that can still be brought back. Lock held."""
        records = [*self.data["devices"].values()]
        records += [taken["record"] for expires, taken in self._forget_undo.values() if expires > now]
        return {r["photo"]["id"] for r in records if r.get("photo")}

    def _photo_room(self, size: int, before: dict | None) -> str | None:
        """What stands in the way of storing `size` more bytes, or None. `before` is the photo it replaces."""
        if sum(self._photo_files().values()) - (before or {}).get("bytes", 0) + size > device_photo.MAX_TOTAL:
            return (
                f"The photos together may take {device_photo.MAX_TOTAL // 1_000_000} MB, and that is full. "
                "Remove a photo first."
            )
        try:
            free = shutil.disk_usage(os.path.dirname(self.data_path) or ".").free
        except OSError:
            return None  # the write itself will tell
        if free < size + device_photo.KEEP_FREE:
            return "There is too little free space on the disk to store a photo"
        return None

    # -------------------------------------------------------------- what the page asks for
    def photo_file(self, ieee: Any) -> bytes | None:
        """The device's photo as a JPEG, or None."""
        with self.lock:
            record = self.data["devices"].get(ieee) if isinstance(ieee, str) else None
            path = self._photo_path((record or {}).get("photo"))
        if not path:
            return None
        try:
            with open(path, "rb") as handle:
                data = handle.read(device_photo.MAX_BYTES + 1)
        except OSError:
            return None
        return data if data[:3] == b"\xff\xd8\xff" and len(data) <= device_photo.MAX_BYTES else None

    def set_photo(self, ieee: Any, raw: Any, caption: Any) -> dict:
        """Store a photo (base64 text) for a device, in place of the one it has."""
        try:
            data, width, height = device_photo.read_upload(raw)
        except BadPhoto as err:
            return {"ok": False, "error": str(err)}
        with self.lock:
            record = self.data["devices"].get(ieee) if isinstance(ieee, str) else None
            if record is None:
                return {"ok": False, "error": UNKNOWN_DEVICE}
            before = record.get("photo")
            problem = self._photo_room(len(data), before)
            if problem:
                return {"ok": False, "full": True, "error": problem}
            photo = {
                "id": secrets.token_hex(16),
                "caption": device_photo.clean_caption(caption),
                "w": width,
                "h": height,
                "bytes": len(data),
                "at": _now(),
            }
            try:
                os.makedirs(self._photo_dir, mode=0o700, exist_ok=True)
                _write_bytes(self._photo_path(photo), data)
            except OSError as err:
                _LOGGER.error("Saving a device photo failed: %s", err.strerror)
                return {"ok": False, "full": True, "error": NOT_SAVED}
            record["photo"] = photo
            self._changed(structural=True)
        # Written now, and only then is the old file deleted: a crash can't leave the device without either.
        try:
            self.save(force=True)
        except OSError as err:
            _LOGGER.error("Saving the history with a new device photo failed: %s", err.strerror)
            with self.lock:
                if record.get("photo") is photo:
                    if before:
                        record["photo"] = before
                    else:
                        del record["photo"]
                    self._changed(structural=True)
                self._photo_drop(photo)
            return {"ok": False, "full": True, "error": NOT_SAVED}
        with self.lock:
            self._photo_drop(before)
        return {"ok": True}

    def set_photo_caption(self, ieee: Any, caption: Any) -> dict:
        with self.lock:
            record = self.data["devices"].get(ieee) if isinstance(ieee, str) else None
            if record is None or not record.get("photo"):
                return {"ok": False, "error": NO_PHOTO if record else UNKNOWN_DEVICE}
            record["photo"] = {**record["photo"], "caption": device_photo.clean_caption(caption)}
            self._changed(structural=True)
        return {"ok": True}

    def remove_photo(self, ieee: Any) -> dict:
        with self.lock:
            record = self.data["devices"].get(ieee) if isinstance(ieee, str) else None
            if record is None or not record.get("photo"):
                return {"ok": False, "error": NO_PHOTO if record else UNKNOWN_DEVICE}
            photo = record.pop("photo")
            self._changed(structural=True)
            if not self._photo_drop(photo):
                record["photo"] = photo
                return {"ok": False, "full": True, "error": "The photo couldn't be deleted. The app log says why."}
        return {"ok": True}

    # -------------------------------------------------------------- the files
    def _photo_drop(self, photo: dict | None) -> bool:
        """Delete a photo's file unless a device still has it. False when it couldn't be deleted. Lock held."""
        path = self._photo_path(photo)
        if not path or photo["id"] in self._photos_used(time.time()):
            return True
        self._photo_given_up(photo)
        try:
            os.remove(path)
        except FileNotFoundError:
            pass
        except OSError as err:
            _LOGGER.warning("Deleting a device photo failed: %s", err.strerror)
            return False
        return True

    def _photo_given_up(self, photo: dict | None) -> None:
        """This photo's file may go once no device has it (sweep_photos). Lock held."""
        if photo:
            self._photos_gone = self._photos_gone | {photo["id"]}

    def _carry_photo(self, old: dict, new: dict) -> bool:
        """The new device sits where the old one sat, so it gets the photo too, unless it has its own.
        Both point at the same file, which stays until neither does. Lock held."""
        if not old.get("photo") or new.get("photo"):
            return False
        new["photo"] = dict(old["photo"])
        return True

    def _backup_history(self) -> dict:
        """The history as a backup file holds it: without the photo entries, as the files aren't in it. Lock held."""
        devices = {i: {k: v for k, v in r.items() if k != "photo"} for i, r in self.data["devices"].items()}
        return {**self.data, "devices": devices}

    def _photos_through_restore(self, devices: dict[str, dict]) -> None:
        """A restore leaves the photos as they are now: a backup file has none. Lock held."""
        for ieee, record in devices.items():
            record.pop("photo", None)
            now = (self.data["devices"].get(ieee) or {}).get("photo")
            if now:
                record["photo"] = now

    def sweep_photos(self, now: float) -> int:
        """Delete files that belong to no device: of forgotten devices, and of an upload cut short.

        After a damaged history file, devices can be missing that a repair of it would bring back. While
        that file is there, only photos given up since the start are deleted. Returns how many went."""
        if 0 <= now - self._photos_swept < SWEEP_SECONDS:
            return 0
        self._photos_swept = now
        removed = 0
        with self.lock:
            files = self._photo_files()
            if not files:
                return 0
            used = self._photos_used(now)
            folder, name = os.path.split(self.data_path)
            damaged = any(f.startswith(f"{name}.corrupt-") for f in os.listdir(folder or "."))
            for file in files:
                ident = file.split(".", 1)[0]
                if ident in used and file == f"{ident}.jpg":
                    continue
                if damaged and ident not in self._photos_gone:
                    continue
                try:
                    os.remove(os.path.join(self._photo_dir, file))
                    removed += 1
                except OSError as err:
                    _LOGGER.warning("Deleting a leftover device photo failed: %s", err.strerror)
        if removed:
            _LOGGER.info("Deleted %d photo files that belonged to no device", removed)
        return removed
