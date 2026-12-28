"""Moving devices between ZHA and Zigbee2MQTT: the running plan, and which network a device's record is on.

Part of Tracker (tracker.py): these methods use its lock, data and metrics. See migration.py for the rules.

Shepherd only follows. The user pairs each device again and removes it from the old network; a device's
record goes to the new network once the user confirms it (migration_take). The silence alerts of a device
that is being moved are kept quiet by a time on its record ("migrating"), apart from the mutes the user
set. That time passes by itself, and critical and safety devices never get one.
"""

from __future__ import annotations

import time
from datetime import datetime, timezone
from typing import Any

import migration as mg
import sources
from alert_tuning import is_safety
from tracker_base import STATUS_ACTIVE, _display_name, _iso_ts, _max_time, _now

MOVE = "migration"
USE_KEYS = ("kind", "name", "id")


class MigrationMixin:
    def _load_migration(self) -> None:
        """After a start or a restore: carry on with the stored plan, and quiet only its devices."""
        move = mg.clean(self.data.pop(MOVE, None))
        if move:
            self.data[MOVE] = move
        self._migration_list = self._migration_taking = None
        for record in self.data["devices"].values():
            record.pop("migrating", None)
        for ieee, row in (move["devices"] if move else {}).items():
            self._quiet_mover(ieee, row)

    def _quiet_mover(self, ieee: str, row: dict) -> None:
        """Put the row's quiet time on the device, or take it off."""
        record = self.data["devices"].get(ieee)
        if record is None:
            return
        until = row["quiet_until"]
        if until and until > time.time() and not self._never_quiet(record):
            record["migrating"] = datetime.fromtimestamp(until, tz=timezone.utc).isoformat(timespec="seconds")
        else:
            row["quiet_until"] = None
            record.pop("migrating", None)

    @staticmethod
    def _never_quiet(record: dict) -> bool:
        return bool(record.get("critical")) or is_safety(record)

    def is_moving(self, ieee: str) -> bool:
        """Being moved right now, so joining and leaving a network is expected."""
        record = self.data["devices"].get(ieee) or {}
        return not record.get("critical") and _iso_ts(record.get("migrating")) > time.time()

    # ------------------------------------------------------------------ two networks, one record

    def _on_other_side(self, base_topic: str, ieee: str) -> bool:
        """True when this network lists or reports a device whose record stays on the other network: it
        waits for the user in a move, or it was carried over and isn't removed here yet. Caller holds the lock."""
        record = self.data["devices"].get(ieee)
        if record is None or record.get("instance") == base_topic or ieee == self._migration_taking:
            return False
        move = self.data.get(MOVE)
        if move and move["to"] == base_topic and ieee in move["devices"]:
            return True
        if record.get("twin_on") != base_topic or record["status"] != STATUS_ACTIVE or self.is_frozen(record):
            return False
        # A network that is gone for good can't keep the device to itself.
        bridge = (self.data.get("bridges") or {}).get(record["instance"]) or {}
        gone = _iso_ts(bridge.get("since")) if bridge.get("state") == "offline" else 0
        return not gone or time.time() - gone < mg.NET_GONE

    def _note_both_sides(self, base_topic: str, devices: list[dict], present: set[str]) -> set[str]:
        """A device list arrived: move the plan on. Returns the devices this list must not take over.
        Caller holds the lock."""
        move = self.data.get(MOVE)
        records = self.data["devices"]
        if move and base_topic == move["to"]:
            self._migration_list = devices
            self._migration_seen(move, present)
        elsewhere = {ieee for ieee in present if self._on_other_side(base_topic, ieee)}
        for ieee, record in records.items():
            if record.get("twin_on") != base_topic or ieee in elsewhere:
                continue
            del record["twin_on"]
            row = move["devices"].get(ieee) if move else None
            if row and row["state"] == mg.CARRIED and record.get("instance") == move["to"]:
                self._migration_done(ieee, row)
            self._changed(structural=True)
        return elsewhere

    def _migration_seen(self, move: dict, present: set[str]) -> None:
        for ieee, row in list(move["devices"].items()):
            record = self.data["devices"].get(ieee)
            before = row["state"]
            if record is None:
                del move["devices"][ieee]  # forgotten by the user meanwhile
            elif record.get("instance") == move["to"]:
                if before in (mg.WAITING, mg.SEEN):
                    row["state"] = mg.CARRIED
            elif ieee == self._migration_taking:
                continue
            elif ieee in present:
                row["state"] = mg.SEEN
                if before != mg.SEEN:
                    row["seen_at"] = int(time.time())
            elif before != mg.SKIPPED:
                row["state"] = mg.WAITING
            if ieee not in move["devices"] or row["state"] != before:
                self._changed(structural=True)

    # ------------------------------------------------------------------ the plan

    def _migration_nets(self) -> list[str]:
        return [bt for bt in self.base_topics if sources.stack_of(bt) in ("z2m", "zha")]

    def _migration_movable(self, net: str) -> dict[str, dict]:
        """The devices of a network that can be in a plan. Caller holds the lock."""
        return {
            ieee: r
            for ieee, r in self.data["devices"].items()
            if r.get("instance") == net
            and r["status"] == STATUS_ACTIVE
            and r.get("type") != "Coordinator"
            and not self.is_frozen(r)
        }

    def _migration_rows(self, net: str) -> dict[str, dict]:
        """What a plan needs to know of each device of a network, in the order to move them. Caller holds the lock."""
        found = self._migration_movable(net)
        far = mg.hops({ieee: r for ieee, r in self.data["devices"].items() if r.get("instance") == net})
        rows = {
            ieee: {"name": _display_name(r), "area": r.get("area"), "kind": mg.kind_of(r), "hops": far.get(ieee)}
            for ieee, r in found.items()
        }
        return {ieee: rows[ieee] for ieee in mg.order(rows)}

    def start_migration(self, old: Any, new: Any, ieees: Any) -> dict:
        """Make the plan. Nothing is sent to a device or a network."""
        nets = self._migration_nets()
        if old not in nets or new not in nets or not mg.opposite(old, new):
            return {"ok": False, "error": "Choose ZHA and a Zigbee2MQTT network"}
        if not isinstance(ieees, list) or not ieees or len(ieees) > mg.MAX_DEVICES:
            return {"ok": False, "error": "Choose the devices to move"}
        with self.lock:
            if self.data.get(MOVE):
                return {"ok": False, "error": "A move is running already"}
            rows = self._migration_rows(old)
            wanted = {ieee for ieee in ieees if isinstance(ieee, str)}
            if not wanted or not wanted <= rows.keys():
                return {"ok": False, "error": "Some of the devices aren't on that network"}
            needs = self._automation_needs()
            plan = {}
            for ieee, row in rows.items():
                if ieee not in wanted:
                    continue
                record = self.data["devices"][ieee]
                kept = record.get("device_settings") or {}
                plan[ieee] = {
                    **row,
                    "state": mg.WAITING,
                    "groups": [g["name"] for g in self.replacement_groups(ieee)],
                    "bindings": [b.get("label") or self.binding_label(old, b) for b in self.replacement_bindings(ieee)],
                    "settings": [f"{key.replace('_', ' ')}: {value}" for key, value in sorted(kept.items())],
                    "uses": None
                    if needs is None
                    else [{k: use[k] for k in USE_KEYS} for use in needs if ieee in use["needs"]],
                }
            self.data[MOVE] = mg.clean({"from": old, "to": new, "started": int(time.time()), "devices": plan})
            self._changed(structural=True)
        self.save()
        return {"ok": True}

    def set_migration_entities(self, found: dict[str, list[list]]) -> None:
        """The old side's Home Assistant entities, read before that side loses them."""
        with self.lock:
            rows = (self.data.get(MOVE) or {}).get("devices") or {}
            for ieee, entities in found.items():
                if ieee in rows and entities:
                    rows[ieee]["entities"] = entities[: mg.MAX_LIST]
                    self._changed(structural=True)

    def _migration_row(self, ieee: str) -> tuple[dict, dict] | None:
        move = self.data.get(MOVE)
        row = move["devices"].get(ieee) if move else None
        return (move, row) if row and ieee in self.data["devices"] else None

    def migration_now(self, ieee: str) -> dict:
        """The user is moving this one now: its silence alerts wait for a while."""
        with self.lock:
            found = self._migration_row(ieee)
            if not found or found[1]["state"] not in (mg.WAITING, mg.SEEN) or found[0]["paused"]:
                return {"ok": False, "error": "This device isn't waiting to be moved"}
            row = found[1]
            row["quiet_until"] = int(time.time()) + mg.QUIET
            self._quiet_mover(ieee, row)
            self._changed(structural=True)
            quiet = row["quiet_until"]
        self._health_changed()
        return {"ok": True, "quiet_until": quiet}

    def migration_skip(self, ieee: str, skip: bool) -> dict:
        with self.lock:
            found = self._migration_row(ieee)
            if not found or found[1]["state"] not in ((mg.WAITING, mg.SEEN) if skip else (mg.SKIPPED,)):
                return {"ok": False, "error": "This device can't be skipped or put back now"}
            row = found[1]
            row["state"], row["quiet_until"] = (mg.SKIPPED if skip else mg.WAITING), None
            self._quiet_mover(ieee, row)
            self._changed(structural=True)
        self._health_changed()
        return {"ok": True}

    def migration_tick(self, ieee: str) -> dict:
        """The user says a carried device is finished, for an old network that can't tell any more."""
        with self.lock:
            found = self._migration_row(ieee)
            if not found or found[1]["state"] != mg.CARRIED:
                return {"ok": False, "error": "This device hasn't been carried over"}
            self._migration_done(ieee, found[1])
            self._changed(structural=True)
        self._health_changed()
        return {"ok": True}

    def _migration_done(self, ieee: str, row: dict) -> None:
        row["state"], row["quiet_until"] = mg.DONE, None
        self._quiet_mover(ieee, row)

    def pause_migration(self, paused: bool) -> dict:
        with self.lock:
            move = self.data.get(MOVE)
            if not move:
                return {"ok": False, "error": "No move is running"}
            move["paused"] = paused
            if paused:
                self._unquiet_movers(move)
            self._changed(structural=True)
        self._health_changed()
        self.save()
        return {"ok": True}

    def _unquiet_movers(self, move: dict) -> None:
        for ieee, row in move["devices"].items():
            row["quiet_until"] = None
            self._quiet_mover(ieee, row)

    def end_migration(self) -> dict:
        """Finish or cancel. What was carried over stays. A device the new network lists that wasn't confirmed
        stays with its old network until it is removed there."""
        with self.lock:
            move = self.data.pop(MOVE, None)
            if not move:
                return {"ok": False, "error": "No move is running"}
            self._unquiet_movers(move)
            for ieee, row in move["devices"].items():
                if row["state"] == mg.SEEN and ieee in self.data["devices"]:
                    self.data["devices"][ieee]["twin_on"] = move["to"]
            self._migration_list = None
            self._changed(structural=True)
        self._health_changed()
        self.save()
        return {"ok": True}

    # ------------------------------------------------------------------ carrying one device over

    def migration_problem(self, ieee: str) -> str | None:
        """Why a device can't be carried over now. A carried one can be asked again, for a step that failed."""
        with self.lock:
            found = self._migration_row(ieee)
            if not found:
                return "This device isn't in the plan"
            move, row = found
            if move["paused"]:
                return "The move is paused"
            if row["state"] in (mg.CARRIED, mg.DONE):
                there = self.data["devices"][ieee]
                fine = there.get("instance") == move["to"] and there["status"] == STATUS_ACTIVE
                return None if fine else "The device isn't on the new network any more"
            if row["state"] != mg.SEEN:
                return "The new network doesn't list this device yet"
            listed = {str(d.get("ieee_address")).lower() for d in self._migration_list or [] if isinstance(d, dict)}
            return None if ieee in listed else "The new network's device list hasn't arrived yet. Try again in a minute"

    def migration_take(self, ieee: str, entities: list[list] | None = None) -> dict:
        """The user confirmed: the device's record goes to the new network with its whole history, notes,
        battery record, limits and marks, as it is one record. Returns what the other steps need."""
        with self.lock:
            problem = self.migration_problem(ieee)
            if problem:
                return {"ok": False, "error": problem}
            move, row = self._migration_row(ieee)
            record = self.data["devices"][ieee]
            old, new = move["from"], move["to"]
            if row["state"] == mg.SEEN:
                gone = record["status"] != STATUS_ACTIVE
                row["name"], row["area"] = _display_name(record), record.get("area")
                if entities:
                    row["entities"] = entities[: mg.MAX_LIST]
                self._migration_switch(ieee, record, old, new)
                if record.get("instance") != new:
                    return {"ok": False, "error": "The new network's device list couldn't be read"}
                record["last_seen"] = _max_time(
                    record.get("last_seen"),
                    datetime.fromtimestamp(row["seen_at"] or time.time(), tz=timezone.utc).isoformat(
                        timespec="seconds"
                    ),
                )
                row["state"] = mg.CARRIED
                if gone:
                    self._migration_done(ieee, row)
                else:
                    record["twin_on"] = old
                self._changed(structural=True)
            result = {"ok": True, "to": new, **{k: row[k] for k in ("name", "area", "entities")}}
        self._health_changed()
        self.save()
        return result

    def _migration_switch(self, ieee: str, record: dict, old: str, new: str) -> None:
        """Read the new network's list again, this time with the device in it."""
        # On or off is what the old network said. The new one says it again after its list.
        outages = record.get("outages") or []
        if outages and not outages[-1].get("end"):
            outages[-1]["end"] = _now()
        record.update(availability=None, availability_since=None, status=STATUS_ACTIVE, removed_at=None)
        self.names[old] = {name: i for name, i in (self.names.get(old) or {}).items() if i != ieee}
        self._migration_taking = ieee
        try:
            self._handle_devices(new, self._migration_list or [])
        finally:
            self._migration_taking = None

    def migration_steps(self, ieee: str, steps: list[dict]) -> None:
        """Remember how the name, area and entity IDs went. A step that is done again replaces its last try."""
        with self.lock:
            found = self._migration_row(ieee)
            if found:
                kept = {s["key"]: s for s in found[1]["steps"]} | {s["key"]: s for s in mg.clean_steps(steps)}
                found[1]["steps"] = [kept[key] for key in mg.CARRY if key in kept]
                self._changed(structural=True)

    # ------------------------------------------------------------------ the page

    def migration_brief(self) -> dict | None:
        """For the page: how far the move is, and each device's state. Caller holds the lock."""
        move = self.data.get(MOVE)
        if not move:
            return None
        rows = {ieee: row for ieee, row in move["devices"].items() if ieee in self.data["devices"]}
        return {
            **{k: move[k] for k in ("from", "to", "paused", "started")},
            "counts": mg.counts(rows),
            "devices": {ieee: row["state"] for ieee, row in rows.items()},
        }

    def migration_view(self) -> dict:
        """The dialog: the running plan, or what one could be made of."""
        with self.lock:
            nets = self._migration_nets()
            bridges = self.data.get("bridges") or {}
            out: dict[str, Any] = {
                "nets": [
                    {
                        "key": n,
                        "stack": sources.stack_of(n),
                        "offline": (bridges.get(n) or {}).get("state") == "offline",
                    }
                    for n in nets
                ],
                "move": self.migration_brief(),
                "rows": [],
                "choices": {},
            }
            move = self.data.get(MOVE)
            if not move:
                if any(mg.opposite(a, b) for a in nets for b in nets):
                    out["choices"] = {
                        n: [{"ieee": ieee, **row} for ieee, row in self._migration_rows(n).items()] for n in nets
                    }
                return out
            now = time.time()
            for ieee, row in move["devices"].items():
                record = self.data["devices"].get(ieee)
                if record is None:
                    continue
                shown = {k: v for k, v in row.items() if k != "entities"}
                shown["quiet_until"] = row["quiet_until"] if (row["quiet_until"] or 0) > now else None
                out["rows"].append(
                    {
                        "ieee": ieee,
                        **shown,
                        "entities": len(row["entities"]),
                        "watched": self._never_quiet(record),
                        "on_old": record.get("twin_on") == move["from"]
                        or (record.get("instance") == move["from"] and record["status"] == STATUS_ACTIVE),
                    }
                )
            return out
