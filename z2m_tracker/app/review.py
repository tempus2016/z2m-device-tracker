"""Review: what the stored history says about a month, three months or the year (Upkeep → Review).

One pure function, `build`, over the saved history. No I/O and no clock of its own.

Periods (local time)
--------------------
month    the last full calendar month
quarter  the last three full calendar months
year     1 January of this year until now, or the whole of an earlier year

What each part is built from, and how far back that goes
--------------------------------------------------------
online, best, worst   each device's outages (the newest 200 per device) and first_seen / removed_at
devices               first_seen, removed_at and successor on the device records
batteries             battery_info.replacements and the battery prices from Settings
score                 the daily network score, kept for 90 days (mesh_score.HISTORY_DAYS)
models                the ranked devices put together by model
messages, solved      the monthly totals (month_totals.py), which start when the app first kept them
happened              the outages, the event log (the newest 3,000 events), the Zigbee2MQTT / coordinator upgrades
                      (the newest 20 per network) and the battery dates

When the history starts inside the period, `since` holds the first day with data and everything is
counted from then. `messages` and `solved` have a `since` of their own. With under MIN_DAYS days in the period, `enough` is False and nothing else is filled.

Devices that count
------------------
Every network and source. Never the coordinator. A removed device counts until it was removed, a stored
device until it was put in storage (as in reliability.py, its time in storage says nothing about it).
A forgotten device has no record left, so it is not counted.

Every device named in the result carries `n`, a number that is the same wherever the device appears,
so the sidebar can write "Device 1" in place of the name when the review is shared, and `model`, which the
shared picture shows instead.
"""

from __future__ import annotations

import re
from collections import Counter
from datetime import date, datetime, timedelta, tzinfo
from typing import Any

import battery_cells
from costs import change_days, parse_price, price_of
from incidents import build_incidents, is_battery
from month_totals import total as month_total
from reliability import model_key
from storage import is_stored
from tracker_base import MAX_OUTAGES
from upgrade_impact import describe
from upgrade_impact import ts as _ts

PERIODS = ("month", "quarter", "year")
YEAR_RE = re.compile(r"20\d\d")
# An IP address, a MAC address or a long run of hex digits.
ADDRESS_RE = re.compile(r"\d{1,3}(?:\.\d{1,3}){3}|(?:[0-9a-f]{2}[:-]){3,}|[0-9a-f]{12,}", re.IGNORECASE)
MIN_DAYS = 7  # fewer days of history than this in the period and there is nothing worth summing up
RANK_SHARE = 0.8  # a device is ranked when it was tracked for this share of the days covered...
RANK_MIN_DAYS = 7  # ...and never for less than this
RANK_ROWS = 3
MIN_WATCH = 3600  # a device watched for under an hour in the period is left out
LONG_BATTERY_MIN_DAYS = 30
ALL_INCIDENTS = 10**6


def bounds(period: str, now: float, tz: tzinfo, year: str | None = None) -> tuple[date, date] | None:
    """First day and the day after the last day of a period, in local time. None for an unknown period.

    `year` ("2025") picks an earlier year for the period "year"; a year to come is unknown."""
    today = datetime.fromtimestamp(now, tz=tz).date()
    this_month = today.replace(day=1)
    if period == "month":
        return _months_back(this_month, 1), this_month
    if period == "quarter":
        return _months_back(this_month, 3), this_month
    if period == "year" and year and year != str(today.year):
        if not YEAR_RE.fullmatch(year) or int(year) > today.year:
            return None
        return date(int(year), 1, 1), date(int(year) + 1, 1, 1)
    if period == "year":
        return today.replace(month=1, day=1), today + timedelta(days=1)
    return None


def _months_back(first: date, months: int) -> date:
    index = first.year * 12 + first.month - 1 - months
    return date(index // 12, index % 12 + 1, 1)


def _midnight(day: date, tz: tzinfo) -> float:
    return datetime(day.year, day.month, day.day, tzinfo=tz).timestamp()


def _local_day(seconds: float, tz: tzinfo) -> date:
    return datetime.fromtimestamp(seconds, tz=tz).date()


def _name(record: dict) -> str:
    return str(record.get("friendly_name") or record.get("ha_name") or record.get("ieee") or "")


def _model(record: dict) -> tuple[str, str] | None:
    """(vendor, model), None when unknown. The shared picture shows models instead of names, so a model that
    is really the device's name or holds an address (some Wi-Fi and Bluetooth devices send one) is unknown."""
    key = model_key(record)
    if key is None:
        return None
    names = {str(record.get(k) or "").strip().casefold() for k in ("friendly_name", "ha_name")} - {""}
    if any(part.strip().casefold() in names or ADDRESS_RE.search(part) for part in key if part):
        return None
    return key


def _model_text(key: tuple[str, str] | None) -> str:
    return " ".join(part for part in key if part) if key else ""


def _records(devices: Any) -> list[dict]:
    values = devices.values() if isinstance(devices, dict) else devices or []
    return [r for r in values if isinstance(r, dict) and r.get("ieee") and r.get("type") != "Coordinator"]


def _watched(record: dict, start: float, end: float) -> tuple[float, float] | None:
    """The part of start..end the device was tracked for (and not removed or in storage)."""
    first = _ts(record.get("first_seen"))
    if first is None:
        return None
    begin = max(start, first)
    outages = record.get("outages") or []
    if len(outages) >= MAX_OUTAGES:
        # Older outages have been dropped, so the time before the oldest one left can't be judged.
        begin = max(begin, _ts(outages[0].get("start")) or begin)
    stop = end
    if record.get("status") == "removed":
        removed = _ts(record.get("removed_at"))
        if removed is None:
            return None
        stop = min(stop, removed)
    if is_stored(record):
        stop = min(stop, _ts(record["stored"].get("since")) or stop)
    return (begin, stop) if stop - begin >= MIN_WATCH else None


def _down(record: dict, begin: float, stop: float) -> tuple[float, int]:
    """Seconds offline between begin and stop, and how many outages started in it."""
    seconds, count = 0.0, 0
    for outage in record.get("outages") or []:
        if not isinstance(outage, dict):
            continue
        at = _ts(outage.get("start"))
        if at is None:
            continue
        until = _ts(outage.get("end")) if outage.get("end") else stop
        seconds += max(0.0, min(until if until is not None else stop, stop) - max(at, begin))
        if begin <= at < stop:
            count += 1
    return seconds, count


def _battery_dates(record: dict) -> tuple[list[date], list[date]]:
    """(days a battery was changed, the same plus the install date), each oldest first, repeats merged."""
    info = record.get("battery_info") or {}
    changes = [str(r.get("date") or "") for r in info.get("replacements") or [] if isinstance(r, dict)]
    return change_days(changes), change_days([*changes, str(info.get("installed") or "")])


def _percent(down: float, watched: float) -> float:
    return round(max(0.0, 100.0 * (1 - down / watched)), 2)


def build(data: dict, period: str, now: float, tz: tzinfo, year: str | None = None) -> dict | None:
    """The review of one period, or None for an unknown period.

    `data` is the saved history: "devices" (by IEEE), "events", "mesh_scores", "upgrades",
    "battery_prices" and "month_totals". Missing keys count as empty. `year` is for the period "year" (bounds).
    """
    limits = bounds(period, now, tz, year)
    if limits is None:
        return None
    first_day, after_day = limits
    all_devices = data.get("devices") or {}
    records = _records(all_devices)
    seen = [s for s in (_ts(r.get("first_seen")) for r in records) if s is not None]
    start, end = _midnight(first_day, tz), min(_midnight(after_day, tz), now)
    origin = min(seen) if seen else None
    result: dict[str, Any] = {
        "period": period,
        "start": first_day.isoformat(),
        "end": (after_day - timedelta(days=1)).isoformat(),
        "since": None,
        "days": 0,
        "enough": False,
        "min_days": MIN_DAYS,
        "years": _years(origin, now, tz),
    }
    if origin is None or origin >= end:
        return result
    # History that starts inside the period: count from then, and say so unless it is the period's first day.
    partial = origin > start
    if partial:
        if origin - start >= 86400:
            result["since"] = _local_day(origin, tz).isoformat()
        start = origin
    covered = (end - start) / 86400
    result["days"] = int(covered)
    if covered < MIN_DAYS:
        return result
    result["enough"] = True
    since_day, last_day = _local_day(start, tz), _local_day(end - 1, tz)

    numbers: dict[str, int] = {}

    def ref(record: dict) -> dict:
        n = numbers.setdefault(record["ieee"], len(numbers) + 1)
        return {"ieee": record["ieee"], "name": _name(record), "model": _model_text(_model(record)), "n": n}

    # ---- time online, and the rows the ranking picks from
    watched_total = down_total = 0.0
    dropouts_total = 0
    rows, windows = [], []
    tracked = added = removed = replaced = 0
    rank_days = max(RANK_MIN_DAYS, covered * RANK_SHARE)
    for record in records:
        first = _ts(record.get("first_seen"))
        # Everything a new install finds on its first day was already there: not "added".
        if first is not None and start <= first < end and not (partial and first - origin < 86400):
            added += 1
        gone = _ts(record.get("removed_at")) if record.get("status") == "removed" else None
        if gone is not None and start <= gone < end:
            if record.get("successor"):
                replaced += 1
            else:
                removed += 1
        window = _watched(record, start, end)
        if window is None:
            continue
        tracked += 1
        windows.append((record, *window))
        seconds = window[1] - window[0]
        down, drops = _down(record, *window)
        watched_total += seconds
        down_total += down
        dropouts_total += drops
        if record.get("status") == "active" and not is_stored(record) and seconds / 86400 >= rank_days:
            rows.append((record, _percent(down, seconds), drops, int(seconds / 86400), down, seconds))
    result["devices"] = {"tracked": tracked, "added": added, "removed": removed, "replaced": replaced}
    # How many there are today: only for the year still going, as nothing says how many an earlier one ended with.
    if period == "year" and end >= now:
        result["devices"]["now"] = sum(1 for r in records if r.get("status") == "active" and not is_stored(r))
    result["online"] = (
        {"percent": _percent(down_total, watched_total), "devices": tracked, "dropouts": dropouts_total}
        if watched_total
        else None
    )

    # ---- messages and solved problems, from the monthly totals: each says from when it was counted
    for kind in ("messages", "solved"):
        result[kind] = month_total(data.get("month_totals"), kind, first_day, last_day, tz)

    # ---- batteries changed
    prices = data.get("battery_prices") if isinstance(data.get("battery_prices"), dict) else {}
    by_type: Counter = Counter()
    changed_by: dict[str, int] = {}
    cost, unpriced, any_battery = 0.0, set(), False
    for record in records:
        if not is_battery(record):
            continue
        any_battery = True
        info = record.get("battery_info") or {}
        count = sum(1 for day in _battery_dates(record)[0] if since_day <= day <= last_day)
        if not count:
            continue
        changed_by[record["ieee"]] = count
        try:
            quantity = max(1, int(info.get("quantity") or 1))
        except (TypeError, ValueError):
            quantity = 1
        btype = str(info.get("type") or "")
        by_type[btype] += count * quantity
        # Numbered rechargeable cells cost nothing to put in.
        bought = battery_cells.bought_days(info.get("replacements"))
        count = sum(1 for day in change_days(bought) if since_day <= day <= last_day)
        price = price_of(prices, btype)
        if not count:
            continue
        if price is None:
            unpriced.add(btype)
        else:
            cost += count * quantity * price
    marks = Counter(mark for mark in (parse_price((r.get("asset") or {}).get("price"))[1] for r in records) if mark)
    total = sum(by_type.values())
    result["batteries"] = (
        {
            "count": total,
            "types": [{"type": k, "count": v} for k, v in sorted(by_type.items(), key=lambda i: (-i[1], i[0]))],
            # A cost only when every type changed has a price: a part total would read as the whole.
            "cost": round(cost, 2) if total and not unpriced else None,
            "currency": marks.most_common(1)[0][0] if marks else "",
        }
        if any_battery
        else None
    )

    # ---- most and least reliable
    def row(item: tuple) -> dict:
        record, percent, drops, days, *_ = item
        return {
            **ref(record),
            "online": percent,
            "dropouts": drops,
            "days": days,
            "batteries": changed_by.get(record["ieee"], 0),
        }

    best = sorted(rows, key=lambda i: (-i[1], i[2], -i[3], _name(i[0]).lower()))[:RANK_ROWS]
    taken = {i[0]["ieee"] for i in best}
    worst = [i for i in sorted(rows, key=lambda i: (i[1], -i[2], _name(i[0]).lower())) if i[1] < 100]
    result["best"] = [row(i) for i in best]
    result["worst"] = [row(i) for i in worst if i[0]["ieee"] not in taken][:RANK_ROWS]
    result["rank_days"] = round(rank_days)

    result["models"] = _models(rows)

    # ---- network score by month
    result["score"] = _score(data.get("mesh_scores"), since_day, last_day)

    # ---- what happened
    events = [e for e in data.get("events") or [] if isinstance(e, dict)]
    times = [s for s in (_ts(e.get("time")) for e in events) if s is not None]
    log_start = min(times) if times else None
    # The event log is capped, so on a busy network it can start after the period does.
    result["log_since"] = _local_day(log_start, tz).isoformat() if log_start and log_start > start + 86400 else None
    inside = [e for e in events if start <= (_ts(e.get("time")) or 0) < end]
    happened: dict[str, Any] = {}

    cuts = [
        i
        for i in build_incidents(inside, all_devices if isinstance(all_devices, dict) else {}, limit=ALL_INCIDENTS)
        if i.get("cause") == "power_loss"
    ]
    if cuts:
        longest = max(cuts, key=lambda i: (_ts(i.get("last")) or 0) - (_ts(i.get("start")) or 0))
        happened["power_cuts"] = {
            "count": len(cuts),
            "longest_start": longest.get("start"),
            "longest_seconds": round((_ts(longest.get("last")) or 0) - (_ts(longest.get("start")) or 0)),
        }

    updated = [e for e in inside if e.get("kind") == "firmware updated"]
    if updated:
        happened["firmware"] = {"count": len(updated), "devices": len({e.get("ieee") for e in updated})}

    upgrades = [
        u
        for items in (data.get("upgrades") or {}).values()
        for u in (items if isinstance(items, list) else [])
        if isinstance(u, dict) and start <= (_ts(u.get("at")) or 0) < end
    ]
    if upgrades:
        verdicts = [describe(u, u.get("after"), now)["verdict"] for u in upgrades]
        happened["upgrades"] = {
            "count": len(upgrades),
            "judged": sum(1 for v in verdicts if v),
            "worse": sum(1 for v in verdicts if v == "worse"),
        }

    longest_run: tuple[int, dict, bool] | None = None
    hungriest: tuple[float, dict, int] | None = None
    for record in records:
        if record.get("status") != "active" or not is_battery(record):
            continue
        changes, points = _battery_dates(record)
        if not points:
            continue
        runs = [((b - a).days, False) for a, b in zip(points, points[1:], strict=False) if since_day <= b <= last_day]
        if points[-1] <= last_day and not is_stored(record):
            runs.append(((last_day - points[-1]).days, True))
        for days, going in runs:
            if days >= LONG_BATTERY_MIN_DAYS and (longest_run is None or days > longest_run[0]):
                longest_run = (days, record, going)
        gaps = [(b - a).days for a, b in zip(points, points[1:], strict=False)]
        if gaps and any(since_day <= day <= last_day for day in changes):
            every = sum(gaps) / len(gaps)
            if hungriest is None or every < hungriest[0]:
                hungriest = (every, record, len(changes))
    if longest_run:
        days, record, going = longest_run
        happened["longest_battery"] = {
            **ref(record),
            "days": days,
            "type": str((record.get("battery_info") or {}).get("type") or ""),
            "ongoing": going,
        }
    if hungriest and not (longest_run and hungriest[1]["ieee"] == longest_run[1]["ieee"]):
        every, record, count = hungriest
        happened["hungriest"] = {**ref(record), "every_days": round(every), "changes": count}
    outage = _longest_outage(windows)
    if outage:
        record, at, seconds, going = outage
        happened["longest_outage"] = {
            **ref(record),
            "start": datetime.fromtimestamp(at, tz=tz).isoformat(timespec="seconds"),
            "seconds": round(seconds),
            "ongoing": going and end >= now,
        }
    months = _months(records, start, end, tz)
    if len(months) > 1 and months[0]["online"] != months[-1]["online"]:
        happened["months"] = {"best": months[0], "worst": months[-1]}
    if period == "year":
        happened["first_seen"] = _local_day(origin, tz).isoformat()
    result["happened"] = happened
    return result


def _years(origin: float | None, now: float, tz: tzinfo) -> list[int]:
    """The years to choose from, newest first: this one, and the earlier ones with MIN_DAYS of history."""
    this_year = _local_day(now, tz).year
    first = this_year if origin is None else _local_day(origin, tz).year
    return [this_year] + [
        year
        for year in range(this_year - 1, first - 1, -1)
        if _midnight(date(year + 1, 1, 1), tz) - (origin or 0) >= MIN_DAYS * 86400
    ]


def _models(rows: list[tuple]) -> dict[str, list[dict]]:
    """The ranked devices put together by model: most and least reliable. Empty with only one model."""
    groups: dict[tuple[str, str], list[float]] = {}
    for record, _, drops, _, down, seconds in rows:
        key = _model(record)
        if key is not None:
            group = groups.setdefault(key, [0, 0, 0.0, 0.0])
            for i, value in enumerate((1, drops, down, seconds)):
                group[i] += value
    if len(groups) < 2:
        return {"best": [], "worst": []}
    models = [
        {"model": _model_text(key), "devices": n, "dropouts": drops, "online": _percent(down, seconds)}
        for key, (n, drops, down, seconds) in groups.items()
    ]
    # Between equals the model with more devices has proved more.
    best = sorted(models, key=lambda m: (-m["online"], m["dropouts"], -m["devices"], m["model"].lower()))[:RANK_ROWS]
    worst = sorted(models, key=lambda m: (m["online"], -m["dropouts"], m["model"].lower()))
    if len(models) <= RANK_ROWS:
        best = best[:1]  # so a small home still has a troublesome one to name
    return {"best": best, "worst": [m for m in worst if m["online"] < 100 and m not in best][:RANK_ROWS]}


def _longest_outage(windows: list[tuple[dict, float, float]]) -> tuple[dict, float, float, bool] | None:
    """(device, start, seconds, not over yet) of the longest outage, counting only the part inside each window."""
    longest = None
    for record, begin, stop in windows:
        for outage in record.get("outages") or []:
            at = _ts(outage.get("start")) if isinstance(outage, dict) else None
            if at is None:
                continue
            until = _ts(outage.get("end")) if outage.get("end") else None
            first = max(at, begin)
            seconds = min(stop if until is None else until, stop) - first
            if seconds > 0 and (longest is None or seconds > longest[2]):
                longest = (record, first, seconds, until is None and record.get("status") == "active")
    return longest


def _months(records: list[dict], start: float, end: float, tz: tzinfo) -> list[dict]:
    """Time online over all devices per calendar month, best first. A month needs MIN_DAYS days in the period."""
    out = []
    first = _local_day(start, tz).replace(day=1)
    while _midnight(first, tz) < end:
        after = _months_back(first, -1)
        begin, stop = max(start, _midnight(first, tz)), min(end, _midnight(after, tz))
        if stop - begin >= MIN_DAYS * 86400:
            watched = down = 0.0
            for record in records:
                window = _watched(record, begin, stop)
                if window:
                    watched += window[1] - window[0]
                    down += _down(record, *window)[0]
            if watched:
                out.append({"month": f"{first:%Y-%m}", "online": _percent(down, watched)})
        first = after
    return sorted(out, key=lambda m: (-m["online"], m["month"]))


def _score(raw: Any, since_day: date, last_day: date) -> dict | None:
    """The daily network score in the period: the mean over the networks per day, and of those per month."""
    by_day: dict[str, list[float]] = {}
    for rows in (raw or {}).values() if isinstance(raw, dict) else []:
        for item in rows if isinstance(rows, list) else []:
            if (
                isinstance(item, list)
                and len(item) >= 2
                and isinstance(item[0], str)
                and isinstance(item[1], (int, float))
                and not isinstance(item[1], bool)
                and since_day.isoformat() <= item[0] <= last_day.isoformat()
            ):
                by_day.setdefault(item[0], []).append(float(item[1]))
    if not by_day:
        return None
    days = [[day, round(sum(v) / len(v), 1)] for day, v in sorted(by_day.items())]
    months: dict[str, list[float]] = {}
    for day, value in days:
        months.setdefault(day[:7], []).append(value)
    return {
        "days": days,
        "months": [{"month": m, "score": round(sum(v) / len(v)), "days": len(v)} for m, v in sorted(months.items())],
        # Daily scores are kept for 90 days, so a long period starts later than the rest of the review.
        "since": days[0][0] if days[0][0] > (since_day + timedelta(days=1)).isoformat() else None,
    }
