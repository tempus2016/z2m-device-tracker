"""Numbered rechargeable cells: where each one is, how often it was charged, and which are worn out.

Pure functions: no I/O, no clock. A cell is one rechargeable battery, or a set that always goes together
(`count`). Which cells went in is noted on the battery change itself (`cells` in the device's replacement
record), so there is one truth: a cell's history is read from the changes every time, and removing or
editing a change corrects every cell in it. Only the runs a record can no longer tell (a forgotten device,
a change over the per-device limit) are kept on the cell, as `past`.

A run is one stay in a device. It ends when a later change took the cell out ("change", or "early" when that
change says there was life left), when it went into another device ("moved"), when the user took it out
("taken") or when its device was forgotten ("gone"). Only a run ended by a normal change says how long the
cell lasts. Runs of cells that aren't alike put together, and of sets that are only partly numbered, are never
judged: another battery may have ended them.

A cell is worn when its last RECENT judged runs all lasted under SHARE of what is usual, by the first of:
its own earlier runs in that device ("own"), cells like it in that device ("device"), cells like it in
other devices of that model ("model"). A device that has become hungrier shortens every cell's runs, so
when other cells did as badly in it at that time, or since, the cell isn't blamed.
"""

from __future__ import annotations

import math
import re
from collections.abc import Iterable
from datetime import date
from statistics import median
from typing import Any

MAX_CELLS = 200
# Runs kept and shown per cell, and cells noted on one change.
MAX_RUNS = 60
MAX_PER_CHANGE = 20
MAX_COUNT = 20
MAX_CHARGES = 5000
MAX_CAPACITY = 100_000
MAX_NAME = 20
MAX_SIZE = 20
MAX_BRAND = 40
# Changes this close together are one change seen twice (tracker_base.STOCK_WINDOW_DAYS).
SAME_DAYS = 3

SHARE = 0.7
RECENT = 2
# Judged runs needed before there is a "usual": of the cell itself, of others in the device, of others in the model.
OWN_RUNS = 3
DEVICE_RUNS = 3
MODEL_RUNS = 4
MODEL_DEVICES = 2
# The newest runs of other cells that count: an old one says little about now.
OTHER_RUNS = 10
# Two known capacities within this share of each other are alike.
CAPACITY_SHARE = 0.1

ID_RE = re.compile(r"[0-9a-f]{8}")
DAY_RE = re.compile(r"\d{4}-\d{2}-\d{2}", re.ASCII)
_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]+")
ENDS = ("change", "early", "moved", "taken", "gone")


def text(value: Any, limit: int) -> str:
    return _CONTROL_RE.sub(" ", value).strip()[:limit].strip() if isinstance(value, str) else ""


def whole(value: Any, low: int, high: int) -> int | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    return int(value) if value == int(value) and low <= value <= high else None


def number(value: Any) -> float | None:
    ok = isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and value >= 0
    return float(value) if ok else None


def day_of(value: Any) -> date | None:
    try:
        return date.fromisoformat(value) if isinstance(value, str) and DAY_RE.fullmatch(value) else None
    except ValueError:
        return None


# ------------------------------------------------------------------ what is stored


def check(raw: Any, today: date) -> tuple[dict, str | None]:
    """What the user typed about a cell: (its fields, None) or ({}, what is wrong)."""
    if not isinstance(raw, dict):
        return {}, "Give the cell's details"
    name, size = text(raw.get("name"), MAX_NAME), text(raw.get("size"), MAX_SIZE)
    if not name:
        return {}, "Give the cell a number or a name"
    if not size:
        return {}, "Give a size, for example AA"
    out: dict[str, Any] = {"name": name, "size": size, "brand": text(raw.get("brand"), MAX_BRAND)}
    out["count"] = whole(raw.get("count", 1), 1, MAX_COUNT)
    if out["count"] is None:
        return {}, f"A set has 1 to {MAX_COUNT} cells"
    out["capacity"] = None
    if raw.get("capacity") not in (None, ""):
        out["capacity"] = whole(raw["capacity"], 1, MAX_CAPACITY)
        if out["capacity"] is None:
            return {}, f"The capacity must be a whole number from 1 to {MAX_CAPACITY} mAh"
    out["bought"] = ""
    if raw.get("bought") not in (None, ""):
        bought = day_of(raw["bought"])
        if bought is None or bought > today:
            return {}, "The purchase date must be a day up to today"
        out["bought"] = raw["bought"]
    if raw.get("charges") is not None:
        out["charges"] = whole(raw["charges"], 0, MAX_CHARGES)
        if out["charges"] is None:
            return {}, f"The number of charges must be from 0 to {MAX_CHARGES}"
    return out, None


def _clean_past(raw: Any) -> dict | None:
    if not isinstance(raw, dict):
        return None
    start, end = day_of(raw.get("start")), day_of(raw.get("end"))
    if start is None or end is None or end < start or raw.get("how") not in ENDS:
        return None
    mates = raw.get("with") if isinstance(raw.get("with"), list) else []
    return {
        "ieee": text(raw.get("ieee"), 64),
        "name": text(raw.get("name"), 256),
        "model": text(raw.get("model"), 300),
        "start": raw["start"],
        "end": raw["end"],
        "how": raw["how"],
        "at": number(raw.get("at")) or 0.0,
        "out": number(raw.get("out")) or 0.0,
        "with": [i for i in mates if isinstance(i, str) and ID_RE.fullmatch(i)][:MAX_PER_CHANGE],
        "part": raw.get("part") is True,
    }


def clean(raw: Any) -> list[dict]:
    """The stored cells from a file or a backup. Bad ones, and a second one with the same id or name, are dropped."""
    out: list[dict] = []
    ids, names = set(), set()
    for item in raw if isinstance(raw, list) else []:
        fields, error = check(item, date.max)
        ident = item.get("id") if isinstance(item, dict) else None
        if error or not isinstance(ident, str) or not ID_RE.fullmatch(ident):
            continue
        if ident in ids or fields["name"].casefold() in names or len(out) >= MAX_CELLS:
            continue
        ids.add(ident)
        names.add(fields["name"].casefold())
        past = item.get("past") if isinstance(item.get("past"), list) else []
        out.append(
            {
                **fields,
                "id": ident,
                "charges": fields.get("charges") or 0,
                "older": whole(item.get("older"), 0, 10**6) or 0,
                "charged": number(item.get("charged")),
                "retired": item["retired"] if day_of(item.get("retired")) else None,
                "past": [run for run in map(_clean_past, past) if run][-MAX_RUNS:],
            }
        )
    return out


def clean_entry(entry: dict) -> None:
    """Fix the cell fields of a stored battery change in place."""
    if "cells" in entry:
        ids = entry["cells"] if isinstance(entry["cells"], list) else []
        entry["cells"] = list(dict.fromkeys(i for i in ids if isinstance(i, str) and ID_RE.fullmatch(i)))
        del entry["cells"][MAX_PER_CHANGE:]
    for key in ("cells_at", "cells_set"):
        if key in entry and number(entry[key]) is None:
            del entry[key]
    if "cells_out" in entry:
        given = entry["cells_out"] if isinstance(entry["cells_out"], dict) else {}
        kept = {
            i: {"day": v["day"], "at": number(v.get("at")) or 0.0}
            for i, v in given.items()
            if i in entry.get("cells", ()) and isinstance(v, dict) and day_of(v.get("day"))
        }
        if kept:
            entry["cells_out"] = kept
        else:
            del entry["cells_out"]


def holds(replacements: Any) -> bool:
    """True when the batteries in the device now are numbered cells, going by its newest change."""
    last: date | None = None
    for entry in reversed(replacements if isinstance(replacements, list) else []):
        day = day_of(entry.get("date")) if isinstance(entry, dict) else None
        if day is None:
            continue
        if last is not None and (last - day).days > SAME_DAYS:
            return False
        if "cells" in entry:
            return any(i not in (entry.get("cells_out") or {}) for i in entry["cells"])
        last = last or day
    return False


def bought_days(replacements: Any) -> list[str]:
    """The dates of the changes that used up batteries: not numbered cells, nor the same change seen again."""
    rows = [(e, day_of(e.get("date"))) for e in replacements or [] if isinstance(e, dict)]
    cells = [d for e, d in rows if d and e.get("cells")]
    return [d.isoformat() for _, d in rows if d and all(abs((d - c).days) > SAME_DAYS for c in cells)]


# ------------------------------------------------------------------ runs


def device_runs(device: dict, cells: dict[str, dict]) -> list[dict]:
    """The runs one device's battery changes tell, before other devices are looked at.

    device: {"ieee", "name", "model", "quantity", "changes"}: changes are the replacement entries, oldest first,
    each with "stamp", when it was logged (seconds). `end` is None while the cell is in the device."""
    days = [day_of(e.get("date")) for e in device["changes"]]
    known = [(e, d) for e, d in zip(device["changes"], days, strict=True) if d is not None]
    out = []
    for i, (entry, day) in enumerate(known):
        ids = [c for c in entry.get("cells") or [] if c in cells]
        if not ids:
            continue
        # A change with no cells noted, right after one that has them, is the same change seen again.
        after = next(
            (n for n in range(i + 1, len(known)) if "cells" in known[n][0] or (known[n][1] - day).days > SAME_DAYS),
            None,
        )
        end = how = stamp = None
        if after is not None:
            closing, last = known[after]
            end, stamp = last, closing["stamp"]
            early = any(e.get("early") is True for e, d in known[after:] if (d - last).days <= SAME_DAYS)
            how = "early" if early else "change"
        part = sum(cells[c]["count"] for c in ids) < (device.get("quantity") or 1)
        for c in ids:
            run = {
                "cell": c,
                "ieee": device["ieee"],
                "name": device["name"],
                "model": device["model"],
                "start": day,
                "end": end,
                "how": how,
                "at": entry.get("cells_set") or entry["stamp"],
                "out": stamp,
                "with": [x for x in ids if x != c],
                "part": part or len(ids) < len(entry["cells"]),
                "entry": entry,
            }
            taken = (entry.get("cells_out") or {}).get(c)
            gone = day_of(taken["day"]) if taken else None
            if gone is not None and (end is None or gone <= end):
                run.update(end=max(gone, day), how="taken", out=taken["at"])
            out.append(run)
    return out


def all_runs(devices: Iterable[dict], cells: dict[str, dict]) -> dict[str, list[dict]]:
    """Every run of every cell, oldest first. A cell can be in one place only: going into a device ends the stay
    in another one."""
    runs: dict[str, list[dict]] = {c: [] for c in cells}
    for ident, cell in cells.items():
        for past in cell["past"]:
            start, end = day_of(past["start"]), day_of(past["end"])
            runs[ident].append({**past, "cell": ident, "start": start, "end": end, "entry": None})
    for device in devices:
        for run in device_runs(device, cells):
            runs[run["cell"]].append(run)
    for rows in runs.values():
        rows.sort(key=lambda r: (r["start"], r["at"]))
        for run, later in zip(rows, rows[1:], strict=False):
            if run["end"] is None or run["end"] > later["start"]:
                run.update(end=later["start"], how="moved", out=later["at"])
    return runs


def state_of(cell: dict, runs: list[dict]) -> str:
    """ "in" a device, "retired", "ready" (charged since it last came out) or "charge"."""
    if runs and runs[-1]["end"] is None:
        return "in"
    if cell["retired"]:
        return "retired"
    out = max((r["out"] or 0.0 for r in runs), default=0.0)
    return "ready" if cell["charged"] is not None and cell["charged"] >= out else "charge"


def charges_of(cell: dict, runs: list[dict]) -> int:
    """How often it was charged: once for every time it went into a device, and once more while it waits charged."""
    return cell["charges"] + cell["older"] + len(runs) + (state_of(cell, runs) == "ready")


def archived(run: dict, day: date, stamp: float) -> dict:
    """A run as the cell keeps it itself, once the change that told it goes. One still going on ends that day."""
    over = run["end"] is not None
    kept = {k: run[k] for k in ("ieee", "name", "model", "at", "with", "part")}
    return {
        **kept,
        "start": run["start"].isoformat(),
        "end": (run["end"] if over else max(day, run["start"])).isoformat(),
        "how": run["how"] if over else "gone",
        "out": run["out"] if over else stamp,
    }


# ------------------------------------------------------------------ worn cells


def alike(a: dict, b: dict) -> bool:
    """Cells that should last equally long: the same size and number, and the same capacity. Without both
    capacities it takes the same brand."""
    if a["count"] != b["count"] or a["size"].casefold() != b["size"].casefold():
        return False
    if a["capacity"] and b["capacity"]:
        return abs(a["capacity"] - b["capacity"]) <= CAPACITY_SHARE * max(a["capacity"], b["capacity"])
    return a["capacity"] == b["capacity"] and a["brand"].casefold() == b["brand"].casefold()


def _judged(cell: dict, run: dict, cells: dict[str, dict]) -> bool:
    if run["end"] is None or run["how"] != "change" or run["part"] or (run["end"] - run["start"]).days <= SAME_DAYS:
        return False
    return all(mate in cells and alike(cell, cells[mate]) for mate in run["with"])


def _days(run: dict) -> int:
    return (run["end"] - run["start"]).days


def _usual(runs: list[dict]) -> float:
    return median(_days(r) for r in runs)


def _others(cell: dict, runs: list[dict], like: set[str]) -> list[dict]:
    """The newest runs of other cells like this one (`like`, their ids), never one it was part of. Cells put in together are one run."""
    seen: dict[tuple, dict] = {}
    for run in runs:
        if run["cell"] in like and cell["id"] not in run["with"]:
            seen.setdefault((run["ieee"], run["start"], run["at"]), run)
    return sorted(seen.values(), key=lambda r: r["end"])[-OTHER_RUNS:]


def _verdict(
    cell: dict, runs: list[dict], by_place: dict[str, list[dict]], by_model: dict[str, list[dict]], cells: dict
) -> dict | None:
    newest = runs[-1]
    here = [r for r in runs if r["ieee"] == newest["ieee"]]
    recent = here[-RECENT:]
    # Compared once per cell: a full list has thousands of runs.
    like = {i for i, other in cells.items() if i != cell["id"] and alike(cell, other)}
    around = _others(cell, by_place[newest["ieee"]], like)

    def short(those: list[dict], usual: float) -> bool:
        return len(those) == RECENT and all(_days(r) < SHARE * usual for r in those)

    def found(basis: str, those: list[dict], usual: float, count: int, alone: bool = False) -> dict:
        mates = set.intersection(*(set(r["with"]) for r in those))
        return {
            "basis": basis,
            "days": _days(newest),
            "usual": round(usual),
            "runs": count,
            "ieee": newest["ieee"],
            "name": newest["name"],
            "model": newest["model"],
            "alone": alone,
            "with": sorted(mates),
        }

    # How other cells did in this device at the same time as the last runs, or since: that is the device.
    lately = [r for r in around if r["end"] > recent[0]["start"]]

    def hungry(usual: float) -> bool:
        return bool(lately) and _usual(lately) < SHARE * usual

    earlier = here[:-RECENT]
    if len(earlier) >= OWN_RUNS:
        usual = _usual(earlier)
        if short(recent, usual) and not hungry(usual):
            return found("own", recent, usual, len(earlier), not lately)
    if len(around) >= DEVICE_RUNS:
        usual = _usual(around)
        if short(recent, usual) and not hungry(usual):
            return found("device", recent, usual, len(around))
    if not newest["model"]:
        return None
    recent = [r for r in runs if r["model"] == newest["model"]][-RECENT:]
    elsewhere = [r for r in _others(cell, by_model[newest["model"]], like) if r["ieee"] != newest["ieee"]]
    if len(elsewhere) < MODEL_RUNS or len({r["ieee"] for r in elsewhere}) < MODEL_DEVICES:
        return None
    usual = _usual(elsewhere)
    # One hungry device must not look like a worn cell: another cell did well in it, or the cell did badly in two.
    seen = lately or around
    fair = _usual(seen) >= SHARE * usual if seen else len({r["ieee"] for r in recent}) > 1
    return found("model", recent, usual, len(elsewhere)) if fair and short(recent, usual) else None


def worn(cells: dict[str, dict], runs: dict[str, list[dict]]) -> dict[str, dict]:
    """The cells to retire and why: {id: {"basis", "days" (the last run), "usual", "runs" (how many runs that
    comes from), "ieee", "name", "model", "alone" (no other cell to tell cell from device), "with" (cells that
    were with it every time, so any of them could be the weak one)}}."""
    judged = {c: [r for r in rows if _judged(cells[c], r, cells)] for c, rows in runs.items()}
    by_place: dict[str, list[dict]] = {}
    by_model: dict[str, list[dict]] = {}
    for rows in judged.values():
        for run in rows:
            by_place.setdefault(run["ieee"], []).append(run)
            by_model.setdefault(run["model"], []).append(run)
    out = {}
    for ident, rows in judged.items():
        if not rows or cells[ident]["retired"]:
            continue
        verdict = _verdict(cells[ident], rows, by_place, by_model, cells)
        if verdict:
            out[ident] = verdict
    # A cell known to be weak by itself explains the short runs of the ones beside it.
    alone = {i for i, v in out.items() if not v["with"]}
    return {i: v for i, v in out.items() if not alone.intersection(v["with"])}


# ------------------------------------------------------------------ what the page gets


def view(cells: dict[str, dict], runs: dict[str, list[dict]]) -> list[dict]:
    """One row per cell, in the order they were added."""
    verdicts = worn(cells, runs)
    out = []
    for ident, cell in cells.items():
        rows = runs[ident]
        state = state_of(cell, rows)
        row = {k: cell[k] for k in ("id", "name", "size", "count", "brand", "capacity", "bought", "retired")}
        row.update(state=state, charges=charges_of(cell, rows), base=cell["charges"], worn=verdicts.get(ident))
        if state == "in":
            row.update(ieee=rows[-1]["ieee"], device=rows[-1]["name"], since=rows[-1]["start"].isoformat())
        out.append(row)
    return out


def history(runs: list[dict], today: date) -> list[dict]:
    """A cell's runs for its dialog, newest first."""
    return [
        {
            "ieee": r["ieee"],
            "name": r["name"],
            "start": r["start"].isoformat(),
            "end": r["end"].isoformat() if r["end"] else None,
            "how": r["how"],
            "days": max(0, ((r["end"] or today) - r["start"]).days),
            "with": r["with"],
        }
        for r in reversed(runs[-MAX_RUNS:])
    ]


def next_names(first: str, amount: int, taken: set[str]) -> list[str] | None:
    """`amount` names counting up from the number at the end of `first`: "AA-07" gives AA-07, AA-08... Names in
    use (casefolded) are skipped. None when there is no number to count up from."""
    match = re.search(r"(\d{1,6})$", first)
    if match is None:
        return None
    stem, digits = first[: match.start()], match.group(1)
    out: list[str] = []
    value = int(digits)
    while len(out) < amount:
        name = f"{stem}{value:0{len(digits)}d}"
        if len(name) > MAX_NAME:
            return None
        if name.casefold() not in taken:
            out.append(name)
        value += 1
    return out
