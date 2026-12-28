"""Which battery brand costs least per month, from the user's own battery changes.

A life is the time from one change to the next on one device, and belongs to the brand put in at its
start. A battery changed early (battery_day.EARLY_DAYS) didn't run out, so it is no life; neither is one
under MIN_LIFE_DAYS (a bad cell or a test). Rechargeables are left out: they are charged, not bought again.

Two brands are only held against each other inside the same device model with the same battery type, so a
hungry device can't make a brand look bad. A model counts when both brands were used up in it, and each
brand needs VERDICT_MIN lives in such models. Battery lives vary by ratio, not by days, so the sum is done
on logarithms: log(life) = the model's own level + the brand's, by least squares. The answer is called
clear when the difference is at least CLEAR and larger than what chance gives (a 90 % interval).
"""

from __future__ import annotations

import math
from itertools import combinations
from typing import Any

from costs import MAX_BATTERY_PRICE, MAX_BATTERY_TYPES

VERDICT_MIN = 3
CLEAR = 0.15
MONTH_DAYS = 30.44
# Student's t for a two-sided 90 % interval, by degrees of freedom; TAIL above the last one.
T90 = {1: 6.31, 2: 2.92, 3: 2.35, 4: 2.13, 5: 2.02, 6: 1.94, 7: 1.89, 8: 1.86, 9: 1.83, 10: 1.81}
T90_TAIL = 1.8
MAX_BRANDS = 50


def clean_brand_prices(raw: Any) -> dict[str, dict[str, float]]:
    """{battery type: {brand: price of one battery}} from untrusted data. Bad entries are dropped."""
    out: dict[str, dict[str, float]] = {}
    if not isinstance(raw, dict):
        return out
    for btype, brands in raw.items():
        name = str(btype or "").strip()[:40]
        if not name or not isinstance(brands, dict) or len(out) >= MAX_BATTERY_TYPES:
            continue
        kept = {}
        for brand, price in brands.items():
            label = str(brand or "").strip()[:40]
            if not label or isinstance(price, bool) or not isinstance(price, (int, float)):
                continue
            if math.isfinite(price) and 0 <= price <= MAX_BATTERY_PRICE and len(kept) < MAX_BRANDS:
                kept[label] = round(float(price), 2)
        if kept:
            out[name] = kept
    return out


def cost_per_month(price: float | None, days: list[int]) -> float | None:
    """What one battery costs a month over its average life. None without a price or with too few lives."""
    if price is None or len(days) < VERDICT_MIN:
        return None
    return price / (sum(days) / len(days) / MONTH_DAYS)


def _difference(first: dict[Any, list[float]], second: dict[Any, list[float]]) -> tuple[float, float] | None:
    """(log of the first brand's life over the second's, the margin of error), from logs of lives per model."""
    shared = first.keys() & second.keys()
    if sum(len(first[m]) for m in shared) < VERDICT_MIN or sum(len(second[m]) for m in shared) < VERDICT_MIN:
        return None

    def mean(values: list[float]) -> float:
        return sum(values) / len(values)

    # sorted by repr: a set's order would change the last digits between runs
    models = sorted(shared, key=repr)
    weight = {m: len(first[m]) * len(second[m]) / (len(first[m]) + len(second[m])) for m in models}
    total = sum(weight.values())
    diff = sum(weight[m] * (mean(first[m]) - mean(second[m])) for m in models) / total
    squares, count = 0.0, 0
    for m in models:
        # Take the brand's part off, then what is left around the model's own level is the noise.
        level = [x - diff for x in first[m]] + second[m]
        squares += sum((x - mean(level)) ** 2 for x in level)
        count += len(level)
    free = count - len(models) - 1
    return diff, T90.get(free, T90_TAIL) * math.sqrt(squares / free / total)


def compare(lives: dict[str, dict[Any, list[int]]], prices: dict[str, float | None]) -> list[dict]:
    """Every pair of brands with enough lives in the same models. lives: brand -> model -> days.

    `best` is the cheaper one a month when both prices are known (`basis` "cost"), else the one that lasts
    longer ("life"). `life_pct` is how much longer (or, below zero, shorter) the best lasts, `cost_pct` how
    much less it costs a month. `clear` is False when the difference is small or could be chance."""
    logs = {
        brand: {m: [math.log(d) for d in days if d > 0] for m, days in models.items() if days}
        for brand, models in lives.items()
    }
    out = []
    for a, b in combinations(sorted(logs, key=str.casefold), 2):
        found = _difference(logs[a], logs[b])
        if found is None:
            continue
        life, margin = found
        price_a, price_b = prices.get(a), prices.get(b)
        # A price of 0 has no ratio: batteries that came free are compared by life.
        by_cost = bool(price_a and price_b)
        gain = life - math.log(price_a / price_b) if by_cost else life
        if gain < 0:
            a, b, life, gain = b, a, -life, -gain
        shared = logs[a].keys() & logs[b].keys()
        out.append(
            {
                "best": a,
                "other": b,
                "basis": "cost" if by_cost else "life",
                "clear": gain >= math.log(1 + CLEAR) and gain > margin,
                "life_pct": round((math.exp(life) - 1) * 100),
                "cost_pct": round((1 - math.exp(-gain)) * 100) if by_cost else None,
                "best_lives": sum(len(logs[a][m]) for m in shared),
                "other_lives": sum(len(logs[b][m]) for m in shared),
                "models": len(shared),
            }
        )
    out.sort(key=lambda x: not x["clear"])
    return out
