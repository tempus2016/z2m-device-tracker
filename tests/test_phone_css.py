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
