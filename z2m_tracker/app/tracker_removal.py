"""Can I do without this router? The running unplug test, one per network, and the results.

Part of Tracker (tracker.py): these methods use its lock, data and metrics. See router_removal.py for the rules.

The router's own silence alerts are kept quiet by a time on its record ("unplug_test"), apart from the
mutes the user set: those are never touched. The time passes by itself, so the alerts come back even when
the end of the test goes wrong. Nothing here publishes a message.
"""

from __future__ import annotations

import logging
import time
from datetime import datetime, timezone
from statistics import median
from typing import Any

import router_removal as rr
from health import late_deadline
from storage import is_resting
from tracker_base import STATUS_ACTIVE, _finite, _iso_ts

_LOGGER = logging.getLogger("z2m_tracker")

TESTS, RESULTS = "removal_tests", "removal_results"
# While a test runs: how often "still listening" is noted, and the gap that means nobody was. The file is
# written every ten minutes at the latest, so a shorter gap says nothing after a crash.
BEAT = 60
GAP = 900
# After a start: the time the devices' states need to arrive before a test is moved on.
SETTLE = 180
# With the network down at the end of a test, wait this long for it before the result is worked out.
NET_WAIT = 6 * rr.HOUR


class RemovalMixin:
    def _load_removal(self) -> None:
        """After a start or a restore: carry on with the stored tests, and quiet only their routers."""
        stored = self.data.pop(TESTS, None)
        tests = {
            net: test
            for net, raw in (stored.items() if isinstance(stored, dict) else ())
            if isinstance(net, str) and (test := rr.clean_test(raw))
        }
        if tests:
            self.data[TESTS] = tests
        if RESULTS in self.data:
            self.data[RESULTS] = rr.clean_results(self.data[RESULTS])
        for record in self.data["devices"].values():
            record.pop("unplug_test", None)
        for test in tests.values():
            self._quiet_router(test)
        self._removal_hold = None if tests else 0.0

    def _quiet_router(self, test: dict) -> None:
        record = self.data["devices"].get(test["ieee"])
        if record is None:
            return
        start, length = (test["started"], rr.WAIT) if test["state"] == rr.WAITING else (test["off_at"], rr.WATCH)
        until = datetime.fromtimestamp(start + length + rr.QUIET_EXTRA, tz=timezone.utc)
        record["unplug_test"] = until.isoformat(timespec="seconds")

    def _removal_net_down(self, net: str) -> bool:
        return ((self.data.get("bridges") or {}).get(net) or {}).get("state") == "offline"

    def _net_away(self, net: str, begin: float, end: float) -> float:
        """Seconds the network itself was offline in that time. Caller holds the lock."""
        away = 0.0
        for gap in ((self.data.get("bridges") or {}).get(net) or {}).get("outages") or []:
            start = _iso_ts(gap.get("start")) if isinstance(gap, dict) else 0
            if start:
                away += max(0, min(_iso_ts(gap.get("end")) or end, end) - max(start, begin))
        return away

    def _removal_others(self, net: str, router: str | None) -> list[dict]:
        """The devices a test looks at. Caller holds the lock."""
        return [
            r
            for r in self.data["devices"].values()
            if r.get("instance") == net
            and r["ieee"] != router
            and r["status"] == STATUS_ACTIVE
            and r.get("type") != "Coordinator"
            and not self.is_frozen(r)
            and not is_resting(r)
        ]

    def _removal_why_not(self, record: dict | None) -> str | None:
        """Why a test can't start, as a text key. Caller holds the lock."""
        if (
            record is None
            or record["status"] != STATUS_ACTIVE
            or record.get("type") != "Router"
            or record.get("instance") not in self._mark_nets()
            or self.is_frozen(record)
            or is_resting(record)
        ):
            return "router"
        if self._removal_net_down(record["instance"]):
            return "network"
        # A new channel or coordinator loses devices by itself: nothing could be told apart.
        if self.net_change_running(record["instance"]):
            return "change"
        # Nothing to compare with: the network has already done without it for a while.
        return "offline" if record.get("availability") == "offline" else None

    def _removal_quiet(self, record: dict, now: float) -> bool:
        """Silent for longer than it ever is: the same limit the Stopped reporting check uses."""
        deadline = late_deadline(record, self._listening_since(record), self._report_limits.get(record["ieee"]))
        return deadline is not None and now >= deadline

    def _removal_base(self, record: dict, now: float) -> dict[str, dict]:
        """How every other device is before the test. Caller holds the lock."""
        base = {}
        for r in self._removal_others(record["instance"], record["ieee"]):
            parent = ((r.get("routing") or {}).get("parent") or {}).get("ieee")
            base[r["ieee"]] = {
                "off": r.get("availability") == "offline" or self._removal_quiet(r, now),
                "child": parent == record["ieee"],
            }
        return base

    def _removal_forecast(self, net: str, ieee: str) -> dict | None:
        found = self.router_what_if(net, ieee)
        return {k: len(found[k]) for k in ("moves", "orphans", "rejoin")} if found else None

    def start_removal_test(self, ieee: str) -> dict:
        now = time.time()
        with self.lock:
            record = self.data["devices"].get(ieee)
            why = self._removal_why_not(record)
            if why:
                errors = {
                    "router": "This device can't be tested",
                    "network": "The network is offline",
                    "change": "A change of channel or coordinator is being followed on this network",
                    "offline": "The router is offline already",
                }
                return {"ok": False, "error": errors[why]}
            net = record["instance"]
            tests = self.data.setdefault(TESTS, {})
            if net in tests:
                return {"ok": False, "error": "A test is running on this network already"}
            tests[net] = {
                "ieee": ieee,
                "state": rr.WAITING,
                "started": int(now),
                "off_at": None,
                "noticed": False,
                "beat": int(now),
                "away": 0,
                "base": self._removal_base(record, now),
                "forecast": self._removal_forecast(net, ieee),
            }
            self._quiet_router(tests[net])
            self._changed(structural=True)
        self._health_changed()
        # On disk at once, so a restart in the middle carries on with it.
        self.save()
        return {"ok": True}

    def _removal_of(self, ieee: str) -> tuple[str, dict] | None:
        return next(((net, t) for net, t in (self.data.get(TESTS) or {}).items() if t["ieee"] == ieee), None)

    def removal_unplugged(self, ieee: str) -> dict:
        """The user says it is off, for a network that notices late or not at all."""
        now = time.time()
        with self.lock:
            found = self._removal_of(ieee)
            if not found or found[1]["state"] != rr.WAITING:
                return {"ok": False, "error": "No test is waiting for this router"}
            self._removal_watch(found[1], now, noticed=False)
        self._health_changed()
        self.save()
        return {"ok": True}

    def stop_removal_test(self, ieee: str) -> dict:
        """Stop early. What was seen until now is kept once the router was off."""
        with self.lock:
            found = self._removal_of(ieee)
            if not found:
                return {"ok": False, "error": "No test is running for this router"}
        self._end_removal(*found, rr.STOPPED, time.time())
        return {"ok": True}

    def _removal_watch(self, test: dict, off_at: float, noticed: bool) -> None:
        test.update(state=rr.WATCHING, off_at=int(off_at), noticed=noticed, away=0)
        self._quiet_router(test)
        self._changed(structural=True)

    def _removal_judge(self, net: str, test: dict, now: float) -> dict:
        end = min(now, test["off_at"] + rr.WATCH)
        with self.lock:
            down = self._removal_net_down(net)
            facts, away = {}, test["away"]
            for r in self._removal_others(net, test["ieee"]):
                routing = r.get("routing") or {}
                rescanned = (_iso_ts(routing.get("scanned_at")) or 0) > test["off_at"]
                starts = [_iso_ts(o.get("start")) for o in r.get("outages") or [] if isinstance(o, dict)]
                facts[r["ieee"]] = {
                    "offline": r.get("availability") == "offline" and not down,
                    "seen": _iso_ts(r.get("last_seen")) or None,
                    "quiet": self._removal_quiet(r, now) and not down,
                    "drops": [s for s in starts if s],
                    "parent": (routing.get("parent") or {}).get("ieee") if rescanned else None,
                }
            away += self._net_away(net, test["off_at"], end)
            busy = [(r["from"], r["to"]) for r in (self.data.get(RESULTS) or {}).get(net) or []]
        rows = self.metrics.signal_rows(facts)["hours"]
        for ieee, fact in facts.items():
            fact["rows"] = rows[ieee]
        return rr.judge(test, facts, end, away, busy)

    def _end_removal(self, net: str, test: dict, ended: str, now: float) -> None:
        """End a test, whatever happens: a result that can't be worked out never keeps the alerts quiet."""
        result = None
        try:
            if test["state"] == rr.WATCHING:
                result = {"ieee": test["ieee"], "ended": ended, **self._removal_judge(net, test, now)}
        except Exception:  # noqa: BLE001 - the test must end
            _LOGGER.exception("Working out the result of an unplug test failed")
            blank = {"ieee": test["ieee"], "ended": ended, "verdict": "failed", "from": test["off_at"], "to": int(now)}
            result = rr.clean_result(blank)
        finally:
            with self.lock:
                tests = self.data.get(TESTS) or {}
                # Ended by someone else meanwhile: one result only.
                mine = tests.get(net) is test
                if mine:
                    del tests[net]
                    if not tests:
                        self.data.pop(TESTS, None)
                    record = self.data["devices"].get(test["ieee"])
                    if record is not None:
                        record.pop("unplug_test", None)
                    if result:
                        kept = self.data.setdefault(RESULTS, {}).setdefault(net, [])
                        kept.append(result)
                        del kept[: -rr.MAX_RESULTS]
                    self._changed(structural=True)
            if mine:
                self._health_changed()

    def check_removal_tests(self, now: float) -> None:
        """Move every running test on: the router went off, came back, or the time is up."""
        with self.lock:
            tests = list((self.data.get(TESTS) or {}).items())
            if not tests:
                return
            if self._removal_hold is None:
                self._removal_hold = now + SETTLE
            for _net, test in tests:
                gap = now - test["beat"]
                if gap >= BEAT or gap < 0:
                    if gap > GAP and test["state"] == rr.WATCHING:
                        test["away"] += int(gap)
                    test["beat"] = int(now)
                    self._soft_change()
        if now < self._removal_hold:
            return
        for net, test in tests:
            with self.lock:
                if (self.data.get(TESTS) or {}).get(net) is not test:
                    continue  # stopped by the user just now
                record = self.data["devices"].get(test["ieee"]) or {}
                gone = record.get("status") != STATUS_ACTIVE
                state, seen = record.get("availability"), _iso_ts(record.get("last_seen")) or None
                down = self._removal_net_down(net)
                if test["state"] == rr.WAITING:
                    ended = rr.STOPPED if gone or now > test["started"] + rr.WAIT else None
                    if not ended and state == "offline" and not down:
                        self._removal_watch(test, _iso_ts(record.get("availability_since")) or now, noticed=True)
                        self._health_changed()
                else:
                    if state == "offline" and not down and not test["noticed"]:
                        test["noticed"] = True
                        self._changed(structural=True)
                    late = now - (test["off_at"] + rr.WATCH)
                    if not gone and not down and rr.is_back(test, state, seen):
                        # Back after the time was up, while the app was down: the watch was done by then.
                        ended = rr.DONE if late >= 0 else rr.BACK
                    else:
                        ended = rr.DONE if late >= (NET_WAIT if down else 0) else None
            if ended:
                self._end_removal(net, test, ended, now)

    # ------------------------------------------------------------------ the page

    def removal_brief(self) -> dict | None:
        """For the page: the running tests and each router's last result. Caller holds the lock."""
        running = {
            net: {
                "ieee": t["ieee"],
                "state": t["state"],
                "off_at": t["off_at"],
                "ends": t["off_at"] + rr.WATCH if t["off_at"] else None,
            }
            for net, t in (self.data.get(TESTS) or {}).items()
        }
        last = {
            r["ieee"]: {"at": r["to"], "verdict": r["verdict"], "ended": r["ended"]}
            for rows in (self.data.get(RESULTS) or {}).values()
            for r in rows
        }
        return {"running": running, "last": last} if running or last else None

    def removal_view(self, ieee: str) -> dict | None:
        """The dialog for one router: what is expected, how things are now, a running test and past results."""
        now = time.time()
        with self.lock:
            record = self.data["devices"].get(ieee)
            if record is None or record.get("type") != "Router" or record.get("instance") not in self._mark_nets():
                return None
            net = record["instance"]
            test = (self.data.get(TESTS) or {}).get(net)
            mine = test if test and test["ieee"] == ieee else None
            why = None if mine else self._removal_why_not(record)
            out: dict[str, Any] = {
                "net": net,
                "why_not": why,
                "other": test["ieee"] if test and not mine else None,
                # Without availability tracking nothing ever says it went offline: the user has to.
                "tracked": record.get("availability") is not None,
                "test": None,
                "before": None,
                "results": [r for r in (self.data.get(RESULTS) or {}).get(net) or [] if r["ieee"] == ieee][::-1],
            }
            if mine:
                out["test"] = {k: mine[k] for k in ("state", "started", "off_at", "noticed", "forecast")}
                out["test"]["ends"] = mine["off_at"] + rr.WATCH if mine["off_at"] else None
            base = mine["base"] if mine else self._removal_base(record, now)
            forecast = mine["forecast"] if mine else self._removal_forecast(net, ieee)
            others = [r["ieee"] for r in self._removal_others(net, ieee)]
        if not mine or mine["state"] == rr.WAITING:
            levels = [v for i in others if _finite(v := self.metrics.summary(i, now).get("lqi_24h"))]
            out["before"] = {
                "devices": len(base),
                "off": sum(1 for b in base.values() if b["off"]),
                "children": sum(1 for b in base.values() if b["child"]),
                "signal": round(median(levels)) if levels else None,
                "forecast": forecast,
            }
        else:
            out["test"]["so_far"] = self._removal_judge(net, mine, now)
        return out
