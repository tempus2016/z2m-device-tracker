"""The interference log: adding, ending and deleting marks, and judging them from the stored signal.

Part of Tracker (tracker.py): these methods use its lock, data and metrics. See signal_marks.py for the rules.
"""

from __future__ import annotations

import time
import uuid
from datetime import datetime
from typing import Any

import signal_marks
import sources
from storage import is_resting
from tracker_base import STATUS_ACTIVE

KEY = "signal_marks"


def _epoch(iso: Any) -> float | None:
    try:
        return datetime.fromisoformat(iso).timestamp()
    except (TypeError, ValueError):
        return None


class MarksMixin:
    def _load_signal_marks(self) -> None:
        if KEY in self.data:
            self.data[KEY] = signal_marks.clean(self.data[KEY])

    def _mark_nets(self) -> list[str]:
        """The networks a mark is judged on: Zigbee only, as nothing else reports link quality."""
        return [bt for bt in self.base_topics if sources.protocol_of(bt) == "zigbee"]

    def _signal_around(self, net: str) -> tuple[dict[str, signal_marks.Rows], list[float]]:
        """Copies of a network's link quality at each resolution, and when its devices dropped out."""
        with self.lock:
            ieees, drops = [], []
            for ieee, record in self.data["devices"].items():
                if (
                    record.get("instance") != net
                    or record.get("status") != STATUS_ACTIVE
                    or record.get("type") == "Coordinator"
                    or self.is_frozen(record)
                    or is_resting(record)
                ):
                    continue
                ieees.append(ieee)
                outages = [o for o in record.get("outages") or [] if isinstance(o, dict)]
                drops += [at for o in outages if (at := _epoch(o.get("start"))) is not None]
        return self.metrics.signal_rows(ieees), drops

    def _judge_marks(self, marks: list[dict], now: float) -> dict[str, dict[str, dict]]:
        """{mark id: {network: result}}: the stored result when there is one, else worked out now."""
        with self.lock:
            every = [dict(m) for m in self.data.get(KEY) or []]
        out: dict[str, dict[str, dict]] = {m["id"]: dict(m.get("results") or {}) for m in marks}
        waiting = [m for m in marks if "results" not in m]
        if waiting:
            for net in self._mark_nets():
                series, drops = self._signal_around(net)
                for mark in waiting:
                    others = [m for m in every if m["id"] != mark["id"]]
                    out[mark["id"]][net] = signal_marks.judge(mark, series, drops, others, now)
        return out

    def settle_marks(self, now: float | None = None) -> bool:
        """Store the result of every mark that is over: the readings behind it are not kept for long."""
        now = now or time.time()
        with self.lock:
            due = [dict(m) for m in self.data.get(KEY) or [] if "results" not in m and signal_marks.is_final(m, now)]
        if not due:
            return False
        found = self._judge_marks(due, now)
        with self.lock:
            for mark in self.data.get(KEY) or []:
                if mark["id"] in found and "results" not in mark:
                    mark["results"] = found[mark["id"]]
            self._changed(structural=True)
        return True

    def signal_marks_view(self, net: str) -> dict | None:
        """The log for one network's page, newest first. None for a network without link quality."""
        if net not in self._mark_nets():
            return None
        now = time.time()
        with self.lock:
            marks = [dict(m) for m in self.data.get(KEY) or []]
            known = set(self.data["devices"])
        judged = self._judge_marks(marks, now)
        results = {}
        for mark in marks:
            # A network added after the mark was settled has no result for it.
            result = dict(judged[mark["id"]].get(net) or {"verdict": "few", "why": "history"})
            if "worst" in result:
                result["worst"] = [w for w in result["worst"] if w["ieee"] in known]
            results[mark["id"]] = result
        rows = [
            {
                **{k: m[k] for k in ("id", "label", "start", "end", "lasting")},
                "final": "results" in m,
                "result": results[m["id"]],
                "with": signal_marks.together(
                    m, [x for x in marks if x["id"] != m["id"]], now, results[m["id"]].get("way")
                ),
            }
            for m in sorted(marks, key=lambda m: -m["start"])
        ]
        return {
            "net": net,
            "marks": rows,
            "repeats": signal_marks.repeats(sorted(marks, key=lambda m: m["start"]), results),
            "max": signal_marks.MAX_MARKS,
        }

    def chart_marks(self, start: float, end: float) -> list[dict]:
        """The marks inside a chart's range, for the link quality chart on a device's page."""
        with self.lock:
            return [
                {k: m[k] for k in ("label", "start", "end", "lasting")}
                for m in self.data.get(KEY) or []
                if m["start"] <= end and (m["start"] if m["lasting"] else m["end"] or end) >= start
            ]

    def add_signal_mark(self, label: Any, start: Any = None, end: Any = None, lasting: Any = False) -> dict:
        now = time.time()
        mark, error = signal_marks.check(label, start, end, lasting is True, now)
        if mark is None:
            return {"ok": False, "error": error}
        with self.lock:
            marks = self.data.setdefault(KEY, [])
            if len(marks) >= signal_marks.MAX_MARKS:
                return {"ok": False, "error": f"The log holds {signal_marks.MAX_MARKS} marks. Delete one first"}
            if any(
                m["label"].casefold() == mark["label"].casefold() and not m["lasting"] and m["end"] is None
                for m in marks
            ):
                return {"ok": False, "error": "A mark with this name is still going. End it first"}
            mark = {"id": uuid.uuid4().hex[:12], **mark}
            marks.append(mark)
            self._changed(structural=True)
        self.settle_marks(now)
        return {"ok": True, "id": mark["id"]}

    def _mark(self, mark_id: Any) -> dict | None:
        return next((m for m in self.data.get(KEY) or [] if m["id"] == mark_id), None)

    def end_signal_mark(self, mark_id: Any) -> dict:
        now = time.time()
        with self.lock:
            mark = self._mark(mark_id)
            if mark is None or mark["lasting"] or mark["end"] is not None:
                return {"ok": False, "error": "That mark isn't running"}
            mark["end"] = int(max(now, mark["start"] + 60))
            self._changed(structural=True)
        self.settle_marks(now)
        return {"ok": True}

    def delete_signal_mark(self, mark_id: Any) -> dict:
        with self.lock:
            mark = self._mark(mark_id)
            if mark is None:
                return {"ok": False, "error": "That mark isn't in the log any more"}
            self.data[KEY].remove(mark)
            self._changed(structural=True)
        return {"ok": True}
