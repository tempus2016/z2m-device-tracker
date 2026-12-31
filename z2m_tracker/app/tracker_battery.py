"""Battery records: replacements, stock, prices, brands, shopping.

Part of Tracker (tracker.py): these methods use its lock, data and metrics.
"""

from __future__ import annotations

import json
import logging
import math
import re
import time
from datetime import date as date_cls
from datetime import datetime, timedelta
from functools import cache
from pathlib import Path
from typing import Any

import battery_cells
import battery_cold
import battery_day
import battery_trust
import energy_use
from battery_model import MIN_LIFE_DAYS, model_estimate, model_key, model_table, with_model_estimate
from battery_verdict import clean_brand_prices, compare, cost_per_month
from community import record_model
from costs import MAX_BATTERY_PRICE, clean_battery_prices, price_of, running_costs
from health import (
    limit_of,
)
from tracker_base import (
    BRAND_MIN_INTERVALS,
    MAX_BRAND,
    MAX_BRANDS,
    MAX_STOCK,
    STATUS_ACTIVE,
    STOCK_WINDOW_DAYS,
    UNKNOWN_BATTERY_TYPE,
    _brand_list,
    _display_name,
    _max_time,
    _min_time,
    _now,
    _text,
)

# Below this battery level (%) a device gets no estimate from its model.
MODEL_MIN_LEVEL = 50

_LOGGER = logging.getLogger("z2m_tracker")

I18N_DIR = Path(__file__).parent / "www" / "i18n"


@cache
def rechargeable_names() -> frozenset[str]:
    """The device page's "Rechargeable (built-in)" type in every sidebar language, casefolded.

    Read once, best effort: a missing or broken language file is skipped.
    """
    names = set()
    for file in sorted(I18N_DIR.glob("*.json")):
        try:
            value = json.loads(file.read_text(encoding="utf-8")).get("battery.rechargeable")
        except (OSError, ValueError, AttributeError):
            continue
        if isinstance(value, str) and value.strip():
            names.add(value.strip().casefold())
    return frozenset(names)


def battery_is_rechargeable(record: dict, info: dict) -> bool:
    """True when the device's battery is recharged rather than replaced.

    The device's own switch (battery_info["rechargeable"]) wins, then numbered cells in it now
    (battery_cells.py); otherwise the battery type says so.
    `info` is the device's battery summary, or anything with its effective `type`.
    """
    stored = (record.get("battery_info") or {}).get("rechargeable")
    if isinstance(stored, bool):
        return stored
    if battery_cells.holds((record.get("battery_info") or {}).get("replacements")):
        return True
    btype = str(info.get("type") or "").strip().casefold()
    return bool(btype) and (btype.startswith("rechargeable") or btype in rechargeable_names())


class BatteryMixin:
    # ---------------------------------------------------------------- battery

    def battery_unreliable(self, ieee: str) -> bool:
        """True when the user marked this device's battery level as not to be trusted."""
        record = self.data["devices"].get(ieee) or {}
        return bool((record.get("battery_info") or {}).get("unreliable"))

    def _battery_jump(self, record: dict, date: str, before: float, after: float) -> bool:
        """A battery level that rose sharply: record a replacement, ask first, or ignore it. True if anything changed."""
        info = record.get("battery_info") or {}
        if info.get("unreliable") or not self.options.get("battery_auto_detect", True):
            return False
        note = f"Battery went from {before:.0f}% to {after:.0f}%"
        if not self.options.get("battery_confirm_detected", False):
            self._record_replacement(record, date, "Detected", note)
            return True
        pending = info.get("pending")
        if isinstance(pending, dict) and pending.get("date") == date:
            return False
        record.setdefault("battery_info", {})["pending"] = {"date": date, "note": note}
        self._add_event(
            _now(),
            record.get("instance") or "unknown",
            record["ieee"],
            record.get("friendly_name"),
            "battery change suggested",
            f"{note}. Confirm or dismiss it on the device's page.",
        )
        return True

    def resolve_battery_pending(self, ieee: str, confirm: bool) -> bool:
        """Confirm (record it as a replacement) or dismiss a detected battery change waiting for the user."""
        with self.lock:
            record = self.data["devices"].get(ieee)
            info = (record or {}).get("battery_info") or {}
            pending = info.pop("pending", None)
            if not isinstance(pending, dict):
                return False
            if confirm and re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(pending.get("date") or "")):
                self._record_replacement(record, pending["date"], "Detected", str(pending.get("note") or ""))
            self._changed(structural=True)
            return True

    def set_battery_unreliable(self, ieee: str, unreliable: Any) -> bool:
        """Mark a device's battery level as unreliable: no detected replacements and no estimate."""
        if not isinstance(unreliable, bool):
            return False
        with self.lock:
            record = self.data["devices"].get(ieee)
            if record is None:
                return False
            info = record.setdefault("battery_info", {})
            if unreliable:
                info["unreliable"] = True
                info.pop("pending", None)
            else:
                info.pop("unreliable", None)
            self._changed(structural=True)
            return True

    def set_battery_rechargeable(self, ieee: str, value: Any) -> bool:
        """Mark a device's battery as rechargeable (True) or not (False); None goes back to automatic."""
        if value is not None and not isinstance(value, bool):
            return False
        with self.lock:
            record = self.data["devices"].get(ieee)
            if record is None:
                return False
            info = record.setdefault("battery_info", {})
            if value is None:
                info.pop("rechargeable", None)
            else:
                info["rechargeable"] = value
            self._changed(structural=True)
            return True

    def _record_replacement(
        self,
        record: dict,
        date: str,
        source: str,
        note: str = "",
        brand: str | None = None,
        early: bool = False,
        cells: list[str] | None = None,
    ) -> dict:
        info = record.setdefault("battery_info", {})
        # Recording a change answers any detected change still waiting to be confirmed.
        info.pop("pending", None)
        replacements = info.setdefault("replacements", [])
        entry = {"date": date, "source": source, "note": note[:200], "recorded": _now()}
        brand = _text(brand, MAX_BRAND)
        if brand:
            entry["brand"] = brand
        if early:
            # It was changed with life left in it (battery day): not a life to judge a brand or a model by.
            entry["early"] = True
        if replacements and replacements[-1].get("date") == date and source == "Detected":
            return replacements[-1]
        replacements.append(entry)
        if self.data.get("battery_cells"):
            entry["cells_at"] = self._cells_stamp()
        if cells:
            self._put_cells(record, entry, cells)
        else:
            self._take_from_stock(record, entry)
        replacements.sort(key=lambda r: r.get("date") or "")
        over = replacements[: max(0, len(replacements) - 50)]
        if over:
            self._cells_archive(record["ieee"], over)
            del replacements[: len(over)]
        self._add_event(
            _now(),
            record.get("instance") or "unknown",
            record["ieee"],
            record.get("friendly_name"),
            "battery replaced",
            f"{date}{f' · {note}' if note else ''}{self.cells_text(cells)} ({source.lower()})",
        )
        self._note_battery_repair(record, date)
        return entry

    def _stock_key(self, btype: str) -> str | None:
        """The stock entry for a battery type, matched without regard to case. None when it isn't stocked."""
        wanted = (btype or "").strip().casefold()
        if not wanted:
            return None
        for key in self.data.get("battery_stock") or {}:
            if key.casefold() == wanted:
                return key
        return None

    def _take_from_stock(self, record: dict, entry: dict) -> None:
        """Take one change's batteries from stock, once per change, never below zero."""
        info = self.battery_summary(record)
        key = self._stock_key(info["type"])
        if key is None:
            return
        try:
            day = date_cls.fromisoformat(str(entry.get("date"))[:10])
        except ValueError:
            return
        today = datetime.fromtimestamp(time.time(), tz=self.local_tz).date()
        if (today - day).days > STOCK_WINDOW_DAYS:
            return
        for other in (record.get("battery_info") or {}).get("replacements") or []:
            if other is entry or "stock_used" not in other:
                continue
            try:
                other_day = date_cls.fromisoformat(str(other.get("date"))[:10])
            except ValueError:
                continue
            if abs((other_day - day).days) <= STOCK_WINDOW_DAYS:
                return
        stock = self.data["battery_stock"]
        used = min(int(stock.get(key) or 0), int(info["quantity"] or 1))
        stock[key] = int(stock.get(key) or 0) - used
        entry["stock_used"] = used
        entry["stock_type"] = key

    def _back_to_stock(self, entry: dict) -> None:
        """Undo a change's hold on the stock (recorded by mistake): its batteries go back in the drawer."""
        used = entry.get("stock_used")
        if isinstance(used, int) and used > 0:
            stock = self.data.setdefault("battery_stock", {})
            key = self._stock_key(str(entry.get("stock_type") or "")) or str(entry.get("stock_type") or "")
            if key:
                stock[key] = min(MAX_STOCK, int(stock.get(key) or 0) + used)
            entry["stock_used"] = 0

    def _known_battery_type(self, name: str) -> str | None:
        """A device's spelling of this battery type ("aaa" -> "AAA"), so new stock matches the shopping list."""
        wanted = name.casefold()
        for record in self.data["devices"].values():
            if self.is_battery_device(record):
                btype = self.battery_summary(record)["type"]
                if btype and btype.casefold() == wanted:
                    return btype
        return None

    def set_battery_stock(self, btype: str, count: Any = None, delta: Any = None) -> dict:
        """Set the spare count for a battery type (`count`), or add to it (`delta`, may be negative)."""
        name = str(btype or "").strip()[:40]
        if not name or name.casefold() == UNKNOWN_BATTERY_TYPE.casefold():
            return {"ok": False, "error": "Give a battery type, for example CR2032"}

        def whole(value: Any) -> int | None:
            if isinstance(value, bool):
                return None
            try:
                number = float(value)
            except (TypeError, ValueError):
                return None
            return int(number) if math.isfinite(number) and number == int(number) else None

        with self.lock:
            stock = self.data.setdefault("battery_stock", {})
            key = self._stock_key(name) or self._known_battery_type(name) or name
            current = int(stock.get(key) or 0)
            if count is not None:
                value = whole(count)
                if value is None:
                    return {"ok": False, "error": "Count must be a whole number"}
                new = value
            elif delta is not None:
                step = whole(delta)
                if step is None:
                    return {"ok": False, "error": "Change must be a whole number"}
                new = current + step
            else:
                return {"ok": False, "error": "Give a count or a change"}
            stock[key] = max(0, min(MAX_STOCK, new))
            self._changed(structural=True)
            return {"ok": True, "type": key, "count": stock[key]}

    def set_battery_prices(self, prices: Any) -> dict:
        """Replace the price per battery type (Settings). Types left out or set to null are removed."""
        if not isinstance(prices, dict):
            return {"ok": False, "error": "Give prices as {type: price}"}
        with self.lock:
            self.data["battery_prices"] = clean_battery_prices({k: v for k, v in prices.items() if v is not None})
            self._changed(structural=True)
            return {"ok": True, "prices": dict(self.data["battery_prices"])}

    def set_brand_price(self, btype: Any, brand: Any, price: Any) -> dict:
        """The price of one battery of a brand and type. None goes back to the price of the type."""
        btype, brand = _text(btype, 40), _text(brand, MAX_BRAND)
        if not btype or not brand or btype.casefold() == UNKNOWN_BATTERY_TYPE.casefold():
            return {"ok": False, "error": "Give a battery type and a brand"}
        if price is not None and (
            isinstance(price, bool) or not isinstance(price, (int, float)) or not 0 <= price <= MAX_BATTERY_PRICE
        ):
            return {"ok": False, "error": f"The price must be from 0 to {MAX_BATTERY_PRICE:g}"}
        with self.lock:
            self._put_brand_price(btype, brand, price)
            self._changed(structural=True)
        return {"ok": True}

    def _put_brand_price(self, btype: str, brand: str, price: float | None) -> None:
        """Store or clear one brand price, matched without regard to case. Call with the lock held."""
        prices = clean_brand_prices(self.data.get("battery_brand_prices"))
        tkey = next((k for k in prices if k.casefold() == btype.casefold()), btype)
        kept = {k: v for k, v in prices.get(tkey, {}).items() if k.casefold() != brand.casefold()}
        if price is not None:
            kept[brand] = price
        prices[tkey] = kept
        self.data["battery_brand_prices"] = clean_brand_prices(prices)

    def battery_day(self, day: Any, months: Any) -> dict:
        """What to change on one battery day (battery_day.py). The day is used and forgotten."""
        today = self._today()
        chosen, error = battery_day.when(day, months, today)
        if chosen is None:
            return {"ok": False, "error": error}
        page = json.loads(self.snapshot_json())
        with self.lock:
            fresh = [r["ieee"] for r in self.data["devices"].values() if self._replaced_since_reading(r)]
            options = dict(self.options)
        return {"ok": True, **battery_day.build(page, *chosen, today, options, fresh)}

    def running_costs(self, now: float | None = None) -> dict:
        """Device and battery spend (see costs.running_costs), plus the battery types in use for Settings."""
        now = time.time() if now is None else now
        items = []
        metered = []
        types: set[str] = set()
        with self.lock:
            for record in self.data["devices"].values():
                if record.get("type") == "Coordinator":
                    continue
                battery = self.is_battery_device(record)
                info = self.battery_summary(record) if battery else {}
                active = record["status"] == STATUS_ACTIVE
                # Numbered cells are charged: going in costs nothing, and nothing is bought next year.
                numbered = battery and battery_cells.holds(info.get("replacements"))
                if active:
                    metered.append(
                        {
                            "ieee": record["ieee"],
                            "name": _display_name(record) or record["ieee"],
                            "rows": self.metrics.energy_rows(record["ieee"]),
                            "mains": not battery,
                        }
                    )
                if battery and active and info.get("type"):
                    types.add(info["type"])
                items.append(
                    {
                        "model": " ".join(
                            x for x in (record.get("vendor"), record.get("model") or record.get("model_id")) if x
                        ),
                        "price": (record.get("asset") or {}).get("price"),
                        "active": active and not numbered,
                        "battery": battery,
                        "type": info.get("type") or "",
                        "quantity": info.get("quantity") or 1,
                        "changes": battery_cells.bought_days(info.get("replacements")),
                        "installed": info.get("installed") or "",
                        "estimate_days": self.page_summary(record["ieee"], now).get("battery_estimate_days")
                        if battery and active
                        else None,
                    }
                )
            prices = clean_battery_prices(self.data.get("battery_prices"))
        out = running_costs(items, prices, self._today())
        out["types"] = sorted(types, key=str.casefold)
        # Electricity: measured by the devices that meter themselves, priced with the energy_price option.
        out["energy"] = energy_use.table(metered, self.options.get("energy_price"), now)
        return out

    def set_battery_info(self, ieee: str, values: dict) -> bool:
        with self.lock:
            record = self.data["devices"].get(ieee)
            if record is None:
                return False
            info = record.setdefault("battery_info", {})
            info["type"] = str(values.get("type") or "").strip()[:40]
            try:
                quantity = int(values.get("quantity") or 0)
            except (TypeError, ValueError):
                quantity = 0
            info["quantity"] = quantity if 0 < quantity <= 20 else None
            installed = str(values.get("installed") or "").strip()
            info["installed"] = installed if re.fullmatch(r"\d{4}-\d{2}-\d{2}", installed) else ""
            self._changed(structural=True)
            return True

    def add_battery_replacement(
        self,
        ieee: str,
        date: str,
        source: str,
        note: str = "",
        brand: str | None = None,
        early: bool = False,
        cells: list[str] | None = None,
    ) -> dict | None:
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date or ""):
            return None
        with self.lock:
            record = self.data["devices"].get(ieee)
            if record is None:
                return None
            entry = self._record_replacement(record, date, source, note, brand, early, cells)
            if entry.get("brand"):
                self._remember_brand(entry["brand"])
            self._changed(structural=True)
            return entry

    def brand_list(self) -> list[str]:
        """The saved brands. The first time, it starts from the brands already on recorded changes."""
        with self.lock:
            brands = self.data.get("battery_brand_list")
            if not isinstance(brands, list):
                used = [
                    entry.get("brand")
                    for record in self.data["devices"].values()
                    for entry in (record.get("battery_info") or {}).get("replacements") or []
                    if isinstance(entry, dict)
                ]
                self.data["battery_brand_list"] = _brand_list(used)
                self._changed(structural=False)
            return self.data["battery_brand_list"]

    def _remember_brand(self, brand: str) -> bool:
        """Add a brand to the saved list. False when the list is full; True when it is there already."""
        brands = self.brand_list()
        if any(b.casefold() == brand.casefold() for b in brands):
            return True
        if len(brands) >= MAX_BRANDS:
            return False
        self.data["battery_brand_list"] = _brand_list([*brands, brand])
        return True

    def add_brand(self, brand: Any) -> dict:
        clean = _text(brand, MAX_BRAND)
        if not clean:
            return {"ok": False, "error": "Give a brand name"}
        with self.lock:
            if not self._remember_brand(clean):
                return {"ok": False, "error": f"The list holds up to {MAX_BRANDS} brands. Remove one first."}
            self._changed(structural=True)
            return {"ok": True, "brands": list(self.brand_list())}

    def remove_brand(self, brand: Any) -> dict:
        """Take a brand off the saved list. Changes already recorded with it keep it."""
        clean = _text(brand, MAX_BRAND)
        with self.lock:
            brands = self.brand_list()
            kept = [b for b in brands if not clean or b.casefold() != clean.casefold()]
            if len(kept) == len(brands):
                return {"ok": False, "error": "That brand isn't in the list"}
            self.data["battery_brand_list"] = kept
            self._changed(structural=True)
            return {"ok": True, "brands": list(kept)}

    def set_battery_brand(self, ieee: str, index: Any, brand: Any) -> bool:
        """Set or clear (empty text) the brand on one recorded battery change."""
        if isinstance(index, bool) or not isinstance(index, int):
            return False
        if brand is not None and not isinstance(brand, str):
            return False
        with self.lock:
            record = self.data["devices"].get(ieee)
            replacements = ((record or {}).get("battery_info") or {}).get("replacements") or []
            if not 0 <= index < len(replacements):
                return False
            clean = _text(brand, MAX_BRAND)
            if clean:
                replacements[index]["brand"] = clean
                self._remember_brand(clean)
            else:
                replacements[index].pop("brand", None)
            self._changed(structural=True)
            return True

    @staticmethod
    def _battery_changes(replacements: list) -> list[tuple[date_cls, str | None]]:
        """One (day, brand) per real battery change, oldest first.

        Entries within STOCK_WINDOW_DAYS of each other are the same change seen twice (detected, then
        ticked), so they merge; the merged change takes the latest brand given for it.
        """
        days = []
        for entry in replacements:
            if not isinstance(entry, dict):
                continue
            try:
                day = date_cls.fromisoformat(str(entry.get("date"))[:10])
            except ValueError:
                continue
            days.append((day, _text(entry.get("brand"), MAX_BRAND)))
        days.sort(key=lambda x: x[0])
        changes: list[tuple[date_cls, str | None]] = []
        for day, brand in days:
            if changes and (day - changes[-1][0]).days <= STOCK_WINDOW_DAYS:
                changes[-1] = (changes[-1][0], brand or changes[-1][1])
            else:
                changes.append((day, brand))
        return changes

    @staticmethod
    def _ended_early(replacements: list, changes: list[tuple[date_cls, str | None]]) -> set[date_cls]:
        """The changes (as _battery_changes gives them) that took out a battery with life left in it."""
        early = {str(r.get("date"))[:10] for r in replacements if isinstance(r, dict) and r.get("early") is True}
        return {
            day
            for day, _ in changes
            if any((day + timedelta(days=n)).isoformat() in early for n in range(STOCK_WINDOW_DAYS + 1))
        }

    def _life_runs(self, replacements: list) -> list[list[date_cls]]:
        """The change days cut before every early change, so that no completed life ends at one."""
        changes = self._battery_changes(replacements)
        early = self._ended_early(replacements, changes)
        runs: list[list[date_cls]] = [[]]
        for day, _ in changes:
            if day in early:
                runs.append([])
            runs[-1].append(day)
        return [run for run in runs if run]

    def battery_brands(self) -> dict:
        """Average life per battery brand, per battery type, from completed intervals only.

        An interval runs from one change to the next on the same device and belongs to the brand put in
        at the start of it. The battery in now hasn't run out yet, so it isn't counted, and neither is one
        changed early. Also returns the brand used most recently per type, to prefill the next change, and
        what a battery costs a month and how the brands compare (battery_verdict.py).
        """
        stats: dict[str, dict[str, dict]] = {}
        latest: dict[str, tuple[str, str]] = {}
        with self.lock:
            for record in self.data["devices"].values():
                replacements = (record.get("battery_info") or {}).get("replacements") or []
                if not any(isinstance(r, dict) and r.get("brand") for r in replacements):
                    continue
                btype = self.battery_summary(record)["type"] or UNKNOWN_BATTERY_TYPE
                tkey = btype.casefold()
                for entry in replacements:
                    brand = _text(entry.get("brand"), MAX_BRAND) if isinstance(entry, dict) else None
                    when = f"{entry.get('date') or ''} {entry.get('recorded') or ''}" if brand else ""
                    if brand and (tkey not in latest or when >= latest[tkey][0]):
                        latest[tkey] = (when, brand)
                changes = self._battery_changes(replacements)
                early = self._ended_early(replacements, changes)
                spent = not battery_is_rechargeable(record, {"type": btype})
                model = record_model(record) or record["ieee"]
                per_type = stats.setdefault(tkey, {"type": btype, "brands": {}})
                for i, (day, brand) in enumerate(changes):
                    if not brand:
                        continue
                    item = per_type["brands"].setdefault(
                        brand.casefold(),
                        {"brand": brand, "days": [], "in_use": 0, "seen": day, "early": 0, "models": {}},
                    )
                    if day >= item["seen"]:
                        item["brand"], item["seen"] = brand, day
                    if i + 1 < len(changes):
                        end = changes[i + 1][0]
                        life = (end - day).days
                        if end in early:
                            item["early"] += 1
                            continue
                        item["days"].append(life)
                        if spent and life >= MIN_LIFE_DAYS:
                            item["models"].setdefault(model, []).append(life)
                    elif record.get("status") == STATUS_ACTIVE:
                        item["in_use"] += 1
            type_prices = clean_battery_prices(self.data.get("battery_prices"))
            brand_prices = clean_brand_prices(self.data.get("battery_brand_prices"))
        types = []
        for per_type in stats.values():
            brands = []
            own = price_of(brand_prices, per_type["type"]) or {}
            prices: dict[str, float | None] = {}
            for item in per_type["brands"].values():
                n = len(item["days"])
                enough = n >= BRAND_MIN_INTERVALS
                own_price = price_of(own, item["brand"])
                price = own_price if own_price is not None else price_of(type_prices, per_type["type"])
                prices[item["brand"]] = price
                brands.append(
                    {
                        "brand": item["brand"],
                        "intervals": n,
                        "in_use": item["in_use"],
                        "average_days": round(sum(item["days"]) / n) if enough else None,
                        "shortest_days": min(item["days"]) if enough else None,
                        "longest_days": max(item["days"]) if enough else None,
                        "early": item["early"],
                        "price": price,
                        "own_price": own_price is not None,
                        "month_cost": cost_per_month(price, [d for days in item["models"].values() for d in days]),
                    }
                )
            if not brands:
                continue
            brands.sort(key=lambda b: (b["average_days"] is None, -(b["average_days"] or 0), b["brand"].casefold()))
            lives = {item["brand"]: item["models"] for item in per_type["brands"].values()}
            types.append({"type": per_type["type"], "brands": brands, "compare": compare(lives, prices)})
        types.sort(key=lambda x: (x["type"] == UNKNOWN_BATTERY_TYPE, x["type"].casefold()))
        last = {stats[k]["type"] if k in stats else k: brand for k, (_, brand) in latest.items()}
        return {"types": types, "last_brand": last}

    def remove_battery_replacement(self, ieee: str, index: int) -> bool:
        with self.lock:
            record = self.data["devices"].get(ieee)
            replacements = ((record or {}).get("battery_info") or {}).get("replacements") or []
            if not 0 <= index < len(replacements):
                return False
            removed = replacements.pop(index)
            self._drop_battery_repair(record, removed.get("date"))
            self._back_to_stock(removed)
            self._changed(structural=True)
            return True

    def _battery_model_key(self, record: dict) -> tuple[str, str, str] | None:
        found = record_model(record)
        if not found:
            return None
        return model_key(found[0], found[1], self.battery_summary(record)["type"])

    def battery_models(self) -> dict[tuple, dict]:
        """Typical battery life per model and battery type, from completed lives on every device.

        Call with the lock held.
        """
        entries = []
        for record in self.data["devices"].values():
            replacements = (record.get("battery_info") or {}).get("replacements") or []
            if len(replacements) < 2:
                continue
            key = self._battery_model_key(record)
            entries.extend((key, record["ieee"], run) for run in self._life_runs(replacements))
        return model_table(entries)

    def model_battery_estimate(self, record: dict, models: dict, today: date_cls) -> dict | None:
        """A due date for an active battery device from its model's typical life, or None."""
        if record.get("status") != STATUS_ACTIVE or not self.is_battery_device(record):
            return None
        info = self.battery_summary(record)
        typical = models.get(self._battery_model_key(record)) if not info["unreliable"] else None
        if typical is None:
            return None
        # The model's life assumes a fresh battery. A level already under half says otherwise (the
        # change was never recorded, or the battery was half used): a due date a year away would
        # contradict the low battery warning, so leave it to the device's own readings.
        level = record.get("battery")
        if isinstance(level, (int, float)) and level < MODEL_MIN_LEVEL:
            return None

        def day(value: Any) -> date_cls | None:
            try:
                return date_cls.fromisoformat(str(value or "")[:10])
            except ValueError:
                return None

        start = day(info["last_replaced"]) or day(info["installed"])
        known = start is not None
        if start is None:
            start = day(record.get("first_seen"))
        estimate = model_estimate(typical, start, today, known)
        if estimate is None:
            return None
        found = record_model(record) or ("", "")
        return {**typical, **estimate, "model": found[1], "type": info["type"]}

    def battery_trust(self) -> dict[str, dict]:
        """The battery devices whose level can't be trusted (see battery_trust.py), by id.

        Devices marked unreliable by hand and rechargeable ones are left out: the first already get
        no estimate, the second are charged, not run down. Call with the lock held.
        """
        # Why a device's level isn't trusted depends on its battery readings and its battery changes
        # alone, so the answer is kept until one of the two changes (Metrics.rev_of moves on with
        # every change to the device's series). Devices no longer listed drop out with the old dict.
        kept = getattr(self, "_trust_reasons", {})
        reasons: dict[str, tuple[tuple, str | None]] = {}
        entries = []
        for record in self.data["devices"].values():
            if not self.is_battery_device(record):
                continue
            info = self.battery_summary(record)
            if info["unreliable"] or info["rechargeable"]:
                continue
            found = record_model(record)
            ieee = record["ieee"]
            changes = [day for day, _ in self._battery_changes(info["replacements"])]
            state = (self.metrics.rev_of(ieee), tuple(changes))
            known = kept.get(ieee)
            if known is not None and known[0] == state:
                why = known[1]
            else:
                with self.metrics.lock:
                    points = [list(p) for p in (self.metrics.series.get(ieee) or {}).get("bat") or []]
                why = battery_trust.reason(points, changes)
            reasons[ieee] = (state, why)
            entries.append(
                {
                    "ieee": ieee,
                    "key": battery_trust.model_key(*found) if found else None,
                    "reason": why,
                    "changes": changes,
                    "runs": self._life_runs(info["replacements"]),
                }
            )
        self._trust_reasons = reasons
        flags = battery_trust.assess(entries)
        # Metrics leaves the percentage estimate and drain out for these from now on.
        self._battery_untrusted = frozenset(flags)
        return flags

    def no_battery_estimate(self, ieee: str) -> bool:
        """True when the percentage gives no estimate: marked unreliable, or found not to be trusted."""
        return self.battery_unreliable(ieee) or ieee in getattr(self, "_battery_untrusted", ())

    def _battery_time_estimate(self, record: dict, summary: dict, flag: dict, today: date_cls) -> dict:
        """The summary of a device whose level isn't trusted, with its time-based estimate if it has one."""

        def day(value: Any) -> date_cls | None:
            try:
                return date_cls.fromisoformat(str(value or "")[:10])
            except ValueError:
                return None

        estimate = None
        if record.get("status") == STATUS_ACTIVE:
            info = self.battery_summary(record)
            start = day(info["last_replaced"]) or day(info["installed"])
            known = start is not None
            estimate = battery_trust.time_estimate(flag, start or day(record.get("first_seen")), today, known)
        return battery_trust.with_time_estimate(summary, flag, estimate)

    def battery_estimate(
        self, record: dict, summary: dict, models: dict, today: date_cls, trust: dict | None = None
    ) -> dict:
        """The metrics summary with `battery_est_source`, and the model's estimate filled in when the
        device has none of its own yet. A device in `trust` (from battery_trust) gets the time-based
        estimate instead. Call with the lock held."""
        if not self.is_battery_device(record):
            return summary
        flag = (trust or {}).get(record["ieee"])
        if flag:
            return self._battery_time_estimate(record, summary, flag, today)
        model = None
        if summary.get("battery_estimate_days") is None:
            model = self.model_battery_estimate(record, models, today)
        return self.cold_adjusted(record, with_model_estimate(summary, model), today)

    def _note_battery_temp(self, record: dict, measured: dict) -> None:
        """Add a battery device's own temperature reading to its daily history (battery_cold.py)."""
        value = battery_cold.reading_of(measured)
        if value is not None and self.is_battery_device(record):
            self.metrics.add_battery_temp(record["ieee"], value)

    def battery_in_cold(self, record: dict) -> float | None:
        """The device's own mean temperature over the last week when it is cold enough to pull its battery
        level down (see battery_cold.py), else None: warm, no temperature, or a cell the cold hardly touches."""
        mean = self.metrics.battery_temp(record["ieee"])
        if mean is None or mean >= battery_cold.APPLY_BELOW_C:
            return None
        info = self.battery_summary(record)
        if info["rechargeable"] or battery_cold.kind_of(info["type"]) is None:
            return None
        return round(mean, 1)

    def cold_adjusted(self, record: dict | None, summary: dict, today: date_cls | None = None) -> dict:
        """The summary with its battery estimate shortened for the cold, when the device's own
        temperature has averaged under 10 °C for a week (see battery_cold.py). `battery_cold` then holds
        the estimate before, the temperature used and the battery kind. Unchanged otherwise."""
        est = summary.get("battery_estimate_days")
        if record is None or est is None or "battery_cold" in summary:
            return summary
        mean = self.metrics.battery_temp(record["ieee"])
        if mean is None or mean >= battery_cold.APPLY_BELOW_C:
            return summary
        info = self.battery_summary(record)
        cold = None if info["rechargeable"] else battery_cold.allowance(est, mean, info["type"])
        if cold is None:
            return summary
        out = {**summary, "battery_estimate_days": cold.pop("days"), "battery_cold": cold}
        model = out.get("battery_model")
        if out.get("battery_est_source") == "model" and isinstance(model, dict):
            # The page reads the model's due date: move it with the estimate.
            due = (today or self._today()) + timedelta(days=round(out["battery_estimate_days"]))
            out["battery_model"] = {**model, "due": due.isoformat()}
        return out

    def battery_summary(self, record: dict) -> dict:
        """Merge the tracker's battery record with Battery Notes for display/export."""
        info = record.get("battery_info") or {}
        notes = self.ha_battery.get(record["ieee"]) or {}
        btype, quantity = info.get("type") or "", info.get("quantity")
        source = "you" if btype else None
        if not btype and notes.get("type"):
            match = re.match(r"^\s*(\d+)\s*[x×]\s*(.+)$", notes["type"])
            btype, quantity = (match.group(2).strip(), int(match.group(1))) if match else (notes["type"], quantity or 1)
            source = "battery_notes"
        if not btype and self.battery_lib is not None:
            found = self.battery_lib.lookup(record)
            if found:
                btype, quantity = found[0], quantity or found[1]
                source = "library"
        replacements = info.get("replacements") or []
        last = replacements[-1]["date"] if replacements else None
        notes_date = (notes.get("last_replaced") or "")[:10] or None
        if notes_date and (not last or notes_date > last):
            last = notes_date
        stored = info.get("rechargeable")
        return {
            "type": btype,
            "quantity": quantity,
            "label": f"{quantity}× {btype}" if btype and quantity and quantity > 1 else btype,
            "installed": info.get("installed") or "",
            "last_replaced": last,
            "replacements": replacements,
            "source": source,
            "from_battery_notes": source == "battery_notes",
            "unreliable": bool(info.get("unreliable")),
            "pending": info.get("pending") if isinstance(info.get("pending"), dict) else None,
            "rechargeable": battery_is_rechargeable(record, {"type": btype}),
            "rechargeable_set": stored if isinstance(stored, bool) else None,
        }

    def is_battery_device(self, record: dict) -> bool:
        return (
            record.get("power_source") == "Battery"
            or isinstance(record.get("battery"), (int, float))
            or bool((record.get("battery_info") or {}).get("type"))
            or record["ieee"] in self.ha_battery
        )

    def _replaced_since_reading(self, record: dict) -> bool:
        """True when the battery was marked replaced after the device last reported its level.

        Keeps a device off the shopping list from the moment it's ticked until a new reading
        arrives. If that reading is still low, the device goes back on the list.
        """
        marked = []
        for entry in (record.get("battery_info") or {}).get("replacements") or []:
            if entry.get("source") == "Detected":
                continue
            day = str(entry.get("date") or "")
            end_of_day = self._to_utc_iso(f"{day}T23:59:59") if re.fullmatch(r"\d{4}-\d{2}-\d{2}", day) else None
            marked.append(_min_time(self._to_utc_iso(entry.get("recorded")), end_of_day))
        marked.append(self._to_utc_iso((self.ha_battery.get(record["ieee"]) or {}).get("last_replaced")))
        last_marked = _max_time(*marked)
        if not last_marked:
            return False
        reading = record.get("battery_reported")
        if not reading:
            with self.metrics.lock:
                points = (self.metrics.series.get(record["ieee"]) or {}).get("bat") or []
                reading = self._to_utc_iso(points[-1][0]) if points else None
        return reading is None or last_marked >= reading

    def _battery_due(
        self, record: dict, days: int, now: float, models: dict, today: date_cls, trust: dict | None = None
    ) -> tuple[bool, Any]:
        """Whether a device needs a battery (or a charge) within `days` days, and its estimate.

        Active, not frozen, not marked replaced since its last reading, and: the estimate is within
        `days`, the device reports its battery low, the level is at or under 25 % with no estimate,
        or at or under the device's battery limit. Call with the lock held.
        """
        if record["status"] != STATUS_ACTIVE or not self.is_battery_device(record) or self.is_frozen(record):
            return False, None
        if self._replaced_since_reading(record):
            return False, None
        level = record.get("battery")
        est = self.battery_estimate(record, self.page_summary(record["ieee"], now), models, today, trust).get(
            "battery_estimate_days"
        )
        due = (
            (est is not None and est <= days)
            or record.get("battery_low") is True
            or (isinstance(level, (int, float)) and level <= 25 and est is None)
            or (isinstance(level, (int, float)) and level <= limit_of(record, self.options, "battery_percent"))
        )
        return due, est

    @staticmethod
    def _due_order(item: dict) -> tuple:
        return (
            item["days"] if item["days"] is not None else 999,
            item["battery"] if item["battery"] is not None else 101,
        )

    def battery_shopping(self, days: int = 60, now: float | None = None) -> list[dict]:
        """Batteries needed soon, grouped by type, against the spares in stock.

        Each group has `count` (needed), `stock` and `to_buy`. `stock` and `to_buy` are None
        for a type whose stock was never entered. Rechargeable devices are left out: they are
        listed by battery_charging instead.
        """
        return self.battery_lists(days, now)[0]

    def battery_charging(self, days: int = 60, now: float | None = None) -> list[dict]:
        """Rechargeable devices that need a charge soon, under the same test as battery_shopping."""
        return self.battery_lists(days, now)[1]

    def battery_lists(self, days: int = 60, now: float | None = None) -> tuple[list[dict], list[dict]]:
        """battery_shopping and battery_charging from one pass over the devices: both ask the same
        question of every device (does it need a battery or a charge within `days` days)."""
        # The page data build passes its own clock reading, so every section asks Metrics about the same moment.
        now = time.time() if now is None else now
        groups: dict[str, dict] = {}
        charging = []
        today = self._today()
        with self.lock:
            models = self.battery_models()
            trust = self.battery_trust()
            for record in self.data["devices"].values():
                due, est = self._battery_due(record, days, now, models, today, trust)
                if not due:
                    continue
                level = record.get("battery")
                info = self.battery_summary(record)
                if info["rechargeable"]:
                    charging.append(
                        {
                            "ieee": record["ieee"],
                            "name": _display_name(record) or record["ieee"],
                            "battery": level,
                            "days": est,
                        }
                    )
                    continue
                key = info["type"] or UNKNOWN_BATTERY_TYPE
                group = groups.setdefault(key, {"type": key, "count": 0, "devices": []})
                group["count"] += int(info["quantity"] or 1)
                group["devices"].append(
                    {
                        "ieee": record["ieee"],
                        "name": _display_name(record) or record["ieee"],
                        "battery": level,
                        "days": est,
                        "quantity": info["quantity"] or 1,
                    }
                )
            stock = self.data.get("battery_stock") or {}
            for group in groups.values():
                stock_key = self._stock_key(group["type"]) if group["type"] != UNKNOWN_BATTERY_TYPE else None
                group["stock"] = int(stock[stock_key]) if stock_key else None
                group["to_buy"] = max(0, group["count"] - group["stock"]) if stock_key else None
        for group in groups.values():
            group["devices"].sort(key=self._due_order)
        shopping = sorted(groups.values(), key=lambda g: (g["type"] == UNKNOWN_BATTERY_TYPE, -g["count"]))
        return shopping, sorted(charging, key=self._due_order)
