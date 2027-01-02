"""Two snapshots of a setup side by side: what is different between them.

Pure functions over the snapshots tracker_setups.py makes. A snapshot's content:

{"nets": {net: {"options": {path: text}, "groups": {id: {"name", "members": [[ieee, ep]], "options", "scenes": {id: name}}}}},
 "devices": {ieee: {"net", "name", "model", "options": {}, "bindings": {key: label}, "settings": {}}}}

Every difference is {"kind", "key", "old", "new"}; None on a side means it wasn't there, or had its default.
A setting only one snapshot has a value for is not a difference: the device had not reported it yet.
"""

from __future__ import annotations

from typing import Any

from z2m_config import diff as config_diff


def _values(kind: str, old: dict, new: dict, both: bool = False) -> list[dict]:
    keys = old.keys() & new.keys() if both else old.keys() | new.keys()
    return [
        {"kind": kind, "key": k, "old": old.get(k), "new": new.get(k)} for k in sorted(keys) if old.get(k) != new.get(k)
    ]


def _names(old: str | None, new: str | None) -> list[dict]:
    return [{"kind": "name", "key": "", "old": old, "new": new}] if old != new else []


def _device(old: dict, new: dict) -> list[dict]:
    bindings = [
        {"kind": "binding", "key": k, "old": old["bindings"].get(k), "new": new["bindings"].get(k)}
        for k in sorted(old["bindings"].keys() ^ new["bindings"].keys())
    ]
    return (
        _names(old["name"], new["name"])
        + _values("option", old["options"], new["options"])
        + bindings
        + _values("setting", old["settings"], new["settings"], both=True)
    )


def _group(old: dict, new: dict) -> list[dict]:
    was, now = [tuple(m) for m in old["members"]], [tuple(m) for m in new["members"]]
    members = [{"kind": "member", "key": i, "old": ep, "new": None} for i, ep in was if (i, ep) not in now]
    members += [{"kind": "member", "key": i, "old": None, "new": ep} for i, ep in now if (i, ep) not in was]
    return (
        _names(old["name"], new["name"])
        + members
        + _values("option", old["options"], new["options"])
        + _values("scene", old["scenes"], new["scenes"])
    )


def compare(old: dict, new: dict) -> dict[str, Any]:
    """{"nets": [...], "groups": [...], "devices": [...]}: what changed from old to new, each list by name.

    A device or group only one side has carries "only": "old" (it is gone) or "new". Only networks in both are
    compared: one that wasn't read at the time says nothing about its devices."""
    nets = [n for n in old["nets"] if n in new["nets"]]
    out: dict[str, Any] = {"nets": [], "groups": [], "devices": []}
    for net in nets:
        before, after = old["nets"][net], new["nets"][net]
        changes = [
            {"kind": "secret" if c["secret"] else "option", "key": c["path"], "old": c["old"], "new": c["new"]}
            for c in config_diff(before["options"], after["options"])
        ]
        if changes:
            out["nets"].append({"net": net, "changes": changes})
        for gid in before["groups"].keys() | after["groups"].keys():
            a, b = before["groups"].get(gid), after["groups"].get(gid)
            row = {"net": net, "id": gid, "name": (b or a)["name"], "only": None, "changes": []}
            if a and b:
                row["changes"] = _group(a, b)
            else:
                row["only"] = "old" if a else "new"
            if row["only"] or row["changes"]:
                out["groups"].append(row)
    for ieee in old["devices"].keys() | new["devices"].keys():
        a, b = old["devices"].get(ieee), new["devices"].get(ieee)
        if (b or a)["net"] not in nets:
            continue
        row = {"net": (b or a)["net"], "ieee": ieee, "name": (b or a)["name"] or ieee, "only": None, "changes": []}
        if a and b:
            row["changes"] = _device(a, b)
        else:
            row["only"] = "old" if a else "new"
        if row["only"] or row["changes"]:
            out["devices"].append(row)
    for key in ("groups", "devices"):
        out[key].sort(key=lambda r: (str(r["name"]).lower(), r.get("id") or r.get("ieee")))
    return out


def same(old: dict, new: dict) -> bool:
    return not any(compare(old, new).values()) and old["nets"].keys() == new["nets"].keys()
