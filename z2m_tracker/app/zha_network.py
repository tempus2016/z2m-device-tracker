"""ZHA groups and bindings: reading them, and changing them with "Allow changes to ZHA" on.

Reading (zha/groups, and zha/devices/clusters for what each device sends and accepts) sends nothing to a
device and always runs. Changing needs the `zha_actions` setting (ZhaControl.allowed), checked here again.

What ZHA says about a change decides what may be claimed afterwards:

- A group member is added or removed in ZHA only once the device itself answered, so the group ZHA returns
  shows who did. Those who didn't are named in "failed".
- A bind or unbind is answered with success even when the device never replied: ZHA only writes the failure
  to its debug log, and has no command that lists a device's bindings. So Shepherd says "asked", never
  "done", and shows only the bindings it asked for itself (tracker_zha_network.py keeps them).

Errors are fixed texts, never what Home Assistant answered.
"""

from __future__ import annotations

import logging
import re
import threading
import time
from collections.abc import Callable
from typing import Any

from binding import CLUSTER_IDS

_LOGGER = logging.getLogger("z2m_tracker")

ZHA = "zha"
READ_EVERY = 300
RETRY_AFTER = 60
# What a device sends and accepts only changes when it is paired or interviewed again.
CLUSTERS_EVERY = 86400
# A device that doesn't answer is tried several times by ZHA before it gives up.
CHANGE_TIMEOUT = 90
MAX_MEMBERS = 100
MAX_NAME = 64
# ZHA's own limits for a group's number.
GROUP_IDS = range(0x0001, 0xFFF7 + 1)

IEEE_RE = re.compile(r"0x[0-9a-f]{16}")
CLUSTER_NAMES = {number: name for name, number in CLUSTER_IDS.items()}

NOT_ALLOWED = "Turn on Allow changes to ZHA in Settings first"
BUSY = "ZHA is still working on another change. Try again in a minute"
NO_ANSWER = "ZHA didn't finish in time, so it isn't known whether this was done. Check that the device is awake"
REFUSED = "ZHA refused this. Check that ZHA is running and that the device is still in it"

Member = tuple[str, int]


# ------------------------------------------------------------ ZHA's shapes


def zha_address(ieee: str) -> str:
    """ "0xaabbccddeeff0011" as ZHA's "aa:bb:cc:dd:ee:ff:00:11"."""
    digits = ieee[2:]
    return ":".join(digits[i : i + 2] for i in range(0, 16, 2))


def tracker_address(value: Any) -> str | None:
    """The other way round; None for anything that isn't an address."""
    if not isinstance(value, str):
        return None
    ieee = "0x" + value.strip().lower().replace(":", "")
    return ieee if value.count(":") == 7 and IEEE_RE.fullmatch(ieee) else None


def _member(item: Any) -> Member | None:
    """One {"endpoint_id", "device": {"ieee"}} of zha/groups or zha/devices/groupable."""
    if not isinstance(item, dict) or not isinstance(item.get("device"), dict):
        return None
    ieee, ep = tracker_address(item["device"].get("ieee")), item.get("endpoint_id")
    return (ieee, ep) if ieee and isinstance(ep, int) and not isinstance(ep, bool) else None


def group_members(group: Any) -> list[Member]:
    items = group.get("members") if isinstance(group, dict) else None
    return [m for m in map(_member, items if isinstance(items, list) else []) if m]


def group_entries(groups: Any) -> list[dict]:
    """zha/groups as Zigbee2MQTT's bridge/groups, which the groups code reads. ZHA lists no scenes."""
    return [
        {
            "id": g["group_id"],
            "friendly_name": g.get("name"),
            "members": [{"ieee_address": ieee, "endpoint": ep} for ieee, ep in group_members(g)],
        }
        for g in (groups if isinstance(groups, list) else [])
        if isinstance(g, dict) and isinstance(g.get("group_id"), int) and not isinstance(g["group_id"], bool)
    ]


def endpoint_io(clusters: Any) -> dict[str, dict]:
    """zha/devices/clusters as the binding engine's {endpoint: {"in", "out", "name"}}, with Zigbee2MQTT's
    cluster names (a cluster without one keeps its number)."""
    out: dict[str, dict] = {}
    for cluster in clusters if isinstance(clusters, list) else []:
        if not isinstance(cluster, dict):
            continue
        number, ep, side = cluster.get("id"), cluster.get("endpoint_id"), cluster.get("type")
        if not isinstance(number, int) or not isinstance(ep, int) or side not in ("in", "out"):
            continue
        info = out.setdefault(str(ep), {"in": set(), "out": set(), "name": None})
        info[side].add(CLUSTER_NAMES.get(number, f"0x{number:04x}"))
    return out


# ------------------------------------------------------------ what a request may ask


def clean_members(raw: Any) -> list[Member] | None:
    """[{"ieee", "endpoint"}] from a request, without doubles; None when anything in it is off."""
    if not isinstance(raw, list) or len(raw) > MAX_MEMBERS:
        return None
    out: list[Member] = []
    for item in raw:
        ieee, ep = (item.get("ieee"), item.get("endpoint")) if isinstance(item, dict) else (None, None)
        if not isinstance(ieee, str) or not IEEE_RE.fullmatch(ieee):
            return None
        if not isinstance(ep, int) or isinstance(ep, bool) or not 1 <= ep <= 254:
            return None
        if (ieee, ep) not in out:
            out.append((ieee, ep))
    return out


def clean_group_id(raw: Any) -> int | None:
    text = str(raw)
    return int(text) if re.fullmatch(r"[0-9]{1,5}", text) and int(text) in GROUP_IDS else None


def clean_name(raw: Any) -> str | None:
    """A group's name: one line of printable text."""
    name = " ".join(raw.split()) if isinstance(raw, str) else ""
    return name if name and len(name) <= MAX_NAME and name.isprintable() else None


def _as_zha(members: list[Member]) -> list[dict]:
    return [{"ieee": zha_address(ieee), "endpoint_id": ep} for ieee, ep in members]


def _refused(error: str, **extra: Any) -> dict:
    return {"ok": False, "refused": True, "error": error, **extra}


def _timed_out(err: Exception) -> bool:
    # websocket-client raises its own WebSocketTimeoutException.
    return isinstance(err, TimeoutError) or type(err).__name__.endswith("TimeoutException")


class ZhaNetwork:
    """`control` is the ZhaControl (the switch and the running source); `call` is HomeAssistant's _ws_call."""

    def __init__(self, tracker: Any, control: Any, call: Callable[..., list]) -> None:
        self.tracker = tracker
        self.control = control
        self.call = call
        self.busy = threading.Lock()
        self.read_at = 0.0
        self.clusters_at: dict[str, float] = {}

    # ------------------------------------------------------------ reading

    def read_due(self, now: float) -> bool:
        source = self.control.source
        return ZHA in self.tracker.base_topics and source is not None and source.online and now >= self.read_at

    def read(self) -> bool:
        """Read ZHA's groups, and the clusters of devices not read yet. False when ZHA didn't answer."""
        now = time.time()
        self.read_at = now + RETRY_AFTER
        try:
            self._read_groups()
            due = [i for i in self.tracker.zha_active() if now - self.clusters_at.get(i, 0) >= CLUSTERS_EVERY]
            self._read_clusters(due)
        except Exception as err:  # noqa: BLE001 - tried again at the next read
            _LOGGER.debug("Reading ZHA's groups failed: %s", type(err).__name__)
            return False
        self.read_at = now + READ_EVERY
        return True

    def _read_groups(self) -> None:
        groups = self.call([{"type": "zha/groups"}], timeout=30)[0]
        if isinstance(groups, list):
            self.tracker.apply_groups(ZHA, group_entries(groups))

    def _read_clusters(self, ieees: list[str]) -> None:
        """ZHA answers from what it stored at pairing: no device is asked."""
        if not ieees:
            return
        answers = self.call([{"type": "zha/devices/clusters", "ieee": zha_address(ieee)} for ieee in ieees], timeout=30)
        now = time.time()
        found = {ieee: endpoint_io(answer) for ieee, answer in zip(ieees, answers, strict=True)}
        self.clusters_at.update(dict.fromkeys(found, now))
        self.tracker.set_zha_endpoints(found)

    def groupable(self, gid: Any = None) -> dict:
        """Who can be in a group: [{"ieee", "endpoint", "name", "many", "member", "available"}], members of
        group `gid` first. ZHA leaves a device out while it is offline; a member that is offline is added."""
        number = None if gid in (None, "") else clean_group_id(gid)
        if gid not in (None, "") and number is None:
            return _refused("Unknown group")
        messages: list[dict] = [{"type": "zha/devices/groupable"}, {"type": "zha/groups"}]
        try:
            able, groups = self.call(messages, timeout=30)
        except Exception as err:  # noqa: BLE001 - the text is left out, see the top of this file
            _LOGGER.debug("Reading what ZHA can group failed: %s", type(err).__name__)
            return {"ok": False, "error": "ZHA didn't answer. Check that ZHA is running and try again"}
        members: list[Member] = []
        if number is not None:
            group = next((g for g in groups or [] if isinstance(g, dict) and g.get("group_id") == number), None)
            if group is None:
                return _refused("That group is no longer in ZHA")
            members = group_members(group)
        can = [m for m in map(_member, able or []) if m]
        pairs = list(dict.fromkeys(can + members))
        endpoints: dict[str, int] = {}
        for ieee, _ in pairs:
            endpoints[ieee] = endpoints.get(ieee, 0) + 1
        items = [
            {
                "ieee": ieee,
                "endpoint": ep,
                "name": self.tracker.zha_name(ieee),
                "many": endpoints[ieee] > 1,
                "member": (ieee, ep) in members,
                "available": (ieee, ep) in can,
            }
            for ieee, ep in pairs
        ]
        items.sort(key=lambda i: (not i["member"], i["name"].lower(), i["endpoint"]))
        return {"ok": True, "items": items}

    # ------------------------------------------------------------ changing

    def _change(self, ieees: list[str], confirm: bool, work: Callable[[], dict]) -> dict:
        """Run `work` when changes are allowed and none is running. A critical device, a lock or an alarm
        among `ieees` stops it once: the answer names them, and the page asks before it sends `confirm`."""
        if not self.control.allowed:
            return _refused(NOT_ALLOWED)
        if not self.busy.acquire(blocking=False):
            return _refused(BUSY)
        try:
            if not confirm:
                # A lock shows in its clusters: read those of a device not known yet first.
                self._read_clusters([i for i in ieees if i not in self.clusters_at])
                guarded = self.tracker.zha_needs_leave(ieees)
                if guarded:
                    return {"ok": False, "confirm": guarded, "error": f"Needs a confirmation: {', '.join(guarded)}"}
            return work()
        except Exception as err:  # noqa: BLE001 - the text is left out, see the top of this file
            _LOGGER.warning("A change in ZHA failed: %s", type(err).__name__)
            return {"ok": False, "error": NO_ANSWER if _timed_out(err) else REFUSED}
        finally:
            self.busy.release()

    def _groups_changed(self) -> None:
        try:
            self._read_groups()
        except Exception as err:  # noqa: BLE001 - the change is done; the next read shows it
            _LOGGER.debug("Reading ZHA's groups after a change failed: %s", type(err).__name__)
            self.read_at = 0.0

    def _names(self, members: list[Member]) -> list[str]:
        return list(dict.fromkeys(self.tracker.zha_name(ieee) for ieee, _ in members))

    def create_group(self, raw_name: Any, raw_members: Any, confirm: bool = False) -> dict:
        name, members = clean_name(raw_name), clean_members(raw_members)
        if name is None:
            return _refused(f"Give the group a name of 1 to {MAX_NAME} characters")
        if not members:
            return _refused("Pick at least one member")

        def work() -> dict:
            able, groups = self.call([{"type": "zha/devices/groupable"}, {"type": "zha/groups"}], timeout=30)
            if any(str(g.get("name")).lower() == name.lower() for g in groups or []):
                return _refused("ZHA already has a group with that name")
            missing = [m for m in members if m not in set(map(_member, able or []))]
            if missing:
                return _refused(f"Can't be in a group right now: {', '.join(self._names(missing))}")
            message = {"type": "zha/group/add", "group_name": name, "members": _as_zha(members)}
            made = self.call([message], timeout=CHANGE_TIMEOUT)[0]
            self._groups_changed()
            failed = [m for m in members if m not in group_members(made)]
            return {"ok": True, "group": name, "failed": self._names(failed)}

        return self._change([ieee for ieee, _ in members], confirm, work)

    def change_members(self, gid: Any, raw_add: Any, raw_remove: Any, confirm: bool = False) -> dict:
        number, add, remove = clean_group_id(gid), clean_members(raw_add or []), clean_members(raw_remove or [])
        if number is None or add is None or remove is None or set(add) & set(remove):
            return _refused("Unknown group or member")
        if not add and not remove:
            return _refused("Nothing to change")

        def work() -> dict:
            able, groups = self.call([{"type": "zha/devices/groupable"}, {"type": "zha/groups"}], timeout=30)
            group = next((g for g in groups or [] if g.get("group_id") == number), None)
            if group is None:
                return _refused("That group is no longer in ZHA")
            before = group_members(group)
            missing = [m for m in add if m not in set(map(_member, able or []))]
            if missing:
                return _refused(f"Can't be in a group right now: {', '.join(self._names(missing))}")
            wanted = (("add", [m for m in add if m not in before]), ("remove", [m for m in remove if m in before]))
            messages = [
                {"type": f"zha/group/members/{verb}", "group_id": number, "members": _as_zha(members)}
                for verb, members in wanted
                if members
            ]
            after = group_members(self.call(messages, timeout=CHANGE_TIMEOUT)[-1]) if messages else before
            self._groups_changed()
            self.tracker.forget_group_left(ZHA, str(number), {ieee for ieee, _ in remove})
            failed = [m for m in add if m not in after] + [m for m in remove if m in after]
            return {"ok": True, "group": str(group.get("name")), "failed": self._names(failed)}

        return self._change([ieee for ieee, _ in add + remove], confirm, work)

    def delete_group(self, gid: Any, confirm: bool = False) -> dict:
        """Take the members out, then delete the group. ZHA drops a group whether or not its members
        answered, so they go first: whoever is still in it then may go on answering to the group."""
        number = clean_group_id(gid)
        if number is None:
            return _refused("Unknown group")

        def work() -> dict:
            groups = self.call([{"type": "zha/groups"}], timeout=30)[0]
            group = next((g for g in groups or [] if g.get("group_id") == number), None)
            if group is None:
                self._groups_changed()
                return _refused("That group is no longer in ZHA")
            members, left = group_members(group), []
            if members:
                message = {"type": "zha/group/members/remove", "group_id": number, "members": _as_zha(members)}
                left = group_members(self.call([message], timeout=CHANGE_TIMEOUT)[0])
            rest = self.call([{"type": "zha/group/remove", "group_ids": [number]}], timeout=CHANGE_TIMEOUT)[0]
            self._groups_changed()
            if any(isinstance(g, dict) and g.get("group_id") == number for g in rest or []):
                return {"ok": False, "error": REFUSED}
            return {"ok": True, "group": str(group.get("name")), "failed": self._names(left)}

        return self._change(self.tracker.zha_group_ieees(str(number)), confirm, work)

    # ------------------------------------------------------------ bindings

    def bind(self, ieee: str, target: str, from_ep: str, clusters: list[str], confirm: bool = False) -> dict:
        """Ask for a binding the engine offers. To a device ZHA binds everything that matches, on every
        button; to a group, the clusters given from one button."""
        plan = self.tracker.zha_bind_plan(ieee, target, from_ep, clusters)
        if plan.get("error"):
            return _refused(plan["error"])

        def work() -> dict:
            if plan["group"] is None:
                listed = self.call([{"type": "zha/devices/bindable", "ieee": zha_address(ieee)}], timeout=30)[0]
                if target not in {tracker_address(d.get("ieee")) for d in listed or [] if isinstance(d, dict)}:
                    return _refused("ZHA says these two devices can't be bound")
            self.call([self._binding_message("bind", ieee, target, plan)], timeout=CHANGE_TIMEOUT)
            self.tracker.zha_bound(ieee, plan["bindings"])
            return {"ok": True, "asked": True}

        return self._change(plan["ieees"], confirm, work)

    def unbind(self, ieee: str, target: str, from_ep: str, confirm: bool = False) -> dict:
        """Ask to remove a binding Shepherd asked for. With the other device gone from ZHA there is nothing
        to ask with, so the binding only leaves the list ("forgotten")."""
        plan = self.tracker.zha_unbind_plan(ieee, target, from_ep)
        if plan.get("error"):
            return _refused(plan["error"])

        def work() -> dict:
            if not plan["gone"]:
                device = target.partition("/")[0]
                self.call([self._binding_message("unbind", ieee, device, plan)], timeout=CHANGE_TIMEOUT)
            self.tracker.zha_unbound(ieee, plan["bindings"], plan["gone"])
            return {"ok": True, "asked": not plan["gone"], "forgotten": plan["gone"]}

        return self._change(plan["ieees"], confirm, work)

    @staticmethod
    def _binding_message(verb: str, ieee: str, target: str, plan: dict) -> dict:
        source = {"source_ieee": zha_address(ieee)}
        if plan["group"] is None:
            return {"type": f"zha/devices/{verb}", **source, "target_ieee": zha_address(target)}
        bindings = [
            {"name": b["cluster"], "type": "out", "id": CLUSTER_IDS[b["cluster"]], "endpoint_id": int(b["ep"])}
            for b in plan["bindings"]
        ]
        return {"type": f"zha/groups/{verb}", **source, "group_id": plan["group"], "bindings": bindings}
