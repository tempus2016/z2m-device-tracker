"""Which Zigbee2MQTT devices can control which lights, plugs and groups through a Zigbee binding.

A device can control another when one of its endpoints sends (output cluster) a control cluster
that an endpoint of the other accepts (input cluster). Pure functions: the tracker passes in its
records, each device's endpoint clusters and the network's groups.
"""

from __future__ import annotations

# The clusters a binding can carry from a switch or remote to what it controls, in display order.
CONTROL_CLUSTERS: dict[str, str] = {
    "genOnOff": "On/off",
    "genLevelCtrl": "Brightness",
    "lightingColorCtrl": "Colour",
    "closuresWindowCovering": "Cover",
}

# Zigbee cluster IDs by Zigbee2MQTT's cluster name, for a raw ZDO unbind (which takes the number). The
# clusters found in bindings: control, reporting to the coordinator and the usual sensors.
CLUSTER_IDS: dict[str, int] = {
    "genBasic": 0x0000,
    "genPowerCfg": 0x0001,
    "genDeviceTempCfg": 0x0002,
    "genIdentify": 0x0003,
    "genGroups": 0x0004,
    "genScenes": 0x0005,
    "genOnOff": 0x0006,
    "genOnOffSwitchCfg": 0x0007,
    "genLevelCtrl": 0x0008,
    "genAlarms": 0x0009,
    "genTime": 0x000A,
    "genAnalogInput": 0x000C,
    "genAnalogOutput": 0x000D,
    "genAnalogValue": 0x000E,
    "genBinaryInput": 0x000F,
    "genMultistateInput": 0x0012,
    "genMultistateOutput": 0x0013,
    "genMultistateValue": 0x0014,
    "genOta": 0x0019,
    "genPollCtrl": 0x0020,
    "closuresDoorLock": 0x0101,
    "closuresWindowCovering": 0x0102,
    "hvacThermostat": 0x0201,
    "hvacFanCtrl": 0x0202,
    "hvacUserInterfaceCfg": 0x0204,
    "lightingColorCtrl": 0x0300,
    "lightingBallastCfg": 0x0301,
    "msIlluminanceMeasurement": 0x0400,
    "msTemperatureMeasurement": 0x0402,
    "msPressureMeasurement": 0x0403,
    "msFlowMeasurement": 0x0404,
    "msRelativeHumidity": 0x0405,
    "msOccupancySensing": 0x0406,
    "msSoilMoisture": 0x0408,
    "msCO2": 0x040D,
    "pm25Measurement": 0x042A,
    "ssIasZone": 0x0500,
    "ssIasWd": 0x0502,
    "seMetering": 0x0702,
    "haElectricalMeasurement": 0x0B04,
    "haDiagnostic": 0x0B05,
    "touchlink": 0x1000,
}


def cluster_id(name: str) -> int | None:
    """A cluster's number from its Zigbee2MQTT name or a number Zigbee2MQTT printed for an unknown one."""
    if name in CLUSTER_IDS:
        return CLUSTER_IDS[name]
    text = str(name).strip().lower()
    try:
        value = int(text, 16) if text.startswith("0x") else int(text)
    except ValueError:
        return None
    return value if 0 <= value <= 0xFFFF else None


# Remotes that only work when bound to a group (Zigbee2MQTT definition.model).
GROUP_ONLY_SOURCES: frozenset[str] = frozenset({"E1524/E1810", "E1743", "E1766", "E1812"})

# Green Power proxy endpoint: never a source or a target.
GREEN_POWER_EP = "242"


def _usable(record: dict) -> bool:
    interview = record.get("interview_state")
    return (
        record.get("type") != "Coordinator"
        and record.get("status") == "active"
        and (not interview or interview == "SUCCESSFUL")
    )


def _ordered(clusters: set[str]) -> list[str]:
    return [c for c in CONTROL_CLUSTERS if c in clusters]


def _sources(eps: dict[str, dict]) -> list[str]:
    found = [ep for ep, info in eps.items() if ep != GREEN_POWER_EP and set(CONTROL_CLUSTERS) & info["out"]]
    return sorted(found, key=lambda e: (not e.isdigit(), int(e) if e.isdigit() else 0, e))


def _accepting(eps: dict[str, dict]) -> list[str]:
    found = [ep for ep, info in eps.items() if ep != GREEN_POWER_EP and set(CONTROL_CLUSTERS) & info["in"]]
    return sorted(found, key=lambda e: (not e.isdigit(), int(e) if e.isdigit() else 0, e))


def _group_accepts(members: list[tuple[str, str]], io: dict[str, dict]) -> set[str]:
    """The control clusters every member endpoint accepts; nothing when any member is unknown."""
    if not members:
        return set()
    shared = set(CONTROL_CLUSTERS)
    for ieee, ep in members:
        info = (io.get(ieee) or {}).get(str(ep))
        if info is None:
            return set()
        shared &= info["in"]
    return shared


def _bound_keys(record: dict) -> set[str]:
    return {b.get("key") for b in record.get("bindings") or [] if isinstance(b, dict)}


def _pair(from_ep: str, to_ep: str | None, ident: str, clusters: set[str], bound_keys: set[str]) -> dict:
    bound = [c for c in _ordered(clusters) if f"{from_ep}:{c}>{ident}" in bound_keys]
    return {
        "from_ep": from_ep,
        "to_ep": to_ep,
        "offer": [c for c in _ordered(clusters) if c not in bound],
        "bound": bound,
    }


def network_view(
    devices: list[dict],
    io: dict[str, dict],
    groups: dict[str, str],
    group_members: dict[str, list[tuple[str, str]]],
) -> dict[str, dict]:
    """ieee -> what that device can control, for every active non-coordinator device.

    devices: tracker records; targets only come from the source's own network (record "instance").
    io: ieee -> {ep: {"in": set, "out": set, "name": str | None}}.
    groups: gid -> friendly name; group_members: gid -> [(ieee, ep), ...] (one network's groups).
    """
    usable = [r for r in devices if _usable(r)]
    view: dict[str, dict] = {}
    for record in usable:
        ieee = record["ieee"]
        eps = io.get(ieee)
        group_only = record.get("model") in GROUP_ONLY_SOURCES
        entry: dict = {"sends": None, "group_only": group_only, "sources": [], "targets": []}
        view[ieee] = entry
        if not eps:
            continue
        sources = _sources(eps)
        entry["sends"] = bool(sources)
        entry["sources"] = [{"ep": ep, "name": eps[ep]["name"]} for ep in sources]
        if not sources:
            continue
        bound_keys = _bound_keys(record)
        group_targets = []
        for gid, name in groups.items():
            accepts = _group_accepts(group_members.get(gid) or [], io)
            pairs = []
            for from_ep in sources:
                clusters = eps[from_ep]["out"] & accepts
                if clusters:
                    pairs.append(_pair(from_ep, None, f"group:{gid}", clusters, bound_keys))
            if pairs:
                group_targets.append(({"target": f"group:{gid}", "kind": "group", "pairs": pairs}, str(name)))
        device_targets = []
        if not group_only:
            for other in usable:
                if other is record or other.get("instance") != record.get("instance"):
                    continue
                if other.get("power_source") == "Battery":
                    continue
                other_eps = io.get(other["ieee"]) or {}
                pairs = []
                for from_ep in sources:
                    for to_ep in _accepting(other_eps):
                        clusters = eps[from_ep]["out"] & other_eps[to_ep]["in"]
                        if clusters:
                            ident = f"{other['ieee']}/{to_ep}"
                            pairs.append(_pair(from_ep, to_ep, ident, clusters, bound_keys))
                if pairs:
                    target = {"target": other["ieee"], "kind": "device", "pairs": pairs}
                    device_targets.append((target, str(other.get("friendly_name") or other["ieee"])))
        entry["targets"] = [t for t, _ in sorted(group_targets, key=lambda x: x[1].lower())] + [
            t for t, _ in sorted(device_targets, key=lambda x: x[1].lower())
        ]
    return view


def can_bind(view: dict, target: str, from_ep: str, to_ep: str | None, clusters: list[str]) -> bool:
    """Whether the engine offers binding these clusters from from_ep to target (to_ep for a device)."""
    if not clusters:
        return False
    for entry in view.get("targets") or []:
        if entry["target"] != target:
            continue
        for pair in entry["pairs"]:
            if pair["from_ep"] == str(from_ep) and pair["to_ep"] == (None if to_ep is None else str(to_ep)):
                return set(clusters) <= set(pair["offer"])
    return False


def summary(view: dict) -> dict:
    """The small part of a device's view sent with every snapshot: the page fetches the targets when it needs them."""
    return {
        "sends": view["sends"],
        "group_only": view["group_only"],
        "sources": view["sources"],
        "can": sum(1 for t in view["targets"] if any(p["offer"] for p in t["pairs"])),
    }
