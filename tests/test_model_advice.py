"""Should I buy it?: finding a model in every source, what is said when nothing is known, the route and the page."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import community
import model_advice
import pytest
from battery_library import BatteryLibrary
from community import CommunityRatings, model_key
from conftest import SENSOR, coordinator, send, z2m_device

WWW = Path(__file__).resolve().parents[1] / "z2m_tracker" / "app" / "www"
BAD = "<img src=x onerror=1>"


def rating(vendor: str, model: str, **extra) -> dict:
    counts = extra.pop("counts", {"recommend": 2, "ok": 0, "avoid": 1})
    base = {
        "vendor": vendor,
        "model": model,
        "reports": sum(counts.values()),
        "counts": counts,
        "verdict": community.verdict_of(counts),
        "tags": {"stable": 2, "drops_off": 1},
        "stats": {"samples": 2, "battery_months": 14.0, "battery_samples": 1},
        "best_firmware": None,
        "comments": [],
    }
    return {**base, **extra}


@pytest.fixture
def library(tmp_path) -> BatteryLibrary:
    path = tmp_path / "library.json"
    rows = [
        ["FakeCo", "Hall door sensor (FK-1)", "", "CR2032", 1],
        ["FakeCo", "Hall door sensor", "FK-1", "AAA", 2],
        ["Lonely Labs", "Garden probe", "LL-9", "AA", 2],
        ["", "", "", "AA", 1],
    ]
    path.write_text(json.dumps({"devices": rows}), encoding="utf-8")
    return BatteryLibrary(path)


@pytest.fixture
def ratings(tmp_path) -> CommunityRatings:
    models = {
        model_key("FakeCo", "FK-1"): rating("FakeCo", "FK-1"),
        model_key("Other", "FK-12"): rating("Other", "FK-12", reports=9),
    }
    firmware = {
        model_key("FakeCo", "FK-1"): {
            "vendor": "FakeCo",
            "model": "FK-1",
            "versions": {"33": {"build": "2.1.4", "worked": 12, "broke": 2, "faults": {"drops_off": 2}}},
        },
        model_key("OnlyFw", "OF-1"): {
            "vendor": "OnlyFw",
            "model": "OF-1",
            "versions": {"7": {"build": None, "worked": 1, "broke": 0, "faults": {}}},
        },
    }
    bundled = tmp_path / "bundled.json"
    bundled.write_text(json.dumps(community.ratings_file(models, "2026-11-01T00:00:00Z", firmware)), encoding="utf-8")
    return CommunityRatings(bundled, tmp_path / "cache.json", tmp_path / "id")


def find(query, ratings, library, own=()):
    return model_advice.search(query, ratings.data, library, list(own))


def names(result) -> list[str]:
    return [r["model"] for r in result["results"]]


def test_one_answer_holds_every_source(ratings, library):
    result = find("fk-1", ratings, library)
    assert names(result) == ["FK-1", "FK-12"]
    first = result["results"][0]
    assert first["rating"]["reports"] == 3 and first["rating"]["verdict"] is None
    assert first["rating"]["faults"] == {"drops_off": 1}
    assert (first["rating"]["battery_months"], first["rating"]["battery_samples"]) == (14.0, 1)
    assert first["battery"] == [{"type": "CR2032", "quantity": 1}, {"type": "AAA", "quantity": 2}]
    assert first["name"] == "Hall door sensor (FK-1)"
    assert first["firmware"][0]["worked"] == 12
    assert first["own"] == []


@pytest.mark.parametrize("query", ["FK1", "fakeco fk-1", "FAKECO", "hall sensor", " door   hall "])
def test_found_by_brand_name_or_number(ratings, library, query):
    assert "FK-1" in names(find(query, ratings, library))


def test_a_model_in_one_source_says_nothing_about_the_others(ratings, library):
    only_battery = find("garden", ratings, library)["results"][0]
    assert only_battery["model"] == "Garden probe (LL-9)" and only_battery["battery"][0]["quantity"] == 2
    assert (only_battery["rating"], only_battery["firmware"], only_battery["own"]) == (None, [], [])
    only_firmware = find("of-1", ratings, library)["results"][0]
    assert only_firmware["rating"] is None and only_firmware["battery"] == []


def test_nothing_known_and_nothing_typed(ratings, library):
    assert find("no such thing", ratings, library)["total"] == 0
    for short in ("", " ", "f", "--", None, "门磁"):
        result = find(short, ratings, library)
        assert result["ready"] is False and result["results"] == []


def test_many_matches_are_cut_and_counted(ratings, tmp_path):
    path = tmp_path / "many.json"
    path.write_text(json.dumps({"devices": [["Lots", f"Thing {n}", "", "AA", 1] for n in range(50)]}), encoding="utf-8")
    result = find("lots", ratings, BatteryLibrary(path))
    assert result["total"] == 50 and len(result["results"]) == model_advice.MAX_RESULTS


def test_an_old_ratings_file_and_odd_values_are_read(ratings, library):
    entry = ratings.data["models"][model_key("FakeCo", "FK-1")]
    entry.update(stats={"samples": 2, "battery_months": "9"}, tags=["x"], comments=[None, {"text": ""}])
    ratings.data["firmware"] = ["junk"]
    first = find("fk-1", ratings, library)["results"][0]
    assert first["rating"]["battery_months"] is None and first["rating"]["battery_samples"] is None
    assert first["rating"]["faults"] == {} and first["rating"]["comments"] == [] and first["firmware"] == []


def test_your_own_devices_are_counted_under_the_rated_model(tracker, ratings, library):
    send(tracker, "bridge/devices", [coordinator(), z2m_device(SENSOR, "Sim Door")])
    result = tracker.model_advice("fk-1", ratings, library)
    first = result["results"][0]
    assert first["model"] == "FK-1" and first["rating"]["reports"] == 3
    assert [o["devices"] for o in first["own"]] == [1]
    # The answer is about the model: the search text and the matching key stay behind.
    assert "about" not in first["own"][0] and "key" not in first["own"][0]


def test_an_unrated_model_you_own_is_found(tracker, ratings, library):
    ratings._use(community.ratings_file({}, "2026-11-02T00:00:00Z"))
    send(tracker, "bridge/devices", [coordinator(), z2m_device(SENSOR, "Sim Door")])
    first = tracker.model_advice("fakeco", ratings, library)["results"][0]
    assert first["rating"] is None and first["own"][0]["devices"] == 1


def test_route(tracker, ratings, library, monkeypatch):
    import main  # noqa: F401 - web_server reads the state main builds, so main loads first
    import web_server

    tracker.battery_lib = library
    monkeypatch.setitem(web_server.Handler._get.__globals__, "tracker", tracker)
    monkeypatch.setitem(web_server.Handler._get.__globals__, "community", ratings)

    def ask(path: str, view=None):
        handler, answers = object.__new__(web_server.Handler), []
        handler.path, handler._allowed, handler._demo_view = path, lambda: True, lambda: view
        handler._json = lambda status, payload: answers.append((status, json.loads(json.dumps(payload))))
        handler._get()
        return answers[0]

    assert ask("/api/model_advice?q=hall+door")[1]["total"] == ask("/api/model_advice?q=hall%20door")[1]["total"] == 1
    assert ask("/api/model_advice") == ask("/api/model_advice?q=")
    assert len(ask("/api/model_advice?q=" + "a" * 5000)[1]["query"]) == model_advice.MAX_QUERY


def run_page(calls: str) -> list:
    """Run the page's own functions in node, with its English texts."""
    upkeep = (WWW / "js" / "upkeep.js").read_text(encoding="utf-8")
    advice = (WWW / "js" / "advice.js").read_text(encoding="utf-8")
    code = (
        upkeep[upkeep.index("  const CM_GOOD") : upkeep.index("  // Models on this install's networks that nobody")]
        + upkeep[upkeep.index("  const FW_FAULTS") : upkeep.index("  // Health card: models on this install")]
        + advice[advice.index("  const avFact =") : advice.index("  // Only the answer is redrawn")]
    )
    every = json.loads((WWW / "i18n" / "en.json").read_text(encoding="utf-8"))
    texts = json.dumps({k: v for k, v in every.items() if k.startswith(("buy.", "fwreport.", "community."))})
    stubs = f"""const EN = {texts}, REPO = "https://example.invalid", ERR_MS = 1;
    const esc = (v) => String(v ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
    const t = (k, v = {{}}) => {{ let s = EN[k]; if (typeof s === "object") s = v.n === 1 ? s.one : s.other;
      if (s === undefined) throw new Error(k); return s.replace(/{{(\\w+)}}/g, (_, x) => {{ if (v[x] === undefined) throw new Error(k + x); return v[x]; }}); }};
    const th = t, ic = () => "", num1 = (n) => String(Math.round(n * 10) / 10), fmtDate = (x) => x.slice(0, 10);
    const emptyState = (i, a, b) => a + b;
    const state = {{ data: {{ devices: [], community: {{}} }}, byIeee: new Map(), advice: {{}} }};
    const text = (h) => h.replace(/<[^>]*>/g, " ").replace(/\\s+/g, " ").trim();
    """
    done = subprocess.run(["node", "-e", stubs + code + calls], capture_output=True, text=True, timeout=30)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")


@needs_node
def test_what_the_page_says(ratings, library):
    rated = find("fk-1", ratings, library)
    bare = find("garden", ratings, library)
    none = find(BAD, ratings, library)
    own = {"devices": 2, "uptime_30d": None, "dropouts_per_month": None, "battery_life_days": None}
    young = {**bare, "results": [{**bare["results"][0], "own": [{**own, "battery_samples": 0}]}]}
    evil = json.loads(json.dumps(rated))
    evil["results"][0].update(vendor=BAD, model=BAD, name=BAD)
    evil["results"][0]["battery"] = [{"type": BAD, "quantity": BAD}]
    evil["results"][0]["rating"].update(best_firmware=BAD, comments=[{"text": BAD, "verdict": BAD, "firmware": BAD}])
    given = json.dumps([rated, bare, none, young, evil])
    said = run_page(
        f"const out = {given}.map((r) => {{ state.advice.result = r; return avResults(); }});"
        "console.log(JSON.stringify([...out.slice(0, 4).map(text), out[4]]));"
    )
    assert "No verdict: it takes 5 reports" in said[0] and "Community ratings, 3 reports" in said[0]
    assert "Drops off the network (1 of 3)" in said[0] and "CR2032 or AAA × 2" in said[0]
    assert "14 months Measured in 1 community report" in said[0]
    assert "33 (2.1.4): worked for 12, broke something for 2 Drops off the network (2)" in said[0]
    assert "Community rating Not known Nobody has rated this model yet" in said[1]
    assert "Reported faults Not known" in said[1] and "You don't own one" in said[1]
    assert "Nothing known about" in said[2]
    assert "You have 2 Not enough history yet" in said[3]
    assert "<img" not in said[4] and "&lt;img" in said[4]


def test_the_search_is_offered_and_loads_on_demand():
    lazy = (WWW / "js" / "lazy.js").read_text(encoding="utf-8")
    assert 'advice: ["advice"],' in lazy and '"advice-open": "advice"' in lazy
    assert 'data-act="advice-open"' in (WWW / "js" / "upkeep.js").read_text(encoding="utf-8")
    # Simple mode hides Upkeep > Community, so the search is also in "Jump to anything".
    assert 'actions["advice-open"]()' in (WWW / "js" / "palette.js").read_text(encoding="utf-8")
    # Typing asks the app and nobody else.
    page = (WWW / "js" / "advice.js").read_text(encoding="utf-8")
    assert "fetch(" not in page and page.count("api(") == 1
