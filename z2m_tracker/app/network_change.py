"""A new coordinator or a new Zigbee channel: what to look at before, and who came back after it.

Pure functions, no I/O, no clock, no lock (tracker_net_change.py has those). The user makes the change in
Zigbee2MQTT or ZHA; nothing here sends anything or changes anything.

What the advice rests on
------------------------
Zigbee2MQTT's documentation (guide/configuration/zigbee-network and guide/faq):
- a channel change is broadcast when Zigbee2MQTT starts. A sleeping device misses it and switches the next
  time it wakes up. Some devices can't do it and have to be paired again. Only the zstack and ember
  adapters support it.
- another adapter takes the network over when both are zstack or both are ember. From a CC2531 or CC2530
  (Z-Stack 1.2) to a newer Z-Stack everything is paired again. Between zstack and ember pairing "might not
  be required", which "is not officially supported". Any other adapter: everything is paired again.
Home Assistant's ZHA documentation: a channel change can take up to an hour, and migration works between
Silicon Labs, Texas Instruments and ConBee/RaspBee adapters.

What a device is called afterwards
----------------------------------
back     a message from it since the change, or Zigbee2MQTT still calls it online after the time in which
         it pings every mains device.
waiting  not heard yet, and its own time isn't over. A device that sleeps gets the longest silence it is
         known for. One with no regular rhythm has no time ("due" is None): its silence says nothing.
check    left the network, gone from the device list, or silent for longer than its time. Those probably
         have to be paired again, after waking or restarting them didn't help.
off      it was offline or silent before the change already, so its silence isn't blamed on the change.
"""

from __future__ import annotations

import math
from typing import Any

HOUR, DAY = 3600, 86400
CHANNEL, SWAP = "channel", "swap"
KINDS = (CHANNEL, SWAP)
WAITING, WATCHING = "waiting", "watching"
DONE, STOPPED = "done", "stopped"
# Changed at the latest this long after the start, or what was noted before is too old to go by.
WAIT = DAY
# Followed for at most this long: the longest rhythm Shepherd learns.
WATCH = 7 * DAY
# A message this soon after the change can be an old one: Zigbee2MQTT repeats its cache when it starts.
HEARD_AFTER = 60
# The Offline, Not heard from and Stopped reporting alerts stay quiet this long after the change.
QUIET = HOUR + 600
# The least time any device gets, and for a mains device of ZHA, which asks after two silent hours.
MIN_WAIT = HOUR
ZHA_MAINS_WAIT = 3 * HOUR
# Dropping out this often in the week before.
MANY_DROPS = 3
MAX_BASE = 5000
MAX_RESULTS = 10

# Adapter names as Zigbee2MQTT (serial.adapter) and ZHA (radio_type) give them.
FAMILIES = {"zstack": "zstack", "znp": "zstack", "ember": "ember", "ezsp": "ezsp", "deconz": "deconz"}
TARGETS = {"z2m": ("zstack", "ember", "other"), "zha": ("zstack", "ember", "deconz", "other")}
KEEP, MAYBE, REPAIR, UNKNOWN = "keep", "maybe", "repair", "unknown"
# What tells one coordinator from another. The network's own numbers are "pan" and "ext".
COORDINATOR = ("type", "ieee", "adapter", "port")
FACTS = ("channel", *COORDINATOR, "pan", "ext")


def paths(stack: str, adapter: Any, coordinator_type: Any) -> dict[str, str]:
    """{new adapter: keep | maybe | repair | unknown}: whether the devices can stay paired."""
    old = FAMILIES.get(str(adapter or "").lower(), "other" if adapter else None)
    out = {}
    for new in TARGETS[stack]:
        if new == "other":
            out[new] = REPAIR
        elif old is None:
            out[new] = UNKNOWN
        elif stack == "zha":
            # ZHA calls every Silicon Labs adapter ezsp.
            out[new] = KEEP if old != "other" else REPAIR
        elif old not in ("zstack", "ember"):
            out[new] = REPAIR
        elif old != new:
            out[new] = MAYBE
        else:
            out[new] = REPAIR if new == "zstack" and str(coordinator_type or "").lower() == "zstack12" else KEEP
    return out


def channel_support(stack: str, adapter: Any) -> str:
    """Whether Zigbee2MQTT's documentation says this adapter can move a running network to another channel."""
    if stack == "zha":
        return "yes"
    if not adapter:
        return UNKNOWN
    return "yes" if str(adapter).lower() in ("zstack", "ember") else "no"


def before(devices: list[dict], results: list[dict]) -> dict[str, list[dict]]:
    """The devices to keep an eye on, with the reasons, and those that will only follow when they wake up.

    devices: {"ieee", "model", "off", "lqi" (only when weak), "drops", "sleeps", "wait"}.
    results: earlier changes of this network. Which devices had trouble then is the only thing known about
    a model: no list of bad models or ages is made up.
    """
    trouble: dict[str, int] = {}
    models: dict[str, int] = {}
    for result in results:
        for row in result["check"] + result["paired"]:
            trouble[row["ieee"]] = result["at"]
            if row["model"]:
                models[row["model"]] = result["at"]
    risk, sleepy = [], []
    for d in devices:
        why: list[dict] = []
        if d["off"]:
            why.append({"why": "off"})
        if d["ieee"] in trouble:
            why.append({"why": "before", "at": trouble[d["ieee"]]})
        elif d["model"] in models:
            why.append({"why": "model", "at": models[d["model"]], "model": d["model"]})
        if d["lqi"] is not None:
            why.append({"why": "weak", "lqi": round(d["lqi"])})
        if d["drops"] >= MANY_DROPS:
            why.append({"why": "drops", "n": d["drops"]})
        if why:
            risk.append({"ieee": d["ieee"], "sleeps": d["sleeps"], "why": why})
        elif d["sleeps"]:
            sleepy.append({"ieee": d["ieee"], "wait": d["wait"]})
    order = ("off", "before", "model", "weak", "drops")
    risk.sort(key=lambda r: (order.index(r["why"][0]["why"]), -len(r["why"])))
    # Longest first: those are worth waking by hand. No rhythm at all comes before every time.
    sleepy.sort(key=lambda r: -(r["wait"] or math.inf))
    return {"risk": risk, "sleepy": sleepy}


def fair_wait(sleeps: bool, pinged: float | None, limit: float | None, longest: float | None) -> int | None:
    """Seconds a device may be silent after the change before that means something, or None when it never does.

    pinged: for a mains device something asks after by itself, how long that takes.
    limit, longest: its own report limit and the longest silence it is known for, when it has a rhythm.
    """
    if not sleeps and pinged:
        return int(max(MIN_WAIT, pinged))
    known = [v for v in (limit, longest) if v]
    return int(min(WATCH, max(MIN_WAIT, *known))) if known else None


def noticed(kind: str, was: dict, now: dict) -> bool:
    """Whether the network's own facts show the change. A fact not known on one side says nothing."""
    keys = ("channel",) if kind == CHANNEL else COORDINATOR
    return any(was.get(k) is not None and now.get(k) is not None and was[k] != now[k] for k in keys)


def new_network(was: dict, now: dict) -> bool:
    """The network has another ID than before: devices stay with the old one until they are paired again."""
    for key in ("ext", "pan"):
        if was.get(key) is not None and now.get(key) is not None:
            return was[key] != now[key]
    return False


def judge(test: dict, facts: dict[str, dict], now: float, away: float) -> dict:
    """Who is back from the moment of the change until `now`.

    facts: {ieee: {"seen", "left", "joined", "vouched"}} of the devices still in the device list. "left" and
    "joined" are times or None. vouched: Zigbee2MQTT pings it and calls it online.
    away: seconds of that time Shepherd or the network wasn't there to listen. Every device gets them on top.
    """
    at = test["at"]
    out: dict[str, Any] = {"back": 0, "paired": [], "waiting": [], "check": [], "off": []}
    for ieee, b in test["base"].items():
        fact = facts.get(ieee)
        row = {"ieee": ieee, "model": b["model"]}
        if fact is None:
            out["check"].append({**row, "why": "gone"})
            continue
        seen, left, joined = (fact[k] or 0 for k in ("seen", "left", "joined"))
        if left > at and seen <= left and joined <= left:
            out["check"].append({**row, "why": "left"})
            continue
        due = at + b["wait"] + away if b["wait"] else None
        if seen > at + HEARD_AFTER or (fact["vouched"] and due and now >= due):
            out["back"] += 1
            if joined > at:
                out["paired"].append(row)
        elif b["off"]:
            out["off"].append(ieee)
        elif due and now >= due:
            out["check"].append({**row, "why": "late"})
        else:
            out["waiting"].append({"ieee": ieee, "due": int(due) if due else None})
    out["waiting"].sort(key=lambda r: r["due"] or math.inf)
    return {**out, "total": len(test["base"]), "away": int(away)}


def finished(test: dict, found: dict, now: float) -> bool:
    """Everyone is back, or the time is up. A device that was off before doesn't hold it up."""
    if now >= test["at"] + WATCH:
        return True
    return now >= test["at"] + MIN_WAIT and not found["waiting"] and not found["check"]


# ------------------------------------------------------------------ stored files


def _num(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _text(value: Any) -> str | None:
    return value[:200] if isinstance(value, str) else None


def clean_facts(raw: Any) -> dict:
    raw = raw if isinstance(raw, dict) else {}
    out = {k: _text(raw.get(k)) for k in FACTS}
    for key in ("channel", "pan"):
        out[key] = int(raw[key]) if _num(raw.get(key)) else None
    return out


def _rows(raw: Any, why: bool = False) -> list[dict]:
    out = []
    for r in raw if isinstance(raw, list) else []:
        if isinstance(r, dict) and isinstance(r.get("ieee"), str) and (not why or r.get("why") in REASONS):
            out.append({"ieee": r["ieee"], "model": _text(r.get("model")), **({"why": r["why"]} if why else {})})
    return out[:MAX_BASE]


REASONS = ("gone", "left", "late")


def clean_result(raw: Any) -> dict | None:
    """A stored result, for a file that may be hand-edited."""
    if (
        not isinstance(raw, dict)
        or raw.get("kind") not in KINDS
        or raw.get("ended") not in (DONE, STOPPED)
        or not all(_num(raw.get(k)) for k in ("at", "to"))
    ):
        return None

    def ieees(key: str) -> list[str]:
        rows = raw.get(key)
        return [i for i in rows if isinstance(i, str)][:MAX_BASE] if isinstance(rows, list) else []

    return {
        **{k: raw[k] for k in ("kind", "ended", "at", "to")},
        **{k: int(raw[k]) if _num(raw.get(k)) else 0 for k in ("total", "back", "away")},
        "was": clean_facts(raw.get("was")),
        "became": clean_facts(raw.get("became")),
        "paired": _rows(raw.get("paired")),
        "check": _rows(raw.get("check"), why=True),
        "silent": ieees("silent"),
        "off": ieees("off"),
    }


def clean_results(raw: Any) -> dict[str, list[dict]]:
    out = {}
    for net, rows in raw.items() if isinstance(raw, dict) else ():
        kept = [r for r in map(clean_result, rows if isinstance(rows, list) else []) if r]
        if isinstance(net, str) and kept:
            out[net] = kept[-MAX_RESULTS:]
    return out


def clean_test(raw: Any) -> dict | None:
    """A running change from the file, or None when it can't be carried on."""
    if not isinstance(raw, dict) or raw.get("kind") not in KINDS or not _num(raw.get("started")):
        return None
    base = raw.get("base")
    if raw.get("state") not in (WAITING, WATCHING) or not isinstance(base, dict):
        return None
    if raw["state"] == WATCHING and not _num(raw.get("at")):
        return None
    return {
        "kind": raw["kind"],
        "state": raw["state"],
        "target": raw["target"] if raw.get("target") in TARGETS["zha"] else None,
        "started": raw["started"],
        "at": raw["at"] if raw["state"] == WATCHING else None,
        "noticed": raw.get("noticed") is True,
        "beat": raw["beat"] if _num(raw.get("beat")) else raw["started"],
        "away": max(0, raw["away"]) if _num(raw.get("away")) else 0,
        "was": clean_facts(raw.get("was")),
        "base": {
            ieee: {
                "off": b.get("off") is True,
                "wait": int(b["wait"]) if _num(b.get("wait")) and b["wait"] > 0 else None,
                "model": _text(b.get("model")),
            }
            for ieee, b in list(base.items())[:MAX_BASE]
            if isinstance(ieee, str) and isinstance(b, dict)
        },
    }
