"""Zigbee2MQTT groups that are out of step with the device list, for Network > Groups.

Only what Zigbee2MQTT already publishes is compared (bridge/groups and bridge/devices): nothing is
sent to a device to find out. That rules two comparisons out:

- A group's scene that is missing on one member. A group's `scenes` is the union of its members'
  scenes for that group, and a device endpoint's `scenes` lists only its own scenes (group 0), so
  the published lists can't say which member lacks a group scene.
- A scene left on a device for a group that is gone. Device scene entries carry `id` and `name`
  only, no group ID.

A device's own group table is not published either (it takes a genGroups read per device).

Pure functions: the tracker passes in one network's groups, records and endpoint clusters.
"""

from __future__ import annotations

SCENES_CLUSTER = "genScenes"

# Finding kinds, in display order.
KINDS = ("member_gone", "member_no_scenes", "binding_group_gone", "group_empty")


def _group_name(names: dict[str, str], gid: str) -> str:
    return names.get(gid) or f"Group {gid}"


def gone_members(
    names: dict[str, str], members: dict[str, list[tuple[str, int | None]]], devices: dict[str, dict]
) -> list[dict]:
    """A group member that is not an active device in the same network's device list any more.

    members: gid -> [(ieee, endpoint), ...]; devices: ieee -> tracker record ("status", "name")."""
    out = []
    for gid, entries in members.items():
        seen: set[str] = set()
        for ieee, ep in entries:
            record = devices.get(ieee)
            if ieee in seen or (record is not None and record.get("status") == "active"):
                continue
            seen.add(ieee)
            out.append(
                {
                    "kind": "member_gone",
                    "group": gid,
                    "group_name": _group_name(names, gid),
                    "ieee": ieee,
                    "name": (record or {}).get("name") or ieee,
                    "endpoint": ep,
                    "action": "remove_member",
                }
            )
    return out


def members_without_scenes(
    names: dict[str, str],
    members: dict[str, list[tuple[str, int | None]]],
    scenes: dict[str, list[str]],
    devices: dict[str, dict],
    io: dict[str, dict],
) -> list[dict]:
    """A member endpoint that has no Scenes cluster, in a group that has scenes: recalling a scene skips it.

    Only said for an active member whose endpoint clusters Zigbee2MQTT published; an endpoint with no
    cluster list says nothing. scenes: gid -> scene names; io: ieee -> {ep: {"in": set, ...}}."""
    out = []
    for gid, entries in members.items():
        if not scenes.get(gid):
            continue
        for ieee, ep in entries:
            record = devices.get(ieee)
            if record is None or record.get("status") != "active" or ep is None:
                continue
            info = (io.get(ieee) or {}).get(str(ep))
            if not info or not info.get("in") or SCENES_CLUSTER in info["in"]:
                continue
            out.append(
                {
                    "kind": "member_no_scenes",
                    "group": gid,
                    "group_name": _group_name(names, gid),
                    "ieee": ieee,
                    "name": record.get("name") or ieee,
                    "endpoint": ep,
                    "scenes": list(scenes[gid])[:6],
                    "action": None,
                }
            )
    return out


def bindings_to_missing_groups(names: dict[str, str], devices: dict[str, dict]) -> list[dict]:
    """A binding whose target is a group ID that Zigbee2MQTT no longer lists.

    Reads the bindings the tracker already parsed: the current ones and the lost ones (Zigbee2MQTT
    drops a binding from its list once the target group is deleted, though the device keeps it).
    Bindings to removed devices are a separate finding (removed_target_bindings) and aren't read here."""
    out = []
    for ieee, record in devices.items():
        if record.get("status") != "active":
            continue
        seen: set[str] = set()
        for source in ("bindings", "lost_bindings"):
            for binding in record.get(source) or []:
                target = binding.get("target") if isinstance(binding, dict) else None
                if not isinstance(target, str) or not target.startswith("group:"):
                    continue
                gid = target.split(":", 1)[1]
                if gid in names or gid in seen:
                    continue
                seen.add(gid)
                out.append(
                    {
                        "kind": "binding_group_gone",
                        "group": gid,
                        "group_name": f"Group {gid}",
                        "ieee": ieee,
                        "name": record.get("name") or ieee,
                        "endpoint": None,
                        "action": None,
                    }
                )
    return out


def empty_groups(names: dict[str, str], members: dict[str, list[tuple[str, int | None]]]) -> list[dict]:
    """A group with no members: switching it does nothing."""
    return [
        {
            "kind": "group_empty",
            "group": gid,
            "group_name": _group_name(names, gid),
            "ieee": None,
            "name": None,
            "endpoint": None,
            "action": None,
        }
        for gid in names
        if not members.get(gid)
    ]


def audit(
    names: dict[str, str],
    members: dict[str, list[tuple[str, int | None]]],
    scenes: dict[str, list[str]],
    devices: dict[str, dict],
    io: dict[str, dict],
) -> dict:
    """Every finding for one network, plus the counts for "2 of 14 group members".

    total: devices in groups, counted once per group; members: how many of those have a finding."""
    found = (
        gone_members(names, members, devices)
        + members_without_scenes(names, members, scenes, devices, io)
        + bindings_to_missing_groups(names, devices)
        + empty_groups(names, members)
    )
    found.sort(key=lambda f: (KINDS.index(f["kind"]), f["group_name"].lower(), (f["name"] or "").lower()))
    about_members = {(f["group"], f["ieee"]) for f in found if f["kind"] in ("member_gone", "member_no_scenes")}
    pairs = {(gid, ieee) for gid, entries in members.items() for ieee, _ in entries}
    return {"findings": found, "members": len(about_members), "total": len(pairs)}
