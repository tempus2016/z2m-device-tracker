"""The card that appears while a newer Zigbee2MQTT is waiting, with what it changes for this home.

Home Assistant knows when an update can be installed: each Zigbee2MQTT app has an update entity. Only then are
the release notes read (z2m_releases.py), and only up to the version that can be installed. A Zigbee2MQTT
running somewhere else has no such entity, so for that one the notes are read once a day.

A network's entry goes as soon as Zigbee2MQTT says it runs the new version. "Hide until the next version" keeps
data["z2m_update_hidden"] = {"version": the version that was hidden}. Settings lists the update that waits, hidden
or not, and the last one that was installed, which comes from data["upgrades"] (upgrade_impact.py).

An update that changes one of the home's devices or its adapter is also notified, once for each version.
data["z2m_update_told"] = {"told": {base topic: version}, "shown": {alert key: {"version", "networks"}}}, the second
being the notifications that can still be open in Home Assistant.
"""

from __future__ import annotations

import json
from typing import Any

from z2m_releases import adapter_words, preview, version_of

# Every update entity of the Supervisor: which one is Zigbee2MQTT's is decided here, not in the template.
TEMPLATE = (
    "{% set ns = namespace(out=[]) %}{% for e in integration_entities('hassio') if e.startswith('update.') %}"
    "{% set s = states[e] %}{% if s %}{% set ns.out = ns.out + [{'state': s.state,"
    " 'title': s.attributes.title | default('', true),"
    " 'installed': s.attributes.installed_version | default('', true),"
    " 'latest': s.attributes.latest_version | default('', true),"
    " 'ids': (device_attr(e, 'identifiers') or []) | map('last') | list}] %}"
    "{% endif %}{% endfor %}{{ ns.out | tojson }}"
)
Version = tuple[int, int, int]
NAMES_IN_NOTICE = 5


def parse(answer: Any) -> list[dict] | None:
    """The Zigbee2MQTT apps of this Home Assistant: [{"slug", "installed", "latest"}], latest being None while
    there is nothing to install (also when the update was skipped there). None when it gave no usable answer, as
    while it starts: the Supervisor's own entities are always there otherwise."""
    try:
        rows = json.loads(answer) if isinstance(answer, str) else answer
    except ValueError:
        return None
    if not isinstance(rows, list) or not rows:
        return None
    out = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        ids = row.get("ids")
        slug = next((i for i in ids if isinstance(i, str)), "") if isinstance(ids, list) else ""
        if "zigbee2mqtt" not in f"{slug} {row.get('title')}".lower():
            continue
        latest = version_of(row.get("latest")) if row.get("state") == "on" else None
        out.append({"slug": slug, "installed": version_of(row.get("installed")), "latest": latest})
    return out


def app_update(apps: list[dict], version: Version, slug: str) -> tuple[bool, Version | None]:
    """Whether one of these apps runs this network, and the newer version it can install.

    The app linked to the network in Settings counts; without a link, one with the network's version installed."""
    mine = [a for a in apps if slug and a["slug"] == slug] or [a for a in apps if a["installed"] == version]
    newer = [a["latest"] for a in mine if a["latest"] and a["latest"] > version]
    return bool(mine), max(newer, default=None)


def notice(entry: dict, network: str = "") -> tuple[str, str]:
    """(title, message) of the notification for one entry of the card."""
    names = sorted({d["name"] for m in entry["models"] for d in m["devices"]}, key=str.lower)
    count = len({d["ieee"] for m in entry["models"] for d in m["devices"]})
    what = [f"{count} of your devices" if count > 1 else "one of your devices"] if count else []
    if entry["adapter"]:
        what.append("your adapter")
    title = f"Zigbee2MQTT {entry['latest']} changes {' and '.join(what)}"
    lines = [f"You run {entry['version']}{f' on {network}' if network else ''}."]
    if names:
        more = len(names) - NAMES_IN_NOTICE
        lines.append(f"Devices: {', '.join(names[:NAMES_IN_NOTICE])}{f' and {more} more' if more > 0 else ''}.")
    lines.append("Look at the changes in Shepherd before you update.")
    return title, " ".join(lines)


class UpdateCardMixin:
    """Which updates wait for this home. Part of Tracker (tracker.py)."""

    def _z2m_targets(self, apps: list[dict]) -> dict[str, tuple[Version, bool, Version | None]]:
        """{base topic: (running version, has an app here, the version it can install)}"""
        out = {}
        for topic in self.mqtt_topics:
            info = ((self.data.get("bridges") or {}).get(topic) or {}).get("info") or {}
            version = version_of(info.get("version"))
            if version is not None:
                slug = str((self.options.get("_panels") or {}).get(topic) or "").rsplit("/", 1)[-1]
                out[topic] = (version, *app_update(apps, version, slug))
        return out

    def z2m_notes_wanted(self, apps: list[dict]) -> tuple[set[Version], bool]:
        """The versions whose notes are needed, and whether a network has no app here and needs the daily look."""
        with self.lock:
            targets = self._z2m_targets(apps).values()
            return {new for _, _, new in targets if new}, any(not here for _, here, _ in targets)

    def set_z2m_updates(self, apps: list[dict], releases: list[dict]) -> None:
        """Work out the card's entries: one for the networks with the same version, update and kind of adapter."""
        with self.lock:
            groups: dict[tuple, list[str]] = {}
            for topic, (version, here, new) in self._z2m_targets(apps).items():
                target = new if here else releases[0]["number"] if releases else None
                # Without the notes of that version there is nothing to say yet.
                if target is None or target <= version or all(r["number"] != target for r in releases):
                    continue
                info = self.data["bridges"][topic]["info"]
                groups.setdefault((version, target, adapter_words(info.get("coordinator_type"))), []).append(topic)
            work = [
                (
                    target,
                    topics,
                    [d for t in topics for d in self._preview_devices(t)],
                    self.data["bridges"][topics[0]]["info"],
                    [name for t in topics for name in self._own_code(t)],
                )
                for (_, target, _), topics in groups.items()
            ]
        mark = json.dumps([w[:3] + w[4:] for w in work], default=str)
        if mark == self._z2m_updates_mark:
            return
        # Hundreds of lines against every model: not under the lock, and only when something changed.
        found = []
        for target, topics, devices, info, own in work:
            known = [r for r in releases if r["number"] <= target]
            entry = preview(known, info["version"], devices, info.get("coordinator_type"))
            found.append({"version": info["version"], "networks": topics, "own_code": own, **entry})
        with self.lock:
            self._z2m_updates, self._z2m_updates_mark = found, mark
            self._changed(structural=True)

    def z2m_updates(self, with_hidden: bool = False) -> list[dict]:
        """The entries to show now: not for a network that has been updated since, and not hidden."""
        if not self.options.get("z2m_update_card", True):
            return []
        hidden = version_of((self.data.get("z2m_update_hidden") or {}).get("version"))
        bridges = self.data.get("bridges") or {}

        def waiting(topic: str, old: str) -> bool:
            return ((bridges.get(topic) or {}).get("info") or {}).get("version") == old

        out = []
        for entry in self._z2m_updates:
            nets = [t for t in entry["networks"] if waiting(t, entry["version"])]
            if nets and (with_hidden or hidden is None or version_of(entry["latest"]) > hidden):
                out.append({**entry, "networks": nets})
        return out

    def z2m_update_notices(self) -> list[tuple[str, str, str]]:
        """What to notify now: [(key, title, message)]. Each network is told once about each version, and only
        when that version changes one of its devices or its adapter."""
        if not self.options.get("z2m_update_notify", True):
            return []
        out = []
        with self.lock:
            store = self.data.get("z2m_update_told") or {}
            told, shown = dict(store.get("told") or {}), dict(store.get("shown") or {})
            for entry in self.z2m_updates():
                nets, latest = entry["networks"], version_of(entry["latest"])
                if not (entry["models"] or entry["adapter"]):
                    continue
                if all((version_of(told.get(t)) or (0, 0, 0)) >= latest for t in nets):
                    continue
                key = f"z2m_update:{nets[0]}"
                out.append((key, *notice(entry, ", ".join(nets) if len(self.mqtt_topics) > 1 else "")))
                told.update(dict.fromkeys(nets, entry["latest"]))
                shown[key] = {"version": entry["latest"], "networks": nets}
            if out:
                self.data["z2m_update_told"] = {"told": told, "shown": shown}
                self.dirty = True
        return out

    def z2m_notices_over(self) -> list[str]:
        """The keys of notifications that can go: their networks run the version, or its card was hidden."""
        with self.lock:
            store = self.data.get("z2m_update_told") or {}
            shown = store.get("shown") or {}
            hidden = version_of((self.data.get("z2m_update_hidden") or {}).get("version")) or (0, 0, 0)
            bridges = self.data.get("bridges") or {}

            def done(topic: str, version: Version) -> bool:
                running = version_of(((bridges.get(topic) or {}).get("info") or {}).get("version"))
                return topic not in self.mqtt_topics or (running is not None and running >= version)

            over = [
                key
                for key, note in shown.items()
                if hidden >= (number := version_of(note["version"])) or all(done(t, number) for t in note["networks"])
            ]
            if over:
                left = {k: v for k, v in shown.items() if k not in over}
                self.data["z2m_update_told"] = {**store, "shown": left}
                self.dirty = True
        return over

    def z2m_update_settings(self) -> dict:
        """For Settings: {"waiting": [{"version", "latest", "networks", "hidden"}], "last": [{"network", "at", "from",
        "to"}]}."""
        with self.lock:
            shown = [(u["version"], u["latest"]) for u in self.z2m_updates()]
            return {
                "waiting": [
                    {
                        **{k: u[k] for k in ("version", "latest", "networks")},
                        "hidden": (u["version"], u["latest"]) not in shown,
                    }
                    for u in self.z2m_updates(with_hidden=True)
                ],
                "last": [{"network": t, **step} for t in self.mqtt_topics if (step := self.last_z2m_update(t))],
            }

    def hide_z2m_update(self, version: Any, restore: bool = False) -> bool:
        """Hide the card until a version newer than this one is out, or show it again."""
        number = version_of(version)
        if number is None:
            return False
        with self.lock:
            if restore:
                self.data.pop("z2m_update_hidden", None)
            else:
                self.data["z2m_update_hidden"] = {"version": ".".join(map(str, number))}
            self._changed(structural=True)
        return True
