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


# ------------------------------------------------------------------ translations page


def _leaves(data, prefix=""):
    out = set()
    for key, value in data.items():
        out |= _leaves(value, f"{prefix}{key}.") if isinstance(value, dict) else {f"{prefix}{key}"}
    return out


@pytest.mark.parametrize("path", sorted((ROOT / "z2m_tracker" / "translations").glob("*.yaml")), ids=lambda p: p.stem)
def test_options_yaml_reads_every_file_like_pyyaml(path):
    yaml = pytest.importorskip("yaml")
    text = path.read_text(encoding="utf-8")
    assert _leaves(build_site.options_yaml(text)) == _leaves(yaml.safe_load(text))


def test_options_yaml_nesting_comments_and_block_text():
    text = (
        "# a comment\n"
        "configuration:\n"
        "  alerts:\n"
        "    name: Alerts\n"
        "    description: 'Master switch: on or off'\n"
        "\n"
        "  notes:\n"
        "    name: Notes\n"
        "    description: |\n"
        "      First line\n"
        "      second: line\n"
    )
    assert _leaves(build_site.options_yaml(text)) == {
        "configuration.alerts.name",
        "configuration.alerts.description",
        "configuration.notes.name",
        "configuration.notes.description",
    }


def test_options_yaml_refuses_what_it_cannot_read():
    with pytest.raises(ValueError, match="line 2"):
        build_site.options_yaml("configuration:\n  - a list item\n")


def test_count_keys_flattens_and_lists_missing_in_english_order():
    english = {"a": "A", "b": {"c": "C", "d": {"e": "E"}}, "f": "F"}
    total, missing = build_site.count_keys(english, {"a": "A", "b": {"c": "Sim C"}, "extra": "ignored"})
    assert total == 4
    assert missing == ["b.d.e", "f"]


def test_count_keys_same_text_as_english_counts():
    assert build_site.count_keys({"a": "OK"}, {"a": "OK"}) == (1, [])


def test_count_keys_empty_language():
    assert build_site.count_keys({"a": "A", "b": {"c": "C"}}, {}) == (2, ["a", "b.c"])


def test_count_keys_plural_forms():
    english = {"n": {"one": "{n} device", "other": "{n} devices"}, "t": "T"}
    # A language with its own plural forms has the whole key.
    assert build_site.count_keys(english, {"n": {"other": "{n} Sim"}}, plurals=True) == (3, ["t"])
    assert build_site.count_keys(english, {"t": "T"}, plurals=True) == (3, ["n.one", "n.other"])
    # Without plural handling the forms are plain nested keys.
    assert build_site.count_keys(english, {"n": {"other": "x"}}) == (3, ["n.one", "t"])


def test_percent_rounds_down():
    assert build_site.percent(0, 10) == 0
    assert build_site.percent(999, 1000) == 99
    assert build_site.percent(10, 10) == 100
    assert build_site.percent(0, 0) == 100


def _language_tree(root):
    sidebar = root / "z2m_tracker/app/www/i18n"
    options = root / "z2m_tracker/translations"
    integration = root / "custom_components/z2m_tracker/translations"
    for folder in (sidebar, options, integration):
        folder.mkdir(parents=True)
    (sidebar / "en.json").write_text(json.dumps({"language.name": "English", "a": "A", "b": "B", "c": "C"}))
    (sidebar / "xx.json").write_text(json.dumps({"language.name": "Simlang", "a": "A", "b": "Sim B", "c": "C"}))
    (sidebar / "yy.json").write_text(json.dumps({"language.name": "Simlang <two>", "a": "Sim A"}))
    (options / "en.yaml").write_text("configuration:\n  x:\n    name: X\n    description: About X\n")
    (options / "xx.yaml").write_text("configuration:\n  x:\n    name: Sim X\n    description: Sim about X\n")
    (integration / "en.json").write_text(json.dumps({"config": {"step": {"user": {"title": "T"}}}}))
    (integration / "xx.json").write_text(json.dumps({"config": {"step": {"user": {"title": "Sim T"}}}}))
    (integration / "yy.json").write_text(json.dumps({}))


def test_translation_progress_sorts_by_overall_share(tmp_path):
    _language_tree(tmp_path)
    languages = build_site.translation_progress(tmp_path)
    assert [(lang["code"], lang["name"], lang["done"], lang["total"]) for lang in languages] == [
        ("xx", "Simlang", 7, 7),
        ("yy", "Simlang <two>", 2, 7),
    ]
    options = languages[1]["areas"][1]
    assert options["exists"] is False
    assert options["missing"] == ["configuration.x.name", "configuration.x.description"]
    assert [a["label"] for a in languages[0]["areas"]] == ["Sidebar and cards", "App options", "Integration"]


def test_translations_page_bars_lists_and_escaping(tmp_path, monkeypatch):
    _language_tree(tmp_path)
    monkeypatch.setattr(build_site, "MISSING_SHOWN", 1)
    html = build_site.translations_page(build_site.translation_progress(tmp_path), build_site.sidebar())
    assert html.index('id="lang-xx"') < html.index('id="lang-yy"')
    assert "Simlang &lt;two&gt;" in html and "<two>" not in html
    assert '<progress max="7" value="2" aria-label="Overall: 28% translated">28%</progress>' in html
    assert "<summary>5 missing keys</summary>" in html
    assert "<li><code>b</code></li>" in html and "<li><code>c</code></li>" not in html
    assert "and 1 more." in html
    assert "(no file yet)" in html
    assert "Nothing missing." in html
    assert html.count("<details>") == 1 and "<details open" not in html
    assert build_site.TRANSLATE_URL in html


def test_translations_page_is_built_and_linked(site):
    text = (site / "translations.html").read_text(encoding="utf-8")
    assert "Deutsch" in text
    assert text.count('<article class="lang"') == len(list((ROOT / "z2m_tracker/app/www/i18n").glob("*.json"))) - 1
    assert '<a href="translations.html" aria-current="page">Translations</a>' in text
    assert 'href="translations.html"' in (site / "index.html").read_text(encoding="utf-8")


def test_machine_filled_keys_show_as_a_second_striped_part(tmp_path):
    _language_tree(tmp_path)
    sidebar = tmp_path / "z2m_tracker/app/www/i18n"
    en = json.loads((sidebar / "en.json").read_text())
    en["n"] = {"one": "{n} sheep", "other": "{n} sheep"}
    (sidebar / "en.json").write_text(json.dumps(en))
    (sidebar / "xx.json").write_text(json.dumps({"language.name": "Simlang", "a": "A", "n": {"other": "{n} sim"}}))
    machine = tmp_path / build_site.MACHINE_RECORDS
    (machine / "options").mkdir(parents=True)
    # "n" counts once per English form; "c" is not in the file and "nope" not in English: neither counts.
    (machine / "xx.json").write_text(json.dumps(["n", "c", "nope"]))
    (machine / "options" / "xx.json").write_text(json.dumps(["configuration.x.name"]))
    languages = {lang["code"]: lang for lang in build_site.translation_progress(tmp_path)}
    assert [a["machine"] for a in languages["xx"]["areas"]] == [2, 1, 0]
    assert (languages["xx"]["machine"], languages["xx"]["done"], languages["xx"]["total"]) == (3, 7, 9)
    assert languages["yy"]["machine"] == 0
    # A record is never taken for a language.
    assert set(languages) == {"xx", "yy"}
    html = build_site.translations_page(list(languages.values()), build_site.sidebar())
    assert html.count('<div class="tr-bar"') == 3
    assert (
        '<span class="tr-solid" style="width:44.44%"></span><span class="tr-machine" style="width:33.33%"></span>'
        in html
    )
    assert "4 checked · 3 by machine, to review" in html
    assert 'aria-label="Overall: 77% translated, 3 of 7 filled by machine and to review"' in html
    assert build_site.REVIEW_URL in html and "Filled by machine, to review" in html
    assert "reviewing-a-machine-translation" in build_site.REVIEW_URL
    contributing = (ROOT / "CONTRIBUTING.md").read_text(encoding="utf-8")
    assert "### Reviewing a machine translation" in contributing
