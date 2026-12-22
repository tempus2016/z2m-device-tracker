"""Term help: technical words in the sidebar open a one-line meaning (js/terms.js).

There is no JS test harness, so these read the sources and check the pieces stay in step: every term
the script knows has its text in English, points at a guide page that exists, and is in the guide's
Glossary page word for word.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WWW = ROOT / "z2m_tracker" / "app" / "www"
GUIDE = ROOT / "docs" / "guide"
SCRIPT = (WWW / "js" / "terms.js").read_text(encoding="utf-8")
EN = json.loads((WWW / "i18n" / "en.json").read_text(encoding="utf-8"))
TERMS = dict(
    re.findall(r'^    ([a-z_]+): "([^"]+)",$', re.search(r"const TERMS = \{(.*?)\n  \};", SCRIPT, re.S).group(1), re.M)
)
SITE = "https://tempus2016.github.io/z2m-device-tracker/"


def _anchor(text: str) -> str:
    return re.sub(r"[^\w\- ]", "", text.strip().lower()).replace(" ", "-")


def test_there_is_a_useful_number_of_terms():
    assert 20 <= len(TERMS) <= 30


def test_every_term_has_a_title_and_a_short_text():
    for term in TERMS:
        assert EN.get(f"term.{term}.title"), term
        text = EN.get(f"term.{term}.text")
        assert text, term
        assert len(text.split()) < 30, f"{term}: {len(text.split())} words"


def test_no_glossary_text_without_a_term():
    listed = {m.group(1) for key in EN if (m := re.fullmatch(r"term\.([a-z_]+)\.(?:title|text)", key))}
    assert listed == set(TERMS)


def test_every_term_links_to_a_guide_page_that_exists():
    assert f'const TERM_GUIDE = "{SITE}";' in SCRIPT
    pages = {p.stem.lower(): p for p in GUIDE.glob("*.md") if not p.name.startswith("_")}
    for term, target in TERMS.items():
        page, _, fragment = target.partition("#")
        assert page.endswith(".html") and page[:-5] in pages, f"{term}: {target}"
        if fragment:
            headings = re.findall(r"^#+ (.+)$", pages[page[:-5]].read_text(encoding="utf-8"), re.M)
            assert fragment in {_anchor(h) for h in headings}, f"{term}: {target}"


def test_the_glossary_page_has_every_term_word_for_word():
    page = (GUIDE / "Glossary.md").read_text(encoding="utf-8")
    for term in TERMS:
        assert f"**{EN[f'term.{term}.title']}**: {EN[f'term.{term}.text']}" in page, term
    assert "- [Glossary](Glossary.md)" in (GUIDE / "_Sidebar.md").read_text(encoding="utf-8")


def test_terms_are_real_buttons_and_can_be_switched_off():
    assert '<button type="button" class="term" data-term=' in SCRIPT
    assert 'aria-haspopup="dialog" aria-expanded="false"' in SCRIPT
    # Off, or an unknown id: the label comes back as it was.
    assert "if (!termsOn() || !Object.hasOwn(TERMS, id)) return label;" in SCRIPT
    settings = (WWW / "js" / "settings.js").read_text(encoding="utf-8")
    assert 'id="termHelp" ${termsOn() ? "checked" : ""}' in settings
    assert EN["settings.term_help"] == "Show help on technical words"


def test_every_term_a_view_asks_for_is_known():
    used: set[str] = set()
    for script in (WWW / "js").glob("*.js"):
        used |= set(re.findall(r'\bterm(?:Icon)?\("([a-z_]+)"', script.read_text(encoding="utf-8")))
    assert used and used <= set(TERMS), used - set(TERMS)


def test_print_shows_plain_words():
    css = (WWW / "app.css").read_text(encoding="utf-8")
    assert "@media print { .term { text-decoration: none;" in css
