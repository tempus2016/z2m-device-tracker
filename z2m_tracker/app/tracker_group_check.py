"""What the members of a Zigbee2MQTT group really do and remember, and groups made from rooms.

Three things Zigbee2MQTT doesn't look at itself:

- What each device has in its own memory. Zigbee2MQTT keeps a list of who is in a group; the device keeps its
  own, and acts on that one. ask_groups() asks every device and compares, also for scenes.
- Whether the members followed a command to the group. No member answers one, so with "Check that everyone
  follows" on for a group, each is asked for its state a few seconds later.
- Which rooms have lights but no group.

Questions go out as raw Zigbee commands (bridge/request/action), which changes nothing on a device. Devices on
batteries sleep and aren't asked.

Part of Tracker (tracker.py): these methods use its lock and data.
"""

from __future__ import annotations

import logging
import threading
import time
import zlib
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from tracker_base import PING_MIN_Z2M, STATUS_ACTIVE, _display_name, _loads, _now, _z2m_version
from tracker_group_edit import DEFAULT_BIND_GROUP, GROUPS_CLUSTER, MEMBER_WORKERS, SCENES_CLUSTER, _refused

_LOGGER = logging.getLogger("z2m_tracker")

# How long Zigbee2MQTT waits for a device's answer, and how much longer we wait for Zigbee2MQTT.
ZCL_SECONDS = 10
ZCL_GRACE = 5
DEFAULT_RESPONSE = 0x0B
# A device holds few groups; more than this in an answer is a broken one.
MAX_DEVICE_GROUPS = 128

# The follow check: how long after a command the members are asked, when one that didn't follow is asked
# again, and how far apart two checks of a group are at least.
FOLLOW_SECONDS = 4
FOLLOW_AGAIN = 5
FOLLOW_GAP = 60
MAX_FOLLOW_FADE = 60
# What a member says must come this soon after it was asked.
READ_SECONDS = 6
FOLLOW_KEEP = 10
# A member that missed this many of the last checks is a problem.
FOLLOW_MISSES = 3
MAX_WATCHED = 50


def zcl_body(data: Any, command: int) -> list[int] | None:
    """The payload of a device's answer to a raw command, or None when it isn't an answer to `command`.

    Zigbee2MQTT gives the whole Zigbee frame as a Node buffer: {"type": "Buffer", "data": [...]}."""
    frame = data.get("data") if isinstance(data, dict) else None
    if isinstance(frame, dict):
        frame = frame["data"] if isinstance(frame.get("data"), list) else list(frame.values())
    if not isinstance(frame, list) or len(frame) < 3:
        return None
    if any(not isinstance(b, int) or isinstance(b, bool) or not 0 <= b <= 255 for b in frame):
        return None
    # Frame control, a manufacturer code when its bit is set, a sequence number, the command, the payload.
    start = 4 if frame[0] & 0x04 else 2
    if len(frame) <= start or frame[start] != command or not frame[0] & 0x01:
        return None
    return frame[start + 1 :]


def parse_groups(body: list[int] | None) -> set[int] | None:
    """Group numbers from a getMembership answer: capacity, count, then two bytes each."""
    if body is None or len(body) < 2 or body[1] > MAX_DEVICE_GROUPS or len(body) < 2 + 2 * body[1]:
        return None
    return {body[i] | body[i + 1] << 8 for i in range(2, 2 + 2 * body[1], 2)}


def parse_scenes(body: list[int] | None) -> set[int] | None:
    """Scene numbers from a getSceneMembership answer: status, capacity, group, count, then one byte each."""
    if body is None or len(body) < 5 or body[0] != 0 or len(body) < 5 + body[4]:
        return None
    return set(body[5 : 5 + body[4]])


def wanted_state(rest: str, text: str) -> tuple[str | None, float]:
    """What a command to a group asks for: ("ON", "OFF" or None when that can't be told, seconds of fading)."""
    value = _loads(text) if text[:1] == "{" else None
    if "/set/" in rest:
        value = {rest.rsplit("/set/", 1)[1]: text.strip().strip('"')}
    elif not isinstance(value, dict):
        value = {"state": text.strip()}
    state, fade = value.get("state"), value.get("transition")
    fade = min(MAX_FOLLOW_FADE, max(0, fade)) if isinstance(fade, (int, float)) and not isinstance(fade, bool) else 0
    if isinstance(state, str):
        return (state.upper() if state.upper() in ("ON", "OFF") else None), fade
    try:
        level = float(value["brightness"])
    except (KeyError, TypeError, ValueError):
        return None, fade
    return ("ON" if level > 0 else "OFF"), fade


def clean_watch(raw: Any) -> dict:
    """group_watch from a backup or history.json: {network: {group: {"results": [...]}}}."""
    out: dict[str, dict] = {}
    for bt, groups in (raw if isinstance(raw, dict) else {}).items():
        for gid, entry in list((groups if isinstance(groups, dict) else {}).items())[:MAX_WATCHED]:
            results = entry.get("results") if isinstance(entry, dict) else None
            good = [
                {
                    "at": r["at"],
                    "want": r.get("want") if r.get("want") in ("ON", "OFF") else None,
                    "asked": r["asked"],
                    "missed": [str(i) for i in r["missed"]],
                    "silent": [str(i) for i in r["silent"]],
                }
                for r in (results if isinstance(results, list) else [])[-FOLLOW_KEEP:]
                if isinstance(r, dict)
                and isinstance(r.get("at"), str)
                and isinstance(r.get("asked"), int)
                and isinstance(r.get("missed"), list)
                and isinstance(r.get("silent"), list)
            ]
            out.setdefault(str(bt), {})[str(gid)] = {"results": good}
    return out


class GroupCheckMixin:
    """Asking a group's members, and groups from rooms."""

    # ------------------------------------------------------------ one question to one device

    def _zcl(self, base_topic: str, ieee: str, ep: int, cluster: str, command: str, payload: dict) -> dict:
        """A raw Zigbee command to one endpoint: {"ok", "data", "error"}."""
        with self.lock:
            address = self.addresses.get(ieee)
        if address is None:
            return {"ok": False, "data": {}, "error": "Zigbee2MQTT hasn't listed this device's network address yet"}
        params = {
            "ieee_address": ieee,
            "network_address": address["nwk"],
            "dst_endpoint": ep,
            "cluster_key": cluster,
            "zcl": {"frame_type": 1, "direction": 0, "command_key": command, "payload": payload},
            "timeout": ZCL_SECONDS * 1000,
        }
        return self._ask(base_topic, "action", {"action": "raw", "params": params}, ZCL_SECONDS + ZCL_GRACE)

    # ------------------------------------------------------------ what each device remembers

    def _group_check_problem(self, base_topic: str) -> str | None:
        """Why the devices can't be asked, or None. Caller holds the lock."""
        if base_topic not in self.mqtt_topics or base_topic not in self.groups:
            return "Unknown network"
        info = ((self.data.get("bridges") or {}).get(base_topic) or {}).get("info") or {}
        version = _z2m_version(info.get("version"))
        old = version is not None and version < PING_MIN_Z2M
        return "This needs Zigbee2MQTT 2.7 or newer" if old else None

    def ask_groups(self, base_topic: str) -> dict:
        """Start asking every device on a network which groups and scenes it remembers. The result is in
        group_memory() once "running" is False."""
        with self.lock:
            problem = self._group_check_problem(base_topic)
            if problem:
                return _refused(problem)
            if (self.group_checks.get(base_topic) or {}).get("running"):
                return {"ok": True}
            busy = self._group_busy.setdefault(base_topic, threading.Lock())
            if busy.locked():
                return _refused("Shepherd is changing this network's groups. Try again in a minute")
            pairs, asleep, offline = self._group_check_list(base_topic)
            if not pairs:
                return _refused("No device here that can be asked")
            self.group_checks[base_topic] = {"running": True, "done": 0, "total": len(pairs)}
            self.revision += 1
        threading.Thread(
            target=self.run_group_check, args=(base_topic, pairs, asleep, offline), name="group-check", daemon=True
        ).start()
        return {"ok": True}

    def _group_check_list(self, base_topic: str) -> tuple[list[tuple[str, int]], list[str], list[str]]:
        """Who is asked, who sleeps and who is offline. Caller holds the lock."""
        members = {
            (ieee, ep)
            for pairs in (self.group_endpoints.get(base_topic) or {}).values()
            for ieee, ep in pairs
            if ep is not None
        }
        pairs, asleep, offline = [], [], []
        for item in self.groupable(base_topic).get("items") or []:
            pair, record = (item["ieee"], item["endpoint"]), self.data["devices"].get(item["ieee"]) or {}
            if item["battery"] or record.get("type") == "EndDevice":
                # Only worth a word when it is in a group.
                asleep += [item["ieee"]] if pair in members else []
            elif not item["available"] or item["ieee"] not in self.addresses:
                offline.append(item["ieee"])
            else:
                pairs.append(pair)
        return pairs, list(dict.fromkeys(asleep)), list(dict.fromkeys(offline))

    def run_group_check(
        self, base_topic: str, pairs: list[tuple[str, int]], asleep: list[str], offline: list[str]
    ) -> None:
        """Ask the devices and keep what doesn't match Zigbee2MQTT's list."""
        found: list[dict] = []
        silent: list[str] = []
        with self.lock:
            listed = {gid: set(eps) for gid, eps in (self.group_endpoints.get(base_topic) or {}).items()}
            scenes = {
                gid: {s["id"] for s in items} for gid, items in (self.group_scene_ids.get(base_topic) or {}).items()
            }

        def ask(pair: tuple[str, int]) -> None:
            ieee, ep = pair
            answer = self._zcl(
                base_topic, ieee, ep, GROUPS_CLUSTER, "getMembership", {"groupcount": 0, "grouplist": []}
            )
            has = parse_groups(zcl_body(answer["data"], 0x02)) if answer["ok"] else None
            mine = {int(gid) for gid, eps in listed.items() if pair in eps and gid.isdigit()}
            new: list[dict] = []
            base = {"ieee": ieee, "endpoint": ep}
            if has is not None:
                new += [{"kind": "forgot", "group": str(g), **base} for g in sorted(mine - has)]
                new += [{"kind": "extra", "group": str(g), **base} for g in sorted(has - mine - {0})]
                with self.lock:
                    able = SCENES_CLUSTER in (
                        ((self.endpoint_io.get(ieee) or {}).get(str(ep)) or {}).get("in") or set()
                    )
                for gid in sorted(mine & has) if able else []:
                    want = scenes.get(str(gid)) or set()
                    if not want:
                        continue
                    answer = self._zcl(base_topic, ieee, ep, SCENES_CLUSTER, "getSceneMembership", {"groupid": gid})
                    got = parse_scenes(zcl_body(answer["data"], 0x06)) if answer["ok"] else None
                    missing = sorted(want - got) if got is not None else []
                    new += [{"kind": "scene", "group": str(gid), "scene": s, **base} for s in missing]
            with self.lock:
                found.extend(new)
                if has is None:
                    silent.append(ieee)
                self.group_checks[base_topic]["done"] += 1
                self.revision += 1

        failed = False
        try:
            # One at a time with changes to this network's groups, or the two would tell on each other.
            with self._group_busy.setdefault(base_topic, threading.Lock()):
                with ThreadPoolExecutor(max_workers=MEMBER_WORKERS) as pool:
                    list(pool.map(ask, pairs))
        except Exception:
            _LOGGER.exception("The groups check on %s stopped", base_topic)
            failed = True
        with self.lock:
            self.group_checks[base_topic] = {
                "running": False,
                "at": _now(),
                "failed": failed,
                "total": len(pairs),
                "found": found,
                "silent": list(dict.fromkeys(silent)),
                "asleep": asleep,
                "offline": offline,
            }
            self.revision += 1

    def _still_found(self, base_topic: str, item: dict) -> bool:
        """Whether a finding still fits Zigbee2MQTT's list: a changed group settles it. Caller holds the lock."""
        listed = (item["ieee"], item["endpoint"]) in (
            (self.group_endpoints.get(base_topic) or {}).get(item["group"]) or []
        )
        if (self.data["devices"].get(item["ieee"]) or {}).get("status") != STATUS_ACTIVE:
            return False
        if item["kind"] == "scene":
            known = (self.group_scene_ids.get(base_topic) or {}).get(item["group"]) or []
            return listed and any(s["id"] == item["scene"] for s in known)
        return listed == (item["kind"] == "forgot")

    def group_memory(self) -> dict[str, dict]:
        """The latest check per network for Network > Groups. Caller holds the lock."""
        out: dict[str, dict] = {}
        for bt in self.base_topics:
            if self._group_check_problem(bt):
                continue
            check = self.group_checks.get(bt)
            if not check or check["running"]:
                out[bt] = check or {}
                continue
            count: dict[str, int] = {}
            for ieee, eps in self.endpoint_io.items():
                count[ieee] = sum(1 for io in eps.values() if GROUPS_CLUSTER in io["in"])
            names = self.groups.get(bt) or {}
            found = []
            for item in check["found"]:
                if not self._still_found(bt, item):
                    continue
                scenes = {s["id"]: s["name"] for s in (self.group_scene_ids.get(bt) or {}).get(item["group"]) or []}
                io = (self.endpoint_io.get(item["ieee"]) or {}).get(str(item["endpoint"])) or {}
                found.append(
                    {
                        **item,
                        "name": self.zha_name(item["ieee"]),
                        "label": (io.get("name") or str(item["endpoint"])) if count.get(item["ieee"], 0) > 1 else None,
                        "group_name": names.get(item["group"]),
                        "scene_name": scenes.get(item.get("scene")),
                    }
                )
            lists = {k: [self.zha_name(i) for i in check[k]] for k in ("silent", "asleep", "offline")}
            out[bt] = {**{k: check[k] for k in ("running", "at", "failed", "total")}, "found": found, **lists}
        return out

    def fix_group_memory(self, base_topic: str, raw: dict, action: str, confirm: bool = False) -> dict:
        """Settle one finding of the last check: "add" puts the device in the group (again), "remove" takes the
        group out of the device's memory, "store" saves the device's current state as the scene it misses."""
        fields = ("kind", "group", "ieee", "endpoint", "scene")
        with self.lock:
            found = (self.group_checks.get(base_topic) or {}).get("found") or []
            item = next((f for f in found if all(f.get(k) == raw.get(k) for k in fields)), None)
            if item is None or not self._still_found(base_topic, item):
                return _refused("That is no longer so. Ask the devices again")
            ieee, ep, gid = item["ieee"], item["endpoint"], item["group"]
            name = self._group_name(base_topic, gid)
            fits = {"forgot": ("add",), "extra": ("add", "remove"), "scene": ("store",)}[item["kind"]]
            if action not in fits or (action == "add" and name is None and gid != DEFAULT_BIND_GROUP):
                return _refused("That can't be done for this one")
            scenes = (self.group_scene_ids.get(base_topic) or {}).get(gid) or []
            title = next((s["name"] for s in scenes if s["id"] == item.get("scene")), None)
            stop = self._guard([ieee], confirm)
        if stop:
            return stop
        if action == "store":
            result = self.group_scene(
                base_topic, gid, "store", {"id": item["scene"], "name": title, "ieee": ieee, "endpoint": ep}, True
            )
        elif action == "add":
            result = self._one_change(
                base_topic,
                lambda: (
                    {"ok": False, "error": "The device didn't answer"}
                    if self._ask_members(base_topic, gid, "add", [(ieee, ep)])
                    else {"ok": True}
                ),
            )
        else:
            answer = self._zcl(base_topic, ieee, ep, GROUPS_CLUSTER, "remove", {"groupid": int(gid)})
            body = zcl_body(answer["data"], 0x03) if answer["ok"] else None
            # 0x8B (not found): it had already forgotten it.
            done = bool(body) and body[0] in (0x00, 0x8B)
            result = {"ok": True} if done else {"ok": False, "error": answer["error"] or "The device refused"}
        if result["ok"]:
            with self.lock:
                check = self.group_checks.get(base_topic) or {}
                check["found"] = [f for f in check.get("found") or [] if f is not item]
                self.revision += 1
        return result

    # ------------------------------------------------------------ did everyone follow?

    def watch_group(self, base_topic: str, gid: str, on: bool) -> dict:
        """Turn "Check that everyone follows" on or off for a group."""
        with self.lock:
            if self._group_name(base_topic, gid) is None:
                return _refused("That group is no longer in Zigbee2MQTT")
            watched = self.data.setdefault("group_watch", {}).setdefault(base_topic, {})
            if on and gid not in watched:
                if len(watched) >= MAX_WATCHED:
                    return _refused(f"At most {MAX_WATCHED} groups can be checked")
                watched[gid] = {"results": []}
            elif not on:
                watched.pop(gid, None)
                self._follow.pop((base_topic, gid), None)
            self._changed(structural=True)
        return {"ok": True}

    def group_watch_view(self, base_topic: str, gid: str) -> dict | None:
        """The follow check of one group for the page, None when it is off. Caller holds the lock."""
        entry = ((self.data.get("group_watch") or {}).get(base_topic) or {}).get(gid)
        if entry is None:
            return None
        results = entry["results"]
        last = results[-1] if results else None
        return {
            "checks": len(results),
            "last": last and {**last, **{k: [self.zha_name(i) for i in last[k]] for k in ("missed", "silent")}},
            "misses": {ieee: n for ieee, n in self._follow_misses(entry).items()},
        }

    @staticmethod
    def _follow_misses(entry: dict) -> dict[str, int]:
        count: dict[str, int] = {}
        for result in entry["results"]:
            for ieee in result["missed"]:
                count[ieee] = count.get(ieee, 0) + 1
        return count

    def _note_group_command(self, base_topic: str, name: str, rest: str, text: str) -> None:
        """A command on a name that is no device: for a watched group, have its members asked soon."""
        watched = (self.data.get("group_watch") or {}).get(base_topic)
        names = self.groups.get(base_topic) or {}
        gid = name if name in names else next((g for g, n in names.items() if n == name), None)
        if gid is None or not (watched or self._follow):
            return
        # Lights shared with another group that is waiting got a newer command.
        self._follow_skip(set(self._group_ieees(base_topic, gid)), but=(base_topic, gid))
        key = (base_topic, gid)
        entry = (watched or {}).get(gid)
        if entry is None:
            return
        want, fade = wanted_state(rest, text)
        if want is None:
            # A toggle, a scene or only a colour: no one state everyone should now have.
            self._follow.pop(key, None)
            return
        if time.time() - self._follow_last.get(key, 0) < FOLLOW_GAP:
            # Checked a moment ago. One that is running is for an older command.
            self._follow.pop(key, None)
            return
        waiting = self._follow[key] = {"want": want, "skip": set()}
        self._later(FOLLOW_SECONDS + fade, lambda: self.run_follow_check(base_topic, gid, waiting))

    def _follow_skip(self, ieees: set[str], but: tuple[str, str] | None = None) -> None:
        """Devices that were told something else since: what they do says nothing about the group's command."""
        for key, waiting in self._follow.items():
            if key != but:
                waiting["skip"] |= ieees

    @staticmethod
    def _later(seconds: float, work) -> None:
        timer = threading.Timer(seconds, work)
        timer.daemon = True
        timer.start()

    def _note_follow_state(self, ieee: str, parsed: dict) -> None:
        """A state message of a device that was asked for it."""
        waiting = self._follow_reads.get(ieee)
        if waiting is not None:
            waiting["values"].update({k: v for k, v in parsed.items() if k.startswith("state") and isinstance(v, str)})
            waiting["heard"].set()

    def _read_state(self, base_topic: str, ieee: str, keys: list[str]) -> dict[str, str]:
        """Ask a device for its state now: {property: "ON"/"OFF"} of what it said."""
        waiting = {"values": {}, "heard": threading.Event()}
        with self.lock:
            name = (self.data["devices"].get(ieee) or {}).get("friendly_name") or ieee
            self._follow_reads[ieee] = waiting
        ticket = None
        try:
            ticket = self._command(base_topic, name, "get", dict.fromkeys(keys, ""))
            if ticket is not None:
                # The answer says whether it could be read; the value comes as a normal state message, which
                # may also hold what Zigbee2MQTT only assumes. So wait for the answer, then take the latest.
                ticket["event"].wait(READ_SECONDS)
                if (ticket["result"] or {}).get("status") != "ok":
                    return {}
                waiting["heard"].wait(1)
            else:
                waiting["heard"].wait(READ_SECONDS)
            self._pause(0.5)
        finally:
            if ticket is not None:
                self._command_over(ticket)
            with self.lock:
                if self._follow_reads.get(ieee) is waiting:
                    del self._follow_reads[ieee]
        return waiting["values"]

    @staticmethod
    def _pause(seconds: float) -> None:
        threading.Event().wait(seconds)

    def _follow_members(self, base_topic: str, gid: str) -> dict[str, list[str]]:
        """The members of a group that can say whether they are on, with the property of each part that is
        in the group. Caller holds the lock."""
        out: dict[str, list[str]] = {}
        for ieee, ep in (self.group_endpoints.get(base_topic) or {}).get(gid) or []:
            record = self.data["devices"].get(ieee) or {}
            io = (self.endpoint_io.get(ieee) or {}).get(str(ep)) or {}
            keys = self.exposed.get(ieee) or set()
            key = next((k for k in (f"state_{io.get('name') or ep}", "state") if k in keys), None)
            if (
                key
                and "genOnOff" in (io.get("in") or set())
                and record.get("status") == STATUS_ACTIVE
                and record.get("availability") != "offline"
                and not self.is_battery_device(record)
            ):
                out.setdefault(ieee, []).append(key)
        return out

    def run_follow_check(self, base_topic: str, gid: str, waiting: dict) -> None:
        """Ask the members of a group for their state and keep who didn't follow its last command."""
        key = (base_topic, gid)
        with self.lock:
            if self._follow.get(key) is not waiting:
                # Another command came since, with its own check.
                return
            members = self._follow_members(base_topic, gid)
            self._follow_last[key] = time.time()
        want = waiting["want"]

        def ask(ieee: str) -> str | None:
            """ "ok", "missed", "silent", or None when it was told something else meanwhile."""
            verdict = "silent"
            for attempt in range(2):
                if attempt:
                    self._pause(FOLLOW_AGAIN)
                with self.lock:
                    if ieee in waiting["skip"] or self._follow.get(key) is not waiting:
                        return None
                values = self._read_state(base_topic, ieee, members[ieee])
                said = [values[k].upper() for k in members[ieee] if k in values]
                if said and all(v == want for v in said):
                    return "ok"
                verdict = "missed" if said else verdict
            with self.lock:
                return None if ieee in waiting["skip"] or self._follow.get(key) is not waiting else verdict

        with ThreadPoolExecutor(max_workers=MEMBER_WORKERS) as pool:
            said = dict(zip(members, pool.map(ask, members), strict=True))
        with self.lock:
            if self._follow.get(key) is waiting:
                del self._follow[key]
            entry = ((self.data.get("group_watch") or {}).get(base_topic) or {}).get(gid)
            if entry is None or not any(said.values()):
                return
            entry["results"] = [
                *entry["results"],
                {
                    "at": _now(),
                    "want": want,
                    "asked": sum(1 for v in said.values() if v),
                    "missed": [i for i, v in said.items() if v == "missed"],
                    "silent": [i for i, v in said.items() if v == "silent"],
                },
            ][-FOLLOW_KEEP:]
            self._changed(structural=True)

    def group_missed_issues(self) -> list[dict]:
        """One issue per watched group with members that keep missing its commands. Caller holds the lock."""
        if "group_missed" in set(self.options.get("disabled_checks") or []):
            return []
        out = []
        for bt in self.base_topics:
            for gid, entry in ((self.data.get("group_watch") or {}).get(bt) or {}).items():
                group, members = self._group_name(bt, gid), set(self._group_ieees(bt, gid))
                late = {i: n for i, n in self._follow_misses(entry).items() if n >= FOLLOW_MISSES and i in members}
                if group is None or not late:
                    continue
                mark = zlib.crc32(",".join(sorted(late)).encode())
                key = f"group_missed:{bt}:{gid}:{mark:08x}"
                if self._advice_hidden(key):
                    continue
                names = [_display_name(self.data["devices"].get(i) or {}) or i for i in late]
                checks = len(entry["results"])
                out.append(
                    {
                        "key": key,
                        "kind": "group_missed",
                        "label": "Doesn't follow its group",
                        "severity": "info",
                        "ieee": f"group:{bt}:{gid}",
                        "title": "Doesn't follow its group",
                        "detail": (
                            f"{', '.join(names)} missed at least {FOLLOW_MISSES} of the last {checks} commands "
                            "to this group."
                        ),
                        "msg": "group_missed",
                        "params": {"names": names, "n": FOLLOW_MISSES, "checks": checks},
                        "name": group,
                        "instance": bt,
                    }
                )
        return out

    def _forget_watched_groups(self, base_topic: str, known: set[str]) -> None:
        """A deleted group's number may be used again. Caller holds the lock."""
        watched = (self.data.get("group_watch") or {}).get(base_topic) or {}
        for gid in set(watched) - known:
            del watched[gid]
            self._changed(structural=True)

    # ------------------------------------------------------------ groups from rooms

    def group_rooms(self, base_topic: str) -> dict:
        """Home Assistant areas with two or more lights that can be in a group: [{"area", "members", "group" (the
        one that is exactly these lights), "part" (one with only these lights, but not all of them)}]."""
        with self.lock:
            listed = self.groupable(base_topic)
            if not listed["ok"]:
                return listed
            rooms: dict[str, list[dict]] = {}
            for item in listed["items"]:
                record = self.data["devices"].get(item["ieee"]) or {}
                io = (self.endpoint_io.get(item["ieee"]) or {}).get(str(item["endpoint"])) or {}
                light = (self.power_on_specs.get(item["ieee"]) or {}).get("kind") == "light"
                if light and record.get("area") and "genOnOff" in (io.get("in") or set()):
                    rooms.setdefault(record["area"], []).append(item)
            groups = [
                (gid, name, set((self.group_endpoints.get(base_topic) or {}).get(gid) or []))
                for gid, name in (self.groups.get(base_topic) or {}).items()
                if gid != DEFAULT_BIND_GROUP
            ]
            out = []
            for area, items in rooms.items():
                lights = {(i["ieee"], i["endpoint"]) for i in items}
                if len({i["ieee"] for i in items}) < 2:
                    continue
                same = next(({"id": g, "name": n} for g, n, has in groups if has == lights), None)
                parts = sorted((g for g in groups if len(g[2]) > 1 and g[2] < lights), key=lambda g: -len(g[2]))
                part = None
                if parts and not same:
                    gid, name, has = parts[0]
                    missing = [i for i in items if (i["ieee"], i["endpoint"]) not in has]
                    part = {"id": gid, "name": name, "missing": missing}
                out.append({"area": area, "members": items, "group": same, "part": part})
        out.sort(key=lambda r: (bool(r["group"]), r["area"].lower()))
        return {"ok": True, "rooms": out}
