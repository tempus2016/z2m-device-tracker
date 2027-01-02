"""What a newer Zigbee2MQTT changes for the devices in this home.

Zigbee2MQTT's release notes on GitHub are long lists, one line per change, most of them about models nobody here
has. This reads the notes of every version newer than the running one and keeps the lines that name a model, an
adapter or a manufacturer code of this home, and the notes to everyone.

The notes are only fetched when somebody asks, and the request says nothing about the home.
"""

from __future__ import annotations

import json
import logging
import re
import threading
import time
import urllib.error
import urllib.request
from fnmatch import fnmatchcase
from typing import Any

from tracker_base import STATUS_ACTIVE, _display_name

_LOGGER = logging.getLogger("z2m_tracker")

URL = "https://api.github.com/repos/Koenkk/zigbee2mqtt/releases?per_page=40"
NOTES_URL = "https://github.com/Koenkk/zigbee2mqtt/releases/tag/"
TIMEOUT = 20
MAX_BYTES = 12_000_000
KEEP_SECONDS = 3600
RETRY_SECONDS = 60
DAY = 86400
MAX_LINES = 200
MAX_TEXT = 2000
NO_NEWS = "GitHub couldn't be reached. Try again in a minute"

VERSION_RE = re.compile(r"(\d+)\.(\d+)\.(\d+)")
# "- [#14337](https://github.com/...) Aqara SSM-U01: expose `x` (@someone)"
ITEM_RE = re.compile(r"^[-*]\s+(?:\[#(\d+)\]\((https://github\.com/[\w./-]+)\)\s*)?(.+?)\s*$")
AUTHOR_RE = re.compile(r"\s*\((?:@[\w-]+(?:\[bot\])?[,\s]*)+\)\s*$")
LINK_RE = re.compile(r"\[([^\]]*)\]\([^)]*\)")
SECTIONS = {
    "notes": "note",
    "features": "new",
    "improvements": "new",
    "fixes": "fix",
    "fixed device detections": "detect",
    "new supported devices": "support",
    "frontend": "frontend",
}
# How the notes name each adapter, by what bridge/info calls it.
ADAPTERS = (
    (("ember", "ezsp"), ("ember", "ezsp")),
    (("zstack", "z-stack", "znp"), ("z-stack", "zstack")),
    (("conbee", "raspbee", "deconz"), ("deconz", "conbee", "raspbee")),
    (("zboss",), ("zboss",)),
)
ALL_ADAPTER_WORDS = tuple(w for _, words in ADAPTERS for w in words)


def version_of(text: Any) -> tuple[int, int, int] | None:
    match = VERSION_RE.search(str(text or ""))
    return tuple(int(n) for n in match.groups()) if match else None


def parse_notes(body: Any) -> list[dict]:
    """One release's notes: [{"kind", "text", "url"}]. Kinds are SECTIONS' values; an unknown heading is "other"."""
    kind, out = "other", []
    for line in str(body or "").splitlines():
        if line.startswith("#"):
            kind = SECTIONS.get(line.strip("# ").lower(), "other")
            if "breaking" in line.lower():
                kind = "note"
            continue
        match = ITEM_RE.match(line.strip())
        if match:
            text = AUTHOR_RE.sub("", match.group(3))
            text = LINK_RE.sub(r"\1", text).replace("**", "")
            out.append({"kind": kind, "text": text[:MAX_TEXT], "url": match.group(2)})
    return out


def parse_releases(raw: Any) -> list[dict]:
    """GitHub's list as [{"version", "name", "date", "url", "items"}], newest first. Test versions are left out."""
    out = []
    for release in raw if isinstance(raw, list) else []:
        if not isinstance(release, dict) or release.get("prerelease") or release.get("draft"):
            continue
        tag = str(release.get("tag_name") or "")
        number = version_of(tag)
        if number is None or not re.fullmatch(r"v?[\d.]+", tag):
            continue
        date = str(release.get("published_at") or "")[:10]
        out.append({"number": number, "version": tag, "date": date, "items": parse_notes(release.get("body"))})
    return sorted(out, key=lambda r: r["number"], reverse=True)


def _named(word: str, text: str) -> bool:
    """Whether `text` names this model, and not a longer one that starts or ends the same."""
    return re.search(rf"(?<![\w-]){re.escape(word)}(?![\w]|-\w)", text, re.I) is not None


def _wildcards(text: str) -> list[str]:
    return [w for w in re.findall(r"[\w./*-]+", text) if "*" in w and len(w.replace("*", "")) >= 4]


def names_model(text: str, vendor: str, model: str) -> bool:
    """Whether a line is about this model. One without a number ("Micro") also needs its vendor there."""
    if len(model) < 3:
        return False
    found = _named(model, text) or any(fnmatchcase(model.lower(), w.lower()) for w in _wildcards(text))
    return found and (bool(re.search(r"\d", model)) or bool(vendor and _named(vendor, text)))


def adapter_words(coordinator_type: Any) -> tuple[str, ...]:
    text = str(coordinator_type or "").lower()
    return next((words for marks, words in ADAPTERS if any(m in text for m in marks)), ())


def preview(releases: list[dict], version: Any, devices: list[dict], coordinator_type: Any) -> dict:
    """What the versions newer than `version` say about these devices.

    devices: [{"ieee", "name", "vendor", "model", "codes"}], codes being what the device calls itself. Returns
    {"latest", "newer": [{"version", "date", "url"}], "notes", "models": [{"vendor", "model", "devices", "lines"}],
    "adapter", "other": how many lines are about something else, "older": the running one is older than the list}."""
    now = version_of(version)
    newer = [r for r in releases if now is not None and r["number"] > now]
    words = adapter_words(coordinator_type)
    models: dict[tuple[str, str], dict] = {}
    for device in devices:
        entry = models.setdefault(
            (device["vendor"], device["model"]),
            {"vendor": device["vendor"], "model": device["model"], "devices": [], "codes": set(), "lines": []},
        )
        entry["devices"].append({"ieee": device["ieee"], "name": device["name"]})
        entry["codes"] |= {c for c in device["codes"] if len(c) > 3}
    notes, adapter, other = [], [], 0
    for release in newer:
        for item in release["items"]:
            line = {**item, "version": release["version"]}
            lowered = item["text"].lower()
            mine = any(_named(w, lowered) for w in words)
            if item["kind"] == "note":
                # One about another adapter only is no news here; with an unknown adapter all are shown.
                if words and not mine and any(_named(w, lowered) for w in ALL_ADAPTER_WORDS):
                    other += 1
                else:
                    notes.append(line)
                continue
            about = False
            # "Detect `code` as ..." is news for a device with that code only. So is a newly supported device, whose
            # line can quote the model instead of the code.
            by_code = item["kind"] in ("detect", "support")
            quoted = set(re.findall(r"`([^`]+)`", item["text"]))
            for entry in models.values():
                if by_code:
                    known = entry["codes"] | ({entry["model"]} if item["kind"] == "support" else set())
                    hit = bool(known & quoted)
                else:
                    hit = names_model(item["text"], entry["vendor"], entry["model"])
                if hit:
                    entry["lines"].append(line)
                    about = True
            if not about and mine:
                adapter.append(line)
                about = True
            other += not about
    found = sorted((m for m in models.values() if m["lines"]), key=lambda m: (-len(m["devices"]), m["model"].lower()))
    for entry in found:
        del entry["codes"]
        entry["lines"] = entry["lines"][:MAX_LINES]
    return {
        "latest": releases[0]["version"] if releases else None,
        "newer": [{"version": r["version"], "date": r["date"], "url": NOTES_URL + r["version"]} for r in newer],
        "notes": notes[:MAX_LINES],
        "models": found,
        "adapter": adapter[:MAX_LINES],
        "other": other,
        "older": bool(releases and now and now < releases[-1]["number"]),
    }


class Releases:
    """Zigbee2MQTT's releases, fetched when asked for and kept for an hour."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.releases: list[dict] = []
        self.fetched_at = 0.0
        self.tried_at = 0.0

    def get(self) -> list[dict]:
        """The releases, [] when GitHub can't be reached and none are kept."""
        with self.lock:
            now = time.time()
            if now - self.fetched_at > KEEP_SECONDS and now - self.tried_at > RETRY_SECONDS:
                self.tried_at = now
                found = self._fetch()
                if found:
                    self.releases, self.fetched_at, self.tried_at = found, now, 0.0
            return self.releases

    def keep(self, versions: set[tuple[int, int, int]], daily: bool) -> list[dict]:
        """The releases for the card (z2m_update.py). Asks GitHub only when the notes of one of `versions` are
        missing, or once a day with `daily`; after a try, whatever came of it, not again for an hour."""
        now = time.time()
        missing = versions - {r["number"] for r in self.releases}
        if (missing or (daily and now - self.fetched_at >= DAY)) and now - max(
            self.fetched_at, self.tried_at
        ) > KEEP_SECONDS:
            return self.get()
        return self.releases

    def _fetch(self) -> list[dict]:
        headers = {"User-Agent": "z2m-tracker", "Accept": "application/vnd.github+json"}
        request = urllib.request.Request(URL, headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT) as response:  # noqa: S310 - fixed https URL
                body = response.read(MAX_BYTES + 1)
            if len(body) > MAX_BYTES:
                raise ValueError("too large")
            return parse_releases(json.loads(body.decode("utf-8")))
        except (OSError, ValueError, urllib.error.URLError) as err:
            _LOGGER.info("Couldn't fetch Zigbee2MQTT's release notes: %s", err)
            return []


# The app's one copy, for the page's button and the card.
NEWS = Releases()


class UpgradePreviewMixin:
    """The home's side of it. Part of Tracker (tracker.py)."""

    def _preview_devices(self, base_topic: str) -> list[dict]:
        return [
            {
                "ieee": ieee,
                "name": _display_name(record) or ieee,
                "vendor": str(record.get("vendor") or ""),
                "model": str(record.get("model") or record.get("model_id") or ""),
                "codes": [str(record[k]) for k in ("model_id", "manufacturer") if record.get(k)],
            }
            for ieee, record in self.data["devices"].items()
            if record.get("instance") == base_topic
            and record.get("status") == STATUS_ACTIVE
            and record.get("type") != "Coordinator"
        ]

    def _own_code(self, base_topic: str) -> list[str]:
        extras = self._extras.get(base_topic) or {}
        return [*extras.get("converters", []), *extras.get("extensions", [])]

    def last_z2m_update(self, base_topic: str) -> dict | None:
        """The newest step to a newer Zigbee2MQTT of this network: {"at", "from", "to"}."""
        for upgrade in reversed((self.data.get("upgrades") or {}).get(base_topic) or []):
            for change in upgrade["changes"]:
                old, new = version_of(change["from"]), version_of(change["to"])
                if change["what"] == "zigbee2mqtt" and old and new and new > old:
                    return {"at": upgrade["at"], "from": change["from"], "to": change["to"]}
        return None

    def upgrade_preview(self, base_topic: str, releases: list[dict], last: bool = False) -> dict:
        """What the versions newer than the running one change here, or with `last` what the last update changed."""
        with self.lock:
            if base_topic not in self.mqtt_topics:
                return {"ok": False, "refused": True, "error": "Unknown network"}
            info = ((self.data.get("bridges") or {}).get(base_topic) or {}).get("info") or {}
            if version_of(info.get("version")) is None:
                return {"ok": False, "refused": True, "error": "Zigbee2MQTT hasn't said which version it is yet"}
            step = self.last_z2m_update(base_topic) if last else None
            if last and step is None:
                return {"ok": False, "refused": True, "error": "No Zigbee2MQTT update has been seen yet"}
            if not releases:
                return {"ok": False, "error": NO_NEWS}
            devices = self._preview_devices(base_topic)
            own = self._own_code(base_topic)
            version = step["from"] if step else info["version"]
        if step:
            releases = [r for r in releases if r["number"] <= version_of(step["to"])]
        found = preview(releases, version, devices, info.get("coordinator_type"))
        if step and not found["newer"]:
            return {"ok": False, "error": "GitHub has no release notes for that version"}
        return {"ok": True, "version": version, "own_code": own, "updated": step, **found}
