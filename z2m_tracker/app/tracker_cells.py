"""Numbered rechargeable cells: the user's list, and which ones went in at a battery change.

Part of Tracker (tracker.py): these methods use its lock and data. See battery_cells.py for the rules.
Nothing here does any work, and nothing is added to the page, until the first cell is on the list.
"""

from __future__ import annotations

import time
import uuid
from datetime import datetime
from typing import Any

import battery_cells
from community import record_model
from tracker_base import STATUS_ACTIVE, STOCK_WINDOW_DAYS, _brand_list, _display_name

KEY = "battery_cells"
ACTIONS = ("charged", "charge", "out", "retire", "unretire")


class CellsMixin:
    def _cells(self) -> dict[str, dict]:
        return {c["id"]: c for c in self.data.get(KEY) or []}

    def _cells_stamp(self) -> float:
        """Now, and always later than the last one given: the order of two quick changes decides where a cell is."""
        self._cells_last = max(time.time(), getattr(self, "_cells_last", 0.0) + 0.001)
        return self._cells_last

    @staticmethod
    def _logged(entry: dict) -> float:
        if "cells_at" in entry:
            return entry["cells_at"]
        try:
            return datetime.fromisoformat(entry["recorded"]).timestamp()
        except (KeyError, TypeError, ValueError):
            return 0.0

    def _cells_device(self, record: dict) -> dict:
        """A device as battery_cells reads it."""
        changes = (record.get("battery_info") or {}).get("replacements") or []
        return {
            "ieee": record["ieee"],
            "name": _display_name(record) or record["ieee"],
            "model": " ".join(filter(None, record_model(record) or ())),
            "quantity": self.battery_summary(record)["quantity"],
            "changes": [{**e, "stamp": self._logged(e), "source": e} for e in changes],
        }

    def _cell_runs(self, cells: dict[str, dict]) -> dict[str, list[dict]]:
        """Where every cell has been. Call with the lock held."""
        used = [
            self._cells_device(record)
            for record in self.data["devices"].values()
            if any(e.get("cells") for e in (record.get("battery_info") or {}).get("replacements") or [])
        ]
        return battery_cells.all_runs(used, cells)

    def battery_cells(self) -> list[dict]:
        """The page's list of cells: where each one is now, and which to retire."""
        with self.lock:
            cells = self._cells()
            if not cells:
                return []
            rows = battery_cells.view(cells, self._cell_runs(cells))
            for row in rows:
                if row["state"] == "in":
                    row["gone"] = self.data["devices"][row["ieee"]]["status"] != STATUS_ACTIVE
            return rows

    def cells_text(self, ids: list[str] | None) -> str:
        """The cells of a change, for its line in the history."""
        cells = self._cells() if ids else {}
        return f" · cells {', '.join(cells[i]['name'] for i in ids)}" if ids else ""

    def cell_history(self, ident: Any) -> dict | None:
        with self.lock:
            cells = self._cells()
            if ident not in cells:
                return None
            runs = self._cell_runs(cells)[ident]
            rows = battery_cells.history(runs, self._today())
            return {"runs": rows, "older": cells[ident]["older"] + len(runs) - len(rows)}

    # ------------------------------------------------------------ the list

    def save_cell(self, raw: Any, amount: Any = 1) -> dict:
        """Add a cell, or `amount` of them numbered on from its name, or change the one with the same id."""
        fields, error = battery_cells.check(raw, self._today())
        if error:
            return {"ok": False, "error": error}
        with self.lock:
            stored = self.data.get(KEY) or []
            cell = next((c for c in stored if c["id"] == raw.get("id")), None)
            if raw.get("id") is not None and cell is None:
                return {"ok": False, "error": "That cell isn't there any more"}
            taken = {c["name"].casefold() for c in stored if c is not cell}
            if cell is not None:
                if fields["name"].casefold() in taken:
                    return {"ok": False, "error": f"There is a cell called {fields['name']} already"}
                cell.update(fields)
                added = [cell["id"]]
            else:
                count = battery_cells.whole(amount, 1, battery_cells.MAX_COUNT)
                if count is None:
                    return {"ok": False, "error": f"Add 1 to {battery_cells.MAX_COUNT} at a time"}
                if len(stored) + count > battery_cells.MAX_CELLS:
                    return {"ok": False, "error": f"There can be at most {battery_cells.MAX_CELLS} cells"}
                names: list[str] | None = [fields["name"]]
                if count > 1:
                    names = battery_cells.next_names(fields["name"], count, taken)
                    if names is None:
                        return {"ok": False, "error": "To add several at once, end the name with a number"}
                elif fields["name"].casefold() in taken:
                    return {"ok": False, "error": f"There is a cell called {fields['name']} already"}
                charged = self._cells_stamp() if raw.get("ready") is True else None
                new = [self._new_cell({**fields, "name": name}, charged) for name in names]
                self.data[KEY] = [*stored, *new]
                added = [c["id"] for c in new]
            self._changed(structural=True)
        return {"ok": True, "ids": added}

    @staticmethod
    def _new_cell(fields: dict, charged: float | None) -> dict:
        extra = {"id": uuid.uuid4().hex[:8], "charges": fields.get("charges") or 0, "older": 0}
        return {**fields, **extra, "charged": charged, "retired": None, "past": []}

    def set_cells_state(self, ids: Any, action: Any) -> dict:
        """Charged, to charge, taken out of its device, retired or brought back. All of them or none."""
        if action not in ACTIONS or not isinstance(ids, list) or not 0 < len(ids) <= battery_cells.MAX_CELLS:
            return {"ok": False, "error": "Send ids and an action"}
        with self.lock:
            cells = self._cells()
            if any(not isinstance(i, str) or i not in cells for i in ids):
                return {"ok": False, "error": "That cell isn't there any more"}
            runs = self._cell_runs(cells)
            states = {i: battery_cells.state_of(cells[i], runs[i]) for i in ids}
            fits = {"charged": ("charge", "ready"), "charge": ("charge", "ready"), "out": ("in",)}.get(action)
            if fits and any(s not in fits for s in states.values()):
                wrong = "Only a cell that is in a device can be taken out"
                return {"ok": False, "error": wrong if action == "out" else "Take the cell out of its device first"}
            for ident in ids:
                cell = cells[ident]
                if action == "charged":
                    if states[ident] == "charge":
                        cell["charged"] = self._cells_stamp()
                elif action == "charge":
                    cell["charged"] = None
                elif action == "out":
                    outs = runs[ident][-1]["entry"]["source"].setdefault("cells_out", {})
                    outs[ident] = {"day": self._today().isoformat(), "at": self._cells_stamp()}
                elif action == "retire":
                    cell["retired"] = cell["retired"] or self._today().isoformat()
                else:
                    cell["retired"] = None
            self._changed(structural=True)
        return {"ok": True}

    def remove_cell(self, ident: Any) -> dict:
        """Take a cell off the list with its history. The battery changes themselves stay."""
        with self.lock:
            cells = self._cells()
            if not isinstance(ident, str) or ident not in cells:
                return {"ok": False, "error": "That cell isn't there any more"}
            self.data[KEY] = [c for c in self.data[KEY] if c["id"] != ident]
            for record in self.data["devices"].values():
                for entry in (record.get("battery_info") or {}).get("replacements") or []:
                    if ident in (entry.get("cells") or ()):
                        entry["cells"].remove(ident)
                        (entry.get("cells_out") or {}).pop(ident, None)
            self._changed(structural=True)
        return {"ok": True}

    # ------------------------------------------------------------ a battery change

    def check_cells(self, ieee: str, ids: Any, day: Any, move: bool) -> str | None:
        """Why these cells can't be noted on a change of this device, or None. A cell that is in another device
        is only moved when the user said so."""
        if (
            not isinstance(ids, list)
            or len(ids) > battery_cells.MAX_PER_CHANGE
            or len({str(i) for i in ids}) != len(ids)
        ):
            return "Invalid list of cells"
        with self.lock:
            cells = self._cells()
            if any(not isinstance(i, str) or i not in cells for i in ids):
                return "One of these cells isn't there any more"
            runs = self._cell_runs(cells) if ids else {}
            when = battery_cells.day_of(day)
            for ident in ids:
                now = runs[ident][-1] if runs[ident] else None
                if now is not None and now["end"] is None and now["ieee"] == ieee:
                    continue
                retired = battery_cells.day_of(cells[ident]["retired"])
                if retired and when and when >= retired:
                    return f"Cell {cells[ident]['name']} is retired. Bring it back first"
                if now is not None and now["end"] is None and when and now["start"] <= when and not move:
                    return f"Cell {cells[ident]['name']} is in {now['name']}. Confirm that it moved"
        return None

    def _put_cells(self, record: dict, entry: dict, ids: list[str]) -> None:
        """Note the cells on a battery change. They are recharged, not bought: nothing comes out of stock for it,
        and the brand is theirs. Call with the lock held."""
        cells = self._cells()
        entry["cells"] = list(ids)
        entry["cells_set"] = self._cells_stamp()
        if entry.get("cells_out"):
            entry["cells_out"] = {i: v for i, v in entry["cells_out"].items() if i in ids}
        brands = _brand_list([cells[i]["brand"] for i in ids])
        same = len(brands) == 1 and all(cells[i]["brand"] for i in ids)
        if same:
            entry["brand"] = brands[0]
        else:
            entry.pop("brand", None)
        day = battery_cells.day_of(str(entry.get("date"))[:10])
        for other in (record.get("battery_info") or {}).get("replacements") or []:
            near = battery_cells.day_of(str(other.get("date"))[:10])
            if (
                day
                and near
                and abs((near - day).days) <= STOCK_WINDOW_DAYS
                and not (other is not entry and other.get("cells"))
            ):
                self._back_to_stock(other)
                other.pop("stock_type", None)
        # Counted as handled, so the same change detected from the level takes nothing either.
        entry["stock_used"] = 0

    def set_replacement_cells(self, ieee: str, index: Any, ids: Any, move: bool = False) -> dict:
        """Say which cells went in at a change that is already recorded. An empty list clears them."""
        with self.lock:
            record = self.data["devices"].get(ieee)
            changes = ((record or {}).get("battery_info") or {}).get("replacements") or []
            if isinstance(index, bool) or not isinstance(index, int) or not 0 <= index < len(changes):
                return {"ok": False, "error": "Invalid device or entry"}
            entry = changes[index]
            before = entry.get("cells") or []
            # The same cells again changes nothing: it must not bring back one that has gone elsewhere since.
            if isinstance(ids, list) and sorted(map(str, ids)) == sorted(before):
                return {"ok": True}
            error = self.check_cells(ieee, ids, entry.get("date"), move)
            if error:
                return {"ok": False, "error": error}
            if ids:
                self._put_cells(record, entry, ids)
            else:
                for key in ("cells", "cells_set", "cells_out"):
                    entry.pop(key, None)
            self._changed(structural=True)
        return {"ok": True}

    # ------------------------------------------------------------ devices that go

    def _cells_archive(self, ieee: str, entries: list[dict] | None = None) -> list[tuple[str, dict]]:
        """Keep on the cells what the given changes of a device say about them (all its changes by default),
        because those changes are about to go. Returns what was kept, for _cells_put_back."""
        cells = self._cells()
        if not cells or ieee not in self.data["devices"]:
            return []
        going = None if entries is None else {id(e) for e in entries}
        kept = []
        for ident, runs in self._cell_runs(cells).items():
            for run in runs:
                if run["entry"] is None or run["ieee"] != ieee:
                    continue
                if going is None or id(run["entry"]["source"]) in going:
                    past = battery_cells.archived(run, self._today(), self._cells_stamp())
                    cells[ident]["past"].append(past)
                    kept.append((ident, past))
            over = len(cells[ident]["past"]) - battery_cells.MAX_RUNS
            if over > 0:
                cells[ident]["past"].sort(key=lambda r: (r["start"], r["at"]))
                del cells[ident]["past"][:over]
                cells[ident]["older"] += over
        return kept

    def _cells_put_back(self, kept: list[tuple[str, dict]] | None) -> None:
        """The changes are back with their device (undo of forget): they tell these runs again."""
        cells = self._cells()
        for ident, past in kept or []:
            if ident in cells and past in cells[ident]["past"]:
                cells[ident]["past"].remove(past)

    def _carry_cells(self, old: dict, new: dict, info: dict, keep_old: bool) -> None:
        """The battery record goes to a replacement device: `info` is the copy the new device gets.

        A cell is in one place, so the copy names none, but for the cells still in the old device: they go
        along with the battery, unless the old device stays or the new one has its own cells noted already."""
        for entry in info.get("replacements") or []:
            for key in ("cells", "cells_at", "cells_set", "cells_out"):
                entry.pop(key, None)
        cells = self._cells()
        if not cells:
            return
        mine = [e for e in (new.get("battery_info") or {}).get("replacements") or [] if "cells" in e]
        if mine:
            # The copy replaces the new device's own changes: those that name cells stay.
            both = sorted([*(info.get("replacements") or []), *mine], key=lambda e: e.get("date") or "")
            info["replacements"] = both[-50:]
        elif not keep_old:
            changes = (old.get("battery_info") or {}).get("replacements") or []
            here = [r[-1] for r in self._cell_runs(cells).values() if r and r[-1]["end"] is None]
            ids = {r["cell"] for r in here if r["ieee"] == old["ieee"]}
            # Newest first: only the last change that names a cell is the stay it is in now.
            for entry, copy in reversed(list(zip(changes, info.get("replacements") or [], strict=False))):
                still = [i for i in entry.get("cells") or [] if i in ids]
                ids.difference_update(still)
                if still:
                    copy["cells"] = still
                    copy["cells_set"] = entry.get("cells_set") or self._logged(entry)
                    copy["cells_at"] = self._logged(entry)
                    entry["cells"] = [i for i in entry["cells"] if i not in still]

    # ------------------------------------------------------------ settings file

    def cells_export(self) -> list[dict]:
        """The cells for the settings file: what they are and how often they were charged, no history."""
        cells = self._cells()
        runs = self._cell_runs(cells) if cells else {}
        keys = ("name", "size", "count", "brand", "capacity", "bought")
        return [
            {**{k: c[k] for k in keys if c[k]}, "charges": battery_cells.charges_of(c, runs[i])}
            for i, c in cells.items()
            if not c["retired"]
        ]

    def _import_cells(self, given: list[dict]) -> None:
        """Cells from a settings file: known by name. One that is here already keeps its history and charges."""
        stored = list(self.data.get(KEY) or [])
        names = {c["name"].casefold(): c for c in stored}
        for fields in given:
            cell = names.get(fields["name"].casefold())
            if cell is not None:
                cell.update({k: v for k, v in fields.items() if k != "charges"})
            elif len(stored) < battery_cells.MAX_CELLS:
                stored.append(self._new_cell(fields, None))
        if stored:
            self.data[KEY] = stored
