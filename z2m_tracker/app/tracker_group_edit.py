"""Making and changing Zigbee2MQTT groups: members, name, settings, scenes and switching the group.

Everything Zigbee2MQTT's own API allows for a group, asked over MQTT. What its answers mean decides what
may be claimed afterwards:

- A device joins or leaves a group only once it answered itself. Those that didn't are named in "failed".
- A command to a group (switching it, or a scene) goes to all members at once and no member answers.
  From 2.15 Zigbee2MQTT says whether it could send it (<name>/request/set); before that only its log does,
  so the answer then carries "unsure" when it stayed silent.

Groups are named by ID in requests to the bridge: Zigbee2MQTT looks for an ID first, so a group that is
called "2" could otherwise be taken for the group with that number.

Part of Tracker (tracker.py): these methods use its lock and data.
"""

from __future__ import annotations

import re
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from tracker_base import STATUS_ACTIVE, _display_name, _finite, _text, _z2m_version, friendly_z2m_error, name_problem
from zha_network import clean_group_id, clean_members

Member = tuple[str, int]

GROUPS_CLUSTER = "genGroups"
SCENES_CLUSTER = "genScenes"
# Zigbee2MQTT's own group for bindings to a remote that has none. It has no settings to change.
DEFAULT_BIND_GROUP = "901"
# <name>/request/set, which is answered, came with this version.
SET_ANSWER_MIN_Z2M = (2, 15)
MEMBER_TIMEOUT = 30
# Members asked at the same time: a device that is asleep holds up only its own place.
MEMBER_WORKERS = 4
SET_TIMEOUT = 20
# Before 2.15: how long to watch the log for an error, and for the group list a changed scene brings.
SET_WATCH = 2
SCENE_WATCH = 8
# A member that leaves within this time after being asked to didn't drop out by itself.
LEAVING_SECONDS = 180
MAX_SCENE_NAME = 64
MAX_DESCRIPTION = 200
STATE_KEYS = ("state", "brightness", "color_temp", "color", "color_mode", "position")
OFF_STATES = ("all_members_off", "last_member_state")
SCENE_ACTIONS = ("store", "add", "recall", "rename", "remove", "remove_all")
COLOUR_RE = re.compile(r"#[0-9a-fA-F]{6}")
NO_ANSWER = "No answer from Zigbee2MQTT. Check that it is running"
BUSY = "Shepherd is still working on another change to this network's groups. Try again in a minute"


def _refused(error: str) -> dict:
    return {"ok": False, "refused": True, "error": error}


def _number(value: Any, low: float, high: float) -> float | None:
    """A number within the limits (whole when it can be), or None."""
    if not _finite(value) or isinstance(value, bool) or not low <= value <= high:
        return None
    return int(value) if float(value).is_integer() else round(float(value), 1)


def clean_values(raw: Any) -> dict | None:
    """What to set a group or a scene to, from a request; None when anything in it is off."""
    if not isinstance(raw, dict):
        return None
    out: dict[str, Any] = {}
    limits = {"brightness": (0, 254), "color_temp": (50, 1000), "position": (0, 100), "transition": (0, 6000)}
    for key, value in raw.items():
        if key == "state" and value in ("ON", "OFF", "TOGGLE", "OPEN", "CLOSE", "STOP"):
            out[key] = value
        elif key == "color" and isinstance(value, str) and COLOUR_RE.fullmatch(value):
            out[key] = {"hex": value.upper()}
        elif key in limits and (number := _number(value, *limits[key])) is not None:
            out[key] = number if key == "transition" else round(number)
        else:
            return None
    return None if "color" in out and "color_temp" in out else out


def clean_group_options(raw: Any) -> dict | None:
    """A group's settings from a request, as Zigbee2MQTT takes them (None in it clears one); None when off."""
    if not isinstance(raw, dict):
        return None
    out: dict[str, Any] = {}
    for key, value in raw.items():
        if key in ("retain", "optimistic") and isinstance(value, bool):
            out[key] = value
        elif key == "off_state" and value in OFF_STATES:
            out[key] = value
        elif key == "qos" and (value is None or (value in (0, 1, 2) and not isinstance(value, bool))):
            out[key] = value
        elif key == "transition" and (value is None or _number(value, 0, 6000) is not None):
            out[key] = None if value is None else _number(value, 0, 6000)
        elif key == "description" and (value is None or isinstance(value, str)) and len(value or "") <= MAX_DESCRIPTION:
            out[key] = _text(value or "", MAX_DESCRIPTION)
        elif key == "filtered_attributes" and isinstance(value, list) and len(value) <= 50:
            names = [str(v).strip() for v in value if isinstance(v, str) and 0 < len(v.strip()) <= 80]
            if len(names) != len(value):
                return None
            out[key] = list(dict.fromkeys(names))
        elif key == "ha_shown" and isinstance(value, bool):
            # An empty "homeassistant" keeps the group out of Home Assistant; an object puts it back.
            out["homeassistant"] = {**(out.get("homeassistant") or {})} if value else None
        elif key == "ha_name" and (value is None or (isinstance(value, str) and len(value) <= 120)):
            continue
        else:
            return None
    if "ha_name" in raw and raw.get("ha_shown") is not False:
        out["homeassistant"] = {"name": _text(raw["ha_name"] or "", 120)}
    return out


def group_options(config: Any) -> dict[str, dict]:
    """Each group's settings from the config in bridge/info, in the page's words."""
    out: dict[str, dict] = {}
    for gid, raw in list((config if isinstance(config, dict) else {}).items())[:500]:
        if not isinstance(raw, dict):
            continue
        ha = raw.get("homeassistant")
        filtered = raw.get("filtered_attributes")
        out[str(gid)] = {
            "description": _text(raw.get("description"), MAX_DESCRIPTION),
            "retain": raw.get("retain") is True,
            "optimistic": raw.get("optimistic") is not False,
            "off_state": raw.get("off_state") if raw.get("off_state") in OFF_STATES else OFF_STATES[0],
            "transition": _number(raw.get("transition"), 0, 6000),
            "qos": raw.get("qos") if raw.get("qos") in (0, 1, 2) and not isinstance(raw.get("qos"), bool) else None,
            "filtered_attributes": [v for v in map(_text, filtered[:50]) if v] if isinstance(filtered, list) else [],
            "ha_shown": not ("homeassistant" in raw and not isinstance(ha, dict)),
            "ha_name": _text(ha.get("name"), 120) if isinstance(ha, dict) else None,
        }
    return out


class GroupEditMixin:
    """Making and changing Zigbee2MQTT groups."""

    # ------------------------------------------------------------ what the page shows

    def _handle_group_state(self, base_topic: str, name: str, parsed: Any) -> None:
        """<group name>: the state Zigbee2MQTT publishes for a group. Kept in memory."""
        gid = next((g for g, n in (self.groups.get(base_topic) or {}).items() if n == name), None)
        if gid is None or not isinstance(parsed, dict):
            return
        states = self.group_states.setdefault(base_topic, {})
        before = states.get(gid) or {}
        after = {**before, **{k: parsed[k] for k in STATE_KEYS if isinstance(parsed.get(k), (str, int, float, dict))}}
        if after != before:
            states[gid] = after
            self.revision += 1

    def group_controls(self, base_topic: str, gid: str) -> list[str]:
        """What the group's members can do together or on their own: "state", "brightness", "color_temp",
        "color", "cover", "scenes". Zigbee2MQTT leaves out what a member can't do."""
        found: set[str] = set()
        for ieee, ep in (self.group_endpoints.get(base_topic) or {}).get(gid) or []:
            clusters = ((self.endpoint_io.get(ieee) or {}).get(str(ep)) or {}).get("in") or set()
            keys = self.exposed.get(ieee) or set()
            found |= {"state"} if "genOnOff" in clusters else set()
            found |= {"brightness"} if "genLevelCtrl" in clusters and "genOnOff" in clusters else set()
            found |= {"cover"} if "closuresWindowCovering" in clusters else set()
            found |= {"scenes"} if SCENES_CLUSTER in clusters else set()
            if "lightingColorCtrl" in clusters:
                found |= {k for k in ("color_temp", "color") if any(p == k or p.startswith(f"{k}_") for p in keys)}
        # "color_temp_startup" and "color_mode" are not the light's own colour.
        return [k for k in ("state", "brightness", "color_temp", "color", "cover", "scenes") if k in found]

    def group_extras(self, base_topic: str, gid: str) -> dict:
        """A Zigbee2MQTT group's own fields for Network > Groups. Caller holds the lock."""
        if base_topic not in self.mqtt_topics:
            return {}
        return {
            "edit": gid != DEFAULT_BIND_GROUP,
            "scenes": (self.group_scene_ids.get(base_topic) or {}).get(gid) or [],
            "options": (self.group_options.get(base_topic) or {}).get(gid),
            "controls": self.group_controls(base_topic, gid),
            "state": (self.group_states.get(base_topic) or {}).get(gid) or {},
        }

    def groupable(self, base_topic: str, gid: str = "") -> dict:
        """Who can be in a group: [{"ieee", "endpoint", "label", "name", "many", "member", "available", "battery"}],
        members of group `gid` first. A device needs the Groups cluster; a member is listed whatever it has."""
        with self.lock:
            if base_topic not in self.mqtt_topics or (gid and gid not in (self.groups.get(base_topic) or {})):
                return _refused("Unknown group")
            members = [(i, e) for i, e in (self.group_endpoints.get(base_topic) or {}).get(gid) or [] if e is not None]
            pairs: list[Member] = []
            for ieee, record in self.data["devices"].items():
                if (
                    record.get("instance") != base_topic
                    or record.get("status") != STATUS_ACTIVE
                    or record.get("type") == "Coordinator"
                ):
                    continue
                for ep, io in (self.endpoint_io.get(ieee) or {}).items():
                    if GROUPS_CLUSTER in io["in"] and ep.isdigit() and 1 <= int(ep) <= 240:
                        pairs.append((ieee, int(ep)))
            pairs = list(dict.fromkeys(pairs + members))
            count: dict[str, int] = {}
            for ieee, _ in pairs:
                count[ieee] = count.get(ieee, 0) + 1
            items = []
            for ieee, ep in pairs:
                record = self.data["devices"].get(ieee) or {}
                items.append(
                    {
                        "ieee": ieee,
                        "endpoint": ep,
                        "label": ((self.endpoint_io.get(ieee) or {}).get(str(ep)) or {}).get("name"),
                        "name": _display_name(record) or ieee,
                        "many": count[ieee] > 1,
                        "member": (ieee, ep) in members,
                        "available": record.get("status") == STATUS_ACTIVE and record.get("availability") != "offline",
                        "battery": bool(record) and self.is_battery_device(record),
                    }
                )
        items.sort(key=lambda i: (not i["member"], i["name"].lower(), i["endpoint"]))
        return {"ok": True, "items": items}

    # ------------------------------------------------------------ asking

    def _group_name(self, base_topic: str, gid: str) -> str | None:
        """The name of a group that can be changed, or None."""
        if base_topic not in self.mqtt_topics or gid == DEFAULT_BIND_GROUP:
            return None
        return (self.groups.get(base_topic) or {}).get(gid)

    def _group_ieees(self, base_topic: str, gid: str) -> list[str]:
        return list((self.group_members.get(base_topic) or {}).get(gid) or [])

    def _guard(self, ieees: list[str], confirm: bool) -> dict | None:
        """A critical device, a lock or an alarm stops a change once: the page asks, then sends `confirm`."""
        guarded = [] if confirm else self.zha_needs_leave(ieees)
        return (
            {"ok": False, "confirm": guarded, "error": f"Needs a confirmation: {', '.join(guarded)}"}
            if guarded
            else None
        )

    def _ask(self, base_topic: str, path: str, payload: dict, timeout: float = 20) -> dict:
        """One request to the bridge: {"ok", "error", "data"}."""
        try:
            answer = self.request(base_topic, path, payload, timeout=timeout)
        except RuntimeError as err:
            return {"ok": False, "error": str(err), "data": {}}
        if answer is None:
            return {"ok": False, "error": NO_ANSWER, "data": {}}
        ok = answer.get("status") == "ok"
        data = answer.get("data") if isinstance(answer.get("data"), dict) else {}
        return {"ok": ok, "error": None if ok else friendly_z2m_error(answer.get("error")), "data": data}

    def _ask_members(self, base_topic: str, gid: str, verb: str, members: list[Member]) -> list[str]:
        """Ask each member to join or leave; returns the names of those that didn't."""
        if not members:
            return []
        with self.lock:
            legacy = (self._z2m_major(base_topic) or 2) < 2
            if verb == "remove":
                now = time.time()
                self._group_leaving.update({(base_topic, gid, ieee): now for ieee, _ in members})

        def ask(member: Member) -> bool:
            ieee, ep = member
            payload: dict[str, Any] = {"group": gid, "device": f"{ieee}/{ep}" if legacy else ieee}
            if not legacy:
                payload["endpoint"] = ep
            return self._ask(base_topic, f"group/members/{verb}", payload, MEMBER_TIMEOUT)["ok"]

        with ThreadPoolExecutor(max_workers=MEMBER_WORKERS) as pool:
            done = list(pool.map(ask, members))
        failed = [ieee for (ieee, _), ok in zip(members, done, strict=True) if not ok]
        with self.lock:
            if verb == "remove":
                for ieee in failed:
                    self._group_leaving.pop((base_topic, gid, ieee), None)
            return list(dict.fromkeys(self.zha_name(ieee) for ieee in failed))

    def _one_change(self, base_topic: str, work) -> dict:
        """Run `work` unless another change to this network's groups is running."""
        with self.lock:
            busy = self._group_busy.setdefault(base_topic, threading.Lock())
        if not busy.acquire(blocking=False):
            return _refused(BUSY)
        try:
            return work()
        finally:
            busy.release()

    def _name_taken(self, base_topic: str, name: str) -> str | None:
        """Why a group can't get this name, or None."""
        if (
            not name
            or name_problem(name)
            or name.startswith("/")
            or re.search(r"/\d*$", name)
            or not name.isprintable()
        ):
            return "Enter a name without + or #, that doesn't start or end with a slash or end in a slash and a number"
        taken = {*(self.groups.get(base_topic) or {}).values(), *(self.names.get(base_topic) or {})}
        return "A device or group in Zigbee2MQTT already has that name" if name in taken else None

    # ------------------------------------------------------------ changing groups

    def create_group(
        self, base_topic: str, raw_name: Any, raw_id: Any, raw_members: Any, confirm: bool = False
    ) -> dict:
        name, members = (
            " ".join(raw_name.split()) if isinstance(raw_name, str) else "",
            clean_members(raw_members or []),
        )
        number = None if raw_id in (None, "") else clean_group_id(raw_id)
        with self.lock:
            if base_topic not in self.mqtt_topics:
                return _refused("Unknown network")
            problem = self._name_taken(base_topic, name)
            if problem:
                return _refused(problem)
            if raw_id not in (None, "") and (number is None or str(number) == DEFAULT_BIND_GROUP):
                return _refused("A group's number is between 1 and 65527, and not 901")
            if number is not None and str(number) in (self.groups.get(base_topic) or {}):
                return _refused("Another group already has that number")
            if members is None or not self._can_join(base_topic, members):
                return _refused("Unknown group or member")
            stop = self._guard([ieee for ieee, _ in members], confirm)
        if stop:
            return stop

        def work() -> dict:
            payload: dict[str, Any] = {"friendly_name": name}
            if number is not None:
                payload["id"] = str(number)
            made = self._ask(base_topic, "group/add", payload)
            if not made["ok"]:
                return {"ok": False, "error": made["error"]}
            gid = str(made["data"].get("id") or "")
            failed = self._ask_members(base_topic, gid or name, "add", members)
            return {"ok": True, "group": name, "id": gid, "failed": failed}

        return self._one_change(base_topic, work)

    def _can_join(self, base_topic: str, members: list[Member]) -> bool:
        able = {(i["ieee"], i["endpoint"]) for i in self.groupable(base_topic).get("items") or []}
        return set(members) <= able

    def change_group_members(
        self, base_topic: str, gid: str, raw_add: Any, raw_remove: Any, confirm: bool = False
    ) -> dict:
        add, remove = clean_members(raw_add or []), clean_members(raw_remove or [])
        with self.lock:
            name = self._group_name(base_topic, gid)
            if name is None or add is None or remove is None or set(add) & set(remove):
                return _refused("Unknown group or member")
            now_in = set((self.group_endpoints.get(base_topic) or {}).get(gid) or [])
            add, remove = [m for m in add if m not in now_in], [m for m in remove if m in now_in]
            if not add and not remove:
                return _refused("Nothing to change")
            if not self._can_join(base_topic, add):
                return _refused("Unknown group or member")
            stop = self._guard([ieee for ieee, _ in add + remove], confirm)
        if stop:
            return stop

        def work() -> dict:
            failed = self._ask_members(base_topic, gid, "add", add) + self._ask_members(
                base_topic, gid, "remove", remove
            )
            return {"ok": True, "group": name, "failed": list(dict.fromkeys(failed))}

        return self._one_change(base_topic, work)

    def leave_all_groups(self, ieee: str, confirm: bool = False) -> dict:
        """Take a device out of every group it is in. Zigbee2MQTT asks one endpoint at a time."""
        with self.lock:
            record = self.data["devices"].get(ieee) or {}
            base_topic = record.get("instance")
            if record.get("status") != STATUS_ACTIVE or base_topic not in self.mqtt_topics:
                return _refused("Device is not active in Zigbee2MQTT")
            found = {
                gid: [ep for i, ep in pairs if i == ieee]
                for gid, pairs in (self.group_endpoints.get(base_topic) or {}).items()
                if any(i == ieee for i, _ in pairs)
            }
            if not found:
                return _refused("This device is in no group")
            stop = self._guard([ieee], confirm)
            legacy = (self._z2m_major(base_topic) or 2) < 2
            eps = list(dict.fromkeys(ep for group in found.values() for ep in group))
        if stop:
            return stop

        def work() -> dict:
            with self.lock:
                self._group_leaving.update({(base_topic, gid, ieee): time.time() for gid in found})
            for ep in eps:
                payload: dict[str, Any] = {"device": f"{ieee}/{ep}" if legacy and ep else ieee}
                if ep and not legacy:
                    payload["endpoint"] = ep
                answer = self._ask(base_topic, "group/members/remove_all", payload, MEMBER_TIMEOUT)
                if not answer["ok"]:
                    with self.lock:
                        for gid in found:
                            self._group_leaving.pop((base_topic, gid, ieee), None)
                    return {"ok": False, "error": answer["error"]}
            return {"ok": True, "groups": len(found)}

        return self._one_change(base_topic, work)

    def delete_group(self, base_topic: str, gid: str, force: bool = False, confirm: bool = False) -> dict:
        """Delete a group. Zigbee2MQTT first asks each member to leave and stops at one that doesn't answer:
        "can_force" then offers to delete it anyway, which asks no device."""
        with self.lock:
            name = self._group_name(base_topic, gid)
            if name is None:
                return _refused("That group is no longer in Zigbee2MQTT")
            members = self._group_ieees(base_topic, gid)
            stop = self._guard(members, confirm)
        if stop:
            return stop

        def work() -> dict:
            # Members are asked one after the other, each for as long as Zigbee2MQTT tries.
            timeout = 20 if force else min(300, 20 + MEMBER_TIMEOUT * len(members))
            answer = self._ask(base_topic, "group/remove", {"id": gid, "force": force}, timeout)
            if not answer["ok"]:
                can = not force and bool(members) and answer["error"] != NO_ANSWER
                return {"ok": False, "error": answer["error"], "can_force": can}
            return {"ok": True, "group": name}

        return self._one_change(base_topic, work)

    def change_group(self, base_topic: str, gid: str, raw_name: Any = None, raw_options: Any = None) -> dict:
        """Rename a group and change its settings. "restart": Zigbee2MQTT uses one of them after a restart."""
        options = clean_group_options(raw_options or {})
        with self.lock:
            name = self._group_name(base_topic, gid)
            if name is None:
                return _refused("That group is no longer in Zigbee2MQTT")
            if options is None:
                return _refused("One of those settings isn't valid")
            new = " ".join(raw_name.split()) if isinstance(raw_name, str) else name
            problem = self._name_taken(base_topic, new) if new != name else None
            if problem:
                return _refused(problem)

        def work() -> dict:
            restart = False
            if options:
                answer = self._ask(base_topic, "group/options", {"id": gid, "options": options})
                if not answer["ok"]:
                    return {"ok": False, "error": answer["error"]}
                # Zigbee2MQTT's flag stays up for anything that waits for a restart: only ours is meant here.
                restart = "off_state" in options and answer["data"].get("restart_required") is True
            if new != name:
                payload = {"from": gid, "to": new, "homeassistant_rename": True}
                answer = self._ask(base_topic, "group/rename", payload)
                if not answer["ok"]:
                    return {"ok": False, "error": answer["error"]}
            return {"ok": True, "group": new, "restart": restart}

        return self._one_change(base_topic, work)

    # ------------------------------------------------------------ switching and scenes

    def _set(self, base_topic: str, name: str, payload: dict, endpoint: int | None = None, scene: bool = False) -> dict:
        """A command on <name>/set: {"ok", "error"}, with "unsure" when this Zigbee2MQTT can't say."""
        if not self.publish:
            return {"ok": False, "error": "MQTT is not connected"}
        topic = f"{base_topic}/{name}" + (f"/{endpoint}" if endpoint else "")
        with self.lock:
            info = ((self.data.get("bridges") or {}).get(base_topic) or {}).get("info") or {}
            answers = (_z2m_version(info.get("version")) or (0, 0)) >= SET_ANSWER_MIN_Z2M
            key = f"z2mt-{uuid.uuid4().hex[:10]}"
            waiter = {"event": threading.Event(), "result": None, "base": base_topic, "name": name, "scene": scene}
            (self._pending if answers else self._set_watch)[key] = waiter
        try:
            if answers:
                self.publish(f"{topic}/request/set", {**payload, "transaction": key})
                waiter["event"].wait(SET_TIMEOUT)
                result = waiter["result"]
                if result is None:
                    return {"ok": False, "error": NO_ANSWER}
                if result.get("status") != "ok":
                    return {"ok": False, "error": friendly_z2m_error(result.get("error"))}
                return {"ok": True}
            self.publish(f"{topic}/set", payload)
            waiter["event"].wait(SCENE_WATCH if scene else SET_WATCH)
            if waiter["result"]:
                return {"ok": False, "error": friendly_z2m_error(waiter["result"])}
            return {"ok": True} if waiter["event"].is_set() else {"ok": True, "unsure": True}
        finally:
            with self.lock:
                self._pending.pop(key, None)
                self._set_watch.pop(key, None)

    def _watch_set_error(self, base_topic: str, entry: dict) -> None:
        """A line of Zigbee2MQTT's log: "Publish 'set' 'state' to 'Hall' failed: ..." answers a command that waits."""
        if not self._set_watch or str(entry.get("level") or "").lower() != "error":
            return
        message = str(entry.get("message") or "")
        for waiter in self._set_watch.values():
            if waiter["base"] == base_topic and "'set'" in message and f"'{waiter['name']}'" in message:
                waiter["result"] = message.split("failed:", 1)[-1].strip(" '")[:300] or message[:300]
                waiter["event"].set()

    def _watch_set_scenes(self, base_topic: str) -> None:
        """A new group list: Zigbee2MQTT publishes it once it has dealt with a changed scene."""
        for waiter in self._set_watch.values():
            if waiter["base"] == base_topic and waiter["scene"]:
                waiter["event"].set()

    def _group_topic(self, base_topic: str, gid: str, name: str) -> str:
        # A name that is a number would be taken for another group's ID.
        return gid if name.isdigit() else name

    def set_group(self, base_topic: str, gid: str, raw: Any, confirm: bool = False) -> dict:
        """Switch a group, or set its brightness, colour or position."""
        values = clean_values(raw)
        with self.lock:
            name = self._group_name(base_topic, gid)
            if name is None:
                return _refused("That group is no longer in Zigbee2MQTT")
            if not values or not set(values) - {"transition"}:
                return _refused("That isn't something a group can be set to")
            if not self._group_ieees(base_topic, gid):
                return _refused("This group has no members")
            stop = self._guard(self._group_ieees(base_topic, gid), confirm)
        return stop or self._set(base_topic, self._group_topic(base_topic, gid, name), values)

    def group_scene(self, base_topic: str, gid: str, action: str, body: dict, confirm: bool = False) -> dict:
        """One of SCENE_ACTIONS for a group. "store" and "add" can also be for one member (body "ieee" and
        "endpoint"): its part in the group's scene, the other members keep theirs."""
        with self.lock:
            name = self._group_name(base_topic, gid)
            if name is None:
                return _refused("That group is no longer in Zigbee2MQTT")
            pairs = (self.group_endpoints.get(base_topic) or {}).get(gid) or []
            scenes = {s["id"]: s["name"] for s in (self.group_scene_ids.get(base_topic) or {}).get(gid) or []}
            if action not in SCENE_ACTIONS or not pairs:
                return _refused("This group has no members" if action in SCENE_ACTIONS else "Unknown action")
            number = body.get("id")
            if action in ("store", "add") and number is None:
                number = next((n for n in range(1, 256) if n not in scenes), None)
            if action != "remove_all":
                if not isinstance(number, int) or isinstance(number, bool) or not 0 <= number <= 255:
                    return _refused("A scene's number is between 0 and 255")
                if action in ("recall", "rename", "remove") and number not in scenes:
                    return _refused("That scene is no longer in the group")
            title = _text(body.get("name"), MAX_SCENE_NAME) or scenes.get(number)
            if action in ("store", "add", "rename") and not title:
                return _refused("Give the scene a name")
            values = clean_values(body.get("values") or {}) if action == "add" else {}
            if values is None or values.get("state") not in (None, "ON", "OFF"):
                return _refused("One of those values isn't valid")
            topic, endpoint, ieees = self._group_topic(base_topic, gid, name), None, [i for i, _ in pairs]
            one = body.get("ieee") if action in ("store", "add") else None
            if one:
                pair = next((p for p in pairs if p[0] == one and body.get("endpoint") in (None, p[1])), None)
                record = self.data["devices"].get(one)
                if pair is None or record is None:
                    return _refused("That device is not in the group")
                topic, ieees = record["friendly_name"], [one]
                endpoint = pair[1] if len(self.endpoint_io.get(one) or {}) > 1 else None
            stop = self._guard(ieees, confirm) if action != "rename" else None
        if stop:
            return stop
        scene: Any = {"ID": number, "name": title}
        if action == "add":
            scene |= {**values, **({"color": values["color"]["hex"]} if "color" in values else {})}
        if one:
            scene["group_id"] = int(gid)
        payload = {
            f"scene_{action}": scene
            if action in ("store", "add", "rename")
            else ""
            if action == "remove_all"
            else number
        }
        result = self._set(base_topic, topic, payload, endpoint, scene=action != "recall")
        return {**result, "scene": title, "id": number} if result["ok"] else result
