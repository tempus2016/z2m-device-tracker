"""The Thread side of Matter: which Thread network each Matter device is on, the border routers, and
the two things people trip over (devices split over two networks, one border router for a network).

Pure functions over three answers from Home Assistant's websocket, all read-only:

- `matter/network_topology` (the Matter integration, already read by matter.py). Each node has
  `kind` ("matter", "border_router", "thread_unknown", "wifi_ap"), `network_type` ("thread", "wifi",
  "ethernet", "unknown") and, on Thread, `ext_pan_id`, `network_name`, `ext_address`; a border router
  node also has `host_name`, `vendor_name`, `model_name`.
- `thread/list_datasets` (the Thread integration): {"datasets": [{"extended_pan_id", "network_name",
  "channel", "preferred", ...}]}. The only place the channel comes from.
- `thread/discover_routers` (the Thread integration): a subscription whose events are
  {"type": "router_discovered", "key": <extended address>, "data": {"instance_name", "vendor_name",
  "model_name", "network_name", "extended_pan_id", "extended_address", "unconfigured", ...}} and
  {"type": "router_removed", "key": ...}. This is the list Home Assistant shows under Thread.

Nothing is guessed: a Matter device the topology doesn't place on a Thread network (Wi-Fi, Ethernet,
or a node that reports no Thread diagnostics) is listed under "no_link_data".
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

_LOGGER = logging.getLogger(__name__)

MATTER_INSTANCE = "matter"
# The Thread integration answered / isn't loaded / gave an error. None: not asked yet.
OK = "ok"
MISSING = "missing"
ERROR = "error"
# How often the Thread integration is asked, and how long one router discovery listens.
REFRESH_SECONDS = 300
DISCOVER_SECONDS = 4


def norm_hex(value: Any) -> str | None:
    """A hex id (extended PAN id, extended address) in one spelling: lower case, no 0x, no colons."""
    if isinstance(value, int) and not isinstance(value, bool):
        return f"{value:016x}"
    if not isinstance(value, str):
        return None
    text = value.strip().lower().replace(":", "").replace("-", "")
    if text.startswith("0x"):
        text = text[2:]
    return text if text and all(c in "0123456789abcdef" for c in text) else None


# Thread reports link quality as 0-3 (3 best); the map and its advice use Zigbee's 0-255 LQI. Fixed
# points: quality 1 (2-10 dB margin) stays under the weak limit of 50, 2 counts as good (100 and
# up), 3 is the best. A value above 3 is already on the 0-255 scale and passes through.
THREAD_LQI = {0: 0, 1: 40, 2: 120, 3: 255}


def thread_lqi(value: Any) -> int | None:
    """A link quality from the Matter topology on the 0-255 LQI scale; None when there is none."""
    if not isinstance(value, int) or isinstance(value, bool):
        return None
    return THREAD_LQI.get(value, value)


def _text(value: Any) -> str | None:
    return value.strip() if isinstance(value, str) and value.strip() else None


def _nodes(topology: Any) -> list[dict]:
    nodes = topology.get("nodes") if isinstance(topology, dict) else None
    return [n for n in nodes or [] if isinstance(n, dict)]


def dataset_index(datasets: Any) -> dict[str, dict]:
    """thread/list_datasets by extended PAN id. The preferred dataset wins when two share one."""
    rows = datasets.get("datasets") if isinstance(datasets, dict) else datasets
    out: dict[str, dict] = {}
    for row in rows if isinstance(rows, list) else []:
        xpan = norm_hex(row.get("extended_pan_id")) if isinstance(row, dict) else None
        if xpan and (xpan not in out or row.get("preferred")):
            out[xpan] = row
    return out


def apply_router_event(routers: dict[str, dict], event: Any) -> None:
    """One thread/discover_routers event into `routers` ({extended address: {"data", "seen"}})."""
    if not isinstance(event, dict):
        return
    key = norm_hex(event.get("key"))
    if not key:
        return
    if event.get("type") == "router_discovered" and isinstance(event.get("data"), dict):
        routers[key] = {"data": event["data"], "seen": True}
    elif event.get("type") == "router_removed" and key in routers:
        routers[key]["seen"] = False


def border_routers(topology: Any, routers: dict[str, dict] | None, keys: dict[int, str]) -> list[dict]:
    """The border routers, from Home Assistant's router discovery and the topology's border router
    nodes, one row each (matched by extended address).

    `routers` is None when the Thread integration gave no list. "online": True when the discovery
    sees it now or the topology says it is available, False when it was seen earlier and no longer
    is, None when nothing says either way. "ieee" is set when the border router is also a tracked
    Matter device."""
    rows: dict[str, dict] = {}
    for key, item in (routers or {}).items():
        data = item.get("data") or {}
        rows[key] = {
            "id": key,
            "name": _text(data.get("instance_name")),
            "vendor": _text(data.get("vendor_name")),
            "model": _text(data.get("model_name")),
            "network": norm_hex(data.get("extended_pan_id")),
            "network_name": _text(data.get("network_name")),
            "online": bool(item.get("seen")),
            "unconfigured": data.get("unconfigured") is True,
            "ieee": None,
        }
    tracked: dict[str, str] = {}
    for node in _nodes(topology):
        ext = norm_hex(node.get("ext_address"))
        if node.get("kind") == "matter":
            if ext and node.get("node_id") in keys:
                tracked[ext] = keys[node["node_id"]]
            continue
        if node.get("kind") != "border_router":
            continue
        key = ext or f"node:{node.get('id')}"
        row = rows.setdefault(
            key,
            {
                "id": key,
                "name": None,
                "vendor": None,
                "model": None,
                "network": None,
                "network_name": None,
                "online": None,
                "unconfigured": False,
                "ieee": None,
            },
        )
        # The topology's host name is already a display label; the discovery's is an mDNS instance.
        row["name"] = _text(node.get("host_name")) or row["name"]
        row["vendor"] = row["vendor"] or _text(node.get("vendor_name"))
        row["model"] = row["model"] or _text(node.get("model_name"))
        row["network"] = row["network"] or norm_hex(node.get("ext_pan_id"))
        row["network_name"] = row["network_name"] or _text(node.get("network_name"))
        if row["online"] is None and isinstance(node.get("available"), bool):
            row["online"] = node["available"]
    for key, row in rows.items():
        row["ieee"] = tracked.get(key)
        row["name"] = row["name"] or row["model"] or row["vendor"]
    return sorted(rows.values(), key=lambda r: (r["network_name"] or "", r["name"] or "", r["id"]))


def router_links(topology: Any, keys: dict[int, str], brs: list[dict]) -> list[dict]:
    """The Thread links between a tracked Matter device and a border router, for the Matter map.

    The network map from matter.py only keeps links between two tracked devices, so a Thread
    device that talks straight to its border router has no line there. "router" is the id of the
    border router's row in `brs`; "lqi" is the better of the two directions, None when neither."""
    device_of: dict[str, str] = {}
    router_of: dict[str, str] = {}
    row_ids = {r["id"] for r in brs}
    for node in _nodes(topology):
        nid = str(node.get("id"))
        if node.get("kind") == "matter" and node.get("node_id") in keys:
            device_of[nid] = keys[node["node_id"]]
        elif node.get("kind") == "border_router":
            key = norm_hex(node.get("ext_address")) or f"node:{node.get('id')}"
            if key in row_ids:
                router_of[nid] = key
    best: dict[tuple[str, str], int | None] = {}
    connections = topology.get("connections") if isinstance(topology, dict) else None
    for c in connections if isinstance(connections, list) else []:
        if not isinstance(c, dict) or c.get("network") != "thread":
            continue
        a, b = str(c.get("source")), str(c.get("target"))
        if a in router_of:
            a, b = b, a
        if a not in device_of or b not in router_of:
            continue
        q = [
            thread_lqi(x.get("lqi"))
            for x in (c.get("source_to_target"), c.get("target_to_source"))
            if isinstance(x, dict)
        ]
        q = [x for x in q if x is not None]
        pair = (device_of[a], router_of[b])
        lqi = max(q) if q else None
        if pair not in best or (lqi is not None and (best[pair] is None or lqi > best[pair])):
            best[pair] = lqi
    return [{"ieee": ieee, "router": router, "lqi": lqi} for (ieee, router), lqi in sorted(best.items())]


# Topology roles that route (a router-eligible end device only once promoted, so it isn't counted).
ROUTER_ROLES = frozenset({"router", "leader"})


def mesh_parts(topology: Any, keys: dict[int, str], xpan: str) -> list[dict]:
    """The pieces one Thread network's mesh is in, from the topology's Thread links.

    Nodes on the network (tracked Matter devices, border routers, and Thread nodes from another
    fabric, which still route) are grouped by the links between them. A node with no Thread link at
    all reports nothing, so it is left out rather than taken as cut off. Only pieces holding a router
    or a border router count. Two or more such pieces mean the mesh may be split: the Matter server's
    reports can be stale, so the check says "may". Each piece: "devices" (tracker keys), "border_routers"
    (names), "routers" (how many routers or border routers). Empty when it is in one piece."""
    members: dict[str, dict] = {}
    for node in _nodes(topology):
        nid, kind = str(node.get("id")), node.get("kind")
        on_net = norm_hex(node.get("ext_pan_id")) == xpan
        if kind == "matter" and node.get("node_id") in keys and on_net and node.get("network_type") == "thread":
            members[nid] = {"key": keys[node["node_id"]], "router": node.get("role") in ROUTER_ROLES, "br": None}
        elif kind == "border_router" and on_net:
            members[nid] = {
                "key": None,
                "router": True,
                "br": _text(node.get("host_name")) or _text(node.get("model_name")) or "",
            }
        elif kind == "thread_unknown" and (on_net or not node.get("ext_pan_id")):
            members[nid] = {"key": None, "router": node.get("role") in ROUTER_ROLES, "br": None}
    links: dict[str, set[str]] = {}
    connections = topology.get("connections") if isinstance(topology, dict) else None
    for c in connections if isinstance(connections, list) else []:
        if not isinstance(c, dict) or c.get("network") != "thread":
            continue
        a, b = str(c.get("source")), str(c.get("target"))
        if a in members and b in members and a != b:
            links.setdefault(a, set()).add(b)
            links.setdefault(b, set()).add(a)
    seen: set[str] = set()
    parts = []
    for start in sorted(links):
        if start in seen:
            continue
        group, todo = set(), [start]
        while todo:
            nid = todo.pop()
            if nid in group:
                continue
            group.add(nid)
            todo.extend(links.get(nid, ()) - group)
        seen |= group
        routers = sum(1 for nid in group if members[nid]["router"])
        if routers:
            parts.append(
                {
                    "devices": sorted(members[n]["key"] for n in group if members[n]["key"]),
                    "border_routers": sorted(members[n]["br"] for n in group if members[n]["br"] is not None),
                    "routers": routers,
                }
            )
    if len(parts) < 2:
        return []
    return sorted(parts, key=lambda p: (not p["border_routers"], -len(p["devices"]), p["devices"]))


def build_view(
    topology: Any,
    keys: dict[int, str],
    datasets: Any = None,
    routers: dict[str, dict] | None = None,
    integration: str | None = None,
) -> dict:
    """Everything the Thread card and the two checks need.

    `keys` is {Matter node id: tracker key} for every tracked Matter device."""
    known = dataset_index(datasets)
    placed: dict[str, list[str]] = {}
    names: dict[str, str] = {}
    no_link: list[dict] = []
    seen_nodes: set[int] = set()
    for node in _nodes(topology):
        if node.get("kind") != "matter" or node.get("node_id") not in keys:
            continue
        key = keys[node["node_id"]]
        seen_nodes.add(node["node_id"])
        kind = node.get("network_type")
        xpan = norm_hex(node.get("ext_pan_id")) if kind == "thread" else None
        if xpan:
            placed.setdefault(xpan, []).append(key)
            if _text(node.get("network_name")):
                names.setdefault(xpan, _text(node.get("network_name")))
        else:
            # On Thread but without a network id: it reports no Thread diagnostics.
            no_link.append({"ieee": key, "reason": kind if kind in ("wifi", "ethernet") else "none"})
    no_link.extend({"ieee": key, "reason": "none"} for node, key in sorted(keys.items()) if node not in seen_nodes)
    brs = border_routers(topology, routers, keys)
    for row in brs:
        if row["network"] and row["network_name"]:
            names.setdefault(row["network"], row["network_name"])
    networks = []
    for xpan in sorted(set(placed) | {r["network"] for r in brs if r["network"] and not r["unconfigured"]}):
        dataset = known.get(xpan) or {}
        mine = [r for r in brs if r["network"] == xpan and not r["unconfigured"]]
        networks.append(
            {
                "id": xpan,
                "name": _text(dataset.get("network_name")) or names.get(xpan) or xpan[-4:],
                "channel": dataset.get("channel") if isinstance(dataset.get("channel"), int) else None,
                "preferred": bool(dataset.get("preferred")),
                "devices": sorted(placed.get(xpan, [])),
                "border_routers": len([r for r in mine if r["online"] is not False]),
                "border_router_names": [r["name"] for r in mine if r["online"] is not False and r["name"]],
                "parts": mesh_parts(topology, keys, xpan),
            }
        )
    networks.sort(key=lambda n: (-len(n["devices"]), n["name"]))
    return {
        "integration": integration,
        "topology": isinstance(topology, dict),
        "routers_listed": routers is not None,
        "networks": networks,
        "border_routers": brs,
        "no_link_data": sorted(no_link, key=lambda r: r["ieee"]),
        "links": router_links(topology, keys, brs),
    }


def _plural(n: int) -> str:
    return "" if n == 1 else "s"


def issues(view: Any, disabled: set[str] | frozenset[str] = frozenset(), label: str = "Matter") -> list[dict]:
    """The Thread network issues: one for a split, one for networks with a single border router."""
    if not isinstance(view, dict):
        return []
    used = [n for n in view.get("networks") or [] if n.get("devices")]
    out = []
    base = {"ieee": f"network:{MATTER_INSTANCE}", "name": f"{label} network", "instance": MATTER_INSTANCE}
    if len(used) > 1 and "thread_split" not in disabled:
        names = ", ".join(f"{n['name']} ({len(n['devices'])})" for n in used)
        out.append(
            {
                "key": f"thread_split:{MATTER_INSTANCE}",
                "kind": "thread_split",
                "label": "Thread network split",
                "severity": "warning",
                "title": "Thread network split",
                "detail": f"Matter devices are on {len(used)} Thread networks, devices on each in brackets: {names}. "
                "Devices on different Thread networks can't route for each other. Move the border routers "
                "onto one network (Home Assistant: Settings → Devices & services → Thread) so every device "
                "can use all of them.",
                "msg": "thread_split",
                "params": {"n": len(used), "names": names},
                **base,
            }
        )
    for n in used:
        parts = n.get("parts") or []
        if len(parts) < 2 or "thread_mesh_pieces" in disabled:
            continue
        cut = [p for p in parts if not p["border_routers"]]
        stranded = sorted({ieee for p in cut for ieee in p["devices"]})
        out.append(
            {
                "key": f"thread_mesh_pieces:{MATTER_INSTANCE}:{n['id']}",
                "kind": "thread_mesh_pieces",
                "label": "Thread mesh in pieces",
                "severity": "warning" if cut else "info",
                "title": "Thread mesh in pieces",
                "detail": f"The Thread links on {n['name']} fall into {len(parts)} groups with no link between them"
                + (
                    f", and {len(stranded)} device{_plural(len(stranded))} in a group without a border router can't reach Home Assistant"
                    if cut
                    else ""
                )
                + ". This comes from the Matter server's last reports, which can be out of date. A Thread router "
                "(such as a mains-powered Matter plug) between the groups joins them up.",
                "msg": "thread_mesh_pieces_cut" if cut else "thread_mesh_pieces",
                "params": {"name": n["name"], "n": len(parts), "devices": len(stranded)},
                "devices": stranded,
                **base,
            }
        )
    # Only when Home Assistant's own border router list was read: the topology alone may not name them all.
    single = [n for n in used if n.get("border_routers") == 1] if view.get("routers_listed") else []
    if single and "thread_single_border_router" not in disabled:
        names = ", ".join(
            f"{n['name']} ({(n.get('border_router_names') or ['unnamed'])[0]})" if len(single) > 1 else n["name"]
            for n in single
        )
        devices = sum(len(n["devices"]) for n in single)
        router = (single[0].get("border_router_names") or ["its border router"])[0] if len(single) == 1 else ""
        if len(single) == 1:
            detail = (
                f"{names} has one border router, {router}. If it loses power or its network connection, "
                f"{devices} device{_plural(devices)} can't be reached. A second border router on the same "
                "Thread network removes the risk."
            )
        else:
            detail = (
                f"{len(single)} Thread networks have one border router each, border router in brackets: {names}. "
                f"If one loses power or its network connection, its devices can't be reached ({devices} in all). "
                "A second border router on the same Thread network removes the risk."
            )
        out.append(
            {
                "key": f"thread_single_border_router:{MATTER_INSTANCE}",
                "kind": "thread_single_border_router",
                "label": "One border router",
                "severity": "info",
                "title": "One border router",
                "detail": detail,
                "msg": "thread_single_border_router",
                "params": {"n": len(single), "names": names, "router": router, "devices": devices},
                **base,
            }
        )
    return out


class ThreadReader:
    """Asks Home Assistant's Thread integration for its datasets and border routers, at most every
    REFRESH_SECONDS. Fails soft: when the integration isn't loaded or a call errors, `integration`
    says so and the Matter read carries on."""

    def __init__(self) -> None:
        self.integration: str | None = None
        self.datasets: Any = None
        # None until one discovery worked; then {extended address: {"data", "seen"}}, kept between
        # reads so a border router that stops answering shows as not seen instead of vanishing.
        self.routers: dict[str, dict] | None = None
        self._next_at = 0.0

    def read(
        self, call: Callable[[dict], Any], collect: Callable[[dict, float], list], now: float
    ) -> tuple[str | None, Any, dict[str, dict] | None]:
        """`call(message)` returns a command's result or raises RuntimeError with Home Assistant's
        error text; `collect(message, seconds)` subscribes and returns the events of that time."""
        if now < self._next_at:
            return self.integration, self.datasets, self.routers
        self._next_at = now + REFRESH_SECONDS
        try:
            self.datasets = call({"type": "thread/list_datasets"})
            events = collect({"type": "thread/discover_routers"}, DISCOVER_SECONDS)
        except (RuntimeError, TimeoutError) as err:
            status = MISSING if "unknown command" in str(err).lower() else ERROR
            if status != self.integration:
                _LOGGER.info("Reading Home Assistant's Thread integration failed (%s): no border router list", err)
            self.integration = status
            return self.integration, self.datasets, self.routers
        routers = {key: {**item, "seen": False} for key, item in (self.routers or {}).items()}
        for event in events:
            apply_router_event(routers, event)
        self.routers = routers
        self.integration = OK
        return self.integration, self.datasets, self.routers
