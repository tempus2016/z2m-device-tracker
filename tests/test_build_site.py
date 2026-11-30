"""The GitHub Pages site builder: Markdown conversion, links and the ratings page."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import build_site  # noqa: E402 - needs the path above


def test_inline_links_and_emphasis():
    html = build_site.inline("See **[Batteries](Batteries.md#shopping-list)** and `a_b_c` or _this_.")
    assert '<a href="batteries.html#shopping-list">Batteries</a>' in html
    assert "<strong>" in html
    assert "<code>a_b_c</code>" in html
    assert "<em>this</em>" in html


def test_underscores_in_link_targets_are_kept():
    html = build_site.inline("[event](#the-z2m_tracker_alert-event)")
    assert 'href="#the-z2m_tracker_alert-event"' in html


def test_inline_escapes_html():
    assert "&lt;script&gt;" in build_site.inline("<script>")


def test_images_and_site_links_are_relative():
    html = build_site.inline(
        "![Map](../images/map.png) [ratings](https://tempus2016.github.io/z2m-device-tracker/ratings.html)"
    )
    assert 'src="images/map.png"' in html
    assert 'href="ratings.html"' in html


def test_anchor_matches_github():
    assert build_site.anchor("The `z2m_tracker_alert` event") == "the-z2m_tracker_alert-event"
    assert build_site.anchor("What to do about each") == "what-to-do-about-each"


def test_markdown_blocks():
    title, html, toc = build_site.markdown(
        "# Title\n\nText\n\n## Part one\n\n| A | B |\n| --- | --- |\n| 1 | 2 |\n\n- x\n- y\n\n```yaml\nk: <v>\n```\n"
    )
    assert title == "Title"
    assert toc == [("part-one", "Part one")]
    assert "<table>" in html and "<td>1</td>" in html
    assert "<ul><li>x</li><li>y</li></ul>" in html
    assert "k: &lt;v&gt;" in html


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    out = tmp_path_factory.mktemp("site")
    build_site.build(out, offline=True)
    return out


def test_every_guide_page_is_built(site):
    pages = {p.stem for p in (ROOT / "docs" / "guide").glob("*.md") if not p.name.startswith("_")}
    for page in pages:
        assert (site / build_site.slug(page)).exists(), page
    assert (site / "ratings.html").exists()
    assert (site / "index.html").exists()


def test_no_broken_internal_links(site):
    ids = {f.name: set(re.findall(r'id="([^"]+)"', f.read_text(encoding="utf-8"))) for f in site.glob("*.html")}
    for f in site.glob("*.html"):
        text = f.read_text(encoding="utf-8")
        for href in re.findall(r'href="([^"]+)"', text):
            if href.startswith(("http", "mailto:")):
                continue
            target, _, frag = href.partition("#")
            target = target or f.name
            assert (site / target).exists(), f"{f.name}: {href}"
            if frag and target in ids:
                assert frag in ids[target], f"{f.name}: {href}"
        for src in re.findall(r'src="([^"]+)"', text):
            if not src.startswith("http"):
                assert (site / src).exists(), f"{f.name}: {src}"


def test_ratings_page_groups_by_verdict(tmp_path, monkeypatch):
    def model(vendor, name, counts, verdict, comment=None):
        return {
            "vendor": vendor,
            "model": name,
            "reports": sum(counts.values()),
            "counts": counts,
            "verdict": verdict,
            "tags": {"pairs_easily": 2, "drops_off": 1},
            "stats": {"samples": 1, "uptime": 99.5, "dropouts_per_month": 0.0, "lqi": 120.0, "battery_months": None},
            "best_firmware": None,
            "adapters": ["EmberZNet"],
            "comments": [comment] if comment else [],
            "latest": "2026-11-20",
        }

    data = {
        "updated": "2026-11-23T18:43:11Z",
        "min_reports": 5,
        "models": {
            "a|good": model("A", "Good", {"recommend": 5, "ok": 0, "avoid": 0}, "recommended"),
            "b|bad": model("B", "Bad", {"recommend": 1, "ok": 0, "avoid": 4}, "avoid"),
            "c|new": model(
                "C",
                "New<script>",
                {"recommend": 0, "ok": 1, "avoid": 0},
                None,
                {"verdict": "ok", "text": "<b>hi</b>", "date": "2026-11-20"},
            ),
        },
    }
    info = {
        "a|good": {"url": "https://www.zigbee2mqtt.io/devices/Good.html", "category": "Plug or relay"},
        "b|bad": {"url": None, "category": "Motion sensor"},
        "c|new": {"url": None, "category": "Other"},
    }
    html = build_site.ratings_page(data, [("Start", [("Home", "index.html")])], info)

    def group(name):
        return re.search(rf'data-group="{name}".*?</section>', html, re.S).group(0)

    assert 'data-verdict="recommended"' in group("recommended")
    assert 'data-verdict="avoid"' in group("avoid")
    assert 'data-verdict="early"' in group("early")
    assert 'data-group="mixed"' not in html
    assert "<script>" not in html.split("<script src=")[0]
    assert "&lt;b&gt;hi&lt;/b&gt;" in html
    assert "Pairs easily" in html
    assert '<a href="https://www.zigbee2mqtt.io/devices/Good.html"' in html
    assert 'data-category="Motion sensor"' in html
    assert '<select id="type">' in html
    assert "Motion sensor (1)" in html


def test_z2m_url():
    assert build_site.z2m_url("BASIC-ZB1GSP") == "https://www.zigbee2mqtt.io/devices/BASIC-ZB1GSP.html"
    assert build_site.z2m_url("RF 271 T") == "https://www.zigbee2mqtt.io/devices/RF_271_T.html"
    assert build_site.z2m_url("A/B:C") == "https://www.zigbee2mqtt.io/devices/A_B_C.html"


def _z2m_page(description, exposes):
    return (
        f"<table><tr><td>Description</td><td>{description}</td></tr><tr><td>Exposes</td><td>{exposes}</td></tr></table>"
    )


@pytest.mark.parametrize(
    ("description", "exposes", "category"),
    [
        ("Temperature and humidity sensor", "battery, temperature, humidity", "Temperature sensor"),
        ("Motion sensor", "occupancy, battery", "Motion sensor"),
        ("Door sensor", "contact, battery", "Contact sensor"),
        ("Smart plug", "switch (state), power, energy", "Plug or relay"),
        ("Bulb", "light (state, brightness, color_temp)", "Light"),
        ("Wireless switch", "battery, action", "Button or remote"),
        ("Something", "linkquality", "Other"),
    ],
)
def test_category_from_page(description, exposes, category):
    assert build_site.category_from_page(_z2m_page(description, exposes), "X") == category


def test_device_info_links_and_overrides():
    pages = {
        build_site.z2m_url("Plug1"): (200, _z2m_page("Smart plug", "switch (state), power")),
        build_site.z2m_url("Gone"): (404, ""),
        build_site.z2m_url("Flaky"): (0, ""),
        build_site.z2m_url("VZM31-SN"): (200, _z2m_page("2-in-1 switch + dimmer", "light (state, brightness)")),
    }
    models = {
        "a|plug1": {"model": "Plug1"},
        "b|gone": {"model": "Gone"},
        "c|flaky": {"model": "Flaky"},
        "inovelli|vzm31sn": {"model": "VZM31-SN"},
    }
    info = build_site.device_info(models, fetch=lambda url: pages[url])
    assert info["a|plug1"] == {"url": build_site.z2m_url("Plug1"), "category": "Plug or relay"}
    assert info["b|gone"]["url"] is None
    assert info["c|flaky"] == {"url": build_site.z2m_url("Flaky"), "category": "Other"}
    assert info["inovelli|vzm31sn"]["category"] == "Switch"


def test_offline_skips_lookups():
    def no_network(url):
        raise AssertionError("fetched " + url)

    info = build_site.device_info({"a|b": {"model": "B"}}, fetch=no_network, offline=True)
    assert info["a|b"] == {"url": build_site.z2m_url("B"), "category": "Other"}


def test_real_ratings_file_builds():
    data = json.loads(build_site.RATINGS.read_text(encoding="utf-8"))
    html = build_site.ratings_page(data, build_site.sidebar())
    assert html.count('class="model"') == len(data["models"])
