"""Brand verdict: cost a month and which brand does better, only within the same device model."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import battery_verdict
import pytest
import settings_file
from conftest import send, z2m_device

WWW = Path(__file__).parents[1] / "z2m_tracker/app/www"
A, B, C, D = (f"0xf00dcafe00000e0{n}" for n in range(1, 5))
FREE = {"One": None, "Two": None}


def one(lives, prices=FREE):
    out = battery_verdict.compare(lives, prices)
    assert len(out) == 1
    return out[0]


def test_a_hungry_device_does_not_blame_a_brand():
    # "Two" is mostly in a hungry model: its plain average is far lower, but model by model it is the same.
    lives = {"One": {"calm": [700, 710, 690], "hungry": [100]}, "Two": {"calm": [705], "hungry": [99, 101, 100]}}
    out = one(lives)
    assert out["clear"] is False and out["models"] == 2 and abs(out["life_pct"]) <= 2


def test_brands_that_share_no_model_are_not_compared():
    assert battery_verdict.compare({"One": {"x": [100] * 5}, "Two": {"y": [300] * 5}}, FREE) == []


def test_it_takes_three_lives_of_each_in_shared_models():
    assert battery_verdict.compare({"One": {"x": [100, 100]}, "Two": {"x": [300] * 5}}, FREE) == []
    # Lives in a model the other brand never saw don't make up the number.
    assert battery_verdict.compare({"One": {"x": [100, 100], "y": [90]}, "Two": {"x": [300] * 5}}, FREE) == []
    assert one({"One": {"x": [100, 101, 99]}, "Two": {"x": [300, 303, 297]}})["best"] == "Two"


def test_without_prices_it_is_about_life_only():
    out = one({"One": {"x": [200, 202, 198]}, "Two": {"x": [100, 101, 99]}}, {"One": 1.0, "Two": None})
    assert (out["best"], out["other"], out["basis"], out["clear"]) == ("One", "Two", "life", True)
    assert out["life_pct"] == 100 and out["cost_pct"] is None
    assert (out["best_lives"], out["other_lives"], out["models"]) == (3, 3, 1)


def test_a_cheap_brand_can_win_with_a_shorter_life():
    out = one({"One": {"x": [200, 202, 198]}, "Two": {"x": [100, 101, 99]}}, {"One": 1.0, "Two": 0.25})
    assert (out["best"], out["basis"], out["clear"]) == ("Two", "cost", True)
    assert out["life_pct"] == -50 and out["cost_pct"] == 50


def test_scattered_lives_or_a_small_difference_are_not_clear():
    assert one({"One": {"x": [100, 400, 250]}, "Two": {"x": [90, 300, 200]}})["clear"] is False
    assert one({"One": {"x": [110, 111, 109]}, "Two": {"x": [100, 101, 99]}})["clear"] is False


def test_same_lives_and_free_batteries_do_not_break_the_sum():
    lives = {"One": {"x": [100, 100, 100]}, "Two": {"x": [100, 100, 100]}}
    assert one(lives)["clear"] is False
    assert one(lives, {"One": 0.0, "Two": 1.0})["basis"] == "life"


def test_cost_per_month():
    assert battery_verdict.cost_per_month(2.0, [609, 608, 609.4]) == pytest.approx(0.1, abs=0.001)
    assert battery_verdict.cost_per_month(None, [600] * 3) is None
    assert battery_verdict.cost_per_month(2.0, [600] * 2) is None


def test_prices_are_cleaned():
    raw = {"AAA": {"One": 0.456, "Two": True, "Three": -1, "": 1, "Four": float("nan")}, "AA": 5, "": {"One": 1}}
    assert battery_verdict.clean_brand_prices(raw) == {"AAA": {"One": 0.46}}
    assert battery_verdict.clean_brand_prices([1]) == {}


# ------------------------------------------------------------------ tracker


@pytest.fixture
def net(tracker):
    send(tracker, "bridge/devices", [z2m_device(i, f"Sim {n}") for n, i in enumerate((A, B, C, D))])
    for ieee in (A, B, C, D):
        tracker.set_battery_info(ieee, {"type": "CR2032", "quantity": 1})
    for ieee in (A, B, C):
        for day, brand in (("2023-01-01", "One"), ("2024-01-01", "Two"), ("2024-07-01", "One")):
            tracker.add_battery_replacement(ieee, day, "Shepherd", "", brand)
    return tracker


def group(tracker) -> tuple[dict, dict]:
    found = tracker.battery_brands()["types"][0]
    return {b["brand"]: b for b in found["brands"]}, found


def test_brand_price_wins_over_the_type_price(net):
    assert group(net)[0]["One"]["month_cost"] is None
    net.set_battery_prices({"CR2032": 1.2})
    brands, found = group(net)
    assert brands["One"]["price"] == 1.2 and brands["One"]["own_price"] is False
    assert brands["One"]["month_cost"] == pytest.approx(1.2 / (365 / 30.44))
    assert found["compare"][0]["best"] == "One" and found["compare"][0]["basis"] == "cost"
    assert net.set_brand_price("cr2032", "two", 0.2)["ok"]
    brands, found = group(net)
    assert brands["Two"]["price"] == 0.2 and brands["Two"]["own_price"] is True
    assert found["compare"][0]["best"] == "Two"
    assert net.set_brand_price("CR2032", "Two", None)["ok"]
    assert net.data["battery_brand_prices"] == {}


@pytest.mark.parametrize(
    ("btype", "brand", "price"),
    [("", "One", 1), ("AA", "", 1), ("AA", None, 1), ("Unknown type", "One", 1), ("AA", "One", "1")]
    + [("AA", "One", -1), ("AA", "One", 1001), ("AA", "One", True), ("AA", "One", float("nan"))],
)
def test_wrong_brand_prices_are_refused(net, btype, brand, price):
    assert net.set_brand_price(btype, brand, price)["ok"] is False


def test_an_early_change_is_no_life_for_a_brand_or_a_model(net):
    before = net.battery_models()
    net.add_battery_replacement(A, "2024-08-15", "Shepherd", "", "Two", True)
    brands, _ = group(net)
    assert brands["One"]["intervals"] == 3 and brands["One"]["early"] == 1 and brands["One"]["average_days"] == 365
    assert net.battery_models() == before
    # A life after the early change counts again.
    net.add_battery_replacement(A, "2025-08-15", "Shepherd", "", "One")
    assert group(net)[0]["Two"]["intervals"] == 4


def test_rechargeables_have_no_cost_or_verdict(net):
    net.set_battery_prices({"CR2032": 1.2})
    for ieee in (A, B, C):
        net.set_battery_rechargeable(ieee, True)
    brands, found = group(net)
    assert found["compare"] == [] and brands["One"]["month_cost"] is None
    assert brands["One"]["average_days"] == 365


def test_brand_prices_survive_a_restart_and_a_settings_file(net, make_tracker):
    net.set_brand_price("CR2032", "One", 0.9)
    exported = net.settings_export()["battery"]
    assert exported["brand_prices"] == {"CR2032": {"One": 0.9}}
    clean, errors = settings_file._clean_battery(exported)
    assert errors == []
    net.set_brand_price("CR2032", "One", 5)
    net.apply_settings_file({"devices": {}, "battery": clean}, {"battery"})
    assert net.data["battery_brand_prices"] == {"CR2032": {"One": 0.9}}
    assert settings_file._clean_battery({"brand_prices": {"AA": {"One": -1}}})[1]
    net.data["battery_brand_prices"]["CR2032"]["Bad"] = -4
    net.save(force=True)
    again = make_tracker()
    again.load()
    assert again.data["battery_brand_prices"] == {"CR2032": {"One": 0.9}}


# ------------------------------------------------------------------ page


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_the_card_draws_the_verdicts(net):
    net.set_battery_prices({"CR2032": 0.5})
    english = json.loads((WWW / "i18n/en.json").read_text(encoding="utf-8"))
    script = (WWW / "js/upkeep.js").read_text(encoding="utf-8")
    source = script[script.index("  const brandMoney") : script.index("  // ---", script.index("  const brandCard ="))]
    data = {"battery_brands": net.battery_brands()}
    data["battery_brands"]["types"][0]["brands"][0]["brand"] = "<img>"
    run = """
const EN = %s;
const t = (k, v = {}) => { let s = EN[k]; if (s === undefined) throw new Error("no text " + k); if (typeof s === "object") s = v.n === 1 ? s.one : s.other;
  return s.replace(/\\{(\\w+)\\}/g, (m, x) => { if (v[x] === undefined) throw new Error(k + " needs " + x); return v[x]; }); };
const esc = (s) => String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/"/g, "&quot;");
const th = t, ic = (x) => `[${x}]`, money = (n) => n.toFixed(3), state = { data: %s };
%s
const card = brandCard();
const pair = (over) => brandCompare({ brands: [1, 2], compare: [{ ...state.data.battery_brands.types[0].compare[0], ...over }] });
console.log(JSON.stringify([card, pair({ basis: "life", life_pct: 40, cost_pct: null }), pair({ clear: false }), brandCompare({ brands: [1, 2], compare: [] }), brandCompare({ brands: [1], compare: [] })]));
""" % (json.dumps(english), json.dumps(data), source)
    done = subprocess.run(["node", "-"], input=run, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    card, life, unclear, none, alone = (re.sub(r"<[^>]+>", " ", x) for x in json.loads(done.stdout))
    assert "undefined" not in card and "<img>" not in json.loads(done.stdout)[0]
    assert "One costs about 50% less a month than Two." in card and "It lasts about 101% longer." in card
    assert "0.042 a month for each battery" in card and "the price for this type" in card
    assert "lasts about 40% longer than" in life and "Set both prices" in life
    assert "No clear difference" in unclear and "Not enough changes yet" in none and alone == ""
