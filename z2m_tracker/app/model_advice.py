"""Should I buy it?: everything Shepherd knows about one device model, whether you own one or not.

It puts together what the app already holds: the community ratings and firmware reports
(community_ratings.json), the battery list (battery_library.json, from Battery Notes) and your own
devices. The search runs on those files inside the app: what is typed goes nowhere else.

There is no verdict here beyond the community's own, and a part nothing is known about is None or
empty, so the page can say so. Pure functions, no I/O.
"""

from __future__ import annotations

import re
from typing import Any

import firmware_reports
from community import MIN_REPORTS, NEGATIVE_TAGS, _count, _norm, model_key

MIN_QUERY = 2
MAX_QUERY = 80
MAX_RESULTS = 20
CODE_RE = re.compile(r"\(([^()]+)\)\s*$")


def _library(rows: list[tuple], known: dict[str, dict]) -> None:
    """Add the battery list's models to the catalogue, or its batteries to the ones already there."""
    for vendor, model, model_id, btype, quantity in rows:
        in_name = CODE_RE.findall(model)
        codes = [c for c in (model_id, *in_name, model) if _norm(c)]
        if not codes:
            continue
        keys = [model_key(vendor, c) for c in codes]
        key = next((k for k in keys if k in known), keys[0])
        name = model if not model_id or _norm(model_id) in _norm(model) else f"{model} ({model_id})".strip()
        entry = known.setdefault(key, _blank(vendor, name))
        entry["also"].add(f"{model} {model_id}")
        entry["name"] = entry["name"] or (model if _norm(model) not in _norm(entry["model"]) else "")
        battery = {"type": btype, "quantity": quantity}
        if battery not in entry["battery"]:
            entry["battery"].append(battery)


def _blank(vendor: Any, model: Any) -> dict[str, Any]:
    return {
        "vendor": str(vendor or ""),
        "model": str(model or ""),
        "name": "",
        "also": set(),
        "rating": None,
        "battery": [],
        "firmware": [],
        "own": [],
    }


def catalogue(data: dict, library: Any, own: list[dict]) -> dict[str, dict]:
    """Every model known from any source, by model key.

    `data` is the ratings file, `library` a BatteryLibrary, `own` the rows of model_reliability,
    each with the `key` it is rated under and the `about` text of its devices.
    """
    known: dict[str, dict] = {}
    for key, rating in data["models"].items():
        known.setdefault(key, _blank(rating.get("vendor"), rating.get("model")))["rating"] = rating
    for key, model in firmware_reports.models(data).items():
        known.setdefault(key, _blank(model.get("vendor"), model.get("model")))["firmware"] = firmware_reports.results(
            model
        )
    for row in own:
        entry = known.setdefault(row["key"], _blank(row["vendor"], row["model"]))
        entry["own"].append(row)
        entry["also"].add(f"{row['vendor']} {row['model']} {row['about']}")
    _library(library.rows, known)
    return known


def _rank(entry: dict, words: list[str], whole: str) -> tuple | None:
    """How well a model fits the search, lower is better, or None when it doesn't."""
    model, name = _norm(entry["model"]), _norm(f"{entry['vendor']}{entry['model']}")
    text = "|".join([name, *(_norm(a) for a in entry["also"])])
    if whole not in text and not all(w in text for w in words):
        return None
    fit = 0 if whole in (model, name) else 1 if model.startswith(whole) or name.startswith(whole) else 2
    reports = int((entry["rating"] or {}).get("reports") or 0)
    return fit, not entry["own"], -reports, not entry["firmware"], entry["vendor"].lower(), entry["model"].lower()


def _rating(raw: dict | None) -> dict[str, Any] | None:
    """The parts of a rating the page shows, with the faults apart from the praise."""
    if not raw or not raw.get("reports"):
        return None
    tags = raw.get("tags") if isinstance(raw.get("tags"), dict) else {}
    stats = raw.get("stats") if isinstance(raw.get("stats"), dict) else {}
    life = stats.get("battery_months")
    counted = stats.get("battery_samples")
    return {
        "reports": raw["reports"],
        "counts": raw["counts"],
        "verdict": raw.get("verdict"),
        "faults": {t: n for t, n in tags.items() if t in NEGATIVE_TAGS and _count(n)},
        "best_firmware": raw.get("best_firmware"),
        "battery_months": life if isinstance(life, (int, float)) and not isinstance(life, bool) else None,
        # Files from before battery_samples only say how many reports had any measurement at all.
        "battery_samples": counted if _count(counted) else None,
        "comments": [c for c in raw.get("comments") or [] if isinstance(c, dict) and c.get("text")],
    }


def _battery(entry: dict, library: Any) -> list[dict[str, Any]]:
    """The listed batteries, or the one the app would use for such a device (the same model, one battery only)."""
    if entry["battery"]:
        return entry["battery"]
    found = library.lookup({"vendor": entry["vendor"], "model": entry["model"]})
    return [{"type": found[0], "quantity": found[1]}] if found else []


def search(query: Any, data: dict, library: Any, own: list[dict]) -> dict[str, Any]:
    """The models that match a brand, a model number or a name, best match first."""
    text = " ".join(str(query or "").split())[:MAX_QUERY]
    whole = _norm(text)
    out: dict[str, Any] = {
        "query": text,
        "ready": len(whole) >= MIN_QUERY,
        "total": 0,
        "results": [],
        "min_reports": MIN_REPORTS,
        "updated": data.get("updated"),
        "rated": len(data["models"]),
        "batteries": library.count,
    }
    if not out["ready"]:
        return out
    words = [w for w in map(_norm, text.split()) if w]
    ranked = []
    for key, entry in catalogue(data, library, own).items():
        rank = _rank(entry, words, whole)
        if rank is not None:
            ranked.append((rank, key, entry))
    ranked.sort(key=lambda r: r[:2])
    out["total"] = len(ranked)
    out["results"] = [
        {
            "key": key,
            "vendor": entry["vendor"],
            "model": entry["model"],
            "rating": _rating(entry["rating"]),
            "name": entry["name"],
            "battery": _battery(entry, library),
            "firmware": entry["firmware"],
            "own": [{k: v for k, v in row.items() if k not in ("key", "about")} for row in entry["own"]],
        }
        for _, key, entry in ranked[:MAX_RESULTS]
    ]
    return out
