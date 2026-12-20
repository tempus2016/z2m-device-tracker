"""The review's "Save PDF" prints through the same #printSheet as the labels.

No test runs the sidebar scripts, so these read the sources: one print path, emptied after each print,
a review sheet with no controls, black on white in the self-hosted font.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

WWW = Path(__file__).resolve().parents[1] / "z2m_tracker" / "app" / "www"
UPKEEP = (WWW / "js" / "upkeep.js").read_text(encoding="utf-8")
CSS = (WWW / "app.css").read_text(encoding="utf-8")
EN = json.loads((WWW / "i18n" / "en.json").read_text(encoding="utf-8"))


def between(text: str, start: str, end: str) -> str:
    return text[text.index(start) : text.index(end, text.index(start))]


def test_everything_prints_through_one_helper():
    calls = {f.name: f.read_text(encoding="utf-8").count("window.print()") for f in (WWW / "js").glob("*.js")}
    assert {name: n for name, n in calls.items() if n} == {"upkeep.js": 1}
    actions = (WWW / "js" / "actions.js").read_text(encoding="utf-8")
    assert "printOut({ cls: L.preset" in actions
    assert '"rv-pdf": () => rvPdf()' in actions


def test_sheet_is_emptied_after_a_print_and_before_the_next():
    helper = between(UPKEEP, "  const printOut =", "  // The review as one A4 page")
    assert 'window.addEventListener("afterprint", done)' in helper
    assert 'sheet.innerHTML = ""; sheet.className = ""; sheet.hidden = true;' in helper
    assert "state.printDone?.();" in helper
    # A print() that is missing, throws or does nothing reports back instead of failing silently.
    assert 'typeof window.print === "function"' in helper
    assert "catch (e) { ok = false; }" in helper
    assert "if (!began && state.printDone === done) { done(); failed?.(); }" in helper


def test_review_sheet_has_no_controls_and_escapes_its_text():
    builder = between(UPKEEP, "  const rvPrintHtml =", "  const rvPdf =")
    for control in ("<button", "<a ", "<input", "<select", "data-act", "<svg"):
        assert control not in builder, control
    # Every value put in the page goes through esc(): no th(), no bare ${…} of data.
    assert not re.search(r"\bth\(", builder)
    assert "rvName(d, anon)" in builder


def test_review_strings_are_in_english():
    keys = set(re.findall(r'"(review\.pdf\w*)"', UPKEEP))
    assert {"review.pdf", "review.pdf_hint", "review.pdf_unavailable", "review.pdf_made"} <= keys
    assert keys <= set(EN)
    assert EN["review.pdf"] == "Save PDF"
    assert EN["review.pdf_unavailable"] == "Printing isn't available here. Open Shepherd in a browser to save the PDF."


def test_review_prints_black_on_white_in_roboto():
    rules = [line for line in CSS.split("\n") if "#printSheet.review" in line]
    assert rules
    assert any('font-family: "Roboto", sans-serif' in line and "background: #fff" in line for line in rules)
    assert any("#printSheet.review * { color: #000;" in line for line in rules)
    assert any("#printSheet.review tr { break-inside: avoid; }" in line for line in rules)
    assert "var(--" not in "".join(rules)
    # They sit inside the print block, so the screen never shows the sheet.
    block = between(CSS, "  @media print {", "  .info-grid {")
    assert all(line in block for line in rules)
