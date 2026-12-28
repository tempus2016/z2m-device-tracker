"""Community firmware reports: did one firmware version work, or did it break something, per device model.

A report travels the same way as a device rating (community.py): the page shows it, the user posts it
as a GitHub issue with the rating form, scripts/community_ratings.py checks it and counts it once a
week, and the counts ship in community_ratings.json, next to the ratings, under `firmware`:

    {model key: {"vendor", "model", "versions": {version: {"build", "worked", "broke", "faults", "latest"}}}}

A report holds the manufacturer, the model, the version (with its build when known) and the fixed
choices below. It has no comment, no reporter code and nothing about the device or the home: one
GitHub account counts once per model and version.

This module holds the report format (shared with the script) and the lookups. Pure functions, no I/O.
The text comes from strangers: validate() checks it before it is counted, result() again before it is shown.
"""

from __future__ import annotations

import re
import statistics
from typing import Any
from urllib.parse import urlencode

from community import (
    ISSUE_URL,
    SCHEMA,
    TEMPLATE,
    _count,
    _norm,
    _version_key,
    clean_value,
    model_key,
    record_model,
    report_text,
)

TYPE = "firmware"
OUTCOMES = ("worked", "broke")
# What an update can break, in the order the dialog shows them. Labels: fwreport.fault.<key> in the i18n files.
FAULTS = (
    "drops_off",
    "stopped_working",
    "lost_feature",
    "wrong_readings",
    "slow_response",
    "battery_drain",
    "lost_settings",
)
VERSION_RE = re.compile(r"[0-9A-Za-z][0-9A-Za-z._+() -]{0,39}")


def clean_version(value: Any) -> str | None:
    """A version as plain text, or None when it is missing or holds anything a version doesn't."""
    if value is None or isinstance(value, bool) or value == -1:
        return None
    text = str(value).strip()
    return text if VERSION_RE.fullmatch(text) else None


# ------------------------------------------------------------------ one report


def last_updates(history: Any) -> dict[str, dict]:
    """{ieee: {"version", "build"}} for the newest update of each device that succeeded.

    A failed try after it is passed over: the device still runs the version from before."""
    out: dict[str, dict | None] = {}
    for entry in reversed(history if isinstance(history, list) else []):
        ieee = entry.get("ieee") if isinstance(entry, dict) else None
        if not ieee or ieee in out or entry.get("result") != "ok":
            continue
        version = clean_version(entry.get("to"))
        out[ieee] = {"version": version, "build": clean_version(entry.get("to_build"))} if version else None
    return {ieee: update for ieee, update in out.items() if update}


def report_key(record: dict) -> str | None:
    """The key a device's reports are counted under, or None when its maker or model isn't known."""
    vendor, model = record_model(record) or ("", "")
    return model_key(vendor, model) if _norm(vendor) and _norm(model) else None


def build(record: dict, update: dict, choice: dict) -> dict[str, Any]:
    """The report on one update, as it will be posted, and the GitHub link that posts it.

    `problems` names the choices still to be made: the outcome, or what broke.
    """
    vendor, model = record_model(record) or ("", "")
    outcome = choice.get("outcome") if choice.get("outcome") in OUTCOMES else ""
    picked = choice.get("faults") if isinstance(choice.get("faults"), list) else []
    faults = [f for f in FAULTS if f in picked] if outcome == "broke" else []
    fields: list[tuple[str, Any]] = [
        ("schema", SCHEMA),
        ("type", TYPE),
        ("vendor", vendor),
        ("model", model),
        ("version", update["version"]),
    ]
    if update.get("build"):
        fields.append(("build", update["build"]))
    fields.append(("outcome", outcome))
    if faults:
        fields.append(("faults", faults))
    title = f"Firmware: {clean_value(vendor)} {clean_value(model)} {update['version']} ({outcome})"
    text = report_text(fields)
    return {
        "title": title,
        "text": text,
        "url": f"{ISSUE_URL}?{urlencode({'template': TEMPLATE, 'title': title, 'report': text})}",
        "problems": ["outcome"] if not outcome else ["faults"] if outcome == "broke" and not faults else [],
    }


def is_firmware(report: dict[str, str]) -> bool:
    """True for a parsed report about firmware, False for a device rating (which has no type)."""
    return (report.get("type") or "").strip().lower() == TYPE


def validate(report: dict[str, str]) -> tuple[dict[str, Any] | None, list[str]]:
    """Checks a parsed report. Returns the clean report, or None and the reasons it was refused."""
    errors: list[str] = []
    if report.get("schema") != str(SCHEMA):
        errors.append(f"schema must be {SCHEMA}")
    clean: dict[str, Any] = {"type": TYPE}
    for key in ("vendor", "model"):
        clean[key] = clean_value(report.get(key))
        if not _norm(clean[key]):
            errors.append(f"{key} is missing")
    clean["version"] = clean_version(report.get("version"))
    if clean["version"] is None:
        errors.append("version is missing or isn't a firmware version")
    clean["build"] = clean_version(report.get("build"))
    clean["outcome"] = (report.get("outcome") or "").strip().lower()
    if clean["outcome"] not in OUTCOMES:
        errors.append("outcome must be one of " + ", ".join(OUTCOMES))
    faults = {f.strip().lower() for f in (report.get("faults") or "").split(",") if f.strip()}
    if faults - set(FAULTS):
        errors.append("faults must be from " + ", ".join(FAULTS))
    if clean["outcome"] == "broke" and not faults:
        errors.append("faults is missing")
    if clean["outcome"] == "worked" and faults:
        errors.append("a report that it worked can't name faults")
    clean["faults"] = [f for f in FAULTS if f in faults]
    return (None, errors) if errors else (clean, [])


# ------------------------------------------------------------------ counting


def aggregate(reports: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """The `firmware` part of the ratings file, from validated reports (one per person per version)."""
    groups: dict[str, dict[str, list[dict]]] = {}
    for report in reports:
        versions = groups.setdefault(model_key(report["vendor"], report["model"]), {})
        versions.setdefault(report["version"], []).append(report)
    models = {}
    for key, versions in sorted(groups.items()):
        every = [r for items in versions.values() for r in items]
        models[key] = {
            "vendor": statistics.mode([r["vendor"] for r in every]),
            "model": statistics.mode([r["model"] for r in every]),
            "versions": {
                version: _tally(versions[version]) for version in sorted(versions, key=_version_key, reverse=True)
            },
        }
    return models


def _tally(items: list[dict]) -> dict[str, Any]:
    builds = [r["build"] for r in items if r.get("build")]
    faults = {f: sum(1 for r in items if f in r["faults"]) for f in FAULTS}
    return {
        "build": statistics.mode(builds) if builds else None,
        **{outcome: sum(1 for r in items if r["outcome"] == outcome) for outcome in OUTCOMES},
        "faults": {f: n for f, n in sorted(faults.items(), key=lambda kv: -kv[1]) if n},
        "latest": max((r.get("date") or "" for r in items), default="") or None,
    }


# ------------------------------------------------------------------ reading the counts


def _entry(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict) or not all(_count(raw.get(o)) for o in OUTCOMES) or not raw["worked"] + raw["broke"]:
        return None
    faults = raw.get("faults") if isinstance(raw.get("faults"), dict) else {}
    return {
        "build": clean_version(raw.get("build")),
        "worked": raw["worked"],
        "broke": raw["broke"],
        "faults": {f: n for f, n in faults.items() if f in FAULTS and _count(n) and n},
    }


def models(data: dict) -> dict[str, dict]:
    """The `firmware` part of a ratings file. Empty for a file from before firmware reports."""
    found = data.get("firmware")
    return {k: v for k, v in found.items() if isinstance(v, dict)} if isinstance(found, dict) else {}


def results(model: Any) -> list[dict[str, Any]]:
    """Every version of one model that has reports, in the file's order (newest version first)."""
    versions = model.get("versions") if isinstance(model, dict) else None
    out = []
    for version, raw in versions.items() if isinstance(versions, dict) else ():
        entry = _entry(raw)
        if entry and clean_version(version):
            out.append({"version": version, **entry})
    return out


def result(data: dict, record: dict, version: Any) -> dict[str, Any] | None:
    """What others reported about one version for a device's model, or None when nobody did.

    The maker has to match too: two makers can use one model name for devices that share no firmware.
    """
    key, wanted = report_key(record), clean_version(version)
    if key is None or wanted is None:
        return None
    return next((r for r in results(models(data).get(key)) if r["version"] == wanted), None)
