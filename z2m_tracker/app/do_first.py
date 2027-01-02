"""Do these first: the few actions that clear the most problems on Health.

Pure functions over the current issue list: no I/O, no clock.

Which issues count
------------------
Problems are counted as Health's status card and tab badge count them: one per row. A device is one
row whatever number of warnings it has, a network or group issue is one row, and the devices folded
behind an offline router or into a power loss are part of that row. Kind `update` is not on Health
(pending firmware lives under Upkeep), and a row with nothing but things worth a look is not a problem.
An action's `fixes` is the number of rows whose every warning it clears.

Actions (one per shared fix, in this order, so an issue belongs to one action only)
-----------------------------------------------------------------------------------
1. network: a network that is down, with the offline/silent/late issues of the devices on it.
2. router: an offline router with the devices behind it (the grouping health.group_router_outages made).
3. power: a likely power loss in one area (health.group_power_loss) with the devices folded into it.
4. batteries / charge: low or running-down batteries of one battery type; rechargeable devices are
   one "charge" action. The battery type and stock come from the caller.
5. update: devices that run a firmware the user noted as faulty and have an update waiting.

Which actions are shown
-----------------------
- Fewer than MIN_ISSUES problems: none, the list is short enough.
- An action must clear MIN_FIXES problems or more, or hold an issue as severe as the worst one. Two
  issues can be equally severe (two devices offline), so the test is the rank and not which of them
  comes first in the list: a router that is down is listed whether or not a lone offline device is too.
- Ranked by problems cleared, then by how severe the worst issue in it is; at most MAX_ACTIONS.
- A plan of one action that clears one problem is not shown: it adds nothing.

Groups
------
`group_of(kind)` puts every issue kind in one cause group for the list under the card; a kind
nobody listed lands in "other".
"""

from __future__ import annotations

from typing import Any

MIN_ISSUES = 4
MIN_FIXES = 2
MAX_ACTIONS = 3
MAX_NAMES = 3

GROUP_ORDER = ("offline", "signal", "batteries", "readings", "updates", "settings", "tidy", "other")
_GROUP_KINDS = {
    "offline": (
        "offline silent late unidentified network_offline receiver_offline replacement_silent "
        "group_member_offline group_missed adapter_restarts adapter_dropping adapter_wifi flapping availability_mismatch reliability_goal"
    ),
    "signal": (
        "weak_signal signal_drop lqi_stuck signal_dip single_receiver receiver_full zwave_dropped "
        "router_hopping router_filling slow_router slow_commands missed_commands single_point ghost_router router_missing "
        "reconnects thread_split thread_mesh_pieces thread_single_border_router"
    ),
    "batteries": "battery_low battery_soon battery_drain",
    "readings": (
        "frozen stuck_measurement impossible_reading sensor_disagree odd_behaviour payload_changed chatty reboots "
        "left_open motion_blind cold_storage appliance_power stand_in"
    ),
    "updates": "update firmware_note upgrade_worse custom_code",
    "settings": (
        "channel_overlap coordinator_backup coordinator_hot z2m_memory reporting_config settings_drift last_seen_off "
        "pairing_open maintenance_due warranty_ending community_avoid"
    ),
    "tidy": "naming stale_retained retained_command binding_lost binding_removed_target replacement broken_automation",
}
KIND_GROUP = {kind: group for group, kinds in _GROUP_KINDS.items() for kind in kinds.split()}

_DOWN_KINDS = frozenset({"offline", "silent", "late"})
_BATTERY_KINDS = frozenset({"battery_low", "battery_soon"})
# Lower is worse. Kinds not listed rank after these.
_KIND_RANK = {"network_offline": 0, "offline": 1, "silent": 1, "unidentified": 1, "battery_low": 2}


def group_of(kind: Any) -> str:
    return KIND_GROUP.get(str(kind), "other")


def _rank(issue: dict) -> tuple:
    """Sort key, worst first: warnings, then critical devices, then the kinds that mean "stopped working"."""
    return (
        0 if issue.get("severity") == "warning" else 1,
        0 if issue.get("critical") else 1,
        _KIND_RANK.get(issue.get("kind"), 3),
    )


def _names(issues: list[dict]) -> list[str]:
    seen: list[str] = []
    for issue in issues:
        name = str(issue.get("name") or issue.get("ieee") or "")
        if name and name not in seen:
            seen.append(name)
    return seen


def _text(names: list[str]) -> str:
    shown = names[:MAX_NAMES]
    more = len(names) - len(shown)
    if more:
        return f"{', '.join(shown)} and {more} more"
    return " and ".join([", ".join(shown[:-1]), shown[-1]]) if len(shown) > 1 else "".join(shown)


def _s(n: int) -> str:
    return "" if n == 1 else "s"


def _action(
    kind: str,
    ident: str,
    title: str,
    why: str,
    issues: list[dict],
    target: dict,
    named: list[dict] | None = None,
    **params: Any,
) -> dict:
    """One action. `named` is the issues whose names the page lists, when not all of `issues`."""
    names = _names(issues if named is None else named)
    return {
        "id": f"{kind}:{ident}",
        "kind": kind,
        "title": title,
        "why": why,
        "params": {**params, "names": names[:MAX_NAMES], "more": max(0, len(names) - MAX_NAMES)},
        "fixes": len(issues),
        "keys": [i["key"] for i in issues],
        "target": target,
        "_rank": min(_rank(i) for i in issues),
    }


def _candidates(issues: list[dict], batteries: dict[str, dict]) -> list[dict]:
    out: list[dict] = []
    taken: set[str] = set()

    def free(items: list[dict]) -> list[dict]:
        return [i for i in items if i["key"] not in taken]

    def take(action: dict) -> None:
        taken.update(action["keys"])
        out.append(action)

    # 1. A network that is down, and everything on it that went quiet.
    for lead in issues:
        if lead.get("kind") != "network_offline":
            continue
        net = lead.get("instance")
        rest = free([i for i in issues if i is not lead and i.get("instance") == net and i.get("kind") in _DOWN_KINDS])
        n = len(rest)
        name = str(lead.get("name") or net or "")
        why = (
            f"{n} device{_s(n)} on it {'is' if n == 1 else 'are'} offline too. Start it and they come back."
            if n
            else "Nothing on this network is heard until it is back."
        )
        take(
            _action(
                "network",
                str(net),
                f"Get the {name} network back online",
                why,
                [lead, *rest],
                {"view": "network/coordinator", "net": net},
                network=name,
                n=n,
            )
        )

    # 2 and 3. Router outages and power losses, as health.py grouped them.
    behind: dict[str, list[dict]] = {}
    for issue in issues:
        if issue.get("behind"):
            behind.setdefault(str(issue["behind"]), []).append(issue)
    for lead in issues:
        if lead.get("kind") != "offline" or lead["key"] in taken or lead.get("behind"):
            continue
        kids = free([i for i in behind.get(str(lead.get("ieee")), []) if i.get("kind") == "offline"])
        n = len(kids)
        if lead.get("power_area"):
            area = str(lead["power_area"])
            take(
                _action(
                    "power",
                    area,
                    f"Check the power in {area}",
                    f"{n + 1} mains devices there went offline together: {_text(_names([lead, *kids]))}.",
                    [lead, *kids],
                    {"ieee": lead.get("ieee")},
                    area=area,
                    n=n + 1,
                )
            )
        elif lead.get("devices") and kids:
            name = str(lead.get("name") or lead.get("ieee"))
            take(
                _action(
                    "router",
                    str(lead.get("ieee")),
                    f"Get {name} back on",
                    f"{n} device{_s(n)} connect{'s' if n == 1 else ''} through it and "
                    f"{'is' if n == 1 else 'are'} offline too: {_text(_names(kids))}. Check its power first.",
                    [lead, *kids],
                    {"view": "network/map", "net": lead.get("instance"), "ieee": lead.get("ieee")},
                    # The page says "N devices connect through it: names": the router is not one of them.
                    named=kids,
                    name=name,
                    n=n,
                )
            )

    # 4. Batteries of one type; rechargeable devices are charged, not changed.
    by_type: dict[tuple[bool, str], list[dict]] = {}
    for issue in free([i for i in issues if i.get("kind") in _BATTERY_KINDS]):
        info = batteries.get(str(issue.get("ieee"))) or {}
        key = (bool(info.get("rechargeable")), "" if info.get("rechargeable") else str(info.get("type") or ""))
        by_type.setdefault(key, []).append(issue)
    for (rechargeable, btype), group in by_type.items():
        devices = len({i.get("ieee") for i in group})
        names = _text(_names(group))
        if rechargeable:
            take(
                _action(
                    "charge",
                    "rechargeable",
                    f"Charge {devices} device{_s(devices)}",
                    f"{names}.",
                    group,
                    {"view": "upkeep/batteries"},
                    n=devices,
                )
            )
            continue
        count = sum(
            int((batteries.get(str(ieee)) or {}).get("quantity") or 1) for ieee in {i.get("ieee") for i in group}
        )
        stock = next(
            (
                (batteries.get(str(i.get("ieee"))) or {}).get("stock")
                for i in group
                if (batteries.get(str(i.get("ieee"))) or {}).get("stock") is not None
            ),
            None,
        )
        why = f"{names}."
        if btype and stock is not None:
            why += f" You have {stock} in stock."
        take(
            _action(
                "batteries",
                btype or "unknown",
                f"Change {count} batter{'y' if count == 1 else 'ies'}" + (f" ({btype})" if btype else ""),
                why,
                group,
                {"view": "upkeep/batteries"},
                n=count,
                type=btype,
                stock=stock if btype else None,
            )
        )

    # 5. A firmware the user noted as faulty, on devices with an update waiting.
    waiting = {i.get("ieee") for i in issues if i.get("kind") == "update"}
    noted = free([i for i in issues if i.get("kind") == "firmware_note" and i.get("ieee") in waiting])
    if noted:
        n = len({i.get("ieee") for i in noted})
        first = _names(noted)[0]
        take(
            _action(
                "update",
                "noted",
                f"Update {first}" if n == 1 else f"Update {n} devices",
                (
                    "It runs a firmware you noted a fault on, and an update is waiting."
                    if n == 1
                    else f"They run a firmware you noted a fault on, and updates are waiting: {_text(_names(noted))}."
                ),
                noted,
                {"view": "upkeep/updates"},
                n=n,
                name=first,
            )
        )
    return out


def _rows(issues: list[dict]) -> dict[str, set[str]]:
    """Health's problem rows, as the status card and the tab badge count them: row -> its warning keys.

    One row per device (its other problems fold under "+N more"), one per network or group issue.
    Devices folded behind an offline router or into a power loss are inside that row, not rows of
    their own. Pending updates are not on Health. A row with no warning is not a problem.
    """
    keys = {i["key"] for i in issues}
    rows: dict[str, set[str]] = {}
    for issue in issues:
        if issue.get("kind") == "update" or (issue.get("behind") and f"{issue['kind']}:{issue['behind']}" in keys):
            continue
        ieee = str(issue.get("ieee"))
        row = issue["key"] if ieee.startswith(("network:", "group:")) else ieee
        found = rows.setdefault(row, set())
        if issue.get("severity") == "warning":
            found.add(issue["key"])
    return {row: found for row, found in rows.items() if found}


def build(issues: list[dict] | None, batteries: dict[str, dict] | None = None) -> dict | None:
    """The "Do these first" block for the snapshot, or None when there is nothing to lead with.

    `batteries` maps a device's ieee to {"type", "quantity", "rechargeable", "stock"} for the devices
    with a battery issue; `stock` is None when that type's stock was never entered.
    Returns {"actions": [...], "total": problem rows on Health, "cleared": rows the actions clear}.
    An action's `fixes` is in the same unit: the rows whose every warning it clears.
    """
    every = [i for i in issues or [] if isinstance(i, dict) and i.get("key")]
    rows = _rows(every)
    if len(rows) < MIN_ISSUES:
        return None
    worst = min(_rank(i) for i in every if i.get("kind") != "update")
    # The update action needs to know which devices have an update waiting, so it gets the full list.
    found = _candidates(every, batteries or {})
    for action in found:
        cleared = set(action["keys"])
        action["fixes"] = sum(1 for warnings in rows.values() if warnings <= cleared)
    found = [a for a in found if a["fixes"] >= MIN_FIXES or (a["fixes"] and a["_rank"] <= worst)]
    found.sort(key=lambda a: (-a["fixes"], a["_rank"], -len(a["keys"]), a["id"]))
    actions = found[:MAX_ACTIONS]
    # One action that clears one problem adds nothing to the list below it.
    if not actions or (len(actions) == 1 and actions[0]["fixes"] < MIN_FIXES):
        return None
    for action in actions:
        del action["_rank"]
    return {"actions": actions, "total": len(rows), "cleared": sum(a["fixes"] for a in actions)}
