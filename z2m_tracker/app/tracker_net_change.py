"""A new coordinator or a new Zigbee channel: the one being followed per network, and the results.

Part of Tracker (tracker.py): these methods use its lock, data and metrics. See network_change.py for the rules.

The user makes the change. Shepherd sees it in what Zigbee2MQTT or ZHA says about the network; nothing here
publishes a message. In the first hour after it the silence alerts of the other devices are kept quiet by a
time on their records ("change_quiet"), apart from the mutes the user set. That time passes by itself.
A critical device, and one that was off before, keeps its alerts.
"""

from __future__ import annotations

import logging
import time
from datetime import datetime, timezone
from typing import Any

import network_change as nc
from health import _z2m_active, weak_limit
from tracker_base import _finite, _iso_ts, _stack_of
from tracker_removal import BEAT, GAP, SETTLE

_LOGGER = logging.getLogger("z2m_tracker")

CHANGES, RESULTS = "network_changes", "network_change_results"
# The channels Zigbee2MQTT's documentation recommends, to avoid problems with some devices.
SAFE_CHANNELS = (11, 15, 20, 25)


class NetChangeMixin:
    def _load_net_change(self) -> None:
        """After a start or a restore: carry on with what is being followed."""
        stored = self.data.pop(CHANGES, None)
        tests = {
            net: test
            for net, raw in (stored.items() if isinstance(stored, dict) else ())
            if isinstance(net, str) and (test := nc.clean_test(raw))
        }
        if tests:
            self.data[CHANGES] = tests
        if RESULTS in self.data:
            self.data[RESULTS] = nc.clean_results(self.data[RESULTS])
        for record in self.data["devices"].values():
            record.pop("change_quiet", None)
        for test in tests.values():
            self._quiet_change(test)
        self._change_hold = None if tests else 0.0

    def net_change_running(self, net: str) -> bool:
        return net in (self.data.get(CHANGES) or {})

    def _quiet_change(self, test: dict) -> None:
        if test["state"] != nc.WATCHING:
            return
        until = datetime.fromtimestamp(test["at"] + nc.QUIET, tz=timezone.utc).isoformat(timespec="seconds")
        for ieee, base in test["base"].items():
            record = self.data["devices"].get(ieee)
            if record is not None and not base["off"] and not record.get("critical"):
                record["change_quiet"] = until

    def _change_facts(self, net: str) -> dict:
        """What the network says about itself now. Caller holds the lock."""
        info = ((self.data.get("bridges") or {}).get(net) or {}).get("info") or {}
        return nc.clean_facts(
            {
                "channel": info.get("channel"),
                "type": info.get("coordinator_type"),
                "ieee": info.get("coordinator_ieee"),
                "adapter": info.get("adapter"),
                "port": (info.get("connection") or {}).get("target"),
                "pan": info.get("pan_id"),
                "ext": info.get("extended_pan_id"),
            }
        )

    def _pinged(self, net: str, record: dict) -> float | None:
        """How long until the source has asked this mains device for a sign of life, None when it doesn't."""
        if record.get("availability") is None:
            return None
        if _stack_of(net) == "zha":
            return nc.ZHA_MAINS_WAIT
        setting = (((self.data.get("bridges") or {}).get(net) or {}).get("info") or {}).get("availability") or {}
        if not setting.get("enabled"):
            return None
        own = (setting.get("devices") or {}).get(record["ieee"], setting.get("default"))
        if own is False:
            return None
        minutes = own if _finite(own) and own is not True else setting.get("active")
        # Twice: the ping goes out after the time is over, one device after the other.
        return 120 * minutes if _finite(minutes) else None

    def _change_devices(self, net: str, now: float) -> list[dict]:
        """How every device is now, for the check before and the start. Caller holds the lock."""
        out = []
        for r in self._removal_others(net, None):
            ieee = r["ieee"]
            sleeps = not _z2m_active(r, 2)
            rhythm = self.metrics.rhythm(ieee, now)
            longest = rhythm["longest"] if rhythm["learned"] and rhythm["steady"] else None
            lqi = self.metrics.summary(ieee, now).get("lqi_24h")
            starts = [_iso_ts(o.get("start")) for o in r.get("outages") or [] if isinstance(o, dict)]
            out.append(
                {
                    "ieee": ieee,
                    "model": r.get("model") or r.get("model_id"),
                    "off": r.get("availability") == "offline" or self._removal_quiet(r, now),
                    "lqi": lqi if _finite(lqi) and lqi < weak_limit(r, self.options) else None,
                    "drops": sum(1 for s in starts if s > now - nc.WATCH),
                    "sleeps": sleeps,
                    "wait": nc.fair_wait(sleeps, self._pinged(net, r), self._report_limits.get(ieee), longest),
                }
            )
        return out

    def _change_why_not(self, net: str, kind: str) -> str | None:
        """Why this change can't be followed, as a text key. Caller holds the lock."""
        bridge = (self.data.get("bridges") or {}).get(net) or {}
        if bridge.get("state") == "offline":
            return "network"
        if kind == nc.CHANNEL and self._change_facts(net)["channel"] is None:
            return "channel"
        if net in (self.data.get("removal_tests") or {}):
            return "unplug"
        return None if self._removal_others(net, None) else "devices"

    def start_net_change(self, net: Any, kind: Any, target: Any = None) -> dict:
        now = time.time()
        if net not in self._mark_nets() or kind not in nc.KINDS:
            return {"ok": False, "error": "Not a Zigbee network"}
        targets = nc.TARGETS[_stack_of(net)]
        with self.lock:
            if self.net_change_running(net):
                return {"ok": False, "error": "A change is being followed on this network already"}
            why = self._change_why_not(net, kind)
            if why:
                errors = {
                    "network": "The network is offline",
                    "channel": "The network's channel isn't known yet",
                    "unplug": "An unplug test is running on this network",
                    "devices": "There are no devices to follow",
                }
                return {"ok": False, "error": errors[why]}
            self.data.setdefault(CHANGES, {})[net] = {
                "kind": kind,
                "state": nc.WAITING,
                "target": target if kind == nc.SWAP and target in targets else None,
                "started": int(now),
                "at": None,
                "noticed": False,
                "beat": int(now),
                "away": 0,
                "was": self._change_facts(net),
                "base": {
                    d["ieee"]: {k: d[k] for k in ("off", "wait", "model")} for d in self._change_devices(net, now)
                },
            }
            self._changed(structural=True)
        # On disk at once: a swap often comes with a restart of everything.
        self.save()
        return {"ok": True}

    def net_changed(self, net: Any) -> dict:
        """The user says the new coordinator runs, for one that looks just like the old one."""
        with self.lock:
            test = (self.data.get(CHANGES) or {}).get(net) if isinstance(net, str) else None
            if not test or test["state"] != nc.WAITING:
                return {"ok": False, "error": "No change is waiting on this network"}
            if test["kind"] != nc.SWAP:
                return {"ok": False, "error": "Shepherd notices a new channel by itself"}
            if self._removal_net_down(net):
                return {"ok": False, "error": "The network is offline"}
            self._change_watch(test, time.time(), noticed=False)
        self._health_changed()
        self.save()
        return {"ok": True}

    def _change_watch(self, test: dict, at: float, noticed: bool) -> None:
        test.update(state=nc.WATCHING, at=int(at), noticed=noticed, away=0)
        self._quiet_change(test)
        self._changed(structural=True)

    def stop_net_change(self, net: Any) -> dict:
        """Stop early. What was seen until now is kept once the change was made."""
        with self.lock:
            test = (self.data.get(CHANGES) or {}).get(net) if isinstance(net, str) else None
            if not test:
                return {"ok": False, "error": "No change is being followed on this network"}
        self._end_net_change(net, test, nc.STOPPED, time.time())
        return {"ok": True}

    def _judge_change(self, net: str, test: dict, now: float) -> dict:
        with self.lock:
            said: dict[str, dict[str, float]] = {}
            for event in reversed(self.data["events"]):
                when = _iso_ts(event.get("time"))
                if when and when < test["at"]:
                    break
                if event.get("kind") in ("left", "joined") and event.get("instance") == net:
                    said.setdefault(event["ieee"], {}).setdefault(event["kind"], when)
            facts = {}
            # Put away or off duty since: no longer looked for, like a device frozen with its network.
            for r in self._removal_others(net, None):
                asked = _stack_of(net) == "z2m" and _z2m_active(r, 2) and self._pinged(net, r)
                facts[r["ieee"]] = {
                    "seen": _iso_ts(r.get("last_seen")) or None,
                    "left": said.get(r["ieee"], {}).get("left"),
                    "joined": said.get(r["ieee"], {}).get("joined"),
                    "vouched": bool(asked) and r.get("availability") == "online",
                }
            devices = self.data["devices"]
            resting = {i for i in test["base"] if i not in facts and (devices.get(i) or {}).get("status") == "active"}
            away = test["away"] + self._net_away(net, test["at"], now)
        base = {i: b for i, b in test["base"].items() if i not in resting}
        return nc.judge({**test, "base": base}, facts, now, away)

    def _end_net_change(self, net: str, test: dict, ended: str, now: float) -> None:
        """End it, whatever happens: a result that can't be worked out never keeps it running."""
        result = None
        try:
            if test["state"] == nc.WATCHING:
                found = self._judge_change(net, test, now)
                silent = [r["ieee"] for r in found.pop("waiting")]
                with self.lock:
                    became = self._change_facts(net)
                result = {
                    **found,
                    "silent": silent,
                    "kind": test["kind"],
                    "ended": ended,
                    "at": test["at"],
                    "to": int(now),
                    "was": test["was"],
                    "became": became,
                }
        except Exception:  # noqa: BLE001 - it must end
            _LOGGER.exception("Working out who came back after the network change failed")
        finally:
            with self.lock:
                tests = self.data.get(CHANGES) or {}
                # Ended by someone else meanwhile: one result only.
                mine = tests.get(net) is test
                if mine:
                    del tests[net]
                    if not tests:
                        self.data.pop(CHANGES, None)
                    for ieee in test["base"]:
                        (self.data["devices"].get(ieee) or {}).pop("change_quiet", None)
                    if result:
                        kept = self.data.setdefault(RESULTS, {}).setdefault(net, [])
                        kept.append(result)
                        del kept[: -nc.MAX_RESULTS]
                    self._changed(structural=True)
            if mine:
                self._health_changed()

    def check_net_changes(self, now: float) -> None:
        """Move every followed change on: it was made, everyone is back, or the time is up."""
        with self.lock:
            tests = list((self.data.get(CHANGES) or {}).items())
            if not tests:
                return
            if self._change_hold is None:
                self._change_hold = now + SETTLE
            due = set()
            for net, test in tests:
                gap = now - test["beat"]
                if gap >= BEAT or gap < 0:
                    if gap > GAP and test["state"] == nc.WATCHING:
                        test["away"] += int(gap)
                    test["beat"] = int(now)
                    due.add(net)
                    self._soft_change()
        if now < self._change_hold:
            return
        for net, test in tests:
            if net not in self._mark_nets():
                # The network isn't read any more, so nothing will be seen.
                self._end_net_change(net, test, nc.STOPPED, now)
                continue
            ended = None
            with self.lock:
                if (self.data.get(CHANGES) or {}).get(net) is not test or self._removal_net_down(net):
                    continue
                # Until Shepherd saw it for itself: the user may have said so a moment too early.
                if not test["noticed"] and nc.noticed(test["kind"], test["was"], self._change_facts(net)):
                    self._change_watch(test, now, noticed=True)
                    self._health_changed()
                elif test["state"] == nc.WAITING and now > test["started"] + nc.WAIT:
                    ended = nc.STOPPED
            if not ended and net in due and test["state"] == nc.WATCHING:
                ended = nc.DONE if nc.finished(test, self._judge_change(net, test, now), now) else None
            if ended:
                self._end_net_change(net, test, ended, now)

    # ------------------------------------------------------------------ the page

    def net_change_brief(self) -> dict | None:
        """For the page: what is being followed. Caller holds the lock."""
        running = {
            net: {"kind": t["kind"], "state": t["state"], "at": t["at"]}
            for net, t in (self.data.get(CHANGES) or {}).items()
        }
        return {"running": running} if running else None

    def _change_backup(self, net: str, now: float) -> dict:
        """The coordinator backup as the Coordinator backup check sees it: ok, a problem, or not readable."""
        info = self.coordinator_backups().get(net) or {}
        if not info.get("found"):
            return {"state": "unseen"}
        with self.lock:
            problem = self._backup_problem(net, now)
        out = {"state": "problem" if problem else "ok", "date": info.get("date"), "devices": info.get("devices")}
        return {**out, "msg": problem[0], "params": problem[1]} if problem else out

    def net_change_view(self, net: Any, kind: Any) -> dict | None:
        """The dialog: the check before the change, or who is back since, and earlier results."""
        now = time.time()
        if net not in self._mark_nets() or kind not in nc.KINDS:
            return None
        stack = _stack_of(net)
        backup = self._change_backup(net, now)
        with self.lock:
            running = (self.data.get(CHANGES) or {}).get(net)
            test = running if running and running["kind"] == kind else None
            facts = self._change_facts(net)
            was = test["was"] if test else facts
            results = (self.data.get(RESULTS) or {}).get(net) or []
            devices = self._change_devices(net, now)
            radio = self.radio()
            others = {n["channel"] for n in radio["networks"] if n["topic"] != net}
            free = [c for c in radio["clear"] or SAFE_CHANNELS if c in SAFE_CHANNELS]
            out: dict[str, Any] = {
                "net": net,
                "kind": kind,
                "stack": stack,
                "why_not": None if test or running else self._change_why_not(net, kind),
                "other": running["kind"] if running and not test else None,
                "now": facts,
                "backup": backup,
                "support": nc.channel_support(stack, was["adapter"]),
                "paths": nc.paths(stack, was["adapter"], was["type"]),
                "wifi": bool(radio["wifi"]),
                "channels": [c for c in free if c != was["channel"] and c not in others],
                "last_seen_off": stack == "z2m" and self.last_seen_off(net),
                "before": {"devices": len(devices), **nc.before(devices, results)},
                "test": None,
                "results": [
                    {**r, "new_network": nc.new_network(r["was"], r["became"])} for r in results if r["kind"] == kind
                ][::-1],
            }
        if test:
            out["test"] = {k: test[k] for k in ("state", "target", "started", "at", "noticed", "was")}
            if test["state"] == nc.WATCHING:
                out["test"]["ends"] = test["at"] + nc.WATCH
                out["test"]["new_network"] = nc.new_network(test["was"], facts)
                out["test"]["so_far"] = self._judge_change(net, test, now)
        return out
