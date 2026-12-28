"""The review's picture: nothing private in it by default, and no text outside its box in any language."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

WWW = Path(__file__).resolve().parents[1] / "z2m_tracker" / "app" / "www"
UPKEEP = (WWW / "js" / "upkeep.js").read_text(encoding="utf-8")
ACTIONS = (WWW / "js" / "actions.js").read_text(encoding="utf-8")
LANGS = sorted(p.stem for p in (WWW / "i18n").glob("*.json"))
NAME = "Emma's secret bedroom lamp"

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")


def named(n: int, **extra) -> dict:
    return {"ieee": f"0xf00dcafe{n:08x}", "name": NAME, "model": "Sim SW-BULB-02" if n < 3 else "", "n": n, **extra}


def ranked(n: int) -> dict:
    return named(n, online=98.7, dropouts=1234, days=300, batteries=12)


LONG = "Manufacturer with a very long name indeed SUPER-LONG-MODEL-" + "X" * 120
REVIEW = {
    "period": "year",
    "start": "2026-01-01",
    "end": "2026-12-28",
    "since": "2026-02-14",
    "enough": True,
    "years": [2026, 2025],
    "devices": {"tracked": 5000, "added": 1000, "removed": 1000, "replaced": 1000, "now": 4321},
    "online": {"percent": 99.87, "devices": 5000, "dropouts": 123456},
    "batteries": {"count": 999, "types": [{"type": "CR2032", "count": 99}] * 20, "cost": 1234.5, "currency": "£"},
    "messages": {"count": 123456789, "since": "2026-11-14"},
    "solved": {"count": 4321, "since": "2026-11-27"},
    "best": [ranked(1), ranked(2)],
    "worst": [ranked(3)],
    "models": {
        "best": [{"model": LONG, "devices": 40, "dropouts": 3, "online": 100.0}] * 3,
        "worst": [{"model": "Sim SW-DOOR-04", "devices": 1, "dropouts": 900, "online": 41.2}],
    },
    "log_since": "2026-10-01",
    "happened": {
        "longest_outage": named(4, start="2026-03-01T10:00:00+00:00", seconds=900000, ongoing=True),
        "months": {"best": {"month": "2026-09", "online": 100.0}, "worst": {"month": "2026-03", "online": 80.1}},
        "power_cuts": {"count": 12, "longest_start": "2026-03-01T10:00:00+00:00", "longest_seconds": 90000},
        "firmware": {"count": 200, "devices": 100},
        "upgrades": {"count": 20, "judged": 10, "worse": 3},
        "longest_battery": named(5, days=900, type="CR2032", ongoing=True),
        "hungriest": named(6, every_days=12, changes=9),
        "first_seen": "2026-02-14",
    },
}

# Letters are 0.6 of the font size wide, wider than Roboto on average. Every text drawn is recorded.
HARNESS = """
const lang = %(lang)s, words = %(words)s, drawn = [], strokes = [];
const t = (k, v = {}) => { let s = words[k]; if (s === undefined) throw new Error(k);
  if (typeof s === "object") s = s[new Intl.PluralRules(lang).select(v.n)] ?? s.other;
  return s.replace(/\\{(\\w+)\\}/g, (_, n) => v[n]); };
const intl = (f) => f(lang), store = { get: () => null, set() {} }, state = {};
const money = (n, c) => `${c}${n}`, span = (s) => t("unit.days", { n: Math.round(s / 86400) });
const fmtDate = (iso) => new Date(iso).toLocaleString(lang);
const px = (g) => Number(/(\\d+)px/.exec(g.font)[1]);
const g = { font: "", measureText(s) { return { width: String(s).length * px(this) * 0.6 }; },
  fillText(s, x, y) { drawn.push([s, x, y, this.measureText(s).width, px(this)]); },
  fillRect() {}, beginPath() {}, stroke() {}, roundRect(x, y, w, h) { strokes.push([x, y, w, h]); } };
const canvas = { width: 0, height: 0, getContext: () => g };
globalThis.document = { createElement: () => canvas, documentElement: {}, body: {} };
globalThis.getComputedStyle = () => ({ getPropertyValue: () => "", fontFamily: "Roboto" });
%(source)s
const r = %(review)s;
const out = {};
for (const anon of [true, false]) {
  drawn.length = strokes.length = 0;
  rvCanvas(r, anon);
  out[anon] = { drawn: [...drawn], strokes: [...strokes], w: canvas.width, h: canvas.height };
}
out.text = rvText(r, true); out.alt = rvText(r, "model"); out.def = rvState().anon;
out.keys = [rvKey({ period: "year", year: "2025" }), rvKey({ period: "year", year: null }), rvKey({ period: "month", year: "2025" })];
process.stdout.write(JSON.stringify(out));
"""


def between(start: str, end: str) -> str:
    return UPKEEP[UPKEEP.index(start) : UPKEEP.index(end, UPKEEP.index(start))]


def paint(lang: str, review: dict = REVIEW) -> dict:
    words = {
        **json.loads((WWW / "i18n" / "en.json").read_text(encoding="utf-8")),
        **json.loads((WWW / "i18n" / f"{lang}.json").read_text(encoding="utf-8")),
    }
    source = "\n".join(
        [
            between("  const RV_PERIODS", "  const rvLoad"),
            between("  const rvMonth =", "  // One point per month"),
            between("  const rvLines =", "  const rvImage"),
            next(x for x in UPKEEP.split("\n") if "const compactNum" in x),
            next(x for x in UPKEEP.split("\n") if "const ageSince" in x),
        ]
    )
    harness = HARNESS % {
        "lang": json.dumps(lang),
        "words": json.dumps(words),
        "source": source,
        "review": json.dumps(review),
    }
    done = subprocess.run(["node", "-"], input=harness, capture_output=True, text=True, check=False)  # noqa: S603, S607
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def test_no_names_and_no_money_by_default():
    out = paint("en")
    assert out["def"] is True
    drawn = " ".join(x[0] for x in out["true"]["drawn"])
    for private in ("Emma", "0xf00dcafe", "£", "bedroom"):
        assert private not in drawn + out["alt"], private
    assert "Sim SW-DOOR-04" in drawn and "Device 4" in drawn
    assert "Emma" not in out["text"] and "Device 1" in out["text"]
    # With names on, the picture has them: the dialog says so first.
    assert "Emma" in " ".join(x[0] for x in out["false"]["drawn"])
    assert 'th(rv.anon ? "review.image_private" : "review.image_names")' in UPKEEP


def test_partial_numbers_say_so_on_the_picture():
    drawn = " ".join(x[0] for x in paint("en")["true"]["drawn"])
    for words in ("2026, up to", "Counted from", "Counted since Nov 14", "Counted since Nov 27", "event log goes back"):
        assert words in drawn, words


@pytest.mark.parametrize("lang", LANGS)
def test_text_stays_inside_the_picture_and_its_box(lang):
    out = paint(lang)
    for shot in (out["true"], out["false"]):
        assert shot["w"] == 1200 and 600 < shot["h"] < 2400
        for text, x, y, width, size in shot["drawn"]:
            assert x + width <= 1152 + 0.01 and size < y < shot["h"] - 10, text
            for left, top, w, h in shot["strokes"]:
                if left < x < left + w and top < y < top + h:
                    assert x + width <= left + w and y + size * 0.3 <= top + h, text
        # Two texts on the same line never touch.
        lines: dict = {}
        for text, x, y, width, _ in shot["drawn"]:
            lines.setdefault(y, []).append((x, x + width, text))
        for row in lines.values():
            row.sort()
            assert all(a[1] <= b[0] for a, b in zip(row, row[1:], strict=False)), row


def test_a_review_with_little_in_it_still_draws():
    small = {**REVIEW, "online": None, "batteries": None, "messages": None, "solved": None, "since": None}
    small |= {"best": [], "worst": [], "models": {"best": [], "worst": []}, "happened": {}, "log_since": None}
    shot = paint("en", small)["true"]
    assert len(shot["strokes"]) == 1 and shot["h"] > 200


def test_the_year_is_part_of_what_is_asked_for():
    assert paint("en")["keys"] == ["year&year=2025", "year", "month"]
    assert "rv.year = b.dataset.year || null" in ACTIONS
    # Both the text and the picture come from the period on screen.
    assert "rv.got[rv.period]" not in UPKEEP + ACTIONS
