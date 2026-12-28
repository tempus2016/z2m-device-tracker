"""Help me fix this: the order of the things to try for a device that is offline or has a weak signal,
and whether one of them worked.

Pure functions: no clock, no I/O and nothing kept. tracker_guided_fix.py gathers the facts; the sidebar
(www/js/guided.js) shows one step at a time and owns the wording (i18n keys "guide.step.<key>.*").

A step is a dict:
  key     what to do
  check   how Shepherd can tell it worked: "heard" (the device reported again), "signal" (a new, clearly
          better reading), "back" (one of `watch` is online again), "network" (the network is back), or
          None when it has no way to see it and the page has to ask
  why     the finding that put the step here, when there is one (i18n "guide.why.<why>")
  params  numbers and names for the texts
  watch   what "back" looks at: device addresses, or Bluetooth receivers
  acts    what the page may offer as a button on the step: "ping", "identify", "reconfigure", "battery",
          "rebuild" (one Z-Wave node's routes)
"""

from __future__ import annotations

from typing import Any

from device_strip import DBM_TOLERANCE, LQI_TOLERANCE

OFFLINE_KINDS = ("offline", "silent", "late")
WEAK_KINDS = ("weak_signal", "signal_drop")
TOGETHER_SECONDS = 900  # devices that went offline this close together probably share one cause
AREA_MIN = 2  # this many others offline in the room point at the room, whenever they went
SHARED_MIN = 2  # this many others with a weak signal behind the same router point at the router
DROP_SHARE = 0.8  # today's average under this share of last week's: something changed
DROP_DBM = 6.0  # ... and the same for a signal in dBm
BATTERY_RISE = 25  # points up: a new or charged battery
MAX_NAMES = 3
MAX_WATCH = 12

# Networks that pass messages on from device to device, so a router or repeater in between helps.
MESH = ("zigbee", "zwave", "matter")


def problem_of(offline: bool, kinds: set[str]) -> str | None:
    """ "offline", "weak" or None, from the device's state and the kinds of its open problems."""
    if offline or kinds & set(OFFLINE_KINDS):
        return "offline"
    return "weak" if kinds & set(WEAK_KINDS) else None


def tolerance(dbm: bool) -> float:
    """How much two single readings can differ with nothing changed."""
    return DBM_TOLERANCE if dbm else LQI_TOLERANCE


def dropped(avg: float | None, before: float | None, dbm: bool) -> bool:
    """True when today's average is clearly below the week before."""
    if avg is None or before is None:
        return False
    return avg <= before - DROP_DBM if dbm else avg < before * DROP_SHARE


def _named(rows: list[dict]) -> dict:
    """Names for a sentence and how many there are, from [{"ieee", "name"}]."""
    return {"names": [r["name"] for r in rows[:MAX_NAMES]], "n": len(rows), "more": max(0, len(rows) - MAX_NAMES)}


def _step(key: str, check: str | None, why: str | None = None, watch: list | None = None, acts=(), **params) -> dict:
    return {
        "key": key,
        "check": check,
        "why": why,
        "params": params,
        "watch": (watch or [])[:MAX_WATCH],
        "acts": list(acts),
    }


def _shared_causes(f: dict) -> list[dict]:
    """What would take more than this device down. Worth ruling out before touching the device itself."""
    steps = []
    if f.get("network_down"):
        steps.append(_step("network", "network", "network"))
    together = f.get("together") or []
    if together:
        steps.append(
            _step("area", "back", "together", [r["ieee"] for r in together], area=f.get("area"), **_named(together))
        )
    parent = f.get("parent")
    if parent and parent.get("offline"):
        steps.append(_step("parent", "back", "parent", [parent["ieee"]], ieee=parent["ieee"], router=parent["name"]))
    receiver = f.get("receiver_down")
    if receiver:
        steps.append(_step("receiver", "back", "receiver", [receiver["ieee"]], receiver=receiver["name"]))
    area = f.get("area_down") or []
    if not together and len(area) >= AREA_MIN:
        steps.append(_step("area", "back", "area", [r["ieee"] for r in area], area=f.get("area"), **_named(area)))
    return steps


def _offline_steps(f: dict) -> list[dict]:
    steps = _shared_causes(f)
    battery, protocol = bool(f.get("battery")), f.get("protocol")
    level = f.get("level")
    # Only a device that can still be reached takes new settings: for one that is silent but not offline.
    settings = [_step("reconfigure", "heard", acts=["reconfigure"])] if f.get("can_reconfigure") else []
    closer = _step("closer", "heard", "was_weak" if f.get("weak") else None, signal=f.get("signal"))
    if f.get("can_ping"):
        steps.append(_step("ping", "heard", acts=["ping"]))
    if battery:
        # A level that reads fine can be wrong, so the battery stays on the list: only later.
        # Some devices say "low" while their level still reads fine: that number is no reason to name.
        reason = "battery_low" if level is not None and f.get("level_low") else "battery_flag"
        swap = _step("battery", "heard", reason if f.get("low") else None, acts=["battery"], level=level)
        wake = _step("wake", "heard")
        first = [swap, wake, *settings] if f.get("low") else [wake, *settings]
        later = [] if f.get("low") else [swap]
        steps += first + ([closer, *later] if f.get("weak") else [*later, closer])
        # Fitting a battery already restarts the device; this is for the one that kept its old battery.
        steps.append(_step("restart_battery", "heard"))
    else:
        restart = _step("restart", "heard")
        steps += [*settings, _step("power", "heard")] + ([closer, restart] if f.get("weak") else [restart, closer])
    if protocol == "wifi":
        steps.append(_step("wifi", None))
    if f.get("via_ha"):
        steps.append(_step("integration", None))
    return steps


def _weak_steps(f: dict) -> list[dict]:
    protocol, parent, steps = f.get("protocol"), f.get("parent") or {}, []
    acts = ["identify"] if f.get("can_identify") else []
    if parent.get("offline"):
        steps += [s for s in _shared_causes(f) if s["key"] == "parent"]
    receiver = [s for s in _shared_causes(f) if s["key"] == "receiver"]
    steps += receiver
    shared = f.get("shared") or []
    if len(shared) >= SHARED_MIN and parent:
        steps.append(_step("shared", "signal", "shared", ieee=parent["ieee"], router=parent["name"], **_named(shared)))
    if f.get("dropped"):
        steps.append(_step("change", "signal", "dropped", signal=f.get("signal"), before=f.get("before")))
    steps.append(_step("move", "signal", acts=acts))
    near = f.get("routers_near") or []
    if protocol == "wifi":
        steps.append(_step("access_point", "signal"))
    elif protocol == "bluetooth":
        steps.append(_step("proxy", "signal"))
    elif protocol in MESH:
        # A router already in the room is worth using before another one is bought.
        rejoin = _step("rejoin", "signal", "near", area=f.get("area"), **_named(near)) if near else None
        router = _step("router", "signal", "direct" if parent.get("coordinator") else None)
        if protocol == "zigbee" and not f.get("router"):
            steps += [rejoin, router] if rejoin else [router, _step("rejoin", "signal")]
        else:
            steps.append(router)
        if protocol != "matter":
            steps.append(_step("coordinator", "signal"))
        if protocol == "zwave":
            steps.append(_step("zwave_routes", None, acts=["rebuild"] if f.get("can_rebuild") else []))
    return steps


def plan(facts: dict) -> list[dict]:
    """The steps for this device, the likeliest and cheapest first. Empty without a problem."""
    if facts.get("problem") == "offline":
        return _offline_steps(facts)
    return _weak_steps(facts) if facts.get("problem") == "weak" else []


def progress(check: str | None, base: dict, now: dict, back: bool = False) -> dict[str, Any]:
    """What changed since a step was shown.

    base: seen (epoch seconds of the last message then), offline, signal (the 24-hour average, or the
    last reading) and level (battery). now: the same facts now, with the limit and dbm. back: one of the
    devices the step watches is online.

    fixed is only ever said of a device that was offline: a weak signal takes a day of readings to
    judge, so there `better` says that the latest one is, and the user decides."""
    offline = bool(now.get("offline"))
    new_message = (now.get("seen") or 0) > (base.get("seen") or 0)
    heard = not offline and (new_message or bool(base.get("offline")))
    signal, was, limit = now.get("reading"), base.get("signal"), now.get("limit")
    better = bool(
        new_message
        and not offline
        and signal is not None
        and (was is None or signal >= was + tolerance(bool(now.get("dbm"))))
        and (limit is None or signal >= limit)
    )
    level, old = now.get("level"), base.get("level")
    done = {"heard": heard, "signal": better, "back": back, "network": not now.get("network_down")}.get(check or "")
    return {
        "heard": heard,
        "message": new_message,
        "better": better,
        "battery_up": level is not None and old is not None and level >= old + BATTERY_RISE,
        "done": done,
    }
