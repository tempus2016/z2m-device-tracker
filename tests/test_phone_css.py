"""Phone layout guards that need no browser: every kind of table in the sidebar has a phone rule."""

import re
from pathlib import Path

WWW = Path(__file__).resolve().parent.parent / "z2m_tracker" / "app" / "www"
CSS = (WWW / "app.css").read_text(encoding="utf-8")
PHONE = re.compile(r"@media\s*\(max-width:\s*(\d+)px\)\s*\{")


def phone_css() -> str:
    """The text of every `@media (max-width: N px)` block that applies at 600 px or narrower."""
    out = []
    for match in PHONE.finditer(CSS):
        if int(match.group(1)) > 600:
            continue
        depth, pos = 1, match.end()
        while depth and pos < len(CSS):
            depth += {"{": 1, "}": -1}.get(CSS[pos], 0)
            pos += 1
        out.append(CSS[match.end() : pos - 1])
    return "\n".join(out)


def table_kinds() -> set[str]:
    """Second class of each `<table class="dt kind">` the scripts draw (the plain list has none)."""
    kinds = set()
    for script in sorted((WWW / "js").glob("*.js")):
        for classes in re.findall(r'<table class="dt ([a-z ]+)"', script.read_text(encoding="utf-8")):
            kinds.add(classes.split()[0])
    return kinds


def test_every_table_kind_has_a_phone_rule():
    kinds = table_kinds()
    assert {"ota", "stock", "bulk"} <= kinds
    phone = phone_css()
    missing = sorted(k for k in kinds if f".dt.{k}" not in phone)
    assert not missing, f"no phone rule (max-width: 600px) for table kind(s): {missing}"


def test_long_words_break_instead_of_widening_the_page():
    body = re.search(r"\n\s*body\s*\{[^}]*\}", CSS).group(0)
    assert "overflow-wrap: break-word" in body
    assert ".dt.stock td.type { overflow-wrap: anywhere; }" in phone_css()


def css_rule(selector: str, css: str = CSS) -> str:
    match = re.search(rf"(?:^|\n)\s*{re.escape(selector)}\s*\{{([^}}]*)\}}", css)
    assert match, f"no rule for {selector}"
    return match.group(1)


def test_an_opened_more_list_gives_its_text_the_full_width():
    # Beside its buttons the text of a second problem was squeezed into a column one letter wide.
    assert "flex-wrap: wrap" in css_rule(".ib-meta .also")
    assert "1 1 100%" in css_rule(".ib-meta .also-t")


def test_a_health_row_lines_its_button_up_with_its_text_on_a_phone():
    phone = phone_css()
    assert "grid-column: 2" in css_rule(".inbox-row > .ib-acts > .btn", phone)
    assert "grid-row: 1" in css_rule(".inbox-row > .ib-acts > .ib-more", phone)


def test_a_new_scroller_shows_the_picked_tab():
    # Review, Costs and Groups open past the right edge of a phone: the row of tabs must scroll to them.
    render = (WWW / "js" / "render.js").read_text(encoding="utf-8")
    assert "showPicked(el); fadeEdge(el);" in render


def test_giving_a_problem_away_is_never_the_rows_main_button():
    health = (WWW / "js" / "health.js").read_text(encoding="utf-8")
    assert "...ownerActs(i)]" not in health and health.count("owner: ownerActs(i)") == 3


def test_bulk_rows_do_not_use_the_skip_link_class():
    """`.skip` is the fixed "Skip to content" link: a table row with that class floats off the screen."""
    for script in (WWW / "js").glob("*.js"):
        text = script.read_text(encoding="utf-8")
        assert 'class="skip"' not in text and '"skip"}">' not in text, script.name
    assert ".dt.bulk tr.no-change td" in CSS


def test_long_values_and_button_groups_stay_on_the_card():
    assert "wrap" in css_rule(".set-row.links > .ctl")
    assert "wrap" in css_rule(".kv > div:has(> b.mono)")
    assert "nowrap" in css_rule(".facts dd:has(> .fact-st)")


def test_age_rows_name_the_firmware_when_the_headings_are_hidden():
    upkeep = (WWW / "js" / "upkeep.js").read_text(encoding="utf-8")
    assert 'data-l="${esc(t("age.col_firmware"))}"' in upkeep
    assert "attr(data-l)" in css_rule(".dt.ages td.mono::before")
