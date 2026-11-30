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
    build_site.build(out)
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
    html = build_site.ratings_page(data, [("Start", [("Home", "index.html")])])

    def group(name):
        return re.search(rf'data-group="{name}".*?</section>', html, re.S).group(0)

    assert 'data-verdict="recommended"' in group("recommended")
    assert 'data-verdict="avoid"' in group("avoid")
    assert 'data-verdict="early"' in group("early")
    assert 'data-group="mixed"' not in html
    assert "<script>" not in html.split("<script src=")[0]
    assert "&lt;b&gt;hi&lt;/b&gt;" in html
    assert "Pairs easily" in html


def test_real_ratings_file_builds():
    data = json.loads(build_site.RATINGS.read_text(encoding="utf-8"))
    html = build_site.ratings_page(data, build_site.sidebar())
    assert html.count('class="model"') == len(data["models"])
